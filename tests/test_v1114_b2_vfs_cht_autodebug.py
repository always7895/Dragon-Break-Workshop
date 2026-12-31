import os, struct, tempfile, time, unittest, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, ROOT, ae, af, ain, at, md, modops, po, put, rbytes, rjson, rtxt, wjson
from _helpers import U32 as sid, group, plugin_bytes, record, sub, write_bsa, z
import modops_autodebug as ad
import modops_fastpath as fp
import modops_finalscan as fs
import modops_lstring as ls
import modops_model_translate as mt
import modops_shared as sh
import modops_translate as tr
import modops_uiqa as uiqa
import modops_vfs_engine as vfs


def _vmad_prop_str(script, prop, text):
    enc = lambda s: struct.pack('<H', len((b := s.encode('utf-8')))) + b
    return (
        struct.pack('<hhH', 5, 2, 1) + enc(script) + b'\x00'
        + struct.pack('<H', 1) + enc(prop) + b'\x02\x01' + enc(text)
    )


def _swf_edittext(text):
    txt = text.encode('utf-8') + b'\x00'
    # Tag 37 (DefineEditText): cid(2) + rect(nbits=0 -> 1B) + flags(0x80, 0x00) + empty varname(\x00) + initialText
    tp = struct.pack('<H', 1) + b'\x00\x80\x00\x00' + txt
    hdr = struct.pack('<H', (37 << 6) | len(tp)) if len(tp) < 63 else struct.pack('<HI', (37 << 6) | 63, len(tp))
    body = b'\x00' + struct.pack('<HH', 0, 1) + hdr + tp + struct.pack('<H', 0)
    return b'FWS\x09' + struct.pack('<I', 8 + len(body)) + body


def _make_pex_str(text):
    strs = [b'MyMCM', b'OnConfigInit', b'AddHeaderOption', b'self', b'::nonevar', text.encode('utf-8')]
    head = bytes((0xFA, 0x57, 0xC0, 0xDE, 3, 2, 0, 1)) + b'\0' * 8 + b''.join(
        struct.pack('>H', len(n)) + n for n in (b'x.psc', b'user', b'pc')
    )
    ins = struct.pack('>B', 23) + b''.join(
        struct.pack('>BH', k, v) if k in (1, 2) else struct.pack('>Bi', k, v)
        for k, v in ((1, 2), (1, 3), (1, 4), (3, 1), (2, 5))
    )
    body = (
        struct.pack('>H', len(strs)) + b''.join(struct.pack('>H', len(s)) + s for s in strs)
        + b'\x00' + struct.pack('>HHHIHHIHH', 0, 1, 0, 0, 0, 0, 0, 0, 0)
        + struct.pack('>HHHH', 0, 1, 0, 1)
        + struct.pack('>HHHIBHHH', 1, 0, 0, 0, 0, 0, 0, 1) + ins
    )
    return head + body


def _valid_nif(tex_path='textures\\clutter\\Bucket02.dds'):
    tb = tex_path.encode('cp1252')
    ts = b'BSShaderTextureSet\x00' + struct.pack('<II', 1, len(tb)) + tb
    hdr = b'Gamebryo File Format, Version 20.2.0.7\n'
    # ver=0x14020007, endian=1, uver=12, nblk=1, uv2=83, 3 short strings, 1 block type, type index 0, block size=len(ts)
    btype = b'NiNode'
    meta = (
        struct.pack('<IBIII', 0x14020007, 1, 12, 1, 83)
        + b'\x00\x00\x00'
        + struct.pack('<HI', 1, len(btype)) + btype
        + struct.pack('<HI', 0, len(ts))
    )
    return hdr + meta + ts


def _corrupt_nif_zero_blocks():
    return b'Gamebryo File Format, Version 20.2.0.7\n' + struct.pack('<IBII', 0x14020007, 1, 12, 0) + b'\x00' * 32


def _corrupt_nif_truncated_blocks():
    hdr = b'Gamebryo File Format, Version 20.2.0.7\n'
    btype = b'NiNode'
    meta = (
        struct.pack('<IBIII', 0x14020007, 1, 12, 1, 83)
        + b'\x00\x00\x00'
        + struct.pack('<HI', 1, len(btype)) + btype
        + struct.pack('<HI', 0, 999999)
    )
    return hdr + meta + b'\x00' * 16


def _pack_strings(entries_dict):
    return tr._build_strings_table([(sid, txt.encode('utf-8') + b'\x00') for sid, txt in entries_dict.items()])


def _loc_plugin(groups, *, masters=()):
    raw = bytearray(plugin_bytes(groups, masters=masters))
    struct.pack_into('<I', raw, 8, struct.unpack_from('<I', raw, 8)[0] | 0x80)
    return bytes(raw)


def _grup_raw(label_bytes, gtype, body):
    return b'GRUP' + struct.pack('<I4sIII', 24 + len(body), label_bytes, gtype, 0, 0) + body


def _valid_ess():
    hdr = bytearray(struct.pack('<II', 12, 1))
    for s in (b'Hero', b'Whiterun', b'00.00.01', b'NordRace'):
        hdr += struct.pack('<H', len(s)) + s
    hdr += struct.pack('<IH', 1, 0) + b'\x00' * 12 + struct.pack('<IIH', 1, 1, 1)
    # Build minimal v12 header layout matching parse_ess_masters strict_v12
    p_info = struct.pack('<BI', 78, 3) + bytes([0]) + struct.pack('<H', 0)
    packed = zlib.compress(p_info)
    raw = bytearray(b'TESV_SAVEGAME')
    h2 = (
        struct.pack('<II', 12, 1)
        + struct.pack('<H', 4) + b'Hero'
        + struct.pack('<I', 1)
        + struct.pack('<H', 8) + b'Whiterun'
        + struct.pack('<H', 8) + b'00.00.01'
        + struct.pack('<H', 8) + b'NordRace'
        + struct.pack('<HffQIIH', 0, 0.0, 100.0, 0, 1, 1, 1)
    )
    raw += struct.pack('<I', len(h2)) + h2 + b'\x00\x00\x00\x00'
    raw += struct.pack('<II', len(p_info), len(packed)) + packed
    return bytes(raw)


