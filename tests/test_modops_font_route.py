"""G4FA (DESIGN-G4FA r5): the font-library SWF route. Tests T38 to T64 of the design (T42, T51, T53 against real files and T65 are controller scripts, see the
implementation report). Everything here is synthetic: invented SWF files built from tags, invented archives in temporary folders, invented policies. The real
docs/AUTONOMY-AMENDMENT.md and config/autonomy-policy.json are only READ, by the tests that tie the code tables to the committed amendment text and policy row (T45, T60,
the real-files gate test); those tests run unconditionally and fail when the amendment lacks the font item or the policy lacks the row. The real MO2, the game and every real font are never touched."""
import contextlib
import copy
import hashlib
import json
import os
import re
import shutil
import stat
import struct
import tempfile
import types
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

from mo2fixture import modops
from test_modops_packed import synthetic_bsa
from test_modops_autonomy_supply import row as source_row
import test_modops_autonomy_supply as _supply
from test_modops_autonomy_supply import runner as scan_runner

autonomy = modops.toolkit_sibling("autonomy")
supply = modops.toolkit_sibling("autonomy_supply")
synth = modops.toolkit_sibling("autonomy_synth")
fonts = modops.toolkit_sibling("font_coverage")
ap = modops.toolkit_sibling("autopilot")
ROOT = Path(__file__).resolve().parents[1]
RAW_POLICY, SHIPPED = autonomy.load_policy(ROOT / autonomy.POLICY_PATH)
NO_ROWS = copy.deepcopy(SHIPPED)   # the committed policy as it would be without the font key (the main library's row was committed with the G4FA owner-rule edit)
NO_ROWS["acquisition"].pop("font_swf_allowlist")
AMENDMENT = ROOT / autonomy.AMENDMENT_PATH
FONT_ITEM = "**Font-library SWF files for personal-use localization**"
OWNER = "owner-supplied"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------- synthetic SWF files
FRAME = bytes([0x78, 0, 0x05, 0x5F, 0, 0, 0x0F, 0xA0, 0, 0, 0x18, 1, 0])   # RECT (nbits 15: 9 bytes), frame rate, frame count: 13 bytes


def tag(code, body=b"", long_form=None):
    long_form = len(body) >= 63 if long_form is None else long_form
    if long_form:
        return struct.pack("<HI", code << 6 | 63, len(body)) + body
    assert len(body) < 63
    return struct.pack("<H", code << 6 | len(body)) + body


def swf(tags, compressed=True, version=9, declared_delta=0):
    body = FRAME + b"".join(tags)
    head = struct.pack("<I", 8 + len(body) + declared_delta)
    return (b"CWS" if compressed else b"FWS") + bytes([version]) + head + (zlib.compress(body) if compressed else body)


GENERAL = [tag(69, b"\x10\0\0\0"), tag(77, b"<x/>"), tag(9, b"\1\2\3"), tag(88, b"name\0"), tag(75, b"font-three-body"), tag(74, b"c" * 12),
           tag(26, b"\x06\0\0\0\0\0"), tag(1), tag(56, b"\0\0"), tag(0)]


def library(tags=None):
    return swf(list(tags) if tags is not None else list(GENERAL))


def swf_body(tags, tail=b"", compressed=True):
    """A file whose tag bytes are `tags` followed by raw `tail` bytes (no End tag added), for the truncation cases."""
    body = FRAME + b"".join(tags) + tail
    return (b"CWS" if compressed else b"FWS") + bytes([9]) + struct.pack("<I", 8 + len(body)) + (zlib.compress(body) if compressed else body)


def tagged(*, replace=None, insert=None):
    """GENERAL with one tag replaced (index -> tag) or inserted (index -> tag), as a file."""
    items = list(GENERAL)
    for i, t in (replace or {}).items():
        items[i] = t
    for i, t in sorted((insert or {}).items(), reverse=True):
        items.insert(i, t)
    return swf(items)


# the member-1-like layout: 16 tags, six pinned positions (a test-only pin table is patched into the code table)
DOABC, SYMBOLS = b"abc-bytecode-" + b"x" * 929, b"symbols" + b"y" * 59
STUB = [tag(69, b"\x19\0\0\0"), tag(77, b"<x/>"), tag(65, b"\xe8\x03\x3c\0"), tag(9, b"\1\2\3"), tag(41, b"p" * 26), tag(43, b"FontLibrary\0"),
        tag(75, b"font-a"), tag(88, b"A\0"), tag(75, b"font-b"), tag(88, b"B\0"), tag(82, DOABC), tag(76, SYMBOLS), tag(1), tag(56, b"\0\0"), tag(56, b"\0\0"), tag(0)]
TEXT = [tag(69, b"\x10\0\0\0"), tag(77, b"<x/>"), tag(9, b"\1\2\3"), tag(88, b"N\0"), tag(75, b"font-c"), tag(74, b"c" * 12), tag(37, b"e" * 70),
        tag(26, b"\x06\0\0\0\0\0"), tag(1), tag(56, b"\0\0"), tag(56, b"\0\0"), tag(0)]


def walk(raw):
    """(header bytes, [(code, length, long_form, body)]) of a synthetic file, for building a test pin."""
    body = zlib.decompress(raw[8:]) if raw[:3] == b"CWS" else raw[8:]
    out, pos = [], 13
    while pos < len(body):
        head = struct.unpack_from("<H", body, pos)[0]
        pos += 2
        code, length, lf = head >> 6, head & 63, (head & 63) == 63
        if lf:
            length = struct.unpack_from("<I", body, pos)[0]
            pos += 4
        out.append((code, length, lf, body[pos:pos + length]))
        pos += length
    return raw[:8] + body[:13], out


def make_pin(raw, indexes):
    header, tags = walk(raw)
    return {"sha256": sha(raw), "header_sha256": sha(header), "tags_total": len(tags),
            "pinned_tags": [{"index": i, "code": tags[i][0], "length": tags[i][1], "long_form": tags[i][2], "sha256": sha(tags[i][3])} for i in indexes]}


def retarget(raw, pin):
    """The pin with the whole-file hash AND the header hash re-derived for `raw` (the header hash covers the declared length): what is left to refuse the file is its tag rows."""
    header, _ = walk(raw)
    return dict(pin, sha256=sha(raw), header_sha256=sha(header))


PIN_STUB_INDEXES = (0, 2, 4, 5, 10, 11)
PIN_TEXT_INDEXES = (6,)


def config_for(*names):
    return ("\n".join('fontlib "Interface\\%s"' % name for name in names) + '\nmap "$EverywhereFont" = "A" Normal\n').encode("utf-8")


# ---------------------------------------------------------------- policy builders
def local_row(members, config, *, ident="test-library", label="Test library", folder=None):
    row = {"kind": "local", "id": ident, "label": label, "entries": ["owner_archive"],
           "fontconfig": {"path": "Interface/fontconfig.txt", "sha256": sha(config)}, "members": members}
    if folder is not None:
        row["folder"] = folder
    return row


def nexus_row(members, config, mod_id=118230, file_id=497638):
    return {"kind": "nexus", "mod_id": mod_id, "file_id": file_id, "fontconfig": {"path": "Interface/fontconfig.txt", "sha256": sha(config)}, "members": members}


def policy_with(rows):
    policy = copy.deepcopy(SHIPPED)
    policy["acquisition"]["font_swf_allowlist"] = rows
    return policy


def validate(policy):
    autonomy._validate_policy(copy.deepcopy(policy))


class Plain(unittest.TestCase):
    def refused(self, rows, label=""):
        with self.assertRaises(ValueError, msg=label):
            validate(policy_with(rows))


# ---------------------------------------------------------------- T38: the policy key
class PolicyTests(Plain):
    LIB = library()
    CONFIG = config_for("Lib A.swf")

    def row(self, **over):
        row = local_row({"Interface/Lib A.swf": sha(self.LIB)}, self.CONFIG)
        row.update(over)
        return row

    def test_t38_absent_is_empty_and_the_accepted_rows(self):
        validate(copy.deepcopy(SHIPPED))
        validate(copy.deepcopy(NO_ROWS))   # the key is optional: absent means no rows
        self.assertEqual(autonomy.font_rows(NO_ROWS), [])
        self.assertEqual([row["id"] for row in autonomy.font_rows(SHIPPED)], ["cht-university-base"])
        validate(policy_with([]))
        validate(policy_with([self.row()]))
        validate(policy_with([self.row(folder="CHT - Base Game and Official Content")]))
        validate(policy_with([nexus_row({"Interface/Lib A.swf": sha(self.LIB)}, self.CONFIG), nexus_row({}, self.CONFIG, 161073, 1)]))
        two = [self.row(), self.row(id="second-library", members={"Interface/Lib B.swf": sha(b"b")})]
        validate(policy_with(two))   # the same fontconfig.txt path in two rows is allowed (L1F1)
        validate(policy_with([self.row(members={"Interface/" + "a" * 100 + "/" + "b" * 85 + ".swf": sha(b"a")})]))   # exactly 200 characters
        validate(policy_with([self.row(members={"Interface/DX_Futura Condensed & WenQuanYi Micro Hei (Incl Bold).swf": sha(b"x"), "Interface/a (b), c.swf": sha(b"y")})]))

    def test_t38_refusals(self):
        good = self.row()
        cases = {
            "unknown kind": dict(good, kind="remote"), "extra field": dict(good, extra=1), "missing label": {k: v for k, v in good.items() if k != "label"},
            "no fontconfig": {k: v for k, v in good.items() if k != "fontconfig"}, "bad hash": self.row(members={"Interface/Lib A.swf": "XYZ"}),
            "upper hash": self.row(members={"Interface/Lib A.swf": sha(self.LIB).upper()}),
            "dotdot": self.row(members={"Interface/../x.swf": sha(b"a")}), "backslash": self.row(members={"Interface\\x.swf": sha(b"a")}),
            "device name": self.row(members={"Interface/con.swf": sha(b"a")}), "trailing dot": self.row(members={"Interface/x.swf.": sha(b"a")}),
            "trailing space": self.row(members={"Interface/dir /x.swf": sha(b"a")}), "outside Interface": self.row(members={"Data/x.swf": sha(b"a")}),
            "not swf": self.row(members={"Interface/x.gfx": sha(b"a")}), "reserved char": self.row(members={"Interface/x<y.swf": sha(b"a")}),
            "too long": self.row(members={"Interface/" + "a" * 195 + ".swf": sha(b"a")}),
            "control char": self.row(members={"Interface/a\x01b.swf": sha(b"a")}), "no members": self.row(members={}),
            "nine members": self.row(members={"Interface/m%d.swf" % i: sha(bytes([i])) for i in range(9)}),
            "entries empty": self.row(entries=[]), "entries unknown": self.row(entries=["nexus"]), "entries two": self.row(entries=["owner_archive", "owner_archive"]),
            "id upper": self.row(id="Test-Library"), "id short": self.row(id="ab"), "id leading dash": self.row(id="-abc"),
            "label long": self.row(label="x" * 81), "label control": self.row(label="a\nb"), "label empty": self.row(label=""),
            "fontconfig not txt": self.row(fontconfig={"path": "Interface/fontconfig.ini", "sha256": sha(b"a")}),
            "fontconfig outside": self.row(fontconfig={"path": "fontconfig.txt", "sha256": sha(b"a")}),
            "fontconfig extra": self.row(fontconfig={"path": "Interface/fontconfig.txt", "sha256": sha(b"a"), "x": 1}),
            "pin on a nexus row": None,
        }
        for label, row in cases.items():
            if row is None:
                continue
            with self.subTest(label):
                self.refused([row], label)
        for label, rows in {
            "casefold duplicate": [self.row(members={"Interface/A.swf": sha(b"a"), "Interface/a.swf": sha(b"a")})],
            "path in two rows": [self.row(), self.row(id="second-library")],
            "two rows one id": [self.row(), self.row(members={"Interface/Other.swf": sha(b"o")})],
            "duplicate nexus pair": [nexus_row({}, self.CONFIG), nexus_row({}, self.CONFIG)],
            "seventeen rows": [self.row(id="row-%02d" % i, members={"Interface/m%02d.swf" % i: sha(bytes([i]))}) for i in range(17)],
            "thirty three swf": [self.row(id="row-%d" % r, members={"Interface/r%dm%d.swf" % (r, i): sha(bytes([r, i])) for i in range(8)}) for r in range(4)]
                                + [self.row(id="row-extra", members={"Interface/extra.swf": sha(b"e")})],
            "base game movie": [self.row(members={"Interface/fonts_en.swf": sha(b"a")})],
            "base game start menu": [self.row(members={"Interface/startmenu.swf": sha(b"a")})],
            "base game name in another case": [self.row(members={"Interface/StartMenu.SWF": sha(b"a")})],
            "base game racesex menu": [self.row(members={"Interface/racesex_menu.swf": sha(b"a")})],
            "base game component in a folder": [self.row(members={"Interface/Inventory Components/BottomBar.swf": sha(b"a")})],
            "215 characters in short segments": [self.row(members={"Interface/" + "a" * 100 + "/" + "b" * 100 + ".swf": sha(b"a")})],
            "not a list": "rows",
        }.items():
            with self.subTest(label):
                self.refused(rows, label)
        bad = policy_with([self.row()])
        bad["acquisition"]["data_extensions"].append("swf")
        with self.assertRaises(ValueError):
            validate(bad)   # swf stays refused in data_extensions (G4a, T33)

    def test_t38_the_font_policy_key_is_closed_to_unknown_acquisition_keys(self):
        policy = policy_with([self.row()])
        policy["acquisition"]["extra"] = []
        with self.assertRaises(ValueError):
            validate(policy)

    def test_t58_pin_objects_are_accepted_only_as_the_code_table_says(self):
        stub, text = swf(STUB), swf(TEXT)
        table = {sha(stub): make_pin(stub, PIN_STUB_INDEXES), sha(text): make_pin(text, PIN_TEXT_INDEXES)}
        config = config_for("Stub.swf", "Text.swf")
        members = {"Interface/Stub.swf": table[sha(stub)], "Interface/Text.swf": table[sha(text)]}
        with mock.patch.dict(fonts.FONT_PINNED_EXCEPTIONS, table):
            validate(policy_with([local_row(members, config)]))
            validate(policy_with([local_row({"Interface/Stub.swf": sha(stub)}, config)]))   # the string form stays accepted
            refusals = {
                "nexus row": [nexus_row({"Interface/Stub.swf": table[sha(stub)]}, config)],
                "other file hash": [local_row({"Interface/Stub.swf": dict(table[sha(stub)], sha256=sha(b"other"))}, config)],
                "changed tag hash": [local_row({"Interface/Stub.swf": json.loads(json.dumps(table[sha(stub)]) .replace(table[sha(stub)]["pinned_tags"][0]["sha256"], "0" * 64))}, config)],
                "extra tag": [local_row({"Interface/Stub.swf": dict(table[sha(stub)], pinned_tags=table[sha(stub)]["pinned_tags"] + [dict(table[sha(stub)]["pinned_tags"][0], index=12)])}, config)],
                "extra field": [local_row({"Interface/Stub.swf": dict(table[sha(stub)], extra=1)}, config)],
                "missing field": [local_row({"Interface/Stub.swf": {k: v for k, v in table[sha(stub)].items() if k != "tags_total"}}, config)],
                "unsorted": [local_row({"Interface/Stub.swf": dict(table[sha(stub)], pinned_tags=list(reversed(table[sha(stub)]["pinned_tags"])))}, config)],
                "index past total": [local_row({"Interface/Stub.swf": dict(table[sha(stub)], tags_total=5)}, config)],
                "no pinned tags": [local_row({"Interface/Stub.swf": dict(table[sha(stub)], pinned_tags=[])}, config)],
                "bad header hash": [local_row({"Interface/Stub.swf": dict(table[sha(stub)], header_sha256="g" * 64)}, config)],
            }
            for label, rows in refusals.items():
                with self.subTest(label):
                    self.refused(rows, label)
            nine = dict(table[sha(stub)], pinned_tags=[dict(table[sha(stub)]["pinned_tags"][0], index=i) for i in range(9)], tags_total=20)
            with self.subTest("nine pinned tags"):
                self.refused([local_row({"Interface/Stub.swf": nine}, config)])
        # without the table entry the same well-formed object is a policy error: a row cannot add an exception
        self.refused([local_row(members, config)], "not in the code table")


