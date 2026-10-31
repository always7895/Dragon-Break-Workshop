"""Immutable S3-1b historical v1 golden records remain readable, not current write authority.

The previously unsealed legacy generator is retired under S6a disposition 5. Do not
update the frozen fixture bytes or grant v1/v2 acquisition, install or resume authority.
"""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from mo2fixture import modops
from test_modops_newplan import base_catalogue, catalogue, hardware, request

FIXTURES = Path(__file__).parent / "fixtures"
DIGESTS = {"manifest": "5cfd2f8da883f5b45e8ec2a636a6a5fcc90861390baa31869b7c7e146c1c7407",
           "receipt": "bb3f9632dba8ad420fd99d36020f55fe40f252722a63ebeddacc9f453784a35a"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def binding(name, api, doc):
    data = api.plan_json_bytes(doc)
    return {"file": name, "bytes": len(data), "sha256": sha(data)}


class V1GoldenTests(unittest.TestCase):
    def test_historical_manifest_and_receipt_bytes_are_immutable_and_read_only(self):
        for kind in ("manifest", "receipt"):
            with self.subTest(kind=kind):
                golden = (FIXTURES / ("autonomy-s3-1b-v1-" + kind + ".json")).read_bytes()
                self.assertEqual(sha(golden), DIGESTS[kind])
                doc = json.loads(golden)
                self.assertNotIn("review", doc)
                self.assertNotIn("review_kind", doc)
                self.assertEqual(set(doc["inputs"]), {"candidates", "request", "hardware"})
                if kind == "manifest":
                    self.assertEqual(doc["schema"], modops.ACQ_LEGACY_SCHEMA)
                    self.assertNotIn("seal_sha256", doc)
                    self.assertNotEqual(doc["schema"], modops.ACQ_SCHEMA)
                else:
                    self.assertEqual(doc["schema"], "modops.new-modlist-install.v1")
                    self.assertNotIn("seal_sha256", doc["plan"])
                    self.assertNotEqual(doc["schema"], modops.NI_RECEIPT)
                    self.assertIsNone(modops.audit_receipt_problem(
                        doc, Path("MO2"), doc["install_id"]))
                    bad = json.loads(golden)
                    bad["plan"]["sha256"] = "0" * 64
                    self.assertIsNotNone(modops.audit_receipt_problem(
                        bad, Path("MO2"), doc["install_id"]))
                    for schema in ("modops.new-modlist-install.v1", "modops.new-modlist-install.v2"):
                        claim = json.loads(golden)
                        claim["schema"] = schema
                        claim["catalogue"]["qualification"] = "automated-policy"
                        why = modops.audit_receipt_problem(claim, Path("MO2"), doc["install_id"])
                        self.assertIn("historical receipt cannot acquire current automated-policy authority", why or "")
                    # The current writer/replay verifier, unlike the historical reader,
                    # must never treat historical receipts as a current install.
                    fake = SimpleNamespace(install_id=doc["install_id"])
                    self.assertFalse(modops.ni_valid_receipt(fake, doc))

    def test_old_planner_and_v1_manifest_generation_have_no_acquisition_authority(self):
        cat = catalogue(base_catalogue(), "owner-reviewed")
        cat["catalogue"]["evidence"] = ["synthetic v1 golden review; not a live review"]
        req, hw = request(["weather", "interface"], ["sound"]), hardware()
        meta, cands = modops.plan_candidates(cat)
        binds = {k: binding(k + ".json", modops, v) for k,v in (
            ("candidates",cat),("request",req),("hardware",hw))}
        with mock.patch.object(modops, "sha256_file", return_value="0"*64):
            plan = modops.plan_new_modlist(meta,cands,modops.plan_request(req),
                                         modops.plan_hardware(hw),binds,{"mod_folders":[]})
        self.assertEqual(plan["schema"],modops.NEW_PLAN_LEGACY_SCHEMA)
        self.assertNotIn("seal",plan)
        with tempfile.TemporaryDirectory(dir=os.environ.get("TEST_TMP")) as temp:
            root=Path(temp)
            manifest_writer, report_writer = mock.Mock(),mock.Mock()
            args=SimpleNamespace(plan=str(root/"plan.json"), execute=True, local=[],
                cache=str(root/"cache"), max_mib=1, deadline_s=10, min_free_mib=0,
                manifest=str(root/"manifest.json"),write_manifest=manifest_writer,
                write_report=report_writer)
            (root/"plan.json").write_bytes(modops.plan_json_bytes(plan))
            with self.assertRaises(modops.ModopsError) as raised:
                modops.cmd_acquire_new_modlist(args)
            self.assertEqual(raised.exception.code,"PLAN_SEAL_REQUIRED")
            manifest_writer.assert_not_called()
            report_writer.assert_not_called()
            self.assertFalse((root/"cache").exists())
            self.assertFalse((root/"manifest.json").exists())
            self.assertEqual(list(root.iterdir()),[root/"plan.json"])
            # A reader accepting the historical fixture cannot make its legacy
            # plan executable: direct installation also requires current S5 proof.
            with self.assertRaises(modops.ModopsError) as denied:
                modops.require_plan_seal(SimpleNamespace(write_report=mock.Mock()),"install")
            self.assertEqual(denied.exception.code,"PLAN_SEAL_REQUIRED")
