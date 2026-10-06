"""Packed-archive (BSA) precedence layer for the new-trial audit: model `skyrim-se-archive-precedence.v1`.

Data only: this module reads bytes and builds a report. It never starts a game, MO2, a plugin tool or a native
program, never writes a file and never rewrites a plugin, archive, font, DLL or save. It derives no paths of its
own: every input (the ranked verified mods, the INI snapshot bytes, the openers, the budget callbacks and the
codec module) is injected by the caller.

MODEL / runtime-UNQUALIFIED: what this module reports is a model, not an observation. `model_qualified`,
`runtime_ready` and `accepted` are always False, the assumption ids A0-A8 are always listed, and the note
`AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED` is always present in the report. Base-game archives, INI defaults and
the engine's real load order are never verified here.

Model summary (PLAN-R2.md as replaced by PLAN-R3.md, PLAN-R4.md and PLAN-R5.md):

  A0 one canonical key (`container_key`) for loose inventory paths and archive member paths;
  A1 a non-clashing loose file in the merged loose view shadows a packed member; a key inside a loose
     file/folder clash leaves the packed member unresolved;
  A2 an archive file is a loose file: the visible archive is the loose winner by MO2 priority, lower providers
     are shadowed, and an archive name inside a loose clash is a name clash;
  A3 plugin association is mapped over all active plugins before any decision; multi-associated archives are
     unresolved;
  A4 the three `[Archive]` INI archive lists are parsed strictly and fail closed; an incomplete list taints
     every indexed archive with `INI_DEFAULTS_UNKNOWN`;
  A5 base-game / CC / DLC / game-Data content is never inventoried (gap `BASE_GAME_ARCHIVES_NOT_INVENTORIED`);
  A6 no archive is excluded because a plugin is absent from `plugins.txt`; the only positive exclusion is a
     subfolder archive that no INI key names while the INI lists are complete;
  A7 `.ba2` archives and format refusals are `UNSUPPORTED_CONTAINER`;
  A8 deterministic primary states and outcomes with complete reason sets.

Per-archive member counts stay bounded by the codec itself (`MAX_FILES`, `META_LIMIT`); this layer adds only the
run-wide bounds below, and never keeps more than one codec index in flight.
"""
from __future__ import annotations

import configparser
import hashlib
import os
import struct
from dataclasses import dataclass

MODEL_ID = "skyrim-se-archive-precedence.v1"
ASSUMPTIONS = ("A0", "A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8")
CONTAINER_MAX_MEMBERS = 2_000_000
CONTAINER_META_LIMIT = 512 << 20
CONTAINER_MAX_COMPARE = 4096
INI_KEYS = ("sresourcearchivelist", "sresourcearchivelist2", "sarchivetoloadinmemorylist")

HEADER_LEN = 36
BSA_MAGIC = b"BSA\x00"
BSA_SUFFIX = ".bsa"
BA2_SUFFIX = ".ba2"
TEXTURES_SUFFIX = " - textures"
ARCHIVE_INI_SECTION = "archive"
META_LABEL = "archive metadata"
HEADER_LABEL = "container header"

# archive primary states; A8: the first applicable one in this order is the reported state
ST_LOADED = "LOADED"
ST_MULTI_ASSOCIATED = "MULTI_ASSOCIATED"
ST_INI_LISTED = "INI_LISTED"
ST_POTENTIALLY_LOADED = "POTENTIALLY_LOADED"
ST_SHADOWED = "SHADOWED_ARCHIVE_FILE"
ST_NAME_CLASH = "ARCHIVE_NAME_CLASH"
ST_NOT_LOADED = "NOT_LOADED_BY_MODEL"
ST_UNSUPPORTED = "UNSUPPORTED_CONTAINER"
STATE_ORDER = (ST_UNSUPPORTED, ST_NAME_CLASH, ST_SHADOWED, ST_INI_LISTED, ST_MULTI_ASSOCIATED,
               ST_POTENTIALLY_LOADED, ST_LOADED, ST_NOT_LOADED)
INDEXED_STATES = frozenset({ST_INI_LISTED, ST_MULTI_ASSOCIATED, ST_POTENTIALLY_LOADED, ST_LOADED})

# per-key outcomes; A8: the first applicable one in this order wins
OK_LOOSE_CLASH = "UNRESOLVED_LOOSE_CLASH"
OK_LOOSE_OVER_PACKED = "LOOSE_OVER_PACKED"
OK_INI_LISTED = "UNRESOLVED_INI_LISTED"
OK_LOAD_ORDER = "UNRESOLVED_LOAD_ORDER"
OK_SAME_PLUGIN = "AMBIGUOUS_SAME_PLUGIN"
OK_PACKED_OVERRIDE = "PACKED_OVERRIDE"
OK_PACKED_SINGLE = "PACKED_SINGLE"
OUTCOME_ORDER = (OK_LOOSE_CLASH, OK_LOOSE_OVER_PACKED, OK_INI_LISTED, OK_LOAD_ORDER,
                 OK_SAME_PLUGIN, OK_PACKED_OVERRIDE, OK_PACKED_SINGLE)

IDENTICAL = "IDENTICAL"
DIFFERS = "DIFFERS"
NOT_COMPARED = "NOT_COMPARED"
COMPARISON_OUTCOMES = (IDENTICAL, DIFFERS, NOT_COMPARED)

