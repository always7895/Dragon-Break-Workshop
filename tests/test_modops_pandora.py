"""Official Pandora provisioning (ensure-pandora): pinned recipe, bounded archive admission, owned extraction, conservative
retention, strict state classification and marker-based root protection. Everything is synthetic: small invented archives in a
temporary folder, a fake transport, no network, no payload execution, no real tool root."""
import ast
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import stat
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import private_only
from mo2fixture import modops, run, tree_hashes

WINDOWS = os.name == "nt"
DRIVE = "C" + ":"
TILDE_DIR = "Nemesis_Engine/mod/tkds/animationdatasinglefile/FirstPerson~1/"
TILDE = tuple(TILDE_DIR + n for n in ("TKDodgeBack~tkds$0.txt", "TKDodgeForward~tkds$3.txt", "TKDodgeLeft~tkds$1.txt",
                                      "TKDodgeRight~tkds$2.txt", "tkds$0.txt", "tkds$1.txt", "tkds$2.txt", "tkds$3.txt"))
EXE = "Tool Engine+.exe"
RECIPE_ID = modops.PANDORA_RECIPE_ID
FACTS = {"release": {"repo": "example/tool", "tag": "v1", "release_id": 1, "published_at": "2026-01-01T00:00:00Z",
                     "release_immutable": False, "source_commit": "0" * 40, "tag_object_type": "commit",
                     "attestation": "none_verified"},
         "license": {"spdx": "GPL-3.0-or-later", "status": "UNVERIFIED"}, "bundle": {"bundle_id": "synthetic"},
         "provenance_counts": {"synthetic": 1}}

UNCHANGED_SOURCE_SHA256 = {
    "ni_member":
        "04d62f6072f137d44337c34fe8d782b2d71f4447dea36eb8b6416fe581934b16",
    "ni_extract_zip":
        "8f9431d3239ae8248f5481a1e587be3c959cc718d3f8733a5eee73b3f82f40b4",
    "ni_extract_7z":
        "de734a7557042cc29bf209f667b42b4c6c6dae4bded453cd43efc102e15adcb7",
    "ni_7z_listing":
        "8852477942f20ea09071bc7a3d46b73790b92837b2fc9ffff2f5caae09ec0c3e",
    "ni_layout":
        "56a075688644636f0dc8419ed71bc0037a2a3acdbe45c93a1ea95a9edb1d016d",
    "ni_archive":
        "3b3ac03b8880013281df8654833de97606c91f402d6c5d8fcbdcdafc1caed414",
    "ni_limits":
        "c896095c6371baa1d37a014ec5d8456da4c802505ec4da60ab51e9aefab13bd5",
    "_Acquirer":
        "7e013139eeece9b9a149beade3597b6aaa2eb6a36e918a89a8453e5e61b7930f",
    "acquire_cache_root":
        "7ad31ce5ef2d77c3fa3299762256a109741c9f92685812e8de6ea17d04531f2d",
    "acquire_local_index":
        "0361cb0eca9fe2207d8f746bb2b657d8f4821177cc12b8f0a5085b321949e0bd",
    "sha256_file":
        "338468b0a00157c6803e6cce76021942f6e245a524f3d47bd396cccb8dc1f3f8",
    "_seven_zip_download":
        "fcd66cabfe34dea865c851a08fa80066ec1253dbcfca9b475dda3932c44fc865",
    "ensure_seven_zip":
        "b2114236dab72958ae06eb3c89e0dd9f9245c92e1e46db81ec00dfc572458230",
    "ensure_tools_destinations":
        "cb739a1072c9870a3beff28762ecdf81a8413e658538bedf3fbbe18ae721b19f",
    "cmd_ensure_tools":
        "733fec83ff1f59f5b5ed68d55478e6477d3d7c4f22cfe78a414cba6806261624",
    "tm_ledger_rollback":
        "53b79b1aada6211a34de2200eb96c45d6552fcf8e9c54e33180f34f4919d028b",
    "tm_mkdir_owned":
        "1284ab8e497663d3efd5a8c6d5c281eb529acf20cf4269d509ed4006040fd2ff",
    "tm_write_new":
        "c243163f2edeafe4a4b24332c8854586dd27573ecf51c1818db16b67bad93242",
    "tm_check_pins":
        "8c94704724c5f9dbd06238c7f7c791cc96db987bcb5e2f60835ec942776a947e",
    "tm_plain_file":
        "0ba00b3dc0e1fc885ecd07a3691898b03bbddcea4be3bf1e83a359a9cc217f96",
    "tm_plain_chain":
        "99dcabefb39eb1be51d2ff1691eb45bbfaada6f080b22e7dda4b743077f9d6f1",
    "tm_list_names":
        "60876ac3dc0e4e21657773dcba353629f756148d2066afc9b285244705480d3a",
    "tm_journal_append":
        "bc5961dce7039615c83dac237027ec32b89f34e290b9e62aa857dd7679f3752a",
    "ni_report_guard":
        "7b215f255842da324da9ac80b449270f5450374482cb9fd8da32b18f5453426b",
    "plan_write":
        "05c5096f1397bb24647ff468fff9a1aa5ccf5496e3c6085c4af57b307ba03e64",
    "audit_read":
        "0d931927081aaec526bb0165fd72bc125e1b24ee875c7b50cbb01d623d5dc90e",
    "audit_charge":
        "fafd5ee8b0a1d5f5e2721e32c5ef3fd2bd66a5d1b83b5a9204f0a0b31d7707c0",
    "acquire_get":
        "8f0eb7fb91ff8de7110a526816f342e488a53cf15379108ad067fb0b87ce5a75",
    "_acq_answer":
        "e45a44865d1110f3b9d70770d0407dc31dd0078e03252d208de2575b74b43438",
    "_acq_net_stop":
        "b016806abcdb8ba688bec3f285908155274fbaae5494124dc2b61dfc656350f2",
}

