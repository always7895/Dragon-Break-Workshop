# Builds tools\Launcher\bin\SkyrimModOps.exe with the C# compiler that ships with Windows (.NET Framework 4.x). The EXE
# carries the toolkit (tools\modops.py, tools\nexus_mcp.py, scripts\runtime, the config templates) as resources with a
# SHA256 manifest; the profile names in the bundled rules are blanked, because they belong to one machine.
param([string]$OutDir = (Join-Path $PSScriptRoot 'bin'), [string]$Python = 'python')
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).ProviderPath
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) { throw "csc.exe not found at $csc (.NET Framework 4.x is part of Windows 10/11)" }

# The payload: tracked files only, so a local settings file or evidence never ends up in the EXE. A folder without Git (the
# public export) takes the same paths from disk; it has no local files to leak.
# GenerationHost sources are byte-binding inputs of generation_execution, not compiled or admitted by this build.
$paths = 'tools/modops.py', 'tools/nexus_mcp.py', 'tools/candidate_sources.py', 'tools/candidate_research.py', 'tools/candidate_review.py', 'tools/semantic_patch.py', 'tools/trial_localization.py', 'tools/artifact_intake.py', 'tools/localization_binary.py', 'tools/container_layer.py', 'tools/generation_native.py', 'tools/generation_output.py', 'tools/generation_execution.py', 'tools/generation_package.py', 'tools/generation_host.py', 'tools/GenerationHost/GenerationHost.csproj', 'tools/GenerationHost/Program.cs', 'tools/GenerationHost/Protocol.cs', 'tools/GenerationHost/EngineSession.cs', 'tools/GenerationHost/OwnedPaths.cs', 'tools/native_admission.py', 'tools/native_archive.py', 'tools/native_intent.py', 'tools/localization_inline.py', 'tools/localization_inline_intent.py', 'tools/admission_continuation.py', 'tools/font_coverage.py', 'tools/trial_qa_native.py', 'tools/autonomy.py', 'tools/autonomy_supply.py', 'tools/autonomy_synth.py', 'tools/autopilot.py', 'tools/system_one.py', 'tools/system_one_client.py', 'scripts/runtime', 'scripts/development/Defender-Scan.ps1', 'scripts/development/Bounded-Native.ps1', 'scripts/development/Generation-Native.ps1', 'config/local-settings.example.json', 'config/modops-rules.json', 'config/autonomy-policy.json', 'docs/development/dedicated-instance-exemption.md'
if (Test-Path -LiteralPath (Join-Path $repo '.git')) {
  $tracked = @(& git -C $repo ls-files -- $paths)
  if ($LASTEXITCODE -ne 0) { throw 'git ls-files failed' }
} else {
  $tracked = @(foreach ($p in $paths) {
    $full = Join-Path $repo ($p -replace '/', '\')
    if (Test-Path -LiteralPath $full -PathType Leaf) { $p }
    elseif (Test-Path -LiteralPath $full -PathType Container) {
      Get-ChildItem -LiteralPath $full -Recurse -File | Where-Object { $_.FullName -notmatch '\\__pycache__\\' } |
        ForEach-Object { $_.FullName.Substring($repo.Length + 1).Replace('\', '/') }
    }
  })
}
if (-not $tracked.Count) { throw 'no toolkit files found' }
# Never silently ship a CLI whose allowlisted sibling modules were omitted (e.g. untracked working-copy additions).
foreach ($module in @('tools/modops.py', 'tools/nexus_mcp.py', 'tools/candidate_sources.py', 'tools/candidate_research.py', 'tools/candidate_review.py', 'tools/semantic_patch.py', 'tools/trial_localization.py', 'tools/artifact_intake.py', 'tools/localization_binary.py', 'tools/container_layer.py', 'tools/generation_native.py', 'tools/generation_output.py', 'tools/generation_execution.py', 'tools/generation_package.py', 'tools/generation_host.py', 'tools/GenerationHost/GenerationHost.csproj', 'tools/GenerationHost/Program.cs', 'tools/GenerationHost/Protocol.cs', 'tools/GenerationHost/EngineSession.cs', 'tools/GenerationHost/OwnedPaths.cs', 'tools/native_admission.py', 'tools/native_archive.py', 'tools/native_intent.py', 'tools/localization_inline.py', 'tools/localization_inline_intent.py', 'tools/admission_continuation.py', 'tools/font_coverage.py', 'tools/trial_qa_native.py', 'tools/autonomy.py', 'tools/autonomy_supply.py', 'tools/autonomy_synth.py', 'tools/autopilot.py', 'tools/system_one.py', 'tools/system_one_client.py', 'config/autonomy-policy.json', 'scripts/development/Defender-Scan.ps1', 'scripts/development/Bounded-Native.ps1', 'scripts/development/Generation-Native.ps1', 'docs/development/dedicated-instance-exemption.md')) {
  if ($tracked -notcontains $module) { throw "required toolkit module is outside the qualified payload: $module" }
}
$stage = Join-Path ([IO.Path]::GetTempPath()) ('modops-launcher-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $stage | Out-Null
try {
  $manifest = New-Object System.Text.StringBuilder
  $resources = @()
  foreach ($rel in ($tracked | Sort-Object)) {
    $src = Join-Path $repo ($rel -replace '/', '\')
    $dst = Join-Path $stage ($rel -replace '/', '\')
    New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
    if ($rel -eq 'config/modops-rules.json') {
      & $Python -B -c "import json,sys; r=json.load(open(sys.argv[1],encoding='utf-8')); r['qa_profile']=''; r['formal_profile']=''; open(sys.argv[2],'w',encoding='utf-8',newline='\n').write(json.dumps(r,ensure_ascii=False,indent=1)+'\n')" $src $dst
      if ($LASTEXITCODE -ne 0) { throw 'rules transform failed' }
    } else {
      Copy-Item -LiteralPath $src -Destination $dst
    }
    $hash = (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash.ToLowerInvariant()
    [void]$manifest.Append("$rel`t$hash`n")
    $resources += "/resource:$dst,payload/$rel"
  }
  # F-0b-1: the exemption rule document ships in the payload, so Table P row P1 (the rule digest) can hold in bundle mode. It must be rule v1 byte for byte.
  $ruleSha = '230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6'
  $ruleDoc = Join-Path $stage 'docs\development\dedicated-instance-exemption.md'
  if (-not (Test-Path -LiteralPath $ruleDoc -PathType Leaf) -or (Get-FileHash -LiteralPath $ruleDoc -Algorithm SHA256).Hash.ToLowerInvariant() -cne $ruleSha) { throw 'the bundled exemption rule document is missing or is not rule v1' }
  # The stamp binds the staged bytes to one committed HEAD, never just Git's working-tree stat cache.
  $payloadList = Join-Path $stage 'autonomy-payload-list.txt'
  $listText = '#paths ' + ($paths -join "`t") + "`n" + ($tracked -join "`n") + "`n"
  [IO.File]::WriteAllText($payloadList, $listText, (New-Object System.Text.UTF8Encoding($false)))
  $stampFile = Join-Path $stage 'config\autonomy-build.json'
  # stdout only: native stderr redirection under PS 5.1 ErrorActionPreference=Stop would throw.
  $stampOutput = @(& $Python -I -B (Join-Path $repo 'tools\autonomy.py') build-stamp --root $repo --stage $stage --payload-list $payloadList --out $stampFile)
  $stampExit = $LASTEXITCODE
  if ($stampOutput.Count -ne 1) { throw 'invalid autonomy build-stamp output' }
  if ($stampExit -eq 0) {
    $stamp = [IO.File]::ReadAllText($stampFile) | ConvertFrom-Json
    $stagedPolicyHash = (Get-FileHash -LiteralPath (Join-Path $stage 'config\autonomy-policy.json') -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($stamp.policy_sha256 -cne $stagedPolicyHash) { throw 'autonomy stamp does not match staged policy' }
    if ($stampOutput[0] -cne ('BOUND ' + $stagedPolicyHash)) { throw 'invalid autonomy bound result' }
    $stampHash = (Get-FileHash -LiteralPath $stampFile -Algorithm SHA256).Hash.ToLowerInvariant()
    [void]$manifest.Append("config/autonomy-build.json`t$stampHash`n")
    $resources += "/resource:$stampFile,payload/config/autonomy-build.json"
  } elseif ($stampExit -eq 3) {
    if ($stampOutput[0] -cnotmatch '^NOT_BOUND ([A-Z0-9_]+)$' -or (Test-Path -LiteralPath $stampFile)) { throw 'invalid autonomy unbound result' }
    "autonomy: not bound ($($Matches[1]))"
  } else {
    throw "autonomy build-stamp failed (exit $stampExit): $($stampOutput[0])"
  }
  $manifestFile = Join-Path $stage 'payload.manifest'
  [IO.File]::WriteAllText($manifestFile, $manifest.ToString(), (New-Object System.Text.UTF8Encoding($false)))
  $resources += "/resource:$manifestFile,payload.manifest"

  New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
  $exe = Join-Path $OutDir 'SkyrimModOps.exe'
  $refs = 'System.dll', 'System.Drawing.dll', 'System.Windows.Forms.dll', 'System.Web.Extensions.dll', 'System.Security.dll',
          'System.IO.Compression.dll', 'System.IO.Compression.FileSystem.dll'
  $sources = Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.cs' | ForEach-Object FullName
  $cscArgs = @('/nologo', '/target:winexe', '/optimize+', '/codepage:65001', "/out:$exe") + ($refs | ForEach-Object { "/reference:$_" }) + $resources + $sources
  & $csc @cscArgs
  if ($LASTEXITCODE -ne 0) { throw "csc failed with exit $LASTEXITCODE" }
  "$exe ($($tracked.Count) toolkit files, sha256 $((Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash))"
} finally {
  Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
}
