"""Shared engine for unattended GUI generators (DynDOLOD, TexGen, xLODGen, EasyNPC)."""
from __future__ import annotations
from modops_stability import _process_image_path, _try, _windows_process_api, mo2_dialog_guard
from modops_tool_engine import manifest
import contextlib, ctypes, filecmp, json, os, re, shutil, stat, subprocess, tempfile, time
from pathlib import Path
from modops_shared import (
    as_dict, aside_owner, hash_files_many, read_json_dict,
    require_desktop_lease, run_hidden, sha256_json, terminate_tree, wapi, write_json,
)
class AutogenError(RuntimeError): ui_tree = None
COMFY_QUEUE_URL, DIALOG_POLL_SECONDS = "http://127.0.0.1:8188/queue", 15
def sha256_text(value): return sha256_json(value)
def default_fetch_json(url, timeout=3):
    import modops_net  # S-1: loopback only, no proxy, no redirect
    return json.loads(modops_net.loopback_get(url, timeout=timeout).decode("utf-8"))
def _re_m(pattern): return re.compile(pattern, re.M) if pattern else None
def _default_read_text(path): return _try(lambda: Path(path).read_text(encoding='utf-8', errors='replace'), '', OSError)
class Hooks:
    def __init__(self, *, now=time.monotonic, sleep=time.sleep, fetch_json=default_fetch_json, lease=None,
                 launch=None, uia=None, terminate=None, read_text=None, pick=None, finish=None):
        self.now, self.sleep, self.fetch_json = now, sleep, fetch_json
        self.finish = finish or (lambda exe: close_finished(exe))
        self.lease, self.launch, self.uia = lease or require_desktop_lease, launch, uia
        self.pick = pick or (lambda exe, what, timeout: (set_grass_lod if isinstance(what, dict) else pick_worldspaces)(exe, what, timeout))
        self.terminate = terminate or (lambda pid: terminate_tree(pid, runner=subprocess.run))
        self.read_text = read_text or _default_read_text
def comfy_idle(fetch_json, url=COMFY_QUEUE_URL):
    try: queue = fetch_json(url)
    except (OSError, ValueError): return True, "ComfyUI not reachable"
    if not isinstance(queue, dict): return False, "ComfyUI queue unreadable"
    running, pending = queue.get("queue_running") or [], queue.get("queue_pending") or []
    return (False, f"ComfyUI busy: {len(running)} running, {len(pending)} pending") if (running or pending) else (True, "ComfyUI queue empty")
def guard(hooks, label, *, idle_wait_seconds=0, poll_seconds=15):
    hooks.lease(label)
    deadline = hooks.now() + max(0, idle_wait_seconds)
    while True:
        idle, reason = comfy_idle(hooks.fetch_json)
        if idle: return reason
        if hooks.now() >= deadline: raise AutogenError(f"GPU_BUSY: {label}: {reason}")
        hooks.sleep(poll_seconds)
        hooks.lease(label)
def _read_log_candidate(hooks, log_path):
    target = log_path() if callable(log_path) else log_path
    return '' if not target else '\n'.join(hooks.read_text(p) for p in target if p) if isinstance(target, (list, tuple)) else hooks.read_text(target)
def wait_for_log(hooks, log_path, success, failure, deadline, *, poll_seconds=5, process=None, dialog=None):
    ok, bad, next_dialog = _re_m(success), _re_m(failure), hooks.now()
    while True:
        text = _read_log_candidate(hooks, log_path)
        if bad is not None and bad.search(text): return "FAILURE"
        if ok is not None and ok.search(text): return "SUCCESS"
        if process is not None and process.poll() is not None: return "EXITED"
        if dialog is not None and hooks.now() >= next_dialog:
            next_dialog = hooks.now() + DIALOG_POLL_SECONDS
            if dialog(): return "DIALOG"
        if hooks.now() >= deadline: return "TIMEOUT"
        hooks.sleep(poll_seconds)
