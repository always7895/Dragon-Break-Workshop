"""Normalized v1 serialization fixtures. No acquisition, extraction or live MO2 I/O.

Synthetic inputs exercise the actual planner, manifest command and receipt builder.
Only the planner/toolkit hash is stubbed before deriving dependent bindings. Cache
paths are normalized at named path fields; filesystem IDs/time are fixture inputs.
Captured on Windows from git show 290ff393:tools/modops.py, source SHA256
528fc5e63c2ec40e48291c1bcd2c86c66271c78d5852a02bd97453cd63e07dc4.
The capture test also compared both baseline documents to current output before
writing the fixtures. This permanent test has no update-golden/write mode.
"""
import contextlib
import hashlib
import io
import json
import os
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


def documents(api):
    def binding(name, doc):
        data = api.plan_json_bytes(doc)
        return {"file": name, "bytes": len(data), "sha256": sha(data)}
    cat = catalogue(base_catalogue(), "owner-reviewed")
    cat["catalogue"]["evidence"] = ["synthetic v1 golden review; not a live review"]
    req, hw = request(["weather", "interface"], ["sound"]), hardware()
    meta, cands = api.plan_candidates(cat)
    bindings = {k: binding(k + ".json", v) for k, v in (("candidates", cat), ("request", req), ("hardware", hw))}
    with mock.patch.object(api, "sha256_file", return_value="0" * 64):
        plan = api.plan_new_modlist(meta, cands, api.plan_request(req), api.plan_hardware(hw), bindings,
                                    {"mod_folders": []})
    cache = Path("GOLDEN-CACHE").resolve()
    manifests = []
    args = SimpleNamespace(plan="plan.json", execute=True, local=[], cache=str(cache), max_mib=1,
                           deadline_s=10, min_free_mib=0, manifest="manifest.json", write_manifest=manifests.append)
    def cached(acquirer, item):
        return acquirer.cache / "archives" / item["sha256"] / item["file_name"], 123
    with mock.patch.object(api, "acquire_verified_plan", return_value=(plan, cands, meta, bindings)), \
            mock.patch.object(api, "acquire_local_index", return_value={}), \
            mock.patch.object(api, "acquire_cache_root", return_value=[]), \
            mock.patch.object(api._Acquirer, "cached", cached), \
            mock.patch.object(api, "report", return_value=api.StageReport("golden")), contextlib.redirect_stdout(io.StringIO()):
        api.cmd_acquire_new_modlist(args)
    manifest = manifests[0]
    plan_binding = binding("plan.json", plan)
    if api.ni_manifest(manifest, plan, plan_binding, bindings, cands) != cache:
        raise AssertionError("generated v1 manifest invalid")
    # Normalize only machine-specific path fields, before hashing the manifest for the receipt.
    manifest["cache"]["root"] = "$CACHE"
    for item, acquired in zip(manifest["install_inputs"], manifest["items"]):
        item["archive_path"] = "$CACHE/" + acquired["path"]
    manifest_binding = binding("manifest.json", manifest)
    mo2, trial = Path("MO2"), "Golden Trial"
    iid = sha(json.dumps([api.NI_RECEIPT, plan_binding["sha256"], trial, os.path.normcase(str(mo2))]).encode())[:12]
    folders, profile = api.ni_names(plan, cands, iid, trial)
    ctx = SimpleNamespace(mo2=mo2, trial=trial, install_id=iid, plan=plan, plan_binding=plan_binding,
                          manifest_binding=manifest_binding, bindings=bindings, folders=folders, profile=profile,
                          ini=[], inline=None)
    staged, published = [], []
    for n, item in enumerate(plan["install_inputs"]):
        cid = item["id"]
        content = {"meta.ini": b"synthetic golden metadata", "textures/fixture.dds": cid.encode()}
        inv = {"dirs": ["textures"], "files": {p: [len(b), sha(b)] for p, b in sorted(content.items())}}
        staged.append({"id": cid, "plugins": [], "skse": [], "inventory": inv})
        published.append(("mod", folders[cid], [0, n + 1], inv))
    profile_files = api.ni_profile_files([folders[cid] for cid in plan["install_order"]], [], [], [])
    profile_inv = {"dirs": ["saves"], "files": {p: [len(b), sha(b)] for p, b in sorted(profile_files.items())}}
    published.append(("profile", profile, [0, 99], profile_inv))
    receipt = api.ni_receipt(ctx, "attempt-20261007T000000Z-00000000", staged, published, [], {"mods": []})
    why = api.audit_receipt_problem(receipt, mo2, iid)
    if why:
        raise AssertionError("generated v1 receipt invalid: " + why)
    return {"manifest": api.plan_json_bytes(manifest), "receipt": api.plan_json_bytes(receipt)}


class V1GoldenTests(unittest.TestCase):
    def test_manifest_and_receipt_match_base_bytes(self):
        for kind, data in documents(modops).items():
            with self.subTest(kind=kind):
                golden = (FIXTURES / ("autonomy-s3-1b-v1-" + kind + ".json")).read_bytes()
                self.assertEqual(sha(golden), DIGESTS[kind])
                self.assertEqual(data, golden)
                document = json.loads(data)
                self.assertNotIn("review", document)
                self.assertNotIn("review_kind", document)
                self.assertEqual(set(document["inputs"]), {"candidates", "request", "hardware"})