class B2VfsChtAutoDebugTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)

    def test_1_watched_and_fastpath_absent_mods_and_symlink_guard(self):
        put(self.mp('InstalledMod') / '.modops-install.json', '{"name":"InstalledMod"}')
        put(self.pf('modlist.txt'), '+InstalledMod\n')
        put(self.pf('plugins.txt'), '*Skyrim.esm\n')
        put(self.pf('loadorder.txt'), 'Skyrim.esm\n')
        entries = [self.entry('InstalledMod'), self.entry('DeferredMod')]
        meta, files = vfs.watched(self.ctx, entries)
        ae(['deferredmod'], meta.get('absent_mods'))
        ain('receipt/InstalledMod', files)
        fp.seal(self.ctx, entries, tested=True)
        at(fp.current(self.ctx, entries, requires_install=lambda c, e: False))
        af(fp.untested(self.ctx))
        # Installing the deferred mod immediately invalidates fastpath!
        md(self.mp('DeferredMod'))
        af(fp.current(self.ctx, entries, requires_install=lambda c, e: False))
        at(fp.untested(self.ctx))
        # Symlink / junction guard still fails closed with OSError!
        with mock.patch.object(Path, 'is_symlink', autospec=True,
                               side_effect=lambda p: p.name == 'DeferredMod'):
            with self.assertRaises(OSError):
                vfs.watched(self.ctx, entries)

    def test_2_looks_inline4_tokens_and_lstring_classification(self):
        for tok in (b'...\x00', b'???\x00', b'---\x00', b'75%\x00', b'+10\x00', b'-10\x00', b'120\x00', b'20x\x00'):
            at(vfs._looks_inline4(tok), f'expected inline4: {tok!r}')
        af(vfs._looks_inline4(sid(0x1A2B3C)))
        af(vfs._looks_inline4(sid(7)))
        af(vfs._looks_inline4(b'101\x00', localized=True))
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            p_ok = d / 'nonloc_tokens.esp'
            p_ok.write_bytes(plugin_bytes([group(b'MISC', [
                record(b'MISC', 0x800 + i, [sub(b'FULL', tok)])
                for i, tok in enumerate((b'...\x00', b'--\x00', b'75%\x00', b'+10\x00', b'120\x00'))
            ])], localized=False))
            ae('ok', ls.classify(ls.scan_plugin(p_ok)))
            p_bad = d / 'nonloc_sid.esp'
            p_bad.write_bytes(plugin_bytes([group(b'MISC', [
                record(b'MISC', 0x800, [sub(b'FULL', sid(0x1A2B3C))])
            ])], localized=False))
            ae('ids_in_nonlocalized', ls.classify(ls.scan_plugin(p_bad)))
            p_loc = d / 'loc_num_sid.esp'
            p_loc.write_bytes(plugin_bytes([group(b'MISC', [
                record(b'MISC', 0x800, [sub(b'FULL', b'101\x00')])
            ])], localized=True))
            ae('ok', ls.classify(ls.scan_plugin(p_loc)))

    def test_3_localized_qust_vmad_unification_preserves_lstring_ids(self):
        tbl = ls.build_table([
            (1, ls.encode_entry('strings', '任務標題'.encode('utf-8'))),
            (2, ls.encode_entry('strings', '目標描述'.encode('utf-8'))),
        ])
        qust_rec = record(b'QUST', 0x800, [
            sub(b'EDID', b'MyLocQuest\x00'),
            sub(b'FULL', sid(1)),
            sub(b'NNAM', sid(2)),
            sub(b'VMAD', _vmad_prop_str('MyQuestScript', 'ModName', '自定義指南針')),
        ])
        put(self.mp('LocMod') / 'LocQuest.esp', plugin_bytes([group(b'QUST', [qust_rec])], localized=True))
        put(self.mp('LocMod') / 'Strings/LocQuest_English.STRINGS', tbl)
        put(self.pf('modlist.txt'), '+LocMod\n')
        put(self.pf('plugins.txt'), '*LocQuest.esp\n')
        put(self.pf('loadorder.txt'), 'LocQuest.esp\n')
        sc = tr.scan_profile(self.ctx)
        out_esp = self.mo2 / 'mods/ModOps - CHT Fill/ModOps - CHT Fill.esp'
        rep = tr.build_cht_fill(self.ctx, {}, out_esp, scan=sc)
        ae(1, len(rep['files']))
        fill_path = Path(rep['files'][0]['path'])
        fill_bytes = rbytes(fill_path)
        hdr = tr.read_tes4(fill_bytes, len(fill_bytes))
        at(bool(hdr['flags'] & 0x80), 'localized flag 0x80 must be preserved on VMAD-only localized fill')
        ae('ok', ls.classify(ls.scan_plugin(fill_path)))
        ain('自訂羅盤'.encode('utf-8'), fill_bytes)
        ain(sub(b'FULL', sid(1)), fill_bytes)
        ain(sub(b'NNAM', sid(2)), fill_bytes)
        # Neon C1: companion _english and _chinese .{strings,dlstrings,ilstrings} MUST be emitted for 0x80 fill
        for lg_ in ('english', 'chinese'):
            for kind in ('strings', 'dlstrings', 'ilstrings'):
                cp_f = fill_path.parent / f'Strings/{fill_path.stem}_{lg_}.{kind}'
                at(cp_f.is_file(), f'missing companion string table {cp_f}')
        # Verify final winners resolves LString IDs natively from the fill ESP own .STRINGS with 0 fallback
        put(self.pf('modlist.txt'), '+ModOps - CHT Fill\n+LocMod\n')
        put(self.pf('plugins.txt'), f'*LocQuest.esp\n*{fill_path.name}\n')
        put(self.pf('loadorder.txt'), f'LocQuest.esp\n{fill_path.name}\n')
        sc_after = tr.scan_profile(self.ctx, validated_targets=rep['validated_targets'])
        ver = fs.verify_final_winners(self.ctx, scan=sc_after)
        ae((0, 0), (ver['counts'].get('english_left', 0), ver['counts'].get('taiwan_unify_left', 0)))
        af(any('UNVERIFIED_FILL_OVERRIDE' in str(p) for p in ver['gate_problems']), ver['gate_problems'])
        # Negative: deleting companion .STRINGS must cause unresolved LString IDs (NO master-table fallback!)
        (fill_path.parent / f'Strings/{fill_path.stem}_english.strings').unlink()
        sc_broken = tr.scan_profile(self.ctx)
        at(sc_broken.report['overall']['unresolved'] >= 2, f'expected unresolved LStrings without companion table: {sc_broken.report["overall"]}')
        # Negative: localized WEAP FULL inline fill must still be refused
        weap_path = self.mp('LocMod') / 'LocWeap.esp'
        put(weap_path, plugin_bytes([group(b'WEAP', [
            record(b'WEAP', 0x801, [sub(b'EDID', b'W1\x00'), sub(b'FULL', sid(1))])
        ])], localized=True))
        weap_parsed = tr.read_plugin_text(weap_path)
        w_res = tr._fill_one(
            {'name': 'LocWeap.esp', 'mod': 'LocMod', 'path': weap_path, 'record': weap_parsed},
            [(0, {'origin': 'locweap.esp', 'object_id': 0x801, 'record': 'WEAP', 'subrecord': 'FULL', 'n': 0, 'text': 'Iron Sword', 'surface': 'plugin'}, '鐵劍')],
            {('locweap.esp', 0x801): weap_path},
            load_order=['LocWeap.esp'],
        )
        ae(0, w_res['records'])
        at(any('localized inline record type not audited' in s['reason'] for s in w_res['skipped']))

    def test_4_cp950_mcm_heal_pex_oar_cht_unify_and_ja_strings(self):
        # CP950-encoded already-CHT MCM config -> healed to clean UTF-8 with 0 mojibake & 0 unverified overrides
        mcm_text = '{"modName": "測試模組", "displayName": "自訂選項"}'
        cp950_raw = mcm_text.encode('cp950')
        af(tr._decode_utf8(cp950_raw) is not None)
        put(self.mp('McmMod') / 'MCM/Config/TestMod/config.json', cp950_raw)
        put(self.pf('modlist.txt'), '+McmMod\n')
        put(self.pf('plugins.txt'), '*Skyrim.esm\n')
        put(self.pf('loadorder.txt'), 'Skyrim.esm\n')
        sc = tr.scan_profile(self.ctx)
        fill_dir = self.mp('ModOps - CHT Fill')
        rep = tr.build_cht_fill(self.ctx, {}, fill_dir / 'ModOps - CHT Fill.esp', scan=sc)
        out_mcm = fill_dir / 'MCM/Config/TestMod/config.json'
        at(out_mcm.is_file(), 'expected encoding-healed MCM file in CHT Fill')
        at(tr._decode_utf8(rbytes(out_mcm)) is not None)
        put(self.pf('modlist.txt'), '+ModOps - CHT Fill\n+McmMod\n')
        sc_after = tr.scan_profile(self.ctx, validated_targets=rep['validated_targets'])
        ver = fs.verify_final_winners(self.ctx, scan=sc_after)
        ae(0, ver['counts'].get('mojibake', 0))
        ae([], ver['mojibake_samples'])
        af(any('UNVERIFIED_FILL_OVERRIDE' in str(p) for p in ver['gate_problems']))
        # .pex already-CHT Mainland unification
        pex_out, pex_chg = tr.fill_pex_notifications(_make_pex_str('自定義指南針'), 'MyMCM', {})
        ae({'自定義指南針': '自訂羅盤'}, pex_chg)
        ain('自訂羅盤'.encode('utf-8'), pex_out)
        # OAR already-CHT Mainland unification
        put(self.mp('McmMod') / 'meshes/actors/character/animations/OpenAnimationReplacer/Pack/1/config.json',
            '{"name": "網絡反饋", "description": "當前計劃"}\n')
        oar = tr.build_oar_cht_overlay(self.ctx, {})
        ae(1, len(oar['written']))
        oar_doc = rjson(self.mp(tr.CHT_OAR_MOD) / oar['written'][0])
        ae(('網路回饋', '目前計畫'), (oar_doc['name'], oar_doc['description']))
        # Japanese kana lookup in localized .STRINGS
        ja_tbl = ls.build_table([(1, ls.encode_entry('strings', 'こんにちは世界'.encode('utf-8')))])
        ja_out, ja_chg = tr.fill_strings(ja_tbl, 'strings', {}, ja_map={'こんにちは世界': '你好世界'})
        ae({1: '你好世界'}, ja_chg)
        ain('你好世界'.encode('utf-8'), ja_out)

    def test_5_plugins_loadorder_sync_and_grass_anchor(self):
        # 5a: _localize_swf_overlay syncs plugins.txt AND loadorder.txt on add & remove
        put(self.pf('plugins.txt'), '*Skyrim.esm\n*Base.esp\n')
        put(self.pf('loadorder.txt'), 'Skyrim.esm\nBase.esp\n')
        swf = self.mp('UiMod') / 'Interface/test.swf'
        put(swf, _swf_edittext('Iron Sword'))
        tr._localize_swf_overlay(self.ctx, {'Interface/test.swf': swf}, {'Iron Sword': '鐵劍'})
        ain('*ModOps_CHT_Overrides.esp', rtxt(self.pf('plugins.txt')).splitlines())
        ain('ModOps_CHT_Overrides.esp', rtxt(self.pf('loadorder.txt')).splitlines())
        tr._localize_swf_overlay(self.ctx, {}, {})
        af('*ModOps_CHT_Overrides.esp' in rtxt(self.pf('plugins.txt')))
        af('ModOps_CHT_Overrides.esp' in rtxt(self.pf('loadorder.txt')))
        # 5b: reverse_mast_bisect & recover_bisect_journal sync loadorder.txt
        put(self.mp('ModA') / 'ModA.esp', plugin_bytes([]))
        put(self.mp('ModB') / 'ModB.esp', plugin_bytes([]))
        put(self.pf('modlist.txt'), '+ModB\n+ModA\n')
        put(self.pf('plugins.txt'), '*Skyrim.esm\n*ModA.esp\n*ModB.esp\n')
        put(self.pf('loadorder.txt'), 'Skyrim.esm\nModA.esp\nModB.esp\n')
        seen_sync = []
        def probe(_sm, _sp):
            pl = [l[1:] for l in rtxt(self.pf('plugins.txt')).splitlines() if l.startswith('*')]
            lo = [l.strip() for l in rtxt(self.pf('loadorder.txt')).splitlines() if l.strip()]
            at(all(p in lo for p in pl), f'loadorder missing active plugins: pl={pl} lo={lo}')
            idxs = [lo.index(p) for p in pl]
            ae(sorted(idxs), idxs, 'loadorder order mismatch')
            seen_sync.append((pl, lo))
            return 'ModB.esp' in pl
        res = ad.reverse_mast_bisect(self.ctx, ['ModA', 'ModB'], probe_fn=probe, max_launches=3)
        at(bool(seen_sync) and res['culprit'] == 'ModB')
        ae('Skyrim.esm\nModA.esp\nModB.esp\n', rtxt(self.pf('loadorder.txt')))
        # Journal recovery restores loadorder.txt
        wjson(self.pf(ad.BISECT_JOURNAL), {'modlist.txt': '+ModA\n', 'plugins.txt': '*Skyrim.esm\n', 'loadorder.txt': 'Skyrim.esm\nModA.esp\n'})
        put(self.pf('loadorder.txt'), 'CORRUPTED\n')
        at(ad.recover_bisect_journal(self.ctx))
        ae('Skyrim.esm\nModA.esp\n', rtxt(self.pf('loadorder.txt')))
        # 5c: Deterministic Grass Cache anchor below LOD/post-patch tail in write_profile
        for m in ('BaseMod', 'TransA', 'DynDOLOD_Output', 'Grass Cache'):
            md(self.mp(m))
        put(self.pf('modlist.txt'), '+Grass Cache\n+DynDOLOD_Output\n+TransA\n+BaseMod\n')
        ents = [self.entry('BaseMod'), self.entry('TransA', category='Translation'),
                self.entry('DynDOLOD_Output', kind='generated'), self.entry('Grass Cache', kind='generated')]
        modops.write_profile(self.ctx, ents, keep_plugin_order=True)
        ml_rows = [l[1:] for l in rtxt(self.pf('modlist.txt')).splitlines() if l.startswith('+')]
        at(ml_rows.index('Grass Cache') > ml_rows.index('DynDOLOD_Output'),
           f'Grass Cache must stay anchored below DynDOLOD_Output tail: {ml_rows}')

    def test_6_autodebug_1strike_asset_attribution_corrupt_save_and_settle(self):
        # 6a: 1-strike direct fault vs 2-strike stack heuristic
        put(self.mp('BadMod') / 'SKSE/Plugins/BadMod.dll', b'MZ\x00\x00bad')
        put(self.pf('modlist.txt'), '+BadMod\n')
        put(self.pf('plugins.txt'), '*Skyrim.esm\n')
        entries = [self.entry('BadMod')]
        # Heuristic stack-only: strike 1 does NOT quarantine, strike 2 DOES
        dx_s = {'stack_source': 'S', 'stack_dlls': ['BadMod.dll']}
        ae(None, ad.auto_quarantine_crash_dll(self.ctx, dict(dx_s), entries))
        ae('BadMod', ad.auto_quarantine_crash_dll(self.ctx, dict(dx_s), entries))
        # Direct RIP fault on fresh mod: quarantines immediately on strike 1 AND disables in modlist.txt!
        put(self.mp('RipMod') / 'SKSE/Plugins/RipMod.dll', b'MZ\x00\x00rip')
        put(self.pf('modlist.txt'), '+RipMod\n+BadMod\n')
        entries.append(self.entry('RipMod'))
        ae('RipMod', ad.auto_quarantine_crash_dll(self.ctx, {'rip': 'RipMod.dll+0x1234', 'evidence_type': 'SKSE_DLL_FAULT'}, entries))
        ain('-RipMod', rtxt(self.pf('modlist.txt')).splitlines())
        # 6b: CrashLogger .nif path attribution (2-strike culprit mod vs PGPatcher Output stale_tool; STACK section ignored)
        put(self.mp('MeshMod') / 'meshes/actors/broken.nif', b'bad')
        put(self.mp('PGPatcher Output') / 'meshes/clutter/pg_broken.nif', b'bad')
        put(self.pf('modlist.txt'), '+PGPatcher Output\n+MeshMod\n')
        entries.extend([self.entry('MeshMod'), self.entry('PGPatcher Output')])
        ae([], ad.extract_crash_assets('REGISTERS:\n  RAX 0x0\nSTACK:\n  [RSP+8] "data\\meshes\\actors\\broken.nif"\n'))
        dx_m = {'log_text': 'PROBABLE CALL STACK:\n  BSFadeNode "data\\meshes\\actors\\broken.nif"'}
        ae(None, ad.auto_quarantine_crash_dll(self.ctx, dict(dx_m), entries))
        ae('MeshMod', ad.auto_quarantine_crash_dll(self.ctx, dx_m, entries))
        ae('CULPRIT_MOD', dx_m['asset_culprit']['status'])
        ain('-MeshMod', rtxt(self.pf('modlist.txt')).splitlines())
        dx_pg = {'log_text': 'PROBABLE CALL STACK:\n  NiNode "data\\meshes\\clutter\\pg_broken.nif"'}
        ae(None, ad.auto_quarantine_crash_dll(self.ctx, dx_pg, entries))
        ae('pgpatcher', dx_pg.get('stale_tool'))
        # 6c: Corrupt save isolation
        sdir = self.pf('saves')
        good_s = put(sdir / 'Save1.ess', _valid_ess())
        bad_s = put(sdir / 'Save2.ess', b'NOT_A_VALID_SAVE')
        bad_sk = put(sdir / 'Save2.skse', b'BAD_SKSE')
        os.utime(good_s, (1000, 1000))
        os.utime(bad_s, (2000, 2000))
        os.utime(bad_sk, (2000, 2000))
        iso = vfs.isolate_corrupt_latest_save(self.ctx)
        ae(1, len(iso))
        ae('Save2.ess', iso[0]['save'])
        at(good_s.is_file() and not bad_s.exists() and not bad_sk.exists())
        at((self.ctx.backup / 'corrupt-saves/Save2.ess').is_file())
        # 6d: SKSE-DLL-keyed first_start_key
        put(self.pf('modlist.txt'), '+RipMod\n+PGPatcher Output\n+MeshMod\n')
        k1 = modops.first_start_key(self.ctx)
        put(self.mp('MeshMod') / 'meshes/extra.nif', b'x')
        ae(k1, modops.first_start_key(self.ctx), 'non-DLL edit should not invalidate SKSE-DLL first_start_key')
        put(self.mp('RipMod') / 'SKSE/Plugins/RipMod.dll', b'MZ\x00\x00updated')
        at(modops.first_start_key(self.ctx) != k1, 'SKSE DLL edit must invalidate first_start_key')
        # 6e: Event-driven settle_wait exits well below 6.0s when frame grid stabilizes
        slept, now = [], [0.0]
        def fake_sleep(s):
            slept.append(s)
            now[0] += s
        inv_open = [False]
        sender = mock.Mock()
        sender.guard = lambda: None
        def fake_tap(key, *_a, **_k):
            if key == uiqa.DIRECT['inventory']:
                inv_open[0] = True
            elif key == 'Escape':
                inv_open[0] = False
        sender.key.side_effect = fake_tap
        native = mock.Mock()
        def fake_req(cmd, **_k):
            if cmd == 'state':
                return {'ok': True, 'ready': True, 'menu_blocked': inv_open[0], 'inventory_menu_open': inv_open[0],
                        'magic_menu_open': False, 'map_menu_open': False, 'tween_menu_open': False,
                        'stats_menu_open': False, 'favorites_menu_open': False, 'crafting_menu_open': False,
                        'container_menu_open': False, 'journal_menu_open': False, 'sitting': False}
            return {'ok': True}
        native.request.side_effect = fake_req
        uiqa.run_ui_checks(
            sender, native, lambda name: {'path': f'{name}.png', 'image': {'grid': [10.0] * 144}},
            judge=lambda *_a, **_k: {'status': 'PASS'}, profile_dir=self.ctx.profile_dir,
            health_check=lambda: None, phase='menus', sleep=fake_sleep, clock=lambda: now[0],
            again=('inventory',),
        )
        at(any(s == 0.25 for s in slept) and not any(s >= 5.0 for s in slept),
           f'expected early settle exit via 0.25s polls without 6s sleep, slept={slept}')

    def test_7_texture_qa_two_tier_sha_cache_and_corrupt_nif_gate(self):
        put(self.mp('TexMod') / 'textures/clutter/Bucket02.dds', b'DDS ')
        nif_p = put(self.mp('TexMod') / 'meshes/clutter/bucket02b.nif', _valid_nif())
        put(self.pf('modlist.txt'), '+TexMod\n')
        put(self.pf('plugins.txt'), '*Skyrim.esm\n')
        entries = [self.entry('TexMod')]
        r1 = vfs.texture_qa(self.ctx, entries)
        ae((0, 1, 0, 0), (r1['cache_hits'], r1['cache_misses'], r1['purple_count'], r1['nif_corrupt_count']))
        # Touch mtime_ns (byte-identical regenerated NIF): L2 SHA-256 cache hit, ZERO texture_slots calls!
        st = nif_p.stat()
        os.utime(nif_p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        with po(vfs, 'texture_slots', wraps=vfs.texture_slots) as spy:
            r2 = vfs.texture_qa(self.ctx, entries)
        ae((1, 0, 0), (r2['cache_hits'], r2['cache_misses'], spy.call_count))
        # Corrupt Gamebryo NIF headers (zero blocks + truncated block_sizes)
        put(self.mp('TexMod') / 'meshes/clutter/corrupt_zero.nif', _corrupt_nif_zero_blocks())
        put(self.mp('TexMod') / 'meshes/clutter/corrupt_trunc.nif', _corrupt_nif_truncated_blocks())
        r3 = vfs.texture_qa(self.ctx, entries)
        ae(2, r3['nif_corrupt_count'])
        bad_rows = [r for r in r3['rows'] if r.get('nif_corrupt')]
        ae(2, len(bad_rows))
        at(all(r['status'] == 'NIF_CORRUPT' for r in bad_rows))
        # Carbon HIGH-6: purple_gate MUST FAIL when nif_corrupt_count > 0 even if purple_count == 0
        ae('FAIL', vfs.purple_gate(r3)['status'])
        # Carbon R2-HIGH-1: run_texture_qa MUST preserve purple_gate == 'FAIL' on NIF_CORRUPT even when purple_outside_allowlist == 0
        r3_qa = modops.run_texture_qa(self.ctx, entries)
        ae((2, 0, 'FAIL'), (r3_qa['nif_corrupt_count'], r3_qa['purple_outside_allowlist'], r3_qa['purple_gate']))

    def test_8_pgpatcher_purple_prune_bsa_fallback(self):
        out = md(self.mp('PGPatcher Output'))
        mod_bsa = md(self.mp('KGToolsMod'))
        mod_loose = md(self.mp('LooseOnlyMod'))
        mod_orphan = md(self.mp('OrphanBsaMod'))
        # Meshes all referenced by PGPatcher.esp (MODL) and missing their texture in PGPatcher Output
        rel_kg = 'meshes/clutter/books/bcsllsebookstandard.nif'
        rel_gd = 'meshes/clutter/books/game_bsa_book.nif'
        rel_no = 'meshes/clutter/books/no_bsa_book.nif'
        rel_or = 'meshes/clutter/books/orphan_bsa_book.nif'
        rel_tx = 'meshes/clutter/books/textures_bsa_book.nif'
        rel_in = 'meshes/clutter/books/inactive_data_bsa_book.nif'
        bad_nif = _valid_nif('textures\\missing\\placeholder.dds')
        for r in (rel_kg, rel_gd, rel_no, rel_or, rel_tx, rel_in):
            put(out / r, bad_nif)
        put(out / 'PGPatcher.esp', plugin_bytes([group(b'BOOK', [
            record(b'BOOK', 0x800 + i, [sub(b'MODL', r.replace('meshes/', '').replace('/', '\\').encode('ascii') + b'\x00')])
            for i, r in enumerate((rel_kg, rel_gd, rel_no, rel_or, rel_tx, rel_in))
        ])]))
        # Active mod BSA provides rel_kg; game Skyrim - Meshes0.bsa provides rel_gd; loose-only mod has rel_no;
        # unloaded orphan BSA has rel_or; - Textures.bsa has rel_tx; inactive Data BSA has rel_in
        put(mod_bsa / 'KGTools.esp', plugin_bytes([]))
        write_bsa(mod_bsa / 'KGTools.bsa', {rel_kg: bad_nif})
        write_bsa(mod_bsa / 'KGTools - Textures.bsa', {rel_tx: bad_nif})
        write_bsa(md(self.ctx.game / 'Data') / 'Skyrim - Meshes0.bsa', {rel_gd: bad_nif})
        write_bsa(md(self.ctx.game / 'Data') / 'InactiveDataMod.bsa', {rel_in: bad_nif})
        put(mod_loose / rel_no, bad_nif)
        write_bsa(mod_orphan / 'OrphanUnloaded.bsa', {rel_or: bad_nif})
        put(self.pf('modlist.txt'), '+PGPatcher Output\n+KGToolsMod\n+LooseOnlyMod\n+OrphanBsaMod\n')
        put(self.pf('plugins.txt'), '*Skyrim.esm\n*KGTools.esp\n*PGPatcher.esp\n')
        entries = [self.entry(m) for m in ('PGPatcher Output', 'KGToolsMod', 'LooseOnlyMod', 'OrphanBsaMod')]
        pruned = modops._prune_pgpatcher_purple(self.ctx, out, entries)
        ae(2, pruned)
        af((out / rel_kg).exists(), 'active mod BSA fallback must allow pruning esp-referenced PGPatcher purple NIF')
        af((out / rel_gd).exists(), 'game Skyrim - *.bsa fallback must allow pruning esp-referenced PGPatcher purple NIF')
        at((out / rel_no).is_file(), 'esp-referenced NIF with only unverified loose copy must NOT be pruned')
        at((out / rel_or).is_file(), 'esp-referenced NIF present only in unloaded orphan BSA must NOT be pruned')
        at((out / rel_tx).is_file(), 'esp-referenced NIF present only in - Textures.bsa must NOT be pruned')
        at((out / rel_in).is_file(), 'esp-referenced NIF present only in inactive game/Data BSA must NOT be pruned')

    def test_9_track2_review_regressions(self):
        # 9a: Carbon CRITICAL-1 / Neon H1: visit_fits & second_attempt_fits must be None when budget is None
        import ast
        wq_tree = ast.parse(rtxt(ROOT / 'tools/modops_worldqa.py'))
        for kw_name in ('second_attempt_fits', 'visit_fits'):
            kws = [kw.value for n in ast.walk(wq_tree) if isinstance(n, ast.Call) for kw in n.keywords if kw.arg == kw_name]
            at(bool(kws), f'missing {kw_name} callsite in modops_worldqa.py')
            for val in kws:
                af(isinstance(val, ast.Lambda), f'{kw_name} must not be an unconditional truthy lambda')
        # 9b: Carbon MEDIUM-4: watched() raises OSError on dangling symlink while recording absent non-link dir
        md(self.mp('GoodMod'))
        put(self.pf('modlist.txt'), '+GoodMod\n')
        entries = [self.entry('GoodMod'), self.entry('AbsentMod')]
        meta, _ = vfs.watched(self.ctx, entries)
        ae(['absentmod'], meta.get('absent_mods'))
        dangling_entries = [self.entry('GoodMod'), self.entry('DanglingLink')]
        with po(vfs, 'is_link', se=lambda p: Path(p).name == 'DanglingLink'):
            with self.assertRaises(OSError):
                vfs.watched(self.ctx, dangling_entries)
        # 9c: Carbon HIGH-7: isolate_corrupt_latest_save must NOT quarantine a valid save on PermissionError
        sdir = self.pf('saves')
        valid_s = put(sdir / 'LockedSave.ess', _valid_ess())
        with po(vfs, 'rbytes', se=PermissionError('locked by game')):
            ae([], vfs.isolate_corrupt_latest_save(self.ctx))
        at(valid_s.is_file(), 'PermissionError must not quarantine a valid save')
        # 9d: Carbon R2-MEDIUM-1: _scan_cht_folder sees in-place nested file edit without dir mtime change
        tr_file = put(self.mp('GoodMod') / 'Interface/Translations/Demo_english.txt', 'a\tb\n')
        s1, _ = modops._scan_cht_folder(('GoodMod', self.mp('GoodMod'), False))
        put(tr_file, 'a\tb_updated_longer\n')
        s2, _ = modops._scan_cht_folder(('GoodMod', self.mp('GoodMod'), False))
        at(s1 != s2, '_scan_cht_folder must detect in-place nested file overwrites')
        # 9e: Carbon R2-HIGH-2: cross-plugin localized StringID=1 collision on winning CELL parent in vmad_only fill
        # Master M.esm defines CELL 0x00000800; PluginB (0x80) overrides CELL 0x00000800 with FULL sid=1 ("白漫城");
        # PluginA (0x80) has QUST 0x01000810 FULL sid=1 ("甲任務") + VMAD Mainland CHT, AND REFR 0x01000820 inside CELL 0x00000800 with VMAD Mainland CHT
        cell_base = record(b'CELL', 0x800, [sub(b'EDID', b'TestCell\x00'), sub(b'DATA', b'\x01\x00')])
        put(self.mp('BaseM') / 'M.esm', plugin_bytes([group(b'CELL', [
            _grup_raw(struct.pack('<I', 0), 2, _grup_raw(struct.pack('<I', 0), 3, cell_base))
        ])]))
        cell_b = record(b'CELL', 0x800, [sub(b'EDID', b'TestCell\x00'), sub(b'FULL', struct.pack('<I', 1)), sub(b'DATA', b'\x01\x00')])
        put(self.mp('ModB') / 'PluginB.esp', _loc_plugin([group(b'CELL', [
            _grup_raw(struct.pack('<I', 0), 2, _grup_raw(struct.pack('<I', 0), 3, cell_b))
        ])], masters=['M.esm']))
        put(self.mp('ModB') / 'Strings/PluginB_english.strings', _pack_strings({1: '白漫城'}))
        put(self.mp('ModB') / 'Strings/PluginB_chinese.strings', _pack_strings({1: '白漫城'}))
        qust_a = record(b'QUST', 0x01000810, [
            sub(b'EDID', b'TestQuestA\x00'), sub(b'FULL', struct.pack('<I', 1)),
            sub(b'VMAD', _vmad_prop_str('MyScript', 'ModName', '自定義指南針'))
        ])
        refr_a = record(b'REFR', 0x01000820, [
            sub(b'EDID', b'TestRefA\x00'), sub(b'NAME', struct.pack('<I', 0x14)),
            sub(b'VMAD', _vmad_prop_str('RefScript', 'ModName', '自定義指南針'))
        ])
        cell_a = record(b'CELL', 0x800, [sub(b'EDID', b'TestCell\x00'), sub(b'DATA', b'\x01\x00')])
        cell_children = _grup_raw(struct.pack('<I', 0x800), 6, _grup_raw(struct.pack('<I', 0x800), 9, refr_a))
        put(self.mp('ModA') / 'PluginA.esp', _loc_plugin([
            group(b'QUST', [qust_a]),
            group(b'CELL', [_grup_raw(struct.pack('<I', 0), 2, _grup_raw(struct.pack('<I', 0), 3, cell_a + cell_children))]),
        ], masters=['M.esm']))
        put(self.mp('ModA') / 'Strings/PluginA_english.strings', _pack_strings({1: '甲任務'}))
        put(self.mp('ModA') / 'Strings/PluginA_chinese.strings', _pack_strings({1: '甲任務'}))
        put(self.pf('modlist.txt'), '+ModB\n+ModA\n+BaseM\n')
        put(self.pf('plugins.txt'), '*M.esm\n*PluginA.esp\n*PluginB.esp\n')
        with mock.patch.dict(tr._SUBS, {b'REFR': tr._SUBS[b'REFR'] | {b'VMAD'}}):
            sc_col = tr.scan_profile(self.ctx)
            fill_dir = self.mp(tr.FILL_MOD)
            built_col = tr.build_cht_fill(self.ctx, {}, fill_dir / tr.FILL_NAME, scan=sc_col)
            ae(1, len(built_col['files']))
            fp_col = Path(built_col['files'][0]['path'])
            # Check companion strings table contains BOTH '甲任務' (sid=1) AND '白漫城' (distinct remapped sid != 1)
            comp_tbl = tr.parse_strings(rbytes(fill_dir / f'Strings/{fp_col.stem}_chinese.strings'), 'strings')
            ae(2, len(comp_tbl), f'expected 2 distinct companion strings without sid=1 collision, got {comp_tbl}')
            ae('甲任務', tr.decode_text(comp_tbl[1]))
            other_sids = [sid for sid in comp_tbl if sid != 1]
            ae(1, len(other_sids))
            ae('白漫城', tr.decode_text(comp_tbl[other_sids[0]]))
            # Verify final winners resolves both records with 0 UNVERIFIED_FILL_OVERRIDE and 0 taiwan_unify_left
            put(self.pf('modlist.txt'), f'+{tr.FILL_MOD}\n+ModB\n+ModA\n+BaseM\n')
            put(self.pf('plugins.txt'), f'*M.esm\n*PluginA.esp\n*PluginB.esp\n*{fp_col.name}\n')
            put(self.pf('loadorder.txt'), f'M.esm\nPluginA.esp\nPluginB.esp\n{fp_col.name}\n')
            sc_after = tr.scan_profile(self.ctx, validated_targets=built_col['validated_targets'])
            ver = fs.verify_final_winners(self.ctx, scan=sc_after)
            ae([], ver['gate_problems'], f'cross-plugin sid collision must pass verify_final_winners: {ver["gate_problems"]}')
            ae((0, 0), (ver['counts'].get('english_left', 0), ver['counts'].get('taiwan_unify_left', 0)))

    def test_10_shared_wrld_parent_two_fills_finalscan(self):
        ae, at = self.assertEqual, self.assertTrue
        wrld_base = record(b'WRLD', 0x3C, [sub(b'EDID', b'Tamriel\x00'), sub(b'FULL', struct.pack('<I', 1))])
        put(self.mp('BaseSky') / 'Skyrim.esm', _loc_plugin([group(b'WRLD', [wrld_base])]))
        put(self.mp('BaseSky') / 'Strings/Skyrim_english.strings', _pack_strings({1: '泰姆瑞爾'}))
        put(self.mp('BaseSky') / 'Strings/Skyrim_chinese.strings', _pack_strings({1: '泰姆瑞爾'}))

        def _make_wrld_child_mod(mod_dir, esp_name, cell_id, ref_id, vmad_val):
            wrld_r = record(b'WRLD', 0x3C, [sub(b'EDID', b'Tamriel\x00'), sub(b'FULL', struct.pack('<I', 1))])
            cell_r = record(b'CELL', cell_id, [sub(b'EDID', b'WildCell\x00'), sub(b'DATA', b'\x01\x00')])
            refr_r = record(b'REFR', ref_id, [
                sub(b'EDID', b'TestRef\x00'), sub(b'NAME', struct.pack('<I', 0x14)),
                sub(b'VMAD', _vmad_prop_str('RefScript', 'ModName', vmad_val)),
            ])
            cell_ch = _grup_raw(struct.pack('<I', cell_id), 6, _grup_raw(struct.pack('<I', cell_id), 9, refr_r))
            wrld_ch = _grup_raw(struct.pack('<I', 0x3C), 1, cell_r + cell_ch)
            put(self.mp(mod_dir) / esp_name, _loc_plugin([group(b'WRLD', [wrld_r + wrld_ch])], masters=['Skyrim.esm']))
            stem = Path(esp_name).stem
            put(self.mp(mod_dir) / f'Strings/{stem}_english.strings', _pack_strings({1: '泰姆瑞爾'}))
            put(self.mp(mod_dir) / f'Strings/{stem}_chinese.strings', _pack_strings({1: '泰姆瑞爾'}))

        _make_wrld_child_mod('ModEarly', 'LocEarly.esp', 0x01000800, 0x01000801, '自定義早期')
        _make_wrld_child_mod('ModLater', 'LaterMod.esp', 0x01000900, 0x01000901, '自定義後期')
        put(self.pf('modlist.txt'), '+ModLater\n+ModEarly\n+BaseSky\n')
        put(self.pf('plugins.txt'), '*Skyrim.esm\n*LocEarly.esp\n*LaterMod.esp\n')
        put(self.pf('loadorder.txt'), 'Skyrim.esm\nLocEarly.esp\nLaterMod.esp\n')
        with mock.patch.dict(tr._SUBS, {b'REFR': tr._SUBS[b'REFR'] | {b'VMAD'}}):
            sc = tr.scan_profile(self.ctx)
            fill_dir = self.mp(tr.FILL_MOD)
            built = tr.build_cht_fill(self.ctx, {}, fill_dir / tr.FILL_NAME, scan=sc)
            ae(2, len(built['files']), f'expected 2 fill plugins, got {built["files"]}')
            f_names = [Path(f['path']).name for f in built['files']]
            put(self.pf('modlist.txt'), f'+{tr.FILL_MOD}\n+ModLater\n+ModEarly\n+BaseSky\n')
            put(self.pf('plugins.txt'), '*Skyrim.esm\n*LocEarly.esp\n*LaterMod.esp\n' + ''.join(f'*{n}\n' for n in f_names))
            put(self.pf('loadorder.txt'), 'Skyrim.esm\nLocEarly.esp\nLaterMod.esp\n' + ''.join(f'{n}\n' for n in f_names))
            sc_after = tr.scan_profile(self.ctx, validated_targets=built['validated_targets'])
            ver = fs.verify_final_winners(self.ctx, scan=sc_after)
            at(ver['ok'], f'shared WRLD parent across 2 localized fills must pass: {ver["gate_problems"]}')
            ae([], ver['gate_problems'])
            # Cold verification (vt_auto=True) must also pass cleanly
            ver_cold = fs.verify_final_winners(self.ctx)
            at(ver_cold['ok'], f'cold verify_final_winners must pass: {ver_cold["gate_problems"]}')
            # Negative 1: injecting an unreferenced rogue sid=999 into earlier fill's .strings MUST fail closed
            early_stem = Path(built['files'][0]['path']).stem
            en_p = fill_dir / f'Strings/{early_stem}_english.strings'
            zh_p = fill_dir / f'Strings/{early_stem}_chinese.strings'
            orig_en = rbytes(en_p)
            orig_tbl = tr.parse_strings(orig_en, 'strings')
            rogue_blob = _pack_strings({**{k: tr.decode_text(v) for k, v in orig_tbl.items()}, 999: '偷渡字串'})
            put(en_p, rogue_blob)
            put(zh_p, rogue_blob)
            ver_rogue = fs.verify_final_winners(self.ctx, scan=tr.scan_profile(self.ctx, validated_targets=built['validated_targets']))
            at(any('UNVERIFIED_FILL_OVERRIDE' in p for p in ver_rogue['gate_problems']), ver_rogue['gate_problems'])
            # Negative 2: tampering referenced shadowed parent sid in earlier fill's .strings MUST fail closed
            tampered_blob = _pack_strings({k: '竄改泰姆瑞爾' for k in orig_tbl})
            put(en_p, tampered_blob)
            put(zh_p, tampered_blob)
            ver_tamp = fs.verify_final_winners(self.ctx, scan=tr.scan_profile(self.ctx, validated_targets=built['validated_targets']))
            at(any('UNVERIFIED_FILL_OVERRIDE' in p for p in ver_tamp['gate_problems']), ver_tamp['gate_problems'])

    def test_11_rbytes_bsa_resource_and_original_fill_txt_sources(self):
        rel = 'interface/translations/bsamod_english.txt'
        utf16_payload = b'\xff\xfe' + '$GREET\tHello BSA World\r\n'.encode('utf-16-le')
        rel_utf8 = 'interface/translations/utf8mod_english.txt'
        bsa_p = self.mp('BsaMod') / 'BsaMod.bsa'
        md(bsa_p.parent)
        write_bsa(bsa_p, {rel: utf16_payload, rel_utf8: b'$X\tPlain UTF8\n'})
        res_map = tr._bsa_resources(bsa_p)
        bsa_res, bsa_utf8 = res_map[rel], res_map[rel_utf8]
        at(isinstance(bsa_res, tr._BSAResource))
        ae(utf16_payload, sh.rbytes(bsa_res))
        loose = put(self.mp('LooseMod') / 'sample.bin', b'LOOSE-BYTES')
        class _PL:
            def __fspath__(self): return str(loose)
        ae((b'LOOSE-BYTES', b'LOOSE-BYTES', b'LOOSE-BYTES'),
           (sh.rbytes(str(loose)), sh.rbytes(loose), sh.rbytes(_PL())))
        with self.assertRaises(TypeError):
            sh.rbytes(object())
        fill_txt = put(self.mp(tr.FILL_MOD) / 'Interface/Translations/bsamod_english.txt',
                       b'\xff\xfe' + '$GREET\t你好 BSA 世界\r\n'.encode('utf-16-le'))
        rel_gone = 'interface/translations/gonemod_english.txt'
        gone_res = tr._BSAResource(self.mp('GoneMod') / 'Missing.bsa', rel_gone, bsa_res.entry)
        scan = SimpleNamespace(
            providers={
                rel: [('BsaMod', bsa_res), (tr.FILL_MOD, fill_txt)],
                rel_utf8: [('BsaMod', bsa_utf8), (tr.FILL_MOD, fill_txt)],
                rel_gone: [('GoneMod', gone_res), (tr.FILL_MOD, fill_txt)],
            },
            winners={
                rel: (tr.FILL_MOD, fill_txt),
                rel_utf8: (tr.FILL_MOD, fill_txt),
                rel_gone: (tr.FILL_MOD, fill_txt),
            },
        )
        ae([(rel, 'BsaMod', ['Hello BSA World'])], list(mt._original_fill_txt_sources(scan)))

    def test_12_build_cht_fill_lpt_worker_ordering_determinism(self):
        def _misc_esp(mod_name, esp_name, count, base_id, masters=()):
            recs = [record(b'MISC', base_id + i, [
                sub(b'EDID', f'{Path(esp_name).stem}_{i}\x00'.encode()),
                sub(b'FULL', f'{Path(esp_name).stem} Item {i}\x00'.encode()),
            ]) for i in range(count)]
            put(self.mp(mod_name) / esp_name, plugin_bytes([group(b'MISC', recs)], masters=masters))

        _misc_esp('ModSmall', 'SmallA.esp', 1, 0x800)
        _misc_esp('ModMed', 'MedB.esp', 3, 0x810)
        _misc_esp('ModBig', 'BigC.esp', 8, 0x820)
        _misc_esp(tr.CONFLICT_PATCH_MOD, 'ModOps - Conflict Patch.esp', 6, 0x850)
        wjson(self.mp(tr.CONFLICT_PATCH_MOD) / '.modops-generate.json', {'files': {}})
        put(self.pf('modlist.txt'), f'+{tr.CONFLICT_PATCH_MOD}\n+ModBig\n+ModMed\n+ModSmall\n')
        pls = ['SmallA.esp', 'MedB.esp', 'BigC.esp', 'ModOps - Conflict Patch.esp']
        put(self.pf('plugins.txt'), ''.join(f'*{p}\n' for p in pls))
        put(self.pf('loadorder.txt'), ''.join(f'{p}\n' for p in pls))
        dictionary = {
            f'{Path(p).stem} Item {i}': f'{zh}{i}'
            for p, n, zh in (
                ('SmallA.esp', 1, '繁體小物'),
                ('MedB.esp', 3, '繁體中物'),
                ('BigC.esp', 8, '繁體大物'),
                ('ModOps - Conflict Patch.esp', 6, '繁體衝突補丁'),
            )
            for i in range(n)
        }
        sc = tr.scan_profile(self.ctx)
        submitted = []
        orig_fill_one = tr._fill_one

        def _spy_fill(plugin, items, *a, **kw):
            submitted.append((plugin['name'], len(items)))
            if plugin['name'] == 'BigC.esp':
                time.sleep(0.02)
            return orig_fill_one(plugin, items, *a, **kw)

        out_par = self.mo2 / 'mods/ModOps - CHT Fill/ModOps - CHT Fill.esp'
        with mock.patch.object(tr, '_fill_one', side_effect=_spy_fill), \
             mock.patch.object(tr, '_X4201', return_value=4):
            rep_par = tr.build_cht_fill(self.ctx, dictionary, out_par, scan=sc)
        # LPT submits heaviest jobs first; verify BigC (8) and Conflict Patch (6) beat SmallA (1)
        counts_by_dispatch = [cnt for _, cnt in submitted]
        ae([8, 6, 3, 1], sorted(counts_by_dispatch, reverse=True))
        ae(['SmallA.esp', 'MedB.esp', 'BigC.esp', 'ModOps - Conflict Patch.esp'], [f['source'] for f in rep_par['files']])
        # Compare against deterministic serial execution (max_workers=1)
        serial_order = []
        def _serial_fill(plugin, items, *a, **kw):
            serial_order.append(plugin['name'])
            return orig_fill_one(plugin, items, *a, **kw)
        out_ser = self.mo2 / 'mods/ModOps - CHT Fill Serial/ModOps - CHT Fill.esp'
        with mock.patch.object(tr, '_fill_one', side_effect=_serial_fill), \
             mock.patch.object(tr, '_X601', return_value=True):
            rep_ser = tr.build_cht_fill(self.ctx, dictionary, out_ser, scan=sc)
        # Under single-threaded dispatch, exact LPT submission order is strictly heaviest-first!
        ae(['BigC.esp', 'ModOps - Conflict Patch.esp', 'MedB.esp', 'SmallA.esp'], serial_order)
        ae([(f['source'], Path(f['path']).name, f['records'], f['strings'], f['masters']) for f in rep_ser['files']],
           [(f['source'], Path(f['path']).name, f['records'], f['strings'], f['masters']) for f in rep_par['files']])
        ae(list(rep_ser['validated_targets']['plugin_text'].items()),
           list(rep_par['validated_targets']['plugin_text'].items()))


if __name__ == '__main__':
    unittest.main()