# archive-level and key-level reason labels
R_UNSUPPORTED = "UNSUPPORTED"
R_NAME_CLASH = "NAME_CLASH"
R_SHADOWED = "SHADOWED"
R_INI_LISTED = "INI_LISTED"
R_MULTI = "MULTI_ASSOCIATED"
R_LOAD_UNKNOWN = "LOAD_UNKNOWN"
R_INI_DEFAULTS = "INI_DEFAULTS_UNKNOWN"
R_PLUGIN = "PLUGIN"
R_LOOSE_CLASH = "LOOSE_CLASH"
R_LOOSE = "LOOSE"
R_LOAD_ORDER = "LOAD_ORDER"
R_SAME_PLUGIN = "SAME_PLUGIN"

NOTE_ALWAYS_CODE = "AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED"
NOTE_ALWAYS_DETAIL = ("packed precedence is a runtime-unqualified model; base-game archives, INI defaults "
                      "and engine order are not verified")
NOTE_DIFFERS = "AUDIT_CONTAINER_DIFFERS"
NOTE_NOT_COMPARED = "AUDIT_CONTAINER_NOT_COMPARED"
NOTE_UNRESOLVED = "AUDIT_CONTAINER_UNRESOLVED"
NOTE_AMBIGUOUS = "AUDIT_CONTAINER_AMBIGUOUS"
NOTE_UNSUPPORTED = "AUDIT_CONTAINER_UNSUPPORTED"
NOTE_NAME_CLASH = "AUDIT_CONTAINER_NAME_CLASH"
NOTE_DETAILS = {
    NOTE_DIFFERS: "a compared packed key has providers with different bytes",
    NOTE_NOT_COMPARED: "a packed key with more than one provider was not compared",
    NOTE_UNRESOLVED: "a packed key has an unresolved provider",
    NOTE_AMBIGUOUS: "two archives of one plugin provide the same packed key",
    NOTE_UNSUPPORTED: "an archive is not a supported BSA",
    NOTE_NAME_CLASH: "an archive name sits inside a loose file/folder clash",
}
GAP_BASE_GAME = "BASE_GAME_ARCHIVES_NOT_INVENTORIED"
GAP_INI_INCOMPLETE = "INI_ARCHIVE_LISTS_INCOMPLETE"
GAP_CAP = 50


class LayerLimit(Exception):
    """A run-wide bound or the audit hash budget is exhausted: the layer is NOT_ANALYSED."""


class IniUnreadable(Exception):
    """A strict INI parse failed: the layer is NOT_ANALYSED."""


class _Changed(Exception):
    """OBSERVED CHANGE: real evidence that the verified bytes changed while they were read."""


class _View:
    """The merged loose view of the ranked verified mods, and the layer structures built on it (A0-A2)."""

    def __init__(self, codec, ni_key, ranked):
        self.codec, self.ni_key, self.ranked = codec, ni_key, ranked
        self.loose_files = {}       # key -> [mod index], highest MO2 priority first
        self.loose_dirs = set()     # key -> a loose folder
        self.clash = set()          # key: a file key in one mod and a dir key in another
        self.records = []           # every archive record, in discovery (priority) order
        self.records_by_key = {}    # archive key -> the visible record (or the only one)
        self.members = {}           # member key -> [(archive key, member key)], indexed archives only
        self.members_of = {}        # archive key -> {member key: Member} of the one transient index
        self.member_result = {}     # (archive key, member key) -> (comparison outcome, reason)
        self.decoded = {}           # (archive key, member key) -> sha256 of the decoded member
        self.not_loaded = set()     # archive keys reported as a NOT_LOADED_BY_MODEL gap
        self.shadowed = set()       # archive keys reported as a SHADOWED_ARCHIVE_FILE gap
        self.to_index = []          # the visible archives that are indexed
        self.items = []             # the per-key records, in sorted key order
        self.retained = 0           # members kept in layer structures across all archives
        self.meta_reserved = 0      # metadata bytes reserved against CONTAINER_META_LIMIT


@dataclass
class _Archive:
    """One archive file in the loose view, and everything the model concluded about it."""

    key: str
    rel: str
    mod: int
    size: int
    sha256: str
    visible: bool
    state: str
    reasons: set
    plugins: list
    ini_listed: bool = False
    rank: object = None
    version: object = None
    member_count: object = None


class _Adapter:
    """Read adapter over the verified file (R3 section 3.2, R5).

    It exposes only `seek` (whence 0), `tell` and `read`, in the shapes the codec uses; it never reads ahead,
    buffers beyond one request or changes the returned bytes. It records its own change evidence: a size that
    differs from the verified size at open or after a codec call, and a short read before the verified size.
    `eof_probe` marks the codec's single end-of-file probe, which separates POST-DIGEST from PRE-DIGEST.
    """

    def __init__(self, raw, size: int):
        self.raw, self.size = raw, size
        self.pos = 0
        self.eof_probe = False
        self.changes: list[str] = []

    def reset_probe(self) -> None:
        self.eof_probe = False

    def check_size(self) -> None:
        """Called before and after each codec call: the file must still be the verified size."""
        try:
            current = os.fstat(self.raw.fileno()).st_size
        except (OSError, ValueError) as exc:
            self.changes.append("the size could not be checked while it was read: " + type(exc).__name__)
            return
        if current != self.size:
            self.changes.append("the size differs from the verified size while it was read")

    def read(self, n: int = -1) -> bytes:
        if n is not None and n > 0 and self.pos >= self.size:
            self.eof_probe = True
        data = self.raw.read(n)
        if n is not None and n > 0 and len(data) < n and self.pos + len(data) < self.size:
            self.changes.append("a short read ended before the verified size")
        self.pos += len(data)
        return data

    def seek(self, at: int, whence: int = 0) -> int:
        if whence != 0:
            raise ValueError("the container read adapter only seeks from the start of the file")
        self.pos = self.raw.seek(at)
        return self.pos

    def tell(self) -> int:
        return self.raw.tell()

    def close(self) -> None:
        try:
            self.raw.close()
        except (OSError, ValueError):
            pass