# ---------------------------------------------------------------- T39, T42, T63: the byte proof
class ProofTests(unittest.TestCase):
    def refused(self, raw, reason=None, pin=None):
        with self.assertRaises(fonts.FontError) as caught:
            fonts.font_swf_proof(raw, pin)
        if reason is not None:
            self.assertEqual(caught.exception.code, "FONT_PROOF:" + reason)

    def test_t39_accepts_fws_and_cws_of_the_general_list(self):
        for compressed in (False, True):
            raw = swf(GENERAL, compressed=compressed)
            record = fonts.font_swf_proof(raw)
            self.assertEqual((record["sha256"], record["tags_total"], record["font_tags"], record["pinned_tags_used"]), (sha(raw), 10, 1, []))
        for version in (1, 50):
            fonts.font_swf_proof(swf(GENERAL, version=version))

    def test_t39_container_refusals(self):
        good = swf(GENERAL)
        cases = {"ZWS": (b"ZWS" + good[3:], "SIGNATURE"), "GFX": (b"GFX" + good[3:], "SIGNATURE"), "CFX": (b"CFX" + good[3:], "SIGNATURE"), "unknown": (b"XXX" + good[3:], "SIGNATURE"),
                 "version 0": (good[:3] + b"\0" + good[4:], "VERSION"), "version 51": (good[:3] + b"\x33" + good[4:], "VERSION"),
                 "short": (good[:5], "HEADER"), "truncated zlib": (good[:-6], "INFLATE"), "trailing zlib bytes": (good + b"\0", "INFLATE"),
                 "declared too small": (swf(GENERAL, declared_delta=-1), "LIMIT"), "declared too large": (swf(GENERAL, declared_delta=1), "LENGTH"),
                 "plain declared wrong": (swf(GENERAL, compressed=False, declared_delta=1), "LENGTH"),
                 "plain trailing": (swf(GENERAL, compressed=False) + b"\0", "LENGTH")}
        for label, (raw, reason) in cases.items():
            with self.subTest(label):
                self.refused(raw, reason)
        self.refused(b"x" * ((32 << 20) + 1), "LIMIT")

    def test_t39_tag_structure_refusals(self):
        body = lambda tags: swf(tags)
        cases = {
            "trailing after End": (swf(GENERAL + [tag(1)]), "TRAILING"), "no End": (swf(GENERAL[:-1]), "END"), "no font": (swf([tag(9, b"abc"), tag(0)]), "NO_FONT"),
            "tag past body": (swf(GENERAL[:-1] + [struct.pack("<HI", 75 << 6 | 63, 999) + b"x", tag(0)]), "TRUNCATED"),
            "short header past body": (swf_body(GENERAL[:-1], b"\x01"), "TRUNCATED"),
            "long header past body": (swf_body(GENERAL[:-1], struct.pack("<H", 75 << 6 | 63) + b"\x01\x00"), "TRUNCATED"),
            "End with a body": (swf(GENERAL[:-1] + [tag(0, b"x")]), "TAG_NOT_ALLOWED"),
            "4097 tags": (swf([tag(75, b"f")] + [tag(1)] * 4094 + [tag(0)]), None),
            "FileAttributes AS3": (tagged(replace={0: tag(69, b"\x08\0\0\0")}), "TAG_NOT_ALLOWED"), "FileAttributes network": (tagged(replace={0: tag(69, b"\x01\0\0\0")}), "TAG_NOT_ALLOWED"),
            "FileAttributes 0x19": (tagged(replace={0: tag(69, b"\x19\0\0\0")}), "TAG_NOT_ALLOWED"), "FileAttributes odd length": (tagged(replace={0: tag(69, b"\x10\0\0")}), "TAG_NOT_ALLOWED"),
            "PlaceObject2 clip actions": (tagged(replace={6: tag(26, b"\x80\0\0\0\0\0")}), "TAG_NOT_ALLOWED"),
        }
        for label, (raw, reason) in cases.items():
            if label == "4097 tags":
                continue
            with self.subTest(label):
                self.refused(raw, reason)
        many = swf([tag(75, b"f")] + [tag(1)] * 4094 + [tag(0)])   # exactly 4096 tags
        fonts.font_swf_proof(many)
        self.refused(swf([tag(75, b"f")] + [tag(1)] * 4095 + [tag(0)]), "LIMIT")

    def test_t39_every_non_listed_tag_code_is_refused(self):
        for code in (12, 59, 82, 72, 76, 39, 4, 70, 7, 34, 57, 71, 87, 58, 64, 1001, 1002, 13, 37, 41, 43, 65, 62, 10, 2, 3, 100, 600):
            with self.subTest(code=code):
                self.refused(tagged(insert={4: tag(code, b"abc")}), "TAG_NOT_ALLOWED")

    def test_t42_observed_fact_fixtures(self):
        fonts.font_swf_proof(tagged(replace={6: tag(26, b"\x06\0\0\0\0\0")}))   # PlaceObject2 flag byte 0x06 and a CSMTextSettings of 12 bytes pass the general list
        for label, raw in {"DoABC": tagged(insert={3: tag(82, b"abc")}), "SymbolClass": tagged(insert={3: tag(76, b"\1\0\0\0\0")}),
                           "DefineEditText HTML img": tagged(insert={3: tag(37, b"<img src=x>")}), "DefineEditText a href": tagged(insert={3: tag(37, b"<a href=x>")}),
                           "DefineEditText asfunction": tagged(insert={3: tag(37, b"asfunction:x")}), "DefineEditText named variable": tagged(insert={3: tag(37, b"var\0")}),
                           "FileAttributes 0x19": tagged(replace={0: tag(69, b"\x19\0\0\0")}), "FileAttributes 0x08": tagged(replace={0: tag(69, b"\x08\0\0\0")}),
                           "FileAttributes 0x01": tagged(replace={0: tag(69, b"\x01\0\0\0")})}.items():
            with self.subTest(label):
                self.refused(raw, "TAG_NOT_ALLOWED")

    def test_t63_limits_at_their_boundaries(self):
        limit = fonts.FONT_SWF_BODY_LIMIT
        # a CWS whose inflated body is exactly 64 MiB: FRAME, a font tag, two Metadata tags (each below the 48 MiB tag limit) and End
        free = limit - len(FRAME) - len(tag(75, b"f")) - 2 - 12
        first = free // 2
        inner = b"".join([tag(75, b"f"), tag(77, b"\0" * first, True), tag(77, b"\0" * (free - first), True), tag(0)])
        raw = b"CWS" + bytes([9]) + struct.pack("<I", 8 + len(FRAME) + len(inner)) + zlib.compress(FRAME + inner)
        self.assertEqual(len(FRAME + inner), limit)
        record = fonts.font_swf_proof(raw)
        self.assertEqual(record["body_bytes"], limit)
        over = b"CWS" + bytes([9]) + struct.pack("<I", 8 + len(FRAME) + len(inner) + 1) + zlib.compress(FRAME + inner + b"\0")
        self.refused(over, "LIMIT")
        # a plain file of exactly 32 MiB passes the input bound, one byte more does not
        filler = (32 << 20) - 8 - len(FRAME) - len(tag(75, b"f")) - 2 - 6
        plain_body = FRAME + b"".join([tag(75, b"f"), tag(77, os.urandom(filler), True), tag(0)])
        plain = b"FWS" + bytes([9]) + struct.pack("<I", 8 + len(plain_body)) + plain_body
        self.assertEqual(len(plain), 32 << 20)
        fonts.font_swf_proof(plain)
        self.refused(plain + b"\0", "LIMIT")
        # one tag of 48 MiB + 1
        big = swf([tag(75, b"f"), tag(77, b"\0" * ((48 << 20) + 1), True), tag(0)])
        self.refused(big, "LIMIT")


# ---------------------------------------------------------------- T53 to T57: the pinned tags
class PinnedTests(unittest.TestCase):
    def setUp(self):
        self.stub, self.text = swf(STUB), swf(TEXT)
        self.pin_stub, self.pin_text = make_pin(self.stub, PIN_STUB_INDEXES), make_pin(self.text, PIN_TEXT_INDEXES)

    def refused(self, raw, pin, reason=None):
        with self.assertRaises(fonts.FontError) as caught:
            fonts.font_swf_proof(raw, pin)
        if reason is not None:
            self.assertEqual(caught.exception.code, "FONT_PROOF:" + reason)

    def test_t53_the_member_one_layout_and_the_text_layout_pass_with_their_pins(self):
        record = fonts.font_swf_proof(self.stub, self.pin_stub)
        self.assertEqual([t["index"] for t in record["pinned_tags_used"]], list(PIN_STUB_INDEXES))
        self.assertEqual((record["tags_total"], record["font_tags"]), (16, 2))
        record = fonts.font_swf_proof(self.text, self.pin_text)
        self.assertEqual([t["index"] for t in record["pinned_tags_used"]], [6])
        self.refused(self.stub, None, "TAG_NOT_ALLOWED")   # without the pin the same bytes fail (T57 in part)
        self.refused(self.text, None, "TAG_NOT_ALLOWED")

    def test_t54_a_changed_pinned_byte_length_or_value_is_refused_even_when_the_file_hash_is_edited(self):
        def change(tags, index, body):
            tags = list(tags)
            code = struct.unpack("<H", tags[index][:2])[0] >> 6
            tags[index] = tag(code, body)
            return tags
        cases = {"DoABC byte": change(STUB, 10, DOABC[:-1] + b"Z"), "DoABC length": change(STUB, 10, DOABC + b"x"), "SymbolClass byte": change(STUB, 11, SYMBOLS[:-1] + b"Z"),
                 "FileAttributes 0x18": change(STUB, 0, b"\x18\0\0\0"), "FileAttributes 0x11": change(STUB, 0, b"\x11\0\0\0"), "FileAttributes 0x09": change(STUB, 0, b"\x09\0\0\0")}
        for label, tags in cases.items():
            raw = swf(tags)
            with self.subTest(label):
                self.refused(raw, self.pin_stub, "FILE_HASH")
                edited = retarget(raw, self.pin_stub)   # the policy row's whole-file hash edited to match: the tag rows still decide
                self.refused(raw, edited, "PIN_MISMATCH")
        raw = swf(list(TEXT[:6]) + [tag(37, b"f" * 70)] + list(TEXT[7:]))
        self.refused(raw, retarget(raw, self.pin_text), "PIN_MISMATCH")

    def test_t54b_each_compared_field_decides_on_its_own(self):
        code_only = list(STUB)
        code_only[2] = tag(9, b"\xe8\x03\x3c\0")   # the ScriptLimits body under another code that the general list admits
        raw = swf(code_only)
        self.refused(raw, retarget(raw, self.pin_stub), "PIN_MISMATCH")
        form_only = list(STUB)
        form_only[0] = struct.pack("<HI", 69 << 6 | 63, 4) + b"\x19\0\0\0"   # the same FileAttributes body in the long header form
        raw = swf(form_only)
        self.refused(raw, retarget(raw, self.pin_stub), "PIN_MISMATCH")
        total_only = swf(STUB[:15] + [tag(1)] + STUB[15:])   # one more ShowFrame before End: every pinned position is unchanged, only the count differs
        self.refused(total_only, retarget(total_only, self.pin_stub), "PIN_MISMATCH")
        past = dict(retarget(self.stub, self.pin_stub), pinned_tags=self.pin_stub["pinned_tags"] + [dict(self.pin_stub["pinned_tags"][0], index=16)])
        self.refused(self.stub, past, "PIN_MISMATCH")   # a pinned index past the last tag

    def test_t55_the_general_list_still_applies_to_every_unpinned_tag_of_a_pinned_file(self):
        for label, code in (("second DoABC", 82), ("extra SymbolClass", 76), ("DoAction", 12), ("ProductInfo", 41), ("FrameLabel", 43), ("ScriptLimits", 65), ("DefineEditText", 37)):
            raw = swf(STUB[:12] + [tag(code, b"unpinned-body-" + bytes([code]))] + STUB[12:])
            with self.subTest(label):
                self.refused(raw, dict(retarget(raw, self.pin_stub), tags_total=17), "TAG_NOT_ALLOWED")

    def test_t55_extra_script_or_text_tags_at_unpinned_positions_and_duplicated_bodies(self):
        for label, code, body in (("second DoABC", 82, b"abc"), ("extra SymbolClass", 76, b"s"), ("DoAction", 12, b"\0"), ("ProductInfo", 41, b"p" * 26),
                                  ("FrameLabel", 43, b"L\0"), ("ScriptLimits", 65, b"\xe8\x03\x3c\0"), ("DefineEditText", 37, b"t")):
            raw = swf(STUB[:12] + [tag(code, body)] + STUB[12:])
            with self.subTest(label):
                self.refused(raw, retarget(raw, self.pin_stub))
        # a pinned body duplicated at another index (a same-code tag with the pinned body, moved to an unpinned slot) is refused
        dup = swf(STUB[:12] + [tag(82, DOABC)] + STUB[12:])
        self.refused(dup, retarget(dup, self.pin_stub))
        # the same body under a code the general list admits: only the duplicate rule can refuse it (the tag count of the pin is edited to match)
        same = swf(STUB[:12] + [tag(77, b"\x19\0\0\0")] + STUB[12:])
        self.refused(same, dict(retarget(same, self.pin_stub), tags_total=17), "PIN_MISMATCH")

    def test_t56_moved_tags_and_a_changed_header_are_refused_with_the_file_pin_edited(self):
        swapped = list(STUB)
        swapped[10], swapped[11] = swapped[11], swapped[10]
        shifted = swf(STUB[:10] + [STUB[11], STUB[10]] + STUB[12:])
        for label, raw in {"swapped": swf(swapped), "shifted": shifted, "tag removed": swf(STUB[:1] + STUB[2:]), "tag added": swf(STUB[:12] + [tag(1)] + STUB[12:])}.items():
            with self.subTest(label):
                self.refused(raw, retarget(raw, self.pin_stub))
        for label, mutate in {"version": lambda r: r[:3] + b"\x0a" + r[4:]}.items():
            raw = mutate(self.stub)
            with self.subTest(label):
                self.refused(raw, dict(self.pin_stub, sha256=sha(raw)), "PIN_MISMATCH")
        body = FRAME + b"".join(STUB)
        for label, frame in {"frame size": FRAME[:1] + b"\x01" + FRAME[2:], "frame rate": FRAME[:9] + b"\x01\x18" + FRAME[11:], "frame count": FRAME[:11] + b"\x02\x00"}.items():
            changed = b"CWS" + bytes([9]) + struct.pack("<I", 8 + len(body)) + zlib.compress(frame + b"".join(STUB))
            with self.subTest(label):
                self.refused(changed, dict(self.pin_stub, sha256=sha(changed)), "PIN_MISMATCH")
        # long form switched for a short tag
        longer = list(STUB)
        longer[0] = struct.pack("<HI", 69 << 6 | 63, 4) + b"\x19\0\0\0"
        raw = swf(longer)
        self.refused(raw, retarget(raw, self.pin_stub), "PIN_MISMATCH")

    def test_t57_the_stub_in_an_unpinned_place_is_refused(self):
        other = swf(GENERAL[:5] + [tag(82, DOABC), tag(76, SYMBOLS)] + GENERAL[5:])
        self.refused(other, None, "TAG_NOT_ALLOWED")
        self.refused(other, self.pin_text)   # a pin of another file never lifts this one
        self.refused(self.stub, self.pin_text)
        self.refused(self.text, self.pin_stub)


