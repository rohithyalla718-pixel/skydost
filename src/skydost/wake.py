"""Optional local keyword detector. No dictation or command execution here."""
import threading,subprocess,time
SCRIPT=r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$r=[System.Speech.Recognition.SpeechRecognitionEngine]::new()
try {
 $builder=[System.Speech.Recognition.GrammarBuilder]::new()
 $builder.Culture=$r.RecognizerInfo.Culture
 $builder.Append([System.Speech.Recognition.Choices]::new([string[]]@('hey sky dost','hey skydost')))
 $r.LoadGrammar([System.Speech.Recognition.Grammar]::new($builder))
 $r.SetInputToDefaultAudioDevice()
 while ($true) {
  $match=$r.Recognize([TimeSpan]::FromSeconds(2))
  if ($match -and $match.Confidence -ge 0.87) { [Console]::WriteLine('WAKE'); break }
 }
} finally {$r.Dispose()}
"""
class Wake:
    def __init__(self,emit):
        self.emit=emit
        self.proc=None
        self.lock=threading.Lock()
        self.failed=False
        self.after=0
        self.token=0
    def stop(self):
        with self.lock:
            self.token+=1
            self.after=time.monotonic()+1.2
            if self.proc is not None and self.proc.poll() is None:
                try:self.proc.kill()
                except OSError:pass
    def arm(self):
        with self.lock:
            if self.proc is not None or self.failed or time.monotonic()<self.after:return
            try:
                p=self.proc=subprocess.Popen(['powershell.exe','-NonInteractive','-NoProfile','-Command',SCRIPT],
                    stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
            except OSError:
                self.failed=True
                self.emit('wake_error',{})
                return
            threading.Thread(target=self.wait,args=(p,self.token),daemon=True).start()
    def wait(self,p,token):
        out,_=p.communicate()
        with self.lock:
            if self.proc is p:self.proc=None
            if self.token!=token:return
            if out.strip()==b'WAKE':
                self.after=time.monotonic()+2
                self.emit('wake',{'token':token})
            else:
                self.failed=True
                self.emit('wake_error',{})