def container_key(path: str, ni_key) -> str:
    """A0: the only key function for loose inventory paths and archive member paths."""
    return ni_key(path.replace("\\", "/").split("/"))


def _stem(name: str) -> str:
    """A plugin name without its final extension."""
    pos = name.rfind(".")
    return name[:pos] if pos > 0 else name


def _is_archive_name(name: str) -> bool:
    return name.casefold().endswith((BSA_SUFFIX, BA2_SUFFIX))


def _is_ba2(name: str) -> bool:
    return name.casefold().endswith(BA2_SUFFIX)


def _candidate_stems(name: str) -> list:
    """A3: the plugin stems a root archive name is associated with, including the ` - Textures` form."""
    stem = name[:-len(BSA_SUFFIX)]
    stems = [stem]
    if stem.casefold().endswith(TEXTURES_SUFFIX):
        stems.append(stem[:-len(TEXTURES_SUFFIX)])
    return stems


def _last_component(text: str) -> str:
    return text.replace("\\", "/").rsplit("/", 1)[-1]


def _parse_ini(text: bytes) -> configparser.ConfigParser:
    """Strict INI read: any failure is IniUnreadable; section names are matched case-insensitively. ConfigParser's
    special `DEFAULT` inheritance is disabled, so a literal `[DEFAULT]` section is an ordinary section and nothing
    is inherited from it (N2)."""
    try:
        decoded = text.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise IniUnreadable("an INI archive list is not UTF-8") from None
    if "\x00" in decoded:
        raise IniUnreadable("an INI archive list contains a NUL character")
    parser = configparser.ConfigParser(interpolation=None, strict=True,
                                      default_section="\x00modops-no-default-section",
                                      comment_prefixes=(";", "#"), inline_comment_prefixes=None)
    try:
        parser.read_string(decoded)
    except configparser.Error:
        raise IniUnreadable("an INI archive list is malformed or repeats a section or key") from None
    if parser.defaults():
        raise IniUnreadable("an INI archive list declares default options, which are not inherited here")
    seen = {}
    for section in parser.sections():
        if seen.get(section.casefold(), section) != section:
            raise IniUnreadable("two INI sections differ only by case")
        seen[section.casefold()] = section
    return parser


def _archive_section(parser):
    """The actual `[Archive]` section name of this parser, or None: the section is matched case-insensitively,
    and `_parse_ini` has already refused two sections that differ only by case."""
    for section in parser.sections():
        if section.casefold() == ARCHIVE_INI_SECTION:
            return section
    return None


def parse_ini_lists(skyrim_ini: bytes | None, custom_ini: bytes | None, ni_key) -> dict:
    """A4: the effective value of each `[Archive]` archive-list key is `custom_ini` over `skyrim_ini`.

    Returns `{"complete", "listed", "entries"}`: `complete` is True only when all three keys have an effective
    value, that is, an option declared in the resolved `[Archive]` section itself and never inherited from another
    section (N2); `entries` are the comma-split, stripped, non-empty values of every effective key (key order, then
    value order, each entry kept once by key); `listed` maps every entry through `container_key`.
    """
    parsers = {}
    for label, text in (("skyrim", skyrim_ini), ("custom", custom_ini)):
        if text is not None:
            parsers[label] = _parse_ini(text)
    effective = []
    for key in INI_KEYS:
        value = None
        for label in ("custom", "skyrim"):
            parser = parsers.get(label)
            if parser is None:
                continue
            section = _archive_section(parser)
            if section is None:
                continue
            if not parser.has_option(section, key):        # only an option of this very section is declared
                continue
            value = parser.get(section, key)
            break
        effective.append(value)
    entries, listed = [], {}
    for value in effective:
        if value is None:
            continue
        for raw in value.split(","):
            entry = raw.strip()
            if not entry:
                continue
            mapped = container_key(entry, ni_key)
            if mapped in listed:
                continue
            listed[mapped] = entry
            entries.append(entry)
    return {"complete": all(value is not None for value in effective),
            "listed": listed,
            "entries": entries}


def _build_view(view) -> None:
    """A1/A2: complete inventories and directory lists, never truncated diagnostics."""
    for index, mod in enumerate(view.ranked):
        for rel in (mod.get("inventory") or {}):
            if rel == "meta.ini":                       # the root meta.ini is not a Data file
                continue
            key = container_key(rel, view.ni_key)
            view.loose_files.setdefault(key, []).append(index)
            if key in view.loose_dirs:
                view.clash.add(key)
        for rel in (mod.get("dirs") or ()):
            key = container_key(rel, view.ni_key)
            view.loose_dirs.add(key)
            if key in view.loose_files:
                view.clash.add(key)


def _own_clash(key: str, view) -> bool:
    """A1: a packed key is cross-layer clashing when it is a clash, is itself a loose folder, or when one of
    its ancestors is a clash or a loose file. The key being a loose file itself is LOOSE_OVER_PACKED, not a
    clash."""
    if key in view.clash or key in view.loose_dirs:
        return True
    parts = key.split("/")
    for cut in range(1, len(parts)):
        head = "/".join(parts[:cut])
        if head in view.clash or head in view.loose_files:
            return True
    return False