# ---------------------------------------------------------------- T40, T40b, T43, T43b: the supply gate and the facts
class SupplyTests(_supply.Fixture):
    CONFIG = config_for("Lib A.swf", "Lib B.swf")
    A, B = library(), library(tags=GENERAL[:4] + [tag(75, b"another-font")] + GENERAL[5:])

    def setUp(self):
        super().setUp()
        self.row_policy = local_row({"Interface/Lib A.swf": sha(self.A), "Interface/Lib B.swf": sha(self.B)}, self.CONFIG)
        self.policy = policy_with([self.row_policy])
        self.font = {"rows": [self.row_policy]}
        self.owner = source_row(OWNER)
        self.owner["source"]["community"] = OWNER

    def members(self, prefix="", **over):
        members = {prefix + "Interface/Lib A.swf": self.A, prefix + "Interface/Lib B.swf": self.B, prefix + "Interface/fontconfig.txt": self.CONFIG}
        members.update(over)
        return {k: v for k, v in members.items() if v is not None}

    def lifted(self, members=None, **kwargs):
        self.archive(members or self.members())
        return self.inspect(row=kwargs.pop("row", self.owner), font=kwargs.pop("font", self.font), **kwargs)

    def test_launch_admission_still_requires_exact_archive_bytes(self):
        """Synthetic acceptance through the real supply gate; only the launch row pin is fixture-specific."""
        self.policy["rights"]["personal_use_translation"] = True
        self.policy["code_paths"]["localization_admission"] = True
        raw = autonomy._canonical(self.policy)
        snapshot = {"amendment_bound": True, "amendment_section_sha256": SHIPPED["owner_amendment"]["sha256"],
                    "policy_sha256": sha(raw), "code_paths": {
                        "localization_admission": {"configured": True, "honoured": True, "reason": "ENABLED"}}}
        with mock.patch.object(autonomy, "FONT_LAUNCH_ROW_SHA256", sha(autonomy._canonical(self.row_policy))):
            admitted = autonomy.font_gate_open(snapshot, raw, self.policy, launch=True, launch_trial=True)
            context = supply.font_context(self.policy, admitted)
            self.assertEqual(self.lifted(font=context)["verdict"], "PASS")
            for label, members in (
                    ("changed bytes", self.members(**{"Interface/Lib A.swf": self.A + b"x"})),
                    ("another valid font", self.members(**{"Interface/Lib A.swf": self.B})),
                    ("repacked extra font", self.members(**{"Interface/Other.swf": self.A}))):
                with self.subTest(label=label):
                    result = self.lifted(members, font=context)
                    self.assertEqual(result["verdict"], "EXCLUDE")
                    self.assertIn("CODE_CONTENT", result["reasons"])

    def test_t40_an_owner_supplied_archive_that_equals_the_row_is_lifted(self):
        out = self.lifted()
        self.assertEqual((out["verdict"], out["reasons"], out["extensions"]["swf"]), ("PASS", [], 2))
        record = out["font_swf"]
        self.assertEqual((record["row"], record["kind"], record["basis"]), ("test-library", "local", "OWNER_SUPPLIED"))
        self.assertEqual(record["fontconfig"], self.row_policy["fontconfig"])
        self.assertEqual({m["path"]: m["sha256"] for m in record["members"]}, {"Interface/Lib A.swf": sha(self.A), "Interface/Lib B.swf": sha(self.B)})
        self.assertEqual([m["pinned_tags"] for m in record["members"]], [[], []])

    def test_t40_every_other_archive_keeps_code_content(self):
        cases = {
            "changed byte": self.members(**{"Interface/Lib A.swf": self.A + b"x"}),
            "extra swf": self.members(**{"Interface/Extra.swf": library()}),
            "a gfx": self.members(**{"Interface/Lib C.gfx": b"GFX-bytes"}),
            "unlisted path": self.members(**{"Interface/Lib A.swf": None, "Interface/Lib Z.swf": self.A}),
            "missing member": self.members(**{"Interface/Lib B.swf": None}),
            "fontconfig missing": self.members(**{"Interface/fontconfig.txt": None}),
            "fontconfig one byte different": self.members(**{"Interface/fontconfig.txt": self.CONFIG + b" "}),
            "swf not loaded by the fontconfig": self.members(**{"Interface/fontconfig.txt": config_for("Lib A.swf")}),
            "not a swf at all": self.members(**{"Interface/Lib A.swf": b"MZ" + b"\0" * 20}),
        }
        for label, members in cases.items():
            with self.subTest(label):
                self.archive(members)
                out = self.inspect(row=self.owner, font=self.font)
                self.assertEqual(out["verdict"], "EXCLUDE", label)
                self.assertIn("CODE_CONTENT", out["reasons"])
                self.assertNotIn("font_swf", out)

    def test_t40_the_byte_proof_the_fontconfig_and_the_hash_each_refuse_on_their_own(self):
        bad = library(tags=GENERAL[:4] + [tag(12, b"x")] + GENERAL[4:])   # has a font tag and a DoAction tag
        config = config_for("Bad.swf")
        row = local_row({"Interface/Bad.swf": sha(bad)}, config)
        self.archive({"Interface/Bad.swf": bad, "Interface/fontconfig.txt": config})
        out = self.inspect(row=self.owner, font={"rows": [row]})
        self.assertEqual((out["verdict"], "font_swf" in out), ("EXCLUDE", False), "the listed hash is not enough: the proof refuses the tag")
        unloaded = local_row({"Interface/Lib A.swf": sha(self.A), "Interface/Lib B.swf": sha(self.B)}, config_for("Lib A.swf"))
        self.archive({**self.members(), "Interface/fontconfig.txt": config_for("Lib A.swf")})
        out = self.inspect(row=self.owner, font={"rows": [unloaded]})
        self.assertEqual((out["verdict"], "font_swf" in out), ("EXCLUDE", False), "Lib B.swf is loaded by no pinned fontconfig")
        other = library(tags=GENERAL[:4] + [tag(75, b"a-different-valid-font")] + GENERAL[5:])
        self.archive(self.members(**{"Interface/Lib A.swf": other}))
        out = self.inspect(row=self.owner, font=self.font)
        self.assertEqual((out["verdict"], "font_swf" in out), ("EXCLUDE", False), "a valid library under a listed path is still not the listed one")

    def test_t40_a_bsa_member_with_the_name_of_a_lifted_file_stays_code_content(self):
        inner = synthetic_bsa({"Interface/Lib A.swf": b"data"})
        out = self.lifted(self.members(**{"Interface/Inner.bsa": inner}))
        self.assertEqual(out["verdict"], "EXCLUDE")
        self.assertIn("CODE_CONTENT", out["reasons"])

    def test_t40_t57_a_pinned_member_is_lifted_only_with_the_code_table_pin(self):
        stub, text = swf(STUB), swf(TEXT)
        table = {sha(stub): make_pin(stub, PIN_STUB_INDEXES), sha(text): make_pin(text, PIN_TEXT_INDEXES)}
        config = config_for("Stub.swf", "Text.swf")
        row = local_row({"Interface/Stub.swf": table[sha(stub)], "Interface/Text.swf": table[sha(text)]}, config)
        self.archive({"Interface/Stub.swf": stub, "Interface/Text.swf": text, "Interface/fontconfig.txt": config})
        with mock.patch.dict(fonts.FONT_PINNED_EXCEPTIONS, table):
            out = self.inspect(row=self.owner, font={"rows": [row]})
            self.assertEqual(out["verdict"], "PASS")
            self.assertEqual({m["path"]: [t["index"] for t in m["pinned_tags"]] for m in out["font_swf"]["members"]},
                             {"Interface/Stub.swf": list(PIN_STUB_INDEXES), "Interface/Text.swf": list(PIN_TEXT_INDEXES)})
            string_form = local_row({"Interface/Stub.swf": sha(stub), "Interface/Text.swf": sha(text)}, config)
            self.assertEqual(self.inspect(row=self.owner, font={"rows": [string_form]})["verdict"], "EXCLUDE", "without the pin object the same bytes are code")
        self.assertEqual(self.inspect(row=self.owner, font={"rows": [row]})["verdict"], "EXCLUDE", "a pin object that is not in the code table never lifts")

    def test_t40_the_lift_needs_the_context_the_community_and_a_row(self):
        self.archive(self.members())
        for label, kwargs in {"no context": dict(font=None, row=self.owner), "empty rows": dict(font={"rows": []}, row=self.owner),
                              "github community": dict(font=self.font, row=source_row("github")), "no row": dict(font=self.font, row=None)}.items():
            with self.subTest(label):
                out = self.inspect(**kwargs)
                self.assertEqual((out["verdict"], "CODE_CONTENT" in out["reasons"]), ("EXCLUDE", True))

    def test_t40_a_swf_inside_a_bsa_and_a_casefold_duplicate_stay_refused(self):
        with self.subTest("a swf inside a BSA"):
            out = self.lifted(self.members(**{"Interface/Inner.bsa": synthetic_bsa({"interface/inner.swf": library()})}))
            self.assertEqual(out["verdict"], "EXCLUDE")
            self.assertIn("CODE_CONTENT", out["reasons"])
        with self.subTest("casefold duplicate"):
            members = self.members(**{"interface/lib a.swf": self.A})
            with zipfile.ZipFile(self.path, "w") as z:
                for name, data in members.items():
                    z.writestr(name, data)
            out = self.inspect(row=self.owner, font=self.font)
            self.assertEqual(out["verdict"], "EXCLUDE")

    def test_t40b_wrapped_and_unwrapped_archives_resolve_to_the_same_installed_paths(self):
        for prefix in ("", "CHT - Base Game and Official Content/"):
            with self.subTest(prefix=prefix):
                out = self.lifted(self.members(prefix))
                self.assertEqual(out["verdict"], "PASS")
                self.assertEqual([m["path"] for m in out["font_swf"]["members"]], ["Interface/Lib A.swf", "Interface/Lib B.swf"])
        with self.subTest("two wrappers are not guessed"):
            members = {**self.members("One/"), **self.members("Two/")}
            self.archive(members)
            out = self.inspect(row=self.owner, font=self.font)
            self.assertEqual(out["verdict"], "EXCLUDE")
        with self.subTest("a fomod archive is never lifted"):
            out = self.lifted(self.members(**{"fomod/ModuleConfig.xml": b"<config/>"}))
            self.assertEqual(out["verdict"], "EXCLUDE")

    def facts(self, members=None, rebuild=True, **kwargs):
        if rebuild:   # a zip written twice can differ in its member timestamps (2 s resolution), hence in its SHA256: the recompute check reuses the same bytes
            self.archive(members or self.members())
        return supply.archive_facts(self.path, "zip", self.policy, work=self.work, limits=self.limits, row=kwargs.pop("row", self.owner), font=kwargs.pop("font", self.font), **kwargs)

    def test_t41_the_facts_recompute_lifts_the_same_record_and_lists_exactly_the_row(self):
        gate = self.lifted()   # writes the archive once; the facts below read the very same bytes
        facts = self.facts(rebuild=False)
        self.assertEqual(facts["reasons"], [])
        self.assertEqual(facts["inspection"]["font_swf"]["row"], "test-library")
        self.assertEqual(sorted(p for p in facts["installed_paths"] if p.endswith(".swf")), ["interface/lib a.swf", "interface/lib b.swf"])
        self.assertEqual(gate["font_swf"], facts["inspection"]["font_swf"], "the gate and the facts record the same lift evidence")
        self.assertEqual(gate, facts["inspection"])
        self.assertEqual(self.facts(rebuild=False), facts)   # deterministic: the installer-side recompute over the same archive bytes equals the bound facts
        refused = self.facts(font=None)
        self.assertIn("CODE_CONTENT", refused["reasons"])

    def test_t43_provenance_is_owner_supplied_by_hash_only(self):
        record = self.lifted()["font_swf"]
        text = json.dumps(record)
        self.assertEqual(record["basis"], "OWNER_SUPPLIED")
        for forbidden in ("OWNER_PERSONAL_USE", "mod_id", "file_id", "nexus", "permission", "author"):
            self.assertNotIn(forbidden, text)

    def test_t43b_a_nexus_identified_archive_never_matches_a_local_row(self):
        nexus = source_row("nexus")
        out = self.lifted(row=nexus)
        self.assertEqual(out["verdict"], "EXCLUDE")
        self.assertIn("CODE_CONTENT", out["reasons"])
        nexus_policy = nexus_row({"Interface/Lib A.swf": sha(self.A), "Interface/Lib B.swf": sha(self.B)}, self.CONFIG, 42, 73)
        out = self.lifted(font={"rows": [nexus_policy]}, row=nexus)
        self.assertEqual((out["verdict"], out["font_swf"]["row"], out["font_swf"]["basis"]), ("PASS", "nexus:42:73", "NEXUS"))
        self.assertEqual(self.lifted(font={"rows": [nexus_policy]}, row=self.owner)["verdict"], "EXCLUDE")

    def test_t46_font_context_is_none_unless_the_gate_is_open(self):
        self.assertIsNone(supply.font_context(self.policy, False))
        self.assertEqual(supply.font_context(self.policy, True), {"rows": [self.row_policy]})
        self.assertIsNone(supply.font_context(copy.deepcopy(NO_ROWS), True))


