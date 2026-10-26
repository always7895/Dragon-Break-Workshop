"""Synthetic, exact-release rights contracts; no third-party permission claims."""
import unittest

from test_modops_catalog import candidate, catalog, OTHER


class RightsTests(unittest.TestCase):
    def test_open_source_is_not_adapter_or_download_permission(self):
        c = candidate()
        c["rights"]["acquire"] = "unknown"
        result = catalog.report(c)
        self.assertEqual(result["status"], "EXCLUDE")
        self.assertEqual(result["adapter_support"], "unsupported")
        self.assertIn("RIGHT_NOT_ALLOWED", result["reasons"])
        c["rights"]["acquire"] = "allowed"
        self.assertEqual(catalog.report(c)["status"], "NEEDS_OWNER_ACTION")
        c["source"]["retrieval"] = {"route": "https", "url": "https://example.org/mod.zip"}
        c["rights"]["acquire"] = "restricted"
        result = catalog.report(c)
        self.assertEqual(result["adapter_support"], "supported")
        self.assertEqual(result["status"], "EXCLUDE")

    def test_unknown_license_or_release_scope_is_ineligible(self):
        for key, value, reason in (("license", "unknown", "LICENSE_UNKNOWN"),
                                   ("license", "none", "LICENSE_UNKNOWN"),
                                   ("license", "unlicensed", "LICENSE_UNKNOWN"),
                                   ("scope", "unknown", "RIGHTS_RELEASE_UNBOUND"),
                                   ("evidence", [], "RIGHTS_EVIDENCE_ABSENT")):
            for operation in ("acquire", "modify", "translate"):
                with self.subTest(key=key, value=value, operation=operation):
                    c = candidate()
                    c["rights"][key] = value
                    result = catalog.assess(c, operation)
                    self.assertFalse(result["eligible"])
                    self.assertIn(reason, result["reasons"])

    def test_r1_license_vocabulary_is_closed_and_custom_requires_own_evidence(self):
        for license_name in ("NOASSERTION", "unspecified", "custom", "Invented-1.0", "mit"):
            c = candidate()
            c["rights"]["license"] = license_name
            self.assertEqual(catalog.assess(c)["reasons"], ["LICENSE_UNKNOWN"])
            self.assertEqual(catalog.report(c)["status"], "EXCLUDE")
        for license_name in ("MIT", "GPL-3.0-only", "BSD-3-Clause", "CC-BY-SA-4.0"):
            c = candidate()
            c["rights"]["license"] = license_name
            self.assertTrue(catalog.assess(c)["eligible"])
        c = candidate()
        c["rights"]["license"] = "reviewed-custom"
        self.assertEqual(catalog.assess(c)["reasons"], ["LICENSE_UNKNOWN"])
        c["rights"]["license_evidence"] = [{"url": "https://example.org/mod/v1/custom-terms", "sha256": OTHER}]
        self.assertTrue(catalog.assess(c)["eligible"])
        c["rights"]["license_evidence"][0]["sha256"] = "unknown"
        self.assertEqual(catalog.report(c)["status"], "EXCLUDE")

    def test_r2_off_origin_rights_require_bound_owner_verification(self):
        c = candidate()
        c["source"]["retrieval"] = {"route": "https", "url": "https://example.org/mod.zip"}
        for url in ("https://third-party.example/license", "https://example.org.third-party.example/license"):
            c["rights"]["evidence"][0]["url"] = url
            self.assertFalse(catalog.assess(c)["eligible"])
            result = catalog.report(c)
            self.assertEqual(result["status"], "NEEDS_OWNER_ACTION")
            self.assertEqual(result["reasons"], ["RIGHTS_EVIDENCE_UNBOUND"])
            self.assertEqual(result["handoff"]["page"], c["source"]["page"])
        c["rights"]["basis"] = "owner-verified"
        self.assertEqual(catalog.report(c)["status"], "NEEDS_OWNER_ACTION")
        c["rights"]["verification_sha256"] = OTHER
        self.assertFalse(catalog.assess(c)["eligible"])
        self.assertEqual(catalog.report(c)["status"], "NEEDS_OWNER_ACTION")
        self.assertEqual(catalog.report(c)["rights_basis"], "owner-verified")
        c["rights"]["acquire"] = "restricted"
        self.assertEqual(catalog.report(c)["status"], "EXCLUDE")
        self.assertIn("RIGHT_NOT_ALLOWED", catalog.report(c)["reasons"])

    def test_r2_origin_path_and_custom_evidence_are_bound(self):
        c = candidate()
        c["author"]["page"] = "https://author.example/profile"
        c["rights"]["evidence"][0]["url"] = "https://author.example/license"
        self.assertEqual(catalog.assess(c)["reasons"], ["RIGHTS_EVIDENCE_UNBOUND"])
        for url in ("https://example.org/mod/v1", "https://example.org./mod/v1/license"):
            c["rights"]["evidence"][0]["url"] = url
            self.assertTrue(catalog.assess(c)["eligible"])
        c["rights"]["basis"] = "unknown"
        self.assertEqual(catalog.report(c)["reasons"], ["RIGHTS_EVIDENCE_UNBOUND"])
        c["rights"]["basis"] = "publisher"
        c["rights"]["license"] = "reviewed-custom"
        c["rights"]["license_evidence"] = [{"url": "https://third-party.example/terms", "sha256": OTHER}]
        self.assertEqual(catalog.report(c)["status"], "NEEDS_OWNER_ACTION")
        c["rights"]["license_evidence"][0]["url"] = "https://author.example/terms"
        self.assertEqual(catalog.assess(c)["reasons"], ["RIGHTS_EVIDENCE_UNBOUND"])
        c["rights"]["license_evidence"][0]["url"] = "https://example.org/mod/v1/terms"
        self.assertTrue(catalog.assess(c)["eligible"])

    def test_t1_shared_hosts_bind_exact_publisher_path(self):
        cases = (
            ("github.com", "/alice/mod", ("/bob/mod/LICENSE", "/alice/other/LICENSE", "/alice/mod-copy/LICENSE", "/alice")),
            ("www.github.com", "/alice/mod", ("/bob/mod/LICENSE",)),
            ("raw.githubusercontent.com", "/alice/mod", ("/bob/mod/v1/LICENSE", "/alice/other/v1/LICENSE", "/alice")),
            ("www.nexusmods.com", "/skyrimspecialedition/mods/123", ("/skyrimspecialedition/mods/1234", "/skyrimspecialedition/mods/456", "/skyrim/mods/123", "/skyrimspecialedition")),
            ("nexusmods.com", "/skyrimspecialedition/mods/123", ("/skyrimspecialedition/mods/456",)),
        )
        for host, prefix, foreign_paths in cases:
            c = candidate()
            base = "https://" + host
            c["source"]["origin"] = base + prefix
            c["author"]["page"] = base + "/alice"
            c["rights"]["evidence"][0]["url"] = base + prefix + "/license"
            c["rights"]["license"] = "reviewed-custom"
            c["rights"]["license_evidence"] = [{"url": base + prefix + "/terms", "sha256": OTHER}]
            self.assertTrue(catalog.assess(c)["eligible"], host)
            for field in ("evidence", "license_evidence"):
                original = c["rights"][field][0]["url"]
                for path in foreign_paths:
                    with self.subTest(host=host, field=field, path=path):
                        c["rights"][field][0]["url"] = base + path
                        self.assertEqual(catalog.assess(c)["reasons"], ["RIGHTS_EVIDENCE_UNBOUND"])
                        self.assertEqual(catalog.report(c)["status"], "NEEDS_OWNER_ACTION")
                c["rights"][field][0]["url"] = original
            # An explicit author repository may bind evidence, but a bare profile cannot.
            c["author"]["page"] = base + prefix
            c["source"]["origin"] = "https://origin.example/release"
            self.assertTrue(catalog.assess(c)["eligible"], host)
            c["author"]["page"] = base
            c["source"]["origin"] = base
            c["rights"]["evidence"][0]["url"] = base
            c["rights"]["license_evidence"][0]["url"] = base
            self.assertEqual(catalog.assess(c)["reasons"], ["RIGHTS_EVIDENCE_UNBOUND"])

    def test_t2_owner_verified_digest_never_substitutes_for_retained_verification(self):
        for url in ("https://example.org/mod/v1/license", "https://third-party.example/license"):
            for verification in ("unknown", OTHER, "0" * 64):
                c = candidate()
                c["source"]["retrieval"] = {"route": "https", "url": "https://example.org/mod.zip"}
                c["rights"].update(basis="owner-verified", verification_sha256=verification)
                c["rights"]["evidence"][0]["url"] = url
                for operation in ("acquire", "modify", "translate"):
                    with self.subTest(url=url, verification=verification, operation=operation):
                        self.assertFalse(catalog.assess(c, operation)["eligible"])
                        result = catalog.report(c, operation)
                        self.assertEqual(result["status"], "NEEDS_OWNER_ACTION")
                        self.assertEqual(result["reasons"], ["RIGHTS_EVIDENCE_UNBOUND"])
                        self.assertEqual(result["rights_verification_sha256"], verification)
                        self.assertEqual(result["handoff"]["page"], c["source"]["page"])

    def test_u1_other_hosts_require_origin_segment_prefix(self):
        for host, path, foreign in (
            ("gitlab.com", "/alice/mod", "/bob/mod/LICENSE"),
            ("forum.example", "/topics/alice-release", "/topics/bob-release/license"),
        ):
            for trailing in ("", "/"):
                c = candidate()
                base = "https://" + host
                origin = base + path + trailing
                c["source"].update(origin=origin, page=origin,
                                   retrieval={"route": "https", "url": base + path + "/mod.zip"})
                # Even an author page at the foreign location must not widen the origin.
                c["author"]["page"] = base + foreign
                c["rights"]["license"] = "reviewed-custom"
                c["rights"]["evidence"][0]["url"] = origin
                c["rights"]["license_evidence"] = [{"url": origin, "sha256": OTHER}]
                for field in ("evidence", "license_evidence"):
                    for url in (origin, base + path + "/license", base + path + "/terms/license"):
                        with self.subTest(host=host, trailing=trailing, field=field, url=url):
                            c["rights"][field][0]["url"] = url
                            self.assertTrue(catalog.assess(c)["eligible"])
                            self.assertEqual(catalog.report(c)["status"], "ELIGIBLE")
                    for url in (base + foreign, base + path + "-copy/license",
                                base + path.rsplit("/", 1)[0], "https://other.example" + path + "/license"):
                        with self.subTest(host=host, trailing=trailing, field=field, url=url):
                            c["rights"][field][0]["url"] = url
                            self.assertEqual(catalog.assess(c)["reasons"], ["RIGHTS_EVIDENCE_UNBOUND"])
                            result = catalog.report(c)
                            self.assertEqual(result["status"], "NEEDS_OWNER_ACTION")
                            self.assertEqual(result["handoff"]["page"], origin)
                    c["rights"][field][0]["url"] = origin

    def test_rights_bind_exact_release_and_affected_files(self):
        for key, value, reason in (("release", "v2", "RIGHTS_RELEASE_UNBOUND"),
                                   ("files", [], "RIGHTS_FILES_UNBOUND"),
                                   ("files", [{"id": "other-file", "sha256": "a" * 64}], "RIGHTS_FILES_UNBOUND"),
                                   ("files", [{"id": "f1", "sha256": OTHER}], "RIGHTS_FILES_UNBOUND")):
            c = candidate()
            c["rights"][key] = value
            for operation in ("acquire", "modify", "translate"):
                self.assertIn(reason, catalog.assess(c, operation)["reasons"])
        c = candidate()
        c["rights"]["modify"] = "restricted"
        c["rights"]["translate"] = "unknown"
        self.assertTrue(catalog.assess(c, "acquire")["eligible"])
        self.assertFalse(catalog.assess(c, "modify")["eligible"])
        self.assertFalse(catalog.assess(c, "translate")["eligible"])
        c["rights"]["modify"] = c["rights"]["translate"] = "allowed"
        self.assertTrue(catalog.assess(c, "modify")["eligible"])
        self.assertTrue(catalog.assess(c, "translate")["eligible"])
        self.assertEqual(catalog.assess(c, "redistribute")["reasons"], ["NEVER_REDISTRIBUTE"])
        self.assertEqual(catalog.report(c, "redistribute")["redistribution"], "PROHIBITED")


if __name__ == "__main__":
    unittest.main()
