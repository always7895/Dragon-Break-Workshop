import hashlib
import inspect, json
import shutil
import unittest
from unittest import mock
from fixture import FakeMO2, ROOT, modops, po, put, rbytes, rjson, rtxt, wjson, md, ae, ain, at
import modops_first_run as first_run
from modops_stability import parse_skse_version
from modops_shared import gv
_f0 = first_run.install
_jl = json.loads

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])

class NormalFirstRunSmoke(FakeMO2, unittest.TestCase):

    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)
        self.catalog([])
        self.folder = self.mp(first_run.MOD_NAME)

    def _older(self, raw=b'older pinned dll'):
        shutil.rmtree(self.folder, ignore_errors=True)
        _f0(self.ctx)
        put(self.folder / first_run.REL, raw)
        rec = self.folder / first_run.RECEIPT
        saved = rjson(rec)
        saved['dll_sha256'] = hashlib.sha256(raw).hexdigest()
        wjson(rec, saved)

    def test_pin_install_ownership_tamper_and_upgrades(self):
        _t0 = self.ctx
        pol = first_run.verify_pin()
        hdr = parse_skse_version(first_run.DLL)
        ae(('ModOpsFirstRun', hashlib.sha256(rbytes(first_run.SOURCE)).hexdigest(), hashlib.sha256(rbytes(first_run.DLL)).hexdigest(), 'HEADER_OK', True),
            (*gv(pol, 'plugin source_sha256 dll_sha256'), *gv(hdr, 'status compatible')))
        _v0 = self.folder
        _v0.mkdir()
        put(_v0 / 'owner.ini', 'retain')
        with self.assertRaisesRegex(first_run.FirstRunError, 'owned receipt'):
            _f0(_t0)
        at(rtxt(_v0 / 'owner.ini') == 'retain' and (not (_v0 / first_run.REL).exists()))
        shutil.rmtree(_v0)
        with po(first_run, 'sha256', '0' * 64), self.assertRaisesRegex(first_run.FirstRunError, 'pin mismatch'):
            _f0(_t0)
        at(not _v0.exists() and 'INSTALLED' == _f0(_t0)['status'])
        _eq('EXACT', rbytes((dll := (_v0 / first_run.REL))), rbytes((rec_p := (_v0 / first_run.RECEIPT))), pol['dll_sha256'], _f0(_t0)['status'],
            rbytes(dll), rbytes(rec_p), first_run.sha256(dll))
        modops.write_profile(_t0, [self.entry('Other')])
        ain('+' + first_run.MOD_NAME, self.pf('modlist.txt').read_text('utf-8-sig').splitlines())
        put(dll, b'unexpected')
        with self.assertRaisesRegex(first_run.FirstRunError, 'modified'):
            _f0(_t0)
        ae(b'unexpected', rbytes(dll))
        self._older()
        ae('UPGRADED', _f0(_t0)['status'])
        _eq(rbytes(first_run.DLL), pol['dll_sha256'], 'EXACT', rbytes(dll), rjson(rec_p)['dll_sha256'], _f0(_t0)['status'])
        self._older()
        put(dll, b'user edited')
        with self.assertRaisesRegex(first_run.FirstRunError, 'modified'):
            _f0(_t0)
        ae(b'user edited', rbytes(dll))

    def test_native_source_safety_and_go_wiring(self):
        src = rtxt(first_run.SOURCE)
        for tok in _jl('["kNewGame","kDataLoaded","kPostLoadGame","ccQDRSSE001-SurvivalMode.esl","0x8DF","0x826","0x828","prompted->value = 1.0f","enabled->valu'
            'e != 0.0f","toggle->value != 0.0f","AddTask(","FIRST_RUN_PLUGIN_INITIALIZED_NORMAL_GO_PLAY"]'):
            ain(tok, src)
        at(all((u not in src for u in ('SendInput(', 'MessageBox(', 'ShowMenu(', 'WinExec('))))
        msrc = rtxt(ROOT / 'tools/modops.py')
        at('"ModOps - First Run"]' in inspect.getsource(modops.go_snapshot) and 'ModOps - First Run' in msrc.split('def write_profile(', 1)[1])
