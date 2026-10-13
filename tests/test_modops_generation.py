"""prepare-generation-context (phase A, file only): the pinned A0 facts, the strict receipt and ownership state machine, bounded
reads, the exact content-byte ledger, the three-stage volume proof, ledgered authored writes and protection. Everything is
synthetic: an invented Pandora payload and invented materialized inputs in a temporary folder, plus (in the command tests) the real
planner, installer and materializer over invented archives. Nothing is executed: no payload program, .NET host, compiler,
generator, MO2, game or network, and no real tool root, trial, profile or save is read or written."""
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
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import modops, run, tree_hashes
from test_modops_pandora import Case, CountingFile, Response, junction, RECIPE_ID, snapshot, synthetic_files
from test_modops_materialize import MatFixture, codes_of
from test_modops_newplan import tree

WINDOWS = os.name == "nt"
EMPTY = hashlib.sha256(b"").hexdigest()
A0_PINS_SHA256 = "b0d10ac11f9cc464b7131b39fd193f4d6adf3b8150787c7572e068960dc12d68"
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
    "cmd_materialize_trial_inputs":
        "92348ecb84a6a1180065db6c1a635831186c4f17d1d56be72f447d78e1a71914",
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
    "tm_audit_collision_paths":
        "762f1571ea1669597dc7b62101f98b73f7ab15503c6ad367f6186a4795dc7ffe",
    "tm_audit_gate":
        "5d6c0f34858e7e7e04c84d73e0bc8e46e9f7a448d42ffbe93b10316372f5f1ac",
    "tm_build_receipt":
        "9dd60e322560bbb80439983b4762ece71f16667af48d26538734bc17ab23393c",
    "tm_check_owned_parents":
        "1d4e10c56f28f645e174900d4b92185649fcc1e17d340e5069f6947b05d071d1",
    "tm_check_pins":
        "8c94704724c5f9dbd06238c7f7c791cc96db987bcb5e2f60835ec942776a947e",
    "tm_contains":
        "b219e0832da77f535a1a3ad000bd6c101e61f0891e61f027212eecbda58788a8",
    "tm_copy_bounded":
        "f3dfb0050a9de9e9a4ac4eb9e7573f722a14a05d42e95212da426887d5c533ff",
    "tm_deadline_check":
        "5f00e2995fe92794b0c694fb492bb5ff5abd45ca7175e07a41d2ce81ff1b2405",
    "tm_hash_budget":
        "179a80b034838cb746b7ae07ab0693f98a79853f3f1f3f24261208a29bebc9b8",
    "tm_identity":
        "98fb70029a253f207a8a469f6e89d52e24f04f7803c4cca1c844bee9859d614e",
    "tm_in_scope":
        "19d6647c3c5f1f14c3061596afe40046ef3418500fc55d89558ed6bc2fa29518",
    "tm_inventory_sha":
        "45ed3af4b2da14c6c3b4f09c6fda74ba13443caffc9b2ab6301a909d707e903e",
    "tm_journal_append":
        "bc5961dce7039615c83dac237027ec32b89f34e290b9e62aa857dd7679f3752a",
    "tm_journal_read":
        "a25f4c2d35a82000958ea80b56a61fce9904c14614f2ff3e12e678104e1a00b3",
    "tm_layout":
        "45f1fa1d14cb4bcb042d2db8970cff2edb430fccb0435e75eca00ed40f4efe4b",
    "tm_ledger_rollback":
        "53b79b1aada6211a34de2200eb96c45d6552fcf8e9c54e33180f34f4919d028b",
    "tm_list_names":
        "60876ac3dc0e4e21657773dcba353629f756148d2066afc9b285244705480d3a",
    "tm_lock_create":
        "1b2eaa213720d19f02e01e5ceffbb64b5236ecf481a51a637fff3644b360a2b7",
    "tm_lock_release":
        "ef5ed3286cac400262398fc5eb3c64ed277a5ea4351380237c969e2ca8ed3cde",
    "tm_longest_managed_path":
        "3c4765f17ec58c10717b16fd0b3adf8a1f069ba9c1224bfeb5ccd4c94ab76ed6",
    "tm_managed_root":
        "40ecdff7f6387411d74b59610140ef4c70f10989c44013c2e0b150e3570bfecd",
    "tm_mkdir_owned":
        "1284ab8e497663d3efd5a8c6d5c281eb529acf20cf4269d509ed4006040fd2ff",
    "tm_nested_audit":
        "55af43c7d5e92e79e4ca289c1858dfa6db576210ed0e1ad99d4ee0a2a193486e",
    "tm_observe_state":
        "2bc091f284d827de8f39d0e68a53b7018800d679f9d234602a2645af8051fd3b",
    # First pin (no historical baseline): private-evidence/reviews/p3-cleanup-20261006/TASK.md item 1.
    # Enroll the helper here because the unchanged-code test iterates this table's names.
    "tm_overlap_relevant":
        "35ac7bc00de826d2e081757b8a9a608bf62ac299ef8f7fc2ebfe951c32f9e2e8",
    "tm_output_dirs":
        "013fd8cf0db1eff53746e898041e3fec8f9ace43e21484e8a38e310bcc4c359b",
    "tm_outroot_ancestry_guard":
        "bde937f5dc92a55a897d468414ec2da25fa9b14b6b7a89a26af5b95a5808948b",
    "tm_owned_delete":
        "709b528c6b633f35e2222fc44175249907ece31d8f111f54c6e3c8ff670f3993",
    "tm_path_intersects_scope":
        "0b7a6651a66532f591d9260e3025a92b7e9491bbce6966b80dee36cf0e382c5f",
    "tm_path_spellings":
        "fa9531ee6fe047c982bd206f483d49cada30b302e3a90246396fdb828bd64662",
    "tm_pin_existing":
        "a0da343b80366faf0c5d6248552cc6bc5b2ea78e87053accf288ed2f3a4188ce",
    "tm_plain_chain":
        "99dcabefb39eb1be51d2ff1691eb45bbfaada6f080b22e7dda4b743077f9d6f1",
    "tm_plain_file":
        "0ba00b3dc0e1fc885ecd07a3691898b03bbddcea4be3bf1e83a359a9cc217f96",
    "tm_preflight_destinations":
        "fd8fa2a2a8696e52cdc022fff6619879d134c0c59192e4d906c3aad986f7eb14",
    "tm_project":
        "d767732697074f6c60d98222ba4ea0c76f9a7f3bf22833609cd432266608e9b4",
    "tm_read_stored_receipt":
        "a12f00180a3a03118c18db90e6d44f8dbda2b113cb76a13593cf6265d8d5f45e",
    "tm_receipt_state":
        "76ef4fcd51a493d5920f2e30a6d3d7d6ac798740f9c2ae7adee2418897f62261",
    "tm_recover_published":
        "09a1f9bb83c16c795b69f4a929e0342c0647895d75472462e6116614704bf708",
    "tm_report_marker_guard":
        "719198e48e932855e8c3fcd6e10e6a76b5aeeb8ef339a894709e8ea4106663bc",
    "tm_safe_events":
        "0e5195842cdaaba2b027b832655ae9d47928abb1edd802428c20ca81a594a7f5",
    "tm_source_binding":
        "4a93088ef779fa4df5373ec97e35185793e34335121e6a680c761368a45add92",
    "tm_space_check":
        "21926b7382cf43f82cdf433621e3011ec6af6ac1826d91100dff241c1ebf5a21",
    "tm_state_dir":
        "479d137541372b9c1e3e2e6071a3e66dd44ee548de13b4bd60efd399b2fa89e0",
    "tm_state_signature":
        "48a2d705399cdcc69e755110d16c5871d94cbf71bac7f15b70df90108487c7ce",
    "tm_strict_equal":
        "88589756fde3a391351960dada1a3026a42e1001d4eeade0b21765a84d7d5504",
    "tm_takeback_published":
        "e8c99bcb0cc7dc533e0172caa457cf4d9802d9039b731d5c69ff617b197aefe2",
    "tm_verify_replay":
        "a820597ab8fa6963210366d3711eedf752499a28ccb44233944e2766683ed3de",
    "tm_verify_tree":
        "1dfaf7217a3a1b997448dfe508000cc7b2a6b3cfa22b5b04c5cac5b88cffebd7",
    "tm_write_new":
        "c243163f2edeafe4a4b24332c8854586dd27573ecf51c1818db16b67bad93242",
    "verify_pandora_log":
        "eeba5020f2bbdbcf90faff357045c97f288cadfa868b7dff601e408857d6d1f8",
}


# Versioned allowances; retain every historical baseline above. Review records under private-evidence/reviews/.
REVIEWED_SOURCE_SHA256 = {
    # main's observe-trial-feedback report-marker exemption is covered by
    # private-evidence/reviews/trial-feedback-orchestration-20261004/RESULT.md (observe slice; Astra PASS after repair).
    # ADDED_INTAKE's "Nexus or GitHub observations" / "discovery snapshot" wording is present in the reviewed source
    # private-evidence/reviews/admission-continuation-20261003/preimages/tools/modops.py
    # (origin earlier; record not otherwise located). Other main changes are CLI registrations of the 2026-10-05/06 slices.
    # Exact remaining bytes stay pinned; any further change fails, including changes to the exemption checked below.
    "main@WORKTREE-20261006": "3bccabf44a69499b37f23ac44940d051fbbb722f20f271a7bef7eff0602c91b0",
    # audit-ancestry-20261006/RESULT.md: check target MO2 ancestry before the INI read.
    "audit_protected_roots": "1ab01aab7af6181fbcbbc9ac3a98bf26e66bd0b9067f9a6db499880bc770bd5d",
    # game-data-provider-resume-20261004/RESULT.md + materializer-packed-20261006/RESULT.md: provider copying/packed staging.
    "cmd_materialize_trial_inputs": "eae69079c2e866a0a356bf999e87c3f8f22d72c931e427754f63f58b1ee659f4",
    # private-evidence/reviews/display-bounds-d1-20261006/PLAN-R2.md + IMPLEMENT-TASK.md:
    # single-backslash normalization; prior collision-path pin stays in BASELINE_SOURCE_SHA256.
    "tm_audit_collision_paths": "ce251fc23a5cfc5b9d93aac3e44e9999ca2d3770b80168600b7fdc2fbe4c1c9d",
    # D1: typed counts and display-only truncated_lists in both modes; packed container subset rule retained.
    # Prior e2e-tests-t1-20261006 pin: 68c0abc58b21a3d9b74a58df1d4949b777bd94b987fa2f3f9e31076436b8ffeb.
    # Prior D1 pin: 7aabdb826238a81947af031b23eccdfae17f56e3a5879d8e7e47d0531b6ed752.
    # Prior D2-R2 pin: 078b74f635d82f447cceb13a6474bbd67da77139b1508eaf5c852d841dd58d09.
    # private-evidence/reviews/overlap-relevance-d2-20261006/PLAN.md + PLAN-R2.md + PLAN-R3.md:
    # receipt-derived materialization relevance; both truncation notices require the corresponding complete proof.
    # Prior D2-R3 pin: 5f306551a55e9017e715d0ea97b18f7d0ce58371ad37c0c92aa705eddb6d5567.
    # private-evidence/reviews/e2e-tests-t1-20261006/REREVIEW.md P3-a;
    # private-evidence/reviews/p3-cleanup-20261006/TASK.md item 3: require the exact bounded blocker display length.
    "tm_audit_gate": "6bbd53ce91925729188d474e599307bdd7603d4dd5865abcea298e4563920ff1",
    # game-data-provider-resume-20261004/RESULT.md + materializer-packed-20261006/RESULT.md: source schemas/blocks;
    # generation-packed-m2-20261006/RESULT.md: packed-gap deduplication.
    "tm_build_receipt": "000d3dcbbd54fbec536154221c668b1c95a179b32af46864e0ffd76b81daedfb",
    # game-data-provider-resume-20261004/RESULT.md + materializer-packed-20261006/RESULT.md: source-mode bindings.
    "tm_identity": "1a33abd8364e84216d1b4c6d693f76f6bf3c5bddf4ad96590cd7da28fbb952bc",
    # game-data-provider-resume-20261004/RESULT.md + materializer-packed-20261006/RESULT.md: game observation/packed capture.
    "tm_nested_audit": "614a356702b78d81de1067e28d31d98d05aa05d9f13ff66e803d1d9b7e24e1fd",
    # private-evidence/reviews/overlap-relevance-d2-20261006/CODE-REVIEW.md P3-1;
    # private-evidence/reviews/p3-cleanup-20261006/TASK.md item 1: pin the relevance helper.
    "tm_overlap_relevant": "35ac7bc00de826d2e081757b8a9a608bf62ac299ef8f7fc2ebfe951c32f9e2e8",
    # game-data-provider-resume-20261004/RESULT.md + materializer-packed-20261006/RESULT.md: game-root/packed-option guards.
    "tm_preflight_destinations": "a5dd1a4d5767a6ce4c36674447973e757cb8b53b77f293bf0d2fc51ced92ff93",
    # game-data-provider-resume-20261004/RESULT.md + materializer-packed-20261006/RESULT.md: provider kinds/packed classification.
    "tm_project": "1711f9e5fa2d80b235bc215fa68b78878f1af666e4710b876811e23ee6c03964",
    # game-data-provider-resume-20261004/RESULT.md: explicit expected receipt schema.
    "tm_read_stored_receipt": "70b1d4b43bae688bf8f529ad45196a3e11f5c5559aaa217855ec3dc2ca5b7434",
    # game-data-provider-resume-20261004/RESULT.md + materializer-packed-20261006/RESULT.md: selected-schema replay.
    "tm_verify_replay": "5e886663c897bb5086dbbd68c5a4d3dea61eb75411333368e3efaeb6b3a993b4",
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Died(BaseException):
    """A process death: nothing in the context code may catch it as an ordinary failure."""


def template_chain(kind: str) -> bytes:
    """Invented packfile string chains for the real bounded graph reader; not executable/native-qualified HKX."""
    assert kind in ("project", "character")
    project = kind == "project"
    classes = ("hkRootLevelContainer", "hkbProjectData" if project else "hkbCharacterData",
               "hkbProjectStringData" if project else "hkbCharacterStringData")
    names, name_offsets = bytearray(), []
    for name in classes:
        name_offsets.append(len(names) + 5)
        names.extend(b"\0\0\0\0\x09" + name.encode("ascii") + b"\0")
    string_object = 96 if project else 216
    body = string_object + 8
    data = bytearray(232 if project else 416)
    struct.pack_into("<II", data, 16, 1, 0x80000001)  # root's one named variant at offset 24
    globals_ = [(8, 2, 24), (40, 2, 48), (88 if project else 208, 2, string_object)]
    for i in range(4 if project else 9):
        count = 1 if project and i == 2 else 0
        struct.pack_into("<II", data, body + 24 + 16 * i, count, count | 0x80000000)
    if project:
        globals_.append((body + 48, 2, 224))  # character-name array, then a local string fixup
        strings = [(224, "character.hkx")]
    else:
        strings = [(body + 168, "skeleton.hkx"), (body + 184, "behaviors/a.hkx")]
    locals_ = []
    for slot, value in strings:
        locals_.append((slot, len(data)))
        data.extend(value.encode("ascii") + b"\0")
    local_at = len(data)
    data.extend(b"".join(struct.pack("<2I", *row) for row in locals_))
    global_at = len(data)
    data.extend(b"".join(struct.pack("<3I", *row) for row in globals_))
    virtual_at = len(data)
    data.extend(b"".join(struct.pack("<3I", obj, 0, name) for obj, name in
                         zip((0, 48, string_object), name_offsets)))
    header = bytearray(0x40 + 3 * 48)
    header[:8] = bytes.fromhex("57e0e05710c0c010")
    struct.pack_into("<I4BI", header, 0x0C, 8, 8, 1, 0, 1, 3)
    header[0x28:0x36] = b"hk_2010.2.0-r1"
    struct.pack_into("<h", header, 0x3E, -1)
    start = len(header)
    sections = ((start, len(names), len(names), len(names), len(names)),
                (start + len(names), 0, 0, 0, 0),
                (start + len(names), local_at, global_at, virtual_at, len(data)))
    for i, row in enumerate(sections):
        at = 0x40 + 48 * i
        header[at + 19] = 0xFF
        struct.pack_into("<5I", header, at + 20, *row)
    return bytes(header + names + data)


def generation_files() -> dict:
    """Generation-only payload; Case pins every invented byte without changing Pandora's provisioning fixtures."""
    files = synthetic_files()
    del files["Pandora_Engine/mod/m/info.ini"]
    files["Pandora_Engine/mod/m/info.xml"] = b'<mod code="builtin-m"><name>Built-in</name><author>Test</author><site>synthetic</site></mod>'
    for code in ("snusnu", "tkds"):
        files[f"Nemesis_Engine/mod/{code}/info.ini"] = f"name={code}\nauthor=Test\nsite=synthetic\n".encode()
    base = modops.GX_TEMPLATE_BASE
    files.update({modops.GX_TEMPLATE_LIST_REL: b"fixture/fixture.hkx\n",
                  f"{base}/fixture/fixture.hkx": template_chain("project"),
                  f"{base}/fixture/character.hkx": template_chain("character"),
                  f"{base}/fixture/skeleton.hkx": b"synthetic inventory-only skeleton",
                  f"{base}/fixture/behaviors/a.hkx": b"synthetic inventory-only behavior",
                  modops.GX_ANIMATION_DATA_REL: b"1\nfixture.txt\n4\n0\n1\nasset.hkx\n1\n0\n"})
    return files


def source_files() -> dict:
    return {"meshes/actors/character/behaviors/a.hkx": b"behavior a\n" * 40,
            "Nemesis_Engine/mod/abc/info.ini": b"name=Alpha Mod\nauthor=someone\nsite=synthetic\n",
            "Nemesis_Engine/mod/abc/animationdatasinglefile/fixture/clip~abc.txt": b"Walk\nmotion\n1\n0\n0\n0\n",
            "Nemesis_Engine/mod/abc/animationdatasinglefile/fixture/motion.txt": b"0\n1\n1\n0 0 0 0\n1\n0 0 0 0 1\n",
            "Nemesis_Engine/mod/def/info.ini": b"\xef\xbb\xbfName = Delta\r\nauthor=Test\r\nsite=synthetic\r\n",
            "Nemesis_Engine/mod/ghi/info.ini": b"name=ghi\nauthor=nobody\nsite=synthetic\n"}


def make_source(base: Path, files: dict) -> dict:
    """A stand-in for gx_source's result: a published folder with exactly these files and its receipt-shaped facts."""
    final = base / "materialized" / "0123456789ab-0123456789ab"
    final.mkdir(parents=True)
    for rel, data in files.items():
        target = final.joinpath(*rel.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    inventory = {rel: [len(data), sha(data)] for rel, data in files.items()}
    return {"final": final, "receipt": {}, "receipt_sha256": sha(b"materializer receipt"), "mid": "0123456789ab",
            "identity": {"install_id": "0123456789ab"}, "install_receipt_sha256": sha(b"install receipt"), "inventory": inventory,
            "inventory_sha256": modops.tm_inventory_sha(inventory),
            "gaps": ["BASE_GAME_CLOSURE_NOT_QUALIFIED", "CONTAINERS_REFUSED_NOT_ANALYSED"]}


def generation_temp_parent():
    """Use the runner-owned scratch directory, not NetworkService's long profile TEMP.

    Only generation fixtures use this; product MAX_PATH checks and global temp
    selection stay unchanged. Locally, tempfile keeps its normal default.
    """
    parent = os.environ.get("RUNNER_TEMP")
    return parent if parent and os.path.isdir(parent) else None


class GenerationTempTests(unittest.TestCase):
    def test_runner_scratch_is_used_and_owned_child_can_be_cleaned(self):
        with tempfile.TemporaryDirectory() as runner:
            with mock.patch.dict(os.environ, {"RUNNER_TEMP": runner}), \
                    mock.patch.object(tempfile, "gettempdir", side_effect=AssertionError("must not use profile TEMP")):
                child = Path(tempfile.mkdtemp(prefix="gx-", dir=generation_temp_parent())).resolve()
                try:
                    self.assertEqual(child.parent, Path(runner).resolve())
                    self.assertTrue(child.is_dir())
                finally:
                    shutil.rmtree(child)
                self.assertFalse(child.exists())
                self.assertTrue(Path(runner).is_dir())

    def test_missing_empty_or_non_directory_runner_temp_uses_normal_default(self):
        with tempfile.TemporaryDirectory() as parent:
            file = Path(parent) / "file"
            file.write_bytes(b"not a directory")
            for value in ("", str(Path(parent) / "absent"), str(file)):
                with self.subTest(value=value), mock.patch.dict(os.environ, {"RUNNER_TEMP": value}):
                    self.assertIsNone(generation_temp_parent())
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertIsNone(generation_temp_parent())


@unittest.skipUnless(WINDOWS, "generation contexts support 64-bit Windows on NTFS only")
class GenBase(unittest.TestCase):
    """A committed synthetic tool root (real ensure-pandora over a small invented archive) and invented materialized inputs."""
    files = None
    max_files_limit = 1000

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gx-", dir=generation_temp_parent())).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.case = Case(files=generation_files())
        self.recipe = self.case.recipe
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.dict(modops.PANDORA_RECIPES, {RECIPE_ID: self.recipe}))
        stack.enter_context(mock.patch.object(modops, "acquire_get", lambda url, headers=None, redirects=True, budget=None:
                                              (Response(self.case.zip), "github.com")))
        stack.enter_context(mock.patch.object(modops, "_acq_free", lambda path: 1 << 60))
        modops.ensure_pandora(self.tmp / "tool", min_free_mib=1)
        self.tool = modops.ensure_pandora(self.tmp / "tool", allow_bootstrap=False)
        self.source = make_source(self.tmp, dict(self.files or source_files()))
        self.max_files = self.max_files_limit
        self.cin = modops.gx_inputs(self.tool, self.source, self.recipe, self.max_files)
        self.root = self.tmp / "gen"

    # --------------------------------------------------------------------------- helpers
    def prepare(self, execute=True, **kw):
        kw.setdefault("min_free_bytes", 0)
        return modops.gx_prepare(self.cin, self.root, execute=execute, **kw)

    def refused(self, call, code=None, status=None):
        with self.assertRaises(modops.ModopsError) as caught:
            call()
        if code is not None:
            self.assertEqual(caught.exception.code, code, str(caught.exception))
        if status is not None:
            self.assertEqual(caught.exception.status, status, str(caught.exception))
        return caught.exception

    @property
    def paths(self):
        return modops.gx_layout(self.root, self.cin["gid"])

    def attempt_paths(self, name):
        return modops.gx_layout(self.root, self.cin["gid"], name)

    def attempts(self):
        gdir = self.paths["gid"]
        return sorted(p for p in gdir.iterdir() if p.is_dir()) if gdir.is_dir() else []

    def events(self, attempt):
        return [json.loads(line)["event"] for line in (attempt / "journal.jsonl").read_bytes().splitlines()]

    def observe(self, content=True, **kw):
        need = modops.gx_need(self.cin, modops.gx_bits(self.attempt_paths("a00000000"), self.cin))
        proof = modops.gx_ancestry_proof(self.root)
        return modops.gx_observe_state(self.paths, self.cin, [modops.GX_META_BUDGET], [need["total"]] if content else None, None, None,
                                       proof["pins"], **kw)

    def need(self):
        return modops.gx_need(self.cin, modops.gx_bits(self.attempt_paths("a00000000"), self.cin))

    def build(self, **kw):
        record = self.prepare(**kw)
        self.assertEqual(record["state"], "READY")
        return record, self.attempt_paths(record["attempt"])

    def context(self):
        return json.loads(self.paths["context"].read_bytes())

    def rewrite_context(self, change):
        doc = self.context()
        change(doc)
        self.paths["context"].write_bytes(modops.plan_json_bytes(doc))

    def cli_args(self, **over):
        values = dict(target_mo2=str(self.tmp / "mo2"), receipt=str(self.tmp / "receipt.json"), plan=None, candidates=None,
                      materialized_root=str(self.tmp / "materialized"), pandora_root=str(self.tmp / "tool"),
                      gen_root=str(self.root), execute=False, deadline_s=1800, max_files=1000, audit_max_files=2_000_000,
                      max_hash_mib=1_048_576, max_copy_mib=16_384, min_free_mib=0, report=None)
        values.update(over)
        # Model absent optional CLI attributes faithfully; Mock invents truthy packed/host/admission options.
        return modops.argparse.Namespace(**values)


class RecordedWrites:
    """Every create/remove/rename the context code makes, to prove that a check or replay writes nothing."""

    def __init__(self, test):
        self.test, self.calls = test, []
        self.stack = contextlib.ExitStack()
        test.addCleanup(self.stack.close)

    def __enter__(self):
        real = {n: getattr(os, n) for n in ("mkdir", "unlink", "remove", "rmdir", "rename", "replace", "open")}

        def wrap(name):
            def inner(path, *a, **k):
                flags = a[0] if name == "open" and a else 0
                if name != "open" or flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND):
                    self.calls.append((name, str(path)))
                return real[name](path, *a, **k)
            return inner
        for name in real:
            self.stack.enter_context(mock.patch.object(os, name, wrap(name)))
        self.stack.enter_context(mock.patch.object(subprocess, "Popen", side_effect=AssertionError("a process was started")))
        self.stack.enter_context(mock.patch.object(os, "system", side_effect=AssertionError("a process was started")))
        return self

    def __exit__(self, *exc):
        self.stack.close()
        return False