# ---------------------------------------------------------------- T41: synthesizer and the receipt check
class SynthTests(unittest.TestCase):
    CONFIG = config_for("Lib A.swf")
    A = library()

    def setUp(self):
        self.row = local_row({"Interface/Lib A.swf": sha(self.A)}, self.CONFIG)
        self.policy = policy_with([self.row])
        self.src = {"community": OWNER, "retrieval": {"route": "manual"}}
        self.record = {"row": "test-library", "kind": "local", "basis": "OWNER_SUPPLIED", "fontconfig": dict(self.row["fontconfig"]),
                       "members": [{"path": "Interface/Lib A.swf", "sha256": sha(self.A), "tags_total": 10, "pinned_tags": []}]}
        self.ins = {"verdict": "PASS", "reasons": [], "members": 2, "extensions": {"swf": 1, "txt": 1}, "bsa": [], "sample": [], "font_swf": self.record}
        self.facts = {"installed_paths": ["interface/fontconfig.txt", "interface/lib a.swf"]}

    def ok(self, ins=None, facts=None, policy=None, src=None):
        return synth._font_lift_ok(ins or self.ins, facts or self.facts, policy or self.policy, src or self.src)

    def test_t41_the_evidence_must_equal_one_row(self):
        self.assertTrue(self.ok())
        mutations = {
            "no record": lambda i, f, p, s: i.pop("font_swf"), "other row id": lambda i, f, p, s: i["font_swf"].update(row="other-library"),
            "member hash": lambda i, f, p, s: i["font_swf"]["members"][0].update(sha256="1" * 64),
            "extra member": lambda i, f, p, s: i["font_swf"]["members"].append(dict(i["font_swf"]["members"][0], path="Interface/Z.swf")),
            "fontconfig hash": lambda i, f, p, s: i["font_swf"]["fontconfig"].update(sha256="2" * 64),
            "basis": lambda i, f, p, s: i["font_swf"].update(basis="NEXUS"), "kind": lambda i, f, p, s: i["font_swf"].update(kind="nexus"),
            "extra installed swf": lambda i, f, p, s: f["installed_paths"].append("interface/other.swf"),
            "renamed installed swf": lambda i, f, p, s: f.update(installed_paths=["interface/fontconfig.txt", "interface/x.swf"]),
            "fontconfig not installed": lambda i, f, p, s: f.update(installed_paths=["interface/lib a.swf"]),
            "extra gfx": lambda i, f, p, s: f["installed_paths"].append("interface/x.gfx"),
            "swf count": lambda i, f, p, s: i["extensions"].update(swf=2, txt=0),
            "other code extension": lambda i, f, p, s: i["extensions"].update(dll=1),
            "github source": lambda i, f, p, s: s.update(community="github"),
            "no personal use": lambda i, f, p, s: p["rights"].pop("personal_use_translation"),
            "localization path off": lambda i, f, p, s: p["code_paths"].update(localization_admission=False),
        }
        for label, mutate in mutations.items():
            ins, facts, policy, src = copy.deepcopy((self.ins, self.facts, self.policy, self.src))
            mutate(ins, facts, policy, src)
            with self.subTest(label):
                self.assertFalse(synth._font_lift_ok(ins, facts, policy, src), label)

    def test_t41_the_pinned_tags_of_the_evidence_must_be_the_rows_own_pin_object(self):
        stub = swf(STUB)
        pin = make_pin(stub, PIN_STUB_INDEXES)
        config = config_for("Stub.swf")
        row = local_row({"Interface/Stub.swf": pin}, config)
        policy = policy_with([row])
        listed = [{k: t[k] for k in ("index", "code", "sha256")} for t in pin["pinned_tags"]]
        record = {"row": "test-library", "kind": "local", "basis": "OWNER_SUPPLIED", "fontconfig": dict(row["fontconfig"]),
                  "members": [{"path": "Interface/Stub.swf", "sha256": sha(stub), "tags_total": 16, "pinned_tags": listed}]}
        ins = {"verdict": "PASS", "reasons": [], "members": 2, "extensions": {"swf": 1, "txt": 1}, "bsa": [], "sample": [], "font_swf": record}
        facts = {"installed_paths": ["interface/fontconfig.txt", "interface/stub.swf"]}
        self.assertTrue(synth._font_lift_ok(ins, facts, policy, self.src))
        for label, changed in {"no pins": [], "one missing": listed[:-1], "other body": [dict(listed[0], sha256="1" * 64)] + listed[1:], "other code": [dict(listed[0], code=9)] + listed[1:]}.items():
            with self.subTest(label):
                other = copy.deepcopy(ins)
                other["font_swf"]["members"][0]["pinned_tags"] = changed
                self.assertFalse(synth._font_lift_ok(other, facts, policy, self.src))

    def test_t41_the_inspection_record_has_a_closed_shape(self):
        archive = {"installed_paths": ["interface/fontconfig.txt", "interface/lib a.swf"]}
        for label, bad in {"extra key": dict(self.record, extra=1), "bad hash": dict(self.record, fontconfig={"path": "Interface/fontconfig.txt", "sha256": "z"})}.items():
            ins = dict(self.ins, font_swf=bad)
            with self.subTest(label), self.assertRaises(synth.SynthError):
                synth.obj(ins, ("verdict", "reasons", "members", "extensions", "bsa", "sample"), ("detail", "font_swf"))
                synth.obj(bad, ("row", "kind", "basis", "fontconfig", "members"))
                synth.obj(bad["fontconfig"], ("path", "sha256"))
                synth.text(bad["fontconfig"]["sha256"], synth.HEX)

    def receipt(self, **mods):
        mod = {"folder": "Lib mod", "inventory": {"files": {"Interface/Lib A.swf": [len(self.A), sha(self.A)], "Interface/fontconfig.txt": [len(self.CONFIG), sha(self.CONFIG)]}, "dirs": ["Interface"]}}
        mod.update(mods)
        return {"mods": [mod], "modlist_priority": [mod["folder"]]}

    def test_t41_t64_the_installed_trial_must_equal_the_row_and_its_fontconfig_must_win(self):
        problem = lambda receipt, rows=None: autonomy.font_receipt_problem(rows if rows is not None else [self.row], receipt)
        self.assertEqual(problem(self.receipt())[0], None)
        self.assertEqual(len(problem(self.receipt())[1]), 2)
        self.assertEqual(problem({"mods": [{"folder": "m", "inventory": {"files": {"Interface/Other.dds": [1, "a" * 64]}, "dirs": ["Interface"]}}], "modlist_priority": ["m"]}), (None, []))
        self.assertEqual(problem({"schema": "stub"}), (None, []))
        files = lambda extra: {"Interface/Lib A.swf": [len(self.A), sha(self.A)], "Interface/fontconfig.txt": [len(self.CONFIG), sha(self.CONFIG)], **extra}
        cases = {
            "unlisted swf": (self.receipt(inventory={"files": files({"Interface/Evil.swf": [3, "b" * 64]}), "dirs": ["Interface"]}), "NO_ROW"),
            "changed swf": (self.receipt(inventory={"files": files({"Interface/Lib A.swf": [3, "c" * 64]}), "dirs": ["Interface"]}), "NO_ROW"),
            "a gfx": (self.receipt(inventory={"files": files({"Interface/X.gfx": [3, "d" * 64]}), "dirs": ["Interface"]}), "GFX_INSTALLED"),
            "fontconfig absent": (self.receipt(inventory={"files": {"Interface/Lib A.swf": [len(self.A), sha(self.A)]}, "dirs": ["Interface"]}), "FONTCONFIG_MISMATCH"),
            "fontconfig differs": (self.receipt(inventory={"files": files({"Interface/fontconfig.txt": [3, "e" * 64]}), "dirs": ["Interface"]}), "FONTCONFIG_MISMATCH"),
            "no row": (self.receipt(), "NO_ROW"),
            "shape": ({"mods": "x", "modlist_priority": []}, "RECEIPT_SHAPE"),
        }
        for label, (receipt, reason) in cases.items():
            with self.subTest(label):
                self.assertEqual(problem(receipt, [] if label == "no row" else None)[0], reason)
        # a second mod with higher priority wins the fontconfig (T64)
        second = {"folder": "Winner", "inventory": {"files": {"Interface/fontconfig.txt": [3, "f" * 64]}, "dirs": ["Interface"]}}
        receipt = self.receipt()
        receipt["mods"].append(second)
        receipt["modlist_priority"] = ["Winner", "Lib mod"]
        self.assertEqual(problem(receipt)[0], "FONTCONFIG_MISMATCH")
        receipt["modlist_priority"] = ["Lib mod", "Winner"]
        self.assertEqual(problem(receipt)[0], None)
        # the same swf provided by two mods is refused
        twin = {"folder": "Twin", "inventory": {"files": {"Interface/Lib A.swf": [len(self.A), sha(self.A)]}, "dirs": ["Interface"]}}
        twice = self.receipt()
        twice["mods"].append(twin)
        twice["modlist_priority"].append("Twin")
        self.assertEqual(problem(twice)[0], "SWF_PROVIDED_TWICE")


# ---------------------------------------------------------------- T45, T46, T47, T60, T61: the gate, the amendment and the consent
class GateTests(unittest.TestCase):
    def setUp(self):
        self.section = "a" * 64
        self.policy = policy_with([local_row({"Interface/x.swf": sha(b"x")}, config_for("x.swf"))])
        self.policy["rights"]["personal_use_translation"] = True
        self.policy["code_paths"]["localization_admission"] = True
        self.raw = autonomy._canonical(self.policy) if hasattr(autonomy, "_canonical") else json.dumps(self.policy).encode()
        self.snapshot = {"amendment_bound": True, "amendment_section_sha256": self.section, "policy_sha256": sha(self.raw),
                         "code_paths": {"localization_admission": {"configured": True, "honoured": True, "reason": "ENABLED"}}}

    def gate(self, section_in_font=True, section_in_personal=True, **over):
        snapshot = dict(self.snapshot, **over.pop("snapshot", {}))
        launch = over.pop("launch", False)
        policy = over.pop("policy", self.policy)
        with mock.patch.object(autonomy, "PERSONAL_USE_AMENDMENT_SHA256", frozenset({self.section}) if section_in_personal else frozenset()), \
                mock.patch.object(autonomy, "FONT_ROUTE_AMENDMENT_SHA256", frozenset({self.section}) if section_in_font else frozenset()):
            return autonomy.font_gate_open(snapshot, over.pop("raw", self.raw), policy, launch=launch)

    def test_t46_font_gate_open_only_when_every_part_holds(self):
        self.assertTrue(self.gate())
        self.assertFalse(self.gate(section_in_font=False), "the G4a section alone never opens the font gate")
        self.assertFalse(self.gate(section_in_personal=False))
        self.assertFalse(self.gate(launch=True), "a launch without a verified dedicated disposable trial stays refused")
        self.assertFalse(self.gate(snapshot={"code_paths": {"localization_admission": {"configured": True, "honoured": False, "reason": "CONSENT_ABSENT"}}}))
        self.assertFalse(self.gate(snapshot={"amendment_bound": False}))
        self.assertFalse(self.gate(raw=self.raw + b" "), "the policy bytes changed after the snapshot")
        no_right = copy.deepcopy(self.policy)
        no_right["rights"].pop("personal_use_translation")
        self.assertFalse(self.gate(policy=no_right))
        self.assertFalse(self.gate(policy=copy.deepcopy(NO_ROWS)), "no rows")
        self.assertFalse(autonomy.font_gate_open(None, b"", {}), "malformed input is False and never raises")

    def test_t46_the_policy_only_half(self):
        with mock.patch.object(autonomy, "PERSONAL_USE_AMENDMENT_SHA256", frozenset({self.section})), mock.patch.object(autonomy, "FONT_ROUTE_AMENDMENT_SHA256", frozenset({self.section})):
            policy = copy.deepcopy(self.policy)
            policy["owner_amendment"]["sha256"] = self.section
            self.assertTrue(autonomy.font_lift_allowed(policy))
            policy["owner_amendment"]["sha256"] = "b" * 64
            self.assertFalse(autonomy.font_lift_allowed(policy))
        self.assertTrue(autonomy.font_lift_allowed(self.policy), "the committed policy binds the pinned font section")
        other = copy.deepcopy(self.policy)
        other["owner_amendment"]["sha256"] = "c" * 64
        self.assertFalse(autonomy.font_lift_allowed(other), "a policy bound to any other section never lifts")

    def test_t46_a_font_set_that_reaches_outside_the_personal_use_set_never_opens(self):
        with mock.patch.object(autonomy, "PERSONAL_USE_AMENDMENT_SHA256", frozenset({self.section})), \
                mock.patch.object(autonomy, "FONT_ROUTE_AMENDMENT_SHA256", frozenset({self.section, "d" * 64})):
            self.assertFalse(autonomy.font_gate_open(self.snapshot, self.raw, self.policy))
            policy = copy.deepcopy(self.policy)
            policy["owner_amendment"]["sha256"] = self.section
            self.assertFalse(autonomy.font_lift_allowed(policy))

    def test_t46_the_policy_only_half_needs_the_right_and_the_code_path(self):
        with mock.patch.object(autonomy, "PERSONAL_USE_AMENDMENT_SHA256", frozenset({self.section})), mock.patch.object(autonomy, "FONT_ROUTE_AMENDMENT_SHA256", frozenset({self.section})):
            policy = copy.deepcopy(self.policy)
            policy["owner_amendment"]["sha256"] = self.section
            self.assertTrue(autonomy.font_lift_allowed(policy))
            no_right = copy.deepcopy(policy)
            no_right["rights"].pop("personal_use_translation")
            self.assertFalse(autonomy.font_lift_allowed(no_right))
            no_path = copy.deepcopy(policy)
            no_path["code_paths"]["localization_admission"] = False
            self.assertFalse(autonomy.font_lift_allowed(no_path))

    def test_t45_the_font_set_is_a_subset_of_the_personal_use_set(self):
        self.assertLessEqual(autonomy.FONT_ROUTE_AMENDMENT_SHA256, autonomy.PERSONAL_USE_AMENDMENT_SHA256)
        with mock.patch.object(autonomy, "PERSONAL_USE_AMENDMENT_SHA256", frozenset({"a" * 64})), mock.patch.object(autonomy, "FONT_ROUTE_AMENDMENT_SHA256", frozenset({"b" * 64})):
            policy = copy.deepcopy(self.policy)
            policy["owner_amendment"]["sha256"] = "b" * 64
            self.assertFalse(autonomy.font_lift_allowed(policy), "a font section that is not also a personal-use section never lifts")

    def test_t47_a_launch_run_and_a_closed_gate_leave_every_swf_code_content(self):
        policy = policy_with([local_row({"Interface/Lib A.swf": sha(library())}, config_for("Lib A.swf"))])
        self.assertIsNone(supply.font_context(policy, self.gate(launch=True)))
        self.assertIsNone(supply.font_context(policy, self.gate(section_in_font=False)))