def _name_clash(key: str, view) -> bool:
    """A2: an archive name, or one of its ancestors, is inside a loose clash or below a loose file."""
    if key in view.clash:
        return True
    parts = key.split("/")
    for cut in range(1, len(parts)):
        head = "/".join(parts[:cut])
        if head in view.clash or head in view.loose_files:
            return True
    return False


def _load_facts(view, record, ini, active, plugin_stems, master_stems) -> None:
    """A2/A3/A4/A6/A7: every applicable fact and reason of one archive record is collected here, whether it is the
    visible provider, a shadowed one or a clashing one; `_select_state` then chooses its primary state (A8)."""
    name = _last_component(record.key)
    root = "/" not in record.key
    if record.ini_listed:
        record.reasons.add(R_INI_LISTED)
    if root and name.casefold().endswith(BSA_SUFFIX):
        associated = []
        for stem in _candidate_stems(name):
            for plugin in plugin_stems.get(view.ni_key([stem]), ()):
                if plugin not in associated:
                    associated.append(plugin)
        record.plugins = list(associated)
        for plugin in associated:
            record.reasons.add(R_PLUGIN + ":" + plugin)
        base_master = any(view.ni_key([stem]) in master_stems for stem in _candidate_stems(name))
        if base_master or not associated or (len(associated) == 1 and associated[0] not in active):
            record.reasons.add(R_LOAD_UNKNOWN)
        if len(associated) > 1:
            record.reasons.add(R_MULTI)
        if not base_master and len(associated) == 1 and associated[0] in active:
            record.rank = (active.index(associated[0]), name.casefold())
    elif not record.ini_listed and not ini["complete"]:
        record.reasons.add(R_LOAD_UNKNOWN)


def _select_state(view, record, ini) -> None:
    """A8: the primary state is the first state in STATE_ORDER whose condition holds over the reasons collected.
    A structural codec refusal adds its reason later, during indexing, and sets that state then. `rank` is kept
    whenever the LOADED condition holds, even when a higher state wins, so a diagnostic winner can use it."""
    root = "/" not in record.key
    holds = {ST_UNSUPPORTED: any(reason.startswith(R_UNSUPPORTED + ":") for reason in record.reasons),
             ST_NAME_CLASH: R_NAME_CLASH in record.reasons,
             ST_SHADOWED: R_SHADOWED in record.reasons,
             ST_INI_LISTED: R_INI_LISTED in record.reasons,
             ST_MULTI_ASSOCIATED: R_MULTI in record.reasons,
             ST_POTENTIALLY_LOADED: R_LOAD_UNKNOWN in record.reasons,
             ST_LOADED: record.rank is not None,
             ST_NOT_LOADED: not root and not record.ini_listed and ini["complete"]}
    for state in STATE_ORDER:
        if holds[state]:
            record.state = state
            return
    record.reasons.add(R_LOAD_UNKNOWN)
    record.state = ST_POTENTIALLY_LOADED


def _classify(view, ini, active, active_plugins, base_masters) -> None:
    """A2/A3/A4/A6/A7 for every archive file in the loose view; fills the records and the index list. R4: every
    provider record of an archive key (visible, shadowed or clashing) collects its complete fact set before
    `_select_state` chooses its primary state, and a clashing top provider is never reported as visible."""
    plugin_stems = {}
    for name in active_plugins:
        plugin_stems.setdefault(view.ni_key([_stem(name)]), []).append(name)
    master_stems = {view.ni_key([_stem(name)]) for name in base_masters}
    listed = ini["listed"]
    for key in sorted(view.loose_files):
        if not _is_archive_name(_last_component(key)):
            continue
        for position, index in enumerate(view.loose_files[key]):
            mod = view.ranked[index]
            rel = next(r for r in mod["inventory"] if container_key(r, view.ni_key) == key)
            size, sha256 = mod["inventory"][rel]
            clash = _name_clash(key, view)
            record = _Archive(key, rel, index, size, sha256, position == 0 and not clash, "", set(), [])
            if _is_ba2(_last_component(key)):
                record.reasons.add(R_UNSUPPORTED + ":BA2")
            if clash:
                record.reasons.add(R_NAME_CLASH)
            if position > 0:
                record.reasons.add(R_SHADOWED)
            record.ini_listed = key in listed
            _load_facts(view, record, ini, active, plugin_stems, master_stems)
            _select_state(view, record, ini)
            view.records.append(record)
            current = view.records_by_key.get(key)
            if current is None or (record.visible and not current.visible):
                view.records_by_key[key] = record
    view.to_index = [record for record in view.records if record.state in INDEXED_STATES]
    if not ini["complete"]:
        for record in view.to_index:
            record.reasons.add(R_INI_DEFAULTS)
    for record in view.records:
        if record.state == ST_NOT_LOADED:
            view.not_loaded.add(record.key)
        elif record.state == ST_SHADOWED:
            view.shadowed.add(record.key)


def _change(view, record, detail: str) -> _Changed:
    """One OBSERVED CHANGE, in the exact `late` form the caller expects."""
    mod = view.ranked[record.mod]
    return _Changed(f"container mods/{mod['folder']}/{record.rel}: {detail}")


