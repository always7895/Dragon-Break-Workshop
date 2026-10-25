import contextlib
import hashlib
import io
import json
import ntpath
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import fake_tasklist, make_mo2, modops, run  # noqa: E402

GIB = 1024 ** 3


def profile(vram_gib, ram_gib=32, refresh=60):
    return modops.hardware_profile([{"name": "GPU", "vram_bytes": int(vram_gib * GIB)}], {"width": 2560, "height": 1440, "refresh_hz": refresh},
                                   int(ram_gib * GIB), {"name": "CPU", "logical_cores": 8}, {})


class HardwareTierTests(unittest.TestCase):
    def test_tiers_follow_vram(self):
        self.assertEqual([profile(v)["tier"] for v in (32, 20, 16, 12, 10, 8, 6, 2)],
                         ["ultra", "ultra", "high", "high", "medium", "medium", "low", "low"])

    def test_low_ram_caps_the_tier(self):
        hw = profile(24, ram_gib=12)
        self.assertEqual(hw["tier"], "medium")
        self.assertTrue(hw["notes"])

    def test_frame_cap_follows_refresh(self):
        self.assertEqual([profile(12, refresh=r)["recommended"]["frame_cap"] for r in (240, 144, 120, 75, 60)], [237, 141, 117, 75, 60])

    def test_discrete_gpu_first(self):
        hw = modops.hardware_profile(sorted([{"name": "iGPU", "vram_bytes": GIB // 2}, {"name": "dGPU", "vram_bytes": 16 * GIB}],
                                            key=lambda g: -g["vram_bytes"]), {"refresh_hz": 144}, 32 * GIB, {}, {})
        self.assertEqual((hw["gpu"]["name"], hw["other_gpus"], hw["tier"]), ("dGPU", ["iGPU"], "high"))


class SettingsCheckTests(unittest.TestCase):
    def check(self, mods, apply=False):
        self.tmp = tempfile.TemporaryDirectory()
        hw = Path(self.tmp.name, "hw.json")
        hw.write_text(json.dumps(profile(32, refresh=240)))
        order = "".join(f"+{m}\r\n" for m in mods)
        mo2 = make_mo2(self.tmp.name, mods=mods, profiles={"QA": {"modlist": "# h\r\n" + order}})
        argv = ["--mo2", str(mo2), "settings-check", "--profile", "QA", "--hardware", str(hw)] + (["--apply"] if apply else [])
        data = Path(self.tmp.name, "Data")  # the game's Data folder is the lowest VFS layer; never read the real one
        data.mkdir()
        with fake_tasklist(), mock.patch.object(modops, "GAME_DATA", str(data)):
            code = run(argv)
        return code, mo2

    def tearDown(self):
        self.tmp.cleanup()

    def test_writes_generated_settings_when_owner_has_none(self):
        code, mo2 = self.check({"SSE Display Tweaks": {"SKSE/Plugins/SSEDisplayTweaks.ini": "[Render]\r\nFramerateLimit=144\r\n"}}, apply=True)
        self.assertEqual(code, 0)
        text = (mo2 / "mods" / "ModOps Generated Settings" / "SKSE" / "Plugins" / "SSEDisplayTweaks_Custom.ini").read_text()
        self.assertIn("FramerateLimit=237", text)
        self.assertIn("+ModOps Generated Settings", (mo2 / "profiles" / "QA" / "modlist.txt").read_text())

    def test_never_rewrites_the_owners_custom_ini(self):
        owner = "[Render]\r\nFramerateLimit=165\r\n"
        code, mo2 = self.check({"Owner Display": {"SKSE/Plugins/SSEDisplayTweaks_Custom.ini": owner},
                                "SSE Display Tweaks": {"SKSE/Plugins/SSEDisplayTweaks.ini": "[Render]\r\nFramerateLimit=144\r\n"}}, apply=True)
        self.assertEqual(code, 0)
        self.assertEqual((mo2 / "mods" / "Owner Display" / "SKSE" / "Plugins" / "SSEDisplayTweaks_Custom.ini").read_bytes(), owner.encode())
        self.assertFalse((mo2 / "mods" / "ModOps Generated Settings").exists())


ROOT = "Z" + ":" + "\\"  # a synthetic drive, spelled so that no source line holds a drive-letter path
ACCOUNT = "synthetic-account"
SERIAL = "SYNTHETIC-SERIAL-0001"


def win(*parts):
    return ntpath.join(ROOT, *parts)


def key(path):
    return ntpath.normcase(ntpath.normpath(path))


class FakeProbe:
    """A synthetic PC for collect_inventory. Nothing here reads the real machine; every value is invented example data."""

    def __init__(self, **over):
        self.profile_path = win("Users", ACCOUNT)
        self.adapter_rows = [{"name": "Example GPU A", "vram_bytes": 16 * GIB, "driver_version": "1.2.3.4", "driver_date": "1-2-2026"}]
        self.display_rows = [{"adapter": "Example GPU A", "primary": True, "width": 2560, "height": 1440, "refresh_hz": 144}]
        self.ram = 32 * GIB
        self.cpu_row = {"name": "Example CPU", "logical_cores": 16}
        self.build = "10.0.26100"
        self.game_data = None
        self.steam = []
        self.bethesda = []
        self.folders = {"Downloads": win("Users", ACCOUNT, "Downloads"), "LocalAppData": win("Users", ACCOUNT, "AppData", "Local"),
                        "Profile": self.profile_path}
        self.files, self.dirs, self.unreadable, self.versions = {}, set(), set(), {}
        self.free = 500 * GIB
        self.free_none = set()   # folders whose free space cannot be read
        self.steam_error = self.bethesda_error = False   # the registry source answers "access denied"
        for name, value in over.items():
            setattr(self, name, value)
        if self.folders.get("Downloads"):
            self.dirs.add(key(self.folders["Downloads"]))

    def install_steam(self, library, installdir="Skyrim Special Edition", version="1.6.1170.0"):
        root = win(library, "steamapps", "common", installdir)
        self.files[key(win(library, "steamapps", "appmanifest_489830.acf"))] = '"AppState"\n{\n\t"installdir"\t\t"%s"\n}\n' % installdir
        self.files[key(ntpath.join(root, "SkyrimSE.exe"))] = ""
        self.dirs.add(key(ntpath.join(root, "Data")))
        self.versions[key(ntpath.join(root, "SkyrimSE.exe"))] = version
        return root

    def _check(self, path):
        probe = key(path)
        while True:
            if probe in self.unreadable:
                raise PermissionError(path)
            parent = ntpath.dirname(probe)
            if parent == probe:
                return
            probe = parent

    def adapters(self):
        return self.adapter_rows

    def displays(self):
        return self.display_rows

    def ram_bytes(self):
        return self.ram

    def cpu(self):
        return self.cpu_row

    def os_build(self):
        return self.build

    def game_data_setting(self):
        return self.game_data

    def steam_roots(self):
        if self.steam_error:
            raise PermissionError("registry")
        return self.steam

    def bethesda_roots(self):
        if self.bethesda_error:
            raise PermissionError("registry")
        return self.bethesda

    def known_folder(self, name):
        return self.folders.get(name)

    def profile(self):
        return self.profile_path

    def is_file(self, path):
        self._check(path)
        return key(path) in self.files

    def is_dir(self, path):
        self._check(path)
        return key(path) in self.dirs

    def read_text(self, path):
        self._check(path)
        return self.files.get(key(path))

    def file_version(self, path):
        return self.versions.get(key(path))

    def free_bytes(self, path):
        return None if key(path) in self.free_none else self.free


def complete_probe(**over):
    probe = FakeProbe(**over)
    probe.steam = [win("Steam")]
    probe.install_steam("Steam")
    return probe


def inventory(probe=None, pin_ms=None):
    return modops.build_inventory(modops.collect_inventory(probe or complete_probe()), pin_ms)


def on_adapter(adapter="Example GPU A", **over):
    return [{"adapter": adapter, "primary": True, "width": 2560, "height": 1440, "refresh_hz": 144} | over]


class InventoryTests(unittest.TestCase):
    def test_inventory_records_visible_gpus_and_primary_display(self):
        probe = complete_probe(adapter_rows=[{"name": "Example iGPU", "vram_bytes": GIB // 2, "driver_version": "9.9", "driver_date": "1-1-2025"},
                                             {"name": "Example GPU A", "vram_bytes": 16 * GIB, "driver_version": "1.2.3.4", "driver_date": "1-2-2026"}],
                               display_rows=[{"adapter": "Example iGPU", "primary": False, "width": 1920, "height": 1080, "refresh_hz": 60},
                                             {"adapter": "Example GPU A", "primary": True, "width": 2560, "height": 1440, "refresh_hz": 144}])
        inv = inventory(probe)
        self.assertEqual(inv["schema"], modops.INVENTORY_SCHEMA)
        self.assertEqual([(g["name"], g["vram_bytes"]) for g in inv["gpus"]], [("Example GPU A", 16 * GIB), ("Example iGPU", GIB // 2)])
        self.assertEqual(inv["primary_gpu"]["state"], "RESOLVED")
        self.assertEqual((inv["primary_gpu"]["name"], inv["primary_gpu"]["vram_bytes"], inv["primary_gpu"]["driver_version"]), ("Example GPU A", 16 * GIB, "1.2.3.4"))
        self.assertEqual([(d["adapter"], d["primary"], d["refresh_hz"]) for d in inv["displays"]], [("Example GPU A", True, 144), ("Example iGPU", False, 60)])
        self.assertEqual({k: inv["primary_display"][k] for k in ("state", "width", "height", "refresh_hz")}, {"state": "RESOLVED", "width": 2560, "height": 1440, "refresh_hz": 144})
        self.assertEqual((inv["tier"]["value"], inv["game"]["state"], inv["game"]["build"]), ("high", "FOUND", "1.6.1170.0"))
        self.assertEqual((inv["status"], inv["unknown"], inv["handoffs"]), ("COMPLETE", [], []))
        # the order in which the system lists adapters and displays changes nothing
        shuffled = complete_probe(adapter_rows=probe.adapter_rows[::-1], display_rows=probe.display_rows[::-1])
        self.assertEqual(json.dumps(inventory(shuffled), sort_keys=True), json.dumps(inv, sort_keys=True))

    def test_missing_measurement_is_unknown_not_zero(self):
        gpu = {"name": "Example GPU A", "driver_version": "1"}
        cases = {"vram missing": ({"adapter_rows": [gpu]}, "GPU_VRAM_UNKNOWN"),
                 "vram zero": ({"adapter_rows": [gpu | {"vram_bytes": 0}]}, "GPU_VRAM_UNKNOWN"),
                 "vram negative": ({"adapter_rows": [gpu | {"vram_bytes": -1}]}, "GPU_VRAM_UNKNOWN"),
                 "vram a bool": ({"adapter_rows": [gpu | {"vram_bytes": True}]}, "GPU_VRAM_UNKNOWN"),
                 "ram zero": ({"ram": 0}, "RAM_UNKNOWN"), "ram missing": ({"ram": None}, "RAM_UNKNOWN"),
                 "refresh zero": ({"display_rows": on_adapter(refresh_hz=0)}, "DISPLAY_REFRESH_UNKNOWN"),
                 "refresh one (hardware default)": ({"display_rows": on_adapter(refresh_hz=1)}, "DISPLAY_REFRESH_UNKNOWN"),
                 "refresh implausible": ({"display_rows": on_adapter(refresh_hz=5000)}, "DISPLAY_REFRESH_UNKNOWN"),
                 "refresh a string": ({"display_rows": on_adapter(refresh_hz="144")}, "DISPLAY_REFRESH_UNKNOWN"),
                 "refresh a float": ({"display_rows": on_adapter(refresh_hz=144.0)}, "DISPLAY_REFRESH_UNKNOWN"),
                 "resolution missing": ({"display_rows": on_adapter(width=None)}, "DISPLAY_RESOLUTION_UNKNOWN"),
                 "cpu missing": ({"cpu_row": {"name": None, "logical_cores": None}}, "CPU_UNKNOWN"),
                 "driver missing": ({"adapter_rows": [{"name": "Example GPU A", "vram_bytes": 16 * GIB}]}, "GPU_DRIVER_UNKNOWN")}
        for label, (over, code) in cases.items():
            with self.subTest(label):
                inv = inventory(complete_probe(**over))
                self.assertIn(code, inv["unknown"])
                self.assertEqual(inv["status"], "INCOMPLETE")
                self.assertFalse(inv["fingerprint"]["complete"])
                self.assertIsNone(inv["fingerprint"]["sha256"])      # no digest of a partly unknown machine
                self.assertIsNone(modops.machine_plan_binding(inv))  # and nothing a plan could bind to
                text = json.dumps(inv)
                for zero in ('"vram_bytes": 0', '"ram_bytes": 0', '"refresh_hz": 0'):
                    self.assertNotIn(zero, text)
                if code in ("GPU_VRAM_UNKNOWN", "RAM_UNKNOWN"):
                    self.assertEqual(inv["tier"]["value"], "UNKNOWN")
                    self.assertEqual(inv["objective"]["status"], "UNKNOWN")
                if code == "DISPLAY_REFRESH_UNKNOWN":
                    self.assertIsNone(inv["primary_display"]["refresh_hz"])
                    self.assertIsNone(inv["objective"]["frame_budget_ms"])
        # no storage reading at all is unknown too, not 0
        probe = complete_probe()
        probe.free_bytes = lambda path: None
        inv = inventory(probe)
        self.assertIn("STORAGE_UNKNOWN", inv["unknown"])
        self.assertIsNone(inv["storage"]["free_bytes_min"])
        self.assertEqual(inv["objective"]["status"], "UNKNOWN")

    def test_primary_gpu_ambiguity_blocks_tier(self):
        big = {"name": "Example GPU A", "vram_bytes": 16 * GIB, "driver_version": "1"}
        small = {"name": "Example iGPU", "vram_bytes": GIB, "driver_version": "2"}
        cases = {"the display runs on the smaller adapter": ([big, small], on_adapter("Example iGPU"), "PRIMARY_GPU_AMBIGUOUS"),
                 "another adapter has an unknown size": ([big, {"name": "Example iGPU", "driver_version": "2"}], on_adapter(), "PRIMARY_GPU_AMBIGUOUS"),
                 "an adapter without a name": ([big, {"vram_bytes": 32 * GIB}], on_adapter(), "PRIMARY_GPU_AMBIGUOUS"),
                 "one name, two different adapters": ([big, big | {"vram_bytes": 24 * GIB}], on_adapter(), "PRIMARY_GPU_AMBIGUOUS"),
                 "the display's adapter is not installed": ([small], on_adapter(), "PRIMARY_GPU_NOT_FOUND"),
                 "a nameless adapter drives a nameless display": ([{"vram_bytes": 16 * GIB, "driver_version": "1"}], on_adapter(None), "PRIMARY_GPU_NOT_FOUND"),
                 "no primary display": ([big], on_adapter(primary=False), "PRIMARY_GPU_UNRESOLVED"),
                 "two primary displays": ([big], on_adapter() * 2, "PRIMARY_DISPLAY_AMBIGUOUS")}
        for label, (adapters, displays, code) in cases.items():
            with self.subTest(label):
                inv = inventory(complete_probe(adapter_rows=adapters, display_rows=displays))
                self.assertIn(code, inv["unknown"])
                self.assertEqual((inv["primary_gpu"]["state"], inv["primary_gpu"]["name"], inv["tier"]["value"]), ("UNKNOWN", None, "UNKNOWN"))
                self.assertEqual(inv["objective"]["status"], "UNKNOWN")
                self.assertIsNone(inv["fingerprint"]["sha256"])
        # controls: identical cards are one adapter, and the display on the larger adapter is not ambiguous
        twins = inventory(complete_probe(adapter_rows=[big, dict(big)]))
        self.assertEqual((twins["primary_gpu"]["state"], twins["gpus"][0]["count"], twins["tier"]["value"]), ("RESOLVED", 2, "high"))
        mixed = inventory(complete_probe(adapter_rows=[small, big], display_rows=on_adapter()))
        self.assertEqual((mixed["primary_gpu"]["name"], mixed["tier"]["value"]), ("Example GPU A", "high"))

    def test_vram_and_ram_tier_boundaries_are_deterministic(self):
        # (VRAM bytes, RAM bytes, tier): the floors 20, 12 and 8 GiB are inclusive, and RAM under 16 GiB caps ultra and high at medium
        table = [(20 * GIB, 32 * GIB, "ultra"), (20 * GIB - 1, 32 * GIB, "high"), (12 * GIB, 32 * GIB, "high"), (12 * GIB - 1, 32 * GIB, "medium"),
                 (8 * GIB, 32 * GIB, "medium"), (8 * GIB - 1, 32 * GIB, "low"), (1, 32 * GIB, "low"),
                 (24 * GIB, 16 * GIB, "ultra"), (24 * GIB, 16 * GIB - 1, "medium"), (12 * GIB, 16 * GIB - 1, "medium"), (8 * GIB - 1, 16 * GIB - 1, "low")]
        for vram, ram, tier in table:
            with self.subTest(vram=vram, ram=ram):
                adapters = [{"name": "Example GPU A", "vram_bytes": vram, "driver_version": "1"}]
                results = [inventory(complete_probe(adapter_rows=adapters, ram=ram)) for _ in range(3)]
                self.assertEqual({r["tier"]["value"] for r in results}, {tier})
                self.assertEqual(len({json.dumps(r, sort_keys=True) for r in results}), 1)
                direct = modops.hardware_profile([{"name": "Example GPU A", "vram_bytes": vram}], {}, ram, {}, {})
                self.assertEqual(results[0]["tier"], {"value": direct["tier"], "notes": direct["notes"]})  # the one tier rule, not a second copy
                self.assertEqual(results[0]["objective"]["tier"], tier)

    def test_fingerprint_contains_no_serial_or_account_data(self):
        clean = inventory()
        gpu = {"name": "Example GPU A", "vram_bytes": 16 * GIB, "driver_version": "1.2.3.4", "driver_date": "1-2-2026"}
        probe = complete_probe(adapter_rows=[gpu | {"serial_number": SERIAL, "pnp_device_id": "PCI-" + SERIAL}],
                               display_rows=on_adapter(monitor_serial=SERIAL, device_name="monitor-of-" + ACCOUNT),
                               cpu_row={"name": "Example CPU", "logical_cores": 16, "processor_id": SERIAL, "owner": ACCOUNT})
        raw = modops.collect_inventory(probe)
        raw.update({"hostname": "host-of-" + ACCOUNT, "machine_guid": SERIAL, "user": ACCOUNT})
        inv = modops.build_inventory(raw)
        text = json.dumps(inv)
        for secret in (SERIAL, ACCOUNT, "monitor-of", "host-of", "PCI-"):
            self.assertNotIn(secret, text)
        self.assertEqual(inv["fingerprint"], clean["fingerprint"])  # none of those fields takes part
        self.assertEqual(inv["objective"], clean["objective"])
        names = " ".join(modops.FINGERPRINT_FIELDS)
        for word in ("serial", "account", "user", "host", "guid", "path", "mac"):
            self.assertNotIn(word, names)
        self.assertEqual(clean["fingerprint"]["fields"], list(modops.FINGERPRINT_FIELDS))
        material = {name: 1 for name in modops.FINGERPRINT_FIELDS}  # and the digest itself takes only those fields, whatever it is handed
        self.assertEqual(modops.machine_fingerprint(material | {"serial_number": SERIAL, "account": ACCOUNT}), modops.machine_fingerprint(material))
        # fields outside the list leave the digest alone; fields inside it change it
        self.assertEqual(inventory(complete_probe(adapter_rows=[gpu | {"driver_date": "9-9-2030"}], build="10.0.99999"))["fingerprint"], clean["fingerprint"])
        for over in ({"adapter_rows": [gpu | {"driver_version": "1.2.3.5"}]}, {"ram": 64 * GIB}, {"cpu_row": {"name": "Other CPU", "logical_cores": 16}},
                     {"display_rows": on_adapter(width=3840, height=2160)}, {"display_rows": on_adapter(refresh_hz=240)}):
            self.assertNotEqual(inventory(complete_probe(**over))["fingerprint"]["sha256"], clean["fingerprint"]["sha256"])
        # a path under the profile or another account's Users folder never appears with its account name
        self.assertEqual({p["role"]: p["path"] for p in clean["paths"]}["downloads"], "%USERPROFILE%\\Downloads")
        self.assertEqual({p["role"]: p["path"] for p in clean["paths"]}["tools"], "%USERPROFILE%\\AppData\\Local\\SkyrimModOps\\tools")
        self.assertEqual({p["role"]: p["path"] for p in clean["paths"]}["game"], win("Steam", "steamapps", "common", "Skyrim Special Edition"))
        profile_path = probe.profile_path
        self.assertEqual(modops.redact_path(win("Users", ACCOUNT, "Downloads"), profile_path), "%USERPROFILE%\\Downloads")
        self.assertEqual(modops.redact_path(win("Users", ACCOUNT, "AppData", "Local", "SkyrimModOps", "tools"), profile_path), "%USERPROFILE%\\AppData\\Local\\SkyrimModOps\\tools")
        self.assertEqual(modops.redact_path(win("Users", ACCOUNT, "Documents", "My Games"), profile_path), "%USERPROFILE%\\*\\*")
        self.assertEqual(modops.redact_path(win("Users", ACCOUNT), profile_path), "%USERPROFILE%")
        self.assertEqual(modops.redact_path(win("Users", "someone-else", "Documents", "My Games"), profile_path), win("Users", "%USER%", "*", "*"))
        self.assertEqual(modops.redact_path(win("Users", "someone-else", "Downloads"), None), win("Users", "%USER%", "Downloads"))
        self.assertEqual(modops.redact_path(win("Games", "Skyrim"), profile_path), win("*", "*"))
        self.assertEqual(modops.redact_path(win("users", ACCOUNT.upper(), "Downloads").lower(), profile_path), "%USERPROFILE%\\downloads")

    def test_unreadable_path_is_not_guessed(self):
        game = win("Steam", "steamapps", "common", "Skyrim Special Edition")
        # an unreadable configured Data folder is reported, never replaced by what Steam would give
        probe = complete_probe(game_data=ntpath.join(win("Elsewhere", "Skyrim"), "Data"), unreadable={key(win("Elsewhere"))})
        inv = inventory(probe)
        self.assertEqual((inv["game"]["state"], inv["game"]["build"]), ("UNREADABLE", None))
        record = next(p for p in inv["paths"] if p["role"] == "game")
        self.assertEqual((record["state"], record["path"], record["path_sha256"], record["reason"]), ("UNREADABLE", None, None, "CONFIGURED_PATH_UNREADABLE"))
        self.assertEqual([h["code"] for h in inv["handoffs"]], ["PATH_UNREADABLE"])
        self.assertEqual(inv["status"], "INCOMPLETE")
        # a Steam root that cannot be read leaves the answer unknown even though Bethesda's key names a good install
        probe = FakeProbe(steam=[win("Steam")], bethesda=[game], unreadable={key(win("Steam", "steamapps"))})
        probe.files[key(ntpath.join(game, "SkyrimSE.exe"))] = ""
        record = modops.discover_game(probe)
        self.assertEqual((record["state"], record["path"], record["reason"]), ("UNREADABLE", None, "SOURCE_UNREADABLE"))
        # a candidate that cannot be inspected is not skipped
        probe = FakeProbe(bethesda=[game], unreadable={key(game)})
        self.assertEqual(modops.discover_game(probe)["state"], "UNREADABLE")
        # a manifest that names no usable folder is not guessed either
        probe = complete_probe()
        probe.files[key(win("Steam", "steamapps", "appmanifest_489830.acf"))] = '"installdir" "..\\\\Other"'
        self.assertEqual(modops.discover_game(probe)["state"], "UNREADABLE")
        # an unreadable Downloads folder: state UNREADABLE with an exact handoff, no other folder substituted
        inv = inventory(complete_probe(unreadable={key(win("Users", ACCOUNT, "Downloads"))}))
        self.assertEqual([(h["role"], h["code"]) for h in inv["handoffs"]], [("downloads", "PATH_UNREADABLE")])
        # absent, ambiguous, invalid: each a handoff that lists what was checked, none a guess
        self.assertEqual({h["role"]: h["code"] for h in inventory(FakeProbe())["handoffs"]}, {"game": "PATH_ABSENT"})
        absent = inventory(FakeProbe(folders={}))
        self.assertEqual({h["role"]: h["code"] for h in absent["handoffs"]}, {"game": "PATH_ABSENT", "downloads": "PATH_ABSENT"})
        handoff = next(h for h in absent["handoffs"] if h["role"] == "game")
        self.assertEqual((handoff["reason"], handoff["path"], handoff["needs"]), ("NO_INSTALL_FOUND", None, "the game folder that holds SkyrimSE.exe"))
        self.assertIn("MODOPS_GAME_DATA", handoff["action"])
        other = win("GOG", "Skyrim")
        probe = complete_probe(bethesda=[other])
        probe.files[key(ntpath.join(other, "SkyrimSE.exe"))] = ""
        record = modops.discover_game(probe)
        self.assertEqual((record["state"], record["path"], record["reason"], record["source"]), ("AMBIGUOUS", None, "SEVERAL_INSTALLS", "bethesda+steam"))
        self.assertEqual(modops.discover_game(complete_probe(game_data=win("Skyrim", "Elsewhere")))["reason"], "CONFIGURED_PATH_INVALID")  # not a Data folder: no fall back to Steam
        self.assertEqual(modops.discover_game(complete_probe(game_data=ntpath.join(win("Empty"), "Data")))["reason"], "CONFIGURED_PATH_HAS_NO_GAME")
        self.assertEqual(modops.discover_folder(FakeProbe(folders={}), "downloads", "Downloads", (), True)["reason"], "KNOWN_FOLDER_UNRESOLVED")
        # the same install named by Steam and by Bethesda's key is one install; the evidence keeps no account name
        record = modops.discover_game(complete_probe(bethesda=[game.upper()]))
        self.assertEqual((record["state"], record["source"]), ("FOUND", "bethesda+steam"))
        self.assertNotIn(ACCOUNT, json.dumps(inventory(complete_probe())))

    def test_evidence_never_carries_a_personal_path_component(self):
        person, leaf, unc = "synthetic-person", "synthetic-leaf-name", chr(92) * 2 + "synthetic-host" + chr(92) + "synthetic-share"
        # a custom profile root, a redirected Downloads folder, a personal Steam library and a sensitive game folder name
        probe = FakeProbe(profile_path=win("Home", ACCOUNT), steam=[win("Steam")],
                          folders={"Downloads": win("Personal", person, "Downloads"), "LocalAppData": win("Home", ACCOUNT, "AppData", "Local"),
                                   "Profile": win("Home", ACCOUNT)})
        probe.files[key(win("Steam", "steamapps", "libraryfolders.vdf"))] = '"libraryfolders" { "1" { "path" "%s" } }' % win("Personal", person, "Steam Library").replace("\\", "\\\\")
        root = probe.install_steam(ntpath.join("Personal", person, "Steam Library"), installdir="Skyrim Special Edition")
        inv = inventory(probe)
        shown = {p["role"]: p for p in inv["paths"]}
        self.assertEqual(shown["game"]["path"], win("*", "*", "*", "steamapps", "common", "Skyrim Special Edition"))
        self.assertEqual(shown["game"]["path_sha256"], modops.path_digest(root))   # identity by digest, never by text
        self.assertEqual(shown["downloads"]["path"], win("*", "*", "Downloads"))
        self.assertEqual(shown["tools"]["path"], "%USERPROFILE%\\AppData\\Local\\SkyrimModOps\\tools")
        text = json.dumps(inv)
        for name in (person, ACCOUNT, "Personal", "Home", "Steam Library"):
            self.assertNotIn(name, text)
        # a sensitive leaf name of a configured game folder, and a redirected network folder
        leafy = FakeProbe(game_data=ntpath.join(win("Games", leaf), "Data"), folders={"Downloads": ntpath.join(unc, "Downloads")})
        leafy.files[key(ntpath.join(win("Games", leaf), "SkyrimSE.exe"))] = ""
        leafy.dirs.update({key(ntpath.join(win("Games", leaf), "Data")), key(ntpath.join(unc, "Downloads"))})
        inv = inventory(leafy)
        shown = {p["role"]: p for p in inv["paths"]}
        self.assertEqual((shown["game"]["state"], shown["game"]["path"]), ("FOUND", win("*", "*")))
        self.assertEqual(shown["downloads"]["path"], chr(92) * 2 + "*" + chr(92) + "*" + chr(92) + "Downloads")
        self.assertEqual([c["path"] for c in shown["game"]["checked"]], [win("*", "*")])
        text = json.dumps(inv)
        for name in (leaf, "synthetic-host", "synthetic-share", "Games"):
            self.assertNotIn(name, text)
        # the refused-path handoff and the checked rows follow the same rule
        absent = inventory(FakeProbe(steam=[win("Steam")], bethesda=[win("Personal", person, "Games")], folders={}))
        self.assertNotIn(person, json.dumps(absent))

    def test_an_unreadable_registry_source_is_not_an_absent_one(self):
        # the Steam source names an install, the Bethesda key cannot be read: the answer is unknown, not the one install
        denied = complete_probe(bethesda_error=True)
        record = modops.discover_game(denied)
        self.assertEqual((record["state"], record["path"], record["reason"]), ("UNREADABLE", None, "SOURCE_UNREADABLE"))
        self.assertIn({"source": "registry:bethesda", "path": None, "result": "UNREADABLE"}, record["checked"])
        inv = inventory(denied)
        self.assertEqual([(h["role"], h["code"]) for h in inv["handoffs"]], [("game", "PATH_UNREADABLE")])
        self.assertIn({"source": "registry:bethesda", "path": None, "result": "UNREADABLE"}, inv["handoffs"][0]["checked"])
        self.assertEqual(inv["game"], {"state": "UNREADABLE", "build": None})
        # the same for the Steam key, and for both
        steam_denied = FakeProbe(steam_error=True, bethesda=[win("Steam", "steamapps", "common", "Skyrim Special Edition")])
        steam_denied.files[key(win("Steam", "steamapps", "common", "Skyrim Special Edition", "SkyrimSE.exe"))] = ""
        record = modops.discover_game(steam_denied)
        self.assertEqual((record["state"], record["path"]), ("UNREADABLE", None))
        self.assertIn({"source": "registry:steam", "path": None, "result": "UNREADABLE"}, record["checked"])
        # controls: a key that is merely absent is no failure
        self.assertEqual(modops.discover_game(complete_probe())["state"], "FOUND")
        self.assertEqual(modops.discover_game(FakeProbe())["state"], "ABSENT")

    def test_a_malformed_registry_or_library_path_is_a_failure_not_an_absent_source(self):
        install = win("Steam", "steamapps", "common", "Skyrim Special Edition")
        bs, device = chr(92), chr(92) * 2 + "?" + chr(92) + "C:" + chr(92) + "x"
        malformed = ["relative-install", bs + "rooted-without-drive", "C:", "Z:relative", device, "Z:" + bs + "bad|name", "Z:" + bs + "trailing.", "Z:" + bs + "star*", 5]
        for bad in malformed:
            with self.subTest(source="steam", value=bad):
                probe = FakeProbe(steam=[bad], bethesda=[install])   # the other source names a valid install
                probe.files[key(ntpath.join(install, "SkyrimSE.exe"))] = ""
                record = modops.discover_game(probe)
                self.assertEqual((record["state"], record["path"], record["reason"]), ("UNREADABLE", None, "SOURCE_UNREADABLE"))
                self.assertIn({"source": "registry:steam", "path": None, "result": "MALFORMED"}, record["checked"])
                inv = inventory(probe)
                self.assertEqual([(h["role"], h["code"]) for h in inv["handoffs"]], [("game", "PATH_UNREADABLE")])
                if isinstance(bad, str) and len(bad) >= 8:
                    self.assertNotIn(json.dumps(bad)[1:-1], json.dumps(inv))   # the malformed text itself is not echoed
            with self.subTest(source="bethesda", value=bad):
                probe = complete_probe(bethesda=[bad])   # Steam names the valid install
                record = modops.discover_game(probe)
                self.assertEqual((record["state"], record["path"]), ("UNREADABLE", None))
                self.assertIn({"source": "registry:bethesda", "path": None, "result": "MALFORMED"}, record["checked"])
                self.assertEqual([(h["role"], h["code"]) for h in inventory(probe)["handoffs"]], [("game", "PATH_UNREADABLE")])
        # controls: an empty value names nothing, a valid value is used, forward slashes are valid
        slashed = "c:" + "/program files/steam"
        self.assertEqual(modops.split_path_strings(["", "  ", win("Steam"), slashed]), ([win("Steam"), slashed], 0))
        self.assertEqual(modops.discover_game(complete_probe(bethesda=[""]))["state"], "FOUND")
        self.assertEqual(modops.discover_game(FakeProbe(steam=[""], bethesda=[]))["state"], "ABSENT")
        # a value with leading or trailing whitespace is malformed as written, not tidied
        for bad in (win("Steam") + " ", " " + win("Steam"), win("Steam") + chr(9)):
            self.assertEqual(modops.split_path_strings([bad]), ([], 1), repr(bad))

    def test_a_complete_share_root_is_absolute_with_or_without_a_trailing_separator(self):
        bs = chr(92)
        server, share = bs * 2 + "server", bs + "share"
        valid = [server + share, server + share + bs, "//server/share", "//server/share/", server + share + bs + "sub", win(""), win("Steam")]
        self.assertEqual(modops.split_path_strings(valid), (valid, 0))
        # an incomplete share, a drive alone, a rooted path without a drive and the device namespaces stay malformed
        for bad in ("C:", server, server + bs, bs * 3 + "share", "//server", "//", bs * 2, "Z:relative", bs + "rooted",
                    bs * 2 + "?" + bs + "C:" + bs + "x", bs * 2 + "?" + bs + "UNC" + bs + "server" + bs + "share", bs * 2 + "." + bs + "x", bs * 2 + "?" + bs):
            self.assertEqual(modops.split_path_strings([bad]), ([], 1), repr(bad))
        self.assertEqual(modops.split_path_strings([server + share, "C:", "", "  "]), ([server + share], 1))
        # through discovery: a share root without the separator is a candidate (no executable there, so Steam's install is the one), an incomplete one is a failure
        record = modops.discover_game(complete_probe(bethesda=[server + share]))
        self.assertEqual((record["state"], record["source"]), ("FOUND", "steam"))
        self.assertIn({"source": "bethesda", "path": server + share, "result": "NO_EXE"}, record["checked"])
        self.assertNotIn({"source": "registry:bethesda", "path": None, "result": "MALFORMED"}, record["checked"])
        record = modops.discover_game(complete_probe(bethesda=[server]))
        self.assertEqual(record["state"], "UNREADABLE")
        self.assertIn({"source": "registry:bethesda", "path": None, "result": "MALFORMED"}, record["checked"])

    def test_steam_libraries_and_game_build(self):
        probe = FakeProbe(steam=[win("Steam")])
        vdf = '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n\t"1"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n}\n' % (
            win("Steam").replace("\\", "\\\\"), win("Library Two").replace("\\", "\\\\"))
        probe.files[key(win("Steam", "steamapps", "libraryfolders.vdf"))] = vdf
        root = probe.install_steam("Library Two", installdir="Skyrim Special Edition")
        inv = inventory(probe)
        game = next(p for p in inv["paths"] if p["role"] == "game")
        self.assertEqual((game["state"], game["path"], game["source"]), ("FOUND", win("*", "steamapps", "common", "Skyrim Special Edition"), "steam"))
        self.assertEqual(modops.discover_game(probe)["path"], root)   # the exact path stays in memory for the command's own use
        self.assertEqual(game["path_sha256"], modops.path_digest(root))
        self.assertEqual((inv["game"]["state"], inv["game"]["build"]), ("FOUND", "1.6.1170.0"))
        # the registry names the Steam folder twice (another case, forward slashes): each library is checked and listed once
        twice = FakeProbe(steam=[win("Steam"), win("Steam").upper().replace("\\", "/") + "/"])
        twice.install_steam("Library Two")
        twice.files[key(win("Steam", "steamapps", "libraryfolders.vdf"))] = vdf
        record = modops.discover_game(twice)
        self.assertEqual((record["state"], record["source"]), ("FOUND", "steam"))
        self.assertEqual(sorted(c["result"] for c in record["checked"]), ["FOUND", "NO_MANIFEST"])
        # the exe is there but its version cannot be read: the build is unknown, not guessed from the folder name
        probe.versions.clear()
        inv = inventory(probe)
        self.assertEqual((inv["game"]["state"], inv["game"]["build"]), ("FOUND", None))
        self.assertIn("GAME_BUILD_UNKNOWN", inv["unknown"])
        # a configured Data folder wins alone, and a library without the game is recorded as checked
        configured = FakeProbe(steam=[win("Steam")], game_data=ntpath.join(root, "Data"))
        configured.install_steam("Library Two")
        record = modops.discover_game(configured)
        self.assertEqual((record["state"], record["source"], record["path"]), ("FOUND", "configured", root))
        self.assertEqual(modops.discover_game(FakeProbe(steam=[win("Steam")]))["checked"], [{"source": "steam", "path": win("Steam"), "result": "NO_MANIFEST"}])

    def test_inventory_is_refused_when_malformed(self):
        with self.assertRaises(modops.ModopsError) as cm:
            modops.build_inventory([])
        self.assertEqual(cm.exception.code, "INVENTORY_INVALID")
        raw = modops.collect_inventory(complete_probe())
        raw["paths"][0]["state"] = "GUESSED"
        with self.assertRaises(modops.ModopsError) as cm:
            modops.build_inventory(raw)
        self.assertEqual(cm.exception.code, "INVENTORY_INVALID")
        # garbage rows are unknown values, never exceptions or zeros
        inv = modops.build_inventory({"adapters": "x", "displays": [1, None], "cpu": 5, "ram_bytes": "32", "paths": []})
        self.assertEqual((inv["status"], inv["tier"]["value"], inv["objective"]["status"]), ("INCOMPLETE", "UNKNOWN", "UNKNOWN"))


@unittest.skipUnless(sys.platform == "win32", "winreg is Windows only")
class RegistryReaderTests(unittest.TestCase):
    """registry_text and the probe's two registry sources with winreg replaced: an absent key or value names nothing, an unreadable or
    malformed one is a failure the discovery must not lose."""

    def read(self, open_key=None, query=None):
        import winreg
        handle = mock.MagicMock()
        handle.__enter__.return_value = handle
        with mock.patch.object(winreg, "OpenKey", **({"side_effect": open_key} if open_key else {"return_value": handle})), \
                mock.patch.object(winreg, "QueryValueEx", **({"side_effect": query} if isinstance(query, BaseException) else {"return_value": query})):
            return modops.registry_text(winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\Example", "Value", wow32=True)

    def test_absent_means_nothing_and_unreadable_is_a_failure(self):
        import winreg
        self.assertIsNone(self.read(open_key=FileNotFoundError()))
        self.assertIsNone(self.read(query=FileNotFoundError()))
        self.assertIsNone(self.read(query=("   ", winreg.REG_SZ)))
        self.assertEqual(self.read(query=(" a value ", winreg.REG_SZ)), " a value ")   # the original spelling: it is judged as written, not tidied
        self.assertIsNone(self.read(query=("", winreg.REG_SZ)))
        for label, kwargs in {"key access denied": {"open_key": PermissionError()}, "value access denied": {"query": PermissionError()},
                              "another OS error": {"open_key": OSError(5, "boom")}, "a number": {"query": (5, winreg.REG_DWORD)},
                              "binary data": {"query": (b"x", winreg.REG_BINARY)}}.items():
            with self.subTest(label), self.assertRaises(OSError):
                self.read(**kwargs)

    def test_the_probe_passes_the_failure_on(self):
        import winreg
        probe = modops.InventoryProbe()
        with mock.patch.object(winreg, "OpenKey", side_effect=FileNotFoundError()):
            self.assertEqual((probe.steam_roots(), probe.bethesda_roots()), ([], []))
        with mock.patch.object(winreg, "OpenKey", side_effect=PermissionError()):
            with self.assertRaises(OSError):
                probe.steam_roots()
            with self.assertRaises(OSError):
                probe.bethesda_roots()
        # end to end through the real probe: one source readable and naming an install, the other denied
        denied = mock.MagicMock()
        denied.__enter__.return_value = denied
        install = win("Steam", "steamapps", "common", "Skyrim Special Edition")

        def opener(hive, sub, reserved=0, access=0):
            if "Bethesda" in sub:
                raise PermissionError()
            if "Valve" in sub and hive == winreg.HKEY_LOCAL_MACHINE:
                return denied
            raise FileNotFoundError()
        with mock.patch.object(winreg, "OpenKey", side_effect=opener), mock.patch.object(winreg, "QueryValueEx", return_value=(win("Steam"), winreg.REG_SZ)), \
                mock.patch.object(modops.InventoryProbe, "game_data_setting", lambda self: None):
            probe = modops.InventoryProbe()
            probe.is_file = lambda path: key(path) == key(ntpath.join(install, "SkyrimSE.exe"))
            probe.read_text = lambda path: ('"installdir" "Skyrim Special Edition"' if key(path).endswith("appmanifest_489830.acf") else None)
            record = modops.discover_game(probe)
        self.assertEqual((record["state"], record["path"]), ("UNREADABLE", None))
        self.assertIn({"source": "registry:bethesda", "path": None, "result": "UNREADABLE"}, record["checked"])


    def discover(self, steam, bethesda):
        """discover_game through the real InventoryProbe with winreg replaced: Steam's InstallPath and Bethesda's Installed Path as REG_SZ
        values (None: the key is absent). Steam's manifest and the Bethesda value name the same valid install when they are valid."""
        import winreg
        install = win("Steam", "steamapps", "common", "Skyrim Special Edition")

        def handle(value):
            fake = mock.MagicMock()
            fake.__enter__.return_value = fake
            fake.data = (value, winreg.REG_SZ)
            return fake

        def opener(hive, sub, reserved=0, access=0):
            if "Bethesda" in sub and bethesda is not None:
                return handle(bethesda)
            if "Valve" in sub and hive == winreg.HKEY_LOCAL_MACHINE and steam is not None:
                return handle(steam)
            raise FileNotFoundError()
        with mock.patch.object(winreg, "OpenKey", side_effect=opener), mock.patch.object(winreg, "QueryValueEx", side_effect=lambda h, name: h.data), \
                mock.patch.object(modops.InventoryProbe, "game_data_setting", lambda self: None):
            probe = modops.InventoryProbe()
            probe.is_file = lambda path: key(path) == key(ntpath.join(install, "SkyrimSE.exe"))
            probe.read_text = lambda path: ('"installdir" "Skyrim Special Edition"' if key(path).endswith("appmanifest_489830.acf") else None)
            return modops.discover_game(probe), install

    def test_a_malformed_registry_path_blocks_discovery_through_the_real_probe(self):
        bs = chr(92)
        record, install = self.discover(win("Steam"), win("Steam", "steamapps", "common", "Skyrim Special Edition"))
        self.assertEqual((record["state"], record["path"], record["source"]), ("FOUND", install, "bethesda+steam"))   # control: both valid
        record, _ = self.discover(win("Steam"), "")
        self.assertEqual((record["state"], record["source"]), ("FOUND", "steam"))                                    # control: empty names nothing
        for bad in ("relative-install", bs + "rooted-without-drive", "C:", chr(92) * 2 + "?" + chr(92) + "C:" + chr(92) + "x", "Z:" + bs + "bad|name"):
            with self.subTest(source="steam", value=bad):
                record, install = self.discover(bad, install)
                self.assertEqual((record["state"], record["path"], record["reason"]), ("UNREADABLE", None, "SOURCE_UNREADABLE"))
                self.assertIn({"source": "registry:steam", "path": None, "result": "MALFORMED"}, record["checked"])
            with self.subTest(source="bethesda", value=bad):
                record, install = self.discover(win("Steam"), bad)
                self.assertEqual((record["state"], record["path"], record["reason"]), ("UNREADABLE", None, "SOURCE_UNREADABLE"))
                self.assertIn({"source": "registry:bethesda", "path": None, "result": "MALFORMED"}, record["checked"])


    def test_whitespace_around_a_registry_path_is_malformed_through_the_real_probe(self):
        install = win("Steam", "steamapps", "common", "Skyrim Special Edition")
        record, _ = self.discover(win("Steam"), install)
        self.assertEqual(record["state"], "FOUND")   # control: both valid
        for label, tidy in {"trailing space": lambda v: v + " ", "leading space": lambda v: " " + v, "trailing tab": lambda v: v + chr(9)}.items():
            with self.subTest(source="steam", spelling=label):
                record, _ = self.discover(tidy(win("Steam")), install)   # Bethesda names the valid install
                self.assertEqual((record["state"], record["path"], record["reason"]), ("UNREADABLE", None, "SOURCE_UNREADABLE"))
                self.assertIn({"source": "registry:steam", "path": None, "result": "MALFORMED"}, record["checked"])
            with self.subTest(source="bethesda", spelling=label):
                record, _ = self.discover(win("Steam"), tidy(install))   # Steam names the valid install
                self.assertEqual((record["state"], record["path"], record["reason"]), ("UNREADABLE", None, "SOURCE_UNREADABLE"))
                self.assertIn({"source": "registry:bethesda", "path": None, "result": "MALFORMED"}, record["checked"])
        for blank in ("   ", chr(9)):   # whitespace only names nothing
            record, _ = self.discover(win("Steam"), blank)
            self.assertEqual((record["state"], record["source"]), ("FOUND", "steam"))

    def test_a_complete_share_root_from_the_registry_is_a_candidate_and_an_incomplete_one_is_a_failure(self):
        bs = chr(92)
        server = bs * 2 + "server"
        record, _ = self.discover(win("Steam"), server + bs + "share")   # no trailing separator
        self.assertEqual((record["state"], record["source"]), ("FOUND", "steam"))
        self.assertIn({"source": "bethesda", "path": server + bs + "share", "result": "NO_EXE"}, record["checked"])
        for bad in (server, server + bs, "C:", bs * 2 + "?" + bs):
            with self.subTest(value=bad):
                record, _ = self.discover(win("Steam"), bad)
                self.assertEqual(record["state"], "UNREADABLE")
                self.assertIn({"source": "registry:bethesda", "path": None, "result": "MALFORMED"}, record["checked"])


class InventoryCommandTests(unittest.TestCase):
    def run_command(self, probe, *extra):
        out = io.StringIO()
        with mock.patch.object(modops, "InventoryProbe", lambda: probe), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = run(["hardware-inventory", *extra])
        return code, out.getvalue()

    def test_writes_only_a_new_output_file_and_never_replaces_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp, "inventory.json")
            code, shown = self.run_command(complete_probe(), "--out", str(target))
            self.assertEqual(code, 0)
            self.assertEqual(target.read_text(encoding="utf-8"), shown)
            self.assertEqual(json.loads(shown)["schema"], modops.INVENTORY_SCHEMA)
            before = target.read_bytes()
            code, _ = self.run_command(complete_probe(ram=64 * GIB), "--out", str(target))
            self.assertEqual(code, 1)
            self.assertEqual(target.read_bytes(), before)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["inventory.json"])
            code, _ = self.run_command(complete_probe(), "--out", str(Path(tmp, "missing-folder", "x.json")))
            self.assertEqual(code, 1)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["inventory.json"])

    def test_the_output_is_refused_inside_a_game_folder_or_mo2_instance(self):
        with tempfile.TemporaryDirectory() as tmp:
            game, instance = Path(tmp, "game"), Path(tmp, "instance")
            game.mkdir()
            instance.mkdir()
            Path(game, "SkyrimSE.exe").write_bytes(b"")
            Path(instance, "ModOrganizer.ini").write_bytes(b"")
            for folder in (game, instance):
                code, _ = self.run_command(complete_probe(), "--out", str(folder / "inventory.json"))
                self.assertEqual(code, 1)
                self.assertEqual(sorted(p.name for p in folder.iterdir()), ["ModOrganizer.ini"] if folder == instance else ["SkyrimSE.exe"])
            code, _ = self.run_command(complete_probe(), "--out", str(Path(tmp, "inventory.json")))
            self.assertEqual(code, 0)

    def run_captured(self, probe, argv):
        """(exit code, stdout, stderr). An exception that escapes main() is not a test error here: its text is added to stderr and the code is None, so the
        privacy assertion that reads stderr is what fails when such a text names a file."""
        out, err = io.StringIO(), io.StringIO()
        code = None
        with mock.patch.object(modops, "InventoryProbe", lambda: probe), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = run(argv)
            except Exception as exc:
                print(f"{type(exc).__name__}: {exc}", file=err)
        return code, out.getvalue(), err.getvalue()

    def assertNoNames(self, names, *texts):
        for text in texts:
            for name in names:
                self.assertNotIn(name, text)

    def test_the_stage_report_and_the_errors_carry_no_raw_path(self):
        names = ("synthetic-account", "synthetic-dir", "synthetic-instance-name", "synthetic-report-name", "synthetic-secret", Path.home().name)
        with tempfile.TemporaryDirectory() as tmp:
            names += (Path(tmp).name,)
            base = Path(tmp, "synthetic-account", "synthetic-dir")
            base.mkdir(parents=True)
            out, report = base / "inventory.json", Path(tmp, "synthetic-report-name.json")
            code, shown, err = self.run_captured(complete_probe(), ["--report", str(report), "hardware-inventory", "--out", str(out)])
            self.assertEqual(code, 0)
            text = report.read_text(encoding="utf-8")
            stage = json.loads(text)
            digest = hashlib.sha256(out.read_bytes()).hexdigest()
            self.assertEqual(stage["outputs"], {"inventory": digest})   # a fixed role with the content digest, not the path
            self.assertEqual(stage["output_identity"], {"role": "inventory", "sha256": digest, "path_sha256": modops.path_digest(os.path.abspath(out)),
                                                        "display": modops.inventory_shown(out)})
            self.assertIn("*", stage["output_identity"]["display"])
            self.assertNoNames(names, shown, err, text, out.read_text(encoding="utf-8"))
            # every refusal and failure names the files in redacted form only, in the report and on stderr
            instance = Path(tmp, "synthetic-instance-name")
            instance.mkdir()
            Path(instance, "ModOrganizer.ini").write_bytes(b"")
            existing_report = Path(tmp, "synthetic-report-name-existing.json")
            existing_report.write_bytes(b"keep")
            secret = str(Path(tmp, "synthetic-account", "synthetic-secret"))
            fresh = [Path(tmp, f"synthetic-report-name-{i}.json") for i in range(4)]
            cases = {
                "the --out file exists": (["--report", str(fresh[0]), "hardware-inventory", "--out", str(out)], {}, "INVENTORY_OUT_EXISTS", fresh[0]),
                "the --out folder is absent": (["--report", str(fresh[1]), "hardware-inventory", "--out", str(base / "gone" / "x.json")], {}, "INVENTORY_OUT_UNWRITABLE", fresh[1]),
                "--out is inside an MO2 instance": (["--report", str(fresh[2]), "hardware-inventory", "--out", str(instance / "inventory.json")], {}, "INVENTORY_OUTPUT_IN_TARGET", fresh[2]),
                "an operating-system error names a file": (["--report", str(fresh[3]), "hardware-inventory"], {"collect_inventory": OSError(2, "boom", secret)}, "INVENTORY_FAILED", fresh[3]),
                "the --report file exists": (["--report", str(existing_report), "hardware-inventory", "--out", str(base / "other.json")], {}, None, None),
                "the --report folder is absent": (["--report", str(base / "gone" / "r.json"), "hardware-inventory"], {}, None, None),
                "the report check meets an operating-system error": (["--report", str(Path(tmp, "synthetic-report-name-os.json")), "hardware-inventory", "--out", str(base / "x.json")],
                                                                      {"_plan_path_key": OSError(5, "denied", secret)}, None, None)}
            for label, (argv, failing, code_expected, written) in cases.items():
                with self.subTest(label):
                    patches = [mock.patch.object(modops, name, side_effect=error) for name, error in failing.items()]
                    with contextlib.ExitStack() as stack:
                        for patch in patches:
                            stack.enter_context(patch)
                        code, shown, err = self.run_captured(complete_probe(), argv)
                    texts = [shown, err] + ([written.read_text(encoding="utf-8")] if written is not None and written.exists() else [])
                    self.assertNoNames(names, *texts)   # first: a leaked name is what fails, whatever else went wrong
                    self.assertEqual(code, 1)
                    if written is not None:
                        stage = json.loads(written.read_text(encoding="utf-8"))
                        self.assertIn(code_expected, [f["code"] for f in stage["findings"]])
                    self.assertTrue(err.strip(), "the refusal is reported on stderr")
            self.assertEqual(existing_report.read_bytes(), b"keep")
            self.assertFalse(Path(tmp, "synthetic-report-name-os.json").exists())

    def test_a_failed_report_write_and_a_failed_cleanup_never_name_a_file(self):
        names = ("synthetic-account", "synthetic-dir", "synthetic-report-name", "synthetic-secret", Path.home().name)
        real_create, real_unlink = modops.ni_create, Path.unlink

        class FailingWrite:
            """The real report file, created exclusively, whose write fails with a text that names a file."""
            def __init__(self, path):
                self.real = real_create(path)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.real.close()
                return False

            def write(self, data):
                raise OSError(28, "disk full", secret)

            def flush(self):
                pass

            def fileno(self):
                return self.real.fileno()

        def unlink_fails(self, missing_ok=False):
            if self.name.startswith("synthetic-report-name"):
                raise OSError(13, "denied", str(self))
            return real_unlink(self, missing_ok=missing_ok)
        with tempfile.TemporaryDirectory() as tmp:
            names += (Path(tmp).name,)
            base = Path(tmp, "synthetic-account", "synthetic-dir")
            base.mkdir(parents=True)
            secret = str(base / "synthetic-secret")
            for label, cleanup_fails in {"the cleanup succeeds": False, "the cleanup fails": True}.items():
                with self.subTest(label):
                    report = base / ("synthetic-report-name-%s.json" % ("fails" if cleanup_fails else "works"))
                    with contextlib.ExitStack() as stack:
                        stack.enter_context(mock.patch.object(modops, "ni_create", FailingWrite))
                        if cleanup_fails:
                            stack.enter_context(mock.patch.object(Path, "unlink", unlink_fails))
                        code, shown, err = self.run_captured(complete_probe(), ["--report", str(report), "hardware-inventory"])
                    written = [p.read_text(encoding="utf-8") for p in base.iterdir() if p.is_file()]
                    self.assertNoNames(names, shown, err, *written)
                    self.assertEqual(code, 1)
                    self.assertIn("disk full", err)   # the strerror of the write failure, nothing else of the system text
                    self.assertEqual("may remain" in err, cleanup_fails)   # said only when the cleanup did not work, and never that it was removed
                    self.assertNotIn("removed", err)
                    self.assertEqual(report.exists(), cleanup_fails)

    def run_with_report(self, probe, report, *extra):
        with mock.patch.object(modops, "InventoryProbe", lambda: probe), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return run(["--report", str(report), "hardware-inventory", *extra])

    def test_the_report_is_create_only_and_kept_out_of_protected_places(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, fresh, existing = Path(tmp, "inventory.json"), Path(tmp, "report.json"), Path(tmp, "existing.json")
            existing.write_bytes(b"keep")
            self.assertEqual(self.run_with_report(complete_probe(), fresh, "--out", str(out)), 0)
            self.assertEqual(json.loads(fresh.read_text(encoding="utf-8"))["stage"], "hardware-inventory")
            self.assertEqual(self.run_with_report(complete_probe(), fresh), 1)   # a report that exists is never replaced
            self.assertEqual(json.loads(fresh.read_text(encoding="utf-8"))["status"], "PASS")
            before = {p.name: p.read_bytes() for p in Path(tmp).iterdir()}
            refused = {"an existing file": existing, "a folder that does not exist": Path(tmp, "nope", "report.json"), "a name that is not .json": Path(tmp, "report.txt"),
                       "the --out file itself": Path(tmp, "other-out.json")}
            for label, report in refused.items():
                with self.subTest(label):
                    # a refused report stops the command before anything is written: the --out file is not created either
                    extra = ("--out", str(report) if label == "the --out file itself" else str(Path(tmp, "late-out.json")))
                    self.assertEqual(self.run_with_report(complete_probe(), report, *extra), 1)
                    self.assertEqual({p.name: p.read_bytes() for p in Path(tmp).iterdir()}, before)   # nothing replaced, nothing created, no folder made
            # no protected place: a game folder, an MO2 instance, a configured game folder, a Windows-spelled device path
            game, instance, configured = Path(tmp, "game"), Path(tmp, "instance"), Path(tmp, "configured")
            for folder in (game, instance, configured, Path(configured, "Data")):
                folder.mkdir(exist_ok=True)
            Path(game, "SkyrimSE.exe").write_bytes(b"")
            Path(instance, "ModOrganizer.ini").write_bytes(b"")
            for label, folder in {"a game folder": game, "an MO2 instance": instance, "the configured game folder": configured}.items():
                with self.subTest(label), mock.patch.object(modops, "GAME_DATA", str(Path(configured, "Data"))):
                    before_folder = sorted(p.name for p in folder.iterdir())
                    self.assertEqual(self.run_with_report(complete_probe(), folder / "report.json", "--out", str(Path(tmp, "late-out.json"))), 1)
                    self.assertEqual(sorted(p.name for p in folder.iterdir()), before_folder)
                    self.assertFalse(Path(tmp, "late-out.json").exists())
            self.assertEqual(self.run_with_report(complete_probe(), "//?/" + str(Path(tmp, "x.json")).replace("\\", "/"), "--out", str(Path(tmp, "late-out.json"))), 1)
            self.assertFalse(Path(tmp, "late-out.json").exists())


    def test_a_missing_required_path_is_a_handoff_exit_not_a_guess(self):
        with tempfile.TemporaryDirectory() as tmp:
            target, report = Path(tmp, "inventory.json"), Path(tmp, "report.json")
            with mock.patch.object(modops, "InventoryProbe", lambda: FakeProbe(folders={})), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = run(["--report", str(report), "hardware-inventory", "--out", str(target)])
            self.assertEqual(code, 3)
            stage = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(stage["status"], "NEEDS_HUMAN")
            self.assertEqual(sorted(a["code"] for a in stage["human_actions"]), ["PATH_ABSENT", "PATH_ABSENT"])
            self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["game"]["state"], "ABSENT")

    def test_unreadable_values_are_reported_as_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp, "report.json")
            probe = complete_probe(display_rows=on_adapter(refresh_hz=0), cpu_row={"name": None, "logical_cores": None})
            with mock.patch.object(modops, "InventoryProbe", lambda: probe), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = run(["--report", str(report), "hardware-inventory"])
            self.assertEqual(code, 0)  # the capture itself is faithful; the unknown values are findings, never a guess
            stage = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(sorted((f["code"], f["severity"]) for f in stage["findings"]), [("CPU_UNKNOWN", "warn"), ("DISPLAY_REFRESH_UNKNOWN", "warn")])
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["report.json"])  # no --out: nothing but the report is written

    def test_the_owner_pin_may_only_tighten(self):
        with tempfile.TemporaryDirectory() as tmp:
            tight, loose = Path(tmp, "tight.json"), Path(tmp, "loose.json")
            code, shown = self.run_command(complete_probe(), "--pin-ms", "5", "--out", str(tight))
            self.assertEqual((code, json.loads(shown)["objective"]["effective_budget_ms"]), (0, 5.0))
            for pin in ("7", "nan", "-1", "0"):
                code, _ = self.run_command(complete_probe(), "--pin-ms", pin, "--out", str(loose))
                self.assertEqual(code, 1, pin)
                self.assertFalse(loose.exists(), pin)


if __name__ == "__main__":
    unittest.main()


class ModelConfigTests(unittest.TestCase):
    def setUp(self):
        import os
        self.saved = {k: os.environ.get(k) for k in ("MODOPS_LLM_BASE_URL", "MODOPS_LLM_MODEL", "MODOPS_LLM_API_KEY",
                                                     "MODOPS_LLM_ALLOW_REMOTE", "MODOPS_NO_MODEL_CONFIG")}
        for k in self.saved:
            os.environ.pop(k, None)

    def tearDown(self):
        import os
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    @staticmethod
    def protect(data: bytes) -> bytes:
        import ctypes
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
        src = BLOB(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
        out = BLOB()
        assert ctypes.windll.crypt32.CryptProtectData(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out))
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(out.pbData)

    @unittest.skipUnless(sys.platform == "win32", "DPAPI is Windows only")
    def test_cloud_choice_fills_environment_with_decrypted_key(self):
        import base64
        import os
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp, "model.json")
            cfg.write_text(json.dumps({"base_url": "https://api.example.com/v1", "model": "some-model", "remote": True,
                                       "api_key_dpapi": base64.b64encode(self.protect(b"sk-test")).decode()}))
            modops.apply_model_config(cfg)
        self.assertEqual((os.environ["MODOPS_LLM_BASE_URL"], os.environ["MODOPS_LLM_MODEL"], os.environ["MODOPS_LLM_API_KEY"],
                          os.environ["MODOPS_LLM_ALLOW_REMOTE"]), ("https://api.example.com/v1", "some-model", "sk-test", "1"))

    def test_environment_wins_and_opt_out_is_honoured(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp, "model.json")
            cfg.write_text(json.dumps({"base_url": "http://127.0.0.1:5000/v1", "model": "local"}))
            os.environ["MODOPS_NO_MODEL_CONFIG"] = "1"
            modops.apply_model_config(cfg)
            self.assertNotIn("MODOPS_LLM_BASE_URL", os.environ)
            os.environ.pop("MODOPS_NO_MODEL_CONFIG")
            os.environ["MODOPS_LLM_BASE_URL"] = "http://127.0.0.1:1234/v1"
            modops.apply_model_config(cfg)
            self.assertEqual(os.environ["MODOPS_LLM_BASE_URL"], "http://127.0.0.1:1234/v1")