class AmendmentTests(unittest.TestCase):
    """T45 and T60 against the committed amendment, and the real files together. The amendment holds the font item since the G4FA owner-rule commit (2026-10-20); the code pins its
    section (FONT_ROUTE_AMENDMENT_SHA256), the policy binds that section and carries the main library's row."""

    @classmethod
    def setUpClass(cls):
        cls.text = AMENDMENT.read_bytes().decode("utf-8")
        cls.present = FONT_ITEM in cls.text

    def block(self):
        lines = self.text.split("\n")
        start = next(i for i, line in enumerate(lines) if FONT_ITEM in line)
        end = next(i for i in range(start + 1, len(lines)) if not lines[i].startswith("     ") or lines[i].startswith("  - "))
        return "\n".join(lines[start:end]) + "\n"

    def live_section(self):
        """The section digest by the developer_layer rule (the heading line up to the next `## ` line, every line LF-terminated), from the working-tree file."""
        lines = AMENDMENT.read_bytes().split(b"\n")
        if lines[-1] == b"":
            lines.pop()
        heading = SHIPPED["owner_amendment"]["heading"].encode("utf-8")
        start = [i for i, line in enumerate(lines) if line == heading]
        self.assertEqual(len(start), 1)
        end = next((i for i in range(start[0] + 1, len(lines)) if lines[i].startswith(b"## ")), len(lines))
        return hashlib.sha256(b"".join(line + b"\n" for line in lines[start[0]:end])).hexdigest()

    def test_the_amendment_holds_the_font_item(self):
        self.assertTrue(self.present, "the font item is part of the committed amendment")

    def test_the_font_set_is_the_live_section_and_nothing_else(self):
        self.assertEqual(autonomy.FONT_ROUTE_AMENDMENT_SHA256, frozenset({self.live_section()}))
        self.assertEqual(autonomy.FONT_ROUTE_AMENDMENT_SHA256, frozenset({SHIPPED["owner_amendment"]["sha256"]}))
        self.assertEqual(autonomy.FONT_ROUTE_AMENDMENT_SHA256, frozenset({"aba0976308a31e3cdd83fb02c8fdd1816044626e79e98f17c32e54cd60815016"}))   # OWNER-DECISION-24, font clause bytes unchanged
        self.assertEqual(len(autonomy.PERSONAL_USE_AMENDMENT_SHA256), 4, "the G4a and G4FA sections stay approved beside the current font section")

    def test_t45_the_block_equals_the_reviewed_bytes_and_its_section_digest_is_pinned(self):
        block = self.block().encode("utf-8")
        self.assertEqual((len(block), sha(block)), (autonomy.FONT_CLAUSE_LENGTH, autonomy.FONT_CLAUSE_SHA256))
        self.assertTrue(autonomy.FONT_ROUTE_AMENDMENT_SHA256 <= autonomy.PERSONAL_USE_AMENDMENT_SHA256)
        self.assertIn(SHIPPED["owner_amendment"]["sha256"], autonomy.FONT_ROUTE_AMENDMENT_SHA256)

    def test_t60_the_pinned_exception_table_equals_item_5_of_the_committed_amendment(self):
        block = self.block()
        found, current = {}, None
        for line in block.split("\n"):
            head = re.fullmatch(r" +File ([0-9a-f]{64}):", line)
            if head:
                current = head[1]
                found[current] = []
                continue
            row = re.fullmatch(r" +(\d+) (\d+) (\d+) (short|long) ([0-9a-f]{64})", line)
            if row and current:
                found[current].append({"index": int(row[1]), "code": int(row[2]), "length": int(row[3]), "long_form": row[4] == "long", "sha256": row[5]})
        table = {sha256: entry["pinned_tags"] for sha256, entry in fonts.FONT_PINNED_EXCEPTIONS.items()}
        self.assertEqual(found, table)
        self.assertEqual(sum(len(v) for v in found.values()), 8)

    def test_the_committed_policy_row_is_the_main_librarys_and_passes_the_validator(self):
        rows = autonomy.font_rows(SHIPPED)
        self.assertEqual([row["id"] for row in rows], ["cht-university-base"])
        row = rows[0]
        self.assertEqual((row["kind"], row["entries"], len(row["members"])), ("local", ["owner_archive"], 3))
        self.assertEqual(row["fontconfig"]["sha256"], "e3d17737293034ed25d06dc9249d6496695be5a7d933e9b30eccffa2b32c76fc")
        validate(copy.deepcopy(SHIPPED))   # the real policy, validator included (load_policy ran it too)
        for member in row["members"].values():
            self.assertEqual(member, autonomy.font_pin(member["sha256"]), "each member is the pin object of the code table, field for field")
        self.assertEqual(SHIPPED["localization_font"]["config"], "Interface/fontconfig.txt")
        self.assertEqual(SHIPPED["localization_font"]["aliases"], ["$EverywhereFont", "$DialogueFont", "$ConsoleFont"])

    def test_the_real_policy_and_the_real_amendment_open_the_font_gate(self):
        """The gate, evaluated on the real files: the snapshot is built from the working-tree amendment and policy bytes (the committed-HEAD binding itself is the status() rule,
        which needs a commit), with the localization code path consented."""
        section = self.live_section()
        snapshot = {"amendment_bound": True, "amendment_section_sha256": section, "policy_sha256": sha(RAW_POLICY),
                    "code_paths": {"localization_admission": {"configured": True, "honoured": True, "reason": "ENABLED"}}}
        self.assertTrue(autonomy.personal_use_admitted(snapshot, RAW_POLICY, SHIPPED))
        self.assertTrue(autonomy.font_gate_open(snapshot, RAW_POLICY, SHIPPED))
        self.assertTrue(autonomy.font_lift_allowed(SHIPPED))
        self.assertFalse(autonomy.font_gate_open(snapshot, RAW_POLICY, SHIPPED, launch=True), "a launch without dedicated-trial proof stays refused")
        self.assertTrue(autonomy.font_gate_open(snapshot, RAW_POLICY, SHIPPED, launch=True, launch_trial=True))
        self.assertFalse(autonomy.font_gate_open(dict(snapshot, amendment_section_sha256=ConsentTests.G4A_SECTION), RAW_POLICY, SHIPPED), "the G4a section alone never opens it")
        self.assertFalse(autonomy.font_gate_open(dict(snapshot, code_paths={"localization_admission": {"configured": True, "honoured": False, "reason": "CONSENT_ABSENT"}}),
                                                 RAW_POLICY, SHIPPED), "without the user's consent for localization_admission")
        context = supply.font_context(SHIPPED, True)
        self.assertEqual([row["id"] for row in context["rows"]], ["cht-university-base"])
        self.assertIsNone(supply.font_context(SHIPPED, False))


class ConsentTests(unittest.TestCase):
    NEW = "0ba0b8a94429f53b5d9fd403e7aabcf25eb05888c1fbf6ca2b931dbcfb0a5b0e"
    G4A_SECTION = "cd977ed15ca678c892eaebbcf14b850bfc2269f5edd4899c093137c659a4ec0e"
    G4A = "fca23bb8eff75760f106d484a78c94fbbd41729df7717c0e4f7d7fc601e4b9a3"

    def test_t61_the_statement_changed_and_a_g4a_grant_is_stale(self):
        text = autonomy.CONSENT_STATEMENTS["localization_admission"]
        self.assertEqual(sha(text.encode("utf-8")), self.NEW)
        self.assertIn("font-library SWF files that my policy lists by their exact SHA256", text)
        self.assertNotEqual(self.NEW, self.G4A)
        core = (ROOT / "tools/Launcher/Core.cs").read_text(encoding="utf-8")
        block = core[core.index("static readonly Dictionary<string, string> Translations"):]
        block = block[:block.index("};")]
        keys = set(re.findall(r'\{ "([0-9a-f]{64})", "', block))
        self.assertIn(self.NEW, keys)
        self.assertNotIn(self.G4A, keys, "the old hash gets no zh-TW rendering")
        self.assertNotIn("ccd0beaae27cee15f0299ff670b349b9c359ad1ea9fb1c74e1e30801d1b76210", keys, "pre-AMEND-3 hash has no translation")


# ---------------------------------------------------------------- T44, T59: the adapter
class AdapterTests(unittest.TestCase):
    def test_t59_font_row_mismatch_is_a_listed_hard_stop_code_and_never_retried(self):
        self.assertIn("FONT_ROW_MISMATCH", ap.SUMMARY_CODES)
        self.assertIn("FONT_ROW_MISMATCH", ap.LOCALIZE_HARD_STOP_CODES)
        mirror = (ROOT / "tools/Launcher/AutopilotRun.cs").read_text(encoding="utf-8")
        self.assertIn('"FONT_ROW_MISMATCH"', mirror)
        series = mirror[mirror.index("SERIES_RETRYABLE"):][:600]
        self.assertNotIn("FONT_ROW_MISMATCH", series)

    def test_t59_the_disk_check_finds_a_change_after_the_install(self):
        config = config_for("Lib A.swf")
        lib = library()
        row = local_row({"Interface/Lib A.swf": sha(lib)}, config)
        policy = policy_with([row])
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp)
            folder = target / "mods" / "Lib mod" / "Interface"
            folder.mkdir(parents=True)
            (folder / "Lib A.swf").write_bytes(lib)
            (folder / "fontconfig.txt").write_bytes(config)
            receipt = {"mods": [{"folder": "Lib mod", "inventory": {"files": {"Interface/Lib A.swf": [len(lib), sha(lib)], "Interface/fontconfig.txt": [len(config), sha(config)]},
                                                                   "dirs": ["Interface"]}}], "modlist_priority": ["Lib mod"]}
            ticks = []
            self.assertIsNone(ap.font_route_problem(policy, receipt, target, disk=True, tick=lambda: ticks.append(1)))
            self.assertTrue(ticks)
            (folder / "Lib A.swf").write_bytes(lib + b"x")
            self.assertEqual(ap.font_route_problem(policy, receipt, target, disk=True), "DISK_HASH")
            self.assertIsNone(ap.font_route_problem(policy, receipt, target, disk=False), "the receipt alone still matches")
            (folder / "Lib A.swf").unlink()
            self.assertEqual(ap.font_route_problem(policy, receipt, target, disk=True), "DISK_READ")
            (folder / "Lib A.swf").write_bytes(lib)
            (folder / "fontconfig.txt").write_bytes(config + b" ")
            self.assertEqual(ap.font_route_problem(policy, receipt, target, disk=True), "DISK_HASH")
            self.assertEqual(ap.font_route_problem(copy.deepcopy(NO_ROWS), receipt, target, disk=True), "NO_ROW", "an installed SWF with no row is a mismatch")

    def test_t44_the_fontlib_targets_and_the_configured_row_decide_the_selection(self):
        text = 'fontlib "Interface\\Lib A.swf"\nfontlib "Interface/Lib B.SWF"\nfontlib "fonts_en"\n'
        self.assertEqual(fonts.fontlib_targets(text), {"lib a.swf", "lib b.swf", "fonts_en"})