COMPLETION_DIALOGS = {t: {k: tuple(v) if k == "buttons" else v for k, v in manifest(t)["completion_dialog"].items()} for t in ("texgen", "dyndolod")}
_UNSAFE_BUTTON = re.compile(r"(?i)zip|check log|restart|ignore|cancel|close")
def completion_button(tool, text):
    if not (spec := tool.get("completion_dialog")) or not text: return ""
    head, _, tail = str(text).partition(" [buttons: ")
    if not tail.endswith("]") or not re.search(spec["instruction_regex"], head.split(" | ")[0]): return ""
    present = {n.strip().casefold(): n.strip() for n in tail[:-1].split(", ")}
    return next((present[w.casefold()] for w in spec["buttons"] if not _UNSAFE_BUTTON.search(w) and w.casefold() in present), "")
def log_confirms_completion(hooks, tool, *, attempts=3, pause=2, prompt=""):
    ok, bad = _re_m(tool.get("success_regex")), _re_m(tool.get("failure_regex"))
    for i in range(attempts):
        text = _read_log_candidate(hooks, tool["log_path"])
        if bad is not None and bad.search(text): return False
        if ok is not None and ok.search(text): return True
        if not text.strip():
            proof = (tool.get("completion_dialog") or {}).get("proof_regex")
            if (proof and re.search(proof, str(prompt))) or (callable(tool.get("completion_ready")) and tool["completion_ready"]()): return True
        if i + 1 < attempts: hooks.sleep(pause)
    return False
def run_ui(hooks, spec, label):
    result = hooks.uia.run(spec)
    if not isinstance(result, dict) or not result.get("ok"):
        failed = [s for s in (result or {}).get("steps", []) if not s.get("ok")]
        err = AutogenError(f"UI_STEP_FAILED: {label}: {failed[0].get('error') if failed else 'no result'}")
        err.ui_tree = normalize_ui_tree((result or {}).get("tree"))
        raise err
    return result
def normalize_ui_tree(tree, limit=500):
    rows, stack = [], [tree]
    while stack and len(rows) < limit:
        if isinstance(item := stack.pop(0), (list, tuple)): stack = list(item) + stack
        elif isinstance(item, dict): rows.append({str(k): v for k, v in item.items()})
    return rows
def _wait_process_exit(proc, timeout_seconds):
    if proc is None or proc.poll() is not None: return True
    if not callable(wait_fn := getattr(proc, "wait", None)): return False
    try: wait_fn(timeout=max(1, int(timeout_seconds)))
    except subprocess.TimeoutExpired: return proc.poll() is not None
    return proc.poll() is not None
def set_aside_old_log(log_path):
    if not isinstance(log_path, (str, os.PathLike)) or not str(log_path) or not (path := Path(log_path)).is_file(): return ""
    aside = path.with_name(f"{path.stem}.prev{path.suffix}")
    for old in path.parent.glob(f"{path.stem}.prev*{path.suffix}"):
        if old != aside: _try(old.unlink, None, OSError)
    try:
        os.replace(path, aside)
        return str(aside)
    except OSError as exc:
        if path.exists(): raise AutogenError(f"LOG_NOT_SET_ASIDE: {path}: {type(exc).__name__}") from exc
        return ""
def check_switches(tool):
    if (allowed := tool.get("allowed_switches")) is None: return
    for arg in tool.get("args", []):
        if not any(re.fullmatch(p, str(arg)) for p in allowed): raise AutogenError(f"UNSUPPORTED_SWITCH: {tool['label']}: {arg}")
def check_final_log(hooks, tool, *, attempts=3, pause=2):
    if not (spec := tool.get("final_log")): return []
    bad, fail, req = _re_m(spec.get("errors")), _re_m(tool.get("failure_regex")), list(spec.get("required", ()))
    missing = req
    for i in range(attempts):
        text = _read_log_candidate(hooks, tool["log_path"])
        if hit := (bad.search(text) if bad else None) or (fail.search(text) if fail else None):
            raise AutogenError(f"LOG_ERROR: {tool['label']}: {hit.group(0).strip()[:300]}")
        if not (missing := [p for p in req if not re.search(p, text, re.M)]): return req
        if i + 1 < attempts: hooks.sleep(pause)
    raise AutogenError(f"LOG_INCOMPLETE: {tool['label']}: missing {missing[0]}")