def _index_archives(view, open_verified, change_errors, charge_hash, digests) -> None:
    """R3 section 3.3 and R5: one archive at a time in sorted key order, one transient codec index only."""

    def charge(n: int, label: str) -> None:
        if label == META_LABEL:
            if view.meta_reserved + n > CONTAINER_META_LIMIT:
                raise LayerLimit("the container metadata bound is exhausted")
            view.meta_reserved += n
        charge_hash(n, label)

    for record in sorted(view.to_index, key=lambda item: item.key):
        mod = view.ranked[record.mod]
        folder, rel = mod["folder"], record.rel
        if record.size < HEADER_LEN:                             # structural: it cannot even hold a header
            record.state = ST_UNSUPPORTED
            record.reasons.add(R_UNSUPPORTED + ":ARCHIVE_SIZE")
            continue
        digests[(folder, rel)] = (record.size, record.sha256)      # registered before the first read
        charge_hash(HEADER_LEN, HEADER_LABEL)
        try:
            raw = open_verified(folder, rel)
        except (OSError, *change_errors) as exc:
            raise _change(view, record, f"opening failed: {type(exc).__name__}") from None
        adapter = _Adapter(raw, record.size)
        try:
            try:
                head = adapter.read(HEADER_LEN)
                adapter.check_size()
                if adapter.changes:
                    raise _change(view, record, "; ".join(adapter.changes))
                if not head.startswith(BSA_MAGIC):
                    record.state = ST_UNSUPPORTED
                    record.reasons.add(R_UNSUPPORTED + ":MAGIC")
                    continue
                files = struct.unpack_from("<4s7I2H", head)[5]
                if view.retained + files > CONTAINER_MAX_MEMBERS:
                    raise LayerLimit("the retained container member bound is exhausted")
                charge_hash(HEADER_LEN, HEADER_LABEL)              # the codec reads its own header again
                adapter.reset_probe()
                archive, decoded = view.codec.extract_members(adapter, record.size, record.sha256, (),
                                                             charge, view.codec.Budget(0, 0))
                adapter.check_size()
                if adapter.changes:
                    raise _change(view, record, "; ".join(adapter.changes))
            except LayerLimit:
                adapter.check_size()
                if adapter.changes:
                    raise _change(view, record, "; ".join(adapter.changes)) from None
                raise
            except _Changed:
                raise
            except Exception as exc:
                adapter.check_size()
                detail = _index_failure(view, adapter, adapter.eof_probe, exc, change_errors)
                if detail is not None:
                    raise _change(view, record, detail) from None
                if isinstance(exc, view.codec.CodecError):
                    record.state = ST_UNSUPPORTED
                    record.reasons.add(R_UNSUPPORTED + ":" + exc.code)
                    continue
                raise _change(view, record, f"unexpected failure: {type(exc).__name__}") from None
            if len(archive.members) != files:
                raise _change(view, record,
                              f"the member count {len(archive.members)} differs from the header count {files}")
            record.version, record.member_count = archive.version, len(archive.members)
            view.retained += len(archive.members)
            by_key = view.members_of.setdefault(record.key, {})
            for member in archive.members:
                member_key = container_key(member.path, view.ni_key)
                by_key[member_key] = member
                view.members.setdefault(member_key, []).append((record.key, member_key))
            archive, decoded = None, None      # the transient index is released before the next call
        finally:
            adapter.close()


def _codec_phase(probe: bool, exc) -> str:
    """R9: the phase of a codec error. `ARCHIVE_CHANGED` is always PRE-DIGEST; otherwise it is the codec's single
    EOF probe that separates POST-DIGEST from PRE-DIGEST."""
    return "PRE-DIGEST" if exc.code == "ARCHIVE_CHANGED" or not probe else "POST-DIGEST"


def _index_failure(view, adapter, probe: bool, exc, change_errors):
    """R5, indexing row: adapter evidence or ARCHIVE_CHANGED is OBSERVED CHANGE; any other format refusal is
    STRUCTURAL (returns None); a POST-DIGEST error cannot happen here, so it fails closed as a change. The
    detail of a codec error names the phase and the codec code, and adapter evidence keeps both of them (R9)."""
    if adapter.changes and isinstance(exc, view.codec.CodecError):
        return "; ".join(adapter.changes) + f" ({_codec_phase(probe, exc)} {exc.code})"
    if adapter.changes:
        return "; ".join(adapter.changes)
    if isinstance(exc, (OSError, *change_errors)):
        return f"reading failed: {type(exc).__name__}"
    if isinstance(exc, struct.error):
        return "the archive header is not a readable BSA header"
    if not isinstance(exc, view.codec.CodecError):
        return None
    if exc.code == "ARCHIVE_CHANGED":
        return f"PRE-DIGEST ARCHIVE_CHANGED: {exc}"
    if probe:
        return f"POST-DIGEST {exc.code}: a member error followed a matching digest"
    return None


def _loose_provider(view, key):
    """A1: the loose winner of a key, only when the loose layer established one (never inside a clash)."""
    if key in view.clash or key not in view.loose_files:
        return None
    mod = view.ranked[view.loose_files[key][0]]
    rel = next(r for r in mod["inventory"] if container_key(r, view.ni_key) == key)
    return {"kind": "loose", "mod": mod["id"], "path": rel}, mod["inventory"][rel][1]


def _packed_provider(view, record):
    mod = view.ranked[record.mod]
    return {"kind": "archive", "mod": mod["id"], "path": record.rel, "archive": record.key}


