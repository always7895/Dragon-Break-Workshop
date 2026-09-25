#Requires -Version 5.1
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Bounded-Native.ps1')
function Assert([bool]$condition,[string]$reason) { if (-not $condition) { throw "BOUNDED_NATIVE_TEST_FAILED:$reason" } }
$observations = New-Object 'System.Collections.Generic.List[object]'
function Record-Result([string]$name,$result) { [void]$observations.Add([pscustomobject]@{Name=$name;Result=$result}) }
function Test-FreshOwnedResult($result,[string]$token) {
 if ($result.Reason -cne 'PASS' -or -not $result.RootProcessExited -or $result.RootProcessId -le 0 -or -not $result.ProcessTreeClean -or $result.PostExitAccounting -cne 'POST_EXIT_EMPTY' -or $result.FinalCleanupAccounting -cne 'FINAL_CLEANUP_EMPTY') { return $false }
 $pattern = '^INVOCATION=' + [regex]::Escape($token) + ';ROOT_PID=' + [regex]::Escape([string]$result.RootProcessId) + ';ROOT_START_UTC_TICKS=([0-9]+)\r?$'
 return [regex]::IsMatch([string]$result.Stdout,$pattern,[Text.RegularExpressions.RegexOptions]::Multiline)
}
function Assert-ProcessAbsent([int]$processId,[Int64]$startUtcTicks,[string]$name) {
 $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
 Assert ($null -eq $process) ("OWNED_PROCESS_STILL_PRESENT:" + $name + ':' + $processId + ':' + $startUtcTicks)
}
$temporary = Join-Path ([IO.Path]::GetTempPath()) ('modops-owned-child-' + [Guid]::NewGuid().ToString('N'))
$priorPath = $env:PATH
$sentinel = $null
[void][IO.Directory]::CreateDirectory($temporary)
try {
 $first = Join-Path $temporary 'first applications'
 $second = Join-Path $temporary 'second applications'
 [void][IO.Directory]::CreateDirectory($first)
 [void][IO.Directory]::CreateDirectory($second)
 $executable = Join-Path $first 'synthetic-child.exe'
 Add-Type -OutputAssembly $executable -OutputType ConsoleApplication -TypeDefinition @'
using System;
using System.Diagnostics;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
class SyntheticOwnedChild {
 static int Main(string[] args) {
  if(args.Length==0)return 9;
  switch(args[0]) {
   case "echo":
    Console.WriteLine(Convert.ToBase64String(Encoding.UTF8.GetBytes(typeof(SyntheticOwnedChild).Assembly.Location)));
    for(int i=1;i<args.Length;i++)Console.WriteLine(Convert.ToBase64String(Encoding.UTF8.GetBytes(args[i])));
    Console.Error.Write("diagnostic");return 0;
   case "raw-invalid":case "raw-split":case "raw-unicode":case "raw-invalid-nonzero":
    byte[] data=new byte[]{255};
    if(args[0]=="raw-split")data=Encoding.UTF8.GetBytes("A\u20ac");
    else if(args[0]=="raw-unicode")data=Encoding.UTF8.GetBytes("A\u20ac\u65e5\u672c\u8a9e\ud83d\ude00");
    using(System.IO.Stream stream=args[1]=="stdout"?Console.OpenStandardOutput():Console.OpenStandardError()){stream.Write(data,0,data.Length);}
    return args[0]=="raw-invalid-nonzero"?7:0;
   case "nonzero":Console.Write("partial success");Console.Error.Write("failure");return 7;
   case "sleep":Thread.Sleep(60000);return 0;
   case "stdout":for(int i=0;i<10000;i++)Console.Write(new string('x',1024));return 0;
   case "stderr":for(int i=0;i<10000;i++)Console.Error.Write(new string('y',1024));return 0;
   case "both":Task a=Task.Run(()=>{for(int i=0;i<10000;i++)Console.Write(new string('x',1024));});Task b=Task.Run(()=>{for(int i=0;i<10000;i++)Console.Error.Write(new string('y',1024));});Task.WaitAll(a,b);return 0;
   case "identity":using(Process root=Process.GetCurrentProcess()){Console.WriteLine("INVOCATION="+args[1]+";ROOT_PID="+root.Id+";ROOT_START_UTC_TICKS="+root.StartTime.ToUniversalTime().Ticks);return 0;}
   case "descendant":using(Process root=Process.GetCurrentProcess()){ProcessStartInfo p=new ProcessStartInfo(typeof(SyntheticOwnedChild).Assembly.Location,"sleep");p.UseShellExecute=false;using(Process child=Process.Start(p)){Console.WriteLine("ROOT_PID="+root.Id+";ROOT_START_UTC_TICKS="+root.StartTime.ToUniversalTime().Ticks+";DESCENDANT_PID="+child.Id+";DESCENDANT_START_UTC_TICKS="+child.StartTime.ToUniversalTime().Ticks);}return 0;}
  }
  return 8;
 }
}
'@
 $override = Join-Path $second 'synthetic-child.exe'
 Copy-Item -LiteralPath $executable -Destination $override
 $env:PATH = "$first;$second;$priorPath"
 # Functions and aliases with this name must never be invoked.
 function synthetic-child.exe { throw 'FUNCTION_SHADOW_EXECUTED' }
 Set-Alias -Name synthetic-child.exe -Value Write-Error
 $arguments = @('echo','','with spaces','a"b','tail\','two\\"quotes',([string][char]0x65e5 + [char]0x672c))
 foreach ($application in @('synthetic-child.exe',$override)) {
  $r = Invoke-BoundedNative -FilePath $application -ArgumentList $arguments -TimeoutSeconds 10 -MaxOutputBytes 4096
  Record-Result ('normal_' + [IO.Path]::GetFileName($application)) $r
  Assert ($r.Reason -eq 'PASS' -and $r.ExitCode -eq 0 -and $r.RootProcessExited -and $r.PostExitAccounting -ceq 'POST_EXIT_EMPTY' -and $r.FinalCleanupAccounting -ceq 'FINAL_CLEANUP_EMPTY' -and $r.ProcessTreeClean) ("NORMAL:" + ($r | ConvertTo-Json -Compress))
  Assert ($r.Stderr -ceq 'diagnostic') 'STDERR_SEPARATE'
  $lines = @($r.Stdout.TrimEnd([char[]]"`r`n") -split "`r?`n")
  $decoded = @($lines | ForEach-Object { [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($_)) })
  $expected = $executable
  if ($application -eq $override) { $expected = $override }
  Assert ($decoded[0] -ceq $expected) 'EXACTLY_ONE_APPLICATION'
  Assert ($decoded.Count -eq $arguments.Count) 'ARGUMENT_COUNT'
  for ($i=1; $i -lt $arguments.Count; $i++) { Assert ($decoded[$i] -ceq $arguments[$i]) "ARGUMENT_$i" }
 }
 foreach ($case in @(@('nonzero','NONZERO_EXIT'),@('sleep','DEADLINE_EXCEEDED'),@('stdout','STDOUT_LIMIT'),@('stderr','STDERR_LIMIT'))) {
  $r = Invoke-BoundedNative -FilePath $executable -ArgumentList @($case[0]) -TimeoutSeconds 1 -MaxOutputBytes 1024
  Record-Result $case[0] $r
  Assert ($r.Reason -ceq $case[1]) $case[0]
  Assert ($r.ProcessTreeClean -and $r.ElapsedMilliseconds -lt 5000) 'BOUNDED_OWNED_CLEANUP'
  Assert ([Text.Encoding]::UTF8.GetByteCount($r.Stdout) -le 1024 -and [Text.Encoding]::UTF8.GetByteCount($r.Stderr) -le 1024) 'RETAINED_BYTE_LIMIT'
 }
 $token = [Guid]::NewGuid().ToString('N')
 $r = Invoke-BoundedNative -FilePath $executable -ArgumentList @('identity',$token) -TimeoutSeconds 10 -MaxOutputBytes 1024
 Record-Result 'fresh_normal' $r
 Assert (Test-FreshOwnedResult $r $token) 'FRESH_NORMAL_INVOCATION_AND_NATURAL_CLEANUP'
 Assert (-not (Test-FreshOwnedResult $r ('stale-' + $token))) 'STALE_OR_MISMATCHED_RESULT_NOT_FRESH'
 $normalMatch = [regex]::Match([string]$r.Stdout,'ROOT_START_UTC_TICKS=([0-9]+)')
 Assert $normalMatch.Success 'FRESH_NORMAL_START_EVIDENCE'
 Assert-ProcessAbsent $r.RootProcessId ([Int64]$normalMatch.Groups[1].Value) 'fresh_normal_root'
 $r = Invoke-BoundedNative -FilePath $executable -ArgumentList @('descendant') -TimeoutSeconds 10 -MaxOutputBytes 1024
 Record-Result 'descendant' $r
 Assert ($r.Reason -ceq 'CLEANUP_UNPROVEN' -and $r.RootProcessExited -and $r.PostExitAccounting -ceq 'POST_EXIT_ACTIVE' -and $r.FinalCleanupAccounting -ceq 'FINAL_CLEANUP_EMPTY' -and $r.ProcessTreeClean) ('DESCENDANT_NONPASS_WITH_FINAL_CLEANUP:' + ($r | ConvertTo-Json -Compress))
 $descendantMatch = [regex]::Match([string]$r.Stdout,'ROOT_PID=([0-9]+);ROOT_START_UTC_TICKS=([0-9]+);DESCENDANT_PID=([0-9]+);DESCENDANT_START_UTC_TICKS=([0-9]+)')
 Assert ($descendantMatch.Success -and [Int32]$descendantMatch.Groups[1].Value -eq $r.RootProcessId) 'DESCENDANT_PID_START_EVIDENCE'
 Assert-ProcessAbsent ([Int32]$descendantMatch.Groups[1].Value) ([Int64]$descendantMatch.Groups[2].Value) 'descendant_root'
 Assert-ProcessAbsent ([Int32]$descendantMatch.Groups[3].Value) ([Int64]$descendantMatch.Groups[4].Value) 'descendant_child'
 $unicode = 'A' + [char]0x20ac + [char]0x65e5 + [char]0x672c + [char]0x8a9e + [char]0xd83d + [char]0xde00
 foreach ($stream in @('stdout','stderr')) {
  foreach ($case in @(@('raw-invalid',1,($stream.ToUpper()+'_INVALID_UTF8'),'', $false),@('raw-split',2,($stream.ToUpper()+'_LIMIT'),'', $false),@('raw-unicode',([Text.Encoding]::UTF8.GetByteCount($unicode)),'PASS',$unicode,$true),@('raw-invalid-nonzero',1,'NONZERO_EXIT','',$false))) {
   $r = Invoke-BoundedNative -FilePath $executable -ArgumentList @($case[0],$stream) -TimeoutSeconds 10 -MaxOutputBytes $case[1]
   Record-Result ('utf8_' + $stream + '_' + $case[0]) $r
   $validField = $stream + 'UTF8Valid'
   $other = 'stderr'; if ($stream -eq 'stderr') { $other = 'stdout' }
   Assert ($r.Reason -ceq $case[2] -and $r.$stream -ceq $case[3] -and $r.$validField -eq $case[4]) ('UTF8_CONTRACT_'+$stream+'_'+$case[0])
   Assert ($r.$other -ceq '' -and $r.($other+'UTF8Valid') -and $r.ProcessTreeClean) 'UTF8_OTHER_STREAM_AND_CLEANUP'
   $roundtrip = $r | ConvertTo-Json -Compress | ConvertFrom-Json
   foreach ($field in @('Stdout','Stderr')) {
    Assert ($roundtrip.$field -ceq $r.$field -and [Text.Encoding]::UTF8.GetByteCount($roundtrip.$field) -le $case[1]) 'UTF8_JSON_EXACT_BOUNDED_TEXT'
   }
  }
 }
 $r = Invoke-BoundedNative -FilePath $executable -ArgumentList @('both') -TimeoutSeconds 2 -MaxOutputBytes 1024
 Record-Result 'both' $r
 Assert ($r.Reason -in @('STDOUT_LIMIT','STDERR_LIMIT')) 'CONCURRENT_STREAM_LIMIT'
 Assert ($r.ProcessTreeClean -and $r.ElapsedMilliseconds -lt 5000) 'CONCURRENT_CLEANUP'
 $r = Invoke-BoundedNative -FilePath (Join-Path $temporary 'missing.exe') -ArgumentList @() -TimeoutSeconds 1
 Record-Result 'missing' $r
 Assert ($r.Reason -eq 'START_FAILED' -and $r.RootProcessId -eq -1 -and -not $r.RootProcessExited -and $r.PostExitAccounting -ceq 'NOT_STARTED' -and $r.FinalCleanupAccounting -ceq 'NOT_OBSERVED' -and -not (Test-FreshOwnedResult $r 'missing')) 'MISSING_EXECUTABLE_NOT_FRESH'
 $info = New-Object Diagnostics.ProcessStartInfo
 $info.FileName = $executable
 $info.Arguments = 'sleep'
 $info.UseShellExecute = $false
 $sentinel = [Diagnostics.Process]::Start($info)
 $sentinelStartUtcTicks = $sentinel.StartTime.ToUniversalTime().Ticks
 $r = Invoke-BoundedNative -FilePath $executable -ArgumentList @('sleep') -TimeoutSeconds 1 -MaxOutputBytes 1024
 Record-Result 'owned_timeout_with_unrelated_sentinel' $r
 Assert ($r.Reason -eq 'DEADLINE_EXCEEDED' -and -not $sentinel.HasExited) 'ONLY_OWNED_CHILD_TERMINATED'
 Record-Result 'unrelated_sentinel' ([pscustomobject]@{ProcessId=$sentinel.Id;StartUtcTicks=$sentinelStartUtcTicks;ExitedBeforeExplicitCleanup=$sentinel.HasExited})
 $sentinel.Kill()
 Assert ($sentinel.WaitForExit(2000)) 'SENTINEL_CLEANUP'
 $sentinel.Dispose()
 $sentinel = $null
} finally {
 if ($null -ne $sentinel) { if (-not $sentinel.HasExited) { $sentinel.Kill(); [void]$sentinel.WaitForExit(2000) }; $sentinel.Dispose() }
 $env:PATH = $priorPath
 Remove-Item Alias:synthetic-child.exe -ErrorAction SilentlyContinue
 Remove-Item Function:synthetic-child.exe -ErrorAction SilentlyContinue
 Remove-Item -LiteralPath $temporary -Recurse -Force -ErrorAction Stop
}
Assert (-not (Test-Path -LiteralPath $temporary)) 'TEMPORARY_CLEANUP'
Write-Host ('BOUNDED_NATIVE_RESULTS=' + ($observations | ConvertTo-Json -Compress -Depth 5))
Write-Host 'BOUNDED_NATIVE_SYNTHETIC_BEHAVIOR=PASS'
