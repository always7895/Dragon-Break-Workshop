import io
import mmap
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2
from test_smoke_translate import group, plugin_bytes, record, sub, z
from modops_conflicts import (MAX_GROUP_DEPTH, PluginError, iter_records,
                             iter_subrecords, ordered_mods, plugin_paths,
                             plugin_records, read_tes4, scan_files)
from modops_stability import _read_header, capacity, scan_formids
import modops_translate as tr


class WalkerSmoke(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'Candidate.esp'

    def test_extended_size_owns_exactly_one_subrecord_including_zero(self):
        data = (b'XXXX' + struct.pack('<HI', 4, 0) + b'FULL\xff\xff'
                + sub('DESC', b'next'))
        for factory in (bytes, bytearray, io.BytesIO):
            with self.subTest(source=factory.__name__):
                rows = list(iter_subrecords(factory(data)))
                self.assertEqual([(b'FULL', b''), (b'DESC', b'next')], rows)
                self.assertTrue(all(type(payload) is bytes for _, payload in rows))

    def test_malformed_subrecord_boundaries_are_not_silently_accepted(self):
        extended = b'XXXX' + struct.pack('<HI', 4, 9)
        cases = [b'F', b'FULL\x02\x00x', b'XXXX\x03\x00abc',
                 b'XXXX\x04\x00ab', extended, extended + extended,
                 extended + b'FULL\x00\x00short']
        for factory in (bytes, bytearray, io.BytesIO):
            for data in cases:
                with self.subTest(source=factory.__name__, data=data), self.assertRaises(PluginError):
                    list(iter_subrecords(factory(data)))

    def test_subrecord_buffers_and_streams_respect_end_and_selection(self):
        opaque = b'x' * 70000
        body = (b'XXXX' + struct.pack('<HI', 4, len(opaque)) + b'JUNK\x00\x00' + opaque
                + sub('FULL', b'keep') + sub('DESC', b'last'))
        expected = [(b'FULL', b'keep'), (b'DESC', b'last')]
        for factory in (bytes, bytearray, io.BytesIO):
            with self.subTest(source=factory.__name__):
                source = factory(body + b'trailing partial header')
                rows = list(iter_subrecords(source, len(body), wanted={b'FULL', b'DESC'}))
                self.assertEqual(expected, rows)
                self.assertTrue(all(type(payload) is bytes for _, payload in rows))

    def test_subrecord_explicit_end_past_source_still_rejects_short_reads(self):
        cases = [(b'FULL\x00', 6), (b'XXXX\x04\x00ab', 10),
                 (b'FULL\x02\x00x', 8)]
        for factory in (bytes, bytearray, io.BytesIO):
            for body, end in cases:
                with self.subTest(source=factory.__name__, body=body), self.assertRaises(PluginError):
                    list(iter_subrecords(factory(body), end))

    def test_mmap_subrecords_without_end_start_at_current_position(self):
        prefix = b'not a subrecord'
        body = (sub('JUNK', b'skip') + b'XXXX' + struct.pack('<HI', 4, 0)
                + b'FULL\xff\xff' + sub('DESC', b'next'))
        self.path.write_bytes(prefix + body)
        with self.path.open('rb') as file:
            with mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as mapped:
                mapped.seek(len(prefix))
                rows = list(iter_subrecords(mapped, wanted={b'FULL', b'DESC'}))
        self.assertEqual([(b'FULL', b''), (b'DESC', b'next')], rows)
        self.assertTrue(all(type(payload) is bytes for _, payload in rows))

    def test_tes4_extended_masters_keep_order_and_cp1252(self):
        name = 'M\u00e9tal.esm'.encode('cp1252') + b'\0'
        body = (sub('HEDR', struct.pack('<fII', 1.71, 7, 0x800))
                + b'XXXX' + struct.pack('<HI', 4, len(name)) + b'MAST\x00\x00' + name
                + sub('MAST', b'Other.esm\0') + sub('MAST', b'Raw\x81.esm\0\0'))
        data = record('TES4', 0, [body])
        self.path.write_bytes(data)
        names = ['M\u00e9tal.esm', 'Other.esm', 'Raw\ufffd.esm']
        metadata = read_tes4(io.BytesIO(data), len(data))
        self.assertEqual([name, b'Other.esm\0', b'Raw\x81.esm\0\0'], metadata['raw_masters'])
        self.assertTrue(all(type(payload) is bytes for payload in metadata['raw_masters']))
        self.assertEqual(names, metadata['masters'])
        self.assertEqual(names, plugin_records(self.path)['masters'])
        header = tr.plugin_header(self.path)
        self.assertEqual(7, header['records'])
        self.assertAlmostEqual(1.71, header['version'], places=5)
        self.path.write_bytes(record('TES4', 0, [body + b'XXXX\x04\x00']))
        self.assertTrue(plugin_records(self.path)['errors'])
        with self.assertRaises(PluginError):
            tr.plugin_header(self.path)

    def test_record_cannot_escape_parent_group_into_valid_sibling_bytes(self):
        escaped = bytearray(record('WEAP', 0x800, []))
        struct.pack_into('<I', escaped, 4, 24)
        self.path.write_bytes(plugin_bytes([group('WEAP', escaped), record('ARMO', 0x801, [])]))
        self.assertEqual(set(), plugin_records(self.path)['records'])
        self.assertTrue(plugin_records(self.path)['errors'])
        self.assertTrue(tr.read_plugin_text(self.path)['errors'])
        self.assertTrue(tr.plugin_index(self.path)['errors'])
        with self.assertRaises(PluginError):
            scan_formids(self.path)

    def test_group_boundaries_trailing_headers_and_depth(self):
        for fragment in [b'x', b'GRUP' + struct.pack('<I', 23) + b'\0' * 16,
                         group('WEAP', b'x')]:
            self.path.write_bytes(plugin_bytes([fragment]))
            with self.subTest(fragment=fragment), self.assertRaises(PluginError):
                scan_formids(self.path)
        content = record('WEAP', 0x800, [])
        for _ in range(MAX_GROUP_DEPTH):
            content = group('WEAP', content)
        self.path.write_bytes(plugin_bytes([content]))
        self.assertEqual([0x800], scan_formids(self.path)['new_ids'])
        self.path.write_bytes(plugin_bytes([group('WEAP', content)]))
        with self.assertRaises(PluginError):
            scan_formids(self.path)

    def test_header_only_consumers_never_read_or_inflate_record_payloads(self):
        # Invalid zlib is intentional: capacity needs headers, not decompression.
        opaque = b'x' * 8192
        extended = b'XXXX' + struct.pack('<HI', 4, len(opaque)) + b'JUNK\x00\x00' + opaque
        head = record('TES4', 0, [extended, sub('MAST', b'Base.esm\0')])
        data = head + group('WEAP', record('WEAP', 0x01000800, [opaque], flags=0x40000))
        self.path.write_bytes(data)
        forbidden = [(40, 40 + len(opaque)), (len(head) + 48, len(data))]

        class HeadersOnly(io.BytesIO):
            def read(self, size=-1):
                start = self.tell()
                end = len(data) if size < 0 else start + size
                if any(start < b and end > a for a, b in forbidden):
                    raise AssertionError('record/opaque header payload was read')
                return super().read(size)

        with mock.patch.object(Path, 'open', side_effect=lambda *a, **k: HeadersOnly(data)):
            info = scan_formids(self.path)
            conflicts = plugin_records(self.path)
            header = _read_header(self.path)
        self.assertEqual((len(head) - 24, 0), header)
        self.assertEqual({'flags': 0, 'masters': ['Base.esm'], 'new_records': 1,
                          'new_ids': [0x800], 'all_records': 1}, info)
        self.assertEqual({('candidate.esp', 0x800)}, conflicts['records'])
        self.assertEqual(1, conflicts['compressed_records_skipped'])
        self.assertEqual([], conflicts['errors'])

    def test_selective_groups_and_dialogue_context_do_not_leak(self):
        first = record('DIAL', 0x800, []) + group(struct.pack('<I', 0x800),
                record('INFO', 0x801, [sub('NAM1', z('First'))], compress=True), 7)
        second = record('DIAL', 0x802, []) + group(struct.pack('<I', 0x802),
                 record('INFO', 0x803, [sub('NAM1', z('Second'))]), 7)
        data = plugin_bytes([group('DIAL', first + second), group('STAT', b'bad skipped data'),
                             group('WEAP', record('WEAP', 0x804, [sub('FULL', z('Sword'))]))])
        self.path.write_bytes(data)
        stream = io.BytesIO(data)
        header = read_tes4(stream, len(data))
        rows = list(iter_records(stream, len(data), header['start'], top={b'DIAL', b'WEAP'}))
        self.assertEqual([0x800, 0x801, 0x802, 0x803, 0x804], [r[3] for r in rows])
        self.assertEqual(rows[0][0], rows[1][5])
        self.assertEqual(rows[2][0], rows[3][5])
        self.assertIsNone(rows[4][5])
        text = tr.read_plugin_text(self.path)
        self.assertEqual([], text['errors'])
        self.assertEqual([b'First', b'Second', b'Sword'], [t[5] for t in text['texts']])

    def test_unresolved_master_index_cannot_be_flagged(self):
        self.path.write_bytes(plugin_bytes([record('WEAP', 0x02000800, [])], masters=['Base.esm']))
        self.assertTrue(plugin_records(self.path)['errors'])
        with self.assertRaises(ValueError):
            scan_formids(self.path)


class HeaderCapacitySmoke(FakeMO2, unittest.TestCase):
    def test_non_candidate_capacity_only_needs_valid_tes4(self):
        folder = self.mo2 / 'mods' / 'Master'
        folder.mkdir(parents=True)
        (folder / 'Master.esm').write_bytes(plugin_bytes([]) + b'not a record body')
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / 'modlist.txt').write_text('+Master\n', encoding='utf-8')
        (self.ctx.profile_dir / 'plugins.txt').write_text('*Master.esm\n', encoding='utf-8')
        result = capacity(self.ctx)
        self.assertEqual({'full': 1, 'light': 0}, result['counts'])
        self.assertEqual([], result['issues'])
        self.assertEqual([], result['candidates'])

    def test_profile_winners_exclude_disabled_separators_and_overwrite(self):
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / 'modlist.txt').write_text(
            '-Disabled\n+High\n-X_separator\n+Low\n', encoding='utf-8')
        (self.ctx.profile_dir / 'plugins.txt').write_text(
            '*Base.esm\n*Candidate.esp\n*Light.esl\n', encoding='utf-8')
        master = record('TES4', 0, [sub('HEDR', struct.pack('<fII', 1.7, 0, 0x800))], flags=1)
        (self.game / 'Data' / 'Base.esm').write_bytes(master)
        high = plugin_bytes([group('WEAP', record('WEAP', 0x00000801, [])
                                   + record('WEAP', 0x01000802, []))], masters=['Base.esm'])
        low = plugin_bytes([record('WEAP', 0x1000, [])])
        for name, data in [('Low', low), ('High', high),
                           ('Disabled', b'invalid disabled plugin'),
                           ('X_separator', b'invalid separator plugin')]:
            folder = self.mo2 / 'mods' / name
            (folder / 'textures').mkdir(parents=True)
            (folder / 'Candidate.esp').write_bytes(data)
            (folder / 'textures' / 'shared.dds').write_bytes(name.encode())
        light = self.mo2 / 'mods' / 'High' / 'Light.esl'
        light.write_bytes(record('TES4', 0, [], flags=0x200))
        overwrite = self.mo2 / 'overwrite'
        (overwrite / 'textures').mkdir(parents=True)
        (overwrite / 'Candidate.esp').write_bytes(b'invalid overwrite plugin')
        (overwrite / 'textures' / 'shared.dds').write_bytes(b'overwrite')
        (overwrite / 'textures' / 'low-only.dds').write_bytes(b'overwrite')
        (self.mo2 / 'mods' / 'Low' / 'textures' / 'low-only.dds').write_bytes(b'low')

        order = ordered_mods(self.ctx.profile_dir)
        self.assertEqual(['Low', 'High'], order)
        collisions = {row['file']: row for row in scan_files(self.mo2 / 'mods', order)}
        self.assertEqual({'Candidate.esp', 'textures/shared.dds'}, set(collisions))
        for row in collisions.values():
            self.assertEqual('High', row['winner'])
            self.assertEqual(['Low'], row['losers'])
        visible = plugin_paths(self.mo2, self.game, order)
        candidate = self.mo2 / 'mods' / 'High' / 'Candidate.esp'
        self.assertEqual({'name': 'Candidate.esp', 'path': candidate, 'provider': 'High'},
                         visible['candidate.esp'])
        self.assertEqual((struct.unpack_from('<I', high, 4)[0], 0), _read_header(candidate))
        self.assertEqual((0, 0x200), _read_header(light))
        self.assertEqual({'flags': 0, 'masters': ['Base.esm'], 'new_records': 1,
                          'new_ids': [0x802], 'all_records': 2}, scan_formids(candidate))
        result = capacity(self.ctx)
        self.assertEqual({'full': 2, 'light': 1}, result['counts'])
        self.assertEqual({'full': 1, 'light': 2}, result['projected_after_fix'])
        self.assertEqual([], result['issues'])
        self.assertEqual([{'plugin': 'Candidate.esp', 'mod': 'High', 'eligible': True,
                           'reason': 'ELIGIBLE', 'dependents': [], 'new_records': 1}],
                         result['candidates'])
        self.assertEqual([], result['flagged'])
        self.assertEqual(high, candidate.read_bytes())