class Form:
    """One window class of one tool, driven with window messages only: no focus, no mouse."""
    def __init__(self, exe, cls, timeout, u=None, image=None):
        from ctypes import wintypes as W
        self.u, self.W, self.kids, self.image, end = u or ctypes.WinDLL("user32", use_last_error=True), W, {}, image, time.monotonic() + timeout
        while not (form := self.call("FindWindowW", W.HWND, (W.LPCWSTR, W.LPCWSTR), cls, None)) or not self.call("IsWindowVisible", W.BOOL, (W.HWND,), form) or self.owner(form) != Path(exe).resolve():
            if time.monotonic() >= end: raise AutogenError(f"UI_STEP_FAILED: {Path(exe).stem}: its window {cls} did not open")
            time.sleep(1)
        def add(h, _):
            self.call("GetClassNameW", ctypes.c_int, (W.HWND, W.LPWSTR, ctypes.c_int), h, buf := ctypes.create_unicode_buffer(100), 100)
            return self.kids.setdefault(buf.value, []).append(h) or True
        self.top = form
        self.call("EnumChildWindows", W.BOOL, (W.HWND, proto := ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM), W.LPARAM), form, proto(add), 0)
    def call(self, name, res, args, *values): return wapi(self.u, name, res, *args)(*values)
    def send(self, h, msg, w=0, l=None, name="SendMessageW"): return self.call(name, ctypes.c_ssize_t, (self.W.HWND, self.W.UINT, ctypes.c_size_t, ctypes.c_void_p), h, msg, w, l)
    def text(self, h, msg=0xD, w=300):
        self.send(h, msg, w, buf := ctypes.create_unicode_buffer(300))
        return buf.value
    def holds(self, h, words):
        """Does a long text hold these words? Never waits for a busy window; xLODGen's log field answers in ANSI."""
        def ask(msg, w, buf=None):
            self.call("SendMessageTimeoutW", ctypes.c_ssize_t, (self.W.HWND, self.W.UINT, ctypes.c_size_t, ctypes.c_void_p, self.W.UINT, self.W.UINT, ctypes.POINTER(ctypes.c_size_t)), h, msg, w, buf, 2, 5000, ctypes.byref(n := ctypes.c_size_t()))
            return n.value
        ask(0xD, (size := ask(0xE, 0) + 1), buf := ctypes.create_unicode_buffer(size))
        return any(words.encode(code) in ctypes.string_at(buf, 2 * size) for code in ("ascii", "utf-16-le"))
    def owner(self, h):
        self.call("GetWindowThreadProcessId", self.W.DWORD, (self.W.HWND, ctypes.POINTER(self.W.DWORD)), h, ctypes.byref(pid := self.W.DWORD()))
        if self.image: return self.image(pid.value)
        if not (process := (k := _windows_process_api()).OpenProcess(0x1000, False, pid.value)): return None
        try: return _process_image_path(k, process)
        finally: k.CloseHandle(process)
    def find(self, caption, cls="TButton"):
        if not (hits := [h for h in self.kids.get(cls, ()) if self.text(h).replace("&", "") == caption]) or not self.call("IsWindowEnabled", self.W.BOOL, (self.W.HWND,), hits[0]): raise AutogenError(f"UI_STEP_FAILED: {caption} is not offered")
        return hits[0]
    def click(self, h): self.send(h, 0xF5, name="PostMessageW")
def tick_worldspaces(form, first):
    """Names of all worldspaces of the window; those from row `first` on get their tick."""
    (box,), names = form.kids["TCheckListBox"], []
    for i in range(form.send(box, 0x18B)):  # LB_GETCOUNT, LB_GETTEXT, LB_SETCURSEL and a typed space, which toggles the tick
        names.append(form.text(box, 0x189, i))
        if i >= first:
            form.send(box, 0x186, i)
            form.send(box, 0x102, 32)
    return names
