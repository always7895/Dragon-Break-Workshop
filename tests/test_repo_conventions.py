"""Mechanically enforced repository conventions (replaces redundant prose in AGENTS.md)."""
import ast, re, sys, unittest
from pathlib import Path
import fixture

ROOT = fixture.ROOT
STDLIB = set(getattr(sys, "stdlib_module_names", ())) | set(sys.builtin_module_names)
LOCAL_TOOLS = {p.stem for p in (ROOT / "tools").glob("*.py")}
PINNED_ACTION = re.compile(r"uses:\s*[^@\s]+@([0-9a-f]{40})\b")
ANY_ACTION = re.compile(r"uses:\s*([^@\s]+)@(\S+)")
MD_LINK = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)")


class RepoConventions(unittest.TestCase):
    def test_tools_python_stdlib_only_and_lf_only(self):
        for p in sorted((ROOT / "tools").glob("*.py")):
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF in {p.name}")
            tree = ast.parse(raw.decode("utf-8"), filename=str(p))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertTrue(top in STDLIB or top in LOCAL_TOOLS, f"non-stdlib import {top} in {p.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    self.assertTrue(top in STDLIB or top in LOCAL_TOOLS, f"non-stdlib import {top} in {p.name}")

    def test_powershell_utf8_bom_lf_and_no_invoke_expression(self):
        for p in sorted((ROOT / "tools").rglob("*.ps1")):
            raw = p.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), f"missing UTF-8 BOM in {p.relative_to(ROOT)}")
            self.assertNotIn(b"\r\n", raw, f"CRLF in {p.relative_to(ROOT)}")
            text = raw.decode("utf-8-sig")
            self.assertNotRegex(text, r"(?i)\b(?:Invoke-Expression|iex)\b", f"Invoke-Expression in {p.relative_to(ROOT)}")

    def test_github_actions_pinned_to_full_40_hex_sha(self):
        for yml in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            for line in yml.read_text(encoding="utf-8").splitlines():
                if m := ANY_ACTION.search(line):
                    self.assertIsNotNone(PINNED_ACTION.search(line), f"unpinned action {m.group(0)} in {yml.name}")

    def test_markdown_local_links_resolve(self):
        for md in [ROOT / "README.md", ROOT / "LICENSE-THIRD-PARTY.md", *(ROOT / "docs").glob("*.md")]:
            text = md.read_text(encoding="utf-8")
            for target in MD_LINK.findall(text):
                if target.startswith(("http://", "https://", "mailto:", "file://")):
                    continue
                resolved = (md.parent / target).resolve()
                self.assertTrue(resolved.exists(), f"broken link {target} in {md.relative_to(ROOT)}")


if __name__ == "__main__":
    unittest.main()