class HappyPathTests(GenBase):
    def test_a_context_is_built_verified_and_replayed_without_a_write_or_a_process(self):
        record, paths = self.build()
        self.assertTrue(record["created"])
        (attempt,) = self.attempts()
        self.assertEqual(self.events(attempt), ["BEGIN", "STAGED", "CONTEXT_VERIFIED", "CONTEXT_COMMITTED"])
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), sorted([modops.GENERATION_MARKER_NAME, ".state"]))
        self.assertEqual((self.root / modops.GENERATION_MARKER_NAME).read_bytes(), modops.GX_MARKER)
        receipt = self.context()
        self.assertEqual(modops.plan_json_bytes(receipt), self.paths["context"].read_bytes())
        self.assertEqual(sha(self.paths["context"].read_bytes()), record["receipt_sha256"])
        self.assertEqual(sorted(p.name for p in (paths["run"]).iterdir()), sorted(modops.GX_RUN_CHILDREN))
        before = snapshot(self.root)
        with RecordedWrites(self) as writes:
            again = self.prepare()
            check = self.prepare(execute=False)
        self.assertEqual(writes.calls, [])
        self.assertEqual((again["state"], again["created"], again["journal_tail"]), ("READY", False, None))
        self.assertEqual(check["receipt_sha256"], record["receipt_sha256"])
        self.assertEqual(snapshot(self.root), before)

    def test_a_different_entry_cap_changes_neither_the_identity_the_receipt_nor_the_replay(self):
        record, _ = self.build()
        bigger = modops.gx_inputs(self.tool, self.source, self.recipe, 5000)
        self.assertEqual(bigger["gid"], self.cin["gid"])
        self.cin = bigger
        self.assertEqual(self.prepare(execute=False)["receipt_sha256"], record["receipt_sha256"])
        self.assertEqual(self.context()["limits"]["max_files"], modops.GX_MAX_FILES)

    def test_every_readiness_flag_is_false_and_the_environment_is_a_snapshot_only(self):
        self.build()
        receipt = self.context()
        for flag in ("executed", "generation_ready", "runtime_ready", "accepted", "authorizes_generation", "published_into_trial"):
            self.assertIs(receipt[flag], False, flag)
        self.assertIs(receipt["context_complete"], True)
        self.assertNotIn("ready", receipt)
        for gap in ("NOT_GENERATION_READY", "PROJECTION_DATA_NOT_GAMEDATA", "BASE_GAME_CLOSURE_NOT_QUALIFIED", "SYNTHETIC_OR_UNCATALOGUED_TRIAL",
                    "ENVIRONMENT_CONTRACT_SNAPSHOT_NOT_APPLIED", "PANDORA_FORMAT_MODS_UNSUPPORTED", "RUNTIME_NOT_QUALIFIED"):
            self.assertIn(gap, receipt["gaps"])
        self.assertEqual(len(receipt["gaps"]), len(set(receipt["gaps"])))
        env = receipt["contract"]["environment"]
        self.assertEqual(env["kind"], "SNAPSHOT_NOT_APPLIED")
        self.assertEqual(env["other_keys"], "DROPPED")
        self.assertEqual(env["run_owned"]["DOTNET_BUNDLE_EXTRACT_BASE_DIR"], "bundle")
        self.assertEqual(env["sha256"], modops.gx_env_contract()["sha256"])
        argv = receipt["contract"]["argv"]
        self.assertEqual(argv["kind"], "SNAPSHOT_NOT_EXECUTED")
        self.assertEqual(argv["tokens"], [f"{{app}}/{self.recipe['entry']['exe']}", "--tesv", "{run}/game", "--output", "{run}/output", "--auto_run"])
        self.assertNotIn(str(self.root), json.dumps(receipt))
        self.assertNotIn(str(self.tmp), json.dumps(receipt))


