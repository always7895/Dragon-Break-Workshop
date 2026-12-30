from fixture import pm, po, put, rjson, rtxt, ae, at
import contextlib, io, json, re, tempfile, types, unittest
from pathlib import Path
import modops, modops_autogen as ag, modops_gui_run as gr, test_t35_no_manual as _t35, test_t43_camera_los_texgen_complete as _t43
_jl = json.loads
TAIL = (Path(__file__).resolve().parent / 'fixtures/a1-texgen-log-tail.txt').read_text('utf-8')

@contextlib.contextmanager
def _td():
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)

class SuccessLineAndTriggerTests(unittest.TestCase):

    def test_regexes_and_lod_triggers(self):
        tx = ag.DEFAULT_TOOLS['texgen']['success_regex']
        dy = ag.DEFAULT_TOOLS['dyndolod']['success_regex']
        at('TexGen completed successfully' in TAIL and re.search(tx, TAIL, re.M) and re.search(dy, '[03:10] DynDOLOD completed successfully\n', re.M)
           and (re.search(tx, '[01:06] Waiting for Texconv\nDone\n', re.M)
                or re.search(ag.DEFAULT_TOOLS['texgen']['failure_regex'], TAIL, re.M) or re.search(dy, TAIL, re.M)) is None)
        with _td() as profile, contextlib.ExitStack() as s, contextlib.redirect_stdout((out := io.StringIO())):
            ctx = types.SimpleNamespace(dry=False, profile_dir=profile,
                                        catalogue=put(profile / 'cat.json', '{"lod_generation":{"automation":{"enabled":true}}}'))
            for k, v in _jl((
                '{"modops_autogen.autogen_lod":{"status":"CURRENT","tools":{"xlodgen":{"status":"KEPT",'
                '"reason":"XEDIT_NO_TERRAIN_LOD","mod":"xLODGen Terrain Output"}}},"modops_autogen.default_hooks":null,'
                '"modops_autogen.lod_chain_state":{"complete":false,"present":[]},"modops_autogen.disable_partial_lod_chain":[],'
                '"modops_worldqa.restore_stale_overrides":null,"modops_stability.hardware_report":{}}'
            )).items():
                s.enter_context(pm(k, v))
            hide = s.enter_context(po(modops, 'hide_stale_generator_copies'))
            modops.run_lod_chain(ctx, [])
            hide.assert_called_once_with(ctx)
            kept = rjson(profile / 'modops-lod-run.json')['tools']['xlodgen']
        ae(('KEPT', 'XEDIT_NO_TERRAIN_LOD', '[lod] CURRENT\n'), (kept['status'], kept['reason'], out.getvalue()))

class RealDialogTests(unittest.TestCase):

    def tool(self, log_path, key='texgen'):
        return {**_jl((
            '{"args":[],"setup_steps":[],"start_steps":[{"op":"click","name":"Start"}],'
            '"finish_steps":[{"op":"click","name":"Exit"}],"timeout_seconds":3600}'
        )), 'label': key, 'exe': key + '.exe', 'process': key, 'title_regex': key, 'log_path': str(log_path),
            'success_regex': ag.DEFAULT_TOOLS[key]['success_regex'], 'failure_regex': ag.DEFAULT_TOOLS[key]['failure_regex'],
            'completion_dialog': gr.COMPLETION_DIALOGS[key]}

    def run_tool(self, tool, *, write_on_launch=None):
        clock = _t35.FakeClock()
        driver = type('Driver', (_t35.FakeUia,), {'dialog': lambda self, spec: _t43.PROBE})()
        hooks = _t35.make_hooks(clock, uia_driver=driver)
        hooks.read_text = lambda p: rtxt(Path(p)) if Path(p).is_file() else ''
        inner = hooks.launch
        hooks.launch = lambda exe, args: (put(tool['log_path'], write_on_launch) if write_on_launch is not None else None,
                                          inner(exe, args) if inner else _t35.FakeProc(clock=clock))[-1]
        try:
            return (gr.run_gui_tool(hooks, tool, evidence_path=self.enterContext(_td()) / 'e.json'), driver)
        except gr.AutogenError as exc:
            return (exc, driver)

    def clicks(self, driver):
        return [s['name'] for spec in driver.specs for s in spec['steps'] if s['op'] == 'click']

    def test_dialog_and_log_aside_isolation(self):
        N = 'TexGen_SSE_log.txt'
        P = 'TexGen_SSE_log.prev.txt'
        with _td() as d:
            ev, drv = self.run_tool(self.tool(d / N), write_on_launch=TAIL)
        ae(('SUCCESS', ['Start', 'Exit TexGen']), (ev['status'], self.clicks(drv)))
        with _td() as d:
            log = put(d / N, TAIL)
            ev, drv = self.run_tool(self.tool(log))
            ae(_jl('[true,true,["Start"],false,["TexGen_SSE_log.prev.txt"]]'),
               [isinstance(ev, gr.AutogenError), 'TOOL_DIALOG' in str(ev), self.clicks(drv), log.exists(), sorted(p.name for p in d.iterdir())])
        with _td() as d:
            log = put(d / N, TAIL)
            with pm('modops_gui_run.os.replace', se=PermissionError('locked')):
                with self.assertRaises(gr.AutogenError) as caught:
                    gr.set_aside_old_log(log)
                ev2, drv2 = self.run_tool(self.tool(log))
            at('LOG_NOT_SET_ASIDE' in str(caught.exception) and log.exists() and 'LOG_NOT_SET_ASIDE' in str(ev2) and not self.clicks(drv2))
        with _td() as d:
            put(d / 'TexGen_SSE_log.prev-123.txt', 'legacy')
            for text in ('first\n', 'second\n'):
                gr.set_aside_old_log(put(d / N, text))
            ae(([P], 'second\n'), (sorted(p.name for p in d.iterdir()), rtxt(d / P)))
        with _td() as d:
            old = put(d / 'TexGen_SSE_log.prev-123.txt', 'legacy')
            log = put(d / N, 'current\n')
            with po(Path, 'unlink', se=PermissionError('locked')):
                aside = gr.set_aside_old_log(log)
            ae((str(d / P), False, 'current\n', True), (aside, log.exists(), rtxt(aside), old.exists()))
        ae(('', '', ''), tuple(gr.set_aside_old_log(x) for x in ('no-such-dir/none.txt', lambda: 'x', None)))