def pick_worldspaces(exe, worlds, timeout, **api):
    """Tick every worldspace in xLODGen's options window and press Generate. It opens with its first row, Tamriel, ticked."""
    names = tick_worldspaces(form := Form(exe, "TfrmLODGen", timeout, **api), 1)
    if absent := [w for w in worlds if not any(n.startswith(w + " ") for n in names)]: raise AutogenError(f"UI_STEP_FAILED: xlodgen: worldspace not listed: {', '.join(absent)}")
    form.click(form.find("Generate"))
    return names
def close_finished(exe, **api):
    """-autoexit does nothing after Generate was pressed (seen 2026-12-24): xLODGen stays open and writes its log only when it closes."""
    try: form = Form(exe, "TfrmMain", 0, **api)
    except AutogenError: return
    if any(form.holds(h, "LOD generation done.") for h in form.kids.get("TMemo", ())): form.send(form.top, 0x10, name="PostMessageW")
def set_grass_lod(exe, want, timeout, *, sleep=time.sleep, **api):
    """DynDOLOD's advanced window: every worldspace, rules of the preset, grass LOD with its mode and density, OK."""
    form = Form(exe, "TfrmDynDOLODAdvanced", max(timeout, 1800), **api)
    form.click(form.find(want["preset"]))
    sleep(5)  # the posted click starts first; the next sent message then waits until the rules are loaded
    tick_worldspaces(form, 0)
    if form.send(box := form.find("Grass LOD", "TCheckBox"), 0xF0) != 1: form.click(box)
    def place(h):
        form.call("GetWindowRect", form.W.BOOL, (form.W.HWND, ctypes.c_void_p), h, ctypes.byref(r := form.W.RECT()))
        return r.top, r.left
    combos = {h: (place(h), [form.text(h, 0x148, i).rstrip("%") for i in range(form.send(h, 0x146))]) for h in form.kids["TComboBox"]}  # CB_GETCOUNT, CB_GETLBTEXT; the density reads "50%"
    mode = next(h for h, (_, items) in combos.items() if items == ["1", "2"])
    density = max((h for h, ((top, left), _) in combos.items() if top == combos[mode][0][0] and left < combos[mode][0][1]), key=lambda h: combos[h][0][1])
    for h, value in ((mode, want["mode"]), (density, want["density"])):  # CB_SETCURSEL, then the notice a click would send
        if str(value) not in combos[h][1]: raise AutogenError(f"UI_STEP_FAILED: grass LOD value {value} is not offered")
        form.send(h, 0x14E, combos[h][1].index(str(value)))
        form.send(form.call("GetParent", form.W.HWND, (form.W.HWND,), h), 0x111, 1 << 16 | form.call("GetDlgCtrlID", ctypes.c_int, (form.W.HWND,), h) & 0xFFFF, h)
    form.click(form.find("OK"))