class PinsTests(unittest.TestCase):
    def test_a0_pins_are_the_eight_blob_verified_source_files_and_the_stub_name(self):
        pins = modops.GX_A0_PINS
        self.assertEqual(len(pins), 8)
        self.assertEqual(modops.gx_pins_digest(), A0_PINS_SHA256)
        for path, blob, digest in pins:
            self.assertTrue(path.startswith("Pandora Behaviour Engine/"), path)
            self.assertRegex(blob, r"^[0-9a-f]{40}$")
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.assertEqual(len({p for p, _, _ in pins}), 8)
        self.assertEqual(pins[0][0].rsplit("/", 1)[1], "SkyrimDescriptor.cs")
        self.assertEqual(pins[0][1], "cad32c73b3267bb98ce1fee2d5312815c36da515")
        self.assertIn("Settings/DTOs/RootConfiguration.cs", [p for p, _, _ in pins][1])
        self.assertEqual(modops.GX_STUB_NAME, "SkyrimSE.exe")
        self.assertEqual(modops.GX_SETTINGS_NAME, "Settings.json")

    def test_the_authored_settings_bytes_have_the_pinned_shape(self):
        data = modops.gx_settings_bytes(Path("C:\\x\\game\\Data"), Path("C:\\x\\output"))
        self.assertEqual(data, ('{\n  "app": {},\n  "games": {\n    "SkyrimSE": {\n      "gameDataPath": "C:\\\\x\\\\game\\\\Data",\n'
                                '      "outputPath": "C:\\\\x\\\\output"\n    }\n  }\n}\n').encode("utf-8"))
        doc = json.loads(data)
        self.assertEqual(list(doc), ["app", "games"])
        self.assertEqual(list(doc["games"]["SkyrimSE"]), ["gameDataPath", "outputPath"])
        self.assertFalse(data.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", data)

    def test_the_authored_active_mods_bytes_use_the_generator_byte_form(self):
        rows = [{"code": "b", "active": True, "priority": 1}, {"code": "a", "active": True, "priority": 2}]
        self.assertEqual(modops.gx_active_bytes(["b", "a"]), json.dumps(rows, indent=2).replace("\n", "\r\n").encode("utf-8"))
        self.assertEqual(modops.gx_active_bytes([]), b"[]")
        self.assertEqual(modops.active_mods(None, [("b", "B"), ("a", "A")])[0], rows)

    def test_the_environment_and_argv_contracts_are_data_only_and_self_consistent(self):
        env = modops.gx_env_contract()
        body = {k: v for k, v in env.items() if k != "sha256"}
        self.assertEqual(env["sha256"], modops.tm_inventory_sha(body))
        self.assertEqual(env["kind"], "SNAPSHOT_NOT_APPLIED")
        self.assertEqual(set(env["run_owned"]) | set(env["constants"]) | set(env["system_keys"]),
                         {"TEMP", "TMP", "LOCALAPPDATA", "APPDATA", "USERPROFILE", "HOME", "DOTNET_CLI_HOME", "XDG_CACHE_HOME",
                          "DOTNET_BUNDLE_EXTRACT_BASE_DIR", "DOTNET_NOLOGO", "DOTNET_CLI_TELEMETRY_OPTOUT", *modops.GX_ENV_SYSTEM})
        for rel in env["run_owned"].values():
            self.assertIn(rel, modops.GX_RUN_DIRS)
        recipe = modops.pd_recipe()
        argv = modops.gx_argv_contract(recipe)
        self.assertEqual(argv["tokens"][0], "{app}/Pandora Behaviour Engine+.exe")
        self.assertEqual(argv["sha256"], modops.tm_inventory_sha(argv["tokens"]))
        self.assertEqual(modops.gx_recipe_doc(recipe)["a0_pins_sha256"], A0_PINS_SHA256)

    def test_the_real_recipe_has_no_settings_json_and_the_clone_adds_exactly_one_entry(self):
        recipe = modops.pd_recipe()
        self.assertNotIn("Settings.json", {n.lower() for n in recipe["children"][""]})
        clone = modops.gx_clone_recipe(recipe, 315, "0" * 64)
        self.assertEqual(len(clone["inventory_map"]), 299)
        self.assertEqual(len(clone["inventory_map"]) + len(clone["dirs"]), 506)
        self.assertEqual(recipe["children"][""], {n for n in recipe["children"][""]})
        self.assertNotIn("Settings.json", recipe["inventory_map"])
        self.assertIn("Settings.json", clone["children"][""])
        bad = dict(recipe)
        bad["inventory_map"] = {**recipe["inventory_map"], "Settings.json": [1, "0" * 64]}
        with self.assertRaises(modops.ModopsError) as caught:
            modops.gx_clone_recipe(bad, 1, "0" * 64)
        self.assertEqual(caught.exception.code, "GENERATION_RECIPE_CONFLICT")

    def test_the_path_budget_with_the_real_recipe_and_the_later_run_paths(self):
        recipe = modops.pd_recipe()
        self.assertEqual(modops.gx_longest_path(Path("C:\\x"), recipe, {}), 4 + 192)
        for length, refused in ((67, False), (68, True)):
            root = Path("C:\\" + "a" * (length - 3))
            self.assertEqual(modops.pd_units(str(root)), length)
            self.assertEqual(modops.gx_longest_path(root, recipe, {}) > modops.GX_PATH_MAX, refused, length)
        deep = {"meshes/" + "d" * 240: [1, "0" * 64]}
        self.assertEqual(modops.gx_longest_path(Path("C:\\x"), recipe, deep), 4 + 30 + len("\\run\\game\\Data\\") + 247)
        astral = Path("C:\\\U0001F600")
        self.assertEqual(modops.gx_longest_path(astral, recipe, {}), modops.gx_longest_path(Path("C:\\xx"), recipe, {}))


class UnchangedCodeTests(unittest.TestCase):
    ADDED_GUARD = ('        if probe(ancestor / GENERATION_MARKER_NAME):\n'
                   '            detail = "--report must not be inside a generation root" if label == "--report" else f"{label} is inside a generation root"\n'
                   '            ni_fail(f"{prefix}_OUTPUT_UNSAFE", detail)\n')
    ADDED_MAIN = '            gx_marker_guard(args.report, "GENERATION_REPORT_IN_ROOT", "--report")\n'
    ADDED_MAIN_2 = '                gx_marker_guard(args.report, "GENERATION_REPORT_IN_ROOT", "--report")\n'
    # Explicitly pin the three reviewed observe-trial-feedback exemption lines, including their comments.
    ADDED_OBSERVE_REPORT_EXEMPTIONS = (
        '        args.write_report = None  # even global-report refusal must never enter a generic writer or report path probe\n',
        '        if args.cmd != "observe-trial-feedback" and args.report and (not guard or _plan_path_spelling(str(args.report)) is None):  # a guarded command refuses other spellings itself\n',
        '        if args.cmd != "observe-trial-feedback" and args.report and (not guard or _plan_path_spelling(str(args.report)) is None):  # the report may have been retargeted while the command ran; checked again before either writer\n',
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
        '    p.set_defaults(func=cmd_autopilot, guard=lambda args: setattr(args, "write_report", None), series_spent_error=p.error)\n',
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
    # Later candidate-intake registration: admit exactly these parser bytes, not arbitrary main() changes.
    ADDED_INTAKE = ('    p = sub.add_parser("candidate-intake", help="import saved Nexus or GitHub observations as a blocked, unreviewed planner catalogue; no network")\n'
                    '    p.add_argument("--observations", required=True, help="captured observations or a discovery snapshot with explicit file selections")\n'
                    '    p.add_argument("--out", required=True, help="unreviewed modops.new-modlist-candidates.v1 JSON")\n'
                    '    p.add_argument("--target-mo2", help="optional MO2 instance to protect from output writes; no profile is inspected")\n'
                    '    p.set_defaults(func=cmd_candidate_intake, guard=candidate_intake_destinations)\n')

    @classmethod
    def setUpClass(cls):
        text = Path(modops.__file__).read_text("utf-8")
        cls.source = text
        cls.nodes = {n.name: n for n in ast.parse(text).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}

    def segment(self, name):
        return ast.get_source_segment(self.source, self.nodes[name])

    def test_every_qualified_helper_is_byte_identical_to_the_recorded_baseline(self):
        self.assertGreaterEqual(len(BASELINE_SOURCE_SHA256), 120)
        for name, digest in BASELINE_SOURCE_SHA256.items():
            if name.endswith("@HEAD"):
                continue
            with self.subTest(name):
                self.assertEqual(sha(self.segment(name).encode("utf-8")), REVIEWED_SOURCE_SHA256.get(name, digest))

    def test_the_two_shared_guards_changed_only_by_their_added_marker_lines(self):
        guard = self.segment("ni_protected_ancestry_guard")
        self.assertIn(self.ADDED_GUARD, guard)
        self.assertEqual(sha(guard.replace(self.ADDED_GUARD, "", 1).encode("utf-8")), BASELINE_SOURCE_SHA256["ni_protected_ancestry_guard@HEAD"])
        main = self.segment("main")
        for exemption in self.ADDED_OBSERVE_REPORT_EXEMPTIONS:
            self.assertEqual(main.splitlines(keepends=True).count(exemption), 1, exemption)
        self.assertEqual(main.count("gx_marker_guard("), 2)
        stripped = main.replace(self.ADDED_MAIN, "", 1).replace(self.ADDED_MAIN_2, "", 1)
        stripped, parsers = re.subn(r'    p = sub\.add_parser\("prepare-generation-context".*?guard=gx_preflight\)\n', "", stripped, flags=re.S)
        self.assertEqual(parsers, 1)
        self.assertEqual(stripped.count(self.ADDED_INTAKE), 1)
        stripped = stripped.replace(self.ADDED_INTAKE, "", 1)
        self.assertEqual(stripped.count(self.ADDED_RECORDS), 1)
        stripped = stripped.replace(self.ADDED_RECORDS, "", 1)
        for declaration in self.ADDED_AUTO_FRAMES + self.ADDED_ZHTW_PACKED + self.ADDED_AUTONOMY_STATUS + self.ADDED_AUTONOMY_INSPECT + self.ADDED_AUTOPILOT + self.ADDED_VERIFY_LAUNCH_MARKER + self.ADDED_RECOVER_LAUNCH + self.ADDED_OBSERVED_LAUNCH + self.ADDED_DEDICATED_INSTANCE + self.ADDED_AUTOMATED_PLAN + self.ADDED_AUTOMATED_ACQUIRE + self.ADDED_AUTOMATED_INSTALL_AUDIT:
            self.assertEqual(stripped.splitlines(keepends=True).count(declaration), 1)
            stripped = stripped.replace(declaration, "", 1)
        guard = '    p.set_defaults(func=cmd_plan_new_modlist, guard=new_plan_destinations)\n'
        self.assertEqual(stripped.count(guard), 1)
        stripped = stripped.replace(guard, guard.replace("new_plan_destinations", "plan_destinations"), 1)
        export_guard = 'p.set_defaults(func=cmd_catalog_export, guard=catalog_export_destinations)'
        self.assertEqual(stripped.count(export_guard), 1)
        stripped = stripped.replace(export_guard, 'p.set_defaults(func=cmd_catalog_export)', 1)
        self.assertEqual(sha(stripped.encode("utf-8")), REVIEWED_SOURCE_SHA256["main@WORKTREE-20261006"])

    def test_later_intake_registration_does_not_relax_guard_or_main_protection(self):
        original = self.segment
        main = original("main")
        for old, new in (("guard=candidate_intake_destinations", "guard=plan_destinations"),
                         (self.ADDED_INTAKE, self.ADDED_INTAKE.replace('required=True', 'required=False', 1)),
                         (self.ADDED_MAIN, ""),
                         *((line, line + '    p.add_argument("--unreviewed-packed-option", action="store_true")\n')
                           for line in self.ADDED_ZHTW_PACKED),
                         *((line, line.replace('read-only', 'writable', 1)) for line in self.ADDED_AUTONOMY_STATUS[:1]),
                         *((line, line + '    p.add_argument("--enable", action="store_true")\n') for line in self.ADDED_AUTONOMY_STATUS[1:]),
                         *((line, line.replace('diagnostic only', 'admission', 1)) for line in self.ADDED_AUTONOMY_INSPECT[:1]),
                         *((line, line + '    p.add_argument("--enable", action="store_true")\n') for line in self.ADDED_AUTONOMY_INSPECT[1:]),
                         *((line, line + '    p.add_argument("--unbound-facts", action="store_true")\n') for line in self.ADDED_AUTOMATED_PLAN + self.ADDED_AUTOMATED_ACQUIRE + self.ADDED_AUTOMATED_INSTALL_AUDIT),
                         *((line, line + '    p.add_argument("--enable", action="store_true")\n') for line in self.ADDED_DEDICATED_INSTANCE + self.ADDED_VERIFY_LAUNCH_MARKER + self.ADDED_RECOVER_LAUNCH + self.ADDED_OBSERVED_LAUNCH),
                         ('guard=catalog_export_destinations', 'guard=plan_destinations'),
                         ('guard=new_plan_destinations', 'guard=plan_destinations'),
                         ('            pd_marker_guard(args.report, "PANDORA_REPORT_IN_TOOL_ROOT", "--report")\n', ""),
                         *((line, line.replace('args.cmd != "observe-trial-feedback"',
                                               'args.cmd not in ("observe-trial-feedback", "candidate-intake")'))
                           for line in self.ADDED_OBSERVE_REPORT_EXEMPTIONS[1:])):
            with self.subTest(mutation=old), mock.patch.object(self, "segment", side_effect=lambda name: main.replace(old, new, 1)
                                                             if name == "main" else original(name)):
                with self.assertRaises(AssertionError):
                    self.test_the_two_shared_guards_changed_only_by_their_added_marker_lines()

    def test_the_new_code_is_additive_only_functions_never_redefined(self):
        names = [n.name for n in ast.parse(self.source).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
        new = [n for n in names if n.startswith("gx_") or n == "cmd_prepare_generation_context"]
        self.assertEqual(len(new), len(set(new)))
        self.assertGreaterEqual(len(new), 55)
        for name in new:
            self.assertNotIn(name, BASELINE_SOURCE_SHA256)


class ForbiddenHelperTests(unittest.TestCase):
    FORBIDDEN_NAMES = {"sha256_file", "ni_archive", "_Acquirer", "acquire_cache_root", "acquire_local_index", "shutil", "subprocess",
                       "ini_values", "tm_copy_bounded", "pandora_codes", "ctypes", "Popen"}
    FORBIDDEN_ATTRS = {"rglob", "glob", "iterdir", "read_bytes", "read_text", "walk", "copytree", "rmtree", "copyfile", "extract",
                       "extractall", "system", "popen", "Popen", "scandir", "startfile", "environ", "getenv", "putenv", "environb"}

    @classmethod
    def setUpClass(cls):
        text = Path(modops.__file__).read_text("utf-8")
        cls.functions = {n.name: n for n in ast.parse(text).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))
                         and (n.name.startswith("gx_") or n == "cmd_prepare_generation_context" or n.name == "cmd_prepare_generation_context")}

    def test_the_generation_code_never_reaches_an_unbounded_helper_or_starts_a_process(self):
        self.assertIn("gx_copy_bounded", self.functions)
        self.assertIn("cmd_prepare_generation_context", self.functions)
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


class InventoryPlanTests(GenBase):
    def plan(self, files, max_files=1000):
        return modops.gx_inventory_plan({rel: [len(d), sha(d)] for rel, d in files.items()}, max_files)

    def test_the_plan_lists_codes_in_lowercase_order_with_their_info_files_and_byte_totals(self):
        plan = self.plan(source_files())
        self.assertEqual(plan["codes"], ["abc", "def", "ghi"])
        self.assertEqual([row[1] for row in plan["info"]], ["Nemesis_Engine/mod/abc/info.ini", "Nemesis_Engine/mod/def/info.ini",
                                                           "Nemesis_Engine/mod/ghi/info.ini"])
        self.assertEqual(plan["info_bytes"], sum(len(d) for r, d in source_files().items() if r.endswith("info.ini")))
        self.assertEqual(plan["bytes"], sum(len(d) for d in source_files().values()))
        self.assertEqual(plan["dirs"], sorted(modops.tm_output_dirs({r: 0 for r in source_files()}), key=lambda d: (d.count("/"), d)))
        upper = self.plan({"Nemesis_Engine/mod/Zed/INFO.INI": b"name=z\n", "Nemesis_Engine/mod/readme.txt": b"x"})
        self.assertEqual(upper["codes"], ["Zed"])

    def test_what_this_phase_does_not_model_is_refused_before_anything_is_created(self):
        many = {f"Nemesis_Engine/mod/c{i}/info.ini": b"n" for i in range(modops.GX_EXPECTED_MAX + 1)}
        cases = [
            ("pandora format", {"Pandora_Engine/mod/x/info.xml": b"<x/>"}, "GENERATION_PANDORA_FORMAT_UNSUPPORTED"),
            ("pandora file", {"pandora_engine/ActiveMods.json": b"[]"}, "GENERATION_PANDORA_FORMAT_UNSUPPORTED"),
            ("missing info", {"Nemesis_Engine/mod/abc/x.txt": b"1"}, "GENERATION_INFO_MISSING"),
            ("case conflict", {"Nemesis_Engine/mod/abc/info.ini": b"n", "Nemesis_Engine/mod/ABC/x.txt": b"1"}, "GENERATION_CODE_CASE_CONFLICT"),
            ("too many", many, "GENERATION_TOO_MANY_MODS"),
            ("container", {"meshes/x.BSA": b"1"}, "GENERATION_CONTAINER_REFUSED"),
            ("scope", {"textures/a.dds": b"1"}, "GENERATION_INVENTORY_SCOPE"),
            ("nemesis outside mod", {"Nemesis_Engine/other/x.txt": b"1"}, "GENERATION_INVENTORY_SCOPE"),
            ("long code", {f"Nemesis_Engine/mod/{'c' * 65}/info.ini": b"n"}, "GENERATION_INFO_UNREADABLE"),
        ]
        for label, files, code in cases:
            with self.subTest(label):
                self.refused(lambda files=files: self.plan(files, 10_000), code)
        big = {"Nemesis_Engine/mod/abc/info.ini": [modops.GX_INI_MAX + 1, "0" * 64]}
        self.refused(lambda: modops.gx_inventory_plan(big, 100), "GENERATION_INFO_TOO_LARGE")
        self.refused(lambda: self.plan(source_files(), 3), "GENERATION_LIMIT")
        self.refused(lambda: modops.gx_inventory_plan([], 10), "GENERATION_SOURCE_INVALID")

    def test_a_context_with_a_refused_inventory_never_creates_anything(self):
        other = self.tmp / "other"
        other.mkdir()
        source = make_source(other, {"Pandora_Engine/mod/x/info.xml": b"<x/>"})
        self.refused(lambda: modops.gx_inputs(self.tool, source, self.recipe, 100), "GENERATION_PANDORA_FORMAT_UNSUPPORTED")
        self.assertFalse(self.root.exists())


class InfoReaderTests(GenBase):
    def info(self, data=b"name=Alpha\n"):
        path = self.tmp / "info.ini"
        path.write_bytes(data)
        return path

    def counting(self, calls):
        real = modops.tm_plain_file

        def spy(*args, **kwargs):
            calls.append(args[0])
            return real(*args, **kwargs)
        return mock.patch.object(modops, "tm_plain_file", spy)

    def test_ini_parse_equals_ini_values_on_every_accepted_input_and_refuses_what_it_would_replace(self):
        corpus = [b"name=x\n", b"\xef\xbb\xbfNAME = Delta \r\n", b"empty=\n", b"; comment\n#c\nname=n\n", b"",
                  b"  spaced key = spaced value  \n", "name=\u6a19\u984c\n".encode("utf-8")]
        for i, data in enumerate(corpus):
            with self.subTest(i):
                path = self.tmp / f"ini{i}.ini"
                path.write_bytes(data)
                self.assertEqual(modops.gx_ini_parse(data), modops.ini_values(path))
        for data in (b"name=\xff\xfe\n", b"na\x00me=x\n", b"name=\xed\xa0\x80\n", b"name=\xc3\n"):
            with self.subTest(data):
                self.refused(lambda data=data: modops.gx_ini_parse(data), "GENERATION_INFO_UNREADABLE")

    def test_duplicate_keys_and_multiple_equals_are_rejected_not_silently_reinterpreted(self):
        for data in (b"a=1\na=2\n", b"name=a\rname=b\n", b"Name=a\nname=b\n", b"k=v=w\n"):
            with self.subTest(data=data):
                self.refused(lambda data=data: modops.gx_ini_parse(data), "GENERATION_INFO_UNREADABLE")

    def test_one_charged_read_returns_the_inventoried_bytes(self):
        data = b"name=Alpha\n"
        path, budget, calls = self.info(data), [len(data)], []
        with self.counting(calls):
            self.assertEqual(modops.gx_info_bytes(path, len(data), sha(data), budget), data)
        self.assertEqual((budget, calls), ([0], [path]))

    def test_an_oversized_inventory_entry_is_refused_before_any_read(self):
        with mock.patch.object(modops, "tm_plain_file", side_effect=AssertionError("read")):
            self.refused(lambda: modops.gx_info_bytes(self.info(), modops.GX_INI_MAX + 1, "0" * 64, [1 << 30]), "GENERATION_INFO_TOO_LARGE")

    def test_shortened_grown_replaced_and_linked_files_are_refused_after_exactly_one_read_and_are_never_parsed(self):
        data = b"name=Alpha\n"
        alias = self.tmp / "alias.ini"
        for label, mutate in (("shortened", lambda p: p.write_bytes(data[:-3])), ("grown", lambda p: p.write_bytes(data + b"x")),
                              ("replaced", lambda p: p.write_bytes(b"name=Bravo\n")), ("hardlinked", lambda p: os.link(p, alias))):
            with self.subTest(label):
                path, calls = self.info(data), []
                mutate(path)
                with self.counting(calls), mock.patch.object(modops, "gx_ini_parse", side_effect=AssertionError("parsed")):
                    self.refused(lambda: modops.gx_info_bytes(path, len(data), sha(data), [1 << 30]), "GENERATION_INFO_CHANGED")
                self.assertEqual(len(calls), 1)
                if alias.exists():
                    alias.unlink()

    def test_a_budget_shorter_than_the_file_refuses_before_the_file_is_opened(self):
        data = b"name=Alpha\n"
        path = self.info(data)
        with mock.patch.object(modops, "open", side_effect=AssertionError("opened"), create=True):
            self.refused(lambda: modops.gx_info_bytes(path, len(data), sha(data), [len(data) - 1]), "GENERATION_HASH_BUDGET")

    def test_the_expected_names_come_from_one_read_of_each_clone_file_and_require_complete_metadata(self):
        data = self.tmp / "data"
        for rel, content in source_files().items():
            target = data.joinpath(*rel.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        plan = self.cin["plan"]
        budget, calls = [plan["info_bytes"]], []
        with self.counting(calls):
            mods = modops.gx_expected_mods(plan, data, budget)
        self.assertEqual(mods, [{"code": "abc", "name": "Alpha Mod"}, {"code": "def", "name": "Delta"}, {"code": "ghi", "name": "ghi"}])
        self.assertEqual((budget, len(calls)), ([0], 3))
        bad_names = [(label, content + b"author=Test\nsite=synthetic\n", "GENERATION_INFO_UNREADABLE") for label, content in
                     (("empty", b"name=\n"), ("long", b"name=" + b"n" * 129 + b"\n"), ("control", b"name=a\x7fb\n"))]
        missing = [("missing " + field, b"".join(line for line in b"name=Alpha\nauthor=Test\nsite=synthetic\n".splitlines(True)
                                                if not line.startswith(field.encode() + b"=")), "GENERATION_INFO_IDENTITY")
                   for field in ("name", "author", "site")]
        for label, content, code in bad_names + missing + [("old author-only metadata", b"author=nobody\n", "GENERATION_INFO_IDENTITY")]:
            with self.subTest(label):
                (data / "Nemesis_Engine" / "mod" / "abc" / "info.ini").write_bytes(content)
                changed = dict(plan)
                changed["info"] = [(c, r, len(content) if c == "abc" else s, sha(content) if c == "abc" else d) for c, r, s, d in plan["info"]]
                self.refused(lambda changed=changed: modops.gx_expected_mods(changed, data, [1 << 20]), code)


class CopierTests(GenBase):
    def setUp(self):
        super().setUp()
        self.data = (b"0123456789abcdef" * (1 << 16)) * 3 + b"tail"
        self.src = self.tmp / "src.bin"
        self.src.write_bytes(self.data)
        self.dest = self.tmp / "dest"
        self.dest.mkdir()
        self.ledger, self.pins = {}, []
        self.hash_budget, self.copy_budget = [1 << 30], [1 << 30]

    def copy(self, size=None, digest=None, deadline=None, **kw):
        modops.gx_copy_bounded(self.src, self.dest / "out.bin", len(self.data) if size is None else size, digest or sha(self.data),
                               self.hash_budget, self.copy_budget, self.ledger, self.pins, deadline, **kw)

    def test_the_copy_is_exact_charges_both_budgets_and_ledgers_the_destination(self):
        self.copy()
        out = self.dest / "out.bin"
        self.assertEqual(out.read_bytes(), self.data)
        st = os.lstat(out)
        self.assertEqual(self.ledger[str(out)], ("file", st.st_dev, st.st_ino))
        self.assertEqual((self.hash_budget[0], self.copy_budget[0]), ((1 << 30) - len(self.data),) * 2)

    def test_short_budgets_and_a_free_space_reserve_refuse_before_the_destination_is_created(self):
        opened = []
        real = os.open

        def spy(path, *a, **k):
            opened.append(str(path))
            return real(path, *a, **k)
        with mock.patch.object(os, "open", spy):
            for label, hb, cb, kw in (("hash", [len(self.data) - 1], [1 << 30], {}), ("copy", [1 << 30], [len(self.data) - 1], {}),
                                      ("space", [1 << 30], [1 << 30], {"min_free_bytes": 1 << 62})):
                with self.subTest(label):
                    self.hash_budget, self.copy_budget = hb, cb
                    before = list(hb + cb)
                    self.refused(lambda kw=kw: self.copy(**kw), "GENERATION_SPACE" if label == "space" else "GENERATION_LIMIT")
                    self.assertEqual(hb + cb, before)
        self.assertEqual(opened, [])
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_the_destination_identity_is_in_the_ledger_before_its_first_byte(self):
        seen = []
        real = os.fdopen

        def fdopen(fd, mode="r", *a, **k):
            fh = real(fd, mode, *a, **k)
            if "w" not in mode:
                return fh

            class Proxy:
                def write(proxy, block):
                    seen.append(str(self.dest / "out.bin") in self.ledger)
                    return fh.write(block)

                def __getattr__(proxy, name):
                    return getattr(fh, name)

                def __enter__(proxy):
                    return proxy

                def __exit__(proxy, *exc):
                    return fh.__exit__(*exc)
            return Proxy()
        with mock.patch.object(os, "fdopen", fdopen):
            self.copy()
        self.assertTrue(seen and all(seen))

    def test_the_deadline_is_checked_before_every_block_and_a_partial_destination_stays_owned(self):
        now = [0.0]

        class Ticking(CountingFile):
            def read(proxy, n=-1):
                data = super().read(n)
                now[0] = 1000.0
                return data
        files = []

        def opener(path, mode="r", *a, **k):
            if str(path) == str(self.src):
                files.append(Ticking(path))
                return files[-1]
            return open(path, mode, *a, **k)
        with mock.patch.object(modops, "open", opener, create=True), mock.patch.object(modops.time, "monotonic", lambda: now[0]):
            self.refused(lambda: self.copy(deadline=100.0), "GENERATION_DEADLINE", "DEFER")
        self.assertLessEqual(len(files[0].log), 2)
        self.assertIn(str(self.dest / "out.bin"), self.ledger)
        self.assertTrue((self.dest / "out.bin").exists())
        self.assertLess((self.dest / "out.bin").stat().st_size, len(self.data))
        removed, kept = modops.tm_ledger_rollback(self.ledger, self.pins)
        self.assertEqual((len(removed), kept), (1, []))

    def test_an_expired_deadline_refuses_before_anything_is_opened(self):
        with mock.patch.object(modops.time, "monotonic", lambda: 50.0), mock.patch.object(modops, "open", side_effect=AssertionError, create=True):
            self.refused(lambda: self.copy(deadline=10.0), "GENERATION_DEADLINE")
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_a_source_that_changed_is_refused_and_added_bytes_are_never_read(self):
        size = len(self.data)
        self.refused(lambda: self.copy(size=size - 1), "GENERATION_SOURCE_CHANGED")
        self.assertEqual(list(self.dest.iterdir()), [])
        self.refused(lambda: self.copy(digest="0" * 64), "GENERATION_SOURCE_CHANGED")
        self.assertIn(str(self.dest / "out.bin"), self.ledger)
        (self.dest / "out.bin").unlink()
        self.ledger.clear()

        class Growing(CountingFile):
            def read(proxy, n=-1):
                if not proxy.log:
                    with open(self.src, "ab") as more:
                        more.write(b"g" * (1 << 20))
                return super().read(n)
        files = []

        def opener(path, mode="r", *a, **k):
            if str(path) == str(self.src):
                files.append(Growing(path))
                return files[-1]
            return open(path, mode, *a, **k)
        with mock.patch.object(modops, "open", opener, create=True):
            self.refused(lambda: self.copy(size=size), "GENERATION_SOURCE_CHANGED")
        self.assertLessEqual(files[0].bytes, size)

    def test_a_hard_linked_or_linked_source_and_an_existing_destination_are_refused_without_touching_a_foreign_file(self):
        alias = self.tmp / "alias.bin"
        os.link(self.src, alias)
        self.refused(self.copy, "GENERATION_SOURCE_CHANGED")
        os.unlink(alias)
        (self.dest / "out.bin").write_bytes(b"foreign")
        self.refused(self.copy, "GENERATION_COPY_FAILED")
        self.assertEqual((self.dest / "out.bin").read_bytes(), b"foreign")
        self.assertEqual(self.ledger, {})
        (self.dest / "out.bin").unlink()
        decoy = self.tmp / "decoy"
        decoy.mkdir()
        (decoy / "src.bin").write_bytes(self.data)
        link = self.tmp / "link"
        junction(decoy, link)
        self.src = link / "src.bin"
        self.copy()  # the source's parent may be any folder; only the file itself must be plain (its chain is pinned by the caller)
        self.assertEqual((self.dest / "out.bin").read_bytes(), self.data)

    def test_a_destination_whose_identity_cannot_be_registered_is_retained_as_uncertain_and_never_written(self):
        created = []
        real_open, real_fstat = os.open, os.fstat

        def opener(path, *a, **k):
            fd = real_open(path, *a, **k)
            if Path(path).name == "out.bin":
                created.append(fd)
            return fd

        def fstat(fd):
            if created and fd == created[0]:
                raise OSError("injected")
            return real_fstat(fd)
        with mock.patch.object(os, "open", opener), mock.patch.object(os, "fstat", fstat):
            error = self.refused(self.copy, "GENERATION_OWNERSHIP_UNPROVEN", "ROLLBACK_FAILED")
        self.assertEqual(self.ledger, {})
        self.assertEqual((self.dest / "out.bin").stat().st_size, 0)


class Faulty:
    """An open-file proxy that fails one operation, after asserting that the file is already in the cleanup ledger."""

    def __init__(self, fh, ledger, path, stage, replace=False):
        self.fh, self.ledger, self.path, self.stage, self.replace = fh, ledger, path, stage, replace

    def _fail(self, what):
        assert str(self.path) in self.ledger, "the identity was not ledgered before " + what
        if self.stage == what:
            if self.replace:
                self.fh.close()
                os.unlink(self.path)
                Path(self.path).write_bytes(b"foreign replacement")
            raise OSError(f"injected {what} failure")

    def write(self, block):
        self._fail("first")
        if self.stage == "partial":
            self.fh.write(block[:max(1, len(block) // 2)])
            self._fail("partial")
        return self.fh.write(block)

    def flush(self):
        self._fail("flush")
        return self.fh.flush()

    def fileno(self):
        return self.fh.fileno()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.fh.close()
        return False


def faulty_write(ledger_seen, target, stage, replace=False):
    """Patch gx_write_owned so that the file named `target` fails at `stage` (first, partial, flush or fsync)."""
    real = modops.gx_write_owned
    real_fdopen, real_fsync = os.fdopen, os.fsync

    def wrapper(path, data, ledger, pins, deadline):
        if Path(path).name != target:
            return real(path, data, ledger, pins, deadline)

        def fdopen(fd, mode="r", *a, **k):
            return Faulty(real_fdopen(fd, mode, *a, **k), ledger, path, stage, replace)

        def fsync(fd):
            assert str(path) in ledger, "the identity was not ledgered before fsync"
            if stage == "fsync":
                raise OSError("injected fsync failure")
            return real_fsync(fd)
        with mock.patch.object(os, "fdopen", fdopen), mock.patch.object(os, "fsync", fsync):
            ledger_seen.append(str(path))
            return real(path, data, ledger, pins, deadline)
    return mock.patch.object(modops, "gx_write_owned", wrapper)


def raising_at(name, call, exc, when=None):
    """Patch modops.<name> so that its `call`-th invocation (1-based; matching `when` if given) raises exc."""
    real, count = getattr(modops, name), [0]

    def inner(*a, **k):
        if when is None or when(*a, **k):
            count[0] += 1
            if count[0] == call:
                raise exc
        return real(*a, **k)
    inner.count = count
    return mock.patch.object(modops, name, inner)


def spy_on(test, stack, *names):
    """Count the calls of the named modops functions (and forward them)."""
    counts = {}
    for name in names:
        real = getattr(modops, name)

        def inner(*a, _real=real, _name=name, **k):
            counts[_name] = counts.get(_name, 0) + 1
            return _real(*a, **k)
        stack.enter_context(mock.patch.object(modops, name, inner))
    return counts


class RollbackBase(GenBase):
    def assert_clean_rollback(self, events):
        (attempt,) = self.attempts()
        self.assertEqual(self.events(attempt), events)
        self.assertEqual([p.name for p in attempt.iterdir()], ["journal.jsonl"])
        self.assertFalse(self.paths["context"].exists())
        self.assertFalse((self.root / modops.GX_LOCK_NAME).exists())
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), sorted([modops.GENERATION_MARKER_NAME, ".state"]))
        self.assertEqual(self.observe()["state"], "ABSENT")

    def assert_retained(self, error, last):
        self.assertEqual((error.code, error.status), ("GENERATION_RETAINED", "ROLLBACK_FAILED"))
        (attempt,) = self.attempts()
        self.assertEqual(self.events(attempt)[-1], last)
        self.assertFalse((self.root / modops.GX_LOCK_NAME).exists())
        return attempt


class RollbackTests(RollbackBase):
    def test_a_failure_before_the_opener_removes_only_what_the_attempt_created_and_keeps_the_original_exit_code(self):
        plain, defer = modops.ModopsError("GENERATION_TEST", "injected"), modops.ModopsError("GENERATION_DEADLINE", "injected", "DEFER")
        human = modops.ModopsError("GENERATION_TEST", "injected", "NEEDS_HUMAN")
        cases = [("a run folder", "gx_mkdir_owned", 5, plain, ["BEGIN", "ROLLED_BACK"]),
                 ("the stage-2 proof", "gx_roots_proof", 1, plain, ["BEGIN", "ROLLED_BACK"]),
                 ("the first app copy", "gx_copy_bounded", 1, plain, ["BEGIN", "ROLLED_BACK"]),
                 ("a later app copy", "gx_copy_bounded", 4, defer, ["BEGIN", "ROLLED_BACK"]),
                 ("the Data copy", "gx_copy_bounded", len(self.recipe["inventory_map"]) + 1, human, ["BEGIN", "ROLLED_BACK"]),
                 ("the settings file", "gx_write_owned", 1, plain, ["BEGIN", "ROLLED_BACK"]),
                 ("the active-mods file", "gx_write_owned", 3, plain, ["BEGIN", "ROLLED_BACK"]),
                 ("the expected names", "gx_expected_mods", 1, plain, ["BEGIN", "ROLLED_BACK"]),
                 ("the final verification", "gx_verify_context", 1, plain, ["BEGIN", "ROLLED_BACK"]),
                 ("the receipt", "gx_context_receipt", 1, plain, ["BEGIN", "STAGED", "ROLLED_BACK"]),
                 ("the ledger digest", "gx_ledger_sha", 1, plain, ["BEGIN", "ROLLED_BACK"])]
        for label, name, call, exc, events in cases:
            with self.subTest(label):
                shutil.rmtree(self.root, True)
                with raising_at(name, call, exc):
                    error = self.refused(lambda: self.prepare())
                self.assertEqual((error.code, error.status), (exc.code, exc.status))
                self.assert_clean_rollback(events)
                self.assertEqual(modops.ni_lookup(self.attempts()[0] / "run"), "absent")

    def test_an_unexpected_exception_and_an_interrupt_get_the_same_cleanup(self):
        with raising_at("gx_copy_bounded", 2, RuntimeError("boom")):
            self.refused(lambda: self.prepare(), "GENERATION_FAILED", "FAIL")
        self.assert_clean_rollback(["BEGIN", "ROLLED_BACK"])
        shutil.rmtree(self.root)
        with raising_at("gx_copy_bounded", 2, KeyboardInterrupt()):
            with self.assertRaises(KeyboardInterrupt):
                self.prepare()
        self.assert_clean_rollback(["BEGIN", "ROLLED_BACK"])

    def test_a_failed_journal_append_of_the_staged_event_rolls_back(self):
        with raising_at("gx_journal_append", 1, modops.ModopsError("GENERATION_JOURNAL_FAILED", "injected"), when=lambda p, e, *a, **k: e["event"] == "STAGED"):
            self.refused(lambda: self.prepare(), "GENERATION_JOURNAL_FAILED")
        self.assert_clean_rollback(["BEGIN", "ROLLED_BACK"])

    def test_foreign_replacements_and_unledgered_entries_are_kept_and_the_attempt_is_retained(self):
        for label in ("replaced file", "foreign entry in an owned folder", "replaced folder"):
            with self.subTest(label):
                shutil.rmtree(self.root, True)
                foreign = {}

                def tamper(*a, **k):
                    run = next(self.paths["gid"].glob("a*")) / "run"
                    if label == "replaced file":
                        target = run / "app" / "FNIS.esp"
                        target.unlink()
                        target.write_bytes(b"foreign bytes")
                        foreign[target] = b"foreign bytes"
                    elif label == "foreign entry in an owned folder":
                        (run / "cwd" / "stray.txt").write_bytes(b"foreign stray")
                        foreign[run / "cwd" / "stray.txt"] = b"foreign stray"
                    else:
                        target = run / "home" / "local"
                        target.rmdir()
                        target.mkdir()
                        (target / "x").write_bytes(b"x")
                        foreign[target / "x"] = b"x"
                    raise modops.ModopsError("GENERATION_TEST", "injected after creation")
                with mock.patch.object(modops, "gx_expected_mods", tamper):
                    error = self.refused(lambda: self.prepare())
                attempt = self.assert_retained(error, "RETAINED")
                self.assertEqual({p: p.read_bytes() for p in foreign}, foreign)
                self.assertTrue(list(attempt.glob("run")))
                before = snapshot(self.root)
                self.refused(lambda: self.prepare(execute=False), "GENERATION_RETAINED", "ROLLBACK_FAILED")
                self.refused(lambda: self.prepare(), "GENERATION_RETAINED", "ROLLBACK_FAILED")
                self.assertEqual(snapshot(self.root), before)

    def test_process_death_during_cleanup_leaves_a_retained_attempt_and_releases_the_lock(self):
        with raising_at("gx_copy_bounded", 2, modops.ModopsError("GENERATION_TEST", "injected")), \
                mock.patch.object(modops, "gx_rollback", side_effect=Died()):
            with self.assertRaises(Died):
                self.prepare()
        self.assertFalse((self.root / modops.GX_LOCK_NAME).exists())
        (attempt,) = self.attempts()
        self.assertEqual(self.events(attempt), ["BEGIN"])
        before = snapshot(self.root)
        self.refused(lambda: self.prepare(execute=False), "GENERATION_RETAINED", "ROLLBACK_FAILED")
        self.refused(lambda: self.prepare(), "GENERATION_RETAINED", "ROLLBACK_FAILED")
        self.assertEqual(snapshot(self.root), before)


class AuthoredWriteTests(RollbackBase):
    CATEGORIES = (("settings", "Settings.json"), ("active", "ActiveMods.json"), ("stub", "SkyrimSE.exe"))

    def test_identities_are_ledgered_before_the_failing_operation_and_the_owned_file_is_removed_for_every_category(self):
        for category, name in self.CATEGORIES:
            for stage in ("first", "partial", "flush", "fsync"):
                with self.subTest(category, stage=stage):
                    shutil.rmtree(self.root, True)
                    seen = []
                    with faulty_write(seen, name, stage), contextlib.ExitStack() as stack:
                        counts = spy_on(self, stack, "tm_write_new", "tm_ledger_rollback")
                        if category == "stub" and stage in ("first", "partial"):
                            self.assertEqual(self.prepare()["state"], "READY")  # an empty file has no content write to fail
                            continue
                        error = self.refused(lambda: self.prepare(), "GENERATION_WRITE_FAILED", "FAIL")
                    self.assertEqual(len(seen), 1)
                    self.assertEqual(counts.get("tm_write_new"), 1)  # only the root marker; never the receipt
                    self.assert_clean_rollback(["BEGIN", "ROLLED_BACK"])
                    self.assertEqual(counts.get("tm_ledger_rollback"), 1)

    def test_no_receipt_window_work_happens_after_an_authored_write_failure(self):
        with faulty_write([], "Settings.json", "partial"), contextlib.ExitStack() as stack:
            counts = spy_on(self, stack, "tm_write_new", "gx_context_receipt", "gx_verify_context", "gx_expected_mods")
            self.refused(lambda: self.prepare(), "GENERATION_WRITE_FAILED")
        self.assertEqual(counts, {"tm_write_new": 1})  # only the root marker
        self.assert_clean_rollback(["BEGIN", "ROLLED_BACK"])

    def test_a_foreign_replacement_of_a_partially_written_file_is_kept_and_the_attempt_is_retained(self):
        for category, name in self.CATEGORIES[:2]:
            with self.subTest(category):
                shutil.rmtree(self.root, True)
                with faulty_write([], name, "partial", replace=True):
                    error = self.refused(lambda: self.prepare())
                attempt = self.assert_retained(error, "RETAINED")
                found = [p for p in (attempt / "run").rglob(name)]
                self.assertEqual([p.read_bytes() for p in found], [b"foreign replacement"])

    def test_an_identity_that_cannot_be_registered_yields_retained_never_a_rollback_pass_and_nothing_is_written_to_it(self):
        for category, name in self.CATEGORIES:
            with self.subTest(category):
                shutil.rmtree(self.root, True)
                created = []
                real_open, real_fstat = os.open, os.fstat

                def opener(path, *a, **k):
                    fd = real_open(path, *a, **k)
                    if Path(path).name == name:
                        created.append(fd)
                    return fd

                def fstat(fd):
                    if created and fd == created[0]:
                        created.clear()
                        raise OSError("injected")
                    return real_fstat(fd)
                with mock.patch.object(os, "open", opener), mock.patch.object(os, "fstat", fstat):
                    error = self.refused(lambda: self.prepare())
                attempt = self.assert_retained(error, "RETAINED")
                found = list((attempt / "run").rglob(name))
                self.assertEqual([p.stat().st_size for p in found], [0])
                events = [json.loads(line) for line in (attempt / "journal.jsonl").read_bytes().splitlines()]
                self.assertEqual(events[-1]["code"], "GENERATION_OWNERSHIP_UNPROVEN")
                self.assertNotIn("ROLLED_BACK", [e["event"] for e in events])

    def test_a_directory_whose_identity_cannot_be_registered_is_retained_as_uncertain(self):
        real_mkdir, real_lstat = os.mkdir, os.lstat
        made = []

        def mkdir(path, *a, **k):
            real_mkdir(path, *a, **k)
            if Path(path).name == "temp":
                made.append(str(path))

        def lstat(path, *a, **k):
            if made and str(path) == made[0]:
                made.clear()
                raise OSError("injected")
            return real_lstat(path, *a, **k)
        with mock.patch.object(os, "mkdir", mkdir), mock.patch.object(os, "lstat", lstat):
            error = self.refused(lambda: self.prepare())
        attempt = self.assert_retained(error, "RETAINED")
        self.assertTrue((attempt / "run" / "temp").is_dir())

    def test_an_existing_file_is_never_opened_and_an_expired_deadline_creates_nothing(self):
        target = self.tmp / "authored.json"
        target.write_bytes(b"foreign")
        self.refused(lambda: modops.gx_write_owned(target, b"x", {}, [], None), "GENERATION_WRITE_FAILED")
        self.assertEqual(target.read_bytes(), b"foreign")
        other = self.tmp / "other.json"
        with mock.patch.object(modops.time, "monotonic", lambda: 50.0):
            self.refused(lambda: modops.gx_write_owned(other, b"x", {}, [], 10.0), "GENERATION_DEADLINE")
        self.assertFalse(other.exists())
        ledger = {}
        ident = modops.gx_write_owned(other, b"exact bytes", ledger, [], None)
        self.assertEqual((other.read_bytes(), ledger[str(other)]), (b"exact bytes", ("file", *ident)))

    def test_the_receipts_own_window_keeps_the_unchanged_exclusive_writer(self):
        with contextlib.ExitStack() as stack:
            paths = []
            real = modops.tm_write_new

            def write_new(path, data, pins):
                paths.append(Path(path).name)
                return real(path, data, pins)
            stack.enter_context(mock.patch.object(modops, "tm_write_new", write_new))
            owned = []
            real_owned = modops.gx_write_owned

            def write_owned(path, *a, **k):
                owned.append(Path(path).name)
                return real_owned(path, *a, **k)
            stack.enter_context(mock.patch.object(modops, "gx_write_owned", write_owned))
            self.prepare()
        self.assertEqual(paths, [modops.GENERATION_MARKER_NAME, "context.json"])
        self.assertEqual(owned, ["Settings.json", "SkyrimSE.exe", "ActiveMods.json"])


class AlteredStat:
    """A stat result of another volume: st_dev changed, every other field the real one."""

    def __init__(self, st):
        self._st = st
        self.st_dev = st.st_dev ^ 1

    def __getattr__(self, name):
        return getattr(self._st, name)


def altered_stat(st):
    return AlteredStat(st)


def fake_windows(real, volume=None, children=None, only=None):
    """A substitute for pd_win whose volume answer (and folder listings) differ, for paths selected by `only`."""
    class Fake(modops._PdWin):
        def volume(inner, path):
            if volume is not None and (only is None or only(path)):
                return volume(path) if callable(volume) else volume
            return real.volume(path)

        def children(inner, folder, limit):
            found = real.children(folder, limit)
            return children(folder, found) if children is not None else found

        def file_id(inner, path):
            return real.file_id(path)

        def final_path(inner, path):
            return real.final_path(path)
    return mock.patch.object(modops, "pd_win", Fake())


class VolumeTests(RollbackBase):
    def test_an_absent_root_and_an_existing_empty_root_both_build_and_a_nonempty_unmarked_one_is_refused(self):
        self.assertEqual(self.prepare()["state"], "READY")
        shutil.rmtree(self.root)
        self.root.mkdir()
        record = self.prepare()
        self.assertEqual(record["state"], "READY")
        self.assertEqual((self.root / modops.GENERATION_MARKER_NAME).read_bytes(), modops.GX_MARKER)
        other = self.tmp / "o"
        self.assertLessEqual(modops.gx_longest_path(other, self.recipe, self.source["inventory"]), modops.GX_PATH_MAX)
        other.mkdir()
        (other / "keep.txt").write_bytes(b"the owner's file")
        self.root = other
        self.refused(lambda: self.prepare(), "GENERATION_STATE_UNKNOWN", "ROLLBACK_FAILED")
        self.assertEqual(sorted(p.name for p in other.iterdir()), ["keep.txt"])

    def test_a_generation_root_whose_parent_does_not_exist_is_refused_before_anything_is_created(self):
        self.root = self.tmp / "m" / "g"
        self.assertLessEqual(modops.gx_longest_path(self.root, self.recipe, self.source["inventory"]), modops.GX_PATH_MAX)
        before = snapshot(self.tmp)
        for execute in (False, True):
            self.refused(lambda execute=execute: self.prepare(execute=execute), "GENERATION_OUTPUT_UNSAFE")
        self.assertEqual(snapshot(self.tmp), before)

    def test_an_unsupported_ancestor_volume_creates_nothing_for_a_new_or_an_existing_root(self):
        real = modops.pd_win
        for label, answer in (("fat", ("FAT32", 3)), ("refs", ("ReFS", 3)), ("network", ("NTFS", 4))):
            for existing in (False, True):
                with self.subTest(label, existing=existing):
                    shutil.rmtree(self.root, True)
                    if existing:
                        self.root.mkdir()
                    before = snapshot(self.tmp)
                    with fake_windows(real, volume=answer), contextlib.ExitStack() as stack:
                        counts = spy_on(self, stack, "gx_mkdir_owned", "tm_write_new", "gx_copy_bounded", "gx_lock_create")
                        for execute in (False, True):
                            self.refused(lambda execute=execute: self.prepare(execute=execute), "GENERATION_VOLUME_UNSUPPORTED")
                    self.assertEqual(counts, {})
                    self.assertEqual(snapshot(self.tmp), before)

    def test_a_changed_device_or_a_reparse_point_after_directory_creation_stops_before_any_payload_copy(self):
        for label, changed in (("device", "cwd"), ("device", ".state"), ("device", "gen"), ("junction", "temp")):
            with self.subTest(label, changed=changed):
                shutil.rmtree(self.root, True)
                decoy = self.tmp / f"decoy-{label}-{changed.strip('.')}"
                (decoy / "keep").mkdir(parents=True)
                (decoy / "keep" / "sentinel.txt").write_bytes(b"sentinel")
                before = snapshot(decoy)
                real_mkdir, real_lstat = modops.gx_mkdir_owned, os.lstat

                def swap_after(path, pins, ledger, pin=True):
                    ident = real_mkdir(path, pins, ledger, pin)
                    if Path(path).name == "temp" and label == "junction":
                        os.rmdir(path)
                        junction(decoy, path)
                    return ident

                def lstat(path, *a, **k):
                    st = real_lstat(path, *a, **k)
                    return altered_stat(st) if label == "device" and Path(path).name == changed else st
                with mock.patch.object(modops, "gx_mkdir_owned", swap_after), mock.patch.object(os, "lstat", lstat), \
                        contextlib.ExitStack() as stack:
                    counts = spy_on(self, stack, "gx_copy_bounded", "gx_write_owned")
                    error = self.refused(lambda: self.prepare())
                self.assertEqual(counts, {})
                self.assertEqual(snapshot(decoy), before)
                if label == "device":
                    self.assertEqual(error.code, "GENERATION_VOLUME_UNSUPPORTED")
                    self.assert_clean_rollback(["BEGIN", "ROLLED_BACK"])
                else:
                    self.assertEqual((error.code, error.status), ("GENERATION_RETAINED", "ROLLBACK_FAILED"))
                    self.assertEqual(error.__cause__.code, "GENERATION_IDENTITY_CHANGED")
                    if os.path.lexists(self.attempts()[0] / "run" / "temp"):
                        os.rmdir(self.attempts()[0] / "run" / "temp")

    def test_a_changed_device_at_the_final_verification_is_refused_and_rolled_back(self):
        real, calls = modops.gx_roots_proof, [0]
        real_lstat = os.lstat

        def roots(paths, pins, ledger, dev):
            calls[0] += 1
            if calls[0] == 2:
                with mock.patch.object(os, "lstat", lambda p, *a, **k: altered_stat(real_lstat(p, *a, **k)) if Path(p).name == "cwd" else real_lstat(p, *a, **k)):
                    return real(paths, pins, ledger, dev)
            return real(paths, pins, ledger, dev)
        with mock.patch.object(modops, "gx_roots_proof", roots):
            self.refused(lambda: self.prepare(), "GENERATION_VOLUME_UNSUPPORTED")
        self.assertEqual(calls[0], 2)
        self.assert_clean_rollback(["BEGIN", "ROLLED_BACK"])

    def test_the_final_proof_runs_on_the_destination_clone_not_on_the_source(self):
        real, seen = modops.pd_win, []
        app = self.attempt_paths("a00000000")["app"].name

        def answer(path):
            seen.append(str(path))
            return ("FAT32", 3) if Path(path).name == "app" and "run" in Path(path).parts else real.volume(path)
        with fake_windows(real, volume=answer):
            error = self.refused(lambda: self.prepare(), "PANDORA_VOLUME_UNSUPPORTED")
        self.assertTrue([s for s in seen if s.endswith("\\run\\app")])
        self.assertEqual(self.tool["state"], "COMMITTED")
        self.assert_clean_rollback(["BEGIN", "ROLLED_BACK"])

    def test_an_alias_problem_on_the_clone_refuses_the_build_and_is_drift_at_replay(self):
        real = modops.pd_win

        def collide(folder, found):
            if len(found) < 2 or not str(folder).endswith("\\run\\app"):
                return found
            return [(n, found[1][0].upper() if i == 0 else a) for i, (n, a) in enumerate(found)]
        with fake_windows(real, children=collide):
            self.refused(lambda: self.prepare(), "PANDORA_ALIAS_COLLISION")
        self.assert_clean_rollback(["BEGIN", "ROLLED_BACK"])
        shutil.rmtree(self.root)
        self.assertEqual(self.prepare()["state"], "READY")
        with fake_windows(real, children=lambda folder, found: found + [("extra.txt", "")] if str(folder).endswith("\\run\\app") else found):
            self.refused(lambda: self.prepare(execute=False), "GENERATION_CONTEXT_DRIFT", "FAIL")


class BudgetTests(RollbackBase):
    def expected(self, attempt):
        paths = self.attempt_paths(attempt)
        payload = sum(size for size, _ in self.recipe["inventory_map"].values())
        data = sum(size for size, _ in self.source["inventory"].values())
        info = sum(size for rel, (size, _) in self.source["inventory"].items() if rel.endswith("info.ini"))
        z, a = paths["settings"].stat().st_size, paths["active"].stat().st_size
        return {"copy_app": payload, "copy_data": data, "verify_app": payload + z, "verify_data": data, "verify_output": a,
                "info_ini": info}, 2 * payload + 2 * data + z + a + info

    def test_the_content_ledger_equals_the_formula_exactly_per_phase_and_ends_at_zero(self):
        need = self.need()
        budget = [need["total"]]
        record = self.prepare(budget=budget)
        phases, total = self.expected(record["attempt"])
        self.assertEqual(budget, [0])
        self.assertEqual((record["spent"], need["total"], need["phases"]), (phases, total, phases))
        self.assertEqual(self.context()["observed"]["content_ledger"], {"total": total, "phases": phases})
        self.assertEqual(sum(record["spent"].values()), total)

    def test_one_byte_under_the_formula_refuses_before_anything_is_created_and_a_surplus_is_not_spent(self):
        need = self.need()
        before = snapshot(self.tmp)
        with contextlib.ExitStack() as stack:
            counts = spy_on(self, stack, "gx_mkdir_owned", "tm_write_new", "gx_lock_create")
            self.refused(lambda: self.prepare(budget=[need["total"] - 1]), "GENERATION_HASH_BUDGET")
        self.assertEqual((counts, snapshot(self.tmp), self.root.exists()), ({}, before, False))
        budget = [need["total"] + 7]
        self.prepare(budget=budget)
        self.assertEqual(budget, [7])

    def test_the_copy_budget_is_checked_before_anything_is_created(self):
        need = self.need()
        before = snapshot(self.tmp)
        self.refused(lambda: self.prepare(max_copy_bytes=need["copy"] - 1), "GENERATION_LIMIT")
        self.assertEqual((snapshot(self.tmp), self.root.exists()), (before, False))
        self.prepare(max_copy_bytes=need["copy"])

    def test_the_reserve_for_free_space_is_checked_before_anything_is_created(self):
        before = snapshot(self.tmp)
        with mock.patch.object(modops, "_acq_free", lambda path: self.need()["copy"] + modops.GX_BUNDLE_BYTES + modops.GX_OUTPUT_MAX_BYTES - 1):
            self.refused(lambda: self.prepare(), "GENERATION_SPACE")
        self.assertEqual((snapshot(self.tmp), self.root.exists()), (before, False))
        with mock.patch.object(modops, "_acq_free", lambda path: self.need()["copy"] + modops.GX_BUNDLE_BYTES + modops.GX_OUTPUT_MAX_BYTES):
            self.prepare()

    def test_every_content_byte_read_in_the_whole_success_path_is_in_the_ledger_and_no_uncounted_reader_exists(self):
        need = self.need()
        roots = [str(self.tool["payload"]).lower(), str(self.source["final"]).lower(), str(self.root).lower()]
        files = []

        def opener(path, mode="r", *a, **k):
            text = str(path).lower().replace("\\\\?\\", "")
            if "b" in mode and "r" in mode and any(text.startswith(r) for r in roots):
                files.append((text, CountingFile(path)))
                return files[-1][1]
            return open(path, mode, *a, **k)
        with mock.patch.object(modops, "open", opener, create=True):
            record = self.prepare(budget=[need["total"]])
        meta = (modops.GENERATION_MARKER_NAME.lower(), "journal.jsonl", "context.json", ".gen.lock")
        content = sum(f.bytes for text, f in files if not text.endswith(meta))
        self.assertEqual(content, need["total"])
        self.assertEqual(sum(record["spent"].values()), need["total"])

    def test_the_metadata_budget_caps_the_state_reads_and_is_a_hard_refusal(self):
        self.prepare()
        proof = modops.gx_ancestry_proof(self.root)
        self.refused(lambda: modops.gx_observe_state(self.paths, self.cin, [100], None, None, None, proof["pins"]), "GENERATION_HASH_BUDGET")
        self.assertEqual(modops.GX_META_BUDGET, 4 << 20)

    def test_the_replay_budget_is_the_same_formula_and_one_byte_less_is_refused_without_a_write(self):
        self.prepare()
        need = self.need()
        replay = need["total"] - need["phases"]["copy_app"] - need["phases"]["copy_data"]
        proof = modops.gx_ancestry_proof(self.root)
        observe = lambda budget: modops.gx_observe_state(self.paths, self.cin, [modops.GX_META_BUDGET], [budget], None, None, proof["pins"])
        with RecordedWrites(self) as writes:
            self.assertEqual(observe(replay)["state"], "READY")
            error = self.refused(lambda: observe(replay - 1))
            self.assertIn(error.code, ("GENERATION_HASH_BUDGET", "PANDORA_HASH_BUDGET"))
        self.assertEqual(writes.calls, [])


class CommitWindowTests(RollbackBase):
    def test_deadline_expiring_in_receipt_construction_refuses_before_the_opener(self):
        clock = [0.0]
        real = modops.gx_context_receipt

        def late(*a, **k):
            result = real(*a, **k)
            clock[0] = 1_000_000.0
            return result

        with mock.patch.object(modops.time, "monotonic", lambda: clock[0]), \
                mock.patch.object(modops, "gx_context_receipt", late):
            self.refused(lambda: self.prepare(), "GENERATION_DEADLINE", "DEFER")
        self.assertFalse(self.paths["context"].exists())
        self.assert_clean_rollback(["BEGIN", "STAGED", "ROLLED_BACK"])

    def fail_append(self, names):
        real = modops.gx_journal_append

        def append(path, event, pins, create_new=False):
            if event["event"] in names:
                raise modops.ModopsError("GENERATION_JOURNAL_FAILED", "injected")
            return real(path, event, pins, create_new)
        return mock.patch.object(modops, "gx_journal_append", append)

    def deletion_spies(self, stack):
        return spy_on(self, stack, "gx_rollback", "tm_ledger_rollback", "tm_owned_delete", "tm_takeback_published")

    def unlinks(self, stack):
        calls, real_unlink, real_rmdir = [], os.unlink, os.rmdir

        def unlink(path, *a, **k):
            calls.append(("unlink", Path(path).name))
            return real_unlink(path, *a, **k)

        def rmdir(path, *a, **k):
            calls.append(("rmdir", Path(path).name))
            return real_rmdir(path, *a, **k)
        stack.enter_context(mock.patch.object(os, "unlink", unlink))
        stack.enter_context(mock.patch.object(os, "rmdir", rmdir))
        return calls

    def test_a_valid_receipt_with_a_verified_tail_is_read_only_ready_then_the_lock_closes_it_and_the_run_event_becomes_legal(self):
        with self.fail_append({"CONTEXT_COMMITTED", "RETAINED"}), contextlib.ExitStack() as stack:
            counts, calls = self.deletion_spies(stack), self.unlinks(stack)
            error = self.refused(lambda: self.prepare())
        self.assertEqual((error.code, error.status), ("GENERATION_RETAINED", "ROLLBACK_FAILED"))
        self.assertEqual(counts, {})
        self.assertEqual(calls, [("unlink", modops.GX_LOCK_NAME)])
        (attempt,) = self.attempts()
        self.assertEqual(self.events(attempt), ["BEGIN", "STAGED", "CONTEXT_VERIFIED"])
        self.assertTrue(self.paths["context"].is_file() and (attempt / "run").is_dir())
        before = snapshot(self.root)
        with RecordedWrites(self) as writes:
            state = self.observe()
            check, again = self.prepare(execute=False), self.prepare()
        self.assertEqual(writes.calls, [])
        self.assertEqual((state["state"], state["journal_tail"], state["receipt_valid"]), ("READY", "COMMITTED_EVENT_MISSING", True))
        self.assertEqual((check["journal_tail"], again["journal_tail"], again["created"]), ("COMMITTED_EVENT_MISSING",) * 2 + (False,))
        self.assertEqual(snapshot(self.root), before)
        names = self.events(attempt)
        self.assertNotIn("RUN_INTENT", modops.gx_legal_successors(names))
        self.assertEqual(modops.gx_legal_successors(names), ("CONTEXT_COMMITTED", "RETAINED"))
        closed = modops.gx_close_context(self.cin, self.root)
        self.assertEqual((closed["state"], closed["journal_tail"]), ("READY", None))
        names = self.events(attempt)
        self.assertEqual(names, ["BEGIN", "STAGED", "CONTEXT_VERIFIED", "CONTEXT_COMMITTED"])
        self.assertIn("RUN_INTENT", modops.gx_legal_successors(names))
        self.assertEqual(self.observe()["journal_tail"], None)
        self.assertFalse((self.root / modops.GX_LOCK_NAME).exists())
        self.refused(lambda: modops.gx_close_context(self.cin, self.root), "GENERATION_CLOSE_REFUSED")
        events = [json.loads(line) for line in (attempt / "journal.jsonl").read_bytes().splitlines()]
        self.assertEqual(events[-1]["receipt_sha256"], events[-2]["context_receipt_sha256"])

    def test_closing_reverifies_under_the_lock_and_never_closes_a_drifted_or_locked_context(self):
        with self.fail_append({"CONTEXT_COMMITTED", "RETAINED"}):
            self.refused(lambda: self.prepare())
        (attempt,) = self.attempts()
        victim = attempt / "run" / "game" / "Data" / "meshes" / "actors" / "character" / "behaviors" / "a.hkx"
        original = victim.read_bytes()
        victim.write_bytes(original + b"!")
        before = snapshot(self.root)
        self.refused(lambda: modops.gx_close_context(self.cin, self.root), "GENERATION_CONTEXT_DRIFT")
        self.assertFalse((self.root / modops.GX_LOCK_NAME).exists())
        self.assertEqual(snapshot(self.root), before)
        victim.write_bytes(original)
        (self.root / modops.GX_LOCK_NAME).write_bytes(b"stale")
        self.refused(lambda: modops.gx_close_context(self.cin, self.root), "GENERATION_LOCKED")
        self.assertEqual((self.root / modops.GX_LOCK_NAME).read_bytes(), b"stale")
        (self.root / modops.GX_LOCK_NAME).unlink()
        self.assertEqual(modops.gx_close_context(self.cin, self.root)["state"], "READY")

    def test_a_retained_tail_is_terminal_even_with_a_valid_receipt_and_no_event_can_follow_it(self):
        with self.fail_append({"CONTEXT_COMMITTED"}), contextlib.ExitStack() as stack:
            counts, calls = self.deletion_spies(stack), self.unlinks(stack)
            error = self.refused(lambda: self.prepare())
        self.assertEqual((error.code, error.status), ("GENERATION_RETAINED", "ROLLBACK_FAILED"))
        self.assertEqual((counts, calls), ({}, [("unlink", modops.GX_LOCK_NAME)]))
        (attempt,) = self.attempts()
        events = [json.loads(line) for line in (attempt / "journal.jsonl").read_bytes().splitlines()]
        self.assertEqual([e["event"] for e in events], ["BEGIN", "STAGED", "CONTEXT_VERIFIED", "RETAINED"])
        self.assertEqual((events[-1]["code"], events[-1]["phase"]), ("CONTEXT_COMMIT_UNCERTAIN", "COMMIT_WINDOW"))
        before = snapshot(self.root)
        with RecordedWrites(self) as writes:
            state = self.observe()
            self.assertEqual((state["state"], state["receipt_valid"], state["receipt_bound"], state["retained_code"]),
                             ("RETAINED", True, True, "CONTEXT_COMMIT_UNCERTAIN"))
            self.assertNotIn("journal_tail", state)
            self.refused(lambda: self.prepare(execute=False), "GENERATION_RETAINED", "ROLLBACK_FAILED")
            self.refused(lambda: self.prepare(), "GENERATION_RETAINED", "ROLLBACK_FAILED")
        self.assertEqual((writes.calls, snapshot(self.root)), ([], before))
        self.refused(lambda: modops.gx_close_context(self.cin, self.root), "GENERATION_CLOSE_REFUSED")
        self.assertEqual(modops.gx_legal_successors([e["event"] for e in events]), ())
        for forged in ({"event": "CONTEXT_COMMITTED", "receipt_sha256": events[2]["context_receipt_sha256"]},
                       {"event": "RUN_INTENT", "x": 1}, {"event": "ROLLED_BACK", "code": "X", "removed": 0},
                       {"event": "RETAINED", "code": "X", "phase": "p", "kept": []}):
            with self.subTest(forged["event"]):
                journal = attempt / "journal.jsonl"
                raw = journal.read_bytes()
                journal.write_bytes(raw + json.dumps(forged, sort_keys=True, separators=(",", ":")).encode() + b"\n")
                self.refused(lambda: self.observe(content=False), "GENERATION_STATE_UNKNOWN", "ROLLBACK_FAILED")
                journal.write_bytes(raw)
        self.assertEqual(snapshot(self.root), before)

    def test_a_torn_or_partial_receipt_stays_retained_and_is_never_deleted(self):
        real = modops.tm_write_new

        def torn(path, data, pins):
            if Path(path).name == "context.json":
                Path(path).write_bytes(data[: len(data) // 2])
                raise modops.ModopsError("MATERIALIZE_WRITE_FAILED", "injected after a partial write")
            return real(path, data, pins)
        for label, fail in (("retained event written", set()), ("retained event also lost", {"RETAINED"})):
            with self.subTest(label):
                shutil.rmtree(self.root, True)
                with mock.patch.object(modops, "tm_write_new", torn), self.fail_append(fail), contextlib.ExitStack() as stack:
                    counts, calls = self.deletion_spies(stack), self.unlinks(stack)
                    error = self.refused(lambda: self.prepare())
                self.assertEqual((error.code, error.status), ("GENERATION_RETAINED", "ROLLBACK_FAILED"))
                self.assertEqual((counts, calls), ({}, [("unlink", modops.GX_LOCK_NAME)]))
                partial = self.paths["context"].read_bytes()
                self.assertTrue(partial and not partial.endswith(b"}\n"))
                before = snapshot(self.root)
                with RecordedWrites(self) as writes:
                    if fail:
                        self.refused(lambda: self.observe(content=False), "GENERATION_STATE_UNKNOWN", "ROLLBACK_FAILED")
                        self.refused(lambda: self.prepare(execute=False), "GENERATION_STATE_UNKNOWN", "ROLLBACK_FAILED")
                    else:
                        state = self.observe(content=False)
                        self.assertEqual((state["state"], state["receipt_valid"], state["receipt_present"]), ("RETAINED", False, True))
                        self.refused(lambda: self.prepare(), "GENERATION_RETAINED", "ROLLBACK_FAILED")
                self.assertEqual((writes.calls, snapshot(self.root)), ([], before))
                self.assertEqual(self.paths["context"].read_bytes(), partial)

    def test_deadline_expiring_after_context_verified_before_receipt_creation_retains_and_refuses_replay(self):
        for label, fail in (("retained event written", set()), ("retained event lost", {"RETAINED"})):
            with self.subTest(label):
                shutil.rmtree(self.root, True)
                clock = [0.0]
                real_append = modops.gx_journal_append

                def late_append(path, event, pins, create_new=False):
                    if event["event"] in fail:
                        raise modops.ModopsError("GENERATION_JOURNAL_FAILED", "injected")
                    result = real_append(path, event, pins, create_new=create_new)
                    if event["event"] == "CONTEXT_VERIFIED":
                        clock[0] = 1_000_000.0
                    return result

                with mock.patch.object(modops.time, "monotonic", lambda: clock[0]), \
                        mock.patch.object(modops, "gx_journal_append", late_append), \
                        contextlib.ExitStack() as stack:
                    counts, calls = self.deletion_spies(stack), self.unlinks(stack)
                    error = self.refused(lambda: self.prepare())

                self.assertEqual((error.code, error.status), ("GENERATION_RETAINED", "ROLLBACK_FAILED"))
                self.assertIn("GENERATION_DEADLINE", str(error))
                self.assertIsInstance(error.__cause__, modops.ModopsError)
                self.assertEqual(error.__cause__.code, "GENERATION_DEADLINE")
                self.assertEqual((counts, calls), ({}, [("unlink", modops.GX_LOCK_NAME)]))
                (attempt,) = self.attempts()
                self.assertFalse(self.paths["context"].exists())
                self.assertTrue((attempt / "run").is_dir())
                expected_events = ["BEGIN", "STAGED", "CONTEXT_VERIFIED"] + ([] if "RETAINED" in fail else ["RETAINED"])
                self.assertEqual(self.events(attempt), expected_events)

                before = snapshot(self.root)
                with RecordedWrites(self) as writes:
                    state = self.observe(content=False)
                    self.assertEqual((state["state"], state["blockers"]), ("INTERRUPTED_IN_COMMIT_WINDOW", [attempt.name]))
                    for execute in (False, True):
                        self.refused(lambda execute=execute: self.prepare(execute=execute),
                                     "GENERATION_INTERRUPTED_IN_COMMIT_WINDOW", "ROLLBACK_FAILED")
                self.assertEqual((writes.calls, snapshot(self.root)), ([], before))

    def test_a_fault_between_the_opener_and_the_receipt_is_an_interrupted_commit_window_and_never_rolled_back(self):
        for label, fail in (("retained event written", set()), ("retained event lost", {"RETAINED"})):
            with self.subTest(label):
                shutil.rmtree(self.root, True)
                with raising_at("tm_write_new", 1, modops.ModopsError("MATERIALIZE_WRITE_FAILED", "injected"),
                                when=lambda path, *a, **k: Path(path).name == "context.json"), self.fail_append(fail), \
                        contextlib.ExitStack() as stack:
                    counts, calls = self.deletion_spies(stack), self.unlinks(stack)
                    error = self.refused(lambda: self.prepare())
                self.assertEqual((error.code, error.status), ("GENERATION_RETAINED", "ROLLBACK_FAILED"))
                self.assertEqual((counts, calls), ({}, [("unlink", modops.GX_LOCK_NAME)]))
                (attempt,) = self.attempts()
                self.assertFalse(self.paths["context"].exists())
                before = snapshot(self.root)
                state = self.observe(content=False)
                self.assertEqual((state["state"], state["blockers"]), ("INTERRUPTED_IN_COMMIT_WINDOW", [attempt.name]))
                for execute in (False, True):
                    self.refused(lambda execute=execute: self.prepare(execute=execute), "GENERATION_INTERRUPTED_IN_COMMIT_WINDOW",
                                 "ROLLBACK_FAILED")
                self.assertEqual(snapshot(self.root), before)

    def test_a_failing_opener_append_retains_without_a_receipt(self):
        with self.fail_append({"CONTEXT_VERIFIED"}), contextlib.ExitStack() as stack:
            counts, calls = self.deletion_spies(stack), self.unlinks(stack)
            error = self.refused(lambda: self.prepare())
        self.assertEqual((error.code, error.status), ("GENERATION_RETAINED", "ROLLBACK_FAILED"))
        self.assertEqual((counts, calls), ({}, [("unlink", modops.GX_LOCK_NAME)]))
        (attempt,) = self.attempts()
        self.assertEqual(self.events(attempt), ["BEGIN", "STAGED", "RETAINED"])
        self.assertFalse(self.paths["context"].exists())
        self.assertEqual(self.observe(content=False)["state"], "RETAINED")


class JournalGrammarTests(GenBase):
    def setUp(self):
        super().setUp()
        self.record, self.att = self.build()
        self.journal = self.att["journal"]
        self.raw = self.journal.read_bytes()
        self.events = [json.loads(line) for line in self.raw.splitlines()]

    def write(self, events):
        self.journal.write_bytes(b"".join(json.dumps(e, sort_keys=True, separators=(",", ":")).encode() + b"\n" for e in events))

    def unknown(self):
        self.refused(lambda: self.observe(content=False), "GENERATION_STATE_UNKNOWN", "ROLLBACK_FAILED")
        self.refused(lambda: modops.gx_journal_read(self.journal, self.att["attempt"].name, self.cin, [modops.GX_META_BUDGET]),
                     "GENERATION_STATE_UNKNOWN", "ROLLBACK_FAILED")

    def test_the_four_event_prefixes_and_the_terminal_events_read(self):
        for count in (1, 2, 3, 4):
            self.write(self.events[:count])
            read, _ = modops.gx_journal_read(self.journal, self.att["attempt"].name, self.cin, [modops.GX_META_BUDGET])
            self.assertEqual(len(read), count)
            if count < 3:  # a receipt that the journal does not bind is never accepted
                self.refused(lambda: self.observe(content=False), "GENERATION_STATE_UNKNOWN", "ROLLBACK_FAILED")
            else:
                self.assertEqual(self.observe(content=False)["state"], "READY")
        self.write(self.events)
        self.assertEqual(self.observe(content=False)["state"], "READY")
        self.assertEqual(modops.gx_legal_successors([]), ("BEGIN",))

    def test_malformed_out_of_order_and_unbound_journals_are_unknown_state(self):
        ev = self.events
        bad = lambda **k: dict(ev[0], **k)
        rolled = {"event": "ROLLED_BACK", "code": "X", "removed": 0}
        retained = {"event": "RETAINED", "code": "X", "phase": "p", "kept": []}
        cases = {
            "rolled back after the opener": ev[:3] + [rolled], "rolled back after the commit": ev + [rolled],
            "event after retained": ev[:3] + [retained, ev[3]], "retained first": [retained] + ev,
            "run event not interpreted": ev + [{"event": "RUN_INTENT"}], "unknown event": ev + [{"event": "PUBLISH", "x": 1}],
            "duplicate staged": ev[:2] + [ev[1]] + ev[2:], "swapped": [ev[0], ev[2], ev[1], ev[3]], "no begin": ev[1:],
            "committed digest differs": ev[:3] + [dict(ev[3], receipt_sha256="0" * 64)],
            "verified digest malformed": ev[:2] + [dict(ev[2], context_receipt_sha256="xyz"), ev[3]],
            "extra key": [dict(ev[0], extra=1)] + ev[1:], "missing key": [{k: v for k, v in ev[0].items() if k != "started"}] + ev[1:],
            "wrong gid": [bad(gid="0" * 12)] + ev[1:], "wrong attempt": [bad(attempt="a00000000")] + ev[1:],
            "wrong identity": [bad(identity={"x": 1})] + ev[1:], "wrong tool": [bad(tool={"receipt_sha256": "0" * 64, "exe_sha256": "0" * 64, "bundle_id": "x"})] + ev[1:],
            "wrong source": [bad(source={"materializer_receipt_sha256": "0" * 64, "mid": "x", "install_receipt_sha256": "0" * 64})] + ev[1:],
            "wrong schema": [bad(schema="x")] + ev[1:], "staged counts": [ev[0], dict(ev[1], files=-1)] + ev[2:],
            "staged observed": [ev[0], dict(ev[1], observed=1)] + ev[2:],
            "retained kept too long": ev[:3] + [dict(retained, kept=["k"] * 65)], "rolled back removed": ev[:1] + [dict(rolled, removed="1")],
        }
        for label, events in cases.items():
            with self.subTest(label):
                self.write(events)
                self.unknown()

    def test_torn_empty_oversized_linked_and_non_object_journals_are_unknown_state(self):
        alias = self.tmp / "journal-alias"
        for label, raw in (("torn", self.raw[:-1]), ("empty", b""), ("not json", b"nope\n"), ("not an object", b"[1]\n"),
                           ("oversized", self.raw + b" " * modops.GX_JOURNAL_LIMIT)):
            with self.subTest(label):
                self.journal.write_bytes(raw)
                self.unknown()
        self.journal.write_bytes(self.raw)
        os.link(self.journal, alias)
        self.unknown()
        os.unlink(alias)
        self.assertEqual(self.observe(content=False)["state"], "READY")

    def test_an_oversized_append_is_refused_before_it_is_written(self):
        self.journal.write_bytes(self.raw + b" " * (modops.GX_JOURNAL_LIMIT - len(self.raw) - 5))
        before = self.journal.read_bytes()
        self.refused(lambda: modops.gx_journal_append(self.journal, {"event": "RETAINED", "code": "x" * 50, "phase": "p", "kept": []}, []),
                     "GENERATION_JOURNAL_LIMIT")
        self.assertEqual(self.journal.read_bytes(), before)


class StateTests(GenBase):
    def scaffold(self):
        """The durable folders a bootstrap leaves behind: root, marker, .state and the context folder."""
        self.root.mkdir(exist_ok=True)
        (self.root / modops.GENERATION_MARKER_NAME).write_bytes(modops.GX_MARKER)
        self.paths["gid"].mkdir(parents=True, exist_ok=True)

    def begin(self, name):
        tool, source = self.cin["tool"], self.cin["source"]
        return {"event": "BEGIN", "schema": modops.GX_JOURNAL, "gid": self.cin["gid"], "identity": self.cin["identity"],
                "tool": {"receipt_sha256": tool["receipt_sha256"], "exe_sha256": tool["exe_sha256"], "bundle_id": tool["bundle_id"]},
                "source": {"materializer_receipt_sha256": source["receipt_sha256"], "mid": source["mid"],
                           "install_receipt_sha256": source["install_receipt_sha256"]},
                "attempt": name, "started": "2026-01-01T00:00:00+00:00"}

    def seed(self, name, events=None, run=False):
        folder = self.paths["gid"] / name
        folder.mkdir(parents=True, exist_ok=True)
        if events is not None:
            (folder / "journal.jsonl").write_bytes(b"".join(json.dumps(e, sort_keys=True, separators=(",", ":")).encode() + b"\n" for e in events))
        if run:
            (folder / "run").mkdir()
        return folder

    def inert(self, name):
        return self.seed(name, [self.begin(name), {"event": "ROLLED_BACK", "code": "TEST", "removed": 0}])

    def test_every_absent_variant_reads_as_absent_and_a_check_writes_nothing(self):
        self.assertEqual(self.observe()["state"], "ABSENT")
        self.root.mkdir()
        self.assertEqual(self.observe()["state"], "ABSENT")
        (self.root / modops.GENERATION_MARKER_NAME).write_bytes(modops.GX_MARKER)
        self.assertEqual(self.observe()["state"], "ABSENT")
        self.paths["gid"].mkdir(parents=True)
        self.seed("a00000001")  # an empty attempt folder
        self.inert("a00000002")
        state = self.observe()
        self.assertEqual((state["state"], state["inert"]), ("ABSENT", 2))
        before = snapshot(self.root)
        with RecordedWrites(self) as writes:
            self.assertEqual(self.prepare(execute=False)["state"], "ABSENT")
        self.assertEqual((writes.calls, snapshot(self.root)), ([], before))

    def test_eight_attempt_folders_are_the_limit_and_a_ninth_is_unknown_state(self):
        self.scaffold()
        for i in range(8):
            self.inert(f"a0000000{i}")
        self.assertEqual(self.observe()["inert"], 8)
        before = snapshot(self.root)
        self.refused(lambda: self.prepare(), "GENERATION_ATTEMPT_LIMIT", "FAIL")
        self.assertEqual(snapshot(self.root), before)
        self.inert("a00000009")
        before = snapshot(self.root)
        for execute in (False, True):
            self.refused(lambda execute=execute: self.prepare(execute=execute), "GENERATION_STATE_UNKNOWN", "ROLLBACK_FAILED")
        self.assertEqual(snapshot(self.root), before)

    def test_seven_inert_attempts_leave_room_for_the_eighth(self):
        self.scaffold()
        for i in range(7):
            self.inert(f"a0000000{i}")
        record = self.prepare()
        self.assertEqual(record["state"], "READY")
        self.assertEqual(len(self.attempts()), 8)
        self.assertEqual(self.prepare(execute=False)["attempt"], record["attempt"])

    def test_a_stale_or_foreign_lock_refuses_check_and_execute_and_is_never_removed(self):
        self.scaffold()
        for label in ("file", "folder", "junction"):
            lock = self.root / modops.GX_LOCK_NAME
            if label == "file":
                lock.write_bytes(b"stale")
            elif label == "folder":
                lock.mkdir()
            else:
                decoy = self.tmp / "decoy-lock"
                decoy.mkdir()
                junction(decoy, lock)
            before = snapshot(self.root)
            for execute in (False, True):
                with self.subTest(label, execute=execute):
                    self.refused(lambda execute=execute: self.prepare(execute=execute), "GENERATION_LOCKED", "ROLLBACK_FAILED")
            self.assertEqual(snapshot(self.root), before)
            if label == "file":
                lock.unlink()
            else:
                os.rmdir(lock)

    def test_links_foreign_entries_and_unknown_shapes_refuse_with_exit_5_and_write_nothing(self):
        alias = self.tmp / "alias.bin"
        decoy = self.tmp / "decoy"
        decoy.mkdir()
        (decoy / "sentinel.txt").write_bytes(b"sentinel")
        marker = self.root / modops.GENERATION_MARKER_NAME
        cases = {
            "unknown root file": lambda: (self.scaffold(), (self.root / "notes.txt").write_bytes(b"foreign")),
            "unknown root folder": lambda: (self.scaffold(), (self.root / "other").mkdir()),
            "unmarked non-empty root": lambda: (self.root.mkdir(), (self.root / "notes.txt").write_bytes(b"foreign")),
            "foreign marker bytes": lambda: (self.scaffold(), marker.write_bytes(b"something else\n")),
            "marker is a folder": lambda: (self.scaffold(), marker.unlink(), marker.mkdir()),
            "hard-linked marker": lambda: (self.scaffold(), os.link(marker, alias)),
            "marker is a junction": lambda: (self.scaffold(), marker.unlink(), junction(decoy, marker)),
            "unknown entry in state": lambda: (self.scaffold(), (self.paths["state"] / "other").mkdir()),
            "state is a junction": lambda: (self.root.mkdir(), marker.write_bytes(modops.GX_MARKER), junction(decoy, self.paths["state"])),
            "unknown entry in the context folder": lambda: (self.scaffold(), (self.paths["gid"] / "notes.txt").write_bytes(b"foreign")),
            "attempt with a stage folder": lambda: (self.scaffold(), self.seed("a00000001", [self.begin("a00000001")]), (self.paths["gid"] / "a00000001" / "stage").mkdir()),
            "attempt without its journal": lambda: (self.scaffold(), self.seed("a00000001", None, run=True)),
            "attempt is a junction": lambda: (self.scaffold(), junction(decoy, self.paths["gid"] / "a00000001")),
            "attempt with a bad name": lambda: (self.scaffold(), (self.paths["gid"] / "attempt-1").mkdir()),
            "derived folder of this context": lambda: (self.scaffold(), (self.root / self.cin["gid"]).mkdir()),
            "run is a junction": lambda: (self.scaffold(), self.seed("a00000001", [self.begin("a00000001")]), junction(decoy, self.paths["gid"] / "a00000001" / "run")),
            "hard-linked journal": lambda: (self.scaffold(), self.seed("a00000001", [self.begin("a00000001")]), os.link(self.paths["gid"] / "a00000001" / "journal.jsonl", alias)),
            "context.json is a folder": lambda: (self.scaffold(), self.paths["context"].mkdir()),
            "context.json is a junction": lambda: (self.scaffold(), junction(decoy, self.paths["context"])),
            "context.json is not a receipt": lambda: (self.scaffold(), self.paths["context"].write_bytes(b"{}")),
        }
        for label, setup in cases.items():
            with self.subTest(label):
                shutil.rmtree(self.root, True)
                alias.unlink(missing_ok=True)
                setup()
                before, alias_before = snapshot(self.root), alias.read_bytes() if alias.exists() else None
                for execute in (False, True):
                    self.refused(lambda execute=execute: self.prepare(execute=execute), "GENERATION_STATE_UNKNOWN", "ROLLBACK_FAILED")
                self.assertEqual(snapshot(self.root), before)
                self.assertEqual((decoy / "sentinel.txt").read_bytes(), b"sentinel")
                self.assertEqual(alias.read_bytes() if alias.exists() else None, alias_before)
                for path in (self.paths["state"], self.paths["context"], self.paths["gid"] / "a00000001", self.paths["gid"] / "a00000001" / "run", marker):
                    if os.path.lexists(path) and modops._acq_is_link(os.lstat(path)):
                        os.rmdir(path)

    def test_another_identity_below_state_is_left_alone_and_never_read(self):
        record = self.prepare()
        other = self.paths["state"] / ("0" * 12)
        other.mkdir()
        (other / "anything.bin").write_bytes(b"not ours")
        before = snapshot(self.root)
        self.assertEqual(self.prepare(execute=False)["receipt_sha256"], record["receipt_sha256"])
        self.assertEqual(snapshot(self.root), before)

    def test_a_second_attempt_that_claims_a_context_is_refused_and_a_retained_one_blocks(self):
        record = self.prepare()
        begin = self.begin("a00000001")
        for label, events in (("verified", [begin, {"event": "STAGED", "ledger_sha256": "0" * 64, "files": 1, "dirs": 1, "bytes": 1, "observed": {}},
                                            {"event": "CONTEXT_VERIFIED", "context_receipt_sha256": "1" * 64}]),):
            with self.subTest(label):
                self.seed("a00000001", events, run=True)
                before = snapshot(self.root)
                for execute in (False, True):
                    self.refused(lambda execute=execute: self.prepare(execute=execute), "GENERATION_CONTEXT_EXISTS", "ROLLBACK_FAILED")
                self.assertEqual(snapshot(self.root), before)
        shutil.rmtree(self.paths["gid"] / "a00000001")
        self.seed("a00000001", [begin])  # not inert, not claiming: retained for manual resolution
        for execute in (False, True):
            self.refused(lambda execute=execute: self.prepare(execute=execute), "GENERATION_RETAINED", "ROLLBACK_FAILED")
        shutil.rmtree(self.paths["gid"] / "a00000001")
        self.inert("a00000001")
        self.assertEqual(self.prepare(execute=False)["receipt_sha256"], record["receipt_sha256"])

    def test_receipt_binding_failures_are_unknown_state_and_nothing_is_changed(self):
        self.prepare()
        (attempt,) = self.attempts()
        original = self.paths["context"].read_bytes()
        doc = json.loads(original)
        journal, events = attempt / "journal.jsonl", None
        raw = journal.read_bytes()
        events = [json.loads(line) for line in raw.splitlines()]

        def rebind(new_doc):
            data = modops.plan_json_bytes(new_doc)
            digest = sha(data)
            self.paths["context"].write_bytes(data)
            rebound = [dict(e, context_receipt_sha256=digest) if e["event"] == "CONTEXT_VERIFIED" else
                       dict(e, receipt_sha256=digest) if e["event"] == "CONTEXT_COMMITTED" else e for e in events]
            journal.write_bytes(b"".join(json.dumps(e, sort_keys=True, separators=(",", ":")).encode() + b"\n" for e in rebound))
        cases = {
            "not the exact serialization": lambda: self.paths["context"].write_bytes(json.dumps(doc).encode()),
            "another digest": lambda: self.paths["context"].write_bytes(modops.plan_json_bytes(dict(doc, status="OTHER"))),
            "names a missing attempt": lambda: self.paths["context"].write_bytes(modops.plan_json_bytes(dict(doc, attempt="a00000001"))),
            "names a malformed attempt": lambda: self.paths["context"].write_bytes(modops.plan_json_bytes(dict(doc, attempt="zz"))),
            "consistently forged gid": lambda: rebind(dict(doc, gid="0" * 12)),
            "consistently forged flag": lambda: rebind(dict(doc, generation_ready=True)),
            "consistently forged gaps": lambda: rebind(dict(doc, gaps=[])),
            "consistently forged observed": lambda: rebind(dict(doc, observed=dict(doc["observed"], alias={"entries": 1, "aliased_children": 0}))),
            "consistently forged tool": lambda: rebind(dict(doc, tool=dict(doc["tool"], exe_sha256="0" * 64))),
            "consistently forged settings": lambda: rebind(dict(doc, settings=dict(doc["settings"], sha256="0" * 64))),
            "consistently forged run tree": lambda: rebind(dict(doc, run_tree=dict(doc["run_tree"], files=1))),
        }
        for label, mutate in cases.items():
            with self.subTest(label):
                self.paths["context"].write_bytes(original)
                journal.write_bytes(raw)
                mutate()
                before = snapshot(self.root)
                for execute in (False, True):
                    self.refused(lambda execute=execute: self.prepare(execute=execute), "GENERATION_STATE_UNKNOWN", "ROLLBACK_FAILED")
                self.assertEqual(snapshot(self.root), before)

    def test_the_locked_observation_accepts_exactly_the_lock_this_run_created(self):
        self.scaffold()
        proof = modops.gx_ancestry_proof(self.root)
        meta = [modops.GX_META_BUDGET]
        owned = modops.gx_lock_create(self.paths, self.cin, proof["pins"], meta)
        path, ident, payload = owned
        state = modops.gx_observe_state(self.paths, self.cin, [modops.GX_META_BUDGET], None, owned, None, proof["pins"])
        self.assertEqual(state["state"], "ABSENT")
        self.refused(lambda: self.observe(content=False), "GENERATION_LOCKED", "ROLLBACK_FAILED")
        path.write_bytes(b"replaced by another owner")
        self.refused(lambda: modops.gx_observe_state(self.paths, self.cin, [modops.GX_META_BUDGET], None, owned, None, proof["pins"]), "GENERATION_LOCKED")
        self.refused(lambda: modops.gx_lock_check(path, ident, payload, proof["pins"], [modops.GX_META_BUDGET]), "GENERATION_LOCKED")
        self.assertFalse(modops.gx_lock_release(path, ident, payload, (self.root, (os.lstat(self.root).st_dev, os.lstat(self.root).st_ino))))
        self.assertEqual(path.read_bytes(), b"replaced by another owner")
        path.unlink()
        self.refused(lambda: modops.gx_observe_state(self.paths, self.cin, [modops.GX_META_BUDGET], None, owned, None, proof["pins"]), "GENERATION_LOCKED")

    def test_release_needs_no_shared_budget_and_never_removes_a_foreign_file(self):
        self.scaffold()
        proof = modops.gx_ancestry_proof(self.root)
        meta = [modops.GX_META_BUDGET]
        path, ident, payload = modops.gx_lock_create(self.paths, self.cin, proof["pins"], meta)
        root_pin = (self.root, (os.lstat(self.root).st_dev, os.lstat(self.root).st_ino))
        meta[0] = 0
        self.assertTrue(modops.gx_lock_release(path, ident, payload, root_pin))
        self.assertFalse(path.exists())
        path.write_bytes(b"foreign")
        self.assertFalse(modops.gx_lock_release(path, ident, payload, root_pin))
        self.assertEqual(path.read_bytes(), b"foreign")

    def test_a_stray_attempt_between_the_first_observation_and_the_lock_is_a_changed_state(self):
        real = modops.gx_lock_create

        def lock_then_stray(paths, cin, pins, meta):
            result = real(paths, cin, pins, meta)
            self.paths["gid"].mkdir(parents=True)
            self.seed("a00000001", [self.begin("a00000001")])
            return result
        with mock.patch.object(modops, "gx_lock_create", lock_then_stray):
            self.refused(lambda: self.prepare(), "GENERATION_STATE_CHANGED", "ROLLBACK_FAILED")
        self.assertFalse((self.root / modops.GX_LOCK_NAME).exists())
        self.assertEqual([p.name for p in self.attempts()], ["a00000001"])
        self.assertEqual(sorted(p.name for p in (self.paths["gid"] / "a00000001").iterdir()), ["journal.jsonl"])

    def test_the_execute_order_is_marker_lock_observation_folders_begin_then_the_run_tree(self):
        order = []
        real = {n: getattr(modops, n) for n in ("tm_write_new", "gx_lock_create", "gx_observe_state", "gx_mkdir_owned", "gx_journal_append")}

        def wrap(name, label=None):
            def inner(*a, **k):
                tag = label(a) if label else name
                order.append(tag)
                return real[name](*a, **k)
            return inner
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(modops, "tm_write_new", wrap("tm_write_new", lambda a: "write:" + Path(a[0]).name)))
            stack.enter_context(mock.patch.object(modops, "gx_lock_create", wrap("gx_lock_create")))
            stack.enter_context(mock.patch.object(modops, "gx_observe_state", wrap("gx_observe_state", lambda a: "observe")))
            stack.enter_context(mock.patch.object(modops, "gx_mkdir_owned", wrap("gx_mkdir_owned", lambda a: "mkdir:" + Path(a[0]).name)))
            stack.enter_context(mock.patch.object(modops, "gx_journal_append", wrap("gx_journal_append", lambda a: "event:" + a[1]["event"])))
            self.prepare()
        self.assertEqual(order[:2], ["observe", "write:" + modops.GENERATION_MARKER_NAME])
        self.assertEqual(order[2:4], ["gx_lock_create", "observe"])
        self.assertEqual(order[4:7], ["mkdir:.state", "mkdir:" + self.cin["gid"], "mkdir:" + self.attempts()[0].name])
        self.assertEqual(order[7], "event:BEGIN")
        self.assertEqual(order[8], "mkdir:run")
        self.assertEqual([o for o in order if o.startswith("event:")], ["event:BEGIN", "event:STAGED", "event:CONTEXT_VERIFIED", "event:CONTEXT_COMMITTED"])
        self.assertEqual([o for o in order if o.startswith("write:")][-1], "write:context.json")
        self.assertLess(order.index("event:CONTEXT_VERIFIED"), order.index("write:context.json"))
        self.assertLess(order.index("write:context.json"), order.index("event:CONTEXT_COMMITTED"))


class ReplayTests(GenBase):
    def test_replay_deadline_covers_info_reads_and_final_ready_boundary(self):
        self.build()
        before = snapshot(self.root)
        for hook in ("gx_info_bytes", "gx_expected_mods"):
            with self.subTest(hook=hook):
                clock = [0.0]
                calls = []
                real = getattr(modops, hook)

                def late(*a, **k):
                    result = real(*a, **k)
                    calls.append(1)
                    clock[0] = 1_000_000.0
                    return result

                with mock.patch.object(modops.time, "monotonic", lambda: clock[0]), \
                        mock.patch.object(modops, hook, late):
                    self.refused(lambda: self.prepare(execute=False), "GENERATION_DEADLINE", "DEFER")
                self.assertEqual(len(calls), 1)
                self.assertEqual(snapshot(self.root), before)

    def test_expected_mods_stops_before_the_next_ini_read_after_deadline(self):
        clock, calls = [0.0], []
        plan = {"info": [("a", "a/info.ini", 0, "0" * 64), ("b", "b/info.ini", 0, "0" * 64)]}

        def read_late(*a):
            calls.append(a[0])
            clock[0] = 11.0
            return b"name=example\n"

        with mock.patch.object(modops.time, "monotonic", lambda: clock[0]), \
                mock.patch.object(modops, "gx_info_bytes", read_late):
            self.refused(lambda: modops.gx_expected_mods(plan, self.tmp, [100], 10.0), "GENERATION_DEADLINE")
        self.assertEqual(calls, [self.tmp / "a" / "info.ini"])

    def setUp(self):
        super().setUp()
        self.record, self.att = self.build()
        self.decoy = self.tmp / "decoy"
        self.decoy.mkdir()
        (self.decoy / "sentinel.txt").write_bytes(b"sentinel")

    def flip(self, path):
        data = path.read_bytes()
        path.write_bytes(data[:-1] + (b"?" if data[-1:] != b"?" else b"!"))

    def test_every_drift_of_the_built_tree_is_reported_and_nothing_is_repaired(self):
        a = self.att
        data = a["data"] / "meshes" / "actors" / "character" / "behaviors" / "a.hkx"
        info = a["data"] / "Nemesis_Engine" / "mod" / "abc" / "info.ini"
        alias = self.tmp / "alias.bin"
        cases = {
            "app byte": lambda: self.flip(a["app"] / "FNIS.esp"), "app extra file": lambda: (a["app"] / "extra.txt").write_bytes(b"x"),
            "app missing file": lambda: (a["app"] / "FNIS.esp").unlink(), "settings byte": lambda: self.flip(a["settings"]),
            "settings missing": lambda: a["settings"].unlink(), "active-mods byte": lambda: self.flip(a["active"]),
            "stub not empty": lambda: a["stub"].write_bytes(b"x"), "stub missing": lambda: a["stub"].unlink(),
            "data byte": lambda: self.flip(data), "data extra file": lambda: (a["data"] / "extra.hkx").write_bytes(b"x"),
            "data missing file": lambda: data.unlink(), "data hard link": lambda: os.link(data, alias),
            "info name changed": lambda: info.write_bytes(b"name=Bravo Mod\nauthor=someone\n"),
            "extra run entry": lambda: (a["run"] / "extra").mkdir(), "empty folder filled": lambda: (a["cwd"] / "x").write_bytes(b"x"),
            "temp replaced by a junction": lambda: (a["temp"].rmdir(), junction(self.decoy, a["temp"])),
            "data folder replaced by a junction": lambda: (shutil.rmtree(a["data"] / "meshes"), junction(self.decoy, a["data"] / "meshes")),
            "output extra": lambda: (a["output"] / "stray.json").write_bytes(b"{}"),
            "bundle folder filled": lambda: (a["bundle"] / "x").mkdir(),
            "home entry added": lambda: (a["home"] / "extra").mkdir(),
        }
        for label, mutate in cases.items():
            with self.subTest(label):
                shutil.rmtree(self.root, True)
                alias.unlink(missing_ok=True)
                self.record, self.att = self.build()
                a.clear()
                a.update(self.att)
                data = a["data"] / "meshes" / "actors" / "character" / "behaviors" / "a.hkx"
                info = a["data"] / "Nemesis_Engine" / "mod" / "abc" / "info.ini"
                mutate()
                before = snapshot(self.root)
                for execute in (False, True):
                    error = self.refused(lambda execute=execute: self.prepare(execute=execute), "GENERATION_CONTEXT_DRIFT", "FAIL")
                self.assertEqual(snapshot(self.root), before)
                self.assertEqual((self.decoy / "sentinel.txt").read_bytes(), b"sentinel")
                for link in (a["temp"], a["data"] / "meshes"):
                    if os.path.lexists(link) and modops._acq_is_link(os.lstat(link)):
                        os.rmdir(link)

    def test_a_missing_run_folder_is_unknown_state_not_drift(self):
        shutil.rmtree(self.att["run"])
        for execute in (False, True):
            self.refused(lambda execute=execute: self.prepare(execute=execute), "GENERATION_STATE_UNKNOWN", "ROLLBACK_FAILED")

    def test_a_consistently_forged_receipt_and_journal_is_still_caught_by_the_replay_of_the_names(self):
        doc = self.context()
        doc["expected_mods"][0]["name"] = "Forged Name"
        data = modops.plan_json_bytes(doc)
        digest = sha(data)
        self.paths["context"].write_bytes(data)
        journal = self.att["journal"]
        events = [json.loads(line) for line in journal.read_bytes().splitlines()]
        for e in events:
            if e["event"] == "CONTEXT_VERIFIED":
                e["context_receipt_sha256"] = digest
            if e["event"] == "CONTEXT_COMMITTED":
                e["receipt_sha256"] = digest
        journal.write_bytes(b"".join(json.dumps(e, sort_keys=True, separators=(",", ":")).encode() + b"\n" for e in events))
        self.assertEqual(self.observe(content=False)["state"], "READY")  # the shape alone is consistent
        self.refused(lambda: self.prepare(execute=False), "GENERATION_CONTEXT_DRIFT", "FAIL")

    def test_a_changed_toolkit_build_or_input_gives_a_new_identity_and_the_old_context_is_left_untouched(self):
        old_gid = self.cin["gid"]
        before = snapshot(self.paths["gid"])
        with mock.patch.object(modops, "gx_self_sha", lambda: "f" * 64):
            newer = modops.gx_inputs(self.tool, self.source, self.recipe, self.max_files)
        self.assertNotEqual(newer["gid"], old_gid)
        changed_source = dict(self.source, receipt_sha256=sha(b"another materialization"))
        self.assertNotEqual(modops.gx_inputs(self.tool, changed_source, self.recipe, self.max_files)["gid"], old_gid)
        changed_tool = dict(self.tool, receipt_sha256=sha(b"another tool receipt"))
        self.assertNotEqual(modops.gx_inputs(changed_tool, self.source, self.recipe, self.max_files)["gid"], old_gid)
        record = modops.gx_prepare(newer, self.root, execute=True)
        self.assertEqual(record["state"], "READY")
        self.assertEqual(snapshot(self.paths["gid"]), before)
        self.assertEqual(sorted(p.name for p in self.paths["state"].iterdir()), sorted([old_gid, newer["gid"]]))
        self.assertEqual(self.prepare(execute=False)["receipt_sha256"], self.record["receipt_sha256"])

    def test_a_second_build_after_a_rolled_back_attempt_is_fresh_and_adopts_nothing(self):
        shutil.rmtree(self.root)
        with raising_at("gx_expected_mods", 1, modops.ModopsError("GENERATION_TEST", "injected")):
            self.refused(lambda: self.prepare())
        (first,) = self.attempts()
        self.assertEqual([p.name for p in first.iterdir()], ["journal.jsonl"])
        record = self.prepare()
        second = self.attempt_paths(record["attempt"])
        self.assertNotEqual(first.name, second["attempt"].name)
        self.assertEqual(len(self.attempts()), 2)
        self.assertEqual(sorted(p.name for p in second["run"].iterdir()), sorted(modops.GX_RUN_CHILDREN))
        self.assertEqual(self.events(first), ["BEGIN", "ROLLED_BACK"])

    def test_a_data_named_folder_holding_a_game_executable_name_satisfies_the_pinned_validator_facts(self):
        data, game = self.att["data"], self.att["game"]
        self.assertEqual(data.name, "Data")
        self.assertEqual(data.parent, game)
        self.assertTrue((game / "SkyrimSE.exe").is_file())
        self.assertEqual((game / "SkyrimSE.exe").stat().st_size, 0)
        self.assertIn((game / modops.GX_STUB_NAME).name, ["SkyrimSE.exe", "SkyrimSELauncher.exe", "SkyrimVR.exe"])
        self.assertEqual(json.loads(self.att["settings"].read_text())["games"]["SkyrimSE"]["gameDataPath"], str(data))
        self.assertEqual(json.loads(self.att["settings"].read_text())["games"]["SkyrimSE"]["outputPath"], str(self.att["output"]))
        self.assertEqual(sorted(p.name for p in self.att["output"].iterdir()), ["Pandora_Engine"])
        self.assertEqual([p.name for p in self.att["engine"].iterdir()], ["ActiveMods.json"])
        for empty in (self.att["cwd"], self.att["temp"], self.att["bundle"], self.att["local"], self.att["roaming"]):
            self.assertEqual(list(empty.iterdir()), [])
        self.assertFalse(list(self.att["output"].rglob("PreviousOutput.txt")))
        self.assertFalse(list(self.att["run"].rglob("Engine.log")))


class ProtectionTests(GenBase):
    def setUp(self):
        super().setUp()
        self.mo2, self.game, self.saves, self.formal = (self.tmp / n for n in ("mo2", "game", "saves", "formal"))
        for folder in (self.mo2, self.game, self.saves, self.formal):
            folder.mkdir()
        self.root = self.tmp / "work" / "gen"
        (self.tmp / "work").mkdir()

    def protected(self):
        return [("the target MO2 instance", self.mo2), ("the target's game folder", self.game),
                ("the game's saves and settings folder", self.saves), ("the formal saves baseline folder", self.formal)]

    def preflight(self, **over):
        args = self.cli_args(gen_root=str(over.pop("gen_root", self.root)), **over)
        with mock.patch.object(modops, "audit_protected_roots", lambda target, hashes: self.protected()), \
                mock.patch.object(modops, "pd_platform_ok", lambda: True):
            modops.gx_preflight(args)
        return args

    def test_a_clean_destination_passes_and_only_a_report_elsewhere_gets_a_writer(self):
        self.assertIsNone(self.preflight().write_report)
        args = self.preflight(report=str(self.tmp / "work" / "reports" / "r.json"))
        self.assertTrue(callable(args.write_report))

    def test_the_generation_root_lies_outside_every_protected_root_in_both_directions_and_every_spelling(self):
        alias = self.tmp / "work" / "alias"
        for label, folder in self.protected():
            with self.subTest(label):
                junction(folder, alias)
                try:
                    for root in (folder, folder / "gen", folder.parent, Path(str(folder).swapcase()) / "gen", alias / "gen", folder.parent / folder.name.upper()):
                        with self.subTest(root=str(root)):
                            error = self.refused(lambda root=root: self.preflight(gen_root=root))
                            self.assertIn(error.code, ("GENERATION_OUTPUT_IN_PROTECTED", "GENERATION_OUTPUT_IN_TARGET", "GENERATION_OUTPUT_UNSAFE"))
                finally:
                    os.rmdir(alias)

    def test_the_materialized_inputs_the_tool_root_and_every_input_file_are_kept_apart_from_the_root(self):
        materialized, tool = self.tmp / "materialized", self.tmp / "tool"
        for label, folder in (("materialized", materialized), ("tool", tool)):
            for root in (folder, folder / "gen", folder.parent):
                with self.subTest(label, root=str(root)):
                    self.refused(lambda root=root: self.preflight(gen_root=root))
        for key in ("receipt", "plan", "candidates"):
            with self.subTest(key):
                self.refused(lambda key=key: self.preflight(**{key: str(self.root / f"{key}.json")}), "GENERATION_OUTPUT_INPUT_OVERLAP")

    def test_folders_that_hold_a_marker_or_look_like_an_mo2_or_game_folder_never_host_a_generation_root(self):
        for label, marker, code in (("another generation root", modops.GENERATION_MARKER_NAME, "GENERATION_OUTPUT_UNSAFE"),
                                    ("a tool root", modops.PANDORA_MARKER_NAME, "GENERATION_OUTPUT_UNSAFE"),
                                    ("an acquisition cache", modops.ACQ_CACHE_MARKER, "GENERATION_OUTPUT_UNSAFE"),
                                    ("an MO2 folder", "ModOrganizer.ini", "GENERATION_OUTPUT_IN_TARGET"),
                                    ("a game folder", "SkyrimSE.exe", "GENERATION_OUTPUT_IN_TARGET")):
            with self.subTest(label):
                host = self.tmp / "work" / label.replace(" ", "-")
                host.mkdir()
                (host / marker).write_bytes(b"x")
                self.refused(lambda host=host: self.preflight(gen_root=host / "inner"), code)
                self.assertEqual([p.name for p in host.iterdir()], [marker])
        host = self.tmp / "work" / "mo2like"
        (host / "mods").mkdir(parents=True)
        (host / "profiles").mkdir()
        self.refused(lambda: self.preflight(gen_root=host / "inner"), "GENERATION_OUTPUT_IN_TARGET")

    def test_spellings_limits_and_arguments_are_refused_before_anything_exists(self):
        drive = str(self.tmp)[:2]
        for label, root, code in (("extended prefix", "\\\\?\\" + str(self.root), "PLAN_PATH_UNSUPPORTED"),
                                  ("device prefix", "\\\\.\\" + str(self.root), "PLAN_PATH_UNSUPPORTED"),
                                  ("trailing dot", str(self.root) + ".", "PLAN_PATH_UNSUPPORTED"),
                                  ("stream", str(self.root) + ":x", "PLAN_PATH_UNSUPPORTED"),
                                  ("filesystem root", drive + "\\", "GENERATION_ROOT_UNSAFE"),
                                  ("wildcard", str(self.root) + "*", "GENERATION_ROOT_UNSAFE"),
                                  ("too long", str(self.tmp / "work" / ("x" * 230)), "GENERATION_PATH_LIMIT")):
            with self.subTest(label):
                self.refused(lambda root=root: self.preflight(gen_root=root), code)
        for key, bad in (("deadline_s", 59), ("deadline_s", 3601), ("max_files", 0), ("max_files", 200_001), ("audit_max_files", 0),
                         ("max_hash_mib", 0), ("max_copy_mib", 0), ("max_copy_mib", 65_537), ("min_free_mib", -1)):
            with self.subTest(key, bad=bad):
                self.refused(lambda key=key, bad=bad: self.preflight(**{key: bad}), "GENERATION_ARGS_INVALID")
        self.assertFalse(self.root.exists())

    def test_the_report_may_not_lie_in_the_generation_root_the_inputs_the_tool_root_or_a_marked_folder(self):
        self.root.mkdir()
        (self.root / modops.GENERATION_MARKER_NAME).write_bytes(modops.GX_MARKER)
        marked = self.tmp / "work" / "marked"
        marked.mkdir()
        (marked / modops.TM_MARKER_NAME).write_bytes(modops.TM_MARKER)
        bad = [("in the root", self.root / "r.json"), ("in the absent state folder", self.root / ".state" / "r.json"),
               ("next to a receipt", self.paths["context"]), ("in the materialized root", self.tmp / "materialized" / "r.json"),
               ("in the tool root", self.tmp / "tool" / "r.json"), ("in a materializer root", marked / "r.json"),
               ("not json", self.tmp / "work" / "r.txt"), ("the receipt input itself", Path(self.cli_args().receipt)),
               ("in the target", self.mo2 / "r.json"), ("in the saves folder", self.saves / "r.json")]
        for label, report in bad:
            with self.subTest(label):
                args = self.cli_args(gen_root=str(self.root), report=str(report))
                with mock.patch.object(modops, "audit_protected_roots", lambda target, hashes: self.protected()), \
                        mock.patch.object(modops, "pd_platform_ok", lambda: True):
                    with self.assertRaises(modops.ModopsError):
                        modops.gx_preflight(args)
                self.assertIsNone(args.write_report)
                self.assertFalse(Path(report).exists())

    def test_the_shared_output_guards_refuse_a_generation_root_and_everything_below_it(self):
        self.prepare()
        alias = self.tmp / "work" / "alias-root"
        junction(self.root, alias)
        self.addCleanup(lambda: os.path.lexists(alias) and os.rmdir(alias))
        for out in (self.root, self.root / "new", self.root / ".state", self.paths["gid"], alias, alias / "new", alias / ".state"):
            with self.subTest(out=str(out)):
                self.refused(lambda out=out: modops.tm_outroot_ancestry_guard(out), "MATERIALIZE_OUTPUT_UNSAFE")
        modops.tm_outroot_ancestry_guard(self.tmp / "work" / "beside")
        for prefix in ("AUDIT", "INSTALL", "MATERIALIZE"):
            for report in (self.paths["context"], self.root / "r.json", alias / "r.json", self.root / ".state" / "x" / "r.json"):
                with self.subTest(prefix=prefix, report=str(report)):
                    args = mock.Mock(report=str(report))
                    self.refused(lambda: modops.ni_report_guard(args, prefix, set(), [("the target MO2 instance", self.mo2)], []), f"{prefix}_OUTPUT_UNSAFE")
        self.refused(lambda: modops.ensure_pandora(self.root / "tool2", min_free_mib=1), "PANDORA_OUTPUT_UNSAFE")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), sorted([modops.GENERATION_MARKER_NAME, ".state"]))

    def cli(self, *args):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = run(list(args))
        return code, err.getvalue()

    def test_the_global_report_of_any_command_is_refused_inside_a_generation_root_and_a_report_elsewhere_still_works(self):
        self.prepare()
        before = snapshot(self.root)
        ran = []
        with mock.patch.object(modops, "cmd_hardware", lambda args: ran.append(1) or 0):
            for report in (self.paths["context"], self.root / "r.json", self.paths["gid"] / "x.json"):
                code, err = self.cli("--report", str(report), "hardware")
                self.assertEqual(code, 1)
                self.assertIn("GENERATION_REPORT_IN_ROOT", err)
            self.assertEqual(ran, [])  # refused before the command started
            self.assertEqual(snapshot(self.root), before)
            elsewhere = self.tmp / "work" / "reports" / "r.json"
            self.assertEqual(self.cli("--report", str(elsewhere), "hardware")[0], 0)
            self.assertEqual(json.loads(elsewhere.read_text())["status"], "PASS")

    def test_a_report_parent_retargeted_into_a_generation_root_while_the_command_runs_is_refused_at_the_write(self):
        self.prepare()
        decoy, link = self.tmp / "work" / "decoy", self.tmp / "work" / "link"
        decoy.mkdir()
        junction(decoy, link)
        self.addCleanup(lambda: os.path.lexists(link) and os.rmdir(link))

        def stub(args):
            os.rmdir(link)
            junction(self.paths["gid"], link)
            return 0
        with mock.patch.object(modops, "cmd_hardware", stub):
            code, err = self.cli("--report", str(link / "r.json"), "hardware")
        self.assertEqual(code, 1)
        self.assertIn("GENERATION_REPORT_IN_ROOT", err)
        self.assertEqual([p.name for p in self.paths["gid"].iterdir() if p.is_file()], ["context.json"])

    def test_a_marker_appearing_above_the_report_while_the_command_runs_is_refused(self):
        decoy, link = self.tmp / "work" / "decoy2", self.tmp / "work" / "link2"
        decoy.mkdir()
        junction(decoy, link)
        self.addCleanup(lambda: os.path.lexists(link) and os.rmdir(link))

        def stub(args):
            (decoy / modops.GENERATION_MARKER_NAME).write_bytes(modops.GX_MARKER)
            return 0
        with mock.patch.object(modops, "cmd_hardware", stub):
            code, err = self.cli("--report", str(link / "r.json"), "hardware")
        self.assertEqual(code, 1)
        self.assertIn("GENERATION_REPORT_IN_ROOT", err)
        self.assertFalse((decoy / "r.json").exists())

    def test_generation_writer_rechecks_retargeted_protected_and_materialized_reports(self):
        materialized = self.tmp / "materialized"
        materialized.mkdir(exist_ok=True)
        marked = self.tmp / "work" / "marked-report"
        marked.mkdir()
        (marked / modops.TM_MARKER_NAME).write_bytes(modops.TM_MARKER)
        for target in (self.formal, self.saves, materialized, marked):
            victim = target / "protected.json"
            victim.write_bytes(b"protected original bytes")
            for fail_command in (False, True):
                with self.subTest(target=str(target), fail=fail_command):
                    decoy = self.tmp / "work" / "report-decoy"
                    decoy.mkdir(exist_ok=True)
                    link = self.tmp / "work" / "report-link"
                    junction(decoy, link)
                    reached = []
                    try:
                        def stub(args):
                            modops.gx_preflight(args)
                            reached.append(True)
                            os.rmdir(link)
                            junction(target, link)
                            if fail_command:
                                raise modops.ModopsError("GENERATION_TEST", "injected command failure")
                            return 0

                        with mock.patch.object(modops, "cmd_prepare_generation_context", stub), \
                                mock.patch.object(modops, "audit_protected_roots", lambda target, hashes: self.protected()):
                            code, err = self.cli("--report", str(link / victim.name), "prepare-generation-context",
                                                 "--target-mo2", str(self.mo2), "--receipt", str(self.tmp / "receipt.json"),
                                                 "--materialized-root", str(materialized), "--pandora-root", str(self.tmp / "tool"),
                                                 "--gen-root", str(self.root))
                        self.assertEqual(code, 1)
                        self.assertEqual(reached, [True])
                        self.assertEqual(victim.read_bytes(), b"protected original bytes")
                        self.assertFalse(list(target.glob("*.tmp")) + list(target.glob("*.modops-tmp")))
                        self.assertFalse((decoy / victim.name).exists())
                    finally:
                        os.rmdir(link)

    def test_the_command_refuses_its_own_root_as_report_without_running(self):
        self.prepare()
        with mock.patch.object(modops, "cmd_prepare_generation_context", side_effect=AssertionError("must not start")), \
                mock.patch.object(modops, "audit_protected_roots", lambda target, hashes: self.protected()):
            code, err = self.cli("--report", str(self.paths["gid"] / "x.json"), "prepare-generation-context", "--target-mo2", str(self.mo2),
                                 "--receipt", str(self.tmp / "receipt.json"), "--materialized-root", str(self.tmp / "materialized"),
                                 "--pandora-root", str(self.tmp / "tool"), "--gen-root", str(self.root))
        self.assertEqual(code, 1)
        self.assertIn("GENERATION_", err)


@unittest.skipUnless(WINDOWS, "generation destination guards require Windows")
class PackageCommandTests(unittest.TestCase):
    def test_existing_package_root_preserves_refusal_and_mapped_exit_through_main(self):
        with tempfile.TemporaryDirectory(prefix="gx-", dir=generation_temp_parent()) as tmp:
            root = Path(tmp).resolve()
            package = root / "package"
            package.mkdir()
            (package / "sentinel").write_bytes(b"existing package must not change")
            saves = root / "saves"
            saves.mkdir()
            save = saves / "synthetic.ess"
            save.write_bytes(b"synthetic save")
            baseline = root / "baseline.json"
            baseline.write_bytes(modops.plan_json_bytes({
                "roots": [str(saves)], "count": 1,
                "files": [{"path": str(save), "bytes": len(save.read_bytes()), "sha256": sha(save.read_bytes())}]}))
            evidence = root / "evidence.txt"
            evidence.write_bytes(b"synthetic destination-guard evidence; not execution admission")
            review = root / "review.json"
            review.write_bytes(modops.plan_json_bytes({
                "evidence": [{"file": evidence.name, "sha256": sha(evidence.read_bytes())}]}))
            report = root / "report.json"
            argv = ["--report", str(report), "package-generation-output"]
            for key, path in (("target-mo2", root / "mo2"), ("receipt", root / "receipt.json"),
                              ("candidates", root / "candidates.json"), ("materialized-root", root / "materialized"),
                              ("pandora-root", root / "tool"), ("gen-root", root / "gen"),
                              ("execution-root", root / "execution"), ("execution-review", review),
                              ("formal-baseline", baseline), ("package-root", package)):
                argv += ["--" + key, str(path)]
            before = tree_hashes(root)
            execution = modops.toolkit_sibling("generation_execution")
            protected = [("synthetic MO2", root / "mo2"), ("synthetic formal saves", saves)]
            # Keep the real CLI, destination guards and package run. Only host/user roots are synthetic;
            # the existing-root refusal must precede any execution reobservation or native activity.
            with mock.patch.object(modops, "audit_protected_roots", return_value=protected), \
                    mock.patch.object(modops, "documents_dir", return_value=root / "Docs"), \
                    mock.patch.dict(os.environ, {key: str(root / key) for key in ("LOCALAPPDATA", "TEMP", "USERPROFILE")}), \
                    mock.patch.object(execution, "run", side_effect=AssertionError("must refuse before reobservation")) as native, \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit) as stopped:
                modops.main(argv)
            native.assert_not_called()
            result = json.loads(report.read_bytes())
            self.assertEqual(result["status"], "ROLLBACK_FAILED")
            self.assertEqual(stopped.exception.code, modops.EXIT_CODES[result["status"]])
            self.assertIn("GENERATION_PACKAGE_ROOT_EXISTS", codes_of(result))
            self.assertNotIn("UNHANDLED", codes_of(result))
            after = tree_hashes(root)
            del after[report.name]
            self.assertEqual(after, before)


class CommandTests(MatFixture):
    """The command over a real planner, installer and materializer (invented archives) and a real ensure-pandora root."""

    def setUp(self):
        super().setUp()
        if not WINDOWS:
            self.skipTest("Windows only")
        self.case = Case(files=generation_files())
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.dict(modops.PANDORA_RECIPES, {RECIPE_ID: self.case.recipe}))
        stack.enter_context(mock.patch.object(modops, "acquire_get", lambda url, headers=None, redirects=True, budget=None:
                                              (Response(self.case.zip), "github.com")))
        stack.enter_context(mock.patch.object(modops, "_acq_free", lambda path: 1 << 60))
        self.tool_root = self.dir / "tool"
        modops.ensure_pandora(self.tool_root, min_free_mib=1)
        self.trial()
        code, rep, text = self.mat("commit")
        self.assertEqual(code, 0, text)
        gen_parent = Path(tempfile.mkdtemp(prefix="gx-", dir=generation_temp_parent())).resolve()
        self.addCleanup(shutil.rmtree, gen_parent, True)
        self.gen = gen_parent / "gen"

    def gx(self, *extra, execute=False, gen=None, out=None, tool=None, report="ev/gen.json", patches=()):
        rp = self.dir / report
        rp.unlink(missing_ok=True)
        argv = ["--report", str(rp), "prepare-generation-context", "--target-mo2", str(self.mo2), "--receipt", str(self.receipt),
                "--materialized-root", str(out or self.out), "--pandora-root", str(tool or self.tool_root), "--gen-root", str(gen or self.gen),
                "--max-hash-mib", "1024", "--max-copy-mib", "128", "--min-free-mib", "0"] + (["--execute"] if execute else []) + list(extra)
        buf = io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(contextlib.redirect_stdout(buf))
            stack.enter_context(contextlib.redirect_stderr(buf))
            stack.enter_context(mock.patch.object(modops, "require_tools_closed"))
            for patch in patches:
                stack.enter_context(patch)
            code = run(argv)
        rep = json.loads(rp.read_text(encoding="utf-8")) if rp.is_file() else None
        self.assertNotIn("Traceback", buf.getvalue())
        return code, rep, buf.getvalue()

    def frozen(self):
        return {"mo2": tree(self.mo2), "out": tree_hashes(self.out), "tool": tree_hashes(self.tool_root)}

    def test_check_execute_replay_and_the_untouched_inputs(self):
        before = self.frozen()
        code, rep, text = self.gx()
        self.assertEqual((code, rep["status"]), (0, "SKIPPED"), text)
        self.assertFalse(self.gen.exists())
        self.assertEqual(rep["generation"]["state"], "ABSENT")
        code, rep, text = self.gx(execute=True)
        self.assertEqual((code, rep["status"]), (0, "PASS"), text)
        section = rep["generation"]
        self.assertEqual((section["state"], section["created"]), ("READY", True))
        for flag in ("executed", "generation_ready", "runtime_ready", "accepted", "authorizes_generation"):
            self.assertIs(section[flag], False, flag)
        self.assertEqual(self.frozen(), before)
        gid = section["gid"]
        receipt = json.loads((self.gen / ".state" / gid / "context.json").read_bytes())
        self.assertEqual(receipt["source"]["materializer_receipt_sha256"], sha((self.out / ".state" / self.ident_name() / "receipt.json").read_bytes()))
        self.assertEqual(receipt["tool"]["exe"], self.case.recipe["entry"]["exe"])
        self.assertEqual(receipt["source"]["mid"], self.ids()[1])
        self.assertIn("SOURCE_EXCLUSIVITY_NOT_ESTABLISHED", receipt["gaps"])
        self.assertIn("TOOL_BUNDLE_NOT_PROVISIONED", receipt["source"]["gaps"])
        stamp = snapshot(self.gen)
        for execute in (False, True):
            code, rep, text = self.gx(execute=execute)
            self.assertEqual((code, rep["status"], rep["generation"]["created"]), (0, "PASS", False), text)
        self.assertEqual(snapshot(self.gen), stamp)
        self.assertEqual(self.frozen(), before)
        self.assertIn("nothing was executed", text)

    def test_a_trial_without_a_committed_materialization_or_a_changed_materialized_byte_is_refused_and_nothing_is_created(self):
        code, rep, text = self.gx(out=self.dir / "never-materialized")
        self.assertEqual(code, 1, text)
        self.assertIn("GENERATION_SOURCE_NOT_MATERIALIZED", codes_of(rep))
        self.assertFalse(self.gen.exists())
        victim = next(p for p in (self.out / self.ident_name()).rglob("*.hkx"))
        original = victim.read_bytes()
        victim.write_bytes(original[:-1] + b"?")
        for execute in (False, True):
            code, rep, text = self.gx(execute=execute)
            self.assertEqual(code, 1, text)
            self.assertTrue([c for c in codes_of(rep) if c.startswith("GENERATION_SOURCE_REFUSED")], codes_of(rep))
            self.assertFalse(self.gen.exists())
        victim.write_bytes(original)

    def test_a_missing_or_drifted_tool_and_bad_arguments_fail_before_anything_is_created(self):
        code, rep, text = self.gx(tool=self.dir / "no-tool")
        self.assertEqual(code, 1, text)
        self.assertIn("GENERATION_TOOL_MISSING", codes_of(rep))
        victim = self.tool_root / self.case.recipe["h8"] / "FNIS.esp"
        victim.write_bytes(b"changed")
        code, rep, text = self.gx()
        self.assertEqual(code, 1, text)
        self.assertIn("PANDORA_ROOT_DRIFT", codes_of(rep))
        for bad in ("--deadline-s", "--max-files"):
            code, rep, text = self.gx(bad, "0")
            self.assertEqual(code, 1, text)
            self.assertIn("must be from", text)  # a refused destination never writes the report
            self.assertIsNone(rep)
        self.assertFalse(self.gen.exists())

    def test_drift_exits_1_and_a_retained_attempt_exits_5_and_neither_is_repaired(self):
        code, rep, text = self.gx(execute=True)
        self.assertEqual(code, 0, text)
        (gid,) = list((self.gen / ".state").iterdir())
        (attempt,) = [p for p in gid.iterdir() if p.is_dir()]
        victim = next((attempt / "run" / "game" / "Data").rglob("*.hkx"))
        original = victim.read_bytes()
        victim.write_bytes(original[:-1] + b"?")
        before = snapshot(self.gen)
        for execute in (False, True):
            code, rep, text = self.gx(execute=execute)
            self.assertEqual(code, 1, text)
            self.assertIn("GENERATION_CONTEXT_DRIFT", codes_of(rep))
        self.assertEqual(snapshot(self.gen), before)
        victim.write_bytes(original)
        shutil.rmtree(self.gen)
        with mock.patch.object(modops, "gx_rollback", lambda ledger, pins: ([], ["kept"])), \
                mock.patch.object(modops, "gx_expected_mods", side_effect=modops.ModopsError("GENERATION_TEST", "injected")):
            code, rep, text = self.gx(execute=True)
        self.assertEqual(code, 5, text)
        self.assertIn("GENERATION_RETAINED", codes_of(rep))
        kept = snapshot(self.gen)
        for execute in (False, True):
            code, rep, text = self.gx(execute=execute)
            self.assertEqual(code, 5, text)
        self.assertEqual(snapshot(self.gen), kept)

    def test_the_report_inside_the_generation_root_is_refused_before_the_command_runs(self):
        code, rep, text = self.gx(execute=True)
        self.assertEqual(code, 0, text)
        stamp = snapshot(self.gen)
        for report in (self.gen / "r.json", self.gen / ".state" / "r.json", self.out / "r.json", self.tool_root / "r.json"):
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err), \
                    mock.patch.object(modops, "cmd_prepare_generation_context", side_effect=AssertionError("must not start")):
                code = run(["--report", str(report), "prepare-generation-context", "--target-mo2", str(self.mo2), "--receipt", str(self.receipt),
                            "--materialized-root", str(self.out), "--pandora-root", str(self.tool_root), "--gen-root", str(self.gen)])
            self.assertEqual(code, 1, str(report))
            self.assertFalse(Path(report).exists())
        self.assertEqual(snapshot(self.gen), stamp)

    def test_the_help_text_says_the_command_is_checkout_only_and_nothing_is_executed(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            modops.main(["--help"])
        text = " ".join(out.getvalue().split())
        line = text[text.rindex("prepare-generation-context"):][:400]
        self.assertIn("nothing is executed", line)
        self.assertIn("checkout-only", line)
        self.assertIn("not in the launcher", line)


class ManyFilesTests(GenBase):
    files = {f"meshes/many/f{i:04d}.hkx": b"x" for i in range(1030)}
    max_files_limit = 2000

    def test_a_large_data_clone_is_verified_by_the_generic_rule_without_an_alias_proof_on_it(self):
        calls = []
        real = modops.pd_alias_proof

        def spy(root, recipe, identities, deadline=None):
            calls.append(Path(root).name)
            return real(root, recipe, identities, deadline)
        with mock.patch.object(modops, "pd_alias_proof", spy):
            record = self.prepare()
            self.prepare(execute=False)
        self.assertEqual(calls, ["app", "app"])
        self.assertGreater(len(self.cin["source"]["inventory"]) + len(self.cin["plan"]["dirs"]), modops.PANDORA_ALIAS_CALLS)
        self.assertEqual(self.context()["run_tree"]["files"], len(self.recipe["inventory_map"]) + 1 + 1 + 1030 + 1)
        self.assertEqual(record["state"], "READY")

    def test_the_entry_limit_counts_files_and_folders_and_is_checked_before_anything_is_created(self):
        self.refused(lambda: modops.gx_inputs(self.tool, self.source, self.recipe, 1030 + len(self.cin["plan"]["dirs"]) - 1), "GENERATION_LIMIT")
        modops.gx_inputs(self.tool, self.source, self.recipe, 1030 + len(self.cin["plan"]["dirs"]))
        self.assertFalse(self.root.exists())


class InventoryNameTests(GenBase):
    def test_a_short_name_or_an_unsafe_name_is_refused_at_inventory_time_before_any_copy(self):
        for rel in ("meshes/X~1.txt", "meshes/ABCDEF~1/a.hkx", "meshes/a:b.hkx", "meshes/../x.hkx", "meshes/nul", "meshes/a.", "meshes//a.hkx",
                    "/meshes/a.hkx", "C:/meshes/a.hkx", "meshes/a*.hkx"):
            with self.subTest(rel):
                self.refused(lambda rel=rel: modops.gx_inventory_plan({rel: [1, "0" * 64]}, 100), "GENERATION_INVENTORY_UNSAFE")
        modops.gx_inventory_plan({"meshes/a-1.hkx": [1, "0" * 64]}, 100)


class IdentityTests(RollbackBase):
    def test_a_replacement_with_identical_bytes_is_still_a_foreign_identity_and_is_retained(self):
        targets = {"data file": lambda run: run / "game" / "Data" / "meshes" / "actors" / "character" / "behaviors" / "a.hkx",
                   "app file": lambda run: run / "app" / "FNIS.esp", "active-mods file": lambda run: run / "output" / "Pandora_Engine" / "ActiveMods.json",
                   "settings file": lambda run: run / "app" / "Settings.json"}
        for label, pick in targets.items():
            with self.subTest(label):
                shutil.rmtree(self.root, True)
                replaced = []

                real = modops.gx_expected_mods

                def tamper(*a, **k):
                    run = next(self.paths["gid"].glob("a*")) / "run"
                    victim = pick(run)
                    data = victim.read_bytes()
                    victim.unlink()
                    victim.write_bytes(data)
                    replaced.append((victim, data))
                    return real(*a, **k)
                with mock.patch.object(modops, "gx_expected_mods", tamper):
                    error = self.refused(lambda: self.prepare())
                attempt = self.assert_retained(error, "RETAINED")
                self.assertIn(error.__cause__.code, ("GENERATION_IDENTITY_CHANGED", "PANDORA_IDENTITY_CHANGED"), label)
                (victim, data), = replaced
                self.assertEqual(victim.read_bytes(), data)

    def test_an_uncounted_reader_or_a_miscounted_phase_is_detected_before_the_receipt(self):
        def uncounted(plan, data_root, budget, deadline=None):
            return [{"code": code, "name": code} for code in plan["codes"]]
        with mock.patch.object(modops, "gx_expected_mods", uncounted), contextlib.ExitStack() as stack:
            counts = spy_on(self, stack, "gx_context_receipt", "tm_write_new")
            self.refused(lambda: self.prepare(), "GENERATION_LEDGER_MISMATCH")
        self.assertEqual(counts, {"tm_write_new": 1})
        self.assert_clean_rollback(["BEGIN", "ROLLED_BACK"])
