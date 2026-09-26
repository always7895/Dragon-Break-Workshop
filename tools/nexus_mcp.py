"""Read-only Nexus Mods MCP server for Skyrim-ModOps (stdio, standard library only).

Register it as {"command": "python", "args": ["-B", "tools/nexus_mcp.py"]} with the checkout as working directory.
Tools search Skyrim SE mods, read a mod's requirements and files, follow the author's update chain of a file,
identify a local archive by MD5, and list the Nexus downloads the open `modops auto` cycle waits for.

Nexus v2 GraphQL needs no key. The update chain uses v1 with the owner's personal API key (NEXUS_API_KEY or MO2's
login in the Windows Credential Manager); the key never appears in a result. Nothing here downloads, endorses,
tracks or logs in: Nexus serves files to accounts without Premium only through its website, so downloads stay manual.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import modops  # noqa: E402

SERVER = {"name": "skyrim-modops-nexus", "version": "1"}
PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
GAME = "skyrimspecialedition"
CURRENT = ("MAIN", "UPDATE", "OPTIONAL", "MISCELLANEOUS")


class ToolError(Exception):
    """A refusal the caller can act on; returned as an isError tool result, never as a protocol error."""


def mod_id_arg(args: dict, name: str = "mod_id") -> int:
    value = args.get(name)
    if type(value) is not int or value <= 0:
        raise ToolError(f"{name} must be a positive integer")
    return value


def mod_url(mod_id, file_id=None) -> str:
    return modops.nexus_file_url(mod_id, file_id) if file_id else f"https://www.nexusmods.com/{GAME}/mods/{mod_id}"


def day(ts) -> str | None:
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).date().isoformat() if isinstance(ts, (int, float)) else None


def search_mods(args: dict) -> dict:
    text = args.get("query")
    count = args.get("count", 10)
    if not isinstance(text, str) or not text.strip() or len(text) > 200:
        raise ToolError("query must be 1-200 characters")
    if type(count) is not int or not 1 <= count <= 50:
        raise ToolError("count must be an integer from 1 to 50")
    data = modops.nexus_query(
        "query($name: String!, $count: Int!) { mods(filter: {gameId: [{value: \"%d\", op: EQUALS}], name: [{value: $name, op: WILDCARD}]}, "
        "sort: [{endorsements: {direction: DESC}}], count: $count) { totalCount nodes { modId name version author summary updatedAt "
        "endorsements downloads } } }" % modops.NEXUS_GAME_ID, {"name": text.strip(), "count": count})
    page = data.get("mods") or {}
    return {"total": page.get("totalCount"), "mods": [n | {"url": mod_url(n["modId"])} for n in page.get("nodes") or []]}


def mod_info(args: dict) -> dict:
    mid = mod_id_arg(args)
    data = modops.nexus_query(
        "query($id: ID!) { mod(modId: $id, gameId: %d) { modId name version author summary updatedAt createdAt endorsements downloads "
        "status adultContent modRequirements { nexusRequirements { nodes { modId modName url notes externalRequirement } } } } }"
        % modops.NEXUS_GAME_ID, {"id": str(mid)})
    mod = data.get("mod")
    if not mod:
        raise ToolError(f"no Skyrim SE mod {mid}")
    reqs = ((mod.pop("modRequirements") or {}).get("nexusRequirements") or {}).get("nodes") or []
    return mod | {"url": mod_url(mid), "requirements": reqs}


def mod_files(args: dict) -> dict:
    mid = mod_id_arg(args)
    old = args.get("include_old", False)
    if not isinstance(old, bool):
        raise ToolError("include_old must be true or false")
    data = modops.nexus_query(
        "query($id: ID!) { modFiles(modId: $id, gameId: %d) { fileId name version category date sizeInBytes uri } }" % modops.NEXUS_GAME_ID,
        {"id": str(mid)})
    files = sorted(data.get("modFiles") or [], key=lambda f: f.get("date") or 0)
    shown = [f for f in files if old or f.get("category") in CURRENT]
    return {"mod_id": mid, "files": [{"fileId": f["fileId"], "name": f["name"], "version": f["version"], "category": f["category"],
                                      "date": day(f.get("date")), "size": f.get("sizeInBytes"), "archive": f.get("uri"),
                                      "url": mod_url(mid, f["fileId"])} for f in shown],
            "hidden_old_files": len(files) - len(shown)}


def file_successor(args: dict) -> dict:
    mid, fid = mod_id_arg(args), mod_id_arg(args, "file_id")
    data = modops.nexus_query(
        "query($id: ID!) { modFiles(modId: $id, gameId: %d) { fileId name version date category } }" % modops.NEXUS_GAME_ID, {"id": str(mid)})
    every = data.get("modFiles") or []
    mine = next((f for f in every if f["fileId"] == fid), None)
    if not mine:
        raise ToolError(f"file {fid} is not listed on mod {mid}")
    picked, why = modops.pick_update(every, str(fid), mine["version"])
    key = modops.nexus_api_key()
    chain, note = None, None if key else "no Nexus API key: the author's update chain was not read"
    if key:
        try:
            answer = modops.nexus_v1(f"games/{GAME}/mods/{mid}/files.json", key) or {}
        except modops.ModopsError as exc:
            answer, note = {}, f"the author's update chain was not read: {exc}"
        chain = modops.update_chain(answer.get("file_updates"), fid)
        end = modops.chain_successor(every, mine, answer.get("file_updates"))
        if why == "ambiguous" and end:
            picked, why = end, "author update chain"
    brief = (lambda f: f and {"fileId": f["fileId"], "name": f["name"], "version": f["version"], "category": f["category"],
                              "date": day(f.get("date")), "url": mod_url(mid, f["fileId"])})
    return {"installed": brief(mine), "successor": brief(picked), "basis": why, "author_chain": chain, "note": note}


def identify_archive(args: dict) -> dict:
    md5, path = args.get("md5"), args.get("path")
    if (md5 is None) == (path is None):
        raise ToolError("give exactly one of md5 or path")
    if path is not None:
        p = Path(str(path))
        if not p.is_file():
            raise ToolError(f"not a file: {p}")
        digest = hashlib.md5(usedforsecurity=False)
        with p.open("rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                digest.update(block)
        md5 = digest.hexdigest()
    if not isinstance(md5, str) or not re.fullmatch(r"[0-9a-fA-F]{32}", md5):
        raise ToolError("md5 must be 32 hex digits")
    data = modops.nexus_query(
        "query($md5: String!) { fileHash(md5: $md5) { fileName fileSize gameId modFile { fileId name version category modId mod { name } } } }",
        {"md5": md5.lower()})
    hits = [h for h in data.get("fileHash") or [] if str(h.get("gameId")) == str(modops.NEXUS_GAME_ID)]
    return {"md5": md5.lower(), "matches": [{"archive": h.get("fileName"), "mod_id": (h.get("modFile") or {}).get("modId"),
                                             "mod": ((h.get("modFile") or {}).get("mod") or {}).get("name"),
                                             "file_id": (h.get("modFile") or {}).get("fileId"), "file": (h.get("modFile") or {}).get("name"),
                                             "version": (h.get("modFile") or {}).get("version"),
                                             "category": (h.get("modFile") or {}).get("category")} for h in hits]}


def pending_downloads(args: dict, root: Path = None) -> dict:
    path = modops.open_auto_cycle(Path(root or modops.AUTO_EVIDENCE))
    if path is None:
        return {"cycle": None, "downloads": [], "note": "no open auto cycle"}
    cycle = modops.read_cycle(path)
    wanted = {h["url"] for h in cycle.get("human_actions") or [] if isinstance(h, dict) and h.get("code") == "NEXUS_DOWNLOAD"}
    opts = cycle.get("args") if isinstance(cycle.get("args"), dict) else {}
    mo2 = Path(opts.get("mo2") or modops.DEFAULT_MO2)
    folders = [Path(f) for f in opts.get("downloads") or [Path.home() / "Downloads", mo2 / "downloads"]]
    listed = opts.get("list")
    items = modops.validate_list(json.loads(Path(listed).read_bytes().decode("utf-8"))) if listed and Path(listed).is_file() else []
    out = []
    for item in items:
        if item.get("source", "nexus") != "nexus":
            continue
        url = modops.nexus_file_url(item["mod_id"], item.get("file_id"))
        if url in wanted:
            found = modops.find_download(folders, int(item["mod_id"]), modops.plain_version(str(item["version"])))
            out.append({"name": item["name"], "version": str(item["version"]), "mod_id": item["mod_id"], "file_id": item.get("file_id"),
                        "url": url, "downloaded": found.name if found else None})
    return {"cycle": str(path), "overall": cycle.get("overall"), "downloads": out,
            "missing": sum(1 for d in out if not d["downloaded"]),
            "next": "download the missing files on the Nexus website, then run: python tools/modops.py auto"}


TOOLS = {
    "nexus_search_mods": (search_mods, "Search Skyrim Special Edition mods on Nexus by name, most endorsed first.", {
        "query": {"type": "string", "description": "Name or part of it; * works as a wildcard"},
        "count": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10}}, ["query"]),
    "nexus_mod": (mod_info, "One Skyrim SE mod: version, author, summary, dates, endorsements and its Nexus requirements.", {
        "mod_id": {"type": "integer", "minimum": 1}}, ["mod_id"]),
    "nexus_mod_files": (mod_files, "A mod's files (main, update, optional, miscellaneous; include_old adds old and archived ones), oldest first.", {
        "mod_id": {"type": "integer", "minimum": 1}, "include_old": {"type": "boolean", "default": False}}, ["mod_id"]),
    "nexus_file_successor": (file_successor, "The file that replaces an installed file: same file line, else the author's declared update "
                             "chain (needs the Nexus API key). successor null means a human decides.", {
        "mod_id": {"type": "integer", "minimum": 1}, "file_id": {"type": "integer", "minimum": 1}}, ["mod_id", "file_id"]),
    "nexus_identify_archive": (identify_archive, "Identify a mod archive by MD5 (or a local file path, hashed here) against Nexus's file hashes.", {
        "md5": {"type": "string", "pattern": "^[0-9a-fA-F]{32}$"}, "path": {"type": "string"}}, []),
    "modops_pending_downloads": (pending_downloads, "The Nexus files the open `modops auto` cycle waits for, and which are already downloaded.",
                                 {}, []),
}


def tool_list() -> list[dict]:
    return [{"name": name, "description": desc, "annotations": {"readOnlyHint": True, "openWorldHint": True},
             "inputSchema": {"type": "object", "properties": props, "required": req, "additionalProperties": False}}
            for name, (_, desc, props, req) in TOOLS.items()]


def call_tool(name: str, args) -> dict:
    if name not in TOOLS:
        return {"content": [{"type": "text", "text": f"unknown tool {name!r}"}], "isError": True}
    func, _, props, _ = TOOLS[name]
    try:
        if not isinstance(args, dict) or set(args) - set(props):
            raise ToolError(f"arguments must be an object with only: {', '.join(props) or 'none'}")
        result = func(args)
    except (ToolError, modops.ModopsError) as exc:
        return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
    except Exception as exc:  # network failures after nexus_query's retries, malformed answers
        return {"content": [{"type": "text", "text": f"{type(exc).__name__}: {str(exc)[:300]}"}], "isError": True}
    return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}


def handle(msg) -> dict | None:
    """The JSON-RPC answer to one message, or None for notifications and stray responses."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
    if "method" not in msg or "id" not in msg:
        return None
    mid, method, params = msg["id"], msg["method"], msg.get("params") if isinstance(msg.get("params"), dict) else {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0], "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": SERVER, "instructions": "Read-only Nexus Mods lookups for the Skyrim-ModOps modlist. Downloads stay manual."}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": tool_list()}
    elif method == "tools/call":
        result = call_tool(params.get("name"), params.get("arguments", {}))
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> int:
    out = sys.stdout.buffer
    for raw in sys.stdin.buffer:
        if not raw.strip():
            continue
        try:
            msg = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            answer = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            answer = handle(msg)
        if answer is not None:
            out.write(json.dumps(answer, ensure_ascii=False).encode("utf-8") + b"\n")
            out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
