import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import modops  # noqa: E402

import nexus_mcp  # noqa: E402  (tools/ is on sys.path through mo2fixture)

TOOL = Path(__file__).resolve().parents[1] / "tools" / "nexus_mcp.py"


def call(name, args=None):
    answer = nexus_mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args or {}}})
    result = answer["result"]
    return result.get("isError", False), result["content"][0]["text"]


class ProtocolTests(unittest.TestCase):
    def test_initialize_list_and_errors(self):
        init = nexus_mcp.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
        self.assertEqual((init["result"]["protocolVersion"], init["result"]["serverInfo"]["name"]), ("2025-03-26", "skyrim-modops-nexus"))
        newer = nexus_mcp.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2099-01-01"}})
        self.assertEqual(newer["result"]["protocolVersion"], nexus_mcp.PROTOCOLS[0])
        self.assertIsNone(nexus_mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertEqual(nexus_mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "resources/list"})["error"]["code"], -32601)
        self.assertEqual(nexus_mcp.handle(["not", "a", "request"])["error"]["code"], -32600)
        tools = nexus_mcp.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, set(nexus_mcp.TOOLS))
        self.assertTrue(all(t["annotations"]["readOnlyHint"] and t["inputSchema"]["additionalProperties"] is False for t in tools))

    def test_arguments_fail_closed(self):
        with mock.patch.object(nexus_mcp.modops, "nexus_query", side_effect=AssertionError("no request for bad arguments")):
            for name, args in [("nexus_mod", {"mod_id": "17230"}), ("nexus_mod", {"mod_id": True}), ("nexus_mod", {"mod_id": 0}),
                               ("nexus_mod", {"mod_id": 1, "extra": 1}), ("nexus_search_mods", {"query": " "}),
                               ("nexus_search_mods", {"query": "x", "count": 51}), ("nexus_mod_files", {"mod_id": 1, "include_old": "yes"}),
                               ("nexus_identify_archive", {}), ("nexus_identify_archive", {"md5": "zz"}),
                               ("nexus_identify_archive", {"md5": "0" * 32, "path": "x"}), ("no_such_tool", {})]:
                self.assertTrue(call(name, args)[0], (name, args))

    def test_stdio_round_trip(self):
        lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                 {"jsonrpc": "2.0", "method": "notifications/initialized"},
                 {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
        stdin = "".join(json.dumps(m) + "\n" for m in lines) + "{broken\n"
        env = dict(os.environ, MODOPS_NO_NEXUS_KEY="1")
        proc = subprocess.run([sys.executable, "-B", str(TOOL)], input=stdin.encode("utf-8"), capture_output=True, timeout=60, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        answers = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines()]
        self.assertEqual([a.get("id") for a in answers], [1, 2, None])
        self.assertEqual(len(answers[1]["result"]["tools"]), len(nexus_mcp.TOOLS))
        self.assertEqual(answers[2]["error"]["code"], -32700)


class ToolTests(unittest.TestCase):
    def test_search_passes_text_as_a_variable(self):
        seen = []

        def query(q, variables=None):
            seen.append((q, variables))
            return {"mods": {"totalCount": 1, "nodes": [{"modId": 17230, "name": "SSE Engine Fixes"}]}}
        with mock.patch.object(nexus_mcp.modops, "nexus_query", query):
            err, text = call("nexus_search_mods", {"query": 'Engine" } evil', "count": 3})
        self.assertFalse(err)
        self.assertNotIn("evil", seen[0][0])
        self.assertEqual(seen[0][1], {"name": 'Engine" } evil', "count": 3})
        self.assertEqual(json.loads(text)["mods"][0]["url"], "https://www.nexusmods.com/skyrimspecialedition/mods/17230")

    FILES = [{"fileId": 791424, "name": "APC - Version 2.0.0", "version": "2.0.0", "date": 20, "category": "OLD_VERSION"},
             {"fileId": 799399, "name": "APC - Latest Version", "version": "2.0.1", "date": 30, "category": "MAIN"}]
    UPDATES = {"file_updates": [{"old_file_id": 791424, "new_file_id": 799399}]}

    def successor(self, key, v1):
        with mock.patch.object(nexus_mcp.modops, "nexus_query", lambda q, v=None: {"modFiles": self.FILES}), \
                mock.patch.object(nexus_mcp.modops, "nexus_api_key", lambda: key), mock.patch.object(nexus_mcp.modops, "nexus_v1", v1):
            err, text = call("nexus_file_successor", {"mod_id": 188551, "file_id": 791424})
        self.assertFalse(err, text)
        return json.loads(text)

    def test_file_successor_uses_the_author_chain_only_with_a_key(self):
        got = self.successor("k" * 20, lambda path, key: self.UPDATES)
        self.assertEqual((got["successor"]["fileId"], got["basis"], got["author_chain"], got["note"]), (799399, "author update chain", [799399], None))
        self.assertNotIn("k" * 20, json.dumps(got))
        got = self.successor(None, lambda path, key: self.fail("no key, no request"))
        self.assertEqual((got["successor"], got["basis"]), (None, "ambiguous"))
        self.assertIn("no Nexus API key", got["note"])

        def down(path, key):
            raise nexus_mcp.modops.ModopsError("NEXUS_V1_HTTP", f"{path}: HTTP 503")
        got = self.successor("k" * 20, down)
        self.assertEqual((got["successor"], got["basis"]), (None, "ambiguous"))
        self.assertIn("HTTP 503", got["note"])

    def test_identify_archive_hashes_a_local_file(self):
        seen = []

        def query(q, variables=None):
            seen.append(variables)
            return {"fileHash": [{"fileName": "a.7z", "gameId": 1704, "modFile": {"fileId": 5, "name": "Main", "version": "1", "category": "MAIN",
                                                                                   "modId": 9, "mod": {"name": "Mod"}}},
                                 {"fileName": "a.7z", "gameId": 110, "modFile": {"fileId": 6, "modId": 1}}]}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(nexus_mcp.modops, "nexus_query", query):
            archive = Path(tmp) / "a.7z"
            archive.write_bytes(b"archive bytes")
            err, text = call("nexus_identify_archive", {"path": str(archive)})
        md5 = hashlib.md5(b"archive bytes").hexdigest()
        self.assertFalse(err, text)
        self.assertEqual(seen, [{"md5": md5}])
        self.assertEqual([(m["mod_id"], m["file_id"]) for m in json.loads(text)["matches"]], [(9, 5)])  # other games are dropped

    def test_pending_downloads_marks_the_ones_already_downloaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "auto" / "20260926T000000Z"
            downloads = Path(tmp) / "Downloads"
            run.mkdir(parents=True)
            downloads.mkdir()
            items = [{"old": "A 1.0", "name": "A", "source": "nexus", "mod_id": 11, "file_id": 101, "version": "1.1"},
                     {"old": "B 2.0", "name": "B", "source": "nexus", "mod_id": 22, "file_id": 202, "version": "2.1"},
                     {"old": "C 3.0", "name": "C", "source": "nexus", "mod_id": 33, "file_id": 303, "version": "3.1"}]
            (run / "download-list.json").write_text(json.dumps(items), encoding="utf-8")
            (downloads / "A 11 1.1 2026-09-20T10-00Z abc.7z").write_bytes(b"x")
            human = [{"code": "NEXUS_DOWNLOAD", "url": modops.nexus_file_url(m, f), "stage": "install-list"} for m, f in ((11, 101), (22, 202))]
            (run / "cycle.json").write_text(json.dumps({"schema": "modops.update-cycle.v1", "stages": [], "overall": "NEEDS_HUMAN",
                                                        "human_actions": human, "args": {"mo2": tmp, "list": str(run / "download-list.json"),
                                                                                         "downloads": [str(downloads)]}}), encoding="utf-8")
            listed = {m: [{"fileId": f, "version": v, "file_name": None}] for m, f, v in ((11, 101, "1.1"), (22, 202, "2.1"))}
            with mock.patch.object(nexus_mcp.modops, "nexus_files_of", lambda items: listed):
                got = nexus_mcp.pending_downloads({}, Path(tmp) / "auto")
        self.assertEqual([(d["name"], d["downloaded"]) for d in got["downloads"]], [("A", "A 11 1.1 2026-09-20T10-00Z abc.7z"), ("B", None)])
        self.assertEqual(got["missing"], 1)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(nexus_mcp.pending_downloads({}, Path(tmp))["cycle"])


if __name__ == "__main__":
    unittest.main()