def _key_records(view, key_filter=None) -> None:
    """A8: the complete reason set and primary outcome of every key with at least one indexed provider. When
    `key_filter` is given, an item is created only for a key it accepts; comparisons and entries are built from
    the items, so they follow, and indexing and archive classification are unchanged."""
    for key in sorted(view.members):
        if key_filter is not None and not key_filter(key):
            continue
        packed = view.members[key]
        archives = [view.records_by_key[archive_key] for archive_key, _member in packed]
        reasons = set()
        clashing = _own_clash(key, view)
        if clashing:
            reasons.add(R_LOOSE_CLASH)
        loose = _loose_provider(view, key)
        if loose is not None:
            reasons.add(R_LOOSE)
        if any(R_INI_LISTED in record.reasons for record in archives):
            reasons.add(R_INI_LISTED)
        if any(record.reasons & {R_MULTI, R_LOAD_UNKNOWN, R_INI_DEFAULTS} for record in archives):
            reasons.add(R_LOAD_ORDER)
        loaded = [record for record in archives if record.state == ST_LOADED]
        plugins = sorted({plugin for record in loaded for plugin in record.plugins})
        same_plugin = len(loaded) >= 2 and len(plugins) < len(loaded)
        if same_plugin:
            reasons.add(R_SAME_PLUGIN)
        if clashing:
            outcome = OK_LOOSE_CLASH
        elif loose is not None:
            outcome = OK_LOOSE_OVER_PACKED
        elif R_INI_LISTED in reasons:
            outcome = OK_INI_LISTED
        elif R_LOAD_ORDER in reasons:
            outcome = OK_LOAD_ORDER
        elif same_plugin:
            outcome = OK_SAME_PLUGIN
        elif len(plugins) >= 2:
            outcome = OK_PACKED_OVERRIDE
        else:
            outcome = OK_PACKED_SINGLE
        winner = None
        if outcome == OK_LOOSE_OVER_PACKED:
            winner = loose[0]
        elif outcome in (OK_PACKED_OVERRIDE, OK_PACKED_SINGLE):
            winner = _packed_provider(view, max(loaded, key=lambda record: record.rank))
        diagnostic = None
        if loaded and len(loaded) == len(archives) and any(
                R_INI_DEFAULTS in record.reasons for record in archives):
            diagnostic = dict(_packed_provider(view, max(loaded, key=lambda record: record.rank)))
            diagnostic["diagnostic_only"] = True
        view.items.append({"key": key, "packed": packed, "archives": archives, "loose": loose,
                           "reasons": reasons, "outcome": outcome, "winner": winner,
                           "diagnostic": diagnostic, "selected": [], "skipped": {}, "comparison": None})


def _select_comparisons(view) -> list:
    """R2 section 3.3: keys with two or more providers, in sorted key order, up to CONTAINER_MAX_COMPARE
    packed members; a member larger than the codec's own member cap is never selected."""
    selected = []
    for item in view.items:
        if len(item["packed"]) + (1 if item["loose"] is not None else 0) < 2:
            continue
        for packed in item["packed"]:
            member = view.members_of[packed[0]][packed[1]]
            if member.stored > view.codec.MEMBER_LIMIT:
                item["skipped"][packed] = "MEMBER_TOO_LARGE"
            elif len(selected) < CONTAINER_MAX_COMPARE:
                item["selected"].append(packed)
                selected.append(packed)
            else:
                item["skipped"][packed] = "NOT_SELECTED"
    return selected


def _run_comparisons(view, open_verified, change_errors, charge_hash, hash_remaining,
                     compare_bytes, digests) -> None:
    """Group the selected members by archive (sorted) and split each group into batches whose decoded
    reservation fits `compare_bytes`; one extract_members call per batch."""
    groups = {}
    for archive_key, member_key in _select_comparisons(view):
        groups.setdefault(archive_key, []).append(member_key)
    for archive_key in sorted(groups):
        record = view.records_by_key[archive_key]
        batches, batch, reserve = [], [], 0
        for member_key in groups[archive_key]:
            member = view.members_of[archive_key][member_key]
            need = member.stored if not member.compressed else view.codec.TABLE_LIMIT
            if need > compare_bytes:                     # it fits no batch: never enqueued, only reported
                view.member_result[(archive_key, member_key)] = (NOT_COMPARED, "RESERVATION")
                continue
            if batch and reserve + need > compare_bytes:
                batches.append(batch)
                batch, reserve = [], 0
            batch.append(member_key)
            reserve += need
        if batch:
            batches.append(batch)
        for batch in batches:
            _run_batch(view, record, sorted(batch), open_verified, change_errors,
                       charge_hash, hash_remaining, digests)