PRE_CHANGE_SOURCE_SHA256 = {
    "tm_verify_tree":
        "0e7ae55e670051d23612b030a1495ce3cd1401324da93498dad916554af879f2",
    "ni_protected_ancestry_guard":
        "12bd049f1f4b47015a104a382af2bf4fe7bf0b0c877ecc372f9b86a8014ff3ca",
    "main":
        "18a1159ee3219ad07d69037199a24d3976b5e229bacf36fb38a7c4fd2258c347",
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pseudo(n: int, seed: bytes) -> bytes:
    return hashlib.shake_256(seed).digest(n)


def synthetic_files() -> dict:
    files = {EXE: pseudo(2_621_440 + 17, b"exe"), "FNIS.esp": b"TES4 synthetic\n",
             "Pandora_Engine/Skyrim/Template/a.hkx": pseudo(40_000, b"a"), "Pandora_Engine/Skyrim/Template/b.xml": b"<x/>\n" * 500,
             "Pandora_Engine/mod/m/info.ini": b"[m]\nname=x\n", "Nemesis_Engine/mod/snusnu/x.txt": b"x\n"}
    for i, name in enumerate(TILDE):
        files[name] = f"tilde {i}\n".encode() * (i + 1)
    return files


class Case:
    """One synthetic archive with its recipe: the pins are computed from the archive bytes exactly as the real pins were."""

    def __init__(self, files=None, dirs=("Nemesis_Engine", "Pandora_Engine", "Pandora_Engine/Skyrim"), stored=("FNIS.esp",
                 "Pandora_Engine/mod/m/info.ini"), tilde=TILDE, mutate=None, attrs=None, extra=None):
        self.files = dict(synthetic_files() if files is None else files)
        self.tilde, self.dirs = tuple(tilde), tuple(dirs)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for d in self.dirs:
                info = zipfile.ZipInfo(d + "/", (2020, 1, 1, 0, 0, 0))
                info.external_attr = (0o40775 << 16) | 0x10
                z.writestr(info, b"")
            for name, data in self.files.items():
                info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
                info.external_attr = (attrs or {}).get(name, 0o100644 << 16)
                info.compress_type = zipfile.ZIP_STORED if name in stored else zipfile.ZIP_DEFLATED
                info.extra = (extra or {}).get(name, b"")
                z.writestr(info, data)
        self.zip = mutate(buf.getvalue()) if mutate else buf.getvalue()
        self.recipe = self.make_recipe()

    def make_recipe(self, **override):
        eocd = struct.unpack("<4sHHHHIIH", self.zip[-22:])
        entries, cd_size, cd_offset = eocd[3], eocd[5], eocd[6]
        infos = zipfile.ZipFile(io.BytesIO(self.zip)).infolist()
        canonical = json.dumps([[i.filename, 0 if i.is_dir() else i.file_size, 0 if i.is_dir() else i.CRC, 1 if i.is_dir() else 0]
                                for i in infos], separators=(",", ":"))
        inventory = [(p, len(d), sha(d)) for p, d in sorted(self.files.items())]
        present = tuple(t for t in self.tilde if t in self.files)
        recipe = modops.pandora_recipe(
            id=RECIPE_ID, asset={"name": "synthetic.zip", "size": len(self.zip), "sha256": sha(self.zip),
                                 "url": "https://github.com/example/tool/releases/download/v1/synthetic.zip"},
            archive={"entries": entries, "files": len(self.files), "dirs_explicit": sum(i.is_dir() for i in infos),
                     "dirs_all": len(modops.pd_dirs(self.files)), "unpacked": sum(len(d) for d in self.files.values()),
                     "manifest_sha256": sha(canonical.encode()), "cd_size": cd_size, "cd_offset": cd_offset,
                     "cd_sha256": sha(self.zip[cd_offset:cd_offset + cd_size])},
            inventory=inventory, inventory_sha256=modops.tm_inventory_sha({p: [s, d] for p, s, d in inventory}),
            tilde={"component": "FirstPerson~1", "members": present, "names_sha256": sha("\n".join(present).encode())},
            entry={"exe": EXE, "size": len(self.files.get(EXE, b"")), "sha256": sha(self.files.get(EXE, b""))},
            facts=FACTS, execute_budget=0, check_budget=0)
        recipe["execute_budget"] = modops.pd_budget_need(recipe, True) + (1 << 20)
        recipe["check_budget"] = modops.pd_budget_need(recipe, False) + (1 << 20)
        recipe.update(override)
        return recipe


class Response(io.BytesIO):
    status = 200

    def __init__(self, body, headers=None):
        super().__init__(body)
        self.headers = {"Content-Length": str(len(body))} if headers is None else headers

    def header(self, name):
        return self.headers.get(name)


def junction(target: Path, link: Path):
    import _winapi
    _winapi.CreateJunction(str(target), str(link))


def snapshot(root: Path) -> dict:
    """Everything below root as {relative path: (kind, sha256 or None)}, to prove that a command changed nothing."""
    found = {}
    for p in sorted(Path(root).rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_dir():
            found[rel] = ("dir", None)
        else:
            found[rel] = ("file", sha(p.read_bytes()))
    return found


class Died(BaseException):
    """A process death: nothing in the provisioning code may catch it as an ordinary failure."""


def journal_line(event: dict) -> bytes:
    return (json.dumps(event, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


class PinsTests(unittest.TestCase):
    def setUp(self):
        self.recipe = modops.pd_recipe()

    def test_recipe_pins_are_the_reviewed_constants(self):
        r = self.recipe
        self.assertEqual(r["id"], "pandora-behaviour-engine-plus/v4.4.0-beta/win-x64-selfcontained-zip")
        self.assertEqual(r["h8"], "bf7c5ae9")
        self.assertEqual(r["asset"]["size"], 53_458_080)
        self.assertEqual(r["asset"]["sha256"], "bf7c5ae96482908c5b78c2b0558d37dbf956229e77aa8f91ae557e541b966c13")
        self.assertEqual(r["asset"]["url"], "https://github.com/Monitor221hz/Pandora-Behaviour-Engine-Plus/releases/download/"
                         "v4.4.0-beta/Pandora_Behaviour_Engine_v4.4.0-beta_win-x64_net.zip")
        self.assertEqual(r["archive"], {
            "entries": 308, "files": 298, "dirs_explicit": 10, "dirs_all": 207, "unpacked": 140_229_209,
            "manifest_sha256": "60743551e7de23a53ac893f5a37eaafcba6714961df37d1cdbb9c8c7a719bf02", "cd_size": 37_072,
            "cd_offset": 53_420_986, "cd_sha256": "10e73cbab4036d54f21adea207d3d0d6db4f05b63d7c82a636050d846209e731"})
        self.assertEqual(modops.tm_inventory_sha(r["inventory_map"]),
                         "3b11274051dc7534f90c7f723aa6faec7abc968e0ea5bf9692e843c8570486c7")
        self.assertEqual(len(r["inventory"]), 298)
        self.assertEqual(sum(size for _, size, _ in r["inventory"]), 140_229_209)
        self.assertEqual(len(r["dirs"]), 207)
        self.assertEqual(r["entry"], {"exe": "Pandora Behaviour Engine+.exe", "size": 118_070_777,
                                      "sha256": "f49756a3fe57768b4e1e89c836e274aaa466f982ee298660eb8a0d8d3f9ba962"})
        self.assertEqual(r["archive"]["cd_offset"] + r["archive"]["cd_size"] + 22, r["asset"]["size"])

    def test_exactly_eight_short_name_member_paths_in_one_component(self):
        tilde = self.recipe["tilde"]
        self.assertEqual(tilde["component"], "FirstPerson~1")
        self.assertEqual(len(tilde["members"]), 8)
        self.assertEqual(sha("\n".join(tilde["members"]).encode()), "5c97db0688e569abbc1f5237bdb2489dfdee91373692ad94efd18fd38c1c2b5b")
        self.assertEqual(set(tilde["members"]), {p for p in self.recipe["inventory_map"] if "FirstPerson~1" in p.split("/")})
        for name in tilde["members"]:
            self.assertEqual([p for p in name.split("/") if modops.re.search(r"~\d", p)], ["FirstPerson~1"])
            self.assertFalse(modops.re.fullmatch(r"[^.]{1,8}(\.[^.]{1,3})?", "FirstPerson~1"))

    def test_budgets_equal_the_reviewed_formulas_with_headroom(self):
        r = self.recipe
        size, total = r["asset"]["size"], r["archive"]["unpacked"]
        self.assertEqual(size + size + 3 * total, 527_603_787)
        self.assertEqual(modops.PANDORA_METADATA_CAP, 2_367_488)
        need = modops.pd_budget_need(r, True)
        self.assertEqual(need, 527_603_787 + 3 * 2_367_488 + 2 * 4096 + 22 + 37_072)
        self.assertEqual(r["execute_budget"], 512 << 20)
        self.assertEqual(r["execute_budget"] - need, 2_119_375)
        self.assertEqual(modops.pd_budget_need(r, False), 142_596_697)
        self.assertEqual(r["check_budget"], 144 << 20)
        self.assertEqual(r["check_budget"] - modops.pd_budget_need(r, False), 8_398_247)
        self.assertEqual(modops.pd_budget_need(r, True, download=False), need - size)

    def test_path_budget_in_utf16_units(self):
        r = self.recipe
        self.assertEqual(modops.PANDORA_PATH_PREFIX_UNITS, 33)
        self.assertEqual(r["longest_member"], 101)
        self.assertEqual(259 - 33 - 101, 125)
        self.assertEqual(modops.pd_units("a\U0001F600"), 3)
        with mock.patch.object(modops, "pd_platform_ok", lambda: True), mock.patch.object(modops, "ni_named_roots", lambda named: set()):
            ok = DRIVE + "\\" + "a" * (125 - 3)
            self.assertEqual(modops.pd_units(ok), 125)
            modops.pd_root_guard(ok, None, r)
            with self.assertRaises(modops.ModopsError) as caught:
                modops.pd_root_guard(ok + "a", None, r)
            self.assertEqual(caught.exception.code, "PANDORA_PATH_BUDGET")
            with self.assertRaises(modops.ModopsError) as caught:
                modops.pd_root_guard(DRIVE + "\\" + "a" * 121 + "\U0001F600", None, r)
            self.assertEqual(caught.exception.code, "PANDORA_PATH_BUDGET")

    def test_inconsistent_recipes_are_refused(self):
        r = self.recipe
        def tampered(mutate):
            copy = json.loads(json.dumps({k: v for k, v in r.items() if k not in ("inventory_map", "children", "tilde")}))
            copy["inventory_map"] = {p: list(v) for p, v in r["inventory_map"].items()}
            copy["children"] = r["children"]
            copy["tilde"] = {"component": r["tilde"]["component"], "members": r["tilde"]["members"], "names_sha256": r["tilde"]["names_sha256"]}
            copy["inventory"] = tuple(tuple(row) for row in r["inventory"])
            copy["gaps"] = tuple(r["gaps"])
            mutate(copy)
            return copy
        cases = {
            "size": lambda c: c["inventory_map"].__setitem__(c["inventory"][0][0], [1, "0" * 64]),
            "budget": lambda c: c.__setitem__("execute_budget", c["execute_budget"] - 2_119_376),
            "check budget": lambda c: c.__setitem__("check_budget", 1),
            "digest": lambda c: c.__setitem__("inventory_sha256", "0" * 64),
            "h8": lambda c: c.__setitem__("h8", "00000000"),
            "tilde digest": lambda c: c["tilde"].__setitem__("names_sha256", "0" * 64),
            "tilde member": lambda c: c["tilde"].__setitem__("members", c["tilde"]["members"][:7]),
            "central directory": lambda c: c["archive"].__setitem__("cd_offset", c["archive"]["cd_offset"] - 1),
            "keys": lambda c: c.pop("facts"),
        }
        for label, mutate in cases.items():
            with self.subTest(label), self.assertRaises(modops.ModopsError) as caught:
                modops.pd_recipe_check(tampered(mutate))
            self.assertEqual(caught.exception.code, "PANDORA_RECIPE_INVALID")

    @unittest.skipUnless(os.environ.get("MODOPS_PANDORA_ZIP"), "set MODOPS_PANDORA_ZIP to a retained official archive to check its admission (structure only, nothing is extracted)")
    def test_real_archive_admission_reads_only_the_bounded_structure(self):
        hashes = [1 << 20]
        with open(os.environ["MODOPS_PANDORA_ZIP"], "rb") as fh:
            view, zf = modops.pd_zip_open(fh, self.recipe, hashes, modops.time.monotonic() + 60)
            self.assertEqual(len(zf.infolist()), 308)
        self.assertEqual((1 << 20) - hashes[0], 22 + 37_072)
        self.assertEqual(view.reads, 0)


class UnchangedCodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        text = Path(modops.__file__).read_text("utf-8")
        cls.source = text
        cls.nodes = {n.name: n for n in ast.parse(text).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}

    def segment(self, name):
        return sha(ast.get_source_segment(self.source, self.nodes[name]).encode("utf-8"))

    # AUTO-S6a (private-evidence/reviews/auto-all-20261024/exec-s6/PIN-S6a-R4.md, review-s6a-pandora-pin): pin the
    # plan-seal forms, then mechanically undo ONLY the seal checks to require the historical digests unchanged.
    S6A_SEALED = {
        "_Acquirer": "49706dc789abb43361b88ba1ed247e96be208be0ec0d4a615a250efde39fa358",
        "ni_report_guard": "215272563bb2c7293b4bf2285efcbba1eb53976ac6e70c135bba8da0b2279696",
    }
    S6A_ACQUIRER_REMOVALS = (
        ("        self.args = args\n", 1),
        ('    def guard(self):\n        require_plan_seal(self.args, "acquire")\n\n', 1),
        ("        self.guard()\n", 9),
        ("            self.guard()\n", 1),
        ("                self.guard()\n", 1),
    )
    S6A_REPORT_EARLY = '        if prefix == "INSTALL":\n            require_plan_seal(args, "install")\n        return\n'
    S6A_REPORT_PUBLISH = ('    def publish(data):\n'
                          '        if prefix == "INSTALL":\n'
                          '            require_plan_seal(args, "install")\n'
                          '        plan_write(rp, plan_json_bytes(data), input_ids)\n'
                          '        if prefix == "INSTALL":\n'
                          '            require_plan_seal(args, "install")\n'
                          '    if prefix == "INSTALL":\n'
                          '        require_plan_seal(args, "install")\n'
                          '    args.write_report = publish')

    # PIN-S6b-1-R7.md and review-s6b-1-7: exact S6b bytes and their mechanical reversal.
    S6B1_SEALED = {'_Acquirer': 'd083f9f0f14c51bf863b1a86cc18e5f918741e5a38074cfc1573453847a9ccb9',
     'acquire_get': 'f70eaaff2787d9d6b95acff01c4c51a8a8ae21d5e05c14c780ef69b1a61f1c8d',
     '_acq_answer': 'b3448fd234cd52f23a1b29aab8bbfdae5c6a17f9d24709b913b860edf4ef4edf',
     '_seven_zip_download': 'f707f297a4556bf243de141aa7c2c5e26b7f0b14f13250395d8dbeb07ebb59b4'}
    S6B1_CHANGES = {'_Acquirer': [('        self.quota, self.handoffs = [], []\n', '', 1),
                   ('        acq_charge(download_bytes=st.st_size)  # a cache hit is still verified: its bytes are charged before they are read\n',
                    '',
                    1),
                   ('    def quarantine_rejected(self, part: Path, item, observed: str, size: int) -> str:\n'
                    '        """Keep the bytes of a network archive whose SHA256 is not the plan\'s, with their evidence, in cache/quarantine: never in '
                    'archives/, never a cache hit."""\n'
                    '        folder = self.folder("quarantine")\n'
                    '        target = folder / f"{item[\'sha256\']}.{observed}.rejected"\n'
                    '        try:\n'
                    '            _acq_publish(part, target)\n'
                    '        except FileExistsError:\n'
                    '            pass  # the same rejected bytes are already held; the partial copy is removed by the caller\n'
                    '        note = json.dumps({"schema": "modops.acquisition-rejected.v1", "id": item["id"], "file_name": item["file_name"], '
                    '"expected_sha256": item["sha256"],\n'
                    '                           "observed_sha256": observed, "bytes": size, "route": item["retrieval"]["route"]}, '
                    'sort_keys=True).encode() + b"\\n"\n'
                    '        try:\n'
                    '            fd = os.open(_acq_io(target.with_name(target.name + ".json")), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, '
                    '"O_BINARY", 0), 0o600)\n'
                    '            with os.fdopen(fd, "wb") as fh:\n'
                    '                fh.write(note)\n'
                    '        except FileExistsError:\n'
                    '            pass\n'
                    '        return target.relative_to(self.cache).as_posix()\n'
                    '\n'
                    '    def store(self, item, chunks, total: int | None, *, reject=False) -> tuple[Path, int]:\n',
                    '    def store(self, item, chunks, total: int | None) -> tuple[Path, int]:\n',
                    1),
                   ('        if total is not None:\n'
                    '            acq_charge(disk_bytes=total)  # the disk reservation, charged before the partial file exists\n',
                    '',
                    1),
                   ('                    per_block = ({"download_bytes": len(block)} if reject else {}) | ({"disk_bytes": len(block)} if total is None '
                    'else {})\n'
                    '                    if per_block:  # before the block is written; a local copy of a known size was reserved up front and is disk, '
                    'not a download\n'
                    '                        acq_charge(**per_block)\n',
                    '',
                    1),
                   ('                kept = self.quarantine_rejected(part, item, h.hexdigest(), size) if reject else None\n', '', 1),
                   ('                               f"expected {item[\'sha256\']}; " + (f"the rejected bytes are kept for inspection in {kept} and '
                    'nothing was published"\n'
                    '                                                                  if kept else "nothing was kept"), "FAIL")\n',
                    '                               f"expected {item[\'sha256\']}; nothing was kept", "FAIL")\n',
                    1),
                   ('                    acq_charge(network_bytes=len(block))\n', '', 1),
                   ('            return self.store(item, chunks(), total, reject=True)\n', '            return self.store(item, chunks(), total)\n', 1),
                   ('        headers = nexus_headers(key)\n', '        headers = {"apikey": key, "Accept": "application/json"}\n', 1),
                   ('        if (not isinstance(info, dict) or info.get("file_id") != fid or info.get("file_name") != item["file_name"]\n'
                    '                or ("mod_id" in info and info["mod_id"] != mid) or ("version" in info and info["version"] != item["version"])):\n',
                    '        if not isinstance(info, dict) or info.get("file_id") != fid or info.get("file_name") != item["file_name"]:\n',
                    1),
                   ('            acq_check_stop()  # a standing global stop is met before an attempt is charged\n'
                    '            acq_require_time()\n'
                    '            acq_charge(attempts=1)  # every dispatch attempt is charged first and never refunded, whatever its outcome\n',
                    '',
                    1),
                   ('            detail = str(stop)\n'
                    '            if stop.evidence:\n'
                    '                self.quota.append({"id": item["id"]} | stop.evidence)\n'
                    '            if self.execute and stop.status == "NEEDS_HUMAN" and stop.code in ("ACQUIRE_MANUAL", "ACQUIRE_NEXUS_MANUAL", '
                    '"ACQUIRE_ACCESS_REFUSED"):\n'
                    '                try:\n'
                    '                    written = self.handoff(item, stop)\n'
                    '                    self.handoffs.append({"id": item["id"], "code": stop.code} | written)\n'
                    '                    detail += f"; typed handoff {written[\'path\']} (sha256 {written[\'sha256\']})"\n'
                    '                except (OSError, toolkit_sibling("autonomy_supply").LedgerError) as exc:  # the handoff\'s own refusals only\n'
                    '                    detail += f"; the typed handoff could not be written ({getattr(exc, \'code\', type(exc).__name__)})"\n'
                    '                except _AcqStop as inner:  # an unsafe cache or a ledger stop is never an owner action: the item fails (a deferral '
                    "of the owner's activity, a ModopsError, propagates)\n"
                    '                    return base | {"state": inner.state, "status": inner.status, "code": inner.code, "detail": f"{detail}; '
                    '{inner}"}\n'
                    '            return base | {"state": stop.state, "status": stop.status, "code": stop.code, "detail": detail} | (\n',
                    '            return base | {"state": stop.state, "status": stop.status, "code": stop.code, "detail": str(stop)} | (\n',
                    1),
                   ('\n'
                    '    def handoff(self, item, stop) -> dict:\n'
                    '        """Write the immutable modops.external-file-handoff.v1 of an owner-only route (the owner downloads; nothing here requests a '
                    'site). The expected identity is typed: a\n'
                    '        publisher digest is PUBLISHER_DIGEST, a catalogue hash SHA256, and only an explicit Nexus MD5 is NEXUS_MD5, which never '
                    'becomes a SHA256."""\n'
                    '        r, rights = item["retrieval"], item.get("rights") or {}\n'
                    '        expected = ("NEXUS_MD5", item["nexus_md5"]) if item.get("nexus_md5") else (\n'
                    '            "PUBLISHER_DIGEST" if item["hash_trust"] == "publisher-digest" else "SHA256", item["sha256"])\n'
                    '        local = getattr(self.args, "local", None)\n'
                    '        doc = toolkit_sibling("autonomy_supply").external_file_handoff(\n'
                    '            reason=stop.code, community=item["community"], author=item.get("author") or "NOT_RECORDED", page_url=stop.url or '
                    'item["page_url"],\n'
                    '            mod_id=r.get("mod_id") or "NOT_RECORDED", mod_name=item["name"], file_id=item.get("file_id") or r.get("file_id") or '
                    '"NOT_RECORDED",\n'
                    '            file_name=item["file_name"], file_version=item["version"], archive_name=item["file_name"],\n'
                    '            destination=str(local[0]) if local else "the --local folder of the next explicit run",\n'
                    '            rights={"retrieval": rights.get("acquire", "unknown"), "install": rights.get("install", "unknown"),  # installation has '
                    'its own catalogue field; absent is unknown, never copied from acquire\n'
                    '                    "other": f"modify={rights.get(\'modify\', \'unknown\')};translate={rights.get(\'translate\', '
                    '\'unknown\')};redistribute={rights.get(\'redistribute\', \'unknown\')}"},\n'
                    '            expected=expected, sealed_sha256=item["sha256"] if expected[0] == "NEXUS_MD5" else None)\n'
                    '        return toolkit_sibling("autonomy_supply").write_handoff(self.folder("handoffs"), doc)\n',
                    '',
                    1)],
     'acquire_get': [('        acq_charge_request(_acq_host(current))  # AUTO-S6b: each hop, the first request included, is charged before its lookup\n',
                      '',
                      1)],
     '_acq_answer': [('    evidence = _acq_quota(resp, host) if limited else None\n', '', 1),
                     ('        reset = f", reset at epoch {evidence[\'reset_epoch\']}" if evidence["reset_epoch"] else ""\n'
                      '        ledger = acq_ledger()\n'
                      '        if ledger is not None:\n'
                      '            try:\n'
                      '                ledger.stop_global(evidence)\n'
                      '            except toolkit_sibling("autonomy_supply").LedgerError as exc:\n'
                      '                raise _acq_ledger_stop(exc) from None\n'
                      '        raise _AcqStop("RATE_LIMITED", "ACQUIRE_RATE_LIMITED", f"{host}: HTTP {status} for {what}, rate limited{wait}{reset}; '
                      'nothing "\n'
                      '                       "more is asked of any provider in this run, rerun later", "DEFER", halt=True, evidence=evidence)\n',
                      '        raise _AcqStop("RATE_LIMITED", "ACQUIRE_RATE_LIMITED", f"{host}: HTTP {status} for {what}, rate limited{wait}; nothing "\n'
                      '                       "more is asked of it in this run, rerun later", "DEFER", halt=True)\n',
                      1)],
     '_seven_zip_download': [('        acq_check_stop()\n'
                              '        acq_charge(attempts=1, disk_bytes=size)  # the shared ledger first: this attempt and its exact disk reservation\n',
                              '',
                              1),
                             ('                acq_charge(network_bytes=len(block), download_bytes=len(block))\n', '', 1)]}

    # AUTO-S6b-2 Slice 2: exact quarantine-only insertions; historical pins stay unchanged.
    S6B2_SEALED = "ec3aecd9ed95d8bbad236583ad5ea5e550b1529ad32a23d8de45d80283544423"
    S6B2_ADDITIONS = (
        '                   or (route == "owner_supplied" and item["hash_trust"] == "content-hash"\n'
        '                       and "owner_supplied" in routes and not fetching and isinstance(item.get("owner_source"), dict))\n',
        '''    def from_owner_source(self, item):
        """The verified run quarantine is the sole source; cache is output only."""
        path, source, handoff = owner_source_materialization(self.args, item)
        if (item["name"] != handoff["mod_name"] or item["version"] != source["release"]["version"]
                or item["file_id"] != source["file"]["id"] or item["rights"] != source["rights"]):
            raise _AcqStop("BLOCKED", "ACQUIRE_OWNER_SOURCE_INVALID", "typed item identity changed", "FAIL")
        size = source["file"]["size_bytes"]
        if not self.execute:
            return path, size
        cached = self.cached(item)
        if cached is not None:
            return cached
        def chunks():
            with open(path, "rb") as fh:
                seen = 0
                while seen < size:
                    self.guard()
                    block = fh.read(min(1 << 20, size - seen))
                    if not block:
                        raise _AcqStop("BLOCKED", "ACQUIRE_OWNER_SOURCE_INVALID", "quarantine became short", "FAIL")
                    seen += len(block)
                    yield block
                if fh.read(1):
                    raise _AcqStop("BLOCKED", "ACQUIRE_OWNER_SOURCE_INVALID", "quarantine grew", "FAIL")
        return self.store(item, chunks(), size)

''',
        '''            if r["route"] == "owner_supplied":
                found = self.from_owner_source(item)
                if not self.execute:
                    return base | {"state": "LOCAL_AVAILABLE", "status": "PASS", "code": "ACQUIRE_LOCAL_AVAILABLE",
                                   "detail": "the sealed quarantine copy is available; no provider was requested"}
                return self.acquired(base, item, found, "local")
''')

    def s6b2_undo(self, text, *, sealed=True):
        if sealed:
            self.assertEqual(sha(text.encode("utf-8")), self.S6B2_SEALED)
        for addition in self.S6B2_ADDITIONS:
            self.assertEqual(len(re.findall("(?=" + re.escape("\n" + addition) + ")", "\n" + text)), 1)
            text = ("\n" + text).replace("\n" + addition, "\n", 1)[1:]
        return text

    def test_s6b2_undo_rejects_owner_fallback_and_binding_relaxation(self):
        text = ast.get_source_segment(self.source, self.nodes["_Acquirer"])
        self.assertEqual(sha(self.s6b2_undo(text).encode("utf-8")), self.S6B1_SEALED["_Acquirer"])
        for old, new in (("owner_source_materialization(self.args, item)", "self.from_local(item)"),
                         ("found = self.from_owner_source(item)", "found = self.cached(item)"),
                         ('return self.acquired(base, item, found, "local")', "return self.nexus(item, r, None)"),
                         ('item["rights"] != source["rights"]', "False")):
            self.assertEqual(text.count(old), 1)
            with self.subTest(mutation=old), self.assertRaises(AssertionError):
                self.s6b2_undo(text.replace(old, new, 1), sealed=False)
        for addition in self.S6B2_ADDITIONS:
            for replacement in ("", addition + addition):
                with self.assertRaises(AssertionError):
                    self.s6b2_undo(text.replace(addition, replacement, 1), sealed=False)

    def s6b1_undo(self, name, text, *, sealed=True):
        if name == "_Acquirer":
            text = self.s6b2_undo(text, sealed=sealed)
        if sealed:
            self.assertEqual(sha(text.encode("utf-8")), self.S6B1_SEALED[name])
        for addition, previous, count in self.S6B1_CHANGES[name]:
            self.assertEqual(sum(text.startswith(addition, pos) for pos in range(len(text))
                                 if pos == 0 or text[pos - 1] == "\n"), count, addition)
            text = ("\n" + text).replace("\n" + addition, "\n" + previous)[1:]
        return text

    def s6a_undo(self, name, text, *, sealed=True):
        if name == "_Acquirer":
            text = self.s6b1_undo(name, text, sealed=sealed)
        if sealed:
            self.assertEqual(sha(text.encode("utf-8")), self.S6A_SEALED[name])
        if name == "_Acquirer":
            for addition, count in self.S6A_ACQUIRER_REMOVALS:
                # Count complete lines: an 8-space call is not the suffix of a 12-space call.
                self.assertEqual(("\n" + text).count("\n" + addition), count, addition)
                text = ("\n" + text).replace("\n" + addition, "\n")[1:]
        else:
            self.assertEqual(text.count(self.S6A_REPORT_EARLY), 1)
            text = text.replace(self.S6A_REPORT_EARLY, "        return\n", 1)
            self.assertTrue(text.endswith(self.S6A_REPORT_PUBLISH))
            self.assertEqual(text.count(self.S6A_REPORT_PUBLISH), 1)
            text = text[:-len(self.S6A_REPORT_PUBLISH)] + "    args.write_report = lambda data: plan_write(rp, plan_json_bytes(data), input_ids)"
        self.assertNotIn("require_plan_seal", text)
        self.assertNotIn("self.guard()", text)
        return text

    def historical(self, name, *, sealed=True):
        return sha(self.s6a_undo(name, ast.get_source_segment(self.source, self.nodes[name]), sealed=sealed).encode("utf-8"))

    def test_generic_guards_and_shared_primitives_are_byte_identical(self):
        self.assertEqual(len(UNCHANGED_SOURCE_SHA256), 30)
        # Fresh-list launcher integration exposed ordinary deep-cache Windows I/O failures. Admit ONLY these exact
        # adapter-bearing bodies, then remove those wrappers and require the original pinned bytes as well. None of the
        # original link/type/size/hash/publication predicates or the historical pin values may change.
        io_adapters = {
            "ni_archive": "485c32412dd79affad750770dffcd6f34c82c532085f56992572c93324f19795",
            "_Acquirer": "ceae103c6bc0436cf42ad374ad32ea622783e150a3238ea1a193d5a7c04b428e",
        }
        # private-evidence/reviews/autonomy-s2-20261007: pin the new inspection adapters, then mechanically undo only
        # the extracted ZIP listing and keyword-only disk switch to require the ORIGINAL historical digests too.
        inspection_adapters = {
            "ni_extract_zip": "29867d8f655495219802324d2c6ffa4e601a3af70ce05b8f242559cd9d374604",
            "ni_limits": "eb8344dac73ab89c61a3808f21db54af691b6eb97b32dfd2dbd0646626c1b7c0",
        }
        # The moved guard predicates stay pinned in their new homes (same review).
        for name, digest in (("ni_zip_members", "8ccf18c8a26d26acd8e30d482f6646ad519f3cf984707b17745e7a4d05f8091c"),
                             ("ni_fomod_xml", "7c720588833a2c8f24397aa567e8103c43b8e1076277f1c4ab76e0cf70947b37")):
            with self.subTest(name):
                self.assertEqual(self.segment(name), digest)
        for name, digest in UNCHANGED_SOURCE_SHA256.items():
            with self.subTest(name):
                text = ast.get_source_segment(self.source, self.nodes[name])
                if name in self.S6B1_SEALED and name != "_Acquirer":
                    text = self.s6b1_undo(name, text)
                if name in self.S6A_SEALED:
                    text = self.s6a_undo(name, text)
                if name == "_Acquirer":
                    # private-evidence/reviews/autonomy-s3-20261007/IMPLEMENT-S3-1b-PART2-TASK.md:
                    # exact automated-only route/digest additions, then undo to the unchanged I/O-adapter pin below.
                    # D4 (owner decision 2026-10-18, private-evidence/reviews/delegation-20261018/PLAN-D4.md): the added block gains the owner_supplied clause (an
                    # owner-supplied archive is only ever an existing exact local copy, while the policy lists the route); the undo below still reaches the same pin.
                    self.assertEqual(sha(text.encode("utf-8")), "3a910dd18cb274779e7aac01c8ad30e1121748d5e5b9882b409337be749051a4")
                    added = '''        self.automated_policy = getattr(args, "automated_policy", None)

    def automated_route(self, item, *, fetching=False):
        """The network operation must itself be in the bound policy; nexus_present is never download permission."""
        if self.automated_policy is None:
            return
        route = item["retrieval"]["route"]
        routes = set(self.automated_policy["acquisition"]["routes"])
        allowed = ((route == "github-release" and "github_digest" in routes and item["hash_trust"] == "publisher-digest")
                   or (route == "nexus" and item["hash_trust"] == "nexus-identity"
                       and bool(routes & ({"nexus_premium"} if fetching else {"nexus_present", "nexus_premium"})))
                   # an owner-supplied archive is only ever an existing exact local/cache copy; nothing is fetched for it
                   or (route == "manual" and item.get("community") == "owner-supplied" and item["hash_trust"] == "content-hash"
                       and "owner_supplied" in routes and not fetching))
        if not allowed:
            raise _AcqStop("BLOCKED", "ACQUIRE_ROUTE_NOT_ALLOWED", "automated-policy does not permit this acquisition "
                           "route/operation; nexus_present permits only an existing exact local/cache copy", "NEEDS_HUMAN")
'''
                    missing = '''        if self.automated_policy is not None and (not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest)):
            raise _AcqStop("BLOCKED", "ACQUIRE_DIGEST_MISSING", "GitHub no longer publishes a usable SHA256 for this asset; "
                           "nothing was fetched", "NEEDS_HUMAN")
'''
                    for addition, count in ((added, 1), (missing, 1),
                                            ("        self.automated_route(item, fetching=True)\n", 2),
                                            ("            self.automated_route(item, fetching=True)\n", 1),
                                            ("            self.automated_route(item)\n", 1)):
                        # Count complete lines/blocks: the 8-space call is not the suffix of the 12-space call.
                        self.assertEqual(("\n" + text).count("\n" + addition), count)
                        text = ("\n" + text).replace("\n" + addition, "\n")[1:]
                if name in io_adapters:
                    self.assertEqual(sha(text.encode("utf-8")), io_adapters[name])
                    text = text.replace("_acq_io(cache / ACQ_CACHE_MARKER).read_bytes()", "(cache / ACQ_CACHE_MARKER).read_bytes()")
                    for argument in ("p", "path", "final", "part_dir", "part", "cache / ACQ_CACHE_MARKER"):
                        text = text.replace("_acq_io(" + argument + ")", argument)
                    if name == "ni_archive":
                        text = text.replace("  # internal archive I/O only; receipt/report paths retain their ordinary spelling", "")
                if name in inspection_adapters:
                    self.assertEqual(sha(text.encode("utf-8")), inspection_adapters[name])
                    if name == "ni_limits":
                        text = text.replace(", *, disk: bool = True", "").replace("disk and ", "")
                    else:
                        listing = ast.get_source_segment(self.source, self.nodes["ni_zip_members"])
                        # Omit the declaration, docstring, infos assignment and return; re-indent the pinned guard body.
                        inline = "\n".join("        " + line for line in listing.splitlines()[3:-1])
                        inline = inline.replace("archive_size, lim, where, work, disk=check_disk",
                                                "archive.stat().st_size, lim, where, work")
                        call = "            entries, total = ni_zip_members(z, lim, where, work, archive_size=archive.stat().st_size)"
                        self.assertEqual(text.count(call), 1)
                        text = text.replace(call, inline)
                self.assertEqual(sha(text.encode("utf-8")), digest)

    def test_s6b1_undo_refuses_extra_lines_and_changed_or_duplicate_additions(self):
        for name, changes in self.S6B1_CHANGES.items():
            text = ast.get_source_segment(self.source, self.nodes[name])
            previous = self.S6A_SEALED[name] if name == "_Acquirer" else UNCHANGED_SOURCE_SHA256[name]
            self.assertEqual(sha(self.s6b1_undo(name, text).encode("utf-8")), previous)
            with self.subTest(name=name, mutation="extra line"):
                mutated = text + "\n    # unreviewed"
                with self.assertRaises(AssertionError):
                    self.s6b1_undo(name, mutated)
                self.assertNotEqual(sha(self.s6b1_undo(name, mutated, sealed=False).encode("utf-8")), previous)
            for addition, _, count in changes:
                with self.subTest(name=name, addition=addition):
                    self.assertEqual(("\n" + text).count("\n" + addition), count)
                    for mutated in (text.replace(addition, "", 1), text.replace(addition, addition + addition, 1)):
                        with self.assertRaises(AssertionError):
                            self.s6b1_undo(name, mutated, sealed=False)

    def test_automated_acquisition_adapters_do_not_relax_the_historical_pin(self):
        pin = "3a910dd18cb274779e7aac01c8ad30e1121748d5e5b9882b409337be749051a4"  # the S3 route/digest additions plus the D4 owner_supplied clause
        self.assertEqual(self.historical("_Acquirer"), pin, "the unmutated text, without its S6a seal checks, is the pinned text")
        for old, new in (("self.automated_route(item)", "pass"),
                         ('"ACQUIRE_DIGEST_MISSING"', '"ACQUIRE_MANUAL"'),
                         ('{"nexus_premium"} if fetching', '{"nexus_present"} if fetching'),
                         ('and "owner_supplied" in routes and not fetching))', 'and "owner_supplied" in routes))')):
            with self.subTest(mutation=old), mock.patch.object(self, "source", self.source.replace(old, new, 1)):
                with self.assertRaises(AssertionError):  # the historical pin itself breaks, not only the sealed digest
                    self.assertEqual(self.historical("_Acquirer", sealed=False), pin)

    def test_the_s6a_seal_undo_admits_only_the_reviewed_seal_checks(self):
        # Each mutant drops, adds or alters one S6a seal check; the sealed digest and, without it, the count-asserted undo or
        # the historical pin refuse it. A same-indentation move keeps every count, so only the sealed digest refuses it (below).
        acquirer = ast.get_source_segment(self.source, self.nodes["_Acquirer"])
        report = ast.get_source_segment(self.source, self.nodes["ni_report_guard"])
        for name, old, new in (
                ("_Acquirer", "            self.guard()\n            try:\n", "            try:\n"),
                ("_Acquirer", "                self.guard()\n            except FileExistsError:", "            except FileExistsError:"),
                ("_Acquirer", '        require_plan_seal(self.args, "acquire")', '        require_plan_seal(self.args, "install")'),
                ("_Acquirer", "        self.guard()\n        r = item", "        r = item"),
                ("_Acquirer", "                _acq_publish(part, final)\n", "                _acq_publish(part, final)\n                self.guard()\n"),
                ("ni_report_guard", '            require_plan_seal(args, "install")\n        return', "            pass\n        return"),
                ("ni_report_guard", "    args.write_report = publish", "    args.write_report = publish\n    require_plan_seal(args, \"install\")"),
                ("ni_report_guard", '        if prefix == "INSTALL":\n            require_plan_seal(args, "install")\n        plan_write',
                 "        plan_write")):
            text = acquirer if name == "_Acquirer" else report
            with self.subTest(name=name, mutation=old):
                self.assertEqual(text.count(old), 1)
                mutated = text.replace(old, new, 1)
                with self.assertRaises(AssertionError):
                    self.s6a_undo(name, mutated)
                with self.assertRaises(AssertionError):  # without the sealed digest, the undo or the historical pin refuses
                    self.assertEqual(sha(self.s6a_undo(name, mutated, sealed=False).encode("utf-8")),
                                     "3a910dd18cb274779e7aac01c8ad30e1121748d5e5b9882b409337be749051a4" if name == "_Acquirer"
                                     else UNCHANGED_SOURCE_SHA256["ni_report_guard"])
        before = '        self.guard()\n        resp, host = acquire_get(base + ".json", headers, redirects=False, budget=api)\n'
        after = '        resp, host = acquire_get(base + ".json", headers, redirects=False, budget=api)\n        self.guard()\n'
        self.assertEqual(acquirer.count(before), 1)
        moved = acquirer.replace(before, after, 1)
        with self.assertRaises(AssertionError):  # the guard now runs after the request: only the sealed digest refuses it
            self.s6a_undo("_Acquirer", moved)
        self.assertEqual(sha(self.s6a_undo("_Acquirer", moved, sealed=False).encode("utf-8")),
                         "3a910dd18cb274779e7aac01c8ad30e1121748d5e5b9882b409337be749051a4")

    def test_the_three_changed_functions_differ_from_their_pre_change_text(self):
        for name, digest in PRE_CHANGE_SOURCE_SHA256.items():
            with self.subTest(name):
                self.assertNotEqual(self.segment(name), digest)

    def test_generic_guard_still_refuses_the_short_name_folder_and_verifier_default_too(self):
        for name in TILDE + (TILDE_DIR + "x.txt", "FIRSTP~1/a.txt"):
            with self.subTest(name), self.assertRaises(modops.ModopsError) as caught:
                modops.ni_member(name, "test")
            self.assertEqual(caught.exception.code, "INSTALL_ARCHIVE_UNSAFE")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(modops.ModopsError) as caught:
                modops.tm_verify_tree(Path(tmp), {TILDE[0]: [1, "0" * 64]}, [1 << 20])
            self.assertEqual(caught.exception.code, "MATERIALIZE_VERIFY_LIMIT")
            self.assertIn("unsafe path", str(caught.exception))
            modops.tm_verify_tree(Path(tmp), {}, [1 << 20])

    def test_generic_zip_extraction_still_refuses_the_short_name_archive(self):
        case = Case()
        with tempfile.TemporaryDirectory() as tmp:
            archive, dest, work = Path(tmp) / "a.zip", Path(tmp) / "out", Path(tmp) / "work"
            archive.write_bytes(case.zip)
            dest.mkdir(), work.mkdir()
            lim = modops._NiLimits(mock.Mock(max_extract_mib=64, max_files=400, max_ratio=1000, deadline_s=60, min_free_mib=0))
            with self.assertRaises(modops.ModopsError) as caught:
                modops.ni_extract_zip(archive, dest, lim, "test", work)
            self.assertEqual(caught.exception.code, "INSTALL_ARCHIVE_UNSAFE")
            self.assertEqual(list(dest.iterdir()), [])

    def test_recipe_member_rule_admits_exactly_the_pinned_paths(self):
        check = modops.pd_member_check(modops.pd_recipe())
        for name in modops.pd_recipe()["tilde"]["members"]:
            self.assertEqual(check(name, "t"), tuple(name.split("/")))
        ninth = TILDE_DIR + "tkds$4.txt"
        refused = [ninth, TILDE_DIR.replace("FirstPerson~1", "firstperson~1") + "tkds$0.txt",
                   TILDE_DIR.replace("FirstPerson~1", "FirstPerson~2") + "tkds$0.txt",
                   TILDE_DIR.replace("FirstPerson~1", "FIRSTP~1") + "tkds$0.txt",
                   "Other/" + TILDE_DIR + "tkds$0.txt", "Nemesis_Engine/mod/tkds/FirstPerson~1/tkds$0.txt",
                   TILDE_DIR, "a~1.txt", "Nemesis_Engine/../x", "/abs/x", DRIVE + "/x", "a:b", "nul", "x.", TILDE_DIR + "a:b"]
        for name in refused:
            with self.subTest(name), self.assertRaises(modops.ModopsError) as caught:
                check(name, "t")
            self.assertEqual(caught.exception.code, "INSTALL_ARCHIVE_UNSAFE")
        # every other clause still applies to a pinned path (here: a pinned path made unsafe by a device name component)
        with self.assertRaises(modops.ModopsError):
            modops.pd_member("nul/x/FirstPerson~1/a", "t", frozenset(["nul/x/FirstPerson~1/a"]), "FirstPerson~1")


class ForbiddenHelperTests(unittest.TestCase):
    FORBIDDEN_NAMES = {"sha256_file", "ni_archive", "_Acquirer", "acquire_cache_root", "acquire_local_index", "shutil", "subprocess"}
    FORBIDDEN_ATTRS = {"rglob", "glob", "iterdir", "read_bytes", "read_text", "walk", "copytree", "rmtree", "copyfile",
                       "extract", "extractall", "testzip"}

    @classmethod
    def setUpClass(cls):
        text = Path(modops.__file__).read_text("utf-8")
        cls.functions = {n.name: n for n in ast.parse(text).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))
                         and (n.name.startswith("pd_") or n.name in ("ensure_pandora", "cmd_ensure_pandora", "PdZipView", "_PdWin",
                                                                      "pandora_recipe", "pandora_destinations", "pandora_root"))}

    def test_the_pandora_code_never_reaches_an_unbounded_helper(self):
        self.assertIn("pd_zip_open", self.functions)
        for name, node in self.functions.items():
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name):
                    self.assertNotIn(sub.id, self.FORBIDDEN_NAMES, f"{name} uses {sub.id}")
                if isinstance(sub, ast.Attribute):
                    self.assertNotIn(sub.attr, self.FORBIDDEN_ATTRS, f"{name} uses .{sub.attr}")
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and sub.func.attr == "read":
                    self.assertTrue(sub.args or sub.keywords, f"{name} calls an argument-less .read()")
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and sub.func.attr == "scandir":
                    self.fail(f"{name} lists a folder without its cap")

    def test_zipfile_is_constructed_once_and_read_only_by_the_extractor(self):
        constructed = [name for name, node in self.functions.items() for sub in ast.walk(node)
                       if isinstance(sub, ast.Call) and getattr(sub.func, "attr", getattr(sub.func, "id", None)) == "ZipFile"]
        self.assertEqual(constructed, ["pd_zip_open"])
        for name, node in self.functions.items():
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and isinstance(sub.func.value, ast.Name) \
                        and sub.func.value.id == "zf" and sub.func.attr in ("open", "read"):
                    self.assertEqual(name, "pd_extract_zip")


class CountingFile:
    """A read-only handle proxy that records every (offset, length) read through it."""

    def __init__(self, path, name=None):
        self.fh, self.name, self.log = open(path, "rb"), str(name or path), []

    def fileno(self):
        return self.fh.fileno()

    def seek(self, offset, whence=0):
        return self.fh.seek(offset, whence)

    def tell(self):
        return self.fh.tell()

    def read(self, n=-1):
        pos = self.fh.tell()
        data = self.fh.read(n)
        self.log.append((pos, len(data)))
        return data

    @property
    def bytes(self):
        return sum(length for _, length in self.log)

    def close(self):
        self.fh.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


@unittest.skipUnless(WINDOWS, "Pandora provisioning supports 64-bit Windows on NTFS only")
class ProvisionBase(unittest.TestCase):
    case_kwargs = {}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pd-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.case = Case(**self.case_kwargs)
        self.recipe, self.body, self.headers = self.case.recipe, self.case.zip, None
        self.requests, self.root = [], self.tmp / "tool"
        self.h8 = self.recipe["h8"]
        patches = [mock.patch.dict(modops.PANDORA_RECIPES, {RECIPE_ID: self.recipe}),
                   mock.patch.object(modops, "acquire_get", self.fetch)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def fetch(self, url, headers=None, redirects=True, budget=None):
        self.requests.append((url, headers, redirects))
        return Response(self.body, self.headers), "github.com"

    def provision(self, **kw):
        kw.setdefault("min_free_mib", 1)
        return modops.ensure_pandora(self.root, **kw)

    def check(self):
        return modops.ensure_pandora(self.root, allow_bootstrap=False)

    def refused(self, call, code=None, status=None):
        with self.assertRaises(modops.ModopsError) as caught:
            call()
        if code is not None:
            self.assertEqual(caught.exception.code, code, str(caught.exception))
        if status is not None:
            self.assertEqual(caught.exception.status, status)
        return caught.exception

    @property
    def paths(self):
        return modops.pd_paths(self.root, self.recipe)

    @property
    def identity(self):
        return self.root / ".state" / self.h8

    def attempts(self):
        return sorted(p for p in self.identity.iterdir() if p.is_dir())

    def events(self, attempt):
        return [json.loads(line)["event"] for line in (attempt / "journal.jsonl").read_bytes().splitlines()]

    def observe(self, budget=None, **kw):
        return modops.pd_observe_state(self.paths, self.recipe, budget or [self.recipe["execute_budget"]], **kw)

    def prepare_root(self):
        self.root.mkdir(exist_ok=True)
        (self.root / modops.PANDORA_MARKER_NAME).write_bytes(modops.PANDORA_MARKER)

    def begin(self, name, origin="download"):
        return {"event": "BEGIN", "schema": modops.PANDORA_JOURNAL, "recipe": RECIPE_ID, "archive_sha256": self.recipe["asset"]["sha256"],
                "inventory_sha256": self.recipe["inventory_sha256"], "attempt": name, "origin": origin, "started": "2026-01-01T00:00:00+00:00"}

    def make_attempt(self, name, events, entries=()):
        folder = self.identity / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "journal.jsonl").write_bytes(b"".join(journal_line(e) for e in events))
        for entry in entries:
            (folder / entry).mkdir() if entry == "stage" else (folder / entry).write_bytes(b"x")
        return folder

    def rolled_back(self, name):
        return [self.begin(name), {"event": "ROLLED_BACK", "code": "TEST", "removed": 0}]


class HappyPathTests(ProvisionBase):
    def test_fresh_provision_publishes_the_exact_payload_then_replays_offline(self):
        with mock.patch.object(modops, "sha256_file", side_effect=AssertionError("unbounded helper")), \
                mock.patch.object(modops, "_Acquirer", side_effect=AssertionError("shared acquirer")), \
                mock.patch.object(modops, "acquire_local_index", side_effect=AssertionError("local index")), \
                mock.patch.object(modops, "acquire_cache_root", side_effect=AssertionError("shared cache")), \
                mock.patch.object(modops, "ni_archive", side_effect=AssertionError("unbounded archive hash")):
            record = self.provision()
        self.assertEqual(record["state"], "COMMITTED")
        self.assertEqual([r[0] for r in self.requests], [self.recipe["asset"]["url"]])
        self.assertEqual(self.requests[0][1:], (None, True))
        payload = self.root / self.h8
        self.assertEqual(tree_hashes(payload), {p: sha(d) for p, d in self.case.files.items()})
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), sorted([modops.PANDORA_MARKER_NAME, ".state", self.h8]))
        self.assertEqual((self.root / modops.PANDORA_MARKER_NAME).read_bytes(), modops.PANDORA_MARKER)
        (attempt,) = self.attempts()
        self.assertEqual(self.events(attempt), ["BEGIN", "STAGED", "VERIFIED", "PUBLISH", "COMMITTED"])
        self.assertEqual(sorted(p.name for p in attempt.iterdir()), ["archive.zip", "journal.jsonl"])
        self.assertEqual((attempt / "archive.zip").read_bytes(), self.case.zip)
        raw = (self.identity / "receipt.json").read_bytes()
        receipt = json.loads(raw)
        self.assertEqual(modops.plan_json_bytes(receipt), raw)
        self.assertEqual(receipt, modops.pd_build_receipt(self.recipe, attempt.name, "download"))
        self.assertIs(receipt["executed"], False)
        self.assertIs(receipt["authorizes_generation"], False)
        self.assertIs(receipt["runtime_ready"], False)
        self.assertIn("NOT_GENERATION_READY", receipt["gaps"])
        self.assertIn("PANDORA_NOT_EXECUTED", receipt["gaps"])
        self.assertEqual(record["receipt_sha256"], sha(raw))
        self.assertEqual(json.loads((attempt / "journal.jsonl").read_text().splitlines()[2])["receipt_sha256"], sha(raw))
        before = snapshot(self.root)
        self.requests.clear()
        self.assertEqual(self.provision(), record)
        self.assertEqual(self.check(), record)
        self.assertEqual(self.requests, [])
        self.assertEqual(snapshot(self.root), before)

    def test_an_explicit_archive_is_read_only_and_never_copied(self):
        given = self.tmp / "given.zip"
        given.write_bytes(self.case.zip)
        stamp = (given.stat().st_mtime_ns, sha(given.read_bytes()))
        record = self.provision(archive=given)
        self.assertEqual(self.requests, [])
        self.assertEqual(record["origin"], "archive")
        (attempt,) = self.attempts()
        self.assertEqual([p.name for p in attempt.iterdir()], ["journal.jsonl"])
        self.assertEqual(json.loads((attempt / "journal.jsonl").read_text().splitlines()[0])["origin"], "archive")
        self.assertEqual((given.stat().st_mtime_ns, sha(given.read_bytes())), stamp)
        self.assertEqual(self.check()["origin"], "archive")

    def test_a_copied_root_replays_because_the_receipt_is_a_pure_function_of_the_recipe(self):
        self.provision()
        copy = self.tmp / "copy"
        shutil.copytree(self.root, copy)
        record = modops.ensure_pandora(copy, allow_bootstrap=False)
        self.assertEqual(record["state"], "COMMITTED")
        self.assertEqual(record["root"], str(copy))

    def test_bytes_written_are_exact_not_merely_present(self):
        self.provision()
        payload = self.root / self.h8
        (payload / "FNIS.esp").write_bytes(b"TES4 synthetic!\n")
        error = self.refused(self.check, "PANDORA_ROOT_DRIFT")
        self.assertEqual(error.status, "FAIL")
        (payload / "FNIS.esp").write_bytes(self.case.files["FNIS.esp"])
        self.check()
        (payload / "extra.txt").write_bytes(b"x")
        self.refused(self.check, "PANDORA_ROOT_DRIFT")
        (payload / "extra.txt").unlink()
        os.unlink(payload / "FNIS.esp")
        self.refused(self.check, "PANDORA_ROOT_DRIFT")

    def test_drift_is_never_repaired_or_reprovisioned(self):
        self.provision()
        (self.root / self.h8 / "FNIS.esp").write_bytes(b"changed")
        before = snapshot(self.root)
        self.requests.clear()
        self.refused(self.provision, "PANDORA_ROOT_DRIFT")
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(self.requests, [])

    def test_hardlink_and_junction_entries_in_the_payload_are_drift(self):
        self.provision()
        payload = self.root / self.h8
        os.link(payload / "FNIS.esp", self.tmp / "alias.esp")
        self.refused(self.check, "PANDORA_ROOT_DRIFT")
        os.unlink(self.tmp / "alias.esp")
        self.check()
        shutil.rmtree(payload / "Pandora_Engine" / "mod")
        self.tmp.joinpath("decoy").mkdir()
        junction(self.tmp / "decoy", payload / "Pandora_Engine" / "mod")
        self.refused(self.check, "PANDORA_ROOT_DRIFT")
        os.rmdir(payload / "Pandora_Engine" / "mod")

    def test_a_published_folder_or_receipt_alone_is_never_success(self):
        self.provision()
        os.unlink(self.identity / "receipt.json")
        self.refused(self.check, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")
        self.refused(self.provision, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")


class LedgerTests(ProvisionBase):
    """S6b: the pinned Pandora download is charged to the shared acquisition ledger, block by block, after the size check."""

    def ledger(self, **caps):
        supply = modops.toolkit_sibling("autonomy_supply")
        return supply.AcqLedger(dict.fromkeys(supply.LEDGER_COUNTERS, 10 ** 12) | caps)

    def test_a_download_in_a_ledger_scope_charges_exactly_its_size(self):
        size = self.recipe["asset"]["size"]
        ledger = self.ledger()
        with modops.acq_ledger_scope(ledger):
            self.provision()
        self.assertEqual((ledger.counters["download_bytes"], ledger.counters["disk_bytes"], ledger.counters["attempts"]), (size, size, 1))
        self.assertGreaterEqual(ledger.counters["network_bytes"], size)

    def test_a_small_download_cap_refuses_mid_body_and_leaves_no_archive(self):
        size = self.recipe["asset"]["size"]
        ledger = self.ledger(download_bytes=size // 2)
        with modops.acq_ledger_scope(ledger):
            self.refused(self.provision, "ACQUIRE_BUDGET_EXCEEDED", "FAIL")
        self.assertLessEqual(ledger.counters["download_bytes"], size // 2)
        (latest,) = [a for a in self.attempts()][-1:]
        self.assertEqual(self.events(latest), ["BEGIN", "ROLLED_BACK"])
        self.assertEqual([p.name for p in latest.iterdir()], ["journal.jsonl"])


class CliTests(ProvisionBase):
    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_check_only_reports_not_provisioned_as_skipped_and_writes_nothing(self):
        report = self.tmp / "r.json"
        code, out, _ = self.cli("--report", str(report), "ensure-pandora", "--root", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("not provisioned", out)
        doc = json.loads(report.read_text("utf-8"))
        self.assertEqual(doc["status"], "SKIPPED")
        self.assertEqual([f["code"] for f in doc["findings"]], ["PANDORA_NOT_PROVISIONED"])
        self.assertFalse(self.root.exists())
        self.assertEqual(self.requests, [])

    def test_execute_then_check_both_pass_and_the_report_carries_the_record(self):
        report = self.tmp / "e.json"
        code, out, _ = self.cli("--report", str(report), "ensure-pandora", "--root", str(self.root), "--execute", "--min-free-mib", "1")
        self.assertEqual(code, 0, out)
        doc = json.loads(report.read_text("utf-8"))
        self.assertEqual(doc["status"], "PASS")
        self.assertEqual(doc["pandora"]["state"], "COMMITTED")
        self.assertIn(str(self.identity / "receipt.json"), doc["outputs"])
        code, out, _ = self.cli("ensure-pandora", "--root", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertIn("COMMITTED", out)

    def test_exit_codes_follow_the_failure_class(self):
        def serve(status, headers=None, body=b""):
            response = Response(body, headers if headers is not None else {})
            response.status = status
            return mock.patch.object(modops, "acquire_get", lambda *a, **k: (response, "github.com"))
        args = ("ensure-pandora", "--root", str(self.root), "--execute", "--min-free-mib", "1")
        stops = mock.patch.dict(os.environ, {"MODOPS_PROVIDER_STOP_DIR": str(self.tmp / "provider-stops")})  # never the owner's per-user folder
        stops.start()
        self.addCleanup(stops.stop)
        with serve(429, {"Retry-After": "5"}):
            self.assertEqual(self.cli(*args)[0], 4)
        self.assertEqual(self.events(self.attempts()[0]), ["BEGIN", "ROLLED_BACK"])
        # S6b: the provider stop that answer recorded (one create-only record in the per-user folder) is honoured by the next invocation before its reset: refused, no request
        asked = []
        with mock.patch.object(modops, "acquire_get", lambda *a, **k: asked.append(a) or self.fail("a request while the recorded stop stands")):
            self.assertEqual(self.cli(*args)[0], 4)
        self.assertEqual((asked, [self.events(a) for a in self.attempts()]), ([], [["BEGIN", "ROLLED_BACK"]] * 2), "refused inside the attempt, which rolls back like any other")
        # the other answers are met after the recorded reset (a later clock), as separate invocations always were
        with mock.patch.object(modops.time, "time", return_value=modops.time.time() + 3600):
            with serve(403, {"X-RateLimit-Remaining": "5"}):
                self.assertEqual(self.cli(*args)[0], 3)
            with serve(404):
                self.assertEqual(self.cli(*args)[0], 1)
            with serve(200, {}, b"not the archive"):
                self.assertEqual(self.cli(*args)[0], 4)
            with serve(200, {}, b"x" * self.recipe["asset"]["size"]):
                self.assertEqual(self.cli(*args)[0], 1)
        self.assertEqual([self.events(a)[-1] for a in self.attempts()], ["ROLLED_BACK"] * 6)
        for attempt in self.attempts():
            self.assertEqual([p.name for p in attempt.iterdir()], ["journal.jsonl"])
        self.assertFalse((self.root / self.h8).exists())
        self.assertFalse((self.root / modops.PANDORA_LOCK_NAME).exists())

    def test_unknown_state_exits_5_and_nothing_is_changed(self):
        self.prepare_root()
        (self.root / "foreign.txt").write_bytes(b"x")
        before = snapshot(self.root)
        code, _, err = self.cli("ensure-pandora", "--root", str(self.root), "--execute", "--min-free-mib", "1")
        self.assertEqual(code, 5)
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(self.requests, [])

    def test_bad_arguments_fail_before_anything_is_created(self):
        for extra in (["--deadline-s", "59"], ["--deadline-s", "3601"], ["--min-free-mib", "-1"]):
            with self.subTest(extra):
                code, _, _ = self.cli("ensure-pandora", "--root", str(self.root), "--execute", *extra)
                self.assertEqual(code, 1)
                self.assertFalse(self.root.exists())

    def test_unsafe_roots_and_archives_are_refused_before_anything_is_created(self):
        code, _, err = self.cli("ensure-pandora", "--root", str(self.tmp / ("x" * 130)), "--execute")
        self.assertEqual((code, "PANDORA_PATH_BUDGET" in err or "at most" in err), (1, True))
        code, _, _ = self.cli("ensure-pandora", "--root", str(self.root), "--archive", "relative.zip", "--execute")
        self.assertEqual(code, 1)
        inside = self.root / "a.zip"
        code, _, _ = self.cli("ensure-pandora", "--root", str(self.root), "--archive", str(inside), "--execute")
        self.assertEqual(code, 1)
        self.assertFalse(self.root.exists())
        with mock.patch.object(modops, "pd_platform_ok", lambda: False):
            code, _, err = self.cli("ensure-pandora", "--root", str(self.root), "--execute")
        self.assertEqual(code, 1)
        self.assertFalse(self.root.exists())
        self.assertEqual(self.requests, [])


class BoundedIoTests(ProvisionBase):
    def test_oversized_state_files_are_refused_before_any_read(self):
        self.prepare_root()
        marker, lock = self.root / modops.PANDORA_MARKER_NAME, self.root / modops.PANDORA_LOCK_NAME
        journal, receipt = self.identity / "a00000001" / "journal.jsonl", self.identity / "receipt.json"
        with mock.patch.object(modops, "audit_read", wraps=modops.audit_read) as spy:
            def read_paths():
                return [call.args[0] for call in spy.call_args_list]
            marker.write_bytes(b"x" * 4097)
            self.refused(self.observe, "PANDORA_STATE_UNKNOWN")
            self.assertEqual(read_paths(), [])
            marker.write_bytes(modops.PANDORA_MARKER)
            lock.write_bytes(b"x" * 4097)
            self.refused(lambda: self.observe(owned_lock=(lock, (0, 0), b"")), "PANDORA_LOCKED")
            self.assertNotIn(lock, read_paths())
            os.unlink(lock)
            journal.parent.mkdir(parents=True)
            journal.write_bytes(b"x" * 65537)
            self.refused(self.observe, "PANDORA_STATE_UNKNOWN")
            self.assertNotIn(journal, read_paths())
            shutil.rmtree(journal.parent)
            receipt.write_bytes(b"x" * 262145)
            self.refused(self.observe, "PANDORA_STATE_UNKNOWN")
            self.assertNotIn(receipt, read_paths())

    def test_a_small_budget_is_a_hard_refusal_not_a_skip(self):
        self.prepare_root()
        self.refused(lambda: self.observe(budget=[10]), "PANDORA_HASH_BUDGET")

    def test_listing_caps_refuse_more_entries(self):
        self.prepare_root()
        for i in range(8):
            (self.root / f"x{i}").mkdir()
        self.refused(self.observe, "PANDORA_STATE_UNKNOWN")
        shutil.rmtree(self.root)
        self.prepare_root()
        (self.root / ".state").mkdir()
        for i in range(9):
            (self.root / ".state" / f"y{i}").mkdir()
        self.refused(self.observe, "PANDORA_STATE_UNKNOWN")
        shutil.rmtree(self.root / ".state")
        self.identity.mkdir(parents=True)
        for i in range(34):
            (self.identity / f"a{i:08x}").mkdir()
        self.refused(self.observe, "PANDORA_STATE_UNKNOWN")
        shutil.rmtree(self.identity)
        self.make_attempt("a00000001", self.rolled_back("a00000001"))
        for i in range(4):
            (self.identity / "a00000001" / f"z{i}").mkdir()
        self.refused(self.observe, "PANDORA_STATE_UNKNOWN")

    def test_a_tree_with_more_than_512_entries_is_refused(self):
        self.provision()
        payload = self.root / self.h8
        for i in range(520):
            (payload / "Pandora_Engine" / f"e{i}").mkdir()
        self.refused(self.check, "PANDORA_ROOT_DRIFT")
        self.refused(lambda: modops.pd_verify_installed(payload, self.recipe, [1 << 30]), "PANDORA_VERIFY_LIMIT")

    def test_every_charged_read_refuses_when_its_budget_is_short(self):
        size, path = self.recipe["asset"]["size"], self.tmp / "a.zip"
        path.write_bytes(self.case.zip)
        with CountingFile(path) as fh:
            self.refused(lambda: modops.pd_hash_handle(fh, size, [size - 1], None), "PANDORA_HASH_BUDGET")
            self.assertEqual(fh.bytes, 0)
            self.refused(lambda: modops.pd_zip_open(fh, self.recipe, [22 + self.recipe["archive"]["cd_size"] - 1], None), "PANDORA_HASH_BUDGET")
            self.assertEqual(fh.bytes, 0)
        (self.tmp / "dl").mkdir()
        self.refused(lambda: modops.pd_download(self.recipe, self.tmp / "dl" / "a.zip", {}, [], [size - 1], 60), "PANDORA_HASH_BUDGET")
        self.provision()
        payload = self.root / self.h8
        total = self.recipe["archive"]["unpacked"]
        self.refused(lambda: modops.pd_verify_installed(payload, self.recipe, [total - 1]), "PANDORA_HASH_BUDGET")
        with CountingFile(path) as fh:
            view, zf = modops.pd_zip_open(fh, self.recipe, [1 << 30], None)
            stage = self.tmp / "s"
            stage.mkdir()
            self.refused(lambda: modops.pd_extract_zip(zf, view, self.recipe, stage, [], {}, [3], None), "PANDORA_HASH_BUDGET")

    def test_the_download_is_bounded_to_the_pinned_size_and_length(self):
        size = self.recipe["asset"]["size"]
        cases = [("a shorter announced length", {"Content-Length": str(size - 1)}, self.body, "ACQUIRE_TRUNCATED", "DEFER"),
                 ("a longer announced length", {"Content-Length": str(size + 1)}, self.body, "ACQUIRE_SIZE_LIMIT", "FAIL"),
                 ("an unreadable length", {"Content-Length": "abc"}, self.body, "ACQUIRE_HTTP_INVALID", "FAIL"),
                 ("one extra body byte", {}, self.body + b"x", "ACQUIRE_SIZE_LIMIT", "FAIL"),
                 ("a truncated body", {}, self.body[:-1], "ACQUIRE_TRUNCATED", "DEFER"),
                 ("a wrong body", {}, b"x" * size, "ACQUIRE_HASH_MISMATCH", "FAIL")]
        for label, headers, body, code, status in cases:
            with self.subTest(label):
                self.headers, self.body = headers, body
                error = self.refused(self.provision, code, status)
                (latest,) = [a for a in self.attempts()][-1:]
                self.assertEqual(self.events(latest), ["BEGIN", "ROLLED_BACK"])
                self.assertEqual([p.name for p in latest.iterdir()], ["journal.jsonl"])
                self.assertEqual(error.status, status)

    def test_a_slow_drip_ends_at_the_deadline_with_nothing_left(self):
        clock = {"now": 1000.0}

        class Slow(Response):
            def read(self, n=-1):
                clock["now"] += 40
                return super().read(min(n, 1000))
        with mock.patch.object(modops, "_acq_now", lambda: clock["now"]), \
                mock.patch.object(modops, "acquire_get", lambda *a, **k: (Slow(self.case.zip), "github.com")):
            error = self.refused(lambda: self.provision(deadline_s=60), "ACQUIRE_DEADLINE", "DEFER")
        (attempt,) = self.attempts()
        self.assertEqual(self.events(attempt), ["BEGIN", "ROLLED_BACK"])
        self.assertEqual([p.name for p in attempt.iterdir()], ["journal.jsonl"])

    def test_the_archive_pass_reads_exactly_the_pinned_size_and_notices_growth_shrinkage_and_replacement(self):
        size, path = self.recipe["asset"]["size"], self.tmp / "a.zip"
        path.write_bytes(self.case.zip)
        with CountingFile(path) as fh:
            self.assertEqual(modops.pd_hash_handle(fh, size, [size], None), self.recipe["asset"]["sha256"])
            self.assertEqual(fh.bytes, size)
        for label in ("grows", "shrinks"):
            path.write_bytes(self.case.zip)
            with CountingFile(path) as fh:
                real, state = fh.read, {"done": False}

                def mutate(n=-1, fh=fh, real=real, state=state, label=label):
                    data = real(n)
                    if not state["done"]:
                        state["done"] = True
                        with open(path, "r+b" if label == "shrinks" else "ab") as other:
                            other.truncate(size - 5) if label == "shrinks" else other.write(b"more")
                    return data
                fh.read = mutate
                self.refused(lambda: modops.pd_hash_handle(fh, size, [size], None), "PANDORA_ARCHIVE_CHANGED")
                self.assertLessEqual(fh.bytes, size)
        path.write_bytes(self.case.zip)
        other = self.tmp / "other.zip"
        other.write_bytes(self.case.zip[:-1] + b"\x00")
        with CountingFile(path, name=other) as fh:
            self.refused(lambda: modops.pd_hash_handle(fh, size, [size], None), "PANDORA_ARCHIVE_CHANGED")
        link = self.tmp / "hard.zip"
        os.link(path, link)
        with CountingFile(path) as fh:
            self.refused(lambda: modops.pd_hash_handle(fh, size, [size], None), "PANDORA_ARCHIVE_CHANGED")
            self.assertEqual(fh.bytes, 0)

    def test_the_deadline_stops_the_archive_pass_between_blocks(self):
        size, path = self.recipe["asset"]["size"], self.tmp / "a.zip"
        path.write_bytes(self.case.zip)
        with CountingFile(path) as fh:
            now = modops.time.monotonic()
            self.refused(lambda: modops.pd_hash_handle(fh, size, [size], now - 1), "PANDORA_DEADLINE", "DEFER")
            self.assertEqual(fh.bytes, 0)


class ZipAdmissionTests(ProvisionBase):
    def setUp(self):
        super().setUp()
        self.path = self.tmp / "a.zip"
        self.path.write_bytes(self.case.zip)
        self.size, self.archive = len(self.case.zip), self.recipe["archive"]

    def trap(self):
        return mock.patch("zipfile.ZipFile", side_effect=AssertionError("zipfile must not parse an unadmitted archive"))

    def rewrite(self, offset, data):
        with open(self.path, "r+b") as other:
            other.seek(offset)
            other.write(data)

    def test_a_mutated_end_record_is_refused_after_reading_exactly_22_bytes(self):
        eocd = struct.unpack("<4sHHHHIIH", self.case.zip[-22:])
        for label, fields in (("huge directory", (0xFFFFFFF0, eocd[6])), ("moved directory", (eocd[5], eocd[6] - 1))):
            with self.subTest(label):
                self.path.write_bytes(self.case.zip[:-22] + struct.pack("<4sHHHHIIH", b"PK\x05\x06", 0, 0, eocd[3], eocd[4],
                                                                        fields[0], fields[1], 0))
                with CountingFile(self.path) as fh, self.trap():
                    self.refused(lambda: modops.pd_zip_open(fh, self.recipe, [1 << 30], None), "PANDORA_ZIP_ADMISSION")
                    self.assertEqual(fh.log, [(self.size - 22, 22)])

    def test_a_directory_rewritten_in_place_after_the_hash_pass_is_caught_before_parsing(self):
        offset = self.archive["cd_offset"]
        with CountingFile(self.path) as fh:
            modops.pd_hash_handle(fh, self.size, [self.size], None)
            before = fh.bytes
            self.rewrite(offset + 10, bytes([self.case.zip[offset + 10] ^ 0xFF]))
            with self.trap():
                self.refused(lambda: modops.pd_zip_open(fh, self.recipe, [1 << 30], None), "PANDORA_ARCHIVE_CHANGED")
            self.assertLessEqual(fh.bytes - before, 22 + self.archive["cd_size"])

    def test_growth_or_truncation_after_the_hash_pass_reads_nothing(self):
        for label in ("grow", "shrink"):
            self.path.write_bytes(self.case.zip)
            with CountingFile(self.path) as fh:
                modops.pd_hash_handle(fh, self.size, [self.size], None)
                before = fh.bytes
                with open(self.path, "ab" if label == "grow" else "r+b") as other:
                    other.write(b"x" * (1 << 20)) if label == "grow" else other.truncate(self.size - 1)
                with self.trap():
                    self.refused(lambda: modops.pd_zip_open(fh, self.recipe, [1 << 30], None), "PANDORA_ARCHIVE_CHANGED")
                self.assertEqual(fh.bytes, before)

    def test_mutation_after_admission_never_reaches_the_directory_again(self):
        with CountingFile(self.path) as fh:
            view, zf = modops.pd_zip_open(fh, self.recipe, [1 << 30], None)
            fh.log.clear()
            offset = self.archive["cd_offset"]
            self.rewrite(offset, self.case.zip[offset:offset + self.archive["cd_size"]][::-1])
            stage = self.tmp / "stage"
            stage.mkdir()
            modops.pd_extract_zip(zf, view, self.recipe, stage, [], {}, [1 << 30], None)
            self.assertTrue(all(pos + length <= offset for pos, length in fh.log), fh.log)
            self.assertLessEqual(fh.bytes, offset)
            modops.pd_verify_installed(stage, self.recipe, [1 << 30])

    def test_the_view_refuses_everything_outside_its_window(self):
        with CountingFile(self.path) as fh:
            view, zf = modops.pd_zip_open(fh, self.recipe, [1 << 30], None)
            cd = self.archive["cd_offset"]
            for bad in (None, -1, (1 << 20) | 1, 1.5, "1"):
                with self.subTest(bad=bad):
                    self.refused(lambda bad=bad: view.read(bad), "PANDORA_ZIP_READ")
            self.assertEqual(view.read(0), b"")
            view.seek(0)
            self.refused(lambda: view.read(10), "PANDORA_ZIP_WINDOW")
            view.arm(0, 100)
            view.seek(0)
            self.assertEqual(len(view.read(100)), 100)
            self.refused(lambda: (view.seek(1), view.read(100)), "PANDORA_ZIP_WINDOW")
            self.refused(lambda: view.arm(0, 100), "PANDORA_ZIP_WINDOW")
            self.refused(lambda: view.arm(0, cd + 1), "PANDORA_ZIP_WINDOW")
            self.refused(lambda: view.arm(5, 5), "PANDORA_ZIP_WINDOW")
            view.arm(cd - 50, cd)
            view.seek(cd - 10)
            self.refused(lambda: view.read(20), "PANDORA_ZIP_WINDOW")
            view.seek(cd)
            self.assertEqual(len(view.read(10)), 10)
            with self.assertRaises(OSError):
                view.seek(self.size + 1)
            with self.assertRaises(OSError):
                view.seek(-1)
            with self.assertRaises(OSError):
                view.seek(0, 3)
            self.assertEqual(view.seek(-22, 2), self.size - 22)
            self.assertEqual(view.read(22), self.case.zip[-22:])
            self.assertEqual(view.read(5), b"")
            expired = modops.PdZipView(fh, self.size, cd, b"", modops.time.monotonic() - 1)
            self.refused(lambda: expired.read(1), "PANDORA_DEADLINE", "DEFER")

    def test_a_local_header_with_an_extra_field_does_not_tile_and_is_refused(self):
        case = Case(extra={"FNIS.esp": b"\xca\xfe\x01\x00\x00"})
        self.path.write_bytes(case.zip)
        with CountingFile(self.path) as fh:
            self.refused(lambda: modops.pd_zip_open(fh, case.recipe, [1 << 30], None), "PANDORA_ZIP_ADMISSION")

    def test_the_member_reads_are_limited_to_the_armed_windows(self):
        with CountingFile(self.path) as fh:
            view, zf = modops.pd_zip_open(fh, self.recipe, [1 << 30], None)
            fh.log.clear()
            stage = self.tmp / "stage"
            stage.mkdir()
            modops.pd_extract_zip(zf, view, self.recipe, stage, [], {}, [1 << 30], None)
            body = sum(i.compress_size + 30 + len(i.filename) for i in zf.infolist() if not i.is_dir())
            self.assertEqual(fh.bytes, body)
            self.assertLessEqual(fh.bytes, self.archive["cd_offset"])

    def test_the_deadline_stops_extraction_between_blocks(self):
        with CountingFile(self.path) as fh:
            view, zf = modops.pd_zip_open(fh, self.recipe, [1 << 30], None)
            stage = self.tmp / "stage"
            stage.mkdir()
            self.refused(lambda: modops.pd_extract_zip(zf, view, self.recipe, stage, [], {}, [1 << 30], modops.time.monotonic() - 1),
                         "PANDORA_DEADLINE", "DEFER")
            self.assertEqual(list(stage.rglob("*.exe")), [])

    def test_member_bytes_changed_after_admission_fail_and_nothing_is_published(self):
        real_open = modops.pd_zip_open
        files = self.case.files
        for label, member in (("stored member", "FNIS.esp"), ("deflated member", "Pandora_Engine/Skyrim/Template/a.hkx"),
                              ("large deflated member", EXE)):
            with self.subTest(label):
                shutil.rmtree(self.root, True)
                self.body, location = self.case.zip, None
                info = next(i for i in zipfile.ZipFile(io.BytesIO(self.case.zip)).infolist() if i.filename == member)
                offset = info.header_offset + 30 + len(info.filename) + info.compress_size // 2

                def hostile(fh, recipe, hashes, deadline, offset=offset):
                    result = real_open(fh, recipe, hashes, deadline)
                    with open(fh.name, "r+b") as other:
                        other.seek(offset)
                        byte = other.read(1)
                        other.seek(offset)
                        other.write(bytes([byte[0] ^ 0x55]))
                    return result
                with mock.patch.object(modops, "pd_zip_open", hostile):
                    error = self.refused(self.provision)
                self.assertIn(error.code, ("PANDORA_ZIP_MEMBER", "PANDORA_MEMBER_MISMATCH"))
                (attempt,) = self.attempts()
                self.assertEqual(self.events(attempt), ["BEGIN", "ROLLED_BACK"])
                self.assertEqual([p.name for p in attempt.iterdir()], ["journal.jsonl"])
                self.assertFalse((self.root / self.h8).exists())

    def test_a_shrunk_or_grown_archive_during_extraction_is_refused(self):
        real_open = modops.pd_zip_open
        for label in ("grows", "shrinks"):
            with self.subTest(label):
                shutil.rmtree(self.root, True)

                def hostile(fh, recipe, hashes, deadline, label=label):
                    result = real_open(fh, recipe, hashes, deadline)
                    with open(fh.name, "ab" if label == "grows" else "r+b") as other:
                        other.write(b"more") if label == "grows" else other.truncate(len(self.case.zip) - 1)
                    return result
                with mock.patch.object(modops, "pd_zip_open", hostile):
                    self.refused(self.provision, "PANDORA_ARCHIVE_CHANGED")
                (attempt,) = self.attempts()
                self.assertEqual(self.events(attempt), ["BEGIN", "ROLLED_BACK"])


class RetentionTests(ProvisionBase):
    FORBIDDEN = ("tm_verify_tree", "pd_alias_proof", "tm_ledger_rollback")

    def install(self, fault=None):
        """Wrap every recovery primitive and the destructive os calls; calls made after the injected fault are recorded."""
        if getattr(self, "stack", None):
            self.stack.close()
        self.failed, self.calls, self.budget, self.budget_at_fault, self.counts = False, [], None, None, {}
        stack = self.stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        real = {name: getattr(modops, name) for name in self.FORBIDDEN + ("pd_observe_state", "tm_write_new", "tm_journal_append")}

        def recorder(name):
            def inner(*a, **k):
                self.counts[name] = self.counts.get(name, 0) + 1
                if self.failed:
                    self.calls.append(name)
                if fault == "published_verify" and name == "tm_verify_tree" and self.counts[name] == 2:
                    self.trip(modops.ModopsError("MATERIALIZE_OUTPUT_UNPROVEN", "injected"))
                if fault == "alias" and name == "pd_alias_proof" and self.counts[name] == 2:
                    self.trip(modops.ModopsError("PANDORA_ALIAS_UNPROVEN", "injected"))
                return real[name](*a, **k)
            return inner
        for name in self.FORBIDDEN:
            stack.enter_context(mock.patch.object(modops, name, recorder(name)))

        def observe(paths, recipe, budget, *a, **k):
            self.budget = self.budget or budget
            if fault == "shape" and k.get("owned_lock") is not None and paths["receipt"].exists():
                self.trip(modops.ModopsError("PANDORA_SHAPE", "injected"))
            return real["pd_observe_state"](paths, recipe, budget, *a, **k)
        stack.enter_context(mock.patch.object(modops, "pd_observe_state", observe))

        def write_new(path, data, pins):
            if fault == "receipt_write" and Path(path).name == "receipt.json":
                self.trip(modops.ModopsError("MATERIALIZE_WRITE_FAILED", "injected"))
            result = real["tm_write_new"](path, data, pins)
            if fault == "tamper" and Path(path).name == "receipt.json":
                foreign = self.identity / "a99999999"
                (foreign / "stage").mkdir(parents=True)
                (foreign / "journal.jsonl").write_bytes(journal_line(self.begin("a99999999")))
                self.failed = True
            return result
        stack.enter_context(mock.patch.object(modops, "tm_write_new", write_new))

        def append(path, event, pins, create_new=False):
            if fault == "committed" and event["event"] == "COMMITTED":
                self.trip(modops.ModopsError("MATERIALIZE_JOURNAL_FAILED", "injected"))
            return real["tm_journal_append"](path, event, pins, create_new)
        stack.enter_context(mock.patch.object(modops, "tm_journal_append", append))
        real_os = {n: getattr(os, n) for n in ("unlink", "remove", "rmdir", "rename", "replace")}

        def os_call(name):
            def inner(src, *a, **k):
                self.counts["os." + name] = self.counts.get("os." + name, 0) + 1
                if name == "rename" and Path(src).name == "stage":
                    if fault == "before_rename":
                        self.trip(OSError("injected before the rename"))
                    result = real_os[name](src, *a, **k)
                    if fault == "after_rename":
                        self.trip(OSError("injected after the rename"))
                    return result
                if self.failed:
                    self.calls.append(f"os.{name}:{Path(src).name}")
                return real_os[name](src, *a, **k)
            return inner
        for name in real_os:
            stack.enter_context(mock.patch.object(os, name, os_call(name)))
        real_rmtree = shutil.rmtree

        def rmtree(*a, **k):
            if self.failed:
                self.calls.append("shutil.rmtree")
            return real_rmtree(*a, **k)
        stack.enter_context(mock.patch.object(shutil, "rmtree", rmtree))

    def reset_root(self):
        if getattr(self, "stack", None):
            self.stack.close()
        shutil.rmtree(self.root, True)

    def trip(self, exc):
        self.failed = True
        self.budget_at_fault = self.budget[0]
        raise exc

    def run_fault(self, fault):
        self.install(fault)
        error = self.refused(self.provision)
        return error

    def test_a_successful_run_uses_each_primitive_exactly_as_scheduled(self):
        self.install()
        self.provision()
        self.assertEqual(self.counts["tm_verify_tree"], 2)
        self.assertEqual(self.counts["pd_alias_proof"], 2)
        self.assertEqual(self.counts["os.rename"], 1)
        self.assertEqual(self.counts["os.unlink"], 1)
        for name in ("tm_ledger_rollback",):
            self.assertNotIn(name, self.counts)
        self.assertNotIn("os.replace", self.counts)
        self.assertNotIn("os.rmdir", self.counts)
        self.counts.clear()
        before = snapshot(self.root)
        self.check()
        self.assertEqual(self.counts, {"tm_verify_tree": 1, "pd_alias_proof": 1})
        self.assertEqual(snapshot(self.root), before)

    def assert_retained(self, error):
        self.assertEqual((error.code, error.status), ("PANDORA_RETAINED", "ROLLBACK_FAILED"))
        self.assertEqual(self.calls, ["os.unlink:.provision.lock"])
        self.assertEqual(self.budget[0], self.budget_at_fault)
        self.assertFalse((self.root / modops.PANDORA_LOCK_NAME).exists())
        self.assertIn(self.events(self.attempts()[0]), (["BEGIN", "STAGED", "VERIFIED", "PUBLISH", "RETAINED"], ["BEGIN", "STAGED", "VERIFIED", "PUBLISH"]))

    def test_a_failure_from_the_publish_intent_on_retains_everything(self):
        for fault in ("before_rename", "after_rename", "published_verify", "alias", "receipt_write", "committed"):
            with self.subTest(fault):
                self.reset_root()
                error = self.run_fault(fault)
                self.assert_retained(error)
                after_fault = snapshot(self.root)
                (attempt,) = self.attempts()
                present = {"stage": (attempt / "stage").exists(), "payload": (self.root / self.h8).exists(),
                           "archive": (attempt / "archive.zip").exists(), "receipt": (self.identity / "receipt.json").exists()}
                self.assertEqual(present["stage"], fault == "before_rename")
                self.assertEqual(present["payload"], fault != "before_rename")
                self.assertTrue(present["archive"])
                self.assertEqual(present["receipt"], fault in ("committed",))
                if fault == "committed":
                    self.failed = False
                    record = self.check()
                    self.assertEqual(record["note"], "COMMITTED_NOT_RECORDED")
                    self.assertEqual(self.provision()["state"], "COMMITTED")
                else:
                    self.refused(self.check, None, "ROLLBACK_FAILED")
                    self.refused(self.provision, None, "ROLLBACK_FAILED")
                self.assertEqual(snapshot(self.root), after_fault)
                self.assertEqual(self.calls, ["os.unlink:.provision.lock"])

    def test_a_tampered_root_before_committed_is_never_committed(self):
        error = self.run_fault("tamper")
        self.assertEqual(error.status, "ROLLBACK_FAILED")
        self.assertEqual(self.calls, ["os.unlink:.provision.lock"])
        attempt = next(p for p in self.attempts() if p.name != "a99999999")
        self.assertNotIn("COMMITTED", self.events(attempt))
        self.failed = False
        self.refused(self.check, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")
        self.assertEqual(self.counts["tm_verify_tree"], 2)

    def test_every_failure_before_the_publish_intent_rolls_back_to_the_original_exit_code(self):
        defer = modops.ModopsError("ACQUIRE_DEADLINE", "injected", "DEFER")
        human = modops.ModopsError("ACQUIRE_ACCESS_REFUSED", "injected", "NEEDS_HUMAN")
        plain = modops.ModopsError("PANDORA_ZIP_ADMISSION", "injected")
        cases = [("download", "pd_download", defer), ("access", "pd_download", human), ("admission", "pd_zip_open", plain),
                 ("extraction", "pd_extract_zip", plain), ("stage verify", "pd_verify_installed", plain),
                 ("alias", "pd_alias_proof", modops.ModopsError("PANDORA_ALIAS_COLLISION", "injected")),
                 ("ledger digest", "pd_ledger_sha", plain), ("receipt", "pd_build_receipt", plain)]
        for label, target, exc in cases:
            with self.subTest(label):
                self.reset_root()
                with mock.patch.object(modops, target, side_effect=exc):
                    error = self.refused(self.provision)
                self.assertEqual((error.code, error.status), (exc.code, exc.status))
                attempt = self.attempts()[-1]
                self.assertEqual(self.events(attempt)[-1], "ROLLED_BACK")
                self.assertEqual([p.name for p in attempt.iterdir()], ["journal.jsonl"])
                self.assertFalse((self.root / self.h8).exists())
                self.assertFalse((self.root / modops.PANDORA_LOCK_NAME).exists())
                self.assertEqual(self.observe()["state"], "ABSENT")

    def test_an_unexpected_exception_becomes_a_failure_after_the_same_cleanup(self):
        with mock.patch.object(modops, "pd_extract_zip", side_effect=RuntimeError("boom")):
            error = self.refused(self.provision, "PANDORA_FAILED", "FAIL")
        self.assertEqual(self.events(self.attempts()[0])[-1], "ROLLED_BACK")

    def test_a_failed_cleanup_retains_and_reports_exit_5(self):
        with mock.patch.object(modops, "pd_extract_zip", side_effect=modops.ModopsError("PANDORA_ZIP_MEMBER", "injected")), \
                mock.patch.object(modops, "pd_rollback", lambda ledger, pins: ([], list(ledger))):
            self.refused(self.provision, "PANDORA_RETAINED", "ROLLBACK_FAILED")
        (attempt,) = self.attempts()
        self.assertEqual(self.events(attempt)[-1], "RETAINED")
        self.assertTrue((attempt / "stage").is_dir())
        self.refused(self.check, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")

    def test_process_death_leaves_an_interrupted_state_and_releases_the_lock(self):
        with mock.patch.object(modops, "pd_extract_zip", side_effect=modops.ModopsError("PANDORA_ZIP_MEMBER", "injected")), \
                mock.patch.object(modops, "pd_rollback", side_effect=Died()):
            with self.assertRaises(Died):
                self.provision()
        self.assertFalse((self.root / modops.PANDORA_LOCK_NAME).exists())
        before = snapshot(self.root)
        self.refused(self.check, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")
        self.refused(self.provision, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(len(self.requests), 1)


class ObservationTests(ProvisionBase):
    def committed(self, **kw):
        record = self.provision(**kw)
        return record, self.attempts()[0]

    def test_a_committed_root_with_31_inert_siblings_is_32_attempts_and_still_replays(self):
        record, owner = self.committed()
        for i in range(31):
            self.make_attempt(f"a{i:08x}", self.rolled_back(f"a{i:08x}"))
        self.assertEqual(len(self.attempts()), 32)
        self.assertEqual(len(list(self.identity.iterdir())), 33)
        before = snapshot(self.root)
        self.assertEqual(self.check()["state"], "COMMITTED")
        self.assertEqual(self.provision(), record)
        self.assertEqual(snapshot(self.root), before)

    def test_one_more_sibling_is_33_attempts_and_refused_without_any_change(self):
        self.committed()
        for i in range(32):
            self.make_attempt(f"a{i:08x}", self.rolled_back(f"a{i:08x}"))
        self.assertEqual(len(list(self.identity.iterdir())), 34)
        before = snapshot(self.root)
        with mock.patch.object(modops, "tm_verify_tree", side_effect=AssertionError("replay must not start")):
            self.refused(self.check, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")
            self.refused(self.provision, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(len(self.requests), 1)

    def test_32_inert_attempts_without_a_receipt_stop_the_next_attempt_with_exit_1(self):
        self.prepare_root()
        for i in range(32):
            self.make_attempt(f"a{i:08x}", self.rolled_back(f"a{i:08x}"))
        self.assertEqual(self.observe()["state"], "ABSENT")
        before = snapshot(self.root)
        self.refused(self.provision, "PANDORA_ATTEMPT_LIMIT", "FAIL")
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(self.requests, [])
        self.assertFalse((self.root / modops.PANDORA_LOCK_NAME).exists())

    def test_a_retained_attempt_blocks_even_a_valid_committed_receipt(self):
        self.committed()
        self.make_attempt("a11111111", [self.begin("a11111111")], entries=("stage",))
        with mock.patch.object(modops, "tm_verify_tree", side_effect=AssertionError("replay must not start")):
            error = self.refused(self.check, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")
        self.assertIn("a11111111", str(error))
        self.refused(self.provision, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")

    def test_the_receipt_owning_attempt_must_be_a_finished_publication(self):
        record, owner = self.committed()
        (owner / "stage").mkdir()
        self.refused(self.check, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")
        os.rmdir(owner / "stage")
        self.check()
        archive = owner / "archive.zip"
        data = archive.read_bytes()
        archive.write_bytes(data[:-1])
        self.refused(self.check, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")
        archive.write_bytes(data)
        self.check()
        os.unlink(archive)
        self.refused(self.check, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")
        archive.write_bytes(data)
        (owner / "stray.txt").write_bytes(b"x")
        error = self.refused(self.check, None, "ROLLBACK_FAILED")
        self.assertIn(error.code, ("PANDORA_INTERRUPTED", "PANDORA_STATE_UNKNOWN"))

    def test_an_archive_origin_attempt_must_not_hold_an_archive(self):
        given = self.tmp / "given.zip"
        given.write_bytes(self.case.zip)
        record, owner = self.committed(archive=given)
        (owner / "archive.zip").write_bytes(self.case.zip)
        self.refused(self.check, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")

    def test_journal_and_receipt_binding_failures_are_unknown_state(self):
        record, owner = self.committed()
        journal = owner / "journal.jsonl"
        good = journal.read_bytes()
        lines = good.splitlines()
        receipt = self.identity / "receipt.json"
        good_receipt = receipt.read_bytes()
        cases = {
            "unknown event": good.replace(b'"event":"COMMITTED"', b'"event":"WHAT"'),
            "torn line": good[:-1],
            "out of order": b"\n".join([lines[0], lines[2]] + lines[3:]) + b"\n",
            "extra key": good.replace(b'"event":"STAGED"', b'"event":"STAGED","extra":1'),
            "changed digest": good.replace(b'"event":"COMMITTED","receipt_sha256":"' + record["receipt_sha256"].encode(),
                                           b'"event":"COMMITTED","receipt_sha256":"' + b"0" * 64),
            "another recipe": good.replace(RECIPE_ID.encode(), b"another"),
            "event after terminal": good + journal_line({"event": "RETAINED", "code": "X", "phase": "p", "kept": []}),
            "rolled back after publish": good.replace(b'"event":"COMMITTED"', b'"event":"ROLLED_BACK"').replace(
                b',"receipt_sha256":"' + record["receipt_sha256"].encode() + b'"}', b',"code":"X","removed":0}'),
            "empty": b"",
        }
        for label, data in cases.items():
            with self.subTest(label):
                journal.write_bytes(data)
                self.refused(self.check, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")
        journal.write_bytes(good)
        self.check()
        other = self.identity / "a22222222"
        self.make_attempt("a22222222", self.rolled_back("a22222222"))
        doc = json.loads(good_receipt)
        doc["attempt"] = "a22222222"
        receipt.write_bytes(modops.plan_json_bytes(doc))
        self.refused(self.check, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")
        shutil.rmtree(other)
        self.refused(self.check, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")
        receipt.write_bytes(b"{}")
        self.refused(self.check, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")
        receipt.write_bytes(good_receipt.replace(b'"executed": false', b'"executed": true'))
        self.refused(self.check, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")
        receipt.write_bytes(good_receipt)
        self.check()

    def test_marker_lock_and_foreign_entries_are_unknown_or_locked(self):
        self.committed()
        marker = self.root / modops.PANDORA_MARKER_NAME
        marker.write_bytes(b"other")
        self.refused(self.check, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")
        marker.write_bytes(modops.PANDORA_MARKER)
        (self.root / "foreign").mkdir()
        self.refused(self.check, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")
        os.rmdir(self.root / "foreign")
        (self.root / modops.PANDORA_LOCK_NAME).write_bytes(b"x")
        self.refused(self.check, "PANDORA_LOCKED", "ROLLBACK_FAILED")
        self.refused(self.provision, "PANDORA_LOCKED", "ROLLBACK_FAILED")
        self.assertEqual((self.root / modops.PANDORA_LOCK_NAME).read_bytes(), b"x")
        os.unlink(self.root / modops.PANDORA_LOCK_NAME)
        (self.identity / "a00000001").mkdir()
        self.assertEqual(self.check()["state"], "COMMITTED")
        (self.identity / "a00000001" / "x").write_bytes(b"x")
        self.refused(self.check, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")
        os.unlink(self.identity / "a00000001" / "x")
        os.rmdir(self.identity / "a00000001")
        (self.root / ".state" / "other").mkdir()
        self.refused(self.check, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")

    def test_an_unmarked_nonempty_root_is_never_adopted(self):
        self.root.mkdir()
        (self.root / "mine.txt").write_bytes(b"mine")
        before = snapshot(self.root)
        self.refused(self.provision, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")
        self.assertEqual(snapshot(self.root), before)
        os.unlink(self.root / "mine.txt")
        self.provision()
        self.assertTrue((self.root / modops.PANDORA_MARKER_NAME).is_file())

    def test_a_payload_folder_without_a_receipt_or_journal_is_unknown(self):
        self.prepare_root()
        (self.root / self.h8).mkdir()
        self.refused(self.check, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")
        self.refused(self.provision, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")
        self.assertEqual(self.requests, [])


class LockTests(ProvisionBase):
    def setUp(self):
        super().setUp()
        self.prepare_root()
        self.pins = modops.tm_plain_chain(self.root.parent)
        modops.tm_pin_existing(self.root, self.pins)

    def test_owned_observation_accepts_only_the_identity_and_bytes_it_created(self):
        budget = [1 << 20]
        lock = modops.pd_lock_create(self.paths, self.pins, budget, self.recipe)
        self.assertEqual(self.observe(owned_lock=lock)["state"], "ABSENT")
        self.refused(self.observe, "PANDORA_LOCKED", "ROLLBACK_FAILED")
        path, ident, payload = lock
        os.unlink(path)
        self.refused(lambda: self.observe(owned_lock=lock), "PANDORA_LOCKED")
        path.write_bytes(payload)
        self.refused(lambda: self.observe(owned_lock=lock), "PANDORA_LOCKED")
        os.unlink(path)
        path.write_bytes(b"other")
        self.refused(lambda: self.observe(owned_lock=lock), "PANDORA_LOCKED")
        self.refused(lambda: modops.pd_lock_check(path, ident, payload, self.pins, budget), "PANDORA_LOCKED")
        self.refused(lambda: modops.pd_lock_create(self.paths, self.pins, budget, self.recipe), "PANDORA_LOCKED", "ROLLBACK_FAILED")
        self.assertEqual(path.read_bytes(), b"other")

    def test_release_needs_no_shared_budget_and_never_removes_a_foreign_file(self):
        lock = modops.pd_lock_create(self.paths, self.pins, [1 << 20], self.recipe)
        path, ident, payload = lock
        self.assertTrue(modops.pd_lock_release(path, ident, payload, (self.root, self.pins[-1][1])))
        self.assertFalse(path.exists())
        lock = modops.pd_lock_create(self.paths, self.pins, [1 << 20], self.recipe)
        os.unlink(path)
        path.write_bytes(payload)
        self.assertFalse(modops.pd_lock_release(*lock, (self.root, self.pins[-1][1])))
        self.assertEqual(path.read_bytes(), payload)
        self.assertFalse(modops.pd_lock_release(path, lock[1], b"x", (self.root, self.pins[-1][1])))
        self.assertFalse(modops.pd_lock_release(path, lock[1], payload, (self.root, (0, 0))))

    def test_execute_order_is_root_marker_lock_observation_state_identity_attempt(self):
        order = []
        real = {n: getattr(modops, n) for n in ("pd_managed_root", "pd_lock_create", "pd_observe_state", "tm_mkdir_owned")}

        def wrap(name):
            def inner(*a, **k):
                if name == "tm_mkdir_owned":
                    order.append("mkdir:" + Path(a[0]).name[:1 if Path(a[0]).name.startswith("a") else 99])
                elif name == "pd_observe_state":
                    order.append("observe-owned" if k.get("owned_lock") else "observe")
                else:
                    order.append(name)
                return real[name](*a, **k)
            return inner
        shutil.rmtree(self.root)
        with contextlib.ExitStack() as stack:
            for name in real:
                stack.enter_context(mock.patch.object(modops, name, wrap(name)))
            self.provision()
        self.assertEqual(order[:6], ["observe", "pd_managed_root", "pd_lock_create", "observe-owned", "mkdir:.state", "mkdir:" + self.h8])
        self.assertEqual(order[6], "mkdir:a")
        self.assertLess(order.index("observe-owned"), order.index("mkdir:a"))

    def test_a_stray_attempt_between_the_first_observation_and_the_lock_is_a_changed_state(self):
        real = modops.pd_lock_create

        def hostile(paths, pins, budget, recipe):
            result = real(paths, pins, budget, recipe)
            (self.identity / "a00000000").mkdir(parents=True)
            return result
        shutil.rmtree(self.root)
        with mock.patch.object(modops, "pd_lock_create", hostile):
            self.refused(self.provision, "PANDORA_STATE_CHANGED", "ROLLBACK_FAILED")
        self.assertEqual([p.name for p in self.identity.iterdir()], ["a00000000"])
        self.assertFalse((self.root / modops.PANDORA_LOCK_NAME).exists())
        self.assertEqual(self.requests, [])


class OwnershipTests(ProvisionBase):
    def stage_failure(self, hook):
        """Run a provisioning whose stage verification is preceded by hook() and then fails."""
        def failing(stage, recipe, budget, deadline=None, ledger=None, ledger_root=None):
            hook(Path(stage))
            raise modops.ModopsError("PANDORA_ZIP_ADMISSION", "injected")
        with mock.patch.object(modops, "pd_verify_installed", failing):
            return self.refused(self.provision)

    def test_a_replaced_archive_file_is_kept_and_its_bytes_survive(self):
        def hook(stage):
            archive = stage.parent / "archive.zip"
            os.unlink(archive)
            archive.write_bytes(b"foreign sentinel")
        error = self.stage_failure(hook)
        self.assertEqual((error.code, error.status), ("PANDORA_RETAINED", "ROLLBACK_FAILED"))
        (attempt,) = self.attempts()
        self.assertEqual((attempt / "archive.zip").read_bytes(), b"foreign sentinel")
        self.assertFalse((attempt / "stage").exists())
        self.assertEqual(self.events(attempt)[-1], "RETAINED")
        self.assertIn("archive.zip", json.loads((attempt / "journal.jsonl").read_text().splitlines()[-1])["kept"])
        self.refused(self.check, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")

    def test_a_foreign_file_inside_the_stage_keeps_the_stage_folder(self):
        def hook(stage):
            (stage / "Pandora_Engine" / "foreign.txt").write_bytes(b"foreign")
        error = self.stage_failure(hook)
        self.assertEqual(error.status, "ROLLBACK_FAILED")
        (attempt,) = self.attempts()
        self.assertEqual((attempt / "stage" / "Pandora_Engine" / "foreign.txt").read_bytes(), b"foreign")
        self.assertFalse((attempt / "stage" / "FNIS.esp").exists())
        self.assertFalse((attempt / "archive.zip").exists())
        self.assertEqual(self.events(attempt)[-1], "RETAINED")

    def test_an_attempt_folder_swapped_for_a_junction_deletes_nothing_behind_it(self):
        given = self.tmp / "given.zip"
        given.write_bytes(self.case.zip)
        decoy = self.tmp / "decoy"
        (decoy / "stage" / "Pandora_Engine").mkdir(parents=True)
        (decoy / "stage" / "FNIS.esp").write_bytes(b"decoy")
        (decoy / "journal.jsonl").write_bytes(b"decoy journal")
        real = modops.pd_extract_zip
        aside = self.tmp / "aside"

        def hostile(zf, view, recipe, stage, pins, ledger, hashes, deadline):
            attempt = stage.parent
            os.rename(attempt, aside)
            junction(decoy, attempt)
            return real(zf, view, recipe, stage, pins, ledger, hashes, deadline)
        before = snapshot(decoy)
        with mock.patch.object(modops, "pd_extract_zip", hostile):
            error = self.refused(lambda: self.provision(archive=given))
        self.assertEqual(error.status, "ROLLBACK_FAILED")
        self.assertEqual(snapshot(decoy), before)
        for child in self.identity.iterdir():
            if modops._acq_is_link(os.lstat(child)):
                os.rmdir(child)
        self.assertTrue((aside / "stage").is_dir())
        self.assertFalse((self.root / self.h8).exists())


class VerifierDeadlineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pd-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "sub").mkdir()
        data = pseudo(5 << 20, b"big")
        (self.tmp / "sub" / "a.bin").write_bytes(data)
        (self.tmp / "b.txt").write_bytes(b"b")
        self.expected = {"sub/a.bin": [len(data), sha(data)], "b.txt": [1, sha(b"b")]}

    def run_with_clock(self, expire_after):
        state = {"calls": 0}
        reads = []

        def clock():
            state["calls"] += 1
            return 0.0 if state["calls"] <= expire_after else 1e9

        def counting_open(path, mode="rb", *a, **k):
            fh = CountingFile(path)
            reads.append(fh)
            return fh
        with mock.patch.object(modops.time, "monotonic", clock), mock.patch.object(modops, "open", counting_open, create=True):
            try:
                modops.tm_verify_tree(self.tmp, self.expected, [1 << 30], deadline=1.0)
                outcome = None
            except modops.ModopsError as exc:
                outcome = exc.code
        return outcome, state["calls"], sum(len(fh.log) for fh in reads)

    def test_every_check_point_of_the_verifier_honours_the_deadline(self):
        outcome, total, blocks = self.run_with_clock(10 ** 9)
        self.assertIsNone(outcome)
        self.assertEqual(blocks, 5 + 1)
        self.assertGreaterEqual(total, 8)
        seen = set()
        for k in range(total):
            outcome, _, blocks = self.run_with_clock(k)
            self.assertEqual(outcome, "MATERIALIZE_VERIFY_DEADLINE", k)
            seen.add(blocks)
        self.assertTrue(any(0 < b < 5 for b in seen), seen)

    def test_the_default_keeps_every_existing_caller_unchanged(self):
        proof = modops.tm_verify_tree(self.tmp, self.expected, [1 << 30])
        self.assertEqual(sorted(proof["files"]), ["b.txt", "sub/a.bin"])
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_verify_tree(self.tmp, {"x~1/a": [1, "0" * 64]}, [1 << 30])
        self.assertEqual(caught.exception.code, "MATERIALIZE_VERIFY_LIMIT")


class CallSiteDeadlineTests(ProvisionBase):
    def test_every_payload_verification_carries_a_deadline_and_replay_can_expire(self):
        real = modops.tm_verify_tree
        deadlines = []

        def spy(*a, **k):
            deadlines.append(k.get("deadline"))
            return real(*a, **k)
        with mock.patch.object(modops, "tm_verify_tree", spy):
            self.provision()
            self.check()
            self.provision()
        self.assertEqual(len(deadlines), 4)
        self.assertTrue(all(d is not None for d in deadlines), deadlines)
        before = snapshot(self.root)
        state = {"calls": 0}

        def clock():
            state["calls"] += 1
            return 0.0 if state["calls"] <= 12 else 1e9
        with mock.patch.object(modops.time, "monotonic", clock):
            self.refused(self.check, "PANDORA_DEADLINE", "DEFER")
        state["calls"] = 0
        with mock.patch.object(modops.time, "monotonic", clock):
            code = run(["ensure-pandora", "--root", str(self.root)])
        self.assertEqual(code, 4)
        self.assertEqual(snapshot(self.root), before)


class AliasProofTests(ProvisionBase):
    def setUp(self):
        super().setUp()
        self.provision()
        self.payload = self.root / self.h8
        self.proof = modops.tm_verify_tree(self.payload, self.recipe["inventory_map"], [1 << 30], max_entries=512,
                                           member_check=modops.pd_member_check(self.recipe))
        self.real = modops.pd_win

    def fake(self, **overrides):
        real = self.real

        class Fake(modops._PdWin):
            def volume(self, path):
                return overrides.get("volume", real.volume)(path) if callable(overrides.get("volume", real.volume)) \
                    else overrides["volume"]

            def children(self, folder, limit):
                found = real.children(folder, limit)
                return overrides["children"](folder, found) if "children" in overrides else found

            def file_id(self, path):
                try:
                    found = real.file_id(path)
                except OSError:
                    found = None
                return overrides["file_id"](path, found) if "file_id" in overrides else found

            def final_path(self, path):
                try:
                    found = real.final_path(path)
                except OSError:
                    found = None
                return overrides["final_path"](path, found) if "final_path" in overrides else found
        return mock.patch.object(modops, "pd_win", Fake())

    def prove(self, identities=None):
        return modops.pd_alias_proof(self.payload, self.recipe, identities or self.proof["identities"])

    def test_the_real_volume_proof_covers_every_entry_including_the_short_name_folder(self):
        result = self.prove()
        self.assertEqual(result["entries"], len(self.recipe["inventory_map"]) + len(self.recipe["dirs"]))
        self.assertGreaterEqual(result["aliased_children"], 0)
        listed = {name for name, _ in self.real.children(self.payload / TILDE_DIR.rstrip("/").replace("/", "\\"), 513)}
        self.assertEqual(listed, {Path(t).name for t in TILDE})

    def test_a_volume_that_is_not_local_ntfs_is_refused(self):
        for label, volume in (("fat", ("FAT32", 3)), ("refs", ("ReFS", 3)), ("network", ("NTFS", 4))):
            with self.subTest(label), self.fake(volume=volume):
                self.refused(self.prove, "PANDORA_VOLUME_UNSUPPORTED")

    def test_a_short_name_that_equals_another_entry_is_a_collision(self):
        def children(path, found):
            if len(found) < 2:
                return found
            return [(n, found[1][0].upper() if i == 0 else a) for i, (n, a) in enumerate(found)]
        with self.fake(children=children):
            self.refused(self.prove, "PANDORA_ALIAS_COLLISION")

    def test_a_short_name_resolving_to_another_file_or_path_is_refused(self):
        def alternates(path, found):
            return [(n, "ALT~1" if i == 0 else a) for i, (n, a) in enumerate(found)]
        with self.fake(children=alternates, file_id=lambda path, found: (0, 12345) if str(path).endswith("ALT~1") else found):
            self.refused(self.prove, "PANDORA_ALIAS_MISMATCH")
        with self.fake(children=alternates, final_path=lambda path, found: "elsewhere-path" if str(path).endswith("ALT~1") else found):
            self.refused(self.prove, "PANDORA_ALIAS_MISMATCH")

    def test_canonical_path_identity_listing_and_limit_mismatches_are_refused(self):
        with self.fake(final_path=lambda path, found: found.replace("FNIS.esp", "fnis2.esp")):
            self.refused(self.prove, "PANDORA_ALIAS_MISMATCH")
        with self.fake(file_id=lambda path, found: (found[0], found[1] + 1) if str(path).endswith("FNIS.esp") else found):
            self.refused(self.prove, "PANDORA_ALIAS_MISMATCH")
        with self.fake(children=lambda path, found: found + [("extra.txt", "")]):
            self.refused(self.prove, "PANDORA_ROOT_DRIFT")
        with self.fake(children=lambda path, found: found[:-1] if len(found) > 1 else found):
            self.refused(self.prove, "PANDORA_ROOT_DRIFT")
        with mock.patch.object(modops, "PANDORA_ALIAS_CALLS", 5):
            self.refused(self.prove, "PANDORA_ALIAS_LIMIT")

    def test_entries_sharing_one_identity_are_refused(self):
        ids = dict(self.proof["identities"])
        ids["Pandora_Engine"] = ids["FNIS.esp"]
        self.refused(lambda: self.prove(ids), "PANDORA_ALIAS_COLLISION")

    def test_an_unobservable_file_system_is_unproven_not_passed(self):
        def broken(path, found):
            raise OSError("injected")
        with self.fake(file_id=broken):
            self.refused(self.prove, "PANDORA_ALIAS_UNPROVEN")

    def test_non_windows_is_refused_before_anything_is_created(self):
        shutil.rmtree(self.root)
        with mock.patch.object(modops, "pd_platform_ok", lambda: False):
            self.refused(self.provision, "PANDORA_PLATFORM")
            self.refused(self.check, "PANDORA_PLATFORM")
        self.assertFalse(self.root.exists())


class ProtectionTests(ProvisionBase):
    def setUp(self):
        super().setUp()
        self.provision()
        self.receipt = self.identity / "receipt.json"
        self.stamp = (sha(self.receipt.read_bytes()), self.receipt.stat().st_mtime_ns)

    def unchanged(self):
        self.assertEqual((sha(self.receipt.read_bytes()), self.receipt.stat().st_mtime_ns), self.stamp)

    def cli(self, *args):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = run(list(args))
        return code, err.getvalue()

    def test_output_roots_equal_inside_or_aliased_to_the_marked_root_are_refused_whatever_the_configuration(self):
        alias = self.tmp / "alias"
        junction(self.root, alias)
        self.addCleanup(os.rmdir, alias)
        def guard(out):
            # The shared guard exactly as the localization commands call it for their --out-root.
            modops.ni_protected_ancestry_guard(dict.fromkeys((*out.parents, *out.resolve().parents)), "TRIAL_LOCALIZATION", "--out-root")
        # The root itself and its alias exist, so a localization --out-root equal to either is refused as an existing output instead
        # (TRIAL_LOCALIZATION_OUTPUT_EXISTS, tested with the output guard); everything below them is refused by this ancestry predicate.
        for out in (self.root / "new", self.root / ".state", self.identity, self.root / self.h8 / "x",
                    alias / "new", alias / ".state" / self.h8):
            with self.subTest(out=str(out)):
                self.refused(lambda out=out: guard(out), "TRIAL_LOCALIZATION_OUTPUT_UNSAFE")
        guard(self.tmp / "beside")
        guard(self.tmp / "elsewhere" / "deep")

    def test_reports_of_the_shared_guard_are_refused_inside_the_root_and_its_aliases(self):
        alias = self.tmp / "alias2"
        junction(self.identity, alias)
        self.addCleanup(os.rmdir, alias)
        for prefix in ("AUDIT", "INSTALL", "MATERIALIZE"):
            for report in (self.receipt, self.root / "r.json", self.root / self.h8 / "r.json", alias / "receipt.json"):
                with self.subTest(prefix=prefix, report=str(report)):
                    args = mock.Mock(report=str(report))
                    self.refused(lambda: modops.ni_report_guard(args, prefix, set(), [("the target MO2 instance", self.tmp / "mo2")], []),
                                 f"{prefix}_OUTPUT_UNSAFE")
        self.unchanged()
        args = mock.Mock(report=str(self.tmp / "ok.json"))
        modops.ni_report_guard(args, "AUDIT", set(), [("the target MO2 instance", self.tmp / "mo2")], [])
        self.assertTrue(callable(args.write_report))

    def test_the_global_report_of_an_unguarded_command_is_refused_and_a_report_elsewhere_still_works(self):
        with mock.patch.object(modops, "cmd_hardware", lambda args: 0):
            for report in (self.receipt, self.root / self.h8 / "r.json", self.identity / "a.json"):
                code, err = self.cli("--report", str(report), "hardware")
                self.assertEqual(code, 1)
                self.assertIn("PANDORA_REPORT_IN_TOOL_ROOT", err)
            self.unchanged()
            self.assertFalse((self.identity / "a.json").exists() or (self.root / self.h8 / "r.json").exists())
            elsewhere = self.tmp / "out" / "r.json"
            self.assertEqual(self.cli("--report", str(elsewhere), "hardware")[0], 0)
            self.assertEqual(json.loads(elsewhere.read_text())["status"], "PASS")

    def retarget(self, final_parent):
        decoy, link = self.tmp / "decoy", self.tmp / "link"
        decoy.mkdir(exist_ok=True)
        junction(decoy, link)
        self.addCleanup(lambda: os.path.lexists(link) and os.rmdir(link))

        def stub(args):
            os.rmdir(link)
            if final_parent == "marker":
                (decoy / modops.PANDORA_MARKER_NAME).write_bytes(modops.PANDORA_MARKER)
                junction(decoy, link)
            else:
                junction(final_parent, link)
            return 0
        return link / "r.json", stub

    def test_a_report_parent_retargeted_while_the_command_runs_is_refused_at_both_write_sites(self):
        report, stub = self.retarget(self.identity)
        with mock.patch.object(modops, "cmd_hardware", stub):
            code, err = self.cli("--report", str(report), "hardware")
        self.assertEqual(code, 1)
        self.assertIn("PANDORA_REPORT_IN_TOOL_ROOT", err)
        self.unchanged()
        self.assertEqual([p.name for p in self.identity.iterdir() if p.is_file()], ["receipt.json"])
        self.assertFalse(list(self.identity.glob("*.tmp")) or list(self.identity.glob("*.modops-tmp")))
        os.rmdir(self.tmp / "link")
        report, stub = self.retarget(self.identity)

        def guard(args):
            args.write_report = lambda data: modops.plan_write(Path(args.report), modops.plan_json_bytes(data), set())
        with mock.patch.object(modops, "plan_destinations", guard), mock.patch.object(modops, "cmd_plan_new_modlist", stub):
            code, err = self.cli("--report", str(report), "plan-new-modlist", "--candidates", "c", "--request", "r", "--hardware", "h",
                                 "--out", str(self.tmp / "o.json"))
        self.assertEqual(code, 1)
        self.assertIn("PANDORA_REPORT_IN_TOOL_ROOT", err)
        self.unchanged()
        self.assertEqual([p.name for p in self.identity.iterdir() if p.is_file()], ["receipt.json"])

    def test_a_marker_appearing_above_the_report_while_the_command_runs_is_refused(self):
        report, stub = self.retarget("marker")
        with mock.patch.object(modops, "cmd_hardware", stub):
            code, err = self.cli("--report", str(report), "hardware")
        self.assertEqual(code, 1)
        self.assertIn("PANDORA_REPORT_IN_TOOL_ROOT", err)
        self.assertFalse((self.tmp / "decoy" / "r.json").exists())

    def test_ensure_pandora_refuses_its_own_root_as_report_without_running(self):
        with mock.patch.object(modops, "cmd_ensure_pandora", side_effect=AssertionError("must not start")):
            code, err = self.cli("--report", str(self.identity / "x.json"), "ensure-pandora", "--root", str(self.root))
        self.assertEqual(code, 1)
        self.assertIn("PANDORA_REPORT_IN_TOOL_ROOT", err)
        self.unchanged()

    def test_a_root_may_not_be_provisioned_inside_another_root_a_game_or_an_mo2_folder(self):
        for label, marker in (("another tool root", modops.PANDORA_MARKER_NAME), ("a game folder", "SkyrimSE.exe"),
                              ("an MO2 folder", "ModOrganizer.ini")):
            with self.subTest(label):
                host = self.tmp / label.replace(" ", "-")
                host.mkdir()
                (host / marker).write_bytes(modops.PANDORA_MARKER if marker == modops.PANDORA_MARKER_NAME else b"x")
                error = self.refused(lambda: modops.ensure_pandora(host / "inner", min_free_mib=1))
                self.assertTrue(error.code.startswith("PANDORA_OUTPUT_"), error.code)
                self.assertFalse((host / "inner").exists())
        with mock.patch.object(modops, "pd_protected_roots", lambda: [("a protected folder", self.tmp / "protected")]):
            for root in (self.tmp / "protected" / "tool", self.tmp / "protected", self.tmp):
                self.refused(lambda root=root: modops.ensure_pandora(root, min_free_mib=1), "PANDORA_OUTPUT_IN_PROTECTED")

    def test_a_receipt_overwritten_by_other_bytes_is_unknown_never_a_pass(self):
        self.receipt.write_bytes(b'{"schema": "modops.pandora-tool.v1"}\n')
        self.refused(self.check, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")


class RecipeNegativeTests(ProvisionBase):
    def admit(self, case, recipe=None):
        path = self.tmp / "case.zip"
        path.write_bytes(case.zip)
        with CountingFile(path) as fh:
            return modops.pd_zip_open(fh, recipe or case.recipe, [1 << 30], None)

    def refuses(self, case, codes=("PANDORA_ZIP_ADMISSION", "INSTALL_ARCHIVE_UNSAFE")):
        with self.assertRaises(modops.ModopsError) as caught:
            self.admit(case)
        self.assertIn(caught.exception.code, codes)

    def test_the_pinned_synthetic_archive_is_admitted(self):
        view, zf = self.admit(self.case)
        self.assertEqual(len(zf.infolist()), self.recipe["archive"]["entries"])

    def test_unsafe_or_unpinned_names_are_refused(self):
        bad = ["firstperson~1/a.txt", "x/FirstPerson~2/a.txt", "FIRSTP~1/a.txt", "a/../b.txt", "/abs.txt", "a:b.txt", "nul", "x.",
               DRIVE + "/x.txt", "e\u0301.txt", TILDE_DIR + "tkds$4.txt", "Other/" + TILDE_DIR + "tkds$0.txt", "a~1.txt", "a\\b.txt"]
        for name in bad:
            with self.subTest(name):
                files = synthetic_files()
                files[name] = b"x"
                self.refuses(Case(files=files))

    def test_case_duplicates_and_file_folder_clashes_are_refused(self):
        for label, extra in (("case", {"Pandora_Engine/A.txt": b"1", "Pandora_Engine/a.txt": b"2"}),
                             ("clash", {"Pandora_Engine/f": b"1", "Pandora_Engine/f/g": b"2"})):
            with self.subTest(label):
                files = synthetic_files()
                files.update(extra)
                self.refuses(Case(files=files))

    def test_entry_set_and_pin_mismatches_are_refused(self):
        files = synthetic_files()
        extra = Case(files={**files, "Pandora_Engine/mod/extra.txt": b"x"})
        del extra.files["Pandora_Engine/mod/extra.txt"]
        extra.recipe = extra.make_recipe()
        self.refuses(extra)
        missing = Case()
        missing.files["Pandora_Engine/mod/not-in-archive.txt"] = b"x"
        missing.recipe = missing.make_recipe()
        self.refuses(missing)
        pinned = Case()
        for key in ("manifest_sha256", "cd_sha256"):
            recipe = pinned.make_recipe()
            recipe["archive"][key] = "0" * 64
            with self.assertRaises(modops.ModopsError) as caught:
                self.admit(pinned, recipe)
            self.assertIn(caught.exception.code, ("PANDORA_ZIP_ADMISSION", "PANDORA_ARCHIVE_CHANGED"))
        recipe = pinned.make_recipe()
        recipe["archive"]["entries"] += 1
        with self.assertRaises(modops.ModopsError) as caught:
            self.admit(pinned, recipe)
        self.assertEqual(caught.exception.code, "PANDORA_ZIP_ADMISSION")

    def test_encrypted_linked_and_resized_entries_are_refused(self):
        def flag(data, name=b"FNIS.esp"):
            index = 0
            while True:
                index = data.index(b"PK\x01\x02", index)
                if data[index + 46:index + 46 + len(name)] == name:
                    return bytearray(data), index
                index += 4

        def encrypted(data):
            buf, at = flag(data)
            buf[at + 8] |= 1
            return bytes(buf)

        def resized(data):
            buf, at = flag(data)
            buf[at + 24] ^= 1
            return bytes(buf)
        self.refuses(Case(mutate=encrypted))
        self.refuses(Case(attrs={"FNIS.esp": 0o120777 << 16}))
        self.refuses(Case(attrs={"FNIS.esp": (0o100644 << 16) | 0x400}))
        self.refuses(Case(mutate=resized))

    def test_a_wrong_crc_fails_at_extraction_and_a_wrong_archive_hash_before_parsing(self):
        def crc(data):
            index = 0
            while True:
                index = data.index(b"PK\x01\x02", index)
                if data[index + 46:index + 46 + 8] == b"FNIS.esp":
                    buf = bytearray(data)
                    buf[index + 16] ^= 0xFF
                    local = int.from_bytes(data[index + 42:index + 46], "little")
                    buf[local + 14] ^= 0xFF
                    return bytes(buf)
                index += 4
        case = Case(mutate=crc)
        view, zf = self.admit(case)
        stage = self.tmp / "stage"
        stage.mkdir()
        with self.assertRaises(modops.ModopsError) as caught:
            path = self.tmp / "case.zip"
            with CountingFile(path) as fh:
                view, zf = modops.pd_zip_open(fh, case.recipe, [1 << 30], None)
                modops.pd_extract_zip(zf, view, case.recipe, stage, [], {}, [1 << 30], None)
        self.assertEqual(caught.exception.code, "PANDORA_ZIP_MEMBER")
        flipped = bytearray(self.case.zip)
        flipped[100] ^= 1
        given = self.tmp / "flipped.zip"
        given.write_bytes(bytes(flipped))
        self.refused(lambda: self.provision(archive=given), "PANDORA_ARCHIVE_DIGEST", "FAIL")
        (attempt,) = self.attempts()
        self.assertEqual(self.events(attempt), ["BEGIN", "ROLLED_BACK"])


class SmallUnitTests(ProvisionBase):
    def test_materializer_refusals_are_reported_under_the_pandora_prefix_with_their_status(self):
        cases = {"MATERIALIZE_STATE_UNKNOWN": ("PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED"), "AUDIT_LIMIT": ("PANDORA_HASH_BUDGET", "FAIL"),
                 "MATERIALIZE_VERIFY_DEADLINE": ("PANDORA_DEADLINE", "DEFER"), "OTHER_CODE": ("OTHER_CODE", "FAIL")}
        for code, (expected, status) in cases.items():
            with self.subTest(code):
                def raiser(code=code, status=status):
                    raise modops.ModopsError(code, "x", "ROLLBACK_FAILED" if code == "MATERIALIZE_STATE_UNKNOWN" else "FAIL")
                error = self.refused(lambda: modops.pd_call(raiser))
                self.assertEqual((error.code, error.status), (expected, status))

    def test_a_journal_that_would_exceed_its_bound_is_refused_before_the_append(self):
        self.prepare_root()
        folder = self.make_attempt("a00000001", [self.begin("a00000001")])
        journal = folder / "journal.jsonl"
        pins = modops.tm_plain_chain(self.root.parent)
        event = {"event": "RETAINED", "code": "X", "phase": "p", "kept": ["k" * 200] * 64}
        with open(journal, "ab") as fh:
            fh.write(b"\n" * (modops.PANDORA_JOURNAL_LIMIT - journal.stat().st_size - 10))
        size = journal.stat().st_size
        self.refused(lambda: modops.pd_journal_append(journal, event, pins), "PANDORA_JOURNAL_LIMIT")
        self.assertEqual(journal.stat().st_size, size)

    def test_a_ninth_member_in_the_archive_is_refused_by_the_provisioner_end_to_end(self):
        files = synthetic_files()
        files[TILDE_DIR + "tkds$4.txt"] = b"x"
        case = Case(files=files)
        self.body, self.recipe, self.h8 = case.zip, case.recipe, case.recipe["h8"]
        with mock.patch.dict(modops.PANDORA_RECIPES, {RECIPE_ID: case.recipe}):
            self.refused(self.provision, "INSTALL_ARCHIVE_UNSAFE")
        (attempt,) = self.attempts()
        self.assertEqual(self.events(attempt), ["BEGIN", "ROLLED_BACK"])


class RepairOneTests(ProvisionBase):
    """One regression per finding of the first Astra code review; each fails on the code it was written against."""

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run(list(args))
        return code, out.getvalue(), err.getvalue()

    def clock(self):
        now = [0.0]
        patcher = mock.patch.object(modops.time, "monotonic", lambda: now[0])
        patcher.start()
        self.addCleanup(patcher.stop)
        return now

    def test_1_a_missing_ancestor_that_becomes_a_junction_or_a_folder_after_the_preflight_creates_nothing(self):
        decoy = self.tmp / "decoy"
        decoy.mkdir()
        parent = self.tmp / "missing"
        root = parent / "tool"
        for kind in ("junction", "folder"):
            with self.subTest(kind):
                real_space = modops.pd_space

                def space(path, need, reserve):
                    if not os.path.lexists(parent):
                        junction(decoy, parent) if kind == "junction" else parent.mkdir()
                    return real_space(path, need, reserve)
                try:
                    with mock.patch.object(modops, "pd_space", space):
                        error = self.refused(lambda: modops.ensure_pandora(root, min_free_mib=1))
                    self.assertEqual((error.code, error.status), ("PANDORA_STATE_UNKNOWN" if kind == "junction"
                                                                  else "PANDORA_STATE_CHANGED", "ROLLBACK_FAILED"))
                    self.assertEqual(list(decoy.iterdir()), [])
                    self.assertEqual(list(parent.iterdir()), [])
                    self.assertEqual(self.requests, [])
                finally:
                    os.rmdir(parent)

    def test_2_the_report_cannot_replace_the_formal_baseline_or_enter_a_protected_folder(self):
        baseline = self.tmp / "baseline" / "FORMAL-SAVES.json"
        baseline.parent.mkdir()
        baseline.write_bytes(b'{"sentinel": true}\n')
        mo2, saves = self.tmp / "mo2", self.tmp / "docs" / "My Games" / "Skyrim Special Edition"
        game, unregistered = self.tmp / "game" / "Data", self.tmp / "unregistered"
        for folder in (mo2, saves, game, unregistered):
            folder.mkdir(parents=True)
        (self.tmp / "game" / "SkyrimSE.exe").write_bytes(b"x")
        (unregistered / "ModOrganizer.ini").write_bytes(b"x")
        stamp = {p: sha(p.read_bytes()) for p in (baseline,)}
        with mock.patch.object(modops, "FORMAL_BASELINE", baseline), mock.patch.object(modops, "DEFAULT_MO2", str(mo2)), \
                mock.patch.object(modops, "GAME_DATA", str(game)), mock.patch.object(modops, "documents_dir", lambda: self.tmp / "docs"):
            for report in (baseline, baseline.parent / "other.json", mo2 / "r.json", saves / "r.json", game.parent / "r.json",
                           unregistered / "r.json"):
                for extra in ([], ["--execute", "--min-free-mib", "1"]):
                    with self.subTest(report=str(report), extra=extra):
                        code, _, err = self.cli("--report", str(report), "ensure-pandora", "--root", str(self.root), *extra)
                        self.assertEqual(code, 1, err)
                        self.assertRegex(err, "PANDORA_REPORT_IN_PROTECTED|--report must not be inside")
                        self.assertFalse(self.root.exists())
            self.assertEqual({p: sha(p.read_bytes()) for p in (baseline,)}, stamp)
            self.assertEqual(sorted(p.name for p in baseline.parent.iterdir()), ["FORMAL-SAVES.json"])
            ok = self.tmp / "reports" / "r.json"
            code, _, _ = self.cli("--report", str(ok), "ensure-pandora", "--root", str(self.root))
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(ok.read_text("utf-8"))["status"], "SKIPPED")

    def test_2b_the_baseline_file_identity_is_protected_even_under_another_spelling(self):
        baseline = self.tmp / "baseline" / "FORMAL-SAVES.json"
        baseline.parent.mkdir()
        baseline.write_bytes(b'{"sentinel": true}\n')
        alias = self.tmp / "alias"
        junction(baseline.parent, alias)
        self.addCleanup(os.rmdir, alias)
        with mock.patch.object(modops, "FORMAL_BASELINE", baseline):
            code, _, err = self.cli("--report", str(alias / "FORMAL-SAVES.json"), "ensure-pandora", "--root", str(self.root))
        self.assertEqual(code, 1)
        self.assertEqual(baseline.read_bytes(), b'{"sentinel": true}\n')

    def test_3_the_alias_proof_honours_the_verification_deadline_between_its_observations(self):
        self.provision()
        payload = self.root / self.h8
        proof = modops.tm_verify_tree(payload, self.recipe["inventory_map"], [1 << 30], max_entries=512,
                                      member_check=modops.pd_member_check(self.recipe))
        modops.pd_alias_proof(payload, self.recipe, proof["identities"])
        self.refused(lambda: modops.pd_alias_proof(payload, self.recipe, proof["identities"], modops.time.monotonic() - 1),
                     "PANDORA_DEADLINE", "DEFER")

    def test_3a_a_clock_that_expires_inside_the_first_listing_defers_replay_instead_of_committing(self):
        self.provision()
        before = snapshot(self.root)
        now = self.clock()
        real = modops.pd_win.children

        def slow(folder, limit):
            found = real(folder, limit)
            now[0] = 1e9
            return found
        with mock.patch.object(modops.pd_win, "children", slow):
            self.refused(self.check, "PANDORA_DEADLINE", "DEFER")
        now[0] = 0.0
        with mock.patch.object(modops.pd_win, "children", slow):
            self.assertEqual(self.cli("ensure-pandora", "--root", str(self.root))[0], 4)
        now[0] = 0.0
        self.assertEqual(self.check()["state"], "COMMITTED")
        self.assertEqual(snapshot(self.root), before)

    def test_3b_an_expired_run_deadline_stops_before_the_publish_intent(self):
        now = self.clock()
        real = modops.pd_journal_append

        def append(path, event, pins, create_new=False):
            result = real(path, event, pins, create_new)
            if event["event"] == "VERIFIED":
                now[0] = 1e9
            return result
        with mock.patch.object(modops, "pd_journal_append", append):
            self.refused(self.provision, "PANDORA_DEADLINE", "DEFER")
        (attempt,) = self.attempts()
        self.assertEqual(self.events(attempt), ["BEGIN", "STAGED", "VERIFIED", "ROLLED_BACK"])
        self.assertEqual([p.name for p in attempt.iterdir()], ["journal.jsonl"])
        self.assertFalse((self.root / self.h8).exists())
        self.assertFalse((self.root / modops.PANDORA_LOCK_NAME).exists())

    def test_4_an_unguarded_command_checks_every_report_spelling_before_it_runs(self):
        self.prepare_root()
        ran = []
        with mock.patch.object(modops, "cmd_hardware", lambda args: ran.append(args) or 0):
            for spelling in ("\\\\?\\" + str(self.root / "r.json"), "\\\\?\\" + str(self.root / ".state" / "r.json")):
                with self.subTest(spelling):
                    code, _, err = self.cli("--report", spelling, "hardware")
                    self.assertEqual(code, 1)
                    self.assertIn("PANDORA_REPORT_IN_TOOL_ROOT", err)
            self.assertEqual(ran, [])
            self.assertEqual(sorted(p.name for p in self.root.iterdir()), [modops.PANDORA_MARKER_NAME])
            self.assertEqual(self.cli("--report", str(self.tmp / "ok.json"), "hardware")[0], 0)
            self.assertEqual(len(ran), 1)

    def test_5_an_absent_archive_path_is_never_the_report(self):
        absent = self.tmp / "input.json"
        alias_target = self.tmp / "dir"
        alias_target.mkdir()
        alias = self.tmp / "alias"
        junction(alias_target, alias)
        self.addCleanup(os.rmdir, alias)
        cases = [(absent, absent), (absent, Path(str(absent).upper())), (alias_target / "a.json", alias / "a.json")]
        for archive, report in cases:
            for extra in ([], ["--execute", "--min-free-mib", "1"]):
                with self.subTest(archive=str(archive), report=str(report), extra=extra):
                    code, _, err = self.cli("--report", str(report), "ensure-pandora", "--root", str(self.root),
                                            "--archive", str(archive), *extra)
                    self.assertEqual(code, 1, err)
                    self.assertIn("PANDORA_REPORT_UNSAFE", err)
                    self.assertFalse(archive.exists() or report.exists() or self.root.exists())
        self.assertEqual(self.requests, [])

    def test_6_a_journal_event_of_a_non_string_type_is_unknown_state_exit_5(self):
        self.prepare_root()
        for bad in ([], {}, [["x"]], {"a": 1}):
            with self.subTest(bad=bad):
                shutil.rmtree(self.root / ".state", True)
                self.make_attempt("a00000001", [{"event": bad}])
                self.refused(self.check, "PANDORA_STATE_UNKNOWN", "ROLLBACK_FAILED")
                code, _, _ = self.cli("ensure-pandora", "--root", str(self.root))
                self.assertEqual(code, 5)
                code, _, _ = self.cli("ensure-pandora", "--root", str(self.root), "--execute", "--min-free-mib", "1")
                self.assertEqual(code, 5)
        self.assertEqual(self.requests, [])

    def test_7_a_failed_rolled_back_record_is_manual_resolution_exit_5_never_a_retry(self):
        real = modops.pd_journal_append

        def append(path, event, pins, create_new=False):
            if event["event"] == "ROLLED_BACK":
                raise modops.ModopsError("PANDORA_JOURNAL_LIMIT", "injected")
            return real(path, event, pins, create_new)
        defer = modops.ModopsError("ACQUIRE_DEADLINE", "injected", "DEFER")
        with mock.patch.object(modops, "pd_download", side_effect=defer), mock.patch.object(modops, "pd_journal_append", append):
            error = self.refused(self.provision, "PANDORA_RETAINED", "ROLLBACK_FAILED")
        (attempt,) = self.attempts()
        self.assertEqual(self.events(attempt), ["BEGIN"])
        self.assertEqual([p.name for p in attempt.iterdir()], ["journal.jsonl"])
        self.assertFalse((self.root / modops.PANDORA_LOCK_NAME).exists())
        self.refused(self.check, "PANDORA_INTERRUPTED", "ROLLBACK_FAILED")
        shutil.rmtree(self.root)
        with mock.patch.object(modops, "pd_download", side_effect=defer), mock.patch.object(modops, "pd_journal_append", append):
            code, _, _ = self.cli("ensure-pandora", "--root", str(self.root), "--execute", "--min-free-mib", "1")
        self.assertEqual(code, 5)
        shutil.rmtree(self.root)
        with mock.patch.object(modops, "pd_download", side_effect=defer):
            self.assertEqual(self.cli("ensure-pandora", "--root", str(self.root), "--execute", "--min-free-mib", "1")[0], 4)
        self.assertEqual(self.events(self.attempts()[0]), ["BEGIN", "ROLLED_BACK"])

    def test_8_the_retention_rule_is_stated_as_approved(self):
        private_only.require("docs/TOOL-PROVISIONING.md")
        doc = (Path(__file__).resolve().parents[1] / "docs" / "TOOL-PROVISIONING.md").read_text("utf-8")
        for text in (doc, modops.pd_provision.__doc__):
            self.assertNotIn("nothing is verified, moved or deleted again", text)
            self.assertNotIn("On PUBLISH nothing", text)
        self.assertIn("After a failure at or after `PUBLISH`, recovery never verifies, moves or deletes", doc)
        self.assertIn("ownership-checked lock", doc)
        self.assertIn("scheduled success path still renames, verifies and commits after `PUBLISH`", doc)
        self.assertIn("After a failure at or after the", modops.pd_provision.__doc__)


@unittest.skipUnless(WINDOWS, "junction and marker ancestry checks require Windows")
class GenerationRootProtectionTests(unittest.TestCase):
    """An existing generation root (a folder holding the SKYRIM-MODOPS-GENERATION marker) stays protected after the generation commands
    were retired: nothing is written below it, reports included, whatever the command and however the path is spelled. These tests
    moved here from the retired generation tests; the root is a synthetic marker folder because no command creates one any more."""

    GID = "0123456789ab"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.root = self.tmp / "work" / "gen"
        self.gid = self.root / ".state" / self.GID
        self.gid.mkdir(parents=True)
        (self.root / modops.GENERATION_MARKER_NAME).write_bytes(b"synthetic generation marker\n")
        self.context = self.gid / "context.json"
        self.context.write_bytes(b"{}\n")

    def refused(self, call, code):
        with self.assertRaises(modops.ModopsError) as caught:
            call()
        self.assertEqual(caught.exception.code, code, str(caught.exception))

    def cli(self, *args):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = run(list(args))
        return code, err.getvalue()

    def test_the_shared_output_guards_refuse_a_generation_root_and_everything_below_it(self):
        alias = self.tmp / "work" / "alias-root"
        junction(self.root, alias)
        self.addCleanup(lambda: os.path.lexists(alias) and os.rmdir(alias))
        before = snapshot(self.root)
        for out in (self.root / "new", self.root / ".state", self.gid, alias / "new", alias / ".state"):
            with self.subTest(out=str(out)):
                self.refused(lambda out=out: modops.ni_protected_ancestry_guard(
                    dict.fromkeys((*out.parents, *out.resolve().parents)), "TRIAL_LOCALIZATION", "--out-root"), "TRIAL_LOCALIZATION_OUTPUT_UNSAFE")
        for prefix in ("AUDIT", "INSTALL"):
            for report in (self.context, self.root / "r.json", alias / "r.json", self.root / ".state" / "x" / "r.json"):
                with self.subTest(prefix=prefix, report=str(report)):
                    args = mock.Mock(report=str(report))
                    self.refused(lambda: modops.ni_report_guard(args, prefix, set(), [("the target MO2 instance", self.tmp / "mo2")], []),
                                 prefix + "_OUTPUT_UNSAFE")
        self.refused(lambda: modops.ensure_pandora(self.root / "tool2", min_free_mib=1), "PANDORA_OUTPUT_UNSAFE")
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), sorted([modops.GENERATION_MARKER_NAME, ".state"]))

    def test_the_global_report_of_any_command_is_refused_inside_a_generation_root_and_a_report_elsewhere_still_works(self):
        before = snapshot(self.root)
        ran = []
        with mock.patch.object(modops, "cmd_hardware", lambda args: ran.append(1) or 0):
            for report in (self.context, self.root / "r.json", self.gid / "x.json"):
                code, err = self.cli("--report", str(report), "hardware")
                self.assertEqual(code, 1)
                self.assertIn("GENERATION_REPORT_IN_ROOT", err)
            self.assertEqual(ran, [])  # refused before the command started
            self.assertEqual(snapshot(self.root), before)
            elsewhere = self.tmp / "work" / "reports" / "r.json"
            self.assertEqual(self.cli("--report", str(elsewhere), "hardware")[0], 0)
            self.assertEqual(json.loads(elsewhere.read_text())["status"], "PASS")

    def test_a_report_parent_retargeted_into_a_generation_root_while_the_command_runs_is_refused_at_the_write(self):
        decoy, link = self.tmp / "work" / "decoy", self.tmp / "work" / "link"
        decoy.mkdir()
        junction(decoy, link)
        self.addCleanup(lambda: os.path.lexists(link) and os.rmdir(link))

        def stub(args):
            os.rmdir(link)
            junction(self.gid, link)
            return 0
        with mock.patch.object(modops, "cmd_hardware", stub):
            code, err = self.cli("--report", str(link / "r.json"), "hardware")
        self.assertEqual(code, 1)
        self.assertIn("GENERATION_REPORT_IN_ROOT", err)
        self.assertEqual([p.name for p in self.gid.iterdir() if p.is_file()], ["context.json"])

    def test_a_report_below_a_link_inside_a_generation_root_is_refused_by_its_logical_ancestry(self):
        decoy, link = self.tmp / "work" / "decoy3", self.root / "out-link"
        decoy.mkdir()
        junction(decoy, link)
        self.addCleanup(lambda: os.path.lexists(link) and os.rmdir(link))
        with mock.patch.object(modops, "cmd_hardware", lambda args: 0):
            code, err = self.cli("--report", str(link / "r.json"), "hardware")
        self.assertEqual(code, 1)
        self.assertIn("GENERATION_REPORT_IN_ROOT", err)
        self.assertFalse((decoy / "r.json").exists())

    def test_a_marker_appearing_above_the_report_while_the_command_runs_is_refused(self):
        decoy, link = self.tmp / "work" / "decoy2", self.tmp / "work" / "link2"
        decoy.mkdir()
        junction(decoy, link)
        self.addCleanup(lambda: os.path.lexists(link) and os.rmdir(link))

        def stub(args):
            (decoy / modops.GENERATION_MARKER_NAME).write_bytes(b"synthetic generation marker\n")
            return 0
        with mock.patch.object(modops, "cmd_hardware", stub):
            code, err = self.cli("--report", str(link / "r.json"), "hardware")
        self.assertEqual(code, 1)
        self.assertIn("GENERATION_REPORT_IN_ROOT", err)
        self.assertFalse((decoy / "r.json").exists())


class RepairTwoTests(ProvisionBase):
    """One regression per remaining finding of the second Astra code review; each fails on the code it was written against."""

    NAMESPACE_REFUSAL = "cross-namespace aliases cannot be verified, so nothing is written"

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run(list(args))
        return code, out.getvalue(), err.getvalue()

    def namespaces(self, share, flipped=None):
        """Classify every path below share as a UNC share and all others as the local drives, without any network."""
        share = share.resolve()

        def namespace(path):
            resolved = Path(path).resolve()
            if flipped is not None and not flipped[0]:
                return "local", ""
            return (("unc", r"\\host\share") if share == resolved or share in resolved.parents else ("local", ""))
        patcher = mock.patch.object(modops, "_plan_namespace_root", namespace)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_1_an_ancestor_appearing_right_after_the_chain_validation_is_never_adopted(self):
        decoy = self.tmp / "decoy"
        decoy.mkdir()
        parent = self.tmp / "missing"
        root = parent / "tool"
        for kind in ("junction", "folder"):
            with self.subTest(kind):
                armed = []
                real_space, real_chain = modops.pd_space, modops.tm_plain_chain

                def space(path, need, reserve):
                    armed.append(True)
                    return real_space(path, need, reserve)

                def chain(path, stop=None):
                    result = real_chain(path, stop)
                    if armed and path == root.parent and not os.path.lexists(parent):
                        junction(decoy, parent) if kind == "junction" else parent.mkdir()
                    return result
                try:
                    with mock.patch.object(modops, "pd_space", space), mock.patch.object(modops, "tm_plain_chain", chain):
                        self.refused(lambda: modops.ensure_pandora(root, min_free_mib=1), "PANDORA_STATE_CHANGED", "ROLLBACK_FAILED")
                    self.assertTrue(armed)
                    self.assertEqual(list(decoy.iterdir()), [])
                    self.assertEqual(list(parent.iterdir()), [])
                    self.assertEqual(self.requests, [])
                finally:
                    os.rmdir(parent)

    def test_1b_the_stopping_ancestor_must_be_a_pin_with_the_same_identity_and_the_chain_a_prefix(self):
        parent = self.tmp / "missing" / "deeper"
        root = parent / "tool"
        pins = modops.tm_plain_chain(root.parent)
        self.assertEqual(pins[-1][0], self.tmp)
        for label, bad in (("last ancestor unpinned", pins[:-1]), ("another identity", pins[:-1] + [(self.tmp, (0, 1))])):
            with self.subTest(label):
                self.refused(lambda bad=bad: modops.pd_make_parents(root, list(bad)),
                             "PANDORA_IDENTITY_CHANGED" if label == "another identity" else "PANDORA_STATE_CHANGED", "ROLLBACK_FAILED")
                self.assertFalse(parent.parent.exists())
        real = modops.tm_plain_chain
        with mock.patch.object(modops, "tm_plain_chain", lambda path, stop=None: real(path, stop)[1:]):
            self.refused(lambda: modops.pd_make_parents(root, list(pins)), "PANDORA_STATE_CHANGED", "ROLLBACK_FAILED")
        self.assertFalse(parent.parent.exists())
        created = list(pins)
        modops.pd_make_parents(root, created)
        self.assertEqual([p for p, _ in created[len(pins):]], [parent.parent, parent])
        self.assertEqual(created[:len(pins)], pins)
        modops.tm_check_pins(created)
        self.assertFalse(root.exists())

    def test_2_a_report_in_another_namespace_than_the_archive_the_root_or_a_protected_folder_is_refused(self):
        share = self.tmp / "share"
        share.mkdir()
        self.namespaces(share)
        local = self.tmp / "local"
        local.mkdir()
        absent = local / "input.json"
        cases = [(absent, share / "input.json"), (None, share / "r.json"), (absent, share / "sub" / "r.json")]
        for archive, report in cases:
            for extra in ([], ["--execute", "--min-free-mib", "1"]):
                with self.subTest(archive=str(archive), report=str(report), extra=extra):
                    args = ["--report", str(report), "ensure-pandora", "--root", str(self.root), *extra]
                    code, _, err = self.cli(*args, *(["--archive", str(archive)] if archive else []))
                    self.assertEqual(code, 1, err)
                    self.assertIn(self.NAMESPACE_REFUSAL, err)
                    self.assertFalse(report.exists() or absent.exists() or self.root.exists() or (share / "sub").exists())
        self.assertEqual(self.requests, [])
        ok = local / "r.json"
        self.assertEqual(self.cli("--report", str(ok), "ensure-pandora", "--root", str(self.root))[0], 0)
        self.assertEqual(json.loads(ok.read_text("utf-8"))["status"], "SKIPPED")

    def test_2b_an_existing_protected_folder_in_another_namespace_refuses_the_report_and_an_absent_one_does_not(self):
        share = self.tmp / "share"
        (share / "saves").mkdir(parents=True)
        self.namespaces(share)
        report = self.tmp / "reports" / "r.json"
        protected = [("a protected folder", share / "saves")]
        with mock.patch.object(modops, "pd_protected_roots", lambda: protected):
            self.refused(lambda: modops.pd_report_namespace(report, self.root, None), "PLAN_PATH_UNSUPPORTED")
            for extra in ([], ["--execute", "--min-free-mib", "1"]):
                code, _, err = self.cli("--report", str(report), "ensure-pandora", "--root", str(self.root), *extra)
                self.assertEqual(code, 1, err)
                self.assertIn(self.NAMESPACE_REFUSAL, err)
                self.assertFalse(report.exists() or self.root.exists())
        with mock.patch.object(modops, "pd_protected_roots", lambda: [("an absent protected folder", share / "absent")]):
            modops.pd_report_namespace(report, self.root, None)
            self.assertEqual(self.cli("--report", str(report), "ensure-pandora", "--root", str(self.root))[0], 0)
        with mock.patch.object(modops, "pd_protected_roots", lambda: [("a folder that cannot be inspected", share / "saves")]), \
                mock.patch.object(modops, "ni_lookup", lambda path: "unknown"):
            self.refused(lambda: modops.pd_report_namespace(report, self.root, None), "PANDORA_REPORT_UNSAFE")
        with mock.patch.object(modops, "pd_protected_roots", lambda: [("a protected folder", Path("\\\\?\\" + str(share)))]):
            self.refused(lambda: modops.pd_report_namespace(report, self.root, None), "PLAN_PATH_UNSUPPORTED")

    def test_2c_the_namespace_is_qualified_again_right_before_the_report_is_written(self):
        share = self.tmp / "share"
        share.mkdir()
        flipped = [False]
        self.namespaces(share, flipped)
        report = share / "r.json"
        real = modops.cmd_ensure_pandora

        def command(args):
            flipped[0] = True
            return real(args)
        with mock.patch.object(modops, "cmd_ensure_pandora", command):
            code, _, err = self.cli("--report", str(report), "ensure-pandora", "--root", str(self.root))
        self.assertTrue(flipped[0])
        self.assertNotEqual(code, 0)
        self.assertIn(self.NAMESPACE_REFUSAL, err)
        self.assertFalse(report.exists())