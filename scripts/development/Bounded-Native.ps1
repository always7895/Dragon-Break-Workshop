#Requires -Version 5.1
# Development-only child ownership. Never invoke historical runtime wrappers here.
[CmdletBinding(DefaultParameterSetName='Library')]
param(
 [Parameter(Mandatory=$true,ParameterSetName='SelectedProbe')][switch]$SelectedVersionProbe,
 [Parameter(Mandatory=$true,ParameterSetName='SelectedProbe')][string]$SelectedExecutable,
 [Parameter(Mandatory=$true,ParameterSetName='SelectedProbe')][string]$SelectedWorkspace,
 [Parameter(Mandatory=$true,ParameterSetName='SelectedProbe')][ValidateRange(1,120)][int]$SelectedTimeoutSeconds,
 [Parameter(Mandatory=$true,ParameterSetName='SelectedProbe')][ValidateRange(1,1048576)][int]$SelectedMaxOutputBytes
)
Set-StrictMode -Version Latest
if (-not ('ModOps.Development.BoundedNative' -as [type])) {
Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Diagnostics;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
namespace ModOps.Development {
 public sealed class NativeResult {
  public string Reason="START_FAILED", Stdout="", Stderr="";
  // These records are intentionally phase-specific: final cleanup never proves natural post-exit quiescence.
  public string PostExitAccounting="NOT_OBSERVED", FinalCleanupAccounting="NOT_OBSERVED";
  public int ExitCode=-1, RootProcessId=-1;
  public long ElapsedMilliseconds;
  public bool RootProcessExited, ProcessTreeClean, StdoutUTF8Valid, StderrUTF8Valid;
 }
 public static class BoundedNative {
  [StructLayout(LayoutKind.Sequential)] struct SA { public int Length; public IntPtr Descriptor; public int Inherit; }
  [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)] struct SI {
   public int Size; public string Reserved,Desktop,Title; public int X,Y,XSize,YSize,XChars,YChars,Fill,Flags;
   public short Show,ReservedSize; public IntPtr ReservedBytes,Input,Output,Error;
  }
  [StructLayout(LayoutKind.Sequential)] struct SX { public SI Startup; public IntPtr Attributes; }
  [StructLayout(LayoutKind.Sequential)] struct PI { public IntPtr Process,Thread; public int ProcessID,ThreadID; }
  [StructLayout(LayoutKind.Sequential)] struct BasicLimit { public long ProcessTime,JobTime; public uint Flags; public UIntPtr Min,Max; public uint Active; public UIntPtr Affinity; public uint Priority,Scheduling; }
  [StructLayout(LayoutKind.Sequential)] struct ExtendedLimit { public BasicLimit Basic; public ulong ReadOps,WriteOps,OtherOps,ReadBytes,WriteBytes,OtherBytes; public UIntPtr ProcessMemory,JobMemory,PeakProcess,PeakJob; }
  [StructLayout(LayoutKind.Sequential)] struct Accounting { public long A,B,C,D; public uint Faults,Total,Active,Terminated; }
  [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern IntPtr CreateJobObject(IntPtr a,string n);
  [DllImport("kernel32.dll",SetLastError=true)] static extern bool SetInformationJobObject(IntPtr j,int c,ref ExtendedLimit l,int s);
  [DllImport("kernel32.dll",SetLastError=true)] static extern bool QueryInformationJobObject(IntPtr j,int c,out Accounting a,int s,IntPtr n);
  [DllImport("kernel32.dll",SetLastError=true)] static extern bool AssignProcessToJobObject(IntPtr j,IntPtr p);
  [DllImport("kernel32.dll")] static extern bool TerminateJobObject(IntPtr j,uint c);
  [DllImport("kernel32.dll")] static extern bool TerminateProcess(IntPtr p,uint c);
  [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
  [DllImport("kernel32.dll")] static extern uint ResumeThread(IntPtr t);
  [DllImport("kernel32.dll")] static extern uint WaitForSingleObject(IntPtr p,uint ms);
  [DllImport("kernel32.dll")] static extern bool GetExitCodeProcess(IntPtr p,out uint c);
  [DllImport("kernel32.dll")] static extern bool CreatePipe(out IntPtr r,out IntPtr w,ref SA a,uint s);
  [DllImport("kernel32.dll")] static extern bool SetHandleInformation(IntPtr h,uint m,uint f);
  [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern IntPtr CreateFile(string n,uint a,uint s,ref SA sa,uint c,uint f,IntPtr t);
  [DllImport("kernel32.dll",SetLastError=true)] static extern bool InitializeProcThreadAttributeList(IntPtr p,int n,int f,ref IntPtr s);
  [DllImport("kernel32.dll",SetLastError=true)] static extern bool UpdateProcThreadAttribute(IntPtr p,uint f,IntPtr a,IntPtr v,IntPtr s,IntPtr o,IntPtr r);
  [DllImport("kernel32.dll")] static extern void DeleteProcThreadAttributeList(IntPtr p);
  [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern bool CreateProcess(string a,StringBuilder c,IntPtr ps,IntPtr ts,bool inherit,uint flags,IntPtr env,string dir,ref SX si,out PI pi);
  static void Close(ref IntPtr h) { if(h!=IntPtr.Zero && h!=new IntPtr(-1)) CloseHandle(h); h=IntPtr.Zero; }
  public static string Quote(string s) {
   if(s==null) throw new ArgumentException();
   StringBuilder b=new StringBuilder("\""); int slashes=0;
   foreach(char ch in s) {
    if(ch=='\\') { slashes++; continue; }
    if(ch=='"') { b.Append('\\',slashes*2+1); b.Append(ch); }
    else { b.Append('\\',slashes); b.Append(ch); }
    slashes=0;
   }
   b.Append('\\',slashes*2); b.Append('"'); return b.ToString();
  }
  sealed class Sink {
   readonly object gate=new object(); readonly MemoryStream data=new MemoryStream(); readonly int limit;
   public volatile bool Overflow; public volatile bool Failed;
   public Sink(int n) { limit=n; }
   public void Drain(Stream stream) {
    byte[] buffer=new byte[8192];
    try { int n; while((n=stream.Read(buffer,0,buffer.Length))>0) {
     lock(gate) { int keep=Math.Min(n,limit-(int)data.Length); data.Write(buffer,0,keep); if(keep<n) Overflow=true; }
    }} catch { Failed=true; }
   }
   // Never replace invalid bytes or a codepoint cut by the byte cap.
   public string Text(out bool valid) { lock(gate) {
    try { string text=new UTF8Encoding(false,true).GetString(data.ToArray()); valid=true; return text; }
    catch(DecoderFallbackException) { valid=false; return ""; }
   } }
  }
  enum JobAccountingState { QueryFailed, Empty, Active }
  static JobAccountingState AccountingState(IntPtr job) { Accounting a; if(!QueryInformationJobObject(job,1,out a,Marshal.SizeOf(typeof(Accounting)),IntPtr.Zero))return JobAccountingState.QueryFailed; return a.Active==0?JobAccountingState.Empty:JobAccountingState.Active; }
  static string AccountingLabel(string phase,JobAccountingState state) { return phase+"_"+(state==JobAccountingState.Empty?"EMPTY":state==JobAccountingState.Active?"ACTIVE":"QUERY_FAILED"); }
  public static NativeResult Run(string file,string[] args,string directory,int seconds,int limit) {
   NativeResult r=new NativeResult(); Stopwatch clock=Stopwatch.StartNew();
   IntPtr job=IntPtr.Zero,or=IntPtr.Zero,ow=IntPtr.Zero,er=IntPtr.Zero,ew=IntPtr.Zero,input=IntPtr.Zero,attributes=IntPtr.Zero,handles=IntPtr.Zero;
   PI pi=new PI(); FileStream stdout=null,stderr=null; Task t1=null,t2=null; Sink so=new Sink(limit),se=new Sink(limit); bool initialized=false,assigned=false;
   try {
    if(seconds<1||seconds>1800||limit<1||limit>16777216||file.IndexOf('\0')>=0||file.StartsWith("\\\\")) { r.Reason="LIMITS_INVALID"; return r; }
    job=CreateJobObject(IntPtr.Zero,null); if(job==IntPtr.Zero) return r;
    ExtendedLimit limits=new ExtendedLimit(); limits.Basic.Flags=0x2000;
    if(!SetInformationJobObject(job,9,ref limits,Marshal.SizeOf(typeof(ExtendedLimit)))) { r.Reason="CLEANUP_UNPROVEN"; return r; }
    SA sa=new SA(); sa.Length=Marshal.SizeOf(typeof(SA));sa.Inherit=1;
    if(!CreatePipe(out or,out ow,ref sa,0)||!SetHandleInformation(or,1,0)||!CreatePipe(out er,out ew,ref sa,0)||!SetHandleInformation(er,1,0)) return r;
    input=CreateFile("NUL",0x80000000,3,ref sa,3,0,IntPtr.Zero); if(input==new IntPtr(-1))return r;
    IntPtr size=IntPtr.Zero; InitializeProcThreadAttributeList(IntPtr.Zero,1,0,ref size); if(size.ToInt64()<=0||size.ToInt64()>65536)return r;
    attributes=Marshal.AllocHGlobal(size); if(!InitializeProcThreadAttributeList(attributes,1,0,ref size))return r; initialized=true;
    handles=Marshal.AllocHGlobal(IntPtr.Size*3); Marshal.WriteIntPtr(handles,0,input);Marshal.WriteIntPtr(handles,IntPtr.Size,ow);Marshal.WriteIntPtr(handles,IntPtr.Size*2,ew);
    if(!UpdateProcThreadAttribute(attributes,0,new IntPtr(0x20002),handles,new IntPtr(IntPtr.Size*3),IntPtr.Zero,IntPtr.Zero))return r;
    SX startup=new SX();startup.Startup.Size=Marshal.SizeOf(typeof(SX));startup.Startup.Flags=0x100;startup.Startup.Input=input;startup.Startup.Output=ow;startup.Startup.Error=ew;startup.Attributes=attributes;
    StringBuilder command=new StringBuilder(Quote(file));foreach(string arg in args) { if(arg==null||arg.IndexOf('\0')>=0)return r;command.Append(' ').Append(Quote(arg)); }
    if(clock.ElapsedMilliseconds>=seconds*1000L) {r.Reason="DEADLINE_EXCEEDED";return r;}
    if(!CreateProcess(file,command,IntPtr.Zero,IntPtr.Zero,true,0x4|0x80000|0x08000000,IntPtr.Zero,directory,ref startup,out pi))return r;
    r.RootProcessId=pi.ProcessID;
    if(!AssignProcessToJobObject(job,pi.Process)){r.Reason="CLEANUP_UNPROVEN";return r;} assigned=true;
    Close(ref ow);Close(ref ew);
    stdout=new FileStream(new SafeFileHandle(or,true),FileAccess.Read,8192,false);or=IntPtr.Zero;
    stderr=new FileStream(new SafeFileHandle(er,true),FileAccess.Read,8192,false);er=IntPtr.Zero;
    t1=Task.Run(()=>so.Drain(stdout));t2=Task.Run(()=>se.Drain(stderr));
    if(ResumeThread(pi.Thread)==0xffffffff)return r;
    r.Reason="PASS";
    while(true) {
     if(clock.ElapsedMilliseconds>=seconds*1000L){r.Reason="DEADLINE_EXCEEDED";break;}
     if(so.Overflow){r.Reason="STDOUT_LIMIT";break;}if(se.Overflow){r.Reason="STDERR_LIMIT";break;}
     uint wait=WaitForSingleObject(pi.Process,10);
     if(wait==0){uint code;if(!GetExitCodeProcess(pi.Process,out code)){r.Reason="CLEANUP_UNPROVEN";}else{r.RootProcessExited=true;r.ExitCode=unchecked((int)code);if(code!=0)r.Reason="NONZERO_EXIT";}break;}
     if(wait!=258){r.Reason="CLEANUP_UNPROVEN";break;}
    }
    // Signaled root handles can precede job accounting convergence briefly. Record this natural observation separately from forced final cleanup.
    if(r.Reason=="PASS") {
     Stopwatch settle=Stopwatch.StartNew(); JobAccountingState postExit;
     do { postExit=AccountingState(job); if(postExit==JobAccountingState.Active&&settle.ElapsedMilliseconds<200)System.Threading.Thread.Sleep(10); }
     while(postExit==JobAccountingState.Active&&settle.ElapsedMilliseconds<200);
     r.PostExitAccounting=AccountingLabel("POST_EXIT",postExit);
     if(postExit!=JobAccountingState.Empty)r.Reason="CLEANUP_UNPROVEN";
    }
   } catch { r.Reason="START_FAILED"; }
   finally {
    if(pi.Process!=IntPtr.Zero) {
     if(assigned)TerminateJobObject(job,1);else TerminateProcess(pi.Process,1);
     Stopwatch cleanup=Stopwatch.StartNew(); JobAccountingState finalState=JobAccountingState.QueryFailed;
     if(assigned) {
      do { finalState=AccountingState(job); if(finalState==JobAccountingState.Active&&cleanup.ElapsedMilliseconds<2000)System.Threading.Thread.Sleep(10); }
      while(finalState==JobAccountingState.Active&&cleanup.ElapsedMilliseconds<2000);
      r.FinalCleanupAccounting=AccountingLabel("FINAL_CLEANUP",finalState);
     }
     r.ProcessTreeClean=assigned&&finalState==JobAccountingState.Empty;
     if(assigned&&!r.ProcessTreeClean)r.Reason="CLEANUP_UNPROVEN";
    }
    Close(ref ow);Close(ref ew);
    if(t1!=null&&t2!=null) {
     if(!Task.WaitAll(new Task[]{t1,t2},1000))r.Reason="DRAIN_TIMEOUT";
     if((so.Failed||se.Failed)&&r.Reason=="PASS")r.Reason="DRAIN_TIMEOUT";
    }
    if(stdout!=null)stdout.Dispose();if(stderr!=null)stderr.Dispose();
    r.Stdout=so.Text(out r.StdoutUTF8Valid);r.Stderr=se.Text(out r.StderrUTF8Valid);
    if(r.Reason=="PASS"){
     if(so.Overflow)r.Reason="STDOUT_LIMIT";else if(se.Overflow)r.Reason="STDERR_LIMIT";
     else if(!r.StdoutUTF8Valid)r.Reason="STDOUT_INVALID_UTF8";else if(!r.StderrUTF8Valid)r.Reason="STDERR_INVALID_UTF8";
    }
    Close(ref pi.Thread);Close(ref pi.Process);Close(ref input);Close(ref or);Close(ref er);Close(ref job);
    if(initialized)DeleteProcThreadAttributeList(attributes);if(attributes!=IntPtr.Zero)Marshal.FreeHGlobal(attributes);if(handles!=IntPtr.Zero)Marshal.FreeHGlobal(handles);
    r.ElapsedMilliseconds=clock.ElapsedMilliseconds;
   }
   return r;
  }
 }
}
'@
}
function Resolve-BoundedApplication {
 [CmdletBinding()]
 param([Parameter(Mandatory=$true)][string]$FilePath)
 if ([IO.Path]::IsPathRooted($FilePath) -or $FilePath.Contains('\') -or $FilePath.Contains('/')) {
  $resolved = [IO.Path]::GetFullPath($FilePath)
  if (-not (Test-Path -LiteralPath $resolved -PathType Leaf)) { throw 'START_FAILED' }
  return $resolved
 }
 $applications = @(Get-Command $FilePath -CommandType Application -ErrorAction SilentlyContinue)
 if ($applications.Count -eq 0) { throw 'START_FAILED' }
 return [string]$applications[0].Source
}
function Invoke-BoundedNative {
 [CmdletBinding()]
 param(
  [Parameter(Mandatory=$true)][string]$FilePath,
  [AllowEmptyCollection()][AllowEmptyString()][string[]]$ArgumentList = @(),
  [ValidateRange(1,1800)][int]$TimeoutSeconds = 120,
  [ValidateRange(1,16777216)][int]$MaxOutputBytes = 1048576,
  [string]$WorkingDirectory = $pwd.Path
 )
 try { $application = Resolve-BoundedApplication -FilePath $FilePath }
 catch { return [pscustomobject]@{Reason='START_FAILED';ExitCode=-1;RootProcessId=-1;RootProcessExited=$false;PostExitAccounting='NOT_STARTED';FinalCleanupAccounting='NOT_OBSERVED';Stdout='';Stderr='';ElapsedMilliseconds=0;ProcessTreeClean=$false;StdoutUTF8Valid=$false;StderrUTF8Valid=$false} }
 return [ModOps.Development.BoundedNative]::Run($application,$ArgumentList,$WorkingDirectory,$TimeoutSeconds,$MaxOutputBytes)
}

if ($SelectedVersionProbe) {
 $ErrorActionPreference = 'Stop'
 try {
  $result = Invoke-BoundedNative -FilePath $SelectedExecutable -ArgumentList @('--version') -WorkingDirectory $SelectedWorkspace -TimeoutSeconds $SelectedTimeoutSeconds -MaxOutputBytes $SelectedMaxOutputBytes
  $result | ConvertTo-Json -Compress -Depth 4
 } catch {
  [Console]::WriteLine($_.Exception.ToString())
  exit 1
 }
}
