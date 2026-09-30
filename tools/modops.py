"""Skyrim-ModOps command-line toolkit (Python standard library only).

Subcommands:
  skse-scan      predict the SKSE loader verdict for every SKSE plugin DLL in the MO2 mods folder
  nexus-check    list newer Nexus files (and 1.7.x support notes) for installed mods, via the public API
  mod-check      whether a Nexus mod suits the modlist before it is installed: requirements, 1.7 notes, rules, a verdict
  install        install an archive (zip/7z/rar, FOMOD aware) as an MO2 mod and add it to profiles
  install-list   install every downloaded entry of a Nexus/GitHub download list, replacing the old mods
  reconcile      set enabled state and plugins of replaced mods from a reference snapshot, repoint MO2 executables
  carry-over     copy files only the old version had into the new one, for same-lineage replacements
  config-merge   keep owner-tuned INI/TOML/JSON values in the new version, using the stock copies captured at install
  fetch-github   download one GitHub release asset, verified against its published digest or a pinned SHA256
  plugins-check  find active plugins with missing or later-loading masters, and plugins missing from plugins.txt
  overrides      list files of a mod that higher-priority enabled mods override (stale overlays after an update)
  zhtw-check     report interface translation strings still in English, with Simplified-only characters or Mainland terms
  zhtw-queue     export untranslated strings as a queue; import validated translations into the translation mod
  zhtw-translate translate a queue with a local OpenAI-compatible model (loopback only) or, when the owner chose it, the
                 official Claude Code CLI on the owner's subscription or the official Gemini CLI on the owner's Google
                 account; output is validated
  gemini-status  prepare the toolkit's own Gemini CLI home and report what translation still needs; sends nothing
  gemini-signin  for the owner in a Command Prompt: start the Gemini CLI once to sign the toolkit's home in
  retranslate    rebuild a translated plugin from the updated original, copying only its text fields
  overlay-sync   hide, retranslate or merge translation-overlay files that shadow an updated mod
  activate       add plugins to plugins.txt and loadorder.txt as active (LOD plugins stay last)
  set-state      enable or disable mods in profile modlist.txt files
  probe-profile  copy a profile and enable one variant of every disabled SKSE-DLL mod for a load probe
  generate       rerun Pandora or PGPatcher (rules.generators) through MO2, verify the output, roll back on failure
  qa-verdict     judge one observed launch (result.json), its pilot runs and frame times: PASS, FAIL, DEFER or NEEDS_HUMAN
  crash-triage   name the first non-system module of a crash log's call stack and the mod that provides it
  ini-effective  the value the game sees for an INI key (VFS winner, overlay beats base), optionally checked against a log
  stray-saves    move files a QA run wrote into the formal save roots, only when named after one of the run's saves
  profile-sync   copy the QA profile's lists to the formal profile, bound to a QA PASS verdict on exactly those lists
  cleanup-mods   delete replaced old mod folders that no profile enables and no executable uses, after a profile-sync PASS
  update-cycle   run every update stage in rules.update_cycle order with gating, rollback on FAIL and resume
  catalog-export write the profile's modlist as a reproducible catalog (order, kind, Nexus ids, archive, plugins)
  catalog-enrich resolve each Nexus entry's installed file and its 1K/2K/4K variants through the public API
  plan-modlist   plan a download list that rebuilds the catalog for the detected hardware tier
  plan-new-modlist choose a new modlist from a reviewed candidate catalogue, a request and hardware budgets; writes only the
                 plan, which authorizes no download or install
  acquire-new-modlist re-verify a new-modlist plan against its exact inputs, then check or (--execute) fetch its archives
                 into an owned cache, each bound to its expected SHA256; installs nothing
  install-new-modlist re-verify a COMPLETE acquisition, its plan and every archive, then check or (--execute) install it into
                 new plan-scoped mod folders and a new disposable trial profile; runs nothing else
  audit-new-trial read-only audit of one install receipt: its journal binding, the installed bytes, the trial profile as it
                 is now and loose-file overlaps by MO2 priority; writes only the report and authorizes nothing
  hardware       detect GPU/VRAM, CPU, RAM, display and free disk space, and derive the planning tier and frame cap
  settings-check compare effective SSE Display Tweaks values with the hardware; --apply writes them only when the owner has none
  status         at most 2 KB of JSON: guarded processes, list hashes, the open cycle, the last verdict, helpers
  next           print the one next command of an update cycle, or its open human actions
  snapshot       copy profile lists (and optionally ModOrganizer.ini or mod files) with a SHA256 manifest
  restore        verify a snapshot against its manifest, then write it back and re-hash the destinations

MO2, the game and the generators must not be running for commands that write profiles or mods.

--report FILE writes a modops.stage-report.v1 JSON report. Exit codes: 0 PASS or SKIPPED, 1 FAIL,
2 usage error, 3 NEEDS_HUMAN, 4 DEFER, 5 ROLLBACK_FAILED.
"""
from __future__ import annotations

import argparse
import collections
import configparser
import csv
import datetime
import fnmatch
import functools
import hashlib
import http.client
import io
import ipaddress
import json
import math
import os
import queue
import re
import shutil
import socket
import ssl
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
import xml.parsers.expat
import zlib
from pathlib import Path, PureWindowsPath

LOCAL_SETTINGS = Path(os.environ.get("MODOPS_LOCAL_SETTINGS") or Path(__file__).resolve().parents[1] / "config" / "local-settings.json")


class MissingSetting(os.PathLike):
    """A machine path nobody configured. Harmless until a command uses it; then Path()/str() stop with SETTING_MISSING."""

    def __init__(self, env: str, key: str):
        self.env, self.key = env, key

    def _fail(self):
        raise ModopsError("SETTING_MISSING", f"set {self.env} or \"{self.key}\" in {LOCAL_SETTINGS} (see config/local-settings.example.json)")

    def __fspath__(self):
        self._fail()

    def __str__(self):
        self._fail()

    def __repr__(self):
        return f"MissingSetting({self.env})"


def local_setting(env: str, key: str):
    """A machine path: the environment variable, else config/local-settings.json (untracked), else MissingSetting. A
    settings file that is not a JSON object of strings stops the program (fail closed)."""
    if os.environ.get(env):
        return os.environ[env]
    if LOCAL_SETTINGS.is_file():
        try:
            data = json.loads(LOCAL_SETTINGS.read_bytes().decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            sys.exit(f"{LOCAL_SETTINGS}: not valid JSON: {exc}")
        if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
            sys.exit(f"{LOCAL_SETTINGS}: must be a JSON object of strings")
        if data.get(key):
            return data[key]
    return MissingSetting(env, key)


DEFAULT_MO2 = local_setting("MODOPS_MO2_ROOT", "mo2_root")
SEVEN_ZIP = os.environ.get("MODOPS_7Z") or str(Path(os.environ.get("ProgramFiles", "")) / "7-Zip" / "7z.exe")
WINDOWS_DIR = Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot", ""))
NEXUS_API = "https://api.nexusmods.com/v2/graphql"
NEXUS_GAME_ID = 1704  # skyrimspecialedition
AUTO_EVIDENCE = Path(os.environ.get("MODOPS_EVIDENCE") or Path(__file__).resolve().parents[1] / "private-evidence" / "auto")
FORMAL_BASELINE = Path(__file__).resolve().parents[1] / "private-evidence" / "project-final" / "runtime-preflight" / "FORMAL-SAVES.json"
RULES_FILE = os.environ.get("MODOPS_RULES", str(Path(__file__).resolve().parents[1] / "config" / "modops-rules.json"))


# ---------------------------------------------------------------- stage reports and errors

class ModopsError(Exception):
    """A refusal or failure with a stable code; main() maps `status` to the exit code."""

    def __init__(self, code: str, msg: str, status: str = "FAIL"):
        super().__init__(msg)
        self.code, self.status = code, status


EXIT_CODES = {"PASS": 0, "SKIPPED": 0, "FAIL": 1, "NEEDS_HUMAN": 3, "DEFER": 4, "ROLLBACK_FAILED": 5}


def utc_now() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class StageReport:
    """modops.stage-report.v1. The status is derived from the findings, never set by hand:
    a finding escalated to ROLLBACK_FAILED wins, then any error (FAIL), then a finding escalated to DEFER,
    then any human action (NEEDS_HUMAN), then an explicit skip (SKIPPED), otherwise PASS."""

    def __init__(self, stage: str):
        self.stage, self.started, self.finished = stage, utc_now(), None
        self.inputs, self.outputs, self.findings, self.human_actions, self.rollback = {}, {}, [], [], {}
        self.skipped = False
        self.sections = {}  # extra top-level report parts of one command (audit-new-trial: "audit"); empty for the others

    def add(self, code, severity="info", subject="", detail="", rule=None, escalate=None):
        if severity not in ("info", "warn", "error") or escalate not in (None, "DEFER", "ROLLBACK_FAILED"):
            raise ValueError(f"bad finding {code}: {severity}/{escalate}")
        finding = {"code": code, "severity": severity, "subject": subject, "detail": detail, "rule": rule}
        if escalate:
            finding["escalate"] = escalate
        self.findings.append(finding)
        return finding

    def human(self, code, text, url=None):
        self.human_actions.append({"code": code, "text": text} | ({"url": url} if url else {}))

    @staticmethod
    def _hash(table, path):
        path = Path(path)
        table[str(path)] = sha256_file(path) if path.is_file() else None

    def input(self, path):
        self._hash(self.inputs, path)

    def output(self, path):
        self._hash(self.outputs, path)

    @property
    def status(self) -> str:
        escalated = {f.get("escalate") for f in self.findings}
        if "ROLLBACK_FAILED" in escalated:
            return "ROLLBACK_FAILED"
        if any(f["severity"] == "error" for f in self.findings):
            return "FAIL"
        if "DEFER" in escalated:
            return "DEFER"
        if self.human_actions:
            return "NEEDS_HUMAN"
        return "SKIPPED" if self.skipped else "PASS"

    def record_error(self, exc: ModopsError):
        if exc.status == "NEEDS_HUMAN":
            self.human(exc.code, str(exc))
        elif exc.status == "DEFER":
            self.add(exc.code, "warn", detail=str(exc), escalate="DEFER")
        else:
            self.add(exc.code, "error", detail=str(exc), escalate="ROLLBACK_FAILED" if exc.status == "ROLLBACK_FAILED" else None)

    def to_json(self) -> dict:
        return {"schema": "modops.stage-report.v1", "stage": self.stage, "status": self.status, "started": self.started,
                "finished": self.finished or utc_now(), "inputs": self.inputs, "outputs": self.outputs, "findings": self.findings,
                "human_actions": self.human_actions, "rollback": self.rollback} | self.sections


_REPORTS: list[StageReport] = []


def report() -> StageReport:
    """The report of the running subcommand; library calls outside main() get a throwaway one."""
    return _REPORTS[-1] if _REPORTS else StageReport("adhoc")


def atomic_write(path: Path, data: bytes):
    """Write <file>.modops-tmp, then os.replace it over the file, so an interruption leaves the original intact."""
    path = Path(path)
    tmp = path.with_name(path.name + ".modops-tmp")
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    report().output(path)


def write_json(path, data):
    atomic_write(Path(path), (json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


# ---------------------------------------------------------------- owner rules (config/modops-rules.json)

def name_pattern(pattern: str) -> re.Pattern:
    """A rules name pattern: a case-insensitive glob, or a regular expression when prefixed with 're:'."""
    return re.compile(pattern[3:] if pattern.startswith("re:") else fnmatch.translate(pattern), re.I)


def name_matches(name: str, patterns) -> bool:
    return any(name_pattern(p).fullmatch(name) for p in patterns)


def _globs(value, key):
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ModopsError("RULES_INVALID", f"rules: {key} must be a list of non-empty strings")
    for v in value:
        try:
            name_pattern(v)
        except re.error as exc:
            raise ModopsError("RULES_INVALID", f"rules: {key}: bad pattern {v!r}: {exc}") from None
    return value


def _text(value, key):
    if not isinstance(value, str) or not value:
        raise ModopsError("RULES_INVALID", f"rules: {key} must be a non-empty string")
    return value


def _fomod_preferences(value, key):
    if not isinstance(value, list):
        raise ModopsError("RULES_INVALID", f"rules: {key} must be a list")
    for item in value:
        if not isinstance(item, dict) or set(item) != {"mod_glob", "group", "option_substring"}:
            raise ModopsError("RULES_INVALID", f"rules: {key} entries need exactly mod_glob, group, option_substring: {item}")
        _globs([item["mod_glob"]], key)
        _text(item["group"], key)
        if item["option_substring"] is not None:  # null: take nothing from this group
            _text(item["option_substring"], key)
    return value


def _fomod_choices(value, key):
    if not isinstance(value, dict):
        raise ModopsError("RULES_INVALID", f"rules: {key} must be an object")
    for ident, picks in value.items():
        if not re.fullmatch(r"\d+:\d+", ident):
            raise ModopsError("RULES_INVALID", f"rules: {key} keys are '<mod id>:<file id>', not {ident!r}")
        if not isinstance(picks, list) or not all(isinstance(x, str) and x.count(" / ") >= 2 for x in picks):
            raise ModopsError("RULES_INVALID", f"rules: {key}[{ident}] must list 'Step / Group / Option' strings")
    return value


def _post_install(value, key):
    if not isinstance(value, dict) or set(value) - {"delete_archive", "clear_paths"}:
        raise ModopsError("RULES_INVALID", f"rules: {key} takes only delete_archive and clear_paths")
    if not isinstance(value.get("delete_archive", False), bool) or not isinstance(value.get("clear_paths", []), list):
        raise ModopsError("RULES_INVALID", f"rules: {key}: delete_archive is true/false and clear_paths a list")
    for item in value.get("clear_paths", []):
        if not isinstance(item, dict) or set(item) != {"mod_glob", "path"} or not isinstance(item["path"], str):
            raise ModopsError("RULES_INVALID", f"rules: {key}.clear_paths entries need exactly mod_glob and path: {item}")
        _globs([item["mod_glob"]], key)
        try:
            rel = safe_rel(item["path"])
        except ModopsError as exc:
            raise ModopsError("RULES_INVALID", f"rules: {key}: {exc}") from None
        # Generated caches live in overwrite/; a typo such as "mods" or "profiles" must never become a delete of the instance.
        if not rel.lower().startswith("overwrite/"):
            raise ModopsError("RULES_INVALID", f"rules: {key}.clear_paths may only name folders inside overwrite/: {item['path']}")
    return value


def _keep_disabled(value, key):
    if not isinstance(value, list):
        raise ModopsError("RULES_INVALID", f"rules: {key} must be a list")
    for item in value:
        if (not isinstance(item, dict) or set(item) - {"mod_glob", "dll", "reason", "evidence"}
                or ("mod_glob" in item) == ("dll" in item)):
            raise ModopsError("RULES_INVALID", f"rules: {key} entries need one of mod_glob or dll, a reason and an optional evidence: {item}")
        _globs([item.get("mod_glob") or item.get("dll")], key)
        if "dll" in item and re.search(r"[\\/]", item["dll"]):
            raise ModopsError("RULES_INVALID", f"rules: {key}: dll is a file name, not a path: {item['dll']}")
        _text(item.get("reason"), key)
        if "evidence" in item:
            _text(item["evidence"], key)
    return value


def _executables(value, key):
    if not isinstance(value, dict):
        raise ModopsError("RULES_INVALID", f"rules: {key} must be an object of executable title -> arguments template")
    for title, template in value.items():
        _globs([title], key)
        if not isinstance(template, str):
            raise ModopsError("RULES_INVALID", f"rules: {key}[{title}] must be a string")
    return value


def _replacements(value, key):
    if not isinstance(value, list):
        raise ModopsError("RULES_INVALID", f"rules: {key} must be a list")
    for item in value:
        if not isinstance(item, dict) or set(item) != {"old_glob", "new_glob", "relation"} or item["relation"] not in ("same", "different"):
            raise ModopsError("RULES_INVALID", f"rules: {key} entries need exactly old_glob, new_glob and relation same|different: {item}")
        _globs([item["old_glob"], item["new_glob"]], key)
    return value


def _key_rules(value, key):
    if not isinstance(value, list):
        raise ModopsError("RULES_INVALID", f"rules: {key} must be a list")
    for item in value:
        if not isinstance(item, dict) or set(item) != {"mod_glob", "file_glob", "keys"}:
            raise ModopsError("RULES_INVALID", f"rules: {key} entries need exactly mod_glob, file_glob and keys: {item}")
        _globs([item["mod_glob"], item["file_glob"]], key)
        _globs(item["keys"], key)
    return value


def _glossary(value, key):
    if not isinstance(value, dict) or not all(isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip() for k, v in value.items()):
        raise ModopsError("RULES_INVALID", f"rules: {key} must map English terms to non-empty zh-TW terms")
    return value


def _term_map(value, key):
    # A Taiwan term must not contain its Mainland term, or a fixed string would still fail the check.
    if not isinstance(value, dict) or not all(isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip() and k not in v
                                              for k, v in value.items()):
        raise ModopsError("RULES_INVALID", f"rules: {key} must map Mainland terms to different zh-TW terms that do not contain them")
    return value


def _phrases(value, key):
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ModopsError("RULES_INVALID", f"rules: {key} must be a list of non-empty phrases")
    return value


def _regexes(value, key):
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ModopsError("RULES_INVALID", f"rules: {key} must be a list of regular expressions")
    for v in value:
        try:
            re.compile(v)
        except re.error as exc:
            raise ModopsError("RULES_INVALID", f"rules: {key}: bad regular expression {v!r}: {exc}") from None
    return value


GENERATOR_REQUIRED = {"executable", "output_mod", "log", "timeout_s", "verify", "triggers"}
GENERATOR_OPTIONAL = {"args", "disable_during_run", "deactivate_plugins", "done_pattern", "close_on_done", "success_dialog", "ignore_dialog", "tool_image"}


def _generators(value, key):
    if not isinstance(value, dict):
        raise ModopsError("RULES_INVALID", f"rules: {key} must be an object of generator name -> settings")
    for name, gen in value.items():
        where = f"{key}.{name}"
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name) or not isinstance(gen, dict):
            raise ModopsError("RULES_INVALID", f"rules: {where}: lower-case name and an object required")
        if GENERATOR_REQUIRED - set(gen) or set(gen) - GENERATOR_REQUIRED - GENERATOR_OPTIONAL:
            raise ModopsError("RULES_INVALID", f"rules: {where} needs {sorted(GENERATOR_REQUIRED)} and may add {sorted(GENERATOR_OPTIONAL)}")
        for k in ("executable", "output_mod", "log"):
            _text(gen[k], where + "." + k)
        check_mod_name(gen["output_mod"])
        if gen["verify"] not in ("pandora_log", "pg_plugins"):
            raise ModopsError("RULES_INVALID", f"rules: {where}.verify is pandora_log or pg_plugins")
        if not isinstance(gen["timeout_s"], int) or isinstance(gen["timeout_s"], bool) or gen["timeout_s"] <= 0:
            raise ModopsError("RULES_INVALID", f"rules: {where}.timeout_s must be a positive integer")
        if not isinstance(gen.get("close_on_done", False), bool) or not isinstance(gen.get("args", ""), str):
            raise ModopsError("RULES_INVALID", f"rules: {where}: close_on_done is true/false and args a string")
        if gen.get("close_on_done") and not gen.get("done_pattern"):
            raise ModopsError("RULES_INVALID", f"rules: {where}: close_on_done needs a done_pattern")
        for k in ("disable_during_run", "deactivate_plugins"):
            _globs(gen.get(k, []), where + "." + k)
        _regexes(gen.get("success_dialog", []), where + ".success_dialog")
        _regexes(gen.get("ignore_dialog", []), where + ".ignore_dialog")
        if "done_pattern" in gen:
            _regexes([gen["done_pattern"]], where + ".done_pattern")
        if "tool_image" in gen:
            _text(gen["tool_image"], where + ".tool_image")
        if not isinstance(gen["triggers"], list) or not gen["triggers"] or not all(isinstance(t, str) and t for t in gen["triggers"]):
            raise ModopsError("RULES_INVALID", f"rules: {where}.triggers must be a non-empty list of path globs")
        for t in gen["triggers"]:
            try:
                path_glob(t)
            except re.error as exc:
                raise ModopsError("RULES_INVALID", f"rules: {where}.triggers: {exc}") from None
    return value


def _performance(value, key):
    """{"min_ratio": 0 < r <= 1, "baseline": {scene: {"one_percent_low_fps": number, "frames_over_50ms": count}}}."""
    if not isinstance(value, dict) or set(value) - {"min_ratio", "baseline"}:
        raise ModopsError("RULES_INVALID", f"rules: {key} takes only min_ratio and baseline")
    ratio = value.get("min_ratio", 0.9)
    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not 0 < ratio <= 1:
        raise ModopsError("RULES_INVALID", f"rules: {key}.min_ratio must be a number in (0, 1]")
    baseline = value.get("baseline", {})
    if not isinstance(baseline, dict):
        raise ModopsError("RULES_INVALID", f"rules: {key}.baseline must be an object of scene -> numbers")
    for scene, nums in baseline.items():
        if not isinstance(nums, dict) or not nums or set(nums) - {"one_percent_low_fps", "frames_over_50ms"}:
            raise ModopsError("RULES_INVALID", f"rules: {key}.baseline.{scene} takes one_percent_low_fps and frames_over_50ms")
        for k, v in nums.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 or (k == "frames_over_50ms" and not isinstance(v, int)):
                raise ModopsError("RULES_INVALID", f"rules: {key}.baseline.{scene}.{k} must be a non-negative number")
    return value


CYCLE_STAGES = ("preflight", "snapshot", "install-list", "reconcile", "carry-over", "config-merge", "overlay-sync", "zhtw",
                "generate-pandora", "generate-pgpatcher", "runtime", "profile-sync", "cleanup-mods")
RUNTIME_STAGES = ("runtime", "profile-sync", "cleanup-mods")


def _update_cycle(value, key):
    """The stage order: preflight first, the runtime stages last and in order, each stage at most once."""
    if (not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value) or len(set(value)) != len(value)
            or value[0] != "preflight"):
        raise ModopsError("RULES_INVALID", f"rules: {key} must be a list of distinct stages starting with preflight")
    for v in value:
        if (v not in CYCLE_STAGES and not re.fullmatch(r"generate-[a-z0-9][a-z0-9_-]*", v)):
            raise ModopsError("RULES_INVALID", f"rules: {key}: unknown stage {v!r}; known: {list(CYCLE_STAGES)} or generate-<name>")
    tail = [v for v in value if v in RUNTIME_STAGES]
    if value[len(value) - len(tail):] != tail or tail != list(RUNTIME_STAGES[:len(tail)]):
        raise ModopsError("RULES_INVALID", f"rules: {key}: runtime, profile-sync and cleanup-mods come last, in that order, each needing the one before")
    return value


RULES_SCHEMA = {"schema": lambda v, k: v, "translation_overlays": _globs, "translation_mod": _text, "lod_last": _globs,
                "fomod_preferences": _fomod_preferences, "fomod_choices": _fomod_choices, "post_install": _post_install,
                "keep_disabled": _keep_disabled, "executables": _executables, "replacements": _replacements, "never_carry": _globs,
                "owner_wins": _key_rules, "preserve_keys": _key_rules, "new_wins": _key_rules, "glossary": _glossary, "untranslatable": _regexes,
                "zhtw_terms": _term_map, "zhtw_terms_ok": _phrases, "generators": _generators, "known_rejected": _globs, "performance": _performance,
                "formal_only": _globs, "never_delete": _globs, "update_cycle": _update_cycle, "qa_profile": _text,
                "formal_profile": _text}
RULES_DEFAULTS = {"translation_overlays": [], "translation_mod": "", "lod_last": ["DynDOLOD.esp", "Occlusion.esp"],
                  "fomod_preferences": [], "fomod_choices": {}, "post_install": {}, "keep_disabled": [], "executables": {},
                  "replacements": [], "never_carry": [], "owner_wins": [], "preserve_keys": [], "new_wins": [], "glossary": {},
                  "untranslatable": [], "zhtw_terms": {}, "zhtw_terms_ok": [], "generators": {}, "known_rejected": [], "performance": {}, "formal_only": [],
                  "never_delete": [], "update_cycle": list(CYCLE_STAGES), "qa_profile": "", "formal_profile": ""}


def load_rules(path=None) -> dict:
    """Owner decisions as data (mod names and globs only). Unknown keys, bad types or bad patterns fail closed.

    Only the default tracked file may be absent (defaults apply); a file named by --rules or MODOPS_RULES must exist.
    """
    explicit = path or os.environ.get("MODOPS_RULES")
    path = Path(explicit or RULES_FILE)
    if not path.is_file():
        if explicit:
            raise ModopsError("RULES_MISSING", f"rules file not found: {path}")
        return dict(RULES_DEFAULTS)
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ModopsError("RULES_INVALID", f"rules: {path.name}: {exc}") from None
    if not isinstance(data, dict) or data.get("schema") != "modops.rules.v1":
        raise ModopsError("RULES_INVALID", f"rules: {path.name}: schema must be modops.rules.v1")
    unknown = sorted(set(data) - set(RULES_SCHEMA))
    if unknown:
        raise ModopsError("RULES_INVALID", f"rules: unknown keys {unknown}")
    rules = dict(RULES_DEFAULTS)
    for key, value in data.items():
        rules[key] = RULES_SCHEMA[key](value, key)
    report().input(path)
    return rules


def exe_version(major, minor, build, sub=0):
    return (major << 24) | (minor << 16) | (build << 4) | sub


def version_text(v):
    return f"{v >> 24}.{(v >> 16) & 0xFF}.{(v >> 4) & 0xFFF}" if v else ""


RUNTIME_1_7_104 = exe_version(1, 7, 104)
RUNTIME_1_6_629 = exe_version(1, 6, 629)
SKSE_2_3_1 = exe_version(2, 3, 1)

# SKSEPluginVersionData flags (skse64/PluginAPI.h)
AL_POST_AE, SIGNATURES, STRUCTS_POST_629 = 1 << 0, 1 << 1, 1 << 2
EX_NO_STRUCT_USE, EX_ADDRESS_LIBRARY_V5 = 1 << 0, 1 << 1
# SKSE 2.3.1 rejects Address Library plugins without the V5 flag that were built in this window (PluginManager.cpp).
OLD_BUILD_WINDOW = (520128000, 1748217600)


# ---------------------------------------------------------------- PE parsing

class PEFile:
    """Minimal PE32/PE32+ reader: build timestamp, sections and named exports."""

    def __init__(self, data: bytes):
        if data[:2] != b"MZ":
            raise ValueError("not an MZ executable")
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            raise ValueError("missing PE signature")
        self.data = data
        _, nsections, self.timestamp = struct.unpack_from("<HHI", data, pe + 4)
        opt_size = struct.unpack_from("<H", data, pe + 20)[0]
        opt = pe + 24
        magic = struct.unpack_from("<H", data, opt)[0]
        dirs = opt + (112 if magic == 0x20B else 96)
        self.export_rva, self.export_size = struct.unpack_from("<II", data, dirs)
        self.sections = []
        sec = opt + opt_size
        for i in range(nsections):
            vsize, vaddr, rawsize, rawptr = struct.unpack_from("<IIII", data, sec + i * 40 + 8)
            self.sections.append((vaddr, max(vsize, rawsize), rawptr))

    def offset(self, rva: int) -> int:
        for vaddr, size, rawptr in self.sections:
            if vaddr <= rva < vaddr + size:
                return rawptr + rva - vaddr
        raise ValueError(f"RVA {rva:#x} outside sections")

    def exports(self) -> dict[str, int]:
        if not self.export_rva:
            return {}
        d = self.data
        base = self.offset(self.export_rva)
        nfuncs, nnames, afuncs, anames, aords = struct.unpack_from("<IIIII", d, base + 20)
        out = {}
        for i in range(nnames):
            name_rva = struct.unpack_from("<I", d, self.offset(anames) + 4 * i)[0]
            ordinal = struct.unpack_from("<H", d, self.offset(aords) + 2 * i)[0]
            func_rva = struct.unpack_from("<I", d, self.offset(afuncs) + 4 * ordinal)[0]
            start = self.offset(name_rva)
            out[d[start:d.index(b"\0", start)].decode("latin1")] = func_rva
        return out


def skse_plugin_info(path: Path) -> dict:
    """SKSEPlugin_Version data plus the verdict SKSE 2.3.1 would give on Skyrim 1.7.104."""
    info = {"file": path.name, "bytes": path.stat().st_size}
    try:
        pe = PEFile(path.read_bytes())
        exports = pe.exports()
    except (ValueError, struct.error) as exc:
        return info | {"verdict": "NOT_A_PLUGIN", "detail": str(exc)}
    info["build_time"] = datetime.datetime.fromtimestamp(pe.timestamp, datetime.UTC).isoformat()
    if "SKSEPlugin_Version" not in exports:
        verdict = "LEGACY_SE_ONLY" if "SKSEPlugin_Query" in exports else "NOT_A_PLUGIN"
        return info | {"verdict": verdict}
    raw = pe.data[pe.offset(exports["SKSEPlugin_Version"]):][:848]
    data_version, plugin_version = struct.unpack_from("<II", raw, 0)
    ind_ex, ind = struct.unpack_from("<II", raw, 772)
    compat = [v for v in struct.unpack_from("<16I", raw, 780)]
    se_required = struct.unpack_from("<I", raw, 844)[0]
    info.update({
        "name": raw[8:264].split(b"\0")[0].decode("utf-8", "replace"),
        "author": raw[264:520].split(b"\0")[0].decode("utf-8", "replace"),
        "plugin_version": ".".join(str(x) for x in (plugin_version >> 24, (plugin_version >> 16) & 0xFF, (plugin_version >> 4) & 0xFFF, plugin_version & 0xF)),
        "flags": {"address_library": bool(ind & AL_POST_AE), "signatures": bool(ind & SIGNATURES), "structs_post_629": bool(ind & STRUCTS_POST_629),
                  "no_struct_use": bool(ind_ex & EX_NO_STRUCT_USE), "address_library_v5": bool(ind_ex & EX_ADDRESS_LIBRARY_V5)},
        "compatible_versions": [version_text(v) for v in compat if v],
    })
    info["verdict"], info["detail"] = skse_verdict(ind, ind_ex, compat, se_required, pe.timestamp)
    return info


def skse_verdict(ind, ind_ex, compat, se_required, build_time, runtime=RUNTIME_1_7_104):
    """Mirror of SKSE 2.3.1 PluginManager::CheckPluginCompatibility for the version checks."""
    if ind & ~(AL_POST_AE | SIGNATURES | STRUCTS_POST_629):
        return "REJECT", "disabled, unsupported version independence method"
    independent = bool(ind & (AL_POST_AE | SIGNATURES))
    error = "disabled, incompatible with current version of the game"
    if ind & AL_POST_AE and not ind_ex & EX_ADDRESS_LIBRARY_V5 and OLD_BUILD_WINDOW[0] <= build_time < OLD_BUILD_WINDOW[1]:
        error, independent = "must be recompiled for new address library", False
    if independent and runtime >= RUNTIME_1_6_629 and not ind & STRUCTS_POST_629 and not ind_ex & EX_NO_STRUCT_USE:
        return "REJECT", "disabled, only compatible with versions earlier than 1.6.629"
    if not independent:
        listed = []
        for v in compat:
            if not v:
                break
            listed.append(v)
        if runtime not in listed:
            return "REJECT", error
        return "LOADS_LISTED", "runtime listed explicitly"
    if se_required > SKSE_2_3_1:
        return "REJECT", "disabled, requires newer script extender"
    if ind & AL_POST_AE and not ind_ex & EX_ADDRESS_LIBRARY_V5:
        return "LOADS_UNVERIFIED", "passes the loader; built after 2025-05-26 without the V5 flag, so its Address Library reader may still fail at startup"
    return "LOADS", "version independent"


# ---------------------------------------------------------------- MO2 helpers

# Processes that read or write the MO2 instance, its profiles or the game's Data view.
GUARDED_TOOLS = ("ModOrganizer.exe", "SkyrimSE.exe", "skse64_loader.exe", "Pandora Behaviour Engine+.exe", "PGPatcher.exe",
                 "SSEEdit*.exe", "DynDOLOD*.exe", "TexGen*.exe")


def tasklist_csv() -> str:
    """One `tasklist /FO CSV /NH` call (tests replace this function)."""
    try:
        return subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ModopsError("PROCESS_CHECK_FAILED", f"cannot list running processes: {exc}") from None


def running_tools(csv_text: str) -> list[str]:
    images = {row[0] for row in csv.reader(io.StringIO(csv_text)) if row}
    return sorted(i for i in images if any(fnmatch.fnmatch(i.lower(), pat.lower()) for pat in GUARDED_TOOLS))


def require_tools_closed():
    found = running_tools(tasklist_csv())
    if found:
        raise ModopsError("TOOLS_RUNNING", f"close these first: {', '.join(found)}")


def read_modlist(profile_dir: Path):
    path = profile_dir / "modlist.txt"
    text = path.read_bytes().decode("utf-8")  # bytes, so the file's own newline style is detected and kept
    newline = "\r\n" if "\r\n" in text else "\n"
    return path, text.split(newline), newline


def write_modlist(path: Path, lines, newline):
    atomic_write(path, newline.join(lines).encode("utf-8"))


def states_from_lines(lines) -> dict[str, bool]:
    return {l[1:]: l[0] == "+" for l in lines if l[:1] in ("+", "-") and not l.endswith("_separator")}


def mod_states(profile_dir: Path) -> dict[str, bool]:
    _, lines, _ = read_modlist(profile_dir)
    return states_from_lines(lines)


def lookup_ci(names, name):
    """The spelling of `name` among `names` (mod folder names are case-insensitive on Windows), or None."""
    return next((n for n in names if n.lower() == name.lower()), None) if name else None


def root_plugins(mod_dir: Path) -> list[str]:
    return sorted(f.name for f in mod_dir.iterdir() if f.is_file() and f.suffix.lower() in (".esp", ".esm", ".esl")) if mod_dir.is_dir() else []


def read_meta(mod_dir: Path) -> dict:
    meta = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        meta.read(mod_dir / "meta.ini", encoding="utf-8-sig")  # MO2 and some tools write a BOM
    except (configparser.Error, UnicodeDecodeError):
        return {}
    return dict(meta["General"]) if meta.has_section("General") else {}


def skse_dlls(mod_dir: Path):
    for root, _, files in os.walk(mod_dir):
        r = Path(root)
        if r.name.lower() == "plugins" and r.parent.name.lower() == "skse":
            yield from (r / f for f in sorted(files) if f.lower().endswith(".dll"))


# ---------------------------------------------------------------- enabled state of new and replacing mods

LOADING = ("LOADS", "LOADS_LISTED", "LOADS_UNVERIFIED")
REFUSED = ("REJECT", "LEGACY_SE_ONLY")


def keep_disabled_hit(mo2: Path, mod: str, rules: dict) -> dict | None:
    """The rules.keep_disabled entry that names this mod, or one of its SKSE DLLs, or None."""
    dlls = None
    for rule in rules.get("keep_disabled", []):
        if "mod_glob" in rule:
            if name_matches(mod, [rule["mod_glob"]]):
                return rule
            continue
        if dlls is None:
            dlls = [p.name for p in skse_dlls(mo2 / "mods" / mod)] if (mo2 / "mods" / mod).is_dir() else []
        if any(name_matches(d, [rule["dll"]]) for d in dlls):
            return rule
    return None


def held_mod(mod: str, rules: dict) -> dict | None:
    """The rules.keep_disabled mod_glob entry that holds this mod itself, or None. The owner held the mod, so its updates
    stay out of download lists and install-list; a DLL rule does not hold the mod's updates (a new build may fix it)."""
    return next((r for r in rules.get("keep_disabled", []) if "mod_glob" in r and name_matches(mod, [r["mod_glob"]])), None)


def dll_verdicts(mod_dir: Path, scan: dict | None = None) -> list[str]:
    """Predicted loader verdicts of a mod's SKSE plugins (helper DLLs that are not plugins are left out)."""
    if scan is not None and mod_dir.name in scan:
        return scan[mod_dir.name]
    if not mod_dir.is_dir():
        return []
    return [v for v in (skse_plugin_info(p)["verdict"] for p in skse_dlls(mod_dir)) if v != "NOT_A_PLUGIN"]


def decide_state(mo2: Path, rules: dict, new: str, old: str | None, ref_states: dict, entry_state: str = "inherit",
                 scan: dict | None = None) -> tuple[bool, str, str]:
    """(enabled, rule, detail) for a new or replacing mod in one profile, judged against that profile's reference list.

    First match wins: a rules.keep_disabled entry; an explicit entry state of disable; no old mod in the reference
    (the entry state, default enable) or an explicit enable; the old mod was enabled; the old mod was disabled only
    because SKSE refuses every one of its DLLs on this runtime while every new DLL loads; otherwise the old mod's
    disabled state is kept (OLD_DISABLED_KEPT, non-blocking).
    """
    hit = keep_disabled_hit(mo2, new, rules)
    if hit:
        return False, "KEEP_DISABLED", hit["reason"]
    if entry_state == "disable":
        return False, "ENTRY_STATE", "the entry asks for disable"
    ref_old = lookup_ci(ref_states, old)
    if ref_old is None or entry_state == "enable":
        return True, "ENTRY_STATE", "no old mod in the reference" if ref_old is None else "the entry asks for enable"
    if ref_states[ref_old]:
        return True, "OLD_ENABLED", f"{ref_old} was enabled"
    old_dir = mo2 / "mods" / (lookup_ci([d.name for d in (mo2 / "mods").iterdir()], ref_old) or ref_old)
    old_v, new_v = dll_verdicts(old_dir), dll_verdicts(mo2 / "mods" / new, scan)
    if old_v and all(v in REFUSED for v in old_v) and new_v and all(v in LOADING for v in new_v):
        return True, "DISABLED_ONLY_FOR_RUNTIME", f"{ref_old} was disabled because SKSE refuses it ({', '.join(old_v)}); the new DLLs load"
    return False, "OLD_DISABLED_KEPT", f"{ref_old} was disabled with no recorded runtime reason; the new version stays disabled"


def note_state(mod: str, profile: str, enabled: bool, rule: str, detail: str):
    report().add(rule if rule != "ENTRY_STATE" else "STATE_FROM_ENTRY", "warn" if rule == "OLD_DISABLED_KEPT" else "info",
                 f"{profile}/{mod}", f"{'enable' if enabled else 'disable'}: {detail}", rule=rule)


# ---------------------------------------------------------------- skse-scan

def overridden_files(mo2: Path, profile: str) -> dict[tuple[str, str], str]:
    """(mod, lower-case relative path) -> the higher-priority enabled mod that wins that file in MO2's VFS."""
    _, lines, _ = read_modlist(mo2 / "profiles" / profile)
    winners, shadowed = {}, {}
    for line in lines:  # first entry has the highest priority
        if line[:1] not in ("+", "-") or line.endswith("_separator"):
            continue
        mod_dir = mo2 / "mods" / line[1:]
        for dll in skse_dlls(mod_dir) if mod_dir.is_dir() else []:
            rel = str(dll.relative_to(mod_dir)).lower()
            if rel in winners:
                shadowed[(line[1:], rel)] = winners[rel]
            elif line[0] == "+":
                winners[rel] = line[1:]
    return shadowed


def file_overrides(mo2: Path, profile: str, mod: str) -> dict[str, list[str]]:
    """Winning higher-priority enabled mod -> the loose files of `mod` it overrides (lower-case relative paths).

    A freshly updated mod whose scripts or translations are overridden by an older overlay shows a version mismatch
    in game (for example an MCM reporting the old script version next to the new DLL), so check this after updates.
    """
    _, lines, _ = read_modlist(mo2 / "profiles" / profile)
    names = [l[1:] for l in lines if l[:1] in ("+", "-") and not l.endswith("_separator")]
    if mod not in names:
        raise ModopsError("MOD_NOT_IN_MODLIST", f"{profile}: mod not in modlist: {mod}")
    target = mo2 / "mods" / mod
    mine = {str(p.relative_to(target)).lower() for p in target.rglob("*") if p.is_file() and p.name.lower() != "meta.ini"}
    result: dict[str, list[str]] = {}
    for line in lines[:lines.index(next(l for l in lines if l[1:] == mod))]:  # entries above = higher priority
        if not line.startswith("+") or line.endswith("_separator"):
            continue
        other = mo2 / "mods" / line[1:]
        if not other.is_dir():
            continue
        hits = sorted(rel for rel in (str(p.relative_to(other)).lower() for p in other.rglob("*") if p.is_file()) if rel in mine)
        for rel in hits:
            mine.discard(rel)
        if hits:
            result[line[1:]] = hits
    return result


def cmd_overrides(args):
    mo2 = Path(args.mo2)
    found = 0
    for mod in args.mods:
        for winner, files in file_overrides(mo2, args.profile, mod).items():
            found += len(files)
            report().add("OVERRIDDEN_FILES", "error", mod, f"{len(files)} files won by {winner}")
            print(f"{mod}: {len(files)} files won by {winner}")
            for rel in files[:args.show]:
                print(f"    {rel}")
            if len(files) > args.show:
                print(f"    ... {len(files) - args.show} more")
    print(f"{found} overridden files")
    return 1 if found else 0


def cmd_skse_scan(args):
    mo2 = Path(args.mo2)
    states = mod_states(mo2 / "profiles" / args.profile) if args.profile else {}
    shadowed = overridden_files(mo2, args.profile) if args.profile else {}
    rows = []
    for mod_dir in sorted((mo2 / "mods").iterdir()):
        if not mod_dir.is_dir():
            continue
        dlls = list(skse_dlls(mod_dir))
        if not dlls:
            continue
        meta = read_meta(mod_dir)
        rows.append({"mod": mod_dir.name, "enabled": states.get(mod_dir.name), "nexus_id": meta.get("modid"), "version": meta.get("version"),
                     "dlls": [skse_plugin_info(p) | {"rel": str(p.relative_to(mod_dir))} for p in dlls]})
        for d in rows[-1]["dlls"]:
            winner = shadowed.get((mod_dir.name, d["rel"].lower()))
            if winner and d["verdict"] != "NOT_A_PLUGIN":
                d["verdict"], d["detail"] = "OVERRIDDEN", f"file provided by higher-priority mod {winner}"
    if args.json:
        write_json(args.json, rows)
    counts = {}
    for r in rows:
        for d in r["dlls"]:
            if d["verdict"] == "NOT_A_PLUGIN":
                continue
            counts[d["verdict"]] = counts.get(d["verdict"], 0) + 1
            if d["verdict"] in ("REJECT", "LEGACY_SE_ONLY") and r["enabled"]:
                report().add("SKSE_" + d["verdict"], "warn", f"{r['mod']}/{d['rel']}", d.get("detail", ""))
            if args.only and d["verdict"] not in args.only:
                continue
            state = {True: "+", False: "-", None: " "}[r["enabled"]]
            print(f"{state} {d['verdict']:16} {r['mod'][:44]:44} {d['file'][:32]:32} {d.get('plugin_version', ''):12} {d.get('build_time', '')[:10]}")
    print(json.dumps(counts))


# ---------------------------------------------------------------- nexus-check

def nexus_query(query: str, variables: dict | None = None) -> dict:
    body = {"query": query} | ({"variables": variables} if variables else {})
    req = urllib.request.Request(NEXUS_API, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "User-Agent": "skyrim-modops/1"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = json.load(r)
            if body.get("errors") and not body.get("data"):
                raise RuntimeError(body["errors"])
            return body.get("data") or {}
        except Exception:  # transient network or rate limit
            if attempt == 3:
                raise
            time.sleep(3 + attempt * 5)
    return {}


NEXUS_V1 = "https://api.nexusmods.com/v1"
NEXUS_KEY_CREDENTIAL = "ModOrganizer2_APIKEY"  # where MO2 keeps the owner's personal Nexus API key


def nexus_api_key() -> str | None:
    """The owner's personal Nexus API key: NEXUS_API_KEY, else the one MO2 keeps in the Windows Credential Manager.
    None when neither exists or MODOPS_NO_NEXUS_KEY=1 (tests). It only authenticates read-only v1 requests and is never
    written to a report, log or error message."""
    if os.environ.get("MODOPS_NO_NEXUS_KEY") == "1":
        return None
    if os.environ.get("NEXUS_API_KEY", "").strip():
        return os.environ["NEXUS_API_KEY"].strip()
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
                    ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                    ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]
    advapi = ctypes.WinDLL("advapi32")
    advapi.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
    advapi.CredReadW.restype = wintypes.BOOL
    advapi.CredFree.argtypes = [ctypes.c_void_p]
    cred = ctypes.POINTER(CREDENTIAL)()
    if not advapi.CredReadW(NEXUS_KEY_CREDENTIAL, 1, 0, ctypes.byref(cred)):  # 1 = CRED_TYPE_GENERIC
        return None
    try:
        c = cred.contents
        key = bytes(c.CredentialBlob[:c.CredentialBlobSize]).decode("utf-16-le", "replace").strip()
    finally:
        advapi.CredFree(cred)
    return key if re.fullmatch(r"[\x21-\x7e]{16,512}", key) else None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # urllib forwards every header on redirects; a redirect ends the request instead of carrying the key


def nexus_v1(path: str, key: str):
    """GET one read-only Nexus v1 endpoint (path such as games/skyrimspecialedition/mods/1/files.json)."""
    req = urllib.request.Request(f"{NEXUS_V1}/{path}", headers={"apikey": key, "Accept": "application/json", "User-Agent": "skyrim-modops/1"})
    opener = urllib.request.build_opener(_NoRedirect)
    for attempt in range(3):
        try:
            with opener.open(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as exc:
            if exc.code != 429 and exc.code < 500 or attempt == 2:
                raise ModopsError("NEXUS_V1_HTTP", f"{path}: HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            if attempt == 2:
                raise ModopsError("NEXUS_V1_HTTP", f"{path}: {type(exc).__name__}") from None
        time.sleep(3 + attempt * 5)


RUNTIME_NOTE = re.compile(r"1\.7\.(99|1\d\d)|1\.7\.x|\b1\.7\b|1\.7\+", re.I)


def version_key(text):
    # Numbers sort above words at the same position, so "1.0" < "1.0.1" and "1.0b" < "1.0.1".
    return [(1, int(p), "") if p.isdigit() else (0, 0, p) for p in re.findall(r"\d+|[a-z]+", (text or "").lower())]


def cmd_nexus_check(args):
    mo2 = Path(args.mo2)
    states = mod_states(mo2 / "profiles" / args.profile) if args.profile else {}
    mods = []
    for mod_dir in sorted((mo2 / "mods").iterdir()):
        meta = read_meta(mod_dir) if mod_dir.is_dir() else {}
        mid = (meta.get("modid") or "").strip()
        if mid.isdigit() and int(mid) > 0 and (not args.enabled_only or states.get(mod_dir.name)):
            if args.dll_only and not any(skse_dlls(mod_dir)):
                continue
            mods.append((mod_dir.name, int(mid), meta.get("version", ""), (meta.get("fileid") or "").strip()))
    rows = []
    chains = {}  # Nexus v1 file_updates per mod id, fetched only for mods whose retired file has no clear successor
    for i in range(0, len(mods), 20):
        chunk = mods[i:i + 20]
        parts = [f"m{j}: modFiles(modId: {mid}, gameId: {NEXUS_GAME_ID}) {{ fileId name version date category description }}" for j, (_, mid, _, _) in enumerate(chunk)]
        data = nexus_query("query { " + " ".join(parts) + " }")
        for j, (name, mid, installed, fileid) in enumerate(chunk):
            every = data.get(f"m{j}") or []
            files = sorted((f for f in every if f["category"] in ("MAIN", "UPDATE", "OPTIONAL")), key=lambda f: f["date"])
            latest = files[-1] if files else None
            runtime_files = [f for f in files if RUNTIME_NOTE.search(f"{f['name']} {f['version']} {f.get('description') or ''}")]
            mine = next((f for f in every if str(f["fileId"]) == fileid), None) if fileid else None
            update, why = pick_update(every, fileid, installed, name)
            if why == "ambiguous" and mine:  # the installed file was retired: the author may have named its successor
                update, why = chained_update(mid, every, mine, chains, name) or (None, why)
            # The installed file's upload date decides; Nexus version fields are free text ("1" for content 1.5.4).
            if mine:
                newer, basis = bool(latest and latest["date"] > mine["date"]), "fileid"
            else:
                newer, basis = bool(latest and version_key(latest["version"]) > version_key(installed)), "version"
            rows.append({"mod": name, "enabled": states.get(name), "nexus_id": mid, "installed": installed, "installed_fileid": fileid or None, "basis": basis,
                         "latest": latest and {k: latest[k] for k in ("fileId", "name", "version", "category")} | {"date": datetime.date.fromtimestamp(latest["date"]).isoformat()},
                         "newer": newer and why != "current", "update": update and {k: update[k] for k in ("fileId", "name", "version", "category")}, "update_basis": why,
                         "runtime_17_files": [{"fileId": f["fileId"], "name": f["name"], "version": f["version"]} for f in runtime_files],
                         "url": f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}?tab=files"})
        time.sleep(0.5)
    if args.json:
        write_json(args.json, rows)
    if getattr(args, "list_out", None):
        rules = load_rules(getattr(args, "rules", None))
        held = [r for r in rows if r.get("update") and held_mod(r["mod"], rules)]
        for r in held:
            report().add("KEEP_DISABLED_HELD", "info", r["mod"], f"left out of the download list: {held_mod(r['mod'], rules)['reason']}",
                         rule="keep_disabled")
        items = update_list([r for r in rows if r not in held])
        atomic_write(Path(args.list_out), (json.dumps(items, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
        print(f"{args.list_out}: {len(items)} updates in the download list")
    for r in rows:
        if r["newer"] and not r["update"]:
            report().add("UPDATE_AMBIGUOUS", "warn", r["mod"], f"newer files exist but none is clearly the installed file's successor: {r['url']}")
        if r["newer"]:
            report().add("NEXUS_NEWER", "info", r["mod"], f"{r['installed']} -> {r['latest']['version']}")
        if args.newer_only and not r["newer"]:
            continue
        flag = "1.7" if r["runtime_17_files"] else "   "
        latest = r["latest"] or {}
        print(f"{'NEW' if r['newer'] else '   '} {flag} {r['mod'][:46]:46} {r['installed'][:12]:12} -> {latest.get('version', '')[:12]:12} {latest.get('date', '')} {r['url']}")
    print(f"{len(rows)} mods checked, {sum(r['newer'] for r in rows)} with newer files")


# ---------------------------------------------------------------- mod-check

# Nexus categories whose mods change how the game plays or moves; they are tried in a separate profile first.
TRIAL_CATEGORIES = ("overhaul", "combat", "animation", "gameplay", "race", "skills", "leveling", "magic")
NEXUS_MOD_URL = re.compile(r"nexusmods\.com/skyrimspecialedition/mods/(\d+)", re.I)
STALE_YEARS = 3
SKSE_NEXUS_ID = 30379  # the Nexus page of Skyrim Script Extender (SKSE64)


def nexus_mod_id(text: str) -> int:
    """The mod id in a Nexus URL or a bare id."""
    text = (text or "").strip()
    m = NEXUS_MOD_URL.search(text)
    value = m.group(1) if m else text
    if not value.isdigit() or int(value) <= 0:
        raise ModopsError("USAGE", f"{text!r}: give a Skyrim SE Nexus mod URL or its number")
    return int(value)


def installed_by_nexus_id(mo2: Path, profile: str) -> dict[int, list[tuple[str, bool]]]:
    """{Nexus mod id: [(mod folder, enabled in the profile)]} from the meta.ini files MO2 and modops write."""
    states = mod_states(mo2 / "profiles" / profile)
    found = collections.defaultdict(list)
    for mod_dir in sorted((mo2 / "mods").iterdir()) if (mo2 / "mods").is_dir() else []:
        mid = (read_meta(mod_dir).get("modid") or "").strip() if mod_dir.is_dir() else ""
        if mid.isdigit() and int(mid) > 0:
            found[int(mid)].append((mod_dir.name, bool(states.get(mod_dir.name))))
    return found


def mod_check(mo2: Path, profile: str, mid: int, rules: dict, now: float | None = None) -> dict:
    """Facts about installing Nexus mod `mid` into `profile` and the verdict they give. Read-only; every reason has a
    code and parameters, so a launcher can word it in its own language."""
    data = nexus_query(
        "query($id: ID!) { mod(modId: $id, gameId: %d) { modId name version author summary category status adultContent updatedAt "
        "modRequirements { nexusRequirements { nodes { modId modName url notes externalRequirement } } } } "
        "modFiles(modId: $id, gameId: %d) { fileId name version category date description } }" % (NEXUS_GAME_ID, NEXUS_GAME_ID),
        {"id": str(mid)})
    mod = data.get("mod")
    if not mod:
        raise ModopsError("NEXUS_NOT_FOUND", f"no Skyrim SE mod {mid} on Nexus")
    reasons = []

    def why(code, level, text, **params):
        reasons.append({"code": code, "level": level, "text": text, "params": params})

    name = mod.get("name") or f"Nexus {mid}"
    if mod.get("status") != "published":
        why("MOD_NOT_PUBLISHED", "block", f"the mod is {mod.get('status')} on Nexus", status=mod.get("status"))
    files = sorted(data.get("modFiles") or [], key=lambda f: f.get("date") or 0)
    main = [f for f in files if f.get("category") == "MAIN"]
    if not main:
        why("NO_MAIN_FILE", "block", "Nexus lists no main file")
    hold = held_mod(name, rules)
    if hold:
        why("HELD_BY_RULES", "block", f"rules.keep_disabled holds it: {hold['reason']}", reason=hold["reason"])
    installed = installed_by_nexus_id(mo2, profile)
    for folder, enabled in installed.get(mid, []):
        why("ALREADY_INSTALLED", "info", f"already installed as {folder} ({'enabled' if enabled else 'disabled'})", folder=folder, enabled=enabled)
    game = None if isinstance(GAME_DATA, MissingSetting) else Path(GAME_DATA).parent
    requirements, missing, disabled = [], [], []
    for req in ((mod.get("modRequirements") or {}).get("nexusRequirements") or {}).get("nodes") or []:
        rname, rid = req.get("modName") or "", req.get("modId")
        rid = int(rid) if str(rid or "").isdigit() else 0
        have = installed.get(rid, []) if rid else []
        # SKSE itself lives in the game folder, not in MO2, although Nexus also lists it as mod 30379; "SKSE Menu Framework"
        # and the like are ordinary mods.
        skse = rid == SKSE_NEXUS_ID or bool(re.match(r"\s*(skyrim script extender|skse64)\b", rname, re.I))
        if req.get("externalRequirement") or not rid or skse:
            ok = bool(skse and game and (game / "skse64_loader.exe").is_file())
            state = "present" if ok else "external"
            if ok:
                why("REQUIREMENT_EXTERNAL_PRESENT", "info", f"{rname}: installed in the game folder", name=rname)
            else:
                why("REQUIREMENT_EXTERNAL", "caution", f"{rname}: from outside Nexus; check it by hand", name=rname, url=req.get("url") or "")
        elif any(enabled for _, enabled in have):
            state = "enabled"
            why("REQUIREMENT_OK", "info", f"{rname}: installed and enabled", name=rname)
        elif have:
            state = "disabled"
            disabled.append(rid)
            why("REQUIREMENT_DISABLED", "caution", f"{rname}: installed as {have[0][0]} but disabled in {profile}", name=rname, folder=have[0][0])
        else:
            state = "missing"
            missing.append(rid)
            why("REQUIREMENT_MISSING", "caution", f"{rname}: not installed", name=rname, url=f"https://www.nexusmods.com/skyrimspecialedition/mods/{rid}")
        requirements.append({"name": rname, "mod_id": rid or None, "state": state, "notes": req.get("notes") or ""})
    noted = [f for f in files if f.get("category") in ("MAIN", "UPDATE", "OPTIONAL")
             and RUNTIME_NOTE.search(f"{f['name']} {f['version']} {f.get('description') or ''}")]
    skse_like = "skse" in f"{name} {mod.get('summary') or ''}".lower() or any("skse" in r["name"].lower() or r["mod_id"] == 32444 for r in requirements)
    if noted:
        why("RUNTIME_NOTE", "info", f"{noted[-1]['name']} names game 1.7", file=noted[-1]["name"])
    elif skse_like:
        why("NO_RUNTIME_NOTE", "caution", "an SKSE mod whose files name no 1.7 build; the installer's SKSE gate decides after download")
    updated = mod.get("updatedAt")
    try:
        age = ((now or time.time()) - datetime.datetime.fromisoformat(str(updated).replace("Z", "+00:00")).timestamp()) / (365.25 * 86400)
    except ValueError:
        age = None
    if age is not None and age > STALE_YEARS and skse_like:
        why("STALE", "caution", f"last updated {age:.1f} years ago", years=round(age, 1))
    if mod.get("adultContent"):
        why("ADULT", "info", "marked as adult content on Nexus")
    category = mod.get("category") or ""
    trial = any(word in category.lower() for word in TRIAL_CATEGORIES)
    if trial:
        why("TRIAL_CATEGORY", "info", f"category {category}: try it in a separate profile first", category=category)
    levels = {r["level"] for r in reasons}
    verdict = "BLOCKED" if "block" in levels else "CAUTION" if "caution" in levels else "OK"
    here = installed.get(mid, [])
    if verdict == "BLOCKED":
        recommendation = "none"
    elif missing or disabled:
        # Requirements are resolved first, each through its own check: bundling them cannot guarantee that a FOMOD sees
        # their plugins or that their own requirements are there, and a disabled one is as absent as a missing one
        # (review 2026-09-28). This comes before enabling or updating the mod itself.
        recommendation = "requirements_first"
    elif any(enabled for _, enabled in here):
        recommendation = "update"
    elif here:
        # in the MO2 instance (another profile installed it) but not active here: enabling it is the way in, not an update
        recommendation = "enable_in_profile"
    elif trial:
        recommendation = "trial_profile"
    else:
        recommendation = "install_qa"
    entries = []
    if recommendation in ("install_qa", "trial_profile") and main:
        f = main[-1]
        entries.append({"name": name, "version": str(f.get("version") or mod.get("version") or "1"), "mod_id": mid, "file_id": f["fileId"]})
        if len(main) > 1:
            why("SEVERAL_MAIN_FILES", "info", f"{len(main)} main files; the newest ({f['name']}) is proposed", file=f["name"], count=len(main))
    return {"schema": "modops.mod-check.v1", "profile": profile, "verdict": verdict, "recommendation": recommendation,
            "mod": {"mod_id": mid, "name": name, "version": mod.get("version"), "author": mod.get("author"), "category": category,
                    "summary": mod.get("summary"), "updated": updated, "url": f"https://www.nexusmods.com/skyrimspecialedition/mods/{mid}"},
            "requirements": requirements, "missing_requirement_ids": missing, "disabled_requirement_ids": disabled, "installed_as": [f for f, _ in here], "reasons": reasons,
            "list": entries}


def cmd_mod_check(args):
    """Whether a Nexus mod suits this modlist before it is installed: its requirements in the profile, game-version notes,
    the owner's rules, and whether it is there already. Read-only; with --list-out it also writes the download list that
    update-cycle installs from (the mod's newest main file)."""
    rules = load_rules(args.rules)
    profile = args.profile or rules["qa_profile"]
    if not profile:
        raise ModopsError("USAGE", "mod-check needs --profile or rules qa_profile")
    result = mod_check(Path(args.mo2), profile, nexus_mod_id(args.mod), rules)
    if args.json:
        write_json(args.json, result)
    if args.list_out:
        atomic_write(Path(args.list_out), (json.dumps(result["list"], ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    m = result["mod"]
    print(f"{m['name']} {m['version'] or ''} ({m['category']}) {m['url']}")
    for r in result["reasons"]:
        print(f"  [{r['level']}] {r['code']}: {r['text']}")
    print(f"VERDICT {result['verdict']}; recommendation {result['recommendation']}")
    report().add("MOD_CHECK", "info", m["name"], f"{result['verdict']} / {result['recommendation']}")



UPDATE_CATEGORIES = ("MAIN", "UPDATE", "OPTIONAL")


def file_line(name: str, version: str = "") -> str:
    """A Nexus file name without its version, so "Mod 1.2 4K" and "Mod v1.3 4K" share a line and "Mod 2K" does not.
    Only version-like numbers go (dotted, v-prefixed, or the file's own version field): plain numbers such as the
    "10" in "10 min. between saves" or the "2" in "Style 2" name a different product and stay."""
    words = {"1": "one", "2": "two", "4": "four", "8": "eight"}
    text = RESOLUTION.sub(lambda m: f" res{words[m.group(1)]} ", name.lower())
    text = re.sub(r"(?<![a-z0-9])v?\d+(?:\.\d+)+[a-z]?(?![a-z0-9])|(?<![a-z0-9])v\d+(?![a-z0-9])", " ", text)
    own = norm_version(version)
    tokens = []
    for t in re.sub(r"[^a-z0-9]+", " ", text).split():
        if t.isdigit():
            if t != own and t.lstrip("0") != own:
                tokens.append(t)
        else:
            t = re.sub(r"\d+", "", t)  # runtime tags such as ae1170 keep only their letters
            if t:
                tokens.append(t)
    return " ".join(tokens)


def line_match(folder: str, name: str, version: str = "") -> tuple[float, float]:
    """(share of the mod folder's words the file name covers, share of the file name's words that are the folder's).
    A folder word also counts when it appears inside the file name written without spaces ("LeveledList" in "Leveled List")."""
    want = [w for w in file_line(folder).split() if len(w) > 1]
    have = set(file_line(name, version).split())
    joined = "".join(file_line(name, version).split())
    if not want or not have:
        return 0.0, 0.0
    covered = sum(1 for w in want if w in have or w in joined)
    return covered / len(want), len(have & set(want)) / len(have)


def pick_update(every: list[dict], installed_fileid: str, installed_version: str, folder: str = "") -> tuple[dict | None, str]:
    """(the successor of the installed file, why) or (None, why). Only an unambiguous successor is returned:
    - the installed file id is known: the newest later file of the same file line with a higher version. With none, the
      mod is current while the installed file is still listed as current; once the author retired it (old version,
      archived, removed) its successor has another name and a human picks it;
    - otherwise the file line that best matches the mod folder's name (covering at least 60 % of its words, with no
      other line scoring the same) and its newest file with a higher version than the installed one.
    A mod page often holds several products (main file, patches, configs, editions), so anything else is left to a human."""
    files = sorted((f for f in every if f["category"] in UPDATE_CATEGORIES), key=lambda f: f["date"])
    mine = next((f for f in every if str(f["fileId"]) == str(installed_fileid)), None) if installed_fileid else None
    if mine:
        # a re-upload may keep the version field (AMR's "1"); a lower version is another product, never a successor
        same = [f for f in files if f["date"] > mine["date"] and f["fileId"] != mine["fileId"]
                and file_line(f["name"], f["version"]) == file_line(mine["name"], mine["version"])
                and not version_key(f["version"]) < version_key(mine["version"])]
        if same:
            return same[-1], "same file line"
        return None, "current" if mine["category"] in UPDATE_CATEGORIES else "ambiguous"
    newer = [f for f in files if version_key(f["version"]) > version_key(installed_version)] if installed_version else []
    if not newer:
        return None, "current"
    scores = {}
    for f in every:  # every file, archived ones too, so the line of an older installed file is still recognised
        scores.setdefault(file_line(f["name"], f["version"]), line_match(folder, f["name"], f["version"]))
    best = max(scores.values(), default=(0.0, 0.0))
    lines = [line for line, score in scores.items() if score == best]
    if best[0] < 0.6 or len(lines) != 1:
        return None, "ambiguous"
    same = [f for f in newer if file_line(f["name"], f["version"]) == lines[0]]
    return (same[-1], "folder name file line") if same else (None, "ambiguous")  # newer files, but on other lines


def update_chain(file_updates, fileid) -> list[int]:
    """The file ids the author declared as successors of fileid, oldest first (Nexus v1 file_updates, old_file_id ->
    new_file_id). Only one unbroken line counts: a fork (a file updated to two files) or a loop anywhere gives []."""
    nxt = collections.defaultdict(set)
    for u in file_updates if isinstance(file_updates, list) else []:
        if isinstance(u, dict) and type(u.get("old_file_id")) is int and type(u.get("new_file_id")) is int:
            nxt[u["old_file_id"]].add(u["new_file_id"])
    try:
        cur = int(fileid)
    except (TypeError, ValueError):
        return []
    chain, seen = [], {cur}
    while nxt.get(cur):
        if len(nxt[cur]) != 1:
            return []
        cur = next(iter(nxt[cur]))
        if cur in seen:
            return []
        seen.add(cur)
        chain.append(cur)
    return chain


def chain_successor(every: list[dict], mine: dict, file_updates) -> dict | None:
    """The file at the end of the author's update chain from the installed file, when that file is still current
    (main, update or optional), newer, and not of a lower version; otherwise None."""
    chain = update_chain(file_updates, mine["fileId"])
    end = next((f for f in every if chain and f["fileId"] == chain[-1]), None)
    if end and end["category"] in UPDATE_CATEGORIES and end["date"] > mine["date"] \
            and not version_key(end["version"]) < version_key(mine["version"]):
        return end
    return None


def chained_update(mid: int, every: list[dict], mine: dict, chains: dict, name: str) -> tuple[dict, str] | None:
    """(successor, "author update chain") from the mod's Nexus v1 file_updates, or None. Without an API key, or when
    the request fails, the row stays ambiguous; chains caches each mod's answer (and the missing key) for one run."""
    if "key" not in chains:
        chains["key"] = nexus_api_key()
        if not chains["key"]:
            report().add("NEXUS_KEY_MISSING", "info", "nexus-check", "no Nexus API key (NEXUS_API_KEY or MO2's login): "
                         "retired files are not followed along the author's update chain")
    if not chains["key"]:
        return None
    if mid not in chains:
        try:
            chains[mid] = (nexus_v1(f"games/skyrimspecialedition/mods/{int(mid)}/files.json", chains["key"]) or {}).get("file_updates")
        except ModopsError as exc:
            report().add("NEXUS_V1_FAILED", "warn", name, str(exc))
            chains[mid] = None
    end = chain_successor(every, mine, chains[mid])
    return (end, "author update chain") if end else None


def update_list(rows: list[dict]) -> list[dict]:
    """Download-list v2 entries for every nexus-check row with an unambiguous successor file. Two installed mods that
    pick the same file are both left out: installing it twice cannot be right, and which one it replaces is a human call."""
    picked = collections.Counter((r["nexus_id"], r["update"]["fileId"]) for r in rows if r.get("update"))
    out = []
    for r in rows:
        u = r.get("update")
        if not u or not str(u.get("version", "")).strip():
            continue
        if picked[(r["nexus_id"], u["fileId"])] > 1:
            report().add("UPDATE_SHARED", "warn", r["mod"], f"another installed mod picks the same Nexus file {u['fileId']}; left out")
            continue
        out.append({"old": r["mod"], "name": display_name(u["name"]) or r["mod"], "source": "nexus", "mod_id": r["nexus_id"],
                    "file_id": u["fileId"], "version": str(u["version"]), "note": f"nexus-check {r['update_basis']}: {r['installed']} -> {u['version']}"})
    return out

# ---------------------------------------------------------------- install

DATA_MARKERS = {"skse", "meshes", "textures", "interface", "scripts", "sound", "seq", "strings", "music", "shadersfx", "calientetools",
                "netscriptframework", "fomod", "nemesis_engine", "pandora_engine", "mcm", "grass", "lightplacer", "lodsettings",
                "distantlod", "facegendata", "video", "shaders", "dialogueviews", "materials"}
PLUGIN_EXT = (".esp", ".esm", ".esl", ".bsa", ".ba2")


SEVEN_ZIP_BOOTSTRAP = {
    "tag": "26.03",
    "7zr.exe": ("https://github.com/ip7z/7zip/releases/download/26.03/7zr.exe", 602624,
                "ad4c82fadcbdf93c03b4fc440f300509c7d60c5c2f4d183e35d9d70d6957037d"),
    "7z2603-x64.exe": ("https://github.com/ip7z/7zip/releases/download/26.03/7z2603-x64.exe", 1661239,
                       "0859c524b8a63551848f0c246abddcb1d0b7b656b0fbfe879f8d85e61a9e6edd"),
}
SEVEN_ZIP_OUTPUT_PINS = {
    "7z.exe": (577536, "6ee3c0ed0b27663c1b948ae85a7c0bb073aed1498983182f3f0df1f6a8c30b2f"),
    "7z.dll": (1906688, "65e4c1f855f9ef6e8f0f5df8e3f27d9eb5f07311408639da0a1ca0b8f4871b0d"),
    "License.txt": (6031, "519ac0a4bded9c18ea02e0afb71f663d8c47373bd9facd3ac96a79f51d77765d"),
}
SEVEN_ZIP_WINDOWS = os.name == "nt"
SEVEN_ZIP_MAX_TIME = 600
SEVEN_ZIP_MAX_OUTPUT = 32 << 20


def seven_zip_root(override=None) -> Path:
    value = override or os.environ.get("MODOPS_7Z_ROOT")
    if value:
        return Path(value)
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if not base:
        raise ModopsError("7ZIP_ROOT_MISSING", "set LOCALAPPDATA or MODOPS_7Z_ROOT for the private portable 7-Zip root")
    return Path(base) / "SkyrimModOps" / "tools" / "7zip"


def _seven_zip_plain_root(root: Path, create=False):
    raw = os.fspath(root)
    if not raw or any(c in raw for c in '<>"|?*') or "\\\\" in raw or "\x00" in raw:
        raise ModopsError("7ZIP_ROOT_UNSAFE", f"unsafe managed-root path: {raw!r}")
    supplied = Path(raw)
    if not supplied.is_absolute() or ".." in supplied.parts:
        raise ModopsError("7ZIP_ROOT_UNSAFE", "managed root must be absolute and contain no parent traversal")
    if any(":" in p for p in supplied.parts[1:]):
        raise ModopsError("7ZIP_ROOT_UNSAFE", "managed-root path contains an alternate stream or drive alias")
    if any(p.rstrip(" .") != p or p.upper().split(".")[0] in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
           for p in supplied.parts[1:]):
        raise ModopsError("7ZIP_ROOT_UNSAFE", "managed-root path contains a Windows alias component")
    root = Path(os.path.abspath(raw))
    if root == Path(root.anchor) or root.name in (".", ".."):
        raise ModopsError("7ZIP_ROOT_UNSAFE", "managed root may not be a filesystem root")
    cur = Path(root.anchor)
    for part in root.parts[1:]:
        cur = cur / part
        if cur.exists() or cur.is_symlink():
            st = os.lstat(cur)
            if stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0):
                raise ModopsError("7ZIP_ROOT_UNSAFE", f"managed-root component is a link or reparse point: {cur}")
            if not stat.S_ISDIR(st.st_mode):
                raise ModopsError("7ZIP_ROOT_UNSAFE", f"managed-root component is not a directory: {cur}")
        elif create:
            cur.mkdir()
    return root


def _seven_zip_managed_valid(root: Path) -> Path | None:
    receipt = root / "receipt.json"
    try:
        rst = os.lstat(receipt)
        if not stat.S_ISREG(rst.st_mode) or getattr(rst, "st_reparse_tag", 0) or rst.st_nlink != 1:
            return None
        doc = json.loads(receipt.read_text("utf-8"))
        pin_doc = {n: [v[0], v[1], v[2]] for n, v in SEVEN_ZIP_BOOTSTRAP.items() if n != "tag"}
        pin_doc["tag"] = SEVEN_ZIP_BOOTSTRAP["tag"]
        if doc.get("schema") != "modops.seven-zip-bootstrap.v1" or doc.get("pins") != pin_doc:
            return None
        sources = doc.get("sources")
        if not isinstance(sources, dict) or set(sources) != set(SEVEN_ZIP_BOOTSTRAP) - {"tag"}:
            return None
        for name, pin in SEVEN_ZIP_BOOTSTRAP.items():
            if name == "tag":
                continue
            _, size, digest = pin
            if sources.get(name) != {"bytes": size, "sha256": digest}:
                return None
        native = doc.get("native_extraction")
        if not isinstance(native, dict) or set(native) != {"argv", "exit_code", "stdout_bytes", "stdout_base64"} \
                or type(native["exit_code"]) is not int or native["exit_code"] != 0:
            return None
        nargv = native["argv"]
        if not isinstance(nargv, list) or len(nargv) != 8 or not all(isinstance(a, str) for a in nargv):
            return None
        stage = Path(nargv[0]).parent
        if not stage.is_absolute() or stage.parent != root.parent or not re.fullmatch(r"\.7zip-stage-[0-9a-f]{32}", stage.name):
            return None
        if nargv != [str(stage / "7zr.exe"), "x", str(stage / "7z2603-x64.exe"),
                     f"-o{stage / 'work'}", "-y", "7z.exe", "7z.dll", "License.txt"]:
            return None
        count, encoded = native["stdout_bytes"], native["stdout_base64"]
        if type(count) is not int or not 0 <= count <= NI_LISTING_LIMIT or not isinstance(encoded, str) \
                or len(encoded) != 4 * ((count + 2) // 3):
            return None
        import base64
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) != count or base64.b64encode(raw).decode("ascii") != encoded:
            return None
        files = doc["outputs"]
        expected_names = {"7zr.exe", "7z2603-x64.exe", "7z.exe", "7z.dll", "License.txt"}
        if set(files) != expected_names or {p.name for p in root.iterdir()} != expected_names | {"receipt.json"}:
            return None
        for name, pin in SEVEN_ZIP_BOOTSTRAP.items():
            if name == "tag":
                continue
            _, size, digest = pin
            rec = files[name]
            if rec != {"bytes": size, "sha256": digest}:
                return None
        for name, (size, digest) in SEVEN_ZIP_OUTPUT_PINS.items():
            if files[name] != {"bytes": size, "sha256": digest}:
                return None
        for name, rec in files.items():
            path = root / name
            st = os.lstat(path)
            if not stat.S_ISREG(st.st_mode) or getattr(st, "st_reparse_tag", 0) or st.st_nlink != 1 \
                    or st.st_size != rec["bytes"] or sha256_file(path) != rec["sha256"]:
                return None
        return root / "7z.exe"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _seven_zip_download(url: str, destination: Path, size: int, digest: str):
    if urllib.parse.urlsplit(url).hostname != "github.com" or not url.startswith("https://"):
        raise ModopsError("7ZIP_SOURCE_UNSAFE", "bootstrap source must be pinned HTTPS on github.com")
    part = destination.with_name(destination.name + ".part")
    budget = _AcqBudget(90, "pinned 7-Zip download")
    h, count = hashlib.sha256(), 0
    response = None
    try:
        response, host = acquire_get(url, budget=budget)
        _acq_answer(response, host, "pinned 7-Zip bootstrap download")
        length = response.header("Content-Length")
        if length is not None and not re.fullmatch(r"\d{1,19}", length.strip()):
            raise _AcqStop("BLOCKED", "ACQUIRE_HTTP_INVALID", f"{host}: pinned download announces an unreadable length", "FAIL")
        if length is not None and int(length) != size:
            code = "ACQUIRE_TRUNCATED" if int(length) < size else "ACQUIRE_SIZE_LIMIT"
            raise _AcqStop("NETWORK_FAILED" if code == "ACQUIRE_TRUNCATED" else "BLOCKED", code,
                           f"{host}: pinned download announces {length} bytes, expected {size}",
                           "DEFER" if code == "ACQUIRE_TRUNCATED" else "FAIL")
        with open(part, "xb") as out:
            while True:
                budget.left()
                block = response.read(min(65536, size + 1 - count))
                if not block:
                    break
                count += len(block)
                if count > size:
                    raise _AcqStop("BLOCKED", "ACQUIRE_SIZE_LIMIT", f"{host}: pinned download exceeds {size} bytes", "FAIL")
                h.update(block)
                out.write(block)
            out.flush()
            os.fsync(out.fileno())
        if length is not None and count != int(length):
            raise _AcqStop("NETWORK_FAILED", "ACQUIRE_TRUNCATED", f"{host}: {count} of {length} announced bytes arrived; rerun later", "DEFER")
        if count != size or h.hexdigest() != digest:
            rejected = destination.with_name(destination.name + ".rejected")
            try:
                os.replace(part, rejected)
            except OSError:
                pass
            raise ModopsError("7ZIP_DIGEST_MISMATCH", f"{destination.name}: size/hash does not match the audited pin")
        os.replace(part, destination)
    except _AcqStop as exc:
        raise ModopsError(exc.code, f"{exc.status}: {exc}", exc.status) from None
    except _AcqDeadline as exc:
        stop = _acq_net_stop(exc, "github.com", "reading the pinned 7-Zip download", budget)
        raise ModopsError(stop.code, f"{stop.status}: {stop}", stop.status) from None
    except (OSError, http.client.HTTPException) as exc:
        stop = _acq_net_stop(exc, "github.com", "reading the pinned 7-Zip download", budget)
        raise ModopsError(stop.code, f"{stop.status}: {stop}", stop.status) from None
    finally:
        if response is not None:
            response.close()


def ensure_seven_zip(root=None, allow_bootstrap=True) -> Path:
    """Return configured 7-Zip or transactionally bootstrap the pinned, private portable copy (Windows only)."""
    configured = Path(SEVEN_ZIP)
    if configured.is_file() and not configured.is_symlink():
        return configured
    managed = seven_zip_root(root)
    try:
        target_check = _seven_zip_plain_root(managed)
        if target_check.exists():
            valid = _seven_zip_managed_valid(target_check)
            if valid:
                return valid
    except ModopsError:
        pass
    if not allow_bootstrap:
        raise ModopsError("7ZIP_MISSING_DRY_RUN", "7-Zip is missing; dry-run will not download or install tools (run ensure-tools explicitly)")
    if not SEVEN_ZIP_WINDOWS:
        raise ModopsError("7ZIP_BOOTSTRAP_PLATFORM", "7-Zip is missing; native bootstrap is supported only on Windows")
    target = _seven_zip_plain_root(seven_zip_root(root))
    if target.exists():
        valid = _seven_zip_managed_valid(target)
        if valid:
            return valid
        raise ModopsError("7ZIP_MANAGED_ROOT_DRIFT", f"managed root exists but does not exactly match its receipt; preserved: {target}")
    parent = _seven_zip_plain_root(target.parent, create=True)
    stage = parent / f".7zip-stage-{uuid.uuid4().hex}"
    stage.mkdir()
    try:
        for name, pin in SEVEN_ZIP_BOOTSTRAP.items():
            if name == "tag":
                continue
            url, size, digest = pin
            _seven_zip_download(url, stage / name, size, digest)
        work = stage / "work"
        work.mkdir()
        extract_argv = [str(stage / "7zr.exe"), "x", str(stage / "7z2603-x64.exe"),
                        f"-o{work}", "-y", "7z.exe", "7z.dll", "License.txt"]
        import base64
        write_json(stage / "extract-native.json", {"argv": extract_argv, "status": "launched"})
        try:
            code, stdout = newinstall_native(extract_argv, SEVEN_ZIP_MAX_TIME, stage)
        except (ModopsError, OSError) as exc:
            write_json(stage / "extract-native.json", {"argv": extract_argv, "status": "exception",
                                                        "error_type": type(exc).__name__,
                                                        "error_code": getattr(exc, "code", None),
                                                        "error": str(exc)[:2000]})
            raise
        write_json(stage / "extract-native.json", {"argv": extract_argv, "exit_code": code,
                                                    "stdout_bytes": len(stdout),
                                                    "stdout_base64": base64.b64encode(stdout).decode("ascii")})
        if code != 0:
            raise ModopsError("7ZIP_BOOTSTRAP_EXTRACT", f"pinned installer payload could not be extracted by 7zr (exit {code}); installer was not executed")
        candidates = []
        extracted_count = extracted_bytes = 0
        for base, dirs, files in os.walk(work, followlinks=False):
            if dirs:
                raise ModopsError("7ZIP_BOOTSTRAP_CONTENT", "qualified installer extraction has no subdirectories")
            extracted_count += len(dirs) + len(files)
            if extracted_count > 16 or extracted_bytes > SEVEN_ZIP_MAX_OUTPUT:
                raise ModopsError("7ZIP_BOOTSTRAP_LIMIT", "bootstrap extraction exceeded its entry/output limit")
            for name in dirs + files:
                if name in (".", "..") or ":" in name or name.rstrip(" .") != name or "\\" in name or "/" in name:
                    raise ModopsError("7ZIP_BOOTSTRAP_UNSAFE", f"unsafe extracted path component: {name!r}")
                item = Path(base) / name
                st = os.lstat(item)
                if stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) or not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
                    raise ModopsError("7ZIP_BOOTSTRAP_UNSAFE", f"link, reparse point or special extracted entry: {name!r}")
                if stat.S_ISREG(st.st_mode):
                    extracted_bytes += st.st_size
                    if extracted_bytes > SEVEN_ZIP_MAX_OUTPUT:
                        raise ModopsError("7ZIP_BOOTSTRAP_LIMIT", "bootstrap extraction exceeded its output-byte limit")
            for name in files:
                if name.lower() in ("7z.exe", "7z.dll", "license.txt"):
                    path = Path(base) / name
                    st = os.lstat(path)
                    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or getattr(st, "st_reparse_tag", 0) \
                            or ":" in name or path.stat().st_size > SEVEN_ZIP_MAX_OUTPUT:
                        raise ModopsError("7ZIP_BOOTSTRAP_UNSAFE", f"unsafe extracted file: {path.name}")
                    if name.lower() not in ("7z.exe", "7z.dll", "license.txt"):
                        raise ModopsError("7ZIP_BOOTSTRAP_CONTENT", f"unexpected extracted file: {name}")
                    candidates.append(path)
                else:
                    raise ModopsError("7ZIP_BOOTSTRAP_CONTENT", f"unexpected extracted file: {name}")
        selected = {}
        for wanted in ("7z.exe", "7z.dll", "license.txt"):
            matches = [p for p in candidates if p.name.lower() == wanted]
            if len(matches) != 1:
                raise ModopsError("7ZIP_BOOTSTRAP_CONTENT", f"extracted package must contain exactly one {wanted}; found {len(matches)}")
            selected[wanted] = matches[0]
        for wanted, source in selected.items():
            copied = stage / ("License.txt" if wanted == "license.txt" else wanted)
            shutil.copyfile(source, copied)
            with open(copied, "r+b") as fh:
                os.fsync(fh.fileno())
        shutil.rmtree(work)
        outputs = {}
        for name in ("7zr.exe", "7z2603-x64.exe", "7z.exe", "7z.dll", "License.txt"):
            path = stage / name
            outputs[name] = {"bytes": path.stat().st_size, "sha256": sha256_file(path)}
            pinned = SEVEN_ZIP_OUTPUT_PINS.get(name)
            if pinned and outputs[name] != {"bytes": pinned[0], "sha256": pinned[1]}:
                raise ModopsError("7ZIP_OUTPUT_MISMATCH", f"extracted {name} differs from the qualified official package")
        pin_doc = {n: [v[0], v[1], v[2]] for n, v in SEVEN_ZIP_BOOTSTRAP.items() if n != "tag"}
        pin_doc["tag"] = SEVEN_ZIP_BOOTSTRAP["tag"]
        native_record = json.loads((stage / "extract-native.json").read_text("utf-8"))
        (stage / "extract-native.json").unlink()
        write_json(stage / "receipt.json", {"schema": "modops.seven-zip-bootstrap.v1", "pins": pin_doc,
                                             "sources": {n: {"bytes": v[1], "sha256": v[2]} for n, v in SEVEN_ZIP_BOOTSTRAP.items() if n != "tag"},
                                             "outputs": outputs, "native_extraction": native_record, "created": utc_now()})
        if _seven_zip_managed_valid(stage) is None:
            raise ModopsError("7ZIP_BOOTSTRAP_VERIFY", "staged 7-Zip package failed its receipt verification")
        _seven_zip_plain_root(parent)
        if target.exists() or target.is_symlink():
            raise ModopsError("7ZIP_PUBLISH_COLLISION", f"managed-root destination appeared during provisioning; preserved: {target}")
        os.replace(stage, target)
    except BaseException:
        # Keep the transaction directory as forensic evidence; never delete a partial or failed acquisition.
        raise
    valid = _seven_zip_managed_valid(target)
    if not valid:
        raise ModopsError("7ZIP_BOOTSTRAP_PUBLISH", f"published package failed verification and was retained: {target}")
    return valid


def ensure_tools_destinations(args):
    """Authorize the report writer only after checking tool ownership; recheck at final write too."""
    args.write_report = None
    if not getattr(args, "report", None):
        return
    rp = Path(os.path.abspath(args.report))

    def check():
        problem = _plan_path_spelling(str(args.report))
        if problem:
            raise ModopsError("7ZIP_REPORT_COLLISION", f"--report {problem}")
        managed = _seven_zip_plain_root(seven_zip_root(args.root))
        protected = [managed]
        configured = Path(SEVEN_ZIP)
        if configured.is_file():
            protected.append(configured.resolve().parent)
        if any(_acq_within(rp, root) for root in protected):
            raise ModopsError("7ZIP_REPORT_COLLISION", "--report overlaps a managed or configured tool directory")
        # Refuse junction/symlink ancestors, including a parent replaced after initial validation.
        _seven_zip_plain_root(rp.parent)
        ids = {fid for root in protected if root.is_dir() for p in root.iterdir()
               if p.is_file() and (fid := _plan_file_id(p))}
        problem = _plan_dest_problem(rp, ids)
        if problem:
            raise ModopsError("7ZIP_REPORT_COLLISION", f"--report {problem}")
        return ids

    check()

    def write(data):
        ids = check()
        plan_write(rp, plan_json_bytes(data), ids)

    args.write_report = write


def cmd_ensure_tools(args):
    ensure_tools_destinations(args)
    path = ensure_seven_zip(args.root)
    print(f"7-Zip ready: {path} (sha256 {sha256_file(path)})")


def extract(archive: Path, dest: Path, allow_bootstrap=True):
    archive = Path(os.path.abspath(archive))
    dest = Path(os.path.abspath(dest))
    if archive.suffix.lower() == ".zip":
        import zipfile
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)
        return
    seven_zip = ensure_seven_zip(allow_bootstrap=allow_bootstrap)
    code, output = newinstall_native([str(seven_zip), "x", str(archive), f"-o{dest}", "-y"], 1800, dest.parent)
    if code != 0:
        raise ModopsError("EXTRACT_FAILED", f"7-Zip failed ({code}): {output[-400:].decode('utf-8', 'replace')}")


def find_ci(root: Path, rel: str) -> Path | None:
    """Resolve a relative path case-insensitively (FOMOD sources use arbitrary case and backslashes)."""
    cur = root
    for part in [p for p in re.split(r"[\\/]+", rel) if p and p != "."]:
        if not cur.is_dir():
            return None
        match = next((c for c in cur.iterdir() if c.name.lower() == part.lower()), None)
        if match is None:
            return None
        cur = match
    return cur


def data_root(root: Path) -> Path:
    """The shallowest folder that looks like a Data directory."""
    queue = [root]
    while queue:
        cur = queue.pop(0)
        children = list(cur.iterdir())
        if any(c.is_dir() and c.name.lower() in DATA_MARKERS for c in children) or any(c.suffix.lower() in PLUGIN_EXT for c in children):
            return cur
        queue.extend(c for c in children if c.is_dir())
    return root


def fomod_root(root: Path) -> Path | None:
    """The shallowest folder that contains fomod/ModuleConfig.xml (installers are often wrapped in a folder)."""
    queue = [root]
    while queue:
        cur = queue.pop(0)
        if find_ci(cur, "fomod/ModuleConfig.xml"):
            return cur
        queue.extend(sorted(c for c in cur.iterdir() if c.is_dir()))
    return None


class FomodPlan(tuple):
    """(picked, copies) as before, plus `.picks`: [{"pick": "Step / Group / Option", "rule": why it was picked}]."""
    picks: list


def fomod_prefs(rules: dict, mod_name: str, modid=None, fileid=None, plugin_states=None) -> dict:
    """The owner's recorded FOMOD answers and group preferences that apply to one install, plus the target profiles'
    plugin states for the installer's file conditions."""
    key = f"{modid}:{fileid}" if modid and fileid else None
    return {"key": key, "recorded": list(rules.get("fomod_choices", {}).get(key, [])) if key else [],
            "preferences": [p for p in rules.get("fomod_preferences", []) if name_matches(mod_name, [p["mod_glob"]])],
            "plugin_states": plugin_states}


BASE_MASTERS = ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm")


def profile_plugin_states(profile: Path) -> tuple[set, set] | None:
    """(active, listed) lowercase plugin names of one profile, the base game masters always active; None without plugins.txt."""
    path = profile / "plugins.txt"
    if not path.is_file():
        return None
    lines = [l.strip() for l in path.read_text(encoding="utf-8", errors="replace").splitlines()]
    active = {l[1:].lower() for l in lines if l.startswith("*")} | {m.lower() for m in BASE_MASTERS}
    return active, active | {l.lstrip("*").lower() for l in lines if l and not l.startswith("#")}


def target_plugin_states(mo2: Path, profiles) -> list | None:
    states = [profile_plugin_states(mo2 / "profiles" / p) for p in profiles or []]
    return states if states and None not in states else None


def fomod_plugin_state(name: str, states) -> str | None:
    """A FOMOD fileDependency state (Active, Inactive, Missing) that holds in every target profile. None when the file is
    not a plain plugin name, is a Creation Club plugin (loaded outside plugins.txt), no profile is known or they disagree."""
    low = name.lower()
    if (not states or not low.endswith((".esp", ".esm", ".esl")) or "/" in low or "\\" in low
            or re.match(r"cc[a-z]{3}sse\d{3}", low)):  # ccBGSSSE001-Fish.esm and the other Creation Club files
        return None
    seen = {"Active" if low in active else "Inactive" if low in listed else "Missing" for active, listed in states}
    return seen.pop() if len(seen) == 1 else None


def version_at_least(have: str, need: str) -> bool | None:
    """FOMOD gameDependency: the game version is at least `need` (missing parts count as 0); None when unparsable."""
    try:
        a, b = [[int(x) for x in v.strip().split(".")] for v in (have, need)]
    except ValueError:
        return None
    size = max(len(a), len(b))
    return a + [0] * (size - len(a)) >= b + [0] * (size - len(b))


def fomod_plan(root: Path, choose: list[str], prefs: dict | None = None):
    """Plan a FOMOD install, failing closed.

    Per group, in this order: a recorded answer (rules fomod_choices, keyed '<mod id>:<file id>'), a group preference
    (rules fomod_preferences), the --choose patterns in priority order (the first pattern that matches any option wins),
    then Required and Recommended options. A single-choice group that none of these settles, or that two options match
    equally, raises FOMOD_AMBIGUOUS (NEEDS_HUMAN) instead of guessing. A preference with option_substring null takes
    nothing from an optional group. Game-version conditions are judged against the runtime (1.7.104) and plugin
    conditions against the target profiles' plugins.txt; conditions on other files or the FOMM version are not
    modelled, and when one decides a step, an option type or a conditional install, that is ambiguous too.

    prefs["strict"] (install-new-modlist) uses only the recorded answers, each exactly "Step / Group / Option" or
    "Step / Group / (none)": every visible group needs its own answer (a SelectAll group may omit it), Required options must
    be named, NotUsable ones never, every answer must be used by a visible group, and the installer's module dependencies
    must hold. No preference, pattern, Required/Recommended default or profile plugin state ever decides.
    """
    cfg = find_ci(root, "fomod/ModuleConfig.xml")
    if not cfg:
        return None
    tree = ET.fromstring(cfg.read_bytes())
    prefs = prefs or {}
    strict = bool(prefs.get("strict"))
    recorded = list(prefs.get("recorded") or [])
    flags, picked, picks, copies, priorities, used = {}, [], [], [], [], set()

    def ambiguous(what):
        raise ModopsError("FOMOD_AMBIGUOUS", f"FOMOD needs an owner choice: {what}. Record the answer in the rules file "
                          f"(fomod_choices '{prefs.get('key') or '<mod id>:<file id>'}' or fomod_preferences).", "NEEDS_HUMAN")

    def add_files(node):
        if node is None:
            return
        for f in node:
            if f.tag in ("file", "folder"):
                copies.append((f.tag, f.get("source", ""), f.get("destination", f.get("source", "") if f.tag == "file" else "")))
                priorities.append(f.get("priority", "0"))

    def deps(dep):
        """True, False, or None when the result depends on something not modelled (files, game or FOMM version)."""
        if dep is None:
            return True
        results = []
        for d in dep:
            if d.tag == "flagDependency":
                results.append(flags.get(d.get("flag"), "") == (d.get("value") or ""))
            elif d.tag == "gameDependency":
                results.append(version_at_least(prefs.get("runtime") or version_text(RUNTIME_1_7_104), d.get("version", "")))
            elif d.tag == "fileDependency":
                state = fomod_plugin_state(d.get("file", ""), prefs.get("plugin_states"))
                results.append(None if state is None else state == d.get("state"))
            elif d.tag == "dependencies":
                results.append(deps(d))
            else:
                results.append(None)
        if dep.get("operator", "And") == "And":
            return False if False in results else (None if None in results else True)
        return True if True in results else (None if None in results else False)

    def holds(dep, what):
        result = deps(dep)
        if result is None:
            ambiguous(f"{what} depends on installed files or the game version")
        return result

    def ptype(p):
        td = p.find("typeDescriptor")
        t = td.find("type") if td is not None else None
        if t is not None:
            return t.get("name", "Optional")
        dt = td.find("dependencyType") if td is not None else None
        if dt is None:
            return "Optional"
        for pat in dt.iter("pattern"):
            if holds(pat.find("dependencies"), f"the type of option {p.get('name')}"):
                t = pat.find("type")
                return t.get("name", "Optional") if t is not None else "Optional"
        d = dt.find("defaultType")
        return d.get("name", "Optional") if d is not None else "Optional"

    def strict_select(where, gtype, plugins):
        def invalid(why):
            raise ModopsError("FOMOD_CHOICE_INVALID", f"{where}: {why}")
        names = [p.get("name", "") for p in plugins]
        if gtype not in ("SelectAll", "SelectAny", "SelectAtLeastOne", "SelectAtMostOne", "SelectExactlyOne"):
            invalid(f"unknown group type {gtype!r}")
        if len(set(names)) != len(names) or "(none)" in names:
            invalid("two options share a name, so an answer cannot name one of them")
        chosen = [n for n in names if f"{where} / {n}" in recorded]
        none = f"{where} / (none)" in recorded
        unknown = [r for r in recorded if r.startswith(where + " / ") and r[len(where) + 3:] not in names + ["(none)"]]
        if unknown:
            raise ModopsError("FOMOD_CHOICE_STALE", f"{where}: the plan's answers {unknown} name no option of this group "
                              f"(options: {names})")
        used.update(f"{where} / {n}" for n in chosen + (["(none)"] if none else []))
        if gtype == "SelectAll":
            if none or (chosen and len(chosen) != len(names)):
                invalid("a SelectAll group installs every option; its answer, if any, names them all")
            chosen = names
        elif none:
            if chosen or gtype not in ("SelectAny", "SelectAtMostOne"):
                invalid(f"(none) is not a valid answer for a {gtype} group")
        elif not chosen:
            raise ModopsError("FOMOD_CHOICE_MISSING", f"{where}: the plan records no answer for this group (options: {names}); "
                              "record 'Step / Group / Option' or 'Step / Group / (none)' in the candidate's install.choose")
        if gtype in ("SelectExactlyOne", "SelectAtMostOne") and len(chosen) > 1:
            invalid(f"a {gtype} group takes one option, the plan names {chosen}")
        sel = [p for p in plugins if p.get("name", "") in chosen]
        for p in plugins:
            kind = ptype(p)
            if kind == "NotUsable" and p in sel:
                invalid(f"option {p.get('name')} is NotUsable")
            if kind == "Required" and p not in sel:
                invalid(f"option {p.get('name')} is Required but the plan does not name it")
        return sel, "plan=none" if none else "plan"

    def select(where, gtype, plugins, gname):
        if strict:
            return strict_select(where, gtype, plugins)
        single = gtype in ("SelectExactlyOne", "SelectAtMostOne")
        names = [p.get("name", "") for p in plugins]
        if gtype == "SelectAll":
            return plugins, "select-all"
        mine = [r[len(where) + 3:] for r in recorded if r.startswith(where + " / ")]
        if mine:
            missing = [m for m in mine if m not in names]
            if missing or (single and len(mine) > 1):
                raise ModopsError("FOMOD_CHOICE_STALE", f"recorded FOMOD answer no longer fits {where}: {mine}; options now: {names}")
            return [p for p in plugins if p.get("name", "") in mine], f"recorded:{prefs.get('key')}"
        for pref in prefs.get("preferences") or []:  # before the option types, which may depend on what is not modelled
            if pref["group"].lower() != gname.lower():
                continue
            if pref["option_substring"] is None:
                if gtype not in ("SelectAny", "SelectAtMostOne"):
                    ambiguous(f"{where}: the preference takes no option, but the group needs one")
                return [], f"preference:{pref['group']}=none"
            hit = [p for p in plugins if pref["option_substring"].lower() in p.get("name", "").lower() and ptype(p) != "NotUsable"]
            if single and len(hit) > 1:
                ambiguous(f"{where}: preference '{pref['option_substring']}' matches {[p.get('name') for p in hit]}")
            if hit:
                return hit, f"preference:{pref['group']}={pref['option_substring']}"
        usable = [p for p in plugins if ptype(p) != "NotUsable"]
        required = [p for p in usable if ptype(p) == "Required"]
        patterns = [c.lower() for c in choose]
        if single:
            for pat in patterns:
                hit = [p for p in usable if pat in p.get("name", "").lower()]
                if len(hit) > 1:
                    ambiguous(f"{where}: pattern '{pat}' matches {[p.get('name') for p in hit]}")
                if hit:
                    return hit, f"choose:{pat}"
        else:
            hit = [p for p in usable if any(pat in p.get("name", "").lower() for pat in patterns)]
            if hit:
                return required + [p for p in hit if p not in required], "choose"
        sel = required + [p for p in usable if ptype(p) == "Recommended" and p not in required]
        rule = "required" if required else "recommended"
        if single or gtype == "SelectAtLeastOne":
            if len(sel) > 1 and single:
                ambiguous(f"{where}: several options are Required or Recommended: {[p.get('name') for p in sel]}")
            if not sel:
                if len(usable) > 1:
                    ambiguous(f"{where}: options {[p.get('name') for p in usable]}")
                if gtype == "SelectAtMostOne":
                    return [], "none"
                if not usable:
                    ambiguous(f"{where}: no usable option")
                return usable, "only-usable"
        return sel, rule

    if strict and not holds(tree.find("moduleDependencies"), "the installer's module dependencies"):
        raise ModopsError("FOMOD_DEPENDENCIES_UNMET", "the installer's module dependencies do not hold for this runtime")
    add_files(tree.find("requiredInstallFiles"))
    known = set()
    for step in tree.iter("installStep"):
        known.update(f"{step.get('name', '')} / {g.get('name', '')}" for g in step.iter("group"))
    stale = [r for r in recorded if not any(r.startswith(w + " / ") for w in known)]
    if stale:
        raise ModopsError("FOMOD_CHOICE_STALE", f"recorded FOMOD answers name groups this installer no longer has: {stale}")
    for step in tree.iter("installStep"):
        if not holds(step.find("visible"), f"step {step.get('name')}"):
            continue
        step_flags = {}
        for group in step.iter("group"):
            where = f"{step.get('name', '')} / {group.get('name', '')}"
            sel, rule = select(where, group.get("type", "SelectAny"), list(group.iter("plugin")), group.get("name", ""))
            if not sel and rule.endswith("=none"):
                picked.append(f"{where} / (none)")
                picks.append({"pick": picked[-1], "rule": rule})
            for p in sel:
                picked.append(f"{where} / {p.get('name')}")
                picks.append({"pick": picked[-1], "rule": rule})
                add_files(p.find("files"))
                for fl in p.iter("flag"):
                    value = (fl.text or "").strip()
                    if strict and step_flags.setdefault(fl.get("name"), value) != value:
                        raise ModopsError("FOMOD_UNMODELLED", f"step {step.get('name')} sets flag {fl.get('name')} to two values; "
                                          "which one wins depends on an order this installer does not model")
                    flags[fl.get("name")] = value
    cfi = tree.find("conditionalFileInstalls")
    for pattern in cfi.iter("pattern") if cfi is not None else []:
        if pattern.find("dependencies") is not None and holds(pattern.find("dependencies"), "a conditional file install"):
            add_files(pattern.find("files"))
    unused = [r for r in recorded if r not in used]
    if strict and unused:
        raise ModopsError("FOMOD_CHOICE_STALE", f"answers that name no option of a visible group: {unused}")
    plan = FomodPlan((picked, copies))
    plan.picks, plan.priorities = picks, priorities
    return plan


# Config-class files whose installed ("stock") bytes are kept, so a later update can merge owner-tuned values.
CONFIG_DIRS = ("skse/plugins/", "mcm/config/", "mcm/settings/")


def is_config_file(rel: str) -> bool:
    low = rel.lower()
    return low.endswith(".ini") or (low.endswith((".toml", ".json", ".txt")) and low.startswith(CONFIG_DIRS))


def capture_stock(mo2: Path, name: str, archive: Path, archive_sha: str, mod_dir: Path) -> Path:
    """Hash every installed file and copy the config-class ones into modops/stock/.tmp-<name> (swapped in by the caller)."""
    tmp = mo2 / "modops" / "stock" / f".tmp-{name}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    files = {}
    for p in sorted(mod_dir.rglob("*")):
        rel = p.relative_to(mod_dir).as_posix()
        if not p.is_file() or rel.lower() == "meta.ini":
            continue
        files[rel] = sha256_file(p)
        if is_config_file(rel):
            (tmp / "files" / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, tmp / "files" / rel)
    write_json(tmp / "manifest.json", {"schema": "modops.stock.v1", "mod": name, "archive": archive.name, "archive_sha256": archive_sha,
                                       "files": files})
    return tmp


def swap_in(new: Path, final: Path) -> Path | None:
    """Rename `new` to `final`. An existing `final` is renamed aside first and returned, for the caller to delete or restore."""
    aside = None
    if final.exists():
        aside = final.with_name(f".modops-old-{final.name}")
        shutil.rmtree(aside, ignore_errors=True)
        os.rename(final, aside)
    try:
        os.rename(new, final)
    except BaseException as exc:
        if aside:
            try:
                os.rename(aside, final)
            except OSError as undo:
                raise ModopsError("ROLLBACK_FAILED", f"{final.name}: swap failed ({exc}) and the old folder could not be put back "
                                  f"from {aside.name}: {undo}", "ROLLBACK_FAILED") from exc
        raise
    return aside


def check_mod_name(name: str) -> str:
    """A mod name must be one plain folder name inside mods/ (no separators, no '..', no leading dot, no Windows trailing dot)."""
    if (not name or name != name.strip() or name.endswith(".") or name.startswith(".")
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)):
        raise ModopsError("BAD_MOD_NAME", f"not a usable mod folder name: {name!r}")
    return name


def assemble(extracted: Path, staging: Path, choose, prefs) -> FomodPlan | None:
    """Copy the files an install would place into `staging`, following the FOMOD plan when there is one."""
    base = fomod_root(extracted)
    plan = fomod_plan(base, choose, prefs) if base else None
    if plan:
        picked, copies = plan
        print("FOMOD selections:\n  " + "\n  ".join(picked or ["(none)"]))
        for pick in plan.picks:
            report().add("FOMOD_PICK", "info", pick["pick"], rule=pick["rule"])
        for kind, src, dst in copies:
            source = find_ci(base, src)
            if source is None:
                raise ModopsError("FOMOD_SOURCE_MISSING", f"FOMOD source not found in archive: {src}")
            out = staging / Path(*[p for p in re.split(r"[\\/]+", dst) if p])
            if kind == "folder":
                shutil.copytree(source, out, dirs_exist_ok=True)
            else:
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, out)
    else:
        for child in data_root(extracted).iterdir():
            (shutil.copytree if child.is_dir() else shutil.copy2)(child, staging / child.name)
    return plan


def write_install_meta(mod_dir: Path, args, archive: Path, archive_sha: str, plan):
    meta = configparser.ConfigParser(interpolation=None)
    meta.optionxform = str
    meta["General"] = {"gameName": "SkyrimSE", "modid": str(args.modid or 0), "version": args.version or "", "installationFile": archive.name,
                       "url": args.url or "", "repository": "Nexus" if args.modid else "", "comments": "installed by tools/modops.py",
                       "fileid": str(args.fileid or ""), "nexusFileVersion": args.file_version or "", "archiveSha256": archive_sha}
    if plan:
        meta["modops"] = {"fomod": ";".join(plan[0])}
    with open(mod_dir / "meta.ini", "w", encoding="utf-8", newline="\n") as fh:
        meta.write(fh, space_around_delimiters=False)


def cmd_install(args):
    mo2 = Path(args.mo2)
    archive = Path(args.archive)
    target = mo2 / "mods" / check_mod_name(args.name)
    if target.exists() and not args.force:
        raise ModopsError("MOD_EXISTS", f"mod folder already exists: {target} (use --force to replace its contents)")
    rules = load_rules(getattr(args, "rules", None))
    if getattr(args, "reference", None):
        refs = reference_lists(Path(args.reference), mo2, args.profile or [])
        args.reference_states = {p: states_from_lines(list_lines(lists["modlist.txt"])) for p, lists in refs.items()}
        per_profile = getattr(args, "replace_by_profile", None) or {}
        reference_mismatch(args.reference, [(p, per_profile.get(p, args.replace)) for p in args.profile or []], args.reference_states)
    if not args.dry_run:
        require_tools_closed()
    report().input(archive)
    archive_sha = report().inputs[str(archive)]
    prefs = fomod_prefs(rules, args.name, args.modid, getattr(args, "fileid", None), target_plugin_states(mo2, args.profile))
    with tempfile.TemporaryDirectory(prefix="modops-install-") as tmp:
        tmp = Path(tmp)
        extract(archive, tmp / "x", allow_bootstrap=not args.dry_run)
        # Staging sits under mods/ so the final rename stays on one volume; a leftover from a killed run is discarded.
        staging = tmp / "staging" if args.dry_run else mo2 / "mods" / f".modops-staging-{args.name}"
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        try:
            plan = assemble(tmp / "x", staging, args.choose, prefs)
            # Gate: never install an SKSE plugin that SKSE 2.3.1 would refuse on this runtime.
            rejected = [(p.name, info.get("detail", "")) for p in staging.rglob("*.dll") if p.parent.name.lower() == "plugins"
                        for info in [skse_plugin_info(p)] if info["verdict"] in ("REJECT", "LEGACY_SE_ONLY")]
            # A DLL the owner recorded in rules.known_rejected is loaded by another plugin (Scrambled Updates preloads Scrambled
            # Bugs and patches it at runtime), so SKSE's own refusal is expected; qa-verdict reads the same list.
            for dll in [n for n, _ in rejected if name_matches(n, rules["known_rejected"])]:
                report().add("KNOWN_REJECTED", "info", dll, "SKSE refuses it by itself; rules.known_rejected says another plugin loads it",
                             rule="known_rejected")
            rejected = [r for r in rejected if not name_matches(r[0], rules["known_rejected"])]
            if rejected and not args.allow_rejected:
                raise ModopsError("SKSE_REJECT", "SKSE would refuse: " + "; ".join(f"{n} ({d or 'legacy SE-only plugin'})" for n, d in rejected)
                                  + " — nothing installed")
            files = [p.relative_to(staging) for p in staging.rglob("*") if p.is_file()]
            print(f"{len(files)} files -> {target}")
            for p in files[:40]:
                print(f"  {p}")
            if len(files) > 40:
                print(f"  ... {len(files) - 40} more")
            if not files:
                raise ModopsError("EMPTY_INSTALL", "nothing to install")
            if args.dry_run:
                return
            write_install_meta(staging, args, archive, archive_sha, plan)
            commit_install(mo2, args, archive, archive_sha, staging, target, rules)
        finally:
            shutil.rmtree(staging, ignore_errors=True)


def commit_install(mo2: Path, args, archive: Path, archive_sha: str, staging: Path, target: Path, rules: dict):
    """Swap the staged folder and its stock record into place and edit the profiles; undo all of it on any failure."""
    stock_final = mo2 / "modops" / "stock" / args.name
    placed = stocked = False
    old_mod = old_stock = stock_tmp = None
    lists: dict[Path, bytes | None] = {}

    def keep(path: Path):
        if path not in lists:
            lists[path] = path.read_bytes() if path.exists() else None

    try:
        old_mod = swap_in(staging, target)
        placed = True
        stock_tmp = capture_stock(mo2, args.name, archive, archive_sha, target)
        old_stock = swap_in(stock_tmp, stock_final)
        stocked = True
        report().output(target / "meta.ini")
        report().output(stock_final / "manifest.json")
        per_profile = getattr(args, "replace_by_profile", None) or {}
        state = "disable" if args.disabled else (getattr(args, "state", None) or "enable")
        reference = getattr(args, "reference_states", None)
        enabled_in = []
        for profile in args.profile or []:
            path, lines, nl = read_modlist(mo2 / "profiles" / profile)
            old = per_profile.get(profile, args.replace)
            # The lists as they are before this edit are the reference unless a snapshot was named.
            ref_states = reference[profile] if reference is not None else states_from_lines(lines)
            enabled, rule, detail = decide_state(mo2, rules, args.name, old, ref_states, state)
            if rule != "ENTRY_STATE" or not enabled:
                note_state(args.name, profile, enabled, rule, detail)
            if enabled:
                enabled_in.append(profile)
            lines = [l for l in lines if l[1:] != args.name]
            entry = ("+" if enabled else "-") + args.name
            if old:
                idx = next((i for i, l in enumerate(lines) if l[1:] == old), None)
                if idx is None:
                    raise ModopsError("REPLACE_TARGET_MISSING", f"{profile}: mod to replace not found: {old}")
                lines[idx] = "-" + old
                lines.insert(idx, entry)
            else:
                lines.insert(1 if lines and lines[0].startswith("#") else 0, entry)
            keep(path)
            write_modlist(path, lines, nl)
            print(f"{profile}: {entry}" + (f" (replacing {old})" if old else " (highest priority)"))
        plugins = sorted(f.name for f in target.iterdir() if f.suffix.lower() in (".esp", ".esm", ".esl"))
        if args.activate_plugins and plugins and enabled_in:
            for profile in enabled_in:
                keep(mo2 / "profiles" / profile / "plugins.txt")
                keep(mo2 / "profiles" / profile / "loadorder.txt")
            activate_plugins(mo2, enabled_in, plugins, rules["lod_last"])
    except BaseException as exc:
        undo = []  # every step is tried; any that fails makes this a ROLLBACK_FAILED instead of a plain failure
        for path, data in lists.items():
            undo.append((f"restore {path.name}", (lambda p=path: p.unlink(missing_ok=True)) if data is None else
                         (lambda p=path, d=data: atomic_write(p, d))))
        if stocked:
            undo.append(("remove new stock record", lambda: shutil.rmtree(stock_final)))
        if old_stock:
            undo.append(("put back old stock record", lambda: os.rename(old_stock, stock_final)))
        if stock_tmp:
            undo.append(("remove stock staging", lambda: shutil.rmtree(stock_tmp, ignore_errors=True)))
        if placed:
            undo.append((f"remove mods/{args.name}", lambda: shutil.rmtree(target)))
        if old_mod:
            undo.append((f"put back old mods/{args.name}", lambda: os.rename(old_mod, target)))
        failed = []
        for what, step in undo:
            try:
                step()
            except OSError as err:
                failed.append(f"{what}: {err}")
        if failed:
            raise ModopsError("ROLLBACK_FAILED", f"install of {args.name} failed ({type(exc).__name__}: {exc}) and the rollback "
                              f"did not complete: {'; '.join(failed)}", "ROLLBACK_FAILED") from exc
        raise
    for aside in (old_mod, old_stock):
        if aside:
            shutil.rmtree(aside, ignore_errors=True)
            if aside.exists():
                report().add("ASIDE_NOT_DELETED", "warn", str(aside), "delete it after closing whatever holds its files")
    report().add("INSTALLED", "info", args.name, f"{archive.name} sha256 {archive_sha}")


# ---------------------------------------------------------------- plugins-check

GAME_DATA = local_setting("MODOPS_GAME_DATA", "game_data")


def plugin_masters(path: Path) -> list[str]:
    """MAST entries from a plugin's TES4 header; raises ValueError when the header is malformed."""
    with open(path, "rb") as fh:
        head = fh.read(24)
        if len(head) < 24 or head[:4] != b"TES4":
            raise ValueError("not a TES4 plugin")
        size = struct.unpack_from("<I", head, 4)[0]
        body = fh.read(size)
    if len(body) != size:
        raise ValueError(f"TES4 header truncated ({len(body)} of {size} bytes)")
    masters, pos, big = [], 0, None
    while pos + 6 <= len(body):
        kind, length = body[pos:pos + 4], struct.unpack_from("<H", body, pos + 4)[0]
        if kind == b"XXXX":  # carries the next subrecord's real size (over 65535 bytes, e.g. USSEP's ONAM)
            big = struct.unpack_from("<I", body, pos + 6)[0]
            pos += 10
            continue
        if big is not None:
            length, big = big, None
        data = body[pos + 6:pos + 6 + length]
        if len(data) != length:
            raise ValueError(f"subrecord {kind!r} truncated")
        if kind == b"MAST":
            masters.append(data.rstrip(b"\0").decode("cp1252"))
        pos += 6 + length
    return masters


def plugin_problems(mo2: Path, profile_dir: str, lod_last) -> tuple[list[tuple[str, str, str]], int]:
    """(problems as (kind, plugin, detail), number of active plugins checked) for one profile."""
    profile = mo2 / "profiles" / profile_dir
    _, lines, _ = read_modlist(profile)
    # modlist.txt lists the highest priority first; the winner of a file is the first enabled mod that has it.
    providers = {}
    for line in lines:
        if line.startswith("+") and not line.endswith("_separator"):
            mod_dir = mo2 / "mods" / line[1:]
            if mod_dir.is_dir():
                for f in mod_dir.iterdir():
                    if f.suffix.lower() in (".esp", ".esm", ".esl"):
                        providers.setdefault(f.name.lower(), f)
    for f in Path(GAME_DATA).iterdir():
        if f.suffix.lower() in (".esp", ".esm", ".esl"):
            providers.setdefault(f.name.lower(), f)
    order = [l.lstrip("*") for l in (profile / "plugins.txt").read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")]
    active = [l[1:] for l in (profile / "plugins.txt").read_text(encoding="utf-8").splitlines() if l.startswith("*")]
    implicit = ["Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm"]
    ccc = Path(GAME_DATA).parent / "Skyrim.ccc"  # Creation Club plugins the game loads implicitly
    if ccc.is_file():
        implicit += [l.strip() for l in ccc.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip() and l.strip().lower() in providers]
    load = [p for p in implicit if p.lower() in providers] + [p for p in active if p.lower() not in {i.lower() for i in implicit}]
    position = {p.lower(): i for i, p in enumerate(load)}
    problems = []
    for p in load:
        src = providers.get(p.lower())
        if src is None:
            problems.append(("ACTIVE_BUT_MISSING", p, "no enabled mod or Data file provides it"))
            continue
        try:
            masters = plugin_masters(src)
        except (ValueError, OSError) as exc:
            problems.append(("MALFORMED", p, f"{exc} ({src.parent.name})"))
            continue
        for m in masters:
            if m.lower() not in position:
                problems.append(("MISSING_MASTER", p, m + (" (present but inactive)" if m.lower() in providers else "")))
            elif position[m.lower()] > position[p.lower()]:
                problems.append(("MASTER_LOADS_LATER", p, m))
    listed = {o.lower() for o in order} | {i.lower() for i in implicit}
    for name, src in sorted(providers.items()):
        if name not in listed and src.parent.name != "Data":
            problems.append(("NOT_IN_PLUGINS_TXT", src.name, src.parent.name))
    for list_name in ("plugins.txt", "loadorder.txt"):
        path = profile / list_name
        names = [l.lstrip("*") for l in path.read_text(encoding="utf-8").splitlines() if l and not l.startswith("#")] if path.is_file() else []
        others = [i for i, n in enumerate(names) if not name_matches(n, lod_last)]
        for i, n in enumerate(names):
            if others and name_matches(n, lod_last) and i < others[-1]:
                problems.append(("LOD_NOT_LAST", n, f"{names[others[-1]]} loads after it ({list_name})"))
    return problems, len(load)


def cmd_plugins_check(args):
    mo2 = Path(args.mo2)
    problems, checked = plugin_problems(mo2, args.profile, load_rules(args.rules)["lod_last"])
    for kind, plugin, detail in problems:
        report().add(kind, "error", plugin, detail)
        print(f"{kind:20} {plugin:50} {detail}")
    print(f"{checked} active plugins checked; {len(problems)} problems")
    if args.json:
        write_json(args.json, [dict(kind=k, plugin=p, detail=d) for k, p, d in problems])
    return 1 if problems else 0


# ---------------------------------------------------------------- zhtw-check

# Characters that exist only in Simplified Chinese; ambiguous ones (斗 as in 斗篷, 于, 后, 里, 面) are left out.
SIMPLIFIED_ONLY = set("这们个为时来说对发会过没还进开关选择设显称装备级务战击伤药书门马龙剑与从众听读写记译让话语认识钱银铁钢锁链宝图帮军护杀给经结绿红蓝黄练")
# Conservative extension: common Simplified forms that Big5 (cp950) cannot encode, so Traditional text never has them.
SIMPLIFIED_ONLY |= set("见现当无专业东丝两严丢乐习乡买乱亏产亲亿仅仓侠侦债储兴养兽冲决况冻净减则刚创删别办动劳势区医华单卖卫历压厅县变号吗"
                       "启员响围国场块坚处头夺奖妈实将尔尘层属岁币师带帐应废库弹张归录彻忆态总恋恶惯户执扩扫扬抢报担拥拦拨挡挥损换掷携摄"
                       "摆敌数斩断旧晋暂术权条杨枪标栏树样桥梦检楼欢欧毕汇汉汤沟泪泽浅测济浑润涨渐湾温满滚灭灯灵灾炉点热烧爱爷牵犹狮独猎"
                       "献环琐疗监盖盘着矫码砖础碍积稳穷窃竖笔签简粮紧纠约纪纯纲纳纵线组细织终绑绕络绝统继续维绵综缓编缘缚罚罗罢义职联聪"
                       "肃肠肤肿胁脑脚脸节芜苍苏荣获莱营萨虑虚虾补衬袭观规视览觉计订讨训议讯讲许论访证评诉诊词试诗诚诞询该详误请诸谁调谈"
                       "谋谓谜谢谣谨谱贝负贡财责贤败货质贩贪贫购贯贵贸费贺资赋赌赎赏赐赔赖赚赛赞赠赢赵趋跃践踪躯车轨轩转轮软轰轻载轿较辅"
                       "辆辈辉辑输辖辞辩边达迁迈运远违连迟迹逊递逻遗邓邮邻郑酱酿释鉴针钉钓钟钥钦钻铃铜铠铲铸销锄锅锋错锦键锻镇镜长闪闭问"
                       "闯闲间闷闸闹闻阅队阳阴阵阶际陆陈险随隐难雾静顶项顺须顽顾顿颁预领频题颜额风飞饥饭饮饰饱饼馆驱驾驻驼验骑骗髅鱼鲁鲜"
                       "鸟鸣鸭鸿鹰齐齿龟")


def parse_translation(data: bytes) -> list[tuple[str, str]]:
    text = data.decode("utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else data.decode("utf-8-sig", "replace")
    return [tuple(line.split("\t", 1)) for line in text.splitlines() if "\t" in line]


def read_translation(path: Path) -> list[tuple[str, str]]:
    return parse_translation(path.read_bytes())


def mo2_game_dir(mo2: Path) -> Path | None:
    """The game folder from ModOrganizer.ini (gamePath=@ByteArray(<drive>:\\\\...)), or None when it is not recorded."""
    ini = mo2 / "ModOrganizer.ini"
    if not ini.is_file():
        return None
    m = re.search(r"^gamePath=(?:@ByteArray\()?(.*?)\)?\s*$", ini.read_bytes().decode("utf-8", "replace"), re.M)
    return Path(m.group(1).replace("\\\\", "\\")) if m and m.group(1) else None


def bsa_read(path: Path, name: str) -> bytes | None:
    """One file from a Skyrim BSA (v104/v105) whose data is stored uncompressed; None when the archive lacks it.
    A compressed or malformed entry fails closed (BSA_UNSUPPORTED): this reader never guesses at archive contents."""
    data = Path(path).read_bytes()

    def bad(why):
        return ModopsError("BSA_UNSUPPORTED", f"{path}: {why}")

    if len(data) < 36 or data[:4] != b"BSA\0":
        raise bad("not a BSA")
    version, offset, flags, folders, files, _, names_len = struct.unpack_from("<IIIIIII", data, 4)
    if version not in (104, 105) or not flags & 1 or not flags & 2:
        raise bad(f"version {version}, flags {flags:#x}")
    record = 24 if version == 105 else 16
    want_dir, _, want_file = name.replace("/", "\\").lower().rpartition("\\")
    try:  # every offset and length is checked: a truncated archive must never read as a smaller file list
        pos, entries = offset + folders * record, []
        if pos > len(data):
            raise bad("folder records run past the end")
        for i in range(folders):
            count = struct.unpack_from("<I", data, offset + i * record + 8)[0]
            length = data[pos]
            if length == 0 or pos + 1 + length > len(data) or data[pos + length] != 0:
                raise bad("bad folder name")
            folder = data[pos + 1:pos + length].decode("cp1252").lower()
            pos += 1 + length
            for _ in range(count):
                size, at = struct.unpack_from("<II", data, pos + 8)
                entries.append((folder, size, at))
                pos += 16
        if len(entries) != files or pos + names_len > len(data):
            raise bad("file records do not match the header")
        names = data[pos:pos + names_len].split(b"\0")
        if len(names) != files + 1 or names[-1] != b"":
            raise bad("file name block does not match the header")
        data_start = pos + names_len  # file data follows the name block; an offset into the metadata is corrupt
        for (folder, size, at), fname in zip(entries, names):
            if folder != want_dir or fname.decode("cp1252").lower() != want_file:
                continue
            if at < data_start:
                raise bad(f"{name}: data offset {at} points into the archive's records")
            if bool(flags & 4) != bool(size & 0x40000000):
                raise bad(f"{name} is stored compressed")
            size &= 0x3FFFFFFF
            if flags & 0x100:  # embedded file name before the data
                skip = data[at] + 1
                if skip > size:
                    raise bad(f"{name}: embedded name longer than the entry")
                at, size = at + skip, size - skip
            if at + size > len(data):
                raise bad(f"{name}: data runs past the end")
            return data[at:at + size]
    except (struct.error, IndexError, UnicodeDecodeError) as exc:
        raise bad(f"malformed ({exc})") from None
    return None


def game_translation(mo2: Path) -> list[tuple[str, str]] | None:
    """The game's own interface/translate_english.txt from Skyrim - Interface.bsa, or None when it cannot be read."""
    game = mo2_game_dir(mo2)
    bsa = game / "Data" / "Skyrim - Interface.bsa" if game else None
    if not bsa or not bsa.is_file():
        return None
    raw = bsa_read(bsa, "interface/translate_english.txt")
    return parse_translation(raw) if raw is not None else None


def cmd_zhtw_check(args):
    """Winning Interface/Translations/*_english.txt files: values still in English, or with Simplified-only characters.

    The game runs in English language mode with Traditional Chinese text, so every *_ENGLISH.txt that wins in the
    VFS is what players read.
    """
    mo2, rules = Path(args.mo2), load_rules(args.rules)
    winners = {rel: path for rel, (_, path) in translation_winners(mo2, args.profile).items()}
    files, total_left = [], 0
    for name, path in sorted(winners.items()):
        rows = read_translation(path)
        english = [k for k, v in rows if re.search(r"[A-Za-z]{3}", v) and not re.search(r"[㐀-鿿]", v)]
        simplified = [k for k, v in rows if SIMPLIFIED_ONLY & set(v)]
        mainland = [k for k, v in rows if mainland_terms(v, rules)]
        total_left += len(english)
        files.append({"file": name, "mod": path.parts[len((mo2 / "mods").parts)], "strings": len(rows), "english": len(english),
                      "simplified": len(simplified), "mainland": len(mainland), "examples": (english + simplified + mainland)[:args.show]})
    for r in files:
        if r["english"] or r["simplified"] or r["mainland"]:
            report().add("ZHTW_UNTRANSLATED", "warn", r["file"], f"{r['english']} English, {r['simplified']} Simplified, "
                         f"{r['mainland']} Mainland-term of {r['strings']} ({r['mod']})")
            print(f"{r['english']:4} EN {r['simplified']:3} SC {r['mainland']:3} CN /{r['strings']:4}  {r['file']}  ({r['mod']})  {r['examples']}")
    lost_rows = lost_translation_keys(mo2, args.profile, rules)
    lost = collections.Counter(x["file"] for x in lost_rows)
    for name, count in sorted(lost.items()):
        winner = next(x["winner"] for x in lost_rows if x["file"] == name)
        report().add("ZHTW_KEYS_LOST", "warn", name, f"{count} keys of lower-priority copies are missing from the winning copy in "
                     f"{winner}; the game shows them raw")
        print(f"{count:4} LOST        {name}  (winner {winner})")
    print(f"{len(files)} translation files, {sum(1 for r in files if not (r['english'] or r['simplified'] or r['mainland']))} fully zh-TW, "
          f"{total_left} English strings left, {sum(r['mainland'] for r in files)} with Mainland terms (rules.zhtw_terms), "
          f"{sum(lost.values())} keys lost to an older winning copy")
    if args.json:
        write_json(args.json, files)


# ---------------------------------------------------------------- zhtw-queue / zhtw-translate

# Format tokens a translation must carry over unchanged: printf and {n}/{name} fields, <tags>, $TOKENS, [PageBreak]
# and escaped \n / \t. A bare "%" (as in "50% damage") is not a token.
PLACEHOLDER = re.compile(r"%(?:\d+\$)?[-+#0]*\d*(?:\.\d+)?[sdifuxXeEgGc]|%%|\{\d*\}|\{[A-Za-z_]\w*\}|<[^<>]*>|\$[A-Za-z_]\w*"
                         r"|\[PageBreak\]|\\[nt]")


def is_untranslatable(text: str, rules: dict) -> bool:
    return any(re.fullmatch(p, text or "") for p in rules.get("untranslatable", []))


def validate_translation(source: str, target, rules: dict) -> list[str]:
    """Error codes for a proposed zh-TW string; empty means it passes. Deterministic: no model judges its own output."""
    if not isinstance(target, str) or not target.strip():
        return ["EMPTY"]
    errors, keep = [], is_untranslatable(source, rules)
    if not has_cjk(target) and not keep:
        errors.append("NO_CJK")
    if SIMPLIFIED_ONLY & set(target):
        errors.append("SIMPLIFIED")
    if sorted(PLACEHOLDER.findall(source)) != sorted(PLACEHOLDER.findall(target)):
        errors.append("PLACEHOLDER")
    ws = lambda s: (s[:len(s) - len(s.lstrip())], s[len(s.rstrip()):])
    if ws(source) != ws(target):
        errors.append("WHITESPACE")
    if re.search(r"[\t\r\n]", target):
        errors.append("RAW_CONTROL")
    if source.strip() and not keep and not 0.15 <= len(target) / len(source) <= 3.0:
        errors.append("LENGTH_RATIO")
    if keep and target != source:  # names, codes and key labels stay exactly as they are
        errors.append("UNTRANSLATABLE_CHANGED")
    for term, zh in rules.get("glossary", {}).items():
        if re.search(r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])", source, re.I) and zh not in target:
            errors.append("GLOSSARY:" + term)
    errors += ["MAINLAND:" + term for term in mainland_terms(target, rules)]
    return errors


def mainland_terms(text: str, rules: dict) -> list[str]:
    """rules.zhtw_terms keys (Mainland usage such as 默認 or 菜單) found in `text`. Phrases in rules.zhtw_terms_ok are
    correct Taiwan usage that merely contain a term (地圖標記, map marker, contains 圖標) and are masked first."""
    for phrase in rules.get("zhtw_terms_ok", []):
        text = text.replace(phrase, "\0")
    return [term for term in rules.get("zhtw_terms", {}) if term in text]


def queue_id(file: str, key: str) -> str:
    return hashlib.sha1(f"{file.lower()}|{key}".encode("utf-8")).hexdigest()


def translation_copies(mo2: Path, profile: str) -> dict[str, list[tuple[str, Path]]]:
    """{lower-case rel: [(mod, path), ...] from the highest priority down} for interface/translate_english.txt and
    interface/translations/*_english.txt in the profile's enabled mods."""
    _, lines, _ = read_modlist(mo2 / "profiles" / profile)
    copies: dict[str, list[tuple[str, Path]]] = {}
    for line in lines:
        if not line.startswith("+") or line.endswith("_separator"):
            continue
        root = mo2 / "mods" / line[1:]
        folder = next((c for c in root.glob("*") if c.name.lower() == "interface"), None) if root.is_dir() else None
        for p in sorted(folder.rglob("*")) if folder else []:
            rel = p.relative_to(root).as_posix().lower()
            if p.is_file() and (rel == "interface/translate_english.txt" or is_translation_file(rel)):
                copies.setdefault(rel, []).append((line[1:], p))
    return copies


def translation_winners(mo2: Path, profile: str) -> dict[str, tuple[str, Path]]:
    """{lower-case rel: (winning mod, path)} for interface/translate_english.txt and interface/translations/*_english.txt."""
    return {rel: found[0] for rel, found in translation_copies(mo2, profile).items()}


def is_translation_overlay(mod: str, rules: dict) -> bool:
    return name_matches(mod, rules.get("translation_overlays", [])) or (mod.lower() == (rules.get("translation_mod") or "").lower())


def lost_translation_keys(mo2: Path, profile: str, rules: dict) -> list[dict]:
    """Keys the authoritative copy of a translation file has and the winning copy lacks. The game reads only the winner, so
    such a key shows as its raw $NAME (2026-09-27: an older zh-TW translate_english.txt hid 160 keys, $CREATIONS among
    them). The keys that must be there: those of the highest-priority copy from a mod that is not a translation overlay
    (the mod version in use; overlay-sync drops keys it retired, and those stay dropped), and for translate_english.txt
    also those of the game's own file in Skyrim - Interface.bsa (Nordic UI ships an older copy without the 1.7 keys).
    With neither (a file that lives in a mod's BSA), the lowest-priority copy stands in. Each lost key comes with the text
    of the highest-priority copy below the winner that has it, else the game's own (English) text."""
    lost = []
    for rel, found in sorted(translation_copies(mo2, profile).items()):
        need: list[str] = []
        texts = {}
        mod_copy = next((c for c in found if not is_translation_overlay(c[0], rules)), None)
        authority = mod_copy is not None
        if mod_copy:
            need += [k for k, _ in read_translation(mod_copy[1])]
        for mod, path in found[1:]:
            for key, value in read_translation(path):
                texts.setdefault(key, (value, mod))
        if rel == "interface/translate_english.txt":
            game = game_translation(mo2)
            authority = authority or game is not None
            for key, value in game or []:
                need.append(key)
                texts.setdefault(key, (value, "Skyrim - Interface.bsa"))
        if not authority and len(found) > 1:  # an existing authority with no keys stays the authority
            need = [k for k, _ in read_translation(found[-1][1])]
        have = {k for k, _ in read_translation(found[0][1])}
        for key in need:
            if key not in have and key in texts:
                have.add(key)
                lost.append({"file": rel, "winner": found[0][0], "key": key, "value": texts[key][0], "from": texts[key][1]})
    return lost


def read_jsonl(path: Path) -> list:
    rows = []
    for n, line in enumerate(Path(path).read_bytes().decode("utf-8").splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ModopsError("JSONL_INVALID", f"{path}:{n}: {exc}") from None
    report().input(Path(path))
    return rows


def write_jsonl(path: Path, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    atomic_write(Path(path), "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8"))


def export_queue(mo2: Path, profile: str, rules: dict, overlay_logs=()) -> tuple[list[dict], int]:
    """(queue rows, excluded count): winning translation keys still in English, with Simplified characters or with
    Mainland terms (rules.zhtw_terms), plus the keys overlay-sync left in English. Keys or texts matching
    rules.untranslatable are left out."""
    rows, seen, excluded = [], set(), 0

    def add(file, mod, key, source, current):
        nonlocal excluded
        ident = queue_id(file, key)
        if ident in seen:
            return
        seen.add(ident)
        # A lost key (current None) must come back whatever its text, or the game shows the raw $NAME; for an
        # untranslatable text the validator accepts only the text itself and zhtw-translate never sends it to the model.
        if current is not None and is_untranslatable(source, rules):  # matched on the text: every MCM key itself starts with '$'
            excluded += 1
            return
        rows.append({"id": ident, "file": file.lower(), "mod": mod, "key": key, "source": source, "current": current})

    for rel, (mod, path) in sorted(translation_winners(mo2, profile).items()):
        for key, value in read_translation(path):
            if (re.search(r"[A-Za-z]{3}", value) and not has_cjk(value)) or SIMPLIFIED_ONLY & set(value) or mainland_terms(value, rules):
                add(rel, mod, key, value, value)
    for x in lost_translation_keys(mo2, profile, rules):  # current None: the winner lacks the key; import appends it
        add(x["file"], x["winner"], x["key"], x["value"], None)
    for log in overlay_logs:
        data = json.loads(Path(log).read_bytes().decode("utf-8"))
        report().input(Path(log))
        if not isinstance(data, dict) or data.get("schema") != "modops.overlay-log.v1":
            raise ModopsError("OVERLAY_LOG_INVALID", f"{log}: not a modops.overlay-log.v1")
        for q in data.get("queue", []):
            add(q["file"], q["mod"], q["key"], q["source"], q.get("current", q["source"]))
    return rows, excluded


def merge_translation_keys(base: bytes, updates: dict[str, str]) -> bytes:
    """Replace the values of `updates` keys in a translation file and append the missing ones; every other line keeps
    its text. Written as UTF-16 LE with BOM and CRLF."""
    text = base.decode("utf-16") if base[:2] in (b"\xff\xfe", b"\xfe\xff") else base.decode("utf-8-sig")
    lines = re.split(r"\r?\n", text)
    if lines and lines[-1] == "":
        lines.pop()
    done = set()
    for i, line in enumerate(lines):
        key = line.split("\t", 1)[0] if "\t" in line else None
        if key in updates and key not in done:
            lines[i] = f"{key}\t{updates[key]}"
            done.add(key)
    lines += [f"{k}\t{v}" for k, v in updates.items() if k not in done]
    return b"\xff\xfe" + "".join(l + "\r\n" for l in lines).encode("utf-16-le")


QUEUE_FIELDS = ("id", "file", "key", "source")


def check_row(row, rules) -> list[str]:
    if not isinstance(row, dict) or not all(isinstance(row.get(f), str) for f in QUEUE_FIELDS):
        return ["BAD_ROW"]
    if row["id"] != queue_id(row["file"], row["key"]):
        return ["BAD_ID"]
    try:
        safe_rel(row["file"])
    except ModopsError:
        return ["BAD_FILE"]
    if not is_translation_file(row["file"].lower()) and row["file"].lower() != "interface/translate_english.txt":
        return ["BAD_FILE"]
    return validate_translation(row["source"], row.get("target"), rules)


def cmd_zhtw_queue(args):
    """export: write the translation queue; import: merge validated translations into rules.translation_mod."""
    mo2 = Path(args.mo2)
    rules = load_rules(args.rules)
    if args.action == "export":
        if not args.out:
            raise ModopsError("USAGE", "zhtw-queue export needs --out")
        rows, excluded = export_queue(mo2, args.profile, rules, args.from_log or [])
        write_jsonl(Path(args.out), rows)
        report().add("ZHTW_QUEUE_EXPORTED", "info", str(args.out), f"{len(rows)} strings queued, {excluded} untranslatable left out")
        print(f"{len(rows)} strings -> {args.out}; {excluded} untranslatable names or codes left out")
        return
    if not args.in_file:
        raise ModopsError("USAGE", "zhtw-queue import needs --in")
    tmod = rules["translation_mod"]
    if not tmod:
        raise ModopsError("NO_TRANSLATION_MOD", "rules.translation_mod is not set")
    _, lines, _ = read_modlist(mo2 / "profiles" / args.profile)
    t_name = lookup_ci([l[1:] for l in lines if l[:1] in ("+", "-")], tmod)
    if t_name is None or ("+" + t_name) not in lines:
        raise ModopsError("TRANSLATION_MOD_DISABLED", f"{tmod} is not enabled in {args.profile}", "NEEDS_HUMAN")
    winners = translation_winners(mo2, args.profile)
    order = [l[1:] for l in lines if l[:1] in ("+", "-")]
    valid: dict[str, dict[str, str]] = {}
    remaining = []
    for row in read_jsonl(Path(args.in_file)):
        errors = check_row(row, rules)
        if not errors and row["file"].lower() not in winners and find_ci(mo2 / "mods" / t_name, row["file"]) is None:
            errors = ["BASE_MISSING"]  # neither the translation mod nor any enabled mod has this file
        if errors:
            remaining.append((row if isinstance(row, dict) else {"row": row}) | {"errors": errors})
        else:
            valid.setdefault(row["file"].lower(), {})[row["key"]] = row["target"]
    writes = {}
    for file, updates in sorted(valid.items()):
        winner = winners.get(file, (t_name, None))[0]
        if winner != t_name and order.index(t_name) > order.index(winner):
            remaining += [{"id": queue_id(file, k), "file": file, "key": k, "target": v, "errors": ["TRANSLATION_MOD_BELOW"]}
                          for k, v in updates.items()]
            continue
        existing = find_ci(mo2 / "mods" / t_name, file)
        if existing is not None and existing.is_file():  # merge into the translation mod's own copy
            base, target = existing.read_bytes(), existing
        else:  # start from the whole winning file: the new copy replaces it in the game's view
            path = winners[file][1]
            base, target = path.read_bytes(), mo2 / "mods" / t_name / path.relative_to(mo2 / "mods" / winner)
        writes[target] = merge_translation_keys(base, updates)
        report().add("ZHTW_IMPORTED", "info", target.relative_to(mo2).as_posix(), f"{len(updates)} strings")
        print(f"{'write' if args.apply else 'would write'} {target.relative_to(mo2).as_posix()}: {len(updates)} strings")
    remaining_path = Path(args.remaining) if args.remaining else Path(args.in_file).with_name(Path(args.in_file).stem + ".remaining.jsonl")
    write_jsonl(remaining_path, remaining)
    if remaining:
        report().human("ZHTW_INVALID_ROWS", f"{len(remaining)} translations failed validation and stay in {remaining_path}")
    report().add("VALIDATED_NOT_REVIEWED", "info", tmod, f"{sum(len(u) for u in valid.values())} strings passed the validator; "
                 "validated, not reviewed")
    print(f"{sum(len(u) for u in valid.values())} valid, {len(remaining)} left in {remaining_path}")
    if not args.apply or not writes:
        return
    require_tools_closed()
    rels = {p: p.relative_to(mo2).as_posix() for p in writes}
    snap = auto_snapshot(mo2, "zhtw-import", [], extra=[r for p, r in rels.items() if p.is_file()],
                         created=[r for p, r in rels.items() if not p.exists()])
    report().rollback = {"snapshot": str(snap)}
    for path, data in writes.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(path, data)


llm_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open  # never through a proxy; tests may replace


MODEL_CONFIG = Path(os.environ.get("APPDATA", str(Path.home()))) / "SkyrimModOps" / "model.json"


def dpapi_unprotect(blob: bytes) -> bytes:
    """Decrypt a CryptProtectData blob written by the launcher's model tab for this Windows user."""
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    src = BLOB(len(blob), ctypes.cast(ctypes.create_string_buffer(blob, len(blob)), ctypes.POINTER(ctypes.c_char)))
    out = BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise ModopsError("MODEL_KEY_UNREADABLE", "the saved API key cannot be decrypted by this Windows user")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def apply_model_config(path: Path = None):
    """Fill MODOPS_LLM_* from the launcher's model.json when the environment does not set them. A cloud choice
    made there is the owner's explicit opt-in, so it also allows a remote endpoint."""
    path = Path(path or MODEL_CONFIG)
    if os.environ.get("MODOPS_LLM_BASE_URL") or os.environ.get("MODOPS_NO_MODEL_CONFIG") == "1" or not path.is_file():
        return
    try:
        cfg = json.loads(path.read_bytes().decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return
    if not isinstance(cfg, dict) or not cfg.get("base_url") or not cfg.get("model"):
        return
    os.environ["MODOPS_LLM_BASE_URL"] = str(cfg["base_url"])
    os.environ["MODOPS_LLM_MODEL"] = str(cfg["model"])
    if cfg.get("api_key_dpapi") and not os.environ.get("MODOPS_LLM_API_KEY"):
        import base64
        os.environ["MODOPS_LLM_API_KEY"] = dpapi_unprotect(base64.b64decode(cfg["api_key_dpapi"])).decode("utf-8")
    if cfg.get("remote") is True:  # only a literal true; "false" or 1 is no consent (review 2026-09-28)
        os.environ["MODOPS_LLM_ALLOW_REMOTE"] = "1"


def check_local_model(base_url: str, model: str, allow_remote: bool = False):
    """Any model the owner picks is allowed (the owner lifted the Qwen/Terra ban on 2026-09-26); an endpoint that is not
    on this machine needs --allow-remote, because a cloud model is the owner's explicit choice and may cost money."""
    if not model:
        raise ModopsError("MODEL_MISSING", "name the model with --model or MODOPS_LLM_MODEL")
    parts = urllib.parse.urlsplit(base_url or "")
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ModopsError("BAD_ENDPOINT", f"not an http(s) endpoint: {base_url!r}; set --endpoint or MODOPS_LLM_BASE_URL")
    host = parts.hostname
    try:
        local = ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = host.lower() == "localhost"
    if not local and not (allow_remote or os.environ.get("MODOPS_LLM_ALLOW_REMOTE") == "1"):
        raise ModopsError("ENDPOINT_NOT_LOCAL", f"{host} is not a loopback address; pass --allow-remote to use it")


LLM_SYSTEM = ("You translate Skyrim mod interface strings from English into Traditional Chinese as used in Taiwan (zh-TW). "
              "Never use Simplified Chinese characters. Keep every placeholder exactly: %s %d %.1f {0} {name} <tags> $TOKENS "
              "[PageBreak] and the escaped \\n and \\t sequences, and keep leading and trailing spaces. Do not add explanations. "
              "Reply with only a JSON array of objects {\"id\": ..., \"target\": ...}, one per input row.")


def first_json_array(text: str):
    """The first balanced JSON array in `text` that parses, or None."""
    for start in (i for i, ch in enumerate(text or "") if ch == "["):
        depth, in_str, esc = 0, False, False
        for end in range(start, len(text)):
            ch = text[end]
            if in_str:
                esc, in_str = (False, in_str) if esc else (ch == "\\", ch != '"')
                continue
            if ch == '"':
                in_str = True
            elif ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    try:
                        value = json.loads(text[start:end + 1])
                    except json.JSONDecodeError:
                        break
                    if isinstance(value, list):
                        return value
                    break
    return None


def llm_chat(base_url: str, model: str, messages: list, timeout: float, usage: dict) -> str | None:
    """One chat/completions request; the reply text, or None when the reply is not the expected JSON shape."""
    headers = {"Content-Type": "application/json"}
    if os.environ.get("MODOPS_LLM_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["MODOPS_LLM_API_KEY"]
    body = json.dumps({"model": model, "temperature": 0, "messages": messages}).encode("utf-8")
    req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions", data=body, headers=headers)
    started = time.monotonic()
    usage["requests"] += 1
    try:
        with llm_open(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as exc:
        raise ModopsError("LLM_HTTP", f"{base_url}: HTTP {exc.code}") from None
    except (urllib.error.URLError, OSError) as exc:
        raise ModopsError("ENDPOINT_UNREACHABLE", f"{base_url}: {exc}") from None
    finally:
        usage["seconds"] = round(usage["seconds"] + time.monotonic() - started, 3)
    try:
        reply = json.loads(raw.decode("utf-8"))
        for k in ("prompt_tokens", "completion_tokens"):
            usage[k] += int((reply.get("usage") or {}).get(k) or 0)
        return reply["choices"][0]["message"]["content"]
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, IndexError, TypeError, AttributeError, ValueError):
        return None


# The official Claude Code CLI on the owner's Claude subscription (owner decision 2026-09-28). No documented control stops
# a `claude -p` request from billing usage credits, and nothing machine-readable says whether they are on; the owner's
# saved statement that they are off (launcher model page) is required before any request, isUsingOverage is checked after
# each one and stops the run, and the owner accepted that residual risk. Fable, Opus, fast mode and 1M-context models
# are refused because they can bill usage credits without asking. Never --bare: it ignores the subscription sign-in.
CLAUDE_SUBSCRIPTION = "claude-code:subscription"  # the --endpoint / MODOPS_LLM_BASE_URL value that selects this translator
CLAUDE_MODELS = {"haiku": "claude-haiku-", "sonnet": "claude-sonnet-"}  # alias -> the model id it must resolve to
CLAUDE_PLANS = ("pro", "max")
CLAUDE_SETTINGS = '{"disableAllHooks":true,"enabledPlugins":{"agents-md@builtin":false}}'
CLAUDE_OUTPUT_LIMIT = 16 << 20
# Managed policy (HKLM/HKCU registry and the system folder): it can run hooks, helpers and an API key that neither
# restricted nor safe mode switches off, so any policy present, or a place that cannot be checked, is refused. Tests replace these.
CLAUDE_POLICY_KEY = r"SOFTWARE\Policies\ClaudeCode"
CLAUDE_POLICY_DIR = Path(os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files") / "ClaudeCode"


def claude_cli() -> list[str]:
    """The official CLI executable from its two install places (the npm package, checked by name, or the native
    installer); never a .cmd/.ps1 shim or a PATH lookup. Tests replace this."""
    if os.environ.get("APPDATA"):
        pkg = Path(os.environ["APPDATA"]) / "npm" / "node_modules" / "@anthropic-ai" / "claude-code"
        try:
            official = json.loads((pkg / "package.json").read_bytes().decode("utf-8-sig")).get("name") == "@anthropic-ai/claude-code"
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError):
            official = False
        if official and (pkg / "bin" / "claude.exe").is_file():
            return [str(pkg / "bin" / "claude.exe")]
    native = Path.home() / ".local" / "bin" / "claude.exe"
    if native.is_file():
        return [str(native)]
    raise ModopsError("CLAUDE_CLI_MISSING", "the official Claude Code CLI is not installed (npm package @anthropic-ai/claude-code "
                      "or the native installer)", "NEEDS_HUMAN")


def claude_env() -> dict:
    """The CLI's environment. A variable that could replace the subscription sign-in with an API key, a token or another
    provider is refused, never silently dropped; Claude Code's own session variables (set when this runs inside Claude
    Code) are dropped."""
    bad = sorted(k for k, v in os.environ.items() if v and (k.upper().startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_"))
                                                         or k.upper() in ("CLAUDE_CODE_OAUTH_TOKEN", "MODOPS_LLM_API_KEY")))
    if bad:
        raise ModopsError("CLAUDE_ENV_OVERRIDE", "these variables could send the requests to an API key or another provider "
                          "instead of the subscription; unset them: " + ", ".join(bad))
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("ANTHROPIC_", "CLAUDE_CODE_", "CLAUDECODE", "CLAUDE_AGENT_SDK"))}
    env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
    env["CLAUDE_CODE_DISABLE_FAST_MODE"] = "1"
    # every CLI call, `auth status` included, reads only managed settings (refused below) and --settings: an API key or a
    # credential helper in the user's settings is ignored (auth-only check of CLI 2.1.283, 2026-09-28)
    env["CLAUDE_CODE_RESTRICTED"] = "1"
    env["CLAUDE_CODE_SAFE_MODE"] = "1"
    return env


def claude_policy():
    """Refuses when a Claude Code managed policy exists in the registry (64-bit view) or the system folder, or when one of
    those places cannot be checked; nothing is started then."""
    import winreg
    found = []
    for hive, name in ((winreg.HKEY_LOCAL_MACHINE, "HKLM"), (winreg.HKEY_CURRENT_USER, "HKCU")):
        try:
            winreg.CloseKey(winreg.OpenKey(hive, CLAUDE_POLICY_KEY, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY))
            found.append(f"{name}\\{CLAUDE_POLICY_KEY}")
        except FileNotFoundError:
            pass
        except OSError:
            found.append(f"{name}\\{CLAUDE_POLICY_KEY} (unreadable)")
    for name in ("managed-settings.json", "managed-settings.d", "managed-mcp.json"):
        try:
            os.stat(CLAUDE_POLICY_DIR / name)
            found.append(str(CLAUDE_POLICY_DIR / name))
        except (FileNotFoundError, NotADirectoryError):
            pass
        except OSError:
            found.append(f"{CLAUDE_POLICY_DIR / name} (unreadable)")
    if found:
        raise ModopsError("CLAUDE_MANAGED_POLICY", "a Claude Code managed policy can run hooks, helpers or an API key that this "
                          "translator cannot switch off; nothing was started: " + ", ".join(found))


def claude_attestation():
    """The owner's statement saved by the launcher's model page: usage credits are off at claude.ai Settings > Usage and
    the owner accepts that this tool cannot verify it before a request. Read from model.json on every run; no argument
    or environment variable stands in for it."""
    try:
        cfg = json.loads(Path(MODEL_CONFIG).read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        cfg = None
    if not (isinstance(cfg, dict) and cfg.get("provider") == "claude-subscription" and cfg.get("base_url") == CLAUDE_SUBSCRIPTION
            and cfg.get("usage_credits_disabled_attested") is True and cfg.get("residual_risk_accepted") is True
            and isinstance(cfg.get("attested_at"), str) and cfg["attested_at"] and "api_key_dpapi" not in cfg):
        raise ModopsError("CLAUDE_NOT_ATTESTED", "the Claude subscription translator needs the owner's statement on the launcher's "
                          "model page that usage credits are off at claude.ai Settings > Usage; no request was sent", "NEEDS_HUMAN")


class WinJob:
    """A kill-on-close Windows job holding a process started suspended, so none of its descendants can start outside it."""

    def __init__(self, proc):
        import ctypes
        from ctypes import wintypes
        self.ctypes, self.k32 = ctypes, ctypes.WinDLL("kernel32", use_last_error=True)
        k32, H = self.k32, wintypes.HANDLE
        k32.CreateJobObjectW.restype, k32.CreateJobObjectW.argtypes = H, [ctypes.c_void_p, ctypes.c_wchar_p]
        k32.SetInformationJobObject.argtypes = [H, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.QueryInformationJobObject.argtypes = [H, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
        k32.AssignProcessToJobObject.argtypes = [H, H]
        k32.TerminateJobObject.argtypes = [H, wintypes.UINT]
        k32.CloseHandle.argtypes = [H]
        ntdll = ctypes.WinDLL("ntdll")
        ntdll.NtResumeProcess.argtypes = [H]
        self.resume_process = ntdll.NtResumeProcess

        class Basic(ctypes.Structure):
            _fields_ = [("user", ctypes.c_int64), ("job", ctypes.c_int64), ("flags", wintypes.DWORD), ("min_ws", ctypes.c_size_t),
                        ("max_ws", ctypes.c_size_t), ("active_limit", wintypes.DWORD), ("affinity", ctypes.c_size_t),
                        ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("proc_mem", ctypes.c_size_t), ("job_mem", ctypes.c_size_t),
                        ("peak_proc", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]
        self.proc, self.handle = proc, k32.CreateJobObjectW(None, None)
        limits = Extended()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.handle or not k32.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)) \
                or not k32.AssignProcessToJobObject(self.handle, int(proc._handle)):
            self.close()
            raise OSError("job object")

    def resume(self):
        if self.resume_process(int(self.proc._handle)) != 0:
            raise OSError("resume")

    def active(self) -> int:
        ctypes = self.ctypes

        class Accounting(ctypes.Structure):
            _fields_ = [("times", ctypes.c_int64 * 4), ("faults", ctypes.c_uint32), ("total", ctypes.c_uint32),
                        ("active", ctypes.c_uint32), ("terminated", ctypes.c_uint32)]
        info = Accounting()
        ok = self.handle and self.k32.QueryInformationJobObject(self.handle, 1, ctypes.byref(info), ctypes.sizeof(info), None)
        return info.active if ok else -1

    def terminate(self) -> bool:
        """Ends every process in the job; True once none is left (checked for up to 10 s)."""
        if self.handle:
            self.k32.TerminateJobObject(self.handle, 1)
        for _ in range(100):
            if self.active() == 0:
                return True
            time.sleep(0.1)
        return False

    def close(self):
        if self.handle:
            self.k32.CloseHandle(self.handle)
            self.handle = None


def run_claude(argv: list, stdin: bytes, cwd: str, env: dict, timeout: float, on_event=None) -> tuple[int, bytes]:
    if os.name != "nt":
        raise ModopsError("CLAUDE_UNSUPPORTED", "the Claude subscription translator runs on Windows only")
    claude_policy()  # before every start, the auth check included
    return run_cli("CLAUDE", argv, stdin, cwd, env, timeout, on_event)


def run_cli(tag: str, argv: list, stdin: bytes, cwd: str, env: dict, timeout: float, on_event=None,
            limit: int = CLAUDE_OUTPUT_LIMIT) -> tuple[int, bytes]:
    """Run a subscription CLI (or install-new-modlist's 7-Zip) in a kill-on-close job with a hard deadline; error codes start
    with tag. With on_event, every stdout line must be a JSON object and goes to on_event, which raises to stop the run;
    otherwise stdout (at most limit bytes) is returned.
    The whole process tree is ended when the run stops, times out or finishes, and a tree that cannot be proven gone is
    an error. stderr is counted, never kept or shown: it can name the account."""
    if os.name != "nt":
        raise ModopsError(tag + "_UNSUPPORTED", "the subscription translators run on Windows only")
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env=env,
                            creationflags=0x08000000 | 0x00000004)  # CREATE_NO_WINDOW | CREATE_SUSPENDED
    try:
        job = WinJob(proc)
    except OSError:
        proc.kill()
        proc.wait()
        raise ModopsError(tag + "_CLEANUP_UNPROVEN", "the CLI could not be placed in a job object; nothing was sent") from None
    lines, raw, stopped, code = queue.Queue(), [], None, None

    def read_out():
        total = 0
        try:
            while True:
                line = proc.stdout.readline(limit)
                total += len(line)
                if not line or total > limit:
                    break
                lines.put(line)
        except (OSError, ValueError):
            line = None
        lines.put(b"" if line else None)

    def read_err():
        try:
            while proc.stderr.read(1 << 16):
                pass
        except (OSError, ValueError):
            pass

    def write_in():
        try:
            proc.stdin.write(stdin)
            proc.stdin.close()
        except (OSError, ValueError):
            pass
    threads = [threading.Thread(target=fn, daemon=True) for fn in (read_out, read_err, write_in)]
    deadline = time.monotonic() + timeout
    try:
        job.resume()
        for t in threads:
            t.start()
        while True:
            try:
                line = lines.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                raise ModopsError(tag + "_TIMEOUT", f"the CLI did not finish within {timeout:g} s") from None
            if line is None:
                break
            if line == b"":
                raise ModopsError(tag + "_OUTPUT_INVALID", f"the CLI wrote more than {limit} bytes of output")
            if on_event is None:
                raw.append(line)
                continue
            if not line.strip():
                continue
            try:
                event = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ModopsError(tag + "_OUTPUT_INVALID", "the CLI wrote a line that is not JSON") from None
            if not isinstance(event, dict):
                raise ModopsError(tag + "_OUTPUT_INVALID", "the CLI wrote an event that is not a JSON object")
            on_event(event)
        code = proc.wait(timeout=max(0.1, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        stopped = ModopsError(tag + "_TIMEOUT", f"the CLI did not exit within {timeout:g} s")
    except ModopsError as exc:
        stopped = exc
    except OSError:
        stopped = ModopsError(tag + "_CLEANUP_UNPROVEN", "the CLI could not be resumed inside its job object")
    finally:
        gone = job.terminate()
        job.close()
        if gone:
            try:
                proc.wait(timeout=5)  # reap the ended process, so its handle is not left open
            except subprocess.TimeoutExpired:
                pass
        for t in threads:  # the pipes reach end of file once the tree is gone
            if t.is_alive():
                t.join(5)
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            try:
                stream.close()
            except OSError:
                pass
    if not gone:
        raise ModopsError(tag + "_CLEANUP_UNPROVEN", "a CLI process is still running after the job was ended")
    if stopped:
        raise stopped
    return code, b"".join(raw)


def cli_folder_cleanup(path: str):
    """Removes the CLI's empty working folder; a virus scanner can hold a file in it for a moment after the tree ended."""
    for _ in range(50):
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            return
        time.sleep(0.1)


def claude_auth_status(exe: list, env: dict) -> dict:
    """`claude auth status --json`, read locally, never a model request: signed in on claude.ai, first-party, a Pro or
    Max plan. Only those four fields are kept; the email and organisation fields are dropped unread."""
    cwd = tempfile.mkdtemp(prefix="modops-claude-")
    try:
        code, out = run_claude(exe + ["auth", "status", "--json"], b"", cwd, env, 60)
    finally:
        cli_folder_cleanup(cwd)
    try:
        data = json.loads(out.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        data = None
    data = data if isinstance(data, dict) else {}
    state = {k: data.get(k) for k in ("loggedIn", "authMethod", "apiProvider", "subscriptionType")}
    if state["loggedIn"] is not True or code != 0:  # exit 0 only when signed in (CLI reference)
        raise ModopsError("CLAUDE_NOT_SIGNED_IN", "sign in yourself: run claude in a terminal and use /login with your Claude "
                          f"subscription (auth status exit {code})", "NEEDS_HUMAN")
    if state["authMethod"] != "claude.ai" or state["apiProvider"] != "firstParty" or state["subscriptionType"] not in CLAUDE_PLANS:
        raise ModopsError("CLAUDE_NOT_SUBSCRIPTION", "the CLI is not signed in with a Claude Pro or Max subscription on claude.ai "
                          f"(authMethod {state['authMethod']!r}, apiProvider {state['apiProvider']!r}, plan "
                          f"{state['subscriptionType']!r}); no request was sent")
    return state


def check_claude_subscription(model: str, allow_remote: bool) -> tuple[list, dict]:
    """Every check that needs no model request; the CLI command and environment when all pass."""
    if model not in CLAUDE_MODELS:
        raise ModopsError("CLAUDE_MODEL_NOT_ALLOWED", f"{model!r}: the subscription translator takes only {', '.join(CLAUDE_MODELS)}; "
                          "Fable, Opus, fast mode and 1M-context models can bill usage credits")
    if not (allow_remote or os.environ.get("MODOPS_LLM_ALLOW_REMOTE") == "1"):
        raise ModopsError("ENDPOINT_NOT_LOCAL", "the Claude subscription is a cloud model; pass --allow-remote or choose it on the "
                          "launcher's model page")
    claude_attestation()
    env = claude_env()
    exe = claude_cli()
    claude_auth_status(exe, env)
    return exe, env


def claude_chat(cli: tuple, model: str, system: str, user: str, timeout: float, usage: dict) -> str | None:
    """One translation request through the CLI with no tools, MCP servers, plugins, skills, hooks or commands, from an
    empty folder; the reply text, or None when it has no text. Any sign of a tool, another model, fast mode or usage
    credits ends the process tree and stops the run."""
    exe, env = cli
    prefix, seen = CLAUDE_MODELS[model], {"init": False, "overage": False, "result": None}

    def stop(code, detail, status="FAIL"):
        raise ModopsError(code, detail + "; the run stopped", status)

    def check_model(mid, prefixes=(prefix,)):
        if not (isinstance(mid, str) and mid.startswith(prefixes) and "[" not in mid):
            stop("CLAUDE_MODEL_MISMATCH", f"{model} ran as {mid!r}")

    def on_event(ev):
        kind, sub = ev.get("type"), ev.get("subtype")
        if kind == "system" and isinstance(sub, str) and sub.startswith("hook_"):  # safe mode leaves managed hooks on
            stop("CLAUDE_UNSAFE_SESSION", f"a hook ran ({sub})")
        if not seen["init"]:
            if (kind, sub) != ("system", "init"):
                stop("CLAUDE_OUTPUT_INVALID", f"the first event is {kind}/{sub}, not system/init")
            unsafe = [k for k in ("tools", "mcp_servers", "plugins", "skills", "slash_commands") if ev.get(k) != []]
            unsafe += [k for k, want in (("apiKeySource", ("none",)), ("permissionMode", ("dontAsk",)),
                                         ("fast_mode_state", (None, "off"))) if ev.get(k) not in want]
            if unsafe:
                stop("CLAUDE_UNSAFE_SESSION", "the session did not start locked down: " + ", ".join(unsafe))
            check_model(ev.get("model"))
            seen["init"] = True
        elif kind == "system":
            if sub == "init":
                stop("CLAUDE_OUTPUT_INVALID", "a second session started")
            # seen in the 2026-09-28 runs (thinking_tokens, commands_changed) or documented for -p (api_retry); nothing else
            if not (sub in ("thinking_tokens", "api_retry") or (sub == "commands_changed" and ev.get("commands") == [])):
                stop("CLAUDE_OUTPUT_INVALID", f"unexpected system event {sub!r}")
        elif kind == "assistant":
            msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
            if ev.get("error"):
                stop("CLAUDE_REQUEST_FAILED", f"the request failed ({ev.get('error')!r})")
            check_model(msg.get("model"))
            kinds = [b.get("type") if isinstance(b, dict) else None for b in (msg.get("content") or [None])]
            if any(k not in ("text", "thinking", "redacted_thinking") for k in kinds):
                stop("CLAUDE_TOOL_USE", f"the reply contains {sorted(set(map(str, kinds)))}, not only text")
        elif kind == "rate_limit_event":
            info = ev.get("rate_limit_info") if isinstance(ev.get("rate_limit_info"), dict) else {}
            if info.get("isUsingOverage") is not False:
                stop("CLAUDE_USAGE_CREDITS", "the request used usage credits or did not say it did not; turn usage credits off at "
                     "claude.ai Settings > Usage before translating again", "NEEDS_HUMAN")
            if info.get("status") == "rejected":
                stop("CLAUDE_LIMIT_REACHED", "the subscription's usage limit is reached; translate again after it resets", "DEFER")
            seen["overage"] = True
        elif kind == "result":
            u = ev.get("usage") if isinstance(ev.get("usage"), dict) else {}
            tools = u.get("server_tool_use") if isinstance(u.get("server_tool_use"), dict) else {}
            if ev.get("subtype") != "success" or ev.get("is_error") is not False or not isinstance(ev.get("result"), str):
                stop("CLAUDE_REQUEST_FAILED", f"the request ended as {ev.get('subtype')!r}")
            if ev.get("num_turns") != 1 or ev.get("permission_denials") != [] or any(tools.values()) \
                    or u.get("speed") not in (None, "standard"):
                stop("CLAUDE_TOOL_USE", "the request took more than one plain turn")
            models = ev.get("modelUsage", {})
            if not isinstance(models, dict):
                stop("CLAUDE_OUTPUT_INVALID", "modelUsage is not an object")
            for mid in models:  # a small helper request may run on the other allowed model
                check_model(mid, tuple(CLAUDE_MODELS.values()))
            seen["result"] = ev
        else:
            stop("CLAUDE_OUTPUT_INVALID", f"unexpected event {kind!r}")
    argv = exe + ["-p", "--safe-mode", "--restricted", "--tools", "", "--strict-mcp-config", "--disallowedTools", "mcp__*",
                  "--disable-slash-commands", "--no-session-persistence", "--settings", CLAUDE_SETTINGS, "--permission-mode", "dontAsk",
                  "--permission-prompts", "none", "--system-prompt-file", "", "--model", model, "--output-format", "stream-json", "--verbose"]
    started = time.monotonic()
    usage["requests"] += 1
    cwd = tempfile.mkdtemp(prefix="modops-claude-")
    try:
        prompt = Path(cwd) / "system.txt"
        prompt.write_text(system, encoding="utf-8")
        argv[argv.index("--system-prompt-file") + 1] = str(prompt)
        code, _ = run_claude(argv, user.encode("utf-8"), cwd, env, timeout, on_event)
    finally:
        cli_folder_cleanup(cwd)
        usage["seconds"] = round(usage["seconds"] + time.monotonic() - started, 3)
    result = seen["result"]
    if code != 0 or result is None:
        raise ModopsError("CLAUDE_REQUEST_FAILED", f"the CLI exited {code} without a result; the run stopped")
    if not seen["overage"]:
        raise ModopsError("CLAUDE_USAGE_CREDITS", "the CLI did not report whether usage credits were used; the run stopped", "NEEDS_HUMAN")
    u = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    for key, src in (("prompt_tokens", "input_tokens"), ("completion_tokens", "output_tokens")):
        usage[key] += u[src] if isinstance(u.get(src), int) else 0
    return result["result"]


# The official Gemini CLI signed in with the owner's Google account (owner decision 2026-09-28), run from a home this
# toolkit owns (GEMINI_CLI_HOME) that the owner connects once by hand. The controls below were read in the 0.61.0 bundle
# (private-evidence/reviews/multi-subscription-20260928/PROVIDER-DECISION.md), so no other version is started:
# `tools.core: []` registers no built-in tool, an untrusted workspace (GEMINI_CLI_TRUST_WORKSPACE=false) starts no MCP
# server, hooks and skills are off, and with billing.overageStrategy "never" no request asks for paid AI credits. The CLI
# reads `@path` in the prompt by itself, outside the tool list, so the payload never carries a raw @ (JSON \u0040 instead).
GEMINI_SUBSCRIPTION = "gemini-cli:google-account"  # the --endpoint / MODOPS_LLM_BASE_URL value that selects this translator
GEMINI_VERSION = "0.61.0"
GEMINI_MODELS = ("flash", "pro")  # the CLI's own aliases; "auto" adds a routing request
GEMINI_SETTINGS = {
    "security": {"auth": {"selectedType": "oauth-personal", "enforcedType": "oauth-personal"}, "disableYoloMode": True,
                 "folderTrust": {"enabled": False}},  # off: the headless check would abort; the environment keeps it untrusted
    "billing": {"overageStrategy": "never"},
    "tools": {"core": [], "sandbox": False},
    "skills": {"enabled": False},  # skills register activate_skill outside tools.core
    "hooksConfig": {"enabled": False},
    "experimental": {"enableAgents": False, "autoMemory": False, "dynamicModelConfiguration": False},  # fixed resolveModel table
    "context": {"includeDirectoryTree": False},
    "model": {"maxSessionTurns": 1, "skipNextSpeakerCheck": True, "disableLoopDetection": True},
    "privacy": {"usageStatisticsEnabled": False},
    "telemetry": {"enabled": False},
    "general": {"enableAutoUpdate": False, "enableAutoUpdateNotification": False, "checkpointing": {"enabled": False}},
    "ide": {"enabled": False},
    "advanced": {"ignoreLocalEnv": True},
}
# The concrete models each alias runs as in 0.61.0 with the Google sign-in (resolveModel with or without preview access
# and the latest-Flash flag, the Code Assist mapping gemini-3.5-flash -> gemini-3-flash): the only names stats.models may
# hold. A -p run has no fallback handler, so a Pro request never continues on Flash; a helper request (compression,
# summaries) on another model is refused as well.
GEMINI_RESULT_MODELS = {"flash": ("gemini-3.8-flash", "gemini-3-flash-preview", "gemini-3.5-flash", "gemini-3-flash"),
                        "pro": ("gemini-3.1-pro-preview", "gemini-3-pro-preview", "gemini-2.5-pro")}
# Files in the home the CLI would add to every request (instructions, variables, extensions with context and MCP servers).
GEMINI_UNSAFE = (".env", ".gemini/.env", ".gemini/GEMINI.md", ".gemini/extensions")
# The empty folder inside the home that the owner signs in from, so no project settings, hooks or extensions load then.
GEMINI_WORKSPACE = "signin-workspace"
# What the pinned CLI's cacheCredentials() writes after "Sign in with Google": google-auth-library's token response
# (expires_in turned into expiry_date). It never writes type, client, project, key or token-URL fields, which ADC,
# service-account and external-account files carry, so any other field is refused.
GEMINI_CREDENTIAL_FIELDS = {"access_token": str, "refresh_token": str, "id_token": str, "scope": str, "token_type": str,
                            "expiry_date": (int, float), "expires_in": (int, float), "refresh_token_expires_in": (int, float)}
GEMINI_CREDENTIAL_LIMIT = 64 << 10
# How far the containment check walks the home (the CLI reads and writes all of it); past this it refuses, so the check
# stays bounded. Each translation request adds a few entries under .gemini/tmp and .gemini/history.
GEMINI_HOME_DEPTH, GEMINI_HOME_ENTRIES = 16, 20000
# Variables Node.js itself reads at start (preloads, module paths, TLS, OpenSSL configuration); dropped with the whole
# NODE_ and UV_ namespaces, so nothing runs before the CLI and TLS stays verified.
GEMINI_NODE_DROPPED = ("OPENSSL_CONF", "OPENSSL_ENGINES", "OPENSSL_MODULES", "SSL_CERT_FILE", "SSL_CERT_DIR", "SSLKEYLOGFILE")
# Variables that select an API key, Vertex AI, a Cloud project, another endpoint or other credentials, or replace the
# system settings file; refused, never dropped silently.
GEMINI_REFUSED_ENV = ("GEMINI_API_KEY", "GEMINI_API_KEY_AUTH_MECHANISM", "GEMINI_CLI_USE_COMPUTE_ADC", "GEMINI_CLI_CUSTOM_HEADERS",
                      "GEMINI_CLI_SYSTEM_SETTINGS_PATH", "GEMINI_CLI_SYSTEM_DEFAULTS_PATH", "CLOUD_SHELL", "MODOPS_LLM_API_KEY")
GEMINI_PROMPT = "Translate the JSON rows above as the system instructions say."  # follows the stdin rows; no @ and no leading /
GEMINI_OUTPUT_LIMIT = 16 << 20
# The CLI's fixed system configuration folder on Windows; anything there overrides or replaces these settings. Tests replace it.
GEMINI_SYSTEM_DIR = Path(r"C:\ProgramData\gemini-cli")
GEMINI_SIGNIN = ('connect the Gemini home once yourself. Open a Command Prompt and run:  "{python}" -B "{script}" '
                 'gemini-signin  ; then choose Sign in with Google, finish in the browser and type /quit. It starts the '
                 'Gemini CLI {version} for that sign-in only, from the empty untrusted folder "{workspace}" with the '
                 'toolkit\'s own home "{home}" and the same cleaned environment translations get, so no project settings, '
                 'hooks, extensions, Node.js preloads or TLS and storage overrides (NODE_OPTIONS, NODE_TLS_REJECT_UNAUTHORIZED, '
                 'GEMINI_FORCE_ENCRYPTED_FILE_STORAGE and the like) reach it. Your Command Prompt, your environment '
                 'variables, your own ~/.gemini and your other Gemini CLI settings stay as they are. This program never '
                 'signs in for you')


def gemini_home() -> Path:
    """The CLI home this toolkit owns, next to model.json; the owner's own ~/.gemini is never used."""
    return Path(MODEL_CONFIG).parent / "providers" / "gemini"


def gemini_signin(home: Path) -> str:
    """The owner's one-time sign-in step (gemini-signin), with every path quoted."""
    return GEMINI_SIGNIN.format(python=sys.executable, script=Path(__file__).resolve(), version=GEMINI_VERSION,
                                workspace=home / GEMINI_WORKSPACE, home=home)


def gemini_cli() -> list[str]:
    """node.exe and the official npm package's bundle/gemini.js, at the version whose controls were checked; never a
    .cmd shim or a PATH lookup. Tests replace this."""
    pkg = Path(os.environ.get("APPDATA", "")) / "npm" / "node_modules" / "@google" / "gemini-cli"
    node = Path(os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files") / "nodejs" / "node.exe"
    try:
        meta = json.loads((pkg / "package.json").read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        meta = None
    if not (isinstance(meta, dict) and meta.get("name") == "@google/gemini-cli" and (pkg / "bundle" / "gemini.js").is_file()
            and node.is_file()):
        raise ModopsError("GEMINI_CLI_MISSING", f"the official Gemini CLI is not installed: install Node.js, then run "
                          f"npm install -g @google/gemini-cli@{GEMINI_VERSION}", "NEEDS_HUMAN")
    if meta.get("version") != GEMINI_VERSION:
        raise ModopsError("GEMINI_CLI_VERSION", f"Gemini CLI {meta.get('version')!r} is installed; only {GEMINI_VERSION}, whose "
                          f"settings were checked, is used: npm install -g @google/gemini-cli@{GEMINI_VERSION}", "NEEDS_HUMAN")
    return [str(node), str(pkg / "bundle" / "gemini.js")]


def gemini_env(home: Path, system_md: Path | None = None) -> dict:
    """The CLI's environment, for a translation and for the owner's sign-in alike: the toolkit's home and an untrusted
    workspace. Variables that could swap the Google sign-in for a key, a project or another endpoint are refused; the
    CLI's other settings variables and Node.js's start-up variables are dropped. A translation also gets its prompt as the
    whole system prompt and no browser; the sign-in (system_md None) keeps the owner's own NO_BROWSER and NO_COLOR.
    Only the returned copy is changed, never this process's environment."""
    bad = sorted(k for k, v in os.environ.items() if v and (k.upper().startswith(("GOOGLE_", "CODE_ASSIST_", "CLOUDSDK_"))
                                                         or k.upper() in GEMINI_REFUSED_ENV))
    if bad:
        raise ModopsError("GEMINI_ENV_OVERRIDE", "these variables could send the requests to an API key, a Cloud project or "
                          "another endpoint instead of your Google sign-in; unset them: " + ", ".join(bad))
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("GEMINI_", "SANDBOX", "SEATBELT_", "OTEL_", "OTLP_", "CLOUD_", "DEBUG", "NODE_", "UV_"))
           and k.upper() not in GEMINI_NODE_DROPPED}
    env |= {"GEMINI_CLI_HOME": str(home), "GEMINI_CLI_TRUST_WORKSPACE": "false", "GEMINI_CLI_NO_RELAUNCH": "true"}
    if system_md is None:
        return env
    # NO_BROWSER: a refused or expired sign-in ends a -p run with exit 41 before any consent prompt or browser
    return env | {"GEMINI_SYSTEM_MD": str(system_md), "NO_BROWSER": "true", "NO_COLOR": "1"}


def gemini_policy():
    """Refuses a Gemini CLI system configuration (it overrides or, through the path variables, replaces these settings),
    or a place that cannot be checked; nothing is started then."""
    found = []
    for name in ("settings.json", "system-defaults.json", "policies"):
        try:
            os.stat(GEMINI_SYSTEM_DIR / name)
            found.append(str(GEMINI_SYSTEM_DIR / name))
        except (FileNotFoundError, NotADirectoryError):
            pass
        except OSError:
            found.append(f"{GEMINI_SYSTEM_DIR / name} (unreadable)")
    if found:
        raise ModopsError("GEMINI_MANAGED_POLICY", "a Gemini CLI system configuration can change the settings this translator "
                          "needs; nothing was started: " + ", ".join(found))


def gemini_contained(home: Path):
    """Refuses a home that leads outside itself, before anything in it is read or written. The CLI reads and writes
    anywhere under its home (settings.json, oauth_creds.json, google_accounts.json, projects.json, tmp/..., history/...),
    so the whole home is walked without following anything, like the way from model.json's folder to it: a junction,
    symbolic link or other reparse point, something that is neither a file nor a folder, a folder where a file belongs or
    the reverse, or a file with a second hard link is refused. The walk refuses past GEMINI_HOME_DEPTH levels or
    GEMINI_HOME_ENTRIES entries and stops reading a folder once it is past the entries left. Only file attributes and
    folder listings are read."""
    bad = []

    def check(path: Path, folder: bool | None = None):
        try:
            st = os.lstat(path)
        except (FileNotFoundError, NotADirectoryError):
            return None
        except OSError:
            bad.append(f"{path} (unreadable)")
            return None
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            bad.append(f"{path} (junction or link)")
        elif not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
            bad.append(f"{path} (not a file or folder)")
        elif folder is not None and stat.S_ISDIR(st.st_mode) != folder:
            bad.append(f"{path} (not a {'folder' if folder else 'file'})")
        elif stat.S_ISREG(st.st_mode) and st.st_nlink != 1:
            bad.append(f"{path} (hard link)")
        else:
            return st
        return None
    check(home.parent, True)
    pending = [(home, 0)] if not bad and check(home, True) else []
    for path, folder in ((home / ".gemini", True), (home / GEMINI_WORKSPACE, True), (home / ".gemini" / "settings.json", False),
                         (home / ".gemini" / "settings.json.modops-tmp", False), (home / ".gemini" / "oauth_creds.json", False)):
        if not bad:
            check(path, folder)
    entries = 0
    while pending and not bad:  # only folders that are no reparse point are listed
        folder, depth = pending.pop()
        names = []
        try:
            with os.scandir(folder) as listing:  # names only; each entry is still checked with lstat below
                for entry in listing:
                    names.append(entry.name)
                    if len(names) > GEMINI_HOME_ENTRIES - entries:
                        break
        except OSError:
            bad.append(f"{folder} (unreadable)")
            break
        names.sort()
        entries += len(names)
        if entries > GEMINI_HOME_ENTRIES or (names and depth >= GEMINI_HOME_DEPTH):
            bad.append(f"{home} (more than {GEMINI_HOME_ENTRIES} files and folders or deeper than {GEMINI_HOME_DEPTH} "
                       "levels; the CLI's .gemini\\tmp and .gemini\\history folders may be deleted)")
            break
        for name in names:
            st = check(folder / name)
            if st is not None and stat.S_ISDIR(st.st_mode):
                pending.append((folder / name, depth + 1))
    if bad:
        raise ModopsError("GEMINI_HOME_UNSAFE", "the toolkit's Gemini home must not lead to other folders or files; nothing was "
                          "read or written there: " + ", ".join(dict.fromkeys(bad)))


def strict_json(raw: bytes):
    """UTF-8 JSON as JavaScript's JSON.parse reads it, with finite numbers only: NaN, Infinity and numbers beyond a double
    are refused. Any failure, a nesting or number size the parser cannot take included, is a ValueError that carries none
    of the input."""
    def number(text: str):
        value = float(text) if any(c in text for c in ".eE") else int(text)
        if not math.isfinite(float(value)):
            raise ValueError
        return value

    def constant(text: str):
        raise ValueError
    try:
        return json.loads(raw.decode("utf-8"), parse_float=number, parse_int=number, parse_constant=constant)
    except (ValueError, OverflowError, RecursionError):  # UnicodeDecodeError and JSONDecodeError are ValueErrors
        raise ValueError("not strict JSON") from None


def gemini_credentials(path: Path) -> bool:
    """True when the home holds a sign-in file with the layout the pinned CLI writes. Only field names and value types are
    checked, never shown; a file that looks right is still not a verified sign-in."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(GEMINI_CREDENTIAL_LIMIT + 1)
    except FileNotFoundError:
        return False
    except OSError:
        raw = None
    try:
        data = strict_json(raw) if raw is not None and len(raw) <= GEMINI_CREDENTIAL_LIMIT else None
    except ValueError:
        data = None
    ok = isinstance(data, dict) and any(isinstance(data.get(k), str) and data[k] for k in ("access_token", "refresh_token")) \
        and all(k in GEMINI_CREDENTIAL_FIELDS and (v is None or (isinstance(v, GEMINI_CREDENTIAL_FIELDS[k]) and not isinstance(v, bool)))
                for k, v in data.items())
    if not ok:
        raise ModopsError("GEMINI_CREDENTIALS_UNSUPPORTED", f"{path} is not the Google sign-in the Gemini CLI writes (for example "
                          "Application Default Credentials, a service account or a damaged file); nothing was sent. Delete "
                          "that file and connect the home again", "NEEDS_HUMAN")
    return True


def gemini_prepare_home(home: Path) -> bool:
    """Checks that the home stays inside itself, writes the locked settings into it (the CLI may have rewritten them),
    keeps the sign-in folder empty and refuses files the CLI would add to every request. True when the owner's sign-in
    file is there with the CLI's own layout."""
    gemini_contained(home)
    unsafe = [name for name in GEMINI_UNSAFE if os.path.lexists(home / name)]
    workspace = home / GEMINI_WORKSPACE
    if workspace.is_dir() and any(workspace.iterdir()):
        unsafe.append(GEMINI_WORKSPACE + " (not empty)")
    if unsafe:
        raise ModopsError("GEMINI_HOME_UNSAFE", f"{home} holds {', '.join(unsafe)}, which the CLI would add to every "
                          "translation or sign-in (instructions, variables or extensions); remove them first")
    settings, data = home / ".gemini" / "settings.json", json.dumps(GEMINI_SETTINGS, indent=2).encode("utf-8")
    settings.parent.mkdir(parents=True, exist_ok=True)
    workspace.mkdir(exist_ok=True)
    if not settings.is_file() or settings.read_bytes() != data:
        atomic_write(settings, data)
    return gemini_credentials(home / ".gemini" / "oauth_creds.json")


def check_gemini_subscription(model: str, allow_remote: bool) -> tuple[list, Path]:
    """Every check that needs no model request; the CLI command and its home when all pass."""
    if model not in GEMINI_MODELS:
        raise ModopsError("GEMINI_MODEL_NOT_ALLOWED", f"{model!r}: the Gemini translator takes only {', '.join(GEMINI_MODELS)}")
    if not (allow_remote or os.environ.get("MODOPS_LLM_ALLOW_REMOTE") == "1"):
        raise ModopsError("ENDPOINT_NOT_LOCAL", "Gemini is a cloud model; pass --allow-remote or choose it on the launcher's "
                          "model page")
    home = gemini_home()
    gemini_env(home)
    exe = gemini_cli()
    gemini_policy()
    if not gemini_prepare_home(home):
        raise ModopsError("GEMINI_NOT_SIGNED_IN", gemini_signin(home), "NEEDS_HUMAN")
    return exe, home


def gemini_chat(cli: tuple, model: str, system: str, user: str, timeout: float, usage: dict) -> str | None:
    """One translation request through the CLI with no tools, from an empty untrusted folder; the reply text. A failed or
    unexpected reply stops the run; a reached quota defers it."""
    exe, home = cli
    if "${" in system:  # the CLI substitutes ${...} in a system prompt file
        raise ModopsError("GEMINI_PROMPT_UNSAFE", "the system prompt contains ${; nothing was sent")
    payload = user.replace("@", "\\u0040")  # @ only occurs inside JSON strings, where \u0040 is the same character
    if not payload.startswith("[") or "@" in payload or json.loads(payload) != json.loads(user):
        raise ModopsError("GEMINI_PROMPT_UNSAFE", "the rows could not be sent without an @ reference; nothing was sent")
    usage["requests"] += 1
    started = time.monotonic()
    cwd = tempfile.mkdtemp(prefix="modops-gemini-")
    try:
        prompt = Path(cwd) / "system.md"
        prompt.write_text(system, encoding="utf-8")
        env = gemini_env(home, prompt)
        gemini_policy()  # before every start
        if not gemini_prepare_home(home):
            raise ModopsError("GEMINI_NOT_SIGNED_IN", gemini_signin(home), "NEEDS_HUMAN")
        code, out = run_cli("GEMINI", exe + ["-p", GEMINI_PROMPT, "-m", model, "-o", "json"], payload.encode("utf-8"), cwd, env,
                            timeout)
    finally:
        cli_folder_cleanup(cwd)
        usage["seconds"] = round(usage["seconds"] + time.monotonic() - started, 3)
    if code == 429:  # a quota error exits with its HTTP status
        raise ModopsError("GEMINI_LIMIT_REACHED", "the Google account's Gemini quota is reached; translate again after it resets",
                          "DEFER")
    if code == 41:  # FatalAuthenticationError: with NO_BROWSER a refused, expired or revoked sign-in ends here, no prompt
        raise ModopsError("GEMINI_NOT_SIGNED_IN", "the saved sign-in was refused or has expired; " + gemini_signin(home),
                          "NEEDS_HUMAN")
    if code == 130:  # FatalCancellationError: a declined consent prompt, which NO_BROWSER keeps the sign-in from reaching
        raise ModopsError("GEMINI_REQUEST_FAILED", "the CLI stopped as cancelled (exit 130); the run stopped")
    if code != 0:
        raise ModopsError("GEMINI_REQUEST_FAILED", f"the CLI exited {code}; the run stopped")
    if len(out) > GEMINI_OUTPUT_LIMIT:
        raise ModopsError("GEMINI_OUTPUT_INVALID", "the CLI wrote more output than a translation reply")
    try:
        data = strict_json(out)
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("response"), str) or not isinstance(data.get("stats"), dict):
        raise ModopsError("GEMINI_OUTPUT_INVALID", "the CLI did not write its JSON result; the run stopped")
    if "error" in data or data.get("warnings"):
        raise ModopsError("GEMINI_REQUEST_FAILED", "the CLI reported an error or a warning; the run stopped")
    tools, models = data["stats"].get("tools"), data["stats"].get("models")
    if not isinstance(tools, dict) or tools.get("totalCalls") != 0:  # a second check; no tool was offered to the model
        raise ModopsError("GEMINI_TOOL_USE", "the CLI reports a tool call; the run stopped")
    if not isinstance(models, dict) or not models or not set(models) <= set(GEMINI_RESULT_MODELS[model]):
        raise ModopsError("GEMINI_MODEL_MISMATCH", f"{model} ran on {sorted(map(str, models or {}))}; the run stopped")
    for m in models.values():
        tokens = m.get("tokens") if isinstance(m, dict) and isinstance(m.get("tokens"), dict) else {}
        for key, src in (("prompt_tokens", "prompt"), ("completion_tokens", "candidates")):
            usage[key] += tokens[src] if isinstance(tokens.get(src), int) else 0
    return data["response"]


def cmd_gemini_status(args):
    """Prepares the Gemini home this toolkit owns and says what the translator still needs; starts nothing, sends nothing."""
    home = gemini_home()
    gemini_env(home)
    gemini_cli()
    gemini_policy()
    if not gemini_prepare_home(home):
        raise ModopsError("GEMINI_NOT_SIGNED_IN", gemini_signin(home), "NEEDS_HUMAN")
    print(f"CONFIGURED (ready to attempt): Gemini CLI {GEMINI_VERSION} is installed and {home} holds the locked settings and a "
          "saved sign-in file in the CLI's own layout. The sign-in itself is NOT verified: only the first real translation "
          "shows whether Google accepts it. Nothing was started and no request was sent.")


def cmd_gemini_signin(args):
    """The owner's one-time sign-in, which the owner runs in a console: the pinned CLI, interactive, from the empty untrusted
    sign-in folder with the environment gemini_env gives translations (a browser may open). The owner chooses and
    answers everything; this program types nothing, and the launcher, auto and agents never start it (no console)."""
    if sys.stdin is None or not sys.stdin.isatty():
        raise ModopsError("GEMINI_SIGNIN_NOT_INTERACTIVE", "gemini-signin is for you to run in a Command Prompt yourself; "
                          "nothing was started", "NEEDS_HUMAN")
    home = gemini_home()
    env = gemini_env(home)
    exe = gemini_cli()
    gemini_policy()
    gemini_prepare_home(home)  # a file in another layout is refused before the CLI could use it
    code = subprocess.call(exe, cwd=home / GEMINI_WORKSPACE, env=env)  # the owner's console; no pipes
    if not gemini_prepare_home(home):  # the same checks again, and the locked settings back in place
        raise ModopsError("GEMINI_NOT_SIGNED_IN", f"the CLI exited {code} and no sign-in was saved; " + gemini_signin(home),
                          "NEEDS_HUMAN")
    print(f"The Gemini CLI exited {code}. {home} holds a saved sign-in file in the CLI's own layout; it is NOT verified until "
          "the first real translation.")


def translate_batch(args, rows: list[dict], rules: dict, usage: dict, retry_errors: dict | None = None) -> dict[str, str]:
    glossary = rules.get("glossary", {})
    payload = [{"id": r["id"], "text": r["source"]} | ({"previous_errors": retry_errors[r["id"]]} if retry_errors else {}) for r in rows]
    system = LLM_SYSTEM + (" Use these fixed terms: " + json.dumps(glossary, ensure_ascii=False) if glossary else "")
    terms = rules.get("zhtw_terms", {})
    system += (" Use Taiwan wording, never the Mainland term on the left: " + json.dumps(terms, ensure_ascii=False) if terms else "")
    if retry_errors:
        system += (" Your previous answer for these rows failed validation; previous_errors lists the codes "
                   "(PLACEHOLDER, SIMPLIFIED, NO_CJK, WHITESPACE, LENGTH_RATIO, RAW_CONTROL, GLOSSARY:<term>, MAINLAND:<term>).")
    user = json.dumps(payload, ensure_ascii=False)
    if args.endpoint == CLAUDE_SUBSCRIPTION:  # never falls back to an HTTP endpoint
        content = claude_chat(args.claude, args.model, system, user, args.timeout, usage)
    elif args.endpoint == GEMINI_SUBSCRIPTION:
        content = gemini_chat(args.gemini, args.model, system, user, args.timeout, usage)
    else:
        content = llm_chat(args.endpoint, args.model, [{"role": "system", "content": system}, {"role": "user", "content": user}],
                           args.timeout, usage)
    answer = first_json_array(content) if content is not None else None
    if answer is None:
        return {}
    return {a["id"]: a["target"] for a in answer if isinstance(a, dict) and isinstance(a.get("id"), str) and isinstance(a.get("target"), str)}


def cmd_zhtw_translate(args):
    """Translate queue rows with a local OpenAI-compatible model, the Claude subscription or a Google account through the
    Gemini CLI; only rows that pass the validator are written."""
    if args.endpoint == CLAUDE_SUBSCRIPTION:
        args.claude = check_claude_subscription(args.model, args.allow_remote)
    elif args.endpoint == GEMINI_SUBSCRIPTION:
        args.gemini = check_gemini_subscription(args.model, args.allow_remote)
    else:
        check_local_model(args.endpoint, args.model, args.allow_remote)
    if "skyrimse.exe" in [i.lower() for i in running_tools(tasklist_csv())]:
        raise ModopsError("GAME_RUNNING", "SkyrimSE is running; translation waits so the model never competes with the game for VRAM",
                          "DEFER")
    rules = load_rules(args.rules)
    rows = [r for r in read_jsonl(Path(args.in_file)) if isinstance(r, dict)]
    bad = [r for r in rows if check_row(r | {"target": "字"}, rules) in (["BAD_ROW"], ["BAD_ID"], ["BAD_FILE"])]
    if bad:
        raise ModopsError("QUEUE_INVALID", f"{len(bad)} queue rows lack id/file/key/source or have a wrong id: {bad[:3]}")
    usage = {"requests": 0, "prompt_tokens": 0, "completion_tokens": 0, "seconds": 0.0, "cost_usd": 0}
    done = [r | {"target": r["source"]} for r in rows if is_untranslatable(r["source"], rules)]  # kept as is, never sent
    rows = [r for r in rows if not is_untranslatable(r["source"], rules)]
    remaining = []
    for i in range(0, len(rows), args.batch):
        batch = rows[i:i + args.batch]
        answers = translate_batch(args, batch, rules, usage)
        errors = {r["id"]: (validate_translation(r["source"], answers[r["id"]], rules) if r["id"] in answers else ["NO_ANSWER"]) for r in batch}
        failed = [r for r in batch if errors[r["id"]]]
        if failed:  # one retry with the error codes, then the row stays queued
            again = translate_batch(args, failed, rules, usage, {r["id"]: errors[r["id"]] for r in failed})
            for r in failed:
                if r["id"] in again:
                    answers[r["id"]] = again[r["id"]]
                    errors[r["id"]] = validate_translation(r["source"], again[r["id"]], rules)
                else:
                    errors[r["id"]] = errors[r["id"]] + ["NO_ANSWER_ON_RETRY"]
        for r in batch:
            if errors[r["id"]]:
                remaining.append(r | {"errors": errors[r["id"]]} | ({"proposed": answers[r["id"]]} if r["id"] in answers else {}))
            else:
                done.append(r | {"target": answers[r["id"]]})
    write_jsonl(Path(args.out), done)
    remaining_path = Path(args.remaining) if args.remaining else Path(args.out).with_name(Path(args.out).stem + ".remaining.jsonl")
    write_jsonl(remaining_path, remaining)
    report().add("LLM_USAGE", "info", args.model, json.dumps(usage))
    if remaining:
        report().human("ZHTW_UNTRANSLATED", f"{len(remaining)} rows did not pass the validator and stay in {remaining_path}")
    print(f"{len(done)} validated (not reviewed) -> {args.out}; {len(remaining)} left in {remaining_path}; "
          f"{usage['requests']} requests, {usage['prompt_tokens']}+{usage['completion_tokens']} tokens, {usage['seconds']} s, "
          + ("subscription plan usage" if args.endpoint in (CLAUDE_SUBSCRIPTION, GEMINI_SUBSCRIPTION) else "cost 0"))


# ---------------------------------------------------------------- retranslate

# Subrecords that carry player-visible text, per record type ("*" = every type).
TEXT_SUBRECORDS = {"*": {"FULL", "DESC"}, "NPC_": {"SHRT"}, "MGEF": {"DNAM"}, "MESG": {"ITXT"}, "QUST": {"CNAM", "NNAM"},
                   "BOOK": {"CNAM"}, "INFO": {"NAM1", "RNAM"}, "ACTI": {"RNAM"}, "FLOR": {"RNAM"}, "WOOP": {"TNAM"}}


def split_subrecords(body: bytes) -> list[list]:
    subs, pos, big = [], 0, None
    while pos + 6 <= len(body):
        tag, length = body[pos:pos + 4], struct.unpack_from("<H", body, pos + 4)[0]
        if tag == b"XXXX":
            big = struct.unpack_from("<I", body, pos + 6)[0]
            pos += 10
            continue
        if big is not None:
            length, big = big, None
        subs.append([tag, body[pos + 6:pos + 6 + length]])
        pos += 6 + length
    return subs


def join_subrecords(subs) -> bytes:
    out = bytearray()
    for tag, data in subs:
        if len(data) > 0xFFFF:
            out += b"XXXX" + struct.pack("<HI", 4, len(data)) + tag + struct.pack("<H", 0)
        else:
            out += tag + struct.pack("<H", len(data))
        out += data
    return bytes(out)


def parse_plugin(data: bytes, pos: int = 0, end: int | None = None) -> list:
    """Nodes: ["GRUP", header, children] or ["REC", header, body, compressed]; bodies are decompressed."""
    end = len(data) if end is None else end
    nodes = []
    while pos + 24 <= end:
        tag, size, flags = struct.unpack_from("<4sII", data, pos)
        header = data[pos:pos + 24]
        if tag == b"GRUP":
            nodes.append(["GRUP", header, parse_plugin(data, pos + 24, pos + size)])
            pos += size
            continue
        raw = data[pos + 24:pos + 24 + size]
        compressed = bool(flags & 0x00040000)
        nodes.append(["REC", header, zlib.decompress(raw[4:]) if compressed else raw, compressed])
        pos += 24 + size
    return nodes


def build_plugin(nodes) -> bytes:
    out = bytearray()
    for node in nodes:
        if node[0] == "GRUP":
            children = build_plugin(node[2])
            out += node[1][:4] + struct.pack("<I", 24 + len(children)) + node[1][8:] + children
        else:
            _, header, body, compressed = node
            raw = struct.pack("<I", len(body)) + zlib.compress(body) if compressed else body
            out += header[:4] + struct.pack("<I", len(raw)) + header[8:] + raw
    return bytes(out)


def walk_records(nodes):
    for node in nodes:
        if node[0] == "GRUP":
            yield from walk_records(node[2])
        else:
            yield node


def record_key(node):
    tag, _, _, form_id = struct.unpack_from("<4sIII", node[1])
    return tag.decode("latin-1"), form_id


def retranslate(new: bytes, translated: bytes) -> tuple[bytes, dict]:
    """Take every record of `new` and copy only the text subrecords of the same record from `translated`.

    Used when a mod updates but the Traditional Chinese overlay still ships a translated copy of the old plugin:
    the old copy would silently revert the update's data changes (AI packages, scripts, stats).
    """
    for data in (new, translated):
        if struct.unpack_from("<I", data, 8)[0] & 0x80:
            raise ValueError("localized plugins keep text in STRINGS files; retranslate those files instead")
    tnodes = {record_key(n): n for n in walk_records(parse_plugin(translated)) if n[1][:4] != b"TES4"}
    nodes = parse_plugin(new)
    stats = {"records": 0, "matched": 0, "text_copied": 0, "untranslated_new_records": 0}
    for node in walk_records(nodes):
        key = record_key(node)
        if key[0] == "TES4":
            continue
        stats["records"] += 1
        source = tnodes.get(key)
        if source is None:
            stats["untranslated_new_records"] += 1
            continue
        stats["matched"] += 1
        text_tags = {t.encode() for t in TEXT_SUBRECORDS["*"] | TEXT_SUBRECORDS.get(key[0], set())}
        pool: dict[bytes, list[bytes]] = {}
        for tag, data in split_subrecords(source[2]):
            if tag in text_tags:
                pool.setdefault(tag, []).append(data)
        subs = split_subrecords(node[2])
        for sub in subs:
            if sub[0] in pool and pool[sub[0]]:
                replacement = pool[sub[0]].pop(0)
                stats["text_copied"] += replacement != sub[1]
                sub[1] = replacement
        node[2] = join_subrecords(subs)
    return build_plugin(nodes), stats


def cmd_retranslate(args):
    merged, stats = retranslate(Path(args.new).read_bytes(), Path(args.translated).read_bytes())
    report().input(Path(args.new))
    report().input(Path(args.translated))
    snap = snapshot_existing(Path(args.mo2), "retranslate", Path(args.out))
    if snap:
        print(f"previous {Path(args.out).name} kept in snapshot {snap[1]} (undo: --mo2 \"{snap[0]}\" restore \"{snap[1]}\")")
    atomic_write(Path(args.out), merged)
    print(f"{args.out}: {stats['records']} records, {stats['matched']} matched, {stats['text_copied']} text fields translated, "
          f"{stats['untranslated_new_records']} new records without a translation")


def snapshot_existing(mo2: Path, stage: str, path: Path) -> tuple[Path, Path] | None:
    """(snapshot root, snapshot) of an existing file before it is overwritten, or None when there is nothing to keep.

    A file inside the MO2 root is snapshotted there; any other file is snapshotted relative to its own folder, so
    `--mo2 <that folder> restore <snapshot>` puts it back. No .bak file is left next to it."""
    path = Path(path)
    if not path.is_file():
        return None
    try:
        root, rel = mo2, path.resolve().relative_to(mo2.resolve()).as_posix()
    except ValueError:
        root, rel = path.resolve().parent, path.name
    snap = auto_snapshot(root, stage, [], extra=[rel])
    report().rollback = {"snapshot": str(snap), "snapshot_root": str(root)}
    return root, snap


# ---------------------------------------------------------------- overlay-sync

CJK_CHARS = re.compile(r"[㐀-鿿豈-﫿]")
PEX_MAGIC = 0xFA57C0DE


def has_cjk(text: str) -> bool:
    return bool(CJK_CHARS.search(text or ""))


def raw_cjk(data: bytes) -> bool:
    """CJK in a plugin or script string, which translators store as UTF-8 or, in older overlays, as Big5 (cp950)."""
    data = data.rstrip(b"\0")
    try:
        return has_cjk(data.decode("utf-8"))
    except UnicodeDecodeError:
        return has_cjk(data.decode("cp950", "ignore"))


def good_zhtw(value: str) -> bool:
    """Traditional Chinese text: it has CJK and no Simplified-only character."""
    return has_cjk(value) and not SIMPLIFIED_ONLY & set(value)


def is_localized(data: bytes) -> bool:
    return len(data) >= 12 and data[:4] == b"TES4" and bool(struct.unpack_from("<I", data, 8)[0] & 0x80)


def text_tags(record_type: str) -> set[bytes]:
    return {t.encode() for t in TEXT_SUBRECORDS["*"] | TEXT_SUBRECORDS.get(record_type, set())}


def cjk_share(data: bytes) -> float:
    """Share of FULL subrecords with CJK text (all text subrecords when the plugin has no FULL at all)."""
    full, text = [0, 0], [0, 0]
    for node in walk_records(parse_plugin(data)):
        key = record_key(node)
        if key[0] == "TES4":
            continue
        tags = text_tags(key[0])
        for tag, sub in split_subrecords(node[2]):
            if tag in tags:
                hit = raw_cjk(sub)
                text[0] += hit
                text[1] += 1
                if tag == b"FULL":
                    full[0] += hit
                    full[1] += 1
    pick = full if full[1] else text
    return pick[0] / pick[1] if pick[1] else 0.0


def plugin_masters_of(nodes) -> list[bytes]:
    tes4 = next((n for n in walk_records(nodes) if n[1][:4] == b"TES4"), None)
    return [] if tes4 is None else [d for t, d in split_subrecords(tes4[2]) if t == b"MAST"]


def grup_headers(nodes) -> list[bytes]:
    out = []
    for node in nodes:
        if node[0] == "GRUP":
            out.append(node[1][:4] + node[1][8:])
            out += grup_headers(node[2])
    return out


def plugin_nontext_diff(new: bytes, merged: bytes) -> list[str]:
    """Differences other than text: record keys and order, record headers, non-text subrecords (bytes and order),
    the sequence of subrecord tags, GRUP headers and TES4 masters. Empty means only text changed."""
    try:
        a, b = parse_plugin(new), parse_plugin(merged)
    except (struct.error, zlib.error, ValueError) as exc:
        return [f"unparseable: {exc}"]
    problems = []
    if plugin_masters_of(a) != plugin_masters_of(b):
        problems.append("TES4 masters differ")
    if grup_headers(a) != grup_headers(b):
        problems.append("GRUP headers differ")
    ra, rb = list(walk_records(a)), list(walk_records(b))
    if [record_key(n) for n in ra] != [record_key(n) for n in rb]:
        return problems + ["record keys or order differ"]
    for x, y in zip(ra, rb):
        key = record_key(x)
        if x[1][:4] + x[1][8:] != y[1][:4] + y[1][8:] or x[3] != y[3]:
            problems.append(f"{key[0]}:{key[1]:08X} header differs")
            continue
        tags = set() if key[0] == "TES4" else text_tags(key[0])
        sx, sy = split_subrecords(x[2]), split_subrecords(y[2])
        if [t for t, _ in sx] != [t for t, _ in sy]:
            problems.append(f"{key[0]}:{key[1]:08X} subrecord order differs")
        elif [s for s in sx if s[0] not in tags] != [s for s in sy if s[0] not in tags]:
            problems.append(f"{key[0]}:{key[1]:08X} non-text data differs")
    return problems


def text_counts(data: bytes) -> dict:
    out = {}
    for node in walk_records(parse_plugin(data)):
        key = record_key(node)
        if key[0] != "TES4":
            tags, counts = text_tags(key[0]), {}
            for tag, _ in split_subrecords(node[2]):
                if tag in tags:
                    counts[tag] = counts.get(tag, 0) + 1
            out[key] = counts
    return out


def text_count_changes(new: bytes, overlay: bytes) -> list[str]:
    """Records present in both whose number of text subrecords per tag differs (retranslate pairs them by order)."""
    a, b = text_counts(new), text_counts(overlay)
    return [f"{k[0]}:{k[1]:08X}" for k in a if k in b and a[k] != b[k]]


def pex_strings(data: bytes) -> list[bytes]:
    """String table of a Skyrim .pex (big-endian, magic 0xFA57C0DE, version 3.1/3.2, game 1); anything else fails closed."""
    def u16(pos):
        if pos + 2 > len(data):
            raise ValueError("truncated pex header")
        return struct.unpack_from(">H", data, pos)[0]

    if len(data) < 16 or struct.unpack_from(">I", data, 0)[0] != PEX_MAGIC:
        raise ValueError("not a Skyrim pex file")
    major, minor, game = struct.unpack_from(">BBH", data, 4)
    if major != 3 or minor not in (1, 2) or game != 1:
        raise ValueError(f"unknown pex version {major}.{minor} game {game}")
    pos = 16  # magic, version, game id, compilation time
    for _ in range(3):  # source file name, user name, machine name
        pos += 2 + u16(pos)
    count, pos, strings = u16(pos), pos + 2, []
    for _ in range(count):
        n = u16(pos)
        if pos + 2 + n > len(data):
            raise ValueError("truncated pex string table")
        strings.append(data[pos + 2:pos + 2 + n])
        pos += 2 + n
    return strings


def is_translation_file(low: str) -> bool:
    return low.startswith("interface/translations/") and low.endswith("_english.txt")


def translation_bytes(rows) -> bytes:
    """An Interface/Translations file as the game reads it: UTF-16 LE with BOM, CRLF, key<TAB>value."""
    return b"\xff\xfe" + "".join(f"{k}\t{v}\r\n" for k, v in rows).encode("utf-16-le")


def merge_translation(new_rows, overlay_rows, chinese_rows) -> tuple[list, dict]:
    """The new file's keys in its own order: the overlay's value when it is Traditional Chinese, else the mod's own
    *_chinese.txt value under the same test (the CNO rule), else the English value (queued for translation)."""
    overlay, chinese = {}, {}
    for k, v in overlay_rows:
        overlay.setdefault(k, v)
    for k, v in chinese_rows:
        chinese.setdefault(k, v)
    rows, seen = [], set()
    stats = {"overlay": 0, "chinese": 0, "queued": [], "simplified": [], "dropped": []}
    for k, v in new_rows:
        if k in seen:
            continue
        seen.add(k)
        if k in overlay and good_zhtw(overlay[k]):
            rows.append((k, overlay[k]))
            stats["overlay"] += 1
            continue
        if k in overlay and has_cjk(overlay[k]):
            stats["simplified"].append(k)
        if k in chinese and good_zhtw(chinese[k]):
            rows.append((k, chinese[k]))
            stats["chinese"] += 1
            continue
        rows.append((k, v))
        if not good_zhtw(v):
            stats["queued"].append((k, v))
    stats["dropped"] = [k for k in overlay if k not in seen]
    return rows, stats


def overlay_plan(mo2: Path, profile: str, new: str, old: str | None, rules: dict, lines: list[str]) -> list[dict]:
    """What overlay-sync would do for every file of `new` that a translation overlay wins (it writes nothing)."""
    overlays, tmod = rules["translation_overlays"], rules["translation_mod"]
    order = [l[1:] for l in lines if l[:1] in ("+", "-") and not l.endswith("_separator")]
    enabled = {l[1:] for l in lines if l.startswith("+") and not l.endswith("_separator")}
    old_dir = mo2 / "mods" / old if old and (mo2 / "mods" / old).is_dir() else None
    actions = []
    for winner, rels in file_overrides(mo2, profile, new).items():
        if not (name_matches(winner, overlays) or (tmod and winner.lower() == tmod.lower())):
            report().add("OVERRIDDEN_NOT_OVERLAY", "info", new, f"{len(rels)} files won by {winner}, which is not a translation overlay")
            continue
        for low in (r.replace("\\", "/") for r in rels):
            new_path, over_path = find_ci(mo2 / "mods" / new, low), find_ci(mo2 / "mods" / winner, low)
            rel = new_path.relative_to(mo2 / "mods" / new).as_posix()
            act = {"mod": new, "file": rel, "winner": winner,
                   "path": f"mods/{winner}/{over_path.relative_to(mo2 / 'mods' / winner).as_posix()}"}
            actions.append(act)
            nb, ob = new_path.read_bytes(), over_path.read_bytes()
            old_path = find_ci(old_dir, low) if old_dir else None
            if old_path is not None and old_path.is_file() and old_path.read_bytes() == nb:
                act.update(action="KEEP", code="UNCHANGED_BY_UPDATE", detail=f"{old} had the same file; the overlay still fits")
                continue
            if nb == ob:
                act.update(action="KEEP", code="SAME_AS_NEW", detail="the overlay copy equals the new file")
                continue
            ext = Path(low).suffix
            if ext in (".esp", ".esm", ".esl"):
                if is_localized(nb) or is_localized(ob):
                    act.update(action="NEEDS_HUMAN", code="LOCALIZED_PLUGIN", detail="localized plugin: its text is in STRINGS files")
                    continue
                try:
                    share_new, share_over = cjk_share(nb), cjk_share(ob)
                    changed = text_count_changes(nb, ob)
                except (struct.error, zlib.error, ValueError) as exc:
                    act.update(action="NEEDS_HUMAN", code="PLUGIN_UNREADABLE", detail=str(exc))
                    continue
                if share_new >= share_over:
                    act.update(action="HIDE", code="NEW_ALREADY_TRANSLATED", detail=f"CJK share new {share_new:.2f} >= overlay {share_over:.2f}")
                elif changed:
                    act.update(action="NEEDS_HUMAN", code="TEXT_COUNT_CHANGED", detail=f"text subrecord count changed in {changed[:5]}")
                else:
                    act.update(action="RETRANSLATE", code="RETRANSLATE", detail=f"CJK share new {share_new:.2f} < overlay {share_over:.2f}")
            elif ext == ".pex":
                try:
                    lost = {s for s in pex_strings(ob) if raw_cjk(s)} - set(pex_strings(nb))
                except ValueError as exc:
                    act.update(action="NEEDS_HUMAN", code="PEX_UNREADABLE", detail=str(exc))
                    continue
                if lost:
                    act.update(action="NEEDS_HUMAN", code="PEX_TRANSLATED_LITERALS", detail=f"{len(lost)} translated string literals "
                               "that the new script does not have; retranslate the script by hand")
                else:
                    act.update(action="HIDE", code="PEX_STALE", detail="stale script without translated literals")
            elif is_translation_file(low):
                chinese = find_ci(mo2 / "mods" / new, low[:-len("_english.txt")] + "_chinese.txt")
                rows, stats = merge_translation(read_translation(new_path), read_translation(over_path),
                                                read_translation(chinese) if chinese is not None and chinese.is_file() else [])
                t_name = lookup_ci(order, tmod) if tmod else None
                act.update(stats={k: (v if isinstance(v, int) else len(v)) for k, v in stats.items()},
                           queue=[{"file": low, "mod": t_name or winner, "key": k, "source": v, "current": v} for k, v in stats["queued"]],
                           dropped=stats["dropped"], simplified=stats["simplified"])
                if not tmod:
                    act.update(action="NEEDS_HUMAN", code="NO_TRANSLATION_MOD", detail="rules.translation_mod is not set")
                    continue
                if t_name is None or t_name not in enabled or order.index(t_name) > order.index(winner):
                    act.update(action="NEEDS_HUMAN", code="TRANSLATION_MOD_NOT_ABOVE", detail=f"{tmod} must be enabled at or above {winner}")
                    continue
                existing = find_ci(mo2 / "mods" / t_name, low)
                target = existing if existing is not None else mo2 / "mods" / t_name / rel
                data = translation_bytes(rows)
                act.update(target=f"mods/{t_name}/{target.relative_to(mo2 / 'mods' / t_name).as_posix()}", data=data)
                if existing is not None and existing.read_bytes() == data:
                    act.update(action="KEEP", code="TRANSLATION_CURRENT", detail="the translation mod already holds this merge")
                else:
                    act.update(action="MERGE", code="TRANSLATION_MERGED", detail=f"{stats['overlay']} from the overlay, {stats['chinese']} "
                               f"from the mod's own Chinese file, {len(stats['queued'])} queued, {len(stats['dropped'])} overlay-only keys dropped")
            else:
                act.update(action="NEEDS_HUMAN", code="OVERLAY_BINARY_STALE", detail=f"{winner} overrides this {ext or 'file'} with an older copy")
            if act["action"] == "HIDE" and over_path.with_name(over_path.name + ".mohidden").exists():
                act.update(action="NEEDS_HUMAN", code="HIDDEN_COPY_EXISTS", detail=f"{over_path.name}.mohidden already exists")
    return actions


def apply_overlay(mo2: Path, work: list[dict], snap: Path) -> list[dict]:
    """Hide, retranslate or merge; every change is logged with its SHA256. A retranslation that fails the non-text
    check after the write is put back from the stage snapshot and reported as an error."""
    done = []
    for act in work:
        entry = {"mod": act["mod"], "file": act["file"], "winner": act["winner"], "action": act["action"], "at": utc_now()}
        if act["action"] == "HIDE":
            src = mo2 / act["path"]
            entry.update(path=act["path"], sha256=sha256_file(src), hidden=act["path"] + ".mohidden")
            os.rename(src, src.with_name(src.name + ".mohidden"))
        elif act["action"] == "RETRANSLATE":
            path, new_bytes = mo2 / act["path"], (mo2 / "mods" / act["mod"] / act["file"]).read_bytes()
            before = sha256_file(path)
            merged, stats = retranslate(new_bytes, path.read_bytes())
            atomic_write(path, merged)
            diff = plugin_nontext_diff(new_bytes, path.read_bytes())
            if diff:
                blobs = read_snapshot(snap, mo2, [glob_literal(act["path"])])
                if not blobs:
                    raise ModopsError("ROLLBACK_FAILED", f"{act['path']} failed verification and is not in {snap}", "ROLLBACK_FAILED")
                for src, data, _ in blobs:
                    atomic_write(mo2 / src, data)
                report().add("RETRANSLATE_VERIFY", "error", act["path"], "put back from the snapshot: " + "; ".join(diff[:5]))
                continue
            entry.update(path=act["path"], sha256_before=before, sha256=sha256_file(path), stats=stats)
        else:
            target = mo2 / act["target"]
            target.parent.mkdir(parents=True, exist_ok=True)
            before = sha256_file(target) if target.is_file() else None
            atomic_write(target, act["data"])
            entry.update(path=act["target"], sha256_before=before, sha256=sha256_file(target), stats=act["stats"])
        done.append(entry)
    return done


def overlay_sync(mo2: Path, profile: str, pairs, rules: dict, apply: bool, log_path=None) -> dict:
    """Plan (and with apply, carry out) the overlay actions for (new mod, old mod or None) pairs; returns the overlay log."""
    _, lines, _ = read_modlist(mo2 / "profiles" / profile)
    actions = [a for new, old in pairs for a in overlay_plan(mo2, profile, new, old, rules, lines)]
    for act in actions:
        subject = f"{act['mod']}/{act['file']}"
        print(f"  {act['action']:11} {act['code']:24} {subject}  <- {act['winner']}")
        if act["action"] == "NEEDS_HUMAN":
            report().human(act["code"], f"{subject} (won by {act['winner']}): {act['detail']}")
        else:
            report().add(act["code"], "info", subject, act["detail"])
        if act.get("queue"):
            report().add("ZHTW_QUEUED", "warn", subject, f"{len(act['queue'])} strings left in English for zhtw-queue")
        if act.get("simplified"):
            report().add("SIMPLIFIED_REJECTED", "warn", subject, f"overlay values with Simplified characters were not kept: {act['simplified'][:10]}")
        if act.get("dropped"):
            report().add("OVERLAY_KEYS_DROPPED", "info", subject, f"keys the new version no longer has: {act['dropped'][:10]}")
    work = [a for a in actions if a["action"] in ("HIDE", "RETRANSLATE", "MERGE")]
    log = {"schema": "modops.overlay-log.v1", "created": utc_now(), "profile": profile, "applied": False, "snapshot": None,
           "actions": [{k: v for k, v in a.items() if k not in ("data", "queue")} for a in actions],
           "queue": [q for a in actions for q in a.get("queue", [])], "done": []}
    if not apply:
        for act in work:
            if act["action"] == "RETRANSLATE":
                new_bytes = (mo2 / "mods" / act["mod"] / act["file"]).read_bytes()
                diff = plugin_nontext_diff(new_bytes, retranslate(new_bytes, (mo2 / act["path"]).read_bytes())[0])
                if diff:
                    report().add("RETRANSLATE_VERIFY", "error", act["path"], "; ".join(diff[:5]))
    elif work:
        require_tools_closed()
        merges = [a for a in work if a["action"] == "MERGE"]
        extra = [a["path"] for a in work if a["action"] != "MERGE"] + [a["target"] for a in merges if (mo2 / a["target"]).is_file()]
        created = [a["path"] + ".mohidden" for a in work if a["action"] == "HIDE"] + [a["target"] for a in merges if not (mo2 / a["target"]).exists()]
        snap = auto_snapshot(mo2, "overlay-sync", [], extra=extra, created=created)
        report().rollback = {"snapshot": str(snap)}
        log.update(applied=True, snapshot=str(snap), done=apply_overlay(mo2, work, snap))
        for mod in dict.fromkeys(a["mod"] for a in actions):
            path = mo2 / "modops" / "overlay" / mod / "overlay-log.json"
            data = (json.loads(path.read_bytes().decode("utf-8")) if path.is_file() else
                    {"schema": "modops.overlay-log.v1", "mod": mod, "entries": [], "queue": []})
            files = {q["file"] for a in actions if a["mod"] == mod for q in a.get("queue", [])}
            data["entries"] += [e | {"snapshot": str(snap)} for e in log["done"] if e["mod"] == mod]
            data["queue"] = [q for q in data["queue"] if q["file"] not in files] + [q for a in actions if a["mod"] == mod for q in a.get("queue", [])]
            path.parent.mkdir(parents=True, exist_ok=True)
            write_json(path, data)
    if log_path:
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        write_json(Path(log_path), log)
    return log


def cmd_overlay_sync(args):
    """Detect and repair translation-overlay files that shadow an updated mod. Writes only with --apply."""
    mo2 = Path(args.mo2)
    rules = load_rules(args.rules)
    folders = [d.name for d in (mo2 / "mods").iterdir() if d.is_dir()]
    if args.install_report:
        if args.mod or args.old:
            raise ModopsError("USAGE", "give either --install-report or --mod")
        pairs = []
        for e in load_install_report(Path(args.install_report)):
            names = set((e.get("replaced") or {}).values()) | {(e.get("entry") or {}).get("old") or ""}
            olds = sorted(o for o in {lookup_ci(folders, n) for n in names if n} if o and o.lower() != e["folder"].lower())
            if lookup_ci(folders, e["folder"]):
                pairs.append((lookup_ci(folders, e["folder"]), olds[0] if olds else None))
    elif args.mod:
        new, old = lookup_ci(folders, args.mod), lookup_ci(folders, args.old) if args.old else None
        if not new or (args.old and not old):
            raise ModopsError("MOD_NOT_FOUND", f"not in mods/: {args.mod if not new else args.old}")
        pairs = [(new, old)]
    else:
        raise ModopsError("USAGE", "give --install-report or --mod")
    log = overlay_sync(mo2, args.profile, pairs, rules, args.apply, args.log)
    counts = {}
    for a in log["actions"]:
        counts[a["action"]] = counts.get(a["action"], 0) + 1
    print("overlay-sync: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "no overlay files") +
          f"; {len(log['queue'])} strings queued")


def plain_version(text: str) -> str:
    match = re.search(r"\d+(?:\.\d+)*[a-z]?", text or "")
    return match.group(0) if match else ""


def display_name(text: str) -> str:
    """Strip research annotations such as "(MAIN, Nexus file 123, ...)" and characters Windows folders cannot hold."""
    text = re.sub(r"\s*\((MAIN|Nexus|Styyx|v?\d)[^)]*\)?", "", text)
    text = re.sub(r",?\s*(expected|fileId|uploaded|uri|archive)\b.*$", "", text)
    return re.sub(r"[<>:\"/\\|?*]", "", text).strip(" ,.")[:80]


ARCHIVE_EXT = (".7z", ".zip", ".rar")
BROWSER_COPY = re.compile(r"\s*\(\d+\)(?=\.[^.]+$)")  # "x (1).7z": a browser's second download of x.7z


def plain_archive_name(name) -> bool:
    """A bare .7z/.zip/.rar file name: no folder, no character Windows file names cannot hold, no padding."""
    return (isinstance(name, str) and 0 < len(name) <= 255 and name == name.strip() and Path(name).suffix.lower() in ARCHIVE_EXT
            and not re.search(r"[<>:\"/\\|?*\x00-\x1f]", name))


def archives_in(folders: list[Path]) -> list[Path]:
    return [p for folder in folders if folder.is_dir() for p in folder.iterdir() if p.suffix.lower() in ARCHIVE_EXT and p.is_file()]


def download_candidates(folders: list[Path], mod_id: int, version: str) -> dict[Path, str]:
    """{archive: its file-name part} for every archive named for this exact mod id and version.

    Nexus names archives "Name-123-1-0-2-1700000000.7z" (old) or "Name 123 1.0.2 2026-08-31T10-00Z abc.7z" (new).
    Matching the version as well keeps an older download of the same mod from being installed. One mod page often
    offers several files of one version (SE/AE builds, 2K/4K, patches), so a candidate is not yet the listed file.
    """
    ver = plain_version(version)
    if not ver:
        return {}
    dashed = ver.replace(".", "-")
    pattern = re.compile(rf"(?:^|[-\s]){mod_id}(?:-{re.escape(dashed)}(?:-|$)|\s+v?{re.escape(ver)}(?:\s|$))", re.I)
    out = {}
    for p in archives_in(folders):
        m = pattern.search(p.stem)
        if m:
            out[p] = " ".join(p.stem[:m.start()].casefold().split()).strip(" -_")
    return out


def find_download(folders: list[Path], mod_id: int, version: str) -> Path | None:
    """Newest archive named for this exact mod id and version (any file of that version; pick_download decides which)."""
    hits = download_candidates(folders, mod_id, version)
    return max(hits, key=lambda p: p.stat().st_mtime) if hits else None


def pick_download(folders: list[Path], item: dict, files: list[dict] | None) -> tuple[Path | None, list[str]]:
    """(the downloaded archive of a Nexus list entry or None, names of other archives of that mod and version).

    files is the mod's Nexus file list (fileId, version, file_name) or None when unknown (offline). The listed file's
    archive name (the entry's "archive", else its Nexus file_name) decides; a browser copy "name (1).7z" counts. Without that name,
    or when the owner's download is named differently, a candidate counts only when it cannot be another file: the
    mod has exactly one Nexus file of this version, and it is the listed one. Offline nothing else is assumed.
    """
    newest = (lambda ps: max(ps, key=lambda p: p.stat().st_mtime))
    ver = plain_version(str(item["version"]))
    hits = download_candidates(folders, int(item["mod_id"]), ver)
    listed = item.get("archive") or next((f.get("file_name") for f in files or [] if f.get("fileId") == item.get("file_id")), None)
    if listed:
        exact = [p for p in archives_in(folders) if BROWSER_COPY.sub("", p.name).casefold() == listed.casefold()]
        if exact:
            return newest(exact), []
    same = [f for f in files if plain_version(str(f.get("version") or "")) == ver] if files is not None else []
    if hits and not item.get("archive") and len(same) == 1 and (not item.get("file_id") or same[0].get("fileId") == item["file_id"]):
        return newest(hits), []
    return None, sorted(p.name for p in hits)


def nexus_files_of(items: list[dict]) -> dict[int, list[dict]] | None:
    """{mod id: its Nexus files (fileId, version, file_name)} for the Nexus entries of a download list. With the owner's
    API key, v1 gives each file's download name; without one, the public v2 API gives ids and versions (its uri is a
    storage path for newer uploads, so it names the archive only when it looks like one). None when
    MODOPS_NEXUS_OFFLINE=1 (tests) or Nexus cannot answer; pick_download then falls back to archive names."""
    mids = sorted({int(i["mod_id"]) for i in items if i.get("source", "nexus") == "nexus"})
    if not mids or os.environ.get("MODOPS_NEXUS_OFFLINE") == "1":
        return None
    out, key = {}, nexus_api_key()
    try:
        if key:
            for mid in mids:
                files = (nexus_v1(f"games/skyrimspecialedition/mods/{mid}/files.json", key) or {}).get("files")
                if isinstance(files, list):  # a mod without an answer stays unknown
                    out[mid] = [{"fileId": f.get("file_id"), "version": f.get("version"), "file_name": f.get("file_name")}
                                for f in files if isinstance(f, dict)]
            return out
        for i in range(0, len(mids), 20):
            chunk = mids[i:i + 20]
            data = nexus_query("query { " + " ".join(f"m{j}: modFiles(modId: {mid}, gameId: {NEXUS_GAME_ID}) {{ fileId version uri }}"
                                                     for j, mid in enumerate(chunk)) + " }")
            for j, mid in enumerate(chunk):
                if isinstance(data.get(f"m{j}"), list):  # a mod without an answer stays unknown
                    out[mid] = [{"fileId": f.get("fileId"), "version": f.get("version"),
                                 "file_name": f["uri"] if plain_archive_name(f.get("uri")) else None}
                                for f in data[f"m{j}"] if isinstance(f, dict)]
    except Exception as exc:  # network or API failure after the retries
        report().add("NEXUS_FILES_UNAVAILABLE", "warn", "downloads", f"archives matched by name only: {type(exc).__name__}")
        return None
    return out


# Skyrim SE/AE runtime builds (1.5.97, 1.6.317-1.6.1170, 1.7.99, 1.7.104) named in list titles; never a content version.
# The plan's ^1\.(5|6|7)\.\d+ would also swallow real content versions such as AMR 1.5.4.
RUNTIME_LIKE = re.compile(r"^1\.(5\.97|6\.\d{3,4}|7\.(99|1\d\d))(\.\d+)*$")


def content_version(item: dict) -> tuple[str, bool]:
    """(version for folder, meta and log; True when it differs from the Nexus version field).

    An explicit content_version wins. A Nexus version field without a dot ('1', '9') is replaced by the first dotted,
    non-runtime version in the display name, so 'Animation Motion Revolution 1.5.4 (1.7.104)' with version '1' gives
    1.5.4, while 'Actor Limit Fix Anniversary (1.7.99.0 And Later)' with version '9' keeps 9.
    """
    raw = plain_version(str(item["version"]))
    if item.get("content_version"):
        return str(item["content_version"]), str(item["content_version"]) != raw
    if "." not in raw:
        for m in re.finditer(r"\d+(?:\.\d+)+[a-z]?", display_name(item["name"])):
            if not RUNTIME_LIKE.match(m.group(0)):
                return m.group(0), True
    return raw, False


LIST_KEYS = {"old", "name", "mod_id", "file_id", "version", "note", "content_version", "source", "repo", "asset", "tag", "sha256",
             "lineage", "choose", "state", "archive"}


def validate_list(items) -> list[dict]:
    """Download-list entries (v1 fields plus the optional v2 ones); anything malformed fails the whole list."""
    def bad(i, why):
        raise ModopsError("LIST_INVALID", f"list entry {i}: {why}")

    if not isinstance(items, list):
        raise ModopsError("LIST_INVALID", "the download list must be a JSON array")
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            bad(i, "not an object")
        if set(item) - LIST_KEYS:
            bad(i, f"unknown keys {sorted(set(item) - LIST_KEYS)}")
        if not isinstance(item.get("name"), str) or not item["name"].strip() or not str(item.get("version", "")).strip():
            bad(i, "name and version are required")
        if not isinstance(item.get("old", ""), str):
            bad(i, "old must be a mod name")
        source = item.get("source", "nexus")
        if "archive" in item and not (source == "nexus" and plain_archive_name(item["archive"])):
            bad(i, "archive must be the plain .7z/.zip/.rar file name of a Nexus entry")
        if source == "nexus":
            if not isinstance(item.get("mod_id"), int) or item["mod_id"] <= 0:
                bad(i, "a Nexus entry needs a positive mod_id")
        elif source == "github":
            if not re.fullmatch(r"[\w.-]+/[\w.-]+", str(item.get("repo", ""))) or not item.get("asset"):
                bad(i, "a GitHub entry needs repo 'owner/name' and an asset glob")
        else:
            bad(i, f"unknown source {source!r}")
        if "file_id" in item and (not isinstance(item["file_id"], int) or item["file_id"] <= 0):
            bad(i, "file_id must be a positive integer")
        if "content_version" in item and not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z_+-]*(\.[0-9A-Za-z_+-]+)*", str(item["content_version"])):
            bad(i, "content_version must be a plain version such as 1.5.4 (it becomes part of the folder name)")
        if "sha256" in item and not re.fullmatch(r"[0-9a-fA-F]{64}", str(item["sha256"])):
            bad(i, "sha256 must be 64 hex digits")
        if item.get("lineage", "same") not in ("same", "different"):
            bad(i, "lineage must be same or different")
        if "choose" in item and not (isinstance(item["choose"], list) and all(isinstance(c, str) and c for c in item["choose"])):
            bad(i, "choose must be a list of strings")
        if item.get("state", "inherit") not in STATES:
            bad(i, f"state must be one of {', '.join(STATES)}")
    return items


STATES = ("inherit", "enable", "disable")


def nexus_file_url(mod_id, file_id=None) -> str:
    return f"https://www.nexusmods.com/skyrimspecialedition/mods/{mod_id}?tab=files" + (f"&file_id={file_id}" if file_id else "")


DEFAULT_CHOOSE = ["1.7.104", "1.7.99", "1.7"]


def earlier_install_rows(path) -> dict:
    """PASS rows of the install report this list wrote before (a resumed cycle), keyed by lower-case folder. Read, not
    recorded as an input: the report is this stage's own output and would otherwise make every resume rerun it."""
    try:
        data = json.loads(Path(path).read_bytes().decode("utf-8")) if path else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict) or data.get("schema") != "modops.install-report.v1" or data.get("dry_run"):
        return {}
    return {r["folder"].lower(): r for r in data.get("entries") or [] if isinstance(r, dict) and r.get("status") == "PASS"
            and isinstance(r.get("folder"), str) and isinstance(r.get("archive_sha256"), str)}


def keep_earlier_install(row: dict, earlier: dict, name: str, target: Path) -> bool:
    """Carry the PASS row of an install this cycle already made from the same archive (its meta.ini archiveSha256), so a
    rerun after post_install deleted the archive keeps the replaced mods, FOMOD picks and DLL gate that later stages read."""
    prev = earlier.get(name.lower())
    installed = (read_meta(target).get("archivesha256") or "").lower()
    if not prev or not installed or prev["archive_sha256"].lower() != installed:
        return False
    row.update({k: v for k, v in prev.items() if k != "entry"})
    row["detail"] = "installed earlier in this cycle"
    report().add("INSTALL_KEPT", "info", name, f"installed earlier in this cycle from {prev.get('archive') or 'the same archive'}")
    print(f"== {name}: installed earlier in this cycle, kept")
    return True


def cmd_install_list(args):
    """Install every downloaded entry of a download list, replacing the old mod in each profile that still lists it."""
    mo2 = Path(args.mo2)
    report().input(Path(args.list))
    items = validate_list(json.loads(Path(args.list).read_bytes().decode("utf-8")))
    rules = load_rules(getattr(args, "rules", None))
    if not args.dry_run:
        require_tools_closed()
    folders = [Path(f) for f in args.downloads]
    nexus_files = nexus_files_of(items)
    states = {profile: mod_states(mo2 / "profiles" / profile) for profile in args.profile}
    post = rules["post_install"]
    earlier = {} if args.dry_run else earlier_install_rows(args.install_report)
    entries = []
    for item in items:
        source = item.get("source", "nexus")
        version, overridden = content_version(item)
        base = display_name(item["name"])
        name = base if base.endswith(version) else f"{base} {version}".strip()
        target = mo2 / "mods" / name
        row = {"entry": item, "folder": name, "content_version": version, "archive": None, "archive_sha256": None, "fomod_picks": [],
               "replaced": {}, "lineage": item.get("lineage", "same"), "gate": [], "status": None, "detail": ""}
        entries.append(row)
        if overridden:
            report().add("VERSION_FIELD_OVERRIDDEN", "info", name, f"Nexus version field {item['version']!r}, content version {version}")

        def human(code, text, url=None):
            row["status"], row["detail"] = "NEEDS_HUMAN", text
            report().human(code, f"{name}: {text}", url)
            print(f"== {name}: {text}" + (f" {url}" if url else ""))

        try:
            hold = held_mod(item["old"], rules) if item.get("old") else None
            if hold:
                # HELD, not SKIPPED: load_install_report and every later stage read only PASS/SKIPPED rows as installed
                # replacements, and a held row installed nothing (review 2026-09-27: cleanup-mods could delete the held mod).
                row["status"], row["detail"] = "HELD", f"held by rules.keep_disabled: {hold['reason']}"
                report().add("KEEP_DISABLED_HELD", "info", item["old"], row["detail"], rule="keep_disabled")
                print(f"== {name}: {row['detail']}")
                continue
            if source == "github":
                if args.dry_run:
                    row["status"], row["detail"] = "SKIPPED", f"dry run: would fetch {item['repo']} {item['asset']}"
                    print(f"== {name}: {row['detail']}")
                    continue
                pinned = (item.get("sha256") or "").lower()
                if pinned and target.exists() and (read_meta(target).get("archivesha256") or "").lower() == pinned:
                    archive, others = None, []  # installed from exactly this asset: a rerun downloads nothing
                else:
                    archive, others = fetch_github(item["repo"], item["asset"], item.get("tag", "latest"), folders[0], item.get("sha256")), []
            else:
                archive, others = pick_download(folders, item, None if nexus_files is None else nexus_files.get(int(item["mod_id"])))
            if archive is None:
                if target.exists():
                    if keep_earlier_install(row, earlier, name, target):
                        continue
                    row["status"], row["detail"] = "SKIPPED", "installed; archive already removed"
                    print(f"== {name}: already installed, skipped")
                    continue
                if others:
                    human("ARCHIVE_UNCONFIRMED", f"{', '.join(others)} may be another file of this version; download the listed file "
                          "(or remove the other archive)", nexus_file_url(item["mod_id"], item.get("file_id")))
                    continue
                human("NEXUS_DOWNLOAD", "download this file by hand", nexus_file_url(item["mod_id"], item.get("file_id")))
                continue
            row["archive"], row["archive_sha256"] = str(archive), sha256_file(archive)
            if target.exists():
                if (read_meta(target).get("archivesha256") or "").lower() == row["archive_sha256"]:
                    if keep_earlier_install(row, earlier, name, target):
                        continue
                    row["status"], row["detail"] = "SKIPPED", "installed from this archive"
                    print(f"== {name}: already installed, skipped")
                else:
                    human("INSTALLED_DIFFERENT", f"mods/{name} exists but was not installed from {archive.name}; compare and remove one")
                continue
            # Mod folder names are case-insensitive on Windows; use each profile's own spelling of the old mod.
            replace = {profile: old for profile in args.profile if item.get("old")
                       for old in [next((m for m in states[profile] if m.lower() == item["old"].lower()), None)] if old}
            if item.get("old") and not replace:
                report().add("OLD_MOD_NOT_FOUND", "warn", name, f"{item['old']!r} is in none of the profiles; the new mod is added "
                             "at the highest priority without disabling anything")
            row["replaced"] = replace
            print(f"== {name}  <- {archive.name}")
            first = len(report().findings)
            ns = argparse.Namespace(mo2=args.mo2, rules=getattr(args, "rules", None), archive=str(archive), name=name,
                                    choose=item.get("choose") or DEFAULT_CHOOSE, profile=args.profile, replace=None, replace_by_profile=replace,
                                    disabled=False, state=item.get("state") or args.state, reference=args.reference,
                                    modid=item.get("mod_id") or 0, fileid=item.get("file_id"), version=version,
                                    file_version=str(item["version"]), force=False, dry_run=args.dry_run, activate_plugins=False,
                                    allow_rejected=False,
                                    url=f"https://github.com/{item['repo']}" if source == "github" else nexus_file_url(item["mod_id"]).split("?")[0])
            cmd_install(ns)
            row["fomod_picks"] = [{"pick": f["subject"], "rule": f["rule"]} for f in report().findings[first:] if f["code"] == "FOMOD_PICK"]
            if args.dry_run:
                row["status"] = "SKIPPED"
                row["detail"] = "dry run"
                continue
            row["gate"] = [{"dll": str(p.relative_to(target)), "verdict": skse_plugin_info(p)["verdict"]} for p in skse_dlls(target)]
            row["status"] = "PASS"
            post_install(mo2, post, name, archive)
        except ModopsError as exc:
            print(f"   {exc.status}: {exc}")
            if exc.status == "NEEDS_HUMAN":
                human(exc.code, str(exc))
                continue
            row["status"], row["detail"] = exc.status, f"{exc.code}: {exc}"
            if exc.status == "DEFER":  # e.g. a GitHub rate limit: retry later, not a failure
                report().add(exc.code, "warn", name, str(exc), escalate="DEFER")
            elif exc.status == "ROLLBACK_FAILED":  # the instance is in an unknown state; installing more would bury it
                report().add(exc.code, "error", name, str(exc), escalate="ROLLBACK_FAILED")
                print("   stopping: the rollback failed, the remaining entries were not attempted")
                break
            else:
                report().add(exc.code, "error", name, str(exc))
        except Exception as exc:  # the install rolled itself back; keep going with the other entries
            print(f"   FAILED: {exc}")
            row["status"], row["detail"] = "FAIL", f"{type(exc).__name__}: {exc}"
            report().add("INSTALL_FAILED", "error", name, row["detail"])
    for item in items[len(entries):]:  # left over after a rollback failure
        entries.append({"entry": item, "status": "NOT_ATTEMPTED", "detail": "an earlier entry's rollback failed"})
    counts = {}
    for row in entries:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    print("install-list: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    if args.install_report:
        write_json(args.install_report, {"schema": "modops.install-report.v1", "list": str(Path(args.list)), "dry_run": args.dry_run,
                                         "entries": entries})


def post_install(mo2: Path, post: dict, name: str, archive: Path):
    """Owner leftovers rule, run only after an install PASS (the stock record already holds the archive's hash)."""
    for rule in post.get("clear_paths", []):
        if name_matches(name, [rule["mod_glob"]]):
            path = mo2 / safe_rel(rule["path"])
            if path.is_dir():
                shutil.rmtree(path)
            elif path.exists():
                path.unlink()
            report().add("CLEARED_PATH", "info", rule["path"], f"cleared after installing {name}", rule=rule["mod_glob"])
    if post.get("delete_archive"):
        archive.unlink()
        report().add("ARCHIVE_DELETED", "info", archive.name, f"used archive of {name} deleted")


# ---------------------------------------------------------------- fetch-github

http_open = urllib.request.urlopen  # tests replace this


def github_get(url: str):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "skyrim-modops/1"}
    # The token is for API rate limits only. urllib forwards every header on redirects, and asset downloads redirect
    # to another host, so it is never attached to a download URL.
    if os.environ.get("GITHUB_TOKEN") and urllib.parse.urlsplit(url).hostname == "api.github.com":
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    try:
        return http_open(urllib.request.Request(url, headers=headers), timeout=60)
    except urllib.error.HTTPError as exc:
        if exc.code == 429 or (exc.code == 403 and exc.headers.get("X-RateLimit-Remaining") == "0"):
            raise ModopsError("RATE_LIMIT", "GitHub API rate limit reached; set GITHUB_TOKEN or retry later", "DEFER") from None
        raise ModopsError("GITHUB_HTTP", f"{url}: HTTP {exc.code}") from None


def fetch_github(repo: str, asset_glob: str, tag: str, out_dir: Path, sha256: str | None = None) -> Path:
    """Download exactly one release asset, verified against GitHub's asset digest or a pinned SHA256."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ModopsError("BAD_REPO", f"not an owner/name repository: {repo}")
    rel = "latest" if tag in (None, "", "latest") else "tags/" + urllib.parse.quote(tag, safe="")
    with github_get(f"https://api.github.com/repos/{repo}/releases/{rel}") as r:
        release = json.loads(r.read().decode("utf-8"))
    assets = [a for a in release.get("assets", []) if fnmatch.fnmatch(a.get("name", "").lower(), asset_glob.lower())]
    if len(assets) != 1:
        raise ModopsError("ASSET_MATCH", f"{repo} {release.get('tag_name')}: {len(assets)} assets match {asset_glob!r}: {[a.get('name') for a in assets]}")
    asset = assets[0]
    digest = (asset.get("digest") or "").lower()
    published = digest[7:] if digest.startswith("sha256:") else None
    pinned = sha256.lower() if sha256 else None
    if published and pinned and published != pinned:
        raise ModopsError("DIGEST_MISMATCH", f"{asset['name']}: GitHub digest {published} differs from the pinned {pinned}")
    expected = pinned or published
    if not expected:
        raise ModopsError("GITHUB_UNPINNED", f"{repo} {asset['name']} has no published digest; pin its SHA256 with --sha256 or the list's sha256",
                          "NEEDS_HUMAN")
    if not re.fullmatch(r"[\w .+()-]+", asset["name"]):
        raise ModopsError("BAD_ASSET_NAME", f"unsafe asset name: {asset['name']!r}")
    out_dir.mkdir(parents=True, exist_ok=True)
    final = out_dir / asset["name"]
    if final.is_file() and sha256_file(final) == expected:
        return final
    part = final.with_name(final.name + ".part")
    h = hashlib.sha256()
    try:
        with github_get(asset["browser_download_url"]) as r, open(part, "wb") as fh:
            for block in iter(lambda: r.read(1 << 20), b""):
                h.update(block)
                fh.write(block)
        if h.hexdigest() != expected:
            raise ModopsError("DIGEST_MISMATCH", f"{asset['name']}: downloaded SHA256 {h.hexdigest()} is not {expected}")
        os.replace(part, final)
    finally:
        part.unlink(missing_ok=True)
    report().add("GITHUB_FETCHED", "info", asset["name"], f"{repo} {release.get('tag_name')} sha256 {expected}")
    report().output(final)
    return final


def cmd_fetch_github(args):
    path = fetch_github(args.repo, args.asset, args.tag, Path(args.out), args.sha256)
    print(path)


def cmd_activate(args):
    """Append plugins to the end of plugins.txt (active) and loadorder.txt, or activate them where already listed."""
    require_tools_closed()
    activate_plugins(Path(args.mo2), args.profile, args.plugins, load_rules(args.rules)["lod_last"])


LOAD_LAST = ("DynDOLOD.esp", "Occlusion.esp")  # generated LOD plugins must stay at the end of the load order


def activate_plugins(mo2: Path, profiles, plugins, load_last=LOAD_LAST):
    for profile in profiles:
        edit_plugins(mo2, profile, {p: True for p in plugins}, load_last, always_write=True)
        print(f"{profile}: active {', '.join(plugins)}")


def plugin_lists(mo2: Path, profile: str, states: dict, load_last) -> dict[Path, tuple[bytes, bytes]]:
    """{path: (old bytes, new bytes)} for plugins.txt and loadorder.txt after applying `states`.

    states maps a plugin name to True (active), False (listed but inactive) or None (only reorder). A plugin that is
    not listed yet is appended; the rules.lod_last plugins are then moved to the end, keeping their own order.
    """
    out = {}
    for name, marker in (("plugins.txt", "*"), ("loadorder.txt", "")):
        path = mo2 / "profiles" / profile / name
        data = path.read_bytes() if path.exists() else b""
        text = data.decode("utf-8")
        nl = "\r\n" if "\r\n" in text else "\n"
        lines = [l for l in text.split(nl) if l]
        for plugin, active in states.items():
            idx = next((i for i, l in enumerate(lines) if l.lstrip("*").lower() == plugin.lower()), None)
            if idx is None:
                if active is not None:
                    lines.append((marker if active else "") + plugin)
            elif marker and active is not None:
                lines[idx] = (marker if active else "") + lines[idx].lstrip("*")
        last = [l for l in lines if not l.startswith("#") and name_matches(l.lstrip("*"), load_last)]
        lines = [l for l in lines if l not in last] + last
        out[path] = (data, (nl.join(lines) + nl).encode("utf-8") if lines or data else b"")
    return out


def edit_plugins(mo2: Path, profile: str, states: dict, load_last, always_write=False) -> bool:
    changed = False
    for path, (old, new) in plugin_lists(mo2, profile, states, load_last).items():
        if new != old or always_write:
            atomic_write(path, new)
            changed = changed or new != old
    return changed


# ---------------------------------------------------------------- ModOrganizer.ini [customExecutables]

QT_ESCAPES = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v", '"': '"', "?": "?", "'": "'", "\\": "\\"}
QT_WRITE = {"\a": "\\a", "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t", "\v": "\\v", '"': '\\"', "\\": "\\\\"}


def qt_unescape(raw: str) -> tuple[str | None, str]:
    """(text, kind) of one QSettings INI value, kind 'str' or 'bytes' (@ByteArray). Text is None for a string list,
    a line continuation or another variant this reader does not model, so the caller leaves such a value alone."""
    out, i, n, quoted, was_quoted = [], 0, len(raw), False, False
    while i < n and raw[i] in " \t":
        i += 1
    while i < n:
        ch = raw[i]
        i += 1
        if ch == "\\":
            if i >= n:
                break
            ch = raw[i]
            i += 1
            if ch in QT_ESCAPES:
                out.append(QT_ESCAPES[ch])
            elif ch == "x":
                digits = re.match(r"[0-9a-fA-F]*", raw[i:]).group(0)
                if digits:
                    out.append(chr(int(digits, 16)))
                    i += len(digits)
            elif ch in "01234567":
                digits = re.match(r"[0-7]*", raw[i:]).group(0)
                out.append(chr(int(ch + digits, 8)))
                i += len(digits)
            else:
                return None, "str"
        elif ch == '"':
            quoted, was_quoted = not quoted, True
        elif ch == "," and not quoted:
            return None, "str"
        else:
            out.append(ch)
    text = "".join(out)
    if not was_quoted:
        text = text.rstrip(" \t")
    if text.startswith("@@"):
        return text[1:], "str"
    if text.startswith("@ByteArray(") and text.endswith(")"):
        return text[11:-1], "bytes"
    if text.startswith("@"):
        return None, "str"
    return text, "str"


def qt_escape(value: str, kind: str = "str") -> str:
    """QSettings::iniEscapedString (Qt 6: UTF-8 text is written as is; a @ByteArray escapes non-ASCII as \\x)."""
    text = f"@ByteArray({value})" if kind == "bytes" else ("@" + value if value.startswith("@") else value)
    codec = kind != "bytes"
    out, quotes, hex_next = [], False, False
    for ch in text:
        o = ord(ch)
        quotes = quotes or ch in ";,="
        if hex_next and ch in "0123456789abcdefABCDEF":
            out.append(f"\\x{o:x}")
            continue
        hex_next = False
        if ch == "\0":
            out.append("\\0")
            hex_next = True
        elif ch in QT_WRITE:
            out.append(QT_WRITE[ch])
        elif o <= 0x1F or (o >= 0x7F and not codec):
            out.append(f"\\x{o:x}")
            hex_next = True
        else:
            out.append(ch)
    result = "".join(out)
    if quotes or result[:1] == " " or result[-1:] == " ":
        result = f'"{result}"'
    return result


class Executables:
    """Line-based view of [customExecutables]: only edited lines change, every other byte is kept."""

    def __init__(self, data: bytes):
        self.data = data
        text = data.decode("utf-8")
        self.nl = "\r\n" if "\r\n" in text else "\n"
        self.lines = text.split(self.nl)
        self.fields: dict[int, dict[str, int]] = {}
        start = next((i for i, l in enumerate(self.lines) if l.strip() == "[customExecutables]"), None)
        for i in range(start + 1, len(self.lines)) if start is not None else []:
            if self.lines[i].startswith("["):
                break
            m = re.match(r"(\d+)[\\](\w+)=", self.lines[i])
            if m:
                self.fields.setdefault(int(m.group(1)), {})[m.group(2)] = i

    def get(self, n: int, key: str) -> tuple[str | None, str]:
        i = self.fields.get(n, {}).get(key)
        return qt_unescape(self.lines[i].split("=", 1)[1]) if i is not None else (None, "str")

    def set(self, n: int, key: str, value: str):
        i = self.fields[n][key]
        self.lines[i] = f"{n}\\{key}=" + qt_escape(value, self.get(n, key)[1])

    def to_bytes(self) -> bytes:
        return self.nl.join(self.lines).encode("utf-8")


def under_mods(mo2: Path, value: str):
    """(prefix length, mod folder, path inside it) when `value` points into <mo2>/mods, else None."""
    norm = value.replace("\\", "/")
    for root in {str(mo2 / "mods"), str(mo2.resolve() / "mods")}:
        prefix = root.replace("\\", "/").rstrip("/").lower() + "/"
        if norm.lower().startswith(prefix):
            mod, _, rel = norm[len(prefix):].partition("/")
            return len(prefix), mod, rel
    return None


def repoint(value: str, plen: int, mod: str, rel: str) -> str:
    sep = "\\" if "\\" in value else "/"
    return value[:plen] + mod + (sep + rel.replace("/", sep) if rel else "")


def find_file_named(mo2: Path, mods, basename: str) -> list[tuple[str, str]]:
    hits = []
    for mod in sorted(mods):
        for root, _, files in os.walk(mo2 / "mods" / mod):
            hits += [(mod, (Path(root) / f).relative_to(mo2 / "mods" / mod).as_posix()) for f in files if f.lower() == basename.lower()]
    return hits


def plan_executables(mo2: Path, exes: Executables, replaced: dict[str, str], new_mods, enabled_mods, templates) -> set[int]:
    """Repoint executables whose binary sits in a missing or replaced mod folder and apply rules.executables arguments.

    Returns the entry numbers it changed. A binary it cannot resolve to exactly one file is a NEEDS_HUMAN EXE_UNRESOLVED.
    """
    touched = set()
    folders = {d.name.lower() for d in (mo2 / "mods").iterdir() if d.is_dir()}
    for n in sorted(exes.fields):
        title = exes.get(n, "title")[0] or f"#{n}"
        binary = exes.get(n, "binary")[0]
        loc = under_mods(mo2, binary) if binary else None
        if loc and (loc[1].lower() in replaced or loc[1].lower() not in folders):
            plen, mod, rel = loc
            first = [replaced[mod.lower()]] if mod.lower() in replaced else []
            hits = [(m, find_ci(mo2 / "mods" / m, rel)) for m in first]
            hits = [(m, p) for m, p in hits if p and p.is_file()]
            if not hits:
                hits = [(m, p) for m in new_mods for p in [find_ci(mo2 / "mods" / m, rel)] if p and p.is_file()]
            found = [(m, p.relative_to(mo2 / "mods" / m).as_posix()) for m, p in hits]
            if len(found) != 1:
                old_sides = set(replaced) | {mod.lower()}
                found = find_file_named(mo2, [m for m in enabled_mods if m.lower() not in old_sides], Path(rel).name)
            if len(found) != 1:
                report().human("EXE_UNRESOLVED", f"executable '{title}': {binary} is in a missing or replaced mod and "
                               f"{len(found)} enabled mods hold {Path(rel).name}: {found[:5]}; set its binary in MO2")
                continue
            new_mod, new_rel = found[0]
            exes.set(n, "binary", repoint(binary, plen, new_mod, new_rel))
            wd = exes.get(n, "workingDirectory")[0]
            wloc = under_mods(mo2, wd) if wd else None
            if wloc and wloc[1].lower() == mod.lower():
                d = find_ci(mo2 / "mods" / new_mod, wloc[2]) if wloc[2] else mo2 / "mods" / new_mod
                wrel = d.relative_to(mo2 / "mods" / new_mod).as_posix() if d and d.is_dir() else Path(new_rel).parent.as_posix()
                exes.set(n, "workingDirectory", repoint(wd, wloc[0], new_mod, "" if wrel == "." else wrel))
            touched.add(n)
            report().add("EXE_REPOINTED", "info", title, f"{mod}/{rel} -> {new_mod}/{new_rel}")
        elif binary and not Path(binary).is_file():
            report().add("EXE_MISSING", "warn", title, f"{binary} does not exist (not caused by this run)")
        for pattern, template in templates.items():
            if name_matches(title, [pattern]) and "arguments" in exes.fields.get(n, {}):
                wanted = template.replace("{mods}", str(mo2 / "mods"))
                if exes.get(n, "arguments")[0] != wanted:
                    exes.set(n, "arguments", wanted)
                    touched.add(n)
                    report().add("EXE_ARGUMENTS", "info", title, wanted, rule=pattern)
    return touched


def verify_executables(mo2: Path, data: bytes, before: Executables) -> list[str]:
    """Binaries missing in `data` that were either repointed by this run or present before it. A binary that was
    already missing and was not repointed (only its arguments changed, say) is not this run's doing."""
    after = Executables(data)
    bad = []
    for n in sorted(after.fields):
        binary = after.get(n, "binary")[0]
        if binary and not Path(binary).is_file():
            old = before.get(n, "binary")[0]
            if binary != old or (old and Path(old).is_file()):
                bad.append(f"{after.get(n, 'title')[0]}: {binary}")
    return bad


# ---------------------------------------------------------------- reconcile

def load_install_report(path: Path) -> list[dict]:
    """Entries of a modops.install-report.v1 that put a mod folder in place (PASS, or SKIPPED as already installed)."""
    try:
        data = json.loads(Path(path).read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ModopsError("INSTALL_REPORT_INVALID", f"{path}: {exc}") from None
    if not isinstance(data, dict) or data.get("schema") != "modops.install-report.v1" or not isinstance(data.get("entries"), list):
        raise ModopsError("INSTALL_REPORT_INVALID", f"{path}: not a modops.install-report.v1")
    if data.get("dry_run"):
        raise ModopsError("INSTALL_REPORT_DRY_RUN", f"{path} is a dry-run report; nothing was installed")
    report().input(Path(path))
    entries = [e for e in data["entries"] if isinstance(e, dict) and e.get("status") in ("PASS", "SKIPPED") and e.get("folder")]
    for e in entries:  # folders become write targets under mods/; a path such as ..\profiles must never get that far
        try:
            check_mod_name(e["folder"] if isinstance(e["folder"], str) else "")
        except ModopsError:
            raise ModopsError("INSTALL_REPORT_INVALID", f"{path}: not a mod folder name: {e['folder']!r}") from None
    return entries


def old_for(entry: dict, profile: str, names) -> str | None:
    """The old mod an entry replaced in one profile, spelled as in `names` (that profile's reference list)."""
    old = (entry.get("replaced") or {}).get(profile) or (entry.get("entry") or {}).get("old")
    return lookup_ci(names, old)


def reference_mismatch(snap, pairs, ref_states: dict[str, dict[str, bool]]):
    """Refuse a reference that does not list a mod the install replaced in that profile: it was not taken just before
    the install, and judging the new mod as having no old version would enable it whatever the old mod's state was."""
    missing = [f"{profile}: {old}" for profile, old in pairs if old and lookup_ci(ref_states[profile], old) is None]
    if missing:
        raise ModopsError("REFERENCE_MISMATCH", f"the reference {snap} does not list the replaced mods {sorted(set(missing))}; "
                          "pass the snapshot taken before the install. Nothing was changed.", "NEEDS_HUMAN")


def set_mod_line(lines: list[str], name: str, enabled: bool, above: str | None = None):
    sign = "+" if enabled else "-"
    idx = next((i for i, l in enumerate(lines) if l[:1] in ("+", "-") and l[1:] == name), None)
    if idx is not None:
        lines[idx] = sign + name
        return
    pos = next((i for i, l in enumerate(lines) if l[:1] in ("+", "-") and l[1:] == above), None) if above else None
    lines.insert(pos if pos is not None else (1 if lines and lines[0].startswith("#") else 0), sign + name)


def load_scan(path) -> dict | None:
    if not path:
        return None
    rows = json.loads(Path(path).read_bytes().decode("utf-8"))
    report().input(Path(path))
    return {r["mod"]: [d["verdict"] for d in r.get("dlls", []) if d.get("verdict") != "NOT_A_PLUGIN"] for r in rows}


def cmd_reconcile(args):
    """Set the enabled state and plugins of installed and replaced mods from a reference snapshot, keep LOD plugins
    last and repoint MO2 executables that still point into replaced mods. Writes only with --apply."""
    mo2 = Path(args.mo2)
    if args.apply and not args.reference:
        raise ModopsError("REFERENCE_REQUIRED", "reconcile --apply needs --reference <snapshot taken before the install>: after the "
                          "install the live lists no longer show which old mods were enabled")
    rules = load_rules(args.rules)
    entries = [e for e in load_install_report(Path(args.install_report)) if (mo2 / "mods" / e["folder"]).is_dir()]
    scan = load_scan(args.scan)
    if args.reference:
        refs = reference_lists(Path(args.reference), mo2, args.profile)
    else:
        report().add("REFERENCE_IS_LIVE", "warn", detail="no --reference: the live lists stand in for it (dry run only)")
        refs = {p: {n: (mo2 / "profiles" / p / n).read_bytes() for n in PROFILE_LISTS if (mo2 / "profiles" / p / n).is_file()}
                for p in args.profile}
    if args.reference:
        reference_mismatch(args.reference, [(p, (e.get("replaced") or {}).get(p)) for e in entries for p in args.profile],
                           {p: states_from_lines(list_lines(refs[p]["modlist.txt"])) for p in args.profile})
    writes: dict[Path, tuple[bytes, bytes]] = {}
    replaced: dict[str, str] = {}
    enabled_mods: set[str] = set()
    for profile in args.profile:
        ref_states = states_from_lines(list_lines(refs[profile]["modlist.txt"]))
        ref_plugins = list_lines(refs[profile].get("plugins.txt"))
        ref_active = {l[1:].lower() for l in ref_plugins if l.startswith("*")}
        path, lines, nl = read_modlist(mo2 / "profiles" / profile)
        before = nl.join(lines).encode("utf-8")
        decisions = []
        for e in entries:
            new = e["folder"]
            old = old_for(e, profile, ref_states)
            enabled, rule, detail = decide_state(mo2, rules, new, old, ref_states, (e.get("entry") or {}).get("state", "inherit"), scan)
            note_state(new, profile, enabled, rule, detail)
            live_old = lookup_ci(states_from_lines(lines), old)
            if live_old and live_old.lower() == new.lower():
                live_old = None  # reinstalled in place: there is no separate old folder to disable
            set_mod_line(lines, new, enabled, above=live_old)
            if live_old:
                set_mod_line(lines, live_old, False)
                replaced[live_old.lower()] = new
            decisions.append((new, old, enabled))
            print(f"{profile}: {'+' if enabled else '-'}{new}  [{rule}]" + (f"  (old {old} -> disabled)" if old else ""))
        # Entries whose folder is gone (deleted mods): MO2 drops them at its next start, which would change the lists
        # under a running QA launch, so drop them here while the lists are being written anyway.
        gone = [l for l in lines if l[:1] in ("+", "-") and not l.endswith("_separator") and not (mo2 / "mods" / l[1:]).is_dir()]
        for l in gone:
            lines.remove(l)
            report().add("MISSING_MOD_ENTRY", "warn" if l[0] == "+" else "info", f"{profile}/{l[1:]}", "no mod folder; entry removed")
        after = nl.join(lines).encode("utf-8")
        if after != before:
            writes[path] = (before, after)
        now = states_from_lines(lines)
        enabled_mods |= {m for m, on in now.items() if on}
        # Plugins: a new mod's plugin is active iff it was active in the reference, or the mod is new and enabled.
        providers: dict[str, set[str]] = {}
        for mod, on in now.items():
            if on:
                for p in root_plugins(mo2 / "mods" / mod):
                    providers.setdefault(p.lower(), set()).add(mod)
        plugins_txt = mo2 / "profiles" / profile / "plugins.txt"
        listed_now = {l.lstrip("*").lower() for l in list_lines(plugins_txt.read_bytes() if plugins_txt.is_file() else b"")}
        ref_listed = {l.lstrip("*").lower() for l in ref_plugins}
        plugin_states = {}
        for new, old, enabled in decisions:
            new_plugins = {p.lower() for p in root_plugins(mo2 / "mods" / new)}
            mine = {new} | ({lookup_ci(now, old)} if old else set())
            for p in root_plugins(mo2 / "mods" / new) + (root_plugins(mo2 / "mods" / old) if old else []):
                if providers.get(p.lower(), set()) - mine:
                    continue  # another enabled mod also provides it; leave it as it is
                if enabled and p.lower() in new_plugins:
                    plugin_states[p] = p.lower() in ref_active or old is None
                    if not plugin_states[p] and p.lower() not in ref_listed:
                        report().add("PLUGIN_NEW_INACTIVE", "warn", f"{profile}/{p}", f"{new} adds {p}, which the reference did not "
                                     "list; it is listed inactive")
                else:  # a plugin of a disabled mod
                    plugin_states[p] = False if p.lower() in listed_now else None
        for p, (old_b, new_b) in plugin_lists(mo2, profile, plugin_states, rules["lod_last"]).items():
            if new_b != old_b:
                writes[p] = (old_b, new_b)
    ini = mo2 / "ModOrganizer.ini"
    if ini.is_file():
        before_ini = Executables(ini.read_bytes())
        exes = Executables(before_ini.data)
        plan_executables(mo2, exes, replaced, [e["folder"] for e in entries], enabled_mods, rules["executables"])
        if exes.to_bytes() != before_ini.data:
            writes[ini] = (before_ini.data, exes.to_bytes())
    for path in writes:
        print(f"{'write' if args.apply else 'would write'} {path.relative_to(mo2).as_posix()}")
    if not args.apply or not writes:
        return
    require_tools_closed()
    report().rollback = {"snapshot": str(auto_snapshot(mo2, "reconcile", args.profile, ini.is_file(), args.snapshot))}
    for path, (_, data) in writes.items():
        atomic_write(path, data)
    if ini in writes:
        bad = verify_executables(mo2, ini.read_bytes(), before_ini)
        if bad:
            atomic_write(ini, writes[ini][0])
            raise ModopsError("EXE_MISSING_AFTER_WRITE", f"after the write these executables point at missing files: {bad}; "
                              "ModOrganizer.ini was put back")


# ---------------------------------------------------------------- carry-over

NEVER_CARRY_EXT = (".dll", ".pdb", ".exe", ".log", ".bak")
NEVER_CARRY_NAMES = ("readme", "license", "licence", "changelog", "changes", "credits", "third_party", "thirdparty", "notice",
                     "copying", "authors")
DOC_EXT = ("", ".txt", ".md", ".markdown", ".pdf", ".htm", ".html", ".rtf", ".doc", ".docx", ".odt", ".url")
GENERIC_DIRS = {"", ".", "plugins", "skse", "config", "configs", "settings", "mcm", "interface", "data"}


def mod_files(mod_dir: Path) -> dict[str, str]:
    """{lower-case relative path: relative path as spelled on disk} for every file of a mod except meta.ini."""
    if not mod_dir.is_dir():
        return {}
    rels = (p.relative_to(mod_dir).as_posix() for p in mod_dir.rglob("*") if p.is_file())
    return {r.lower(): r for r in sorted(rels) if r.lower() != "meta.ini"}


def is_carry_config(low: str) -> bool:
    return is_config_file(low) or low.startswith(("mcm/config/", "mcm/settings/"))


def carry_class(low: str, never_globs) -> str:
    """NEVER (binaries, logs, installer and documentation files, rules.never_carry), CONFIG, or OTHER."""
    parts = low.split("/")
    name = Path(parts[-1])
    # Documentation by name only for document-like files: a script such as NoticeBoardScript.pex is game content.
    doc_named = name.suffix in DOC_EXT and re.match(r"(%s)(?![a-z])" % "|".join(NEVER_CARRY_NAMES), name.name) is not None
    if (low.endswith(NEVER_CARRY_EXT) or parts[0] == "fomod" or any(p in ("doc", "docs", "documentation") for p in parts[:-1])
            or doc_named or any(fnmatch.fnmatch(low, g.lower()) for g in never_globs)):
        return "NEVER"
    return "CONFIG" if is_carry_config(low) else "OTHER"


def config_route(low: str, new_files: dict[str, str]) -> list[str]:
    """New config files that look like a renamed copy of this old config (config.toml -> YesImSure.toml): same stem as
    the old file, or named after the old file's own folder (SKSE/Plugins/YesImSure/config.toml)."""
    p = Path(low)
    keys = {p.stem} | ({p.parent.name} if p.parent.name not in GENERIC_DIRS else set())
    return sorted(r for r in new_files if is_carry_config(r) and r != low and Path(r).stem in keys and config_area(r) == config_area(low))


def config_area(low: str) -> str:
    """Where a config is read from: SKSE/Plugins, MCM/Config or MCM/Settings (any depth), otherwise its own folder.
    A rename stays inside one area; MCM/Settings/Foo.ini is not a renamed SKSE/Plugins/Foo.ini."""
    return next((a for a in CONFIG_DIRS if low.startswith(a)), Path(low).parent.as_posix())


def identity(files: dict[str, str]) -> set[str]:
    """What names a mod regardless of its Nexus id: its SKSE plugin DLLs, root plugins and Nemesis patch codes."""
    ids = set()
    for low in files:
        parts = low.split("/")
        if len(parts) == 3 and parts[:2] == ["skse", "plugins"] and low.endswith(".dll"):
            ids.add("dll:" + parts[2])
        elif len(parts) == 1 and low.endswith((".esp", ".esm", ".esl")):
            ids.add("plugin:" + low)
        elif len(parts) > 3 and parts[:2] == ["nemesis_engine", "mod"]:
            ids.add("nemesis:" + parts[2])
    return ids


def lineage(mo2: Path, old: str, new: str, rules: dict, explicit: str | None = None) -> tuple[str, str]:
    """(same | different, why). First match wins: an explicit lineage in the list entry, rules.replacements (matched in
    either direction), equal Nexus mod ids, a shared identity file; otherwise different."""
    if explicit in ("same", "different"):
        return explicit, "list entry"
    for r in rules.get("replacements", []):
        if ((name_matches(old, [r["old_glob"]]) and name_matches(new, [r["new_glob"]]))
                or (name_matches(new, [r["old_glob"]]) and name_matches(old, [r["new_glob"]]))):
            return r["relation"], f"rules.replacements {r['old_glob']} -> {r['new_glob']}"
    a, b = (read_meta(mo2 / "mods" / m).get("modid", "").strip() for m in (old, new))
    if a.isdigit() and int(a) > 0 and a == b:
        return "same", f"Nexus mod id {a}"
    shared = identity(mod_files(mo2 / "mods" / old)) & identity(mod_files(mo2 / "mods" / new))
    if shared:
        return "same", "shares " + ", ".join(sorted(shared)[:3])
    return "different", "no shared id, DLL, plugin or Nemesis patch"


def stock_hashes(mo2: Path, mod: str) -> dict[str, str] | None:
    """{lower-case relative path: sha256} from the stock record install wrote, or None for mods installed before it."""
    path = mo2 / "modops" / "stock" / mod / "manifest.json"
    if not path.is_file():
        return None
    try:
        files = json.loads(path.read_bytes().decode("utf-8")).get("files")
    except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
        raise ModopsError("STOCK_INVALID", f"unreadable stock record: {path}") from None
    if not isinstance(files, dict):
        raise ModopsError("STOCK_INVALID", f"stock record without files: {path}")
    return {k.lower(): v for k, v in files.items()}


def carry_plan(mo2: Path, old: str, new: str, rules: dict, explicit: str | None = None) -> dict:
    """What carry-over would do for one replaced pair (it writes nothing)."""
    relation, why = lineage(mo2, old, new, rules, explicit)
    olds, news = mod_files(mo2 / "mods" / old), mod_files(mo2 / "mods" / new)
    plan = {"old": old, "new": new, "lineage": relation, "lineage_rule": why, "carry": [], "routed": [], "review": [], "never": [],
            "not_carried": [], "config_changed": []}
    old_only = [low for low in olds if low not in news]
    if relation == "different":
        stock = stock_hashes(mo2, old)
        plan["not_carried"] = [olds[low] for low in old_only]
        for low in old_only:
            if is_carry_config(low) and (stock is None or stock.get(low) != sha256_file(mo2 / "mods" / old / olds[low])):
                plan["config_changed"].append((olds[low], "no stock record" if stock is None else "differs from its stock copy"))
        return plan
    # A partial update ships only files the old mod had, plus SKSE plugins: a DLL-only port under another Nexus id.
    # Its own documentation and debug files (never carried either way) do not make it a full update.
    never = rules.get("never_carry", [])
    partial = all(low in olds or low.startswith("skse/plugins/") or carry_class(low, never) == "NEVER" for low in news)
    for low in old_only:
        cls = carry_class(low, never)
        if cls == "NEVER":
            plan["never"].append(olds[low])
        elif cls == "CONFIG":
            route = config_route(low, news)
            if route:
                plan["routed"].append((olds[low], [news[r] for r in route]))
            else:
                plan["carry"].append((olds[low], cls, "config"))
        elif partial:
            plan["carry"].append((olds[low], cls, "partial update"))
        else:
            plan["review"].append(olds[low])
    return plan


def apply_carry(mo2: Path, plans: list[dict]) -> list[Path]:
    """Copy every planned file without overwriting, verified by SHA256; an existing destination stops it before any write."""
    jobs = [(mo2 / "mods" / p["old"] / rel, mo2 / "mods" / p["new"] / rel, p, rel, cls, rule)
            for p in plans for rel, cls, rule in p["carry"]]
    conflicts = [str(dst.relative_to(mo2 / "mods")) for _, dst, *_ in jobs if dst.exists() or find_ci(dst.parents[0], dst.name)]
    if conflicts:
        raise ModopsError("CARRY_CONFLICT", f"destination already exists, nothing was copied: {conflicts[:10]}")
    copied: list[Path] = []
    logs: dict[str, list] = {}
    try:
        for src, dst, p, rel, cls, rule in jobs:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(dst)
            digest = sha256_file(src)
            if sha256_file(dst) != digest:
                raise ModopsError("CARRY_VERIFY", f"copy of {rel} does not match its source")
            logs.setdefault(p["new"], []).append({"file": rel, "class": cls, "rule": rule, "old": p["old"], "sha256": digest,
                                                  "at": utc_now()})
    except BaseException:
        for dst in copied:
            dst.unlink(missing_ok=True)
        raise
    for new, rows in logs.items():
        path = mo2 / "modops" / "carry" / new / "carry-log.json"
        data = json.loads(path.read_bytes().decode("utf-8")) if path.is_file() else {"schema": "modops.carry-log.v1", "mod": new,
                                                                                      "entries": []}
        data["entries"] += rows
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, data)
    return copied


def replaced_pairs(mo2: Path, args) -> list[tuple[str, str, str | None]]:
    """(old, new, explicit lineage) from --old/--new or from an install report, old folders spelled as on disk."""
    folders = [d.name for d in (mo2 / "mods").iterdir() if d.is_dir()]
    if args.install_report:
        if args.old or args.new:
            raise ModopsError("USAGE", "give either --install-report or --old and --new")
        pairs = []
        for e in load_install_report(Path(args.install_report)):
            names = set((e.get("replaced") or {}).values()) | {(e.get("entry") or {}).get("old") or ""}
            for old in sorted({lookup_ci(folders, n) for n in names if n} - {None}):
                if old.lower() != e["folder"].lower() and (old, e["folder"]) not in [(a, b) for a, b, _ in pairs]:
                    pairs.append((old, e["folder"], (e.get("entry") or {}).get("lineage")))
        return pairs
    if not (args.old and args.new):
        raise ModopsError("USAGE", "give --old and --new, or --install-report")
    old, new = lookup_ci(folders, args.old), lookup_ci(folders, args.new)
    if not old or not new:
        raise ModopsError("MOD_NOT_FOUND", f"not in mods/: {args.old if not old else args.new}")
    return [(old, new, None)]


def cmd_carry_over(args):
    """Copy files only the old version had into the new one, for same-lineage replacements. Writes only with --apply."""
    mo2 = Path(args.mo2)
    rules = load_rules(args.rules)
    plans = []
    for old, new, explicit in replaced_pairs(mo2, args):
        plan = carry_plan(mo2, old, new, rules, explicit)
        plans.append(plan)
        pair = f"{old} -> {new}"
        report().add("LINEAGE", "info", pair, plan["lineage"], rule=plan["lineage_rule"])
        print(f"{pair}: {plan['lineage']} ({plan['lineage_rule']})")
        if plan["lineage"] == "different":
            if plan["not_carried"]:
                report().add("OLD_ONLY_NOT_CARRIED", "info", pair, f"{len(plan['not_carried'])} files of a different mod are not carried")
            for rel, why in plan["config_changed"]:
                report().add("CONFIG_NOT_CARRIED", "warn", f"{old}/{rel}", f"owner config of the replaced mod is not carried ({why})")
            continue
        for rel, cls, rule in plan["carry"]:
            report().add("CARRY", "info", f"{new}/{rel}", cls, rule=rule)
            print(f"  carry {rel}  [{cls}]")
        for rel, targets in plan["routed"]:
            report().add("CONFIG_ROUTED", "info", f"{old}/{rel}", f"renamed to {', '.join(targets)}; config-merge handles it")
        for rel in plan["never"]:
            report().add("NOT_CARRIED", "info", f"{old}/{rel}", "binary, log, installer or documentation file")
        if plan["review"]:
            report().human("CARRY_REVIEW", f"{pair}: a full update dropped {len(plan['review'])} files the old version had; copy the ones "
                           f"still needed or list them in rules.never_carry: {plan['review'][:20]}")
    ready = [p for p in plans if p["lineage"] == "same" and not p["review"] and p["carry"]]
    if not args.apply or not ready:
        return
    require_tools_closed()
    copied = apply_carry(mo2, ready)
    print(f"carried {len(copied)} files")
    plugins = [(p["new"], rel) for p in ready for rel, _, _ in p["carry"] if "/" not in rel and rel.lower().endswith((".esp", ".esm", ".esl"))]
    if not plugins:
        return
    if not (args.reference and args.profile):
        report().add("PLUGIN_STATE_UNCHANGED", "warn", detail=f"carried plugins {[r for _, r in plugins]} were not listed; pass --reference "
                     "and --profile to set them from the reference")
        return
    refs = reference_lists(Path(args.reference), mo2, args.profile)
    report().rollback = {"snapshot": str(auto_snapshot(mo2, "carry-over", args.profile))}
    for profile in args.profile:
        active = {l[1:].lower() for l in list_lines(refs[profile].get("plugins.txt")) if l.startswith("*")}
        on = states_from_lines(read_modlist(mo2 / "profiles" / profile)[1])
        states = {rel: bool(on.get(new)) and rel.lower() in active for new, rel in plugins}
        edit_plugins(mo2, profile, states, rules["lod_last"])
        print(f"{profile}: " + ", ".join(f"{'*' if a else ''}{p}" for p, a in states.items()))


# ---------------------------------------------------------------- config-merge

UTF8_BOM = b"\xef\xbb\xbf"


class ConfigUnparseable(Exception):
    pass


def split_text(data: bytes) -> tuple[bytes, str, str]:
    """(BOM, text without it, newline style) of a UTF-8 config file."""
    bom = UTF8_BOM if data.startswith(UTF8_BOM) else b""
    try:
        text = data[len(bom):].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ConfigUnparseable(str(exc)) from None
    return bom, text, "\r\n" if "\r\n" in text else "\n"


def text_type(value: str) -> str:
    low = value.strip().lower()
    if low in ("true", "false"):
        return "bool"
    return "number" if re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?", low) else "string"


def py_type(value) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    return {str: "string", list: "array", dict: "table"}.get(type(value), "other")


class IniDoc:
    """Line-based INI: case-insensitive keys, the first duplicate wins; only a key's value text is ever rewritten."""
    kind = "ini"

    def __init__(self, data: bytes):
        self.bom, text, self.nl = split_text(data)
        self.lines = text.split(self.nl)
        self.index, self.names, section = {}, {}, ""
        for i, line in enumerate(self.lines):
            s = line.strip()
            if not s or s[0] in ";#":
                continue
            if s.startswith("[") and s.endswith("]"):
                section = s[1:-1].strip()
                continue
            m = re.match(r"^\s*([^=]+?)\s*=[ \t]*(.*?)[ \t]*$", line)
            if not m:
                raise ConfigUnparseable(f"line {i + 1} is not key=value")
            key = (section.lower(), m.group(1).lower())
            if key not in self.index:
                self.index[key] = [i, m.start(2), m.end(2)]
                self.names[key] = f"{section}.{m.group(1)}" if section else m.group(1)
        self.values = {k: self.lines[i][a:b] for k, (i, a, b) in self.index.items()}

    def leaf(self, key):
        return key[1]

    def typeof(self, key):
        return text_type(self.values[key])

    def token(self, key):
        return self.values[key]

    def set(self, key, token):
        i, a, b = self.index[key]
        self.lines[i] = self.lines[i][:a] + token + self.lines[i][b:]
        self.index[key][2] = a + len(token)
        self.values[key] = token

    def to_bytes(self):
        return self.bom + self.nl.join(self.lines).encode("utf-8")


class TomlDoc:
    """TOML read with tomllib; the writer replaces only the value text on a key's own line and refuses anything else
    (multi-line values, dotted or inline-table keys, arrays of tables) with NEEDS_HUMAN."""
    kind = "toml"

    def __init__(self, data: bytes):
        self.bom, text, self.nl = split_text(data)
        try:
            parsed = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise ConfigUnparseable(str(exc)) from None
        self.values = {}

        def flatten(prefix, table):  # an array of tables stays one value, which the writer refuses to edit
            for k, v in table.items():
                if isinstance(v, dict):
                    flatten(prefix + (k,), v)
                else:
                    self.values[prefix + (k,)] = v

        flatten((), parsed)
        self.names = {k: ".".join(k) for k in self.values}
        self.lines = text.split(self.nl)
        self.index, table = {}, ()
        for i, line in enumerate(self.lines):
            if line.lstrip().startswith("[["):
                table = None  # inside an array of tables: never written
                continue
            m = re.match(r"^\s*\[\s*([^\[\]]+?)\s*\]\s*(#.*)?$", line)
            if m:
                table = tuple(p.strip().strip("\"'") for p in m.group(1).split("."))
                continue
            m = re.match(r"^\s*([A-Za-z0-9_-]+|\"[^\"\\]*\"|'[^']*')\s*=[ \t]*", line)
            if m and table is not None:
                key = table + (m.group(1).strip("\"'"),)
                end = self._token_end(line[m.end():], self.values.get(key, self))
                if end is not None and key not in self.index:
                    self.index[key] = [i, m.end(), m.end() + end]

    @staticmethod
    def _token_end(rest: str, expected):
        """Length of the value token at the start of `rest`: it must parse alone to `expected`, followed only by a comment."""
        cuts = sorted({i for i, ch in enumerate(rest) if ch == "#"} | {len(rest)})
        for cut in cuts:
            token = rest[:cut].rstrip()
            if not token or not re.fullmatch(r"\s*(#.*)?", rest[len(token):]):
                continue
            try:
                if tomllib.loads("x = " + token)["x"] == expected:
                    return len(token)
            except tomllib.TOMLDecodeError:
                continue
        return None

    def leaf(self, key):
        return key[-1]

    def typeof(self, key):
        return py_type(self.values[key])

    def token(self, key):
        if key not in self.index:
            return None
        i, a, b = self.index[key]
        return self.lines[i][a:b]

    def set(self, key, token):
        if key not in self.index:
            raise ModopsError("TOML_UNSUPPORTED", f"{self.names.get(key, key)} is not a single-line key = value this writer can edit",
                              "NEEDS_HUMAN")
        i, a, b = self.index[key]
        self.lines[i] = self.lines[i][:a] + token + self.lines[i][b:]
        self.index[key][2] = a + len(token)
        self.values[key] = tomllib.loads("x = " + token)["x"]

    def to_bytes(self):
        return self.bom + self.nl.join(self.lines).encode("utf-8")


class JsonDoc:
    """JSON with flattened object paths; written back with the original indent, BOM and newline style."""
    kind = "json"

    def __init__(self, data: bytes):
        self.bom, self.text, self.nl = split_text(data)
        try:
            self.obj = json.loads(self.text)
        except json.JSONDecodeError as exc:
            raise ConfigUnparseable(str(exc)) from None
        self.values = {}

        def flatten(prefix, node):
            for k, v in node.items():
                if isinstance(v, dict) and v:
                    flatten(prefix + (k,), v)
                else:
                    self.values[prefix + (k,)] = v

        if not isinstance(self.obj, dict):
            raise ConfigUnparseable("top level is not an object")
        flatten((), self.obj)
        self.names = {k: ".".join(k) for k in self.values}
        self.changed = False

    def leaf(self, key):
        return key[-1]

    def typeof(self, key):
        return py_type(self.values[key])

    def token(self, key):
        return self.values[key]

    def set(self, key, value):
        node = self.obj
        for k in key[:-1]:
            node = node[k]
        node[key[-1]] = value
        self.values[key] = value
        self.changed = True

    def to_bytes(self):
        if not self.changed:
            return self.bom + self.text.encode("utf-8")
        m = re.search(r"\n([ \t]+)\S", self.text)
        indent = m.group(1) if m else None
        sep = (",", ": ") if re.search(r"\":\s", self.text) or indent else (",", ":")
        out = json.dumps(self.obj, indent=indent, separators=sep, ensure_ascii="\\u" in self.text)
        if self.text.endswith(("\n", "\r\n")):
            out += "\n"
        return self.bom + out.replace("\n", self.nl).encode("utf-8")


CONFIG_KINDS = {".ini": IniDoc, ".toml": TomlDoc, ".json": JsonDoc}


def parse_config(rel: str, data: bytes | None):
    """A key-level document for rel's kind, or None when the file is read as bytes (unknown kind or unparseable)."""
    kind = CONFIG_KINDS.get(Path(rel).suffix.lower())
    if kind is None or data is None:
        return None
    try:
        return kind(data)
    except ConfigUnparseable:
        return None


def key_rule(rules: dict, name: str, mod_names, rel: str, doc, key) -> dict | None:
    """The first rules entry ({mod_glob, file_glob, keys}) that covers this key of this file."""
    for item in rules:
        if (any(name_matches(m, [item["mod_glob"]]) for m in mod_names) and fnmatch.fnmatch(rel.lower(), item["file_glob"].lower())
                and ("*" in item["keys"] if doc is None else
                     any(fnmatch.fnmatch(str(t).lower(), k.lower()) for k in item["keys"] for t in (doc.names[key], doc.leaf(key))))):
            return item
    return None


class _Missing:
    def __repr__(self):
        return "<missing>"


MISSING = _Missing()


def jsonable(value):
    if value is MISSING:
        return None
    return value if isinstance(value, (str, int, float, bool, type(None), list, dict)) else str(value)


class MergeState:
    """The target files of one pair: stock bytes for decisions, current documents for writing."""

    def __init__(self, mo2: Path, new: str):
        self.mo2, self.new = mo2, new
        self.files = mod_files(mo2 / "mods" / new)
        self.stock = stock_hashes(mo2, new)
        self.docs: dict[str, tuple] = {}

    def stock_bytes(self, low: str) -> bytes | None:
        rel = self.files[low]
        copy = self.mo2 / "modops" / "stock" / self.new / "files" / rel
        if self.stock is not None and low in self.stock and copy.is_file():
            return copy.read_bytes()
        return (self.mo2 / "mods" / self.new / rel).read_bytes()  # no stock copy (installed before stock capture, or carried)

    def doc(self, low: str):
        """(stock document, current document, current bytes) for a file of the new mod."""
        if low not in self.docs:
            current = (self.mo2 / "mods" / self.new / self.files[low]).read_bytes()
            self.docs[low] = (parse_config(low, self.stock_bytes(low)), parse_config(low, current), current)
        return self.docs[low]


def merge_pair(mo2: Path, old: str, new: str, rules: dict) -> tuple[list[dict], dict[str, bytes]]:
    """(merge-log rows, {new file relative path: bytes to write}) for one replaced pair."""
    olds = mod_files(mo2 / "mods" / old)
    old_stock = stock_hashes(mo2, old)
    state = MergeState(mo2, new)
    rows, whole = [], {}
    mods = (old, new)

    def row(file, target, key, s, o, n, result, rule=None, human=None):
        rows.append({"file": file, "target": target, "key": key, "old_stock": jsonable(s), "old_owner": jsonable(o),
                     "new_stock": jsonable(n), "result": result, "rule": rule})
        subject = f"{new}/{target or file}" + (f" {key}" if key else "")
        if human:
            report().human(result, f"{subject}: {human}")
        elif result not in ("NOT_TUNED", "SAME", "UNTOUCHED", "ALREADY_OWNER"):
            report().add(result, "info", subject, f"{jsonable(o)!r}", rule=rule)

    def moved_candidates(low, odoc, key, exclude):
        hits = []
        for other in sorted(state.files):
            if other == exclude or not is_carry_config(other) or Path(other).suffix.lower() != Path(low).suffix.lower():
                continue
            sdoc, cdoc, _ = state.doc(other)
            if sdoc is None or cdoc is None:
                continue
            leaf = odoc.leaf(key)
            hits += [(other, k) for k in sdoc.values
                     if (sdoc.leaf(k).lower() == leaf.lower() if sdoc.kind == "ini" else sdoc.leaf(k) == leaf) and sdoc.typeof(k) == odoc.typeof(key)]
        return hits

    def apply(low, target, key, odoc, okey, s, o, why, moved=False):
        """Write the owner's value into target[key], unless new stock changed it too."""
        sdoc, cdoc, _ = state.doc(target)
        n = sdoc.values.get(key, MISSING) if sdoc else MISSING
        name = odoc.names[okey]
        if cdoc is None or key not in cdoc.values:
            return row(low, target, name, s, o, n, "KEY_NOT_IN_TARGET", why, "the new file no longer has this key where it can be written")
        if cdoc.values[key] == o:
            return row(low, target, name, s, o, n, "ALREADY_OWNER", why)
        if s is not MISSING and n is not MISSING and n != s and n != o:
            item = key_rule(rules.get("owner_wins", []), name, mods, low, odoc, okey)
            if not item:
                return row(low, target, name, s, o, n, "CONFLICT", why, f"owner set {o!r}, the new version changed {s!r} to {n!r}; "
                           "pick one, or list the key in rules.owner_wins")
            why = "owner_wins"
        token = odoc.token(okey)
        if token is None:
            return row(low, target, name, s, o, n, "TOML_UNSUPPORTED", why, "the owner's value is not a single-line value")
        try:
            cdoc.set(key, token)
        except ModopsError as exc:
            return row(low, target, name, s, o, n, exc.code, why, str(exc))
        row(low, target, name, s, o, n, "KEY_MOVED" if moved else "OWNER_VALUE_KEPT", why if target == low or moved else why + ", renamed file")

    for low, rel in olds.items():
        if not is_carry_config(low):
            continue
        owner = (mo2 / "mods" / old / rel).read_bytes()
        stock_copy = mo2 / "modops" / "stock" / old / "files" / rel
        if old_stock is not None and old_stock.get(low) == hashlib.sha256(owner).hexdigest():
            continue  # untouched by the owner: the new version's file stands
        s_bytes = stock_copy.read_bytes() if old_stock is not None and stock_copy.is_file() else None
        routes = config_route(low, state.files) if low not in state.files else []
        target = low if low in state.files else (routes[0] if len(routes) == 1 else None)
        odoc, sdoc = parse_config(low, owner), parse_config(low, s_bytes)
        if odoc is None or (s_bytes is not None and sdoc is None):  # read as bytes
            if target is None:
                continue  # carry-over's business
            n_bytes = state.stock_bytes(target)
            digest = lambda b: hashlib.sha256(b).hexdigest() if b is not None else None
            s, o, n = digest(s_bytes), digest(owner), digest(n_bytes)
            if o == n:
                row(low, target, None, s, o, n, "SAME")
            elif s_bytes is not None and s == o:
                row(low, target, None, s, o, n, "NOT_TUNED")
            elif s_bytes is not None and n == s:
                whole[state.files[target]] = owner
                row(low, target, None, s, o, n, "OWNER_FILE_KEPT", "byte rule")
            elif s_bytes is None and key_rule(rules.get("preserve_keys", []), None, mods, low, None, None):
                whole[state.files[target]] = owner
                row(low, target, None, s, o, n, "OWNER_FILE_KEPT", "preserve_keys")
            elif s_bytes is None and key_rule(rules.get("new_wins", []), None, mods, low, None, None):
                row(low, target, None, s, o, n, "NEW_FILE_KEPT", "new_wins")
            else:
                row(low, target, None, s, o, n, "BYTES_CONFLICT" if s_bytes is not None else "BYTES_NO_STOCK", "byte rule",
                    "both the owner and the new version changed this file" if s_bytes is not None else
                    "no stock copy of the old version; compare by hand")
            continue
        tdoc = state.doc(target)[0] if target else None
        if target and tdoc is None:
            if sdoc is None and key_rule(rules.get("new_wins", []), None, mods, low, None, None):
                row(low, target, None, None, None, None, "NEW_FILE_KEPT", "new_wins")
            else:
                row(low, target, None, None, None, None, "TARGET_UNPARSEABLE", None, "the new file cannot be read as " + odoc.kind)
            continue
        for key in sorted(set(odoc.values) | set(sdoc.values if sdoc else ()), key=str):
            o = odoc.values.get(key, MISSING)
            name = (odoc.names.get(key) or sdoc.names.get(key))
            if sdoc is not None:
                s = sdoc.values.get(key, MISSING)
                if o == s:
                    row(low, target, name, s, o, (tdoc.values.get(key, MISSING) if tdoc else MISSING), "NOT_TUNED")
                    continue
                if o is MISSING:
                    row(low, target, name, s, o, MISSING, "OWNER_REMOVED_KEY", None, "the owner removed this key; decide by hand")
                    continue
                why = "tuned"
            else:
                s = MISSING
                n = tdoc.values.get(key, MISSING) if tdoc else MISSING
                if o == n:
                    row(low, target, name, s, o, n, "SAME")
                    continue
                if not key_rule(rules.get("preserve_keys", []), name, mods, low, odoc, key):
                    if target is not None and key_rule(rules.get("new_wins", []), name, mods, low, odoc, key):
                        row(low, target, name, s, o, n, "NEW_VALUE_KEPT", "new_wins")
                    elif target is not None:
                        row(low, target, name, s, o, n, "NO_STOCK_DIFF", None, "no stock copy of the old version, so it is unknown "
                            "whether the owner tuned this; decide by hand, or add rules.preserve_keys (keep the old value) or "
                            "rules.new_wins (take the new one)")
                    continue
                why = "preserve_keys"
            if tdoc is not None and key in tdoc.values:
                apply(low, target, key, odoc, key, s, o, why)
                continue
            hits = moved_candidates(low, odoc, key, target)
            if len(hits) != 1:
                row(low, target, name, s, o, MISSING, "KEY_DROPPED", why, f"{len(hits)} same-name keys in the new version's "
                    f"configs: {[f'{f}:{k}' for f, k in hits][:5]}")
                continue
            apply(low, hits[0][0], hits[0][1], odoc, key, s, o, why, moved=True)
    writes = {rel: data for rel, data in whole.items() if (mo2 / "mods" / new / rel).read_bytes() != data}
    for low, (sdoc, cdoc, current) in state.docs.items():
        if cdoc is None:
            continue
        data = cdoc.to_bytes()
        if data == current:
            continue
        check = parse_config(low, data)  # the edit must parse back to exactly the intended values
        if check is None or check.values != cdoc.values:
            raise ModopsError("MERGE_VERIFY", f"{new}/{state.files[low]}: the edited file does not parse back to the intended values")
        writes[state.files[low]] = data
    return rows, writes


def cmd_config_merge(args):
    """Keep owner-tuned config values in the new version, using the stock copies captured at install. Writes only with --apply."""
    mo2 = Path(args.mo2)
    rules = load_rules(args.rules)
    log = {"schema": "modops.merge-log.v1", "created": utc_now(), "pairs": []}
    writes: dict[Path, bytes] = {}
    for old, new, explicit in replaced_pairs(mo2, args):
        relation, why = lineage(mo2, old, new, rules, explicit)
        if relation == "different":
            report().add("LINEAGE_DIFFERENT", "info", f"{old} -> {new}", f"not merged: {why}")
            continue
        rows, files = merge_pair(mo2, old, new, rules)
        log["pairs"].append({"old": old, "new": new, "rows": rows})
        for rel, data in files.items():
            writes[mo2 / "mods" / new / rel] = data
        print(f"{old} -> {new}: {len([r for r in rows if r['result'] not in ('NOT_TUNED', 'SAME')])} keys to look at, {len(files)} files to write")
        for r in rows:
            if r["result"] not in ("NOT_TUNED", "SAME"):
                print(f"  {r['result']:18} {r['target'] or r['file']} {r['key'] or ''}")
    if args.log:
        Path(args.log).parent.mkdir(parents=True, exist_ok=True)
        write_json(Path(args.log), log)
    if not args.apply or not writes:
        return
    require_tools_closed()
    snap = auto_snapshot(mo2, "config-merge", [], extra=[p.relative_to(mo2).as_posix() for p in writes])
    report().rollback = {"snapshot": str(snap)}
    for path, data in writes.items():
        atomic_write(path, data)
    for pair in log["pairs"]:
        path = mo2 / "modops" / "merge" / pair["new"] / "merge-log.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, {**log, "pairs": [pair]})


# ---------------------------------------------------------------- generate (Pandora, PGPatcher)

def path_glob(pattern: str) -> re.Pattern:
    """A case-insensitive path glob: '**/' spans folders (or none), '*' and '?' stay inside one folder, {a,b} alternates."""
    out, i = [], 0
    while i < len(pattern):
        ch = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
            continue
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
            continue
        if ch == "*":
            out.append("[^/]*")
        elif ch == "?":
            out.append("[^/]")
        elif ch == "{":
            end = pattern.find("}", i)
            if end < 0:
                raise re.error(f"unclosed brace in {pattern!r}")
            out.append("(?:" + "|".join(re.escape(p) for p in pattern[i + 1:end].split(",")) + ")")
            i = end + 1
            continue
        else:
            out.append(re.escape(ch))
        i += 1
    return re.compile("".join(out), re.I)


def triggered_by(gen: dict, changed: dict[str, list[str]]) -> list[str]:
    """'mod/path' of changed files that match the generator's trigger globs."""
    pats = [path_glob(t) for t in gen["triggers"]]
    return [f"{mod}/{rel}" for mod, rels in changed.items() for rel in rels if any(p.fullmatch(rel) for p in pats)]


def changed_mods(mo2: Path, entries) -> dict[str, list[str]]:
    """Files of the installed mods and of the old mods they replaced (still in mods/), as lower-case posix paths."""
    folders = [d.name for d in (mo2 / "mods").iterdir() if d.is_dir()]
    names = []
    for e in entries:
        names.append(e["folder"])
        names += [n for n in set((e.get("replaced") or {}).values()) | {(e.get("entry") or {}).get("old") or ""} if n]
    return {m: sorted(mod_files(mo2 / "mods" / m)) for m in dict.fromkeys(lookup_ci(folders, n) for n in names) if m}


def ini_values(path: Path) -> dict[str, str]:
    """key=value lines of a sectionless ini (Nemesis/Pandora info.ini)."""
    out = {}
    for line in path.read_bytes().decode("utf-8-sig", "replace").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out.setdefault(k.strip().lower(), v.strip())
    return out


def pandora_codes(mo2: Path, lines: list[str], output_mod: str) -> list[tuple[str, str]]:
    """(code, name) of every Nemesis_Engine/mod/<code>/info.ini in enabled mods, in modlist order (first provider wins)."""
    found: dict[str, str] = {}
    for line in lines:
        if not line.startswith("+") or line.endswith("_separator") or line[1:].lower() == output_mod.lower():
            continue
        base = find_ci(mo2 / "mods" / line[1:], "Nemesis_Engine/mod")
        for code_dir in sorted(base.iterdir()) if base is not None and base.is_dir() else []:
            info = find_ci(code_dir, "info.ini")
            if code_dir.is_dir() and info is not None and info.is_file() and code_dir.name.lower() not in found:
                found[code_dir.name.lower()] = (code_dir.name, ini_values(info).get("name", code_dir.name))
    return list(found.values())


def active_mods(previous, codes: list[tuple[str, str]]) -> tuple[list[dict], list[str]]:
    """(ActiveMods.json rows, removed codes): the previous order and active flags are kept, codes no enabled mod
    provides any more are dropped, new codes are appended in modlist order, priorities are renumbered 1..n."""
    have = {c.lower(): c for c, _ in codes}
    prev = [(str(r.get("code", "")), r.get("active", True) is not False) for r in previous or [] if isinstance(r, dict)]
    rows, seen = [], set()
    for code, active in prev:
        if code.lower() in have and code.lower() not in seen:
            rows.append((have[code.lower()], active))
            seen.add(code.lower())
    rows += [(c, True) for c, _ in codes if c.lower() not in seen]
    removed = [c for c, _ in prev if c.lower() not in have]
    return [{"code": c, "active": a, "priority": i} for i, (c, a) in enumerate(rows, 1)], removed


PANDORA_MOD_LINE = re.compile(r"^\s*\w+\s*:\s*Pandora Mod \d+ : (.+?)\s*$")


def verify_pandora_log(text: str, expected: list[str]) -> tuple[list[str], list[str]]:
    """(problems, extra names): exactly one 'Pandora Mod N : <name>' line per expected name and no ERROR/FATAL line.
    Names the engine adds by itself (Pandora Base) are extra, not problems. No mod line at all fails closed."""
    names = [re.sub(r"\s+-\s+v\.[\w.\-]+$", "", m.group(1)) for m in map(PANDORA_MOD_LINE.match, text.splitlines()) if m]
    problems = [] if names else ["no 'Pandora Mod N : <name>' line in the log"]
    for name in expected:
        if names.count(name) != 1:
            problems.append(f"{names.count(name)} lines for {name!r}")
    problems += [f"log: {l.strip()[:200]}" for l in text.splitlines() if re.match(r"^\s*(ERROR|FATAL)\b", l)]
    return problems, [n for n in names if n not in expected]


def lines_since(log_text: str, started: float | None) -> list[str]:
    """Log lines written at or after `started` (spdlog '[YYYY-MM-DD HH:MM:SS.mmm]' local time); PGPatcher appends every run
    to the same file. Lines without a timestamp follow the last stamped line's decision."""
    if started is None:
        return log_text.splitlines()
    keep, out = True, []
    for line in log_text.splitlines():
        m = re.match(r"\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})(?:\.\d+)?\]", line)
        if m:
            keep = datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").timestamp() >= started - 2
        if keep:
            out.append(line)
    return out


def verify_pg_output(output: Path, log_text: str | None, started: float | None = None) -> list[str]:
    """Fail on a missing or malformed PG plugin, a missing log or a [critical] log line. PGPatcher's [error] lines
    ('Failed to copy model record', missing masters of outputs disabled for the run) do not stop it: they become warnings."""
    plugins = sorted(p for p in output.iterdir() if p.is_file() and re.fullmatch(r"(?i)PG_.*\.esp", p.name)) if output.is_dir() else []
    problems = [] if plugins else ["no PG_*.esp in the output"]
    for p in plugins:
        try:
            plugin_masters(p)
        except (ValueError, OSError) as exc:
            problems.append(f"{p.name}: {exc}")
    if log_text is None:
        problems.append("the log was not written")
        return problems
    lines = lines_since(log_text, started)
    problems += [f"log: {l.strip()[:200]}" for l in lines if "[critical]" in l.lower()]
    kinds: dict[str, int] = {}
    for l in lines:
        if "[error]" in l.lower():
            kind = re.sub(r"[0-9A-F]{6,8}\b|\S+\.es[pml]\b", "*", l.split("]", 2)[-1].strip())[:120]
            kinds[kind] = kinds.get(kind, 0) + 1
    for kind, count in sorted(kinds.items(), key=lambda kv: -kv[1]):
        report().add("GENERATOR_LOG_ERROR", "warn", "pgpatcher", f"{count} x {kind}")
    return problems


def run_mo2_tool(mo2: Path, profile: str, executable: str, arguments: str | None, log: Path | None, gen: dict, image: str,
                 out_json: Path) -> dict:
    """Run a configured MO2 executable through scripts/runtime/Invoke-Mo2Tool.ps1 and return its run.json."""
    script = Path(__file__).resolve().parents[1] / "scripts" / "runtime" / "Invoke-Mo2Tool.ps1"
    shell = WINDOWS_DIR / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    argv = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Mo2Root", str(mo2),
            "-ProfileName", profile, "-Executable", executable, "-ToolImage", image, "-TimeoutSec", str(gen["timeout_s"]), "-Out", str(out_json)]
    if arguments:
        argv += ["-Arguments", arguments]
    if log is not None:
        argv += ["-LogPath", str(log)]
    if gen.get("done_pattern"):
        argv += ["-DonePattern", gen["done_pattern"]]
    if gen.get("close_on_done"):
        argv.append("-CloseOnDone")
    if gen.get("success_dialog"):
        argv += ["-SuccessDialog", "|".join(f"(?:{p})" for p in gen["success_dialog"])]
    if gen.get("ignore_dialog"):
        argv += ["-IgnoreDialog", "|".join(f"(?:{p})" for p in gen["ignore_dialog"])]
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=gen["timeout_s"] + 600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"script_exit": None, "error": f"{type(exc).__name__}: {exc}"}
    try:
        data = json.loads(out_json.read_bytes().decode("utf-8-sig")) if out_json.is_file() else {}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        data = {"error": f"run.json unreadable: {exc}"}
    return (data if isinstance(data, dict) else {}) | {"script_exit": proc.returncode, "stderr": proc.stderr[-2000:]}


tool_runner = run_mo2_tool  # tests replace this


def reclaim_stray_log(log: Path, started: float) -> bool:
    """Move a generator log that the tool wrote into the real game Data folder back to where the rules expect it.

    Pandora 4.4 writes Engine.log to its working directory (the game's Data folder through MO2's VFS) when the output
    folder has none yet (observed 2026-09-26); the stray file would also be left behind in the game folder.
    """
    stray = Path(GAME_DATA) / log.name
    if (log.is_file() and log.stat().st_mtime >= started - 2) or not stray.is_file() or stray.stat().st_mtime < started - 2:
        return False
    log.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(stray), str(log))
    report().add("LOG_RECLAIMED", "info", str(stray), f"moved into {log}")
    return True


def place_after_masters(mo2: Path, profile: str, plugins: dict, lod_last) -> list[str]:
    """Move each listed non-ESM plugin (name -> effective file) to just after its last master in plugins.txt and
    loadorder.txt, never past the load-last LOD plugins. PGPatcher output can gain masters that load later than its old
    slot (observed 2026-09-26: PG_1.esp after Thaumaturgy.esp and five others)."""
    moved = []
    for list_name in ("plugins.txt", "loadorder.txt"):
        path = mo2 / "profiles" / profile / list_name
        if not path.is_file():
            continue
        raw = path.read_bytes().decode("utf-8")
        nl = "\r\n" if "\r\n" in raw else "\n"
        lines = [l for l in raw.split(nl) if l]
        changed = False
        for name, file in plugins.items():
            data = Path(file).read_bytes()[:12]
            if len(data) < 12 or struct.unpack_from("<I", data, 8)[0] & 0x1:
                continue  # ESM-flagged: the engine loads it with the masters regardless of its line
            masters = {m.lower() for m in plugin_masters(Path(file))}
            key = lambda l: l.lstrip("*").lower()
            idx = next((i for i, l in enumerate(lines) if key(l) == name.lower()), None)
            later = [i for i, l in enumerate(lines) if key(l) in masters]
            if idx is None or not later or max(later) < idx:
                continue
            line = lines.pop(idx)
            target = max(i for i, l in enumerate(lines) if key(l) in masters) + 1
            lod = [i for i, l in enumerate(lines) if name_matches(l.lstrip("*"), lod_last)]
            lines.insert(min([target] + lod), line)
            changed = True
            if list_name == "plugins.txt":
                moved.append(name)
        if changed:
            atomic_write(path, (nl.join(lines) + nl).encode("utf-8"))
    return moved


def run_problems(run: dict, gen: dict) -> list[str]:
    if run.get("script_exit") == 3:
        return [f"DIALOG_UNKNOWN: {run.get('dialogs')}"]
    if run.get("script_exit") != 0:
        return [f"the tool run failed (script exit {run.get('script_exit')}): {run.get('error') or run.get('stderr') or ''}".strip()]
    if gen.get("close_on_done"):
        return [] if run.get("done_seen") else ["the done line never appeared in the log"]
    return [] if run.get("exit_code") == 0 else [f"the tool exited with {run.get('exit_code')}"]


def dir_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file()) if path.is_dir() else 0


def cmd_generate(args):
    """Rerun a generator (rules.generators) with its inputs set up, verify the output, and roll back on failure."""
    mo2 = Path(args.mo2)
    rules = load_rules(args.rules)
    gen = rules["generators"].get(args.name)
    if gen is None:
        raise ModopsError("GENERATOR_UNKNOWN", f"no rules.generators.{args.name}; known: {sorted(rules['generators'])}")
    if args.changed_from:
        hits = triggered_by(gen, changed_mods(mo2, load_install_report(Path(args.changed_from))))
        if not hits:
            report().skipped = True
            report().add("NOT_TRIGGERED", "info", args.name, "no changed file matches the generator's triggers")
            print(f"{args.name}: not triggered by the changed mods; skipped")
            return
        report().add("TRIGGERED", "info", args.name, f"{len(hits)} changed files, e.g. {hits[:3]}")
    profile_dir = mo2 / "profiles" / args.profile
    _, lines, _ = read_modlist(profile_dir)
    output = mo2 / "mods" / gen["output_mod"]
    disable = [l[1:] for l in lines if l.startswith("+") and not l.endswith("_separator") and name_matches(l[1:], gen.get("disable_during_run", []))]
    plugins_txt = profile_dir / "plugins.txt"
    active = [l[1:] for l in list_lines(plugins_txt.read_bytes() if plugins_txt.is_file() else b"") if l.startswith("*")]
    deactivate = [p for p in active if name_matches(p, gen.get("deactivate_plugins", []))]
    ini = mo2 / "ModOrganizer.ini"
    exes = Executables(ini.read_bytes()) if ini.is_file() else Executables(b"")
    entry = next((n for n in sorted(exes.fields) if (exes.get(n, "title")[0] or "").lower() == gen["executable"].lower()), None)
    if entry is None:
        raise ModopsError("EXECUTABLE_UNKNOWN", f"ModOrganizer.ini has no executable titled {gen['executable']!r}")
    binary = exes.get(entry, "binary")[0] or ""
    if not binary:
        raise ModopsError("EXECUTABLE_UNKNOWN", f"the {gen['executable']!r} executable in ModOrganizer.ini has no readable binary")
    image = gen.get("tool_image") or Path(binary.replace("\\", "/")).name
    arguments = gen["args"] if "args" in gen else rules["executables"].get(gen["executable"], exes.get(entry, "arguments")[0] or "")
    arguments = (arguments or "").replace("{mods}", str(mo2 / "mods"))
    log = Path(gen["log"].replace("{output}", str(output)).replace("{mods}", str(mo2 / "mods"))
               .replace("{exe_dir}", str(Path(binary.replace("\\", "/")).parent)))
    log = log if log.is_absolute() else mo2 / log  # a relative log path is read inside the instance, never the working folder
    print(f"{args.name}: run '{gen['executable']}' ({image}) {arguments}\n  disable during the run: {disable}\n  deactivate: {deactivate}\n"
          f"  output {gen['output_mod']} (kept as rollback until verified)\n  log {log}")
    if not args.apply:
        return
    require_tools_closed()
    free, need = shutil.disk_usage(mo2 / "mods").free, 2 * dir_bytes(output)
    if free < need:
        raise ModopsError("DISK_SPACE", f"{free} bytes free on the mods volume; the run needs at least {need} (2x the old output)")
    lod_last = rules["lod_last"]
    baseline = None
    if gen["verify"] == "pg_plugins":
        try:
            baseline = {(k, p) for k, p, _ in plugin_problems(mo2, args.profile, lod_last)[0]}
        except OSError as exc:
            raise ModopsError("PLUGINS_CHECK_UNAVAILABLE", f"plugins-check cannot run before the generator: {exc}") from None
    snap = auto_snapshot(mo2, f"generate-{args.name}", [args.profile], ini=ini.is_file())
    report().rollback = {"snapshot": str(snap)}
    rollback_dir = output.with_name(f"{gen['output_mod']} rollback {datetime.datetime.now(datetime.UTC).strftime('%Y%m%dT%H%M%SZ')}")
    state = {"renamed": False, "created": False}

    def restore_lists():
        for src, data, _ in read_snapshot(snap, mo2, [glob_literal(f"profiles/{args.profile}/") + "*"]):
            atomic_write(mo2 / src, data)

    def undo(why: str):
        failed = []
        steps = [("put back the profile lists", restore_lists)]
        if state["created"]:
            steps.append((f"remove the new {output.name}", lambda: shutil.rmtree(output) if output.exists() else None))
        if state["renamed"]:
            steps.append((f"rename {rollback_dir.name} back", lambda: os.rename(rollback_dir, output)))
        for what, step in steps:
            try:
                step()
            except (OSError, ModopsError) as err:
                failed.append(f"{what}: {err}")
        if failed:
            raise ModopsError("ROLLBACK_FAILED", f"{args.name} failed ({why}) and the rollback did not complete: {'; '.join(failed)}",
                              "ROLLBACK_FAILED")

    started = time.time()
    try:
        path, lines, nl = read_modlist(profile_dir)
        write_modlist(path, [("-" + l[1:]) if l[:1] == "+" and l[1:] in disable else l for l in lines], nl)
        if deactivate:
            edit_plugins(mo2, args.profile, {p: False for p in deactivate}, lod_last)
        if output.exists():
            os.rename(output, rollback_dir)
            state["renamed"] = True
        output.mkdir()
        state["created"] = True
        if state["renamed"] and (rollback_dir / "meta.ini").is_file():
            shutil.copy2(rollback_dir / "meta.ini", output / "meta.ini")
        expected = []
        if gen["verify"] == "pandora_log":
            previous_file = find_ci(rollback_dir, "Pandora_Engine/ActiveMods.json") if state["renamed"] else None
            try:
                previous = json.loads(previous_file.read_bytes().decode("utf-8-sig")) if previous_file is not None else None
            except (UnicodeDecodeError, json.JSONDecodeError):
                previous = None
                report().add("ACTIVE_MODS_UNREADABLE", "warn", str(previous_file), "the previous ActiveMods.json could not be read; "
                             "codes are listed in modlist order")
            codes = pandora_codes(mo2, lines, gen["output_mod"])
            rows, removed = active_mods(previous, codes)
            for code in removed:
                report().add("CODE_REMOVED", "info", code, "no enabled mod provides this Pandora patch any more")
            names = {c.lower(): n for c, n in codes}
            expected = [names[r["code"].lower()] for r in rows if r["active"]]
            (output / "Pandora_Engine").mkdir()
            atomic_write(output / "Pandora_Engine" / "ActiveMods.json", json.dumps(rows, indent=2).replace("\n", "\r\n").encode("utf-8"))
        run = tool_runner(mo2, args.profile, gen["executable"], arguments or None, log, gen, image, snap / "run.json")
        report().add("TOOL_RUN", "info", gen["executable"], json.dumps({k: run.get(k) for k in ("script_exit", "exit_code", "seconds",
                                                                                            "done_seen", "dialogs", "remaining_processes")}))
        restore_lists()
        problems = run_problems(run, gen)
        reclaim_stray_log(log, started)
        log_text = log.read_bytes().decode("utf-8", "replace") if log.is_file() and log.stat().st_mtime >= started - 2 else None
        if gen["verify"] == "pandora_log":
            if log_text is None:
                problems.append(f"the log {log} was not written by this run")
            else:
                found, extra = verify_pandora_log(log_text, expected)
                problems += found
                if extra:
                    report().add("PANDORA_EXTRA_MODS", "info", args.name, f"engine-provided entries: {extra}")
            if not any(p.suffix.lower() == ".hkx" and p.stat().st_mtime >= started - 2 for p in output.rglob("*") if p.is_file()):
                problems.append("no .hkx file was written by this run")
        else:
            problems += verify_pg_output(output, log_text, started)
            if not problems:
                listed = {l.lstrip("*").lower() for l in list_lines(plugins_txt.read_bytes() if plugins_txt.is_file() else b"")}
                new = [p.name for p in sorted(output.iterdir()) if p.is_file() and p.suffix.lower() in (".esp", ".esm", ".esl")
                       and p.name.lower() not in listed]
                if new:
                    edit_plugins(mo2, args.profile, {p: True for p in new}, lod_last)
                    report().add("PLUGIN_ACTIVATED", "info", args.name, f"new output plugins listed active: {new}")
                after = {(k, p): d for k, p, d in plugin_problems(mo2, args.profile, lod_last)[0]}
                problems += [f"plugins-check {k} {p}: {d}" for (k, p), d in after.items() if (k, p) not in baseline]
    except BaseException as exc:
        undo(f"{type(exc).__name__}: {exc}")
        raise
    if problems:
        undo("verification failed")
        for p in problems:
            report().add("GENERATOR_VERIFY", "error", args.name, p)
        print(f"{args.name}: FAIL, rolled back:\n  " + "\n  ".join(problems))
        return
    report().add("GENERATED", "info", args.name, f"{gen['output_mod']} rebuilt in {round(time.time() - started)} s")
    if gen["verify"] == "pg_plugins":
        overlay_sync(mo2, args.profile, [(gen["output_mod"], rollback_dir.name if state["renamed"] else None)], rules, True)
        # Only now do the output plugins win over any stale translated copy, so place and check them again.
        outputs = {f.name: f for f in output.iterdir() if f.is_file() and re.fullmatch(r"(?i)PG_.*\.esp", f.name)}
        moved = place_after_masters(mo2, args.profile, outputs, lod_last)
        if moved:
            report().add("PLUGIN_MOVED", "info", args.name, f"placed after their masters: {moved}")
        final = [(k, p, d) for k, p, d in plugin_problems(mo2, args.profile, lod_last)[0] if (k, p) not in baseline]
        for k, p, d in final:
            report().add("GENERATOR_VERIFY", "error", args.name, f"after overlay-sync, plugins-check {k} {p}: {d}")
        report().add("LOD_REGEN_SUGGESTED", "warn", args.name, "DynDOLOD/TexGen outputs were built from the previous textures; "
                     "regenerate them by hand when LOD matters")
    if state["renamed"]:
        shutil.rmtree(rollback_dir, ignore_errors=True)
        if rollback_dir.exists():
            report().add("ROLLBACK_NOT_DELETED", "warn", rollback_dir.name, "delete it after closing whatever holds its files")
    print(f"{args.name}: PASS")


# ---------------------------------------------------------------- runtime QA: qa-verdict, crash-triage, ini-effective, stray-saves

SKSE_LOADED = re.compile(r"^plugin (.+?) \(.*loaded correctly")
SKSE_REFUSED = re.compile(r"^plugin (.+?) \(.*\) (disabled|must be recompiled|couldn't load)")


def parse_skse_log(text: str) -> tuple[list[str], list[str]]:
    """(loaded plugin DLL names, refusal lines) of a skse64.log."""
    loaded, rejected = [], []
    for line in text.splitlines():
        m = SKSE_LOADED.match(line)
        if m:
            loaded.append(m.group(1))
        elif SKSE_REFUSED.match(line):
            rejected.append(line.strip())
    return loaded, rejected


def refused_dll(line: str) -> str:
    m = re.match(r"^plugin (.+?) \(", line)
    return m.group(1) if m else line


def frame_stats(path: Path, skip_s: float = 30.0) -> dict:
    """Frame-time statistics of a PresentMon CSV (MsBetweenPresents) after dropping the first `skip_s` seconds.

    The time axis is TimeInSeconds when present, otherwise the running sum of the frame times. When an Application
    column lists SkyrimSE.exe, only its rows count. 1% low is 1000 / the mean of the slowest 1% of frame times."""
    try:
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as fh:
            rows = list(csv.DictReader(fh))
    except OSError as exc:
        raise ModopsError("FRAMES_INVALID", f"{path}: {exc}") from None
    if not rows or "MsBetweenPresents" not in rows[0]:
        raise ModopsError("FRAMES_INVALID", f"{path}: not a PresentMon CSV with MsBetweenPresents")
    if any((r.get("Application") or "").lower() == "skyrimse.exe" for r in rows):
        rows = [r for r in rows if (r.get("Application") or "").lower() == "skyrimse.exe"]
    timed = "TimeInSeconds" in rows[0]
    clock, start, frames = 0.0, None, []
    for r in rows:
        try:
            ms = float(r["MsBetweenPresents"])
            t = float(r["TimeInSeconds"]) if timed else clock + ms / 1000
        except (TypeError, ValueError):
            continue
        clock = t
        start = t if start is None else start
        if ms > 0 and t - start >= skip_s:
            frames.append(ms)
    if not frames:
        raise ModopsError("FRAMES_INVALID", f"{path}: no frames after the first {skip_s:g} s")
    ordered = sorted(frames)
    worst = ordered[-max(1, len(ordered) // 100):]
    total = sum(frames)
    return {"frames": len(frames), "seconds": round(total / 1000, 1), "avg_fps": round(1000 * len(frames) / total, 1),
            "p99_ms": round(ordered[min(len(ordered) - 1, -(-99 * len(ordered) // 100) - 1)], 2),
            "one_percent_low_fps": round(1000 / (sum(worst) / len(worst)), 1),
            "frames_over_50ms": sum(1 for ms in frames if ms > 50), "max_ms": round(ordered[-1], 2)}


def read_json_file(path: Path, code: str):
    try:
        return json.loads(Path(path).read_bytes().decode("utf-8-sig"))  # PowerShell 5.1 writes a BOM
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ModopsError(code, f"{path}: {exc}") from None


def list_hashes(profile_dir: Path) -> dict[str, str]:
    return {name: sha256_file(profile_dir / name) for name in PROFILE_LISTS if (profile_dir / name).is_file()}


PILOT_DEFER = ("FOCUS_LOST", "OWNER_ACTIVE")


def judge_launch(rep: StageReport, launch: dict, skse_log: str | None, pilots: list, frames: dict | None, expect, rules: dict,
                 scene: str | None):
    """Add the qa-verdict findings for one observed launch to `rep`; its derived status is the verdict."""
    if launch.get("not_started") in PILOT_DEFER:
        # Invoke-QaLaunch did not start the game because the owner was at the PC; only the formal-save pre-check ran.
        rep.add("LAUNCH_NOT_STARTED", "warn", "launch", f"{launch['not_started']}: last owner input {launch.get('owner_idle_s')} s "
                "before the launch; the game was not started, retry later", escalate="DEFER")
        before = launch.get("formal_saves_before")
        if not isinstance(before, dict) or before.get("pass") is not True:
            rep.add("FORMAL_SAVES_UNVERIFIED" if not isinstance(before, dict) else "FORMAL_SAVES_CHANGED", "error", "formal_saves_before",
                    json.dumps(before))
        return
    if "exited_after_s" in launch:
        rep.add("GAME_EXITED", "error", "launch", f"the game exited on its own after {launch['exited_after_s']} s "
                f"(exit code {launch.get('exit_code')})")
    elif launch.get("keep_running"):
        rep.add("GAME_LEFT_RUNNING", "warn", "launch", "KeepRunning: the game was not closed by Stop-QaGame")
    if launch.get("remaining"):
        rep.add("PROCESSES_REMAINING", "error", "launch", f"still running after Stop-QaGame: {launch['remaining']}")
    if "game_stop" in launch and (launch["game_stop"] != "closed" or launch.get("game_exit_code") != 0):
        # Warn only until real closes show the game's normal exit code; qa-roundtrip already demands 'closed' with 0.
        rep.add("GAME_STOP_ABNORMAL", "warn", "launch", f"Stop-QaGame ended the game as {launch['game_stop']!r} with exit code "
                f"{launch.get('game_exit_code')!r}")
    for d in launch.get("dialogs") or []:
        rep.add("DIALOG", "error", f"{d.get('at_s')} s" if isinstance(d, dict) else "", d.get("text") if isinstance(d, dict) else str(d))
    if skse_log is not None:
        loaded, rejected = parse_skse_log(skse_log)
    elif isinstance(launch.get("loaded"), list):
        loaded, rejected = launch["loaded"], launch.get("rejected") or []
    else:
        loaded, rejected = [], []
        rep.add("SKSE_LOG_MISSING", "error", "launch", "no skse64.log from this launch; SKSE may not have run")
    for line in rejected:
        dll = refused_dll(line)
        if name_matches(dll, rules["known_rejected"]):
            rep.add("KNOWN_REJECTED", "info", dll, line, rule="known_rejected")
        else:
            rep.add("SKSE_REJECTED", "error", dll, line)
    have = {d.lower() for d in loaded}
    for dll in expect:
        if dll.lower() not in have:
            rep.add("EXPECTED_DLL_NOT_LOADED", "error", dll, "SKSE did not report it as loaded")
    for log in launch.get("crash_logs") or []:
        rep.add("CRASH_LOG", "error", str(log), "run crash-triage on it")
    left = {os.path.normcase(os.path.normpath(str(p))) for p in launch.get("formal_root_new_files") or []}
    for key in ("formal_saves_before", "formal_saves_after"):
        value = launch.get(key)
        # New files left in place on purpose (the owner may be playing) are a human action below, not a failure.
        only_left = (isinstance(value, dict) and key == "formal_saves_after" and left and not value.get("removed") and not value.get("changed")
                     and {os.path.normcase(os.path.normpath(str(p))) for p in value.get("added") or []} <= left)
        if not isinstance(value, dict) or (value.get("pass") is not True and not only_left):
            rep.add("FORMAL_SAVES_UNVERIFIED" if not isinstance(value, dict) else "FORMAL_SAVES_CHANGED", "error", key, json.dumps(value))
    vision, seen = launch.get("vision"), launch.get("white_textures_seen")
    if not isinstance(vision, list) or not vision or not isinstance(seen, int) or isinstance(seen, bool):
        rep.add("VISION_UNAVAILABLE", "error", "vision", f"no vision verdicts ({vision!r}); visual quality fails closed")
    else:
        unsure = sum(1 for v in vision if not isinstance(v, dict) or v.get("white_textures") != "no")
        if max(seen, unsure):
            rep.add("WHITE_TEXTURES", "error", "vision", f"{max(seen, unsure)} frames not answered 'no' for white textures")
    for path in launch.get("formal_root_new_files") or []:
        rep.human("FORMAL_ROOT_NEW_FILE", f"a new file appeared in a formal save root during the run and matches no QA save; "
                  f"the owner may be playing, so it was left in place: {path}")
    for moved in launch.get("stray_save_files_moved") or []:
        rep.add("STRAY_SAVE_FILE_MOVED", "info", str(moved), "moved out of a formal save root")
    for name, pilot in pilots:
        result = pilot.get("result") if isinstance(pilot, dict) else None
        if result == "PASS":
            rep.add("PILOT_PASS", "info", name, f"{pilot.get('scenario')} in {pilot.get('seconds')} s")
        elif result in PILOT_DEFER:
            rep.add("PILOT_" + result, "warn", name, "the run needs the owner away from the PC; retry later", escalate="DEFER")
        else:
            rep.add("PILOT_FAILED" if pilot is not None else "PILOT_MISSING", "error", name, f"result {result!r}")
    if frames is not None:
        rep.add("FRAME_STATS", "info", scene or "", json.dumps(frames))
        perf = rules["performance"]
        base = (perf.get("baseline") or {}).get(scene) if scene else None
        if base is None:
            rep.add("PERF_NO_BASELINE", "info", scene or "", "no rules.performance baseline for this scene; numbers are informational")
        else:
            # Owner decision: a regression is a non-blocking warning, never a FAIL.
            ratio = perf.get("min_ratio", 0.9)
            low, over = base.get("one_percent_low_fps"), base.get("frames_over_50ms")
            if low is not None and frames["one_percent_low_fps"] < low * ratio:
                rep.add("PERF_REGRESSION", "warn", scene, f"1% low {frames['one_percent_low_fps']} FPS < {ratio:g} x baseline {low}")
            if over is not None and frames["frames_over_50ms"] > over:
                rep.add("PERF_REGRESSION", "warn", scene, f"{frames['frames_over_50ms']} frames over 50 ms > baseline {over}")


def expected_dlls(mo2: Path, report_path: Path, profile: str | None) -> list[str]:
    """SKSE plugins an install report put in place with a loading verdict, in mods enabled in `profile`."""
    states = mod_states(mo2 / "profiles" / profile) if profile else None
    out = []
    for e in load_install_report(report_path):
        if e.get("status") != "PASS" or (states is not None and not states.get(lookup_ci(states, e["folder"]) or "", False)):
            continue
        out += [Path(str(g["dll"]).replace("\\", "/")).name for g in e.get("gate") or []
                if isinstance(g, dict) and g.get("verdict") in LOADING]
    return out


def cmd_qa_verdict(args):
    """PASS/FAIL/DEFER/NEEDS_HUMAN for one observed launch (Invoke-QaLaunch result.json) and its pilot runs."""
    mo2, rules, rep = Path(args.mo2), load_rules(args.rules), report()
    launch_path = Path(args.launch)
    launch = read_json_file(launch_path, "LAUNCH_RESULT_INVALID")
    if not isinstance(launch, dict):
        raise ModopsError("LAUNCH_RESULT_INVALID", f"{launch_path}: not an object")
    rep.input(launch_path)
    profile = launch.get("profile")
    if args.profile and profile and args.profile != profile:
        raise ModopsError("PROFILE_MISMATCH", f"{launch_path} is a launch of {profile!r}, not {args.profile!r}")
    profile = args.profile or profile
    log_path = launch_path.parent / "skse64.log"
    skse_log = log_path.read_bytes().decode("utf-8", "replace") if log_path.is_file() else None
    pilots = [(Path(p).parent.name or p, read_json_file(Path(p), "PILOT_INVALID") if Path(p).is_file() else None) for p in args.pilot or []]
    frames = None
    if args.frames and not Path(args.frames).is_file():
        # No capture at all (the pilots deferred before the watcher started PresentMon, or it never ran). Performance is
        # non-blocking, so the rest of the launch still decides the verdict; a malformed capture still fails below.
        rep.add("FRAMES_MISSING", "warn", args.scene or "", f"{args.frames}: no frame capture from this launch")
    elif args.frames:
        frames = frame_stats(Path(args.frames), args.skip_s)
    expect = list(args.expect_loaded or [])
    if args.install_report:
        expect += expected_dlls(mo2, Path(args.install_report), profile)
    judge_launch(rep, launch, skse_log, pilots, frames, dict.fromkeys(expect), rules, args.scene)
    lists = launch.get("profile_lists_sha256") if isinstance(launch.get("profile_lists_sha256"), dict) else None
    current = list_hashes(mo2 / "profiles" / profile) if profile and (mo2 / "profiles" / profile / "modlist.txt").is_file() else None
    if lists is None:
        lists = current or {}
        rep.add("LISTS_HASHED_AFTER_LAUNCH", "warn", profile or "", "the launch did not record its list hashes; the current lists are bound")
    elif current is not None and {k.lower(): str(v).lower() for k, v in lists.items()} != current:
        rep.add("LISTS_CHANGED_SINCE_LAUNCH", "warn", profile, "the profile lists differ from the ones the launch recorded")
    verdict = {"schema": "modops.qa-verdict.v1", "status": rep.status, "profile": profile, "created": utc_now(),
               "lists_sha256": {k.lower(): str(v).lower() for k, v in lists.items()}, "launch": str(launch_path),
               "pilots": [n for n, _ in pilots], "frames": frames, "findings": rep.findings, "human_actions": rep.human_actions}
    write_json(Path(args.out) if args.out else launch_path.parent / "verdict.json", verdict)
    print(f"qa-verdict: {rep.status}")
    for f in rep.findings:
        if f["severity"] != "info":
            print(f"  {f['severity']:5} {f['code']} {f['subject']}: {f['detail']}")


# Modules that are the game, the script extender, Windows, the C runtime, graphics drivers or Steam: never the suspect.
SYSTEM_MODULES = ("SkyrimSE.exe", "skse64_*", "ntdll*", "KERNEL*", "ucrtbase*", "msvcp*", "vcruntime*", "d3d*", "dxgi*", "nv*", "amd*",
                  "steam*", "win32u*", "user32*", "combase*")
CRASH_FRAME = re.compile(r"^\s*\[\s*\d+\]\[([PS])\]\s+0x[0-9A-Fa-f]+\s+(.+?)\+[0-9A-Fa-f]+(?:\s|$)")


def parse_crash_log(text: str) -> dict | None:
    """{exception, probable: [module, ...]} from a CrashLoggerSSE log, or None when it has no readable CALL STACK."""
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if l.startswith("CALL STACK")), None)
    if start is None:
        return None
    probable = []
    for line in lines[start + 1:]:
        if not line.strip():
            break
        m = CRASH_FRAME.match(line)
        if m and m.group(1) == "P":
            probable.append(m.group(2).strip())
    if not probable:
        return None
    exception = next((l.strip() for l in lines[:start] if l.startswith("Unhandled exception")), "")
    return {"exception": exception, "probable": probable}


def plugin_provider(mo2: Path, lines: list[str], module: str) -> str | None:
    """The enabled mod whose SKSE/Plugins/<module> wins in MO2's VFS (modlist.txt lists the highest priority first)."""
    for line in lines:
        if line.startswith("+") and not line.endswith("_separator"):
            hit = find_ci(mo2 / "mods" / line[1:], f"SKSE/Plugins/{module}")
            if hit is not None and hit.is_file():
                return line[1:]
    return None


def cmd_crash_triage(args):
    """Name the first non-system module on a crash log's probable call stack and the mod that provides it. Never disables."""
    mo2, rules = Path(args.mo2), load_rules(args.rules)
    log = Path(args.log)
    report().input(log)
    parsed = parse_crash_log(log.read_bytes().decode("utf-8", "replace"))
    if parsed is None:
        raise ModopsError("CRASH_LOG_UNPARSED", f"{log.name}: no CALL STACK frames to read; read the log by hand", "NEEDS_HUMAN")
    _, lines, _ = read_modlist(mo2 / "profiles" / args.profile)
    modules = list(dict.fromkeys(m for m in parsed["probable"] if not name_matches(m, SYSTEM_MODULES)))
    mapped = [{"module": m, "mod": plugin_provider(mo2, lines, m)} for m in modules]
    changed = {e["folder"].lower() for e in load_install_report(Path(args.install_report))} if args.install_report else set()
    result = {"log": log.name, "exception": parsed["exception"], "suspect": mapped[0] if mapped else None, "others": mapped[1:],
              "proposed_rule": None}
    report().add("CRASH_EXCEPTION", "info", log.name, parsed["exception"])
    if not mapped:
        report().human("SYSTEM_ONLY_STACK", f"{log.name}: every probable frame is in the game, SKSE, Windows or a driver; "
                       "no mod can be named from the stack")
    else:
        suspect = mapped[0]
        report().add("CRASH_SUSPECT", "warn", suspect["module"], f"provided by {suspect['mod'] or 'no enabled mod (a game or tool DLL?)'}")
        for other in mapped[1:]:
            report().add("CRASH_OTHER_MODULE", "info", other["module"], f"provided by {other['mod']}")
        held = keep_disabled_hit(mo2, suspect["mod"], rules) if suspect["mod"] else None
        if suspect["mod"] and (held or suspect["mod"].lower() in changed):
            rule = {"dll": suspect["module"], "reason": "crashed in runtime QA",
                    "evidence": f"crash-triage {log.name}: first probable non-system frame, mod {suspect['mod']}"}
            result["proposed_rule"] = rule
            why = "is already held by rules.keep_disabled but loaded" if held else "was changed in this update cycle"
            report().human("KEEP_DISABLED_PROPOSED", f"{suspect['mod']} {why}; review the crash and, if confirmed, add to "
                           f"rules.keep_disabled: {json.dumps(rule, ensure_ascii=False)}")
    if args.json:
        write_json(args.json, result)
    print(json.dumps(result, ensure_ascii=False, indent=1))


def ini_value(data: bytes, section: str, key: str) -> str | None:
    """The last `key` in `[section]` of an INI (names case-insensitive; a ' ;' or ' #' comment after the value is dropped)."""
    current, value = None, None
    for line in data.decode("utf-8-sig", "replace").splitlines():
        s = line.strip()
        if not s or s[0] in ";#":
            continue
        if s.startswith("[") and s.endswith("]"):
            current = s[1:-1].strip().lower()
        elif current == section.lower() and "=" in s:
            k, v = s.split("=", 1)
            if k.strip().lower() == key.lower():
                value = re.split(r"\s+[;#]", v.strip(), maxsplit=1)[0].strip()
    return value


def vfs_winner(mo2: Path, lines: list[str], rel: str) -> tuple[str, Path] | None:
    """(provider, file) that wins a Data-relative path: overwrite/, then enabled mods by priority, then the game's Data."""
    candidates = [("overwrite", mo2 / "overwrite")] + [(l[1:], mo2 / "mods" / l[1:]) for l in lines
                                                        if l.startswith("+") and not l.endswith("_separator")]
    for label, root in candidates + [("Data", Path(GAME_DATA))]:
        hit = find_ci(root, rel) if root.is_dir() else None
        if hit is not None and hit.is_file():
            return label, hit
    return None


def cmd_ini_effective(args):
    """The value the game sees for one INI key: the VFS winner of --file, overridden by the --overlay file's winner."""
    mo2 = Path(args.mo2)
    section, sep, key = args.key.partition(":")
    if not sep or not section or not key:
        raise ModopsError("BAD_KEY", f"--key is Section:Key, not {args.key!r}")
    _, lines, _ = read_modlist(mo2 / "profiles" / args.profile)
    value, source = None, None
    for rel in [args.file] + ([args.overlay] if args.overlay else []):
        win = vfs_winner(mo2, lines, safe_rel(rel))
        found = ini_value(win[1].read_bytes(), section, key) if win else None
        if found is not None:
            value, source = found, f"{win[0]}/{safe_rel(rel)}"
    if value is None:
        raise ModopsError("KEY_NOT_FOUND", f"[{section}] {key} is set in neither {args.file} nor {args.overlay or '(no overlay)'}")
    report().add("INI_EFFECTIVE", "info", args.key, f"{value} from {source}")
    print(f"[{section}] {key} = {value}  ({source})")
    if args.log:
        text = Path(args.log).read_bytes().decode("utf-8", "replace")
        m = re.search(args.log_pattern or re.escape(key) + r"\s*[=:]\s*(\S+)", text, re.M)
        seen = (m.group(1) if m.groups() else m.group(0)).strip() if m else None
        name = Path(args.log).name
        if seen is None:
            report().add("LOG_NO_MATCH", "error", name, f"no line matches {args.log_pattern!r}")
        elif seen != value:
            report().add("LOG_MISMATCH", "error", name, f"the log shows {seen}, the INI files give {value}")
        else:
            report().add("LOG_MATCH", "info", name, seen)
        print(f"log: {seen!r} -> {'match' if seen == value else 'MISMATCH'}")


def created_time(path: Path) -> float:
    st = path.stat()
    return getattr(st, "st_birthtime", st.st_ctime)  # on Windows both are the creation time


def stray_save_plan(baseline: dict, qa_saves: Path, since: float) -> tuple[list[Path], list[Path]]:
    """(files to move, files to leave) among files created in the formal save roots since `since` that the baseline does
    not list. Only a file whose name contains the stem of a save the QA run wrote into its own saves folder is moved."""
    def key(p):
        return os.path.normcase(os.path.normpath(str(p)))
    known = {key(f["path"]) for f in baseline.get("files") or [] if isinstance(f, dict) and isinstance(f.get("path"), str)}
    stems = set()
    for p in sorted(qa_saves.iterdir()) if qa_saves.is_dir() else []:
        if p.is_file() and p.suffix.lower() in (".ess", ".skse") and max(created_time(p), p.stat().st_mtime) >= since and len(p.stem) >= 6:
            stems.add(p.stem.lower())
    move, leave = [], []
    for root in baseline.get("roots") or []:
        root = Path(root)
        for p in sorted(root.rglob("*")) if root.is_dir() else []:
            if p.is_file() and created_time(p) >= since and key(p) not in known:
                (move if any(s in p.name.lower() for s in stems) else leave).append(p)
    return move, leave


def documents_dir() -> Path:
    """The user's Documents folder as Windows knows it (it may be redirected, for example to OneDrive)."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        guid = uuid.UUID("FDD39AD0-238F-46AF-ADB4-6C85480369C7")  # FOLDERID_Documents
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(ctypes.c_buffer(guid.bytes_le)), 0, None, ctypes.byref(out)) == 0:
            try:
                return Path(out.value)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(out)
    return Path.home() / "Documents"


def formal_save_roots(mo2: Path, qa_profile: str, games: Path) -> list[Path]:
    """Where formal saves live: the game's global Saves folder and MO2's managed save folders (__MO_Saves*) under the game's
    My Games folder, and the saves folder of every MO2 profile except the QA one. The global Saves folder and every
    profile's saves folder are listed even while absent, so a save written there later is still seen as new."""
    roots = [games / "Saves"]
    roots += [p for p in sorted(games.iterdir()) if p.is_dir() and p.name.lower().startswith("__mo_saves")] if games.is_dir() else []
    roots += [p / "saves" for p in sorted((mo2 / "profiles").iterdir()) if p.is_dir() and p.name != qa_profile]
    return roots


def cmd_formal_baseline(args):
    """Record every existing formal save (path, size, SHA256) as the baseline runtime QA checks before and after each launch.
    Only creates a baseline: an existing one is never replaced, because changing it needs a reviewed plan (AGENTS.md)."""
    out = Path(args.out)
    if out.exists():
        raise ModopsError("BASELINE_EXISTS", f"{out} exists; a formal-save baseline is never replaced by this command")
    qa = args.qa_profile or load_rules(args.rules)["qa_profile"]
    if not qa:
        raise ModopsError("USAGE", "formal-baseline needs the QA profile (--qa-profile or rules qa_profile) to leave it out")
    mo2 = Path(args.mo2)
    if not (mo2 / "profiles" / qa).is_dir():
        raise ModopsError("PROFILE_MISSING", f"{mo2 / 'profiles' / qa}: the QA profile does not exist in this MO2 instance")
    games = Path(args.games) if args.games else documents_dir() / "My Games" / "Skyrim Special Edition"
    roots = formal_save_roots(mo2, qa, games)
    files = []
    for root in roots:
        for p in sorted(root.rglob("*")) if root.is_dir() else []:
            if p.is_file():
                st = p.stat()
                files.append({"path": str(p), "bytes": st.st_size, "sha256": sha256_file(p).upper(),
                              "last_write_utc": datetime.datetime.fromtimestamp(st.st_mtime, datetime.UTC).isoformat()})
    data = {"scope": f"every file under the formal save roots when the baseline was made; the QA profile {qa!r} is left out",
            "created": utc_now(), "roots": [str(r) for r in roots], "count": len(files), "files": files}
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "x", encoding="utf-8", newline="\n") as f:  # "x": a baseline written meanwhile is not replaced either
        f.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    print(f"{out}: {len(files)} formal save files in {len(roots)} roots")
    report().add("FORMAL_BASELINE_CREATED", "info", str(out), f"{len(files)} files, {len(roots)} roots")


def cmd_stray_saves(args):
    """Move files a QA run's SKSE plugins wrote into the formal save roots (named after one of its saves) to evidence."""
    baseline = read_json_file(Path(args.baseline), "BASELINE_INVALID")
    if not isinstance(baseline, dict) or not isinstance(baseline.get("roots"), list):
        raise ModopsError("BASELINE_INVALID", f"{args.baseline}: needs roots and files")
    move, leave = stray_save_plan(baseline, Path(args.qa_saves), args.since)
    for p in move:
        if args.apply:
            dest = Path(args.dest) / f"{p.parent.name}-{p.name}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                raise ModopsError("STRAY_DEST_EXISTS", f"{dest} exists; nothing more was moved")
            shutil.move(str(p), str(dest))
        report().add("STRAY_SAVE_FILE_MOVED" if args.apply else "STRAY_SAVE_FILE", "info", str(p), "named after a QA save")
    for p in leave:
        report().human("FORMAL_ROOT_NEW_FILE", f"left in place (matches no QA save; the owner may be playing): {p}")
    result = {"moved": [str(p) for p in move] if args.apply else [], "would_move": [] if args.apply else [str(p) for p in move],
              "left": [str(p) for p in leave]}
    if args.json:
        write_json(args.json, result)
    print(json.dumps(result, ensure_ascii=False))


def ess_header(path: Path) -> dict:
    """The uncompressed header of a Skyrim SE save: player, level, location (raw bytes as hex: the game writes it in its
    own code page), play time (the header's 'game date' field, H.MM.SS played) and race. Malformed input fails closed."""
    data = Path(path).read_bytes()[:8192]
    if data[:13] != b"TESV_SAVEGAME":
        raise ModopsError("SAVE_INVALID", f"{path}: not a Skyrim save")
    try:
        pos = 13
        size, version, number = struct.unpack_from("<III", data, pos)
        pos += 12
        if version != 12:  # Skyrim SE / AE saves; another layout is not guessed at
            raise ModopsError("SAVE_INVALID", f"{path}: save version {version}, expected 12")

        def field():
            nonlocal pos
            n = struct.unpack_from("<H", data, pos)[0]
            if pos + 2 + n > len(data):
                raise ModopsError("SAVE_INVALID", f"{path}: header field runs past the end")
            raw = data[pos + 2:pos + 2 + n]
            pos += 2 + n
            return raw

        name = field().decode("utf-8", "replace")
        level = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        location, played, race = field(), field().decode("ascii"), field().decode("ascii")
        # sex u16, current and level-up experience f32, FILETIME, screenshot width and height u32, compression u16
        if pos + 28 != 17 + size or 17 + size > len(data):
            raise ModopsError("SAVE_INVALID", f"{path}: header fields end at {pos + 28}, the header says {17 + size}")
    except (struct.error, UnicodeDecodeError) as exc:
        raise ModopsError("SAVE_INVALID", f"{path}: malformed header ({exc})") from None
    m = re.fullmatch(r"(\d+)\.([0-5]\d)\.([0-5]\d)", played)
    if not m:
        raise ModopsError("SAVE_INVALID", f"{path}: play time {played!r} is not H.MM.SS")
    h, mi, s = map(int, m.groups())
    return {"file": Path(path).name, "version": version, "save_number": number, "name": name, "level": level,
            "location_hex": location.hex(), "played": played, "played_s": h * 3600 + mi * 60 + s, "race": race}


def launch_window(path: Path) -> tuple[dict, float, float]:
    launch = json.loads(Path(path).read_bytes().decode("utf-8-sig"))
    if not isinstance(launch, dict):
        raise ModopsError("LAUNCH_INVALID", f"{path}: not a launch result")
    try:
        start = datetime.datetime.fromisoformat(launch["started"]).timestamp()
        end = datetime.datetime.fromisoformat(launch["finished"]).timestamp()
    except (KeyError, TypeError, ValueError):
        raise ModopsError("LAUNCH_INVALID", f"{path}: needs started and finished times") from None
    return launch, start, end


def skse_save_events(text: str) -> list[tuple[str, str]]:
    """(kind, save name) in order from an skse64.log: 'save name is X' followed by SKSE message 2 (PreLoadGame) is a
    load of X, by message 4 (SaveGame) a save, by 5 a deletion. A load goes on to 'loaded' when SKSE then reads X's
    co-save ('loading co-save') and to 'post_load' at the next message 3 (PostLoadGame): the load completed."""
    events, pending = [], None
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"save name is (.+)$", line)
        if m:
            pending = m.group(1).strip()
            continue
        m = re.match(r"dispatch message \((\d+)\) to plugin listeners", line)
        if m and pending:
            kind = {"2": "load", "4": "save", "5": "delete"}.get(m.group(1))
            if kind:
                events.append((kind, pending))
            pending = None
        elif line == "loading co-save" and events and events[-1][0] == "load":
            events.append(("loaded", events[-1][1]))
        elif m and m.group(1) == "3" and events and events[-1][0] == "loaded":
            events.append(("post_load", events[-1][1]))
    return events


def launch_problems(launch: dict, path: Path) -> list[str]:
    """Why an observed launch cannot carry acceptance evidence: its verdict, exit, crash logs or formal-save checks."""
    bad = []
    verdict = path.parent / "verdict.json"
    try:
        status = json.loads(verdict.read_bytes().decode("utf-8-sig")).get("status")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError):
        status = None
    if status != "PASS":
        bad.append(f"verdict {status!r}")
    if launch.get("keep_running") or "exited_after_s" in launch or launch.get("crash_logs") or launch.get("remaining"):
        bad.append("kept running, exited on its own, crashed or left processes")
    if launch.get("game_stop") != "closed" or launch.get("game_exit_code") != 0:
        bad.append(f"game stop {launch.get('game_stop')!r} with exit code {launch.get('game_exit_code')!r}, not 'closed' with 0")
    for k in ("formal_saves_before", "formal_saves_after"):
        if not isinstance(launch.get(k), dict) or launch[k].get("pass") is not True:
            bad.append(f"{k} not PASS")
    return bad


def cmd_qa_roundtrip(args):
    """T3 save round-trip across two observed launches, both qualified (verdict PASS, no crash, formal saves intact).
    Launch A's last save is the last SaveGame in its skse64.log and its game closed cleanly (close request accepted,
    exit code 0); launch B's skse64.log shows that save as its first load, and B's first save after it has the same
    character and a play time continuing A's save within B's running time."""
    saves = Path(args.mo2) / "profiles" / args.profile / "saves"
    a, a_start, a_end = launch_window(Path(args.before))
    b, b_start, b_end = launch_window(Path(args.after))
    rep = report()
    result = {"before": str(args.before), "after": str(args.after), "a_stop": a.get("game_stop"), "a_exit_code": a.get("game_exit_code")}
    for name, launch, path in (("A", a, Path(args.before)), ("B", b, Path(args.after))):
        if launch.get("profile") != args.profile:
            rep.add("ROUNDTRIP_PROFILE", "error", str(path), f"launch {name} is not of {args.profile}")
        for why in launch_problems(launch, path):
            rep.add("ROUNDTRIP_LAUNCH_NOT_QUALIFIED", "error", str(path), f"launch {name}: {why}")
    if b_start <= a_end:
        rep.add("ROUNDTRIP_ORDER", "error", str(args.after), "launch B must start after launch A finished")
    ess = sorted(saves.glob("*.ess"), key=lambda p: p.stat().st_mtime) if saves.is_dir() else []
    between = [p for p in ess if a_end < p.stat().st_mtime < b_start]
    if between:
        rep.add("ROUNDTRIP_SAVE_BETWEEN", "error", between[-1].name, "a save was written between the launches")
    logs = {}
    for name, path in (("A", Path(args.before)), ("B", Path(args.after))):
        log = path.parent / "skse64.log"
        logs[name] = skse_save_events(log.read_bytes().decode("utf-8", "replace")) if log.is_file() else None
        if logs[name] is None:
            rep.add("ROUNDTRIP_NO_SKSE_LOG", "error", str(log), f"launch {name} has no skse64.log to show its loads and saves")
    a_saved = [n for kind, n in logs.get("A") or [] if kind == "save"]
    b_events = logs.get("B") or []
    first_save = next((i for i, (kind, _) in enumerate(b_events) if kind == "save"), None)
    before_save = b_events[:first_save] if first_save is not None else b_events
    # Exactly one load before B's first save, and it completed: PreLoadGame, the co-save read, PostLoadGame.
    kinds = [kind for kind, _ in before_save]
    b_loaded = before_save[0][1] if kinds == ["load", "loaded", "post_load"] else None
    b_first_saved = b_events[first_save][1] if first_save is not None else None
    result |= {"a_last_saved": a_saved[-1] if a_saved else None, "b_loaded": b_loaded, "b_events_before_first_save": before_save,
               "b_first_saved": b_first_saved}

    def within(name, start, end):
        p = saves / f"{name}.ess"
        return p.is_file() and start <= p.stat().st_mtime <= end

    if logs.get("A") is not None and logs.get("B") is not None:
        if not a_saved or not b_first_saved:
            rep.add("ROUNDTRIP_NO_SAVE", "error", str(saves), f"A saved {len(a_saved)} times, B's first save {b_first_saved!r}")
        elif b_loaded is None:
            # One load, then the save: a second load (or a deletion) before it breaks the chain (review 2026-09-27).
            rep.add("ROUNDTRIP_NOT_ONE_LOAD", "error", b_first_saved, f"B's events before its first save are {before_save}, not one load")
        elif b_loaded != a_saved[-1]:
            rep.add("ROUNDTRIP_OTHER_SAVE_LOADED", "error", b_loaded, f"launch B loaded {b_loaded}, not A's last save {a_saved[-1]}")
        elif not within(a_saved[-1], a_start, a_end) or not within(b_first_saved, b_start, b_end):
            rep.add("ROUNDTRIP_SAVE_OUTSIDE_LAUNCH", "error", str(saves), f"{a_saved[-1]}.ess must date from launch A and "
                    f"{b_first_saved}.ess from launch B")
        else:
            b_saved = [b_first_saved]
            last, first = ess_header(saves / f"{a_saved[-1]}.ess"), ess_header(saves / f"{b_saved[0]}.ess")
            result |= {"a_last": last, "b_first": first}
            gap = first["played_s"] - last["played_s"]
            ran = (saves / f"{b_saved[0]}.ess").stat().st_mtime - b_start
            same = all(first[k] == last[k] for k in ("name", "race")) and first["level"] >= last["level"]
            if not same or first["save_number"] <= last["save_number"]:
                rep.add("ROUNDTRIP_OTHER_CHARACTER", "error", first["file"], f"does not continue {last['file']}")
            elif not 0 <= gap <= ran:
                rep.add("ROUNDTRIP_PLAYTIME", "error", first["file"], f"play time {first['played']} does not continue "
                        f"{last['played']} within B's {ran:.0f} s before that save")
            else:
                rep.add("ROUNDTRIP_OK", "info", first["file"], f"B loaded {last['file']} and continued it: play time "
                        f"{last['played']} -> {first['played']}")
    result["status"] = rep.status
    if args.json:
        write_json(args.json, result)
    print(f"qa-roundtrip: {rep.status}")
    for f in rep.findings:
        print(f"  {f['severity']:5} {f['code']} {f['subject']}: {f['detail']}")


# ---------------------------------------------------------------- profile-sync / cleanup-mods

PROFILE_INIS = ("Skyrim.ini", "SkyrimPrefs.ini", "SkyrimCustom.ini")


def listing_hash(root: Path) -> str | None:
    """SHA256 over (relative path, size, mtime) of every file under root, or None when root does not exist."""
    if not root.is_dir():
        return None
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            st = p.stat()
            h.update(f"{p.relative_to(root).as_posix()}\0{st.st_size}\0{st.st_mtime_ns}\n".encode("utf-8"))
    return h.hexdigest()


def load_verdict(path: Path, profile: str) -> dict:
    """A modops.qa-verdict.v1 of `profile` whose status is PASS and whose list hashes equal the profile's lists now."""
    verdict = read_json_file(path, "VERDICT_INVALID")
    if not isinstance(verdict, dict) or verdict.get("schema") != "modops.qa-verdict.v1" or not isinstance(verdict.get("lists_sha256"), dict):
        raise ModopsError("VERDICT_INVALID", f"{path}: not a modops.qa-verdict.v1")
    report().input(path)
    if verdict.get("profile") != profile:
        raise ModopsError("VERDICT_OTHER_PROFILE", f"{path} judges {verdict.get('profile')!r}, not {profile!r}")
    if verdict.get("status") != "PASS":
        raise ModopsError("VERDICT_NOT_PASS", f"{path}: the QA verdict is {verdict.get('status')}; only a PASS may reach the formal profile")
    recorded = {str(k).lower(): str(v).lower() for k, v in verdict["lists_sha256"].items()}
    missing = [n for n in ("modlist.txt", "plugins.txt", "loadorder.txt") if n not in recorded]
    if missing:
        raise ModopsError("VERDICT_UNBOUND", f"{path} records no hash for {missing}; rerun qa-verdict")
    return verdict | {"lists_sha256": recorded}


def sync_plan(mo2: Path, src: str, dst: str, rules: dict, with_ini: bool) -> tuple[dict[str, bytes], list[str]]:
    """({file name in the target profile: new bytes}, file names expected to equal the source byte for byte)."""
    sdir, ddir = mo2 / "profiles" / src, mo2 / "profiles" / dst
    files = {name: (sdir / name).read_bytes() for name in PROFILE_LISTS if (sdir / name).is_file()}
    if with_ini:
        files |= {name: (sdir / name).read_bytes() for name in PROFILE_INIS if (sdir / name).is_file()}
    exact = set(files)
    text = files["modlist.txt"].decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    target = mod_states(ddir)
    for i, line in enumerate(lines):
        if line[:1] not in ("+", "-") or line.endswith("_separator"):
            continue
        name = line[1:]
        if name_matches(name, rules["formal_only"]) and lookup_ci(target, name) is not None:
            keep = target[lookup_ci(target, name)]
            if keep != (line[0] == "+"):
                lines[i] = ("+" if keep else "-") + name
                report().add("FORMAL_ONLY_KEPT", "info", name, f"keeps its {dst} state", rule="formal_only")
        if lines[i].startswith("+"):
            hit = keep_disabled_hit(mo2, name, rules)
            if hit:
                lines[i] = "-" + name
                report().add("KEEP_DISABLED", "info", name, hit["reason"], rule="keep_disabled")
    have = {l[1:].lower() for l in lines if l[:1] in ("+", "-")}
    extra = [("+" if on else "-") + m for m, on in target.items() if name_matches(m, rules["formal_only"]) and m.lower() not in have]
    if extra:  # formal-only mods QA never listed stay at the lowest priority with their own state
        lines = lines[:-1] + extra + lines[-1:] if lines and lines[-1] == "" else lines + extra
    new = nl.join(lines).encode("utf-8")
    if new != files["modlist.txt"]:
        files["modlist.txt"] = new
        exact.discard("modlist.txt")
    return files, sorted(exact)


def cmd_profile_sync(args):
    """Copy the QA profile's lists to the formal profile, bound to a QA PASS verdict on exactly those lists."""
    mo2, rules = Path(args.mo2), load_rules(args.rules)
    src, dst = args.from_profile, args.to
    if src.lower() == dst.lower():
        raise ModopsError("SAME_PROFILE", "--from and --to name the same profile")
    for name in (src, dst):
        if not (mo2 / "profiles" / name / "modlist.txt").is_file():
            raise ModopsError("PROFILE_MISSING", f"profile has no modlist.txt: {name}")
    verdict = load_verdict(Path(args.verdict), src)
    current = list_hashes(mo2 / "profiles" / src)
    if verdict["lists_sha256"] != current:
        changed = sorted(n for n in set(current) | set(verdict["lists_sha256"]) if current.get(n) != verdict["lists_sha256"].get(n))
        raise ModopsError("VERDICT_STALE", f"{src} lists changed since the QA verdict ({changed}); run QA again before syncing")
    report().add("VERDICT_BOUND", "info", src, json.dumps(current))
    folders = {d.name.lower() for d in (mo2 / "mods").iterdir() if d.is_dir()}
    missing = [m for m, on in mod_states(mo2 / "profiles" / src).items() if on and m.lower() not in folders]
    if missing:
        raise ModopsError("MOD_MISSING", f"{src} enables mods that are not in mods/: {missing}")
    files, exact = sync_plan(mo2, src, dst, rules, args.with_ini)
    ddir = mo2 / "profiles" / dst
    for name, data in files.items():
        old = (ddir / name).read_bytes() if (ddir / name).is_file() else None
        print(f"{dst}/{name}: {'unchanged' if old == data else 'new' if old is None else 'replaced'}")
    if not args.apply:
        print("dry run; pass --apply to write")
        return
    require_tools_closed()
    saves_before = listing_hash(ddir / "saves")
    snap = auto_snapshot(mo2, "profile-sync", [dst], extra=[f"profiles/{dst}/{n}" for n in PROFILE_INIS if args.with_ini and (ddir / n).is_file()],
                         created=[f"profiles/{dst}/{n}" for n in files if not (ddir / n).exists()])
    report().rollback = {"snapshot": str(snap)}

    def undo(why: str):
        try:
            for rel, data, _ in read_snapshot(snap, mo2):
                atomic_write(mo2 / rel, data)
            for rel in snapshot_manifest(snap).get("remove_on_restore", []):
                (mo2 / safe_rel(rel)).unlink(missing_ok=True)
        except (OSError, ModopsError) as exc:
            raise ModopsError("ROLLBACK_FAILED", f"profile-sync failed ({why}) and restoring {snap} failed: {exc}", "ROLLBACK_FAILED") from None

    problems = []
    try:
        for name, data in files.items():
            atomic_write(ddir / name, data)
        edit_plugins(mo2, dst, {}, rules["lod_last"])  # generated LOD plugins stay last
        exact = [n for n in exact if n not in ("plugins.txt", "loadorder.txt") or files[n] == (ddir / n).read_bytes()]
        problems += [f"{dst}/{n} differs from {src}/{n} after the copy" for n in exact if (ddir / n).read_bytes() != files[n]]
        try:
            before, after = plugin_problems(mo2, src, rules["lod_last"])[0], plugin_problems(mo2, dst, rules["lod_last"])[0]
            if len(after) > len(before):
                problems.append(f"plugins-check: {dst} has {len(after)} problems, {src} {len(before)}: "
                                f"{sorted(set(after) - set(before))[:5]}")
        except (OSError, ValueError) as exc:
            problems.append(f"plugins-check could not run: {exc}")
        if listing_hash(ddir / "saves") != saves_before:
            problems.append(f"{dst}/saves changed during the sync")
    except BaseException as exc:
        undo(f"{type(exc).__name__}: {exc}")
        raise
    if problems:
        undo("verification failed")
        for p in problems:
            report().add("SYNC_VERIFY", "error", dst, p)
        print("profile-sync: FAIL, restored:\n  " + "\n  ".join(problems))
        return
    report().add("SAVES_UNTOUCHED", "info", f"{dst}/saves", f"listing hash {saves_before}")
    report().add("PROFILE_SYNCED", "info", dst, f"{sorted(files)} from {src}; rollback: restore {snap}")
    print(f"profile-sync: PASS ({len(files)} files; rollback: restore {snap})")


def sync_passed(path: Path, install_report: Path) -> str | None:
    """None when `path` is a PASS profile-sync report that applied a sync after the install report was written,
    else the reason it is not."""
    rep = read_json_file(path, "SYNC_REPORT_INVALID")
    if not isinstance(rep, dict) or rep.get("schema") != "modops.stage-report.v1" or rep.get("stage") != "profile-sync":
        return f"{path} is not a profile-sync stage report"
    if rep.get("status") != "PASS" or not any(isinstance(f, dict) and f.get("code") == "PROFILE_SYNCED" for f in rep.get("findings") or []):
        return f"{path}: profile-sync did not PASS with --apply (status {rep.get('status')})"
    try:
        started = datetime.datetime.fromisoformat(rep.get("started") or "")
    except (TypeError, ValueError):
        return f"{path}: no readable start time"
    if started.tzinfo is None:
        return f"{path}: its start time has no UTC offset"
    written = datetime.datetime.fromtimestamp(install_report.stat().st_mtime, datetime.UTC).replace(microsecond=0)
    if started < written:
        return f"{path} started {started.isoformat()}, before the install report was written ({written.isoformat()})"
    return None


def remove_tree(path: Path):
    """rmtree that also removes read-only files (archives often extract with the read-only attribute on Windows)."""
    def retry(func, target, _exc):
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except OSError:
            pass
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=retry)
    else:
        shutil.rmtree(path, onerror=retry)


def cmd_cleanup_mods(args):
    """Delete replaced old mod folders (and verified generator rollbacks) that nothing references any more."""
    mo2, rules = Path(args.mo2), load_rules(args.rules)
    install_report = Path(args.install_report)
    entries = load_install_report(install_report)
    folders = [d.name for d in (mo2 / "mods").iterdir() if d.is_dir()]
    new = {e["folder"].lower() for e in entries}
    candidates: dict[str, str] = {}
    for e in entries:
        for old in set((e.get("replaced") or {}).values()) | {(e.get("entry") or {}).get("old") or ""}:
            m = lookup_ci(folders, old) if old else None
            if m and m.lower() not in new:
                candidates.setdefault(m, f"replaced by {e['folder']}")
    if args.include_rollbacks:
        for gen in rules["generators"].values():
            out = gen["output_mod"]
            for d in folders:
                if d.lower().startswith(out.lower() + " rollback ") and lookup_ci(folders, out):
                    candidates.setdefault(d, f"rollback of {out}")
    profiles = sorted(p.name for p in (mo2 / "profiles").iterdir() if (p / "modlist.txt").is_file())
    states = {p: mod_states(mo2 / "profiles" / p) for p in profiles}
    ini = mo2 / "ModOrganizer.ini"
    exes = Executables(ini.read_bytes()) if ini.is_file() else Executables(b"")
    used = {}
    for n in exes.fields:
        for key in ("binary", "workingDirectory"):
            loc = under_mods(mo2, exes.get(n, key)[0] or "")
            if loc:
                used.setdefault(loc[1].lower(), exes.get(n, "title")[0] or f"#{n}")
    blocked = sync_passed(Path(args.sync_report), install_report) if args.sync_report else "no --sync-report given"
    deletable = []
    for mod, why in sorted(candidates.items()):
        keep = [f"ENABLED_IN:{p}" for p in profiles if states[p].get(lookup_ci(states[p], mod) or "", False)]
        if mod.lower() in used:
            keep.append(f"EXECUTABLE:{used[mod.lower()]}")
        if name_matches(mod, rules["never_delete"]):
            keep.append("NEVER_DELETE")
        if keep:
            report().add("KEPT", "info", mod, ", ".join(keep))
            print(f"keep   {mod}: {', '.join(keep)}")
        else:
            deletable.append(mod)
            print(f"delete {mod} ({why})")
    if blocked:
        report().add("CLEANUP_BLOCKED", "warn" if not args.apply else "error", "profile-sync", blocked)
        print(f"nothing deleted: {blocked}")
        return
    if not args.apply or not deletable:
        print("dry run; pass --apply to delete" if deletable else "nothing to delete")
        return
    require_tools_closed()
    auto_snapshot(mo2, "cleanup-mods", profiles)
    freed = 0
    for mod in deletable:
        path = mo2 / "mods" / mod
        files = [p for p in path.rglob("*") if p.is_file()]
        size = sum(p.stat().st_size for p in files)
        remove_tree(path)
        if path.exists():
            report().add("DELETE_FAILED", "error", mod, "the folder is still there; close whatever holds its files")
            continue
        for profile in profiles:
            mpath, lines, nl = read_modlist(mo2 / "profiles" / profile)
            kept = [l for l in lines if not (l[:1] == "-" and l[1:].lower() == mod.lower())]
            if kept != lines:
                write_modlist(mpath, kept, nl)
        if (mo2 / "modops" / "stock" / mod).is_dir():
            remove_tree(mo2 / "modops" / "stock" / mod)
        freed += size
        report().add("DELETED", "info", mod, f"{len(files)} files, {size} bytes")
        print(f"deleted {mod}: {len(files)} files, {size} bytes")
    print(f"cleanup-mods: {freed} bytes freed")


# ---------------------------------------------------------------- update-cycle / status / next

NON_BLOCKING_STAGES = ("zhtw",)  # its human actions (untranslated strings) never hold back runtime QA
NON_BLOCKING_HUMAN = ("NEXUS_DOWNLOAD", "ARCHIVE_UNCONFIRMED")  # a missing download skips that entry; the rest still gets tested
STATUS_RANK = {"NOT_RUN": -1, "SKIPPED": 0, "PASS": 1, "NEEDS_HUMAN": 2, "DEFER": 3, "FAIL": 4, "ROLLBACK_FAILED": 5}
# reset-riverwood-noon moves the QA character to lit Riverwood at noon: a long t6 walk had ended in Embershard Mine, and
# the next session's screenshots and vision checks saw a black world (2026-09-26).
CYCLE_PILOTS = ("continue-walk-save.json", "reset-riverwood-noon.json", "t4-animation-combat.json", "t6-stability.json")
REPO_ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = str(WINDOWS_DIR / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")


def worst(*statuses) -> str:
    return max(statuses, key=lambda s: STATUS_RANK[s])


def run_command(argv: list[str], log: Path, env=None) -> int:
    """Run one stage command, appending its argv and output to the cycle log (tests replace `cycle_runner`)."""
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as fh:
        fh.write(("$ " + subprocess.list2cmdline(argv) + "\n").encode("utf-8"))
        fh.flush()
        try:
            return subprocess.run(argv, stdout=fh, stderr=subprocess.STDOUT, env=env).returncode
        except OSError as exc:
            fh.write(f"cannot start: {exc}\n".encode("utf-8"))
            return 127


cycle_runner = run_command


def hash_or_none(path) -> str | None:
    return sha256_file(Path(path)) if Path(path).is_file() else None


def git_head() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True).stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


class CycleRun:
    """One update-cycle run: the stored options, the stage entries and the runner calls."""

    def __init__(self, opts: dict, previous: dict | None):
        self.opts = opts
        self.mo2 = Path(opts["mo2"])
        self.evidence = Path(opts["evidence"])
        self.log = self.evidence / "cycle.log"
        self.env = dict(os.environ, MODOPS_MO2_ROOT=str(self.mo2))
        self.previous = {s["stage"]: s for s in (previous or {}).get("stages", []) if isinstance(s, dict)}
        self.entries: dict[str, dict] = {}
        self.install_report = self.evidence / "install-report.json"

    def entry(self, stage: str) -> dict:
        return {"stage": stage, "status": "SKIPPED", "started": utc_now(), "finished": None, "commands": [], "reports": [],
                "inputs": {}, "outputs": {}, "rollbacks": [], "human_actions": [], "problems": []}

    def problem(self, e: dict, code: str, detail: str, status: str = "FAIL"):
        e["problems"].append({"code": code, "subject": e["stage"], "detail": detail})
        e["status"] = worst(e["status"], status)

    def run(self, e: dict, argv: list[str]) -> int:
        e["commands"].append(argv)
        return cycle_runner(argv, self.log, self.env)

    def step(self, e: dict, name: str, cmd: list[str]) -> dict | None:
        """Run one modops subcommand with --report and fold its stage report into the entry."""
        rp = self.evidence / "reports" / f"{name}.json"
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.unlink(missing_ok=True)
        argv = [sys.executable, "-B", str(Path(__file__).resolve()), "--mo2", str(self.mo2)]
        argv += (["--rules", self.opts["rules"]] if self.opts.get("rules") else []) + ["--report", str(rp)] + cmd
        code = self.run(e, argv)
        try:
            rep = json.loads(rp.read_bytes().decode("utf-8")) if rp.is_file() else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            rep = None
        if not isinstance(rep, dict) or rep.get("status") not in STATUS_RANK:
            self.problem(e, "STAGE_REPORT_MISSING", f"{name} exited {code} without a readable stage report")
            return None
        e["reports"].append(str(rp))
        e["inputs"].update({k: v for k, v in (rep.get("inputs") or {}).items() if isinstance(k, str)})
        if isinstance(rep.get("rollback"), dict) and rep["rollback"].get("snapshot"):
            e["rollbacks"].append(rep["rollback"]["snapshot"])
        e["human_actions"] += [h | {"stage": e["stage"]} for h in rep.get("human_actions") or [] if isinstance(h, dict)]
        e["problems"] += [{"code": f.get("code"), "subject": f.get("subject"), "detail": str(f.get("detail"))[:300]}
                          for f in rep.get("findings") or [] if isinstance(f, dict) and f.get("severity") == "error"][:10]
        e["status"] = worst(e["status"], rep["status"])
        if EXIT_CODES.get(rep["status"], 1) != code:
            self.problem(e, "STAGE_EXIT_MISMATCH", f"{name} reported {rep['status']} but exited {code}")
        return rep

    # ---- stages

    def stage_preflight(self, e):
        e["status"] = "PASS"
        found = running_tools(tasklist_csv())
        if found:
            self.problem(e, "TOOLS_RUNNING", f"close these first: {', '.join(found)}")
        for profile in (self.opts["qa_profile"], self.opts["formal_profile"]):
            if not (self.mo2 / "profiles" / profile / "modlist.txt").is_file():
                self.problem(e, "PROFILE_MISSING", f"profile has no modlist.txt: {profile}")
        free = shutil.disk_usage(self.mo2).free if self.mo2.is_dir() else 0
        if free < self.opts["min_free_gb"] * 2**30:
            self.problem(e, "DISK_SPACE", f"{free / 2**30:.1f} GiB free on the MO2 volume; {self.opts['min_free_gb']} GiB needed")
        if self.opts["no_runtime"] or "runtime" not in self.opts["order"]:
            return
        baseline = self.opts.get("formal_baseline")
        if not baseline:
            self.problem(e, "FORMAL_BASELINE_MISSING", "pass --formal-baseline or set MODOPS_FORMAL_SAVES_BASELINE; runtime QA needs it")
            return
        lib = str(REPO_ROOT / "scripts" / "runtime" / "SkyrimQa.ps1").replace("'", "''")
        check = f". '{lib}'; if ((Test-QaFormalSaves -Baseline '{baseline.replace(chr(39), chr(39) * 2)}').Pass) {{ exit 0 }} else {{ exit 1 }}"
        if self.run(e, [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", check]) != 0:
            self.problem(e, "FORMAL_SAVES_CHANGED", "Test-QaFormalSaves did not pass before the cycle")

    def stage_snapshot(self, e):
        out = self.evidence / f"snapshot-{self.opts['run_id']}"
        e["outputs"]["snapshot"] = str(out)
        ini = ["--ini"] if (self.mo2 / "ModOrganizer.ini").is_file() else []
        self.step(e, "snapshot", ["snapshot", "--profile", self.opts["qa_profile"], self.opts["formal_profile"], *ini, "--out", str(out)])

    def snapshot(self) -> str:
        return (self.entries.get("snapshot") or {}).get("outputs", {}).get("snapshot") or ""

    def stage_install_list(self, e):
        cmd = ["install-list", self.opts["list"], "--profile", self.opts["qa_profile"], "--install-report", str(self.install_report)]
        cmd += ["--reference", self.snapshot()] if self.snapshot() else []
        cmd += ["--downloads", *self.opts["downloads"]] if self.opts.get("downloads") else []
        self.step(e, "install-list", cmd)
        e["outputs"]["install_report"] = str(self.install_report)
        if e["status"] in ("PASS", "NEEDS_HUMAN") and not self.install_report.is_file():
            self.problem(e, "INSTALL_REPORT_MISSING", f"install-list wrote no {self.install_report.name}")
        elif self.install_report.is_file():
            entries = read_json_file(self.install_report, "INSTALL_REPORT_INVALID").get("entries") or []
            e["outputs"]["installed"] = sum(1 for x in entries if isinstance(x, dict) and x.get("status") == "PASS")

    def stage_reconcile(self, e):
        self.step(e, "reconcile", ["reconcile", "--profile", self.opts["qa_profile"], "--install-report", str(self.install_report), "--apply"]
                  + (["--reference", self.snapshot()] if self.snapshot() else []))

    def stage_carry_over(self, e):
        self.step(e, "carry-over", ["carry-over", "--install-report", str(self.install_report), "--profile", self.opts["qa_profile"], "--apply"]
                  + (["--reference", self.snapshot()] if self.snapshot() else []))

    def stage_config_merge(self, e):
        self.step(e, "config-merge", ["config-merge", "--install-report", str(self.install_report), "--log",
                                      str(self.evidence / "merge-log.json"), "--apply"])

    def stage_overlay_sync(self, e):
        log = self.evidence / "overlay-log.json"
        e["outputs"]["overlay_log"] = str(log)
        self.step(e, "overlay-sync", ["overlay-sync", "--profile", self.opts["qa_profile"], "--install-report", str(self.install_report),
                                      "--log", str(log), "--apply"])

    def stage_zhtw(self, e):
        queue, done = self.evidence / "zhtw-queue.jsonl", self.evidence / "zhtw-translated.jsonl"
        log = self.evidence / "overlay-log.json"
        self.step(e, "zhtw-export", ["zhtw-queue", "export", "--profile", self.opts["qa_profile"], "--out", str(queue)]
                  + (["--from", str(log)] if log.is_file() else []))
        if e["status"] != "PASS":
            return
        rows = len([l for l in queue.read_bytes().splitlines() if l.strip()]) if queue.is_file() else 0
        if not rows:
            return
        if not (os.environ.get("MODOPS_LLM_BASE_URL") and os.environ.get("MODOPS_LLM_MODEL")):
            e["human_actions"].append({"code": "ZHTW_QUEUE_PENDING", "stage": "zhtw", "text": f"{rows} strings wait in {queue}; set "
                                       "MODOPS_LLM_BASE_URL and MODOPS_LLM_MODEL for a local translator, or translate them by hand"})
            e["status"] = worst(e["status"], "NEEDS_HUMAN")
            return
        self.step(e, "zhtw-translate", ["zhtw-translate", "--in", str(queue), "--out", str(done)])
        if e["status"] in ("PASS", "NEEDS_HUMAN") and done.is_file():
            self.step(e, "zhtw-import", ["zhtw-queue", "import", "--profile", self.opts["qa_profile"], "--in", str(done), "--apply"])

    def stage_generate(self, e, name):
        self.step(e, e["stage"], ["generate", name, "--profile", self.opts["qa_profile"], "--changed-from", str(self.install_report), "--apply"])

    def stage_runtime(self, e):
        qa = self.mo2 / "profiles" / self.opts["qa_profile"]
        e["inputs"] = {str(qa / n): sha256_file(qa / n) for n in PROFILE_LISTS if (qa / n).is_file()}
        n = 1 + sum(1 for p in self.evidence.glob("runtime-*") if p.is_dir())
        out = self.evidence / f"runtime-{n}"
        verdict = out / "verdict.json"
        e["outputs"] |= {"launch_dir": str(out), "verdict": str(verdict)}
        pilots = [str(REPO_ROOT / "scripts" / "runtime" / "scenarios" / p) if not Path(p).is_absolute() else p for p in self.opts["pilots"]]
        argv = [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                str(REPO_ROOT / "scripts" / "runtime" / "Invoke-QaLaunch.ps1"), "-ProfileName", self.opts["qa_profile"], "-OutDir", str(out),
                "-FormalSavesBaseline", self.opts.get("formal_baseline") or ""]
        argv += ["-InstallReport", str(self.install_report)] if self.install_report.is_file() else []
        argv += ["-Pilot", "|".join(pilots)] if pilots else []
        code = self.run(e, argv)
        try:
            v = json.loads(verdict.read_bytes().decode("utf-8-sig")) if verdict.is_file() else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            v = None
        if not isinstance(v, dict) or v.get("status") not in STATUS_RANK:
            self.problem(e, "VERDICT_MISSING", f"Invoke-QaLaunch exited {code} without a readable {verdict}")
            return
        e["status"] = worst(e["status"], v["status"])
        e["human_actions"] += [h | {"stage": "runtime"} for h in v.get("human_actions") or [] if isinstance(h, dict)]
        e["problems"] += [{"code": f.get("code"), "subject": f.get("subject"), "detail": str(f.get("detail"))[:300]}
                          for f in v.get("findings") or [] if isinstance(f, dict) and f.get("severity") != "info"][:10]

    def stage_profile_sync(self, e):
        runtime = self.entries.get("runtime") or {}
        rp = self.evidence / "reports" / "profile-sync.json"
        e["outputs"]["sync_report"] = str(rp)
        self.step(e, "profile-sync", ["profile-sync", "--from", self.opts["qa_profile"], "--to", self.opts["formal_profile"], "--verdict",
                                      runtime["outputs"]["verdict"], "--apply"])

    def stage_cleanup_mods(self, e):
        sync = self.entries["profile-sync"]["outputs"]["sync_report"]
        gens = any(s.startswith("generate-") and (self.entries.get(s) or {}).get("status") == "PASS" for s in self.entries)
        self.step(e, "cleanup-mods", ["cleanup-mods", "--install-report", str(self.install_report), "--sync-report", sync, "--apply"]
                  + (["--include-rollbacks"] if gens else []))

    def dispatch(self, e):
        stage = e["stage"]
        if stage.startswith("generate-"):
            return self.stage_generate(e, stage[len("generate-"):])
        return getattr(self, "stage_" + stage.replace("-", "_"))(e)

    def rollback(self, e):
        """Undo a failed stage with the snapshots its commands recorded, newest first."""
        for i, snap in enumerate(reversed(e["rollbacks"]), 1):
            undo = self.entry(e["stage"] + "-restore")
            self.step(undo, f"{e['stage']}-restore-{i}", ["restore", snap])
            e["commands"] += undo["commands"]
            if undo["status"] != "PASS":
                self.problem(e, "ROLLBACK_FAILED", f"restore {snap}: {undo['problems'][:2]}", "ROLLBACK_FAILED")
                return
            e["outputs"].setdefault("restored", []).append(snap)

    def reusable(self, stage: str) -> dict | None:
        prev = self.previous.get(stage)
        if not prev or prev.get("status") not in ("PASS", "SKIPPED") or stage == "preflight":
            return None
        if any(hash_or_none(path) != digest for path, digest in (prev.get("inputs") or {}).items()):
            return None
        return prev | {"resumed": True}


def cycle_report(run: CycleRun, overall: str) -> dict:
    stages = [run.entries.get(s) or {"stage": s, "status": "NOT_RUN"} for s in run.opts["order"]]
    return {"schema": "modops.update-cycle.v1", "run_id": run.opts["run_id"], "git_head": run.opts["git_head"], "updated": utc_now(),
            "args": run.opts, "inputs": {p: hash_or_none(p) for p in [run.opts["list"], run.opts.get("rules") or RULES_FILE] if p},
            "stages": stages, "human_actions": [h for s in stages for h in s.get("human_actions") or []], "overall": overall}


def cmd_update_cycle(args):
    """Run the update stages in rules.update_cycle order with gating, rollback on FAIL and resume."""
    rules = load_rules(args.rules)
    previous = None
    if args.resume:
        previous = read_json_file(Path(args.resume), "CYCLE_INVALID")
        if not isinstance(previous, dict) or previous.get("schema") != "modops.update-cycle.v1" or not isinstance(previous.get("args"), dict):
            raise ModopsError("CYCLE_INVALID", f"{args.resume}: not a modops.update-cycle.v1 report")
        opts = dict(previous["args"])
        opts["no_runtime"] = args.no_runtime
        if not opts.get("formal_baseline"):
            # a cycle parked for want of a baseline takes the one made since; a recorded baseline is never replaced
            opts["formal_baseline"] = args.formal_baseline or os.environ.get("MODOPS_FORMAL_SAVES_BASELINE") or ""
    else:
        # the rules file names the owner's QA and formal profiles, so a local agent does not have to
        args.qa_profile = args.qa_profile or rules["qa_profile"]
        args.formal_profile = args.formal_profile or rules["formal_profile"]
        missing = [f"--{k.replace('_', '-')}" for k in ("list", "qa_profile", "formal_profile", "evidence") if not getattr(args, k)]
        if missing:
            raise ModopsError("USAGE", f"update-cycle needs {', '.join(missing)} (or --resume cycle.json)")
        opts = {"mo2": str(Path(args.mo2)), "rules": args.rules, "list": str(Path(args.list)), "qa_profile": args.qa_profile,
                "formal_profile": args.formal_profile, "evidence": str(Path(args.evidence)), "no_runtime": args.no_runtime,
                "formal_baseline": args.formal_baseline or os.environ.get("MODOPS_FORMAL_SAVES_BASELINE") or "",
                "pilots": list(args.pilot if args.pilot is not None else CYCLE_PILOTS), "downloads": args.downloads or [],
                "min_free_gb": args.min_free_gb, "run_id": datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")}
    if not opts.get("formal_baseline") and FORMAL_BASELINE.is_file():  # the project's own baseline, so auto needs no flag
        opts["formal_baseline"] = str(FORMAL_BASELINE)
    opts["order"] = list(rules["update_cycle"])
    unknown = sorted(set(args.stages or []) - set(opts["order"]))
    if unknown:
        raise ModopsError("USAGE", f"--stages: {unknown} are not in rules.update_cycle {opts['order']}")
    opts["git_head"] = git_head()
    run = CycleRun(opts, previous)
    run.evidence.mkdir(parents=True, exist_ok=True)
    cycle_path = run.evidence / "cycle.json"
    reuse, stopped, parked = True, None, []
    for stage in opts["order"]:
        if stopped:
            continue
        if stage in RUNTIME_STAGES and opts["no_runtime"]:
            parked.append(stage)
            continue
        if args.stages and stage not in args.stages and stage != "preflight":
            if stage in run.previous:  # not selected: the earlier result stands as it is
                run.entries[stage] = run.previous[stage]
            else:
                parked.append(stage)
            continue
        need = {"profile-sync": "runtime", "cleanup-mods": "profile-sync"}.get(stage)
        prev = run.reusable(stage) if reuse else None
        if prev is not None:
            run.entries[stage] = prev
            print(f"== {stage}: {prev['status']} (unchanged, kept from the earlier run)")
            continue
        if stage != "preflight":
            reuse = False
        if need and (run.entries.get(need) or {}).get("status") != "PASS":
            parked.append(stage)
            print(f"== {stage}: not run; {need} did not PASS")
            continue
        e = run.entry(stage)
        run.entries[stage] = e
        print(f"== {stage}")
        try:
            run.dispatch(e)
        except ModopsError as exc:
            run.problem(e, exc.code, str(exc), exc.status if exc.status in STATUS_RANK else "FAIL")
        if e["status"] == "FAIL":
            run.rollback(e)
        e["finished"] = utc_now()
        status = e["status"]
        print(f"   {status}" + "".join(f"\n   {p['code']}: {p['detail']}" for p in e["problems"][:5]))
        if status in ("FAIL", "ROLLBACK_FAILED", "DEFER"):
            stopped = stage
        elif status == "NEEDS_HUMAN" and stage == "install-list" and e["outputs"].get("installed") == 0:
            stopped = stage  # nothing was installed: the later stages and a game launch would only retest the old state
        elif status == "NEEDS_HUMAN" and stage not in NON_BLOCKING_STAGES and (not e["human_actions"] or any(
                h.get("code") not in NON_BLOCKING_HUMAN for h in e["human_actions"])):  # no stated action: fail closed
            stopped = stage
        write_json(cycle_path, cycle_report(run, "RUNNING"))
    overall = worst("PASS", *[e["status"] for e in run.entries.values()])
    if not stopped and (parked or len(run.entries) < len(opts["order"])):
        overall = worst(overall, "DEFER")
    result = cycle_report(run, overall)
    write_json(cycle_path, result)
    rep = report()
    for h in result["human_actions"]:
        rep.human(h.get("code", "HUMAN"), f"{h.get('stage')}: {h.get('text')}", h.get("url"))
    if overall == "NEEDS_HUMAN" and not result["human_actions"]:  # the exit code must say so even when no stage named an action
        rep.human("CYCLE_NEEDS_HUMAN", f"{stopped or 'a stage'} needs a human but recorded no action; read its reports")
    if overall in ("FAIL", "ROLLBACK_FAILED"):
        rep.add("CYCLE_" + overall, "error", stopped or "", f"stopped at {stopped}", escalate="ROLLBACK_FAILED" if overall == "ROLLBACK_FAILED" else None)
    elif overall == "DEFER":
        rep.add("CYCLE_PARKED", "warn", stopped or ", ".join(parked), "resume with update-cycle --resume", escalate="DEFER")
    print(f"update-cycle: {overall} -> {cycle_path}")


def read_cycle(path) -> dict:
    cy = read_json_file(Path(path), "CYCLE_INVALID")
    if not isinstance(cy, dict) or cy.get("schema") != "modops.update-cycle.v1" or not isinstance(cy.get("stages"), list):
        raise ModopsError("CYCLE_INVALID", f"{path}: not a modops.update-cycle.v1 report")
    return cy


def default_downloads() -> list[str]:
    """Where install-list looks for Nexus archives unless told otherwise."""
    return [str(Path.home() / "Downloads")] + ([str(Path(DEFAULT_MO2) / "downloads")] if isinstance(DEFAULT_MO2, str) else [])


def cycle_downloads(path: Path) -> list[dict]:
    """The Nexus files a cycle waits for (its NEXUS_DOWNLOAD and ARCHIVE_UNCONFIRMED actions, each page once), with the
    archive install-list would pick up from the cycle's download folders (pick_download), if one is there already, and
    the other archives of that mod and version it would not. An action no download-list entry explains is kept and
    never counts as downloaded."""
    cycle = read_cycle(path)
    opts = cycle.get("args") if isinstance(cycle.get("args"), dict) else {}
    folders = [Path(f) for f in opts.get("downloads") or default_downloads()]
    listed = opts.get("list")
    items = validate_list(read_json_file(Path(listed), "LIST_INVALID")) if listed and Path(listed).is_file() else []
    by_url = {nexus_file_url(i["mod_id"], i.get("file_id")): i for i in items if i.get("source", "nexus") == "nexus"}
    actions = [str(h.get("url", "")) for h in cycle.get("human_actions") or []
               if isinstance(h, dict) and h.get("code") in NON_BLOCKING_HUMAN and str(h.get("url", "")).startswith("https://www.nexusmods.com/")]
    wanted = [by_url[u] for u in dict.fromkeys(actions) if u in by_url]
    files = nexus_files_of(wanted) if wanted else None
    out = {}
    for url in dict.fromkeys(actions):
        item = by_url.get(url)
        found, others = pick_download(folders, item, None if files is None else files.get(int(item["mod_id"]))) if item else (None, [])
        text = next((h.get("text") for h in cycle["human_actions"] if isinstance(h, dict) and h.get("url") == url), None)
        out[url] = {"name": item["name"] if item else str(text or url), "version": str(item["version"]) if item else None,
                    "mod_id": item["mod_id"] if item else None, "file_id": item.get("file_id") if item else None, "url": url,
                    "downloaded": found.name if found else None, "other_archives": others}
    return list(out.values())


def cmd_open_downloads(args):
    """Open the Nexus file page of every download the open cycle still waits for, so the owner only clicks each one;
    files already in the download folders are listed, not opened. Nexus serves files to accounts without Premium only
    through its website; nothing here logs in or clicks for them."""
    path = Path(args.cycle) if args.cycle else open_auto_cycle(Path(args.evidence))
    if path is None:
        print("no open auto cycle")
        return
    rows = cycle_downloads(path)
    for r in rows:
        if r["downloaded"]:
            print(f"downloaded: {r['name']} {r['version']} ({r['downloaded']})")
        elif r["other_archives"]:
            print(f"not the listed file: {', '.join(r['other_archives'])} for {r['name']} {r['version']}")
    urls = [r["url"] for r in rows if not r["downloaded"]]
    for url in urls:
        print(url)
        if not args.print_only:
            import webbrowser
            webbrowser.open(url)
            time.sleep(0.3)  # keep the tabs in list order
    if rows and not urls:
        print(f"all {len(rows)} files are downloaded; run: " + modops_cmd(args.mo2, "auto"))
        return
    print(f"{len(urls)} download pages" + ("" if args.print_only else " opened") + f"; save the files to Downloads, then run: "
          + modops_cmd(args.mo2, "auto"))


def modops_cmd(mo2, *cmd) -> str:
    # an unset MO2 root stays unset: the printed command reads the same setting when it runs
    root = [] if isinstance(mo2, MissingSetting) else ["--mo2", str(mo2)]
    return subprocess.list2cmdline(["python", "tools/modops.py", *root, *[str(c) for c in cmd]])


def cmd_next(args):
    """Print exactly one deterministic next command, or the open human actions (exit 3)."""
    if not args.cycle:
        rules = load_rules(args.rules)
        if rules["qa_profile"] and rules["formal_profile"]:
            print(modops_cmd(args.mo2, "auto"))
        else:
            print(modops_cmd(args.mo2, "auto", "--qa-profile", "<QA profile>", "--formal-profile", "<formal profile>"))
        return
    cy = read_cycle(args.cycle)
    mo2 = cy.get("args", {}).get("mo2") or args.mo2
    overall = cy.get("overall")
    # a cycle auto started is resumed by auto itself, the one command the owner and a local model need to know
    under_auto = Path(args.cycle).resolve().parent.parent == AUTO_EVIDENCE.resolve()
    resume = modops_cmd(mo2, "auto") if under_auto else modops_cmd(mo2, "update-cycle", "--resume", args.cycle)
    stages = [s for s in cy["stages"] if isinstance(s, dict)]
    if overall in ("PASS", "SKIPPED"):
        print("DONE")
        return
    if overall in ("DEFER", "RUNNING"):
        print(resume)
        return
    bad = next((s for s in stages if s.get("status") == overall), None) or {}
    if overall == "ROLLBACK_FAILED" and bad.get("rollbacks"):
        print(modops_cmd(mo2, "restore", bad["rollbacks"][-1]))
        return
    if overall == "FAIL" and bad.get("stage") == "runtime":
        logs = sorted(Path(bad.get("outputs", {}).get("launch_dir", "")).glob("crash-*.log")) if bad.get("outputs", {}).get("launch_dir") else []
        if logs:
            print(modops_cmd(mo2, "crash-triage", logs[0], "--profile", cy["args"]["qa_profile"], "--install-report",
                             Path(cy["args"]["evidence"]) / "install-report.json"))
            return
    if overall in ("FAIL", "ROLLBACK_FAILED"):
        detail = "; ".join(f"{p.get('code')}: {p.get('detail')}" for p in (bad.get("problems") or [])[:3])
        report().human("STAGE_FAILED", f"{bad.get('stage')} {overall}: {detail}. Reports: {bad.get('reports')}. Fix the cause, then run: {resume}")
    else:
        for h in cy.get("human_actions") or []:
            report().human(h.get("code", "HUMAN"), f"{h.get('stage')}: {h.get('text')}. Then run: {resume}", h.get("url"))
    if not report().human_actions:  # never exit 0 with nothing printed for an unfinished cycle
        stuck = next((s for s in stages if s.get("status") not in ("PASS", "SKIPPED")), {})
        detail = "; ".join(f"{p.get('code')}: {p.get('detail')}" for p in (stuck.get("problems") or [])[:3])
        report().human("CYCLE_" + str(overall), f"{stuck.get('stage')} is {stuck.get('status')} with no recorded human action"
                       f"{': ' + detail if detail else ''}. Reports: {stuck.get('reports')}. Then run: {resume}")
    for h in report().human_actions:
        print(f"HUMAN {h['code']}: {h['text']}" + (f" {h['url']}" if h.get("url") else ""))


def llm_state() -> str:
    base = os.environ.get("MODOPS_LLM_BASE_URL", "")
    if not base:
        return "unset"
    if base in (CLAUDE_SUBSCRIPTION, GEMINI_SUBSCRIPTION):  # checked only when zhtw-translate runs; never a request here
        return "subscription"
    try:
        with urllib.request.urlopen(base.rstrip("/") + "/models", timeout=2) as resp:
            return "ok" if resp.status == 200 else "down"
    except (OSError, ValueError):
        return "down"


# ---------------------------------------------------------------- modlist catalog and planning

RESOLUTION = re.compile(r"(?<![0-9A-Za-z])([1248])\s?K(?![A-Za-z0-9])", re.I)
TIER_RESOLUTIONS = {"ultra": ["4K", "2K", "8K", "1K"], "high": ["2K", "4K", "1K"], "medium": ["2K", "1K", "4K"], "low": ["1K", "2K", "4K"]}
GENERATED_GLOBS = ["DynDOLOD Output*", "TexGen Output*", "xLODGen*", "BodySlide Output*", "Nemesis Output*", "FNIS Output*",
                   "Synthesis Output*", "Occlusion*", "ModOps Generated Settings"]


def resolution_of(text: str) -> str | None:
    m = RESOLUTION.search(text or "")
    return f"{m.group(1)}K" if m else None


STRIP_COPY = re.compile(r"\s\(\d+\)$")  # "x (1).zip": the browser's name for a second download


def archive_upload(archive: str) -> tuple[str, int | str] | None:
    """The Nexus upload stamp in an MO2 archive name: old style 'Name-123-1-0-1700000000.7z' (epoch) or new style
    'Name 123 1.0 2026-08-31T10-00Z abc.7z' (UTC minute)."""
    stem = STRIP_COPY.sub("", Path(archive or "").stem)
    m = re.search(r"-(\d{9,10})$", stem)
    if m:
        return ("epoch", int(m.group(1)))
    m = re.search(r"\s(\d{4}-\d\d-\d\dT\d\d-\d\d)Z\b", stem)
    return ("minute", m.group(1)) if m else None


def norm_version(text: str) -> str:
    """'v1.2.0.0' and '1.2' compare equal: MO2 pads versions to four parts, authors prefix a v."""
    parts = re.sub(r"^v(?=\d)", "", (text or "").strip().lower()).split(".")
    while len(parts) > 1 and parts[-1] == "0":
        parts.pop()
    return ".".join(parts)


def match_nexus_file(files: list[dict], archive: str, version: str, folder: str = "") -> dict | None:
    """The Nexus file an installed archive came from, by the first rule that gives exactly one file: the archive name's
    upload stamp or file id; one file of the installed version; one MAIN file of it; the one file of it whose name best
    matches the mod folder's (see line_match)."""
    hit = stamp_match(files, archive)
    if hit:
        return hit
    fid = archive_fileid(archive)
    hit = next((f for f in files if fid and f["fileId"] == fid), None)
    if hit:
        return hit
    same = [f for f in files if version and norm_version(f.get("version") or "") == norm_version(version)]
    main = [f for f in same if f.get("category") == "MAIN"]
    if len(same) == 1 or len(main) == 1:
        return same[0] if len(same) == 1 else main[0]
    scored = sorted(((line_match(folder, f["name"], f.get("version") or ""), f) for f in same if f.get("category") != "REMOVED"), key=lambda x: x[0], reverse=True)
    if folder and scored and scored[0][0][0] >= 0.6 and (len(scored) == 1 or scored[1][0] < scored[0][0]):
        return scored[0][1]
    return None


def resolution_variants(files: list[dict], chosen: dict | None, resolution: str | None = None) -> dict:
    """{resolution: fileId} among the MAIN/OPTIONAL files whose names differ only by the resolution token.

    The group is the chosen file's own name shape; when the chosen file has no token (a later FIX or update file), it is
    the one group that offers the mod's installed `resolution` (taken from the mod name)."""
    groups: dict[str, dict] = {}
    for f in sorted(files, key=lambda f: f.get("date") or 0):
        res = resolution_of(f.get("name", ""))
        if res and f.get("category") in ("MAIN", "OPTIONAL"):
            groups.setdefault(RESOLUTION.sub("#K", f["name"]).lower(), {})[res] = f["fileId"]
    if chosen and resolution_of(chosen.get("name", "")):
        return groups.get(RESOLUTION.sub("#K", chosen["name"]).lower(), {})
    offering = [g for g in groups.values() if resolution and resolution in g and len(g) > 1]
    return offering[0] if len(offering) == 1 else {}


GITHUB_RELEASE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/releases/(?:tag|download)/([^/?#\s]+)")


def archive_modid_candidates(archive: str) -> list[int]:
    """Mod ids a Nexus archive name may carry, in order: 'Name-4703-3-0-1597023786.7z' (old style; the name itself may hold
    numbers, so every all-digit segment after the first is a candidate) or 'Name 117052 3.100.5 2026-07-19T15-30Z x.zip'."""
    stem = STRIP_COPY.sub("", Path(archive or "").stem)  # "x (1).zip": a second download of the same file
    m = re.fullmatch(r"(.+?)-(\d{3,10})", stem)
    if m:
        segs = [s.strip() for s in m.group(1).split("-")]
        return list(dict.fromkeys(int(s) for s in segs[1:] if s.isdigit() and int(s) > 0))
    m = re.fullmatch(r".+?\s(\d+)\s\S+\s\d{4}-\d\d-\d\dT\d\d-\d\dZ(?:\s.*)?", stem)
    return [int(m.group(1))] if m and int(m.group(1)) > 0 else []


def archive_fileid(archive: str) -> int | None:
    """Older Nexus archive names end in the file id instead of the upload time: 'Name-16185-1-2-1-157401.7z'."""
    m = re.fullmatch(r".+?-\d+(?:-[0-9A-Za-z]+)*-(\d{3,8})", STRIP_COPY.sub("", Path(archive or "").stem))
    return int(m.group(1)) if m else None


def stamp_match(files: list[dict], archive: str) -> dict | None:
    """The file whose upload time is the one in the archive name (exact second, or minute for new-style names)."""
    stamp = archive_upload(archive)
    if not stamp:
        return None
    kind, value = stamp
    for f in files:
        date = int(f.get("date") or 0)
        if (kind == "epoch" and date == value) or (kind == "minute" and date and
                                                    datetime.datetime.fromtimestamp(date, datetime.UTC).strftime("%Y-%m-%dT%H-%M") == value):
            return f
    return None


def identify_by_archive(entries: list[dict]) -> int:
    """Give local catalog entries whose archive name is a Nexus one their mod and file id, but only when the Nexus API
    shows a file of that mod uploaded at the archive name's exact time, or with the file id the name ends in. Returns how many were identified."""
    pending = {id(e): (e, archive_modid_candidates(e.get("archive", ""))) for e in entries if e["kind"] == "local"}
    pending = {k: v for k, v in pending.items() if v[1]}
    found, depth = 0, 0
    while pending:
        pairs = [(k, cands[depth]) for k, (e, cands) in pending.items() if depth < len(cands)]
        if not pairs:
            break
        for i in range(0, len(pairs), 20):
            chunk = pairs[i:i + 20]
            parts = [f"m{j}: modFiles(modId: {mid}, gameId: {NEXUS_GAME_ID}) {{ fileId name version date category }}" for j, (_, mid) in enumerate(chunk)]
            answer = nexus_query("query { " + " ".join(parts) + " }")
            for j, (k, mid) in enumerate(chunk):
                e = pending[k][0]
                files = answer.get(f"m{j}") or []
                fid = archive_fileid(e["archive"])
                hit = stamp_match(files, e["archive"]) or next((f for f in files if fid and f["fileId"] == fid), None)
                if hit:
                    e.update({"kind": "nexus", "modid": mid, "fileid": hit["fileId"], "file_name": hit["name"], "identified_by": "archive"})
                    e["version"] = e.get("version") or str(hit.get("version") or "")
                    found += 1
                    del pending[k]
            time.sleep(0.5)
        depth += 1
    return found


def set_meta_keys(mod_dir: Path, values: dict):
    """Set keys in meta.ini's [General] section, keeping every other line and the file's newline style as they are."""
    path = mod_dir / "meta.ini"
    raw = path.read_bytes() if path.is_file() else b"[General]\n"
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""  # MO2 and some tools write one; keep it
    text = raw[len(bom):].decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    if not any(l.strip().lower() == "[general]" for l in lines):
        lines = ["[General]"] + lines
    start = next(i for i, l in enumerate(lines) if l.strip().lower() == "[general]")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("[")), len(lines))
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    for key, value in values.items():
        at = next((i for i in range(start + 1, end) if lines[i].split("=", 1)[0].strip().lower() == key.lower()), None)
        if at is None:
            lines.insert(end, f"{key}={value}")
            end += 1
        else:
            lines[at] = f"{key}={value}"
    atomic_write(path, bom + nl.join(lines).encode("utf-8"))


def write_catalog_ids(mo2: Path, data: dict) -> int:
    """Record resolved Nexus ids in each mod's meta.ini where it has none, so nexus-check can follow the exact installed
    file. Only missing keys are added; the old meta.ini files are snapshotted first."""
    changes = []
    for e in data["entries"]:
        folder = mo2 / "mods" / e["name"]
        if e["kind"] != "nexus" or not e.get("fileid") or not folder.is_dir():
            continue
        meta = read_meta(folder)
        want = {}
        if not (meta.get("modid") or "0").strip("0 "):
            want.update({"modid": e["modid"], "repository": "Nexus"})
        if not (meta.get("fileid") or "").strip("0 "):
            want["fileid"] = e["fileid"]
        if want:
            changes.append((folder, want))
    if not changes:
        return 0
    require_tools_closed()
    rels = [f"mods/{folder.name}/meta.ini" for folder, _ in changes]
    auto_snapshot(mo2, "catalog-meta", [data["profile"]], extra=[r for r in rels if (mo2 / r).is_file()],
                  created=[r for r in rels if not (mo2 / r).is_file()])
    for folder, want in changes:
        set_meta_keys(folder, want)
        report().output(folder / "meta.ini")
    print(f"meta.ini: recorded Nexus ids for {len(changes)} mods")
    return len(changes)


def catalog_kind(name: str, meta: dict, rules: dict) -> str:
    gen_outputs = [g["output_mod"] for g in rules["generators"].values()]
    if name_matches(name, GENERATED_GLOBS + gen_outputs):
        return "generated"
    if name_matches(name, rules["translation_overlays"]) or (rules["translation_mod"] and name == rules["translation_mod"]):
        return "translation"
    mid = (meta.get("modid") or "").strip()
    if mid.isdigit() and int(mid) > 0:
        return "nexus"
    return "github" if GITHUB_RELEASE.match(meta.get("url") or "") else "local"


def cmd_catalog_export(args):
    """Write the profile's modlist as a reproducible catalog: priority order, kind, Nexus ids, archive, plugins."""
    mo2 = Path(args.mo2)
    rules = load_rules(args.rules)
    profile = args.profile or rules["qa_profile"]
    _, lines, _ = read_modlist(mo2 / "profiles" / profile)
    entries = []
    for priority, line in enumerate(l for l in lines if l[:1] in ("+", "-") and not l.endswith("_separator")):
        name, folder = line[1:], mo2 / "mods" / line[1:]
        meta = read_meta(folder) if folder.is_dir() else {}
        entries.append({"name": name, "enabled": line[0] == "+", "priority": priority, "kind": catalog_kind(name, meta, rules),
                        "modid": int(meta["modid"]) if (meta.get("modid") or "").strip().isdigit() else 0,
                        "version": meta.get("version", ""), "archive": PureWindowsPath(meta.get("installationfile", "")).name,
                        "fileid": int(meta["fileid"]) if (meta.get("fileid") or "").strip().isdigit() else None,
                        "resolution": resolution_of(name),
                        "plugins": sorted(f.name for f in folder.iterdir() if f.suffix.lower() in (".esp", ".esm", ".esl")) if folder.is_dir() else []})
        gh = GITHUB_RELEASE.match(meta.get("url") or "")
        if entries[-1]["kind"] == "github" and gh:
            entries[-1].update({"repo": gh.group(1), "tag": gh.group(2)})
    data = {"schema": "modops.modlist-catalog.v1", "profile": profile, "entries": entries}
    atomic_write(Path(args.out), (json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    kinds = {}
    for e in entries:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    report().add("CATALOG_WRITTEN", "info", args.out, json.dumps(kinds))
    print(f"{args.out}: {len(entries)} mods {kinds}")


def cmd_catalog_enrich(args):
    """Resolve each Nexus entry's installed fileId (upload stamp, then version) and its resolution variants."""
    path = Path(args.catalog)
    data = read_json_file(path, "CATALOG_INVALID")
    identified = identify_by_archive(data["entries"])
    if identified:
        report().add("IDENTIFIED_BY_ARCHIVE", "info", str(path), f"{identified} local mods matched to Nexus files by their archive's upload time")
    todo =[e for e in data["entries"] if e["kind"] == "nexus" and (args.all or not e.get("fileid") or "variants" not in e)]
    unresolved = 0
    for i in range(0, len(todo), 20):
        chunk = todo[i:i + 20]
        parts = [f"m{j}: modFiles(modId: {e['modid']}, gameId: {NEXUS_GAME_ID}) {{ fileId name version date category }}" for j, e in enumerate(chunk)]
        answer = nexus_query("query { " + " ".join(parts) + " }")
        for j, e in enumerate(chunk):
            files = answer.get(f"m{j}") or []
            mine = next((f for f in files if e.get("fileid") and f["fileId"] == e["fileid"]), None) or match_nexus_file(files, e["archive"], e["version"], e["name"])
            if mine:
                e["fileid"] = mine["fileId"]
                e["file_name"] = mine["name"]
                e["file_version"] = str(mine.get("version") or "")
                e["resolution"] = e.get("resolution") or resolution_of(mine["name"])
            else:
                unresolved += 1
            e["variants"] = resolution_variants(files, mine, e.get("resolution"))
        time.sleep(0.5)
    atomic_write(path, (json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    if args.write_meta:
        write_catalog_ids(Path(args.mo2), data)
    if unresolved:
        report().add("FILEID_UNRESOLVED", "warn", str(path), f"{unresolved} Nexus entries could not be matched to a file")
    print(f"{path}: {identified} local mods identified by archive; enriched {len(todo)} Nexus entries, {unresolved} unresolved, "
          f"{sum(1 for e in data['entries'] if e.get('variants'))} with resolution variants")


def plan_entries(catalog: dict, tier: str) -> tuple[list[dict], dict]:
    """(download-list v2 entries, summary) for rebuilding the catalog's enabled mods on a machine of `tier`."""
    prefs = TIER_RESOLUTIONS[tier]
    out, summary = [], {"nexus": 0, "github": 0, "variant_changes": [], "local": [], "generated": [], "translation": [], "unresolved": [],
                        "no_version": []}
    for e in sorted(catalog["entries"], key=lambda e: e["priority"]):
        if not e["enabled"]:
            continue
        if e["kind"] == "github" and e.get("repo") and e.get("archive"):
            summary["github"] += 1
            out.append({"old": e["name"], "name": e["name"], "source": "github", "repo": e["repo"], "tag": e["tag"], "asset": e["archive"],
                        "version": e["version"] or e["tag"].lstrip("v"), "note": f"planned for tier {tier}, GitHub release"})
            continue
        if e["kind"] != "nexus":
            summary.setdefault(e["kind"], []).append(e["name"])
            continue
        fileid, res = e.get("fileid"), e.get("resolution")
        variants = e.get("variants") or {}
        if variants:
            want = next((r for r in prefs if r in variants), None)
            if want and want != res:
                summary["variant_changes"].append(f"{e['name']}: {res} -> {want}")
                fileid, res = variants[want], want
        version = e["version"] or e.get("file_version") or ""
        if not fileid:
            summary["unresolved"].append(e["name"])
        if not version:  # install-list finds an archive by mod id and version; without one the entry cannot work
            summary["no_version"].append(e["name"])
            continue
        summary["nexus"] += 1
        item = {"old": e["name"], "name": e["name"] if not res or resolution_of(e["name"]) == res else RESOLUTION.sub(res, e["name"], 1),
                "source": "nexus", "mod_id": e["modid"], "version": version, "note": f"planned for tier {tier}" + (f", {res}" if res else "")}
        out.append(item | ({"file_id": fileid} if fileid else {}))
    return out, summary


def cmd_plan_modlist(args):
    """Plan a download list that rebuilds the catalog's enabled mods for the detected (or given) hardware tier."""
    catalog = read_json_file(Path(args.catalog), "CATALOG_INVALID")
    if args.hardware:
        hw = read_json_file(Path(args.hardware), "HARDWARE_INVALID")
    else:
        hw = hardware_profile(read_gpus(), read_display(), read_memory_bytes(), read_cpu(), {})
    tier = args.tier or hw["tier"]
    entries, summary = plan_entries(catalog, tier)
    atomic_write(Path(args.out), (json.dumps(entries, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    for name in summary["local"]:
        report().add("LOCAL_MOD", "warn", name, "not on Nexus: restore it from the owner's own backup")
    for name in summary["no_version"]:
        report().add("NO_VERSION", "warn", name, "neither meta.ini nor the resolved Nexus file gives a version; left out of the plan")
    if summary["unresolved"]:
        report().add("FILEID_UNRESOLVED", "warn", "plan", f"{len(summary['unresolved'])} Nexus mods have no resolved file; run catalog-enrich")
    for c in summary["variant_changes"]:
        report().add("VARIANT_CHANGE", "info", "plan", c)
    print(f"{args.out}: tier {tier}, {summary['nexus']} Nexus downloads, {summary['github']} GitHub releases, "
          f"{len(summary['variant_changes'])} resolution changes, "
          f"{len(summary['local'])} local, {len(summary['generated'])} generated (rebuilt by the generate stage), "
          f"{len(summary['translation'])} translation mods")


# ---------------------------------------------------------------- fresh modlist plan from reviewed candidates
# plan-new-modlist chooses a new modlist from a candidate catalogue, a request and a hardware description. It only plans:
# it downloads, installs and writes nothing but the plan, and a plan authorizes no download or install. Contract:
# docs/NEW-MODLIST-PLANNER.md.

NEW_PLAN_SCHEMA = "modops.new-modlist-plan.v1"
NEW_PLAN_CANDIDATES = "modops.new-modlist-candidates.v1"
NEW_PLAN_REQUEST = "modops.new-modlist-request.v1"
NEW_PLAN_HARDWARE = "modops.new-modlist-hardware.v1"
NEW_PLAN_INPUT_LIMIT = 16 << 20
# docs/development/adaptive-best-available-policy.md order; every score is 0-100, higher is better (patch_complexity:
# higher means fewer or simpler patches). Popularity, endorsements and downloads are not fields at all.
NEW_PLAN_RANK = ("quality", "stability", "compatibility", "performance", "maintenance", "patch_complexity", "zh_tw", "coherence")
NEW_PLAN_BUDGETS = ("disk_mib", "vram_mib", "ram_mib", "full_plugins", "light_plugins")
NEW_PLAN_ENGINE = {"full_plugins": 254, "light_plugins": 4096}  # the game's own plugin slots
NEW_PLAN_MIB = 1 << 24  # 16 TiB: above any real disk, VRAM or RAM figure
NEW_PLAN_ID = re.compile(r"[a-z0-9][a-z0-9._:-]{0,127}")
NEW_PLAN_VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z._+-]{0,63}")
NEW_PLAN_RUNTIME = re.compile(r"\d{1,3}(\.\d{1,5}){2,3}")
NEW_PLAN_RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]) *(\..*)?")
NEW_PLAN_QUERY_SECRET = re.compile(r"(?i)token|sig|expire|key|auth|credential|session|password")


class _PlanReject(Exception):
    pass


def plan_input(path, label: str, allow_null: bool = False, limit: int | None = None, data: bytes | None = None) -> tuple[object, dict]:
    """(data, binding) of one planner input, read once and at most NEW_PLAN_INPUT_LIMIT (16 MiB, looked up at each call;
    audit-new-trial reads install receipts up to its own `limit`, and passes the bytes it already read with its own
    bounded reader as `data`); the SHA256 binds the exact bytes parsed.
    Strict: UTF-8 without BOM, one JSON value, no duplicate key, no NaN/Infinity or number beyond a double, no null (a
    plan, read back by acquire-new-modlist, has some), no unpaired surrogate or control character in any string, at most
    32 levels deep."""
    def reject(why):
        raise ModopsError("PLAN_INPUT_INVALID", f"{label}: {why}")
    limit = NEW_PLAN_INPUT_LIMIT if limit is None else limit
    if data is not None:
        raw = data
    else:
        try:
            with open(path, "rb") as fh:
                raw = fh.read(limit + 1)
        except OSError as exc:
            reject(f"cannot read {Path(path).name}: {exc.strerror or type(exc).__name__}")
    if len(raw) > limit:
        reject(f"larger than {limit} bytes")
    binding = {"file": Path(path).name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise _PlanReject(f"duplicate key {key[:40]!r}")
            obj[key] = value
        return obj

    def number(text):
        try:
            value = float(text) if any(c in text for c in ".eE") else int(text)
            if math.isfinite(float(value)):
                return value
        except (ValueError, OverflowError):
            pass
        raise _PlanReject("number beyond a double")

    def constant(text):
        raise _PlanReject(f"{text} is not a JSON number")
    if raw.startswith(b"\xef\xbb\xbf"):
        reject("starts with a byte order mark")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_float=number, parse_int=number, parse_constant=constant)
    except _PlanReject as exc:
        reject(str(exc))
    except UnicodeDecodeError:
        reject("not UTF-8")
    except json.JSONDecodeError as exc:
        reject(f"not one JSON value ({exc.msg} at line {exc.lineno} column {exc.colno})")
    except (ValueError, RecursionError):
        reject("not one JSON value")

    def text(value, where):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            reject(f"{where}: unpaired surrogate")
        if re.search(r"[\x00-\x1f\x7f]", value):
            reject(f"{where}: control character")

    def walk(value, where, depth):
        if depth > 32:
            reject(f"{where}: nested deeper than 32 levels")
        if value is None and not allow_null:
            reject(f"{where}: null is not allowed; give the value or its explicit unknown status")
        if isinstance(value, str):
            text(value, where)
        elif isinstance(value, dict):
            for key, item in value.items():
                text(key, f"{where} key")
                walk(item, f"{where}.{key[:40]}", depth + 1)
        elif isinstance(value, list):
            for i, item in enumerate(value):
                walk(item, f"{where}[{i}]", depth + 1)
    walk(data, label, 0)
    return data, binding


def _pv_fail(where, why):
    raise ModopsError("PLAN_INPUT_INVALID", f"{where}: {why}")


def _pv_obj(value, where, required, optional=()) -> dict:
    if not isinstance(value, dict):
        _pv_fail(where, "must be an object")
    unknown = sorted(k for k in value if k not in required and k not in optional)
    if unknown:
        _pv_fail(where, "unknown field(s) " + ", ".join(repr(k[:40]) for k in unknown[:5]))
    missing = [k for k in required if k not in value]
    if missing:
        _pv_fail(where, "missing field(s) " + ", ".join(missing))
    return value


def _pv_str(value, where, pattern=None, limit=512) -> str:
    if not isinstance(value, str) or not value or len(value) > limit or value != value.strip():
        _pv_fail(where, f"must be a non-empty trimmed string of at most {limit} characters")
    if pattern is not None and not pattern.fullmatch(value):
        _pv_fail(where, f"{value[:64]!r} is not valid here")
    return value


def _pv_int(value, where, lo, hi) -> int:
    if type(value) is not int or not lo <= value <= hi:
        _pv_fail(where, f"must be an integer from {lo} to {hi}")
    return value


def _pv_enum(value, where, choices) -> str:
    if not isinstance(value, str) or value not in choices:
        _pv_fail(where, "must be one of " + ", ".join(choices))
    return value


def _pv_list(value, where, limit, item, minimum=0) -> list:
    if not isinstance(value, list) or not minimum <= len(value) <= limit:
        _pv_fail(where, f"must be a list of {minimum} to {limit} items")
    seen = set()
    for i, v in enumerate(value):
        item(v, f"{where}[{i}]")
        key = json.dumps(v, sort_keys=True)
        if key in seen:
            _pv_fail(f"{where}[{i}]", "duplicate item")
        seen.add(key)
    return value


def _pv_id(value, where) -> str:
    return _pv_str(value, where, NEW_PLAN_ID)


def _pv_date(value, where) -> str:
    try:
        datetime.date.fromisoformat(_pv_str(value, where, re.compile(r"\d{4}-\d{2}-\d{2}")))
    except ValueError:
        _pv_fail(where, "is not a calendar date")
    return value


def _pv_evidence(value, where, needed: bool) -> list:
    _pv_list(value, where, 16, lambda v, w: _pv_str(v, w))
    if needed and not value:
        _pv_fail(where, "a determination needs at least one evidence reference")
    return value


def _pv_version(value, where) -> str:
    """One exact version: no range, wildcard, space or word such as 'latest' without a digit."""
    _pv_str(value, where, NEW_PLAN_VERSION, 64)
    if not re.search(r"\d", value):
        _pv_fail(where, "an exact version needs a digit")
    return value


def _pv_file_name(value, where, archive=False) -> str:
    """A plain Windows folder or file name (install target or archive), never a path or a reserved device name."""
    _pv_str(value, where, limit=120 if not archive else 255)
    if (value.startswith(".") or value.endswith(".") or re.search(r'[<>:"/\\|?*\x00-\x1f]', value)
            or NEW_PLAN_RESERVED.fullmatch(value) or (archive and not plain_archive_name(value))):
        _pv_fail(where, f"{value[:64]!r} is not a plain {'archive' if archive else 'folder'} name")
    return value


def _pv_url(value, where) -> str:
    _pv_str(value, where)
    try:
        parts = urllib.parse.urlsplit(value)
        host = parts.hostname
        query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    except ValueError:
        _pv_fail(where, "is not a URL")
    if parts.scheme != "https" or not host or parts.username is not None or parts.password is not None or " " in value:
        _pv_fail(where, "must be an https release page without credentials")
    if any(NEW_PLAN_QUERY_SECRET.search(k) for k, _ in query):
        _pv_fail(where, "looks like a signed or personal link; give the public release page")
    return value


NEW_PLAN_HOST = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?")
NEW_PLAN_ROUTES = ("manual", "https", "github-release", "nexus")


def _pv_retrieval(value, where, src) -> dict:
    """source.retrieval: how acquire-new-modlist may fetch the archive. manual (a person downloads it; the default for any
    community), https (a reviewed public URL on a DNS host), github-release (the asset named source.file_name of one
    tag) or nexus (the exact mod and file id; source.file_id is that file id). Anything else is not a retrieval route."""
    if not isinstance(value, dict):
        _pv_fail(where, "must be an object")
    route = _pv_enum(value.get("route"), f"{where}.route", NEW_PLAN_ROUTES)
    if route == "manual":
        _pv_obj(value, where, ("route",))
    elif route == "https":
        _pv_obj(value, where, ("route", "url"))
        parts = urllib.parse.urlsplit(_pv_url(value["url"], f"{where}.url"))
        try:
            port = parts.port
        except ValueError:
            port = -1
        if port is not None or parts.fragment or not NEW_PLAN_HOST.fullmatch(parts.hostname or "") or "%" in parts.netloc:
            _pv_fail(f"{where}.url", "must name a DNS host on the default port, without a fragment")
    elif route == "github-release":
        _pv_obj(value, where, ("route", "repo", "tag"))
        repo = _pv_str(value["repo"], f"{where}.repo", re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}"), 140)
        if repo.split("/")[1] in (".", ".."):
            _pv_fail(f"{where}.repo", "is not an owner/name repository")
        if ".." in _pv_str(value["tag"], f"{where}.tag", re.compile(r"[0-9A-Za-z][0-9A-Za-z._+/-]{0,127}"), 128):
            _pv_fail(f"{where}.tag", "is not a plain release tag")
    else:
        _pv_obj(value, where, ("route", "game", "mod_id", "file_id"))
        _pv_str(value["game"], f"{where}.game", re.compile(r"[a-z0-9]{1,64}"), 64)
        _pv_int(value["mod_id"], f"{where}.mod_id", 1, 2 ** 31 - 1)
        _pv_int(value["file_id"], f"{where}.file_id", 1, 2 ** 31 - 1)
        if src["file_id"] != str(value["file_id"]):
            _pv_fail(where, "source.file_id must be the Nexus file id")
    return value


def _pv_candidate(c, where) -> dict:
    _pv_obj(c, where, ("id", "name", "version", "family", "categories", "source", "rights", "cost", "runtime", "skse", "install",
                       "resources", "ranking", "localization", "dependencies", "conflicts", "generators"))
    cid = _pv_id(c["id"], f"{where}.id")
    where = f"candidates: {cid}"
    _pv_file_name(c["name"], f"{where}.name")
    _pv_version(c["version"], f"{where}.version")
    _pv_id(c["family"], f"{where}.family")
    _pv_list(c["categories"], f"{where}.categories", 64, _pv_id, 1)
    src = _pv_obj(c["source"], f"{where}.source", ("community", "page_url", "release", "file_id", "file_name", "sha256", "hash_trust"),
                  ("retrieval",))
    _pv_id(src["community"], f"{where}.source.community")
    _pv_url(src["page_url"], f"{where}.source.page_url")
    _pv_str(src["release"], f"{where}.source.release", limit=128)
    _pv_str(src["file_id"], f"{where}.source.file_id", limit=128)
    _pv_file_name(src["file_name"], f"{where}.source.file_name", archive=True)
    _pv_str(src["sha256"], f"{where}.source.sha256", re.compile(r"[0-9a-f]{64}|unknown"))
    _pv_enum(src["hash_trust"], f"{where}.source.hash_trust", ("publisher-digest", "owner-verified", "unverified"))
    if src["sha256"] == "unknown" and src["hash_trust"] != "unverified":
        _pv_fail(f"{where}.source", "an unknown SHA256 can only be unverified")
    if "retrieval" in src:
        _pv_retrieval(src["retrieval"], f"{where}.source.retrieval", src)
    rights = _pv_obj(c["rights"], f"{where}.rights", ("acquire", "modify", "translate", "redistribute", "evidence"))
    for key in ("acquire", "modify", "translate", "redistribute"):
        _pv_enum(rights[key], f"{where}.rights.{key}", ("allowed", "restricted", "unknown"))
    _pv_evidence(rights["evidence"], f"{where}.rights.evidence",
                 any(rights[k] != "unknown" for k in ("acquire", "modify", "translate", "redistribute")))
    _pv_enum(c["cost"], f"{where}.cost", ("free", "paid", "unknown"))
    rt = _pv_obj(c["runtime"], f"{where}.runtime", ("supports", "status", "evidence"))
    _pv_list(rt["supports"], f"{where}.runtime.supports", 32, lambda v, w: _pv_str(v, w, NEW_PLAN_RUNTIME, 32))
    _pv_enum(rt["status"], f"{where}.runtime.status", ("documented", "tested", "unknown"))
    _pv_evidence(rt["evidence"], f"{where}.runtime.evidence", rt["status"] != "unknown")
    if rt["status"] != "unknown" and not rt["supports"]:
        _pv_fail(f"{where}.runtime", "a documented or tested runtime lists the runtimes it supports")
    skse = _pv_obj(c["skse"], f"{where}.skse", ("plugins", "status", "evidence"))
    if type(skse["plugins"]) is not bool:
        _pv_fail(f"{where}.skse.plugins", "must be true or false")
    _pv_enum(skse["status"], f"{where}.skse.status", ("not-applicable", "documented", "tested", "unknown"))
    if skse["plugins"] == (skse["status"] == "not-applicable"):
        _pv_fail(f"{where}.skse", "status not-applicable exactly when the candidate has no SKSE plugin")
    _pv_evidence(skse["evidence"], f"{where}.skse.evidence", skse["status"] in ("documented", "tested"))
    inst = _pv_obj(c["install"], f"{where}.install", ("fomod", "choose"))
    _pv_enum(inst["fomod"], f"{where}.install.fomod", ("none", "answers", "unknown"))
    _pv_list(inst["choose"], f"{where}.install.choose", 64, lambda v, w: _pv_str(v, w, limit=256))
    if bool(inst["choose"]) != (inst["fomod"] == "answers"):
        _pv_fail(f"{where}.install", "choose lists the FOMOD answers exactly when fomod is answers")
    if c["resources"] != "unknown":
        res = _pv_obj(c["resources"], f"{where}.resources", NEW_PLAN_BUDGETS + ("basis", "evidence"))
        for key in NEW_PLAN_BUDGETS:
            _pv_int(res[key], f"{where}.resources.{key}", 0, NEW_PLAN_ENGINE.get(key, NEW_PLAN_MIB))
        _pv_enum(res["basis"], f"{where}.resources.basis", ("declared-estimate", "measured"))
        _pv_evidence(res["evidence"], f"{where}.resources.evidence", True)
    if c["ranking"] != "unreviewed":
        rank = _pv_obj(c["ranking"], f"{where}.ranking", NEW_PLAN_RANK + ("reviewed_on", "evidence"))
        for key in NEW_PLAN_RANK:
            _pv_int(rank[key], f"{where}.ranking.{key}", 0, 100)
        _pv_date(rank["reviewed_on"], f"{where}.ranking.reviewed_on")
        _pv_evidence(rank["evidence"], f"{where}.ranking.evidence", True)
    loc = _pv_obj(c["localization"], f"{where}.localization", ("zh_tw",))
    _pv_enum(loc["zh_tw"], f"{where}.localization.zh_tw", ("complete", "partial", "none", "unknown", "not-applicable"))

    def dependency(d, w):
        _pv_obj(d, w, ("kind", "any_of", "reason"))
        _pv_enum(d["kind"], f"{w}.kind", ("required", "optional"))
        _pv_list(d["any_of"], f"{w}.any_of", 32, lambda r, rw: (_pv_obj(r, rw, ("id", "version")), _pv_id(r["id"], f"{rw}.id"),
                                                                 _pv_version(r["version"], f"{rw}.version")), 1)
        if any(r["id"] == cid for r in d["any_of"]):
            _pv_fail(w, "a candidate cannot depend on itself")
        _pv_str(d["reason"], f"{w}.reason")
    _pv_list(c["dependencies"], f"{where}.dependencies", 64, dependency)

    def conflict(d, w):
        _pv_obj(d, w, ("reason",), ("candidate", "family"))
        if ("candidate" in d) == ("family" in d):
            _pv_fail(w, "names exactly one candidate or one family")
        target = _pv_id(d.get("candidate") or d.get("family"), w)
        if target == (cid if "candidate" in d else c["family"]):
            _pv_fail(w, "a candidate cannot conflict with itself or its own family")
        _pv_str(d["reason"], f"{w}.reason")
    _pv_list(c["conflicts"], f"{where}.conflicts", 64, conflict)
    _pv_list(c["generators"], f"{where}.generators", 16, _pv_id)
    return c


def plan_candidates(data) -> tuple[dict, dict]:
    """(catalogue, {id: candidate}) of a validated modops.new-modlist-candidates.v1 file. Duplicate ids, install folder
    names, archive names or archive hashes refuse the whole file: they would make acquisition or install ambiguous."""
    _pv_obj(data, "candidates", ("schema", "catalogue", "candidates"))
    if data["schema"] != NEW_PLAN_CANDIDATES:
        _pv_fail("candidates.schema", f"must be {NEW_PLAN_CANDIDATES}")
    cat = _pv_obj(data["catalogue"], "candidates.catalogue", ("id", "qualification", "reviewed_on", "evidence"))
    _pv_id(cat["id"], "candidates.catalogue.id")
    _pv_enum(cat["qualification"], "candidates.catalogue.qualification", ("synthetic", "owner-reviewed"))
    _pv_date(cat["reviewed_on"], "candidates.catalogue.reviewed_on")
    _pv_evidence(cat["evidence"], "candidates.catalogue.evidence", cat["qualification"] == "owner-reviewed")
    if not isinstance(data["candidates"], list) or not 1 <= len(data["candidates"]) <= 5000:
        _pv_fail("candidates.candidates", "must be a list of 1 to 5000 candidates")
    by_id, seen = {}, {"name": {}, "file_name": {}, "sha256": {}, "retrieval locator": {}}
    for i, c in enumerate(data["candidates"]):
        _pv_candidate(c, f"candidates.candidates[{i}]")
        if c["id"] in by_id:
            _pv_fail(f"candidates: {c['id']}", "duplicate candidate id")
        r = c["source"].get("retrieval", {"route": "manual"})
        locator = {"https": lambda: r.get("url"), "nexus": lambda: f"{r.get('game')}:{r.get('file_id')}"}.get(r["route"], lambda: None)()
        for what, key in (("name", c["name"].casefold()), ("file_name", c["source"]["file_name"].casefold()), ("sha256", c["source"]["sha256"]),
                          ("retrieval locator", locator)):
            if (key == "unknown" and what == "sha256") or key is None:
                continue
            if key in seen[what]:
                _pv_fail(f"candidates: {c['id']}", f"{what} is also used by {seen[what][key]}")
            seen[what][key] = c["id"]
        by_id[c["id"]] = c
    return cat, by_id


def plan_request(data) -> dict:
    _pv_obj(data, "request", ("schema", "game_runtime", "target_resolution", "required_categories", "optional_categories",
                              "optional_dependencies", "pins", "exclude", "budgets", "search_limit"))
    if data["schema"] != NEW_PLAN_REQUEST:
        _pv_fail("request.schema", f"must be {NEW_PLAN_REQUEST}")
    _pv_str(data["game_runtime"], "request.game_runtime", NEW_PLAN_RUNTIME, 32)
    res = _pv_obj(data["target_resolution"], "request.target_resolution", ("width", "height"))
    for key in ("width", "height"):
        _pv_int(res[key], f"request.target_resolution.{key}", 1, 100000)
    _pv_list(data["required_categories"], "request.required_categories", 256, _pv_id, 1)
    _pv_list(data["optional_categories"], "request.optional_categories", 256, _pv_id)
    if set(data["required_categories"]) & set(data["optional_categories"]):
        _pv_fail("request", "a category is either required or optional")
    _pv_list(data["optional_dependencies"], "request.optional_dependencies", 1024, _pv_id)
    _pv_list(data["exclude"], "request.exclude", 1024, _pv_id)
    _pv_list(data["pins"], "request.pins", 256, lambda p, w: (_pv_obj(p, w, ("category", "candidate")), _pv_id(p["category"], f"{w}.category"),
                                                               _pv_id(p["candidate"], f"{w}.candidate")))
    pinned = [p["category"] for p in data["pins"]]
    if len(set(pinned)) != len(pinned):
        _pv_fail("request.pins", "one pin per category")
    for p in data["pins"]:
        if p["category"] not in data["required_categories"] + data["optional_categories"]:
            _pv_fail("request.pins", f"{p['category']} is not a requested category")
        if p["candidate"] in data["exclude"]:
            _pv_fail("request.pins", f"{p['candidate']} is both pinned and excluded")
    budgets = _pv_obj(data["budgets"], "request.budgets", NEW_PLAN_BUDGETS)
    for key in NEW_PLAN_BUDGETS:
        _pv_int(budgets[key], f"request.budgets.{key}", 0, NEW_PLAN_ENGINE.get(key, NEW_PLAN_MIB))
    _pv_int(data["search_limit"], "request.search_limit", 1, 1_000_000)
    return data


def plan_hardware(data) -> dict:
    """{origin, gpu, vram_mib, ram_mib, disk_free_mib, display} from a modops.new-modlist-hardware.v1 file or from the
    `hardware --json` output (modops.hardware.v1, whose GiB values are rounded to 0.1 and are reduced by 0.05 GiB here).
    A value detection could not read (null, an empty display) refuses the file: unknown is never zero."""
    if not isinstance(data, dict):
        _pv_fail("hardware", "must be an object")

    def display(value, where):
        d = _pv_obj(value, where, ("width", "height", "refresh_hz"))
        for key in ("width", "height", "refresh_hz"):
            _pv_int(d[key], f"{where}.{key}", 1, 100000)
        return {k: d[k] for k in ("width", "height", "refresh_hz")}
    if data.get("schema") == NEW_PLAN_HARDWARE:
        _pv_obj(data, "hardware", ("schema", "origin", "gpu", "ram_mib", "disk_free_mib", "display"))
        _pv_enum(data["origin"], "hardware.origin", ("detected", "owner-declared"))
        gpu = _pv_obj(data["gpu"], "hardware.gpu", ("name", "vram_mib"))
        return {"origin": data["origin"], "gpu": _pv_str(gpu["name"], "hardware.gpu.name", limit=256),
                "vram_mib": _pv_int(gpu["vram_mib"], "hardware.gpu.vram_mib", 0, NEW_PLAN_MIB),
                "ram_mib": _pv_int(data["ram_mib"], "hardware.ram_mib", 0, NEW_PLAN_MIB),
                "disk_free_mib": _pv_int(data["disk_free_mib"], "hardware.disk_free_mib", 0, NEW_PLAN_MIB),
                "display": display(data["display"], "hardware.display")}
    if data.get("schema") != "modops.hardware.v1":
        _pv_fail("hardware.schema", f"must be {NEW_PLAN_HARDWARE} or modops.hardware.v1")
    _pv_obj(data, "hardware", ("schema", "gpu", "other_gpus", "cpu", "ram_gib", "display", "disks_free_gib", "tier", "recommended", "notes"))
    gpu = _pv_obj(data["gpu"], "hardware.gpu", ("name", "vram_gib"))
    disks = _pv_obj(data["disks_free_gib"], "hardware.disks_free_gib", ("mo2", "game"))
    # Fields the planner does not use are still checked exactly as `hardware --json` writes them.
    if not isinstance(data["other_gpus"], list) or len(data["other_gpus"]) > 64:
        _pv_fail("hardware.other_gpus", "must be a list of at most 64 GPU names")
    for i, name in enumerate(data["other_gpus"]):  # identical GPUs repeat their name
        _pv_str(name, f"hardware.other_gpus[{i}]", limit=256)
    cpu = _pv_obj(data["cpu"], "hardware.cpu", ("name", "logical_cores"))
    if not isinstance(cpu["name"], str) or len(cpu["name"]) > 256 or cpu["name"] != cpu["name"].strip():
        _pv_fail("hardware.cpu.name", "must be a trimmed string of at most 256 characters")
    _pv_int(cpu["logical_cores"], "hardware.cpu.logical_cores", 0, 4096)
    _pv_enum(data["tier"], "hardware.tier", tuple(t for _, t in VRAM_TIERS))
    rec = _pv_obj(data["recommended"], "hardware.recommended", ("texture_resolution", "frame_cap", "max_refresh", "vsync", "borderless"))
    _pv_enum(rec["texture_resolution"], "hardware.recommended.texture_resolution", ("4K", "2K-4K", "2K", "1K-2K"))
    for key in ("frame_cap", "max_refresh"):
        _pv_int(rec[key], f"hardware.recommended.{key}", 0, 100000)
    for key in ("vsync", "borderless"):
        if type(rec[key]) is not bool:
            _pv_fail(f"hardware.recommended.{key}", "must be true or false")
    _pv_list(data["notes"], "hardware.notes", 16, lambda v, w: _pv_str(v, w))

    def gib(value, where):
        if type(value) not in (int, float) or not 0 <= value <= NEW_PLAN_MIB / 1024:
            _pv_fail(where, "must be a number of GiB")
        return max(0, math.floor((value - 0.05) * 1024))
    gib(disks["game"], "hardware.disks_free_gib.game")
    return {"origin": "detected (modops.hardware.v1, 0.1 GiB rounding, reduced by 0.05 GiB)",
            "gpu": _pv_str(gpu["name"], "hardware.gpu.name", limit=256), "vram_mib": gib(gpu["vram_gib"], "hardware.gpu.vram_gib"),
            "ram_mib": gib(data["ram_gib"], "hardware.ram_gib"), "disk_free_mib": gib(disks["mo2"], "hardware.disks_free_gib.mo2"),
            "display": display(data["display"], "hardware.display")}


def plan_target(mo2: Path) -> dict:
    """Read-only look at the MO2 instance the plan is meant for: existing mod folders (names only, nothing opened)."""
    mods = Path(mo2) / "mods"
    if not mods.is_dir():
        raise ModopsError("PLAN_TARGET_INVALID", f"{mo2} is not an MO2 instance (no mods folder)")
    return {"inspected": True, "mod_folders": sorted(p.name for p in mods.iterdir() if p.is_dir())}


def plan_static_reasons(c: dict, req: dict) -> list[str]:
    """Why a candidate can never be selected under this request, from its own data alone; empty when it can be."""
    r = []
    if c["id"] in req["exclude"]:
        r.append("EXCLUDED_BY_REQUEST")
    if c["rights"]["acquire"] != "allowed":
        r.append(f"RIGHTS_ACQUIRE_{c['rights']['acquire'].upper()}: the right to obtain the file is not established")
    if c["cost"] != "free":
        r.append(f"COST_{c['cost'].upper()}: FREE_ONLY allows only free files")
    if c["source"]["hash_trust"] == "unverified":
        r.append("HASH_UNTRUSTED: no trusted expected SHA256 for the file")
    rt = c["runtime"]
    if rt["status"] == "unknown":
        r.append("RUNTIME_UNKNOWN: game runtime support is not established")
    elif req["game_runtime"] not in rt["supports"]:
        r.append(f"RUNTIME_UNSUPPORTED: supports {', '.join(rt['supports'])}, not {req['game_runtime']}")
    if c["skse"]["status"] == "unknown":
        r.append("SKSE_UNKNOWN: its SKSE plugins are not qualified for the runtime")
    if c["install"]["fomod"] == "unknown":
        r.append("FOMOD_ANSWERS_UNKNOWN: the installer choices are not decided")
    if c["resources"] == "unknown":
        r.append("RESOURCES_UNKNOWN: disk, VRAM, RAM or plugin cost is not known")
    else:
        for key in NEW_PLAN_BUDGETS:
            if c["resources"][key] > req["budgets"][key]:
                r.append(f"OVER_BUDGET: {key} {c['resources'][key]} alone exceeds the budget {req['budgets'][key]}")
    if c["ranking"] == "unreviewed":
        r.append("RANKING_UNREVIEWED: no reviewed quality/stability/compatibility scores")
    return r


def plan_search(cands: dict, slots: list, slot_options: list, obligations: dict, budgets: dict, limit: int, eligible_alts, rank,
                wanted_optional: set, where) -> dict:
    """Depth-first search over the choice points in priority order: pending dependencies first (oldest first), then the
    requested categories in request order, each trying its options best-ranked first; at equal rank an option that is already
    selected comes first, since it installs nothing more. Every dependency obligation names one explicit witness among its
    alternatives (possibly one selected for another reason); dependency cycles and the install order follow these witness
    edges only. A complete assignment also has every requested optional dependency as the witness of an optional
    obligation. The first complete assignment is the plan (unless the tie check below finds a leaner equally ranked one), so a
    better option is only given up when no complete plan uses it, and a lower-ranked compatible option is taken instead of
    failing.

    The search then goes on over the equally ranked new options of every choice on a complete assignment's path, and over
    the equally ranked already-selected alternatives of every dependency whose witness was already selected (another witness
    edge can change which later choices fit), on the path of every complete assignment found that way too (tie check). Only
    complete assignments are compared, never partial ones. A candidate set that strictly contains another one
    found is dropped: it only adds candidates nothing needs. If exactly one candidate set remains, its first assignment is
    the plan (equivalent assignments differ only in which candidate is credited with a category or dependency); if more
    remain, the choice is AMBIGUOUS. Every attempt, the tie check included, counts against `limit`; reaching it is
    SEARCH_LIMIT even when a plan was already found."""
    selected, order, fam_of, witness = set(), [], {}, []  # witness: (owner, chosen alternative, obligation kind)
    totals = dict.fromkeys(NEW_PLAN_BUDGETS, 0)
    pending = []  # (owner, obligation index), in the order they arose
    state = {"pi": 0, "si": 0, "nodes": 0, "last_fail": "no later choice fits", "tie": None, "equivalent": 0}
    tried = collections.defaultdict(set)
    optional_missing = set()

    def fail(cid, why):
        state["last_fail"] = f"{cid}: {why}"
        if len(tried[cid]) < 8:
            tried[cid].add(why)
    conflict_ids = {cid: {d["candidate"] for d in c["conflicts"] if "candidate" in d} for cid, c in cands.items()}
    conflict_fams = {cid: {d["family"] for d in c["conflicts"] if "family" in d} for cid, c in cands.items()}

    def conflicting(a, b) -> bool:
        return (b in conflict_ids[a] or cands[b]["family"] in conflict_fams[a]
                or a in conflict_ids[b] or cands[a]["family"] in conflict_fams[b])

    def blocked_by(cid):
        fam = cands[cid]["family"]
        if fam in fam_of:
            return f"FAMILY_TAKEN: family {fam} is already provided by {fam_of[fam]}"
        for other in order:
            if conflicting(cid, other):
                return f"CONFLICT: declared conflict with {other}"
        for key in NEW_PLAN_BUDGETS:
            if totals[key] + cands[cid]["resources"][key] > budgets[key]:
                return f"BUDGET_{key.upper()}: {totals[key]} + {cands[cid]['resources'][key]} > {budgets[key]}"
        return None

    def loop_through(start, goal):
        """The candidates on a witness path from start to goal, or None: a witness edge goal -> start would close it."""
        out = collections.defaultdict(list)
        for owner, alt, _ in witness:
            out[owner].append(alt)
        todo, seen = [(start, [start])], {start}
        while todo:
            node, path = todo.pop()
            if node == goal:
                return path
            for nxt in out[node]:
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append((nxt, path + [nxt]))
        return None

    def point():
        if state["pi"] < len(pending):
            owner, j = pending[state["pi"]]
            return ("dep", state["pi"]), eligible_alts(obligations[owner][j]["alts"])
        if state["si"] < len(slots):
            return ("slot", state["si"]), slot_options[state["si"]]
        return None, None

    def arrange(options):
        return sorted(options, key=lambda o: (o is None, rank(o) if o is not None else (), o not in selected, o or ""))

    def apply(frame, opt) -> bool:
        kind, idx = frame["point"]
        new = opt is not None and opt not in selected
        if new:
            why = blocked_by(opt)
            if why:
                fail(opt, why)
                return False
        if kind == "dep":
            owner, j = pending[idx]
            loop = loop_through(opt, owner)
            if loop:
                text = "DEPENDENCY_CYCLE: this combination of dependency choices loops through " + ", ".join(sorted(loop))
                for n in sorted(loop):
                    fail(n, text)
                return False
        frame["undo"] = (state["pi"], state["si"], len(pending), len(witness), opt if new else None)
        frame["chosen"], frame["new"] = opt, new
        if kind == "dep":
            witness.append((owner, opt, obligations[owner][j]["kind"]))
        if new:
            selected.add(opt)
            order.append(opt)
            fam_of[cands[opt]["family"]] = opt
            for key in NEW_PLAN_BUDGETS:
                totals[key] += cands[opt]["resources"][key]
            pending.extend((opt, j) for j in range(len(obligations[opt])))
        state["pi" if kind == "dep" else "si"] = idx + 1
        return True

    def revert(frame):
        pi, si, plen, wlen, added = frame.pop("undo")
        del pending[plen:]
        del witness[wlen:]
        if added:
            selected.discard(added)
            order.pop()
            del fam_of[cands[added]["family"]]
            for key in NEW_PLAN_BUDGETS:
                totals[key] -= cands[added]["resources"][key]
        state["pi"], state["si"] = pi, si

    def advance(frame) -> bool:
        while frame["i"] < len(frame["options"]):
            opt = frame["options"][frame["i"]]
            if frame["tie"] is not None and (opt is None or rank(opt) != frame["tie"] or (opt in selected) == frame["new"]):
                break  # a frame on a complete plan's path only tries the equally ranked options left of the same kind
            frame["i"] += 1
            state["nodes"] += 1
            if state["nodes"] > limit:
                raise _PlanReject("SEARCH_LIMIT")
            if apply(frame, opt):
                if frame["tie"] is not None:
                    kind, idx = frame["point"]
                    state["tie"] = (where(kind, idx, pending), frame["ref"], opt)
                return True
        return False

    def on_path():  # the frames of a complete assignment: from now on they only try their ties
        for f in stack:  # a new option's ties are new options; a reused dependency witness's are other reused witnesses
            if f["tie"] is None:
                ties = f["new"] or (f["point"][0] == "dep" and f["chosen"] is not None)
                f["tie"], f["ref"] = (rank(f["chosen"]) if ties else ()), f["chosen"]

    stack, plans, result = [], {}, None  # plans: the first complete assignment found for each candidate set
    try:
        while True:
            pt, options = point()
            if pt is None:
                missing = sorted(wanted_optional - {alt for _, alt, kind in witness if kind == "optional"})
                if missing:
                    optional_missing.update(missing)
                    for cid in missing:
                        fail(cid, "REQUESTED_OPTIONAL_UNUSED: no selected candidate of this combination has it as the "
                                  "chosen alternative of an optional dependency it declares")
                else:
                    key = frozenset(order)
                    if key in plans:
                        state["equivalent"] += 1
                    else:
                        plans[key] = {"frames": [dict(f) for f in stack], "order": list(order), "witness": list(witness),
                                      "edges": sorted({(owner, alt) for owner, alt, _ in witness}), "totals": dict(totals),
                                      "pending": list(pending), "tie": state["tie"]}
                    on_path()
            else:
                frame = {"point": pt, "options": arrange(options), "i": 0, "tie": None}
                stack.append(frame)
                if advance(frame):
                    continue
                stack.pop()
            while stack:
                top = stack[-1]
                if top["tie"] is None and top["new"] and len(tried[top["chosen"]]) < 8:  # given up: say what failed after it
                    tried[top["chosen"]].add(f"NO_COMPLETE_PLAN_WITH_IT: after choosing it, {state['last_fail']}")
                revert(top)
                if advance(top):
                    break
                stack.pop()
            else:
                break
    except _PlanReject:
        result = {"status": "SEARCH_LIMIT"}
    # A candidate set that strictly contains another complete one only adds candidates nothing needs; of the rest, exactly
    # one set may remain, else the equally ranked choice is ambiguous.
    minimal = [k for k in plans if not any(other < k for other in plans)]
    if result is None and len(minimal) == 1:
        result = {"status": "FOUND"} | plans[minimal[0]] | {"dropped": sorted(set().union(*plans) - minimal[0])}
    elif result is None and minimal:
        result = {"status": "AMBIGUOUS", "tie": plans[minimal[1]]["tie"], "plan": sorted(minimal[0]), "other": sorted(minimal[1])}
    elif result is None:
        result = {"status": "EXHAUSTED"}
    result.update(nodes=min(state["nodes"], limit), tried={k: sorted(v) for k, v in tried.items()}, found=bool(plans),
                  optional_missing=sorted(optional_missing), tie_check={"complete_plans": len(plans) + state["equivalent"],
                                                                       "candidate_sets": len(plans)})
    return result


def plan_new_modlist(catalogue: dict, cands: dict, req: dict, hw: dict, bindings: dict, target: dict | None = None) -> dict:
    """The modops.new-modlist-plan.v1 document for validated inputs. Pure and deterministic: the same input bytes and
    planner give the same plan bytes. A plan never authorizes acquisition or install; BLOCKED plans select nothing."""
    blocked = []

    def block(code, detail):
        blocked.append({"code": code, "detail": detail})
    budgets = req["budgets"]
    for key, have in (("vram_mib", hw["vram_mib"]), ("ram_mib", hw["ram_mib"]), ("disk_mib", hw["disk_free_mib"])):
        if budgets[key] > have:
            block("BUDGET_EXCEEDS_HARDWARE", f"the {key} budget {budgets[key]} is more than the hardware's {have}")
    for p in req["pins"]:
        if p["candidate"] not in cands or p["category"] not in cands[p["candidate"]]["categories"]:
            block("PIN_INVALID", f"{p['candidate']} is not a catalogue candidate for {p['category']}")
    for key, code in (("exclude", "EXCLUDE_UNKNOWN"), ("optional_dependencies", "OPTIONAL_UNKNOWN")):
        for cid in req[key]:
            if cid not in cands:
                block(code, f"{cid} is not in the catalogue")
    wanted_optional = set(req["optional_dependencies"])

    reasons, obligations, optional_skipped = {}, {}, {}
    for cid, c in sorted(cands.items()):
        reasons[cid] = plan_static_reasons(c, req)
        obligations[cid], optional_skipped[cid] = [], []
        for j, dep in enumerate(c["dependencies"]):
            alts, bad = [], []
            for ref in dep["any_of"]:
                other = cands.get(ref["id"])
                if other is None:
                    bad.append(f"{ref['id']} is not in the catalogue")
                elif other["version"] != ref["version"]:
                    bad.append(f"{ref['id']} is version {other['version']}, not {ref['version']}")
                else:
                    alts.append(ref["id"])
            if dep["kind"] == "optional":
                if not any(a in wanted_optional for a in alts):
                    optional_skipped[cid].append({"any_of": [r["id"] for r in dep["any_of"]], "reason": "optional and not requested"
                                                  + (f"; {'; '.join(bad)}" if bad else "")})
                    continue
                alts = [a for a in alts if a in wanted_optional]
            if not alts:
                reasons[cid].append(f"DEPENDENCY_UNRESOLVED: dependency {j}: " + "; ".join(bad))
                continue
            obligations[cid].append({"index": j, "kind": dep["kind"], "alts": alts})

    def rank(cid):
        return tuple(-cands[cid]["ranking"][k] for k in NEW_PLAN_RANK)

    def ranked(ids):
        return sorted(ids, key=lambda i: (rank(i), i))

    def eligible_alts(alts):
        return ranked(a for a in alts if not reasons[a])

    changed = True
    while changed:  # an ineligible dependency or a dependency loop without alternative makes its dependents ineligible
        changed = False
        for cid in sorted(cands):
            if reasons[cid]:
                continue
            for ob in obligations[cid]:
                if not eligible_alts(ob["alts"]):
                    reasons[cid].append(f"DEPENDENCY_INELIGIBLE: every choice for dependency {ob['index']} ({', '.join(ob['alts'])}) "
                                        "is ineligible")
                    changed = True
                    break
        if changed:
            continue
        live = [cid for cid in sorted(cands) if not reasons[cid]]
        out = {cid: {e[0] for ob in obligations[cid] for e in [eligible_alts(ob["alts"])] if len(e) == 1} for cid in live}
        indeg = {cid: len(out[cid]) for cid in live}
        rev = collections.defaultdict(list)
        for cid in live:
            for dep in out[cid]:
                rev[dep].append(cid)
        ready = [cid for cid in live if not indeg[cid]]
        while ready:
            for cid in rev[ready.pop()]:
                indeg[cid] -= 1
                if not indeg[cid]:
                    ready.append(cid)
        for cid in live:
            if indeg[cid]:
                reasons[cid].append("DEPENDENCY_CYCLE: its required dependencies without an alternative form or lead into a cycle")
                changed = True

    pins = {p["category"]: p["candidate"] for p in req["pins"]}
    slots = [(cat, True) for cat in req["required_categories"]] + [(cat, False) for cat in req["optional_categories"]]
    slot_options, categories = [], []
    for cat, required in slots:
        members = sorted(cid for cid, c in cands.items() if cat in c["categories"])
        allowed = [pins[cat]] if cat in pins else members
        opts = ranked(cid for cid in allowed if cid in cands and not reasons[cid])
        if required and not members:
            block("CATEGORY_ABSENT", f"no catalogue candidate provides the required category {cat}")
        elif required and not opts:
            block("CATEGORY_NO_ELIGIBLE_CANDIDATE", f"{cat}: " + "; ".join(
                f"{m}: {reasons[m][0] if reasons[m] else 'not the pinned candidate'}" for m in members))
        slot_options.append(opts + ([] if required else [None]))
        categories.append({"category": cat, "required": required, "members": members, "pinned": pins.get(cat)})

    wanted = wanted_optional & set(cands)
    for cid in sorted(wanted):  # a requested optional dependency needs an eligible candidate that declares it
        if reasons[cid]:
            block("REQUESTED_OPTIONAL_UNUSED", f"{cid} was requested, but it can never be selected: {reasons[cid][0]}")
        elif not any(not reasons[o] and any(ob["kind"] == "optional" and cid in ob["alts"] for ob in obligations[o]) for o in cands):
            block("REQUESTED_OPTIONAL_UNUSED", f"{cid} was requested, but no eligible candidate declares it as an optional "
                  "dependency with a matching version")

    def where(kind, idx, pending):
        return f"category {slots[idx][0]}" if kind == "slot" else f"a dependency of {pending[idx][0]}"

    search = {"status": "NOT_RUN", "nodes": 0, "tried": {}, "tie_check": {"complete_plans": 0, "candidate_sets": 0}}
    if not blocked:
        search = plan_search(cands, slots, slot_options, obligations, budgets, req["search_limit"], eligible_alts, rank, wanted, where)
        if search["status"] == "SEARCH_LIMIT":
            block("SEARCH_LIMIT_REACHED", (f"a plan was found, but its equally ranked alternatives were not all checked within "
                                           if search["found"] else "no plan within ") + f"{req['search_limit']} attempts; raise "
                  "search_limit or narrow the catalogue (a partial or unchecked plan is never used)")
        elif search["status"] == "EXHAUSTED" and search["optional_missing"]:
            block("REQUESTED_OPTIONAL_UNUSED", f"{', '.join(search['optional_missing'])} was requested, but no complete selection "
                  "has a selected candidate that declares it as an optional dependency with a matching version")
        elif search["status"] == "EXHAUSTED":
            block("NO_COMPATIBLE_SELECTION", "every combination breaks a conflict, family, budget or dependency rule: " + "; ".join(
                f"{cid}: {', '.join(r)}" for cid, r in sorted(search["tried"].items())[:30]))
        elif search["status"] == "AMBIGUOUS":
            label, first, other = search["tie"]
            only_one = sorted(set(search["plan"]) - set(search["other"]))
            only_other = sorted(set(search["other"]) - set(search["plan"]))
            block("AMBIGUOUS_CHOICE", f"{label}: {first} and {other} have identical reviewed scores and both lead to a complete "
                  f"plan with different candidates (only in one: {', '.join(only_one) or 'none'}; only in the other: "
                  f"{', '.join(only_other) or 'none'}); pin or exclude one, or record a reviewed difference")

    def first_difference(win, lose):
        for key in NEW_PLAN_RANK:
            a, b = cands[win]["ranking"][key], cands[lose]["ranking"][key]
            if a != b:
                return f"{key} {a} > {b}"
        return f"identical scores; {win} was already selected"

    why = collections.defaultdict(list)
    below = collections.defaultdict(list)
    slot_pick = {}
    if not blocked:
        for f in search["frames"]:
            kind, idx = f["point"]
            chosen = f["chosen"]
            if kind == "slot":
                cat = slots[idx][0]
                slot_pick[cat] = chosen
                if chosen is not None:
                    why[chosen].append(f"fills category {cat} (option {f['options'].index(chosen) + 1} of {len([o for o in f['options'] if o])})")
                label = f"category {cat}"
            else:
                label = f"a dependency of {search['pending'][idx][0]}"
            if chosen is None:
                continue
            for o in f["options"][f["options"].index(chosen) + 1:]:
                if o and not (f["new"] and rank(o) == rank(chosen)):  # an equally ranked new option was tie-checked
                    below[o].append(f"RANKED_BELOW: {chosen} is preferred for {label} ({first_difference(chosen, o)})")
        for owner, dep, kind in search["witness"]:
            text = f"{'required' if kind == 'required' else 'requested optional'} dependency of {owner}"
            if text not in why[dep]:
                why[dep].append(text)

    status = "BLOCKED" if blocked else "SELECTED"
    chosen_ids = set() if blocked else set(search["order"])
    order = []
    edges = [] if blocked else search["edges"]
    if not blocked:
        after = collections.defaultdict(set)
        for owner, dep in edges:
            after[owner].add(dep)
        remaining = set(chosen_ids)
        while remaining:  # dependencies before dependents; among ready ones, by id
            ready = sorted(cid for cid in remaining if not (after[cid] & remaining))
            order.append(ready[0])
            remaining.discard(ready[0])

    rejected = []
    for cid in sorted(cands):
        if cid in chosen_ids:
            continue
        found = list(reasons[cid]) or [f"SEARCH_{r}" for r in search["tried"].get(cid, [])] + below.get(cid, [])
        if not found and cid in search.get("dropped", ()):
            found = ["EQUAL_RANK_NOT_NEEDED: an equally ranked complete plan with it also has every candidate of this plan"]
        rejected.append({"id": cid, "reasons": found or ["NOT_NEEDED: no requested category or selected dependency uses it"]})

    def res(cid):
        return cands[cid]["resources"]
    totals = {key: sum(res(cid)[key] for cid in order) for key in NEW_PLAN_BUDGETS}
    selected = [{"id": cid, "name": cands[cid]["name"], "version": cands[cid]["version"], "family": cands[cid]["family"],
                 "categories": cands[cid]["categories"], "why": why[cid],
                 "ranking": {k: cands[cid]["ranking"][k] for k in NEW_PLAN_RANK},
                 "runtime": cands[cid]["runtime"]["status"], "skse_plugins": cands[cid]["skse"]["plugins"],
                 "zh_tw": cands[cid]["localization"]["zh_tw"], "resources": {k: res(cid)[k] for k in NEW_PLAN_BUDGETS + ("basis",)}}
                for cid in order]
    acquisition = [{"id": cid, "status": "NOT_ACQUIRED"} | {k: cands[cid]["source"][k] for k in
                   ("community", "page_url", "release", "file_id", "file_name", "sha256", "hash_trust")}
                   | {"retrieval": cands[cid]["source"].get("retrieval", {"route": "manual"})} for cid in order]
    install_inputs = [{"id": cid, "name": cands[cid]["name"], "version": cands[cid]["version"], "archive": cands[cid]["source"]["file_name"],
                       "sha256": cands[cid]["source"]["sha256"], "fomod": cands[cid]["install"]["fomod"],
                       "choose": cands[cid]["install"]["choose"], "state": "enable",
                       "after": sorted(dep for owner, dep in edges if owner == cid)} for cid in order]
    for entry in categories:
        entry["selected"] = slot_pick.get(entry["category"]) if not blocked else None
        if not blocked and entry["selected"] is None:
            entry["unfilled"] = ("no catalogue candidate provides it" if not entry["members"] else
                                 "optional; no eligible candidate fits the rest of the plan")
        del entry["members"]
    optional_not_included = [{"of": cid} | item for cid in order for item in optional_skipped[cid]]

    plugins = [cid for cid in order if cands[cid]["skse"]["plugins"]]
    generators = sorted({g for cid in order for g in cands[cid]["generators"]})
    zh = [{"id": cid, "zh_tw": cands[cid]["localization"]["zh_tw"], "translate_rights": cands[cid]["rights"]["translate"]}
          for cid in order if cands[cid]["localization"]["zh_tw"] not in ("complete", "not-applicable")]
    stages = [
        {"stage": "acquire", "status": "NOT_AUTHORIZED", "detail": "this plan authorizes no download; acquire-new-modlist "
         "--execute re-verifies it against its inputs before fetching, and login, CAPTCHA, payment, a missing Nexus Premium "
         "entitlement or unclear rights stop for the owner"},
        {"stage": "verify-archives", "status": "PENDING", "detail": "hash every archive against its expected SHA256 before install"},
        {"stage": "install", "status": "PENDING", "detail": "install_inputs in install_order with the listed FOMOD answers; "
         "a plan does not install"},
        {"stage": "skse-scan", "status": "PENDING" if plugins else "NOT_NEEDED", "items": plugins},
        {"stage": "plugins-check", "status": "PENDING", "detail": "masters, order and plugin counts of the installed profile"},
        {"stage": "conflict-review", "status": "NOT_IMPLEMENTED", "detail": "only declared conflicts, families and "
         "dependencies were applied; record, asset and script conflicts and patches are not analysed"},
        {"stage": "generators", "status": "PENDING" if generators else "NOT_NEEDED", "items": generators,
         "detail": "declared by the candidates; only rules.generators entries have a generate stage today"},
        {"stage": "localization", "status": "PENDING", "items": zh, "detail": "zh-TW strings, fonts, UI and MCM are verified "
         "on the installed files; catalogue statuses are claims"},
        {"stage": "runtime-qa", "status": "PENDING", "detail": "resource totals are declared estimates; frame time, VRAM use, "
         "stability and visual quality are unmeasured until runtime QA on these exact files"}]
    gaps = ["ACQUISITION_NOT_AUTHORIZED: a plan authorizes no download or install",
            "ARTIFACTS_NOT_VERIFIED: the planner fetched and hashed no archive; availability is unknown",
            "CONFLICTS_NOT_ANALYSED: record, asset and script conflicts are outside this planner",
            "RUNTIME_NOT_QUALIFIED: no frame time, stability or runtime PASS follows from a plan"]
    if catalogue["qualification"] == "synthetic":
        gaps.append("CATALOGUE_SYNTHETIC: example data; never acquire or install from this plan")
    else:
        gaps.append("CATALOGUE_REVIEW_DECLARED: the owner review is stated by the catalogue, not verified by the planner")
    documented = [cid for cid in order if cands[cid]["runtime"]["status"] == "documented"]
    if documented:
        gaps.append("RUNTIME_DOCUMENTED_ONLY: " + ", ".join(documented))
    estimates = [cid for cid in order if res(cid)["basis"] == "declared-estimate"]
    if estimates:
        gaps.append("RESOURCES_ESTIMATED: " + ", ".join(estimates))
    if zh:
        gaps.append("ZH_TW_INCOMPLETE: " + ", ".join(z["id"] for z in zh))
    target_out = {"inspected": False}
    if target is None:
        gaps.append("TARGET_NOT_INSPECTED: no --target-mo2 was given")
    else:
        names = {n.casefold() for n in target["mod_folders"]}
        collisions = [cands[cid]["name"] for cid in order if cands[cid]["name"].casefold() in names]
        target_out = {"inspected": True, "existing_mod_folders": len(target["mod_folders"]), "collisions": collisions}
        if target["mod_folders"]:
            gaps.append(f"TARGET_NOT_EMPTY: {len(target['mod_folders'])} mod folders already exist")
        if collisions:
            gaps.append("TARGET_NAME_COLLISION: " + ", ".join(collisions))
    if blocked:
        gaps.insert(0, "PLAN_BLOCKED: nothing was selected; see blocked")

    planner_sha = sha256_file(Path(__file__))
    identity = json.dumps([NEW_PLAN_SCHEMA, planner_sha, bindings, target_out], sort_keys=True).encode("utf-8")
    return {"schema": NEW_PLAN_SCHEMA, "plan_id": hashlib.sha256(identity).hexdigest(), "status": status,
            "authorizes_download_or_install": False, "planner": {"command": "plan-new-modlist", "sha256": planner_sha},
            "inputs": bindings, "catalogue": {k: catalogue[k] for k in ("id", "qualification", "reviewed_on")},
            "assumptions": {"game_runtime": req["game_runtime"], "target_resolution": req["target_resolution"], "hardware": hw,
                            "display_matches_target": (hw["display"]["width"], hw["display"]["height"]) ==
                            (req["target_resolution"]["width"], req["target_resolution"]["height"]),
                            "budgets": budgets, "category_priority": [c for c, _ in slots],
                            "ranking_order": list(NEW_PLAN_RANK)},
            "search": {"status": search["status"], "attempts": search["nodes"], "limit": req["search_limit"],
                       "tie_check": search["tie_check"]},
            "blocked": blocked, "target": target_out, "categories": categories, "install_order": order, "selected": selected,
            "dependencies": [{"from": a, "to": b} for a, b in edges], "optional_dependencies_not_included": optional_not_included,
            "resource_totals": totals | {"basis": "sum of declared per-candidate figures; not a measurement"},
            "acquisition": acquisition, "install_inputs": install_inputs, "stages": stages, "gaps": gaps, "rejected": rejected}


def _plan_path_key(path) -> str:
    return os.path.normcase(str(Path(path).resolve()))


def _plan_path_spelling(text: str) -> str | None:
    """Why a Windows path spelling is refused, or None. resolve() keeps a namespace prefix, and Win32 drops a trailing dot or
    space and reads a later colon as a stream, so such a spelling could name the target, an input or the other destination
    while comparing as a different path. Ordinary drive, relative and UNC paths pass."""
    if os.name != "nt":
        return None
    if re.match(r"[\\/][\\/?][?.](?:[\\/]|$)", text):
        return r"uses a Windows device or extended-length namespace prefix (two slashes of either kind, then ? or . and a slash; or \??\)"
    if ":" in re.sub(r"^[A-Za-z]:", "", text):
        return "has a colon after the drive (an alternate data stream or device name)"
    if any(part not in ("", ".", "..") and part[-1] in ". " for part in re.split(r"[\\/]", text)):
        return "has a name ending in a dot or space, which Windows drops"
    return None


def _plan_namespace_root(path) -> tuple[str, str]:
    """Compare resolved Windows namespaces, not share aliases. A mapped path resolved to UNC belongs to that share;
    distinct shares (or a share and a local drive) cannot safely be compared lexically, even for absent output files."""
    resolved = Path(path).resolve()
    if resolved.drive.startswith("\\\\"):
        return "unc", os.path.normcase(resolved.drive)
    if os.name == "nt":
        import ctypes
        kind = ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(resolved.anchor))
        if kind not in (2, 3, 5, 6):  # removable, fixed, CD-ROM, RAM disk; not an unresolved network drive or unknown root
            raise ModopsError("PLAN_PATH_UNSUPPORTED", "a mapped or unknown drive did not resolve to a verified namespace; "
                              "neither output is written")
    return "local", ""


def _plan_file_id(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_dev, st.st_ino


def _plan_dest_problem(path: Path, input_ids: set) -> str | None:
    """Why the planner must not replace path, or None. An absent path is fine; an existing one must be a plain regular
    file with a single name that is none of the inputs: a link, reparse point or extra hard link could alias another file."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError as exc:
        return f"cannot be inspected ({exc.strerror or type(exc).__name__})"
    if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return "is a symbolic link or reparse point"
    if not stat.S_ISREG(st.st_mode):
        return "exists and is not a regular file"
    if st.st_nlink != 1:
        return f"has {st.st_nlink} hard links, so it may be another name of an input or of a file kept elsewhere"
    if (st.st_dev, st.st_ino) in input_ids:
        return "is one of the inputs"
    return None


def plan_json_bytes(data) -> bytes:
    """The exact bytes plan-new-modlist writes for a document; acquire-new-modlist compares a supplied plan with these."""
    return (json.dumps(data, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def plan_write(path: Path, data: bytes, input_ids: set):
    """Write path through a new, uniquely named temporary file in its folder (created exclusively, so no existing file is
    opened or clobbered and only that file is removed on failure), then replace path after checking it once more."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".modops-tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        problem = _plan_dest_problem(path, input_ids)
        if problem:
            raise ModopsError("PLAN_OUTPUT_UNSAFE", f"{path.name} {problem}; nothing was written there")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    report().output(path)


def plan_destinations(args):
    """Check the --out and --report destinations of plan-new-modlist before any input is read: never inside --target-mo2,
    never an input, never each other, never a link or a hard-linked file. main() gets the report writer only once the report
    destination has passed, so a refused report is never written, not even by the final report. Every path is first checked
    for a refused Windows spelling, before either writer exists."""
    for label in ("report", "out", "target_mo2", "candidates", "request", "hardware"):
        text = getattr(args, label, None)
        problem = _plan_path_spelling(str(text)) if text else None
        if problem:
            raise ModopsError("PLAN_PATH_UNSUPPORTED", f"--{label.replace('_', '-')} {problem}; use an ordinary path")
    if os.name == "nt":
        roots = {_plan_namespace_root(text) for label in ("report", "out", "target_mo2", "candidates", "request", "hardware")
                 if (text := getattr(args, label, None))}
        if len(roots) > 1:
            raise ModopsError("PLAN_PATH_UNSUPPORTED", "all paths must resolve within local-drive namespaces or within one "
                              "UNC share; cross-namespace aliases cannot be verified, so neither output is written")
    inputs = [(label, Path(getattr(args, label))) for label in ("candidates", "request", "hardware")]
    input_ids = {fid for _, p in inputs if (fid := _plan_file_id(p))}
    target = Path(args.target_mo2).resolve() if args.target_mo2 else None

    def check(path, what, others):
        if target is not None and Path(path).resolve().is_relative_to(target):
            raise ModopsError("PLAN_OUT_IN_TARGET", f"{what} must not be inside the target MO2 instance; the planner writes "
                              "nothing there")
        for other, other_path in others:
            if _plan_path_key(path) == _plan_path_key(other_path):
                raise ModopsError("PLAN_OUTPUT_UNSAFE", f"{what} is the same file as {other}")
        problem = _plan_dest_problem(Path(path), input_ids)
        if problem:
            raise ModopsError("PLAN_OUTPUT_UNSAFE", f"{what} {Path(path).name} {problem}")

    def writer(path):
        return lambda data: plan_write(Path(path), plan_json_bytes(data), input_ids)
    named = [(f"--{label}", p) for label, p in inputs]
    if args.report:
        check(args.report, "--report", named + [("--out", args.out)])
        args.write_report = writer(args.report)
    check(args.out, "--out", named)
    args.write_out = writer(args.out)


def cmd_plan_new_modlist(args):
    """Plan a new modlist from a reviewed candidate catalogue, a request and a hardware description. Writes only --out
    (and --report), to destinations plan_destinations() has checked."""
    if not hasattr(args, "write_out"):
        plan_destinations(args)
    loaded, bindings = {}, {}
    for label, path in (("candidates", args.candidates), ("request", args.request), ("hardware", args.hardware)):
        loaded[label], bindings[label] = plan_input(path, label)
        report().inputs[str(path)] = bindings[label]["sha256"]  # the bytes parsed, not a second read
    catalogue, cands = plan_candidates(loaded["candidates"])
    req = plan_request(loaded["request"])
    hw = plan_hardware(loaded["hardware"])
    target = plan_target(Path(args.target_mo2).resolve()) if args.target_mo2 else None
    plan = plan_new_modlist(catalogue, cands, req, hw, bindings, target)
    args.write_out(plan)
    if plan["status"] == "BLOCKED":
        for b in plan["blocked"]:
            report().human(b["code"], b["detail"])
        print(f"{args.out}: BLOCKED, {len(plan['blocked'])} reasons; nothing selected")
        return
    report().add("PLAN_SELECTED", "info", args.out, f"{len(plan['install_order'])} candidates for {len(plan['categories'])} categories")
    for gap in plan["gaps"]:
        report().add(gap.split(":")[0], "warn", args.out, gap)
    print(f"{args.out}: SELECTED {len(plan['install_order'])} candidates; the plan authorizes no download or install "
          f"({len(plan['gaps'])} open gaps listed in the plan)")


# ---------------------------------------------------------------- acquire-new-modlist
# Fetches the exact archives of a re-verified plan into an owned cache: docs/NEW-MODLIST-ACQUISITION.md. It installs,
# extracts and enables nothing, and it reads a target MO2 instance only to recompute the plan.

ACQ_SCHEMA = "modops.new-modlist-acquisition.v1"
ACQ_CACHE_MARKER = ".modops-acquisition-cache"
ACQ_CACHE_ID = b'{"schema": "modops.acquisition-cache.v1"}\n'
ACQ_AGENT = "skyrim-modops/1"
ACQ_JSON_LIMIT = 8 << 20
ACQ_API_DEADLINE = 120  # seconds for one API answer
ACQ_REDIRECTS = 5
ACQ_SOCKET_TIMEOUT = 60
ACQ_BLOCK = 1 << 20
ACQ_FREE_EVERY = 64 << 20
NEXUS_API_BASE = "https://api.nexusmods.com/v1"
GITHUB_API_BASE = "https://api.github.com"


class _AcqStop(Exception):
    """One archive ends in `state` with a stable code; status is FAIL, DEFER or NEEDS_HUMAN. halt stops every further request
    to the same provider in this run (rate limit, refused access), so one refusal never becomes a retry storm."""

    def __init__(self, state, code, detail, status, halt=False, url=None):
        super().__init__(detail)
        self.state, self.code, self.status, self.halt, self.url = state, code, status, halt, url


class _AcqResponse:
    """What a transport returns: status, header(name), read(n), close()."""

    def __init__(self, status, header, read, close):
        self.status, self.header, self.read, self.close = status, header, read, close


def _acq_host(url: str) -> str:
    try:
        return urllib.parse.urlsplit(url).hostname or "an address without a host"
    except ValueError:
        return "an unparseable address"


def _acq_public(text: str) -> bool:
    """True for a globally routable unicast address; loopback, private, link-local, site-local, reserved, multicast and
    unspecified addresses are not, and neither are IPv6 forms that embed a non-public IPv4 address (IPv4-mapped, 6to4,
    both Teredo addresses). Every property is tested explicitly, not through is_global alone, which accepts IPv6
    site-local fec0::/10 and reserved ranges; IPv4-compatible, IPv4-translated and NAT64 64:ff9b::/96 forms lie in the
    reserved ::/8 and are refused whole."""
    try:
        ip = ipaddress.ip_address(text.split("%")[0])
    except ValueError:
        return False
    embedded = [ip]
    if ip.version == 6:
        if ip.is_site_local:
            return False
        embedded += [e for e in (ip.ipv4_mapped, ip.sixtofour, *(ip.teredo or ())) if e]
    return all(a.is_global and not (a.is_private or a.is_reserved or a.is_loopback or a.is_link_local or a.is_multicast
                                    or a.is_unspecified) for a in embedded)


class _AcqDeadline(TimeoutError):
    """The wall-clock budget of an archive or an API answer ran out."""


class _AcqBudget:
    """One wall-clock budget, started before the first name lookup. Every blocking step (lookup, connect, TLS handshake,
    send, each receive of status line, headers, chunk framing, trailers and body, every redirect) gets at most the time
    left, capped at ACQ_SOCKET_TIMEOUT, so no step can outlast the deadline and nothing needs a watchdog to cancel it."""

    def __init__(self, seconds, label=None, within=None):
        self.end = _acq_now() + seconds
        if within is not None:
            self.end = min(self.end, within.end)
        self.label = label or f"{seconds} s"

    def expired(self) -> bool:
        """Only names an error: a socket or TLS wait bounded by the time left can end a clock tick before the end."""
        return _acq_now() >= self.end - 0.05

    def left(self, cap=ACQ_SOCKET_TIMEOUT) -> float:
        rest = self.end - _acq_now()
        if rest <= 0:
            raise _AcqDeadline(f"the time limit ({self.label}) ran out")
        return min(cap, rest)


def _acq_budget(budget) -> _AcqBudget:
    return budget if isinstance(budget, _AcqBudget) else _AcqBudget(ACQ_API_DEADLINE if budget is None else budget)


def _acq_net_stop(exc, host: str, what: str, budget: _AcqBudget) -> _AcqStop:
    """The DEFER a transport error becomes: ACQUIRE_DEADLINE once the budget ran out, else ACQUIRE_NETWORK."""
    if isinstance(exc, _AcqDeadline) or budget.expired():
        return _AcqStop("NETWORK_FAILED", "ACQUIRE_DEADLINE", f"{host}: {what} did not finish within the time limit "
                        f"({budget.label}); the connection was closed, rerun later", "DEFER")
    return _AcqStop("NETWORK_FAILED", "ACQUIRE_NETWORK", f"{host}: {type(exc).__name__} {what}; rerun later", "DEFER")


def _acq_resolve(host: str, port: int) -> list[str]:
    return list(dict.fromkeys(info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))


acquire_resolve = _acq_resolve  # tests replace this with a fake name table
_ACQ_LOOKUP: list = []  # the one lookup thread that may outlive its deadline


def _acq_lookup(host: str, budget: _AcqBudget) -> list[str]:
    """acquire_resolve(host, 443) within the budget. getaddrinfo has no timeout and cannot be cancelled, so it runs on one
    daemon thread that only resolves the name; when the budget runs out first its result is discarded and nothing is
    connected. While such a thread still runs no other lookup starts, so at most one lives per process, until the
    operating system's resolver gives up."""
    def late(wait, why):  # the wait ended at the archive's deadline, or only at the idle limit of one lookup
        return _AcqDeadline(why) if wait < ACQ_SOCKET_TIMEOUT or budget.expired() else TimeoutError(why)
    if _ACQ_LOOKUP and _ACQ_LOOKUP[0].is_alive():
        _ACQ_LOOKUP[0].join(wait := budget.left())
        if _ACQ_LOOKUP[0].is_alive():
            raise late(wait, "an earlier name lookup has not returned")
    box = {}

    def work():
        try:
            box["addresses"] = acquire_resolve(host, 443)
        except BaseException as exc:  # handed to the caller, never raised on this thread
            box["error"] = exc
    thread = threading.Thread(target=work, name="modops-acquire-lookup", daemon=True)
    _ACQ_LOOKUP[:] = [thread]
    thread.start()
    thread.join(wait := budget.left())
    if thread.is_alive():
        raise late(wait, "the name lookup did not return in time")
    if "error" in box:
        raise box["error"]
    return box["addresses"]


def acquire_destination(url: str, budget=None) -> tuple[str, list[str]]:
    """(host, checked addresses) of a URL the acquirer may connect to: https on port 443, no credentials, a DNS name or an
    address literal, and every address it resolves to public. Checked for the first URL and for every redirect target;
    the transport connects only to these addresses, so the name cannot be re-pointed between the check and the connect.
    The name lookup counts against the budget."""
    budget = _acq_budget(budget)
    host = _acq_host(url)
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError:
        parts, port = None, -1
    if re.search(r"[^\x21-\x7e]", url):
        parts = None  # spaces, control or non-ASCII characters: urllib and http.client would each read it their own way
    if (parts is None or parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.password is not None
            or port not in (None, 443)):
        raise _AcqStop("BLOCKED", "ACQUIRE_URL_UNSAFE", f"refused a destination on {host}: only https on port 443 without "
                       "credentials", "FAIL")
    try:
        literal = ipaddress.ip_address(parts.hostname)
    except ValueError:
        literal = None
    if literal is None and not NEW_PLAN_HOST.fullmatch(parts.hostname):
        raise _AcqStop("BLOCKED", "ACQUIRE_URL_UNSAFE", f"refused {host}: not a DNS host name", "FAIL")
    try:
        addresses = [parts.hostname] if literal is not None else _acq_lookup(parts.hostname, budget)
    except _AcqDeadline as exc:
        raise _acq_net_stop(exc, host, "the name lookup", budget) from None
    except (OSError, UnicodeError, ValueError):
        raise _AcqStop("NETWORK_FAILED", "ACQUIRE_DNS", f"{host}: the name did not resolve", "DEFER") from None
    if not addresses or not all(_acq_public(a) for a in addresses):
        raise _AcqStop("BLOCKED", "ACQUIRE_DESTINATION_PRIVATE", f"refused {host}: it is or resolves to a loopback, private, "
                       "link-local or otherwise non-public address", "FAIL")
    return host, addresses


class _AcqReader(io.RawIOBase):
    """The receive side of an _AcqSocket, read by http.client through a BufferedReader."""

    def __init__(self, conn):
        self.conn = conn

    def readable(self):
        return True

    def readinto(self, buffer):
        return self.conn.recv_into(buffer)

    def close(self):
        if not self.closed:
            super().close()
            self.conn.release()


class _AcqSocket:
    """The socket as http.client sees it. Each send and each receive first sets the socket timeout to the time left in the
    budget, so the status line, headers, 100-continue answers, chunk sizes, trailers and body together end by the
    deadline, however slowly a peer trickles them. Like socket.socket, the real socket closes once this object and every
    file made from it are closed; close_all() closes it at once."""

    def __init__(self, sock, budget: _AcqBudget):
        self.sock, self.budget, self.files, self.closed = sock, budget, 0, False

    def sendall(self, data):
        view = memoryview(data).cast("B")
        while view:
            self.sock.settimeout(self.budget.left())
            view = view[self.sock.send(view):]

    def recv_into(self, buffer):
        self.sock.settimeout(self.budget.left())
        return self.sock.recv_into(buffer)

    def makefile(self, mode="rb"):
        if mode != "rb":
            raise ValueError("read-only binary files only")
        self.files += 1
        return io.BufferedReader(_AcqReader(self))

    def release(self):
        self.files -= 1
        if self.closed and self.files <= 0:
            self.sock.close()

    def close(self):
        self.closed = True
        if self.files <= 0:
            self.sock.close()

    def close_all(self):
        self.closed = True
        self.sock.close()


def _acq_tls(context, sock, host: str):
    """The TLS layer; the handshake as a whole is bounded by the timeout already set on sock."""
    return context.wrap_socket(sock, server_hostname=host)


acquire_tls = _acq_tls  # the transport tests replace only this layer (no certificates offline); http.client stays real


class _AcqConnection(http.client.HTTPSConnection):
    """HTTPS to the checked addresses only (no second name lookup), with the certificate verified for the host name, every
    connect, handshake, send and receive within the budget."""

    def __init__(self, host, addresses, budget):
        self.budget = _acq_budget(budget)
        super().__init__(host, 443, timeout=ACQ_SOCKET_TIMEOUT, context=ssl.create_default_context())
        self._checked, self.acq_sock = addresses, None

    def connect(self):
        error = OSError("no address")
        for address in self._checked:
            try:
                sock = socket.create_connection((address, 443), self.budget.left())
            except _AcqDeadline:
                raise
            except OSError as exc:
                error = exc
                continue
            try:
                sock.settimeout(self.budget.left())
                self.acq_sock = self.sock = _AcqSocket(acquire_tls(self._context, sock, self.host), self.budget)
            except BaseException:
                sock.close()
                raise
            return
        raise error


def _acq_https(url: str, headers: dict, addresses: list[str], budget) -> _AcqResponse:
    """GET through http.client's own parsing on a budgeted socket. close() closes the response, the connection and the
    socket, also when http.client had already handed the connection to the response."""
    parts = urllib.parse.urlsplit(url)
    conn = _AcqConnection(parts.hostname, addresses, budget)

    def close(resp=None):
        try:
            if resp is not None:
                resp.close()
            conn.close()
        finally:
            if conn.acq_sock is not None:
                conn.acq_sock.close_all()
    try:
        conn.request("GET", (parts.path or "/") + (f"?{parts.query}" if parts.query else ""), headers=headers)
        resp = conn.getresponse()
    except BaseException:
        close()
        raise
    return _AcqResponse(resp.status, resp.getheader, resp.read1, lambda: close(resp))


acquire_transport = _acq_https  # tests replace this with a local fake; there is no option that skips the checks


def _acq_free(path: Path) -> int:
    return shutil.disk_usage(path).free


def _acq_now() -> float:
    return time.monotonic()


def acquire_get(url: str, headers: dict | None = None, redirects: bool = True, budget=None) -> tuple[_AcqResponse, str]:
    """(response, host) of a GET. headers go to the first URL only, so an API key never follows a redirect; a redirect
    target gets the User-Agent alone and is checked like the first URL, at most ACQ_REDIRECTS times. With redirects=False
    (the API endpoints that carry a key) a redirect ends the request. One budget covers every lookup, connection and
    header of the whole redirect chain (and, in the caller, the body)."""
    budget = _acq_budget(budget)
    current, sent, hops = url, dict(headers or {}), 0
    while True:
        host, addresses = acquire_destination(current, budget)
        try:
            budget.left()
            resp = acquire_transport(current, {"User-Agent": ACQ_AGENT} | sent, addresses, budget)
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise _acq_net_stop(exc, host, "before the answer", budget) from None
        if resp.status not in (301, 302, 303, 307, 308):
            return resp, host
        location = resp.header("Location")
        resp.close()
        if not redirects:
            raise _AcqStop("BLOCKED", "ACQUIRE_REDIRECT_REFUSED", f"{host} answered with a redirect, which this request never "
                           "follows", "FAIL")
        if not location or hops >= ACQ_REDIRECTS:
            raise _AcqStop("BLOCKED", "ACQUIRE_REDIRECTS", f"{host}: a redirect without a target, or more than {ACQ_REDIRECTS}",
                           "FAIL")
        try:
            current = urllib.parse.urljoin(current, location.strip())
        except ValueError:
            raise _AcqStop("BLOCKED", "ACQUIRE_URL_UNSAFE", f"{host} redirected to an unparseable address", "FAIL") from None
        sent, hops = {}, hops + 1


def _acq_limited(resp: _AcqResponse) -> bool:
    """429, or 403 with an exhausted rate limit (GitHub's X-RateLimit-Remaining, Nexus's hourly or daily X-RL header)."""
    return resp.status == 429 or (resp.status == 403 and any(
        (resp.header(name) or "").strip() == "0" for name in ("X-RateLimit-Remaining", "X-RL-Hourly-Remaining",
                                                              "X-RL-Daily-Remaining")))


def _acq_answer(resp: _AcqResponse, host: str, what: str, page: str | None = None):
    """Accept HTTP 200. 429, or 403 with an exhausted rate limit, defers and halts the provider (no retry here); another
    401/403 needs a person at the page; 5xx defers; any other status fails the item. The body of a refusal is not read."""
    if resp.status == 200:
        return
    status, retry = resp.status, (resp.header("Retry-After") or "").strip()
    limited = _acq_limited(resp)
    resp.close()
    if limited:
        wait = f", retry after {retry} s" if re.fullmatch(r"\d{1,9}", retry) else ""
        raise _AcqStop("RATE_LIMITED", "ACQUIRE_RATE_LIMITED", f"{host}: HTTP {status} for {what}, rate limited{wait}; nothing "
                       "more is asked of it in this run, rerun later", "DEFER", halt=True)
    if status in (401, 403):
        raise _AcqStop("ENTITLEMENT_REQUIRED", "ACQUIRE_ACCESS_REFUSED", f"{host} refused {what} (HTTP {status}); a login, "
                       "entitlement or permission is missing, get the file by hand from its page", "NEEDS_HUMAN", halt=True, url=page)
    if status >= 500:
        raise _AcqStop("NETWORK_FAILED", "ACQUIRE_HTTP", f"{host}: HTTP {status} for {what}; rerun later", "DEFER")
    raise _AcqStop("BLOCKED", "ACQUIRE_HTTP", f"{host}: HTTP {status} for {what}", "FAIL")


def _acq_json(resp: _AcqResponse, host: str, what: str, budget=None):
    """The JSON body of an API answer, at most ACQ_JSON_LIMIT bytes within the budget (ACQ_API_DEADLINE seconds by
    default). An announced Content-Length must arrive in full before any of it is read as JSON: a truncated entitlement or
    metadata answer defers, it never authorizes a further request."""
    budget = _acq_budget(budget)
    length = resp.header("Content-Length")
    if length is not None and not re.fullmatch(r"\d{1,19}", length.strip()):
        resp.close()
        raise _AcqStop("BLOCKED", "ACQUIRE_API_INVALID", f"{host}: {what} announces an unreadable length", "FAIL")
    total = int(length) if length is not None else None
    if (total or 0) > ACQ_JSON_LIMIT:
        resp.close()
        raise _AcqStop("BLOCKED", "ACQUIRE_API_INVALID", f"{host}: {what} is larger than {ACQ_JSON_LIMIT} bytes", "FAIL")
    data, size = [], 0
    try:
        while True:
            budget.left()
            block = resp.read(65536)
            if not block:
                break
            size += len(block)
            if size > ACQ_JSON_LIMIT:
                raise _AcqStop("BLOCKED", "ACQUIRE_API_INVALID", f"{host}: {what} is larger than {ACQ_JSON_LIMIT} bytes", "FAIL")
            data.append(block)
    except (OSError, http.client.HTTPException) as exc:
        raise _acq_net_stop(exc, host, f"reading {what}", budget) from None
    finally:
        resp.close()
    if total is not None and size != total:
        raise _AcqStop("NETWORK_FAILED", "ACQUIRE_TRUNCATED", f"{host}: {size} of the {total} announced bytes of {what} "
                       "arrived; nothing of it was used, rerun later", "DEFER")
    try:
        return json.loads(b"".join(data).decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise _AcqStop("BLOCKED", "ACQUIRE_API_INVALID", f"{host}: {what} is not JSON", "FAIL") from None


def nexus_entitlement(key: str, budget=None) -> tuple[str, str]:
    """('premium' | 'not-premium' | 'unknown', why) from Nexus v1 users/validate.json, asked before any download link.
    Only is_premium is read; the answer also names the account, and nothing of it is kept. An exhausted rate limit is
    classified first: it defers and halts Nexus for the run, it is not a refused key."""
    budget = _AcqBudget(ACQ_API_DEADLINE, f"{ACQ_API_DEADLINE} s per API answer", within=budget) if budget else None
    try:
        resp, host = acquire_get(f"{NEXUS_API_BASE}/users/validate.json", {"apikey": key, "Accept": "application/json"}, False,
                                 budget)
        if resp.status in (401, 403) and not _acq_limited(resp):
            status = resp.status
            resp.close()
            return "unknown", f"Nexus refused the API key (HTTP {status})"
        _acq_answer(resp, host, "the account check")
        data = _acq_json(resp, host, "the account check", budget)
    except _AcqStop as stop:
        if stop.status == "DEFER":
            stop.halt = True
            raise
        return "unknown", f"the account check failed ({stop})"
    premium = data.get("is_premium") if isinstance(data, dict) else None
    if premium is True:
        return "premium", "the Nexus account is Premium"
    if premium is False:
        return "not-premium", "the Nexus account is not Premium, and the API gives download links only to Premium accounts"
    return "unknown", "the Nexus account check did not state Premium membership"


def _acq_is_link(st) -> bool:
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _acq_publish(part: Path, final: Path):
    """Move a verified partial file to its final name without ever replacing a file that is there."""
    if os.name == "nt":
        os.rename(part, final)  # MoveFileExW without MOVEFILE_REPLACE_EXISTING: FileExistsError when final exists
    else:
        os.link(part, final)  # FileExistsError when final exists
        os.unlink(part)


def _acq_file_chunks(path: Path):
    with open(path, "rb") as fh:
        while block := fh.read(ACQ_BLOCK):
            yield block


def _acq_key(path) -> str:
    return os.path.normcase(str(Path(path).resolve()))


def _acq_within(inner, outer) -> bool:
    a, b = _acq_key(inner), _acq_key(outer)
    return a == b or a.startswith(b.rstrip("\\/") + os.sep)


def acquire_destinations(args):
    """Check every path of acquire-new-modlist before any input is read: ordinary spellings in one namespace, a dedicated
    cache outside the target MO2 instance, its game folder, the configured MO2/game, the inputs, the outputs and the
    --local folders, and --manifest / --report outside the target and the cache, never an input, never each other and
    never a link or hard-linked file. main() gets the report writer only once the report destination has passed."""
    for key, lo, hi in (("max_mib", 1, 1 << 20), ("deadline_s", 1, 86400), ("min_free_mib", 0, NEW_PLAN_MIB)):
        if not lo <= getattr(args, key) <= hi:
            raise ModopsError("ACQUIRE_ARGS_INVALID", f"--{key.replace('_', '-')} must be from {lo} to {hi}")
    named = [(f"--{label.replace('_', '-')}", text) for label in ("report", "manifest", "cache", "target_mo2", "plan", "candidates",
                                                                  "request", "hardware") if (text := getattr(args, label, None))]
    named += [("--local", text) for text in args.local]
    for label, text in named:
        problem = _plan_path_spelling(str(text))
        if problem:
            raise ModopsError("PLAN_PATH_UNSUPPORTED", f"{label} {problem}; use an ordinary path")
    if os.name == "nt" and len(roots := {_plan_namespace_root(text) for _, text in named}) > 1:
        raise ModopsError("PLAN_PATH_UNSUPPORTED", "all paths must resolve within local-drive namespaces or within one UNC "
                          "share; cross-namespace aliases cannot be verified, so nothing is written")
    inputs = [(f"--{label}", Path(getattr(args, label))) for label in ("plan", "candidates", "request", "hardware")]
    input_ids = {fid for _, p in inputs if (fid := _plan_file_id(p))}
    cache = Path(args.cache)
    protected = []
    if args.target_mo2:
        protected.append(("the target MO2 instance", Path(args.target_mo2)))
        try:
            game = mo2_game_dir(Path(args.target_mo2).resolve())
        except OSError:
            game = None
        if game:
            protected.append(("the target's game folder", game))
    if isinstance(DEFAULT_MO2, str) and DEFAULT_MO2:
        protected.append(("the configured MO2 instance", Path(DEFAULT_MO2)))
    if isinstance(GAME_DATA, str) and GAME_DATA:
        protected.append(("the configured game folder", Path(GAME_DATA).parent))
    # The implicit roots join the namespace check before any writer exists: a configured MO2 on a local drive and outputs
    # spelled through a UNC share (or another share) cannot be proven disjoint by the lexical checks below.
    for label, root in protected:
        problem = _plan_path_spelling(str(root))
        if problem:
            raise ModopsError("PLAN_PATH_UNSUPPORTED", f"{label} {problem}; its aliases cannot be verified, so nothing is written")
        if os.name == "nt" and _plan_namespace_root(root) not in roots:
            raise ModopsError("PLAN_PATH_UNSUPPORTED", f"{label} is in another namespace (local drive or UNC share) than the "
                              "given paths; cross-namespace aliases cannot be verified, so nothing is written")
    local = [("a --local folder", Path(t)) for t in args.local]

    def check(path, what, others):
        for label, root in protected:
            if _acq_within(path, root):
                raise ModopsError("ACQUIRE_OUTPUT_IN_TARGET", f"{what} must not be inside {label}; the acquirer writes nothing there")
        if _acq_within(path, cache):
            raise ModopsError("ACQUIRE_OUTPUT_UNSAFE", f"{what} must not be inside --cache")
        for label, root in local:
            if _acq_within(path, root):
                raise ModopsError("ACQUIRE_OUTPUT_UNSAFE", f"{what} must not be inside {label}; those folders are read only")
        for other, other_path in others:
            if _plan_path_key(path) == _plan_path_key(other_path):
                raise ModopsError("ACQUIRE_OUTPUT_UNSAFE", f"{what} is the same file as {other}")
        problem = _plan_dest_problem(Path(path), input_ids)
        if problem:
            raise ModopsError("ACQUIRE_OUTPUT_UNSAFE", f"{what} {Path(path).name} {problem}")

    def writer(path):
        return lambda data: plan_write(Path(path), plan_json_bytes(data), input_ids)
    if args.report:  # first, so a refused cache or manifest is still reported
        check(args.report, "--report", inputs + [("--manifest", args.manifest)])
        args.write_report = writer(args.report)
    try:
        st = os.lstat(cache)
    except FileNotFoundError:
        st = None
    except OSError as exc:
        raise ModopsError("ACQUIRE_CACHE_UNSAFE", f"--cache cannot be inspected ({exc.strerror or type(exc).__name__})") from None
    if st is not None and (_acq_is_link(st) or not stat.S_ISDIR(st.st_mode)):
        raise ModopsError("ACQUIRE_CACHE_UNSAFE", "--cache is a link, a reparse point or not a folder")
    for what, root in protected + local:
        if _acq_within(cache, root) or _acq_within(root, cache):
            raise ModopsError("ACQUIRE_CACHE_UNSAFE", f"--cache overlaps {what}; use a dedicated folder outside MO2, its "
                              "profiles, the game and the folders searched for archives")
    for label, path in inputs:
        if _acq_within(path, cache):
            raise ModopsError("ACQUIRE_CACHE_UNSAFE", f"{label} is inside --cache; the cache holds only acquired archives")
    check(args.manifest, "--manifest", inputs)
    args.write_manifest = writer(args.manifest)


def acquire_verified_plan(args) -> tuple[dict, dict, dict, dict]:
    """(plan, candidates by id, catalogue, input bindings) once the supplied plan is byte-identical to the plan this planner
    computes now from the exact current candidate, request and hardware bytes (and the target, when the plan named one).
    Tampered, stale, blocked, incomplete or unsupported plans are refused before anything is fetched or written."""
    plan, plan_binding = plan_input(args.plan, "plan", allow_null=True)
    report().inputs[str(args.plan)] = plan_binding["sha256"]
    if not isinstance(plan, dict) or plan.get("schema") != NEW_PLAN_SCHEMA:
        raise ModopsError("ACQUIRE_PLAN_UNSUPPORTED", f"--plan is not a {NEW_PLAN_SCHEMA} document")
    target = plan_target(Path(args.target_mo2).resolve()) if args.target_mo2 else None
    return verified_new_plan(args, plan, plan_binding, target, "ACQUIRE", "acquired")[:4]


def verified_new_plan(args, plan, plan_binding, target, prefix: str, what: str) -> tuple[dict, dict, dict, dict]:
    """The check behind acquire_verified_plan for a plan already read: recompute it from the current inputs and `target`
    (a plan_target() summary, or None) and require the exact bytes. install-new-modlist passes a target summary without its
    own verified folders; error codes start with prefix."""
    loaded, bindings = {}, {}
    for label in ("candidates", "request", "hardware"):
        path = getattr(args, label)
        loaded[label], bindings[label] = plan_input(path, label)
        report().inputs[str(path)] = bindings[label]["sha256"]
    catalogue, cands = plan_candidates(loaded["candidates"])
    req = plan_request(loaded["request"])
    hw = plan_hardware(loaded["hardware"])
    fresh = plan_new_modlist(catalogue, cands, req, hw, bindings, target)
    fresh_bytes = plan_json_bytes(fresh)
    if (len(fresh_bytes), hashlib.sha256(fresh_bytes).hexdigest()) != (plan_binding["bytes"], plan_binding["sha256"]):
        planner, inputs = plan.get("planner"), plan.get("inputs")
        if not isinstance(planner, dict) or not isinstance(inputs, dict):  # never written by any planner build
            raise ModopsError(f"{prefix}_PLAN_TAMPERED", "--plan has a planner or inputs field of the wrong type; it was edited, "
                              "so it is not used")
        why = []
        if planner != fresh["planner"]:
            why.append(f"it was made by another planner build ({str(planner.get('sha256'))[:16]}..., this one "
                       f"is {fresh['planner']['sha256'][:16]}...)")
        if inputs != bindings:
            why.append("its input bindings differ from the current " + ", ".join(
                label for label in bindings if inputs.get(label) != bindings[label]) + " bytes")
        if plan.get("target") != fresh["target"]:
            why.append("its target MO2 summary differs (give the same --target-mo2, whose mod folders must be unchanged)")
        if why:
            raise ModopsError(f"{prefix}_PLAN_STALE", "--plan is stale: " + "; ".join(why) + "; make a new plan")
        raise ModopsError(f"{prefix}_PLAN_TAMPERED", "--plan differs from the plan its bound inputs give; it was edited, so it "
                          "is not used")
    if fresh["status"] != "SELECTED":
        raise ModopsError(f"{prefix}_PLAN_BLOCKED", f"the plan is {fresh['status']}: " + "; ".join(
            b["code"] for b in fresh["blocked"]) + f"; nothing is {what}", "NEEDS_HUMAN")
    ids = [a["id"] for a in fresh["acquisition"]]
    if not ids or ids != fresh["install_order"] or any(
            not re.fullmatch(r"[0-9a-f]{64}", a["sha256"]) or a["hash_trust"] not in ("publisher-digest", "owner-verified")
            or cands[a["id"]]["rights"]["acquire"] != "allowed" or cands[a["id"]]["cost"] != "free" for a in fresh["acquisition"]):
        raise ModopsError(f"{prefix}_PLAN_INCOMPLETE", "the plan lacks a trusted SHA256, acquisition right or free cost for an "
                          "archive, or its acquisition list does not match the install order")
    return fresh, cands, catalogue, bindings


def acquire_cache_root(cache: Path, create: bool) -> list[str]:
    """Refuse a cache folder the acquirer does not own (non-empty without its marker, a foreign marker, a linked or reparse
    subfolder); with create, make an absent or empty folder its own. Returns the partial files earlier runs left, which are
    reported and never deleted."""
    try:
        st = os.lstat(cache)
    except FileNotFoundError:
        st = None
    if st is not None and (_acq_is_link(st) or not stat.S_ISDIR(st.st_mode)):
        raise ModopsError("ACQUIRE_CACHE_UNSAFE", "--cache is a link, a reparse point or not a folder")
    marker = cache / ACQ_CACHE_MARKER
    owned = False
    if st is not None:
        try:
            mst = os.lstat(marker)
        except FileNotFoundError:
            mst = None
        if mst is None:
            with os.scandir(cache) as entries:
                if next(entries, None) is not None:
                    raise ModopsError("ACQUIRE_CACHE_UNOWNED", f"{cache} holds files but no {ACQ_CACHE_MARKER} marker; use a new "
                                      "or empty folder as the acquisition cache")
        elif _acq_is_link(mst) or not stat.S_ISREG(mst.st_mode) or mst.st_nlink != 1 or marker.read_bytes() != ACQ_CACHE_ID:
            raise ModopsError("ACQUIRE_CACHE_UNOWNED", f"{cache}: {ACQ_CACHE_MARKER} is not the acquirer's marker")
        else:
            owned = True
    for sub in ("archives", "partial"):
        try:
            sst = os.lstat(cache / sub)
        except FileNotFoundError:
            continue
        if _acq_is_link(sst) or not stat.S_ISDIR(sst.st_mode):
            raise ModopsError("ACQUIRE_CACHE_UNSAFE", f"{cache / sub} is a link, a reparse point or not a folder")
    if create and not owned:
        cache.mkdir(parents=True, exist_ok=True)
        fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o644)
        with os.fdopen(fd, "wb") as fh:
            fh.write(ACQ_CACHE_ID)
    partial = cache / "partial"
    if not partial.is_dir():
        return []
    with os.scandir(partial) as entries:
        return sorted(e.name for e in entries)


def acquire_local_index(folders) -> dict[str, list[Path]]:
    """{archive name, case-folded and without a browser's " (1)": [plain files]} of the --local folders (not recursive),
    read only. A name is only a candidate: the bytes decide."""
    index = collections.defaultdict(list)
    for folder in folders:
        try:
            with os.scandir(folder) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError as exc:
            raise ModopsError("ACQUIRE_LOCAL_INVALID", f"--local {folder} cannot be listed ({exc.strerror or type(exc).__name__})") from None
        for e in entries:
            if Path(e.name).suffix.lower() not in ARCHIVE_EXT:
                continue
            st = os.lstat(e.path)
            if not _acq_is_link(st) and stat.S_ISREG(st.st_mode):
                index[BROWSER_COPY.sub("", e.name).casefold()].append(Path(e.path))
    return index


class _Acquirer:
    """Resolves each archive in plan order: the owned cache, then --local copies, then its declared retrieval route."""

    def __init__(self, cache: Path, args, local: dict):
        self.cache, self.execute, self.local = cache, args.execute, local
        self.max_bytes, self.deadline, self.reserve = args.max_mib << 20, args.deadline_s, args.min_free_mib << 20
        self.halted, self.nexus_state = {}, None

    def folder(self, *parts) -> Path:
        path = self.cache
        for part in parts:
            path = path / part
            try:
                st = os.lstat(path)
            except FileNotFoundError:
                os.mkdir(path)
                st = os.lstat(path)
            if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
                raise _AcqStop("CACHE_CONFLICT", "ACQUIRE_CACHE_UNSAFE", f"{path.relative_to(self.cache)} in the cache is a link, "
                               "a reparse point or not a folder", "FAIL")
        return path

    def cached(self, item) -> tuple[Path, int] | None:
        """The verified cache copy, None when absent. Other bytes, a link or a hard-linked file there are kept and fail."""
        final = self.cache / "archives" / item["sha256"] / item["file_name"]
        for path in (final.parent.parent, final.parent):
            try:
                st = os.lstat(path)
            except FileNotFoundError:
                return None
            if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
                raise _AcqStop("CACHE_CONFLICT", "ACQUIRE_CACHE_UNSAFE", f"{path.relative_to(self.cache)} in the cache is a link, a "
                               "reparse point or not a folder; it is kept and nothing is written there", "FAIL")
        try:
            st = os.lstat(final)
        except FileNotFoundError:
            return None
        rel = final.relative_to(self.cache).as_posix()
        if _acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise _AcqStop("CACHE_CONFLICT", "ACQUIRE_CACHE_UNSAFE", f"{rel} is a link, not a plain file or has another name; it "
                           "is kept and not trusted", "FAIL")
        if st.st_size > self.max_bytes:  # before hashing: the same limit as for local and network bytes
            raise _AcqStop("OVERSIZE", "ACQUIRE_OVERSIZE", f"{rel} is {st.st_size} bytes, more than --max-mib allows; it is kept "
                           "and not used", "FAIL")
        actual = sha256_file(final)
        if actual != item["sha256"]:
            raise _AcqStop("CACHE_CONFLICT", "ACQUIRE_CACHE_CONFLICT", f"{rel} holds other bytes (SHA256 {actual}); it is kept for "
                           "inspection and nothing replaces it", "FAIL")
        return final, st.st_size

    def store(self, item, chunks, total: int | None) -> tuple[Path, int]:
        """Stream chunks into a new, exclusively created partial file, check size, free space and SHA256, then publish it
        under archives/<sha256>/<file name>. On any failure only that partial file is removed. room is what may still be
        written above the --min-free-mib reserve: no block is written beyond it, and free space is measured again whenever a
        block does not fit or ACQ_FREE_EVERY bytes were written, so an unknown length never eats into the reserve."""
        if total is not None and total > self.max_bytes:
            raise _AcqStop("OVERSIZE", "ACQUIRE_OVERSIZE", f"{total} bytes is more than --max-mib allows", "FAIL")
        part_dir, final_dir = self.folder("partial"), self.folder("archives", item["sha256"])
        room = _acq_free(part_dir) - self.reserve
        if room < (total or 0):
            raise _AcqStop("INSUFFICIENT_SPACE", "ACQUIRE_DISK_SPACE", f"less than {total or 0} bytes plus the --min-free-mib reserve "
                           "is free for the cache", "FAIL")
        final = final_dir / item["file_name"]
        part = part_dir / f"{item['sha256']}.{uuid.uuid4().hex}.part"
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        h, size, since = hashlib.sha256(), 0, 0
        try:
            with os.fdopen(fd, "wb") as fh:
                for block in chunks:
                    size += len(block)
                    if size > self.max_bytes:
                        raise _AcqStop("OVERSIZE", "ACQUIRE_OVERSIZE", f"more than --max-mib ({self.max_bytes} bytes) arrived",
                                       "FAIL")
                    if len(block) > room or since >= ACQ_FREE_EVERY:
                        fh.flush()
                        room, since = _acq_free(part_dir) - self.reserve, 0
                        if len(block) > room:
                            raise _AcqStop("INSUFFICIENT_SPACE", "ACQUIRE_DISK_SPACE", "writing more would leave less than the "
                                           "--min-free-mib reserve free", "FAIL")
                    room, since = room - len(block), since + len(block)
                    h.update(block)
                    fh.write(block)
                fh.flush()
                os.fsync(fh.fileno())
            if total is not None and size != total:
                raise _AcqStop("NETWORK_FAILED", "ACQUIRE_TRUNCATED", f"{size} of {total} announced bytes arrived; rerun later",
                               "DEFER")
            if h.hexdigest() != item["sha256"]:
                raise _AcqStop("HASH_MISMATCH", "ACQUIRE_HASH_MISMATCH", f"{size} bytes with SHA256 {h.hexdigest()}, not the "
                               f"expected {item['sha256']}; nothing was kept", "FAIL")
            try:
                _acq_publish(part, final)
            except FileExistsError:
                raise _AcqStop("CACHE_CONFLICT", "ACQUIRE_CACHE_CONFLICT", f"{final.relative_to(self.cache).as_posix()} appeared "
                               "while fetching; it is kept and not replaced", "FAIL") from None
        except BaseException:
            part.unlink(missing_ok=True)  # only the partial file this call created
            raise
        return final, size

    def from_local(self, item) -> tuple[Path, int] | None:
        for path in self.local.get(item["file_name"].casefold(), []):
            if path.stat().st_size > self.max_bytes:
                report().add("LOCAL_OVERSIZE", "warn", item["id"], f"{path} is larger than --max-mib; not used")
                continue
            if not self.execute:
                actual = sha256_file(path)
                if actual == item["sha256"]:
                    return path, path.stat().st_size
                report().add("LOCAL_HASH_MISMATCH", "warn", item["id"], f"{path} has SHA256 {actual}, not {item['sha256']}; kept, not used")
                continue
            try:
                return self.store(item, _acq_file_chunks(path), path.stat().st_size)
            except _AcqStop as stop:
                if stop.state != "HASH_MISMATCH":
                    raise
                report().add("LOCAL_HASH_MISMATCH", "warn", item["id"], f"{path}: {stop}; the file is kept and not used")
        return None

    def download(self, resp, host, item, size_hint, page, budget: _AcqBudget) -> tuple[Path, int]:
        """The archive body, within the budget that already covered its lookups, connections and redirects."""
        try:
            _acq_answer(resp, host, "the archive", page)
            length = (resp.header("Content-Length") or "").strip()
            total = int(length) if re.fullmatch(r"\d{1,19}", length) else None
            if (size_hint or 0) > self.max_bytes:
                raise _AcqStop("OVERSIZE", "ACQUIRE_OVERSIZE", f"the source declares {size_hint} bytes, more than --max-mib", "FAIL")

            def chunks():
                while True:
                    try:
                        budget.left()
                        block = resp.read(ACQ_BLOCK)
                    except (OSError, http.client.HTTPException) as exc:
                        raise _acq_net_stop(exc, host, "while reading the archive", budget) from None
                    if not block:
                        return
                    yield block
            return self.store(item, chunks(), total)
        finally:
            resp.close()

    def api(self, budget: _AcqBudget) -> _AcqBudget:
        """The budget of one API answer: ACQ_API_DEADLINE, never beyond the archive's own deadline."""
        return _AcqBudget(ACQ_API_DEADLINE, f"{ACQ_API_DEADLINE} s per API answer, within --deadline-s {self.deadline}",
                          within=budget)

    def https(self, item, r, budget):
        resp, host = acquire_get(r["url"], budget=budget)
        return self.download(resp, host, item, None, item["page_url"], budget)

    def github(self, item, r, budget):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        token = os.environ.get("GITHUB_TOKEN", "").strip()
        if re.fullmatch(r"[\x21-\x7e]{1,1024}", token):  # api.github.com only, redirects refused: never reaches a download host
            headers["Authorization"] = "Bearer " + token
        api = self.api(budget)
        resp, host = acquire_get(f"{GITHUB_API_BASE}/repos/{r['repo']}/releases/tags/{urllib.parse.quote(r['tag'], safe='')}",
                                 headers, redirects=False, budget=api)
        if resp.status == 404:
            resp.close()
            raise _AcqStop("BLOCKED", "ACQUIRE_RELEASE_MISSING", f"{r['repo']} has no release {r['tag']}", "FAIL")
        _acq_answer(resp, host, "the release", item["page_url"])
        release = _acq_json(resp, host, "the release", api)
        assets = release.get("assets") if isinstance(release, dict) else None
        found = [a for a in assets if isinstance(a, dict) and a.get("name") == item["file_name"]] if isinstance(assets, list) else []
        if len(found) != 1:
            raise _AcqStop("BLOCKED", "ACQUIRE_ASSET_MISSING", f"{r['repo']} {r['tag']} has {len(found)} assets named "
                           f"{item['file_name']}", "FAIL")
        asset = found[0]
        digest = asset.get("digest")
        if isinstance(digest, str) and digest.lower().startswith("sha256:") and digest[7:].lower() != item["sha256"]:
            raise _AcqStop("HASH_MISMATCH", "ACQUIRE_DIGEST_CONFLICT", f"GitHub publishes {digest[:71]} for {item['file_name']}, "
                           f"not the expected {item['sha256']}; nothing was fetched", "FAIL")
        url = asset.get("browser_download_url")
        if not isinstance(url, str) or not url.lower().startswith(f"https://github.com/{r['repo']}/releases/download/".lower()):
            raise _AcqStop("BLOCKED", "ACQUIRE_ASSET_URL", f"{item['file_name']}: the release names no download on github.com "
                           f"for {r['repo']}", "FAIL")
        size = asset.get("size")
        resp, host = acquire_get(url, budget=budget)
        return self.download(resp, host, item, size if type(size) is int and size >= 0 else None, item["page_url"], budget)

    def nexus(self, item, r, budget):
        game, mid, fid = r["game"], r["mod_id"], r["file_id"]
        page = f"https://www.nexusmods.com/{game}/mods/{mid}?tab=files&file_id={fid}"
        if self.nexus_state is None:
            key = nexus_api_key()
            if not key or not re.fullmatch(r"[\x21-\x7e]{16,512}", key):
                self.nexus_state = ("missing", "no Nexus API key (NEXUS_API_KEY or MO2's saved login)"), None
            else:
                self.nexus_state = nexus_entitlement(key, budget), key
        (state, why), key = self.nexus_state
        if state != "premium":
            raise _AcqStop("ENTITLEMENT_REQUIRED", "ACQUIRE_NEXUS_MANUAL", f"{why}; no download link was requested. Download "
                           f"{item['file_name']} (file {fid}) from its Nexus page by hand and rerun with --local <folder>",
                           "NEEDS_HUMAN", url=page)
        headers = {"apikey": key, "Accept": "application/json"}
        base = f"{NEXUS_API_BASE}/games/{game}/mods/{mid}/files/{fid}"
        api = self.api(budget)
        resp, host = acquire_get(base + ".json", headers, redirects=False, budget=api)
        _acq_answer(resp, host, "the file record", page)
        info = _acq_json(resp, host, "the file record", api)
        if not isinstance(info, dict) or info.get("file_id") != fid or info.get("file_name") != item["file_name"]:
            raise _AcqStop("BLOCKED", "ACQUIRE_NEXUS_IDENTITY", f"Nexus file {fid} of mod {mid} is not recorded as "
                           f"{item['file_name']}; the catalogue and Nexus disagree", "FAIL")
        size = info.get("size_in_bytes")
        api = self.api(budget)
        resp, host = acquire_get(base + "/download_link.json", headers, redirects=False, budget=api)
        _acq_answer(resp, host, "a download link", page)
        links = _acq_json(resp, host, "the download links", api)
        uris = [x["URI"] for x in links if isinstance(x, dict) and isinstance(x.get("URI"), str)] if isinstance(links, list) else []
        if not uris:
            raise _AcqStop("BLOCKED", "ACQUIRE_API_INVALID", f"Nexus gave no download link for file {fid}", "FAIL")
        resp, host = acquire_get(uris[0], budget=budget)  # the signed link lives only here; the key is not sent to it
        return self.download(resp, host, item, size if type(size) is int and size >= 0 else None, page, budget)

    def item(self, item) -> dict:
        r = item["retrieval"]
        base = {k: item[k] for k in ("id", "name", "version", "file_name", "sha256", "hash_trust")} | {"route": r["route"]}
        try:
            found, origin = self.cached(item), "cache"
            if found is None:
                found, origin = self.from_local(item), "local"
            if found is not None:
                if origin == "local" and not self.execute:
                    return base | {"state": "LOCAL_AVAILABLE", "status": "PASS", "code": "ACQUIRE_LOCAL_AVAILABLE",
                                   "detail": f"{found[0]} has the expected bytes; --execute copies it into the cache"}
                return self.acquired(base, item, found, origin)
            if r["route"] == "manual":
                raise _AcqStop("MANUAL_DOWNLOAD", "ACQUIRE_MANUAL", f"no qualified retrieval route: download {item['file_name']} "
                               f"(version {item['version']}, SHA256 {item['sha256']}) from its page by hand and rerun with "
                               "--local <folder>", "NEEDS_HUMAN", url=item["page_url"])
            provider = {"https": lambda: "https:" + _acq_host(r["url"]), "github-release": lambda: "github",
                        "nexus": lambda: "nexus"}[r["route"]]()
            if provider in self.halted:
                earlier = self.halted[provider]
                raise _AcqStop("NOT_ATTEMPTED", "ACQUIRE_PROVIDER_HALTED", f"not asked: {provider} stopped earlier in this run "
                               f"({earlier.code}); rerun later", earlier.status, url=item["page_url"] if earlier.status == "NEEDS_HUMAN" else None)
            if not self.execute:
                return base | {"state": "WOULD_FETCH", "status": "PASS", "code": "ACQUIRE_WOULD_FETCH",
                               "detail": f"--execute fetches it through the {r['route']} route" + (
                                   "; the Nexus Premium entitlement is checked first" if r["route"] == "nexus" else "")}
            # one wall-clock budget per archive, started before its first name lookup: API answers, redirects and body
            budget = _AcqBudget(self.deadline, f"--deadline-s {self.deadline}")
            try:
                found = {"https": self.https, "github-release": self.github, "nexus": self.nexus}[r["route"]](item, r, budget)
            except _AcqStop as stop:
                if stop.halt:
                    self.halted[provider] = stop
                raise
            return self.acquired(base, item, found, r["route"])
        except _AcqStop as stop:
            return base | {"state": stop.state, "status": stop.status, "code": stop.code, "detail": str(stop)} | (
                {"url": stop.url} if stop.url else {})

    def acquired(self, base, item, found, origin) -> dict:
        path, size = found
        if self.execute:
            report().outputs[str(path)] = item["sha256"]
        return base | {"state": "ACQUIRED", "status": "PASS", "code": "ACQUIRED", "origin": origin, "bytes": size,
                       "path": path.relative_to(self.cache).as_posix(), "detail": f"{size} bytes, SHA256 verified ({origin})"}


def cmd_acquire_new_modlist(args):
    """Check (default) or, with --execute, acquire the archives of a re-verified new-modlist plan. Writes only the cache,
    --manifest (with --execute) and --report, to destinations acquire_destinations() has checked."""
    if not hasattr(args, "write_manifest"):
        acquire_destinations(args)
    plan, cands, catalogue, bindings = acquire_verified_plan(args)
    if args.execute and catalogue["qualification"] == "synthetic":
        raise ModopsError("ACQUIRE_CATALOGUE_SYNTHETIC", "the plan comes from a synthetic catalogue (example data); it never "
                          "authorizes a real download. Nothing was requested or written")
    local = acquire_local_index(args.local)
    cache = Path(args.cache).resolve()
    stale = acquire_cache_root(cache, args.execute)
    if stale:
        report().add("ACQUIRE_STALE_PARTIAL", "info", str(cache / "partial"), f"{len(stale)} partial files of earlier runs are "
                     "kept; this run removes only its own")
    items = [{k: a[k] for k in ("id", "file_name", "sha256", "hash_trust", "community", "page_url", "retrieval")}
             | {"name": cands[a["id"]]["name"], "version": cands[a["id"]]["version"]} for a in plan["acquisition"]]
    run = _Acquirer(cache, args, local)
    results = [run.item(i) for i in items]
    complete = all(r["state"] == "ACQUIRED" for r in results)
    for r in results:
        if r["status"] == "FAIL":
            report().add(r["code"], "error", r["id"], r["detail"])
        elif r["status"] == "DEFER":
            report().add(r["code"], "warn", r["id"], r["detail"], escalate="DEFER")
        elif r["status"] == "NEEDS_HUMAN":
            report().human(r["code"], f"{r['id']}: {r['detail']}", r.get("url"))
        else:
            report().add(r["code"], "info", r["id"], r["detail"])
        print(f"{r['id']}: {r['state']} - {r['detail']}")
    if not args.execute:
        report().skipped = True
        report().add("ACQUIRE_CHECK_ONLY", "info", str(args.plan), "check only: nothing was requested, copied or written; "
                     "run again with --execute to acquire and write the manifest")
        print(f"check only: {sum(r['state'] in ('ACQUIRED', 'LOCAL_AVAILABLE', 'WOULD_FETCH') for r in results)} of "
              f"{len(results)} archives are cached, local or fetchable; nothing was acquired or written")
        return
    by_id = {r["id"]: r for r in results}
    gaps = ["CATALOGUE_REVIEW_DECLARED: the owner review, rights and expected hashes are the catalogue's claims",
            "HASH_IS_NOT_AUTHENTICITY: a matching SHA256 shows these are the bytes the catalogue named, not that they are "
            "safe or authentic",
            "ARCHIVES_NOT_INSPECTED: contents, paths, DLLs and scripts are not unpacked, scanned or reviewed here",
            "INSTALL_NOT_RUN: acquisition installs nothing; install-new-modlist installs a COMPLETE acquisition into a new "
            "disposable trial profile",
            "CONFLICTS_NOT_ANALYSED: record, asset and script conflicts and patches are not analysed",
            "GENERATORS_NOT_RUN: generators the candidates need are not run",
            "ZH_TW_NOT_VERIFIED: Traditional Chinese strings, fonts, UI and MCM are not verified",
            "RUNTIME_NOT_QUALIFIED: no runtime, performance or stability result follows from acquisition"]
    if not complete:
        gaps.insert(0, f"ACQUISITION_INCOMPLETE: {sum(r['state'] == 'ACQUIRED' for r in results)} of {len(results)} archives "
                    "are verified; install_inputs is empty until every one is")
    manifest = {"schema": ACQ_SCHEMA, "status": "COMPLETE" if complete else "INCOMPLETE",
                "plan": {"file": Path(args.plan).name, "plan_id": plan["plan_id"], "bytes": len(plan_json_bytes(plan)),
                         "sha256": hashlib.sha256(plan_json_bytes(plan)).hexdigest()},
                "inputs": bindings, "acquirer": {"command": "acquire-new-modlist", "sha256": plan["planner"]["sha256"]},
                "catalogue": plan["catalogue"], "cache": {"root": str(cache), "layout": "archives/<sha256>/<file name>"},
                "items": results,
                "install_inputs": [i | {"archive_path": str(cache / by_id[i["id"]]["path"])} for i in plan["install_inputs"]]
                if complete else [], "gaps": gaps}
    args.write_manifest(manifest)
    print(f"{args.manifest}: {manifest['status']}, {sum(r['state'] == 'ACQUIRED' for r in results)} of {len(results)} archives "
          "verified in the cache; nothing was installed")


# ---------------------------------------------------------------- install-new-modlist
# Installs the verified archives of a COMPLETE acquisition manifest into NEW plan-scoped mod folders and a NEW disposable
# trial profile of one explicitly named MO2 instance: docs/NEW-MODLIST-INSTALL.md. It never replaces or adopts an existing mod
# folder or profile, never copies or touches saves, runs no generator and never launches MO2 or the game.

NI_RECEIPT = "modops.new-modlist-install.v1"
NI_JOURNAL = "modops.new-modlist-install-journal.v1"
NI_LOCK = ".install-new-modlist.lock"
NI_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 ._-]{0,38}[A-Za-z0-9])?")
NI_ATTEMPT = re.compile(r"attempt-\d{8}T\d{6}Z-[0-9a-f]{8}")
NI_INI_NAMES = {"skyrim.ini": "Skyrim.ini", "skyrimprefs.ini": "SkyrimPrefs.ini", "skyrimcustom.ini": "SkyrimCustom.ini"}
NI_INI_LIMIT = 1 << 20
NI_XML_LIMIT = 4 << 20
NI_JOURNAL_LIMIT = 256 << 20
NI_LISTING_LIMIT = 64 << 20
NI_PATH_MAX = 259  # MAX_PATH without its terminator: MO2's virtual file system and the game open plain Win32 paths
NI_LIST_HEADER = "# This file was automatically generated by Mod Organizer."
NI_SETTINGS = b"[General]\r\nLocalSaves=true\r\nLocalSettings=true\r\nAutomaticArchiveInvalidation=false\r\n"
NI_7Z_TYPES = {".7z": ("7z",), ".rar": ("Rar", "Rar5")}
NI_WIN_ATTRS = set("RHSDANTsCI")  # 7-Zip's attribute letters without 8 (volume), d (device), L (reparse point), O, E, V
NI_ORIGINS = ("cache", "local", "https", "github-release", "nexus")
NI_ITEM_KEYS = {"id", "name", "version", "file_name", "sha256", "hash_trust", "route", "state", "status", "code", "origin", "bytes",
                "path", "detail"}
NI_MANIFEST_KEYS = {"schema", "status", "plan", "inputs", "acquirer", "catalogue", "cache", "items", "install_inputs", "gaps"}


class _NiForeign(Exception):
    """A path that is not provably this installation's own bytes: it is kept, never removed or adopted."""


def ni_fail(code: str, msg: str, status: str = "FAIL"):
    raise ModopsError(code, msg, status)


def ni_now_stamp() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")


def ni_file_id(path) -> list:
    st = os.lstat(win_long(path))
    return [st.st_dev, st.st_ino]


def ni_plain_dir(path: Path, what: str, code: str = "INSTALL_TARGET_INVALID") -> bool:
    """True for an existing plain folder, False when absent; a link, reparse point or file there refuses the run."""
    try:
        st = os.lstat(win_long(path))
    except FileNotFoundError:
        return False
    except OSError as exc:
        ni_fail(code, f"{what} cannot be inspected ({exc.strerror or type(exc).__name__})")
    if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
        ni_fail(code, f"{what} is a link, a reparse point or not a folder; nothing is written there")
    return True


def ni_lookup(path: Path) -> str:
    """'absent' only when lstat raises FileNotFoundError, 'present' when it succeeds, otherwise 'unknown'. os.path.lexists()
    is also False on access errors, which would read an entry that cannot be inspected as absent."""
    try:
        os.lstat(win_long(path))
    except FileNotFoundError:
        return "absent"
    except OSError:
        return "unknown"
    return "present"


def ni_member(name, where: str) -> tuple:
    """The parts of one archive or installer path, refused when it could leave its folder or alias another name on Windows:
    absolute, drive, '..', '.', empty parts, a colon (stream), reserved device names, trailing dots or spaces, control
    characters or wildcard characters."""
    if not isinstance(name, str) or not name or len(name) > 1024:
        ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: an empty or overlong path")
    text = name.replace("\\", "/")
    if text.startswith("/") or re.match(r"[A-Za-z]:", text):
        ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: {name[:120]!r} is an absolute path")
    parts = text[:-1].split("/") if text.endswith("/") else text.split("/")
    for part in parts:
        if (part in ("", ".", "..") or len(part) > 255 or re.search(r'[<>:"|?*\x00-\x1f\x7f]', part) or part[-1] in ". "
                or NEW_PLAN_RESERVED.fullmatch(part) or re.fullmatch(r"(?i)(conin\$|conout\$|clock\$) *(\..*)?", part)):
            ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: {name[:120]!r} leaves its folder or is not a plain Windows path")
        if re.search(r"~\d", part):  # an 8.3 short name can alias another entry's long name on NTFS
            ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: {name[:120]!r} looks like a Windows short name (~digit), which can alias "
                    "another file")
    return tuple(parts)


def ni_key(parts) -> str:
    return "/".join(name_key(p) for p in parts)


def ni_layout(entries, where: str):
    """Refuse two entries that Windows would store under one name (case, a file where another entry needs a folder)."""
    files, dirs = {}, set()
    for parts, is_dir in entries:
        for i in range(1, len(parts)):
            dirs.add(ni_key(parts[:i]))
        key = ni_key(parts)
        if is_dir:
            dirs.add(key)
        elif key in files:
            ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: {'/'.join(parts)[:120]!r} and {files[key][:120]!r} are one name on Windows")
        else:
            files[key] = "/".join(parts)
    clash = sorted(set(files) & dirs)
    if clash:
        ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: {files[clash[0]][:120]!r} is both a file and a folder")


def ni_limits(total: int, count: int, size: int, lim, where: str, work: Path, copies: int = 2, what: str = "unpacked"):
    """copies=2 before unpacking (the unpacked tree and its staged copy); copies=1 before staging the installer's mapping,
    which can place one unpacked file at many destinations."""
    if count > lim.max_files:
        ni_fail("INSTALL_ARCHIVE_LIMIT", f"{where}: {count} {'entries' if copies == 2 else 'files ' + what}, more than --max-files "
                f"{lim.max_files}")
    if total > lim.max_bytes:
        ni_fail("INSTALL_ARCHIVE_LIMIT", f"{where}: {total} bytes {what}, more than --max-extract-mib allows")
    if total > max(size, 1) * lim.max_ratio:
        ni_fail("INSTALL_ARCHIVE_LIMIT", f"{where}: {total} bytes {what} from {size}, beyond --max-ratio {lim.max_ratio}")
    if shutil.disk_usage(win_long(work)).free - lim.reserve < copies * total:
        ni_fail("INSTALL_DISK_SPACE", f"{where}: writing {total} bytes {what}" + (" twice" if copies == 2 else "")
                + " would leave less than the --min-free-mib reserve free")


def ni_create(path: Path):
    """A new file opened for writing; never opens or replaces an existing one."""
    fd = os.open(win_long(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o644)
    return os.fdopen(fd, "wb")


def ni_mkdirs(root: Path, parts, made: set):
    """Create the folders of parts under root, each new unless this run made it."""
    cur = root
    for i, part in enumerate(parts):
        cur = cur / part
        key = ni_key(parts[:i + 1])
        if key not in made:
            os.mkdir(win_long(cur))
            made.add(key)
    return cur


def ni_extract_zip(archive: Path, dest: Path, lim, where: str, work: Path):
    """Extract a zip with Python's zipfile after checking every entry: no link, device or encrypted entry, no unsafe or
    colliding path, entry count, unpacked size and ratio within limits. Files are created new and their bytes counted."""
    import zipfile
    try:
        with zipfile.ZipFile(archive) as z:
            infos = z.infolist()
            entries, total = [], 0
            for info in infos:
                mode = info.external_attr >> 16
                if info.flag_bits & 0x1:
                    ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: {info.filename[:120]!r} is encrypted")
                if stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR) or (info.external_attr & 0x440):
                    ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: {info.filename[:120]!r} is a link, device or reparse entry")
                parts = ni_member(info.filename, where)
                entries.append((parts, info.is_dir()))
                total += 0 if info.is_dir() else info.file_size
            ni_limits(total, len(infos), archive.stat().st_size, lim, where, work)
            ni_layout(entries, where)
            made, written = set(), 0
            for info, (parts, is_dir) in zip(infos, entries):
                if is_dir:
                    ni_mkdirs(dest, parts, made)
                    continue
                ni_mkdirs(dest, parts[:-1], made)
                size = 0
                with z.open(info) as src, ni_create(dest.joinpath(*parts)) as out:
                    while block := src.read(ACQ_BLOCK):
                        size += len(block)
                        written += len(block)
                        if size > info.file_size or written > lim.max_bytes:
                            ni_fail("INSTALL_ARCHIVE_LIMIT", f"{where}: {info.filename[:120]!r} unpacks beyond its declared size")
                        out.write(block)
                if size != info.file_size:
                    ni_fail("INSTALL_ARCHIVE_INVALID", f"{where}: {info.filename[:120]!r} unpacked to {size} of {info.file_size} bytes")
    except ModopsError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, RuntimeError, EOFError, zlib.error, ValueError,
            OverflowError) as exc:
        ni_fail("INSTALL_ARCHIVE_INVALID", f"{where}: not a readable zip archive ({type(exc).__name__}: {str(exc)[:200]})")


def newinstall_native(argv: list, timeout: float, cwd: Path) -> tuple[int, bytes]:
    """7-Zip in a kill-on-close job with a hard deadline (run_cli): the whole process tree ends when the run stops, times
    out or finishes, and a tree that cannot be proven gone is an error. Tests replace this function."""
    env = {"SystemRoot": os.environ.get("SystemRoot", ""), "TEMP": str(cwd), "TMP": str(cwd)}
    return run_cli("INSTALL_NATIVE", argv, b"", str(cwd), env, timeout, limit=NI_LISTING_LIMIT)


def ni_7z_attributes(value: str) -> bool:
    """(is a folder) for 7-Zip's Attributes text; anything but plain Windows letters and a plain Unix file or folder mode
    (a link, device, reparse point or an unknown form) refuses the entry."""
    tokens = value.split()
    win, unix = "", ""
    if tokens and all(c in NI_WIN_ATTRS for c in tokens[0]) and not re.fullmatch(r"[-dlcbps][-rwxsStT]{9}", tokens[0]):
        win, tokens = tokens[0], tokens[1:]
    if tokens:
        unix, tokens = tokens[0], tokens[1:]
        if not re.fullmatch(r"[-d][-rwxsStT]{9}", unix):
            raise ValueError(f"attributes {value!r}")
    if tokens:
        raise ValueError(f"attributes {value!r}")
    return "D" in win or unix.startswith("d")


def ni_7z_listing(text: str, suffix: str, where: str) -> tuple[str, list]:
    """(archive type, [(parts, size or None for a folder)]) from `7z l -slt`. Links, streams, encrypted, split or anti
    entries and anything this reader does not recognise refuse the archive."""
    lines = text.replace("\r\n", "\n").split("\n")
    try:
        head = lines.index("--")
        sep = lines.index("----------", head)
    except ValueError:
        ni_fail("INSTALL_ARCHIVE_INVALID", f"{where}: 7-Zip gave no archive listing")
    info = dict(l.split(" = ", 1) for l in lines[head + 1:sep] if " = " in l)
    kind = info.get("Type", "")
    if kind not in NI_7Z_TYPES[suffix]:
        ni_fail("INSTALL_ARCHIVE_INVALID", f"{where}: 7-Zip reads it as {kind or 'no known type'}, not {'/'.join(NI_7Z_TYPES[suffix])}")
    blocks, cur = [], {}
    for line in lines[sep + 1:]:
        if not line:
            if cur:
                blocks.append(cur)
            cur = {}
            continue
        if " = " not in line:
            ni_fail("INSTALL_ARCHIVE_INVALID", f"{where}: unexpected listing line {line[:120]!r}")
        key, value = line.split(" = ", 1)
        if key in cur:
            ni_fail("INSTALL_ARCHIVE_INVALID", f"{where}: listing repeats {key!r} in one entry")
        cur[key] = value
    if cur:
        blocks.append(cur)
    out = []
    for b in blocks:
        path = b.get("Path")
        if path is None:
            ni_fail("INSTALL_ARCHIVE_INVALID", f"{where}: a listed entry has no path")
        for key in ("Symbolic Link", "Hard Link", "Link"):
            if b.get(key):
                ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: {path[:120]!r} is a link")
        for key in ("Encrypted", "Alternate Stream", "Split Before", "Split After", "Anti"):
            if b.get(key) == "+":
                ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: {path[:120]!r} is {key.lower()}")
        try:
            is_dir = ni_7z_attributes(b.get("Attributes", "")) or b.get("Folder") == "+"
        except ValueError:
            ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: {path[:120]!r} has attributes this installer does not accept "
                    f"({b.get('Attributes', '')[:40]!r}: a link, device, reparse point or unknown form)")
        size = b.get("Size", "")
        if not is_dir and not re.fullmatch(r"\d{1,19}", size):
            ni_fail("INSTALL_ARCHIVE_INVALID", f"{where}: {path[:120]!r} has no size")
        out.append((ni_member(path, where), None if is_dir else int(size)))
    return kind, out


def ni_extract_7z(archive: Path, dest: Path, lim, where: str, work: Path):
    """List the archive with 7-Zip and check every entry first, then extract it into a new empty folder with the checked
    archive type; both runs are bounded (--deadline-s) and their process trees cleaned. The extracted tree must then be
    exactly the listed files with the listed sizes: links, reparse points, hard links or anything unlisted refuse it."""
    suffix = archive.suffix.lower()
    base = [str(ensure_seven_zip())]
    code, out = newinstall_native(base + ["l", "-slt", "-sccUTF-8"] + (["-t7z"] if suffix == ".7z" else []) + ["--", str(archive)],
                                  lim.deadline, work)
    if code != 0:
        ni_fail("INSTALL_ARCHIVE_INVALID", f"{where}: 7-Zip could not list it (exit {code})")
    try:
        text = out.decode("utf-8")
    except UnicodeDecodeError:
        ni_fail("INSTALL_ARCHIVE_INVALID", f"{where}: the 7-Zip listing is not UTF-8")
    kind, entries = ni_7z_listing(text, suffix, where)
    ni_limits(sum(s or 0 for _, s in entries), len(entries), archive.stat().st_size, lim, where, work)
    ni_layout([(p, s is None) for p, s in entries], where)
    os.mkdir(win_long(dest))
    code, _ = newinstall_native(base + ["x", "-y", "-bd", "-sccUTF-8", "-sns-", "-snl-", f"-t{kind}", f"-o{dest}", "--", str(archive)],
                                lim.deadline, work)
    if code != 0:
        ni_fail("INSTALL_EXTRACT_FAILED", f"{where}: 7-Zip extraction failed (exit {code})")
    try:
        actual = ni_inventory(dest, hashes=False)
    except _NiForeign as exc:
        ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: the extracted tree {exc}")
    listed = {ni_key(p): s for p, s in entries if s is not None}
    got = {ni_key(tuple(rel.split("/"))): size for rel, (size, _) in actual["files"].items()}
    if got != listed:
        extra = sorted(set(got) - set(listed))[:3]
        ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: the extracted files differ from the checked listing"
                + (f" (unlisted: {extra})" if extra else " (a size or a listed file differs)"))


def ni_inventory(root: Path, hashes: bool = True) -> dict:
    """{"files": {rel: [bytes, sha256]}, "dirs": [rel]} of a tree, never following anything: a link, reparse point, hard
    link, device or other special entry raises _NiForeign, as does an unreadable folder or file (its ownership is unproven)."""
    base = win_long(root)
    files, dirs = {}, []
    stack = [("", base)]
    while stack:
        rel, path = stack.pop()
        try:
            with os.scandir(path) as it:
                children = sorted(it, key=lambda e: e.name)
        except OSError as exc:
            raise _NiForeign(f"has a folder that cannot be listed ({rel or '.'}: {exc.strerror or type(exc).__name__})") from None
        for e in children:
            sub = f"{rel}/{e.name}" if rel else e.name
            try:
                st = os.lstat(e.path)
            except OSError as exc:
                raise _NiForeign(f"has an entry that cannot be inspected ({sub})") from None
            if _acq_is_link(st):
                raise _NiForeign(f"has a link or reparse point ({sub})")
            if stat.S_ISDIR(st.st_mode):
                dirs.append(sub)
                stack.append((sub, e.path))
            elif stat.S_ISREG(st.st_mode):
                if st.st_nlink != 1:
                    raise _NiForeign(f"has a file with another name elsewhere ({sub})")
                try:
                    files[sub] = [st.st_size, sha256_file(Path(e.path)) if hashes else None]
                except OSError as exc:
                    raise _NiForeign(f"has a file that cannot be read ({sub}: {exc.strerror or type(exc).__name__})") from None
            else:
                raise _NiForeign(f"has a special entry ({sub})")
    return {"files": dict(sorted(files.items())), "dirs": sorted(dirs)}


def ni_inventory_sha(inv: dict) -> str:
    return hashlib.sha256(json.dumps(inv, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def ni_owned(path: Path, dir_id, inv: dict) -> str | None:
    """None when path is exactly what this installation published there (the same folder object, the same files and bytes,
    nothing more); otherwise why it is not."""
    try:
        st = os.lstat(win_long(path))
    except FileNotFoundError:
        return "it is absent"
    except OSError as exc:
        return f"it cannot be inspected ({exc.strerror or type(exc).__name__})"
    if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
        return "it is a link, a reparse point or not a folder"
    if [st.st_dev, st.st_ino] != list(dir_id):
        return "it is another folder than the one published"
    try:
        now = ni_inventory(path)
    except _NiForeign as exc:
        return str(exc)
    if now != inv:
        return "its files differ from the published files"
    return None


def ni_remove_owned(path: Path, inv: dict | None = None) -> str | None:
    """Delete a folder this installation made (read-only files included); None when gone. A tree with a link, reparse point,
    hard link or (with inv) other content than inv is kept and the reason returned."""
    try:
        now = ni_inventory(path)
    except _NiForeign as exc:
        return str(exc)
    if inv is not None and now != inv:
        return "its files differ from what this installation made"
    try:
        remove_tree(win_long(path))
    except OSError as exc:
        return f"it could not be deleted ({exc.strerror or type(exc).__name__})"
    return None if ni_lookup(path) == "absent" else "it could not be deleted"


def ni_copy(src: Path, dest: Path) -> list:
    """Copy one file to a new file; [bytes, sha256] of what was written."""
    h, size = hashlib.sha256(), 0
    with open(win_long(src), "rb") as fh, ni_create(dest) as out:
        while block := fh.read(ACQ_BLOCK):
            h.update(block)
            size += len(block)
            out.write(block)
    return [size, h.hexdigest()]


def ni_walk_files(root: Path) -> list:
    """[(parts, path)] of every file under a checked, link-free tree, sorted."""
    inv = ni_inventory(root, hashes=False)
    return [(tuple(rel.split("/")), root.joinpath(*rel.split("/"))) for rel in inv["files"]]


def ni_fomod_base(x: Path) -> Path | None:
    """The one folder holding fomod/ModuleConfig.xml, None without any; two at the shallowest depth are ambiguous."""
    found = [parts[:-2] for parts, _ in ni_walk_files(x)
             if len(parts) >= 2 and parts[-2].lower() == "fomod" and parts[-1].lower() == "moduleconfig.xml"]
    if not found:
        return None
    depth = min(len(p) for p in found)
    top = sorted({p for p in found if len(p) == depth})
    if len(top) > 1:
        ni_fail("INSTALL_LAYOUT_AMBIGUOUS", f"the archive has {len(top)} FOMOD installers at the same depth")
    return x.joinpath(*top[0])


def ni_data_root(x: Path) -> Path:
    """The shallowest folder that looks like a Data folder (a known Data subfolder or a plugin or archive at its top), the
    archive root when none does; two such folders at the same depth are ambiguous, never a guess."""
    level = [x]
    while level:
        hits, nxt = [], []
        for d in level:
            with os.scandir(win_long(d)) as it:
                children = sorted(it, key=lambda e: e.name)
            if any(c.is_dir(follow_symlinks=False) and c.name.lower() in DATA_MARKERS for c in children) or any(
                    c.is_file(follow_symlinks=False) and Path(c.name).suffix.lower() in PLUGIN_EXT for c in children):
                hits.append(d)
            nxt += [d / c.name for c in children if c.is_dir(follow_symlinks=False)]
        if len(hits) > 1:
            ni_fail("INSTALL_LAYOUT_AMBIGUOUS", "the archive has several folders that look like a Data folder at the same depth: "
                    + ", ".join(h.relative_to(x).as_posix() for h in hits[:4]))
        if hits:
            return hits[0]
        level = nxt
    return x


def ni_fomod(base: Path, answers: list, runtime: str) -> list:
    """[(dest parts, source path)] a FOMOD installer places, using exactly the plan's answers (fomod_plan strict mode).
    DTDs, alwaysInstall/installIfUsable files, an installer whose step order is not the document order, duplicate group
    labels, and two different files of the highest priority for one destination are refused."""
    cfg = find_ci(base, "fomod/ModuleConfig.xml")
    if cfg is None or os.lstat(win_long(cfg)).st_size > NI_XML_LIMIT:
        ni_fail("INSTALL_FOMOD_INVALID", "fomod/ModuleConfig.xml is missing or larger than 4 MiB")
    data = Path(win_long(cfg)).read_bytes()
    if any(mark.encode(enc) in data for mark in ("<!DOCTYPE", "<!ENTITY") for enc in ("utf-8", "utf-16-le", "utf-16-be")):
        ni_fail("INSTALL_FOMOD_INVALID", "fomod/ModuleConfig.xml declares a DTD or entities")
    try:
        tree = ET.fromstring(data)
    except (ET.ParseError, ValueError) as exc:
        ni_fail("INSTALL_FOMOD_INVALID", f"fomod/ModuleConfig.xml is not readable XML ({str(exc)[:160]})")
    for el in tree.iter():
        for attr in ("alwaysInstall", "installIfUsable") if el.tag in ("file", "folder") else ():
            value = el.get(attr)
            flag = None if value is None else value.strip(" \t\r\n")  # xs:boolean: collapsed whitespace, true/1 or false/0
            if flag in ("true", "1"):
                ni_fail("INSTALL_FOMOD_UNMODELLED", "the installer has alwaysInstall or installIfUsable files, which this "
                        "installer does not model")
            if flag not in (None, "false", "0"):
                ni_fail("INSTALL_FOMOD_INVALID", f"installer {attr}={value[:40]!r} is not an XML Schema boolean")
    steps = tree.find("installSteps")
    names = [s.get("name", "") for s in tree.iter("installStep")]
    order = steps.get("order", "Ascending") if steps is not None else "Explicit"
    if order not in ("Explicit", "Ascending", "Descending") or (
            order != "Explicit" and names != sorted(names, key=str.casefold, reverse=order == "Descending")):
        ni_fail("INSTALL_FOMOD_UNMODELLED", f"the installer orders its steps {order!r} and not in document order")
    labels = [f"{s.get('name', '')} / {g.get('name', '')}" for s in tree.iter("installStep") for g in s.iter("group")]
    if len(set(labels)) != len(labels):
        ni_fail("INSTALL_FOMOD_UNMODELLED", "two installer groups share one 'Step / Group' label")
    try:
        plan = fomod_plan(base, [], {"strict": True, "recorded": list(answers), "runtime": runtime, "key": "the plan"})
    except ModopsError as exc:
        ni_fail("INSTALL_" + exc.code, str(exc))
    for pick in plan.picks:
        report().add("FOMOD_PICK", "info", pick["pick"], rule=pick["rule"])
    chosen = {}
    for order_no, ((kind, src, dst), prio) in enumerate(zip(plan[1], plan.priorities)):
        if not re.fullmatch(r"-?\d{1,9}", prio or ""):
            ni_fail("INSTALL_FOMOD_INVALID", f"installer priority {prio!r} is not a number")
        source = find_ci(base, "/".join(ni_member(src, "installer source")))
        if source is None:
            ni_fail("INSTALL_FOMOD_SOURCE_MISSING", f"the installer names {src!r}, which the archive does not have")
        dparts = ni_member(dst, "installer destination") if dst.strip("\\/. ") else ()
        if kind == "folder":
            if not source.is_dir():
                ni_fail("INSTALL_FOMOD_INVALID", f"installer folder {src!r} is a file")
            items = [(dparts + parts, path) for parts, path in ni_walk_files(source)]
        else:
            if not source.is_file():
                ni_fail("INSTALL_FOMOD_INVALID", f"installer file {src!r} is a folder")
            items = [(dparts or (source.name,), source)]
        for parts, path in items:
            chosen.setdefault(ni_key(parts), []).append((int(prio), order_no, parts, path))
    out = []
    for key, options in sorted(chosen.items()):
        top = max(p for p, _, _, _ in options)
        best = [o for o in options if o[0] == top]
        if len({sha256_file(Path(win_long(o[3]))) for o in best}) > 1:
            ni_fail("INSTALL_FOMOD_OVERLAP", f"two different installer files of priority {top} go to {'/'.join(best[0][2])}")
        out.append((best[-1][2], best[-1][3]))
    return out


def ni_plugin(path: Path) -> dict:
    """{masters, esm, light} of one plugin's TES4 header; a malformed header refuses the install."""
    try:
        with open(win_long(path), "rb") as fh:
            head = fh.read(12)
        masters = plugin_masters(Path(win_long(path)))
        flags = struct.unpack_from("<I", head, 8)[0]
    except (ValueError, OSError, struct.error) as exc:
        ni_fail("INSTALL_PLUGIN_MALFORMED", f"{path.name}: {exc}")
    for m in masters:
        if not m or re.search(r'[<>:"/\\|?*\x00-\x1f]', m) or Path(m).suffix.lower() not in (".esp", ".esm", ".esl"):
            ni_fail("INSTALL_PLUGIN_MALFORMED", f"{path.name}: master {m[:80]!r} is not a plugin file name")
    low = path.suffix.lower()
    return {"masters": masters, "esm": bool(flags & 0x1) or low in (".esm", ".esl"), "light": bool(flags & 0x200) or low == ".esl"}


class _NiLimits:
    def __init__(self, args):
        self.max_bytes, self.max_files, self.max_ratio = args.max_extract_mib << 20, args.max_files, args.max_ratio
        self.deadline, self.reserve = args.deadline_s, args.min_free_mib << 20


def ni_stage(item: dict, cand: dict, sel: dict, archive: Path, work: Path, n: int, lim, runtime: str, install_id: str) -> dict:
    """Extract one verified archive under work, build its new mod folder in work/stage-<n> exactly as the plan says (FOMOD
    answers or the one Data root), add meta.ini, and check paths, SKSE DLLs and plugin headers. Returns its record."""
    where = item["archive"]
    x, stage = work / f"x{n}", work / f"s{n}"
    before = sha256_file(archive)
    if before != item["sha256"]:
        ni_fail("INSTALL_ARCHIVE_MISMATCH", f"{where} changed after it was verified; nothing of it is installed")
    if archive.suffix.lower() == ".zip":
        os.mkdir(win_long(x))
        ni_extract_zip(archive, x, lim, where, work)
    elif archive.suffix.lower() in NI_7Z_TYPES:
        ni_extract_7z(archive, x, lim, where, work)
    else:
        ni_fail("INSTALL_ARCHIVE_INVALID", f"{where}: not a .zip, .7z or .rar archive")
    if sha256_file(archive) != item["sha256"]:
        ni_fail("INSTALL_ARCHIVE_MISMATCH", f"{where} changed while it was unpacked; nothing of it is installed")
    try:
        ni_inventory(x, hashes=False)
    except _NiForeign as exc:
        ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{where}: the unpacked tree {exc}")
    base = ni_fomod_base(x)
    if item["fomod"] == "none":
        if base is not None:
            ni_fail("INSTALL_FOMOD_MISMATCH", f"{where} has a FOMOD installer, but the plan says fomod none")
        root = ni_data_root(x)
        placed = [(parts, path) for parts, path in ni_walk_files(root)]
    elif item["fomod"] == "answers":
        if base is None:
            ni_fail("INSTALL_FOMOD_MISMATCH", f"{where} has no FOMOD installer, but the plan records answers for one")
        placed = ni_fomod(base, item["choose"], runtime)
    else:
        ni_fail("INSTALL_FOMOD_MISMATCH", f"{where}: FOMOD status {item['fomod']!r} is not installable")
    if not placed:
        ni_fail("INSTALL_EMPTY", f"{where}: the plan's choices install no file")
    ni_layout([(parts, False) for parts, _ in placed], where)
    if any(len(parts) == 1 and parts[0].lower() == "meta.ini" for parts, _ in placed):
        ni_fail("INSTALL_LAYOUT_CONFLICT", f"{where} places its own meta.ini at the mod root, where MO2 keeps the mod's record")
    try:  # the expanded mapping, bounded before any byte is copied: one source can map to many destinations
        need = sum(os.lstat(win_long(src)).st_size for _, src in placed)
    except OSError as exc:
        ni_fail("INSTALL_STAGE_INVALID", f"{where}: an unpacked file cannot be inspected ({exc.strerror or type(exc).__name__})")
    ni_limits(need, len(placed) + 1, archive.stat().st_size, lim, where, work, copies=1, what="to stage")
    os.mkdir(win_long(stage))
    made, files = set(), {}
    for parts, src in placed:
        ni_mkdirs(stage, parts[:-1], made)
        files["/".join(parts)] = ni_copy(src, stage.joinpath(*parts))
    meta = (f"[General]\r\ngameName=SkyrimSE\r\nmodid=0\r\nversion={cand['version']}\r\ninstallationFile={item['archive']}\r\n"
            f"comments=installed by tools/modops.py install-new-modlist {install_id}\r\narchiveSha256={item['sha256']}\r\n"
            f"[modops]\r\nnewModlistInstall={install_id}\r\ncandidate={item['id']}\r\n").encode("utf-8")
    with ni_create(stage / "meta.ini") as fh:
        fh.write(meta)
    files["meta.ini"] = [len(meta), hashlib.sha256(meta).hexdigest()]
    ni_remove_owned(x)
    try:
        inv = ni_inventory(stage)
    except _NiForeign as exc:
        ni_fail("INSTALL_STAGE_INVALID", f"{where}: the staged folder {exc}")
    if inv["files"] != dict(sorted(files.items())):
        ni_fail("INSTALL_STAGE_INVALID", f"{where}: the staged files differ from what was copied")
    plugins, skse = ni_facts(stage, files, where)
    if bool(skse) != cand["skse"]["plugins"]:
        ni_fail("INSTALL_SKSE_MISMATCH", f"{where}: the candidate says skse.plugins {cand['skse']['plugins']}, but the installed "
                f"files have {len(skse)} SKSE plugin DLLs")
    light = sum(p["light"] for p in plugins if p["name"].casefold() not in {b.casefold() for b in BASE_MASTERS})
    full = sum(not p["light"] for p in plugins if p["name"].casefold() not in {b.casefold() for b in BASE_MASTERS})
    res = sel["resources"]
    declared = (res["full_plugins"], res["light_plugins"])
    if (full, light) != declared and (res["basis"] == "measured" or full > declared[0] or light > declared[1]):
        ni_fail("INSTALL_PLUGIN_COUNT", f"{where}: {full} full and {light} light plugins, the plan declares {declared[0]} and "
                f"{declared[1]} ({res['basis']})")
    return {"id": item["id"], "stage": stage, "inventory": inv, "plugins": plugins, "skse": skse, "placed": len(placed),
            "dir_id": ni_file_id(stage)}


def ni_facts(root: Path, files, where: str) -> tuple[list, list]:
    """(root plugins with their header facts, SKSE plugin DLL verdicts) of a mod folder's files; a DLL that SKSE would refuse
    and a malformed plugin header refuse the install."""
    skse = []
    for rel in sorted(rel for rel in files if re.fullmatch(r"(?i)skse/plugins/[^/]+\.dll", rel)):
        try:
            info = skse_plugin_info(Path(win_long(root.joinpath(*rel.split("/")))))
        except (ValueError, struct.error, IndexError, OverflowError, OSError) as exc:
            info = {"verdict": "NOT_A_PLUGIN", "detail": f"unreadable ({type(exc).__name__})"}
        if info["verdict"] in ("REJECT", "LEGACY_SE_ONLY"):
            ni_fail("INSTALL_SKSE_REJECT", f"{where}: SKSE would refuse {rel} ({info.get('detail') or 'legacy SE-only plugin'})")
        skse.append({"file": rel, "verdict": info["verdict"], "detail": info.get("detail", "")})
    plugins = []
    for rel in sorted(r for r in files if "/" not in r and Path(r).suffix.lower() in (".esp", ".esm", ".esl")):
        plugins.append({"name": rel} | ni_plugin(root / rel))
    return plugins, skse


def ni_load_order(staged: list, plan: dict) -> list:
    """Plugins in a load order that the game keeps: master-flagged plugins first, every master before its dependents, then
    install order. Missing, undeclared, cyclic or out-of-class masters refuse the install."""
    after = {i["id"]: set(i["after"]) for i in plan["install_inputs"]}
    closure = {}
    for cid in plan["install_order"]:
        seen, todo = set(), list(after[cid])
        while todo:
            d = todo.pop()
            if d not in seen:
                seen.add(d)
                todo += after.get(d, ())
        closure[cid] = seen
    base = {name_key(b) for b in BASE_MASTERS}
    by_key, rows = {}, []
    for index, s in enumerate(staged):
        for p in s["plugins"]:
            key = name_key(p["name"])
            if key in base:  # it would replace the game's own master for every plugin: not modelled here, never skipped
                ni_fail("INSTALL_BASE_MASTER_OVERRIDE", f"{s['id']} ships {p['name']}, which would replace the base game master "
                        "of that name; this installer does not install base master replacements")
            if key in by_key:
                ni_fail("INSTALL_PLUGIN_COLLISION", f"{p['name']} is installed by both {by_key[key]['cid']} and {s['id']}")
            by_key[key] = {"name": p["name"], "cid": s["id"], "index": index, "esm": p["esm"], "masters": p["masters"]}
            rows.append(by_key[key])
    edges = {r["name"]: set() for r in rows}
    for r in rows:
        for m in r["masters"]:
            mk = name_key(m)
            if mk in base:
                continue
            prov = by_key.get(mk)
            if prov is None:
                ni_fail("INSTALL_MISSING_MASTER", f"{r['name']} ({r['cid']}) needs master {m}, which no installed plugin or base game "
                        "master provides")
            if prov["cid"] != r["cid"] and prov["cid"] not in closure[r["cid"]]:
                ni_fail("INSTALL_MASTER_UNDECLARED", f"{r['name']} ({r['cid']}) needs {m} from {prov['cid']}, which is not among "
                        "its plan dependencies")
            if r["esm"] and not prov["esm"]:
                ni_fail("INSTALL_MASTER_ORDER", f"{r['name']} is master-flagged but needs the non-master {m}, which the game "
                        "loads after it")
            edges[r["name"]].add(prov["name"])
    order, placed = [], set()
    remaining = sorted(rows, key=lambda r: (not r["esm"], r["index"], r["name"].casefold()))
    while remaining:
        ready = next((r for r in remaining if edges[r["name"]] <= placed), None)
        if ready is None:
            ni_fail("INSTALL_MASTER_CYCLE", "plugins need each other as masters: " + ", ".join(r["name"] for r in remaining[:6]))
        order.append(ready["name"])
        placed.add(ready["name"])
        remaining.remove(ready)
    return order


def ni_profile_files(folders: list, load_order: list, ini: list) -> dict:
    """{file name: bytes} of the new trial profile: MO2 lists (highest priority first), local saves and local settings,
    and the explicitly approved INI files."""
    nl = "\r\n"
    out = {"modlist.txt": (nl.join([NI_LIST_HEADER] + ["+" + f for f in reversed(folders)]) + nl).encode("utf-8"),
           "plugins.txt": (nl.join([NI_LIST_HEADER] + ["*" + p for p in load_order]) + nl).encode("utf-8"),
           "loadorder.txt": (nl.join([NI_LIST_HEADER] + list(BASE_MASTERS) + load_order) + nl).encode("utf-8"),
           "settings.ini": NI_SETTINGS}
    for entry in ini:
        out[entry["name"]] = entry["data"]
    return out


def ni_ini_files(paths) -> list:
    """The explicitly approved profile INI files, sorted by name: only Skyrim.ini, SkyrimPrefs.ini and SkyrimCustom.ini,
    each a plain file of at most 1 MiB, each name once."""
    out, seen = [], set()
    for text in paths:
        path = Path(text)
        name = NI_INI_NAMES.get(path.name.lower())
        if name is None or name in seen:
            ni_fail("INSTALL_INI_INVALID", f"--ini-file {path.name}: only one each of Skyrim.ini, SkyrimPrefs.ini and "
                    "SkyrimCustom.ini can seed the trial profile")
        try:
            st = os.lstat(path)
            if _acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > NI_INI_LIMIT:
                raise ValueError
            data = path.read_bytes()
        except (OSError, ValueError):
            ni_fail("INSTALL_INI_INVALID", f"--ini-file {path.name} is not a plain file of at most 1 MiB with one name")
        if len(data) > NI_INI_LIMIT:
            ni_fail("INSTALL_INI_INVALID", f"--ini-file {path.name} is larger than 1 MiB")
        seen.add(name)
        out.append({"name": name, "source": path.name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "data": data})
        report().inputs[str(path)] = out[-1]["sha256"]
    return sorted(out, key=lambda e: e["name"])  # normalized: the receipt binds them in one order, whatever the argument order


def install_destinations(args):
    """Check every path of install-new-modlist before any input is read and before the report writer exists: argument
    ranges, the trial label, ordinary spellings in one namespace (the implicit MO2, game and saves roots included), and a
    --report that is none of the inputs, is outside the target MO2 instance, every configured or inferred MO2 instance, game
    folder, saves folder and acquisition cache, and is no link or hard-linked file."""
    for key, lo, hi in (("max_extract_mib", 1, 1 << 22), ("max_files", 1, 1_000_000), ("max_ratio", 1, 100_000),
                        ("deadline_s", 1, 86400), ("min_free_mib", 0, NEW_PLAN_MIB)):
        if not lo <= getattr(args, key) <= hi:
            ni_fail("INSTALL_ARGS_INVALID", f"--{key.replace('_', '-')} must be from {lo} to {hi}")
    if not NI_LABEL.fullmatch(args.trial) or NEW_PLAN_RESERVED.fullmatch(args.trial):
        ni_fail("INSTALL_ARGS_INVALID", "--trial must be 1 to 40 letters, digits, spaces, dots, dashes or underscores, starting "
                "and ending with a letter or digit")
    named = [(f"--{label.replace('_', '-')}", text) for label in ("report", "target_mo2", "plan", "candidates", "request",
                                                                  "hardware", "manifest") if (text := getattr(args, label, None))]
    named += [("--ini-file", text) for text in args.ini_file]
    roots = ni_named_roots(named)
    protected = ni_protected_roots(Path(args.target_mo2))
    try:  # the manifest's cache, read leniently here only to protect it; the strict read comes later
        man, _ = plan_input(args.manifest, "manifest")
        if isinstance(man, dict) and isinstance(man.get("cache"), dict) and isinstance(man["cache"].get("root"), str):
            if not _plan_path_spelling(man["cache"]["root"]):
                protected.append(("the acquisition cache", Path(man["cache"]["root"])))
    except ModopsError:
        pass
    inputs = [(f"--{label}", Path(getattr(args, label))) for label in ("plan", "candidates", "request", "hardware", "manifest")]
    inputs += [("--ini-file", Path(t)) for t in args.ini_file]
    ni_report_guard(args, "INSTALL", roots, protected, inputs)
    args.install_guarded = True


def ni_named_roots(named: list) -> set:
    """The namespaces of the given [(label, path text)] once every spelling is ordinary and all of them lie within
    local-drive namespaces or within one UNC share (an empty set outside Windows)."""
    for label, text in named:
        problem = _plan_path_spelling(str(text))
        if problem:
            ni_fail("PLAN_PATH_UNSUPPORTED", f"{label} {problem}; use an ordinary path")
    if os.name != "nt":
        return set()
    roots = {_plan_namespace_root(text) for _, text in named}
    if len(roots) > 1:
        ni_fail("PLAN_PATH_UNSUPPORTED", "all paths must resolve within local-drive namespaces or within one UNC share; "
                "cross-namespace aliases cannot be verified, so nothing is written")
    return roots


def ni_protected_roots(target: Path) -> list:
    """[(label, root)] that a new-list report never enters, the target MO2 instance first, then the implicit roots: the
    target's game folder, the configured MO2 instance and game, the game's saves and settings folder and the formal saves
    baseline folder."""
    protected = [("the target MO2 instance", target)]
    try:
        game = mo2_game_dir(target.resolve())
    except OSError:
        game = None
    if game:
        protected.append(("the target's game folder", game))
    if isinstance(DEFAULT_MO2, str) and DEFAULT_MO2:
        protected.append(("the configured MO2 instance", Path(DEFAULT_MO2)))
    if isinstance(GAME_DATA, str) and GAME_DATA:
        protected.append(("the configured game folder", Path(GAME_DATA).parent))
    protected.append(("the game's saves and settings folder", documents_dir() / "My Games" / "Skyrim Special Edition"))
    protected.append(("the formal saves baseline folder", FORMAL_BASELINE.parent))
    return protected


def ni_report_guard(args, prefix: str, roots: set, protected: list, inputs: list):
    """The report checks of install-new-modlist and audit-new-trial (error codes start with prefix), before any input is
    parsed and before the report writer exists. Every implicit root (protected after the target) must have an ordinary
    spelling, be inspectable and lie in the namespace of the given paths (roots). --report must be a .json file outside
    every protected root, by its normalized logical path, its resolved path and every logical ancestor resolved, and
    outside any folder whose supplied or resolved ancestry holds an acquisition cache marker, an MO2 instance or a game (a
    probe that cannot be inspected refuses it), none of the inputs, and no link or hard-linked file. Only then is
    args.write_report set."""
    for label, root in protected[1:]:
        problem = _plan_path_spelling(str(root))
        if problem:
            ni_fail("PLAN_PATH_UNSUPPORTED", f"{label} {problem}; its aliases cannot be verified, so nothing is written")
        presence = ni_lookup(root)
        if presence == "unknown":
            ni_fail(f"{prefix}_OUTPUT_UNSAFE", f"{label} cannot be inspected; its namespace cannot be verified")
        if os.name == "nt" and presence == "present" and _plan_namespace_root(root) not in roots:
            ni_fail("PLAN_PATH_UNSUPPORTED", f"{label} is in another namespace (local drive or UNC share) than the given paths; "
                    "cross-namespace aliases cannot be verified, so nothing is written")
    input_ids = {fid for _, p in inputs if (fid := _plan_file_id(p))}
    if not args.report:
        return
    rp = Path(args.report)
    if rp.suffix.lower() != ".json":
        ni_fail(f"{prefix}_OUTPUT_UNSAFE", "--report must name a .json file, so it can never replace an archive, plugin or INI")
    # Every spelling of the report and of its logical ancestors, each as written (normalized) and resolved: a junction
    # or an alias (8.3 short name) below a protected root must not remove that root's boundary, marker or not.
    logical = Path(os.path.abspath(rp))
    try:
        spellings = {_acq_key(rp), os.path.normcase(str(logical))}
        for anc in logical.parents:
            spellings |= {_acq_key(anc), os.path.normcase(str(anc))}
        bounds = [(label, {_acq_key(root), os.path.normcase(os.path.abspath(root))}) for label, root in protected]
        resolved_parents = [anc.resolve() for anc in logical.parents]
    except (OSError, RuntimeError, ValueError):
        ni_fail(f"{prefix}_OUTPUT_UNSAFE", "--report or a protected root cannot be resolved; no report is written")
    for label, keys in bounds:
        if any(s == k or s.startswith(k.rstrip("\\/") + os.sep) for s in spellings for k in keys):
            ni_fail(f"{prefix}_OUTPUT_IN_TARGET", f"--report must not be inside {label}; nothing is written there")
    # Keep the supplied ancestry too: resolving a junction out of an instance must not remove that instance's boundary.
    ni_protected_ancestry_guard(dict.fromkeys((*rp.absolute().parents, *rp.resolve().parents, *resolved_parents)),
                                prefix, "--report")
    for label, path in inputs:
        if _plan_path_key(rp) == _plan_path_key(path):
            ni_fail(f"{prefix}_OUTPUT_UNSAFE", f"--report is the same file as {label}")
    problem = _plan_dest_problem(rp, input_ids)
    if problem:
        ni_fail(f"{prefix}_OUTPUT_UNSAFE", f"--report {rp.name} {problem}")
    args.write_report = lambda data: plan_write(rp, plan_json_bytes(data), input_ids)


def ni_protected_ancestry_guard(ancestors, prefix: str, label: str) -> None:
    """Shared protected-root ancestry predicate for report and materializer output paths; probes never follow links."""
    def probe(path, directory=False):
        try:
            st = os.lstat(win_long(path))
        except FileNotFoundError:
            return False
        except OSError:
            ni_fail(f"{prefix}_OUTPUT_UNSAFE", f"{label} ancestry cannot be inspected")
        return (stat.S_ISDIR(st.st_mode) or _acq_is_link(st)) if directory else True
    for ancestor in ancestors:
        if probe(ancestor / ACQ_CACHE_MARKER):
            detail = "--report must not be inside an acquisition cache" if label == "--report" else f"{label} is inside an acquisition cache"
            ni_fail(f"{prefix}_OUTPUT_UNSAFE", detail)
        ini = probe(ancestor / "ModOrganizer.ini")
        mods, profiles = probe(ancestor / "mods", True), probe(ancestor / "profiles", True)
        if ini or (mods and profiles):
            detail = (f"--report must not be inside an MO2 instance ({ancestor.name})" if label == "--report"
                      else f"{label} is inside an MO2-like folder ({ancestor.name})")
            ni_fail(f"{prefix}_OUTPUT_IN_TARGET", detail)
        if probe(ancestor / "SkyrimSE.exe"):
            detail = "--report must not be inside a game folder" if label == "--report" else f"{label} is inside a game folder"
            ni_fail(f"{prefix}_OUTPUT_IN_TARGET", detail)


class _NiContext:
    """Everything one run verified before its first write."""


def ni_names(plan: dict, cands: dict, install_id: str, label: str) -> tuple[dict, str]:
    """({candidate id: new mod folder}, new profile folder): plan-scoped names no earlier run of another plan or trial uses."""
    folders = {cid: check_mod_name(f"{cands[cid]['name']} -nm-{install_id}") for cid in plan["install_order"]}
    return folders, check_mod_name(f"{label} -nm-{install_id}")


def ni_read_json(path: Path, label: str, limit: int) -> tuple[object, str]:
    try:
        st = os.lstat(win_long(path))
        if _acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_size > limit:
            raise ValueError
        raw = Path(win_long(path)).read_bytes()
        return json.loads(raw.decode("utf-8")), hashlib.sha256(raw).hexdigest()
    except (OSError, ValueError, RecursionError):
        ni_fail("INSTALL_STATE_INVALID", f"{label} is not a readable JSON file of this installer; it is kept and nothing is "
                "changed", "ROLLBACK_FAILED")


def ni_valid_inventory(inv) -> bool:
    return (isinstance(inv, dict) and set(inv) == {"files", "dirs"} and isinstance(inv["files"], dict)
            and isinstance(inv["dirs"], list) and all(isinstance(d, str) for d in inv["dirs"])
            and all(isinstance(k, str) and isinstance(v, list) and len(v) == 2 and type(v[0]) is int
                    and isinstance(v[1], str) for k, v in inv["files"].items()))


def ni_read_journal(path: Path, install_id: str, attempt: str, names: dict) -> tuple[list, str]:
    """(events, sha256) of one attempt's journal, strictly: BEGIN first for this installation, known events, and PUBLISH
    only for this installation's computed folder names. A torn last line (a crash while writing) is dropped."""
    try:
        st = os.lstat(win_long(path))
    except FileNotFoundError:
        return [], None  # stopped before its journal existed, so before anything could be published
    try:
        if _acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_size > NI_JOURNAL_LIMIT:
            raise ValueError
        raw = Path(win_long(path)).read_bytes()
    except (OSError, ValueError):
        ni_fail("INSTALL_STATE_INVALID", f"{attempt}/journal.jsonl cannot be read; the attempt is kept and nothing is changed",
                "ROLLBACK_FAILED")
    lines = raw.split(b"\n")
    if lines and lines[-1] != b"":
        lines = lines[:-1]  # torn: written without its newline
    events = []
    for n, line in enumerate(l for l in lines if l):
        try:
            ev = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            ev = None
        ok = isinstance(ev, dict) and isinstance(ev.get("event"), str)
        if ok and n == 0:
            ok = (ev["event"] == "BEGIN" and ev.get("schema") == NI_JOURNAL and ev.get("install_id") == install_id
                  and ev.get("attempt") == attempt)
        elif ok and ev["event"] == "PUBLISH":
            ok = isinstance(ev.get("name"), str) and ((ev.get("kind") == "mod" and ev.get("name") in names["mods"]) or
                  (ev.get("kind") == "profile" and ev.get("name") == names["profile"])) and isinstance(ev.get("dir_id"), list) \
                and len(ev["dir_id"]) == 2 and all(type(v) is int for v in ev["dir_id"]) and ni_valid_inventory(ev.get("inventory"))
        elif ok and ev["event"] == "RECOVERED":
            ok = isinstance(ev.get("attempt"), str) and isinstance(ev.get("journal_sha256"), str)
        elif ok and ev["event"] in ("VERIFIED", "COMMITTED"):  # the digest binds the receipt: a SHA256 string, nothing else
            ok = isinstance(ev.get("receipt_sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", ev["receipt_sha256"]) is not None
        elif ok:
            ok = ev["event"] in ("PUBLISHED", "ROLLED_BACK", "ROLLBACK_FAILED")
        if not ok:
            ni_fail("INSTALL_STATE_INVALID", f"{attempt}/journal.jsonl line {n + 1} is not a journal event of this installation; "
                    "the attempt is kept and nothing is changed", "ROLLBACK_FAILED")
        events.append(ev)
    return events, hashlib.sha256(raw).hexdigest()


def ni_state(ctx) -> dict:
    """Read-only: the receipt and every attempt of this installation, which attempts are unresolved (no COMMITTED or
    ROLLED_BACK, not recovered by a later attempt), and for each computed destination that exists, whether this installation
    provably published exactly it. receipt_present is whether receipt.json exists at all, apart from its parsed value (a
    JSON null there is a present receipt, never an absent one); one that cannot be inspected or read refuses the run."""
    root = ctx.root
    out = {"receipt": None, "receipt_sha": None, "receipt_present": False, "attempts": {}, "unresolved": [], "unknown": [],
           "abandoned": []}
    if not ni_plain_dir(root, f"modops/new-installs/{ctx.install_id}", "INSTALL_STATE_INVALID"):
        return out
    names = {"mods": set(ctx.folders.values()), "profile": ctx.profile}
    try:
        with os.scandir(win_long(root)) as it:
            entries = sorted(e.name for e in it)
    except OSError as exc:
        ni_fail("INSTALL_STATE_INVALID", f"modops/new-installs/{ctx.install_id} cannot be listed ({exc.strerror or type(exc).__name__}); "
                "it is kept and nothing is changed", "ROLLBACK_FAILED")
    if ni_lookup(root / "receipt.json") != "absent":  # present, or it cannot be inspected: ni_read_json refuses the latter
        out["receipt_present"] = True
        out["receipt"], out["receipt_sha"] = ni_read_json(root / "receipt.json", "receipt.json", NI_JOURNAL_LIMIT)
    recovered = set()
    for name in entries:
        if name.casefold() == "receipt.json" and out["receipt_present"]:
            continue  # read above by its own name, whatever case the folder listing shows
        elif NI_ATTEMPT.fullmatch(name) and ni_plain_dir(root / name, name, "INSTALL_STATE_INVALID"):
            events, sha = ni_read_journal(root / name / "journal.jsonl", ctx.install_id, name, names)
            out["attempts"][name] = {"events": events, "sha": sha}
            recovered |= {(e.get("attempt"), e.get("journal_sha256")) for e in events if e["event"] == "RECOVERED"}
        else:
            out["unknown"].append(name)
    committed = out["receipt"].get("attempt") if isinstance(out["receipt"], dict) else None
    committed = committed if isinstance(committed, str) else None
    for name, a in out["attempts"].items():
        if not a["events"]:  # no BEGIN: nothing can have been published (PUBLISH is journaled before every move)
            out["abandoned"].append(name)
            continue
        last = a["events"][-1]["event"]
        if last in ("COMMITTED", "ROLLED_BACK") or (name, a["sha"]) in recovered or name == committed:
            continue
        out["unresolved"].append(name)
    return out


def ni_journal_claims(state: dict) -> dict:
    """{(kind, destination name): [(dir_id, inventory, attempt)]} this installation's unresolved attempts published. The
    kind is part of the key: a mod folder and the profile may share one name in their own namespaces."""
    claims = collections.defaultdict(list)
    for name in state["unresolved"]:
        for ev in state["attempts"][name]["events"]:
            if ev["event"] == "PUBLISH":
                claims[(ev["kind"], ev["name"])].append((ev["dir_id"], ev["inventory"], name))
    return claims


def ni_dest(ctx, kind: str, name: str) -> Path:
    return ctx.mo2 / ("mods" if kind == "mod" else "profiles") / name


def ni_label(kind: str, name: str) -> str:
    return f"{'mods' if kind == 'mod' else 'profiles'}/{name}"


def ni_valid_receipt(ctx, receipt) -> bool:
    try:
        mods = receipt["mods"]
        return (receipt["schema"] == NI_RECEIPT and receipt["install_id"] == ctx.install_id and receipt["stage"] == "install"
                and receipt["status"] == "COMPLETE" and receipt["profile"]["name"] == ctx.profile
                and isinstance(receipt["plan"]["sha256"], str) and isinstance(receipt["manifest"]["sha256"], str)
                and isinstance(receipt.get("attempt"), str)
                and ni_valid_inventory(receipt["profile"]["inventory"]) and isinstance(receipt["profile"]["dir_id"], list)
                and isinstance(mods, list) and [m["id"] for m in mods] == ctx.plan["install_order"]
                and all(m["folder"] == ctx.folders[m["id"]] and ni_valid_inventory(m["inventory"]) and isinstance(m["dir_id"], list)
                        for m in mods))
    except (KeyError, TypeError):
        return False


def ni_target_summary(ctx, state) -> tuple[dict, set]:
    """The plan_target() summary of the target without this installation's own verified folders, and those folders. A
    computed destination that exists without proof that this installation published exactly it refuses the run: it is
    never adopted, replaced or removed. A present receipt.json that is not a receipt of this installation (a JSON null,
    false, a number, a string or a list included) refuses the run before any write: it is never read as no receipt."""
    claims = ni_journal_claims(state)
    receipt = state["receipt"]
    if state["receipt_present"] and not (isinstance(receipt, dict) and ni_valid_receipt(ctx, receipt)):
        ni_fail("INSTALL_STATE_INVALID", "receipt.json is not a receipt of this installation; it is kept and nothing is changed",
                "ROLLBACK_FAILED")
    owned = set(claims)
    if state["receipt_present"]:
        owned |= {("mod", m["folder"]) for m in receipt["mods"]} | {("profile", ctx.profile)}
    ours = set()
    wanted = [("mod", f) for f in ctx.folders.values()] + [("profile", ctx.profile)]
    for kind, name in wanted:
        found = ni_lookup(ni_dest(ctx, kind, name))
        if found == "absent":
            continue
        if found == "unknown" and (kind, name) not in owned:
            ni_fail("INSTALL_DESTINATION_UNKNOWN", f"{ni_label(kind, name)} cannot be inspected, so whether it exists and who made "
                    "it is unknown; it is kept and nothing is changed", "ROLLBACK_FAILED")
        if (kind, name) not in owned:
            ni_fail("INSTALL_DESTINATION_EXISTS", f"{ni_label(kind, name)} already exists and this installation has no record of "
                    "making it; it is never adopted or replaced. Use another --trial label")
        ours.add((kind, name))
    summary = plan_target(ctx.mo2)
    return summary | {"mod_folders": [n for n in summary["mod_folders"] if ("mod", n) not in ours]}, ours


def ni_prestate(mo2: Path, skip: set) -> dict:
    """Cheap protection record of what this installation never changes: mod folder names, every other profile's files
    (hashes at its top, name/size/time below it, saves included) and ModOrganizer.ini. skip holds (kind, name) pairs."""
    profiles = {}
    for p in sorted(Path(win_long(mo2 / "profiles")).iterdir(), key=lambda p: p.name):
        if ("profile", p.name) in skip:
            continue
        entry = {"kind": "link" if _acq_is_link(os.lstat(p)) else "dir" if p.is_dir() else "file", "files": {}, "below": []}
        if entry["kind"] == "dir":
            for dirpath, dirnames, filenames in os.walk(p):
                dirnames.sort()
                rel_dir = os.path.relpath(dirpath, p)
                for f in sorted(filenames):
                    full = os.path.join(dirpath, f)
                    st = os.lstat(full)
                    if rel_dir == ".":
                        entry["files"][f] = sha256_file(Path(full)) if stat.S_ISREG(st.st_mode) else "special"
                    else:
                        entry["below"].append([os.path.join(rel_dir, f).replace("\\", "/"), st.st_size, st.st_mtime_ns])
        profiles[p.name] = entry
    ini = mo2 / "ModOrganizer.ini"
    return {"mods": sorted(p.name for p in Path(win_long(mo2 / "mods")).iterdir() if ("mod", p.name) not in skip),
            "profiles": profiles, "ini": sha256_file(ini) if ini.is_file() else None}


def ni_verify_receipt(ctx, state) -> dict:
    """The receipt when it is valid for this exact run: runtime_ready and accepted false, made from this plan, manifest and
    --ini-file bytes, bound by SHA256 to its attempt's journal, every mod folder and the profile still exactly its bytes, and
    byte-identical to the receipt this installer derives again from the plan, the inputs and those verified bytes. A journal
    that ends at VERIFIED with the receipt's SHA256 is the commit point interrupted before COMMITTED was recorded. Otherwise
    a refusal naming what differs. Nothing is written either way."""
    receipt = state["receipt"]
    if not ni_valid_receipt(ctx, receipt):
        ni_fail("INSTALL_STATE_INVALID", "receipt.json is not a receipt of this installation; it is kept and nothing is changed",
                "ROLLBACK_FAILED")
    if receipt.get("runtime_ready") is not False or receipt.get("accepted") is not False:
        ni_fail("INSTALL_RECEIPT_INVALID", "receipt.json claims runtime_ready or accepted, which an install receipt never is; it "
                "is kept and nothing is changed", "ROLLBACK_FAILED")
    if (receipt["plan"]["sha256"], receipt["manifest"]["sha256"]) != (ctx.plan_binding["sha256"], ctx.manifest_binding["sha256"]):
        ni_fail("INSTALL_RECEIPT_OTHER_INPUT", "this trial was installed from another plan or manifest; use another --trial label")
    events = state["attempts"].get(receipt["attempt"], {}).get("events", [])
    ends = [e["event"] for e in events[-2:]]
    digests = {e.get("receipt_sha256") for e in events[-2:] if e["event"] in ("VERIFIED", "COMMITTED")}
    if ends[-1:] not in (["VERIFIED"], ["COMMITTED"]) or (ends[-1:] == ["COMMITTED"] and ends != ["VERIFIED", "COMMITTED"]) \
            or digests != {state["receipt_sha"]}:
        ni_fail("INSTALL_RECEIPT_UNBOUND", f"receipt.json (SHA256 {state['receipt_sha']}) is not the receipt that its attempt's "
                "journal bound before publishing it; it is kept and nothing is changed", "ROLLBACK_FAILED")
    if receipt["profile"].get("ini_files") != [{k: e[k] for k in ("name", "source", "bytes", "sha256")} for e in ctx.ini]:
        ni_fail("INSTALL_RECEIPT_OTHER_INPUT", "this trial was installed with other --ini-file inputs (a file added, removed or "
                "changed); nothing is changed. Give the same INI files, or use another --trial label")
    drift = []
    for m in receipt["mods"]:
        why = ni_owned(ctx.mo2 / "mods" / m["folder"], m["dir_id"], m["inventory"])
        if why:
            drift.append(f"mods/{m['folder']}: {why}")
    why = ni_owned(ctx.mo2 / "profiles" / ctx.profile, receipt["profile"]["dir_id"], receipt["profile"]["inventory"])
    if why:
        drift.append(f"profiles/{ctx.profile}: {why}")
    if drift:
        ni_fail("INSTALL_DRIFT", "the installed trial no longer matches its receipt (" + "; ".join(drift[:6]) + "); nothing is "
                "changed or removed. MO2 rewrites profile lists when it opens a profile; a changed trial is not a no-op")
    staged = []  # the byte-derived facts again, from the folders just verified against the inventories
    for m in receipt["mods"]:
        plugins, skse = ni_facts(ctx.mo2 / "mods" / m["folder"], m["inventory"]["files"], m["folder"])
        staged.append({"id": m["id"], "plugins": plugins, "skse": skse, "inventory": m["inventory"]})
    published = [("mod", m["folder"], m["dir_id"], m["inventory"]) for m in receipt["mods"]]
    published.append(("profile", ctx.profile, receipt["profile"]["dir_id"], receipt["profile"]["inventory"]))
    prior = receipt["target"].get("prestate_mod_folders") if isinstance(receipt.get("target"), dict) else None
    if not isinstance(prior, list) or not all(isinstance(n, str) for n in prior):
        prior = None
    expect = ni_receipt(ctx, receipt["attempt"], staged, published, ni_load_order(staged, ctx.plan), {"mods": prior})
    if hashlib.sha256(plan_json_bytes(expect)).hexdigest() != state["receipt_sha"]:
        ni_fail("INSTALL_RECEIPT_INVALID", "receipt.json is not the receipt this installer derives from the plan, the inputs and "
                "the installed bytes (for example other FOMOD choices, dependencies, plugins, load order or gaps); it is kept "
                "and nothing is changed", "ROLLBACK_FAILED")
    if ends[-1:] == ["VERIFIED"]:
        report().add("INSTALL_COMMIT_UNRECORDED", "info", receipt["attempt"], "the attempt stopped after publishing the receipt "
                     "(the commit point) and before recording COMMITTED; its journal's VERIFIED SHA256 binds this receipt")
    return receipt


def ni_recovery_plan(ctx, state) -> list:
    """[(kind, name, dir_id, inventory)] of the destinations unresolved attempts published that are still present, each
    verified to be exactly what was published. Anything else present refuses the run before any write (ROLLBACK_FAILED)."""
    todo = []
    for (kind, name), claims in sorted(ni_journal_claims(state).items()):
        path = ni_dest(ctx, kind, name)
        if ni_lookup(path) == "absent":  # one that cannot be inspected is unproven below, never skipped as absent
            continue
        whys = [(ni_owned(path, dir_id, inv), (kind, name, dir_id, inv), attempt) for dir_id, inv, attempt in claims]
        proven = [item for why, item, _ in whys if why is None]
        if not proven:
            why, _, attempt = whys[-1]
            ni_fail("INSTALL_RECOVERY_UNSAFE", f"{ni_label(kind, name)}, left by the interrupted {attempt}, cannot be proven to "
                    f"be only its own bytes ({why}); it is kept and nothing is changed. Inspect it, then remove the difference "
                    "or the folder by hand", "ROLLBACK_FAILED")
        todo.append(proven[0])
    return todo


class _NiJournal:
    def __init__(self, path: Path):
        self.path, self.fh = path, ni_create(path)

    def add(self, event: str, **fields):
        self.fh.write((json.dumps({"event": event} | fields, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))
        self.fh.flush()
        os.fsync(self.fh.fileno())

    def close(self):
        try:
            self.fh.close()
        except OSError:
            pass


def ni_rename(src: Path, dest: Path):
    """Move a folder to a name that must not exist: Windows never replaces here (MoveFileExW without REPLACE_EXISTING)."""
    if os.name != "nt":
        ni_fail("INSTALL_UNSUPPORTED", "publishing without replacement needs Windows")
    os.rename(win_long(src), win_long(dest))


def ni_take_back(ctx, published: list, trash: Path) -> tuple[list, list]:
    """Undo publications, newest first: each destination that is provably exactly what was published is moved into this
    attempt's rollback folder (out of MO2's view) and deleted there. Anything else is kept and named."""
    removed, kept = [], []
    for kind, name, dir_id, inv in reversed(published):
        dest, label = ni_dest(ctx, kind, name), ni_label(kind, name)
        if ni_lookup(dest) == "absent":  # only a proven absence is skipped; one that cannot be inspected is kept below
            continue
        why = ni_owned(dest, dir_id, inv)
        if why:
            kept.append(f"{label}: {why}")
            continue
        try:
            if ni_lookup(trash) == "absent":
                os.mkdir(win_long(trash))
            aside = trash / f"{kind}-{uuid.uuid4().hex[:8]}"
            ni_rename(dest, aside)
        except (OSError, ModopsError) as exc:
            kept.append(f"{label}: it could not be moved out ({getattr(exc, 'strerror', None) or exc})")
            continue
        removed.append(label)
        why = ni_owned(aside, dir_id, inv)
        if why:  # changed in the moment between the check and the move: kept for a person, never deleted
            kept.append(f"{label}: changed while it was taken back ({why}); moved to {aside}")
            continue
        why = ni_remove_owned(aside, inv)
        if why:
            report().add("INSTALL_ROLLBACK_LEFTOVER", "warn", str(aside), f"moved out of MO2's view but not deleted: {why}")
    return removed, kept


def ni_lock(ctx) -> Path:
    base = ctx.root.parent
    for p in (base.parent, base):
        if not ni_plain_dir(p, str(p.relative_to(ctx.mo2))):
            os.mkdir(win_long(p))
    lock = base / NI_LOCK
    data = json.dumps({"pid": os.getpid(), "install_id": ctx.install_id, "started": utc_now()}).encode("utf-8")
    try:
        with ni_create(lock) as fh:
            fh.write(data)
    except FileExistsError:
        ni_fail("INSTALL_LOCKED", f"{lock} exists: another install-new-modlist run holds this MO2 instance. If none is running, "
                "delete that file by hand; nothing was changed")
    ctx.lock_bytes = data
    return lock


def ni_unlock(ctx, lock: Path):
    try:
        if Path(win_long(lock)).read_bytes() == ctx.lock_bytes:
            os.remove(win_long(lock))
    except OSError:
        report().add("INSTALL_LOCK_LEFT", "warn", str(lock), "the lock file could not be removed; delete it once no run is active")


def ni_verify_inputs(args) -> "_NiContext":
    """Everything that must hold before any write, read-only: the target instance, the plan's exact bytes and its
    recomputation from the current inputs and the target (without this installation's own verified folders), the COMPLETE
    manifest field by field, the cache marker and every archive's size and SHA256, and the INI files."""
    ctx = _NiContext()
    if not ni_plain_dir(Path(args.target_mo2), "--target-mo2"):
        ni_fail("INSTALL_TARGET_INVALID", "--target-mo2 does not exist")
    ctx.mo2, ctx.trial = Path(args.target_mo2).resolve(), args.trial
    for sub in ("", "mods", "profiles"):
        if not ni_plain_dir(ctx.mo2 / sub if sub else ctx.mo2, f"--target-mo2 {sub or 'folder'}"):
            ni_fail("INSTALL_TARGET_INVALID", f"--target-mo2 is not an MO2 instance (it needs mods and profiles folders)")
    for p in (ctx.mo2 / "modops", ctx.mo2 / "modops" / "new-installs"):
        ni_plain_dir(p, str(p.relative_to(ctx.mo2)))
    plan_raw, ctx.plan_binding = plan_input(args.plan, "plan", allow_null=True)
    report().inputs[str(args.plan)] = ctx.plan_binding["sha256"]
    if not isinstance(plan_raw, dict) or plan_raw.get("schema") != NEW_PLAN_SCHEMA:
        ni_fail("INSTALL_PLAN_UNSUPPORTED", f"--plan is not a {NEW_PLAN_SCHEMA} document")
    target = plan_raw.get("target")
    if not isinstance(target, dict) or target.get("inspected") is not True:
        ni_fail("INSTALL_PLAN_NO_TARGET", "the plan was not made for a target MO2 instance; make it with plan-new-modlist "
                "--target-mo2 <this instance> (and acquire it the same way)")
    ctx.install_id = hashlib.sha256(json.dumps([NI_RECEIPT, ctx.plan_binding["sha256"], args.trial,
                                                os.path.normcase(str(ctx.mo2))]).encode("utf-8")).hexdigest()[:12]
    ctx.root = ctx.mo2 / "modops" / "new-installs" / ctx.install_id
    order, inputs = plan_raw.get("install_order"), plan_raw.get("install_inputs")
    if (not isinstance(order, list) or not order or not all(isinstance(c, str) for c in order) or not isinstance(inputs, list)
            or not all(isinstance(i, dict) and isinstance(i.get("id"), str) and isinstance(i.get("name"), str) for i in inputs)):
        ni_fail("INSTALL_PLAN_TAMPERED", "the plan has no usable install order or install inputs (ids, order entries and names "
                "must be strings)")
    names_in = {i["id"]: i["name"] for i in inputs}  # every key a checked string
    if any(c not in names_in for c in order):
        ni_fail("INSTALL_PLAN_TAMPERED", "the plan has no usable install order")
    try:
        ctx.folders, ctx.profile = ni_names(plan_raw, {c: {"name": names_in[c]} for c in order}, ctx.install_id, args.trial)
    except ModopsError:
        ni_fail("INSTALL_PLAN_TAMPERED", "the plan names a folder that is not a plain mod folder name")
    ctx.state = ni_state(ctx)
    ctx.plan = plan_raw
    summary, ctx.ours = ni_target_summary(ctx, ctx.state)
    ctx.target_names = summary["mod_folders"]
    plan, cands, catalogue, bindings = verified_new_plan(args, plan_raw, ctx.plan_binding, summary, "INSTALL", "installed")
    ctx.plan, ctx.cands, ctx.catalogue, ctx.bindings = plan, cands, catalogue, bindings
    if args.execute and catalogue["qualification"] == "synthetic":
        ni_fail("INSTALL_CATALOGUE_SYNTHETIC", "the plan comes from a synthetic catalogue (example data); it never authorizes an "
                "install. Nothing was written")
    man, ctx.manifest_binding = plan_input(args.manifest, "manifest")
    report().inputs[str(args.manifest)] = ctx.manifest_binding["sha256"]
    ctx.cache = ni_manifest(man, plan, ctx.plan_binding, bindings, cands)
    if _acq_within(ctx.cache, ctx.mo2) or _acq_within(ctx.mo2, ctx.cache):
        ni_fail("INSTALL_CACHE_UNSAFE", "the acquisition cache and the target MO2 instance overlap")
    ctx.items = {i["id"]: i for i in man["items"]}
    ctx.archives = {}
    for entry in plan["install_inputs"]:
        ctx.archives[entry["id"]] = ni_archive(ctx.cache, ctx.items[entry["id"]])
    ctx.ini = ni_ini_files(args.ini_file)
    return ctx


def ni_manifest(man, plan: dict, plan_binding: dict, bindings: dict, cands: dict) -> Path:
    """The cache root of a COMPLETE modops.new-modlist-acquisition.v1 manifest for exactly this plan, checked field by
    field against what acquire-new-modlist writes. Unknown or missing fields, other bindings, other items or other archive
    paths refuse it: manifest text never authorizes anything by itself."""
    def bad(why):
        ni_fail("INSTALL_MANIFEST_INVALID", f"--manifest {why}; nothing is installed")
    if not isinstance(man, dict) or man.get("schema") != ACQ_SCHEMA:
        ni_fail("INSTALL_MANIFEST_UNSUPPORTED", f"--manifest is not a {ACQ_SCHEMA} document")
    if set(man) != NI_MANIFEST_KEYS:
        bad("has unknown or missing fields")
    if man["status"] != "COMPLETE":
        ni_fail("INSTALL_MANIFEST_INCOMPLETE", "--manifest is not COMPLETE: acquire every archive first")
    p = man["plan"]
    if not isinstance(p, dict) or set(p) != {"file", "plan_id", "bytes", "sha256"} or not isinstance(p["file"], str):
        bad("has a malformed plan binding")
    if (p["plan_id"], p["bytes"], p["sha256"]) != (plan["plan_id"], plan_binding["bytes"], plan_binding["sha256"]):
        ni_fail("INSTALL_MANIFEST_OTHER_PLAN", "--manifest was written for another plan (id, bytes or SHA256 differ)")
    if man["inputs"] != bindings or man["acquirer"] != {"command": "acquire-new-modlist", "sha256": plan["planner"]["sha256"]}:
        ni_fail("INSTALL_MANIFEST_STALE", "--manifest binds other input bytes or another acquirer build; acquire again")
    if man["catalogue"] != plan["catalogue"]:
        bad("names another catalogue")
    cache = man["cache"]
    if (not isinstance(cache, dict) or set(cache) != {"root", "layout"} or cache["layout"] != "archives/<sha256>/<file name>"
            or not isinstance(cache["root"], str) or _plan_path_spelling(cache["root"]) or not Path(cache["root"]).is_absolute()):
        bad("has a malformed cache record")
    root = Path(cache["root"])
    if _acq_key(root) != os.path.normcase(cache["root"]):
        bad("names its cache by a path that is not its canonical spelling")
    items = man["items"]
    if not isinstance(items, list) or len(items) != len(plan["acquisition"]):
        bad("has another number of items than the plan")
    for item, a in zip(items, plan["acquisition"]):
        if not isinstance(item, dict) or set(item) != NI_ITEM_KEYS:
            bad("has an item with unknown or missing fields")
        expect = {"id": a["id"], "file_name": a["file_name"], "sha256": a["sha256"], "hash_trust": a["hash_trust"],
                  "route": a["retrieval"]["route"], "name": cands[a["id"]]["name"], "version": cands[a["id"]]["version"],
                  "state": "ACQUIRED", "status": "PASS", "code": "ACQUIRED", "path": f"archives/{a['sha256']}/{a['file_name']}"}
        if any(item[k] != v for k, v in expect.items()) or item["origin"] not in NI_ORIGINS or type(item["bytes"]) is not int \
                or item["bytes"] < 0 or item["detail"] != f"{item['bytes']} bytes, SHA256 verified ({item['origin']})":
            bad(f"item {str(item.get('id'))[:64]!r} is not the acquired archive the plan names")
    by_id = {i["id"]: i for i in items}
    if man["install_inputs"] != [i | {"archive_path": str(root / by_id[i["id"]]["path"])} for i in plan["install_inputs"]]:
        bad("has install inputs that are not the plan's with their cache paths")
    if not isinstance(man["gaps"], list) or not all(isinstance(g, str) for g in man["gaps"]):
        bad("has malformed gaps")
    return root


def ni_archive(cache: Path, item: dict) -> Path:
    """The cached archive of one item, computed from the cache root, its SHA256 and file name, after checking the cache
    marker, that no folder on the way is a link, and the file's type, single name, size and SHA256."""
    try:
        for p in (cache, cache / "archives", cache / "archives" / item["sha256"]):
            st = os.lstat(p)
            if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
                raise ValueError(f"{p.name} is a link, a reparse point or not a folder")
        mst = os.lstat(cache / ACQ_CACHE_MARKER)
        if _acq_is_link(mst) or not stat.S_ISREG(mst.st_mode) or mst.st_nlink != 1 or (cache / ACQ_CACHE_MARKER).read_bytes() != ACQ_CACHE_ID:
            raise ValueError("the cache has no acquirer marker")
        path = cache / "archives" / item["sha256"] / item["file_name"]
        st = os.lstat(path)
        if _acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise ValueError(f"{item['file_name']} is a link, not a plain file or has another name")
    except (OSError, ValueError) as exc:
        ni_fail("INSTALL_ARCHIVE_UNSAFE", f"{item['id']}: {exc}; nothing is installed")
    if st.st_size != item["bytes"]:
        ni_fail("INSTALL_ARCHIVE_MISMATCH", f"{item['id']}: {item['file_name']} is {st.st_size} bytes, the manifest says {item['bytes']}")
    actual = sha256_file(path)
    if actual != item["sha256"]:
        ni_fail("INSTALL_ARCHIVE_MISMATCH", f"{item['id']}: {item['file_name']} has SHA256 {actual}, not {item['sha256']}; nothing "
                "is installed")
    report().inputs[str(path)] = actual
    return path


def ni_gaps(ctx, staged: list) -> list:
    gaps = ["RUNTIME_NOT_QUALIFIED: the trial profile was never started; plugin master checks and hashes are not a runtime "
            "PASS, and this install is not runtime-ready or accepted",
            "CONFLICTS_NOT_ANALYSED: file, record, asset and script conflicts between the installed mods are not analysed; "
            "a later mod in the install order wins loose-file overlaps by MO2 priority",
            "GENERATORS_NOT_RUN: no generator (behaviour, LOD, shader cache, patchers) was run",
            "ZH_TW_NOT_VERIFIED: Traditional Chinese strings, fonts, UI and MCM are not verified",
            "PROFILE_NOT_PROMOTED: nothing was copied to the QA or formal profile; profile-sync was not run",
            "MO2_REWRITES_LISTS: MO2 rewrites profile lists and may rewrite meta.ini when it opens the profile; a replay after "
            "that reports drift, not a no-op",
            "CATALOGUE_REVIEW_DECLARED: the owner review, rights and expected hashes are the catalogue's claims",
            "HASH_IS_NOT_AUTHENTICITY: a matching SHA256 shows these are the catalogue's bytes, not that they are safe"]
    if not ctx.ini:
        gaps.append("PROFILE_INI_NOT_SEEDED: no --ini-file was given; MO2 creates the profile's local INI files from the "
                    "global ones, with a warning, when it first opens the profile")
    unverified = [f"{s['id']}:{d['file']}" for s in staged for d in s["skse"] if d["verdict"] != "LOADS"]
    if unverified:
        gaps.append("SKSE_NOT_PROVEN: " + ", ".join(unverified) + " (only a launch shows that they load)")
    if ctx.plan["assumptions"]["game_runtime"] != "1.7.104":
        gaps.append("SKSE_VERDICT_RUNTIME: the SKSE loader verdicts model 1.7.104, not " + ctx.plan["assumptions"]["game_runtime"])
    return gaps


def cmd_install_new_modlist(args):
    """Check (default) or, with --execute, install a COMPLETE acquisition into new plan-scoped mod folders and a new
    disposable trial profile of --target-mo2. Writes only the report outside the target and, with --execute, computed new
    paths inside it: mods/<name> -nm-<id>, profiles/<trial> -nm-<id> and modops/new-installs/."""
    if not getattr(args, "install_guarded", False):
        install_destinations(args)
    try:
        ni_command(args)
    except OSError as exc:
        raise ModopsError("INSTALL_IO_FAILED", f"a file-system operation failed ({type(exc).__name__}: "
                          f"{exc.strerror or exc}); see the report's rollback record") from None


def ni_command(args):
    ctx = ni_verify_inputs(args)
    lim = _NiLimits(args)
    report().add("INSTALL_ID", "info", ctx.install_id, f"trial profile {ctx.profile}; state under modops/new-installs/"
                 f"{ctx.install_id}")
    for cid in ctx.plan["install_order"]:
        report().add("INSTALL_MAPPING", "info", cid, f"mods/{ctx.folders[cid]}")
    for name in ctx.state["unknown"]:
        report().add("INSTALL_STATE_UNKNOWN_ENTRY", "warn", name, "not made by this installer; kept and ignored")
    for name in ctx.state["abandoned"]:
        report().add("INSTALL_ATTEMPT_ABANDONED", "warn", name, "an attempt stopped before its journal began, so before it "
                     "could publish anything; its folder is kept")
    if ctx.state["receipt_present"]:
        receipt = ni_verify_receipt(ctx, ctx.state)
        report().add("INSTALL_ALREADY_COMPLETE", "info", ctx.profile, "the receipt and every installed byte match; nothing was "
                     "written (no-op)")
        report().outputs[str(ctx.root / "receipt.json")] = ctx.state["receipt_sha"]
        if not args.execute:
            report().skipped = True
        print(f"{ctx.profile}: install stage already COMPLETE and verified ({len(receipt['mods'])} mods); nothing written")
        return
    recovery = ni_recovery_plan(ctx, ctx.state)
    if not args.execute:
        for kind, name, _, _ in recovery:
            report().add("INSTALL_RECOVERY_PENDING", "warn", name, "an interrupted attempt left it; --execute removes it after "
                         "proving it is exactly that attempt's bytes, then installs again")
        lock = ctx.root.parent / NI_LOCK
        if ni_lookup(lock) != "absent":
            report().add("INSTALL_LOCK_PRESENT", "warn", str(lock), "--execute stops while this lock exists; if no run is active, "
                         "a person deletes it")
        report().skipped = True
        report().add("INSTALL_CHECK_ONLY", "info", str(args.plan), "check only: nothing was extracted or written; run again with "
                     "--execute to install into the new trial profile")
        print(f"check only: {len(ctx.plan['install_order'])} verified archives would install into new mod folders and the new "
              f"trial profile {ctx.profile}; nothing was extracted or written")
        return
    ni_execute(ctx, args, lim)


def ni_execute(ctx, args, lim):
    require_tools_closed()
    lock = ni_lock(ctx)
    try:
        ni_transaction(ctx, args, lim)
    finally:
        ni_unlock(ctx, lock)


def ni_transaction(ctx, args, lim):
    """One install attempt under the lock: re-check the target, recover interrupted attempts, stage every mod, publish new
    folders without replacing anything, verify, write the receipt. Any failure or interruption takes back exactly what this
    attempt published and provably still owns; anything else is kept and makes it ROLLBACK_FAILED. The commit point is the
    publication of receipt.json, whose SHA256 the journal records (VERIFIED) before it is written: from then on nothing is
    ever taken back."""
    state = ni_state(ctx)
    summary, ours = ni_target_summary(ctx, state)
    if summary["mod_folders"] != ctx.target_names or state["receipt_present"]:
        ni_fail("INSTALL_TARGET_CHANGED", "the target changed while it was checked; nothing was written. Run again")
    recovery = ni_recovery_plan(ctx, state)
    skip = {("mod", f) for f in ctx.folders.values()} | {("profile", ctx.profile)}
    pre = ni_prestate(ctx.mo2, skip)
    parents = {p: ni_file_id(ctx.mo2 / p) for p in ("mods", "profiles")}
    if not ni_plain_dir(ctx.root, "this installation's state folder"):
        os.mkdir(win_long(ctx.root))
    attempt = f"attempt-{ni_now_stamp()}-{uuid.uuid4().hex[:8]}"
    adir = ctx.root / attempt
    os.mkdir(win_long(adir))
    work = Path(win_long(adir / "work"))  # every work path in the extended-length form: deep archives stay reachable
    os.mkdir(work)
    write_json(adir / "prestate.json", pre)
    journal = _NiJournal(adir / "journal.jsonl")
    published, digest, committed = [], None, False
    try:
        journal.add("BEGIN", schema=NI_JOURNAL, install_id=ctx.install_id, attempt=attempt, plan_sha256=ctx.plan_binding["sha256"],
                    manifest_sha256=ctx.manifest_binding["sha256"], installer_sha256=ctx.plan["planner"]["sha256"],
                    profile=ctx.profile, mods=[ctx.folders[c] for c in ctx.plan["install_order"]], work_id=ni_file_id(work),
                    prestate_sha256=sha256_file(adir / "prestate.json"), time=utc_now())
        if state["unresolved"]:
            removed, kept = ni_take_back(ctx, recovery, adir / "recovered")
            if kept:
                ni_fail("INSTALL_RECOVERY_UNSAFE", "interrupted attempts left folders that could not be taken back: "
                        + "; ".join(kept), "ROLLBACK_FAILED")
            for name in state["unresolved"]:
                journal.add("RECOVERED", attempt=name, journal_sha256=state["attempts"][name]["sha"], removed=removed)
                old_work = ctx.root / name / "work"
                if ni_lookup(old_work) != "absent":  # no record proves its identity and complete contents: never deleted
                    report().add("INSTALL_WORK_KEPT", "warn", str(old_work), "the interrupted attempt's work folder is kept: "
                                 "nothing proves that it holds only this installation's bytes. It is outside MO2's view; a "
                                 "person may delete it once no run is active")
            report().add("INSTALL_RECOVERED", "info", ", ".join(state["unresolved"]), f"took back {len(removed)} folders an "
                         "interrupted attempt had published")
        for kind, name in [("mod", f) for f in ctx.folders.values()] + [("profile", ctx.profile)]:
            if ni_lookup(ni_dest(ctx, kind, name)) != "absent":
                ni_fail("INSTALL_DESTINATION_EXISTS", f"{name} exists or cannot be inspected; it is never adopted or replaced")
        staged = []
        sel = {s["id"]: s for s in ctx.plan["selected"]}
        for n, entry in enumerate(ctx.plan["install_inputs"]):
            s = ni_stage(entry, ctx.cands[entry["id"]], sel[entry["id"]], ctx.archives[entry["id"]], work, n, lim,
                         ctx.plan["assumptions"]["game_runtime"], ctx.install_id)
            staged.append(s)
            report().add("INSTALL_STAGED", "info", entry["id"], f"{len(s['inventory']['files'])} files, {len(s['plugins'])} plugins")
        load_order = ni_load_order(staged, ctx.plan)
        folders = [ctx.folders[c] for c in ctx.plan["install_order"]]
        for s in staged:
            for rel in s["inventory"]["files"]:
                final = ctx.mo2 / "mods" / ctx.folders[s["id"]] / rel
                if len(str(final)) > NI_PATH_MAX:
                    ni_fail("INSTALL_PATH_TOO_LONG", f"mods/{ctx.folders[s['id']]}/{rel[:80]} would be longer than {NI_PATH_MAX} "
                            "characters; the game and MO2 cannot open it")
        pstage = work / "profile"
        os.mkdir(win_long(pstage))
        for name, data in ni_profile_files(folders, load_order, ctx.ini).items():
            with ni_create(pstage / name) as fh:
                fh.write(data)
        os.mkdir(win_long(pstage / "saves"))
        pinv = ni_inventory(pstage)
        items = [("mod", ctx.folders[s["id"]], s["stage"], s["inventory"]) for s in staged] + [("profile", ctx.profile, pstage, pinv)]
        if ni_prestate(ctx.mo2, skip) != pre or {p: ni_file_id(ctx.mo2 / p) for p in parents} != parents:
            ni_fail("INSTALL_TARGET_CHANGED", "the target's other mods, profiles or ModOrganizer.ini changed during the install; "
                    "nothing was published")
        for kind, name, src, inv in items:
            dest = ctx.mo2 / ("mods" if kind == "mod" else "profiles") / name
            dir_id = ni_file_id(src)
            journal.add("PUBLISH", kind=kind, name=name, dir_id=dir_id, inventory=inv)
            published.append((kind, name, dir_id, inv))  # before the move: taking back verifies it and skips an absent one
            try:
                ni_rename(src, dest)
            except BaseException as exc:
                if ni_lookup(src) == "present":  # nothing moved: whatever is at dest is not this attempt's
                    published.pop()  # when src cannot be inspected the entry stays: taking back proves it or keeps it
                if isinstance(exc, FileExistsError):
                    ni_fail("INSTALL_DESTINATION_RACED", f"{name} appeared while installing; it is kept and was not replaced")
                raise
            journal.add("PUBLISHED", name=name)
        drift = [ni_label(kind, name) for kind, name, dir_id, inv in published if ni_owned(ni_dest(ctx, kind, name), dir_id, inv)]
        if drift or ni_prestate(ctx.mo2, skip) != pre or {p: ni_file_id(ctx.mo2 / p) for p in parents} != parents:
            ni_fail("INSTALL_VERIFY_FAILED", "after publishing, " + (f"{', '.join(drift)} no longer match the staged bytes" if drift
                    else "the target's other mods, profiles or ModOrganizer.ini changed"))
        for s in staged:
            for p in s["plugins"]:
                if ni_plugin(ctx.mo2 / "mods" / ctx.folders[s["id"]] / p["name"]) != {k: p[k] for k in ("masters", "esm", "light")}:
                    ni_fail("INSTALL_VERIFY_FAILED", f"{p['name']} reads differently after publishing")
        receipt = ni_receipt(ctx, attempt, staged, published, load_order, pre)
        data = plan_json_bytes(receipt)
        digest = hashlib.sha256(data).hexdigest()
        journal.add("VERIFIED", receipt_sha256=digest)  # binds the one receipt that may commit
        ni_write_new(ctx.root / "receipt.json", data)  # the commit point: once receipt.json holds these bytes, the install stands
        committed = True
        journal.add("COMMITTED", receipt_sha256=digest)
    except BaseException as exc:
        where = "ours" if committed else ni_receipt_state(ctx.root / "receipt.json", digest) if digest else "absent"
        if where == "absent":
            ni_after_failure(ctx, journal, published, adir, exc)
            raise
        ni_after_commit(ctx, published, adir, exc, where)
        if not isinstance(exc, Exception):
            raise  # an interruption still stops the run; the published install and its receipt stay
    finally:
        journal.close()
    why = ni_remove_owned(work)
    if why:
        report().add("INSTALL_WORK_LEFT", "warn", str(work), why)
    report().outputs[str(ctx.root / "receipt.json")] = hashlib.sha256(data).hexdigest()
    report().add("INSTALL_COMPLETE", "info", ctx.profile, f"install stage COMPLETE: {len(staged)} new mod folders and the new "
                 f"trial profile verified byte for byte; not runtime-ready, not accepted ({len(receipt['gaps'])} open gaps)")
    for gap in receipt["gaps"]:
        report().add(gap.split(":")[0], "warn", ctx.profile, gap)
    print(f"{ctx.profile}: install stage COMPLETE ({len(staged)} mods, {len(load_order)} plugins); receipt "
          f"{ctx.root / 'receipt.json'}; not runtime-ready - see its gaps")


def ni_after_failure(ctx, journal, published, adir, exc):
    """Take back this attempt's publications and record the outcome; a failure to take everything back is ROLLBACK_FAILED."""
    code = exc.code if isinstance(exc, ModopsError) else type(exc).__name__
    detail = str(exc)[:500]
    removed, kept = ni_take_back(ctx, published, adir / "rollback")
    try:
        if kept:
            journal.add("ROLLBACK_FAILED", code=code, detail=detail, removed=removed, kept=kept)
        else:
            journal.add("ROLLED_BACK", code=code, detail=detail, removed=removed)
    except (OSError, ValueError):
        kept = kept or ["the journal could not record the rollback"]
    report().rollback = {"attempt": str(adir), "removed": removed, "kept": kept}
    why = ni_remove_owned(adir / "work") if ni_lookup(adir / "work") != "absent" else None
    if why:
        report().add("INSTALL_WORK_LEFT", "warn", str(adir / "work"), why)
    if kept:
        raise ModopsError("INSTALL_ROLLBACK_FAILED", f"the install failed ({code}: {detail[:200]}) and could not take back: "
                          + "; ".join(kept) + ". They are kept; inspect them before any other run", "ROLLBACK_FAILED") from exc


def ni_receipt_state(path: Path, digest: str) -> str:
    """After a failure: 'absent' (the commit point was not reached), 'ours' (receipt.json holds exactly the bytes this attempt
    bound, so it committed) or 'unknown' (unreadable, a link, or other bytes)."""
    try:
        st = os.lstat(win_long(path))
    except FileNotFoundError:
        return "absent"
    except OSError:
        return "unknown"
    try:
        return "ours" if stat.S_ISREG(st.st_mode) and not _acq_is_link(st) and sha256_file(Path(win_long(path))) == digest             else "unknown"
    except OSError:
        return "unknown"


def ni_after_commit(ctx, published, adir, exc, where):
    """A failure or interruption at or after the commit point never takes anything back. With this attempt's receipt in
    place the install stands (the next run verifies it through the journal's VERIFIED SHA256); when receipt.json cannot be
    proven to be this attempt's, everything is kept for a person (ROLLBACK_FAILED)."""
    code = exc.code if isinstance(exc, ModopsError) else type(exc).__name__
    detail = str(exc)[:200]
    if where == "ours":
        report().add("INSTALL_COMMIT_UNRECORDED", "warn", str(ctx.root / "receipt.json"), f"the receipt was published (the "
                     f"commit point), then {code}: {detail}. Nothing was taken back; the journal's VERIFIED SHA256 binds the "
                     "receipt, and the next run verifies it")
        return
    kept = [f"{ni_label(kind, name)}: kept because receipt.json cannot be proven to be this attempt's receipt or absent"
            for kind, name, _, _ in published]
    report().rollback = {"attempt": str(adir), "removed": [], "kept": kept}
    raise ModopsError("INSTALL_ROLLBACK_FAILED", f"the install failed at its commit point ({code}: {detail}) and receipt.json "
                      "cannot be proven to be this attempt's receipt or absent; every published folder and the receipt are kept. "
                      "Inspect them before any other run", "ROLLBACK_FAILED") from exc


def ni_write_new(path: Path, data: bytes):
    """Write a file that must not exist yet: a new temporary file, then a move that never replaces."""
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.modops-tmp")
    try:
        with ni_create(tmp) as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        _acq_publish(tmp, path)
    finally:
        if os.path.lexists(tmp):
            os.remove(tmp)


def ni_receipt(ctx, attempt, staged, published, load_order, pre) -> dict:
    ids = {(kind, name): dir_id for kind, name, dir_id, _ in published}
    by_id = {s["id"]: s for s in staged}
    return {"schema": NI_RECEIPT, "stage": "install", "status": "COMPLETE", "runtime_ready": False, "accepted": False,
            "install_id": ctx.install_id, "attempt": attempt, "trial": ctx.trial,
            "target": {"mo2": str(ctx.mo2), "prestate_mod_folders": pre["mods"]},
            "plan": {"plan_id": ctx.plan["plan_id"]} | {k: ctx.plan_binding[k] for k in ("bytes", "sha256")},
            "manifest": {k: ctx.manifest_binding[k] for k in ("bytes", "sha256")}, "inputs": ctx.bindings,
            "installer": {"command": "install-new-modlist", "sha256": ctx.plan["planner"]["sha256"]},
            "catalogue": ctx.plan["catalogue"],
            "profile": {"name": ctx.profile, "dir_id": ids[("profile", ctx.profile)], "local_saves": True, "local_settings": True,
                        "ini_files": [{k: e[k] for k in ("name", "source", "bytes", "sha256")} for e in ctx.ini],
                        "inventory": next(inv for kind, _, _, inv in published if kind == "profile")},
            "mods": [{"id": i["id"], "name": i["name"], "version": i["version"], "folder": ctx.folders[i["id"]],
                      "dir_id": ids[("mod", ctx.folders[i["id"]])], "archive": {"file_name": i["archive"], "sha256": i["sha256"]},
                      "fomod": i["fomod"], "choices": i["choose"], "after": i["after"], "plugins": by_id[i["id"]]["plugins"],
                      "skse": by_id[i["id"]]["skse"], "inventory": by_id[i["id"]]["inventory"]} for i in ctx.plan["install_inputs"]],
            "modlist_priority": [ctx.folders[c] for c in reversed(ctx.plan["install_order"])], "load_order": load_order,
            "gaps": ni_gaps(ctx, staged), "plan_gaps": ctx.plan["gaps"]}


# ---------------------------------------------------------------- audit-new-trial
# A read-only consumer of one published install-new-modlist receipt: docs/NEW-MODLIST-AUDIT.md. It checks the receipt's
# shape and journal binding without the current planner, the installed bytes, and the trial profile as it is now, and it
# inventories loose-file overlaps by the profile's actual MO2 priority. It writes only its report and authorizes nothing.

AUDIT_SCHEMA = "modops.new-trial-audit.v1"
AUDIT_RECEIPT_KEYS = {"schema", "stage", "status", "runtime_ready", "accepted", "install_id", "attempt", "trial", "target", "plan",
                      "manifest", "inputs", "installer", "catalogue", "profile", "mods", "modlist_priority", "load_order", "gaps",
                      "plan_gaps"}
AUDIT_MOD_KEYS = {"id", "name", "version", "folder", "dir_id", "archive", "fomod", "choices", "after", "plugins", "skse", "inventory"}
AUDIT_PROFILE_KEYS = {"name", "dir_id", "local_saves", "local_settings", "ini_files", "inventory"}
AUDIT_PROFILE_LISTS = ("modlist.txt", "plugins.txt", "loadorder.txt")
AUDIT_PROFILE_MO2 = ("settings.ini", "archives.txt", "lockedorder.txt")  # the other files MO2 itself keeps in a profile
AUDIT_BASE_DLC = ("DLC: Dawnguard", "DLC: HearthFires", "DLC: Dragonborn")  # MO2's unmanaged entries for the base DLC masters
AUDIT_MO2_DIRS = re.compile(r"(?im)^[ \t]*(base_directory|mod_directory|profiles_directory|overwrite_directory)[ \t]*=[ \t]*\S")
AUDIT_SHOWN = 100  # findings per code; the audit section counts all of them and lists every overlap up to AUDIT_OVERLAPS
AUDIT_OVERLAPS = 20000
# Every field install-new-modlist writes per journal event. BEGIN needs only its first four (an attempt interrupted while
# it began is still an attempt); every other event has exactly its fields.
AUDIT_EVENTS = {"BEGIN": ("event", "schema", "install_id", "attempt", "plan_sha256", "manifest_sha256", "installer_sha256",
                          "profile", "mods", "work_id", "prestate_sha256", "time"),
                "RECOVERED": ("event", "attempt", "journal_sha256", "removed"),
                "PUBLISH": ("event", "kind", "name", "dir_id", "inventory"), "PUBLISHED": ("event", "name"),
                "VERIFIED": ("event", "receipt_sha256"), "COMMITTED": ("event", "receipt_sha256"),
                "ROLLED_BACK": ("event", "code", "detail", "removed"),
                "ROLLBACK_FAILED": ("event", "code", "detail", "removed", "kept")}
# What a changed observation at the second reading makes FAIL, and which layer verdicts it invalidates
AUDIT_DRIFT = {"input": ("input_integrity", ("content_integrity", "profile", "plugin_order", "loose_layer", "container_layer",
                                             "record_layer", "plan_mapping", "candidate_declarations")),
               "profile": ("profile", ("plugin_order", "loose_layer")),
               "content": ("content_integrity", ("plugin_order", "loose_layer", "container_layer", "record_layer", "plan_mapping",
                                                 "candidate_declarations")),
               "mo2_ini": (None, ("content_integrity", "profile", "plugin_order", "loose_layer", "container_layer", "record_layer")),
               "overwrite": (None, ("loose_layer",)),
               "listing": (None, ())}


class _AuditShape(Exception):
    """A file that is not the plain file, or not within the size, that the audit reads there."""


class _AuditChanged(Exception):
    """A file that became another object or another size while the audit read it."""


class _AuditBytes:
    """The verified bytes of one file, for a reader that asks a path only for its name, size and bytes."""

    def __init__(self, name: str, data: bytes):
        self.name, self._data, self.st_size = name, data, len(data)

    def stat(self):
        return self  # only st_size is asked for

    def read_bytes(self) -> bytes:
        return self._data


def audit_charge(hashes: list, n: int, what: str):
    """Charge n bytes against the --max-hash-mib budget (hashes[0]) before any of them is read: a read that would exceed
    it is refused, and nothing of it is read."""
    if n > hashes[0]:
        ni_fail("AUDIT_LIMIT", f"reading {what} ({n} bytes) would exceed --max-hash-mib; it is not read, and nothing more is read")
    hashes[0] -= n


def audit_read(path: Path, hashes: list, limit: int, what: str, follow: bool = False, single: bool = True) -> bytes:
    """The bytes of one file, charged against the byte budget before anything is read, then read with a bound: at most
    the size inspected before opening, from that same file object, which must still have that size afterwards. Without
    follow the file must be a plain file (single: with one name), never a link or reparse point; with follow (a supplied
    --plan or --candidates) the path is followed. Raises _AuditShape, _AuditChanged, OSError, or AUDIT_LIMIT."""
    st = os.stat(win_long(path)) if follow else os.lstat(win_long(path))
    if (not follow and (_acq_is_link(st) or (single and st.st_nlink != 1))) or not stat.S_ISREG(st.st_mode):
        raise _AuditShape("is a link, a reparse point, a file with another name or not a plain file")
    if st.st_size > limit:
        raise _AuditShape(f"is larger than {limit} bytes")
    audit_charge(hashes, st.st_size, what)
    with open(win_long(path), "rb") as fh:
        before = os.fstat(fh.fileno())
        data = fh.read(st.st_size)
        after = os.fstat(fh.fileno())
    if (before.st_dev, before.st_ino) != (st.st_dev, st.st_ino) or before.st_size != st.st_size or len(data) != st.st_size \
            or after.st_size != st.st_size:
        raise _AuditChanged("changed or was replaced while it was read")
    return data


def audit_digest(path: Path, size: int) -> str:
    """SHA256 of exactly size bytes of one file (already charged), read in blocks from one handle that must keep that size:
    a file that grows or shrinks while it is read raises _AuditChanged and is never read past size."""
    h = hashlib.sha256()
    with open(win_long(path), "rb") as fh:
        if os.fstat(fh.fileno()).st_size != size:
            raise _AuditChanged("changed size while it was read")
        left = size
        while left:
            block = fh.read(min(left, 1 << 20))
            if not block:
                raise _AuditChanged("shrank while it was read")
            h.update(block)
            left -= len(block)
        if os.fstat(fh.fileno()).st_size != size:
            raise _AuditChanged("grew while it was read")
    return h.hexdigest()


def _audit_hex(value, digits: int = 64) -> bool:
    return isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{digits}}}", value) is not None


def _audit_count(value) -> bool:
    return type(value) is int and value >= 0


def _audit_strings(value) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _audit_object(value, keys) -> bool:
    return isinstance(value, dict) and set(value) == set(keys)


def _audit_dir_id(value) -> bool:
    return isinstance(value, list) and len(value) == 2 and all(_audit_count(v) for v in value)


def audit_inventory_problem(inv) -> str | None:
    """Why inv is not an installer inventory ({"files": {rel: [bytes, sha256]}, "dirs": [rel]}, sorted, every path a plain
    relative Windows path written with '/', every folder on the way listed, no two names Windows stores as one), or None."""
    if not ni_valid_inventory(inv):
        return "is not an inventory"
    files, dirs = inv["files"], inv["dirs"]
    if list(files) != sorted(files) or dirs != sorted(set(dirs)) or len({ni_key(d.split("/")) for d in dirs}) != len(dirs):
        return "is not sorted or repeats a folder"
    if any(not _audit_count(size) or not _audit_hex(sha) for size, sha in files.values()):
        return "has a malformed size or SHA256"
    try:
        entries = [(ni_member(rel, "inventory"), False) for rel in files] + [(ni_member(rel, "inventory"), True) for rel in dirs]
        ni_layout(entries, "inventory")
    except ModopsError:
        return "has a path that is not a plain relative Windows path, or two paths that are one name on Windows"
    if any("/".join(parts) != rel for (parts, _), rel in zip(entries, [*files, *dirs])):
        return "has a path that is not written with '/'"
    if not {"/".join(parts[:i]) for parts, _ in entries for i in range(1, len(parts))} <= set(dirs):
        return "has a file or folder whose folder is not listed"
    return None


def audit_receipt_problem(r, mo2: Path, iid: str) -> str | None:
    """Why r is not a COMPLETE modops.new-modlist-install.v1 receipt of the installation iid in mo2, checked field by field
    with exact key sets and types, or None. What the installer derives without a plan is derived again: the installation
    id, every folder name, dependencies before dependents, the MO2 priority and the load order's plugin set."""
    if not _audit_object(r, AUDIT_RECEIPT_KEYS):
        return "has unknown or missing fields"
    if (r["stage"], r["status"]) != ("install", "COMPLETE") or r["runtime_ready"] is not False or r["accepted"] is not False:
        return "is not a COMPLETE install stage with runtime_ready and accepted exactly false"
    if r["install_id"] != iid or not isinstance(r["attempt"], str) or not NI_ATTEMPT.fullmatch(r["attempt"]):
        return "names another installation id than its folder, or a malformed attempt"
    if not isinstance(r["trial"], str) or not NI_LABEL.fullmatch(r["trial"]) or NEW_PLAN_RESERVED.fullmatch(r["trial"]):
        return "has a malformed trial label"
    t = r["target"]
    if not _audit_object(t, ("mo2", "prestate_mod_folders")) or not isinstance(t["mo2"], str) \
            or not _audit_strings(t["prestate_mod_folders"]):
        return "has a malformed target"
    if os.path.normcase(t["mo2"]) != os.path.normcase(str(mo2)):
        return "was installed into another MO2 instance than --target-mo2"
    p, man, inp, cat = r["plan"], r["manifest"], r["inputs"], r["catalogue"]
    if not _audit_object(p, ("plan_id", "bytes", "sha256")) or not _audit_hex(p["plan_id"]) or not _audit_count(p["bytes"]) \
            or not _audit_hex(p["sha256"]) or not _audit_object(man, ("bytes", "sha256")) or not _audit_count(man["bytes"]) \
            or not _audit_hex(man["sha256"]):
        return "has a malformed plan or manifest binding"
    if not _audit_object(inp, ("candidates", "request", "hardware")) or not all(
            _audit_object(b, ("file", "bytes", "sha256")) and isinstance(b["file"], str) and _audit_count(b["bytes"])
            and _audit_hex(b["sha256"]) for b in inp.values()):
        return "has malformed input bindings"
    if not _audit_object(r["installer"], ("command", "sha256")) or r["installer"]["command"] != "install-new-modlist" \
            or not _audit_hex(r["installer"]["sha256"]):
        return "has a malformed installer binding"
    if not _audit_object(cat, ("id", "qualification", "reviewed_on")) or not all(isinstance(v, str) for v in cat.values()) \
            or cat["qualification"] != "owner-reviewed":
        return "has a malformed catalogue, or one that is not owner-reviewed (a synthetic catalogue is never installed)"
    identity = json.dumps([NI_RECEIPT, p["sha256"], r["trial"], os.path.normcase(str(mo2))]).encode("utf-8")
    if hashlib.sha256(identity).hexdigest()[:12] != iid:
        return "is not bound to its installation id (plan SHA256, trial label and target)"
    mods = r["mods"]
    if not isinstance(mods, list) or not 1 <= len(mods) <= 5000:
        return "has no mods list"
    ids, keys = [], set()
    for n, m in enumerate(mods):
        where = f"mods[{n}]"
        if not _audit_object(m, AUDIT_MOD_KEYS) or not isinstance(m["id"], str) or not NEW_PLAN_ID.fullmatch(m["id"]) \
                or not isinstance(m["name"], str) or not isinstance(m["version"], str) or not NEW_PLAN_VERSION.fullmatch(m["version"]):
            return f"{where} has unknown or missing fields, or a malformed id, name or version"
        try:
            folder = check_mod_name(f"{m['name']} -nm-{iid}")
        except ModopsError:
            return f"{where} names no plain mod folder"
        if m["folder"] != folder or name_key(folder) in keys or m["id"] in ids:
            return f"{where} has another folder than the installer computes (<name> -nm-<id>), or repeats a mod"
        a = m["archive"]
        if not _audit_dir_id(m["dir_id"]) or not _audit_object(a, ("file_name", "sha256")) or not isinstance(a["file_name"], str) \
                or not _audit_hex(a["sha256"]):
            return f"{where} has a malformed folder id or archive"
        if m["fomod"] not in ("none", "answers") or not _audit_strings(m["choices"]) or bool(m["choices"]) != (m["fomod"] == "answers"):
            return f"{where} has malformed FOMOD answers"
        if not _audit_strings(m["after"]) or m["after"] != sorted(set(m["after"])) or not set(m["after"]) <= set(ids):
            return f"{where} has dependencies that are not earlier mods of this receipt"
        if not isinstance(m["plugins"], list) or not all(
                _audit_object(pl, ("name", "masters", "esm", "light")) and isinstance(pl["name"], str) and _audit_strings(pl["masters"])
                and type(pl["esm"]) is bool and type(pl["light"]) is bool for pl in m["plugins"]):
            return f"{where} has malformed plugin records"
        if not isinstance(m["skse"], list) or not all(_audit_object(d, ("file", "verdict", "detail")) and all(
                isinstance(v, str) for v in d.values()) for d in m["skse"]):
            return f"{where} has malformed SKSE records"
        why = audit_inventory_problem(m["inventory"])
        if why or "meta.ini" not in m["inventory"]["files"]:
            return f"{where} inventory {why or 'has no meta.ini'}"
        ids.append(m["id"])
        keys.add(name_key(folder))
    pr = r["profile"]
    if not _audit_object(pr, AUDIT_PROFILE_KEYS) or pr["local_saves"] is not True or pr["local_settings"] is not True \
            or not _audit_dir_id(pr["dir_id"]) or not isinstance(pr["name"], str) or audit_inventory_problem(pr["inventory"]):
        return "has a malformed profile record"
    try:
        if pr["name"] != check_mod_name(f"{r['trial']} -nm-{iid}"):
            return "has another trial profile than the installer computes (<trial> -nm-<id>)"
    except ModopsError:
        return "names no plain profile folder"
    ini = pr["ini_files"]
    if not isinstance(ini, list) or not all(
            _audit_object(e, ("name", "source", "bytes", "sha256")) and e["name"] in NI_INI_NAMES.values()
            and isinstance(e["source"], str) and _audit_count(e["bytes"]) and _audit_hex(e["sha256"]) for e in ini) \
            or [e["name"] for e in ini] != sorted({e["name"] for e in ini}):
        return "has malformed profile INI bindings"
    if r["modlist_priority"] != [m["folder"] for m in reversed(mods)]:
        return "has another MO2 priority than its install order (later mods win)"
    plugins = [pl["name"] for m in mods for pl in m["plugins"]]
    if not _audit_strings(r["load_order"]) or sorted(map(name_key, r["load_order"])) != sorted(map(name_key, plugins)) \
            or len(set(map(name_key, plugins))) != len(plugins):
        return "has a load order that is not exactly its plugins"
    if not _audit_strings(r["gaps"]) or not _audit_strings(r["plan_gaps"]):
        return "has malformed gaps"
    return None


def audit_journal(state: dict, r: dict, sha: str) -> str:
    """The receipt's attempt journal must be exactly what the installer writes for it: BEGIN for this plan, manifest,
    installer build, profile and folders; RECOVERED records only; then one PUBLISH and PUBLISHED per folder in install
    order and the profile last, with the receipt's folder ids and inventories; VERIFIED with the receipt's SHA256; then
    COMMITTED with it, or nothing (the commit point interrupted). Returns the last event."""
    a = state["attempts"].get(r["attempt"])
    events = a["events"] if a else []
    if not events:
        ni_fail("AUDIT_RECEIPT_UNBOUND", f"{r['attempt']} has no journal, so nothing binds receipt.json")
    expect = {"plan_sha256": r["plan"]["sha256"], "manifest_sha256": r["manifest"]["sha256"],
              "installer_sha256": r["installer"]["sha256"], "profile": r["profile"]["name"], "mods": [m["folder"] for m in r["mods"]]}
    if any(events[0].get(k) != v for k, v in expect.items()):
        ni_fail("AUDIT_JOURNAL_MISMATCH", f"{r['attempt']}/journal.jsonl began another installation (plan, manifest, installer, "
                "profile or folders differ from the receipt)")
    i = 1
    while i < len(events) and events[i]["event"] == "RECOVERED":
        i += 1
    published = [("mod", m["folder"], m["dir_id"], m["inventory"]) for m in r["mods"]]
    published.append(("profile", r["profile"]["name"], r["profile"]["dir_id"], r["profile"]["inventory"]))
    for kind, name, dir_id, inv in published:
        ev, done = (events[i:i + 2] + [{}, {}])[:2]
        if (ev.get("event"), ev.get("kind"), ev.get("name"), ev.get("dir_id"), ev.get("inventory")) != ("PUBLISH", kind, name, dir_id, inv) \
                or (done.get("event"), done.get("name")) != ("PUBLISHED", name):
            ni_fail("AUDIT_JOURNAL_MISMATCH", f"{r['attempt']}/journal.jsonl did not publish {ni_label(kind, name)} with the "
                    "receipt's folder id and inventory, in install order")
        i += 2
    tail = [e["event"] for e in events[i:]]
    if tail not in (["VERIFIED"], ["VERIFIED", "COMMITTED"]) or {e.get("receipt_sha256") for e in events[i:]} != {sha}:
        ni_fail("AUDIT_RECEIPT_UNBOUND", f"receipt.json (SHA256 {sha}) is not the receipt its attempt's journal bound: VERIFIED "
                "and then COMMITTED with that SHA256, or a journal that ends at VERIFIED with it")
    return tail[-1]


def audit_json_value(line: bytes):
    """One JSON value of a journal line, strictly: UTF-8 without a byte order mark, no duplicate key, no NaN or Infinity.
    Raises _AuditShape."""
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise _AuditShape(f"repeats the key {key[:40]!r}")
            obj[key] = value
        return obj

    def constant(text):
        raise _AuditShape(f"has {text}, which is no JSON number")
    try:
        return json.loads(line.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise _AuditShape("is not one JSON value in UTF-8") from None


def audit_event_problem(ev, n: int, prev, attempt: str, iid: str, names: dict) -> str | None:
    """Why one parsed journal line is not an event install-new-modlist writes for this attempt at this place, or None:
    BEGIN first and only first; each event with exactly its fields and their types; RECOVERED only directly after BEGIN,
    naming another attempt folder of this installation and the SHA256 of its journal; PUBLISH only for this installation's
    folder names."""
    if not isinstance(ev, dict) or not isinstance(ev.get("event"), str) or ev["event"] not in AUDIT_EVENTS:
        return "is not a journal event install-new-modlist writes"
    kind, fields = ev["event"], set(AUDIT_EVENTS[ev["event"]])
    if not set(ev) <= fields:
        return f"is a {kind} event with fields install-new-modlist never writes"
    if (n == 0) != (kind == "BEGIN"):
        return "is not a BEGIN event first, or a second BEGIN event"
    if kind == "BEGIN":
        if (ev.get("schema"), ev.get("install_id"), ev.get("attempt")) != (NI_JOURNAL, iid, attempt):
            return "is not the BEGIN event of this installation and attempt"
        typed = {"plan_sha256": _audit_hex, "manifest_sha256": _audit_hex, "installer_sha256": _audit_hex,
                 "prestate_sha256": _audit_hex, "profile": lambda v: isinstance(v, str), "time": lambda v: isinstance(v, str),
                 "mods": _audit_strings, "work_id": _audit_dir_id}
        return next((f"is a BEGIN event with a malformed {k}" for k, ok in typed.items() if k in ev and not ok(ev[k])), None)
    if set(ev) != fields:
        return f"is a {kind} event without all the fields install-new-modlist writes"
    if kind == "RECOVERED":
        if prev not in ("BEGIN", "RECOVERED"):
            return "is a RECOVERED event that does not directly follow BEGIN"
        if not isinstance(ev["attempt"], str) or not NI_ATTEMPT.fullmatch(ev["attempt"]) or ev["attempt"] == attempt:
            return "is a RECOVERED event that names no other attempt folder of this installation"
        if not _audit_hex(ev["journal_sha256"]) or not _audit_strings(ev["removed"]):
            return "is a RECOVERED event without the recovered journal's SHA256 or the list of removed folders"
    elif kind == "PUBLISH":
        name = ev["name"] if isinstance(ev["name"], str) else None
        if not ((ev["kind"] == "mod" and name in names["mods"]) or (ev["kind"] == "profile" and name == names["profile"])) \
                or not _audit_dir_id(ev["dir_id"]) or audit_inventory_problem(ev["inventory"]):
            return "is a PUBLISH event of another folder, or with a malformed folder id or inventory"
    elif kind == "PUBLISHED":
        if not isinstance(ev["name"], str):
            return "is a PUBLISHED event without a folder name"
    elif kind in ("VERIFIED", "COMMITTED"):
        if not _audit_hex(ev["receipt_sha256"]):
            return f"is a {kind} event whose receipt digest is not a SHA256"
    elif not isinstance(ev["code"], str) or not isinstance(ev["detail"], str) or not _audit_strings(ev["removed"]) \
            or not _audit_strings(ev.get("kept", [])):
        return f"is a {kind} event with a malformed code, detail or folder list"
    return None


def audit_journal_events(raw: bytes, attempt: str, iid: str, names: dict) -> tuple[list, bool]:
    """(events, torn) of one attempt's journal bytes, parsed for the audit more strictly than the installer's replay
    reader (which is unchanged): one JSON object per line and no empty line, each event checked by audit_event_problem. A
    last line without its newline (a crash while writing it) is dropped and reported, as the installer drops it."""
    lines = raw.split(b"\n")
    torn = lines[-1] != b""
    events = []
    for n, line in enumerate(lines[:-1]):
        try:
            ev = audit_json_value(line)
        except _AuditShape as exc:
            ni_fail("AUDIT_STATE_INVALID", f"{attempt}/journal.jsonl line {n + 1} {exc}")
        why = audit_event_problem(ev, n, events[-1]["event"] if events else None, attempt, iid, names)
        if why:
            ni_fail("AUDIT_STATE_INVALID", f"{attempt}/journal.jsonl line {n + 1} {why}")
        events.append(ev)
    return events, torn


def audit_state_observe(root: Path, budget: list, hashes: list, raw: dict | None = None) -> dict:
    """What of the state folder decides the verdict, read without following anything: its folder id, every entry name,
    and for each attempt folder its id and its journal's SHA256 (None while it has none). Every journal read is charged
    against the byte budget and bounded. raw, when given, receives each journal's bytes. Raises _AuditShape,
    _AuditChanged, OSError or AUDIT_LIMIT."""
    st = os.lstat(win_long(root))
    if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
        raise _AuditShape("the state folder is a link, a reparse point or not a folder")
    with os.scandir(win_long(root)) as it:
        entries = sorted(e.name for e in it)
    budget[0] -= len(entries)
    if budget[0] < 0:
        ni_fail("AUDIT_LIMIT", "the trial has more folder entries than --max-files allows; nothing more is read")
    out = {"id": [st.st_dev, st.st_ino], "entries": entries, "attempts": {}}
    for name in entries:
        if not NI_ATTEMPT.fullmatch(name):
            continue
        ast = os.lstat(win_long(root / name))
        if _acq_is_link(ast) or not stat.S_ISDIR(ast.st_mode):
            raise _AuditShape(f"{name} is a link, a reparse point or not a folder")
        try:
            data = audit_read(root / name / "journal.jsonl", hashes, NI_JOURNAL_LIMIT, f"{name}/journal.jsonl")
        except FileNotFoundError:
            data = None  # stopped before its journal existed
        out["attempts"][name] = {"id": [ast.st_dev, ast.st_ino], "journal": None if data is None else hashlib.sha256(data).hexdigest()}
        if raw is not None:
            raw[name] = data
    return out


def audit_state(seen: dict, raw: dict, iid: str, names: dict, committed: str) -> dict:
    """The audit's own reading of the observed state folder: every journal parsed strictly; which attempts are unresolved
    (no COMMITTED or ROLLED_BACK, not the receipt's attempt, and not recovered by a RECOVERED event whose attempt and digest
    name exactly its present journal); abandoned attempts (no events); unknown entries. A RECOVERED event whose attempt is
    present with other journal bytes refuses the audit; one whose attempt is not there proves nothing and is reported."""
    if not any(n.casefold() == "receipt.json" for n in seen["entries"]):
        ni_fail("AUDIT_SNAPSHOT_CHANGED", "receipt.json changed while it was read")
    out = {"attempts": {}, "unresolved": [], "unknown": [], "abandoned": [], "torn": [], "recovered": {}, "dangling": []}
    for name in seen["entries"]:
        if name.casefold() == "receipt.json":
            continue
        if name not in seen["attempts"]:
            out["unknown"].append(name)
            continue
        events, torn = ([], False) if raw[name] is None else audit_journal_events(raw[name], name, iid, names)
        out["attempts"][name] = {"events": events, "sha": seen["attempts"][name]["journal"]}
        if torn:
            out["torn"].append(name)
    refs = {}
    for name, a in out["attempts"].items():
        for ev in a["events"]:
            if ev["event"] == "RECOVERED":
                refs.setdefault((ev["attempt"], ev["journal_sha256"]), name)
    for (ref, digest), by in sorted(refs.items()):
        if ref not in out["attempts"]:
            out["dangling"].append(f"{by} records recovering {ref}, which is not in the state folder")
        elif out["attempts"][ref]["sha"] != digest:
            ni_fail("AUDIT_STATE_INVALID", f"{by} records recovering {ref} with journal SHA256 {digest}, but that journal now has "
                    "other bytes (or none); the recovery record does not describe it")
    for name, a in out["attempts"].items():
        if not a["events"]:  # no BEGIN: nothing can have been published (PUBLISH is journaled before every move)
            out["abandoned"].append(name)
        elif a["events"][-1]["event"] in ("COMMITTED", "ROLLED_BACK") or name == committed:
            continue
        elif (name, a["sha"]) in refs:
            out["recovered"][name] = refs[(name, a["sha"])]
        else:
            out["unresolved"].append(name)
    return out


def audit_walk(root: Path, budget: list) -> dict:
    """{"files": {rel: [bytes, mtime_ns]}, "dirs": [rel]} of a folder tree, without hashing or following anything. A link,
    reparse point, hard-linked file, special entry, or a folder or entry that cannot be listed or inspected raises
    _NiForeign: the tree is unproven, never read as absent. budget[0] is the number of entries still allowed."""
    files, dirs = {}, []
    stack = [("", win_long(root))]
    while stack:
        rel, path = stack.pop()
        children = []
        try:
            with os.scandir(path) as it:
                for e in it:
                    budget[0] -= 1
                    if budget[0] < 0:
                        ni_fail("AUDIT_LIMIT", "the trial has more folder entries than --max-files allows; nothing more is read")
                    children.append(e)
        except OSError as exc:
            raise _NiForeign(f"has a folder that cannot be listed ({rel or '.'}: {exc.strerror or type(exc).__name__})") from None
        for e in sorted(children, key=lambda e: e.name):
            sub = f"{rel}/{e.name}" if rel else e.name
            try:
                st = os.lstat(e.path)
            except OSError:
                raise _NiForeign(f"has an entry that cannot be inspected ({sub})") from None
            if _acq_is_link(st):
                raise _NiForeign(f"has a link or reparse point ({sub})")
            if stat.S_ISDIR(st.st_mode):
                dirs.append(sub)
                stack.append((sub, e.path))
            elif stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
                files[sub] = [st.st_size, st.st_mtime_ns]
            elif stat.S_ISREG(st.st_mode):
                raise _NiForeign(f"has a file with another name elsewhere ({sub})")
            else:
                raise _NiForeign(f"has a special entry ({sub})")
    return {"files": dict(sorted(files.items())), "dirs": sorted(dirs)}


def audit_profile_root(pdir: Path, dir_id: list):
    """Refuse unless the trial profile folder is, right now, the plain folder the receipt published (its folder id): a
    link or reparse point there is never listed or followed, and a replacement folder with the same contents is not it."""
    found = ni_lookup(pdir)
    if found != "present":
        ni_fail("AUDIT_PROFILE_MISSING" if found == "absent" else "AUDIT_PROFILE_UNREADABLE", f"profiles/{pdir.name} "
                + ("is absent" if found == "absent" else "cannot be inspected; inaccessible is not absent"))
    try:
        pst = os.lstat(win_long(pdir))
    except OSError:
        ni_fail("AUDIT_PROFILE_UNREADABLE", f"profiles/{pdir.name} cannot be inspected; inaccessible is not absent")
    if _acq_is_link(pst) or not stat.S_ISDIR(pst.st_mode) or [pst.st_dev, pst.st_ino] != dir_id:
        ni_fail("AUDIT_PROFILE_REPLACED", f"profiles/{pdir.name} is a link, not a folder, or another folder than the one published")


def audit_profile_snapshot(pdir: Path, dir_id: list, budget: list, hashes: list) -> dict:
    """{name: entry} of the trial profile's top level, read without following anything, once the folder itself is the
    published one (checked before it is listed, after listing and after reading): every file by its bytes (at most 64 MiB
    each, charged against the byte budget before it is read), the saves folder by name, size and time, any other folder by
    its presence. A link, reparse point, hard-linked or special file, or an entry that cannot be listed, inspected or read
    refuses the audit; a file that changes while it is read is AUDIT_SNAPSHOT_CHANGED."""
    out = {}
    audit_profile_root(pdir, dir_id)
    try:
        with os.scandir(win_long(pdir)) as it:
            entries = sorted(it, key=lambda e: e.name)
    except OSError as exc:
        ni_fail("AUDIT_PROFILE_UNREADABLE", f"the trial profile cannot be listed ({exc.strerror or type(exc).__name__})")
    audit_profile_root(pdir, dir_id)
    budget[0] -= len(entries)
    if budget[0] < 0:
        ni_fail("AUDIT_LIMIT", "the trial has more folder entries than --max-files allows; nothing more is read")
    for e in entries:
        try:
            st = os.lstat(e.path)
        except OSError:
            ni_fail("AUDIT_PROFILE_UNREADABLE", f"profile entry {e.name} cannot be inspected")
        if _acq_is_link(st) or (stat.S_ISREG(st.st_mode) and st.st_nlink != 1):
            ni_fail("AUDIT_PROFILE_LINK", f"profile entry {e.name} is a link, a reparse point or a file with another name")
        if stat.S_ISDIR(st.st_mode) and e.name.casefold() == "saves":
            try:
                out[e.name] = {"kind": "saves", "tree": audit_walk(Path(e.path), budget)}
            except _NiForeign as exc:
                ni_fail("AUDIT_PROFILE_UNREADABLE", f"the profile's saves folder {exc}")
        elif stat.S_ISDIR(st.st_mode):
            out[e.name] = {"kind": "folder", "mtime_ns": st.st_mtime_ns}
        elif stat.S_ISREG(st.st_mode) and st.st_size <= NI_LISTING_LIMIT:
            try:
                data = audit_read(Path(e.path), hashes, NI_LISTING_LIMIT, f"profile file {e.name}")
            except (_AuditShape, _AuditChanged):
                ni_fail("AUDIT_SNAPSHOT_CHANGED", f"profile file {e.name} changed or was replaced while it was read")
            except OSError as exc:
                ni_fail("AUDIT_PROFILE_UNREADABLE", f"profile file {e.name} cannot be read ({exc.strerror or type(exc).__name__})")
            out[e.name] = {"kind": "file", "sha256": hashlib.sha256(data).hexdigest(), "data": data}
        else:
            ni_fail("AUDIT_PROFILE_UNREADABLE", f"profile entry {e.name} is a special entry or a file over 64 MiB")
    audit_profile_root(pdir, dir_id)
    return out


def audit_lines(data: bytes, name: str) -> list:
    """The entries of one MO2 profile list: UTF-8 (a byte order mark is accepted), CRLF or LF line endings, without
    comments and empty lines. A control character refuses the list."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        ni_fail("AUDIT_PROFILE_LIST_INVALID", f"{name} is not UTF-8")
    lines = [l for l in text.replace("\r\n", "\n").split("\n") if l and not l.startswith("#")]
    if any(re.search(r"[\x00-\x1f\x7f]", l) for l in lines):
        ni_fail("AUDIT_PROFILE_LIST_INVALID", f"{name} has a control character in an entry")
    return lines


class _AuditNotes:
    """Findings of one audit: errors fail it; decisions for a person (NEEDS_HUMAN) are counted per code, the first
    AUDIT_SHOWN of each listed as findings, and summarized as one human action per code."""

    def __init__(self):
        self.counts, self.first = collections.Counter(), {}

    def error(self, code, subject, detail):
        self.counts["error:" + code] += 1
        if self.counts["error:" + code] <= AUDIT_SHOWN:
            report().add(code, "error", subject, detail)

    def human(self, code, subject, detail):
        self.counts[code] += 1
        self.first.setdefault(code, f"{subject}: {detail}")
        if self.counts[code] <= AUDIT_SHOWN:
            report().add(code, "warn", subject, detail)

    def failed(self) -> bool:
        return any(k.startswith("error:") for k in self.counts)

    def close(self) -> dict:
        for code, n in sorted(self.counts.items()):
            if n > AUDIT_SHOWN:
                report().add("AUDIT_FINDINGS_TRUNCATED", "warn", code.removeprefix("error:"), f"{n} findings, the first "
                             f"{AUDIT_SHOWN} are listed; the audit section counts all of them")
            if not code.startswith("error:"):
                report().human(code, f"{n} case(s); first: {self.first[code]}")
        return {code.removeprefix("error:"): n for code, n in sorted(self.counts.items())}


def audit_mod(mo2: Path, m: dict, iid: str, budget: list, hashes: list, notes: _AuditNotes) -> dict | None:
    """The verified state of one receipt mod folder: the same folder object with exactly the receipt's folders, files and
    bytes. A rewritten meta.ini that keeps this installation's identity is reported as REWRITTEN, never accepted as
    unchanged. None (with error findings) when anything else differs or cannot be read: inaccessible is never absent."""
    path, label = mo2 / "mods" / m["folder"], f"mods/{m['folder']}"
    found = ni_lookup(path)
    if found != "present":
        notes.error("AUDIT_ASSET_MISSING" if found == "absent" else "AUDIT_ASSET_UNREADABLE", label,
                    "the mod folder is absent" if found == "absent" else "the mod folder cannot be inspected; inaccessible is not absent")
        return None
    st = os.lstat(win_long(path))
    if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode) or [st.st_dev, st.st_ino] != m["dir_id"]:
        notes.error("AUDIT_FOLDER_REPLACED", label, "it is a link, not a folder, or another folder object than the one published")
        return None
    try:
        walk = audit_walk(path, budget)
    except _NiForeign as exc:
        notes.error("AUDIT_ASSET_UNPROVEN", label, f"it {exc}")
        return None
    inv = m["inventory"]["files"]
    added, gone = sorted(set(walk["files"]) - set(inv)), sorted(set(inv) - set(walk["files"]))
    if added or gone or walk["dirs"] != m["inventory"]["dirs"]:
        notes.error("AUDIT_ASSET_ADDED" if added else "AUDIT_ASSET_MISSING", label, "its files or folders differ from the receipt "
                    f"(added: {', '.join(added[:6]) or 'none'}; missing: {', '.join(gone[:6]) or 'none'})")
        return None
    audit_charge(hashes, sum(size for size, _ in walk["files"].values()), label)
    changed = [rel for rel in inv if rel != "meta.ini" and walk["files"][rel][0] != inv[rel][0]]
    meta = None
    for rel in inv:
        if rel in changed:
            continue
        try:
            sha = audit_digest(path.joinpath(*rel.split("/")), walk["files"][rel][0])
        except _AuditChanged as exc:
            notes.error("AUDIT_SNAPSHOT_CHANGED", f"{label}/{rel}", f"{exc}; this audit does not describe it")
            return None
        except OSError as exc:
            notes.error("AUDIT_ASSET_UNREADABLE", f"{label}/{rel}", f"cannot be read ({exc.strerror or type(exc).__name__}); "
                        "inaccessible is not absent")
            return None
        if rel == "meta.ini":
            meta = sha
        elif sha != inv[rel][1]:
            changed.append(rel)
    if changed:
        notes.error("AUDIT_ASSET_CHANGED", label, f"{len(changed)} installed files have other bytes than the receipt: "
                    + ", ".join(changed[:6]))
        return None
    state = "IDENTICAL"
    if meta != inv["meta.ini"][1]:
        why = audit_meta_identity(path / "meta.ini", m, iid, hashes)
        if why:
            notes.error("AUDIT_META_IDENTITY_LOST", f"{label}/meta.ini", f"it was rewritten and {why}; this installation's "
                        "ownership of the folder is no longer provable")
            return None
        state = "REWRITTEN"
        notes.human("AUDIT_META_REWRITTEN", f"{label}/meta.ini", "rewritten after install (MO2 does this when it opens the "
                    "profile); this installation's identity keys remain and every other file is byte-identical, but no "
                    "reviewed rule qualifies the rewrite")
    return {"id": m["id"], "folder": m["folder"], "path": path, "walk": walk, "meta": state, "dir_id": m["dir_id"],
            "inventory": inv, "dirs": m["inventory"]["dirs"]}


def audit_meta_identity(path: Path, m: dict, iid: str, hashes: list) -> str | None:
    """Why a rewritten meta.ini no longer carries this installation's identity, or None: [modops] newModlistInstall and
    candidate and [General] archiveSha256 as install-new-modlist wrote them (a value MO2 put in double quotes counts). It
    is read again, charged against the byte budget and bounded (at most 1 MiB)."""
    try:
        data = audit_read(path, hashes, NI_INI_LIMIT, "meta.ini")
    except (_AuditShape, _AuditChanged) as exc:
        return f"it {exc}"
    except OSError as exc:
        return f"it cannot be read as an INI file ({type(exc).__name__})"
    try:
        cfg = configparser.ConfigParser(interpolation=None, strict=True)
        cfg.optionxform = str
        cfg.read_string(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, configparser.Error) as exc:
        return f"it cannot be read as an INI file ({type(exc).__name__})"
    for section, key, value in (("modops", "newModlistInstall", iid), ("modops", "candidate", m["id"]),
                                ("General", "archiveSha256", m["archive"]["sha256"])):
        if cfg.get(section, key, fallback=None) not in (value, f'"{value}"'):
            return f"[{section}] {key} is no longer {value}"
    return None


def audit_plugin_facts(data: bytes, path: Path) -> dict:
    """Parse the installer's plugin facts from one already charged, SHA-verified byte string; never reopen the path."""
    if len(data) < 24 or data[:4] != b"TES4":
        raise ValueError("not a TES4 plugin")
    body_size = struct.unpack_from("<I", data, 4)[0]
    body = data[24:24 + body_size]
    if len(body) != body_size:
        raise ValueError(f"TES4 header truncated ({len(body)} of {body_size} bytes)")
    masters, pos, big = [], 0, None
    while pos + 6 <= len(body):
        kind, length = body[pos:pos + 4], struct.unpack_from("<H", body, pos + 4)[0]
        if kind == b"XXXX":
            if pos + 10 > len(body):
                raise ValueError("subrecord b'XXXX' truncated")
            big = struct.unpack_from("<I", body, pos + 6)[0]
            pos += 10
            continue
        if big is not None:
            length, big = big, None
        value = body[pos + 6:pos + 6 + length]
        if len(value) != length:
            raise ValueError(f"subrecord {kind!r} truncated")
        if kind == b"MAST":
            masters.append(value.rstrip(b"\0").decode("cp1252"))
        pos += 6 + length
    for master in masters:
        if not master or re.search(r'[<>:"/\\|?*\x00-\x1f]', master) or Path(master).suffix.lower() not in (".esp", ".esm", ".esl"):
            raise ValueError(f"master {master[:80]!r} is not a plugin file name")
    flags = struct.unpack_from("<I", data, 8)[0]
    suffix = path.suffix.lower()
    return {"masters": masters, "esm": bool(flags & 0x1) or suffix in (".esm", ".esl"),
            "light": bool(flags & 0x200) or suffix == ".esl"}


def audit_facts(root: Path, files, hashes: list) -> tuple[list, list, list, list]:
    """(root plugins with their header facts, SKSE plugin DLL verdicts, unreadable plugin headers, files that changed
    since they were verified) of a verified mod folder, derived again by this auditor from the installed bytes. Every
    read is charged against the byte budget first. SKSE and plugin facts are parsed from bounded reads whose bytes must
    still match the verified SHA256. Nothing refuses here; the caller judges."""
    skse, changed = [], []
    for rel in sorted(rel for rel in files if re.fullmatch(r"(?i)skse/plugins/[^/]+\.dll", rel)):
        size, sha = files[rel]
        try:
            data = audit_read(root.joinpath(*rel.split("/")), hashes, size, rel)
            if hashlib.sha256(data).hexdigest() != sha:
                raise _AuditChanged("has other bytes than the ones just verified")
            info = skse_plugin_info(_AuditBytes(rel.rsplit("/", 1)[-1], data))
        except (_AuditShape, _AuditChanged):
            changed.append(rel)
            continue
        except (ValueError, struct.error, IndexError, OverflowError, OSError) as exc:
            info = {"verdict": "NOT_A_PLUGIN", "detail": f"unreadable ({type(exc).__name__})"}
        skse.append({"file": rel, "verdict": info["verdict"], "detail": info.get("detail", "")})
    plugins, bad = [], []
    for rel in sorted(r for r in files if "/" not in r and Path(r).suffix.lower() in (".esp", ".esm", ".esl")):
        try:
            data = audit_read(root / rel, hashes, files[rel][0], rel)
            if hashlib.sha256(data).hexdigest() != files[rel][1]:
                raise _AuditChanged("has other bytes than the ones just verified")
            plugins.append({"name": rel} | audit_plugin_facts(data, Path(rel)))
        except (_AuditShape, _AuditChanged):
            changed.append(rel)
        except (ValueError, struct.error, IndexError, OverflowError, OSError) as exc:
            bad.append(f"{rel}: {type(exc).__name__}: {exc}")
    return plugins, skse, bad, changed


def audit_generation_inputs(verified: list, loose: dict, hashes: list, ranked_folders: list | None = None,
                            priority_basis: str = "unverified") -> tuple[dict, dict]:
    """Bounded diagnostic projection of already receipt-verified mod inventories. It does not prove usable inputs or
    resolve provider precedence. Only discovery metadata is read, through audit_read, to detect obvious duplicate codes;
    every such read is repeated before the report is accepted."""
    mods = {v["folder"]: v for v in verified}
    priorities = {folder: rank for rank, folder in enumerate(ranked_folders or [])}
    files, dirs = [], []
    info_digests = {}
    discovery = []
    blockers = set()
    for v in verified:
        folder, inventory = v["folder"], v["inventory"]
        folded = {rel.casefold(): rel for rel in inventory}
        dset = {d.casefold(): d for d in v["dirs"]}
        for tool, root, info in (("Nemesis", "Nemesis_Engine/mod", "info.ini"),
                                 ("Pandora", "Pandora_Engine/mod", "info.xml")):
            prefix = root.casefold() + "/"
            for dlow, actual_dir in sorted(dset.items()):
                if dlow.startswith(prefix) and dlow.count("/") == 2:
                    info_rel = folded.get((actual_dir + "/" + info).casefold())
                    entry = {"tool": tool, "directory": actual_dir, "source_binding": {
                        "receipt_mod_id": v["id"], "receipt_mod_folder": folder,
                        "inventory_directory": actual_dir}, "mo2_priority_rank": priorities.get(folder),
                        "priority_basis": priority_basis, "tool_required_classification": "UNCERTAIN",
                        "discovery": "INFO_PRESENT" if info_rel else "DIRECTORY_ONLY"}
                    if info_rel:
                        size, expected_sha = inventory[info_rel]
                        entry["info_file"] = {"path": info_rel, "bytes": size, "sha256": expected_sha,
                                              "source_binding": "receipt inventory SHA256"}
                        try:
                            raw = audit_read(v["path"].joinpath(*info_rel.split("/")), hashes, NI_INI_LIMIT, info_rel)
                            digest = hashlib.sha256(raw).hexdigest()
                            if digest != expected_sha:
                                raise _AuditChanged("differs from the receipt-bound inventory")
                            info_digests[(folder, info_rel)] = digest
                            if tool == "Nemesis":
                                # NemesisModInfo.ParseMetadata requires the name, author and site keys;
                                # only then its constructor sets Code to Folder.Name. An absent required
                                # key returns the default object whose Code is "Default". Preserve the
                                # parser's lowercased keys, first value after '=', and duplicate-key failure.
                                properties = {}
                                duplicate_key = False
                                if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
                                    text = raw.decode("utf-32", errors="replace")
                                elif raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                                    text = raw.decode("utf-16", errors="replace")
                                else:
                                    text = raw.decode("utf-8-sig", errors="replace")
                                for line in re.split(r"\r\n|\r|\n", text):
                                    parts = line.split("=")
                                    if len(parts) > 1:
                                        key = parts[0].strip().lower()
                                        if key in properties:
                                            duplicate_key = True
                                            break
                                        properties[key] = parts[1].strip()
                                if duplicate_key:
                                    raise ValueError("duplicate Nemesis metadata key")
                                code = actual_dir.rsplit("/", 1)[-1] if all(
                                    key in properties for key in ("name", "author", "site")) else "Default"
                                entry["code_source"] = "NemesisModInfo.ParseMetadata: Folder.Name when name/author/site exist; otherwise default"
                            else:
                                # Pandora uses XmlReader.Create(stream) with the default DTD prohibition.
                                # Expat reads the XML's declared/BOM encoding and rejects its doctype before
                                # ElementTree can expand entities; a byte-level ASCII scan misses UTF-16/32.
                                parser = xml.parsers.expat.ParserCreate()
                                def reject_doctype(*_args):
                                    raise ValueError("Pandora metadata DTD is prohibited")
                                parser.StartDoctypeDeclHandler = reject_doctype
                                parser.Parse(raw, True)
                                root_element = ET.fromstring(raw)
                                if root_element.tag != "mod":
                                    raise ValueError("Pandora metadata root is not <mod>")
                                code = root_element.attrib.get("code", "Default")
                                entry["code_source"] = "PandoraModInfo XmlRoot <mod> code attribute; default when absent"
                            entry["code"] = code
                            entry["code_interpreted"] = True
                        except (UnicodeDecodeError, _AuditShape, OSError, ValueError, ET.ParseError,
                                xml.parsers.expat.ExpatError, LookupError):
                            entry["code"] = "UNREADABLE_OR_UNSUPPORTED"
                            entry["code_interpreted"] = False
                            blockers.add(f"{tool} discovery metadata cannot be interpreted for {folder}/{actual_dir}")
                    else:
                        entry["code"] = "UNKNOWN"
                        entry["code_interpreted"] = False
                        blockers.add(f"{tool} discovery directory has no {info} in receipt inventory: {folder}/{actual_dir}")
                    discovery.append(entry)
        for rel, (size, sha) in inventory.items():
            low = rel.casefold()
            suffix = Path(rel).suffix.casefold()
            cls = None
            if suffix == ".hkx":
                cls = "loose-hkx-candidate"
            elif "animationdata" in low or "animationsetdata" in low or Path(rel).name.casefold() in (
                    "animationdatasinglefile.txt", "animationsetdatasinglefile.txt"):
                cls = "animation-data-candidate"
            if cls:
                files.append({"path": rel, "class": cls, "source_binding": {"receipt_mod_id": v["id"],
                    "receipt_mod_folder": folder, "inventory_sha256": sha, "bytes": size},
                    "mo2_priority_rank": priorities.get(folder), "priority_basis": priority_basis,
                    "tool_required_classification": "UNCERTAIN",
                    "classification": "candidate only; content semantics and generator acceptance unverified"})
            if suffix in (".bsa", ".ba2"):
                blockers.add(f"container input unresolved: {folder}/{rel}; archive contents are not inventoried as loose generator inputs")
            elif suffix in (".dll", ".exe", ".pex", ".psc"):
                # This is explicitly not Pandora-loaded code: only its actual native patch directory is flagged below.
                pass
            elif suffix not in ("", ".hkx", ".txt", ".xml", ".ini", ".json", ".yaml", ".yml", ".toml",
                                ".esp", ".esm", ".esl", ".bsa", ".ba2", ".dll", ".exe", ".pex", ".psc"):
                if any(low.startswith(root) for root in ("nemesis_engine/mod/", "pandora_engine/mod/")):
                    blockers.add(f"unknown generator-layer format: {folder}/{rel}")
        for d in v["dirs"]:
            low = d.casefold()
            if re.search(r"(?:^|/)pandora_engine/mod/[^/]+/native(?:/|$)", low):
                dirs.append({"path": d, "class": "pandora-native-patch-directory", "source_binding": {
                    "receipt_mod_id": v["id"], "receipt_mod_folder": folder},
                    "classification": "native assembly patch path; unresolved and not executed"})
                blockers.add(f"Pandora native patch directory unresolved: {folder}/{d}")
    code_owners = collections.defaultdict(list)
    for entry in discovery:
        code = entry.get("code")
        if entry.get("code_interpreted") is True and isinstance(code, str):
            # ModService concatenates core then game providers and applies one global
            # DistinctBy(Code, StringComparer.OrdinalIgnoreCase). ASCII case-insensitive
            # comparison is exact here; fail closed rather than approximate Unicode rules.
            if not code.isascii():
                blockers.add(f"non-ASCII tool code comparison unsupported: {entry['tool']}/{entry['directory']}")
                continue
            code_owners[code.lower()].append(entry)
    duplicate_codes = [{"code": providers[0]["code"], "providers": [{"tool": p["tool"], "directory": p["directory"],
                        "receipt_mod_id": p["source_binding"]["receipt_mod_id"]} for p in providers]}
                       for _, providers in sorted(code_owners.items()) if len(providers) > 1]
    for duplicate in duplicate_codes:
        blockers.add(f"duplicate discovered tool code {duplicate['code']}: " + ", ".join(
            p["directory"] for p in duplicate["providers"]))
    relevant = {ni_key(f["path"].split("/")) for f in files}
    # Index candidate ancestors once; never scan every candidate for each loose overlap.
    candidate_ancestors = set()
    for candidate in relevant:
        parts = candidate.split("/")
        candidate_ancestors.update("/".join(parts[:n]) for n in range(1, len(parts) + 1))
    collisions = []
    for overlap in loose.get("entries", []):
        if overlap["outcome"] not in ("DIFFERS", "FILE_FOLDER_CLASH"):
            continue
        overlap_key = ni_key(overlap["path"].split("/"))
        parts = overlap_key.split("/")
        affects_candidate = overlap_key in candidate_ancestors or any(
            "/".join(parts[:n]) in relevant for n in range(1, len(parts)))
        if affects_candidate:
            collisions.append({"path": overlap["path"], "outcome": overlap["outcome"],
                               "providers": [p["folder"] for p in overlap["providers"]]})
            blockers.add(f"differing loose generator-input collision unresolved: {overlap['path']}")
    if not loose.get("listed_all", True) and (loose.get("differing", 0) or loose.get("file_folder_clashes", 0)):
        blockers.add("loose collision listing is truncated; generator-input collision closure is incomplete")
    # Bounded report lists; counts remain exact for all receipt inventories.
    limit = AUDIT_SHOWN
    for seq, label in ((discovery, "discovery"), (files, "candidate"), (dirs, "directory"),
                       (duplicate_codes, "duplicate code"), (collisions, "collision")):
        if len(seq) > limit:
            blockers.add(f"{label} diagnostics exceed the per-list report bound ({limit})")
    return ({"status": "NOT_READY", "verification": "UNVERIFIED", "readiness": "NOT_READY",
             "provenance": "trial receipt inventories, content hashes and profile-derived MO2 priority; no external/live roots read",
             "priority_basis": priority_basis,
             "duplicate_code_comparison": "global ASCII-only OrdinalIgnoreCase-equivalent grouping; non-ASCII codes excluded and blocked",
             "source_rule": "discovery directories are reported from receipt-bound Nemesis_Engine/mod/<name>/info.ini and "
                           "Pandora_Engine/mod/<name>/info.xml paths; path presence is not generatability",
             "discovery_directories": discovery[:limit], "discovery_directory_count": len(discovery),
             "input_candidates": files[:limit], "input_candidate_count": len(files),
             "native_patch_directories": dirs[:limit], "native_patch_directory_count": len(dirs),
             "duplicate_codes": duplicate_codes[:limit], "duplicate_code_count": len(duplicate_codes),
             "loose_input_collisions": collisions[:limit], "loose_input_collision_count": len(collisions),
             "blockers": sorted(blockers)[:limit], "blocker_count": len(blockers),
             "unresolved": True,
             "readiness_basis": "requires complete winning base-game and mod input closure, complete tool bundle, and qualified "
                                "operation/output contracts; archive absence is not proof of absence of inputs",
             "base_game_closure": "UNVERIFIED; BSA contents and complete winning base-game inputs are not established",
             "tool_bundle": "UNVERIFIED; discovery observations do not qualify a complete executable/dependency/template bundle",
             "operation_output_contract": "UNVERIFIED; no generation operation or output contract is qualified"}, info_digests)


def audit_class(rel: str) -> str:
    """What a loose file is, as a description of an overlap. No class makes a differing overlap acceptable; scripts,
    SKSE DLLs and SKSE configuration are named because order says nothing about their safety."""
    low = rel.lower()
    top = low.split("/")[0] if "/" in low else ""
    if re.fullmatch(r"skse/plugins/[^/]+\.dll", low):
        return "skse-dll"
    if top == "skse":
        return "skse-config"
    if low.endswith((".pex", ".psc")):
        return "script"
    if low.endswith((".dll", ".exe")):
        return "native"
    if not top and low.endswith((".esp", ".esm", ".esl")):
        return "plugin"
    if low.endswith((".bsa", ".ba2")):
        return "container"
    if top in ("interface", "meshes", "textures", "sound", "music", "seq", "strings"):
        return top
    if low.endswith((".ini", ".toml", ".json", ".yaml", ".yml", ".xml", ".txt")):
        return "config"
    return "other"


def audit_loose(ranked: list, closure: dict, notes: _AuditNotes) -> dict:
    """The loose-file layer of the whole trial by actual MO2 priority (ranked is highest priority first): every path that
    more than one mod provides, with every provider, the winner and the providers' hashes. Byte-identical providers are
    redundant at this layer; differing bytes, or a path that is a file in one mod and a folder in another, need a person.
    Plan dependency order is recorded as evidence only, never as permission to override."""
    providers, folders = collections.defaultdict(list), collections.defaultdict(list)
    for v in ranked:
        for rel, (size, sha) in v["inventory"].items():
            if rel != "meta.ini":  # MO2 keeps the root meta.ini out of the virtual Data folder
                providers[ni_key(rel.split("/"))].append({"mod": v["id"], "folder": v["folder"], "path": rel, "bytes": size,
                                                          "sha256": sha})
        for rel in v["dirs"]:
            folders[ni_key(rel.split("/"))].append(v["id"])
    out = {"paths": len(providers), "overlaps": 0, "identical": 0, "differing": 0, "file_folder_clashes": 0, "by_class": {},
           "entries": [], "listed_all": True}
    for key in sorted(providers):
        prov, clash = providers[key], sorted(set(folders.get(key, ())))
        if len(prov) < 2 and not clash:
            continue
        cls, winner = audit_class(prov[0]["path"]), prov[0]
        if clash:
            outcome = "FILE_FOLDER_CLASH"
            out["file_folder_clashes"] += 1
            notes.human("AUDIT_LOOSE_FILE_FOLDER_CLASH", winner["path"], f"a file in {', '.join(p['mod'] for p in prov)} and a "
                        f"folder in {', '.join(clash)}; what the virtual Data folder shows is not decided here")
        elif len({p["sha256"] for p in prov}) == 1:
            outcome = "IDENTICAL"
            out["identical"] += 1
        else:
            outcome = "DIFFERS"
            out["differing"] += 1
        out["overlaps"] += 1
        stats = out["by_class"].setdefault(cls, {"IDENTICAL": 0, "DIFFERS": 0, "FILE_FOLDER_CLASH": 0})
        stats[outcome] += 1
        evidence = [{"winner": winner["mod"], "loser": p["mod"], "relation":
                     "winner-depends-on-loser" if p["mod"] in closure[winner["mod"]] else
                     "loser-depends-on-winner" if winner["mod"] in closure[p["mod"]] else "undeclared"} for p in prov[1:]]
        if outcome == "DIFFERS":
            notes.human("AUDIT_LOOSE_DIFFERS", winner["path"], f"{cls}: {winner['mod']} wins by MO2 priority over "
                        + ", ".join(f"{e['loser']} ({e['relation']})" for e in evidence) + " with other bytes. Dependency "
                        "order is recorded as evidence only; it is not permission to override, and no reviewed policy "
                        "allows it")
        if len(out["entries"]) < AUDIT_OVERLAPS:
            out["entries"].append({"path": winner["path"], "class": cls, "outcome": outcome, "winner": winner["mod"],
                                   "providers": prov, "folder_in": clash, "ordering_evidence": evidence})
        else:
            out["listed_all"] = False
    if not out["listed_all"]:
        report().add("AUDIT_OVERLAPS_TRUNCATED", "warn", "loose layer", f"{out['overlaps']} overlaps, the first "
                     f"{AUDIT_OVERLAPS} listed; the counts cover all of them")
    return out


def audit_protected_roots(target: Path, hashes: list) -> list:
    """The audit's installer-equivalent protected roots, discovering gamePath only through its charged bounded read.
    Discovery failure aborts before ni_report_guard can authorize a report writer."""
    protected = [("the target MO2 instance", target)]
    ini = target / "ModOrganizer.ini"
    try:
        present = ni_lookup(ini)
        if present == "unknown":
            ni_fail("AUDIT_OUTPUT_UNSAFE", "the target ModOrganizer.ini cannot be inspected; its game root cannot be verified")
        if present == "present":
            data = audit_read(ini, hashes, NI_INI_LIMIT, "target ModOrganizer.ini", single=False)
            match = re.search(r"^gamePath=(?:@ByteArray\()?(.+?)\)?\s*$", data.decode("utf-8", "replace"), re.M)
            game = Path(match.group(1).replace("\\\\", "\\")) if match and match.group(1) else None
        else:
            game = None
    except (OSError, _AuditShape, _AuditChanged) as exc:
        ni_fail("AUDIT_OUTPUT_UNSAFE", f"the target ModOrganizer.ini cannot be safely read ({type(exc).__name__}); its game root cannot be verified")
    if game:
        protected.append(("the target's game folder", game))
    if isinstance(DEFAULT_MO2, str) and DEFAULT_MO2:
        protected.append(("the configured MO2 instance", Path(DEFAULT_MO2)))
    if isinstance(GAME_DATA, str) and GAME_DATA:
        protected.append(("the configured game folder", Path(GAME_DATA).parent))
    protected.append(("the game's saves and settings folder", documents_dir() / "My Games" / "Skyrim Special Edition"))
    protected.append(("the formal saves baseline folder", FORMAL_BASELINE.parent))
    return protected


# ---------------------------------------------------------------- materialize-trial-inputs (phase 1: read-only preflight primitives)

TM_SCOPE = "pandora-behavior.v1"
TM_ROOTS = ("Nemesis_Engine/mod", "Pandora_Engine/mod", "meshes")
TM_COPY_EXTENSIONS = frozenset((".hkx", ".txt", ".xml", ".ini", ".json"))
TM_MESH_EXCLUDED = frozenset((".nif", ".tri", ".egm", ".btr", ".bto", ".dds"))
TM_ALLOWED_CODES = frozenset(("AUDIT_COMMIT_UNRECORDED", "AUDIT_ATTEMPT_ABANDONED", "AUDIT_RECORDS_NOT_ANALYSED",
                              "AUDIT_LOOSE_DIFFERS", "AUDIT_LOOSE_FILE_FOLDER_CLASH"))
TM_OUTPUT_GAPS = ("BASE_GAME_CLOSURE_NOT_QUALIFIED", "TEMPLATE_CLOSURE_NOT_QUALIFIED",
                  "CONTAINERS_REFUSED_NOT_ANALYSED", "SCOPE_LEXICAL_INCOMPLETE", "PROVIDER_PRECEDENCE_NOT_RESOLVED",
                  "SOURCE_EXCLUSIVITY_NOT_ESTABLISHED", "TOOL_BUNDLE_NOT_PROVISIONED", "CATALOGUE_CLAIM_NOT_AUTHENTICATED",
                  "RECEIPT_NOT_AUTHENTICATED", "HASH_IS_NOT_AUTHENTICITY", "NOT_GENERATION_READY")
TM_PATH_LIMIT = 259
TM_IDENT_NAME_LEN = len("0123456789ab-0123456789ab")
TM_ATTEMPT_NAME_LEN = len("attempt-20200101T000000Z-deadbeef")


def tm_hash_budget(args) -> list:
    """The one byte budget every materializer-owned reader of an invocation charges; it is never replenished per phase."""
    budget = getattr(args, "materialize_hash_budget", None)
    if budget is None:
        budget = args.materialize_hash_budget = [args.max_hash_mib << 20]
    return budget


def tm_longest_managed_path(out_root, dests) -> int:
    """Length in UTF-16 code units (what Windows MAX_PATH counts) of the longest absolute path the managed layout can
    create: final, stage and rollback payloads or the journal."""
    def units(text: str) -> int:
        return len(text.encode("utf-16-le", "surrogatepass")) // 2
    base = units(os.path.abspath(out_root))
    ident = base + 1 + TM_IDENT_NAME_LEN
    attempt = ident + 1 + len(TM_STATE_NAME) + 1 + TM_ATTEMPT_NAME_LEN
    deepest = max((units(d) for d in dests), default=0)
    return max(ident + 1 + deepest, attempt + 1 + len("stage") + 1 + deepest,
               attempt + 1 + len("rollback") + 1 + len("published") + 1 + deepest, attempt + 1 + len("journal.jsonl"))


def tm_report_marker_guard(report_path) -> None:
    """A report may not land anywhere below a folder holding a materializer marker (this or any other output root)."""
    try:
        logical = Path(os.path.abspath(report_path))
        resolved = logical.resolve(strict=False)
        ancestors = list(dict.fromkeys((*logical.parents, *resolved.parents, *[p.resolve(strict=False) for p in logical.parents])))
    except (OSError, RuntimeError, ValueError) as exc:
        ni_fail("MATERIALIZE_OUTPUT_UNSAFE", f"--report ancestry cannot be resolved ({type(exc).__name__})")
    for ancestor in ancestors:
        if ni_lookup(ancestor / TM_MARKER_NAME) != "absent":
            ni_fail("MATERIALIZE_REPORT_IN_OUTPUT", "--report must not be inside any materializer output root; no report may be written")


def tm_path_spellings(path: Path) -> set[str]:
    """Normalized logical/resolved spellings, including every ancestor, for fail-closed containment checks."""
    path = Path(os.path.abspath(path))
    out = set()
    try:
        for item in (path, *path.parents):
            out.add(os.path.normcase(os.path.normpath(str(item))))
            out.add(_acq_key(item))
            try:
                out.add(os.path.normcase(os.path.normpath(str(item.resolve(strict=False)))))
            except (OSError, RuntimeError, ValueError):
                raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise ModopsError("MATERIALIZE_OUTPUT_UNSAFE", f"path ancestry cannot be resolved ({type(exc).__name__})") from None
    return out


def tm_contains(parent: Path, child: Path) -> bool:
    """Whether child is parent/equal/descendant in any normalized or resolved spelling."""
    parent = Path(os.path.abspath(parent))
    child = Path(os.path.abspath(child))
    try:
        pset = {os.path.normcase(os.path.normpath(str(parent))), _acq_key(parent),
                os.path.normcase(os.path.normpath(str(parent.resolve(strict=False))))}
        # Compare the parent's complete aliases against each actual child ancestor. Comparing two sets of all
        # ancestors would incorrectly call siblings contained merely because they share a parent.
        for item in (child, *child.parents):
            cset = {os.path.normcase(os.path.normpath(str(item))), _acq_key(item),
                    os.path.normcase(os.path.normpath(str(item.resolve(strict=False))))}
            if pset & cset:
                return True
        return False
    except (OSError, RuntimeError, ValueError) as exc:
        raise ModopsError("MATERIALIZE_OUTPUT_UNSAFE", f"path ancestry cannot be resolved ({type(exc).__name__})") from None


def tm_outroot_ancestry_guard(out: Path) -> None:
    """Reject acquisition caches, unregistered MO2 roots, and game roots along logical/resolved ancestry."""
    try:
        logical = Path(os.path.abspath(out))
        resolved = logical.resolve(strict=False)
        ancestors = list(dict.fromkeys((logical, resolved, *logical.parents, *resolved.parents,
                                        *[p.resolve(strict=False) for p in logical.parents])))
    except (OSError, RuntimeError, ValueError) as exc:
        ni_fail("MATERIALIZE_OUTPUT_UNSAFE", f"--out-root ancestry cannot be resolved ({type(exc).__name__})")
    ni_protected_ancestry_guard(ancestors, "MATERIALIZE", "--out-root")


def tm_preflight_destinations(args):
    """Authorize no writer: validate ordinary paths and forbid report/input/out-root aliasing and protected roots."""
    for key, low, high in (("max_files", 1, 100_000_000), ("max_hash_mib", 1, NEW_PLAN_MIB),
                           ("max_copy_mib", 1, NEW_PLAN_MIB), ("min_free_mib", 0, NEW_PLAN_MIB)):
        if not low <= getattr(args, key) <= high:
            ni_fail("MATERIALIZE_ARGS_INVALID", f"--{key.replace('_', '-')} must be from {low} to {high}")
    named = [(f"--{k.replace('_','-')}", str(getattr(args, k))) for k in ("target_mo2", "receipt", "plan", "candidates", "out_root", "report")
             if getattr(args, k, None)]
    roots = ni_named_roots(named)
    target = Path(args.target_mo2)
    args.materialize_hash_budget = hashes = [args.max_hash_mib << 20]
    protected = audit_protected_roots(target, hashes)
    # Preserve the established report guard's checks and codes. report=None is valid, but output roots are separately
    # forbidden from protected roots regardless of report selection.
    original_report = getattr(args, "report", None)
    out = Path(args.out_root)
    tm_outroot_ancestry_guard(out)
    if original_report and tm_contains(out, Path(original_report)):
        ni_fail("MATERIALIZE_REPORT_IN_OUTPUT", "--report must not be inside or alias --out-root; no report may be written")
    if original_report:
        tm_report_marker_guard(original_report)
    guard_ns = argparse.Namespace(report=original_report, target_mo2=str(target), receipt=args.receipt,
                                  plan=getattr(args, "plan", None), candidates=getattr(args, "candidates", None))
    ni_report_guard(guard_ns, "MATERIALIZE", roots, protected,
                    [(f"--{k}", Path(getattr(args, k))) for k in ("receipt", "plan", "candidates") if getattr(args, k, None)])
    # Parent must already exist and each existing component must be an ordinary directory, never a link/reparse point.
    parent = out.parent
    if ni_lookup(parent) != "present":
        ni_fail("MATERIALIZE_OUTPUT_UNSAFE", "--out-root parent must already exist and be inspectable")
    cur = Path(out.anchor) if out.anchor else Path(os.path.abspath(out).split(os.sep)[0])
    for part in out.parts[1:-1] if out.anchor else out.parts[:-1]:
        cur = cur / part
        if not ni_plain_dir(cur, "--out-root ancestry", "MATERIALIZE_OUTPUT_UNSAFE"):
            ni_fail("MATERIALIZE_OUTPUT_UNSAFE", f"--out-root ancestor is not a plain folder: {cur}")
    for label, root in protected:
        if tm_contains(root, out) or tm_contains(out, root):
            ni_fail("MATERIALIZE_OUTPUT_IN_PROTECTED", f"--out-root overlaps {label}")
    for label, text in (("--receipt", args.receipt), ("--plan", getattr(args, "plan", None)),
                        ("--candidates", getattr(args, "candidates", None))):
        if text and tm_contains(out, Path(text)):
            ni_fail("MATERIALIZE_OUTPUT_INPUT_OVERLAP", f"{label} and --out-root must be outside one another")
    # Refuse uninspectable or link ancestors including a not-yet-existing out-root's existing chain.
    cursor = out
    while ni_lookup(cursor) == "absent":
        cursor = cursor.parent
    if ni_lookup(cursor) != "present" or not ni_plain_dir(cursor, "--out-root", "MATERIALIZE_OUTPUT_UNSAFE"):
        ni_fail("MATERIALIZE_OUTPUT_UNSAFE", "--out-root ancestry cannot be safely inspected")
    if original_report:
        inputs = [(f"--{k}", Path(getattr(args, k))) for k in ("receipt", "plan", "candidates") if getattr(args, k, None)]
        input_ids = {fid for _, path in inputs if (fid := _plan_file_id(path))}
        args.write_report = lambda data: plan_write(Path(original_report), plan_json_bytes(data), input_ids)
    args.materialize_guarded = True
    return {"protected": protected, "hash_budget": hashes}


def tm_in_scope(rel: str) -> bool:
    k = ni_key(rel.split("/"))
    return any(k == ni_key(root.split("/")) or k.startswith(ni_key(root.split("/")) + "/") for root in TM_ROOTS)


def tm_project(receipt: dict, profile_order: list[str], max_files: int, max_bytes: int) -> dict:
    """Build the deterministic lexical projection and winner proofs from the complete, already-audited receipt inventory."""
    if profile_order != receipt.get("modlist_priority"):
        raise ModopsError("MATERIALIZE_PROFILE_ORDER", "audited actual-profile priority does not equal receipt.modlist_priority")
    by_folder = {m["folder"]: m for m in receipt["mods"]}
    ranks = {folder: rank for rank, folder in enumerate(profile_order)}
    providers: dict[str, list[dict]] = collections.defaultdict(list)
    directory_providers: dict[str, list[tuple[str, str]]] = collections.defaultdict(list)
    spellings: dict[str, str] = {}
    ancestor_spellings: dict[str, str] = {}
    total_entries, exclusions = 0, collections.Counter()
    refused = []
    for mod in receipt["mods"]:
        for rel in mod["inventory"].get("dirs", []):
            total_entries += 1
            if total_entries > max_files:
                raise ModopsError("MATERIALIZE_LIMIT", "receipt inventories exceed --max-files")
            normalized_dir = rel.replace("\\", "/").rstrip("/")
            key_dir = ni_key(normalized_dir.split("/"))
            directory_providers[key_dir].append((mod["folder"], normalized_dir))
            if re.match(r"(?i)^Pandora_Engine/mod/[^/]+/native(?:/|$)", normalized_dir):
                refused.append((normalized_dir, "native-directory"))
        for rel, (size, digest) in mod["inventory"]["files"].items():
            total_entries += 1
            if total_entries > max_files:
                raise ModopsError("MATERIALIZE_LIMIT", "receipt inventories exceed --max-files")
            normalized = rel.replace("\\", "/")
            key = ni_key(normalized.split("/"))
            suffix = Path(normalized).suffix.lower()
            if suffix in (".bsa", ".ba2"):
                refused.append((normalized, "container"))
                continue
            if normalized.lower().startswith(("nemesis_engine/", "pandora_engine/")) and not normalized.lower().startswith(("nemesis_engine/mod/", "pandora_engine/mod/")):
                refused.append((normalized, "tool-payload-outside-mod"))
                continue
            if normalized.lower().startswith("pandora_engine/mod/") and re.match(r"(?i)^Pandora_Engine/mod/[^/]+/native(?:/|$)", normalized):
                refused.append((normalized, "native"))
                continue
            if not tm_in_scope(normalized):
                exclusions[audit_class(normalized)] += 1
                continue
            if normalized.lower().startswith("meshes/") and suffix in TM_MESH_EXCLUDED:
                exclusions["meshes:" + suffix] += 1
                continue
            if suffix not in TM_COPY_EXTENSIONS:
                refused.append((normalized, "unknown-or-extensionless"))
                continue
            prior = spellings.setdefault(key, normalized)
            if prior != normalized:
                refused.append((normalized, "case-spelling-collision"))
            parts = normalized.split("/")
            for i in range(1, len(parts)):
                ancestor_key = ni_key(parts[:i])
                ancestor_spelling = "/".join(parts[:i])
                prior_ancestor = ancestor_spellings.setdefault(ancestor_key, ancestor_spelling)
                if prior_ancestor != ancestor_spelling:
                    refused.append((normalized, "ancestor-spelling-collision"))
            providers[key].append({"mod_id": mod["id"], "folder": mod["folder"], "src_rel": normalized,
                                   "bytes": size, "sha256": digest, "rank": ranks[mod["folder"]]})
    # Detect file/folder prefix clashes using indexed ancestors, not a cross-product.
    file_keys = set(providers)
    for key in file_keys:
        parts = key.split("/")
        for i in range(1, len(parts)):
            ancestor = "/".join(parts[:i])
            if ancestor in file_keys:
                refused.append((spellings[key], "file-folder-clash"))
                refused.append((spellings[ancestor], "file-folder-clash"))
        if key in directory_providers:
            file_folders = {p["folder"] for p in providers[key]}
            if any(folder not in file_folders for folder, _ in directory_providers[key]):
                refused.append((spellings[key], "file-folder-clash"))
    # A provider's file may collide with another provider's empty folder as well as with a file below that folder.
    for directory_key, directory_rows in directory_providers.items():
        parts = directory_key.split("/")
        directory_folders = {folder for folder, _ in directory_rows}
        for i in range(1, len(parts) + 1):
            file_key = "/".join(parts[:i])
            if file_key in providers and any(p["folder"] not in directory_folders for p in providers[file_key]):
                refused.append((spellings[file_key], "file-folder-clash"))
                refused.append((directory_rows[0][1], "file-folder-clash"))
    # Audit overlap reports may truncate; complete inventory reconstruction is authoritative for scope classification.
    if refused:
        shown = ", ".join(f"{p} ({why})" for p, why in sorted(set(refused))[:20])
        raise ModopsError("MATERIALIZE_SCOPE_REFUSED", f"{len(set(refused))} in-scope or forbidden path(s): {shown}")
    entries, byte_total = [], 0
    for key, rows in sorted(providers.items()):
        rows.sort(key=lambda p: p["rank"])
        if len(rows) > 1:
            if len({(p["sha256"], p["src_rel"]) for p in rows}) != 1:
                raise ModopsError("MATERIALIZE_OVERLAP_REFUSED", f"differing providers for {spellings[key]}")
            outcome = "IDENTICAL"
        else:
            outcome = "SINGLE"
        winner = rows[0]
        byte_total += winner["bytes"]
        if byte_total > max_bytes:
            raise ModopsError("MATERIALIZE_LIMIT", "projected bytes exceed --max-copy-mib")
        entries.append({"dest": winner["src_rel"], "bytes": winner["bytes"], "sha256": winner["sha256"],
                        "outcome": outcome, "winner": {k: winner[k] for k in ("mod_id", "folder", "src_rel", "rank")},
                        "providers": rows})
    return {"scope": TM_SCOPE, "entries": entries, "excluded_counts": dict(sorted(exclusions.items())),
            "file_count": len(entries), "bytes": byte_total,
            "inventory": {e["dest"]: [e["bytes"], e["sha256"]] for e in entries}}


def tm_source_binding(doc: dict, receipt: dict, nested: StageReport | None = None) -> dict:
    """Stable receipt/profile binding captured only after the unchanged audit proves current content and priority. The
    profile list hashes are the bytes the audit read now, not the installation receipt's historical ones."""
    actual = doc.get("profile", {}).get("sha256", {})
    lists = ("modlist.txt", "plugins.txt", "loadorder.txt")
    list_sha256 = {}
    for name in lists:
        hits = [v for k, v in actual.items() if isinstance(k, str) and k.casefold() == name] if isinstance(actual, dict) else []
        if len(hits) != 1 or not isinstance(hits[0], str) or not re.fullmatch(r"[0-9a-f]{64}", hits[0]):
            raise ModopsError("MATERIALIZE_PROFILE_BINDING", "the audit did not bind the three current profile list hashes")
        list_sha256[name] = hits[0]
    journals = doc.get("state", {}).get("journals", {})
    attempt = doc.get("receipt", {}).get("attempt")
    if not isinstance(journals, dict) or not isinstance(journals.get(attempt), str):
        raise ModopsError("MATERIALIZE_RECEIPT_BINDING", "nested audit did not bind the install journal")
    return {"install_id": doc.get("receipt", {}).get("install_id"),
            "receipt_sha256": doc.get("receipt", {}).get("sha256"),
            "journal_sha256": journals[attempt],
            "profile": {"name": receipt["profile"]["name"],
                        "list_sha256": list_sha256,
                        "enabled": list(doc["profile"]["enabled"]),
                        "active_plugins": list(doc.get("plugin_order", {}).get("active", []))},
            "state": doc.get("state", {}),
            "profile_files_sha256": dict(sorted(doc.get("profile", {}).get("sha256", {}).items())),
            "audit_inputs": dict(sorted((nested.inputs if nested else {}).items())),
            "generation_inputs": doc.get("generation_inputs", {}), "instance": doc.get("instance", {}),
            "scope": TM_SCOPE, "materializer_sha256": sha256_file(Path(__file__))}


def tm_audit_collision_paths(receipt: dict) -> dict[str, set[str]]:
    """Recompute complete loose overlap keys from receipt inventories (audit display limits are not authoritative)."""
    providers = collections.defaultdict(list)
    directories = collections.defaultdict(set)
    for mod in receipt.get("mods", []):
        for rel in mod.get("inventory", {}).get("dirs", []):
            directories[ni_key(rel.replace("\\\\", "/").split("/"))].add(mod["folder"])
        for rel, pair in mod.get("inventory", {}).get("files", {}).items():
            providers[ni_key(rel.replace("\\\\", "/").split("/"))].append((rel.replace("\\\\", "/"), pair, mod["folder"]))
    result = {"differs": set(), "clash": set()}
    for key, rows in providers.items():
        if len(rows) > 1 and len({(row[1][0], row[1][1]) for row in rows}) > 1:
            result["differs"].add(key)
    keys = set(providers)
    for directory_key, directory_folders in directories.items():
        parts = directory_key.split("/")
        for i in range(1, len(parts) + 1):
            file_key = "/".join(parts[:i])
            if file_key in providers and any(row[2] not in directory_folders for row in providers[file_key]):
                result["clash"].add(file_key)
                result["clash"].add(directory_key)
    for key in keys:
        parts = key.split("/")
        if any("/".join(parts[:i]) in keys for i in range(1, len(parts))):
            result["clash"].add(key)
            for i in range(1, len(parts)):
                ancestor = "/".join(parts[:i])
                if ancestor in keys:
                    result["clash"].add(ancestor)
    return result


def tm_path_intersects_scope(key: str) -> bool:
    return any(key == ni_key(root.split("/")) or key.startswith(ni_key(root.split("/")) + "/")
               or ni_key(root.split("/" )).startswith(key.rstrip("/") + "/") for root in TM_ROOTS)


def tm_audit_gate(nested: StageReport, receipt: dict, projection: dict) -> None:
    """Closed classification gate for unchanged nested audit outputs."""
    doc = nested.sections.get("audit")
    if not isinstance(doc, dict) or doc.get("result") not in ("PASS", "NEEDS_HUMAN") or any(f.get("severity") == "error" for f in nested.findings):
        raise ModopsError("MATERIALIZE_AUDIT_FAILED", "nested audit failed or emitted an error finding")
    statuses = doc.get("statuses", {})
    expected = {"input_integrity": "PASS", "content_integrity": "PASS", "profile": "PASS", "plugin_order": "PASS",
                "container_layer": "NOT_APPLICABLE"}
    if any(statuses.get(k) != v for k, v in expected.items()) or statuses.get("record_layer") not in ("NOT_APPLICABLE", "NOT_ANALYSED"):
        raise ModopsError("MATERIALIZE_AUDIT_STATUS", "nested audit status is outside the approved gate")
    if doc.get("invalidated") or doc.get("profile", {}).get("enabled") != receipt.get("modlist_priority"):
        raise ModopsError("MATERIALIZE_AUDIT_BINDING", "audit is invalidated or actual profile order differs from receipt")
    if doc.get("loose_layer", {}).get("priority") != "actual profile":
        raise ModopsError("MATERIALIZE_AUDIT_BINDING", "nested audit did not prove actual-profile priority")
    gi = doc.get("generation_inputs", {})
    if gi.get("status") != "NOT_READY" or gi.get("blocker_count") != 0:
        raise ModopsError("MATERIALIZE_GENERATION_BLOCKER", "generation-input diagnostics are not in the accepted NOT_READY state")
    for item in nested.findings:
        if item.get("severity") == "error":
            continue
        code = item.get("code")
        if code not in TM_ALLOWED_CODES:
            raise ModopsError("MATERIALIZE_AUDIT_CODE", f"unapproved nested audit finding {code}")
        if code in ("AUDIT_LOOSE_DIFFERS", "AUDIT_LOOSE_FILE_FOLDER_CLASH"):
            collisions = tm_audit_collision_paths(receipt)
            kind = "differs" if code == "AUDIT_LOOSE_DIFFERS" else "clash"
            paths = collisions[kind]
            if not paths or any(tm_path_intersects_scope(path) for path in paths):
                raise ModopsError("MATERIALIZE_AUDIT_CODE", "loose overlap is not completely proven outside the materialized scope")
    for item in nested.human_actions:
        code = item.get("code")
        if code not in TM_ALLOWED_CODES:
            raise ModopsError("MATERIALIZE_AUDIT_CODE", f"unapproved nested human action {code}")
        if code in ("AUDIT_LOOSE_DIFFERS", "AUDIT_LOOSE_FILE_FOLDER_CLASH"):
            paths = tm_audit_collision_paths(receipt)["differs" if code == "AUDIT_LOOSE_DIFFERS" else "clash"]
            if not paths or any(tm_path_intersects_scope(path) for path in paths):
                raise ModopsError("MATERIALIZE_AUDIT_CODE", "loose overlap is not completely proven outside the materialized scope")


def tm_nested_audit(args) -> tuple[StageReport, dict, dict, dict]:
    """Run the unchanged audit entry points under a private nested report and return fresh bound receipt/projection."""
    lock = Path(args.target_mo2) / "modops" / "new-installs" / NI_LOCK
    lock_state = ni_lookup(lock)
    if lock_state != "absent":
        ni_fail("MATERIALIZE_INSTALL_LOCKED", "install-new-modlist lock is present or cannot be inspected")
    ns = argparse.Namespace(target_mo2=args.target_mo2, receipt=args.receipt, plan=getattr(args, "plan", None),
                            candidates=getattr(args, "candidates", None), max_files=args.max_files,
                            max_hash_mib=args.max_hash_mib, report=None)
    outer = report()
    nested = StageReport("audit-new-trial")
    _REPORTS.append(nested)
    try:
        audit_destinations(ns)
        cmd_audit_new_trial(ns)
    except ModopsError as exc:
        outer.add("MATERIALIZE_AUDIT_REFUSED:" + exc.code, "error", detail=str(exc))
        raise
    finally:
        _REPORTS.pop()
    if ni_lookup(lock) != "absent":
        ni_fail("MATERIALIZE_INSTALL_LOCKED", "install-new-modlist lock appeared during the nested audit")
    try:
        require_tools_closed()
    except ModopsError as exc:
        ni_fail("MATERIALIZE_TOOLS_RUNNING", str(exc))
    nested_doc = nested.to_json()
    nested_doc["sections"] = nested.sections
    outer.sections.setdefault("materializer", {})["audit"] = nested_doc
    doc = nested.sections.get("audit", {})
    try:
        receipt_path = Path(args.receipt)
        raw = audit_read(receipt_path, tm_hash_budget(args), NI_JOURNAL_LIMIT, "materializer receipt")
        receipt, binding = plan_input(receipt_path, "materializer receipt", limit=NI_JOURNAL_LIMIT, data=raw)
        if binding["sha256"] != doc.get("receipt", {}).get("sha256"):
            raise ModopsError("MATERIALIZE_SOURCE_CHANGED", "receipt changed after the nested audit")
        projection = tm_project(receipt, doc.get("profile", {}).get("enabled", []), args.max_files,
                                 args.max_copy_mib << 20)
        if tm_longest_managed_path(args.out_root, [entry["dest"] for entry in projection["entries"]]) > TM_PATH_LIMIT:
            raise ModopsError("MATERIALIZE_PATH_LIMIT", f"a managed path below --out-root (final, staging or rollback layout) exceeds "
                              f"the Windows {TM_PATH_LIMIT}-character bound")
        tm_audit_gate(nested, receipt, projection)
        projection["source_binding"] = tm_source_binding(doc, receipt, nested)
    except ModopsError:
        # A refusal that rests on the audit's own outcome carries the audit's codes into the outer report.
        for item in nested.findings + nested.human_actions:
            code = item.get("code")
            if item.get("severity") == "error" or code not in TM_ALLOWED_CODES:
                outer.add("MATERIALIZE_AUDIT_REFUSED:" + str(code), "error", detail=str(item.get("detail") or item.get("text") or ""))
        raise
    return nested, doc, receipt, projection


def tm_space_check(args, projection: dict, copied: bool) -> None:
    """The projected copy is reserved only before it is made; afterwards free space already reflects the copied bytes."""
    try:
        free = shutil.disk_usage(Path(args.out_root).parent).free
    except OSError as exc:
        raise ModopsError("MATERIALIZE_OUTPUT_UNSAFE", f"output volume free space cannot be inspected ({type(exc).__name__})") from None
    if free - (0 if copied else projection["bytes"]) < getattr(args, "min_free_mib", 0) << 20:
        raise ModopsError("MATERIALIZE_SPACE", "the copy would violate --min-free-mib" if not copied
                          else "free space after the copy is below --min-free-mib")


def tm_copy_bounded(src: Path, dest: Path, size: int, expected_sha: str, hash_budget: list, copy_budget: list,
                    ledger: dict, pins: list | None = None, min_free_bytes: int = 0) -> None:
    """Copy exactly the receipt-bound size; ledger the O_EXCL destination immediately for ownership-aware rollback."""
    if size < 0 or hash_budget[0] < size or copy_budget[0] < size:
        raise ModopsError("MATERIALIZE_LIMIT", "copy/hash byte budget exhausted before source open")
    try:
        free = shutil.disk_usage(dest.parent).free
    except OSError as exc:
        raise ModopsError("MATERIALIZE_OUTPUT_UNSAFE", f"copy volume free space cannot be inspected ({type(exc).__name__})") from None
    if free - size < min_free_bytes:
        raise ModopsError("MATERIALIZE_SPACE", "copy would violate the requested free-space reserve")
    hash_budget[0] -= size
    copy_budget[0] -= size
    pins = pins or []
    tm_check_pins(pins)
    try:
        before = os.lstat(src)
        if _acq_is_link(before) or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size != size:
            raise ModopsError("MATERIALIZE_SOURCE_CHANGED", "source is not the expected plain single-link file")
        with open(src, "rb") as source:
            opened = os.fstat(source.fileno())
            if (opened.st_dev, opened.st_ino, opened.st_size) != (before.st_dev, before.st_ino, size):
                raise ModopsError("MATERIALIZE_SOURCE_CHANGED", "source identity changed before copy")
            tm_check_owned_parents(dest, ledger)
            fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            st = os.fstat(fd)
            ledger[str(dest)] = ("file", st.st_dev, st.st_ino)
            h, count = hashlib.sha256(), 0
            with os.fdopen(fd, "wb") as output:
                while count < size:
                    block = source.read(min(1 << 20, size - count))
                    if not block:
                        break
                    if output.write(block) != len(block):
                        raise ModopsError("MATERIALIZE_COPY_FAILED", "short destination write")
                    h.update(block)
                    count += len(block)
                if count != size:
                    raise ModopsError("MATERIALIZE_SOURCE_CHANGED", "source shortened while copying")
                after_fd, after_path = os.fstat(source.fileno()), os.lstat(src)
                if ((after_fd.st_dev, after_fd.st_ino, after_fd.st_size) != (before.st_dev, before.st_ino, size)
                        or (after_path.st_dev, after_path.st_ino, after_path.st_size) != (before.st_dev, before.st_ino, size)
                        or h.hexdigest() != expected_sha):
                    raise ModopsError("MATERIALIZE_SOURCE_CHANGED", "source identity, size or digest changed while copying")
                output.flush()
                os.fsync(output.fileno())
                dest_fd = os.fstat(output.fileno())
                dest_path = os.lstat(dest)
                if (dest_fd.st_size != size or _acq_is_link(dest_path) or not stat.S_ISREG(dest_path.st_mode)
                        or dest_path.st_nlink != 1 or (dest_fd.st_dev, dest_fd.st_ino) != (dest_path.st_dev, dest_path.st_ino)):
                    raise ModopsError("MATERIALIZE_COPY_FAILED", "destination identity or size differs after copy")
        tm_check_pins(pins)
        tm_check_owned_parents(dest, ledger)
    except ModopsError:
        raise
    except OSError as exc:
        raise ModopsError("MATERIALIZE_COPY_FAILED", f"bounded copy failed ({type(exc).__name__})") from None


def tm_verify_tree(root: Path, expected: dict, budget: list, max_entries: int = 200_000) -> dict:
    """Bounded exact tree verifier: no unknown entries, links, hardlinks, unbounded EOF reads or uncharged hashes."""
    if not isinstance(expected, dict) or len(expected) > max_entries:
        raise ModopsError("MATERIALIZE_VERIFY_LIMIT", "expected inventory exceeds verifier limit")
    expected_total = 0
    expected_keys = set()
    for rel, pair in expected.items():
        try:
            ni_member(rel, "expected output inventory")
        except ModopsError:
            raise ModopsError("MATERIALIZE_VERIFY_LIMIT", "expected inventory contains an unsafe path") from None
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2 or isinstance(pair[0], bool)
                or not isinstance(pair[0], int) or pair[0] < 0 or not isinstance(pair[1], str)
                or not re.fullmatch(r"[0-9a-f]{64}", pair[1])):
            raise ModopsError("MATERIALIZE_VERIFY_LIMIT", "expected inventory has malformed size or digest")
        k = ni_key(rel.split("/"))
        if k in expected_keys:
            raise ModopsError("MATERIALIZE_VERIFY_LIMIT", "expected inventory has case-equivalent paths")
        expected_keys.add(k)
        expected_total += pair[0]
        if len(rel) > 259:
            raise ModopsError("MATERIALIZE_VERIFY_LIMIT", "expected path exceeds the Windows path bound")
    if expected_total > budget[0]:
        raise ModopsError("MATERIALIZE_VERIFY_LIMIT", "verification budget is below expected output size")
    try:
        root_stat = os.lstat(root)
    except OSError as exc:
        raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", f"output root cannot be inspected ({type(exc).__name__})") from None
    if _acq_is_link(root_stat) or not stat.S_ISDIR(root_stat.st_mode):
        raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", "output root is not a plain folder")
    root_id = (root_stat.st_dev, root_stat.st_ino)
    files, dirs, visited, observed, identities = {}, set(), 0, {}, {}
    todo = [root]
    while todo:
        folder = todo.pop()
        try:
            stroot = os.lstat(folder)
            if _acq_is_link(stroot) or not stat.S_ISDIR(stroot.st_mode):
                raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", "output chain contains a non-plain folder")
            entries = []
            with os.scandir(folder) as scan:
                for ent in scan:
                    entries.append(ent)
                    if visited + len(entries) > max_entries:
                        raise ModopsError("MATERIALIZE_VERIFY_LIMIT", "output entry count exceeds verifier limit")
        except OSError as exc:
            raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", f"output cannot be enumerated ({type(exc).__name__})") from None
        visited += len(entries)
        observed[str(folder)] = ((stroot.st_dev, stroot.st_ino), tuple(sorted(ent.name for ent in entries)))
        for ent in entries:
            p = Path(ent.path)
            rel = p.relative_to(root).as_posix()
            st = os.lstat(p)
            if _acq_is_link(st):
                raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", f"output link refused: {rel}")
            if stat.S_ISDIR(st.st_mode):
                dirs.add(rel)
                identities[rel] = ("dir", st.st_dev, st.st_ino)
                todo.append(p)
            elif stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
                pair = expected.get(rel)
                if pair is None or not isinstance(pair, (list, tuple)) or len(pair) != 2:
                    raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", f"unexpected output file: {rel}")
                size, digest = pair
                if st.st_size != size or budget[0] < size:
                    raise ModopsError("MATERIALIZE_VERIFY_LIMIT", f"size mismatch or hash budget exhaustion: {rel}")
                budget[0] -= size
                h = hashlib.sha256()
                with open(p, "rb") as fh:
                    opened = os.fstat(fh.fileno())
                    if (opened.st_dev, opened.st_ino, opened.st_size) != (st.st_dev, st.st_ino, size):
                        raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", f"file changed before hashing: {rel}")
                    remaining = size
                    while remaining:
                        block = fh.read(min(1 << 20, remaining))
                        if not block:
                            raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", f"file shortened while hashing: {rel}")
                        h.update(block); remaining -= len(block)
                    after_handle = os.fstat(fh.fileno())
                    after_path = os.lstat(p)
                    if ((after_handle.st_dev, after_handle.st_ino, after_handle.st_size) !=
                            (st.st_dev, st.st_ino, size) or (after_path.st_dev, after_path.st_ino, after_path.st_size) !=
                            (st.st_dev, st.st_ino, size)):
                        raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", f"file changed while hashing: {rel}")
                if h.hexdigest() != digest:
                    raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", f"digest mismatch: {rel}")
                files[rel] = [size, digest]
                identities[rel] = ("file", st.st_dev, st.st_ino)
            else:
                raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", f"special or linked output entry: {rel}")
    expected_dirs = set()
    for rel in expected:
        parent = PureWindowsPath(rel).parent.as_posix()
        while parent not in (".", ""):
            expected_dirs.add(parent)
            parent = PureWindowsPath(parent).parent.as_posix()
    for folder, (old_id, old_names) in observed.items():
        try:
            now = []
            with os.scandir(folder) as scan:
                for ent in scan:
                    now.append(ent.name)
                    if len(now) > len(old_names):
                        raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", "output entry set grew during verification")
            now_names = tuple(sorted(now))
            st = os.lstat(folder)
        except OSError as exc:
            raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", f"output changed during verification ({type(exc).__name__})") from None
        if now_names != old_names or (st.st_dev, st.st_ino) != old_id:
            raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", "output entry set changed during verification")
    final_root = os.lstat(root)
    if (final_root.st_dev, final_root.st_ino) != root_id or files != expected or dirs != expected_dirs:
        raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", "output file/directory set differs from expected inventory")
    return {"files": files, "dirs": sorted(dirs), "dir_id": list(root_id), "identities": identities}


TM_MARKER = b'{"schema":"modops.trial-winning-inputs-marker.v1","version":1}\n'
TM_JOURNAL = "modops.trial-winning-inputs-journal.v1"
TM_RECEIPT = "modops.trial-winning-inputs.v1"
TM_MARKER_NAME = "SKYRIM-MODOPS-TRIAL-INPUTS"
TM_STATE_NAME = ".state"
TM_LOCK_NAME = ".materialize.lock"
TM_ATTEMPT = re.compile(r"attempt-\d{8}T\d{6}Z-[0-9a-f]{8}")
TM_TOP_ID = re.compile(r"[0-9a-f]{12}-[0-9a-f]{12}")
TM_FILE_LIMIT = 64 * 1024
TM_JOURNAL_LIMIT = 64 * 1024 * 1024
TM_RECEIPT_LIMIT = 32 * 1024 * 1024


def tm_plain_file(path: Path, limit: int, label: str, budget: list) -> tuple[bytes, tuple[int, int]]:
    """Read one plain single-link managed file within a fixed bound, charged to the invocation budget, with identity and
    size stability checks."""
    try:
        st = os.lstat(path)
        if _acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > limit:
            raise ValueError("not a bounded plain single-link file")
        ident = (st.st_dev, st.st_ino)
        data = audit_read(path, budget, limit, label)
        after = os.lstat(path)
        if (after.st_dev, after.st_ino, after.st_size) != (st.st_dev, st.st_ino, len(data)):
            raise ValueError("file changed while read")
        return data, ident
    except (OSError, ValueError, _AuditShape, _AuditChanged) as exc:
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"{label} cannot be safely read ({type(exc).__name__})", "ROLLBACK_FAILED") from None


def tm_plain_chain(path: Path, stop: Path | None = None) -> list[tuple[Path, tuple[int, int]]]:
    """Validate and pin every existing directory from stop through path, without following links."""
    path = Path(os.path.abspath(path))
    stop = Path(os.path.abspath(stop or path.anchor))
    try:
        rel = path.relative_to(stop)
    except ValueError:
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "managed path escaped its pinned root", "ROLLBACK_FAILED") from None
    chain, cur = [], stop
    candidates = [stop]
    for part in rel.parts:
        cur = cur / part
        candidates.append(cur)
    for item in candidates:
        try:
            st = os.lstat(item)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"managed folder cannot be inspected ({type(exc).__name__})", "ROLLBACK_FAILED") from None
        if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"managed path component is not a plain folder: {item}", "ROLLBACK_FAILED")
        chain.append((item, (st.st_dev, st.st_ino)))
    return chain


def tm_list_names(path: Path, limit: int = 200_000) -> list[str]:
    """Enumerate a plain managed directory with a hard entry bound and a before/after identity check."""
    try:
        before = os.lstat(path)
        if _acq_is_link(before) or not stat.S_ISDIR(before.st_mode):
            raise ValueError("not a plain directory")
        names = []
        with os.scandir(path) as scan:
            for entry in scan:
                names.append(entry.name)
                if len(names) > limit:
                    raise ValueError("entry limit exceeded")
        after = os.lstat(path)
        if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino) or _acq_is_link(after):
            raise ValueError("directory identity changed")
        return sorted(names)
    except (OSError, ValueError) as exc:
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"managed directory cannot be boundedly enumerated ({type(exc).__name__})",
                          "ROLLBACK_FAILED") from None


def tm_check_pins(pins: list[tuple[Path, tuple[int, int]]]) -> None:
    for path, ident in pins:
        try:
            st = os.lstat(path)
        except OSError:
            raise ModopsError("MATERIALIZE_IDENTITY_CHANGED", f"pinned folder disappeared or cannot be inspected: {path}", "ROLLBACK_FAILED") from None
        if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode) or (st.st_dev, st.st_ino) != ident:
            raise ModopsError("MATERIALIZE_IDENTITY_CHANGED", f"pinned folder identity changed: {path}", "ROLLBACK_FAILED")


def tm_pin_existing(path: Path, pins: list) -> None:
    """Record the identity of an already validated managed folder so a later swap is caught before the next mutation."""
    try:
        st = os.lstat(path)
    except OSError as exc:
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"managed folder cannot be pinned ({type(exc).__name__})", "ROLLBACK_FAILED") from None
    if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"managed folder is not plain when pinned: {path}", "ROLLBACK_FAILED")
    ident = (st.st_dev, st.st_ino)
    for pinned_path, pinned in pins:
        if pinned_path == path:
            if pinned != ident:
                raise ModopsError("MATERIALIZE_IDENTITY_CHANGED", f"pinned folder identity changed: {path}", "ROLLBACK_FAILED")
            return
    pins.append((path, ident))


def tm_state_dir(path: Path, label: str) -> bool:
    """ni_plain_dir for managed state: a link, reparse point or file where a managed folder belongs is unknown state (exit 5)."""
    try:
        return ni_plain_dir(path, label, "MATERIALIZE_STATE_UNKNOWN")
    except ModopsError as exc:
        raise ModopsError(exc.code, str(exc), "ROLLBACK_FAILED") from None


def tm_check_owned_parents(path: Path, ledger: dict) -> None:
    """Every folder this attempt created above path must still be the very folder it created, never a link put in its place."""
    for parent in path.parents:
        owned = ledger.get(str(parent))
        if owned is None or owned[0] != "dir":
            continue
        try:
            st = os.lstat(parent)
        except OSError:
            raise ModopsError("MATERIALIZE_IDENTITY_CHANGED", f"owned folder disappeared or cannot be inspected: {parent}", "ROLLBACK_FAILED") from None
        if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode) or (st.st_dev, st.st_ino) != (owned[1], owned[2]):
            raise ModopsError("MATERIALIZE_IDENTITY_CHANGED", f"owned folder identity changed: {parent}", "ROLLBACK_FAILED")


def tm_inventory_sha(inventory: dict) -> str:
    return hashlib.sha256(json.dumps(inventory, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def tm_journal_read(path: Path, identity: dict, mid: str, budget: list) -> tuple[list[dict], str]:
    raw, _ = tm_plain_file(path, TM_JOURNAL_LIMIT, "materializer journal", budget)
    if not raw.endswith(b"\n"):
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "materializer journal has a torn final line", "ROLLBACK_FAILED")
    events = []
    for line in raw.splitlines():
        try:
            ev = json.loads(line.decode("utf-8"))
        except (ValueError, RecursionError):
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "materializer journal is malformed", "ROLLBACK_FAILED") from None
        if not isinstance(ev, dict) or not isinstance(ev.get("event"), str):
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "materializer journal event is malformed", "ROLLBACK_FAILED")
        events.append(ev)
    if not events:
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "materializer journal is empty", "ROLLBACK_FAILED")
    names = [e["event"] for e in events]
    terminal = names[-1] in ("ROLLED_BACK", "ROLLBACK_FAILED")
    core = names[:-1] if terminal else names
    if not core or core[0] != "BEGIN" or any(n not in ("BEGIN", "RECOVERED", "STAGE_CREATED", "PUBLISH", "PUBLISHED", "VERIFIED", "COMMITTED") for n in core):
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "journal event order is invalid", "ROLLBACK_FAILED")
    phase = 0
    verified_digest = None
    for i, ev in enumerate(events):
        name = ev["event"]
        expected_sets = {
            "BEGIN": {"event", "schema", "identity", "mid", "inventory_sha256", "file_count", "bytes", "started", "attempt"},
            "RECOVERED": {"event", "attempt", "journal_sha256", "removed"},
            "STAGE_CREATED": {"event", "dir_id"}, "PUBLISH": {"event", "dir_id", "inventory"},
            "PUBLISHED": {"event", "dir_id"}, "VERIFIED": {"event", "receipt_sha256"},
            "COMMITTED": {"event", "receipt_sha256"},
            "ROLLED_BACK": {"event", "code", "removed"}, "ROLLBACK_FAILED": {"event", "code", "removed", "kept"}}
        if set(ev) != expected_sets.get(name):
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"journal {name} payload keys are invalid", "ROLLBACK_FAILED")
        if i == 0:
            if (ev["schema"] != TM_JOURNAL or ev["identity"] != identity or ev["mid"] != mid
                    or ev["attempt"] != path.parent.name or not re.fullmatch(r"[0-9a-f]{64}", str(ev["inventory_sha256"]))
                    or type(ev["file_count"]) is not int or ev["file_count"] < 0
                    or type(ev["bytes"]) is not int or ev["bytes"] < 0 or not isinstance(ev["started"], str)):
                raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "journal identity or BEGIN payload does not match", "ROLLBACK_FAILED")
            phase = 1
        elif name == "RECOVERED" and phase == 1:
            if (not isinstance(ev["attempt"], str) or not re.fullmatch(r"[0-9a-f]{64}", str(ev["journal_sha256"]))
                    or not isinstance(ev["removed"], list) or not all(isinstance(x, str) for x in ev["removed"])):
                raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "RECOVERED payload is invalid", "ROLLBACK_FAILED")
        elif name == "STAGE_CREATED" and phase == 1:
            if not isinstance(ev["dir_id"], list) or len(ev["dir_id"]) != 2 or any(type(x) is not int for x in ev["dir_id"]):
                raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "stage identity is invalid", "ROLLBACK_FAILED")
            phase = 2
        elif name == "PUBLISH" and phase == 2:
            if (not isinstance(ev["dir_id"], list) or len(ev["dir_id"]) != 2 or any(type(x) is not int for x in ev["dir_id"])
                    or not ni_valid_inventory(ev["inventory"])
                    or any(type(size) is not int or size < 0 or not re.fullmatch(r"[0-9a-f]{64}", str(digest))
                           for size, digest in ev["inventory"]["files"].values())):
                raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "PUBLISH payload is invalid", "ROLLBACK_FAILED")
            phase = 3
        elif name == "PUBLISHED" and phase == 3:
            if ev["dir_id"] != events[i - 1].get("dir_id"):
                raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "PUBLISHED identity mismatch", "ROLLBACK_FAILED")
            phase = 4
        elif name == "VERIFIED" and phase == 4:
            if not re.fullmatch(r"[0-9a-f]{64}", str(ev["receipt_sha256"])):
                raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "VERIFIED digest is invalid", "ROLLBACK_FAILED")
            verified_digest, phase = ev["receipt_sha256"], 5
        elif name == "COMMITTED" and phase == 5:
            if ev["receipt_sha256"] != verified_digest:
                raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "COMMITTED digest differs from VERIFIED", "ROLLBACK_FAILED")
            phase = 6
        elif name in ("ROLLED_BACK", "ROLLBACK_FAILED") and terminal and i == len(events) - 1 and phase < 6:
            if (not isinstance(ev.get("code"), str) or not isinstance(ev.get("removed"), list)
                    or not all(isinstance(x, str) for x in ev["removed"])):
                raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "rollback terminal payload is invalid", "ROLLBACK_FAILED")
            if name == "ROLLBACK_FAILED" and not isinstance(ev.get("kept"), list):
                raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "rollback retention payload is invalid", "ROLLBACK_FAILED")
            phase = 7
        else:
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "journal is not a valid event prefix", "ROLLBACK_FAILED")
    return events, hashlib.sha256(raw).hexdigest()


def tm_journal_append(path: Path, event: dict, pins: list, create_new: bool = False) -> None:
    tm_check_pins(pins)
    raw = (json.dumps(event, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    try:
        before = None
        if len(raw) > TM_JOURNAL_LIMIT:
            raise OSError("journal event exceeds the bound")
        if not create_new:
            if ni_lookup(path) != "present":
                raise OSError("journal disappeared")
            before = os.lstat(path)
            if (_acq_is_link(before) or not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                    or before.st_size + len(raw) > TM_JOURNAL_LIMIT):
                raise OSError("journal is not plain, single-link or within its bound")
        flags = os.O_WRONLY | os.O_APPEND | (os.O_CREAT | os.O_EXCL if create_new else 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags, 0o600)
        with os.fdopen(fd, "ab") as fh:
            st = os.fstat(fh.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or (before and (before.st_dev, before.st_ino) != (st.st_dev, st.st_ino)):
                raise OSError("journal is not a single-link regular file")
            if fh.write(raw) != len(raw):
                raise OSError("short journal write")
            fh.flush()
            os.fsync(fh.fileno())
        after = os.lstat(path)
        if _acq_is_link(after) or not stat.S_ISREG(after.st_mode) or after.st_nlink != 1 or (after.st_dev, after.st_ino) != (st.st_dev, st.st_ino):
            raise OSError("journal identity changed during append")
    except OSError as exc:
        raise ModopsError("MATERIALIZE_JOURNAL_FAILED", f"journal write failed ({type(exc).__name__})") from None
    tm_check_pins(pins)


def tm_write_new(path: Path, data: bytes, pins: list) -> tuple[int, int]:
    tm_check_pins(pins)
    fd = None
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise OSError("new file is not plain and single-link")
        with os.fdopen(fd, "wb") as fh:
            fd = None
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
            result = os.fstat(fh.fileno())
        if result.st_size != len(data):
            raise OSError("short write")
    except OSError as exc:
        if fd is not None:
            os.close(fd)
        raise ModopsError("MATERIALIZE_WRITE_FAILED", f"exclusive managed write failed ({type(exc).__name__})") from None
    tm_check_pins(pins)
    return result.st_dev, result.st_ino


def tm_managed_root(out: Path, create: bool, pins: list | None, budget: list) -> tuple[Path, tuple[int, int], list]:
    """Read-only classify or execute-only bootstrap the owned root and exact marker; never adopts unknown entries. Given the
    preflight pins, they are validated first and kept; only an explicitly created root or marker adds to them."""
    supplied = pins is not None
    if supplied:
        tm_check_pins(pins)
    else:
        pins = [(p, ident) for p, ident in tm_plain_chain(out.parent)]
    state = ni_lookup(out)
    if state == "unknown":
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "output root cannot be inspected", "ROLLBACK_FAILED")
    if state == "absent":
        if not create:
            return out, None, pins
        tm_check_pins(pins)
        try:
            os.mkdir(out)
        except OSError as exc:
            raise ModopsError("MATERIALIZE_BOOTSTRAP_FAILED", f"cannot create output root ({type(exc).__name__})") from None
        st = os.lstat(out)
        if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "created output root is not a plain folder", "ROLLBACK_FAILED")
        pins.append((out, (st.st_dev, st.st_ino)))
        if create:
            tm_write_new(out / TM_MARKER_NAME, TM_MARKER, pins)
        return out, (st.st_dev, st.st_ino), pins
    st = os.lstat(out)
    if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "output root is not a plain folder", "ROLLBACK_FAILED")
    out_id = (st.st_dev, st.st_ino)
    if supplied:
        if not any(p == out for p, _ in pins):
            raise ModopsError("MATERIALIZE_IDENTITY_CHANGED", "output root appeared after the read-only preflight", "ROLLBACK_FAILED")
    else:
        pins.append((out, out_id))
    try:
        names = tm_list_names(out)
    except ModopsError:
        raise
    except OSError as exc:
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"output root cannot be listed ({type(exc).__name__})", "ROLLBACK_FAILED") from None
    marker = out / TM_MARKER_NAME
    marker_state = ni_lookup(marker)
    if marker_state == "absent":
        if names:
            raise ModopsError("MATERIALIZE_UNMARKED_ROOT", "non-empty output root has no toolkit marker")
        if create:
            tm_write_new(marker, TM_MARKER, pins)
            names = [TM_MARKER_NAME]
    elif marker_state == "unknown":
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "output marker cannot be inspected", "ROLLBACK_FAILED")
    else:
        data, _ = tm_plain_file(marker, 4096, "materializer marker", budget)
        if data != TM_MARKER:
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "output marker bytes do not match the managed schema", "ROLLBACK_FAILED")
    allowed = {TM_MARKER_NAME, TM_LOCK_NAME, TM_STATE_NAME}
    for name in names:
        if name not in allowed and not TM_TOP_ID.fullmatch(name):
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"unknown top-level output entry {name}", "ROLLBACK_FAILED")
    return out, out_id, pins


def tm_identity(args, binding: dict) -> tuple[dict, str]:
    identity = {"install_id": binding["install_id"], "receipt_sha256": binding["receipt_sha256"],
                "receipt_journal_sha256": binding["journal_sha256"], "profile_list_sha256": binding["profile"]["list_sha256"],
                "scope": TM_SCOPE, "materializer_sha256": sha256_file(Path(__file__))}
    mid = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    return identity, mid


def tm_layout(out: Path, identity: dict, mid: str, create: bool, pins: list) -> dict:
    install_id = identity["install_id"]
    if not re.fullmatch(r"[0-9a-f]{12}", install_id):
        raise ModopsError("MATERIALIZE_IDENTITY_INVALID", "install id is not twelve lowercase hex digits")
    ident_name = f"{install_id}-{mid}"
    state_root, ident_dir = out / TM_STATE_NAME, out / TM_STATE_NAME / ident_name
    final = out / ident_name
    paths = {"state": state_root, "identity": ident_dir, "final": final, "receipt": ident_dir / "receipt.json"}
    for label, path in (("state", state_root), ("identity", ident_dir), ("final", final)):
        found = ni_lookup(path)
        if found == "unknown":
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"{label} path cannot be inspected", "ROLLBACK_FAILED")
        if found == "present" and not tm_state_dir(path, label):
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"{label} is not a plain folder", "ROLLBACK_FAILED")
        if found == "present" and label in ("state", "identity"):
            if create and not any(p == path for p, _ in pins):
                raise ModopsError("MATERIALIZE_IDENTITY_CHANGED", f"{label} folder appeared after the read-only preflight", "ROLLBACK_FAILED")
            tm_pin_existing(path, pins)
        if found == "absent" and create and label in ("state", "identity"):
            tm_check_pins(pins)
            os.mkdir(path)
            st = os.lstat(path)
            if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
                raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"new {label} folder is not plain", "ROLLBACK_FAILED")
            pins.append((path, (st.st_dev, st.st_ino)))
            tm_check_pins(pins)
    for root, expected in ((state_root, {ident_name}), (ident_dir, {"receipt.json"}), (final, None)):
        if ni_lookup(root) != "present":
            continue
        try:
            entries = tm_list_names(root)
        except ModopsError:
            raise
        except OSError as exc:
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"managed folder cannot be listed ({type(exc).__name__})", "ROLLBACK_FAILED") from None
        if expected is not None and root == state_root and any(n != ident_name and not re.fullmatch(r"[0-9a-f]{12}-[0-9a-f]{12}", n) for n in entries):
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "unknown identity folder in .state", "ROLLBACK_FAILED")
        if expected is not None and root == ident_dir and any(not (n == "receipt.json" or TM_ATTEMPT.fullmatch(n)) for n in entries):
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "unknown identity-state entry", "ROLLBACK_FAILED")
    if ni_lookup(final) == "present":
        # Its own inventory is validated by replay; never adopt it merely because its name matches.
        pass
    return paths


def tm_receipt_state(path: Path, verified: set[str], budget: list) -> tuple[str, bytes | None]:
    state = ni_lookup(path)
    if state == "absent":
        return "absent", None
    if state != "present":
        return "unknown", None
    try:
        data, _ = tm_plain_file(path, TM_RECEIPT_LIMIT, "materializer receipt", budget)
    except ModopsError:
        return "unknown", None
    digest = hashlib.sha256(data).hexdigest()
    return ("ours", data) if digest in verified else ("unknown", data)


def tm_observe_state(paths: dict, identity: dict, mid: str, budget: list) -> dict:
    """Strict read-only classification of managed attempts, receipt precedence and output paths."""
    attempts = {}
    adir = paths["identity"]
    if ni_lookup(adir) == "present":
        for name in tm_list_names(adir):
            child = adir / name
            if child.name == "receipt.json":
                continue
            if not TM_ATTEMPT.fullmatch(child.name) or not tm_state_dir(child, child.name):
                raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"unknown or linked attempt entry {child.name}", "ROLLBACK_FAILED")
            names = tm_list_names(child)
            if any(n not in ("journal.jsonl", "stage", "rollback") for n in names):
                raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"unknown attempt content in {child.name}", "ROLLBACK_FAILED")
            jpath = child / "journal.jsonl"
            if ni_lookup(jpath) != "present":
                if names:
                    raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"attempt {child.name} lacks its journal", "ROLLBACK_FAILED")
                attempts[child.name] = {"events": [], "sha256": None, "dir": child, "stage": child / "stage", "rollback": child / "rollback"}
                continue
            events, digest = tm_journal_read(jpath, identity, mid, budget)
            # Existing components must be plain folders before any inspection/future recovery.
            for name in ("stage", "rollback"):
                p = child / name
                if ni_lookup(p) == "present" and not tm_state_dir(p, str(p)):
                    raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"{name} is not a plain folder", "ROLLBACK_FAILED")
            attempts[child.name] = {"events": events, "sha256": digest, "dir": child,
                                    "stage": child / "stage", "rollback": child / "rollback"}
    verified = {ev["receipt_sha256"] for a in attempts.values() for ev in a["events"] if ev["event"] == "VERIFIED"}
    rstate, raw = tm_receipt_state(paths["receipt"], verified, budget)
    if rstate == "unknown":
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "receipt is present but not bound by a VERIFIED journal", "ROLLBACK_FAILED")
    final_state = ni_lookup(paths["final"])
    if final_state == "unknown":
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "published output cannot be inspected", "ROLLBACK_FAILED")
    if final_state == "present" and not tm_state_dir(paths["final"], "published output"):
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "published output is not a plain folder", "ROLLBACK_FAILED")
    for name, attempt in attempts.items():
        events = attempt["events"]
        terminal = events[-1]["event"] if events else None
        stage_state, rollback_state = ni_lookup(attempt["stage"]), ni_lookup(attempt["rollback"])
        if stage_state == "present":
            raise ModopsError("MATERIALIZE_INTERRUPTED_STAGE", f"retained stage in {name} blocks retry; preserve for manual resolution", "ROLLBACK_FAILED")
        if stage_state != "absent" or rollback_state not in ("absent", "present"):
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", f"stage or rollback of {name} cannot be inspected; absence is not proven", "ROLLBACK_FAILED")
        if rollback_state == "present":
            entries = tm_list_names(attempt["rollback"], limit=1)
            if entries:
                raise ModopsError("MATERIALIZE_RETAINED_ROLLBACK", f"retained rollback output in {name} blocks retry", "ROLLBACK_FAILED")
        if terminal == "ROLLBACK_FAILED":
            raise ModopsError("MATERIALIZE_RETAINED_STATE", f"failed attempt {name} blocks retry", "ROLLBACK_FAILED")
    return {"attempts": attempts, "receipt_state": rstate, "receipt_raw": raw,
            "final_state": final_state, "verified": verified}


def tm_output_dirs(inv: dict) -> set[str]:
    result = set()
    for rel in inv:
        p = PureWindowsPath(rel).parent.as_posix()
        while p not in ("", "."):
            result.add(p)
            p = PureWindowsPath(p).parent.as_posix()
    return result


def tm_build_receipt(args, nested: StageReport, doc: dict, receipt: dict, projection: dict,
                     identity: dict, mid: str, attempt: str, final_id: tuple[int, int]) -> dict:
    binding = projection["source_binding"]
    allowed_counts = collections.Counter()
    for f in nested.findings:
        if f.get("severity") != "error" and f.get("code") in TM_ALLOWED_CODES:
            allowed_counts[f["code"]] += 1
    for h in nested.human_actions:
        if h.get("code") in TM_ALLOWED_CODES:
            match = re.match(r"^(\d+) case\(s\)", h.get("text", ""))
            allowed_counts[h["code"]] = max(allowed_counts[h["code"]], int(match.group(1)) if match else 1)
    gaps = list(TM_OUTPUT_GAPS)
    if doc.get("statuses", {}).get("record_layer") == "NOT_ANALYSED":
        gaps.append("RECORDS_NOT_ANALYSED")
    return {"schema": TM_RECEIPT, "status": "COMPLETE", "generation_ready": False, "runtime_ready": False,
            "accepted": False, "authorizes_generation": False, "identity": identity, "mid": mid,
            "install": {"target": str(args.target_mo2), "install_id": receipt["install_id"],
                        "attempt": receipt["attempt"], "receipt_sha256": binding["receipt_sha256"],
                        "journal_sha256": binding["journal_sha256"], "installer_sha256": receipt["installer"]["sha256"]},
            "profile": {"name": receipt["profile"]["name"], "dir_id": receipt["profile"]["dir_id"],
                        "list_sha256": binding["profile"]["list_sha256"], "enabled": binding["profile"]["enabled"],
                        "priority_basis": "actual profile == receipt"},
            "source_exclusivity": "NOT_ESTABLISHED", "snapshot": "TWO_READINGS_NOT_ATOMIC",
            "audit": {"auditor_sha256": doc["auditor"]["sha256"], "result": doc["result"],
                      "allowed_non_error_codes": dict(sorted(allowed_counts.items()))},
            "scope": {"id": TM_SCOPE, "roots": list(TM_ROOTS), "copied": sorted(TM_COPY_EXTENSIONS),
                      "excluded": sorted(TM_MESH_EXCLUDED),
                      "refused": ["all other in-scope extensions", "Pandora native/ directories", "tool payload outside mod/", ".bsa", ".ba2"],
                      "excluded_counts": projection["excluded_counts"]},
            "entries": projection["entries"],
            "destination": {"out_root": str(args.out_root), "folder": f"{receipt['install_id']}-{mid}",
                            "dir_id": list(final_id), "inventory": projection["inventory"],
                            "inventory_sha256": tm_inventory_sha(projection["inventory"])},
            "materializer": {"command": "materialize-trial-inputs", "sha256": sha256_file(Path(__file__))},
            "attempt": attempt, "gaps": gaps}


def tm_read_stored_receipt(path: Path, budget: list) -> dict:
    raw, _ = tm_plain_file(path, TM_RECEIPT_LIMIT, "materializer receipt", budget)
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "materializer receipt is malformed", "ROLLBACK_FAILED") from None
    if not isinstance(doc, dict) or doc.get("schema") != TM_RECEIPT or plan_json_bytes(doc) != raw:
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "materializer receipt schema or serialization is invalid", "ROLLBACK_FAILED")
    return doc


def tm_strict_equal(stored, expected) -> bool:
    """Deep equality that also requires identical types, so 0 never equals False and 10.0 never equals 10."""
    if isinstance(stored, dict) and isinstance(expected, dict):
        return stored.keys() == expected.keys() and all(tm_strict_equal(stored[k], expected[k]) for k in stored)
    if isinstance(stored, (list, tuple)) and isinstance(expected, (list, tuple)):
        return len(stored) == len(expected) and all(tm_strict_equal(a, b) for a, b in zip(stored, expected))
    return type(stored) is type(expected) and stored == expected


def tm_verify_replay(args, state: dict, nested: StageReport, doc: dict, source_receipt: dict,
                     projection: dict, identity: dict, mid: str) -> dict:
    if state["receipt_state"] != "ours":
        raise ModopsError("MATERIALIZE_REPLAY_MISMATCH", "no committed receipt exists for this identity")
    if state["final_state"] != "present":
        raise ModopsError("MATERIALIZE_REPLAY_MISMATCH", "receipt exists but its published output is absent")
    stored = tm_read_stored_receipt(Path(args.out_root) / TM_STATE_NAME / f"{identity['install_id']}-{mid}" / "receipt.json",
                                    tm_hash_budget(args))
    if plan_json_bytes(stored) != state["receipt_raw"]:
        raise ModopsError("MATERIALIZE_REPLAY_MISMATCH", "receipt changed between state classification and semantic read")
    receipt_digest = hashlib.sha256(state["receipt_raw"]).hexdigest()
    attempt_name = stored.get("attempt")
    if type(attempt_name) is not str or not TM_ATTEMPT.fullmatch(attempt_name):
        raise ModopsError("MATERIALIZE_REPLAY_MISMATCH", "stored receipt names a malformed attempt")
    committed_attempt = state["attempts"].get(attempt_name)
    if (not committed_attempt or not any(ev.get("event") == "VERIFIED" and ev.get("receipt_sha256") == receipt_digest
                                        for ev in committed_attempt["events"])):
        raise ModopsError("MATERIALIZE_REPLAY_MISMATCH", "receipt is not bound by VERIFIED in its named attempt")
    final = Path(args.out_root) / f"{identity['install_id']}-{mid}"
    st = os.lstat(final)
    expected = tm_build_receipt(args, nested, doc, source_receipt, projection, identity, mid, attempt_name, (st.st_dev, st.st_ino))
    if not tm_strict_equal(stored, expected):
        raise ModopsError("MATERIALIZE_REPLAY_MISMATCH", "stored receipt differs from fresh audit and reconstructed projection")
    try:
        tm_verify_tree(final, projection["inventory"], tm_hash_budget(args))
    except ModopsError as exc:
        raise ModopsError("MATERIALIZE_REPLAY_MISMATCH", f"committed output failed bounded verification ({exc.code})") from None
    if list(stored["destination"]["dir_id"]) != [st.st_dev, st.st_ino]:
        raise ModopsError("MATERIALIZE_REPLAY_MISMATCH", "published directory identity differs from receipt")
    return stored


def tm_owned_delete(root: Path, verifier: dict, pins: list) -> list[str]:
    """Delete only verifier-proven identities, children before parents, after rechecking each lstat identity."""
    removed = []
    files = verifier["files"]
    for rel in sorted(files, key=lambda x: (x.count("/"), x), reverse=True):
        path = root.joinpath(*rel.split("/"))
        tm_check_pins(pins)
        try:
            st = os.lstat(path)
            expected_id = verifier["identities"].get(rel)
            if (_acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or expected_id is None
                    or (st.st_dev, st.st_ino) != (expected_id[1], expected_id[2])):
                raise OSError("not the verified plain file identity")
            for i in range(1, len(rel.split("/"))):
                parent_rel = "/".join(rel.split("/")[:i])
                expected_parent = verifier["identities"].get(parent_rel)
                parent_st = os.lstat(root.joinpath(*parent_rel.split("/")))
                if (expected_parent is None or _acq_is_link(parent_st) or not stat.S_ISDIR(parent_st.st_mode)
                        or (parent_st.st_dev, parent_st.st_ino) != (expected_parent[1], expected_parent[2])):
                    raise OSError("verified parent identity changed")
            os.unlink(path)
        except OSError as exc:
            raise ModopsError("MATERIALIZE_ROLLBACK_FAILED", f"verified output could not be removed ({type(exc).__name__})", "ROLLBACK_FAILED") from None
        tm_check_pins(pins)
        removed.append(rel)
    for rel in sorted(verifier["dirs"], key=lambda x: (x.count("/"), x), reverse=True):
        path = root.joinpath(*rel.split("/"))
        tm_check_pins(pins)
        try:
            st = os.lstat(path)
            expected_id = verifier["identities"].get(rel)
            if (_acq_is_link(st) or not stat.S_ISDIR(st.st_mode) or expected_id is None
                    or (st.st_dev, st.st_ino) != (expected_id[1], expected_id[2])):
                raise OSError("not the verified plain directory identity")
            parent = path.parent
            parent_expected = verifier["identities"].get(parent.relative_to(root).as_posix()) if parent != root else None
            if parent != root:
                parent_st = os.lstat(parent)
                if (parent_expected is None or _acq_is_link(parent_st) or not stat.S_ISDIR(parent_st.st_mode)
                        or (parent_st.st_dev, parent_st.st_ino) != (parent_expected[1], parent_expected[2])):
                    raise OSError("verified parent identity changed")
            os.rmdir(path)
        except OSError as exc:
            raise ModopsError("MATERIALIZE_ROLLBACK_FAILED", f"verified folder could not be removed ({type(exc).__name__})", "ROLLBACK_FAILED") from None
        tm_check_pins(pins)
        removed.append(rel + "/")
    return removed


def tm_mkdir_owned(path: Path, pins: list, ledger: dict, pin: bool = True) -> tuple[int, int]:
    tm_check_pins(pins)
    tm_check_owned_parents(path, ledger)
    try:
        os.mkdir(path)
        st = os.lstat(path)
        if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
            raise OSError("created path is not a plain folder")
    except OSError as exc:
        raise ModopsError("MATERIALIZE_CREATE_FAILED", f"cannot create managed directory ({type(exc).__name__})") from None
    ident = (st.st_dev, st.st_ino)
    ledger[str(path)] = ("dir", *ident)
    if pin:
        pins.append((path, ident))
    tm_check_pins(pins)
    return ident


def tm_ledger_rollback(ledger: dict, pins: list) -> tuple[list[str], list[str]]:
    removed, kept = [], []
    for path_text, (kind, dev, ino) in sorted(ledger.items(), key=lambda item: item[0].count(os.sep), reverse=True):
        path = Path(path_text)
        try:
            tm_check_pins(pins)
            for parent in path.parents:
                owned = ledger.get(str(parent))
                if owned and owned[0] == "dir":
                    pst = os.lstat(parent)
                    if _acq_is_link(pst) or not stat.S_ISDIR(pst.st_mode) or (pst.st_dev, pst.st_ino) != (owned[1], owned[2]):
                        raise OSError("owned parent identity changed")
            st = os.lstat(path)
            if _acq_is_link(st) or (st.st_dev, st.st_ino) != (dev, ino):
                kept.append(path_text)
                continue
            if kind == "file" and stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
                path.unlink()
            elif kind == "dir" and stat.S_ISDIR(st.st_mode):
                path.rmdir()
            else:
                kept.append(path_text)
                continue
            removed.append(path_text)
            pins[:] = [(p, ident) for p, ident in pins if p != path]
            tm_check_pins(pins)
        except (OSError, ModopsError):
            kept.append(path_text)
    return removed, kept


def tm_state_signature(state: dict) -> tuple:
    return (state["receipt_state"], state["final_state"],
            tuple(sorted((name, attempt["sha256"], tuple(ev["event"] for ev in attempt["events"]))
                         for name, attempt in state["attempts"].items())))


def tm_lock_create(out: Path, identity: dict, mid: str, pins: list, budget: list) -> tuple[Path, tuple[int, int], bytes]:
    path = out / TM_LOCK_NAME
    payload = plan_json_bytes({"pid": os.getpid(), "started": utc_now(), "nonce": uuid.uuid4().hex,
                               "install_id": identity["install_id"], "mid": mid})
    # The known initial verification must fit before this function creates a lock;
    # its caller cannot clean up a lock until we return its proven identity.
    if len(payload) > budget[0]:
        raise ModopsError("AUDIT_LIMIT", "materializer lock verification exceeds the remaining hash budget")
    tm_check_pins(pins)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        st = os.fstat(fd)
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload); fh.flush(); os.fsync(fh.fileno())
    except OSError as exc:
        raise ModopsError("MATERIALIZE_LOCKED", f"cannot create exclusive output lock ({type(exc).__name__})") from None
    lock_id = (st.st_dev, st.st_ino)
    tm_check_pins(pins)
    data, current = tm_plain_file(path, 4096, "materializer lock", budget)
    if current != lock_id or data != payload:
        raise ModopsError("MATERIALIZE_LOCKED", "new lock identity or bytes changed", "ROLLBACK_FAILED")
    return path, lock_id, payload


def tm_lock_release(path: Path, ident: tuple[int, int], data: bytes, pins: list, budget: list) -> bool:
    try:
        tm_check_pins(pins)
        raw, current = tm_plain_file(path, 4096, "materializer lock", budget)
        st = os.lstat(path)
        if current != ident or raw != data or _acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            return False
        os.unlink(path)
        tm_check_pins(pins)
        return True
    except (OSError, ModopsError):
        return False


def tm_takeback_published(final: Path, attempt_dir: Path, inventory: dict, expected_dir_id: list,
                         pins: list, hash_budget: list) -> list[str]:
    """Move only a bounded-verified publication aside, re-prove it, then delete its verified ownership ledger."""
    initial = tm_verify_tree(final, inventory, hash_budget)
    if initial["dir_id"] != expected_dir_id:
        raise ModopsError("MATERIALIZE_ROLLBACK_FAILED", "published root differs from journaled identity", "ROLLBACK_FAILED")
    rollback = attempt_dir / "rollback"
    if ni_lookup(rollback) == "absent":
        tm_mkdir_owned(rollback, pins, {})
    elif ni_lookup(rollback) != "present" or not tm_state_dir(rollback, "rollback"):
        raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "rollback folder is not a plain directory", "ROLLBACK_FAILED")
    else:
        tm_pin_existing(rollback, pins)
    aside = rollback / "published"
    if ni_lookup(aside) != "absent":
        raise ModopsError("MATERIALIZE_ROLLBACK_FAILED", "rollback destination is occupied", "ROLLBACK_FAILED")
    final_stat = os.lstat(final)
    pins[:] = [(p, ident) for p, ident in pins if p != final]
    pins.append((final, tuple(expected_dir_id)))
    tm_check_pins(pins)
    try:
        os.rename(final, aside)
    except OSError as exc:
        raise ModopsError("MATERIALIZE_ROLLBACK_FAILED", f"cannot move published output to rollback ({type(exc).__name__})", "ROLLBACK_FAILED") from None
    pins[:] = [(p, ident) for p, ident in pins if p != final]
    pins.append((aside, tuple(expected_dir_id)))
    tm_check_pins(pins)
    try:
        proof = tm_verify_tree(aside, inventory, hash_budget)
        if proof["dir_id"] != expected_dir_id:
            raise ModopsError("MATERIALIZE_ROLLBACK_FAILED", "rollback copy identity changed", "ROLLBACK_FAILED")
        removed = tm_owned_delete(aside, proof, pins)
        tm_check_pins(pins)
        os.rmdir(aside)
        pins[:] = [(p, ident) for p, ident in pins if p != aside]
        if ni_lookup(aside) != "absent":
            raise ModopsError("MATERIALIZE_ROLLBACK_FAILED", "rollback output remains", "ROLLBACK_FAILED")
        return removed
    except ModopsError as exc:
        if exc.status == "ROLLBACK_FAILED":
            raise
        raise ModopsError("MATERIALIZE_ROLLBACK_FAILED", f"rollback output could not be proven ({exc.code})", "ROLLBACK_FAILED") from None


def tm_recover_published(state: dict, paths: dict, identity: dict, mid: str, pins: list, hash_budget: list) -> list:
    """Under the owned lock, remove only a fully verified journal-published folder whose receipt is proven absent."""
    if state["receipt_state"] != "absent" or state["final_state"] != "present":
        if state["final_state"] == "present" and state["receipt_state"] != "ours":
            raise ModopsError("MATERIALIZE_STATE_UNKNOWN", "published folder has no authoritative committed receipt", "ROLLBACK_FAILED")
        return []
    recovered_refs = {(ev["attempt"], ev["journal_sha256"])
                      for attempt in state["attempts"].values() for ev in attempt["events"] if ev["event"] == "RECOVERED"}
    candidates = [(name, attempt) for name, attempt in state["attempts"].items()
                  if (name, attempt["sha256"]) not in recovered_refs
                  and attempt["events"] and attempt["events"][-1]["event"] not in ("ROLLED_BACK", "ROLLBACK_FAILED", "COMMITTED")
                  and any(e["event"] == "PUBLISH" for e in attempt["events"])]
    if len(candidates) != 1:
        raise ModopsError("MATERIALIZE_RECOVERY_UNPROVEN", "published output has no unique journaled owner", "ROLLBACK_FAILED")
    name, attempt = candidates[0]
    tm_pin_existing(attempt["dir"], pins)
    event = next(e for e in attempt["events"] if e["event"] == "PUBLISH")
    removed = tm_takeback_published(paths["final"], attempt["dir"], event["inventory"]["files"],
                                    event["dir_id"], pins, hash_budget)
    return [{"attempt": name, "journal_sha256": attempt["sha256"], "removed": removed}]


def cmd_materialize_trial_inputs(args):
    """Phase-two bounded materialization transaction; all publication follows two unchanged full audits."""
    if not getattr(args, "materialize_guarded", False):
        tm_preflight_destinations(args)
    mo2 = Path(args.target_mo2)
    hash_budget = tm_hash_budget(args)
    instance_before = audit_instance_observe(mo2, [args.max_files], hash_budget)
    nested, audit_doc, source_receipt, projection = tm_nested_audit(args)
    tm_space_check(args, projection, copied=False)
    projection["source_binding"]["instance_observation"] = instance_before
    binding = projection["source_binding"]
    identity, mid = tm_identity(args, binding)
    out = Path(args.out_root)
    lock_path = out / TM_LOCK_NAME
    if ni_lookup(lock_path) != "absent":
        ni_fail("MATERIALIZE_LOCKED", "present or uninspectable materializer lock blocks check and execute")
    _, out_id, pins = tm_managed_root(out, False, None, hash_budget)
    paths = tm_layout(out, identity, mid, False, pins) if out_id is not None else {
        "state": out / TM_STATE_NAME, "identity": out / TM_STATE_NAME / f"{identity['install_id']}-{mid}",
        "final": out / f"{identity['install_id']}-{mid}",
        "receipt": out / TM_STATE_NAME / f"{identity['install_id']}-{mid}" / "receipt.json"}
    state = tm_observe_state(paths, identity, mid, hash_budget) if out_id is not None else {
        "attempts": {}, "receipt_state": "absent", "receipt_raw": None,
        "final_state": "absent" if ni_lookup(paths["final"]) == "absent" else "unknown", "verified": set()}
    report().sections.setdefault("materializer", {}).update({"identity": identity, "mid": mid, "projection": projection,
                                                               "preflight_state": tm_state_signature(state)})
    if state["final_state"] == "unknown":
        ni_fail("MATERIALIZE_STATE_UNKNOWN", "final output cannot be inspected", "ROLLBACK_FAILED")
    if state["receipt_state"] == "ours":
        stored = tm_verify_replay(args, state, nested, audit_doc, source_receipt, projection, identity, mid)
        report().sections.setdefault("materializer", {})["receipt"] = stored
        print("materialize-trial-inputs: committed identity replay verified; no writes")
        return 0
    if state["final_state"] == "present":
        # A known interrupted PUBLISH can be recovered only under --execute; check remains strictly read-only.
        if not args.execute:
            report().skipped = True
            report().add("MATERIALIZE_RECOVERY_REQUIRED", "warn", detail="published output has no committed receipt; execute is required for bounded recovery")
            return 0
    if not args.execute:
        report().skipped = True
        report().sections.setdefault("materializer", {}).update({"identity": identity, "mid": mid, "projection": projection,
                                                                     "state": "CHECK_ONLY", "readiness": False})
        print(f"materialize-trial-inputs: check-only; {projection['file_count']} files / {projection['bytes']} bytes; no writes")
        return 0
    # Bootstrap and lock only after every read-only gate and replay check has completed.
    _, boot_id, pins = tm_managed_root(out, True, pins, hash_budget)
    lock, lock_id, lock_bytes = tm_lock_create(out, identity, mid, pins, hash_budget)
    attempt_name = "attempt-" + datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    attempt_dir = paths["identity"] / attempt_name
    ledger = {}
    journal = attempt_dir / "journal.jsonl"
    committed = False
    try:
        # Distinct post-lock validator: only our exact lock object may differ from preflight.
        data, seen_id = tm_plain_file(lock, 4096, "owned materializer lock", hash_budget)
        if (seen_id != lock_id or data != lock_bytes or ni_lookup(lock_path) != "present"):
            raise ModopsError("MATERIALIZE_LOCKED", "post-lock ownership validation failed", "ROLLBACK_FAILED")
        tm_check_pins(pins)
        _, locked_root_id, _ = tm_managed_root(out, False, None, hash_budget)
        if locked_root_id != boot_id:
            raise ModopsError("MATERIALIZE_IDENTITY_CHANGED", "output root changed after lock acquisition", "ROLLBACK_FAILED")
        paths = tm_layout(out, identity, mid, True, pins)
        # Re-read state under lock; preflight state must remain stable, except that an absent out-root was bootstrapped.
        locked_state = tm_observe_state(paths, identity, mid, hash_budget)
        if tm_state_signature(locked_state) != tm_state_signature(state):
            raise ModopsError("MATERIALIZE_SOURCE_CHANGED", "managed state changed after lock acquisition")
        if ni_lookup(paths["final"]) == "present":
            recovered = tm_recover_published(locked_state, paths, identity, mid, pins, hash_budget)
        else:
            recovered = []
        tm_mkdir_owned(paths["identity"], pins, ledger) if ni_lookup(paths["identity"]) == "absent" else None
        tm_mkdir_owned(attempt_dir, pins, ledger)
        # The attempt directory and journal are durable recovery evidence, not rollback-owned payload.
        ledger.pop(str(attempt_dir), None)
        inv_sha = tm_inventory_sha(projection["inventory"])
        begin = {"event": "BEGIN", "schema": TM_JOURNAL, "identity": identity, "mid": mid,
                 "inventory_sha256": inv_sha, "file_count": projection["file_count"], "bytes": projection["bytes"],
                 "started": utc_now(), "attempt": attempt_name}
        tm_journal_append(journal, begin, pins, create_new=True)
        for item in recovered:
            tm_journal_append(journal, {"event": "RECOVERED", **item}, pins)
        stage = attempt_dir / "stage"
        stage_id = tm_mkdir_owned(stage, pins, ledger)
        tm_journal_append(journal, {"event": "STAGE_CREATED", "dir_id": list(stage_id)}, pins)
        copy_budget = [args.max_copy_mib << 20]
        for entry in projection["entries"]:
            parts = entry["dest"].split("/")
            parent = stage
            for segment in parts[:-1]:
                parent = parent / segment
                if ni_lookup(parent) == "absent":
                    tm_mkdir_owned(parent, pins, ledger, pin=False)
                elif ni_lookup(parent) != "present" or not ni_plain_dir(parent, str(parent), "MATERIALIZE_OUTPUT_UNPROVEN"):
                    raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", "staging parent is not a plain folder")
            src = mo2 / "mods" / entry["winner"]["folder"]
            src = src.joinpath(*entry["winner"]["src_rel"].split("/"))
            dst = parent / parts[-1]
            tm_copy_bounded(src, dst, entry["bytes"], entry["sha256"], hash_budget, copy_budget, ledger,
                            pins, args.min_free_mib << 20)
        # Fresh full audit after the copies; compare every receipt/profile/source binding and the exact projection.
        nested2, doc2, receipt2, projection2 = tm_nested_audit(args)
        tm_space_check(args, projection2, copied=True)
        instance_after = audit_instance_observe(mo2, [args.max_files], hash_budget)
        if instance_after != instance_before:
            raise ModopsError("MATERIALIZE_SOURCE_CHANGED", "target instance observation changed between audits")
        projection2["source_binding"]["instance_observation"] = instance_after
        if ni_lookup(Path(args.target_mo2) / "modops" / "new-installs" / NI_LOCK) != "absent":
            raise ModopsError("MATERIALIZE_INSTALL_LOCKED", "installer lock appeared after the second audit")
        try:
            require_tools_closed()
        except ModopsError as closed_exc:
            raise ModopsError("MATERIALIZE_TOOLS_RUNNING", str(closed_exc)) from None
        if projection2 != projection:
            raise ModopsError("MATERIALIZE_SOURCE_CHANGED", "second audit or receipt projection differs from pre-copy bindings")
        stage_proof = tm_verify_tree(stage, projection["inventory"], hash_budget)
        if stage_proof["dir_id"] != list(stage_id):
            raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", "staging root identity changed")
        if ni_lookup(paths["final"]) != "absent":
            raise ModopsError("MATERIALIZE_DESTINATION_EXISTS", "final destination already exists")
        materialized = tm_build_receipt(args, nested2, doc2, receipt2, projection2, identity, mid, attempt_name, stage_id)
        raw_receipt = plan_json_bytes(materialized)
        if len(raw_receipt) > TM_RECEIPT_LIMIT:
            raise ModopsError("MATERIALIZE_RECEIPT_LIMIT", "constructed receipt exceeds its bounded read limit")
        digest = hashlib.sha256(raw_receipt).hexdigest()
        tm_journal_append(journal, {"event": "PUBLISH", "dir_id": list(stage_id),
                                    "inventory": {"files": projection["inventory"], "dirs": stage_proof["dirs"]}}, pins)
        tm_check_pins(pins)
        try:
            os.rename(stage, paths["final"])
        except OSError as exc:
            raise ModopsError("MATERIALIZE_PUBLISH_FAILED", f"cannot publish staging folder ({type(exc).__name__})") from None
        # Rewrite creation ledger paths after same-volume rename; exact inode ownership is retained.
        for old in list(ledger):
            if old == str(stage) or old.startswith(str(stage) + os.sep):
                ent = ledger.pop(old)
                ledger[str(paths["final"]) + old[len(str(stage)):]] = ent
        pins[:] = [(p, ident) for p, ident in pins if p != stage and not str(p).startswith(str(stage) + os.sep)]
        tm_check_pins(pins)
        final_stat = os.lstat(paths["final"])
        pins.append((paths["final"], (final_stat.st_dev, final_stat.st_ino)))
        if (final_stat.st_dev, final_stat.st_ino) != stage_id:
            raise ModopsError("MATERIALIZE_PUBLISH_FAILED", "published folder identity changed", "ROLLBACK_FAILED")
        tm_journal_append(journal, {"event": "PUBLISHED", "dir_id": list(stage_id)}, pins)
        final_proof = tm_verify_tree(paths["final"], projection["inventory"], hash_budget)
        if final_proof["dir_id"] != list(stage_id) or final_proof["files"] != projection["inventory"]:
            raise ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", "post-publish verification differs from stage identity/inventory")
        if list(materialized["destination"]["dir_id"]) != [final_stat.st_dev, final_stat.st_ino]:
            raise ModopsError("MATERIALIZE_PUBLISH_FAILED", "published identity differs from receipt prebinding")
        tm_journal_append(journal, {"event": "VERIFIED", "receipt_sha256": digest}, pins)
        tm_write_new(paths["receipt"], raw_receipt, pins)
        committed = True  # receipt creation is the commit point
        report().sections.setdefault("materializer", {})["receipt"] = materialized
        tm_journal_append(journal, {"event": "COMMITTED", "receipt_sha256": digest}, pins)
        report().outputs[str(paths["receipt"])] = digest
        print(f"materialize-trial-inputs: COMPLETE; {projection['file_count']} files / {projection['bytes']} bytes; readiness false")
    except BaseException as exc:
        try:
            valid_events, _ = tm_journal_read(journal, identity, mid, hash_budget)
            journal_unknown = False
        except ModopsError:
            valid_events, journal_unknown = [], True
        rstate, _ = tm_receipt_state(paths["receipt"], {ev["receipt_sha256"] for ev in valid_events if ev.get("event") == "VERIFIED"},
                                   hash_budget)
        if rstate == "ours":
            committed = True
            report().add("MATERIALIZE_COMMIT_UNRECORDED", "warn", detail="receipt commit point is bound; output retained")
        elif rstate == "unknown" or journal_unknown:
            report().add("MATERIALIZE_STATE_UNKNOWN", "error", detail="receipt/journal state cannot prove safe rollback; output retained", escalate="ROLLBACK_FAILED")
        else:
            removed, kept = [], []
            events = valid_events
            publish = next((ev for ev in events if ev.get("event") == "PUBLISH"), None)
            if publish and ni_lookup(paths["final"]) == "present":
                try:
                    removed = tm_takeback_published(paths["final"], attempt_dir, publish["inventory"]["files"],
                                                    publish["dir_id"], pins, hash_budget)
                    for path_text in list(ledger):
                        if path_text == str(paths["final"]) or path_text.startswith(str(paths["final"]) + os.sep):
                            ledger.pop(path_text)
                except BaseException as rollback_exc:
                    kept.append(str(paths["final"] if ni_lookup(paths["final"]) != "absent" else attempt_dir / "rollback" / "published"))
                    try:
                        tm_journal_append(journal, {"event": "ROLLBACK_FAILED", "code": getattr(rollback_exc, "code", type(rollback_exc).__name__),
                                                    "removed": removed, "kept": kept}, pins)
                    except BaseException:
                        kept.append(str(journal))
            else:
                removed, kept = tm_ledger_rollback(ledger, pins)
                owned = set(ledger)
                pins[:] = [(p, ident) for p, ident in pins if str(p) not in owned]
            if kept:
                try:
                    events = tm_safe_events(journal, hash_budget)
                    if events and events[-1]["event"] not in ("ROLLED_BACK", "ROLLBACK_FAILED", "COMMITTED"):
                        tm_journal_append(journal, {"event": "ROLLBACK_FAILED", "code": getattr(exc, "code", type(exc).__name__),
                                                    "removed": removed, "kept": kept}, pins)
                except BaseException:
                    kept.append(str(journal))
                report().add("MATERIALIZE_ROLLBACK_FAILED", "error", detail=f"unproven output retained: {kept}", escalate="ROLLBACK_FAILED")
            else:
                try:
                    events = tm_safe_events(journal, hash_budget)
                    if events and events[-1]["event"] not in ("ROLLED_BACK", "ROLLBACK_FAILED", "COMMITTED"):
                        tm_journal_append(journal, {"event": "ROLLED_BACK", "code": getattr(exc, "code", type(exc).__name__),
                                                    "removed": removed}, pins)
                except BaseException:
                    report().add("MATERIALIZE_ROLLBACK_FAILED", "error", detail="rollback completed but its journal is not durable",
                                 escalate="ROLLBACK_FAILED")
                if isinstance(exc, ModopsError):
                    report().record_error(exc)
                else:
                    report().add("MATERIALIZE_FAILED", "error", detail=f"{type(exc).__name__}: {exc}")
    finally:
        if not tm_lock_release(lock, lock_id, lock_bytes, pins, hash_budget):
            report().add("MATERIALIZE_LOCK_LEFT", "error", detail="lock ownership changed; lock left in place")
    return 0


def tm_safe_events(path: Path, budget: list) -> list[dict]:
    try:
        data, _ = tm_plain_file(path, TM_JOURNAL_LIMIT, "materializer journal", budget)
        return [json.loads(line) for line in data.splitlines() if line]
    except (ModopsError, ValueError, RecursionError):
        return []


def audit_destinations(args):
    """Check every path of audit-new-trial before any input is read and before the report writer exists. Protected-root
    discovery has its own byte budget and reads ModOrganizer.ini through the bounded audit reader; inability to establish
    those roots aborts before report authorization. Remaining report checks match install-new-modlist."""
    for key, lo, hi in (("max_files", 1, 100_000_000), ("max_hash_mib", 1, NEW_PLAN_MIB)):
        if not lo <= getattr(args, key) <= hi:
            ni_fail("AUDIT_ARGS_INVALID", f"--{key.replace('_', '-')} must be from {lo} to {hi}")
    hashes = [args.max_hash_mib << 20]
    named = [(f"--{label.replace('_', '-')}", text) for label in ("report", "target_mo2", "receipt", "plan", "candidates")
             if (text := getattr(args, label, None))]
    roots = ni_named_roots(named)
    inputs = [(f"--{label}", Path(text)) for label in ("receipt", "plan", "candidates") if (text := getattr(args, label, None))]
    protected = audit_protected_roots(Path(args.target_mo2), hashes)
    ni_report_guard(args, "AUDIT", roots, protected, inputs)
    args.audit_hash_budget = hashes
    args.audit_guarded = True


def cmd_audit_new_trial(args):
    """Read-only audit of one COMPLETE install-new-modlist receipt: the receipt and its journal, the installed bytes, the
    trial profile as it is now and the loose-file layer by actual MO2 priority. Writes nothing but --report; it locks,
    extracts, installs, generates, launches and changes nothing, and it authorizes no write, promotion or cleanup."""
    if not getattr(args, "audit_guarded", False):
        audit_destinations(args)
    try:
        audit_run(args)
    except (_AuditShape, _AuditChanged) as exc:
        raise ModopsError("AUDIT_SNAPSHOT_CHANGED", f"a file changed, or was no longer the plain file it was, while it was read "
                          f"({exc}); nothing was written but the report") from None
    except OSError as exc:
        raise ModopsError("AUDIT_IO_FAILED", f"a file or folder could not be inspected or read ({type(exc).__name__}: "
                          f"{exc.strerror or exc}); nothing was written but the report") from None
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, RecursionError, struct.error) as exc:
        raise ModopsError("AUDIT_UNEXPECTED_SHAPE", f"an input had a shape this auditor does not model ({type(exc).__name__}); "
                          "nothing was written but the report") from None


def audit_receipt(args, doc: dict, hashes: list) -> tuple:
    """(target, receipt, its SHA256, its path, the installation id) once --receipt is exactly
    <target>/modops/new-installs/<id>/receipt.json, every folder on the way is a plain folder, and the receipt is a plain
    file in install-new-modlist's exact serialization and shape for this target. Nothing elsewhere is read. The receipt
    is read once, charged against the byte budget first and bounded."""
    given = Path(args.target_mo2)
    if not ni_plain_dir(given, "--target-mo2", "AUDIT_TARGET_INVALID"):
        ni_fail("AUDIT_TARGET_INVALID", "--target-mo2 does not exist")
    mo2 = given.resolve()
    for sub in ("mods", "profiles", "modops", "modops/new-installs"):
        if not ni_plain_dir(mo2.joinpath(*sub.split("/")), f"--target-mo2 {sub}", "AUDIT_TARGET_INVALID"):
            ni_fail("AUDIT_TARGET_INVALID", f"--target-mo2 has no {sub} folder, so it holds no install-new-modlist receipt")
    supplied = Path(args.receipt)
    iid = supplied.parent.name
    rpath = mo2 / "modops" / "new-installs" / iid / "receipt.json"
    if supplied.name != "receipt.json" or not re.fullmatch(r"[0-9a-f]{12}", iid) or _acq_key(supplied) != _acq_key(rpath):
        ni_fail("AUDIT_RECEIPT_LOCATION", "--receipt must be modops/new-installs/<installation id>/receipt.json of --target-mo2; "
                "a receipt anywhere else is not read")
    if not ni_plain_dir(rpath.parent, f"modops/new-installs/{iid}", "AUDIT_RECEIPT_LOCATION"):
        ni_fail("AUDIT_RECEIPT_LOCATION", f"modops/new-installs/{iid} does not exist")
    found = ni_lookup(rpath)
    if found != "present":
        ni_fail("AUDIT_RECEIPT_MISSING" if found == "absent" else "AUDIT_RECEIPT_UNREADABLE",
                "receipt.json is absent" if found == "absent" else "receipt.json cannot be inspected; inaccessible is not absent")
    try:
        raw = audit_read(rpath, hashes, NI_JOURNAL_LIMIT, "receipt.json")
    except _AuditShape as exc:
        ni_fail("AUDIT_RECEIPT_INVALID", f"receipt.json {exc}; it is not a receipt install-new-modlist writes")
    except _AuditChanged:
        ni_fail("AUDIT_SNAPSHOT_CHANGED", "receipt.json changed while it was read")
    except OSError as exc:
        ni_fail("AUDIT_RECEIPT_UNREADABLE", f"receipt.json cannot be read ({exc.strerror or type(exc).__name__}); inaccessible "
                "is not absent")
    try:
        receipt, binding = plan_input(rpath, "receipt.json", limit=NI_JOURNAL_LIMIT, data=raw)
    except ModopsError as exc:
        ni_fail("AUDIT_RECEIPT_INVALID", f"{exc}; it is not a receipt install-new-modlist writes")
    sha = binding["sha256"]
    report().inputs[str(rpath)] = sha
    doc["receipt"] = {"path": str(rpath), "bytes": binding["bytes"], "sha256": sha, "install_id": iid}
    if not isinstance(receipt, dict) or receipt.get("schema") != NI_RECEIPT:
        ni_fail("AUDIT_RECEIPT_UNSUPPORTED", f"receipt.json is not a {NI_RECEIPT} document; this auditor reads only that schema")
    if hashlib.sha256(plan_json_bytes(receipt)).hexdigest() != sha:
        ni_fail("AUDIT_RECEIPT_INVALID", "receipt.json is not in the exact serialization install-new-modlist writes; it was edited")
    why = audit_receipt_problem(receipt, mo2, iid)
    if why:
        ni_fail("AUDIT_RECEIPT_INVALID", f"receipt.json {why}")
    return mo2, receipt, sha, rpath, iid


def audit_run(args):
    """The audit behind cmd_audit_new_trial, in this order: the receipt (location, serialization, shape); the trial
    profile's first snapshot; the state folder and the receipt's journal binding; the optional original inputs; every
    installed byte; the profile against the receipt; facts derived again from the bytes; the loose-file layer; the rest of
    the instance; then a second reading of everything the verdict rests on, which must match the first. Every byte read
    from a file, in either reading, is charged against --max-hash-mib before it is read."""
    notes = _AuditNotes()
    doc = {"schema": AUDIT_SCHEMA, "result": "STOPPED", "accepted": False, "runtime_ready": False, "authorizes_write": False,
           "statuses": {"input_integrity": "FAIL", "content_integrity": "NOT_EVALUATED", "profile": "NOT_EVALUATED",
                        "plugin_order": "NOT_EVALUATED", "loose_layer": "NOT_EVALUATED", "container_layer": "NOT_EVALUATED",
                        "record_layer": "NOT_EVALUATED", "plan_mapping": "NOT_SUPPLIED", "candidate_declarations": "NOT_SUPPLIED",
                        "global_conflict_analysis": "INCOMPLETE", "runtime": "NOT_QUALIFIED"},
           "auditor": {"command": "audit-new-trial", "sha256": sha256_file(Path(__file__))}}
    report().sections["audit"] = doc
    st = doc["statuses"]
    budget = [args.max_files]
    hashes = getattr(args, "audit_hash_budget", [args.max_hash_mib << 20])
    mo2, receipt, sha, rpath, iid = audit_receipt(args, doc, hashes)
    doc["receipt"] |= {"attempt": receipt["attempt"], "trial": receipt["trial"]}
    doc["producer"] = {"command": "install-new-modlist", "sha256": receipt["installer"]["sha256"],
                       "note": "the SHA256 the receipt claims for the modops.py that installed it: provenance, not authentication"}
    doc["auditor"]["same_build_as_producer"] = doc["auditor"]["sha256"] == receipt["installer"]["sha256"]
    mods, profile = receipt["mods"], receipt["profile"]["name"]
    pdir, pid = mo2 / "profiles" / profile, receipt["profile"]["dir_id"]
    before = audit_profile_snapshot(pdir, pid, budget, hashes)  # the mutable profile first; compared again after every other read
    names = {"mods": {m["folder"] for m in mods}, "profile": profile}
    raw = {}
    try:
        seen_state = audit_state_observe(rpath.parent, budget, hashes, raw)
    except (_AuditShape, _AuditChanged, OSError) as exc:
        ni_fail("AUDIT_STATE_INVALID", f"modops/new-installs/{iid} cannot be read as install-new-modlist's state folder ({exc})")
    state = audit_state(seen_state, raw, iid, names, receipt["attempt"])
    if state["unresolved"]:
        ni_fail("AUDIT_ATTEMPT_UNRESOLVED", f"{', '.join(state['unresolved'])} of this installation is unresolved (no COMMITTED or "
                "ROLLED_BACK, not recovered); its folders may be half published")
    doc["receipt"]["journal"] = audit_journal(state, receipt, sha)
    journal = rpath.parent / receipt["attempt"] / "journal.jsonl"
    report().inputs[str(journal)] = state["attempts"][receipt["attempt"]]["sha"]
    doc["state"] = {"journals": {name: a["sha"] for name, a in sorted(state["attempts"].items())},
                    "recovered": state["recovered"], "unknown_entries": state["unknown"]}
    if doc["receipt"]["journal"] == "VERIFIED":
        report().add("AUDIT_COMMIT_UNRECORDED", "info", receipt["attempt"], "the attempt stopped after publishing the receipt and "
                     "before recording COMMITTED; the journal's VERIFIED SHA256 binds it")
    for name in state["unknown"]:
        report().add("AUDIT_STATE_UNKNOWN_ENTRY", "warn", name, "not made by install-new-modlist; not read, not adopted")
    for name in state["abandoned"]:
        report().add("AUDIT_ATTEMPT_ABANDONED", "info", name, "stopped before its journal began; nothing of it was published")
    for name in state["torn"]:
        report().add("AUDIT_JOURNAL_TORN", "warn", name, "its journal's last line has no newline (a crash while writing it); "
                     "that line is not read, as the installer does not read it")
    for text in state["dangling"]:
        report().add("AUDIT_RECOVERY_UNREFERENCED", "warn", "state folder", f"{text}; the record proves nothing and is not used")
    declared, originals = {}, {}
    if args.plan:
        declared["plan"], originals["--plan"] = audit_plan(Path(args.plan), receipt, hashes)
        st["plan_mapping"] = "CHECKED"
    if args.candidates:
        declared["candidates"], originals["--candidates"] = audit_candidates(Path(args.candidates), receipt, hashes)
        st["candidate_declarations"] = "CHECKED"
    st["input_integrity"] = "PASS"

    verified = [v for m in mods if (v := audit_mod(mo2, m, iid, budget, hashes, notes))]
    content_ok = len(verified) == len(mods)
    st["content_integrity"] = ("FAIL" if not content_ok else "METADATA_REWRITTEN" if any(v["meta"] == "REWRITTEN" for v in verified)
                               else "PASS")
    doc["mods"] = [{"id": m["id"], "folder": m["folder"], "files": len(m["inventory"]["files"]),
                    "bytes": sum(s for s, _ in m["inventory"]["files"].values()),
                    "meta_ini": next((v["meta"] for v in verified if v["id"] == m["id"]), "NOT_VERIFIED")} for m in mods]
    closure = {}
    for m in mods:
        closure[m["id"]] = set(m["after"]).union(*(closure[a] for a in m["after"]))
    active = audit_profile(before, receipt, notes, doc)
    st["profile"] = "FAIL" if doc["profile"]["errors"] else "NEEDS_HUMAN" if doc["profile"]["decisions"] else "PASS"
    facts, late, generation_info = {}, [], {}
    if content_ok:
        for v in verified:
            plugins, skse, bad, changed = audit_facts(v["path"], v["inventory"], hashes)
            facts[v["id"]] = {"plugins": plugins, "skse": skse}
            for b in bad:
                notes.error("AUDIT_PLUGIN_MALFORMED", v["folder"], b)
            late += [f"mods/{v['folder']}/{rel}" for rel in changed]
            rec = next(m for m in mods if m["id"] == v["id"])
            if (rec["plugins"], rec["skse"]) != (plugins, skse):
                report().add("AUDIT_FACTS_DIFFER", "warn", v["folder"], "this auditor derives other plugin or SKSE facts from the "
                             "same bytes than the receipt records; the auditor's own facts are used")
            for d in skse:
                if d["verdict"] in ("REJECT", "LEGACY_SE_ONLY"):
                    notes.error("AUDIT_SKSE_REJECT", f"{v['folder']}/{d['file']}", f"SKSE 2.3.1 would refuse it on 1.7.104 "
                                f"({d['detail'] or 'legacy SE-only plugin'})")
        audit_plugin_order(verified, facts, active, closure, notes, doc)
        st["plugin_order"] = "FAIL" if doc["plugin_order"]["errors"] else "PASS"
        audit_declarations(declared, facts, notes)
        enabled, by_folder = doc["profile"].get("enabled", []), {v["folder"]: v for v in verified}
        order = enabled if sorted(enabled) == sorted(by_folder) else receipt["modlist_priority"]
        doc["loose_layer"] = lo = audit_loose([by_folder[f] for f in order], closure, notes)
        doc["loose_layer"]["priority"] = "actual profile" if order is enabled else "receipt (the profile's differs; see profile)"
        st["loose_layer"] = ("NEEDS_HUMAN" if lo["differing"] or lo["file_folder_clashes"] else
                             "IDENTICAL_OVERLAPS_ONLY" if lo["identical"] else "NO_OVERLAP")
        generation_inputs, generation_info = audit_generation_inputs(verified, lo, hashes, order,
                                                                      "actual profile" if order is enabled else "receipt (profile mismatch)")
        doc["generation_inputs"] = generation_inputs
        containers = sorted(f"{v['folder']}/{rel}" for v in verified for rel in v["inventory"] if rel.lower().endswith((".bsa", ".ba2")))
        plugin_count = sum(len(f["plugins"]) for f in facts.values())
        doc["containers"] = containers
        st["container_layer"] = "NOT_ANALYSED" if containers else "NOT_APPLICABLE"
        st["record_layer"] = "NOT_ANALYSED" if plugin_count > 1 else "NOT_APPLICABLE"
        if containers:
            notes.human("AUDIT_CONTAINERS_NOT_PARSED", f"{len(containers)} archives", "BSA/BA2 contents are not listed or compared "
                        "here; they can collide with loose files and with each other (" + ", ".join(containers[:6]) + ")")
        if plugin_count > 1:
            notes.human("AUDIT_RECORDS_NOT_ANALYSED", f"{plugin_count} plugins", "record conflicts between the trial's plugins "
                        "are not parsed here; no record-level PASS follows from this audit")
    seen_instance = audit_instance_observe(mo2, budget, hashes)
    audit_instance(seen_instance, iid, names["mods"], profile, notes, doc,
                   {ni_key(rel.split("/")) for v in verified for rel in v["inventory"]})

    # The second reading: everything the verdict rests on, charged again, with a fresh entry budget of the same size
    drift, limited, final = collections.defaultdict(list), [], [args.max_files]
    if late:
        drift["content"] += [f"{rel} changed after it was verified" for rel in late]

    def again(kind, subject, read, expect):
        try:
            if read() == expect:
                return
            why = "changed while the audit read the trial"
        except ModopsError as exc:
            if exc.code == "AUDIT_LIMIT":
                limited.append(subject)
            why = f"could not be read again ({exc.code}: {str(exc)[:160]})"
        except (OSError, _NiForeign, _AuditShape, _AuditChanged) as exc:
            why = f"could not be read again ({type(exc).__name__}: {str(exc)[:160]})"
        drift[kind].append(f"{subject} {why}")

    def rehash(path, limit, label, follow=False):
        return hashlib.sha256(audit_read(path, hashes, limit, label, follow=follow)).hexdigest()
    again("profile", f"profiles/{profile}", lambda: audit_profile_snapshot(pdir, pid, final, hashes), before)
    for v in verified:
        again("content", f"mods/{v['folder']}", lambda v=v: audit_tree_again(v["path"], v["dir_id"], final), v["walk"])
    for (folder, rel), expected in generation_info.items():
        v = next(v for v in verified if v["folder"] == folder)
        def reread_generation_info(v=v, rel=rel):
            raw = audit_read(v["path"].joinpath(*rel.split("/")), hashes, NI_INI_LIMIT, rel)
            return hashlib.sha256(raw).hexdigest()
        again("content", f"mods/{folder}/{rel}", reread_generation_info, expected)
    again("input", "receipt.json", lambda: rehash(rpath, NI_JOURNAL_LIMIT, "receipt.json"), sha)
    again("input", f"modops/new-installs/{iid} (its entries, attempt folders and every journal)",
          lambda: audit_state_observe(rpath.parent, final, hashes), seen_state)
    for label, (path, digest) in originals.items():
        again("input", label, lambda path=path, label=label: rehash(path, NEW_PLAN_INPUT_LIMIT, label, True), digest)
    try:
        now_instance = audit_instance_observe(mo2, final, hashes)
    except (ModopsError, OSError) as exc:
        if isinstance(exc, ModopsError) and exc.code == "AUDIT_LIMIT":
            limited.append("the rest of the instance")
        now_instance = {}
    for kind, part, subject in (("overwrite", "overwrite", "overwrite"), ("mo2_ini", "ini", "ModOrganizer.ini"),
                                ("listing", "listings", "the mods and profiles folder listings")):
        again(kind, subject, lambda part=part: now_instance.get(part), seen_instance[part])
    doc["gaps"] = audit_gaps(doc, receipt, facts, verified, declared)
    if any(drift.values()):
        audit_invalidate(doc, drift, limited, notes)
    doc["counts"] = notes.close()
    doc["result"] = "FAIL" if notes.failed() else "NEEDS_HUMAN" if report().human_actions else "PASS"
    print(f"{profile}: audit {doc['result']} - input {st['input_integrity']}, content {st['content_integrity']}, profile "
          f"{st['profile']}, loose layer {st['loose_layer']}, containers {st['container_layer']}, records {st['record_layer']}; "
          "global conflict analysis INCOMPLETE; not runtime-ready, not accepted, authorizes nothing")


def audit_tree_again(path: Path, dir_id: list, budget: list) -> dict:
    """The (size, time) walk of a verified mod folder at the second reading, once it is still the same plain folder: a
    link, reparse point or another folder object there is never listed or followed."""
    st = os.lstat(win_long(path))
    if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode) or [st.st_dev, st.st_ino] != dir_id:
        raise _AuditShape("is a link, not a folder, or another folder object now")
    return audit_walk(path, budget)


def audit_invalidate(doc: dict, drift: dict, limited: list, notes: _AuditNotes):
    """Record what changed (or could not be read again) between the two readings: an error per kind, the kind's own
    status FAIL (the receipt, journals, state folder or originals: input_integrity), and every layer verdict derived from
    it INVALIDATED unless it is already FAIL, NOT_EVALUATED or NOT_SUPPLIED. The observations stay in the report as
    diagnostics only."""
    st, was = doc["statuses"], {}
    for kind, items in sorted(drift.items()):
        notes.error("AUDIT_SNAPSHOT_CHANGED", "; ".join(items[:6]), "changed, or could not be read again, while the audit read "
                    "the trial; this audit does not describe the trial as it is now. Close MO2 and every tool, then audit again")
    if limited:
        notes.error("AUDIT_LIMIT", ", ".join(limited[:6]), "the second reading would exceed --max-hash-mib or --max-files, so "
                    "it could not confirm the first; every pass is charged")
    for kind in sorted(drift):
        own, derived = AUDIT_DRIFT[kind]
        if own:
            was.setdefault(own, st[own])
            st[own] = "FAIL"
        for key in derived:
            if st[key] not in ("FAIL", "NOT_EVALUATED", "NOT_SUPPLIED", "INVALIDATED"):
                was.setdefault(key, st[key])
                st[key] = "INVALIDATED"
    if drift.keys() & {"content", "profile", "input"} and "generation_inputs" in doc:
        doc["generation_inputs"]["status"] = "INVALIDATED"
        doc["generation_inputs"]["verification"] = "INVALIDATED"
        doc["generation_inputs"]["readiness"] = "NOT_READY"
        doc["generation_inputs"]["invalidated_by"] = "; ".join(sorted(drift.keys() & {"content", "profile", "input"})) + (
            " changed or could not be re-read; priority, receipt binding and discovery/input diagnostics are not current")
    doc["invalidated"] = {"changed": {kind: items for kind, items in sorted(drift.items())}, "statuses_before": was,
                          "note": "the observations in this section are diagnostics only: they describe no consistent state "
                                  "of the trial, and no verdict of a layer listed here may be relied on"}
    doc["gaps"].append("OBSERVATIONS_INVALIDATED: " + ", ".join(sorted(drift)) + " changed or could not be read again during "
                       "the audit; the layer verdicts derived from them are INVALIDATED")


def audit_plan(path: Path, r: dict, hashes: list) -> tuple:
    """The original plan, used only when its exact bytes are the ones the receipt binds and its install inputs, order,
    dependencies, bindings and gaps are the receipt's. It is never computed again. It is read once, charged against the
    byte budget first and bounded. Returns ({id: plan selection}, (its path, its SHA256))."""
    try:
        raw = audit_read(path, hashes, NEW_PLAN_INPUT_LIMIT, "--plan", follow=True)
        plan, binding = plan_input(path, "--plan", allow_null=True, data=raw)
    except (_AuditShape, _AuditChanged, OSError) as exc:
        ni_fail("AUDIT_PLAN_INVALID", f"--plan: {path.name} {getattr(exc, 'strerror', None) or exc}")
    except ModopsError as exc:
        ni_fail("AUDIT_PLAN_INVALID", str(exc))
    report().inputs[str(path)] = binding["sha256"]
    if (binding["bytes"], binding["sha256"]) != (r["plan"]["bytes"], r["plan"]["sha256"]):
        ni_fail("AUDIT_PLAN_OTHER", "--plan is not the plan the receipt binds (its bytes or SHA256 differ); nothing of it is used")
    mods = r["mods"]
    inputs = [{"id": m["id"], "name": m["name"], "version": m["version"], "archive": m["archive"]["file_name"],
               "sha256": m["archive"]["sha256"], "fomod": m["fomod"], "choose": m["choices"], "state": "enable", "after": m["after"]}
              for m in mods]
    deps = plan.get("dependencies") if isinstance(plan, dict) else None
    sel = plan.get("selected") if isinstance(plan, dict) else None
    ok = (isinstance(plan, dict) and plan.get("schema") == NEW_PLAN_SCHEMA and plan.get("plan_id") == r["plan"]["plan_id"]
          and plan.get("status") == "SELECTED" and plan.get("planner") == {"command": "plan-new-modlist", "sha256": r["installer"]["sha256"]}
          and plan.get("inputs") == r["inputs"] and plan.get("catalogue") == r["catalogue"] and plan.get("gaps") == r["plan_gaps"]
          and plan.get("install_order") == [m["id"] for m in mods] and plan.get("install_inputs") == inputs
          and isinstance(plan.get("target"), dict) and plan["target"].get("inspected") is True
          and isinstance(deps, list) and all(_audit_object(d, ("from", "to")) and _audit_strings([d["from"], d["to"]]) for d in deps)
          and sorted((d["from"], d["to"]) for d in deps) == sorted((m["id"], a) for m in mods for a in m["after"])
          and isinstance(sel, list) and [s.get("id") if isinstance(s, dict) else None for s in sel] == [m["id"] for m in mods]
          and all(type(s.get("skse_plugins")) is bool and isinstance(s.get("resources"), dict)
                  and all(_audit_count(s["resources"].get(k)) for k in ("full_plugins", "light_plugins"))
                  and s["resources"].get("basis") in ("declared-estimate", "measured") for s in sel))
    if not ok:
        ni_fail("AUDIT_PLAN_MISMATCH", "--plan has the bytes the receipt binds, but its install inputs, order, dependencies, "
                "bindings, gaps or selections are not the receipt's (or not a shape this auditor reads); the receipt, its journal "
                "or the plan was changed")
    return {s["id"]: s for s in sel}, (path, binding["sha256"])


def audit_candidates(path: Path, r: dict, hashes: list) -> tuple:
    """The original candidates file, used only when its exact bytes are the ones the receipt binds. Only the fields the
    declaration checks need are read, with their own strict shape; the planner is never run. It is read once, charged
    against the byte budget first and bounded. Returns ({id: candidate}, (its path, its SHA256))."""
    try:
        raw = audit_read(path, hashes, NEW_PLAN_INPUT_LIMIT, "--candidates", follow=True)
        data, binding = plan_input(path, "--candidates", data=raw)
    except (_AuditShape, _AuditChanged, OSError) as exc:
        ni_fail("AUDIT_CANDIDATES_INVALID", f"--candidates: {path.name} {getattr(exc, 'strerror', None) or exc}")
    except ModopsError as exc:
        ni_fail("AUDIT_CANDIDATES_INVALID", str(exc))
    report().inputs[str(path)] = binding["sha256"]
    bound = r["inputs"]["candidates"]
    if (binding["bytes"], binding["sha256"]) != (bound["bytes"], bound["sha256"]):
        ni_fail("AUDIT_CANDIDATES_OTHER", "--candidates is not the file the receipt binds (its bytes or SHA256 differ)")
    listed = data.get("candidates") if isinstance(data, dict) and data.get("schema") == NEW_PLAN_CANDIDATES else None
    out = {}
    for m in r["mods"]:
        same = [c for c in listed if isinstance(c, dict) and c.get("id") == m["id"]] if isinstance(listed, list) else []
        c = same[0] if len(same) == 1 else None
        if (c is None or (c.get("name"), c.get("version")) != (m["name"], m["version"]) or not isinstance(c.get("family"), str)
                or not isinstance(c.get("skse"), dict) or type(c["skse"].get("plugins")) is not bool
                or not isinstance(c.get("conflicts"), list) or not all(
                    isinstance(d, dict) and len({"candidate", "family"} & set(d)) == 1
                    and isinstance(d.get("candidate", d.get("family")), str) for d in c["conflicts"])):
            ni_fail("AUDIT_CANDIDATES_UNSUPPORTED", f"--candidates has no single readable candidate {m['id']} with the receipt's "
                    "name and version, a family, an SKSE declaration and conflicts; no declaration is inferred")
        out[m["id"]] = c
    return out, (path, binding["sha256"])


def audit_declarations(declared: dict, facts: dict, notes: _AuditNotes):
    """Declarations of the original inputs against the installed bytes: SKSE plugins and plugin counts (plan), SKSE
    plugins, families and declared conflicts (candidates). Only supplied, bound inputs are checked; nothing is assumed
    for an input that was not given."""
    for cid, s in declared.get("plan", {}).items():
        f = facts[cid]
        if bool(f["skse"]) != s["skse_plugins"]:
            notes.error("AUDIT_DECLARATION_MISMATCH", cid, f"the plan declares skse_plugins {s['skse_plugins']}, the installed "
                        f"bytes have {len(f['skse'])} SKSE plugin DLLs")
        light = sum(p["light"] for p in f["plugins"])
        have, res = (len(f["plugins"]) - light, light), s["resources"]
        want = (res["full_plugins"], res["light_plugins"])
        if have != want and (res["basis"] == "measured" or have[0] > want[0] or have[1] > want[1]):
            notes.error("AUDIT_DECLARATION_MISMATCH", cid, f"{have[0]} full and {have[1]} light plugins, the plan declares "
                        f"{want[0]} and {want[1]} ({res['basis']})")
    cands = declared.get("candidates", {})
    families = collections.defaultdict(list)
    for cid, c in cands.items():
        families[c["family"]].append(cid)
        if bool(facts[cid]["skse"]) != c["skse"]["plugins"]:
            notes.error("AUDIT_DECLARATION_MISMATCH", cid, f"the candidate declares skse.plugins {c['skse']['plugins']}, the "
                        f"installed bytes have {len(facts[cid]['skse'])} SKSE plugin DLLs")
        for d in c["conflicts"]:
            for other, oc in sorted(cands.items()):
                if other != cid and (d.get("candidate") == other or d.get("family") == oc["family"]):
                    notes.error("AUDIT_DECLARED_CONFLICT", cid, f"declares a conflict with {other}, which is installed in the same "
                                "trial")
    for fam, ids in families.items():
        if len(ids) > 1:
            notes.error("AUDIT_DECLARED_CONFLICT", ", ".join(ids), f"one variant family ({fam}) is installed more than once")


def audit_profile(snap: dict, r: dict, notes: _AuditNotes, doc: dict) -> list:
    """The trial profile as MO2 left it, against the receipt: exactly the receipt's mods enabled in its priority order,
    exactly its plugins active in its load order (plugins.txt and loadorder.txt), local saves and settings still on.
    Disabled listing entries, the base DLC's unmanaged entries, comments, a byte order mark and line endings are MO2's
    own rewrites and accepted; an added active mod or plugin, a changed order, other unmanaged entries or unknown files
    are not. Returns the active trial plugins in their order."""
    subject = f"profiles/{r['profile']['name']}"
    errors, decisions = [], []

    def err(code, detail):
        errors.append(code)
        notes.error(code, subject, detail)

    def human(code, detail):
        decisions.append(code)
        notes.human(code, subject, detail)
    doc["profile"] = {"errors": errors, "decisions": decisions}
    files = {name.casefold(): (name, e) for name, e in snap.items()}
    lists = {}
    for name in AUDIT_PROFILE_LISTS + ("settings.ini",):
        entry = files.get(name)
        if entry is None or entry[1]["kind"] != "file":
            err("AUDIT_PROFILE_LIST_MISSING", f"{name} is missing or not a file")
        else:
            lists[name] = entry[1]["data"]
    if errors:
        return []
    seen, enabled, disabled, unmanaged = set(), [], [], []
    for line in audit_lines(lists["modlist.txt"], "modlist.txt"):
        mark, name = line[0], line[1:]
        if mark not in "+-*" or not name:
            err("AUDIT_PROFILE_LIST_INVALID", f"modlist.txt entry {line[:80]!r} is not +, - or * and a name")
            continue
        if name_key(name) in seen:
            err("AUDIT_PROFILE_LIST_INVALID", f"modlist.txt lists {name[:80]!r} twice")
        seen.add(name_key(name))
        (enabled if mark == "+" else disabled if mark == "-" else unmanaged).append(name)
    want = r["modlist_priority"]
    if enabled != want:
        extra, off = [n for n in enabled if n not in want], [n for n in want if n not in enabled]
        if extra:
            err("AUDIT_PROFILE_EXTRA_ACTIVE", "modlist.txt enables mods the receipt did not install: " + ", ".join(extra[:6]))
        if off:
            err("AUDIT_PROFILE_MOD_NOT_ENABLED", "modlist.txt no longer enables: " + ", ".join(
                f"{n} ({'disabled' if n in disabled else 'not listed'})" for n in off[:6]))
        if not extra and not off:
            err("AUDIT_PROFILE_PRIORITY_CHANGED", "modlist.txt enables the receipt's mods in another priority order")
    for name in unmanaged:
        if name not in AUDIT_BASE_DLC:
            human("AUDIT_PROFILE_UNMANAGED", f"modlist.txt has the unmanaged entry {name[:80]!r}: game Data content outside the "
                  "trial, which this audit does not inventory")
    base = {name_key(b) for b in BASE_MASTERS}
    trial = [name_key(n) for n in r["load_order"]]
    active, inactive, seen = [], [], set()
    for line in audit_lines(lists["plugins.txt"], "plugins.txt"):
        name = line[1:] if line.startswith("*") else line
        if Path(name).suffix.lower() not in (".esp", ".esm", ".esl") or re.search(r'[<>:"/\\|?*]', name) or name != name.strip():
            err("AUDIT_PROFILE_LIST_INVALID", f"plugins.txt entry {line[:80]!r} is not a plugin file name")
            continue
        if name_key(name) in seen:
            err("AUDIT_PROFILE_LIST_INVALID", f"plugins.txt lists {name[:80]!r} twice")
        seen.add(name_key(name))
        (active if line.startswith("*") else inactive).append(name)
    got = [name_key(n) for n in active if name_key(n) not in base]
    if got != trial:
        extra = [n for n in active if name_key(n) not in base and name_key(n) not in trial]
        off = [n for n in r["load_order"] if name_key(n) not in got]
        if extra:
            err("AUDIT_PROFILE_EXTRA_ACTIVE", "plugins.txt activates plugins the receipt did not install: " + ", ".join(extra[:6]))
        if off:
            err("AUDIT_PROFILE_PLUGIN_NOT_ACTIVE", "plugins.txt no longer activates: " + ", ".join(off[:6]))
        if not extra and not off:
            err("AUDIT_PROFILE_LOAD_ORDER_CHANGED", "plugins.txt activates the receipt's plugins in another order")
    order, seen = [], set()
    for name in audit_lines(lists["loadorder.txt"], "loadorder.txt"):
        if name_key(name) in seen:
            err("AUDIT_PROFILE_LIST_INVALID", f"loadorder.txt lists {name[:80]!r} twice")
        seen.add(name_key(name))
        if name_key(name) in trial:
            order.append(name_key(name))
    if order != trial:
        err("AUDIT_PROFILE_LOAD_ORDER_CHANGED", "loadorder.txt does not list the receipt's plugins in its load order")
    try:
        cfg = configparser.ConfigParser(interpolation=None, strict=True)
        cfg.read_string(lists["settings.ini"].decode("utf-8-sig"))
        local = [cfg.get("General", k, fallback="").strip().lower() for k in ("LocalSaves", "LocalSettings")]
    except (UnicodeDecodeError, configparser.Error):
        local = None
    if local != ["true", "true"]:
        err("AUDIT_PROFILE_NOT_LOCAL", "settings.ini no longer has LocalSaves=true and LocalSettings=true (or cannot be read): "
            "the trial would use the global saves or INI files")
    seeded = {e["name"].casefold(): e for e in r["profile"]["ini_files"]}
    ini, saves = {}, {"files": 0, "folders": 0}
    for key, (name, e) in sorted(files.items()):
        if key in AUDIT_PROFILE_LISTS or key in AUDIT_PROFILE_MO2:
            continue
        if key in NI_INI_NAMES and e["kind"] == "file":
            s = seeded.get(key)
            ini[name] = "SEEDED_UNCHANGED" if s and s["sha256"] == e["sha256"] else "SEEDED_CHANGED" if s else "CREATED_AFTER_INSTALL"
        elif e["kind"] == "saves":
            saves = {"files": len(e["tree"]["files"]), "folders": len(e["tree"]["dirs"])}
        else:
            human("AUDIT_PROFILE_UNKNOWN_ENTRY", f"{name} is not a file MO2 or the installer keeps in a profile; it is not read or "
                  "trusted")
    for key, s in seeded.items():
        if key not in files:
            ini[s["name"]] = "SEEDED_MISSING"
    doc["profile"] |= {"enabled": enabled, "disabled_entries": len(disabled), "unmanaged_entries": unmanaged,
                       "active_plugins": active, "inactive_plugin_entries": len(inactive), "ini_files": ini, "saves": saves,
                       "sha256": {name: e["sha256"] for name, e in snap.items() if e["kind"] == "file"}}
    return [n for n in active if name_key(n) not in base]


def audit_plugin_order(verified: list, facts: dict, active: list, closure: dict, notes: _AuditNotes, doc: dict):
    """Plugin facts of the whole trial, derived again from its bytes, against the active order: one mod per plugin name,
    no base master replacement, exactly the plugins found in the installed bytes active (whatever the receipt lists),
    every master a base master or a trial plugin of the same mod or one of its plan dependencies, active before its
    dependent, and no master-flagged plugin that needs a non-master."""
    errors = []

    def err(code, subject, detail):
        errors.append(code)
        notes.error(code, subject, detail)
    base = {name_key(b) for b in BASE_MASTERS}
    by_key = {}
    for v in verified:
        for p in facts[v["id"]]["plugins"]:
            key = name_key(p["name"])
            if key in base:
                err("AUDIT_BASE_MASTER_OVERRIDE", p["name"], f"{v['id']} ships a base game master of that name")
            elif key in by_key:
                err("AUDIT_PLUGIN_COLLISION", p["name"], f"installed by both {by_key[key][1]} and {v['id']}")
            by_key[key] = (p, v["id"])
    position = {name_key(n): i for i, n in enumerate(active)}
    # The active set against the auditor's own discovery, before any dependency or order check: a receipt that leaves a
    # plugin out (or adds one) cannot make an inactive installed plugin, or an active uninstalled one, pass
    for key, (p, cid) in sorted(by_key.items()):
        if key not in base and key not in position:
            err("AUDIT_PLUGIN_NOT_ACTIVE", p["name"], f"{cid} installed it (found in the installed bytes), but plugins.txt does "
                "not activate it")
    for n in active:
        if name_key(n) not in by_key:
            err("AUDIT_PLUGIN_NOT_INSTALLED", n, "plugins.txt activates it as a trial plugin, but no verified trial mod has it")
    for key, (p, cid) in sorted(by_key.items()):
        for mst in p["masters"]:
            mk = name_key(mst)
            if mk in base:
                continue
            prov = by_key.get(mk)
            if prov is None:
                err("AUDIT_MISSING_MASTER", p["name"], f"needs {mst}, which no trial plugin or base game master provides")
                continue
            if prov[1] != cid and prov[1] not in closure[cid]:
                err("AUDIT_MASTER_UNDECLARED", p["name"], f"needs {mst} from {prov[1]}, which is not among {cid}'s plan dependencies")
            if p["esm"] and not prov[0]["esm"]:
                err("AUDIT_MASTER_ORDER", p["name"], f"is master-flagged but needs the non-master {mst}")
            if key in position and (mk not in position or position[mk] > position[key]):
                err("AUDIT_MASTER_ORDER", p["name"], f"needs {mst}, which is not active before it")
    doc["plugin_order"] = {"errors": errors, "active": active, "installed": sorted(p["name"] for p, _ in by_key.values()),
                           "masters": {p["name"]: p["masters"] for p, _ in by_key.values()}}


def audit_instance_observe(mo2: Path, budget: list, hashes: list) -> dict:
    """What else of the instance the verdict rests on, read without following or adopting anything, in a form two
    readings can compare: the overwrite folder (absent, uninspectable, not a plain folder, or its id and (size, time)
    tree), ModOrganizer.ini (absent, uninspectable, not a plain file of at most 1 MiB, or its SHA256 and the MO2 folder
    settings it sets; read charged and bounded) and the names in mods and profiles. AUDIT_LIMIT is raised, not observed."""
    out = {}
    ow = mo2 / "overwrite"
    try:
        st = os.lstat(win_long(ow))
    except FileNotFoundError:
        out["overwrite"] = {"state": "absent"}
    except OSError:
        out["overwrite"] = {"state": "unknown"}
    else:
        if _acq_is_link(st) or not stat.S_ISDIR(st.st_mode):
            out["overwrite"] = {"state": "unproven", "why": "is a link, a reparse point or not a folder"}
        else:
            try:
                out["overwrite"] = {"state": "present", "id": [st.st_dev, st.st_ino], "tree": audit_walk(ow, budget)}
            except _NiForeign as exc:
                out["overwrite"] = {"state": "unproven", "why": str(exc)}
    ini = mo2 / "ModOrganizer.ini"
    try:
        data = audit_read(ini, hashes, NI_INI_LIMIT, "ModOrganizer.ini", single=False)
    except FileNotFoundError:
        out["ini"] = {"state": "absent"}
    except OSError:
        out["ini"] = {"state": "unknown"}
    except (_AuditShape, _AuditChanged) as exc:
        out["ini"] = {"state": "unproven", "why": str(exc)}
    else:
        text = data.decode("utf-8", "replace")
        out["ini"] = {"state": "present", "sha256": hashlib.sha256(data).hexdigest(),
                      "custom": sorted({m.group(1).lower() for m in AUDIT_MO2_DIRS.finditer(text)})}
    out["listings"] = {}
    for kind in ("mods", "profiles"):
        names = []
        try:
            with os.scandir(win_long(mo2 / kind)) as it:
                for e in it:
                    budget[0] -= 1
                    if budget[0] < 0:
                        ni_fail("AUDIT_LIMIT", "the trial has more folder entries than --max-files allows; nothing more is read")
                    names.append(e.name)
            out["listings"][kind] = sorted(names)
        except OSError as exc:
            out["listings"][kind] = {"state": "unknown", "why": exc.strerror or type(exc).__name__}
    return out


def audit_instance(seen: dict, iid: str, folders: set, profile: str, notes: _AuditNotes, doc: dict, keys: set):
    """What else of the instance reaches the trial's virtual Data folder or claims this installation, from one
    observation (audit_instance_observe): files in overwrite (above every mod in MO2), custom MO2 folders in
    ModOrganizer.ini, and other folders that carry this installation's suffix (their names only)."""
    out = {"overwrite_files": 0, "overwrite_over_trial": 0, "custom_mo2_folders": [], "foreign_suffix_folders": []}
    doc["instance"] = out
    ow = seen["overwrite"]
    if ow["state"] == "unknown":
        notes.error("AUDIT_OVERWRITE_UNREADABLE", "overwrite", "cannot be inspected; inaccessible is not absent")
    elif ow["state"] == "unproven":
        notes.error("AUDIT_OVERWRITE_UNREADABLE", "overwrite", f"it {ow['why']}")
    elif ow["state"] == "present":
        files = ow["tree"]["files"]
        out["overwrite_files"] = len(files)
        out["overwrite_over_trial"] = sum(ni_key(rel.split("/")) in keys for rel in files)
        if files:
            notes.human("AUDIT_OVERWRITE_ACTIVE", "overwrite", f"{len(files)} files in MO2's overwrite folder sit above every "
                        f"mod of the trial ({out['overwrite_over_trial']} of them over a trial file); they are not part of the receipt")
    ini = seen["ini"]
    if ini["state"] == "unknown":
        notes.error("AUDIT_MO2_INI_UNREADABLE", "ModOrganizer.ini", "cannot be inspected; inaccessible is not absent")
    elif ini["state"] == "unproven":
        notes.error("AUDIT_MO2_INI_UNREADABLE", "ModOrganizer.ini", f"is a link, not a plain file of at most 1 MiB, or "
                    f"unreadable ({ini['why']})")
    elif ini["state"] == "present":
        out["custom_mo2_folders"] = ini["custom"]
        if ini["custom"]:
            notes.human("AUDIT_MO2_PATHS_CUSTOM", "ModOrganizer.ini", f"sets {', '.join(ini['custom'])}: MO2 may read "
                        "mods, profiles or overwrite from other folders than the ones audited here")
    for kind, own in (("mods", folders), ("profiles", {profile})):
        names = seen["listings"][kind]
        if isinstance(names, dict):
            notes.error("AUDIT_TARGET_UNREADABLE", kind, f"cannot be listed ({names['why']})")
            continue
        for name in names:
            if name.endswith(f" -nm-{iid}") and name not in own:
                out["foreign_suffix_folders"].append(f"{kind}/{name}")
                report().add("AUDIT_FOREIGN_SUFFIX", "warn", f"{kind}/{name}", "carries this installation's suffix but no receipt "
                             "record; it is never adopted or read")


def audit_gaps(doc: dict, r: dict, facts: dict, verified: list, declared: dict) -> list:
    """Why no conflict-resolution or runtime claim follows from this audit, whatever its result."""
    st = doc["statuses"]
    gaps = ["RUNTIME_NOT_QUALIFIED: nothing was started; hashes, lists and headers are not a runtime PASS",
            "CONFLICT_RESOLUTION_NOT_PERFORMED: this audit observes; it resolves, approves or orders no conflict",
            "GAME_DATA_NOT_INVENTORIED: the game's own Data folder (base game, Creation Club and anything placed there) is the "
            "lowest layer and is not read",
            "RECEIPT_NOT_AUTHENTICATED: receipt and journal are files in the instance; a local writer who changes both "
            "consistently is detected only where --plan, --candidates or the installed bytes contradict them",
            "HASH_IS_NOT_AUTHENTICITY: matching SHA256 values show these are the recorded bytes, not that they are safe"]
    if st["container_layer"] == "NOT_ANALYSED":
        gaps.append("CONTAINERS_NOT_PARSED: " + ", ".join(doc["containers"][:10]))
    if st["record_layer"] == "NOT_ANALYSED":
        gaps.append("RECORDS_NOT_ANALYSED: record conflicts between the trial's plugins are not parsed")
    if any(audit_class(rel) == "script" for v in verified for rel in v["inventory"]):
        gaps.append("SCRIPT_SEMANTICS_NOT_ANALYSED: loose scripts may replace base game or other scripts; only byte overlaps "
                    "between trial mods are listed")
    if any(f["skse"] for f in facts.values()):
        gaps.append("NATIVE_BEHAVIOUR_NOT_ANALYSED: SKSE plugins can hook the same game code; only a launch shows how they load")
    if "plan" not in declared:
        gaps.append("PLAN_MAPPING_NOT_CROSS_CHECKED: --plan was not given; mappings rest on the receipt and its journal")
    if "candidates" not in declared:
        gaps.append("CANDIDATE_DECLARATIONS_NOT_CHECKED: --candidates was not given; declared SKSE plugins, families and "
                    "conflicts were not compared")
    if st["content_integrity"] == "METADATA_REWRITTEN":
        gaps.append("METADATA_REWRITE_UNQUALIFIED: a rewritten meta.ini keeps its identity keys, but no reviewed rule qualifies "
                    "MO2's other changes")
    if doc.get("profile", {}).get("ini_files"):
        gaps.append("PROFILE_INI_UNQUALIFIED: the trial profile's INI files are reported by hash; their values are not checked")
    elif not r["profile"]["ini_files"]:
        gaps.append("PROFILE_INI_NOT_SEEDED: the profile has no local INI files yet; MO2 creates them from the global ones")
    return gaps


# ---------------------------------------------------------------- hardware detection and tiers

GPU_CLASS_KEY = r"SYSTEM\ControlSet001\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
# (minimum dedicated VRAM in GiB, tier): texture resolution and effect budget for modlist planning.
VRAM_TIERS = ((20, "ultra"), (12, "high"), (8, "medium"), (0, "low"))


def read_gpus() -> list[dict]:
    """Display adapters from the registry. HardwareInformation.qwMemorySize is a 64-bit byte count for every vendor,
    unlike Win32_VideoController.AdapterRAM, which is 32-bit and stops at 4 GiB."""
    import winreg
    gpus = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, GPU_CLASS_KEY)
    except OSError:
        return gpus
    with root:
        for i in range(64):
            try:
                sub = winreg.EnumKey(root, i)
            except OSError:
                break
            if not re.fullmatch(r"\d{4}", sub):
                continue
            try:
                with winreg.OpenKey(root, sub) as key:
                    name = winreg.QueryValueEx(key, "DriverDesc")[0]
                    try:
                        vram = int(winreg.QueryValueEx(key, "HardwareInformation.qwMemorySize")[0])
                    except OSError:
                        vram = 0
            except OSError:
                continue
            gpus.append({"name": str(name).strip(), "vram_bytes": vram})
    return sorted(gpus, key=lambda g: -g["vram_bytes"])


def read_display() -> dict:
    """Current mode of the primary display (EnumDisplaySettingsW, ENUM_CURRENT_SETTINGS)."""
    import ctypes
    from ctypes import wintypes

    class DEVMODEW(ctypes.Structure):
        _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD), ("dmDriverVersion", wintypes.WORD),
                    ("dmSize", wintypes.WORD), ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD),
                    ("dmPosition", ctypes.c_long * 2), ("dmDisplayOrientation", wintypes.DWORD), ("dmDisplayFixedOutput", wintypes.DWORD),
                    ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
                    ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short), ("dmFormName", wintypes.WCHAR * 32),
                    ("dmLogPixels", wintypes.WORD), ("dmBitsPerPel", wintypes.DWORD), ("dmPelsWidth", wintypes.DWORD),
                    ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD), ("dmDisplayFrequency", wintypes.DWORD)]
    mode = DEVMODEW()
    mode.dmSize = ctypes.sizeof(DEVMODEW)
    if not ctypes.windll.user32.EnumDisplaySettingsW(None, -1, ctypes.byref(mode)):
        return {}
    return {"width": mode.dmPelsWidth, "height": mode.dmPelsHeight, "refresh_hz": mode.dmDisplayFrequency}


def read_memory_bytes() -> int:
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    return status.ullTotalPhys if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else 0


def read_cpu() -> dict:
    import winreg
    name = ""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            name = str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
    except OSError:
        pass
    return {"name": name, "logical_cores": os.cpu_count() or 0}


def hardware_profile(gpus: list[dict], display: dict, memory_bytes: int, cpu: dict, disks: dict) -> dict:
    """Deterministic tier and derived settings. Pure function so the rules are unit-tested without the machine."""
    gib = 1024 ** 3
    gpu = gpus[0] if gpus else {"name": "", "vram_bytes": 0}
    vram = gpu["vram_bytes"] / gib
    ram = memory_bytes / gib
    tier = next(t for floor, t in VRAM_TIERS if vram >= floor)
    notes = []
    if ram < 16 and tier in ("ultra", "high"):
        tier, _ = "medium", notes.append("system RAM under 16 GiB caps the tier at medium")
    refresh = int(display.get("refresh_hz") or 60)
    # High-refresh (VRR) displays: cap 3 below refresh so frames stay inside the VRR window; otherwise VSync at refresh.
    frame_cap = refresh - 3 if refresh >= 100 else refresh
    texture = {"ultra": "4K", "high": "2K-4K", "medium": "2K", "low": "1K-2K"}[tier]
    return {"schema": "modops.hardware.v1", "gpu": {"name": gpu["name"], "vram_gib": round(vram, 1)}, "other_gpus": [g["name"] for g in gpus[1:]],
            "cpu": cpu, "ram_gib": round(ram, 1), "display": display, "disks_free_gib": disks,
            "tier": tier, "recommended": {"texture_resolution": texture, "frame_cap": frame_cap, "max_refresh": refresh,
                                          "vsync": True, "borderless": True}, "notes": notes}


def cmd_hardware(args):
    """Detect GPU/VRAM, CPU, RAM, display and free disk space, and derive the tier used for planning and settings."""
    mo2 = Path(args.mo2)
    disks = {}
    for label, path in (("mo2", mo2), ("game", Path(GAME_DATA))):
        try:
            disks[label] = round(shutil.disk_usage(path).free / 1024 ** 3, 1)
        except OSError:
            disks[label] = None
    info = hardware_profile(read_gpus(), read_display(), read_memory_bytes(), read_cpu(), disks)
    text = json.dumps(info, ensure_ascii=False, indent=1)
    if args.json:
        atomic_write(Path(args.json), (text + "\n").encode("utf-8"))
    print(text)


DT_BASE, DT_CUSTOM = "SKSE/Plugins/SSEDisplayTweaks.ini", "SKSE/Plugins/SSEDisplayTweaks_Custom.ini"
GENERATED_SETTINGS_MOD = "ModOps Generated Settings"


def settings_expectations(hw: dict) -> list[tuple[str, str, str]]:
    """(section, key, expected value) the hardware implies for SSE Display Tweaks."""
    rec = hw["recommended"]
    return [("Render", "FramerateLimit", str(rec["frame_cap"])), ("Render", "MaximumRefreshRate", str(rec["max_refresh"])),
            ("Render", "EnableVSync", "true" if rec["vsync"] else "false"), ("Render", "Borderless", "true" if rec["borderless"] else "false")]


def cmd_settings_check(args):
    """Compare the effective SSE Display Tweaks values with what the detected hardware implies. The owner's own
    SSEDisplayTweaks_Custom.ini always wins and is never rewritten; --apply only creates one when no mod provides it."""
    mo2 = Path(args.mo2)
    hw = json.loads(Path(args.hardware).read_bytes().decode("utf-8")) if args.hardware else hardware_profile(
        read_gpus(), read_display(), read_memory_bytes(), read_cpu(), {})
    _, lines, _ = read_modlist(mo2 / "profiles" / args.profile)
    base, custom = vfs_winner(mo2, lines, safe_rel(DT_BASE)), vfs_winner(mo2, lines, safe_rel(DT_CUSTOM))
    if not base:
        report().add("DISPLAY_TWEAKS_MISSING", "warn", DT_BASE, "no enabled mod provides SSE Display Tweaks' INI")
        print("SSE Display Tweaks is not installed; nothing to check")
        return
    rows = []
    for section, key, want in settings_expectations(hw):
        value, source = None, None
        for win in (base, custom):
            found = ini_value(win[1].read_bytes(), section, key) if win else None
            if found is not None:
                value, source = found.split("#")[0].strip(), win[0]
        same = (value or "").lower() == want.lower()
        rows.append((key, value, want, source, same))
        report().add("SETTING_MATCH" if same else "SETTING_DIFFERS", "info" if same else "warn", key,
                     f"effective {value!r} from {source}; hardware implies {want!r}")
        print(f"{'OK  ' if same else 'DIFF'} {section}:{key} = {value} ({source}); hardware implies {want}")
    if not args.apply or all(r[4] for r in rows):
        return
    if custom and custom[0] != GENERATED_SETTINGS_MOD:
        report().add("OWNER_SETTINGS_KEPT", "info", custom[0], "the owner's SSEDisplayTweaks_Custom.ini is kept as is")
        print(f"kept: {custom[0]} provides SSEDisplayTweaks_Custom.ini (owner choice)")
        return
    require_tools_closed()
    target = mo2 / "mods" / GENERATED_SETTINGS_MOD / Path(DT_CUSTOM)
    body = "[Render]\r\n" + "".join(f"{k}={w}\r\n" for s, k, w in settings_expectations(hw))
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(target, body.encode("utf-8"))
    path, mod_lines, nl = read_modlist(mo2 / "profiles" / args.profile)
    if not any(l[1:] == GENERATED_SETTINGS_MOD for l in mod_lines):
        mod_lines.insert(1 if mod_lines and mod_lines[0].startswith("#") else 0, "+" + GENERATED_SETTINGS_MOD)
        write_modlist(path, mod_lines, nl)
    report().add("SETTINGS_WRITTEN", "info", GENERATED_SETTINGS_MOD, str(target))
    print(f"wrote {target}")


def decider_python() -> Path | None:
    """The System-One sidecar's Python: MODOPS_DECIDER_PYTHON, else <decider_dir>/.venv/Scripts/python.exe, else None."""
    if os.environ.get("MODOPS_DECIDER_PYTHON"):
        return Path(os.environ["MODOPS_DECIDER_PYTHON"])
    root = local_setting("MODOPS_DECIDER_DIR", "decider_dir")
    return Path(root) / ".venv" / "Scripts" / "python.exe" if isinstance(root, str) else None


def cmd_status(args):
    """At most 2 KB of JSON for a local agent: processes, list hashes, the open cycle, the last verdict, helpers."""
    mo2 = Path(args.mo2)
    cy = read_cycle(args.cycle) if args.cycle else None
    rules = load_rules(args.rules)
    qa = args.qa_profile or (cy or {}).get("args", {}).get("qa_profile") or rules["qa_profile"]
    formal = args.formal_profile or (cy or {}).get("args", {}).get("formal_profile") or rules["formal_profile"]
    lists = {}
    for p in (qa, formal):
        if p and (mo2 / "profiles" / p / "modlist.txt").is_file():
            lists[p] = {n.split(".")[0]: h[:12] for n, h in list_hashes(mo2 / "profiles" / p).items()}
    try:
        processes = running_tools(tasklist_csv())
    except ModopsError:
        processes = ["UNKNOWN"]
    decider = decider_python()
    out = {"processes": processes, "lists": lists, "lists_equal": len(lists) == 2 and len({json.dumps(v, sort_keys=True) for v in lists.values()}) == 1,
           "llm": llm_state(), "decider": "present" if decider and decider.is_file() else "missing"}
    if cy:
        runtime = next((s for s in cy["stages"] if isinstance(s, dict) and s.get("stage") == "runtime"), {})
        verdict = Path(runtime.get("outputs", {}).get("verdict", "")) if runtime.get("outputs", {}).get("verdict") else None
        try:
            last = read_json_file(verdict, "VERDICT_INVALID").get("status") if verdict and verdict.is_file() else None
        except (ModopsError, AttributeError):
            last = "UNREADABLE"
        out["cycle"] = {"run_id": cy.get("run_id"), "overall": cy.get("overall"),
                        "at": next((s.get("stage") for s in cy["stages"] if isinstance(s, dict) and s.get("status") not in ("PASS", "SKIPPED")), None),
                        "human_actions": [f"{h.get('code')}: {str(h.get('text'))[:120]}" for h in cy.get("human_actions") or []]}
        out["last_verdict"] = last
    text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    while len(text.encode("utf-8")) > 2048 and out.get("cycle", {}).get("human_actions"):
        out["cycle"]["human_actions"].pop()
        out["cycle"]["human_actions_truncated"] = True
        text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    if len(text.encode("utf-8")) > 2048:
        text = json.dumps({"error": "status too large", "overall": (cy or {}).get("overall")})
    print(text)


# ---------------------------------------------------------------- set-state / probe-profile

def cmd_set_state(args):
    names = [n.strip() for n in args.mods] + ([l.strip() for l in Path(args.from_file).read_text(encoding="utf-8").splitlines() if l.strip()] if args.from_file else [])
    if args.state == "enable":
        rules = load_rules(args.rules)
        held = [f"{n} ({hit['reason']})" for n in names for hit in [keep_disabled_hit(Path(args.mo2), n, rules)] if hit]
        if held:
            raise ModopsError("KEEP_DISABLED", f"rules.keep_disabled holds these mods disabled: {'; '.join(held)}. Nothing was changed; "
                              "remove the rule first if the owner has cleared them.", "NEEDS_HUMAN")
    require_tools_closed()
    for profile in args.profile:
        path, lines, nl = read_modlist(Path(args.mo2) / "profiles" / profile)
        changed = 0
        for i, l in enumerate(lines):
            if l[:1] in ("+", "-") and l[1:] in names:
                new = ("+" if args.state == "enable" else "-") + l[1:]
                changed += new != l
                lines[i] = new
        missing = [n for n in names if not any(l[1:] == n for l in lines)]
        write_modlist(path, lines, nl)
        print(f"{profile}: {changed} changed" + (f"; not in modlist: {missing}" if missing else ""))


def cmd_probe_profile(args):
    require_tools_closed()
    mo2 = Path(args.mo2)
    source, dest = mo2 / "profiles" / args.source, mo2 / "profiles" / args.name
    states = mod_states(source)
    enabled_dlls = set()
    candidates = {}
    for mod, on in states.items():
        mod_dir = mo2 / "mods" / mod
        if not mod_dir.is_dir():
            continue
        dlls = tuple(sorted(p.name.lower() for p in skse_dlls(mod_dir)))
        if not dlls:
            continue
        if on:
            enabled_dlls.update(dlls)
        elif mod not in args.exclude:
            candidates.setdefault(dlls, []).append(mod)
    chosen = sorted(mods[0] for key, mods in candidates.items() if not set(key) & enabled_dlls)
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest, ignore=shutil.ignore_patterns("saves"))
    (dest / "saves").mkdir()
    path, lines, nl = read_modlist(dest)
    lines = [("+" + l[1:]) if l[:1] == "-" and l[1:] in chosen else l for l in lines]
    write_modlist(path, lines, nl)
    print(f"{args.name}: enabled {len(chosen)} disabled SKSE-DLL mods for probing")


# ---------------------------------------------------------------- snapshot / restore

PROFILE_LISTS = ("modlist.txt", "plugins.txt", "loadorder.txt", "archives.txt")


def safe_rel(rel: str) -> str:
    """A relative path inside the MO2 root, as posix text; absolute paths and '..' fail closed."""
    parts = [p for p in re.split(r"[\\/]+", rel) if p and p != "."]
    if not parts or ".." in parts or re.match(r"^[A-Za-z]:", rel) or rel[:1] in ("/", "\\"):
        raise ModopsError("BAD_PATH", f"not a path inside the MO2 root: {rel}")
    return "/".join(parts)


def take_snapshot(mo2: Path, profiles, out: Path, ini=False, extra=(), created=()) -> Path:
    """Copy profile lists (plus ModOrganizer.ini and extra MO2-relative files or folders) with a SHA256 manifest.

    `created` names MO2-relative files the stage is about to create (a hidden .mohidden copy, a new translation file);
    restore deletes them again, so undoing a stage also removes what it added."""
    if (out / "manifest.json").exists():
        raise ModopsError("SNAPSHOT_EXISTS", f"snapshot already exists: {out}")
    rels = [f"profiles/{profile}/{name}" for profile in profiles for name in PROFILE_LISTS
            if (mo2 / "profiles" / profile / name).is_file()]
    for profile in profiles:
        if not (mo2 / "profiles" / profile / "modlist.txt").is_file():
            raise ModopsError("PROFILE_MISSING", f"profile has no modlist.txt: {profile}")
    if ini:
        rels.append("ModOrganizer.ini")
    for rel in extra:
        rel = safe_rel(rel)
        src = mo2 / rel
        if src.is_dir():
            rels += [p.relative_to(mo2).as_posix() for p in sorted(src.rglob("*")) if p.is_file()]
        elif src.is_file():
            rels.append(rel)
        else:
            raise ModopsError("SNAPSHOT_SOURCE_MISSING", f"not found: {rel}")
    files = []
    for rel in dict.fromkeys(rels):
        data = (mo2 / rel).read_bytes()
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_bytes(data)
        files.append({"src": rel, "copy": rel, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
    added = [r for r in dict.fromkeys(safe_rel(c) for c in created) if not (mo2 / r).exists()]
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "manifest.json", {"schema": "modops.snapshot.v1", "created": utc_now(), "mo2": str(mo2.resolve()), "files": files}
               | ({"remove_on_restore": added} if added else {}))
    report().rollback = {"snapshot": str(out)}
    print(f"{len(files)} files -> {out}")
    return out


def auto_snapshot(mo2: Path, stage: str, profiles, ini=False, out=None, extra=(), created=()) -> Path:
    """A snapshot before a stage writes: `out`, or modops/snapshots/<stage>-<UTC time> inside the instance."""
    if out:
        return take_snapshot(mo2, profiles, Path(out), ini, extra, created)
    base = mo2 / "modops" / "snapshots" / f"{stage}-{datetime.datetime.now(datetime.UTC).strftime('%Y%m%dT%H%M%SZ')}"
    path, n = base, 1
    while path.exists():
        n += 1
        path = base.with_name(f"{base.name}-{n}")
    snap = take_snapshot(mo2, profiles, path, ini, extra, created)
    prune_snapshots(base.parent, stage)
    return snap


SNAPSHOTS_KEPT = 2  # per stage: the new one plus the previous one as a second rollback point


def prune_snapshots(folder: Path, stage: str, keep: int = SNAPSHOTS_KEPT) -> list[str]:
    """Owner rule: leftovers go once an action is done. Keep the newest `keep` automatic snapshots of this stage."""
    pattern = re.compile(re.escape(stage) + r"-\d{8}T\d{6}Z(?:-\d+)?")
    snaps = sorted((p for p in folder.iterdir() if p.is_dir() and pattern.fullmatch(p.name)), key=lambda p: p.name)
    removed = []
    for old in snaps[:-keep] if keep > 0 else snaps:
        shutil.rmtree(old, ignore_errors=True)
        removed.append(old.name)
    return removed


def cmd_snapshot(args):
    take_snapshot(Path(args.mo2), args.profile, Path(args.out), args.ini, args.file or [])


def snapshot_manifest(snap: Path) -> dict:
    try:
        manifest = json.loads((snap / "manifest.json").read_bytes().decode("utf-8"))
        if not isinstance(manifest, dict) or manifest.get("schema") != "modops.snapshot.v1" or not isinstance(manifest.get("files"), list):
            raise ValueError("not a modops.snapshot.v1 manifest")
        removes = manifest.get("remove_on_restore", [])
        if not isinstance(removes, list) or not all(isinstance(r, str) for r in removes):
            raise ValueError("remove_on_restore must be a list of paths")
        for r in removes:
            safe_rel(r)
    except (OSError, ValueError, ModopsError) as exc:
        raise ModopsError("SNAPSHOT_INVALID", f"{snap}: {exc}") from None
    return manifest


def glob_literal(text: str) -> str:
    """`text` as an fnmatch pattern that matches only itself: mod and profile names may contain [ ] * ?."""
    return "".join("[" + ch + "]" if ch in "*?[" else ch for ch in text)


def read_snapshot(snap: Path, mo2: Path, only=None) -> list[tuple[str, bytes, str]]:
    """[(MO2-relative source, bytes, sha256)] of a snapshot, every copy verified against the manifest first."""
    manifest = snapshot_manifest(snap)
    try:
        for f in manifest["files"]:
            if not (isinstance(f, dict) and isinstance(f.get("src"), str) and isinstance(f.get("copy"), str)
                    and isinstance(f.get("sha256"), str) and isinstance(f.get("bytes"), int)):
                raise ValueError(f"bad file entry {f!r}")
    except (OSError, ValueError) as exc:
        raise ModopsError("SNAPSHOT_INVALID", f"{snap}: {exc}") from None
    if not isinstance(manifest.get("mo2"), str) or Path(manifest["mo2"]) != mo2.resolve():
        raise ModopsError("SNAPSHOT_OTHER_INSTANCE", f"snapshot was taken from {manifest.get('mo2')}, not {mo2.resolve()}")
    chosen = [f for f in manifest["files"] if not only or any(fnmatch.fnmatch(f["src"].lower(), g.lower()) for g in only)]
    blobs = []
    for f in chosen:  # verify every copy before anything uses it
        src, copy = safe_rel(f["src"]), snap / safe_rel(f["copy"])
        data = copy.read_bytes() if copy.is_file() else None
        if data is None or len(data) != f["bytes"] or hashlib.sha256(data).hexdigest() != f["sha256"]:
            raise ModopsError("SNAPSHOT_TAMPERED", f"snapshot copy missing or changed: {f['copy']}; nothing restored")
        blobs.append((src, data, f["sha256"]))
    return blobs


def reference_lists(snap: Path, mo2: Path, profiles) -> dict[str, dict[str, bytes]]:
    """{profile: {list file name: bytes}} from a verified M01 snapshot; every profile needs its modlist.txt there."""
    blobs = {src: data for src, data, _ in read_snapshot(Path(snap), mo2)}
    out = {}
    for profile in profiles:
        lists = {name: blobs[f"profiles/{profile}/{name}"] for name in PROFILE_LISTS if f"profiles/{profile}/{name}" in blobs}
        if "modlist.txt" not in lists:
            raise ModopsError("REFERENCE_PROFILE_MISSING", f"the reference snapshot {snap} has no modlist.txt for profile {profile}")
        out[profile] = lists
    report().input(Path(snap) / "manifest.json")
    return out


def list_lines(data: bytes | None) -> list[str]:
    text = (data or b"").decode("utf-8")
    return text.split("\r\n" if "\r\n" in text else "\n")


def cmd_restore(args):
    snap, mo2 = Path(args.snapshot), Path(args.mo2)
    blobs = [(mo2 / src, data, digest) for src, data, digest in read_snapshot(snap, mo2, args.only)]
    report().rollback = {"snapshot": str(snap)}
    require_tools_closed()
    try:
        for dest, data, _ in blobs:
            dest.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(dest, data)
        removes = [mo2 / safe_rel(r) for r in snapshot_manifest(snap).get("remove_on_restore", [])
                   if not args.only or any(fnmatch.fnmatch(r.lower(), g.lower()) for g in args.only)]
        for path in removes:
            if path.is_file():
                path.unlink()
    except OSError as exc:
        raise ModopsError("RESTORE_WRITE_FAILED", f"restore stopped part way: {exc}", "ROLLBACK_FAILED") from None
    bad = [str(dest) for dest, _, digest in blobs if sha256_file(dest) != digest] + [str(p) for p in removes if p.exists()]
    if bad:
        raise ModopsError("RESTORE_VERIFY_MISMATCH", f"restored files do not match the snapshot: {bad}", "ROLLBACK_FAILED")
    print(f"restored {len(blobs)} files from {snap}" + (f", removed {len(removes)} files the stage had added" if removes else ""))


def github_update_entry(folder: str, meta: dict, release: dict) -> tuple[dict | None, str]:
    """(download-list entry, why) for a mod installed from a GitHub release, given the repository's latest release.
    The asset pattern is the installed asset's name with its version replaced by *; exactly one asset of the new release
    must match it and carry GitHub's SHA256 digest, so install-list can fetch and verify it without a person."""
    gh = GITHUB_RELEASE.match(meta.get("url") or "")
    if not gh or not release.get("tag_name"):
        return None, "no release"
    repo, old_tag, new_tag = gh.group(1), gh.group(2), release["tag_name"]
    old_ver, new_ver = norm_version(old_tag), norm_version(new_tag)
    if version_key(new_ver) <= version_key(old_ver):
        return None, "current"
    asset = PureWindowsPath(meta.get("installationfile") or "").name
    raw = re.sub(r"^v(?=\d)", "", old_tag)
    if not asset or not re.fullmatch(r"[\w .+()-]+", asset):
        return None, "installed asset unknown"
    assets = release.get("assets") or []
    exact = asset.replace(raw, re.sub(r"^v(?=\d)", "", new_tag)) if raw and raw in asset else asset
    if raw and raw in asset and any(a.get("name", "").lower() == exact.lower() for a in assets) and not re.search(r"[*?\[]", exact):
        pattern = exact  # the same name with the new version: never a -pdb or other side asset
    else:
        pattern = asset.replace(raw, "*") if raw and raw in asset else asset
    hits = [a for a in assets if fnmatch.fnmatch(a.get("name", "").lower(), pattern.lower())]
    if len(hits) != 1:
        return None, f"{len(hits)} assets of {new_tag} match {pattern}"
    if not (hits[0].get("digest") or "").lower().startswith("sha256:"):
        return None, f"{hits[0]['name']} has no published digest"
    base = " ".join(re.sub(re.escape(raw), " ", folder).split()) if raw and raw in folder else folder
    return {"old": folder, "name": base, "source": "github", "repo": repo, "tag": new_tag, "asset": pattern,
            "version": re.sub(r"^v(?=\d)", "", new_tag),
            "note": f"github-check: {old_tag} -> {new_tag}"}, "newer release"


def github_check(args) -> list[dict]:
    """Latest GitHub releases of the mods installed from GitHub (meta.ini url), as download-list entries."""
    mo2 = Path(args.mo2)
    states = mod_states(mo2 / "profiles" / args.profile) if args.profile else {}
    items, rows = [], []
    for mod_dir in sorted((mo2 / "mods").iterdir()):
        meta = read_meta(mod_dir) if mod_dir.is_dir() else {}
        gh = GITHUB_RELEASE.match(meta.get("url") or "")
        if not gh or (args.profile and not states.get(mod_dir.name)):
            continue
        with github_get(f"https://api.github.com/repos/{gh.group(1)}/releases/latest") as r:
            release = json.loads(r.read().decode("utf-8"))
        entry, why = github_update_entry(mod_dir.name, meta, release)
        rows.append({"mod": mod_dir.name, "repo": gh.group(1), "installed": gh.group(2), "latest": release.get("tag_name"), "why": why})
        if entry:
            items.append(entry)
        elif why not in ("current", "no release"):
            report().add("GITHUB_UPDATE_UNCLEAR", "warn", mod_dir.name, f"{gh.group(1)} {release.get('tag_name')}: {why}")
        print(f"{'NEW' if entry else '   '} {mod_dir.name[:46]:46} {gh.group(2)[:12]:12} -> {str(release.get('tag_name'))[:12]:12} {why}")
    if args.json:
        write_json(args.json, rows)
    if args.list_out:
        atomic_write(Path(args.list_out), (json.dumps(items, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    print(f"{len(rows)} GitHub mods checked, {len(items)} updates")
    return items


def cmd_github_check(args):
    github_check(args)


# ---------------------------------------------------------------- local mod backup and restore

BACKUP_SCHEMA = "modops.local-backup.v1"
BACKUP_KINDS = ("local", "translation")  # what no download can bring back
DEFAULT_BACKUP = local_setting("MODOPS_BACKUP_DIR", "backup_dir")
BACKUP_SAVE_EVERY = 2 << 30  # write the manifest after each 2 GiB copied, so an interrupted run resumes
# The manifest always describes what is on disk: "files" are verified copies, "missing" are files the source has and the
# backup does not (not copied yet, unreadable, or behind a link), "stale" are the last verified records of files being
# replaced; their old copies stay on disk until a new copy is verified, and nothing deletes them. Deletions happen only
# after a saved manifest no longer lists a file anywhere.


def win_long(path) -> str:
    """An absolute path string that Windows file APIs accept past MAX_PATH: the backup root is a few characters longer
    than MO2's, so a file that just fits under mods/ may not fit under the backup."""
    text = os.path.abspath(str(path))
    if os.name != "nt" or text.startswith("\\\\?\\"):
        return text
    return "\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text


def is_link_dir(path: str) -> bool:
    return os.path.islink(path) or getattr(os.path, "isjunction", lambda p: False)(path)


@functools.lru_cache(maxsize=None)
def _upcase(c: str) -> str:
    if ord(c) >= 0x10000:  # NTFS upcases UTF-16 units only; a surrogate pair maps to itself
        return c
    if os.name == "nt":
        import ctypes
        fn = ctypes.WinDLL("ntdll").RtlUpcaseUnicodeChar
        fn.restype, fn.argtypes = ctypes.c_wchar, [ctypes.c_wchar]
        return fn(c)
    return c.upper() if len(c.upper()) == 1 else c


def name_key(name: str) -> str:
    """How NTFS compares names: every UTF-16 unit through Windows' own upcase table (RtlUpcaseUnicodeChar), which agreed
    with NTFS on all 2,439 case pairs tested on E: (2026-09-26). Python's str.upper() and casefold() do not: they merge
    'ı' with 'I' and 'ß' with 'ss', which NTFS keeps apart, and keep 'ᾳ' and 'ᾼ' apart, which NTFS merges."""
    return "".join(_upcase(c) for c in name)


def tree_files(root: Path, links: list | None = None, empty_dirs: list | None = None) -> dict[str, os.stat_result]:
    """{relative posix path: stat} of the regular files under root. Symbolic links and junctions are never followed;
    their relative paths go into `links`, and folders holding nothing at all into `empty_dirs`, when lists are given.
    A folder that cannot be listed raises BACKUP_SOURCE_UNREADABLE instead of looking empty."""
    base = win_long(root)
    out = {}
    if not os.path.isdir(base):
        return out

    def fail(exc):
        raise ModopsError("BACKUP_SOURCE_UNREADABLE", f"{root}: {exc}")

    rel = lambda p: os.path.relpath(p, base).replace("\\", "/")
    for dirpath, dirnames, filenames in os.walk(base, onerror=fail):
        if empty_dirs is not None and dirpath != base and not dirnames and not filenames:
            empty_dirs.append(rel(dirpath))
        for d in [d for d in dirnames if is_link_dir(os.path.join(dirpath, d))]:
            dirnames.remove(d)
            if links is not None:
                links.append(rel(os.path.join(dirpath, d)))
        for f in filenames:
            full = os.path.join(dirpath, f)
            if os.path.islink(full):
                if links is not None:
                    links.append(rel(full))
                continue
            if os.path.isfile(full):
                out[rel(full)] = os.stat(full)
    return out


def backup_name(name) -> str:
    """One plain folder name. Unlike check_mod_name, a leading dot is fine: real mods such as '.NET Script Framework'."""
    if (not isinstance(name, str) or name in ("", ".", "..") or name != name.strip() or name.endswith(".")
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)):
        raise ModopsError("BACKUP_MANIFEST_INVALID", f"not a usable mod folder name: {name!r}")
    return name


def safe_rel(rel) -> str:
    """A manifest path must stay inside its mod folder."""
    parts = rel.split("/") if isinstance(rel, str) else [""]
    if not rel or rel.startswith("/") or ":" in rel or "\\" in rel or any(p in ("", ".", "..") for p in parts):
        raise ModopsError("BACKUP_MANIFEST_INVALID", f"unsafe path in the backup manifest: {rel!r}")
    return rel


def make_writable(path: str):
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass


def remove_tree(path: str):
    """Delete a folder or file, read-only files included. A link or junction is removed itself, never followed."""
    if is_link_dir(path):
        os.rmdir(path) if os.path.isdir(path) else os.remove(path)
        return

    def onexc(func, p, exc):
        make_writable(p)
        func(p)
    if os.path.isdir(path):
        shutil.rmtree(path, onexc=onexc)
    elif os.path.lexists(path):
        make_writable(path)
        os.remove(path)


def copy_state(path: str, rec: dict) -> bool | None:
    """True: the file matches its record. False: it is absent or differs. None: it could not be read right now."""
    try:
        if not os.path.isfile(path):
            return False
        return os.path.getsize(path) == rec["size"] and sha256_file(Path(path)) == rec["sha256"]
    except OSError:
        return None


def file_matches(path: str, rec: dict) -> bool:
    return copy_state(path, rec) is True


def copy_verified(src: str, dst: str, expect: str | None = None, stable: os.stat_result | None = None) -> str | None:
    """Copy src through a hidden part file next to dst while hashing, read the copy back, then move it into place.
    `expect` (a restore) must match. With `stable`, a source that changed since it was planned is not installed and None
    is returned: dst keeps its previous content. The modification time is copied, never the read-only attribute."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = os.path.join(os.path.dirname(dst), f".{uuid.uuid4().hex}.modops-part")
    h = hashlib.sha256()
    try:
        with open(src, "rb") as fi, open(tmp, "wb") as fo:
            for block in iter(lambda: fi.read(1 << 20), b""):
                h.update(block)
                fo.write(block)
            fo.flush()
            os.fsync(fo.fileno())
        now = os.stat(src)
        os.utime(tmp, ns=(now.st_atime_ns, now.st_mtime_ns))
        digest = h.hexdigest()
        if expect and digest != expect:
            raise ModopsError("BACKUP_VERIFY", f"{src}: SHA256 {digest} is not the manifest's {expect}")
        if sha256_file(Path(tmp)) != digest:
            raise ModopsError("BACKUP_VERIFY", f"{dst}: the written copy does not read back as {digest}")
        if stable is not None and (now.st_size, now.st_mtime_ns) != (stable.st_size, stable.st_mtime_ns):
            return None
        if os.path.exists(dst):
            make_writable(dst)
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return digest


def load_backup_manifest(dest: Path, must_exist=False) -> dict:
    path = dest / "manifest.json"
    if not path.is_file():
        if must_exist:
            raise ModopsError("BACKUP_MISSING", f"{dest}: no modops backup manifest")
        if dest.is_dir() and any(dest.iterdir()):
            raise ModopsError("BACKUP_DEST_NOT_EMPTY", f"{dest} holds files but no modops backup manifest; use a new or empty folder")
        return {"schema": BACKUP_SCHEMA, "mods": {}}
    data = read_json_file(path, "BACKUP_MANIFEST_INVALID")
    if not isinstance(data, dict) or data.get("schema") != BACKUP_SCHEMA or not isinstance(data.get("mods"), dict):
        raise ModopsError("BACKUP_MANIFEST_INVALID", f"{path}: not a {BACKUP_SCHEMA} manifest")
    seen = set()
    for name, entry in data["mods"].items():
        backup_name(name)
        if name_key(name) in seen:
            raise ModopsError("BACKUP_MANIFEST_INVALID", f"{path}: mod {name!r} is listed twice (names are case-insensitive)")
        seen.add(name_key(name))
        if (not isinstance(entry, dict) or not isinstance(entry.get("files"), dict) or not isinstance(entry.get("missing", []), list)
                or not isinstance(entry.get("stale", {}), dict) or not isinstance(entry.get("dirs", []), list)):
            raise ModopsError("BACKUP_MANIFEST_INVALID", f"{path}: mod {name!r} has no file table")
        for rel in entry.get("missing", []) + entry.get("dirs", []):
            safe_rel(rel)
        for table in (entry["files"], entry.get("stale", {})):
            for rel, rec in table.items():
                safe_rel(rel)
                if not (isinstance(rec, dict) and isinstance(rec.get("size"), int) and re.fullmatch(r"[0-9a-f]{64}", str(rec.get("sha256")))):
                    raise ModopsError("BACKUP_MANIFEST_INVALID", f"{path}: {name}/{rel} needs size and sha256")
    return data


def check_backup_dest(dest: Path, mo2: Path):
    """The backup never lives inside, or around, the MO2 instance or the repository (links resolved): pruning it must
    not reach them."""
    d = Path(os.path.realpath(dest))
    for other in (Path(os.path.realpath(mo2)), Path(os.path.realpath(REPO_ROOT))):
        if d == other or other in d.parents or d in other.parents:
            raise ModopsError("BACKUP_DEST_UNSAFE", f"{dest} overlaps {other}; choose a folder outside MO2 and the repository")


def check_no_links(root: Path):
    """backup-local never creates a link or junction, so one inside the backup was put there by someone else, and
    writing or deleting through it could reach anything. Fail closed."""
    base = win_long(root)
    if not os.path.isdir(base):
        return
    if is_link_dir(base):
        raise ModopsError("BACKUP_DEST_LINK", f"{root} is a link or junction")
    for dirpath, dirnames, filenames in os.walk(base):
        for name in dirnames + filenames:
            if is_link_dir(os.path.join(dirpath, name)):
                raise ModopsError("BACKUP_DEST_LINK", f"{os.path.join(dirpath, name)} is a link or junction inside the backup; remove it first")


def backup_selection(mo2: Path, profiles: list[str], rules: dict) -> dict[str, str]:
    """{mod folder: kind} for the local and translation mods enabled in any of the profiles. Two spellings of one
    folder (a case-only rename seen in one profile but not the other) count once."""
    chosen, keys = {}, {}
    for profile in profiles:
        for name, on in mod_states(mo2 / "profiles" / profile).items():
            try:
                backup_name(name)  # a modlist line such as "+..\..\X" must never reach outside mods/
            except ModopsError:
                report().add("BAD_MOD_NAME", "warn", f"{profile}/{name}", "not a plain folder name; not backed up")
                continue
            folder = mo2 / "mods" / name
            if not on or not folder.is_dir():
                continue
            if name_key(name) in keys:
                if keys[name_key(name)] != name:
                    report().add("BACKUP_NAME_CASE", "warn", name, f"the same folder as {keys[name_key(name)]!r}; backed up once")
                continue
            kind = catalog_kind(name, read_meta(folder), rules)
            if kind in BACKUP_KINDS:
                chosen[name] = kind
                keys[name_key(name)] = name
    return chosen


def save_backup_manifest(dest: Path, mods: dict, mo2: Path, profiles: list[str]):
    if len({name_key(n) for n in mods}) != len(mods):
        raise ModopsError("BACKUP_MANIFEST_INVALID", "two mods differ only by case; refusing to write the manifest")
    out = {}
    for name, entry in sorted(mods.items()):
        out[name] = {"kind": entry.get("kind", "local"), "files": dict(sorted(entry["files"].items()))}
        if entry.get("missing"):
            out[name]["missing"] = sorted(entry["missing"])
        if entry.get("stale"):
            out[name]["stale"] = dict(sorted(entry["stale"].items()))
        if entry.get("dirs"):
            out[name]["dirs"] = sorted(entry["dirs"])
    write_json(dest / "manifest.json", {"schema": BACKUP_SCHEMA, "updated": utc_now(), "mo2": str(mo2), "profiles": profiles, "mods": out})


def cmd_backup_local(args):
    """Mirror the enabled local and translation mods (the ones no download can bring back) into a backup folder:
    unchanged files are kept, new or changed ones copied and verified by SHA256, and what the mods no longer hold is
    removed. A mod stays in the backup while its folder is missing from MO2 (--prune-missing drops it); a disabled mod
    whose folder exists leaves the backup. --verify re-hashes the backup instead."""
    mo2, dest = Path(args.mo2), Path(args.dest)
    check_backup_dest(dest, mo2)
    if args.verify:
        return verify_backup(dest)
    rules = load_rules(args.rules)
    profiles = args.profile or [p for p in (rules["qa_profile"], rules["formal_profile"]) if p]
    if not profiles:
        raise ModopsError("USAGE", "backup-local needs --profile (or rules qa_profile/formal_profile)")
    if not (mo2 / "mods").is_dir():
        raise ModopsError("MO2_NOT_FOUND", f"{mo2} has no mods folder")
    for profile in profiles:
        if not (mo2 / "profiles" / profile / "modlist.txt").is_file():
            raise ModopsError("PROFILE_MISSING", f"profile has no modlist.txt: {profile}")
    manifest = load_backup_manifest(dest)
    check_no_links(dest / "mods")
    chosen = backup_selection(mo2, profiles, rules)
    if manifest["mods"] and not chosen:
        raise ModopsError("BACKUP_SELECTION_EMPTY", "no local mods are enabled, but the backup holds some; check --mo2 and --profile")
    previous = {name_key(n): n for n in manifest["mods"]}
    chosen_keys = {name_key(n) for n in chosen}
    state, todo, total, need, carried = {}, [], 0, 0, set()
    for name, kind in sorted(chosen.items()):
        prev = manifest["mods"].get(previous.get(name_key(name), ""), {})  # a case-only rename is the same mod
        old = prev.get("files") or {}
        old_keys = {name_key(r): r for r in old}
        # last good copies of files an earlier run was replacing: only a fallback, never a reason to skip a copy
        stale = {name_key(r): rec for r, rec in (prev.get("stale") or {}).items()}
        links, empty = [], []
        try:
            files = tree_files(mo2 / "mods" / name, links, empty)
        except ModopsError as exc:  # unreadable now: keep the last good backup as it is
            report().add("BACKUP_SOURCE_UNREADABLE", "warn", name, f"{exc}; the previous backup of this mod is kept")
            if prev:
                state[name] = prev
                carried.add(name)
            continue
        if (old or prev.get("stale")) and not links and not [r for r in files if name_key(r) != "META.INI"]:
            # emptied in place (a failed reinstall, a tool accident): treated like a vanished folder, never mirrored
            report().add("BACKUP_SOURCE_EMPTY", "warn", name, "the mod folder is empty now; its backup is kept (--prune-missing drops it)")
            if not args.prune_missing:
                state[name] = prev
                carried.add(name)
                continue
        kept, missing, keep_stale = {}, set(), {}
        for rel, st in files.items():
            total += st.st_size
            rec = old.get(old_keys.get(name_key(rel), ""))
            dst = win_long(dest / "mods" / name / rel)
            if rec and rec["size"] == st.st_size and rec.get("mtime_ns") == st.st_mtime_ns and os.path.isfile(dst) \
                    and os.path.getsize(dst) == st.st_size and os.stat(dst).st_mtime_ns == rec["mtime_ns"]:
                kept[rel] = rec
                continue
            fallback = rec or stale.get(name_key(rel))
            if fallback:
                keep_stale[rel] = fallback
            todo.append((name, rel, st))
            missing.add(rel)
            need += st.st_size
        for link in links:  # the game sees what MO2's VFS finds behind a link, but the backup cannot hold it safely
            report().add("BACKUP_SOURCE_LINK", "warn", f"{name}/{link}", "a link or junction; its files are not backed up")
            missing.add(link)
            for r, rec in list(old.items()) + list((prev.get("stale") or {}).items()):
                if name_key(r) == name_key(link) or name_key(r).startswith(name_key(link) + "/"):
                    keep_stale.setdefault(r, rec)  # copies made before it became a link stay until it is resolved
        state[name] = {"kind": kind, "files": kept, "missing": missing, "stale": keep_stale, "dirs": sorted(empty)}
    dropped, kept_missing = [], []
    for name in sorted(manifest["mods"]):
        if name_key(name) in chosen_keys:
            continue
        if (mo2 / "mods" / name).is_dir() or args.prune_missing:
            dropped.append(name)  # disabled, or explicitly pruned
        else:
            kept_missing.append(name)
            state[name] = manifest["mods"][name]
            carried.add(name)
            report().add("BACKUP_SOURCE_MISSING", "warn", name, "no longer in MO2's mods folder; its backup is kept (--prune-missing drops it)")
    free = shutil.disk_usage(dest if dest.exists() else Path(os.path.abspath(dest)).anchor).free
    print(f"{len(chosen)} mods, {total / 2**30:.2f} GiB; to copy: {len(todo)} files, {need / 2**30:.2f} GiB; "
          f"mods leaving the backup: {len(dropped)}; kept although missing in MO2: {len(kept_missing)}; free: {free / 2**30:.1f} GiB")
    report().add("BACKUP_PLAN", "info", str(dest), f"{len(chosen)} mods, {len(todo)} files to copy ({need} bytes), {len(dropped)} mods to drop")
    if need + (1 << 30) > free:
        raise ModopsError("BACKUP_NO_SPACE", f"{need / 2**30:.2f} GiB to copy but only {free / 2**30:.1f} GiB free on {dest}")
    if not args.apply:
        print("dry run: nothing written (add --apply)")
        return
    dest.mkdir(parents=True, exist_ok=True)
    save_backup_manifest(dest, state, mo2, profiles)  # from here on the manifest never lists a file that is not in place
    since_save = copied = 0
    for i, (name, rel, st) in enumerate(todo, 1):
        entry = state[name]
        src, dst = win_long(mo2 / "mods" / name / rel), win_long(dest / "mods" / name / rel)
        try:
            digest = copy_verified(src, dst, stable=st)
        except (OSError, ModopsError) as exc:  # locked, unreadable or a bad read-back; dst was not replaced
            report().add("BACKUP_FILE_UNREADABLE", "warn", f"{name}/{rel}", str(exc))
            digest = None
        if digest is None:
            last = entry["stale"].get(rel)
            if last and file_matches(dst, last):  # the last good copy is really still there: keep it listed
                entry["files"][rel] = last
                entry["missing"].discard(rel)
                entry["stale"].pop(rel, None)
            report().add("BACKUP_SOURCE_CHANGED", "warn", f"{name}/{rel}", "not copied this run (changed or unreadable); the next run tries again")
            continue
        entry["files"][rel] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": digest}
        entry["missing"].discard(rel)
        guarded = entry["stale"].pop(rel, None) is not None  # its old copy is gone now: record the new one at once
        copied += 1
        since_save += st.st_size
        if since_save >= BACKUP_SAVE_EVERY or guarded:
            save_backup_manifest(dest, state, mo2, profiles)
            since_save = 0
            print(f"   {i}/{len(todo)} files copied")
    for name, entry in state.items():  # a stale record is kept only while it guards a gap and its copy still matches
        if name in carried:
            continue  # untouched this run: nothing here may shrink
        gaps = [name_key(m) for m in entry.get("missing", ())]
        for rel, rec in list((entry.get("stale") or {}).items()):
            guards = any(name_key(rel) == g or name_key(rel).startswith(g + "/") for g in gaps)
            if not guards or copy_state(win_long(dest / "mods" / name / rel), rec) is False:
                entry["stale"].pop(rel)
    save_backup_manifest(dest, state, mo2, profiles)
    for name in dropped:  # removed only now that the saved manifest no longer lists them
        try:
            remove_tree(win_long(dest / "mods" / backup_name(name)))
        except OSError as exc:  # locked by a viewer or scanner; unlisted, so the next run retries
            report().add("BACKUP_SWEEP_SKIPPED", "warn", name, str(exc))
    swept = sweep_backup(dest, state)
    incomplete = sorted(n for n, e in state.items() if e.get("missing"))
    for name in incomplete:
        report().add("BACKUP_INCOMPLETE", "warn", name, f"{len(state[name]['missing'])} files could not be copied; restore refuses this mod")
    report().output(dest / "manifest.json")
    print(f"{dest}: {len(state)} mods backed up; {copied} files copied, {swept} stale files removed, {len(incomplete)} incomplete")


def sweep_backup(dest: Path, state: dict) -> int:
    """Delete every file under <dest>/mods that the manifest lists nowhere (neither as a copy nor as a last good copy):
    removed files and part files of an interrupted run. Then the empty folders. Names compare the way NTFS does; links
    and junctions are never followed; only <dest>/mods is touched."""
    root = win_long(dest / "mods")
    if not os.path.isdir(root):
        return 0
    mods = {name_key(n): e for n, e in state.items()}
    removed = 0

    def delete(path, subject, fn):
        # a file held open by a viewer, the indexer or antivirus: it is unlisted already, so the next run retries
        nonlocal removed
        try:
            fn(path)
            removed += 1
        except OSError as exc:
            report().add("BACKUP_SWEEP_SKIPPED", "warn", subject, str(exc))

    for child in os.listdir(root):
        path = os.path.join(root, child)
        entry = mods.get(name_key(child))
        if entry is None:
            delete(path, child, remove_tree)
            continue
        if is_link_dir(path):
            report().add("BACKUP_SWEEP_SKIPPED", "warn", child, "a link or junction; not followed")
            continue
        keep = {name_key(r) for r in list(entry["files"]) + list((entry.get("stale") or {}))}
        try:
            present = tree_files(Path(path))
        except ModopsError as exc:
            report().add("BACKUP_SWEEP_SKIPPED", "warn", child, str(exc))
            continue
        for rel in present:
            if name_key(rel) not in keep:
                delete(os.path.join(path, *rel.split("/")), f"{child}/{rel}", remove_tree)
    folders = []
    for dirpath, dirnames, _ in os.walk(root):
        dirnames[:] = [d for d in dirnames if not is_link_dir(os.path.join(dirpath, d))]
        folders += [os.path.join(dirpath, d) for d in dirnames]
    for folder in reversed(folders):  # deepest first; empty folders a mod needs are recorded in its "dirs"
        try:
            if not os.listdir(folder):
                os.rmdir(folder)
        except OSError:
            pass
    return removed


def verify_backup(dest: Path):
    manifest = load_backup_manifest(dest, must_exist=True)
    bad = checked = 0
    for name, entry in sorted(manifest["mods"].items()):
        if entry.get("missing"):
            report().add("BACKUP_INCOMPLETE", "warn", name, f"{len(entry['missing'])} files of the mod are not in the backup")
        for rel, rec in entry["files"].items():
            path = win_long(dest / "mods" / name / rel)
            checked += 1
            try:
                if not os.path.isfile(path):
                    bad += 1
                    report().add("BACKUP_FILE_MISSING", "error", f"{name}/{rel}", "listed in the manifest but not in the backup")
                elif os.path.getsize(path) != rec["size"] or sha256_file(Path(path)) != rec["sha256"]:
                    bad += 1
                    report().add("BACKUP_FILE_CORRUPT", "error", f"{name}/{rel}", "size or SHA256 differs from the manifest")
            except OSError as exc:
                bad += 1
                report().add("BACKUP_FILE_UNREADABLE", "error", f"{name}/{rel}", str(exc))
    print(f"{dest}: {checked} files checked, {bad} bad")


def in_gap(rel: str, gaps) -> bool:
    """True when rel is one of the backup's missing paths or lies under a missing folder (a link)."""
    k = name_key(rel)
    return any(k == g or k.startswith(g + "/") for g in gaps)


def restore_identical(target: Path, entry: dict, allow_incomplete: bool = False) -> bool:
    """True when the target folder already holds every backed-up file byte for byte, and anything else in it is a
    file the backup lacks (so the target is as complete as the backup, or more)."""
    if not os.path.isdir(win_long(target)) or is_link_dir(win_long(target)):
        return False
    try:
        if any(not os.path.isdir(win_long(target / d)) for d in entry.get("dirs", [])):
            return False
        if allow_incomplete and any(not os.path.lexists(win_long(target / r)) for r in entry.get("stale") or {}):
            return False  # the backup holds an older copy of a file the target lacks
        have = {name_key(r): (r, st) for r, st in tree_files(target).items()}
        want = entry["files"]
        gaps = [name_key(m) for m in entry.get("missing", [])]
        if [k for k in set(have) - {name_key(r) for r in want} if not in_gap(have[k][0], gaps)]:
            return False
        for rel, rec in want.items():
            found = have.get(name_key(rel))
            if not found or found[1].st_size != rec["size"] or sha256_file(Path(win_long(target / found[0]))) != rec["sha256"]:
                return False
    except (ModopsError, OSError):
        return False
    return True


def cmd_restore_local(args):
    """Copy mods back from a backup-local folder into this MO2 instance: missing mods are restored, mods already as
    complete as the backup skipped, incomplete backups refused. --allow-incomplete restores what there is, including
    the last verified older copy of a file being replaced, with a warning. A mod folder that exists with other content
    is left alone unless --force, which first moves it to modops/replaced/ and moves it back if the swap fails.
    Every restored file must match the manifest's SHA256."""
    mo2, src = Path(args.mo2), Path(args.src)
    if not (mo2 / "mods").is_dir() or not (mo2 / "profiles").is_dir():
        raise ModopsError("MO2_NOT_FOUND", f"{mo2} is not an MO2 instance (it needs mods and profiles folders)")
    check_backup_dest(src, mo2)
    manifest = load_backup_manifest(src, must_exist=True)
    if args.only is not None and not args.only:
        raise ModopsError("USAGE", "--only needs at least one mod name")
    by_key = {name_key(n): n for n in manifest["mods"]}
    names = list(dict.fromkeys(by_key.get(name_key(n), n) for n in args.only)) if args.only is not None else sorted(manifest["mods"])
    unknown = [n for n in names if n not in manifest["mods"]]
    if unknown:
        raise ModopsError("USAGE", f"not in the backup: {unknown}")
    leftovers = sorted((mo2 / "mods").glob(".modops-restore-*"))
    plan = []
    for name in names:
        entry = manifest["mods"][name]
        if entry.get("missing") and not args.allow_incomplete:
            report().add("RESTORE_INCOMPLETE", "warn", name, f"the backup lacks {len(entry['missing'])} of its files; --allow-incomplete restores the rest")
            print(f"== {name}: incomplete backup, skipped")
            continue
        target = mo2 / "mods" / name
        if os.path.lexists(win_long(target)):
            if restore_identical(target, entry, args.allow_incomplete):
                print(f"== {name}: already complete, skipped")
                continue
            if not args.force:
                report().add("RESTORE_CONFLICT", "warn", name, "the mod folder exists with other content; --force replaces it (moved aside first)")
                print(f"== {name}: exists with other content, skipped (use --force)")
                continue
        plan.append(name)
    print(f"{len(plan)} mods to restore" + (f"; {len(leftovers)} staging folders of an interrupted restore" if leftovers else ""))
    if not args.apply:
        if plan or leftovers:
            print("dry run: nothing written (add --apply)")
        return
    if not plan and not leftovers:
        return
    require_tools_closed()
    for leftover in leftovers:  # left by a restore that was killed; the backup still holds everything they held
        try:
            remove_tree(win_long(leftover))
            report().add("RESTORE_LEFTOVER_REMOVED", "info", leftover.name, "staging folder of an interrupted restore")
        except OSError as exc:
            report().add("RESTORE_LEFTOVER_KEPT", "warn", leftover.name, str(exc))
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    for name in plan:
        restore_one(mo2, src, name, manifest["mods"][name], args, stamp)


def restore_one(mo2: Path, src: Path, name: str, entry: dict, args, stamp: str):
    target = win_long(mo2 / "mods" / name)
    if os.path.lexists(target) and not args.force:  # appeared since planning
        report().add("RESTORE_CONFLICT", "warn", name, "the mod folder appeared during the restore; left alone")
        return
    files = dict(entry["files"])
    older = {}
    if args.allow_incomplete:  # the last verified copy of a file being replaced beats no copy at all
        for rel, rec in (entry.get("stale") or {}).items():
            if rel not in files and file_matches(win_long(src / "mods" / name / rel), rec):
                older[rel] = rec
    staging = win_long(mo2 / "mods" / f".modops-restore-{uuid.uuid4().hex[:8]}")
    aside = None
    keep_staging = False
    try:
        os.makedirs(staging)  # a mod may hold no files at all
        for rel in entry.get("dirs", []):
            os.makedirs(os.path.join(staging, *rel.split("/")), exist_ok=True)
        for rel, rec in {**older, **files}.items():
            copy_verified(win_long(src / "mods" / name / rel), os.path.join(staging, *rel.split("/")), expect=rec["sha256"])
        try:
            if os.path.lexists(target):
                aside = win_long(mo2 / "modops" / "replaced" / f"{name}-{stamp}-{uuid.uuid4().hex[:6]}")
                os.makedirs(os.path.dirname(aside), exist_ok=True)
                os.replace(target, aside)
            os.replace(staging, target)
        except BaseException:  # also Ctrl+C between the two renames: put the owner's folder back
            if aside and os.path.lexists(aside) and not os.path.lexists(target):
                try:
                    os.replace(aside, target)
                    aside = None
                except BaseException as back:  # a second Ctrl+C lands here too
                    keep_staging = True
                    report().add("RESTORE_ROLLBACK_FAILED", "error", name,
                                 f"the previous folder could not be put back ({back!r}): it is at {aside}; the verified restored copy is at {staging}",
                                 escalate="ROLLBACK_FAILED")
                    if not isinstance(back, Exception):
                        raise
            elif aside and os.path.lexists(aside) and not os.path.lexists(staging):  # interrupted just after the swap
                report().add("RESTORE_REPLACED", "warn", name, f"interrupted after the swap ({len(older)} older copies restored); "
                             f"the previous folder is kept at {aside}")
            elif aside and not os.path.lexists(aside):
                aside = None  # the move aside itself never happened
            raise
    except (ModopsError, OSError) as exc:
        report().add("RESTORE_FAILED", "error", name, str(exc))
        print(f"== {name}: FAILED: {exc}")
        return
    finally:
        if not keep_staging and os.path.lexists(staging):
            try:
                remove_tree(staging)
            except OSError as exc:
                report().add("RESTORE_LEFTOVER_KEPT", "warn", os.path.basename(staging), str(exc))
    if aside:
        report().add("RESTORE_REPLACED", "info", name, f"the previous folder is kept at {aside}")
    if older:
        report().add("RESTORE_OLDER_COPY", "warn", name, f"{len(older)} files restored as their last verified older copy: {sorted(older)[:5]}")
    gap = [m for m in entry.get("missing", []) if m not in older]
    if gap:
        report().add("RESTORE_INCOMPLETE", "warn", name, f"restored without {len(gap)} files the backup lacks")
    report().output(mo2 / "mods" / name)
    print(f"== {name}: restored ({len(files) + len(older)} files)")


# ---------------------------------------------------------------- auto: the one entry point




def open_auto_cycle(root: Path) -> Path | None:
    """cycle.json of the newest auto run under root that has not finished (None when every run is done)."""
    runs = sorted((d for d in root.iterdir() if d.is_dir() and (d / "cycle.json").is_file()), key=lambda d: d.name) if root.is_dir() else []
    if not runs:
        return None
    cy = read_cycle(runs[-1] / "cycle.json")
    return None if cy.get("overall") in ("PASS", "SKIPPED") else runs[-1] / "cycle.json"


def cmd_auto(args):
    """Detect the hardware, check the display settings, find Nexus updates for the QA profile's enabled mods and run
    update-cycle on them; an unfinished earlier run is resumed instead. Human steps (Nexus downloads without Premium)
    come back as NEEDS_HUMAN with their links: do them, then run auto again."""
    rules = load_rules(args.rules)
    qa, formal = args.qa_profile or rules["qa_profile"], args.formal_profile or rules["formal_profile"]
    if not qa or not formal:
        raise ModopsError("USAGE", "auto needs the QA and formal profiles (--qa-profile/--formal-profile or rules qa_profile/formal_profile)")
    root = Path(args.evidence)
    cycle = argparse.Namespace(mo2=args.mo2, rules=args.rules, qa_profile=qa, formal_profile=formal, stages=None,
                               no_runtime=args.no_runtime, formal_baseline=None, pilot=None, downloads=args.downloads,
                               min_free_gb=args.min_free_gb, resume=None, list=None, evidence=None)
    open_cycle = open_auto_cycle(root)
    if open_cycle:
        # A cycle resumes with the MO2 root and profiles it started with; after switching instances or profiles it would
        # otherwise keep changing the other one (review 2026-09-28).
        started = read_cycle(open_cycle).get("args") or {}
        now = {"mo2": os.path.normcase(os.path.abspath(args.mo2)), "qa_profile": qa, "formal_profile": formal}
        then = {"mo2": os.path.normcase(os.path.abspath(str(started.get("mo2") or ""))), "qa_profile": started.get("qa_profile"),
                "formal_profile": started.get("formal_profile")}
        if now != then:
            raise ModopsError("CYCLE_OTHER_INSTANCE", f"the unfinished cycle {open_cycle} belongs to {then}, not {now}; finish it with "
                              "those settings, or move its folder out of the evidence root to start over")
        print(f"== resume {open_cycle}")
        cycle.resume = str(open_cycle)
        return cmd_update_cycle(cycle)
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    root.mkdir(parents=True, exist_ok=True)
    run = next(root / n for n in [stamp] + [f"{stamp}-{i}" for i in range(1, 100)] if not (root / n).exists())
    run.mkdir()  # always a new folder: the up-to-date branch deletes it again
    try:
        items = auto_checks(args, qa, run)
    except BaseException:
        shutil.rmtree(run, ignore_errors=True)  # no cycle started: a half-filled run folder would only be clutter
        raise
    if not items:
        shutil.rmtree(run)  # nothing to do: leave no run folder behind
        print("UP_TO_DATE: no unambiguous Nexus or GitHub update for the enabled mods")
        return
    listing = run / "download-list.json"
    atomic_write(listing, (json.dumps(items, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    cycle.list, cycle.evidence = str(listing), str(run)
    print(f"== update-cycle {run / 'cycle.json'}")
    return cmd_update_cycle(cycle)


def auto_checks(args, qa: str, run: Path) -> list[dict]:
    """auto's read-only part: hardware, settings, Nexus and GitHub updates. Returns the download list."""
    hw = hardware_profile(read_gpus(), read_display(), read_memory_bytes(), read_cpu(), {})
    write_json(run / "hardware.json", hw)
    print(f"== hardware: {hw['gpu']['name']} {hw['gpu']['vram_gib']} GiB, {hw['ram_gib']} GiB RAM, "
          f"{hw['display'].get('width')}x{hw['display'].get('height')} @ {hw['display'].get('refresh_hz')} Hz -> tier {hw['tier']}")
    print("== settings-check")
    cmd_settings_check(argparse.Namespace(mo2=args.mo2, profile=qa, hardware=str(run / "hardware.json"), apply=False))
    print("== nexus-check")
    listing = run / "download-list.json"
    cmd_nexus_check(argparse.Namespace(mo2=args.mo2, rules=getattr(args, "rules", None), profile=qa, json=str(run / "nexus-check.json"), dll_only=False,
                                       enabled_only=True, newer_only=True, list_out=str(listing)))
    print("== github-check")
    items = json.loads(listing.read_bytes().decode("utf-8"))
    try:
        items += github_check(argparse.Namespace(mo2=args.mo2, profile=qa, json=str(run / "github-check.json"), list_out=None))
    except ModopsError as exc:
        if exc.code != "RATE_LIMIT":
            raise
        # the Nexus updates need not wait an hour for GitHub's anonymous quota; the next run checks GitHub again
        report().add("GITHUB_SKIPPED", "warn", "github-check", str(exc))
        print(f"   skipped: {exc}")
    return items


def utf8_streams() -> None:
    """Redirected output is UTF-8 and never raises. A pipe or file otherwise gets the ANSI code page (cp950 here), and one
    Simplified Chinese FOMOD group name crashed a whole install-list mid-run (2026-09-26). The cycle log and the model
    picker read UTF-8; a console keeps Python's own Unicode output."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, OSError, ValueError):  # StringIO in tests, a closed stream
            pass


def main(argv=None):
    utf8_streams()
    apply_model_config()  # the launcher's model choice, unless the environment names a model
    # Started from PowerShell 7, the inherited PSModulePath points Windows PowerShell 5.1 at 7's modules and built-in
    # cmdlets such as Get-FileHash fail to load; without the variable powershell.exe rebuilds its own default.
    os.environ.pop("PSModulePath", None)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mo2", default=DEFAULT_MO2, help="MO2 instance root (default MODOPS_MO2_ROOT or mo2_root in config/local-settings.json)")
    ap.add_argument("--report", help="write a modops.stage-report.v1 JSON report to this file")
    ap.add_argument("--rules", default=None, help="owner rules file (default config/modops-rules.json or MODOPS_RULES)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("skse-scan"); p.add_argument("--profile"); p.add_argument("--json"); p.add_argument("--only", nargs="*"); p.set_defaults(func=cmd_skse_scan)
    p = sub.add_parser("nexus-check"); p.add_argument("--profile"); p.add_argument("--json"); p.add_argument("--dll-only", action="store_true")
    p.add_argument("--enabled-only", action="store_true"); p.add_argument("--newer-only", action="store_true")
    p.add_argument("--list-out", help="write the unambiguous updates as a download list for install-list / update-cycle"); p.set_defaults(func=cmd_nexus_check)
    p = sub.add_parser("mod-check"); p.add_argument("mod", help="Skyrim SE Nexus mod URL or number")
    p.add_argument("--profile", help="profile to check against (default rules qa_profile)"); p.add_argument("--json")
    p.add_argument("--list-out", help="write the mod's newest main file as a download list for update-cycle"); p.set_defaults(func=cmd_mod_check)
    p = sub.add_parser("github-check"); p.add_argument("--profile", help="only mods enabled in this profile"); p.add_argument("--json")
    p.add_argument("--list-out", help="write the updates as a download list"); p.set_defaults(func=cmd_github_check)
    p = sub.add_parser("install"); p.add_argument("archive"); p.add_argument("--name", required=True); p.add_argument("--choose", nargs="*", default=[])
    p.add_argument("--profile", nargs="*"); p.add_argument("--replace"); p.add_argument("--disabled", action="store_true"); p.add_argument("--modid", type=int)
    p.add_argument("--version"); p.add_argument("--url"); p.add_argument("--force", action="store_true"); p.add_argument("--dry-run", action="store_true")
    p.add_argument("--fileid", type=int, help="Nexus file id (recorded in meta.ini; keys recorded FOMOD answers)")
    p.add_argument("--file-version", help="the Nexus file's own version field, recorded as nexusFileVersion")
    p.add_argument("--activate-plugins", action="store_true", help="add the mod's plugins to plugins.txt and loadorder.txt as active")
    p.add_argument("--allow-rejected", action="store_true", help="install even if SKSE would refuse a bundled DLL")
    p.add_argument("--state", choices=STATES, help="enabled state of the new mod (default enable; inherit judges it from the old mod)")
    p.add_argument("--reference", help="snapshot taken before the install; --state inherit reads the old mods' states from it")
    p.set_defaults(func=cmd_install)
    p = sub.add_parser("install-list"); p.add_argument("list"); p.add_argument("--profile", nargs="+", required=True)
    p.add_argument("--dry-run", action="store_true"); p.add_argument("--install-report", help="write modops.install-report.v1 JSON here")
    p.add_argument("--state", choices=STATES, default="inherit", help="default state of new mods (an entry's own state wins)")
    p.add_argument("--reference", help="snapshot taken before the run; old mods' states are read from it")
    p.add_argument("--downloads", nargs="+", default=default_downloads()); p.set_defaults(func=cmd_install_list)
    p = sub.add_parser("reconcile"); p.add_argument("--profile", nargs="+", required=True); p.add_argument("--reference")
    p.add_argument("--install-report", required=True); p.add_argument("--scan", help="skse-scan --json output for the new mods' verdicts")
    p.add_argument("--apply", action="store_true"); p.add_argument("--snapshot", help="where to snapshot before writing"); p.set_defaults(func=cmd_reconcile)
    p = sub.add_parser("carry-over"); p.add_argument("--old"); p.add_argument("--new"); p.add_argument("--install-report")
    p.add_argument("--reference", help="snapshot taken before the install; carried plugins get their reference state")
    p.add_argument("--profile", nargs="*", default=[], help="profiles whose plugins.txt lists carried plugins")
    p.add_argument("--apply", action="store_true"); p.set_defaults(func=cmd_carry_over)
    p = sub.add_parser("config-merge"); p.add_argument("--old"); p.add_argument("--new"); p.add_argument("--install-report")
    p.add_argument("--log", help="also write the modops.merge-log.v1 JSON here (dry runs too)")
    p.add_argument("--apply", action="store_true"); p.set_defaults(func=cmd_config_merge)
    p = sub.add_parser("fetch-github"); p.add_argument("--repo", required=True); p.add_argument("--asset", required=True, help="asset name glob")
    p.add_argument("--tag", default="latest"); p.add_argument("--out", required=True); p.add_argument("--sha256"); p.set_defaults(func=cmd_fetch_github)
    p = sub.add_parser("ensure-tools", help="verify or privately bootstrap the pinned portable 7-Zip needed by archive extraction")
    p.add_argument("--root", help="managed tool root (also MODOPS_7Z_ROOT; defaults to the app-owned local-data folder)")
    p.set_defaults(func=cmd_ensure_tools, guard=ensure_tools_destinations)
    p = sub.add_parser("plugins-check"); p.add_argument("--profile", required=True); p.add_argument("--json"); p.set_defaults(func=cmd_plugins_check)
    p = sub.add_parser("zhtw-check"); p.add_argument("--profile", required=True); p.add_argument("--json"); p.add_argument("--show", type=int, default=3)
    p.set_defaults(func=cmd_zhtw_check)
    p = sub.add_parser("zhtw-queue"); p.add_argument("action", choices=["export", "import"]); p.add_argument("--profile", required=True)
    p.add_argument("--from", dest="from_log", nargs="*", help="overlay-log.json files whose queued keys are added (export)")
    p.add_argument("--out", help="queue JSONL to write (export)"); p.add_argument("--in", dest="in_file", help="translated JSONL (import)")
    p.add_argument("--remaining", help="where rows that fail validation go (default <in>.remaining.jsonl)")
    p.add_argument("--apply", action="store_true", help="write the translation mod (import)"); p.set_defaults(func=cmd_zhtw_queue)
    p = sub.add_parser("zhtw-translate"); p.add_argument("--in", dest="in_file", required=True); p.add_argument("--out", required=True)
    p.add_argument("--endpoint", default=os.environ.get("MODOPS_LLM_BASE_URL", ""),
                   help=f"OpenAI-compatible base URL, {CLAUDE_SUBSCRIPTION} for the Claude Code CLI on the owner's subscription, "
                   f"or {GEMINI_SUBSCRIPTION} for the Gemini CLI on the owner's Google account (MODOPS_LLM_BASE_URL)")
    p.add_argument("--model", default=os.environ.get("MODOPS_LLM_MODEL", ""),
                   help="model id; haiku / sonnet for Claude, flash / pro for Gemini (MODOPS_LLM_MODEL)")
    p.add_argument("--allow-remote", action="store_true", help="allow a non-loopback endpoint")
    p.add_argument("--batch", type=int, default=30); p.add_argument("--timeout", type=float, default=300)
    p.add_argument("--remaining", help="where rows that fail validation go (default <out>.remaining.jsonl)")
    p.set_defaults(func=cmd_zhtw_translate)
    p = sub.add_parser("gemini-status", help="prepare the toolkit's Gemini CLI home and report what translation still needs")
    p.set_defaults(func=cmd_gemini_status)
    p = sub.add_parser("gemini-signin", help="for the owner in a console: sign the toolkit's Gemini CLI home in once")
    p.set_defaults(func=cmd_gemini_signin)
    p = sub.add_parser("retranslate"); p.add_argument("new"); p.add_argument("translated"); p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_retranslate)
    p = sub.add_parser("overlay-sync"); p.add_argument("--profile", required=True); p.add_argument("--install-report")
    p.add_argument("--mod", help="the updated mod"); p.add_argument("--old", help="the replaced old mod, still in mods/")
    p.add_argument("--log", help="also write the modops.overlay-log.v1 JSON here (dry runs too)")
    p.add_argument("--apply", action="store_true"); p.set_defaults(func=cmd_overlay_sync)
    p = sub.add_parser("overrides"); p.add_argument("mods", nargs="+"); p.add_argument("--profile", required=True)
    p.add_argument("--show", type=int, default=15, help="files listed per winning mod"); p.set_defaults(func=cmd_overrides)
    p = sub.add_parser("activate"); p.add_argument("plugins", nargs="+"); p.add_argument("--profile", nargs="+", required=True); p.set_defaults(func=cmd_activate)
    p = sub.add_parser("set-state"); p.add_argument("state", choices=["enable", "disable"]); p.add_argument("mods", nargs="*"); p.add_argument("--from-file")
    p.add_argument("--profile", nargs="+", required=True); p.set_defaults(func=cmd_set_state)
    p = sub.add_parser("probe-profile"); p.add_argument("--source", required=True); p.add_argument("--name", required=True); p.add_argument("--exclude", nargs="*", default=[]); p.set_defaults(func=cmd_probe_profile)
    p = sub.add_parser("generate"); p.add_argument("name", help="a rules.generators entry, e.g. pandora or pgpatcher")
    p.add_argument("--profile", required=True); p.add_argument("--changed-from", help="install report; skip when no changed file triggers it")
    p.add_argument("--apply", action="store_true"); p.set_defaults(func=cmd_generate)
    p = sub.add_parser("qa-verdict"); p.add_argument("--launch", required=True, help="Invoke-QaLaunch result.json")
    p.add_argument("--pilot", nargs="*", help="qa_pilot pilot.json files"); p.add_argument("--frames", help="PresentMon CSV")
    p.add_argument("--scene", help="rules.performance.baseline scene, e.g. interior or exterior")
    p.add_argument("--skip-s", type=float, default=30.0, help="seconds of frames dropped at the start")
    p.add_argument("--expect-loaded", nargs="*", help="SKSE plugin DLLs that must be loaded")
    p.add_argument("--install-report", help="expect every loading DLL this install report put in an enabled mod")
    p.add_argument("--profile"); p.add_argument("--out", help="verdict JSON (default verdict.json beside result.json)")
    p.set_defaults(func=cmd_qa_verdict)
    p = sub.add_parser("crash-triage"); p.add_argument("log", help="a CrashLoggerSSE crash-*.log"); p.add_argument("--profile", required=True)
    p.add_argument("--install-report", help="mods changed in this cycle"); p.add_argument("--json"); p.set_defaults(func=cmd_crash_triage)
    p = sub.add_parser("ini-effective"); p.add_argument("--profile", required=True); p.add_argument("--file", required=True, help="Data-relative INI")
    p.add_argument("--overlay", help="Data-relative INI whose keys beat --file"); p.add_argument("--key", required=True, help="Section:Key")
    p.add_argument("--log"); p.add_argument("--log-pattern", help="regular expression whose group 1 is the value the game used")
    p.set_defaults(func=cmd_ini_effective)
    p = sub.add_parser("formal-baseline"); p.add_argument("--out", required=True, help="new baseline JSON; an existing file is never replaced")
    p.add_argument("--qa-profile", help="the QA profile, left out (default rules qa_profile)")
    p.add_argument("--games", help="the game's My Games folder (default Documents/My Games/Skyrim Special Edition)")
    p.set_defaults(func=cmd_formal_baseline)
    p = sub.add_parser("stray-saves"); p.add_argument("--baseline", required=True, help="formal saves baseline JSON (roots, files)")
    p.add_argument("--qa-saves", required=True, help="the QA profile's saves folder"); p.add_argument("--since", type=float, required=True,
                                                                                                      help="run start, Unix seconds")
    p.add_argument("--dest", required=True); p.add_argument("--json"); p.add_argument("--apply", action="store_true")
    p.set_defaults(func=cmd_stray_saves)
    p = sub.add_parser("qa-roundtrip", help="T3: launch B's first save continues launch A's last save after a clean exit")
    p.add_argument("--before", required=True, help="launch A result.json"); p.add_argument("--after", required=True, help="launch B result.json")
    p.add_argument("--profile", required=True); p.add_argument("--json"); p.set_defaults(func=cmd_qa_roundtrip)
    p = sub.add_parser("profile-sync"); p.add_argument("--from", dest="from_profile", required=True, help="the QA profile")
    p.add_argument("--to", required=True, help="the formal profile"); p.add_argument("--verdict", required=True, help="qa-verdict JSON (PASS)")
    p.add_argument("--with-ini", action="store_true", help="also copy the profile INIs"); p.add_argument("--apply", action="store_true")
    p.set_defaults(func=cmd_profile_sync)
    p = sub.add_parser("cleanup-mods"); p.add_argument("--install-report", required=True)
    p.add_argument("--sync-report", help="the profile-sync --apply stage report (PASS, newer than the install report)")
    p.add_argument("--include-rollbacks", action="store_true", help="also delete leftover generator rollback folders")
    p.add_argument("--apply", action="store_true"); p.set_defaults(func=cmd_cleanup_mods)
    p = sub.add_parser("update-cycle"); p.add_argument("--list", help="download list for install-list")
    p.add_argument("--qa-profile"); p.add_argument("--formal-profile"); p.add_argument("--evidence", help="folder for cycle.json, reports and logs")
    p.add_argument("--resume", help="an earlier cycle.json: keep its unchanged PASS stages and continue")
    p.add_argument("--stages", nargs="*", help="run only these stages (preflight always runs)")
    p.add_argument("--no-runtime", action="store_true", help="stop before runtime QA; the cycle is parked (DEFER)")
    p.add_argument("--formal-baseline", help="formal saves baseline JSON (default MODOPS_FORMAL_SAVES_BASELINE)")
    p.add_argument("--pilot", nargs="*", help=f"qa_pilot scenarios for the runtime stage (default {' '.join(CYCLE_PILOTS)})")
    p.add_argument("--downloads", nargs="*", help="folders install-list searches for Nexus archives")
    p.add_argument("--min-free-gb", type=float, default=10.0); p.set_defaults(func=cmd_update_cycle)
    p = sub.add_parser("auto"); p.add_argument("--evidence", default=str(AUTO_EVIDENCE), help="root folder, one timestamped subfolder per run (default %(default)s)")
    p.add_argument("--qa-profile"); p.add_argument("--formal-profile"); p.add_argument("--no-runtime", action="store_true")
    p.add_argument("--downloads", nargs="*", help="folders install-list searches for Nexus archives")
    p.add_argument("--min-free-gb", type=float, default=10.0); p.set_defaults(func=cmd_auto)
    p = sub.add_parser("catalog-export"); p.add_argument("--profile"); p.add_argument("--out", required=True); p.set_defaults(func=cmd_catalog_export)
    p = sub.add_parser("catalog-enrich"); p.add_argument("catalog"); p.add_argument("--all", action="store_true", help="re-resolve every entry")
    p.add_argument("--write-meta", action="store_true", help="also record the ids of mods identified by archive in their meta.ini")
    p.set_defaults(func=cmd_catalog_enrich)
    p = sub.add_parser("plan-modlist"); p.add_argument("--catalog", required=True); p.add_argument("--out", required=True)
    p.add_argument("--hardware", help="hardware JSON (default: detect now)"); p.add_argument("--tier", choices=list(TIER_RESOLUTIONS))
    p.set_defaults(func=cmd_plan_modlist)
    p = sub.add_parser("plan-new-modlist", help="plan a new modlist from reviewed candidates, a request and hardware; plans only")
    p.add_argument("--candidates", required=True, help="modops.new-modlist-candidates.v1 JSON")
    p.add_argument("--request", required=True, help="modops.new-modlist-request.v1 JSON")
    p.add_argument("--hardware", required=True, help="modops.new-modlist-hardware.v1 JSON or `hardware --json` output")
    p.add_argument("--out", required=True, help="the modops.new-modlist-plan.v1 JSON to write")
    p.add_argument("--target-mo2", help="MO2 instance the plan is for; only its mod folder names are read")
    p.set_defaults(func=cmd_plan_new_modlist, guard=plan_destinations)
    p = sub.add_parser("acquire-new-modlist", help="re-verify a new-modlist plan, then check or (--execute) fetch its exact archives")
    p.add_argument("--plan", required=True, help="the modops.new-modlist-plan.v1 JSON exactly as plan-new-modlist wrote it")
    p.add_argument("--candidates", required=True); p.add_argument("--request", required=True); p.add_argument("--hardware", required=True)
    p.add_argument("--target-mo2", help="the MO2 instance the plan was made for; only its mod folder names are read")
    p.add_argument("--cache", required=True, help="dedicated acquisition cache folder, outside MO2 and the game (created with --execute)")
    p.add_argument("--manifest", required=True, help="the modops.new-modlist-acquisition.v1 JSON written with --execute")
    p.add_argument("--local", nargs="*", default=[], help="folders searched read-only for the exact archives, e.g. a download folder")
    p.add_argument("--execute", action="store_true", help="acquire; without it nothing is requested, copied or written but the report")
    p.add_argument("--max-mib", type=int, default=8192, help="largest archive accepted (default %(default)s MiB)")
    p.add_argument("--deadline-s", type=int, default=3600, help="wall-clock limit per archive: lookups, connections, API answers, redirects and body (default %(default)s s)")
    p.add_argument("--min-free-mib", type=int, default=2048, help="free space the cache drive keeps (default %(default)s MiB)")
    p.set_defaults(func=cmd_acquire_new_modlist, guard=acquire_destinations)
    p = sub.add_parser("install-new-modlist", help="install a COMPLETE acquisition into new mod folders and a new disposable trial profile")
    p.add_argument("--manifest", required=True, help="the COMPLETE modops.new-modlist-acquisition.v1 JSON")
    p.add_argument("--plan", required=True, help="the plan exactly as plan-new-modlist wrote it for --target-mo2")
    p.add_argument("--candidates", required=True); p.add_argument("--request", required=True); p.add_argument("--hardware", required=True)
    p.add_argument("--target-mo2", required=True, help="the MO2 instance the plan was made for and the trial is created in")
    p.add_argument("--trial", required=True, help="label of the new trial profile; the folders get a plan-scoped suffix")
    p.add_argument("--ini-file", nargs="*", default=[], help="approved Skyrim.ini / SkyrimPrefs.ini / SkyrimCustom.ini to seed the profile")
    p.add_argument("--execute", action="store_true", help="install; without it nothing is extracted or written but the report")
    p.add_argument("--max-extract-mib", type=int, default=65536, help="largest unpacked size per archive (default %(default)s MiB)")
    p.add_argument("--max-files", type=int, default=200000, help="most entries per archive (default %(default)s)")
    p.add_argument("--max-ratio", type=int, default=1000, help="largest unpacked-to-archive size ratio (default %(default)s)")
    p.add_argument("--deadline-s", type=int, default=1800, help="wall-clock limit per 7-Zip run (default %(default)s s)")
    p.add_argument("--min-free-mib", type=int, default=4096, help="free space the MO2 drive keeps (default %(default)s MiB)")
    p.set_defaults(func=cmd_install_new_modlist, guard=install_destinations)
    p = sub.add_parser("audit-new-trial", help="read-only audit of one install-new-modlist receipt: its journal, the installed bytes, the trial profile and loose-file overlaps")
    p.add_argument("--target-mo2", required=True, help="the MO2 instance the trial was installed into")
    p.add_argument("--receipt", required=True, help="<target>/modops/new-installs/<installation id>/receipt.json")
    p.add_argument("--plan", help="optional: the original plan whose bytes the receipt binds, to cross-check mapping and declarations")
    p.add_argument("--candidates", help="optional: the original candidates file whose bytes the receipt binds, for SKSE, family and conflict declarations")
    p.add_argument("--max-files", type=int, default=2000000, help="most folder entries inspected (default %(default)s)")
    p.add_argument("--max-hash-mib", type=int, default=1048576, help="most bytes hashed (default %(default)s MiB)")
    p.set_defaults(func=cmd_audit_new_trial, guard=audit_destinations)
    p = sub.add_parser("materialize-trial-inputs", help="check or privately materialize receipt-bound lexical generator inputs")
    p.add_argument("--target-mo2", required=True)
    p.add_argument("--receipt", required=True)
    p.add_argument("--plan")
    p.add_argument("--candidates")
    p.add_argument("--out-root", required=True, help="private owned output root outside every MO2/game/save root")
    p.add_argument("--execute", action="store_true", help="perform the bounded copy transaction; otherwise read-only check")
    p.add_argument("--max-files", type=int, default=2_000_000)
    p.add_argument("--max-hash-mib", type=int, default=1_048_576)
    p.add_argument("--max-copy-mib", type=int, default=65_536)
    p.add_argument("--min-free-mib", type=int, default=4_096)
    p.set_defaults(func=cmd_materialize_trial_inputs, guard=tm_preflight_destinations)
    p = sub.add_parser("hardware"); p.add_argument("--json", help="also write the result here"); p.set_defaults(func=cmd_hardware)
    p = sub.add_parser("settings-check"); p.add_argument("--profile", required=True); p.add_argument("--hardware", help="hardware JSON (default: detect now)")
    p.add_argument("--apply", action="store_true"); p.set_defaults(func=cmd_settings_check)
    p = sub.add_parser("open-downloads"); p.add_argument("--cycle", help="cycle.json (default: the open auto cycle)")
    p.add_argument("--evidence", default=str(AUTO_EVIDENCE)); p.add_argument("--print-only", action="store_true")
    p.set_defaults(func=cmd_open_downloads)
    p = sub.add_parser("backup-local"); p.add_argument("--dest", default=DEFAULT_BACKUP, help="backup folder (default MODOPS_BACKUP_DIR or backup_dir)")
    p.add_argument("--profile", nargs="*", help="profiles whose enabled mods count (default the rules' QA and formal profiles)")
    p.add_argument("--verify", action="store_true", help="re-hash the backup against its manifest instead")
    p.add_argument("--prune-missing", action="store_true", help="also drop backed-up mods whose folder is gone from MO2")
    p.add_argument("--apply", action="store_true"); p.set_defaults(func=cmd_backup_local)
    p = sub.add_parser("restore-local"); p.add_argument("--src", default=DEFAULT_BACKUP, help="backup folder (default MODOPS_BACKUP_DIR or backup_dir)")
    p.add_argument("--only", nargs="*", help="restore only these mods"); p.add_argument("--force", action="store_true")
    p.add_argument("--allow-incomplete", action="store_true", help="restore a mod even when its backup lacks some files")
    p.add_argument("--apply", action="store_true"); p.set_defaults(func=cmd_restore_local)
    p = sub.add_parser("status"); p.add_argument("--cycle", help="cycle.json of the open update cycle")
    p.add_argument("--qa-profile"); p.add_argument("--formal-profile"); p.set_defaults(func=cmd_status)
    p = sub.add_parser("next"); p.add_argument("--cycle", help="cycle.json of the open update cycle"); p.set_defaults(func=cmd_next)
    p = sub.add_parser("snapshot"); p.add_argument("--profile", nargs="+", required=True); p.add_argument("--ini", action="store_true")
    p.add_argument("--file", nargs="*", help="extra MO2-relative files or folders"); p.add_argument("--out", required=True); p.set_defaults(func=cmd_snapshot)
    p = sub.add_parser("restore"); p.add_argument("snapshot"); p.add_argument("--only", nargs="*", help="restore only sources matching these globs")
    p.set_defaults(func=cmd_restore)
    args = ap.parse_args(argv)
    stage = StageReport(args.cmd)
    _REPORTS.append(stage)
    legacy = 0
    guard = getattr(args, "guard", None)  # checks the command's destinations first and supplies its report writer
    try:
        if guard:
            guard(args)
        legacy = args.func(args) or 0
    except ModopsError as exc:
        print(str(exc), file=sys.stderr)
        stage.record_error(exc)
    except BaseException as exc:  # a crash or Ctrl-C must never leave a PASS report behind
        stage.add("UNHANDLED" if isinstance(exc, Exception) else "INTERRUPTED", "error", detail=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        _REPORTS.remove(stage)
        stage.finished = utc_now()
        if args.report and guard:
            if getattr(args, "write_report", None):  # absent when the guard refused the report destination
                try:
                    args.write_report(stage.to_json())
                except (ModopsError, OSError) as exc:
                    print(str(exc), file=sys.stderr)
                    stage.add("REPORT_NOT_WRITTEN", "error", detail=str(exc))
        elif args.report:
            Path(args.report).parent.mkdir(parents=True, exist_ok=True)
            Path(args.report).write_text(json.dumps(stage.to_json(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    code = EXIT_CODES[stage.status]
    sys.exit(code or legacy)


if __name__ == "__main__":
    main()
