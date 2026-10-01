"""Focused record override diagnostics over synthetic plugin bytes and a real synthetic install receipt."""
import struct
import zlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import modops  # noqa: E402
from test_modops_newaudit import AuditFixture  # noqa: E402


def subrecord(sig, value):
    return sig + struct.pack("<H", len(value)) + value


def plugin(masters, records, flags=0):
    body = subrecord(b"HEDR", b"\0" * 12)
    for master in masters:
        value = master.encode("cp1252") + b"\0"
        body += subrecord(b"MAST", value) + subrecord(b"DATA", b"\0" * 8)
    header = b"TES4" + struct.pack("<IIIIHH", len(body), flags, 0, 0, 44, 0) + body
    return header + b"".join(records)


def record(sig, form_id, payload, flags=0):
    return sig + struct.pack("<IIIIHH", len(payload), flags, form_id, 0, 44, 0) + payload


def group(contents, kind=0):
    return b"GRUP" + struct.pack("<I", 24 + len(contents)) + b"\0" * 4 + struct.pack("<i", kind) + b"\0" * 8 + contents


class RecordParserTests(unittest.TestCase):
    def test_master_remap_groups_compression_xxxx_multiplicity_and_deleted(self):
        # Same canonical master/object despite a different local MAST index; compressed and plain payloads
        # decode identically. Repeated fields retain occurrence multiplicity and XXXX extends a field length.
        large = b"x" * 300
        payload = subrecord(b"EDID", b"same") + subrecord(b"DATA", b"a") * 2
        payload += b"XXXX" + struct.pack("<HI", 4, len(large)) + b"BIGG" + struct.pack("<H", 0) + large
        first = record(b"WEAP", 0x00001234, payload)
        second_payload = zlib.compress(payload)
        second = record(b"WEAP", 0x01001234, struct.pack("<I", len(payload)) + second_payload, 0x00040000 | 0x20)
        a = plugin(["Origin.esm"], [group(group(first, 6))])
        b = plugin(["Other.esm", "Origin.esm"], [group(second, 6)])
        left = modops.audit_record_stream(a, "A.esp", ["Origin.esm"], [20])
        right = modops.audit_record_stream(b, "B.esp", ["Other.esm", "Origin.esm"], [20])
        self.assertEqual((left[0]["origin"], left[0]["object"]), (right[0]["origin"], right[0]["object"]))
        self.assertEqual(left[0]["fields"], right[0]["fields"])
        self.assertTrue(right[0]["deleted"])
        self.assertEqual([sig for sig, _ in left[0]["fields"]].count("DATA"), 2)
        self.assertEqual(modops.audit_record_stream(plugin([], []), "Empty.esp", [], [20]), [])


class RecordAuditIntegration(AuditFixture):
    def test_opt_in_audit_is_raw_only_and_keeps_semantics_unanalysed(self):
        name, files = self.archives["ex.lib"]
        master = plugin([], [group(record(b"MISC", 0x812, subrecord(b"FULL", b"Before\0")))], flags=1)
        self.archives["ex.lib"] = (name, files | {"Lib 1.0/Lib.esm": master})
        name, files = self.archives["ex.ui"]
        payload = subrecord(b"FULL", b"After\0")
        override = plugin(["Lib.esm"], [group(record(b"MISC", 0x812,
            struct.pack("<I", len(payload)) + zlib.compress(payload), 0x00040000))])
        self.archives["ex.ui"] = (name, files | {"UI Mod/core/UI.esp": override})
        self.installed()
        _, default, _ = self.audit()
        self.assertNotIn("record_overrides", default["audit"])
        code, report, _ = self.audit("--record-overrides")
        self.assertIn(code, (0, 3))
        audit = report["audit"]
        self.assertEqual(audit["record_overrides"]["status"], "RAW_CHAINS_ONLY")
        self.assertEqual(audit["statuses"]["record_layer"], "NOT_ANALYSED")
        self.assertIn("AUDIT_RECORD_SEMANTICS_NOT_ANALYSED", self.codes(report))
        chain = audit["record_overrides"]["chains"][0]
        self.assertEqual(chain["origin_form_id"], "Lib.esm|000812")
        self.assertEqual([p["plugin"] for p in chain["providers"]], ["Lib.esm", "UI.esp"])
        self.assertEqual(chain["last_observed_provider"], "UI.esp")
        self.assertIn("FULL", chain["raw_differing_fields"])
        self.assertFalse(audit["record_overrides"]["gaps"])
        self.assertFalse(audit["accepted"])
        self.assertFalse(audit["runtime_ready"])
        self.assertFalse(audit["authorizes_write"])


if __name__ == "__main__":
    unittest.main()
