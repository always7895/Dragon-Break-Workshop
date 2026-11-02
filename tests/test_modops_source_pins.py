"""Reviewed-source pins of kept code: the byte digests of shared helpers and guards, the digest of main() with every reviewed registration
removed, and the two report-marker guard lines. They moved here, with the pin data of the functions that still exist, from the retired
generation tests (MIN-2b, 2026-10-19). Nothing is executed: the checks read tools/modops.py as text."""
import ast
import hashlib
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import modops


BASELINE_SOURCE_SHA256 = {
    "PdZipView":
        "ed3b27762820b6c3717746208824f9993bcefe2e247544993a29de8d0b0ad80d",
    "_PdWin":
        "22b0d3281076f700a57d7fd5858e0840d161a16f6261417af6c21452aab41db0",
    "_acq_free":
        "c37628795dfd84e382667f4d47fe00aaa3606b4f465657446cab3fb9cdd3d988",
    "_acq_is_link":
        "c4a0ab2567aabdb60140eedbc43f5b8480597aebcc339ac7eea6345669d9f34a",
    "_acq_key":
        "310d29a3ecbc675f58dd515ff5659b3c97afbe99da38b1085c7344c125593e38",
    "active_mods":
        "589ca2038457900064f775556e16d3a6b94f142fb615c757c503fe255cc76f8b",
    "audit_charge":
        "fafd5ee8b0a1d5f5e2721e32c5ef3fd2bd66a5d1b83b5a9204f0a0b31d7707c0",
    "audit_protected_roots":
        "14d78e488726c8da1fafda8163ed0f8cbedd58002976f6946d994d87064b06b5",
    "audit_read":
        "0d931927081aaec526bb0165fd72bc125e1b24ee875c7b50cbb01d623d5dc90e",
    "cmd_ensure_pandora":
        "c8af4813b6dbb8ce0ccc48f094854443a835081f7bd3d585acbf9954e330ea1f",
    "cmd_generate":
        "691d08fe2923ac530e9518162e55180d4873839be02a285e771380e3146765f2",
    "ensure_pandora":
        "3fcb59ab1ba13b13eb734730d016359861a38ecb71aaf07e1d66770f32af46e0",
    "ini_values":
        "c23c7046d2d04196fb7144a45a00ed6928e4d1957c2a277fd5ce6c27923fd0a3",
    "main@HEAD":
        "349eaf658626b294509c79c673c08224ce1a0d8b9f6ea9674e7de2609b64dd2b",
    "ni_key":
        "0f444a73bffb8b63446d2b2948f6272bc0894e1b5286788595b621b9ed4379c1",
    "ni_lookup":
        "9235f380d5df9db87c693cdb56d716280dac29555bf5d70a17195e9d78aca768",
    "ni_member":
        "04d62f6072f137d44337c34fe8d782b2d71f4447dea36eb8b6416fe581934b16",
    "ni_named_roots":
        "3a6e1b962bd6cfdecc501f13d72ab67b7bc500d242c9cf57f130726f22089110",
    "ni_plain_dir":
        "da3339b8743b6c3efd6c6e7bdcb024f58df39d6009c9dc4abf4ddc6508413e26",
    "ni_protected_ancestry_guard@HEAD":
        "cedad163b9111a7d6a91439aa799780a14d3692fc15357f0da50513b765bc861",
    "ni_report_guard":
        "7b215f255842da324da9ac80b449270f5450374482cb9fd8da32b18f5453426b",
    "pandora_codes":
        "3a8238b3c147495081e9aaaea9b178316f87d909efde0f14280f449a2ca0efdf",
    "pandora_destinations":
        "711a0d10bb8d844cb76d223c3f5ab040cadfc27320f1878f0b05afe4bda55f70",
    "pandora_recipe":
        "3398baf3be94eb08a8d1fee67b84582dceeada1bc8ea23800f4ef239ce744966",
    "pandora_root":
        "450b237129c908e1e2e49e0f9326a8658d4b82d5151615dc48ba03f1fc76f3ef",
    "pd_alias_proof":
        "304b65c53e9904dba1225c9c24b1b4b1e967ffd4ef53737b3ac2310ba3a06efa",
    "pd_ancestors":
        "d407a82b9e645e7f7c5ebf29fc3f27ab2170541653a33ce1dd250ccef9ec461b",
    "pd_archive_identity":
        "ebaff385546f7e7ed46c90760dba620cad8ffffeaf20ae66b9ec792bbfa8dcee",
    "pd_attempt_ruled_out":
        "955b46a445b18084629b35188c9a2ff819b456a320a363c6b5449c07422d69aa",
    "pd_budget_need":
        "250ab1ce0a64be72a61cd58131ef43428310628a4329e312943e0a76d70e8925",
    "pd_build_receipt":
        "2e9e4f40c8c424a7ed11d0c4752e880a80ae019ea4f9dbee4cf61ead3277f741",
    "pd_call":
        "a37b76314cd12d45be6ad00b6eeb2ac67c6b06e25bfde1af052df82cbd7cf5bc",
    "pd_charge":
        "007510b374bb3634657c8f96a1a00193b17391c854d0ef4c780430e199419d82",
    "pd_deadline_check":
        "8ac895e4cb12eeec8da0ef428edb4b8e1786d058458a6d481d38217ce6ab2c8b",
    "pd_dirs":
        "4559c91fdd41aeaff142cc4b19532e9822a421f19cce4b2ff154f7ef01d47c7b",
    "pd_download":
        "abc90bd1cbc3e950eb5c56c1d0a817e7a205b404b17623ef9c1af04366056591",
    "pd_extract_zip":
        "1889432b17e49c47570196d810056dc728a7f7b9f8f1a6724df4367622ddef25",
    "pd_hash_handle":
        "6fff58eb11ee3f067fc4d0deac477bc1c6a690d8aa3b6aa33ebcba9c526c1caa",
    "pd_journal_append":
        "1e748d12d54cb5c406a57657b837470fca26da2e7d83e2f24d610c77b8ee96da",
    "pd_journal_read":
        "1736e737391d8e4b14ce669e3de4a188ebc80e82343bb0114cfebdb5a8dcfbea",
    "pd_ledger_sha":
        "69e6cca09eefa239f040e44d2a8e4b6983889402427d4523f185dcf043147751",
    "pd_lock_check":
        "14d57ee1793ee2f8c1b25f274bdcdf45c9eb720c2648dd9dc2013698d0e43267",
    "pd_lock_create":
        "6a8272309d865cf08822585e9c87d305fa7171c39b6e247e0325e66525449e5f",
    "pd_lock_release":
        "96188637dfbb85a085ced9bc8097d674a7e36857be0e32312b2c8e4755d46ac1",
    "pd_make_parents":
        "5cd869d741696a371e465d93086a484944beb2f9d63e96f23b290120194b99c0",
    "pd_managed_root":
        "14a08c7e910ebc54985b020555ff5e52335e3b95218898aa108bd136e317575e",
    "pd_marker_guard":
        "1ecd2f3493feef7e0242718593e52f51b41af4ceb23afe9514d1e75dec37c341",
    "pd_member":
        "3f2149890c7ef81d1363d57f588777c3b6d1fb9c86cdceb94dfbfcfe549ff155",
    "pd_member_check":
        "447396a526657f3047c607ddba0f402ba2d4360dacb79e53c90df95b48370f52",
    "pd_observe_state":
        "0db2b15fb4c83990dcd752ec26eeefc49983b70245bb2ec39becc701c1100a94",
    "pd_paths":
        "4e1e3e33f46a097171b9ea0882e717d4a9b89d5db0b934ec09aaa248329227ff",
    "pd_plain_dir":
        "77f9a8b5482af68927ebf38a8ea7c2c529fd75d320343ccbd8e0c6a19c60295e",
    "pd_platform_ok":
        "f7e58db9aa6e075010f210f851637e3a4d35db880b5acc5a4bb6418ff7689089",
    "pd_protected_roots":
        "72fc21e0591f1b6f90c48d10df68f5f64edd3adb9e9c9b9d10d335cbc5561b31",
    "pd_provision":
        "35434bee5ddd6e834685161d1e7d9384b8d4b2d0b582208739cb10dd5c814077",
    "pd_read_body":
        "d4249424a1a0f7cdc2038afe6b166cd1f273d623dfc2f91ef73c8ecfeb36ce54",
    "pd_recipe":
        "6195ffa92062c8927ff978a311c2272eadca8570560f5b298dba3e8745ddccc6",
    "pd_recipe_check":
        "ca6805b636f1f944bdae0911de13f81f8d044f57decb38f0de5a8c92dea4c1be",
    "pd_record":
        "2523941a48f2813fef59dcdca98cabb4f6138cb2053d10e3a62a97248c801648",
    "pd_report_guard":
        "93b609342ba6a60fc05832860964c35c1459d0fb01b66bd59fe91adfd36879a2",
    "pd_report_namespace":
        "d5ca179b539e2414703c0680fa3761a0953412500a67f1a62501e8e5347f6818",
    "pd_rollback":
        "5036b93c87d15c7778f09a486428ffc808e0fb23a2da2f95b13f59e2dd18f63d",
    "pd_root_guard":
        "baf07786105757d9d96e78662893742aff48b7e4104d825097cb27326a944890",
    "pd_space":
        "3f5cd20b716a8aad481aef004d6b26ae11c752c0474300b1b68e01a0d1b987b8",
    "pd_state_signature":
        "2b251763558060f89cbecd4ed440a5c39ed15996c38f8a0a5ff7f572e9577a0e",
    "pd_units":
        "6e9bdb72fda822e3f9bc43ebb1d181ba555ef1844f43a55ee99fa6b5b5883793",
    "pd_unknown":
        "38343c3ce5b3e65727ca01e99ec35402d89d8d09503544a9ecb3c218cdacad0d",
    "pd_verify_installed":
        "36b4c822da647d4224a6b3f0bb4e78974bf731520f798b0c54edf5d09ce9842a",
    "pd_volume_check":
        "d8232e6ecb2c47023b04c828f3d36cdda1eb705badd496020ed2958ea2ace4b5",
    "pd_zip_open":
        "dba210715ca1c5b5327535d34db576948e4a6ab261d4babb55aa28448f599e66",
    "plan_json_bytes":
        "f39a6a7a29dde8ddd209c8c5c30c4fff1e2484fbea340440c651f7b625c8a17a",
    "tm_check_owned_parents":
        "1d4e10c56f28f645e174900d4b92185649fcc1e17d340e5069f6947b05d071d1",
    "tm_check_pins":
        "8c94704724c5f9dbd06238c7f7c791cc96db987bcb5e2f60835ec942776a947e",
    "tm_contains":
        "b219e0832da77f535a1a3ad000bd6c101e61f0891e61f027212eecbda58788a8",
    "tm_deadline_check":
        "5f00e2995fe92794b0c694fb492bb5ff5abd45ca7175e07a41d2ce81ff1b2405",
    "tm_inventory_sha":
        "45ed3af4b2da14c6c3b4f09c6fda74ba13443caffc9b2ab6301a909d707e903e",
    "tm_journal_append":
        "bc5961dce7039615c83dac237027ec32b89f34e290b9e62aa857dd7679f3752a",
    "tm_ledger_rollback":
        "53b79b1aada6211a34de2200eb96c45d6552fcf8e9c54e33180f34f4919d028b",
    "tm_list_names":
        "60876ac3dc0e4e21657773dcba353629f756148d2066afc9b285244705480d3a",
    "tm_mkdir_owned":
        "1284ab8e497663d3efd5a8c6d5c281eb529acf20cf4269d509ed4006040fd2ff",
    "tm_pin_existing":
        "a0da343b80366faf0c5d6248552cc6bc5b2ea78e87053accf288ed2f3a4188ce",
    "tm_plain_chain":
        "99dcabefb39eb1be51d2ff1691eb45bbfaada6f080b22e7dda4b743077f9d6f1",
    "tm_plain_file":
        "0ba00b3dc0e1fc885ecd07a3691898b03bbddcea4be3bf1e83a359a9cc217f96",
    "tm_state_dir":
        "479d137541372b9c1e3e2e6071a3e66dd44ee548de13b4bd60efd399b2fa89e0",
    "tm_strict_equal":
        "88589756fde3a391351960dada1a3026a42e1001d4eeade0b21765a84d7d5504",
    "tm_verify_tree":
        "1dfaf7217a3a1b997448dfe508000cc7b2a6b3cfa22b5b04c5cac5b88cffebd7",
    "tm_write_new":
        "c243163f2edeafe4a4b24332c8854586dd27573ecf51c1818db16b67bad93242",
    "verify_pandora_log":
        "eeba5020f2bbdbcf90faff357045c97f288cadfa868b7dff601e408857d6d1f8",
}