def _run_batch(view, record, keys, open_verified, change_errors, charge_hash, hash_remaining,
               digests) -> None:
    """One comparison batch of one archive (R5, comparison row). The codec indexes members by its own member
    keys, so the layer keys are translated at that boundary and the results read back by layer key."""
    codec = view.codec
    mod = view.ranked[record.mod]
    folder, rel = mod["folder"], record.rel
    budget = sum(view.members_of[record.key][key].stored for key in keys)
    codec_keys = {k: view.members_of[record.key][k].key for k in keys}
    if hash_remaining() - (2 * record.size + 2 * HEADER_LEN) < sum(size for size, _sha in digests.values()):
        for key in keys:
            view.member_result[(record.key, key)] = (NOT_COMPARED, "BUDGET")
        return
    charge_hash(HEADER_LEN, HEADER_LABEL)

    def charge(n: int, label: str) -> None:
        charge_hash(n, label)

    try:
        raw = open_verified(folder, rel)
    except (OSError, *change_errors) as exc:
        raise _change(view, record, f"opening failed: {type(exc).__name__}") from None
    adapter = _Adapter(raw, record.size)
    try:
        try:
            head = adapter.read(HEADER_LEN)
            adapter.check_size()
            if adapter.changes:
                raise _change(view, record, "; ".join(adapter.changes))
            if not head.startswith(BSA_MAGIC):
                raise _change(view, record, "the archive is not a BSA archive")
            if struct.unpack_from("<4s7I2H", head)[5] != record.member_count:
                raise _change(view, record,
                              f"the header member count differs from the indexed count {record.member_count}")
            charge_hash(HEADER_LEN, HEADER_LABEL)              # the codec reads its own header again
            adapter.reset_probe()
            archive, extracted = codec.extract_members(adapter, record.size, record.sha256,
                                                       sorted(codec_keys.values()), charge,
                                                       codec.Budget(len(keys), budget))
            adapter.check_size()
            if adapter.changes:
                raise _change(view, record, "; ".join(adapter.changes))
        except LayerLimit:
            adapter.check_size()
            if adapter.changes:
                raise _change(view, record, "; ".join(adapter.changes)) from None
            raise
        except _Changed:
            raise
        except Exception as exc:
            adapter.check_size()
            detail = _compare_failure(view, adapter, adapter.eof_probe, exc, change_errors)
            if detail is not None:
                raise _change(view, record, detail) from None
            code = exc.code if isinstance(exc, codec.CodecError) else ""
            reason = "BUDGET" if code == "ARCHIVE_BUDGET" else "MEMBER_MALFORMED:" + code
            for key in keys:
                view.member_result[(record.key, key)] = (NOT_COMPARED, reason)
            archive, extracted = None, None
        else:
            for key in keys:
                view.decoded[(record.key, key)] = hashlib.sha256(extracted[codec_keys[key]]).hexdigest()
            archive, extracted = None, None      # decoded bytes are hashed, then released
    finally:
        adapter.close()


def _compare_failure(view, adapter, probe: bool, exc, change_errors):
    """R5, comparison row: adapter evidence and any PRE-DIGEST failure other than the extraction budget is
    OBSERVED CHANGE; a POST-DIGEST decoding error or ARCHIVE_BUDGET is STRUCTURAL (returns None). The detail
    of a codec error names the phase and the codec code, and adapter evidence keeps both of them (R9)."""
    if adapter.changes and isinstance(exc, view.codec.CodecError):
        return "; ".join(adapter.changes) + f" ({_codec_phase(probe, exc)} {exc.code})"
    if adapter.changes:
        return "; ".join(adapter.changes)
    if isinstance(exc, (OSError, *change_errors)):
        return f"reading failed: {type(exc).__name__}"
    if isinstance(exc, struct.error):
        return "the archive header is not a readable BSA header"
    if not isinstance(exc, view.codec.CodecError):
        return f"unexpected failure: {type(exc).__name__}"
    if (probe and exc.code != "ARCHIVE_CHANGED") or exc.code == "ARCHIVE_BUDGET":
        return None
    return f"{_codec_phase(probe, exc)} {exc.code}: {exc}"


def _comparison_outcome(view, item):
    """Per key: every provider digest known and equal -> IDENTICAL; two known digests differ -> DIFFERS;
    otherwise NOT_COMPARED. Every packed provider with no decoded digest carries its reason. A loose
    provider's digest is its inventory sha256."""
    total = len(item["packed"]) + (1 if item["loose"] is not None else 0)
    if total < 2:
        return None
    known, missing = [], []
    for archive_key, member_key in item["packed"]:
        digest = view.decoded.get((archive_key, member_key))
        if digest is not None:
            known.append(digest)
            continue
        reason = item["skipped"].get((archive_key, member_key))
        if reason is None:
            reason = view.member_result.get((archive_key, member_key), (NOT_COMPARED, "NOT_SELECTED"))[1]
        missing.append({"archive": archive_key, "member": member_key, "reason": reason})
    if item["loose"] is not None:
        known.append(item["loose"][1])
    if len(set(known)) > 1:
        return {"outcome": DIFFERS, "not_compared": missing}
    if len(known) != total:
        return {"outcome": NOT_COMPARED, "not_compared": missing}
    return {"outcome": IDENTICAL, "not_compared": missing}


def _providers(view, item):
    providers = [_packed_provider(view, record) for record in item["archives"]]
    if item["loose"] is not None:
        providers.append(item["loose"][0])
    return providers


def _archive_report(view, record):
    return {"path": record.rel, "mod": view.ranked[record.mod]["id"], "visible": record.visible,
            "state": record.state, "reasons": sorted(record.reasons),
            "associated_plugins": sorted(record.plugins),
            "load_rank": list(record.rank) if record.rank is not None else None,
            "version": record.version, "members": record.member_count, "sha256": record.sha256}


def _external_ini_archives(view, ini):
    """An INI entry is external when its canonical Data-relative key is not the key of any archive record."""
    keys = {record.key for record in view.records}
    return [entry for entry in ini["entries"] if container_key(entry, view.ni_key) not in keys]


def _notes(invalidated: bool, counts) -> list:
    notes = [[NOTE_ALWAYS_CODE, "", NOTE_ALWAYS_DETAIL]]
    if invalidated:
        return notes
    for code, total in ((NOTE_DIFFERS, counts["differs"]),
                        (NOTE_NOT_COMPARED, counts["not_compared"]),
                        (NOTE_UNRESOLVED, counts["unresolved"]),
                        (NOTE_AMBIGUOUS, counts["outcomes"].get(OK_SAME_PLUGIN, 0)),
                        (NOTE_UNSUPPORTED, counts["archives"].get(ST_UNSUPPORTED, 0)),
                        (NOTE_NAME_CLASH, counts["archives"].get(ST_NAME_CLASH, 0))):
        if total:
            notes.append([code, "", NOTE_DETAILS[code]])
    return notes


