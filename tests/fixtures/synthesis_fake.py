import hashlib, json, os, pathlib, struct, sys, time
args = sys.argv[1:]
option = lambda n: pathlib.Path(args[args.index(n) + 1])
output, profile = option('--OutputDirectory'), json.loads(option('--PipelineSettingsPath').read_text(encoding='utf-8'))['Profiles'][0]
settings_path = option('--ExtraDataFolder') / profile['Nickname'] / 'Merge' / 'settings.json'
settings = json.loads(settings_path.read_text(encoding='utf-8'))
mode = settings.get('mode', 'ok')
if profile['UpdateLoadOrderAfterRun'] or profile['IgnoreMissingMods']: raise RuntimeError('unsafe profile')
if mode == 'timeout':
    if settings.get('child_pid_file'): pathlib.Path(settings['child_pid_file']).write_text(str(os.getpid()), encoding='ascii')
    time.sleep(60)
if mode == 'missing': sys.exit(0)
order = option('--LoadOrderFilePath').read_text(encoding='utf-8')
if '*Synthesis.esp' in order: raise RuntimeError('previous output fed back into patcher')
state = option('--PersistencePath') / 'FormIDs.txt'
if settings.get('expect_state') and not state.is_file(): raise RuntimeError('lost persisted FormIDs')
state.write_text('Synthesis.esp:000800\n', encoding='utf-8')
sub = lambda t, b: t + struct.pack('<H', len(b)) + b
plugin = lambda a, m='Skyrim.esm': (b := sub(b'HEDR', struct.pack('<fII', 1.71, 0, 0x801)) + sub(b'CNAM', a.encode() + b'\0') + sub(b'MAST', m.encode() + b'\0') + sub(b'DATA', bytes(8)), struct.pack('<4sIIIIHH', b'TES4', len(b), 0, 0, 0, 44, 0) + b)[1]
source = option('--DataFolderPath') / 'Skyrim.esm'
author = hashlib.sha256(source.read_bytes() + order.encode()).hexdigest()
res = plugin(author, 'Missing.esm' if mode == 'bad-master' else 'Skyrim.esm')
if mode == 'light': res = res[:8] + struct.pack('<I', 0x200) + res[12:]
(output / 'Synthesis.esp').write_bytes(res)
if mode == 'extra': (output / 'Surprise.esp').write_bytes(plugin(author))
if mode == 'malformed': (output / 'Synthesis.esp').write_bytes(b'TES4' + bytes(20))
if mode == 'mutate-input': source.write_bytes(plugin('changed externally', ''))
if mode == 'mutate-settings': settings_path.write_text('{}', encoding='utf-8')
print('authored fake diagnostic', file=sys.stderr)
if mode == 'mutate-archive': (option('--DataFolderPath') / 'test.bsa').write_bytes(b'changed during execution')
if mode == 'mutate-archive-restored-mtime':
    arch = option('--DataFolderPath') / 'test.bsa'
    b4, data = arch.stat(), arch.read_bytes()
    arch.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    os.utime(arch, ns=(b4.st_atime_ns, b4.st_mtime_ns))
print('authored fake completed')
if mode == 'failure': sys.exit(7)