# Versioned allowances; retain every historical baseline above. Review records under private-evidence/reviews/.
REVIEWED_SOURCE_SHA256 = {
    # The candidate-intake parser exemption (ADDED_INTAKE) was retired by MIN-1 (2026-10-19) together with the command.
    # Other main changes are CLI registrations of the 2026-10-05/06 slices.
    # Exact remaining bytes stay pinned; any further change fails, including changes to the report-marker guard lines checked below.
    # MIN-1 (2026-10-19): the seven candidate-curation parsers (discover-candidates, review-candidates, prepare-candidate-review,
    # research-candidates, compose-candidates, plan-candidate-lifecycle, and the already-stripped candidate-intake) left main(); the previous pin was
    # 3bccabf44a69499b37f23ac44940d051fbbb722f20f271a7bef7eff0602c91b0 and differed from this one by exactly those parser lines.
    # MIN-2a (2026-10-19): the trial-feedback, inspect-trial-feedback and observe-trial-feedback parsers left main() together with its observe-trial-feedback
    # special cases (the write_report reset and the command exemption of the two report-marker guard lines); the previous pin was
    # a41533e2623a4cee3afd77e2f56736fea8f7dd7e3d0c6fbd91400c94cc7dedf8 and differed from this one by exactly those parser and special-case lines.
    # MIN-2b (2026-10-19): the admit-generated-artifact, patch-trial-overrides, materialize-trial-inputs, run-generation-context and package-generation-output
    # parsers, the --admission options of install-new-modlist, audit-new-trial and the two localization commands, and (already stripped from the
    # pinned text before) the prepare-generation-context parser left main(); the previous pin was
    # 11fa3e1272a4dadc3a2966376d8097d6650f0e38e31b822f98cc8b994bbf2b87 and differed from this one by exactly those 117 deleted lines (no line was added or
    # changed), which is also why the strip of the prepare-generation-context parser below no longer exists.
    "main@WORKTREE-20261006": "82281cf13d05524b0c10e6bb21d2e548d001119f10ac71ddc3b4f8f7c161fb72",
    # AUTO-S6a (private-evidence/reviews/auto-all-20261024/review-s6a-1..3, review-s6a-pin): for INSTALL the report guard requires the current
    # plan seal before its no-report return and before installing the writer, and the lambda report writer was replaced by a publish() wrapper
    # that requires the seal before and after plan_write; no other line changed.
    "ni_report_guard": "215272563bb2c7293b4bf2285efcbba1eb53976ac6e70c135bba8da0b2279696",
    # audit-ancestry-20261006/RESULT.md: check target MO2 ancestry before the INI read.
    "audit_protected_roots": "1ab01aab7af6181fbcbbc9ac3a98bf26e66bd0b9067f9a6db499880bc770bd5d",
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class UnchangedCodeTests(unittest.TestCase):
    ADDED_GUARD = ('        if probe(ancestor / GENERATION_MARKER_NAME):\n'
                   '            detail = "--report must not be inside a generation root" if label == "--report" else f"{label} is inside a generation root"\n'
                   '            ni_fail(f"{prefix}_OUTPUT_UNSAFE", detail)\n')
    ADDED_MAIN = '            gx_marker_guard(args.report, "GENERATION_REPORT_IN_ROOT", "--report")\n'
    ADDED_MAIN_2 = '                gx_marker_guard(args.report, "GENERATION_REPORT_IN_ROOT", "--report")\n'
    # Explicitly pin the two report-marker guard lines of main() without any command exemption, including their comments.
    REPORT_GUARD_LINES = (
        '        if args.report and (not guard or _plan_path_spelling(str(args.report)) is None):  # a guarded command refuses other spellings itself\n',
        '        if args.report and (not guard or _plan_path_spelling(str(args.report)) is None):  # the report may have been retargeted while the command ran; checked again before either writer\n',
    )
    # Admit only this opt-in diagnostic parser line; all guards and remaining main bytes stay pinned.
    ADDED_RECORDS = '    p.add_argument("--record-overrides", action="store_true", help="report raw loose-plugin override chains; diagnostic only")\n'
    # Independent review admission: require each exact automatic-frame declaration once; no hash regeneration.
    ADDED_AUTO_FRAMES = (
        '    p.add_argument("--auto-frames-requested", action="store_true", help="automatic capture was explicitly requested; missing/invalid data is an error")\n',
        '    p.add_argument("--auto-frames-receipt", help="receipt from the owned PresentMon collector")\n',
    )
    # EL1: private-evidence/reviews/existing-list-packed-zhtw-20261006.
    # Only these two standalone parser additions are removed; the existing main hash stays unchanged.
    ADDED_ZHTW_PACKED = (
        '    p.add_argument("--packed", action="store_true", help="also discover loaded mod BSA translation files (runtime-unqualified)")\n',
        '    p.add_argument("--packed", action="store_true", help="include mod BSA translation files; required again when importing their bound rows")\n',
    )
    # Autonomy S1 read-only status (private-evidence/reviews/autonomy-s1-20261007; PLAN-R4 §S1.7): exactly these parser bytes.
    ADDED_AUTONOMY_STATUS = (
        '    p = sub.add_parser("autonomy-status", help="read-only autonomy policy, unsigned-HEAD binding and consent status")\n',
        '    p.add_argument("--json", help="also write the status JSON here"); p.set_defaults(func=cmd_autonomy_status)\n',
    )
    # route-1 (private-evidence/reviews/delegated-route-20261019, route-state): the read-only parser of the delegated launcher route's clean-start fact; exactly these bytes.
    ADDED_ROUTE_STATE = (
        '    p = sub.add_parser("route-state", help="read-only: does the current skse64.log equal the copy in exactly one autopilot launch folder (the delegated launcher route\'s clean-start fact); writes only its new --json document")\n',
        '    p.add_argument("--data", required=True, help="the launcher data folder (an absolute path)"); p.add_argument("--json", required=True, help="new file for the route-state document")\n',
        '    p.set_defaults(func=cmd_route_state)\n',
    )
    # AUTO-S1 (private-evidence/reviews/auto-all-20261024/TASK-S1.md): the read-only inventory command; exactly these parser bytes.
    ADDED_HARDWARE_INVENTORY = (
        '    p = sub.add_parser("hardware-inventory", help="read-only inventory of this PC, its machine fingerprint and the default performance objective")\n',
        '    p.add_argument("--out", help="write the inventory to this new file (never replaces an existing one)")\n',
        '    p.add_argument("--pin-ms", type=float, help="optional owner pin: a frame-time target that may only be tighter than the derived one")\n',
        '    p.set_defaults(func=cmd_hardware_inventory, guard=inventory_destinations)\n',
    )
    # AUTO-S1b (private-evidence/reviews/auto-all-20261024/TASK-S1b.md): the read-only supported-runtime command; exactly these parser bytes.
    ADDED_SUPPORTED_RUNTIME = (
        '    p = sub.add_parser("supported-runtime", help="read-only exact OS/game qualification and machine-bound configuration alternatives")\n',
        '    p.set_defaults(func=cmd_supported_runtime, guard=inventory_destinations, out=None)\n',
    )
    # AUTO-FONT (private-evidence/reviews/auto-all-20261024/exec-font/TASK-FONT.md): the private font-store command; exactly these parser bytes.
    ADDED_FONT_STORE = (
        '    p = sub.add_parser("font-store", help="private exact-byte font import, local row selection and unadmitted inspection proposal")\n',
        '    actions = p.add_subparsers(dest="font_action", required=True)\n',
        '    q = actions.add_parser("import"); q.add_argument("--from", dest="from_path", required=True); q.set_defaults(func=cmd_font_store)\n',
        '    q = actions.add_parser("select"); q.add_argument("row_id"); q.set_defaults(func=cmd_font_store)\n',
        '    q = actions.add_parser("inspect"); q.add_argument("--from", dest="from_path", required=True); q.set_defaults(func=cmd_font_store)\n',
        '    q = actions.add_parser("list"); q.set_defaults(func=cmd_font_store)\n',
    )
    # AUTO-S4 (private-evidence/reviews/auto-all-20261024/TASK-S4.md): the read-only select-candidates command; exactly these parser bytes.
    ADDED_SELECT_CANDIDATES = (
        '    p = sub.add_parser("select-candidates", help="read-only hardware-bound S3 proposal; stdout only, never a sealed plan")\n',
        '    p.add_argument("--input", required=True, help="selection request JSON with immutable machine, runtime and measured cost evidence")\n',
        '    p.set_defaults(func=cmd_select_candidates, guard=selection_destinations)\n',
    )
    # AUTO-S5 (private-evidence/reviews/auto-all-20261024/TASK-S5.md): the standalone selected-tools command; exactly these parser bytes.
    ADDED_SELECTED_TOOLS = (
        '    p = sub.add_parser("selected-tools", allow_abbrev=False, help="standalone selected-tool admission and seal; no autopilot cutover")\n',
        '    p.add_argument("--run-root", required=True, help="existing toolkit-owned selected run; fixed stored S4 artifacts only")\n',
        '    p.add_argument("--action", required=True, choices=("validate", "provision", "seal", "verify"))\n',
        '    p.set_defaults(func=cmd_selected_tools, guard=selection_destinations)\n',
    )
    # AUTO-S6a (private-evidence/reviews/auto-all-20261024/review-s6a-1..3): the two plan-seal options, added once each to acquire-new-modlist and
    # install-new-modlist; exactly these bytes, each occurring exactly twice.
    ADDED_PLAN_SEAL = (
        '    p.add_argument("--sealed-root", help="owned selected-tool root containing the current immutable S5 seal")\n',
        '    p.add_argument("--seal-sha256", help="SHA256 of the full canonical S5 seal document")\n',
    )
    PLAN_SEAL_REGISTRATIONS = (
        '    p.set_defaults(func=cmd_acquire_new_modlist, guard=acquire_destinations)\n',
        '    p.set_defaults(func=cmd_install_new_modlist, guard=install_destinations)\n',
    )
    # AUTO-S6a: a refused report (exit 5) carries its diagnostic stage document to the owned coordinator; exactly these bytes replace the exit
    # (the main segment ends without a newline).
    ADDED_FAILURE_REPORT = (
        '    try:\n'
        '        sys.exit(code or legacy)\n'
        '    except SystemExit as exc:\n'
        '        if code == 5:\n'
        '            # Diagnostic data only: the owned coordinator may retain this in its\n'
        '            # reserved failure journal when a fresh guard refused the report.\n'
        '            exc.modops_failure_report = stage.to_json()\n'
        '        raise'
    )
    # private-evidence/reviews/autonomy-s2-20261007/IMPLEMENT-TASK.md + PLAN-R3 P2-2:
    # Only these two diagnostic parser lines; retain every existing main/helper pin.
    ADDED_AUTONOMY_INSPECT = (
        '    p = sub.add_parser("autonomy-inspect", help="diagnostic only; not admission evidence"); p.add_argument("--archive", required=True)\n',
        '    p.add_argument("--nexus-mod", type=int); p.add_argument("--nexus-file", type=int); p.add_argument("--scan", action="store_true"); p.add_argument("--json"); p.set_defaults(func=cmd_autonomy_inspect)\n',
    )
    # S3-3b R6 product integration: remove only these exact new parser lines; retain the historical main pin.
    ADDED_AUTOPILOT = (
        '    p = sub.add_parser("autopilot", allow_abbrev=False, help="downloads-only trial autopilot; off until the owner enables it in the policy and the user consents; no resume")\n',
        # S5a-3: the four run options are no longer argparse-required; cmd_autopilot enforces them (same message) unless --verify-launch-marker is given.
        '    p.add_argument("--run"); p.add_argument("--downloads"); p.add_argument("--target-mo2"); p.add_argument("--trial")\n',
        '    p.add_argument("--runtime", default=version_text(RUNTIME_1_7_104), help="game runtime (default 1.7.104; specify your target version)")\n',
        '    p.add_argument("--report", default=argparse.SUPPRESS, help="optional new redacted JSON summary outside protected roots; full reports stay in --run")\n',
        # S6b R3 exact parser body; textual undo retains the qualified main hash.
        '    def series_spent_integer(text):\n',
        '        if not re.fullmatch(r"0|[1-9][0-9]{0,12}", text) or int(text) > 1 << 42:\n',
        '            raise argparse.ArgumentTypeError("series spend must be a canonical integer from 0 through 2^42")\n',
        '        return int(text)\n',
        '    for counter in ("network-requests", "network-bytes", "nexus-requests", "disk-bytes"):\n',
        '        p.add_argument("--series-spent-" + counter, type=series_spent_integer, help="spend by earlier launcher series members; all four or none")\n',
        # AUTO-S0 repair (D8): the optional further budget items of a carried series (download bytes, attempts, exclusions, stage seconds); textual undo retains the qualified main hash.
        '    for counter in ("download-bytes", "attempts", "exclusions", "stage-seconds"):\n',
        '        p.add_argument("--series-spent-" + counter, type=series_spent_integer, help="optional further spend carried to a new run (only with all four counters)")\n',
        '    p.set_defaults(func=cmd_autopilot, guard=lambda args: setattr(args, "write_report", None), series_spent_error=p.error)\n',
    )
    ADDED_S6B_SERIES_LEDGER = (
        '    p.add_argument("--series-ledger", help="exact ledger file of the preceding owned run; requires all eight spend counters")\n',
        '    p.add_argument("--series-ledger-sha256", help="SHA256 of the exact predecessor ledger file bytes")\n',
        '    p.add_argument("--series-ledger-series", help="canonical predecessor ledger series SHA256")\n',
    )
    ADDED_S6B_PRIOR_QUALIFICATION = (
        '    p.add_argument("--prior-qualification-sha256", help="prior qualification digest from the validated launcher transfer; checked again at S4")\n',
    )
    ADDED_S6B_OWNER_HANDOFF = (
        '    p.add_argument("--owner-handoff-sha256", help="exact handoff digest selected from the bound predecessor index; fresh run and trial only")\n',
    )
    # S5a-0a (private-evidence/reviews/autonomy-s5a-20261009): the read-only dedicated-instance parser; exactly these bytes.
    ADDED_DEDICATED_INSTANCE = (
        '    p = sub.add_parser("dedicated-instance", help="read-only check of the dedicated MO2 instance for observed launches, or a manifest of its tree; writes no marker")\n',
        '    p.add_argument("action", choices=("check", "tree")); p.add_argument("--target", required=True, help="the dedicated MO2 instance (autopilot_mo2_root)")\n',
        '    p.add_argument("--for-mark", action="store_true", help="check only: the marker must be absent; print the values a marker would hold")\n',
        '    p.add_argument("--json", help="check only: write the verdicts here"); p.add_argument("--out", help="tree only: new manifest file")\n',
        '    p.set_defaults(func=cmd_dedicated_instance, guard=dedicated_instance_guard)\n',
    )
    # S5a-3 (private-evidence/reviews/autonomy-s5a-20261009): the read-only launch-marker verification options of `autopilot`; exactly these bytes.
    ADDED_VERIFY_LAUNCH_MARKER = (
        '    p.add_argument("--verify-launch-marker", metavar="RUN_DIR", help="read-only: verify the pending launch-restore marker against this run\'s launch plan; takes only --session and --json")\n',
        '    p.add_argument("--session", help="with --verify-launch-marker: the producer\'s proven owned-job session"); p.add_argument("--json", help="with --verify-launch-marker: new file for the verdict")\n',
    )
    # S5a-3b (private-evidence/reviews/autonomy-s5a-20261009): the owner-started recovery options of `autopilot`; exactly these bytes.
    ADDED_RECOVER_LAUNCH = (
        '    p.add_argument("--recover-launch", metavar="RUN_DIR", help="owner-started rollback of a dead observed-launch run: restore the dedicated MO2 instance, then remove its pending marker; takes only --out")\n',
        '    p.add_argument("--out", help="with --recover-launch: new folder for the recovery record")\n',
    )
    # S5a-0b (private-evidence/reviews/autonomy-s5a-20261009): the observed-launch request flag of `autopilot`; exactly this byte sequence.
    ADDED_OBSERVED_LAUNCH = (
        '    p.add_argument("--observed-launch", action="store_true", help="request one observed launch of the new trial in the owner-marked dedicated MO2 instance; off until the owner enables it; never together with --series-spent-*")\n',
    )
    # private-evidence/reviews/autonomy-s3-20261007/IMPLEMENT-S3-1b-TASK.md (planner slice): exact additions only;
    # undo them and the guard dispatch to retain the original main digest, including every historical exemption.
    ADDED_AUTOMATED_PLAN = (
        '    p.add_argument("--facts", help="bound modops.autonomy-facts.v1 bundle (automated catalogues only)")\n',
        '    p.add_argument("--sources", help="read-only directory of captures named by --facts (automated catalogues only)")\n',
    )
    # private-evidence/reviews/autonomy-s3-20261007/IMPLEMENT-S3-1b-PART2-TASK.md: acquire input additions only.
    ADDED_AUTOMATED_ACQUIRE = (
        '    p.add_argument("--facts", help="bound facts bundle for automated acquisition only")\n',
        '    p.add_argument("--sources", help="read-only capture directory for automated acquisition only")\n',
    )
    # private-evidence/reviews/autonomy-s3-20261007/IMPLEMENT-S3-1b-PART3-TASK.md: exact install/audit inputs.
    ADDED_AUTOMATED_INSTALL_AUDIT = (
        '    p.add_argument("--facts", help="bound facts bundle for automated installation only")\n',
        '    p.add_argument("--sources", help="read-only capture directory for automated installation only")\n',
        '    p.add_argument("--facts", help="receipt-bound facts bundle for automated audit only")\n',
        '    p.add_argument("--sources", help="read-only capture directory for automated audit only")\n',
        '    p.add_argument("--request", help="receipt-bound request for automated catalogue recomputation only")\n',
    )

    # G4a (private-evidence/reviews/gap-slices-20261019, DESIGN-G4 r5 3.4, 7.3, 8; T31): the optional parser flags of the two localization commands that carry the autopilot's
    # automated mode (the receipt-bound facts, sources and request, as audit-new-trial takes them) and the formal baseline the run bound; exactly these bytes. They are
    # inside the loop that registers both commands, so each text occurs once in main(); undoing them retains the qualified main digest. The commands stay refused for an
    # automated catalogue without --facts (tests/test_modops_autonomy_pipeline.py::NonAdmissibleTests).
    ADDED_LOCALIZE_AUTOMATED = (
        '        p.add_argument("--facts", help="receipt-bound facts bundle: the automated mode of the autopilot\'s localization stages only (G4a)")\n',
        '        p.add_argument("--sources", help="read-only capture directory named by --facts: the automated mode of the autopilot\'s localization stages only (G4a)")\n',
        '        p.add_argument("--request", help="receipt-bound request for the automated recomputation: the automated mode of the autopilot\'s localization stages only (G4a)")\n',
        '        p.add_argument("--formal-baseline-path", help="the formal-save baseline the autopilot run bound (G4a); needs --formal-baseline-sha256, mutates no environment")\n',
        '        p.add_argument("--formal-baseline-sha256", help="SHA256 of that baseline; a different file is refused (G4a)")\n',
    )

    # PIN-S6b-1-R7.md and review-s6b-1-7: admit only the exact S6b segment bytes.
    S6B1_SEALED = {'main': 'cfb5a6343fc94adcc4e76c80c43b702cb4e5cdec1b03ea4cb7656d5c8cfcaf08',
     'pd_download': '3be0b1e3e4aedf9c33d28bedcce4152d354c101651260961ff4479e4e79bc77e'}
    S6B1_PD_CHANGES = [('            acq_check_stop()\n'
      '            acq_charge(attempts=1, disk_bytes=size)  # the shared ledger first: this attempt and its exact disk reservation\n',
      '',
      1),
     ('                try:\n'
      '                    acq_charge(network_bytes=len(block), download_bytes=len(block))\n'
      '                except _AcqStop as exc:\n'
      '                    raise ModopsError(exc.code, f"{exc.status}: {exc}", exc.status) from None\n',
      '',
      1)]
    ADDED_S6B1_ACQUIRE = (
        '    p.add_argument("--budget-ledger", help="the durable acquisition budget ledger of this series (created with a carried baseline by the run\'s owner); without it an ephemeral uncapped ledger is used")\n',
        '    p.add_argument("--budget-ledger-sha256", help="the exact current SHA256 of --budget-ledger\'s document that the run is bound to; any other ledger file is refused")\n',
        '    p.add_argument("--budget-carried-from", help="the predecessor digest the run\'s journal binds to --budget-ledger, or none for a series-first ledger; any other ledger is refused")\n',
    )

    def s6b1_pd_undo(self, text, *, sealed=True):
        if sealed:
            self.assertEqual(sha(text.encode("utf-8")), self.S6B1_SEALED["pd_download"])
        for addition, previous, count in self.S6B1_PD_CHANGES:
            self.assertEqual(sum(text.startswith(addition, pos) for pos in range(len(text))
                                 if pos == 0 or text[pos - 1] == "\n"), count, addition)
            text = ("\n" + text).replace("\n" + addition, "\n" + previous)[1:]
        return text

    @classmethod
    def setUpClass(cls):
        text = Path(modops.__file__).read_text("utf-8")
        cls.source = text
        cls.nodes = {n.name: n for n in ast.parse(text).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}

    def segment(self, name):
        return ast.get_source_segment(self.source, self.nodes[name])

    def test_every_qualified_helper_is_byte_identical_to_the_recorded_baseline(self):
        self.assertGreaterEqual(len(BASELINE_SOURCE_SHA256), 88)
        for name, digest in BASELINE_SOURCE_SHA256.items():
            if name.endswith("@HEAD"):
                continue
            with self.subTest(name):
                text = self.segment(name)
                if name == "pd_download":
                    text = self.s6b1_pd_undo(text)
                self.assertEqual(sha(text.encode("utf-8")), REVIEWED_SOURCE_SHA256.get(name, digest))

    def test_the_two_shared_guards_changed_only_by_their_added_marker_lines(self):
        guard = self.segment("ni_protected_ancestry_guard")
        self.assertIn(self.ADDED_GUARD, guard)
        self.assertEqual(sha(guard.replace(self.ADDED_GUARD, "", 1).encode("utf-8")), BASELINE_SOURCE_SHA256["ni_protected_ancestry_guard@HEAD"])
        main = self.segment("main")
        for declaration in self.ADDED_S6B_SERIES_LEDGER + self.ADDED_S6B_PRIOR_QUALIFICATION + self.ADDED_S6B_OWNER_HANDOFF:
            self.assertEqual(main.splitlines(keepends=True).count(declaration), 1)
            main = main.replace(declaration, "", 1)
        self.assertEqual(sha(main.encode("utf-8")), self.S6B1_SEALED["main"])
        for guard_line in self.REPORT_GUARD_LINES:
            self.assertEqual(main.splitlines(keepends=True).count(guard_line), 1, guard_line)
        self.assertEqual(main.count("gx_marker_guard("), 2)
        stripped = main.replace(self.ADDED_MAIN, "", 1).replace(self.ADDED_MAIN_2, "", 1)
        self.assertEqual(stripped.count(self.ADDED_RECORDS), 1)
        stripped = stripped.replace(self.ADDED_RECORDS, "", 1)
        for declaration in self.ADDED_S6B1_ACQUIRE + self.ADDED_AUTO_FRAMES + self.ADDED_ZHTW_PACKED + self.ADDED_AUTONOMY_STATUS + self.ADDED_AUTONOMY_INSPECT + self.ADDED_AUTOPILOT + self.ADDED_VERIFY_LAUNCH_MARKER + self.ADDED_RECOVER_LAUNCH + self.ADDED_OBSERVED_LAUNCH + self.ADDED_DEDICATED_INSTANCE + self.ADDED_ROUTE_STATE + self.ADDED_LOCALIZE_AUTOMATED + self.ADDED_AUTOMATED_PLAN + self.ADDED_AUTOMATED_ACQUIRE + self.ADDED_AUTOMATED_INSTALL_AUDIT + self.ADDED_HARDWARE_INVENTORY + self.ADDED_SUPPORTED_RUNTIME + self.ADDED_FONT_STORE + self.ADDED_SELECT_CANDIDATES + self.ADDED_SELECTED_TOOLS:
            self.assertEqual(stripped.splitlines(keepends=True).count(declaration), 1)
            stripped = stripped.replace(declaration, "", 1)
        for declaration in self.ADDED_PLAN_SEAL:
            self.assertEqual(stripped.splitlines(keepends=True).count(declaration), 2)
        seal_pair = "".join(self.ADDED_PLAN_SEAL)
        for registration in self.PLAN_SEAL_REGISTRATIONS:  # each pair stays directly before its own command's registration
            self.assertEqual(stripped.count(seal_pair + registration), 1, registration)
            stripped = stripped.replace(seal_pair + registration, registration, 1)
        self.assertEqual(stripped.count(self.ADDED_FAILURE_REPORT), 1)
        stripped = stripped.replace(self.ADDED_FAILURE_REPORT, "    sys.exit(code or legacy)", 1)
        guard = '    p.set_defaults(func=cmd_plan_new_modlist, guard=new_plan_destinations)\n'
        self.assertEqual(stripped.count(guard), 1)
        stripped = stripped.replace(guard, guard.replace("new_plan_destinations", "plan_destinations"), 1)
        export_guard = 'p.set_defaults(func=cmd_catalog_export, guard=catalog_export_destinations)'
        self.assertEqual(stripped.count(export_guard), 1)
        stripped = stripped.replace(export_guard, 'p.set_defaults(func=cmd_catalog_export)', 1)
        self.assertEqual(sha(stripped.encode("utf-8")), REVIEWED_SOURCE_SHA256["main@WORKTREE-20261006"])

    def test_s6b1_allowance_refuses_extra_and_altered_lines(self):
        pd = self.segment("pd_download")
        self.assertEqual(sha(self.s6b1_pd_undo(pd).encode("utf-8")), BASELINE_SOURCE_SHA256["pd_download"])
        with self.assertRaises(AssertionError):
            self.s6b1_pd_undo(pd + "\n    # unreviewed")
        self.assertNotEqual(sha(self.s6b1_pd_undo(pd + "\n    # unreviewed", sealed=False).encode("utf-8")),
                            BASELINE_SOURCE_SHA256["pd_download"])
        for addition, _, count in self.S6B1_PD_CHANGES:
            self.assertEqual(("\n" + pd).count("\n" + addition), count)
            for mutated in (pd.replace(addition, "", 1), pd.replace(addition, addition + addition, 1)):
                with self.assertRaises(AssertionError):
                    self.s6b1_pd_undo(mutated, sealed=False)
        original = self.segment
        main = original("main")
        for line in self.ADDED_S6B1_ACQUIRE:
            self.assertEqual(main.splitlines(keepends=True).count(line), 1)
            for changed in (line.replace("help=", "help_changed=", 1), line + line, line + "    # unreviewed\n"):
                mutated = main.replace(line, changed, 1)
                with mock.patch.object(self, "segment", side_effect=lambda name: mutated if name == "main" else original(name)):
                    with self.assertRaises(AssertionError):
                        self.test_the_two_shared_guards_changed_only_by_their_added_marker_lines()
                    # Bypass only the new outer digest: exact counts and the older digest must still refuse.
                    with mock.patch.dict(self.S6B1_SEALED, {"main": sha(mutated.encode("utf-8"))}):
                        with self.assertRaises(AssertionError):
                            self.test_the_two_shared_guards_changed_only_by_their_added_marker_lines()

    def test_later_registrations_do_not_relax_guard_or_main_protection(self):
        original = self.segment
        main = original("main")
        for old, new in ((self.ADDED_MAIN, ""),
                         *((line, replacement) for line in self.ADDED_S6B_SERIES_LEDGER + self.ADDED_S6B_PRIOR_QUALIFICATION + self.ADDED_S6B_OWNER_HANDOFF
                           for replacement in ("", line + line, line + '    p.add_argument("--enable", action="store_true")\n')),
                         *((line, line + '    p.add_argument("--unreviewed-packed-option", action="store_true")\n')
                           for line in self.ADDED_ZHTW_PACKED),
                         *((line, line.replace('read-only', 'writable', 1)) for line in self.ADDED_AUTONOMY_STATUS[:1]),
                         *((line, line + '    p.add_argument("--enable", action="store_true")\n') for line in self.ADDED_AUTONOMY_STATUS[1:]),
                         *((line, line.replace('diagnostic only', 'admission', 1)) for line in self.ADDED_AUTONOMY_INSPECT[:1]),
                         *((line, line + '    p.add_argument("--enable", action="store_true")\n') for line in self.ADDED_AUTONOMY_INSPECT[1:]),
                         *((line, line + '    p.add_argument("--unbound-facts", action="store_true")\n') for line in self.ADDED_AUTOMATED_PLAN + self.ADDED_AUTOMATED_ACQUIRE + self.ADDED_AUTOMATED_INSTALL_AUDIT),
                         *((line, line + '    p.add_argument("--enable", action="store_true")\n') for line in self.ADDED_DEDICATED_INSTANCE + self.ADDED_VERIFY_LAUNCH_MARKER + self.ADDED_RECOVER_LAUNCH + self.ADDED_OBSERVED_LAUNCH + self.ADDED_ROUTE_STATE + self.ADDED_LOCALIZE_AUTOMATED + self.ADDED_HARDWARE_INVENTORY + self.ADDED_SUPPORTED_RUNTIME + self.ADDED_FONT_STORE + self.ADDED_SELECT_CANDIDATES + self.ADDED_SELECTED_TOOLS),
                         *((line, line + '    p.add_argument("--enable", action="store_true")\n') for line in self.ADDED_PLAN_SEAL),
                         *((line, "") for line in self.ADDED_PLAN_SEAL),
                         *(("".join(self.ADDED_PLAN_SEAL) + line, line + "".join(self.ADDED_PLAN_SEAL)) for line in self.PLAN_SEAL_REGISTRATIONS),
                         ('            exc.modops_failure_report = stage.to_json()\n', '            exc.modops_failure_report = stage.to_json()\n            code = 0\n'),
                         ('guard=catalog_export_destinations', 'guard=plan_destinations'),
                         ('guard=new_plan_destinations', 'guard=plan_destinations'),
                         ('            pd_marker_guard(args.report, "PANDORA_REPORT_IN_TOOL_ROOT", "--report")\n', ""),
                         *((line, line.replace('if args.report and', 'if args.cmd != "hardware" and args.report and', 1))
                           for line in self.REPORT_GUARD_LINES)):
            with self.subTest(mutation=old), mock.patch.object(self, "segment", side_effect=lambda name: main.replace(old, new, 1)
                                                             if name == "main" else original(name)):
                with self.assertRaises(AssertionError):
                    self.test_the_two_shared_guards_changed_only_by_their_added_marker_lines()



class ForbiddenHelperTests(unittest.TestCase):
    """The reduced form of the retired generation test of the same name. The `gx_` functions are gone except `gx_marker_guard`, the
    generation-root marker guard that every command's report still passes through; it keeps the same bounds: no unbounded helper,
    no process, no environment access, no argument-less read, no dynamic code."""

    FORBIDDEN_NAMES = {"sha256_file", "ni_archive", "_Acquirer", "acquire_cache_root", "acquire_local_index", "shutil", "subprocess",
                       "ini_values", "tm_copy_bounded", "pandora_codes", "ctypes", "Popen"}
    FORBIDDEN_ATTRS = {"rglob", "glob", "iterdir", "read_bytes", "read_text", "walk", "copytree", "rmtree", "copyfile", "extract",
                       "extractall", "system", "popen", "Popen", "scandir", "startfile", "environ", "getenv", "putenv", "environb"}

    @classmethod
    def setUpClass(cls):
        text = Path(modops.__file__).read_text("utf-8")
        cls.definitions = [n for n in ast.parse(text).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
        cls.functions = {n.name: n for n in cls.definitions if n.name.startswith("gx_")}

    def test_the_generation_code_that_remains_is_exactly_the_marker_guard_defined_once(self):
        self.assertEqual(set(self.functions), {"gx_marker_guard"})
        self.assertEqual([n.name for n in self.definitions].count("gx_marker_guard"), 1)

    def test_the_generation_code_never_reaches_an_unbounded_helper_or_starts_a_process(self):
        self.assertIn("gx_marker_guard", self.functions)
        for name, node in self.functions.items():
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name):
                    self.assertNotIn(sub.id, self.FORBIDDEN_NAMES, f"{name} uses {sub.id}")
                if isinstance(sub, ast.Attribute):
                    self.assertNotIn(sub.attr, self.FORBIDDEN_ATTRS, f"{name} uses .{sub.attr}")
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and sub.func.attr == "read":
                    self.assertTrue(sub.args or sub.keywords, f"{name} calls an argument-less .read()")
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id in ("eval", "exec", "__import__"):
                    self.fail(f"{name} calls {sub.func.id}")


if __name__ == "__main__":
    unittest.main()
