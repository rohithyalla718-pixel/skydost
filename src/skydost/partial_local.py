"""Best effort cached-model preview. No command path, no network."""
import threading,io,wave
from .llm import Transcriber
class Preview:
    def __init__(self,partial,cancel):
        self.closed=threading.Event()
        self.partial=partial
        self.frames=[]
        self.cancel=cancel
        self.running=False
        self.next=10
    def add(self,pcm):
        if self.closed.is_set() or self.cancel.is_set():return
        self.frames.append(pcm)
        if len(self.frames)>=self.next and not self.running:
            self.running=True
            self.next=len(self.frames)+10
            threading.Thread(target=self.run,args=(list(self.frames),),daemon=True).start()
    def run(self,frames):
        try:
            buf=io.BytesIO()
            with wave.open(buf,'wb') as w:
                w.setparams((1,2,16000,0,'NONE',''))
                w.writeframes(b''.join(frames))
            tr=Transcriber({})
            tr.cancel=self.closed
            value=tr._local(buf.getvalue())
            if not self.closed.is_set() and not self.cancel.is_set() and value:self.partial(value)
        except Exception:self.closed.set()
        finally:self.running=False