def run_gui_tool(hooks, tool, *, evidence_path):
    label, started = tool["label"], hooks.now()
    deadline, exit_wait = started + int(tool.get("timeout_seconds", 3600)), int(tool.get("exit_wait_seconds", 60))
    evidence, proc = {"tool": label, "status": "RUNNING", "args": list(tool.get("args", []))}, None
    try:
        check_switches(tool)
        evidence["guard"] = guard(hooks, label, idle_wait_seconds=int(tool.get("idle_wait_seconds", 0)))
        if hooks.launch is None: raise AutogenError(f"NO_LAUNCHER: {label}")
        evidence["old_log"] = set_aside_old_log(tool.get("log_path"))
        proc = hooks.launch(tool["exe"], list(tool.get("args", [])))
        with mo2_dialog_guard(proc):
            base = {"process": tool.get("process", ""), "title_regex": tool.get("title_regex", ""), "timeout": int(tool.get("ui_timeout_seconds", 120))}
            if tool.get("error_pane"): base["error_pane"] = tool["error_pane"]
            if isinstance(getattr(proc, "pid", None), int) and proc.pid > 0: base["root_pid"] = proc.pid
            run_ui(hooks, dict(base, steps=[{"op": "wait_window"}, *tool.get("setup_steps", []), *tool.get("start_steps", [])]), label + " start")
            if what := tool.get("worlds") or tool.get("grass"): hooks.pick(tool["exe"], what, base["timeout"])
            seen, probe = [], getattr(hooks.uia, "dialog", None)
            dialog = (lambda: (seen.append(t) or t) if (t := _try(lambda: probe(dict(base)), '', Exception)) else '') if callable(probe) else None
            look = (lambda: (hooks.finish(tool["exe"]), dialog and dialog())[1]) if tool.get("worlds") else dialog
            outcome = wait_for_log(
                hooks, tool["log_path"], tool.get("success_regex"), tool.get("failure_regex"), deadline,
                process=proc, poll_seconds=int(tool.get("poll_seconds", 5)), dialog=look,
            )
            if outcome == "EXITED" and tool.get("worlds") and log_confirms_completion(hooks, tool): outcome = "SUCCESS"  # xLODGen writes its log as it closes
            evidence["log_outcome"], clicked = outcome, ""
            def answer_completion(text):
                button = completion_button(tool, text)
                if not button or not log_confirms_completion(hooks, tool, prompt=str(text).partition(" [buttons: ")[0].split(" | ")[0]): return ""
                evidence["completion_dialog"] = {"text": text, "clicked": button}
                hooks.lease(label + " completion")
                spec = {**{k: v for k, v in base.items() if k != "error_pane"}, "steps": [{"op": "click", "name": button, "timeout": 30}]}
                run_ui(hooks, spec, label + " completion")
                return button
            if outcome == "DIALOG":
                if not (clicked := answer_completion(seen[-1])):
                    evidence["dialog"] = seen[-1]
                    raise AutogenError(f"TOOL_DIALOG: {label}: {seen[-1]}")
            elif outcome != "SUCCESS": raise AutogenError(f"GENERATION_{outcome}: {label}")
            elif callable(probe) and (late := _try(lambda: probe(dict(base)) or '', '', Exception)): clicked = answer_completion(late)
            if not clicked and tool.get("finish_steps"):
                hooks.lease(label + " finish")
                run_ui(hooks, dict(base, steps=list(tool.get("finish_steps", []))), label + " finish")
            if callable(getattr(proc, "wait", None)) and not _wait_process_exit(proc, exit_wait):
                hooks.terminate(proc.pid)
                _wait_process_exit(proc, min(15, exit_wait))
                raise AutogenError(f"EXIT_TIMEOUT: {label}: process did not exit after finish")
            evidence["exit_code"] = code = proc.poll() if proc is not None else None
            if isinstance(code, int) and code != 0: raise AutogenError(f"TOOL_EXIT_CODE: {label}: {code}")
            evidence["final_log"], evidence["status"] = check_final_log(hooks, tool), "SUCCESS"
            return evidence
    except AutogenError as exc:
        evidence["status"], evidence["error"] = "FAILED", str(exc)
        if getattr(exc, "ui_tree", None): evidence["ui_tree"] = exc.ui_tree
        raise
    finally:
        if proc is not None and proc.poll() is None and evidence["status"] != "SUCCESS":
            hooks.terminate(proc.pid)
            _wait_process_exit(proc, exit_wait)
        evidence["seconds"] = round(hooks.now() - started, 1)
        _try(lambda: write_json(Path(evidence_path), evidence, indent=1), None, OSError)
def _tree_hashes(root: Path):
    paths = [p for p in sorted(root.rglob("*")) if p.is_file()]
    return dict(zip((p.relative_to(root).as_posix() for p in paths), hash_files_many(paths)))
def _plain_dir_same_dev(src: Path, dst_parent: Path) -> bool:
    def _chk():
        st = os.lstat(src)
        return (not src.is_symlink() and stat.S_ISDIR(st.st_mode)
                and not (getattr(st, "st_file_attributes", 0) & 0x400) and st.st_dev == os.stat(dst_parent).st_dev)
    return _try(_chk, False, OSError)
def _retry_replace(src: Path, dst: Path) -> bool:
    for wait in (0.05, 0.1, 0.2, 0.4, 0):
        try: return os.replace(src, dst) is None
        except OSError:
            if wait: time.sleep(wait)
    return False
