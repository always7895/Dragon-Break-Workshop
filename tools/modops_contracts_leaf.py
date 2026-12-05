"""Zero-import contract leaf shared by Phase S/R, the FOMOD solver and the crash bisect.

Every value is a tuple, so no caller can widen a contract at runtime. Folds into tools/
unchanged; it must stay free of imports so any engine can depend on it without a cycle.
"""
PHASE_SR_KINDS = ("sort_order", "conflict_tiebreak", "compat_patch_select", "crash_hypothesis",
                  "cht_term_disambig", "fomod_choice")
# A fomod_choice escalation is keyed by exactly these fields; candidates_sha256 is the
# sha256 of the sorted candidate names joined by "\n" (UTF-8).
FOMOD_KEY_FIELDS = ("archive_sha256", "step_idx", "group_name", "candidates_sha256")
# (anchor kind, crash-log section header, line regex with a `mod` group), probe rank order.
CRASH_PARSE_ANCHORS = (
    ("faulting_dll", "PROBABLE CALL STACK:",
     r"^\s*\[\s*0\]\s+0x[0-9A-Fa-f]+\s+(?P<mod>[^\s+]+\.dll)\+"),
    ("formid_owner", "POSSIBLE RELEVANT OBJECTS:",
     r"File:\s*[`\"'](?P<mod>[^`\"']+\.es[mpl])[`\"']"),
    ("asset_winner", "POSSIBLE RELEVANT OBJECTS:",
     r"[`\"'](?P<mod>(?:meshes|textures)[\\/][^`\"']+\.(?:nif|dds|tri|hkx))[`\"']"),
)