# ---------------------------------------------------------------- T48: the inspector
class InspectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        import importlib.util
        spec = importlib.util.spec_from_file_location("font_inspect_under_test", ROOT / "tools/font_inspect.py")
        self.tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.tool)
        self.lib = swf(GENERAL[:6] + [tag(37, bytes([1, 0, 0, 0x80, 0x01, 0]) + b"<a href=x>t</a>" + bytes([0]))] + GENERAL[6:])
        self.good = swf(GENERAL)
        (self.root / "in").mkdir()
        self.files = {}
        for name, data in (("good.swf", self.good), ("corpus.txt", "$A\t測試漢字\n".encode("utf-8")), ("fontconfig.txt", config_for("good.swf"))):
            (self.root / "in" / name).write_bytes(data)
            self.files[name] = str(self.root / "in" / name)

    def spec(self, **over):
        doc = {"schema": self.tool.SCHEMA, "libraries": [{"id": "lib", "files": [{"path": self.files["good.swf"], "sha256": sha(self.good)}],
                                                       "fontconfig": {"path": self.files["fontconfig.txt"], "sha256": None}}],
               "corpus": [{"path": self.files["corpus.txt"], "sha256": None}]}
        doc.update(over)
        path = self.root / "list.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        return path

    def run_tool(self, spec, out="out"):
        # the toolkit-folder rule would refuse a fixture inside the repo checkout; the fixture lives in a temporary folder outside it
        return self.tool.run(spec, self.root / out)

    def test_t48_reports_the_facts_and_writes_only_its_new_folder(self):
        digest, report = self.run_tool(self.spec())
        self.assertEqual(sha((self.root / "out" / "report.json").read_bytes()), digest)
        entry = report["libraries"][0]
        self.assertEqual(entry["files"][0]["tag_classes"]["DefineFont3"], 1)
        self.assertTrue(entry["files"][0]["proof_general"]["admissible"])
        self.assertEqual(entry["fontconfig"]["fontlib_targets"], ["good.swf"])
        self.assertEqual(report["corpus_codepoints"], 6)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["in", "list.json", "out"])
        again, _ = self.tool.run(self.spec(), self.root / "second")
        self.assertEqual(again, digest, "reproducible from the list")
        with self.assertRaises(FileExistsError):
            self.run_tool(self.spec())

    def test_t48_a_text_field_with_a_link_is_visible_and_a_pin_mismatch_is_refused(self):
        (self.root / "in" / "link.swf").write_bytes(self.lib)
        spec = self.spec(libraries=[{"id": "lib", "files": [{"path": str(self.root / "in" / "link.swf"), "sha256": None}]}], corpus=[])
        _, report = self.run_tool(spec)
        file = report["libraries"][0]["files"][0]
        self.assertFalse(file["proof_general"]["admissible"])
        self.assertTrue(file["edit_texts"][0]["has_link_like_text"])
        bad = self.spec(libraries=[{"id": "lib", "files": [{"path": self.files["good.swf"], "sha256": "0" * 64}]}])
        with self.assertRaises(self.tool.InspectError):
            self.run_tool(bad, "out2")

    def test_t48_refused_inputs_each_with_its_own_code(self):
        downloads = self.root / "downloads"
        downloads.mkdir()
        (downloads / "x.swf").write_bytes(self.good)
        (self.root / "in" / "big.bin").write_bytes(b"\0" * 1025)
        cases = {"relative": ("good.swf", "PATH_NOT_LOCAL_DRIVE"), "unc": ("\\\\host\\share\\x.swf", "PATH_NOT_LOCAL_DRIVE"), "device": ("\\\\.\\C:\\x.swf", "PATH_NOT_LOCAL_DRIVE"),
                 "extended": ("\\\\?\\C:\\x.swf", "PATH_NOT_LOCAL_DRIVE"), "missing": (str(self.root / "in" / "none.swf"), "PATH_UNREADABLE"),
                 "folder": (str(self.root / "in"), "NOT_REGULAR"), "toolkit": (str(ROOT / "tools" / "font_inspect.py"), "INSIDE_TOOLKIT"),
                 "downloads": (str(downloads / "x.swf"), "INSIDE_DOWNLOADS"), "not a string": (None, "PATH_NOT_LOCAL_DRIVE")}
        for label, (path, code) in cases.items():
            with self.subTest(label), self.assertRaises(self.tool.InspectError) as caught:
                self.tool.checked_file(path, 1 << 20)
            self.assertEqual(caught.exception.args[0], code, label)
        with self.assertRaises(self.tool.InspectError) as caught:
            self.tool.checked_file(str(self.root / "in" / "big.bin"), 1024)
        self.assertEqual(caught.exception.args[0], "FILE_LIMIT")

    def test_t48_links_junctions_attributes_and_short_names_are_refused(self):
        linked = self.root / "in" / "hard.swf"
        try:
            os.link(self.files["good.swf"], linked)
        except OSError:
            self.fail("this volume cannot make a hard link; the hard-link rule is untested")
        with self.assertRaises(self.tool.InspectError) as caught:
            self.tool.checked_file(str(linked), 1 << 20)
        self.assertEqual(caught.exception.args[0], "HARD_LINK")
        linked.unlink()
        junction = self.root / "junc"
        import _winapi
        _winapi.CreateJunction(str(self.root / "in"), str(junction))
        with self.assertRaises(self.tool.InspectError) as caught:
            self.tool.checked_file(str(junction / "good.swf"), 1 << 20)
        self.assertEqual(caught.exception.args[0], "PATH_REPARSE_OR_PLACEHOLDER")
        real = os.lstat
        for name, attribute in (("offline", 0x1000), ("recall on open", 0x40000), ("recall on data access", 0x400000), ("reparse point", 0x400)):
            def fake(path, attribute=attribute):
                st = real(path)
                if str(path).endswith("good.swf"):
                    return types.SimpleNamespace(st_mode=st.st_mode, st_size=st.st_size, st_nlink=st.st_nlink, st_file_attributes=attribute)
                return st
            with self.subTest(name), mock.patch.object(self.tool.os, "lstat", fake), self.assertRaises(self.tool.InspectError) as caught:
                self.tool.checked_file(self.files["good.swf"], 1 << 20)
            self.assertEqual(caught.exception.args[0], "PATH_REPARSE_OR_PLACEHOLDER", name)
        symlink = self.root / "in" / "sym.swf"
        try:
            os.symlink(self.files["good.swf"], symlink)
        except (OSError, NotImplementedError):
            symlink = None
        if symlink is not None:
            with self.assertRaises(self.tool.InspectError) as caught:
                self.tool.checked_file(str(symlink), 1 << 20)
            self.assertEqual(caught.exception.args[0], "PATH_REPARSE_OR_PLACEHOLDER")

    def test_t48_the_resolved_long_name_decides_the_downloads_rule(self):
        folder = self.root / "dl"
        folder.mkdir()
        (folder / "y.swf").write_bytes(self.good)
        real = os.path.realpath
        def resolved(path, *args, **kwargs):   # what Windows returns for an 8.3 alias: the long spelling of the same file
            text = str(path)
            return text.replace(os.sep + "dl" + os.sep, os.sep + "downloads" + os.sep) if text.endswith("y.swf") else real(path, *args, **kwargs)
        self.tool.checked_file(str(folder / "y.swf"), 1 << 20)   # fine as spelled
        with mock.patch.object(self.tool.os.path, "realpath", resolved), self.assertRaises(self.tool.InspectError) as caught:
            self.tool.checked_file(str(folder / "y.swf"), 1 << 20)
        self.assertEqual(caught.exception.args[0], "INSIDE_DOWNLOADS")

    def test_t48_a_real_8_3_alias_of_a_downloads_folder_is_refused(self):
        import ctypes
        named = self.root / "downloads"
        named.mkdir()
        (named / "y.swf").write_bytes(self.good)
        buffer = ctypes.create_unicode_buffer(300)
        ctypes.windll.kernel32.GetShortPathNameW(str(named / "y.swf"), buffer, 300)
        if not buffer.value or buffer.value.casefold() == str(named / "y.swf").casefold():
            self.skipTest("no 8.3 short name on this volume (the campaign runs with TEMP on C:/t, where there is one)")
        with self.assertRaises(self.tool.InspectError) as caught:
            self.tool.checked_file(buffer.value, 1 << 20)
        self.assertEqual(caught.exception.args[0], "INSIDE_DOWNLOADS")

    def test_t48_the_input_list_and_the_out_folder_obey_the_same_rules(self):
        spec = self.spec()
        with self.assertRaises(self.tool.InspectError) as caught:
            self.tool.run("\\\\host\\share\\list.json", self.root / "o1")
        self.assertEqual(caught.exception.args[0], "PATH_NOT_LOCAL_DRIVE")
        inside = ROOT / "tests" / "font-inspect-out-test"
        self.assertFalse(inside.exists(), "a leftover of an earlier run: remove it by hand, it is not this test's doing")
        self.addCleanup(shutil.rmtree, inside, True)   # whatever the code under test does, nothing stays inside the toolkit
        with self.assertRaises(self.tool.InspectError) as caught:
            self.tool.run(spec, inside)
        self.assertEqual(caught.exception.args[0], "INSIDE_TOOLKIT")
        self.assertFalse(inside.exists(), "nothing is created inside the toolkit")
        with self.assertRaises(self.tool.InspectError) as caught:
            self.tool.run(spec, self.root / "no-such-parent" / "out")
        self.assertEqual(caught.exception.args[0], "PATH_UNREADABLE")
        (self.root / "downloads").mkdir()
        with self.assertRaises(self.tool.InspectError) as caught:
            self.tool.run(spec, self.root / "downloads" / "out")
        self.assertEqual(caught.exception.args[0], "INSIDE_DOWNLOADS")
        with self.assertRaises(self.tool.InspectError) as caught:
            self.tool.run(spec, "out-relative")
        self.assertEqual(caught.exception.args[0], "OUT_NOT_LOCAL_DRIVE")

    def test_t48_the_second_walk_is_bounded_like_the_proof(self):
        calls = []
        real = zlib.decompressobj
        def spy():
            inflater = real()
            original = inflater.decompress
            class Wrapped:
                eof = property(lambda self: inflater.eof)
                unused_data = property(lambda self: inflater.unused_data)
                unconsumed_tail = property(lambda self: inflater.unconsumed_tail)
                def decompress(self, data, max_length=0):
                    calls.append(max_length)
                    return original(data, max_length)
            return Wrapped()
        bomb = zlib.compress(b"\0" * (100 << 20))
        fonts = self.tool._coverage()
        for declared in (0, 7, 8, 1 << 31, 0xFFFFFFFF):
            raw = b"CWS" + bytes([9]) + struct.pack("<I", declared) + bomb
            with self.subTest(declared=declared), mock.patch.object(zlib, "decompressobj", spy):
                calls.clear()
                record = self.tool.inspect_swf(fonts, raw, set())
            self.assertEqual(record["walk_error"], "BODY_LIMIT")
            self.assertIsNone(record["inflated_bytes"])
            self.assertTrue(all(0 < n <= fonts.FONT_SWF_BODY_LIMIT + 1 for n in calls), (declared, calls))

    def test_t48_the_html_flag_is_the_html_bit_and_outlines_are_reported_apart(self):
        for flags, html, outlines in ((0x02, True, False), (0x01, False, True), (0x03, True, True), (0x00, False, False)):
            body = bytes([1, 0, 0, 0x80, flags]) + b"\0" + b"hi\0"
            decoded = self.tool._edit_text(body)
            self.assertEqual((decoded["html"], decoded["use_outlines"], decoded["initial_text"]), (html, outlines, "hi"), hex(flags))

    def test_t48_code_points_above_ffff_are_counted_and_reported(self):
        (self.root / "in" / "wide.txt").write_bytes("a\U00020BB7b\U00020BB7".encode("utf-8"))
        codes, supplementary, listed = self.tool.corpus_codepoints([{"path": str(self.root / "in" / "wide.txt"), "sha256": None}])
        self.assertEqual((sorted(codes), sorted(supplementary)), ([97, 98], [0x20BB7]))
        spec = self.spec(corpus=[{"path": str(self.root / "in" / "wide.txt"), "sha256": None}])
        _, report = self.run_tool(spec, "wide-out")
        self.assertEqual((report["corpus_supplementary_count"], report["corpus_supplementary_sample"]), (1, ["U+20BB7"]))

    def test_t48_a_listed_archive_is_read_through_the_bounded_container_reader(self):
        archive = self.root / "in" / "candidate.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Interface/Lib A.swf", self.good)
            z.writestr("Interface/Evil.swf", swf(GENERAL[:4] + [tag(12, b"x")] + GENERAL[4:]))
            z.writestr("Interface/fontconfig.txt", config_for("Lib A.swf"))
            z.writestr("Meshes/other.nif", b"x")
        spec = self.spec(libraries=[{"id": "lib", "archives": [{"path": str(archive), "sha256": sha(archive.read_bytes())}]}], corpus=[])
        _, report = self.run_tool(spec, "archive-out")
        item = report["libraries"][0]["archives"][0]
        self.assertEqual((item["members_total"], sorted(f["name"] for f in item["files"])), (4, ["Interface/Evil.swf", "Interface/Lib A.swf"]))
        verdict = {f["name"]: f["proof_general"]["admissible"] for f in item["files"]}
        self.assertEqual(verdict, {"Interface/Evil.swf": False, "Interface/Lib A.swf": True})
        self.assertEqual(item["fontconfigs"][0]["fontlib_targets"], ["lib a.swf"])
        self.assertFalse((self.root / "archive-out" / "work").exists(), "the extraction folder is gone again")
        wrong = self.spec(libraries=[{"id": "lib", "archives": [{"path": str(archive), "sha256": "0" * 64}]}], corpus=[])
        with self.assertRaises(self.tool.InspectError) as caught:
            self.run_tool(wrong, "archive-out2")
        self.assertEqual(caught.exception.args[0], "ARCHIVE_HASH")

    def test_t48_a_stream_with_trailing_bytes_or_no_end_is_not_walked(self):
        fonts = self.tool._coverage()
        body = FRAME + b"".join(GENERAL)
        stream = zlib.compress(body)
        head = b"CWS" + bytes([9]) + struct.pack("<I", 8 + len(body))
        clean = self.tool.inspect_swf(fonts, head + stream, set())
        self.assertEqual((clean.get("walk_error"), clean["inflated_bytes"]), (None, len(body)))
        for label, raw in {"trailing bytes after the stream": head + stream + b"\0\0", "a second stream": head + stream + zlib.compress(b"more"),
                           "a stream cut before its checksum": head + stream[:-4]}.items():
            with self.subTest(label):
                record = self.tool.inspect_swf(fonts, raw, set())
                self.assertEqual(record["walk_error"], "BODY_LIMIT")
                self.assertIsNone(record["inflated_bytes"])

    @contextlib.contextmanager
    def blocked_transport(self, modops_module, calls):
        """Recording raisers on every layer the pinned 7-Zip bootstrap would go through (its download helper, the acquisition transport and destination check, the socket and
        urllib openers), installed for the duration of the block and removed again after it; every blocked call is appended to `calls`."""
        import socket
        import urllib.request
        def raiser(name):
            def blocked(*args, **kwargs):
                calls.append(name)
                raise AssertionError("a bootstrap transport call: " + name)
            return blocked
        with contextlib.ExitStack() as stack:
            for owner, name in ((modops_module, "acquire_transport"), (modops_module, "acquire_destination"), (modops_module, "_seven_zip_download"),
                                (socket, "create_connection"), (socket, "getaddrinfo"), (urllib.request, "urlopen")):
                stack.enter_context(mock.patch.object(owner, name, raiser(name)))
            yield

    def nothing_was_installed(self, *bases):
        for base in bases:
            found = [p.name for p in Path(base).rglob("*")] if Path(base).exists() else []
            self.assertEqual([n for n in found if n.startswith(".7zip-stage-") or n.lower() in ("7z.exe", "7zr.exe", "7z.dll")], [], str(base))

    def seven_zip_archive(self, name):
        archive = self.root / "in" / name
        archive.write_bytes(bytes([0x37, 0x7A, 0xBC, 0xAF, 0x27, 0x1C]) + b"ZEROS" * 16)
        return self.spec(libraries=[{"id": "lib", "archives": [{"path": str(archive), "sha256": None}]}], corpus=[])

    def test_t48_a_7z_or_rar_archive_never_triggers_a_7zip_download(self):
        modops_module = self.tool._modops()
        managed = self.root / "managed-7zip"
        calls = []
        for suffix in (".7z", ".rar"):
            spec = self.seven_zip_archive("candidate" + suffix)
            with self.subTest(suffix):   # each suffix passes or fails on its own; the loop goes on
                with self.blocked_transport(modops_module, calls), mock.patch.object(modops_module, "SEVEN_ZIP", str(self.root / "none.exe")), \
                        mock.patch.object(modops_module, "seven_zip_root", lambda root=None: managed):
                    with self.assertRaises(self.tool.InspectError) as caught:
                        self.run_tool(spec, "sz-out" + suffix[1:])
                self.assertEqual(caught.exception.args[0], "ARCHIVE_7ZIP_MISSING_DRY_RUN", suffix)
        self.assertEqual(calls, [], "no transport layer was reached")
        self.assertFalse(managed.exists(), "no managed 7-Zip folder is created")
        self.nothing_was_installed(managed, self.root)

    def test_t48_a_7zip_that_vanishes_after_the_precheck_is_a_refusal_not_a_bootstrap(self):
        modops_module = self.tool._modops()
        managed = self.root / "managed-7zip"
        fake = self.root / "fake-7z.exe"
        fake.write_bytes(b"MZ")
        spec = self.seven_zip_archive("vanishing.7z")
        real = modops_module.ensure_seven_zip
        resolutions = []
        def resolve(root=None, allow_bootstrap=True):
            path = real(root, allow_bootstrap)
            resolutions.append((str(path), allow_bootstrap))
            fake.unlink(missing_ok=True)   # the configured 7-Zip is gone right after the precheck
            return path
        calls = []
        with self.blocked_transport(modops_module, calls), mock.patch.object(modops_module, "SEVEN_ZIP", str(fake)), mock.patch.object(modops_module, "seven_zip_root", lambda root=None: managed), \
                mock.patch.object(modops_module, "ensure_seven_zip", resolve), self.assertRaises(self.tool.InspectError) as caught:
            self.run_tool(spec, "vanish-out")
        self.assertTrue(caught.exception.args[0].startswith("ARCHIVE_"), caught.exception.args[0])
        self.assertEqual(calls, [], "no transport call after the 7-Zip vanished")
        self.assertEqual(resolutions, [(str(fake), False)], "7-Zip is resolved exactly once, with no bootstrap allowed")
        self.assertFalse(managed.exists())
        self.nothing_was_installed(managed, self.root)

    def test_t48_a_7zip_that_vanishes_before_a_member_is_extracted_is_a_refusal_too(self):
        modops_module = self.tool._modops()
        supply = modops_module.toolkit_sibling("autonomy_supply")
        managed = self.root / "managed-7zip"
        fake = self.root / "fake-7z.exe"
        fake.write_bytes(b"MZ")
        spec = self.seven_zip_archive("extracting.7z")
        def listing(path, limits, work, seven_zip=None):   # the listing itself succeeds; then the 7-Zip is gone
            self.assertEqual(Path(seven_zip), fake, "the resolved executable is passed down")
            fake.unlink()
            return "7z", [(("Interface", "Lib A.swf"), 10)]
        calls = []
        with self.blocked_transport(modops_module, calls), mock.patch.object(modops_module, "SEVEN_ZIP", str(fake)), mock.patch.object(modops_module, "seven_zip_root", lambda root=None: managed), \
                mock.patch.object(supply, "list_archive", listing), self.assertRaises(self.tool.InspectError) as caught:
            self.run_tool(spec, "extract-out")
        self.assertEqual((caught.exception.args[0], calls), ("ARCHIVE_UNREADABLE", []))
        self.nothing_was_installed(managed, self.root)

    def test_t48_an_archive_that_changes_while_it_is_read_is_refused(self):
        archive = self.root / "in" / "moving.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Interface/Lib A.swf", self.good)
        spec = self.spec(libraries=[{"id": "lib", "archives": [{"path": str(archive), "sha256": None}]}], corpus=[])
        real = self.tool.inspect_swf
        def moving(*args, **kwargs):
            result = real(*args, **kwargs)
            with open(archive, "ab") as handle:   # the file is replaced after its member was read
                handle.write(b"x")
            return result
        with mock.patch.object(self.tool, "inspect_swf", moving), self.assertRaises(self.tool.InspectError) as caught:
            self.run_tool(spec, "moving-out")
        self.assertEqual(caught.exception.args[0], "ARCHIVE_CHANGED_WHILE_READ")

    def test_t48_reads_with_read_only_opens_only(self):
        modes = []
        real = open
        def spy(file, mode="r", *args, **kwargs):
            modes.append((str(file), mode))
            return real(file, mode, *args, **kwargs)
        with mock.patch("builtins.open", spy):
            self.run_tool(self.spec(), "spied")
        written = [m for m in modes if any(c in m[1] for c in "wax+")]
        self.assertEqual([Path(f).name for f, _ in written], ["report.json"])
        self.assertTrue(all(str(self.root / "spied") in f for f, _ in written))


