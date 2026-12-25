"""Privacy gate for everything that leaves this PC: scans a release zip, or exports the current commit as a fresh history. Publishes nothing."""
import io, os, re, subprocess, sys, zipfile
from pathlib import Path
AUTHOR = {"NAME": "Dragon Break Workshop", "EMAIL": "dragon-break-workshop@users.noreply.github.com"}
MAIL = re.compile(r"[A-Za-z0-9._%+-]{2,}@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}")
SAFE_MAIL = re.compile(r"(?:^(?:noreply|bot|actions|(?:\d+\+)?github-actions(?:\[bot\])?|dragon-break-workshop)@(?:users\.)?noreply\.github\.com$|^(?:actions|noreply)@github\.com$|@(?:[\w-]+\.)*(?:example(?:\.\w+)?|invalid|local|test)$)", re.I)
FIXTURE = re.compile(r"(?i)^(?:u|a\.txt|alice|bob|me|x|test|someone|public|user|name|owner|runner|runneradmin)$")  # invented names in tests and texts
USER_PATH = re.compile(r"(?i)[a-z]:[\\/]{1,2}users[\\/]{1,2}([\w.-]+)")
SECRET = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|sk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}|AIza[\w-]{35}|AKIA[A-Z0-9]{16}|xox[abpr]-[\w-]{20,})"
                    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|nxm://\S*[?&]key=[\w-]{8,}")

def git(repo, *args, **kw): return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, **kw).stdout
def private_words(repo):
    """The e-mail names and the Windows account of this PC and of the old history: they are never written down here."""
    mails = {m for m in git(repo, "log", "--all", "--format=%ae%n%ce").decode("utf-8", "replace").split() if "@" in m and not SAFE_MAIL.search(m)}
    words = {m for mail in mails for m in (mail, mail.split("@")[0])} | {os.environ.get("USERNAME", "")}
    return {w.casefold() for w in words if len(w) > 4 and w.casefold() not in {"administrator", "runner", "runneradmin", "codex", "agent", "noreply", "actions"}}
def hits(name, data, words):
    """What is private in one file; a DLL or EXE is also read as UTF-16."""
    texts, found = [data.decode("utf-8", "replace")], set()
    if b"\0" in data: texts += [data.decode("utf-16-le", "replace"), data[1:].decode("utf-16-le", "replace")]
    for text in [name, *texts]:
        low = text.casefold()
        found |= {"account" for w in words if w in low} | {"key" for _ in SECRET.finditer(text)}
        found |= {"e-mail" for m in MAIL.finditer(text) if not SAFE_MAIL.search(m.group(0)) and not (name.startswith("tests/") and re.search(r"://[^\s\"'<>]*$", text[:m.start()]))}
        found |= {"user path" for m in USER_PATH.findall(text) if not FIXTURE.match(m)}
    return sorted(found)
def scan(archive, words):
    with zipfile.ZipFile(archive) as z: return {i.filename: bad for i in z.infolist() if not i.is_dir() and (bad := hits(i.filename, z.read(i), words))}
def main(argv):
    repo = Path(__file__).resolve().parents[1]
    target = Path(argv[1]) if len(argv) == 2 and argv[0] in ("scan", "export") else sys.exit("usage: privacy.py scan <zip> | export <new folder>")
    export = argv[0] == "export"
    if export and target.exists(): sys.exit(f"STOP: {target} exists")
    archive = io.BytesIO(git(repo, "archive", "--format=zip", "HEAD")) if export else target
    if bad := scan(archive, private_words(repo)):
        for name, kinds in sorted(bad.items()): print(f"PRIVATE {name}: {', '.join(kinds)}")
        return 1
    if export:
        with zipfile.ZipFile(archive) as z: z.extractall(target)
        env = {**os.environ, **{f"GIT_{who}_{k}": v for who in ("AUTHOR", "COMMITTER") for k, v in AUTHOR.items()}}
        git(target, "init", "-q", "-b", "main")
        git(target, "-c", "core.autocrlf=false", "add", "-A")
        git(target, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "Dragon Break Workshop", env=env)
        if git(target, "log", "--format=%an <%ae>|%cn <%ce>").decode().strip() != "|".join([f"{AUTHOR['NAME']} <{AUTHOR['EMAIL']}>"] * 2): return 1
    print(f"CLEAN: {target}")
    return 0
if __name__ == "__main__": raise SystemExit(main(sys.argv[1:]))