def keep_file_times(new, old, *, new_hashes=None, old_hashes=None, old_stats=None):
    """A regenerated file with the old bytes keeps its old time: tools and texture caches that read it stay current."""
    nh, oh, os_map = new_hashes or {}, old_hashes or {}, old_stats or {}
    for path in Path(new).rglob("*"):
        with contextlib.suppress(OSError):
            if not (path.is_file() and (was := Path(old) / (rel := path.relative_to(new).as_posix())).is_file()): continue
            wst, rst = was.stat(), os_map.get(rel)
            trusted = rel in oh and rel in nh and isinstance(rst, (list, tuple)) and list(rst) == [wst.st_size, wst.st_mtime_ns]
            same = (oh[rel] == nh[rel] and wst.st_size == path.stat().st_size) if trusted else filecmp.cmp(path, was, shallow=False)
            if same: os.utime(path, ns=(wst.st_atime_ns, wst.st_mtime_ns))
def install_output(ctx, snapshot, restore, produced: Path, mod_name: str, *, schema: str, fingerprint: str,
                   extra=None, receipt_name=".modops-autogen.json", move=False):
    if not produced.is_dir() or not any(p.is_file() for p in produced.rglob("*")): raise AutogenError(f"OUTPUT_EMPTY: {mod_name}")
    target = ctx.mo2 / "mods" / mod_name
    if target.is_symlink(): raise AutogenError(f"OUTPUT_TARGET_IS_LINK: {mod_name}")
    snap, stage, moved, swapped = snapshot(ctx, mods=[mod_name]), target.with_name(target.name + ".modops-new"), False, False
    is_dyndolod = schema == "modops.lod-auto.v1" and ((extra or {}).get("tool") == "dyndolod" or mod_name.casefold().startswith("dyndolod output"))
    with aside_owner(target):
        try:
            shutil.rmtree(stage, ignore_errors=True)
            if move and _plain_dir_same_dev(produced, stage.parent):
                with contextlib.suppress(OSError):
                    os.replace(produced, stage)
                    moved = True
            if not moved: shutil.copytree(produced, stage)
            if is_dyndolod:
                if pruned := __import__("modops_lod").prune_orphan_underside_nifs(stage, ctx):
                    print(f"[lod] pruned {len(pruned)} orphan underside NIF(s) without LOD32 terrain: {', '.join(pruned[:4])}")
            files = _tree_hashes(stage)
            old_rec = read_json_dict(target / receipt_name) if target.is_dir() else {}
            keep_file_times(stage, target, new_hashes=files, old_hashes=as_dict(old_rec.get("files")), old_stats=as_dict(old_rec.get("file_stat")))
            file_stat = {rel: [(st := (stage / rel).stat()).st_size, st.st_mtime_ns] for rel in files if (stage / rel).is_file()}
            rec = {"schema": schema, "input_fingerprint": fingerprint, "files": files, "file_stat": file_stat, **(extra or {})}
            write_json(stage / receipt_name, rec, indent=1)
            if target.exists():
                old = target.with_name(target.name + ".modops-old")
                shutil.rmtree(old, ignore_errors=True)
                os.replace(target, old)
                try:
                    os.replace(stage, target)
                    swapped = True
                except OSError:
                    os.replace(old, target)
                    raise
                shutil.rmtree(old, ignore_errors=True)
            else:
                os.replace(stage, target)
                swapped = True
        except BaseException:
            keep_stage = False
            if moved and not swapped and stage.exists() and not produced.exists():
                with contextlib.suppress(OSError): (stage / receipt_name).unlink(missing_ok=True)
                keep_stage = not _retry_replace(stage, produced)
            elif moved and swapped and target.exists() and not produced.exists():
                if _retry_replace(target, produced):
                    with contextlib.suppress(OSError): (produced / receipt_name).unlink(missing_ok=True)
            if not keep_stage: shutil.rmtree(stage, ignore_errors=True)
            restore(snap)
            raise
        if moved:
            with contextlib.suppress(OSError): produced.mkdir(parents=True, exist_ok=True)
    return {"mod": mod_name, "files": len(files), "snapshot": str(snap)}