# ---------------------------------------------------------------- T50, T62: privacy and docs
class PrivacyDocsTests(unittest.TestCase):
    def test_t50_no_swf_gfx_or_library_listing_passes_the_public_export_gate(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("check_public_privacy_under_test", ROOT / "scripts/check_public_privacy.py")
        scanner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(scanner)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "Interface").mkdir()
            (root / "Interface" / "Lib.swf").write_bytes(library())
            findings = scanner.scan(root, [], 1 << 20)
            self.assertTrue(findings, "a SWF file is refused by the public export scanner")
        row = json.dumps(local_row({"Interface/Lib A.swf": sha(b"a")}, b"cfg", folder="CHT - Base Game and Official Content"))
        self.assertEqual(scanner.scan_text(row, []), set(), "a policy row text carries no private path")

    def test_t62_the_docs_state_the_font_exception_and_not_the_old_absolute(self):
        autopilot = (ROOT / "docs/AUTOPILOT.md").read_text(encoding="utf-8")
        gate = next(line for line in autopilot.splitlines() if line.startswith("- **Gate.**"))
        self.assertIn("`acquisition.font_swf_allowlist`", gate)
        self.assertIn("exact path and SHA256", gate)
        self.assertNotIn("no native-code allowlist entry applies to this route).", gate)
        trial = (ROOT / "docs/TRIAL-LOCALIZATION.md").read_text(encoding="utf-8")
        self.assertIn("## Font-library SWF route (G4FA)", trial)
        self.assertIn("`FONT_ROW_MISMATCH`", trial)
        status = (ROOT / "docs/AUTOMATION-STATUS.md").read_text(encoding="utf-8")
        self.assertIn("G4FA (the font route", status)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        launcher = (ROOT / "docs/NEW-MODLIST-LAUNCHER.md").read_text(encoding="utf-8")
        # the committed policy carries localization_font and the main library's row: the pre-enable wording must not survive anywhere
        for name, text in (("AUTOMATION-STATUS", status), ("README", readme), ("TRIAL-LOCALIZATION", trial), ("AUTOPILOT", autopilot), ("NEW-MODLIST-LAUNCHER", launcher)):
            for stale in ("has no `localization_font` key yet", "in the committed state the first stage ends `FONT_SELECTION_MISSING`", "no `localization_font` key yet",
                          "the committed policy has no font key yet", "until the policy has a font selection", "Until a Traditional font library is admitted",
                          "No font candidate is selected, acquired, licensed or accepted", "the committed policy has no font row", "until the owner-rule commit",
                          "no actual font candidate has been authorized", "ends `FONT_SELECTION_MISSING` and produces no artifact"):
                with self.subTest(doc=name, phrase=stale):
                    self.assertNotIn(stale, text)


# ---------------------------------------------------------------- T52: the constants and entry points the route stands on
class PinTests(unittest.TestCase):
    def test_t52_constants_and_the_unchanged_refusals(self):
        self.assertEqual(fonts.FONT_GENERAL_TAGS, frozenset({0, 1, 9, 26, 48, 56, 69, 73, 74, 75, 77, 88}))
        self.assertEqual((fonts.FONT_SWF_INPUT_LIMIT, fonts.FONT_SWF_BODY_LIMIT, fonts.FONT_SWF_MAX_TAGS, fonts.FONT_SWF_TAG_LIMIT), (32 << 20, 64 << 20, 4096, 48 << 20))
        self.assertEqual(sorted(fonts.FONT_PINNED_EXCEPTIONS), ["35a530d722f21a80000db9536e7d7df7a769903770987187e04e6365c31334c2",
                                                                "3982e64f7700ba8942b0190039e70da16537ff41bef803241ef9ad3aba1a6e70",
                                                                "787f419241366287d75abc3f45ae2c20aa8713ed748d7c2773d4234c1daac8f0"])
        self.assertEqual([len(e["pinned_tags"]) for k, e in sorted(fonts.FONT_PINNED_EXCEPTIONS.items())], [6, 1, 1])
        for key, entry in fonts.FONT_PINNED_EXCEPTIONS.items():
            self.assertEqual(entry["sha256"], key)
        # the whole table, byte for byte (canonical JSON): any edit of a position, code, length, form or hash changes this digest (T60 ties it to the amendment text)
        self.assertEqual(hashlib.sha256(fonts.canonical(fonts.FONT_PINNED_EXCEPTIONS)).hexdigest(), "b2dc66f5bcb49c6c82ef6acf066fbe0b0f0b888cd415b6fbfcdd8933c39f2e23")
        self.assertEqual((autonomy.FONT_CLAUSE_LENGTH, autonomy.FONT_CLAUSE_SHA256), (5017, "583fcde6702353da9c2dcbb204e7236cfb15b18a7b5f1fd6e0b82ce33005cd60"))   # OWNER-DECISION-14 Scope addition
        for module in (autonomy, supply, synth):
            self.assertTrue({"swf", "gfx"} <= (module.CODE_EXTENSIONS if module is autonomy else module.CODE), module.__name__)
        self.assertEqual(supply._member_reason(["Interface", "x.swf"], SHIPPED, False), "CODE_CONTENT", "the member rule itself is unchanged: the lift is a separate, byte-checked step")
        self.assertEqual(supply._member_reason(["Interface", "x.gfx"], SHIPPED, False), "CODE_CONTENT")
        self.assertEqual(autonomy.font_pin("0" * 64), None)
        self.assertEqual(autonomy.font_pin("35a530d722f21a80000db9536e7d7df7a769903770987187e04e6365c31334c2"), fonts.FONT_PINNED_EXCEPTIONS["35a530d722f21a80000db9536e7d7df7a769903770987187e04e6365c31334c2"])

    def test_a_changed_pinned_tag_hash_in_the_committed_policy_raises_the_policy_error(self):
        """L0F0: one pinned_tags sha256 of the committed row differs from the code table, so the validator (and load_policy) refuses the policy by name."""
        row = autonomy.font_rows(SHIPPED)[0]
        member = next(iter(row["members"].values()))
        tags = member["pinned_tags"]
        self.assertTrue(tags)
        changed = copy.deepcopy(SHIPPED)
        target = next(iter(autonomy.font_rows(changed)[0]["members"].values()))["pinned_tags"][0]
        target["sha256"] = ("1" if target["sha256"][0] != "1" else "2") + target["sha256"][1:]
        with self.assertRaises(ValueError) as raised:
            validate(changed)
        self.assertIn("not the pinned exception of the code table", str(raised.exception))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "policy.json"
            path.write_bytes(RAW_POLICY.replace(tags[0]["sha256"].encode(), target["sha256"].encode(), 1))
            with self.assertRaises(autonomy.AutonomyPolicyError) as loaded:
                autonomy.load_policy(path)
            self.assertIn("not the pinned exception of the code table", str(loaded.exception))

    def test_t52_the_committed_policy_holds_the_font_row_and_the_selection_since_the_font_set_is_pinned(self):
        self.assertTrue(autonomy.FONT_ROUTE_AMENDMENT_SHA256)
        self.assertIn("font_swf_allowlist", SHIPPED["acquisition"])
        self.assertIn("localization_font", SHIPPED)


# ---------------------------------------------------------------- T47, T59, T44: the driver and the stages
class DriverTests(unittest.TestCase):
    """Unqualified launch requests remain refused; LaunchAdmissionTests covers the dedicated disposable exception."""

    def setUp(self):
        self.section = "a" * 64
        self.row = local_row({"Interface/x.swf": sha(b"x")}, config_for("x.swf"))
        self.policy = policy_with([self.row])
        self.policy["rights"]["personal_use_translation"] = True
        self.policy["code_paths"]["localization_admission"] = True
        self.raw = json.dumps(self.policy).encode("utf-8")
        self.snapshot = {"amendment_bound": True, "amendment_section_sha256": self.section, "policy_sha256": sha(self.raw),
                         "code_paths": {"localization_admission": {"configured": True, "honoured": True, "reason": "ENABLED"}}}
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = modops.toolkit_sibling("font_store")
        patch = mock.patch.object(store, "store_root", return_value=Path(folder.name))
        patch.start()
        self.addCleanup(patch.stop)
        target_patch = mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", None)
        target_patch.start()
        self.addCleanup(target_patch.stop)
        store.select(self.policy, self.row["id"])
        self.bound_row = self.row["id"]

    def driver(self, *, owned=True, localize=True, schema="modops.autopilot-run.v2", runtime_request=None, font_section=True):
        drv = object.__new__(ap.DownloadsDriver)
        drv.j = types.SimpleNamespace(state={"schema": schema})
        drv.policy = (self.raw, self.policy)
        if owned:
            o = object.__new__(ap.OwnedSession)
            o.localize = localize
            o.p = object.__new__(ap.DownloadsPreflight)
            o.p.snapshot, o.p.policy, o.p.runtime_request = self.snapshot, (self.raw, self.policy), runtime_request
            o.p.font_row = self.bound_row
            drv.bootstrap = o
        else:
            drv.bootstrap = None
        self.font_section = font_section
        return drv

    def context(self, drv):
        with mock.patch.object(autonomy, "PERSONAL_USE_AMENDMENT_SHA256", frozenset({self.section})), \
                mock.patch.object(autonomy, "FONT_ROUTE_AMENDMENT_SHA256", frozenset({self.section}) if self.font_section else frozenset()):
            return drv.font_context()

    def test_t47_the_context_opens_only_in_a_non_launch_admitted_run(self):
        self.assertEqual(self.context(self.driver()), {"rows": [self.row]})

    def test_t47_every_other_run_has_no_context(self):
        cases = {"no session": dict(owned=False), "not localizing": dict(localize=False), "run schema v3": dict(schema=ap.RUN_SCHEMA_V3),
                 "a launch request even when everything else holds": dict(runtime_request={"observed_launch": True}), "not a font-route section": dict(font_section=False)}
        for label, kwargs in cases.items():
            with self.subTest(label):
                self.assertIsNone(self.context(self.driver(**kwargs)))
        drv = self.driver()
        drv.bootstrap = types.SimpleNamespace(localize=True, p=drv.bootstrap.p)   # a stand-in that is no OwnedSession
        self.assertIsNone(self.context(drv))


