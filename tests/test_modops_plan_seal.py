"""S5 synthetic admission evidence is not qualification of any real binary."""
import copy
import contextlib
import io
import hashlib
import json
import os
from pathlib import Path
import subprocess
import stat
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from mo2fixture import modops, run
import test_modops_selection as selection

tc = modops.toolkit_sibling('autopilot').toolchain_module()
H = hashlib.sha256(b'synthetic S5 binding').hexdigest()
BINDINGS = dict(policy_sha256=H, amendment_sha256=H, consent_sha256=H, consent_revision=3, formal_baseline_sha256=H)
PAYLOADS = {'probe.exe': b'synthetic, never executed', 'library.dll': b'synthetic library', 'License.txt': b'synthetic release license'}


def command(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = run(argv)
    return code, out.getvalue(), err.getvalue()


def fixture_tool(runtime, ident='probe'):
    sources = [{'file': name, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                'url': 'https://github.com/example/tools/releases/download/v1/' + name} for name, raw in PAYLOADS.items()]
    support = {'os': 'Windows', 'architecture': 'x64', 'runtime_rows': [runtime]}
    license_ = {'id': 'MIT', 'evidence_file': 'License.txt', 'evidence_sha256': hashlib.sha256(PAYLOADS['License.txt']).hexdigest(),
                'applicability': 'EXACT_RELEASE_FILES', 'local_use': 'ALLOW_UNMODIFIED_LOCAL_USE',
                'terms': 'Synthetic release-local license fixture', 'binary_redistribution': 'NOT_AUTHORIZED'}
    components = [{'component_id': r['file'], 'file': r['file'], 'sha256': r['sha256'], 'version': '1.0', 'publisher': 'Synthetic',
                   'source': r['url'], 'identity_scope': 'whole_file', 'dependencies': ['library.dll'] if r['file'] == 'probe.exe' else [],
                   'license': copy.deepcopy(license_), 'supported_runtime': support, 'provenance': 'PINNED_OFFICIAL_HTTPS', 'signing': 'NOT_VERIFIED'} for r in sources]
    return {'tool_id': ident, 'version': '1.0', 'publisher': 'Synthetic', 'release': 'https://github.com/example/tools/releases/tag/v1',
            'sources': sources, 'outputs': [{k:r[k] for k in ('file','bytes','sha256')} for r in sources],
            'supported_runtime': support, 'license': license_, 'provenance': 'PINNED_OFFICIAL_HTTPS', 'signing': 'NOT_VERIFIED',
            'components': components, 'roots': ['probe.exe', 'License.txt'],
            'adapter': {'provision':'portable_files_v1', 'execute':'version_probe_v1', 'executable':'probe.exe', 'argv':['--version'],
                        'input_root':'published', 'output_root':'owned_empty_workspace'},
            'limits': {'seconds':1,'stdout_bytes':4096,'processes':3,'files':len(sources),'bytes':sum(r['bytes'] for r in sources)},
            'cleanup':'REMOVE_EMPTY_OWNED_WORKSPACE','rollback':'CREATION_IDENTITY_ONLY_OR_RETAIN'}


def scan(root, rows):
    shell, _ = tc._defender_environment(root)
    return {'files': tc._file_inventory(rows, root), 'result': {'exit_code':0,'reason':'PASS','root_exited':True,'tree_clean':True,
        'post_exit':'POST_EXIT_EMPTY','signature_before':'1.2.3','signature_after':'1.2.3','threats':[], 'stdout_sha256':H,'stdout_utf8_valid':True},
        'argv': tc._defender_argv(shell, root), 'environment_keys':tc._DEFENDER_ENV_KEYS, 'wrapper':tc._defender_wrapper_identity()}


class Response:
    def __init__(self, raw):
        self.raw, self.pos = raw, 0
    def header(self, name):
        return str(len(self.raw)) if name == 'Content-Length' else None
    def read(self, count):
        data = self.raw[self.pos:self.pos+count]
        self.pos += len(data)
        return data
    def close(self):
        pass


class SelectedPlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.parent = self.base / 'owned'
        self.parent.mkdir()
        self.protected = [self.base / n for n in ('real-mo2', 'game', 'formal')]
        self.request, _ = selection.fixture()
        self.proposal = selection.catalog.select(modops, self.request)
        self.tool = fixture_tool(self.proposal['binding']['runtime_row_sha256'])
        self.manifest = {'schema':'modops.selected-tools.v1','revision':1,'baseline_sha256':tc.BASELINE_MANIFEST_SHA256,
                         'tools':[self.tool], 'platform':[{'runtime_row_sha256':self.proposal['binding']['runtime_row_sha256'],'tool_ids':[]}]}
        self.rows = []
        for variant in self.request['variants']:
            for operation in variant['operations']:
                self.rows.append({'requirement_id':variant['sha256'][:12]+'-'+operation, 'selected_variant_sha256':variant['sha256'],
                    'source_candidate_sha256':selection.catalog.digest(variant['source']), 'operation':operation,
                    'tool_ids':['probe'] if operation == 'install' else [], 'none_evidence_sha256':None if operation == 'install' else H})
        self.chain = []
        autonomy = tc._local_module('autonomy')
        for state in autonomy.LIFECYCLE_STATES[:5]:
            receipt = autonomy.lifecycle_receipt(state, 's5-synthetic', self.chain[-1]['sha256'] if self.chain else None,
                tc._selected_digest(self.proposal) if state == 'SELECTED_UNSEALED' else H)
            self.chain.append(receipt)
        self.preflight = mock.Mock(return_value={'status':'PASS','volumes':[{'identity':H,'reserved_bytes':16<<20}]})
        self.addCleanup(mock.patch.stopall)
        self.baseline_snapshot = {'root':str(self.base/'baseline'), 'root_identity':[1,2],
                                  'manifest_sha256':tc.BASELINE_MANIFEST_SHA256,'receipt_sha256':H}
        self.baseline = mock.Mock(return_value=self.baseline_snapshot)
        mock.patch.object(tc, '_selected_baseline', self.baseline).start()
        self.real_protected_roots = modops.pd_protected_roots
        mock.patch.object(modops, 'pd_protected_roots', return_value=[
            ('the configured MO2 instance', self.protected[0]),
            ('the configured game folder', self.protected[1])]).start()
        formal = modops.toolkit_sibling('autopilot').FormalSaves
        self.real_baseline_source = formal.baseline_source
        mock.patch.object(formal, 'baseline_source', return_value=(self.base, self.base/'formal.json', True, 'fixture')).start()
        mock.patch.object(formal, 'baseline_read', return_value=([self.protected[2]], b'synthetic S5 binding')).start()
        mock.patch.object(tc, '_selected_preflight', self.preflight).start()
        mock.patch.object(tc, '_defender_environment', side_effect=lambda root:(self.base/'synthetic-powershell.exe', {})).start()
        mock.patch.object(tc, 'scan_tool_files', side_effect=lambda api,root,rows:scan(root,rows)).start()
        self.requests = []
        def get(url, **kw):
            self.requests.append(url)
            return Response(PAYLOADS[url.rsplit('/',1)[1]]), 'github.com'
        mock.patch.object(modops, 'acquire_get', side_effect=get).start()
        mock.patch.object(modops, '_acq_answer', return_value=None).start()
        self.guard = mock.Mock(return_value=copy.deepcopy(BINDINGS))
        self.bind()

    def bind(self):
        self.manifest_path = self.base / 'manifest.json'
        self.map_path = self.base / 'requirements.json'
        raw = tc._canonical(self.manifest)
        self.manifest_path.write_bytes(raw)
        manifest_sha = hashlib.sha256(raw).hexdigest()
        self.requirements = {'schema':'modops.selected-requirements.v1','manifest_sha256':manifest_sha,'requirements':self.rows}
        rawmap = tc._canonical(self.requirements)
        self.map_path.write_bytes(rawmap)
        for key, value in [('SELECTED_PATH',str(self.manifest_path)),('SELECTED_SHA256',manifest_sha),
                           ('REQUIREMENTS_PATH',str(self.map_path)),('REQUIREMENTS_SHA256',hashlib.sha256(rawmap).hexdigest())]:
            mock.patch.object(tc,key,value).start()

    def create(self):
        self.root = tc.create_selected_run(modops,self.parent,self.request,self.proposal,self.chain,BINDINGS,
            trial_id='synthetic-trial',protected_roots=self.protected,baseline_root=self.base/'baseline',before_mutation=self.guard)
        return self.root

    def provision(self):
        if not hasattr(self,'root'):
            self.create()
        return tc.provision_selected_tools(modops,self.root,before_mutation=self.guard)

    def seal(self):
        self.provision()
        return tc.seal_selected_plan(modops,self.root,before_mutation=self.guard)

    def refusal(self, code, fn, *args, **kwargs):
        with self.assertRaises(tc.ToolchainError) as caught:
            fn(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_candidate_tools_are_not_provisioned_before_selection(self):
        for proposal in (None, {}, dict(self.proposal,status='BASELINE_READY'),dict(self.proposal,sha256=H)):
            with mock.patch.object(tc,'selected_manifest',side_effect=AssertionError('candidate lookup')):
                self.refusal('SELECTED_PROPOSAL',tc.resolve_selected_closure,modops,self.request,proposal)
        self.assertEqual(self.requests,[])
        self.assertEqual(list(self.parent.iterdir()),[])

    def test_only_selected_candidate_requirements_are_provisioned(self):
        self.manifest['tools'].append(fixture_tool(self.proposal['binding']['runtime_row_sha256'],'unselected'))
        for row in self.rows:
            if row['selected_variant_sha256'] not in self.proposal['selected'] and row['tool_ids']:
                row['tool_ids']=['unselected']
        self.bind()
        receipt=self.provision()
        self.assertEqual([r['tool_id'] for r in receipt['inventory']],['probe'])
        self.assertEqual({p.name for p in (self.root/'toolchain').iterdir()},{'probe',tc.SELECTED_RECEIPT})
        self.assertEqual(len(self.requests),3)

    def test_transitive_tool_inventory_and_license_bind_before_seal(self):
        for change in ('missing','license','cycle','extra','runtime','provenance'):
            value=copy.deepcopy(self.manifest)
            entry=value['tools'][0]
            if change=='missing': entry['components'].pop(1)
            if change=='license': entry['components'][1]['license']['applicability']='UNKNOWN'
            if change=='cycle': entry['components'][1]['dependencies']=['probe.exe']
            if change=='extra': entry['components'].append(dict(entry['components'][0],component_id='orphan',identity_scope='containing_binary'))
            if change=='runtime': entry['components'][1]['supported_runtime']={}
            if change=='provenance': entry['components'][1]['provenance']='UNKNOWN'
            with self.subTest(change=change),self.assertRaises(tc.ToolchainError): tc.validate_selected_manifest(value)
        self.assertEqual(list(self.parent.iterdir()),[])

    def test_binary_redistribution_is_not_inferred_from_source_license(self):
        tc.validate_selected_manifest(self.manifest)
        self.assertEqual(self.tool['license']['binary_redistribution'],'NOT_AUTHORIZED')
        self.tool['license']['binary_redistribution']='UNKNOWN'
        self.refusal('SELECTED_REDISTRIBUTION',tc.validate_selected_manifest,self.manifest)

    def test_defender_false_positive_or_unknown_scan_blocks_seal(self):
        self.create()
        def flagged(api,root,rows):
            record=scan(root,rows)
            record['result']['threats']=['synthetic detection']
            return record
        with mock.patch.object(tc,'scan_tool_files',side_effect=flagged):
            self.refusal('SELECTED_HARD_STOP',self.provision)
        self.assertFalse((self.root/'toolchain').exists())
        self.assertTrue((self.root/tc.SELECTED_LOCK).exists())
        self.assertFalse((self.root/'plan-seal.json').exists())
        self.refusal('SELECTED_PENDING_INTENT',self.provision)
        for key,value in [('reason','UNKNOWN'),('signature_after','2.0'),('tree_clean',False),('exit_code',1)]:
            folder=next(self.root.glob('stage-*'))/'probe'
            record=scan(folder,self.tool['outputs'])
            record['result'][key]=value
            self.refusal('SELECTED_SCAN_REFUSED',tc._selected_scan_check,record,self.tool['outputs'])

    def test_tool_hashes_are_bound_before_plan_seal(self):
        self.provision()
        (self.root/'toolchain/probe/library.dll').write_bytes(b'changed')
        with self.assertRaises(tc.ToolchainError):tc.seal_selected_plan(modops,self.root,before_mutation=self.guard)
        self.assertFalse((self.root/'plan-seal.json').exists())
        self.assertFalse((self.root/'sealed-chain.json').exists())

    def test_missing_required_tool_blocks_plan_seal(self):
        self.rows[1]['tool_ids']=['absent']
        self.bind(); self.create()
        self.refusal('SELECTED_TOOL_UNPINNED',self.provision)
        self.assertEqual(self.requests,[])
        self.assertFalse((self.root/'toolchain').exists())

    def test_real_mo2_target_is_refused(self):
        # Caller extras deliberately omit all real protected roots.
        for path in (self.protected[0], self.protected[0]/'tools', self.base, self.protected[2]/'tools'):
            with self.subTest(path=path), mock.patch.object(tc.os, 'mkdir') as mkdir, \
                    mock.patch.object(tc, 'scan_tool_files') as scanner, mock.patch.object(tc, '_selected_native') as native:
                self.refusal('SELECTED_ROOT_PROTECTED', tc.create_selected_run, modops, path,
                    self.request, self.proposal, self.chain, BINDINGS, trial_id='trial',
                    protected_roots=[], baseline_root=self.base/'baseline', before_mutation=self.guard)
                mkdir.assert_not_called()
                scanner.assert_not_called()
                native.assert_not_called()
        for name in ('ModOrganizer.ini', 'SkyrimSE.exe', 'Skyrim.ini'):
            marker = self.parent/name
            marker.write_bytes(b'foreign')
            with self.subTest(marker=name), mock.patch.object(tc.os, 'mkdir') as mkdir:
                self.refusal('SELECTED_ROOT_PROTECTED', self.create)
                mkdir.assert_not_called()
            self.assertEqual(marker.read_bytes(), b'foreign')
            marker.unlink()
        self.assertEqual(self.requests, [])
        self.assertFalse(self.protected[0].exists())

    def test_tool_bytes_rehashed_before_each_execution(self):
        self.seal()
        path=self.root/'toolchain/probe/probe.exe'
        path.write_bytes(b'changed')
        with mock.patch.object(tc,'run_bounded',side_effect=AssertionError('dispatch')):
            with self.assertRaises(tc.ToolchainError):tc.run_selected_tool(modops,self.root,'probe',bindings=BINDINGS,before_mutation=self.guard)
        path.write_bytes(PAYLOADS['probe.exe'])
        self.refusal('SELECTED_INVALIDATED', tc.run_selected_tool, modops, self.root, 'probe',
                     bindings=BINDINGS, before_mutation=self.guard)
        receipt = json.loads((self.root/'invalidation.json').read_bytes())
        self.assertEqual(receipt['reason'], 'TOOL_DRIFT')
        self.assertFalse((self.root/'.execution-intent').exists())

    def test_unpinned_tool_stops(self):
        self.rows[1]['tool_ids']=['unreviewed']
        self.bind(); self.create()
        self.refusal('SELECTED_TOOL_UNPINNED',self.provision)
        self.assertEqual(self.requests,[])
        self.assertFalse((self.root/tc.SELECTED_LOCK).exists())

    def test_timeout_kills_owned_process_tree(self):
        if os.name!='nt':self.skipTest('Windows job object proof')
        workspace=tc.Workspace(self.parent,'timeout')
        pidfile=self.parent/'child.pid'
        pidfile.write_text('',encoding='ascii')
        with self.assertRaises(tc.ToolchainError) as caught:
            tc.run_bounded(modops,[sys.executable,'-I','-B','-c',
                'import pathlib,subprocess,sys,time; p=subprocess.Popen([sys.executable,"-I","-B","-c","import time; time.sleep(60)"]); pathlib.Path(sys.argv[1]).write_text(str(p.pid)); time.sleep(60)',
                str(pidfile)],
                workspace.path,dict(os.environ,TEMP=str(workspace.path),TMP=str(workspace.path)),1,4096)
        self.assertIn(caught.exception.code,('TOOLCHAIN_TIMEOUT','TOOLCHAIN_DEADLINE'))
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
        kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
        kernel.WaitForSingleObject.restype=wintypes.DWORD
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        handle=kernel.OpenProcess(0x100000,False,int(pidfile.read_text(encoding='ascii')))
        if handle:
            try:self.assertEqual(kernel.WaitForSingleObject(handle,0),0,'owned child still running')
            finally:kernel.CloseHandle(handle)
        else:
            self.assertEqual(ctypes.get_last_error(),87,'child absence is unknown')
        workspace.discard()

    def test_working_directory_and_outputs_are_owned(self):
        self.seal()
        def extra(api,executable,cwd,limits):
            (cwd/'foreign.txt').write_bytes(b'keep')
            return {'result':{'Reason':'PASS'}}
        with mock.patch.object(tc,'_selected_native',side_effect=extra):
            self.refusal('SELECTED_HARD_STOP',tc.run_selected_tool,modops,self.root,'probe',bindings=BINDINGS,before_mutation=self.guard)
        self.assertEqual(next(self.root.glob('work-*/foreign.txt')).read_bytes(),b'keep')
        self.assertFalse(any(p.name=='foreign.txt' for p in self.parent.iterdir()))

    def test_partial_provision_rolls_back_only_owned_bytes(self):
        attempt=tc._SelectedAttempt(self.parent)
        folder=self.parent/'stage'; attempt.directory(folder)
        for name in ('ours','changed'):
            with attempt.file(folder/name) as stream:stream.write(b'original')
            attempt.finish(folder/name)
        (folder/'changed').write_bytes(b'foreign replacement')
        (folder/'unowned').write_bytes(b'unowned')
        self.refusal('SELECTED_HARD_STOP',attempt.rollback)
        self.assertFalse((folder/'ours').exists())
        self.assertEqual((folder/'changed').read_bytes(),b'foreign replacement')
        self.assertEqual((folder/'unowned').read_bytes(),b'unowned')

    def test_tool_drift_invalidates_plan_and_downstream_receipts(self):
        sealed=self.seal()
        old=(self.root/'plan-seal.json').read_bytes()
        (self.root/'toolchain/probe/library.dll').write_bytes(b'drift')
        with self.assertRaises(tc.ToolchainError):
            tc.verify_selected_plan(modops, self.root, bindings=BINDINGS, before_mutation=self.guard)
        receipt = json.loads((self.root/'invalidation.json').read_bytes())
        self.assertEqual(receipt['sealed_sha256'], tc._selected_digest(sealed))
        self.assertEqual(receipt['reason'], 'TOOL_DRIFT')
        (self.root/'toolchain/probe/library.dll').write_bytes(PAYLOADS['library.dll'])
        self.assertEqual((self.root/'plan-seal.json').read_bytes(),old)
        self.refusal('SELECTED_INVALIDATED',tc.verify_selected_plan,modops,self.root,bindings=BINDINGS,before_mutation=self.guard)
        self.refusal('SELECTED_INVALIDATED',self.provision)

    def test_root_builder_and_enb_are_excluded_without_resolved_rights(self):
        for name in ('enb','enbseries','root-builder','rootbuilder'):
            value=copy.deepcopy(self.manifest);value['tools'][0]['tool_id']=name
            self.refusal('SELECTED_RIGHTS_EXCLUDED',tc.validate_selected_manifest,value)
        self.assertEqual(self.requests,[])

    def test_seal_binds_full_document_and_replay_rehashes(self):
        sealed=self.seal()
        self.assertEqual(tc.verify_selected_plan(modops,self.root,bindings=BINDINGS,before_mutation=self.guard),sealed)
        chain=json.loads((self.root/'sealed-chain.json').read_bytes())
        self.assertEqual([r['state'] for r in chain[-2:]],['TOOLCHAIN_READY','PLAN_SEALED'])
        self.assertEqual(chain[-1]['evidence_sha256'],tc._selected_digest(sealed))
        self.assertEqual(self.provision()['sha256'],sealed['provision']['sha256'])
        self.assertEqual(len(self.requests),3)
        self.refusal('SELECTED_PENDING_INTENT',tc.seal_selected_plan,modops,self.root,before_mutation=self.guard)

    def test_closed_shapes_and_identity_fail_before_write(self):
        def objects(value):
            if isinstance(value,dict):
                yield value
                for child in value.values():yield from objects(child)
            elif isinstance(value,list):
                for child in value:yield from objects(child)
        for index,value in enumerate(list(objects(self.manifest))):
            for key in list(value):
                original=value.pop(key)
                try:
                    with self.subTest(index=index,key=key),self.assertRaises(tc.ToolchainError):tc.validate_selected_manifest(self.manifest)
                finally:value[key]=original
            value['unlisted']=True
            try:
                with self.subTest(index=index,extra=True),self.assertRaises(tc.ToolchainError):tc.validate_selected_manifest(self.manifest)
            finally:del value['unlisted']

    def test_owner_activity_defers_before_any_mutation(self):
        def active():raise tc.ToolchainError('SELECTED_DEFER')
        self.refusal('SELECTED_DEFER',tc.create_selected_run,modops,self.parent,self.request,self.proposal,self.chain,BINDINGS,
            trial_id='trial',protected_roots=self.protected,baseline_root=self.base/'baseline',before_mutation=active)
        self.assertEqual(list(self.parent.iterdir()),[])
        self.create();before=set(self.root.iterdir())
        self.refusal('SELECTED_DEFER',tc.provision_selected_tools,modops,self.root,before_mutation=active)
        self.assertEqual(set(self.root.iterdir()),before)
        self.assertEqual(self.requests,[])

    def test_stored_request_tamper_and_skipped_state_refuse(self):
        self.create()
        changed=copy.deepcopy(self.request);changed['pins']={'texture':H}
        (self.root/'request.json').write_bytes(tc._canonical(changed))
        self.refusal('SELECTED_INPUT_CHANGED',self.provision)
        self.assertEqual(self.requests,[])
        self.refusal('SELECTED_LIFECYCLE',tc._selected_chain,self.chain[1:],self.proposal)

    def test_cli_closed_output_and_disabled_capability(self):
        self.create()
        code,out,err=command(['selected-tools','--run-root',str(self.root),'--action','validate'])
        self.assertEqual(code,0,(out,err))
        self.assertEqual(json.loads(out)['tool_ids'],['probe'])
        code,out,err=command(['selected-tools','--run-root',str(self.root),'--action','provision'])
        self.assertEqual(code,3,(out,err))
        self.assertEqual(json.loads(out)['code'],'SELECTED_AUTONOMY_DISABLED')
        self.assertEqual(self.requests,[])
        report=self.base/'never.json'
        code,_,_=command(['--report',str(report),'selected-tools','--run-root',str(self.root),'--action','validate'])
        self.assertNotEqual(code,0)
        self.assertFalse(report.exists())

    def test_probe_checks_process_result_before_acceptance(self):
        self.seal()
        native = {'Reason':'PASS','Stdout':'synthetic 1.0','Stderr':'','PostExitAccounting':'POST_EXIT_EMPTY',
                  'FinalCleanupAccounting':'FINAL_CLEANUP_EMPTY','ExitCode':0,'RootProcessId':123,'ElapsedMilliseconds':1,
                  'RootProcessExited':True,'ProcessTreeClean':True,'StdoutUTF8Valid':True,'StderrUTF8Valid':True}
        with mock.patch.object(tc,'run_bounded',return_value=(0,tc._canonical(native))):
            result=tc.run_selected_tool(modops,self.root,'probe',bindings=BINDINGS,before_mutation=self.guard)
        self.assertEqual(result['native']['result'],native)
        self.assertFalse((self.root/'.execution-intent').exists())
        native['PostExitAccounting']='POST_EXIT_ACTIVE'
        with mock.patch.object(tc,'run_bounded',return_value=(0,tc._canonical(native))):
            self.refusal('SELECTED_EXECUTION',tc._selected_native,modops,Path(sys.executable),self.parent,self.tool['limits'])

    def test_manifest_and_requirement_pins_refuse_changed_bytes(self):
        self.manifest_path.write_bytes(b'{}')
        self.refusal('SELECTED_MANIFEST_NOT_FIXED',tc.selected_manifest)
        self.bind()
        self.map_path.write_bytes(b'{}')
        self.refusal('SELECTED_REQUIREMENTS_NOT_FIXED',tc.selected_requirements)

    def test_requirement_none_platform_and_runtime_are_explicit(self):
        del self.rows[0]
        self.bind()
        self.refusal('SELECTED_REQUIREMENT_UNRESOLVED',tc.resolve_selected_closure,modops,self.request,self.proposal)
        self.rows.insert(0,{'requirement_id':'restore','selected_variant_sha256':self.proposal['selected'][0],
            'source_candidate_sha256':selection.catalog.digest(self.request['variants'][0]['source']),
            'operation':'retrieve','tool_ids':[],'none_evidence_sha256':H})
        self.manifest['platform']=[]
        self.bind()
        self.refusal('SELECTED_PLATFORM_UNRESOLVED',tc.resolve_selected_closure,modops,self.request,self.proposal)

    def test_wrong_root_receipt_bindings_and_extra_files_refuse(self):
        self.seal()
        self.refusal('SELECTED_BINDING_DRIFT',tc.verify_selected_plan,modops,self.root,bindings=dict(BINDINGS,policy_sha256='0'*64),before_mutation=self.guard)
        extra=self.root/'toolchain/foreign'
        extra.write_bytes(b'foreign')
        self.refusal('SELECTED_INVENTORY',tc.verify_selected_plan,modops,self.root,bindings=BINDINGS,before_mutation=self.guard)
        self.create()
        self.seal()
        receipt=self.root/'toolchain'/tc.SELECTED_RECEIPT
        value=json.loads(receipt.read_bytes());value['root_identity']=[1,2]
        receipt.write_bytes(tc._canonical(tc._selected_seal({k:v for k,v in value.items() if k!='sha256'})))
        self.refusal('SELECTED_RECEIPT',tc.verify_selected_plan,modops,self.root,bindings=BINDINGS,before_mutation=self.guard)

    def test_baseline_receipt_or_identity_drift_invalidates_consumption(self):
        self.seal()
        self.baseline.return_value=dict(self.baseline_snapshot,receipt_sha256='0'*64)
        self.refusal('SELECTED_BASELINE_DRIFT',tc.verify_selected_plan,modops,self.root,bindings=BINDINGS,before_mutation=self.guard)
        self.assertFalse((self.root/'.execution-intent').exists())

    def test_stored_byte_drift_and_unknown_execution_refuse(self):
        self.seal()
        request=self.root/'request.json'
        raw=request.read_bytes()
        request.write_bytes(raw+b' ')
        self.refusal('SELECTED_INPUT_CHANGED',tc.verify_selected_plan,modops,self.root,bindings=BINDINGS,before_mutation=self.guard)
        request.write_bytes(raw)
        (self.root/'.execution-intent').write_bytes(b'unknown execution')
        self.refusal('SELECTED_PENDING_INTENT',tc.verify_selected_plan,modops,self.root,bindings=BINDINGS,before_mutation=self.guard)
        self.refusal('SELECTED_PENDING_INTENT',self.provision)

    def test_invalidation_rejects_wrong_seal_and_changed_owner(self):
        self.seal()
        self.refusal('SELECTED_INVALIDATION',tc.invalidate_selected_plan,modops,self.root,
            sealed_sha256='0'*64,downstream=[],reason='TOOL_DRIFT',before_mutation=self.guard)
        self.assertFalse((self.root/'invalidation.json').exists())
        owner=self.root/tc.SELECTED_OWNER
        value=json.loads(owner.read_bytes());value['trial_id']='other'
        owner.write_bytes(tc._canonical(value))
        self.refusal('SELECTED_RECORD_DIGEST',tc.invalidate_selected_plan,modops,self.root,
            sealed_sha256=H,downstream=[],reason='TOOL_DRIFT',before_mutation=self.guard)
        self.assertFalse((self.root/'invalidation.json').exists())


    def test_manifest_semantic_admission_boundaries(self):
        cases=[
            ('MANIFEST',lambda doc:doc.update(schema='unreviewed')),
            ('ADAPTER',lambda doc:doc['tools'][0]['adapter'].update(argv=['--help'])),
            ('COMPONENT',lambda doc:doc['tools'][0]['components'][0].update(publisher='unknown')),
            ('IDENTITY',lambda doc:doc['tools'][0].update(publisher='unknown')),
            ('LIMITS',lambda doc:doc['tools'][0]['limits'].update(processes=2)),
            ('ROLLBACK',lambda doc:doc['tools'][0].update(cleanup='DELETE_ALL')),
            ('DUPLICATE',lambda doc:doc['tools'].append(copy.deepcopy(doc['tools'][0]))),
            ('SOURCE',lambda doc:doc['tools'][0]['sources'][0].update(url='https://github.com/Synthetic/probe/raw/main/probe.exe')),
        ]
        for code,change in cases:
            with self.subTest(code=code):
                value=copy.deepcopy(self.manifest);change(value)
                self.refusal('SELECTED_'+code,tc.validate_selected_manifest,value)

    def test_requirement_none_and_closed_command_are_not_defaults(self):
        next(row for row in self.rows if row['tool_ids'])['none_evidence_sha256']=H
        self.bind()
        self.refusal('SELECTED_REQUIREMENTS',tc.selected_requirements)
        self.create()
        self.refusal('SELECTED_COMMAND',tc.selected_command,modops,self.root,'execute')

    def test_fresh_authorization_refuses_before_staging(self):
        self.create()
        before={p.name:p.read_bytes() for p in self.root.iterdir()}
        self.guard.return_value=dict(BINDINGS,consent_revision=4)
        self.refusal('SELECTED_AUTHORIZATION',self.provision)
        self.assertEqual({p.name:p.read_bytes() for p in self.root.iterdir()},before)
        self.assertEqual(self.requests,[])

    def test_wrong_download_hash_rolls_back_and_never_scans(self):
        self.create()
        with mock.patch.object(modops,'acquire_get',return_value=(Response(b'wrong'), 'github.com')), \
             mock.patch.object(tc,'_selected_scan',side_effect=AssertionError('unhashed scan')):
            self.refusal('SELECTED_DOWNLOAD',self.provision)
        self.assertFalse((self.root/'toolchain').exists())
        self.assertTrue((self.root/tc.SELECTED_LOCK).exists())

    def test_owner_and_rollback_root_identity_are_not_adopted(self):
        self.create()
        owner=self.root/tc.SELECTED_OWNER
        value=json.loads(owner.read_bytes());value.pop('sha256');value['root_identity']=[1,2]
        owner.write_bytes(tc._canonical(tc._selected_seal(value)))
        self.refusal('SELECTED_OWNER',self.provision)
        attempt=tc._SelectedAttempt(self.parent)
        self.parent.rename(self.base/'displaced')
        self.parent.mkdir()
        self.refusal('SELECTED_HARD_STOP',attempt.rollback)
        self.assertTrue((self.base/'displaced').exists())

    def test_receipt_preflight_and_tool_identity_are_required(self):
        self.provision()
        path=self.root/'toolchain'/tc.SELECTED_RECEIPT
        original=json.loads(path.read_bytes())
        for code,change in [
            ('PREFLIGHT',lambda value:value['preflight'].update(status='UNKNOWN')),
            ('TOOL_DRIFT',lambda value:value['inventory'][0].update(root_identity=[1,2])),
        ]:
            with self.subTest(code=code):
                value=copy.deepcopy(original);value.pop('sha256');change(value)
                path.write_bytes(tc._canonical(tc._selected_seal(value)))
                self.refusal('SELECTED_'+code,tc.seal_selected_plan,modops,self.root,before_mutation=self.guard)
                self.assertFalse((self.root/'plan-seal.json').exists())
        path.write_bytes(tc._canonical(original))

    def test_rehashed_chain_cannot_change_seal_authority(self):
        self.seal()
        path=self.root/'plan-seal.json'
        value=json.loads(path.read_bytes());value['runtime_accepted']=True
        path.write_bytes(tc._canonical(value))
        chainpath=self.root/'sealed-chain.json'
        chain=json.loads(chainpath.read_bytes())
        chain[-1]=tc._local_module('autonomy').lifecycle_receipt('PLAN_SEALED',chain[-1]['run_id'],chain[-2]['sha256'],tc._selected_digest(value))
        chainpath.write_bytes(tc._canonical(chain))
        self.refusal('SELECTED_SEAL_DRIFT',tc.verify_selected_plan,modops,self.root,bindings=BINDINGS,before_mutation=self.guard)

    def test_live_guard_stop_activity_and_protection_fail_closed(self):
        self.create()
        autonomy=modops.toolkit_sibling('autonomy')
        ap=modops.toolkit_sibling('autopilot')
        snapshot=dict(policy_sha256=H,amendment_section_sha256=H,consent_sha256=H,consent_revision=3,
                      code_paths={'selected_tools':{'honoured':True}})
        protection=mock.Mock(configured=True,roots=self.protected,raw=b'synthetic')
        protection.verify.return_value={'status':'PASS'}
        with mock.patch.object(autonomy,'status',return_value=snapshot), \
             mock.patch.object(autonomy,'_local_appdata',return_value=self.base), \
             mock.patch.object(ap,'owner_processes',return_value=['synthetic']) as activity, \
             mock.patch.object(ap,'FormalSaves',return_value=protection), \
             mock.patch.object(modops,'pd_protected_roots',return_value=[]):
            self.refusal('SELECTED_DEFER',tc.selected_cli_guard,modops,self.root)
            activity.return_value=[]
            stop=self.root/'STOP';stop.write_bytes(b'stop')
            self.refusal('SELECTED_STOPPED',tc.selected_cli_guard,modops,self.root)
            stop.unlink()
            protection.configured=False
            self.refusal('SELECTED_PROTECTION_MISSING',tc.selected_cli_guard,modops,self.root)

    def test_malformed_stored_request_and_relative_root_refuse(self):
        self.refusal('SELECTED_PROPOSAL',tc.validate_selected_requirements,modops,{},self.proposal)
        self.refusal('SELECTED_ROOT_UNSAFE',tc._selected_root,modops,Path('relative'),self.protected)
        self.assertEqual(list(self.parent.iterdir()),[])

    def test_incomplete_run_creation_is_retained_not_adopted(self):
        write=tc._selected_write
        def fail(path,value):
            if path.name=='proposal.json':raise OSError('synthetic write failure')
            return write(path,value)
        with mock.patch.object(tc,'_selected_write',side_effect=fail):
            self.refusal('SELECTED_HARD_STOP',self.create)
        roots=list(self.parent.glob('selected-*'))
        self.assertEqual(len(roots),1)
        self.assertEqual({p.name for p in roots[0].iterdir()},{'request.json'})
        self.assertEqual((roots[0]/'request.json').read_bytes(),tc._canonical(self.request))
        with self.assertRaises(tc.ToolchainError):
            tc.provision_selected_tools(modops,roots[0],before_mutation=self.guard)
        self.assertFalse((roots[0]/tc.SELECTED_OWNER).exists())

    def test_unobservable_and_unowned_files_are_never_adopted(self):
        attempt=tc._SelectedAttempt(self.parent)
        unknown=self.parent/'unknown'
        identity=tc._identity
        with mock.patch.object(tc,'_identity',side_effect=lambda st:None if stat.S_ISREG(st.st_mode) else identity(st)):
            self.refusal('SELECTED_IDENTITY',attempt.file,unknown)
        self.assertEqual(unknown.read_bytes(),b'')
        foreign=self.parent/'foreign'
        foreign.write_bytes(b'foreign')
        self.refusal('SELECTED_IDENTITY',attempt.finish,foreign)
        attempt.rollback()
        self.assertEqual(foreign.read_bytes(),b'foreign')
        self.assertTrue(unknown.exists())

    def test_scanner_error_retains_inputs_before_publication(self):
        self.create()
        failure=tc.ToolchainError('TOOLCHAIN_DEFENDER_REFUSED',record={'tool':'7zip','phase':'synthetic startup failure'})
        with mock.patch.object(tc,'scan_tool_files',side_effect=failure):
            self.refusal('SELECTED_HARD_STOP',self.provision)
        self.assertFalse((self.root/'toolchain').exists())
        self.assertTrue((self.root/tc.SELECTED_LOCK).exists())
        self.assertTrue(any(self.root.glob('stage-*')))

    def test_authorization_loss_before_rollback_retains_stage(self):
        self.create()
        def fail_download(*args,**kwargs):
            self.guard.side_effect=tc.ToolchainError('SELECTED_DEFER')
            return Response(b'wrong'),'github.com'
        with mock.patch.object(modops,'acquire_get',side_effect=fail_download):
            self.refusal('SELECTED_HARD_STOP',self.provision)
        self.assertTrue(any(self.root.glob('stage-*')))
        self.assertTrue((self.root/tc.SELECTED_LOCK).exists())
        self.assertFalse((self.root/'toolchain').exists())

    def test_partial_seal_is_never_a_consumable_plan(self):
        self.provision()
        write=tc._selected_write
        def fail(path,value):
            if path.name=='sealed-chain.json':raise OSError('synthetic write failure')
            return write(path,value)
        with mock.patch.object(tc,'_selected_write',side_effect=fail):
            self.refusal('SELECTED_HARD_STOP',tc.seal_selected_plan,modops,self.root,before_mutation=self.guard)
        self.assertTrue((self.root/'plan-seal.json').exists())
        self.assertTrue((self.root/'.seal-intent').exists())
        self.assertFalse((self.root/'sealed-chain.json').exists())
        self.refusal('SELECTED_PENDING_INTENT',tc.verify_selected_plan,modops,self.root,bindings=BINDINGS,before_mutation=self.guard)

    def test_attempt_parent_ownership_is_checked_before_creation(self):
        attempt=tc._SelectedAttempt(self.parent)
        foreign=self.parent/'foreign-parent'
        foreign.mkdir()
        def create_file():
            stream=attempt.file(foreign/'unwanted')
            stream.close()
        self.refusal('SELECTED_OWNER',create_file)
        self.refusal('SELECTED_OWNER',attempt.directory,foreign/'unwanted-dir')
        self.assertEqual(list(foreign.iterdir()),[])
        self.parent.rename(self.base/'displaced')
        self.parent.mkdir()
        self.refusal('SELECTED_OWNER',attempt.directory,self.parent/'unwanted')
        self.assertEqual(list(self.parent.iterdir()),[])

    def test_matching_foreign_files_are_not_adopted_at_publication(self):
        self.create()
        def replace_after_scan(api,folder,rows):
            record=scan(folder,rows)
            displaced=folder.with_name('displaced')
            folder.rename(displaced)
            folder.mkdir()
            for path in displaced.iterdir():
                (folder/path.name).write_bytes(path.read_bytes())
            return record
        with mock.patch.object(tc,'scan_tool_files',side_effect=replace_after_scan):
            self.refusal('SELECTED_HARD_STOP',self.provision)
        self.assertFalse((self.root/'toolchain').exists())
        self.assertEqual(next(self.root.glob('stage-*/probe/probe.exe')).read_bytes(),PAYLOADS['probe.exe'])

    def test_replaced_installed_identity_invalidates_even_matching_bytes(self):
        self.seal()
        path=self.root/'toolchain/probe/probe.exe'
        path.rename(self.base/'old-probe')
        path.write_bytes(PAYLOADS['probe.exe'])
        self.refusal('SELECTED_TOOL_DRIFT',tc.verify_selected_plan,modops,self.root,bindings=BINDINGS,before_mutation=self.guard)

    def test_license_only_cannot_authorize_binary_redistribution(self):
        for component in (False, True):
            value = copy.deepcopy(self.manifest)
            entry = value['tools'][0]
            license_ = entry['components'][0]['license'] if component else entry['license']
            license_['binary_redistribution'] = 'AUTHORIZED'
            with self.subTest(component=component):
                self.refusal('SELECTED_REDISTRIBUTION', tc.validate_selected_manifest, value)

    def test_alias_publishers_sources_and_unresolved_licenses_refuse(self):
        for component in (False, True):
            for key, value in (('publisher', 'Boris Vorontsov'), ('publisher', 'ENB Dev'),
                               ('publisher', 'Kezyma Root Builder'),
                               ('identity', 'Root_Builder'), ('identity', 'ENB.Series'),
                               ('source', 'https://github.com/enbdev/alias/releases/tag/v1'),
                               ('source', 'https://github.com/Kezyma/Root_Builder/releases/tag/v1')):
                doc = copy.deepcopy(self.manifest)
                entry = doc['tools'][0]
                target = entry['components'][0] if component else entry
                target[('component_id' if component else 'tool_id') if key == 'identity'
                       else ('source' if component else 'release') if key == 'source' else key] = value
                with self.subTest(component=component, key=key, value=value):
                    self.refusal('SELECTED_RIGHTS_EXCLUDED', tc.validate_selected_manifest, doc)
            for value in ('UNLICENSED', 'NOASSERTION', 'NONE', 'PROPRIETARY-UNKNOWN'):
                doc = copy.deepcopy(self.manifest)
                target = doc['tools'][0]['components'][0] if component else doc['tools'][0]
                target['license']['id'] = value
                with self.subTest(component=component, license=value):
                    self.refusal('SELECTED_LICENSE', tc.validate_selected_manifest, doc)

    def test_unicode_parent_refuses_before_script_or_write(self):
        self.parent = self.base / "quote\u2019;Write-Output injected;#"
        with mock.patch.object(tc, '_selected_write') as write, mock.patch.object(tc, '_selected_native') as native:
            self.refusal('SELECTED_ROOT_UNSAFE', self.create)
        write.assert_not_called()
        native.assert_not_called()
        self.assertFalse(self.parent.exists())

    def test_execution_locks_block_writes_swaps_and_parent_replacement(self):
        self.seal()
        folder = self.root/'toolchain/probe'
        def attempt(api, executable, cwd, limits):
            for name in ('probe.exe', 'library.dll'):
                path = folder/name
                with self.assertRaises(PermissionError):
                    path.write_bytes(b'swap')
                with self.assertRaises(PermissionError):
                    path.rename(folder/(name+'.old'))
                self.assertEqual(path.read_bytes(), PAYLOADS[name])
            with self.assertRaises(PermissionError):
                folder.rename(folder.with_name('old'))
            return {'result': {'Reason': 'PASS'}}
        with mock.patch.object(tc, '_selected_native', side_effect=attempt) as native:
            result = tc.run_selected_tool(modops, self.root, 'probe', bindings=BINDINGS, before_mutation=self.guard)
        self.assertEqual(result['cleanup'], 'COMPLETE')
        self.assertEqual(native.call_count, 1)
        (folder/'probe.exe').write_bytes(b'handles released')

    def test_seal_run_and_invalidation_preflight_before_first_write(self):
        self.provision()
        def blocked(target, tools):
            if not tools:
                raise tc.ToolchainError('SELECTED_PREFLIGHT')
            return {'status': 'PASS'}
        with mock.patch.object(tc, '_selected_preflight', side_effect=blocked):
            self.refusal('SELECTED_PREFLIGHT', tc.seal_selected_plan, modops, self.root, before_mutation=self.guard)
        self.assertFalse((self.root/'.seal-intent').exists())
        sealed = tc.seal_selected_plan(modops, self.root, before_mutation=self.guard)
        before = {p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()}
        with mock.patch.object(tc, '_selected_preflight', side_effect=blocked):
            self.refusal('SELECTED_PREFLIGHT', tc.run_selected_tool, modops, self.root, 'probe',
                         bindings=BINDINGS, before_mutation=self.guard)
            self.refusal('SELECTED_PREFLIGHT', tc.invalidate_selected_plan, modops, self.root,
                         sealed_sha256=tc._selected_digest(sealed), downstream=[H], reason='TOOL_DRIFT', before_mutation=self.guard)
        self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()}, before)
        self.assertFalse(any(self.root.glob('work-*')))

    def test_missing_formal_metadata_refuses_create(self):
        formal = modops.toolkit_sibling('autopilot').FormalSaves
        with mock.patch.object(formal, 'baseline_source', return_value=(self.base, self.base/'none', False, 'fixture')):
            self.refusal('SELECTED_PROTECTION_MISSING', self.create)
        with mock.patch.object(formal, 'baseline_read', return_value=([], b'synthetic S5 binding')):
            self.refusal('SELECTED_PROTECTION_MISSING', self.create)
        with mock.patch.object(formal, 'baseline_read', return_value=([self.protected[2]], b'changed')):
            self.refusal('SELECTED_PROTECTION_MISSING', self.create)
        self.assertEqual(list(self.parent.iterdir()), [])

    def test_timeout_retains_intent_and_never_returns_success_receipt(self):
        self.seal()
        before = (self.root/'plan-seal.json').read_bytes()
        def timeout(api, executable, cwd, limits):
            return tc.run_bounded(api, [sys.executable, '-I', '-B', '-c', 'import time; time.sleep(60)'],
                                  cwd, dict(os.environ, TEMP=str(cwd), TMP=str(cwd)), 1, 4096)
        with mock.patch.object(tc, '_selected_native', side_effect=timeout):
            error = self.refusal('SELECTED_HARD_STOP', tc.run_selected_tool, modops, self.root, 'probe',
                                 bindings=BINDINGS, before_mutation=self.guard)
        self.assertIn(error.record['cause'], ('TOOLCHAIN_TIMEOUT', 'TOOLCHAIN_DEADLINE'))
        self.assertTrue((self.root/'.execution-intent').exists())
        self.assertEqual((self.root/'plan-seal.json').read_bytes(), before)
        self.assertEqual(json.loads((self.root/'invalidation.json').read_bytes())['reason'], 'EXECUTION_UNKNOWN')
        self.refusal('SELECTED_INVALIDATED', tc.run_selected_tool, modops, self.root, 'probe',
                     bindings=BINDINGS, before_mutation=self.guard)

    def test_output_link_and_external_output_api_refusals_preserve_foreign_bytes(self):
        outside = self.base/'foreign'
        outside.mkdir()
        foreign = outside/'keep.txt'
        foreign.write_bytes(b'foreign bytes')
        workspace_type = tc.Workspace
        for kind in ('junction', 'outside'):
            with self.subTest(kind=kind):
                self.create()
                self.seal()
                captured = []
                def capture(parent, run_id):
                    workspace = workspace_type(parent, run_id)
                    captured.append(workspace)
                    return workspace
                def invalid(api, executable, cwd, limits):
                    workspace, = captured
                    self.assertEqual(workspace.path, cwd)
                    if kind == 'junction':
                        import _winapi
                        _winapi.CreateJunction(str(outside), str(cwd/'link'))
                    else:
                        # External names are rejected before a write can reach them.
                        workspace.output(str(foreign)).write_bytes(b'overwrite')
                    return {'result': {'Reason': 'PASS'}}
                with mock.patch.object(tc, 'Workspace', side_effect=capture), mock.patch.object(tc,'_selected_native',side_effect=invalid):
                    error = self.refusal('SELECTED_HARD_STOP', tc.run_selected_tool, modops, self.root, 'probe',
                                         bindings=BINDINGS, before_mutation=self.guard)
                self.assertEqual(error.record['cause'], 'TOOLCHAIN_OUTPUT_UNDECLARED' if kind == 'junction' else 'TOOLCHAIN_WORKDIR_INVALID')
                self.assertEqual(foreign.read_bytes(), b'foreign bytes')
                self.assertTrue((self.root/'.execution-intent').exists())

    def authorize_redistribution(self, permission='ALLOW_BINARY_REDISTRIBUTION'):
        binaries = [{'file': r['file'], 'sha256': r['sha256']} for r in sorted(self.tool['outputs'], key=lambda r:r['file'])
                    if r['file'].endswith(('.exe', '.dll'))]
        raw = tc._canonical({'schema': 'modops.binary-redistribution.v1', 'release': self.tool['release'],
                             'binaries': binaries, 'permission': permission})
        row = {'file': 'Permission.json', 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
        source = dict(row, url='https://github.com/example/tools/releases/download/v1/Permission.json')
        self.tool['sources'].append(source)
        self.tool['outputs'].append(row)
        component = copy.deepcopy(self.tool['components'][-1])
        component.update(component_id=row['file'], file=row['file'], sha256=row['sha256'], source=source['url'])
        self.tool['components'].append(component)
        self.tool['roots'].append(row['file'])
        self.tool['limits']['files'] += 1
        self.tool['limits']['bytes'] += len(raw)
        self.tool['license'].update(binary_redistribution='AUTHORIZED',
            redistribution_evidence={'file': row['file'], 'sha256': row['sha256'], 'release': self.tool['release'], 'binaries': binaries})
        mock.patch.dict(PAYLOADS, {row['file']: raw}).start()
        self.bind()

    def test_redistribution_evidence_binds_separate_file_release_and_exact_binaries(self):
        self.authorize_redistribution()
        tc.validate_selected_manifest(self.manifest)
        for key, value in (('file', 'License.txt'), ('sha256', H), ('release', 'https://github.com/example/tools/releases/tag/v2'),
                           ('binaries', []), ('binaries', [{'file':'probe.exe','sha256':H}])):
            doc = copy.deepcopy(self.manifest)
            doc['tools'][0]['license']['redistribution_evidence'][key] = value
            with self.subTest(key=key, value=value):
                self.refusal('SELECTED_REDISTRIBUTION', tc.validate_selected_manifest, doc)
        for component in (False, True):
            doc = copy.deepcopy(self.manifest)
            license_ = doc['tools'][0]['license']
            license_['redistribution_evidence'].update(file=license_['evidence_file'], sha256=license_['evidence_sha256'])
            if component:
                doc['tools'][0]['components'][0]['license'] = copy.deepcopy(license_)
                doc['tools'][0]['license'] = copy.deepcopy(self.tool['components'][-1]['license'])
            with self.subTest(component=component, evidence='same licence file and digest'):
                self.refusal('SELECTED_REDISTRIBUTION', tc.validate_selected_manifest, doc)
        self.assertEqual(self.seal()['graph']['tools'][0]['license']['binary_redistribution'], 'AUTHORIZED')
        self.assertEqual((self.root/'toolchain/probe/Permission.json').read_bytes(), PAYLOADS['Permission.json'])

    def test_separately_hashed_redistribution_denial_cannot_publish(self):
        self.authorize_redistribution(permission='LOCAL_USE_ONLY')
        self.create()
        self.refusal('SELECTED_REDISTRIBUTION', self.provision)
        self.assertFalse((self.root/'toolchain').exists())
        self.assertFalse((self.root/'plan-seal.json').exists())

    def test_postrun_inventory_drift_records_tool_drift(self):
        sealed = self.seal()
        def drift(api, executable, cwd, limits):
            (executable.parent/'unlisted').write_bytes(b'foreign addition')
            return {'result': {'Reason': 'PASS'}}
        with mock.patch.object(tc, '_selected_native', side_effect=drift):
            self.refusal('SELECTED_HARD_STOP', tc.run_selected_tool, modops, self.root, 'probe',
                         bindings=BINDINGS, before_mutation=self.guard)
        record = json.loads((self.root/'invalidation.json').read_bytes())
        self.assertEqual((record['reason'], record['sealed_sha256']), ('TOOL_DRIFT', tc._selected_digest(sealed)))
        self.assertEqual((self.root/'toolchain/probe/unlisted').read_bytes(), b'foreign addition')

    def test_execution_lock_platform_and_open_failure_refuse(self):
        sealed = self.seal()
        with mock.patch.object(tc.os, 'name', 'posix'):
            self.refusal('SELECTED_EXECUTION_LOCK', tc._selected_execution_handles(self.root, sealed).__enter__)
        import ctypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        fake = SimpleNamespace(CreateFileW=mock.Mock(return_value=ctypes.c_void_p(-1).value), CloseHandle=kernel.CloseHandle)
        with mock.patch.object(ctypes, 'WinDLL', return_value=fake):
            self.refusal('SELECTED_EXECUTION_LOCK', tc._selected_execution_handles(self.root, sealed).__enter__)

    def test_formal_metadata_read_error_refuses_before_creation(self):
        formal = modops.toolkit_sibling('autopilot').FormalSaves
        with mock.patch.object(formal, 'baseline_read', side_effect=OSError('unreadable metadata')):
            self.refusal('SELECTED_PROTECTION_MISSING', self.create)
        self.assertEqual(list(self.parent.iterdir()), [])

    def test_execution_handle_hash_and_identity_refuse_pre_dispatch_races(self):
        sealed = self.seal()
        folder = self.root/'toolchain/probe'
        path = folder/'probe.exe'
        # Same size and identity, different bytes: only the held-handle hash catches it.
        path.write_bytes(b'x' * len(PAYLOADS['probe.exe']))
        self.refusal('SELECTED_TOOL_DRIFT', tc._selected_execution_handles(self.root, sealed).__enter__)
        path.write_bytes(PAYLOADS['probe.exe'])
        path.rename(self.base/'displaced-exe')
        path.write_bytes(PAYLOADS['probe.exe'])
        self.refusal('SELECTED_TOOL_DRIFT', tc._selected_execution_handles(self.root, sealed).__enter__)
        folder.rename(folder.with_name('displaced-folder'))
        folder.mkdir()
        self.refusal('SELECTED_TOOL_DRIFT', tc._selected_execution_handles(self.root, sealed).__enter__)

    def test_pre_dispatch_race_durably_invalidates_seal(self):
        sealed = self.seal()
        original = tc.Workspace
        def raced(parent, run_id):
            workspace = original(parent, run_id)
            path = self.root/'toolchain/probe/probe.exe'
            path.write_bytes(b'x' * len(PAYLOADS['probe.exe']))
            return workspace
        with mock.patch.object(tc, 'Workspace', side_effect=raced), mock.patch.object(tc, '_selected_native') as native:
            self.refusal('SELECTED_HARD_STOP', tc.run_selected_tool, modops, self.root, 'probe',
                         bindings=BINDINGS, before_mutation=self.guard)
        native.assert_not_called()
        record = json.loads((self.root/'invalidation.json').read_bytes())
        self.assertEqual((record['reason'], record['sealed_sha256']), ('TOOL_DRIFT', tc._selected_digest(sealed)))

    def test_malformed_protected_extras_do_not_replace_derived_roots(self):
        self.refusal('SELECTED_PROTECTION_MISSING', tc.create_selected_run, modops, self.parent,
            self.request, self.proposal, self.chain, BINDINGS, trial_id='trial', protected_roots='not-roots',
            baseline_root=self.base/'baseline', before_mutation=self.guard)
        self.assertEqual(list(self.parent.iterdir()), [])

    def test_authorization_loss_during_formal_metadata_read_refuses_creation(self):
        formal = modops.toolkit_sibling('autopilot').FormalSaves
        def observe(reader, path):
            self.guard.return_value = dict(BINDINGS, consent_revision=4)
            reader.tick()
            return [self.protected[2]], b'synthetic S5 binding'
        with mock.patch.object(formal, 'baseline_read', side_effect=observe):
            self.refusal('SELECTED_AUTHORIZATION', self.create)
        self.assertEqual(list(self.parent.iterdir()), [])

    def test_safe_create_binds_real_shaped_configured_protected_roots(self):
        # Exercise the real root-list API and checkout baseline path validator,
        # with every configured path redirected to disposable fixture data.
        (self.base/'private-evidence').mkdir()
        metadata = self.base/'metadata/FORMAL-SAVES.json'
        metadata.parent.mkdir()
        metadata.write_bytes(b'synthetic S5 binding')
        formal = modops.toolkit_sibling('autopilot').FormalSaves
        extra = self.base/'caller-extra'
        with mock.patch.object(modops, 'DEFAULT_MO2', str(self.protected[0])), \
                mock.patch.object(modops, 'GAME_DATA', str(self.protected[1]/'Data')), \
                mock.patch.object(modops, 'documents_dir', return_value=self.base/'documents'), \
                mock.patch.object(modops, 'FORMAL_BASELINE', metadata), \
                mock.patch.object(modops, 'pd_protected_roots', self.real_protected_roots), \
                mock.patch.object(formal, 'baseline_source', side_effect=lambda toolkit, baseline:
                                  self.real_baseline_source(self.base, baseline)):
            root = tc.create_selected_run(modops, self.parent, self.request, self.proposal, self.chain, BINDINGS,
                trial_id='trial', protected_roots=[extra], baseline_root=self.base/'baseline', before_mutation=self.guard)
            expected = {str(path) for _, path in modops.pd_protected_roots()} | {str(self.protected[2]), str(extra)}
        owner = json.loads((root/tc.SELECTED_OWNER).read_bytes())
        self.assertEqual(set(owner['protected_roots']), expected)
        self.assertIn(str(self.protected[0]), owner['protected_roots'])
        self.assertIn(str(self.protected[1]), owner['protected_roots'])
        self.assertEqual(json.loads((root/'proposal.json').read_bytes()), self.proposal)
        self.assertEqual(self.requests, [])

    def test_source_asset_alias_refuses_with_components_on_release(self):
        for publisher, repository in (('enbdev', 'alias'), ('Kezyma', 'Root_Builder')):
            doc = copy.deepcopy(self.manifest)
            entry = doc['tools'][0]
            for component in entry['components']:
                component['source'] = entry['release']
            entry['sources'][0]['url'] = f'https://github.com/{publisher}/{repository}/releases/download/v1/probe.exe'
            with self.subTest(publisher=publisher):
                self.refusal('SELECTED_RIGHTS_EXCLUDED', tc.validate_selected_manifest, doc)

    def test_wanted_tool_alias_refuses_before_unpinned_lookup(self):
        for alias in ('ENB.Series', 'Root_Builder'):
            for row in self.rows:
                if row['tool_ids']:
                    row['tool_ids'] = [alias]
            self.bind()
            with self.subTest(alias=alias):
                self.refusal('SELECTED_RIGHTS_EXCLUDED', tc.resolve_selected_closure, modops, self.request, self.proposal)
        self.assertEqual(self.requests, [])
        self.assertEqual(list(self.parent.iterdir()), [])

if __name__=='__main__':
    unittest.main()