def _gaps(view, ini, invalidated: bool) -> list:
    gaps = [GAP_BASE_GAME]
    if not ini["complete"] and not invalidated:
        gaps.append(GAP_INI_INCOMPLETE)
    for label, paths in ((ST_NOT_LOADED, view.not_loaded), (ST_SHADOWED, view.shadowed)):
        ordered = sorted(paths)
        gaps.extend(f"{label}:{path}" for path in ordered[:GAP_CAP])
        if len(ordered) > GAP_CAP:
            gaps.append(f"{label}:count:{len(ordered)}")
    return gaps


def _build_report(view, ini, max_entries: int, invalidated_by) -> dict:
    counts = {"archives": {}, "outcomes": {}, "reasons": {}, "comparison": {}, "not_compared_reasons": {},
              "packed_keys": len(view.items)}
    differs = not_compared = unresolved = 0
    for record in view.records:
        counts["archives"][record.state] = counts["archives"].get(record.state, 0) + 1
    for item in view.items:
        counts["outcomes"][item["outcome"]] = counts["outcomes"].get(item["outcome"], 0) + 1
        if item["outcome"].startswith("UNRESOLVED_"):
            unresolved += 1
        for reason in item["reasons"]:
            counts["reasons"][reason] = counts["reasons"].get(reason, 0) + 1
        comparison = item["comparison"]
        if comparison is not None:
            sub = counts["comparison"].setdefault(item["outcome"], {key: 0 for key in COMPARISON_OUTCOMES})
            sub[comparison["outcome"]] += 1
            if comparison["outcome"] == DIFFERS:
                differs += 1
            elif comparison["outcome"] == NOT_COMPARED:
                not_compared += 1
            for miss in comparison["not_compared"]:
                counts["not_compared_reasons"][miss["reason"]] = counts["not_compared_reasons"].get(miss["reason"], 0) + 1
    for state in STATE_ORDER:
        counts["archives"].setdefault(state, 0)
    for outcome in OUTCOME_ORDER:
        counts["outcomes"].setdefault(outcome, 0)
    for outcome in OUTCOME_ORDER:
        counts["comparison"].setdefault(outcome, {key: 0 for key in COMPARISON_OUTCOMES})

    if invalidated_by is not None:
        status = "INVALIDATED"
    elif unresolved or differs or not_compared or counts["outcomes"].get(OK_SAME_PLUGIN, 0) \
            or counts["archives"][ST_UNSUPPORTED] or counts["archives"][ST_NAME_CLASH]:
        status = "NEEDS_HUMAN"
    elif any(len(item["packed"]) + (1 if item["loose"] is not None else 0) >= 2 for item in view.items):
        status = "IDENTICAL_COLLISIONS_ONLY"
    else:
        status = "NO_COLLISION"

    limit = max(0, max_entries)
    entries = []
    for item in view.items[:limit]:
        entry = {"path": item["key"], "outcome": item["outcome"],
                 "reasons": sorted(item["reasons"]), "winner": item["winner"],
                 "providers": _providers(view, item), "comparison": item["comparison"]}
        if item["diagnostic"] is not None:
            entry["diagnostic_winner"] = item["diagnostic"]
        entries.append(entry)
    return {"status": status, "model": MODEL_ID, "model_qualified": False,
            "assumptions": list(ASSUMPTIONS), "complete": invalidated_by is None,
            "ini_lists": "COMPLETE" if ini["complete"] else "INCOMPLETE",
            "external_ini_archives": _external_ini_archives(view, ini),
            "archives": [_archive_report(view, record)
                         for record in sorted(view.records, key=lambda item: item.key)],
            "counts": counts, "entries": entries, "listed_all": len(view.items) <= limit,
            "notes": _notes(invalidated_by is not None,
                            {"archives": counts["archives"], "outcomes": counts["outcomes"],
                             "differs": differs, "not_compared": not_compared, "unresolved": unresolved}),
            "gaps": _gaps(view, ini, invalidated_by is not None),
            "runtime_ready": False, "accepted": False}


def analyse(*, codec, ni_key, ranked: list, active: list, active_plugins: list, base_masters,
            ini: dict, open_verified, change_errors: tuple, charge_hash, hash_remaining,
            compare_bytes: int, max_entries: int, digests: dict, late: list, key_filter=None) -> dict:
    """Build the container-layer report for one audit reading.

    `LayerLimit` (a bound or the hash budget is exhausted) and `IniUnreadable` (a strict INI parse failed) are
    raised to the caller, which reports the layer as NOT_ANALYSED. Any OBSERVED CHANGE is appended to `late`
    (one string per change), stops all further reading and returns status INVALIDATED. The report never claims
    runtime precedence, rights or acceptance: `model_qualified`, `runtime_ready` and `accepted` are False.

    `key_filter` is an optional callable over a canonical key. When it is None every key with an indexed provider
    is reported (the unchanged behavior); when it is given, per-key items, comparisons and entries are built only
    for the keys it accepts. Archive classification, indexing and the archive report are unchanged.
    """
    view = _View(codec, ni_key, ranked)
    invalidated_by = None
    try:
        _build_view(view)
        _classify(view, ini, active, active_plugins, base_masters)
        _index_archives(view, open_verified, change_errors, charge_hash, digests)
        _key_records(view, key_filter)
        _run_comparisons(view, open_verified, change_errors, charge_hash, hash_remaining,
                         compare_bytes, digests)
        for item in view.items:
            item["comparison"] = _comparison_outcome(view, item)
    except _Changed as exc:
        late.append(str(exc))
        invalidated_by = str(exc)
    return _build_report(view, ini, max_entries, invalidated_by)
