import json
import tempfile
import unittest
from pathlib import Path
from fixture import ROOT, rjson, rtxt, md, ae, at
from fixture import FakeMO2, put, ain
import modops
import modops_pandora as pandora
from modops_shared import plk, sub2
_jl = json.loads

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])

class RetireStaleOwned(FakeMO2, unittest.TestCase):

    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)
        self.mods = self.mo2 / 'mods'
        for name, rec in _jl('[["AVG 2.3.6.0",true],["PEPE 2.3.7.0",true],["Hand Installed",false],["Kept Mod",true]]'):
            put(self.mods / name / 'plugin.dll')
            if rec:
                put(self.mods / name / '.modops-install.json', b'{}')
        self.modlist = self.pf('modlist.txt')
        put(self.modlist, '-AVG 2.3.6.0\n+Kept Mod\n-PEPE 2.3.7.0\n-Hand Installed\n')
        self.entries = _jl('[{"name":"Kept Mod","kind":"nexus"}]')

    def test_stale_owned_selection_dry_run_retire_and_go_order(self):
        _t0 = self.ctx
        victims = modops.stale_owned_mods(_t0, self.entries)
        ae(['AVG 2.3.6.0', 'PEPE 2.3.7.0'], sorted((p.name for p in victims)))
        _t0.dry = True
        _v0 = self.mods
        at([] == modops.retire_stale_owned_mods(_t0, victims) and ((_v0 / 'AVG 2.3.6.0').exists() and '-AVG 2.3.6.0' in rtxt(self.modlist)))
        _t0.dry = False
        modops.retire_stale_owned_mods(_t0, victims)
        at(not (_v0 / 'AVG 2.3.6.0').exists() and (not (_v0 / 'PEPE 2.3.7.0').exists()) and (_v0 / 'Kept Mod').exists()
            and (_v0 / 'Hand Installed/plugin.dll').exists())
        ae(['+Kept Mod', '-Hand Installed'], rtxt(self.modlist).splitlines())
        at((go := __import__('inspect').getsource(modops.go_snapshot)).index('go.touched += [p.name for p in stale]') < go.index('= snapshot(ctx, mods=go.touched') < go.index('retire_stale_owned_mods(ctx, stale)'))

class TkucOnce(unittest.TestCase):

    def build(self, root, builtin_first):
        mods = Path(root)
        for mod, auto in _jl('[["Pandora Behaviour Engine v5.0.0-beta","UltimateCombat.esp"],["TK Dodge RE - Script Free",""]]'):
            folder = mods / mod / 'Nemesis_Engine/mod/tkuc'
            put(folder / 'info.ini', f'name=x\nauto={auto}\n'.encode())
            put(folder / '1hm_behavior/#0085.txt')
        order = ['Pandora Behaviour Engine v5.0.0-beta', 'TK Dodge RE - Script Free']
        return (mods, order if builtin_first else order[::-1])

    def test_tkuc_precedence_active_mods_and_catalogue_verify(self):
        with tempfile.TemporaryDirectory() as root:
            for i, bf in enumerate((True, False)):
                mods, order = self.build(Path(root) / f'c{i}', bf)
                _eq(1, False, ['tkuc'], len((patches := pandora.discover_patches(mods, order))), sub2(patches, 'tkuc', 'builtin'),
                    sorted(pandora.desired_active(patches, {}, [], lambda r: False)[0]))
            mods, order = self.build(Path(root, 'mods'), True)
            plan = pandora.prepare_active_mods((out := Path(root, 'out')), mods, order, [], {})
            _eq(['tkuc'], 1, plan['active'], plk(rjson(out / pandora.ACTIVE_FILE), 'code').count('tkuc'))
            ain('TKDodge', sub2((spec := rjson(ROOT / 'config/modlist-catalog.json')['pandora_patches']), 'verify', 'tkuc')['key_strings'])
            put((vout := Path(root, 'vout')) / 'meshes/actors/character/behaviors/1hm_behavior.hkx', b'vanilla DodgeBack only')
            with self.assertRaisesRegex(pandora.PandoraPatchMissing, 'PANDORA_PATCH_MISSING'):
                pandora.verify_output(vout, {'active': ['tkuc']}, spec)
            put(vout / 'meshes/actors/character/behaviors/1hm_behavior.hkx', b'... TKDodgeBack ... TKDR_DodgeStart ...')
            ae(['tkuc'], pandora.verify_output(vout, {'active': ['tkuc']}, spec))