class LaunchAdmissionTests(unittest.TestCase):
    """OWNER-DECISION-14 static acceptance: real pins, synthetic dedicated-instance/lease evidence; no game."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        store = modops.toolkit_sibling("font_store")
        patch = mock.patch.object(store, "store_root", return_value=self.root)
        patch.start()
        self.addCleanup(patch.stop)
        target_patch = mock.patch.object(modops, "AUTOPILOT_MO2_ROOT", None)
        target_patch.start()
        self.addCleanup(target_patch.stop)
        for name in ("dedicated", "real", "formal", "downloads"):
            (self.root / name).mkdir()
        self.policy = copy.deepcopy(SHIPPED)
        self.raw = RAW_POLICY
        self.snapshot = {"amendment_bound": True, "amendment_section_sha256": SHIPPED["owner_amendment"]["sha256"],
                         "policy_sha256": sha(self.raw), "consent_sha256": "c" * 64,
                         "code_paths": {"localization_admission": {"configured": True, "honoured": True, "reason": "ENABLED"}}}
        self.driver = object.__new__(ap.DownloadsDriver)
        self.driver.policy = (self.raw, self.policy)
        self.driver.inputs = {"target": str(self.root / "dedicated"), "downloads": str(self.root / "downloads"),
                              "trial": "font-trial", "runtime": "1.6.1170"}
        self.driver.j = types.SimpleNamespace(state={"schema": ap.RUN_SCHEMA_V3, "policy_sha256": sha(self.raw), "consent_sha256": "c" * 64})
        self.owned = object.__new__(ap.OwnedSession)
        self.owned.localize = False  # production launch sessions do not run the non-launch translation stages
        self.owned.j = self.driver.j
        self.driver.bootstrap = self.owned
        self.p = types.SimpleNamespace(snapshot=self.snapshot, policy=self.driver.policy, inputs=dict(self.driver.inputs),
                                       target=self.root / "dedicated", toolkit=ROOT,
                                       runtime_request={"observed_launch": True}, runtime_refusal=None,
                                       formal=types.SimpleNamespace(configured=True, roots=[self.root / "formal"]))
        self.p.font_row = "cht-university-base"
        self.p.bound_font_row = lambda: ap.DownloadsPreflight.bound_font_row(self.p)
        self.p.runtime_plan = {"requested": True, "launch_follows": True, "coverage": "OK", "rule_sha256": modops.EXEMPTION_RULE_SHA256,
                               "dedicated": {"root": str(self.p.target), "root_id": ["1", "2"], "marker_sha256": "a" * 64,
                                             "portable_sha256": "b" * 64, "program_sha256": "d" * 64, "real_instance": str(self.root / "real")},
                               "exempt": [], "mo2_ini": {"sha256": "e" * 64, "bytes": 10}}
        self.owned.p = self.p
        self.lease = object.__new__(ap.TargetOwnership)
        self.lease.p, self.lease.phase, self.lease.bound = self.p, "held", None
        self.lease.entries = {"profiles": {}}
        self.owned.lease = self.lease
        # OS ownership and fresh status are existing boundaries, not the admission code under test.
        patch = mock.patch.object(self.lease, "check", return_value=None)
        patch.start()
        self.addCleanup(patch.stop)

    def context(self):
        with mock.patch.object(autonomy, "status", return_value=self.snapshot), \
                mock.patch.object(autonomy, "load_policy", return_value=self.p.policy):
            return self.driver.font_context()

    def rebind(self):
        self.raw = autonomy._canonical(self.policy)
        self.p.policy = self.driver.policy = (self.raw, self.policy)
        self.snapshot["policy_sha256"] = self.driver.j.state["policy_sha256"] = sha(self.raw)

    def installed(self):
        self.lease.phase = "installed"
        self.lease.bound = {"install_id": "123456abcdef", "profile": "font-trial -nm-123456abcdef",
                            "allowed": {"profiles": ["font-trial -nm-123456abcdef"]}}

    def test_exact_pinned_font_admitted_for_dedicated_disposable_launch(self):
        self.assertEqual(self.context(), {"rows": SHIPPED["acquisition"]["font_swf_allowlist"]})
        self.installed()
        self.assertEqual(self.context(), {"rows": SHIPPED["acquisition"]["font_swf_allowlist"]})

    def test_a_second_valid_row_cannot_widen_launch_admission(self):
        self.assertEqual(self.context(), {"rows": SHIPPED["acquisition"]["font_swf_allowlist"]})
        second = local_row({"Interface/Other.swf": sha(library())}, config_for("Other.swf"), ident="other-library")
        self.policy["acquisition"]["font_swf_allowlist"].append(second)
        validate(self.policy)
        self.rebind()  # the new policy and its snapshot agree, and the approved row is still first
        self.assertIsNone(self.context())

    def test_other_font_and_changed_policy_bytes_refused(self):
        row = self.policy["acquisition"]["font_swf_allowlist"][0]
        for field in ("id", "fontconfig", "members"):
            with self.subTest(field=field):
                original = copy.deepcopy(row[field])
                if field == "id":
                    row[field] = "another-font"
                elif field == "fontconfig":
                    row[field]["sha256"] = "0" * 64
                else:
                    next(iter(row[field].values()))["sha256"] = "0" * 64
                self.rebind()  # even a newly bound policy cannot admit another row
                self.assertIsNone(self.context())
                row[field] = original
        self.rebind()
        self.assertIsNotNone(self.context())

    def test_formal_profile_refused(self):
        self.installed()
        self.lease.bound["profile"] = "Formal"
        self.lease.bound["allowed"]["profiles"] = ["Formal"]
        self.assertIsNone(self.context())

    def test_preexisting_trial_profile_refused(self):
        self.installed()
        self.lease.entries["profiles"][self.lease.bound["profile"]] = ["1", "2"]
        self.assertIsNone(self.context())

    def test_real_instance_refused(self):
        self.p.runtime_plan["dedicated"]["real_instance"] = str(self.p.target)
        self.assertIsNone(self.context())

    def test_formal_root_overlap_refused(self):
        self.p.formal.roots = [self.p.target / "profiles" / "Formal" / "saves"]
        self.assertIsNone(self.context())

    def test_missing_personal_use_condition_refused(self):
        self.policy["rights"]["personal_use_translation"] = False
        self.rebind()
        self.assertIsNone(self.context())

    def test_missing_localization_consent_refused(self):
        self.snapshot["code_paths"]["localization_admission"]["honoured"] = False
        self.assertIsNone(self.context())

    def test_unbound_launch_and_lost_ownership_refused(self):
        for field, bad in (("runtime_refusal", {"row": "P8"}), ("runtime_request", None), ("runtime_plan", None)):
            with self.subTest(field=field):
                original = getattr(self.p, field)
                setattr(self.p, field, bad)
                self.assertIsNone(self.context())
                setattr(self.p, field, original)
        self.lease.check.side_effect = ap.Stop("AUTOPILOT_OWNERSHIP_LOST")
        with self.assertRaises(ap.Stop) as caught:
            self.context()
        self.assertEqual(caught.exception.code, "AUTOPILOT_OWNERSHIP_LOST")

    def runtime_with_font(self):
        self.installed()
        swf_bytes, config = library(), config_for("x.swf")
        row = local_row({"Interface/x.swf": sha(swf_bytes)}, config)
        self.policy["acquisition"]["font_swf_allowlist"] = [row]
        self.rebind()
        modops.toolkit_sibling("font_store").select(self.policy, row["id"])
        self.p.font_row = row["id"]
        folder = self.p.target / "mods" / "Lib" / "Interface"
        folder.mkdir(parents=True)
        (folder / "x.swf").write_bytes(swf_bytes)
        (folder / "fontconfig.txt").write_bytes(config)
        receipt = {"mods": [{"folder": "Lib", "inventory": {
            "files": {"Interface/x.swf": [len(swf_bytes), sha(swf_bytes)], "Interface/fontconfig.txt": [len(config), sha(config)]},
            "dirs": ["Interface"]}}], "modlist_priority": ["Lib"]}
        runtime = object.__new__(ap.ObservedRuntime)
        runtime.d, runtime.p, runtime.o = self.driver, self.p, self.owned
        runtime.j, runtime.trial = self.driver.j, types.SimpleNamespace()
        runtime.receipt_rel = "receipt.json"
        runtime.a = types.SimpleNamespace(read=lambda path: ap.canonical(receipt))
        runtime.context = lambda prefix: types.SimpleNamespace(plan={"session": "a" * 32})
        runtime.fresh_status = lambda: None
        self.owned.preflight_rel = "synthetic-preflight.json"
        self.driver.j.protect = lambda *args, **kwargs: None
        runtime.native = types.SimpleNamespace(NativeSession=mock.Mock(side_effect=AssertionError("native launch forbidden")))
        self.p.tick = lambda: None
        self.p.owner_active = mock.Mock(side_effect=AssertionError("prepare advanced past the font guard"))
        return runtime, row, folder, swf_bytes, config

    def test_launch_refuses_intact_font_when_admission_is_lost(self):
        runtime, row, folder, swf_bytes, config = self.runtime_with_font()
        receipt = json.loads(runtime.a.read(runtime.receipt_rel))
        reason, used = autonomy.font_receipt_problem([row], receipt)
        self.assertIsNone(reason)
        self.assertTrue(used)
        with mock.patch.object(autonomy, "FONT_LAUNCH_ROW_SHA256", sha(autonomy._canonical(row))), \
                mock.patch.object(autonomy, "status", return_value=self.snapshot), \
                mock.patch.object(autonomy, "load_policy", return_value=self.p.policy):
            self.assertEqual(self.driver.font_context(), {"rows": [row]})
            runtime.font_check()
            for condition in ("runtime_refusal", "formal_profile"):
                for entry in ("prepare", "launch"):
                    with self.subTest(condition=condition, entry=entry):
                        runtime.native.NativeSession.reset_mock()
                        self.p.owner_active.reset_mock()
                        original_refusal = self.p.runtime_refusal
                        original_bound = copy.deepcopy(self.lease.bound)
                        try:
                            if condition == "runtime_refusal":
                                self.p.runtime_refusal = {"row": "P8"}
                            else:
                                self.lease.bound["profile"] = "Formal"
                                self.lease.bound["allowed"]["profiles"] = ["Formal"]
                            self.assertIsNone(self.driver.font_context())
                            self.assertEqual((folder / "x.swf").read_bytes(), swf_bytes)
                            self.assertEqual((folder / "fontconfig.txt").read_bytes(), config)
                            self.assertIsNone(ap.font_route_problem(self.p.policy[1], receipt, self.p.target, tick=self.p.tick))
                            with self.assertRaises(ap.Stop) as caught:
                                getattr(runtime, entry)("synthetic-runtime")
                            self.assertEqual((caught.exception.code, caught.exception.details),
                                             ("FONT_ROW_MISMATCH", {"reason": "LAUNCH_NOT_ADMITTED"}))
                            runtime.native.NativeSession.assert_not_called()
                            self.p.owner_active.assert_not_called()
                        finally:
                            self.p.runtime_refusal = original_refusal
                            self.lease.bound = original_bound

    def test_launch_rechecks_installed_bytes_before_native_session(self):
        runtime, row, folder, swf_bytes, config = self.runtime_with_font()
        with mock.patch.object(autonomy, "FONT_LAUNCH_ROW_SHA256", sha(autonomy._canonical(row))), \
                mock.patch.object(autonomy, "status", return_value=self.snapshot), \
                mock.patch.object(autonomy, "load_policy", return_value=self.p.policy):
            self.assertEqual(self.driver.font_context(), {"rows": [row]})
            runtime.font_check()
            for entry in ("prepare", "launch"):
                for path, original in ((folder / "x.swf", swf_bytes), (folder / "fontconfig.txt", config)):
                    with self.subTest(entry=entry, member=path.name):
                        runtime.native.NativeSession.reset_mock()
                        self.p.owner_active.reset_mock()
                        try:
                            path.write_bytes(original + b"x")
                            with self.assertRaises(ap.Stop) as caught:
                                getattr(runtime, entry)("synthetic-runtime")
                            self.assertEqual((caught.exception.code, caught.exception.details),
                                             ("FONT_ROW_MISMATCH", {"reason": "DISK_HASH"}))
                            runtime.native.NativeSession.assert_not_called()
                            self.p.owner_active.assert_not_called()
                        finally:
                            path.write_bytes(original)



def _null_inherited_tests(cls, base):
    for name in dir(base):
        if name.startswith("test"):
            setattr(cls, name, None)   # only the tests defined below run; the base class only supplies the fixture


import test_modops_localize_stages as _stages  # noqa: E402 (the module, not its TestCase classes: a class imported by name is discovered a second time)


class StageRuleTests(_stages.BuildTests):
    """The stage-level pieces on the stage fixture: the publish_build provider rule (T44) and the stage-entry re-hash (T59)."""

    def with_rows(self, rows):
        policy = dict(self.s.p.policy[1])
        policy["acquisition"] = {"font_swf_allowlist": rows}
        self.s.p.policy = (json.dumps(policy).encode("utf-8"), policy)

    def built(self, provider):
        manifest = {"font_target_coverage": {"summary": _stages.FULL_FONT}}
        if provider is not None:
            manifest["font_selection"] = {"config": {"provider": {"sha256": provider}}}
        with self.prepare(manifest=manifest):
            return self.build()

    def test_t44_with_font_rows_the_selection_must_name_a_pinned_fontconfig(self):
        config = config_for("x.swf")
        row = local_row({"Interface/x.swf": sha(b"x")}, config)
        for label, provider, state, reason in (("the pinned fontconfig", sha(config), "BUILT", None), ("another fontconfig", sha(b"other"), "NOT_ADMITTED", "FONT_NOT_QUALIFIED"),
                                               ("no provider recorded", None, "NOT_ADMITTED", "FONT_NOT_QUALIFIED")):
            with self.subTest(label):
                self.setUp()
                self.with_rows([row])
                doc = self.built(provider)
                self.assertEqual((doc["state"], doc["reason"]), (state, reason))
        with self.subTest("without rows the G4a rule stands unchanged"):
            self.setUp()
            doc = self.built(sha(b"anything"))
            self.assertEqual((doc["state"], doc["reason"]), ("BUILT", None))

    def test_t59_every_stage_entry_rehashes_the_installed_font_set(self):
        config = config_for("x.swf")
        swf_bytes = library()
        row = local_row({"Interface/x.swf": sha(swf_bytes)}, config)
        self.with_rows([row])
        target = self.root / "target"
        folder = target / "mods" / "Lib mod" / "Interface"
        folder.mkdir(parents=True)
        (folder / "x.swf").write_bytes(swf_bytes)
        (folder / "fontconfig.txt").write_bytes(config)
        receipt = {"mods": [{"folder": "Lib mod", "inventory": {"files": {"Interface/x.swf": [len(swf_bytes), sha(swf_bytes)], "Interface/fontconfig.txt": [len(config), sha(config)]},
                                                               "dirs": ["Interface"]}}], "modlist_priority": ["Lib mod"]}
        self.store.put("r/receipt.json", ap.canonical(receipt), "install")
        self.s.receipt_rel = "r/receipt.json"
        self.s.trial = types.SimpleNamespace(target=target)
        self.s.begin_stage()   # intact: no stop
        (folder / "x.swf").write_bytes(swf_bytes + b"x")
        with self.assertRaises(ap.Stop) as caught:
            self.s.begin_stage()
        self.assertEqual((caught.exception.code, caught.exception.terminal), ("FONT_ROW_MISMATCH", "HARD_STOP"))
        (folder / "x.swf").write_bytes(swf_bytes)
        (folder / "fontconfig.txt").write_bytes(config + b" ")
        with self.assertRaises(ap.Stop):
            self.s.begin_stage()


_null_inherited_tests(StageRuleTests, _stages.BuildTests)


if __name__ == "__main__":
    unittest.main()