def read_state(path: Path): return read_json_dict(path, encoding="utf-8")
def write_state(path: Path, value): write_json(path, value, indent=1)
def tile_colours(files, texconv, *, size=16, runner=run_hidden):
    """[(mean RGB, widest channel spread)] of DDS files in any format; xLODGen's own Texconv decodes and shrinks them."""
    with tempfile.TemporaryDirectory(prefix="modops-tiles-") as tmp:
        (listing := Path(tmp) / "list.txt").write_text("\n".join(map(str, files)), encoding="utf-8")
        done = runner([str(texconv), "-nologo", "-y", "-m", "1", "-w", str(size), "-h", str(size), "-f", "R8G8B8A8_UNORM", "-o", tmp, "-flist", str(listing)], timeout=1800)
        out = []
        for path in files:
            try: raw = (Path(tmp) / Path(path).name).read_bytes()[-4 * size * size:]
            except OSError as exc: raise AutogenError(f"TERRAIN_UNREADABLE: {Path(path).name}: {(done.stdout or '')[-200:]}") from exc
            planes = [raw[c::4] for c in range(3)]
            out.append((tuple(sum(p) / len(p) for p in planes), max(max(p) - min(p) for p in planes)))
    return out
_CORE_TERRAIN_PFX = ("dlc", "sovngarde", "blackreach", "skuldafn", "apocrypha", "whiterun", "windhelm", "solitude", "riften", "markarth")
def _is_core_terrain_world(world: str):
    w = world.casefold()
    return w == "tamriel" or w.startswith(_CORE_TERRAIN_PFX)
def check_terrain(out, worlds, texconv, *, runner=run_hidden):
    """{worldspace: diffuse tiles}; refuses terrain LOD that misses a file kind on any LOD level, or has black, purple or mostly one-colour tiles."""
    base, tiles, have = Path(out), {}, set()
    for path in [*base.glob("[Tt]extures/[Tt]errain/*/*.dds"), *base.glob("[Mm]eshes/[Tt]errain/*/*.btr")]:
        if not (m := re.fullmatch(r"(?i)(.+)\.(4|8|16|32)\.-?\d+\.-?\d+(_n)?\.(dds|btr)", path.name)): continue
        have.add((m[1].casefold(), int(m[2]), kind := (m[3] or "").casefold() + "." + m[4].casefold()))
        if kind == ".dds": tiles.setdefault(m[1].casefold(), []).append(path)
    if gaps := [f"{w} LOD{n} {k}" for w in worlds for n in (4, 8, 16, 32) for k in (".btr", ".dds", "_n.dds") if (w.casefold(), n, k) not in have]: raise AutogenError(f"TERRAIN_INCOMPLETE: {len(gaps)} missing, first: {gaps[0]}")
    colours = tile_colours(files := [p for rows in tiles.values() for p in rows], texconv, runner=runner)
    bad = [p.name for p, ((r, g, b), _) in zip(files, colours)
           if (min(r, b) > 128 and g < 64) or (max(r, g, b) < 3 and _is_core_terrain_world(p.parent.name))]
    if bad: raise AutogenError(f"TERRAIN_BAD_COLOUR: {len(bad)} black or purple tiles, first: {bad[0]}")
    lively = {w: sum(spread > 2 for (_, spread), p in zip(colours, files) if p.parent.name.casefold() == w) for w in tiles}  # sea floor and unused land have one colour: 42 % of a good Tamriel, 94 % of a good Solstheim
    dull = [w for w, n in lively.items() if len(tiles[w]) >= 400 and n * 50 < len(tiles[w])] or [*lively] * all(n * 3 < len(tiles[w]) for w, n in lively.items())
    if dull: raise AutogenError("TERRAIN_FLAT: nearly every tile has one colour: " + ", ".join(f"{w} {lively[w]} of {len(tiles[w])} with detail" for w in dull))
    return {w: len(rows) for w, rows in tiles.items()}
