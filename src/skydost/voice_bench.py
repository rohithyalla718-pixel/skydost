"""Replay consented WAV files with no desktop controller or command execution."""
from pathlib import Path
import csv,io,json,threading,time,wave,sys,re,unicodedata
from .keys import KeyStore,Prefs
from .live_voice import Turn,review
from .person_flow import parse_request
from .lang import parse

def norm(text):
    return ' '.join(unicodedata.normalize('NFC',text).casefold().strip(' .?!').split())

def meaning(text):
    if review(text)=='cancel':return ('cancel',)
    req=parse_request(text)
    if req and req.text:
        return ('draft',req.mode,norm(req.name),req.text)
    intent,_=parse(text)
    if intent.kind in ('chat','ask','universal','plan','open_any'):
        return (intent.kind,norm(text))
    return (intent.kind,json.dumps(intent.args,sort_keys=True,ensure_ascii=False))

def replay(audio,keys,prefs):
    with wave.open(io.BytesIO(audio),'rb') as w:
        if (w.getframerate(),w.getnchannels(),w.getsampwidth())!=(16000,1,2) or not 0<w.getnframes()<=192000:
            raise ValueError("Expected a mono 16-bit 16 kHz WAV up to 12 seconds.")
        t=Turn(keys,prefs,threading.Event(),lambda _:None)
        t.start()
        try:
            while chunk:=w.readframes(1600):
                if not t.started or t.done.is_set():break
                t.feed(chunk)
                time.sleep(len(chunk)/32000)
            result=t.finish(audio)
            flag='repeat' if t.uncertain else review(result,t.label)
            return result,t.provider,flag
        finally:t.close()

def main():
    folder=Path('voice_samples')
    files=sorted(folder.glob('*.wav'))
    if not files:
        print('Place WAV files and matching UTF-8 .txt transcripts in voice_samples. See VOICE_START.txt.')
        return 1
    prefs=Prefs();keys=KeyStore()
    print('Speech mode:',prefs.get('voice_model') or 'gemini-live-1')
    print('Only use non-private audio. Cloud modes can upload each sample to configured providers and use quotas.')
    if input('Type RUN to evaluate these files without desktop actions: ').strip()!='RUN':return 1
    exact=correct=0
    with open('voice_results.csv','w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['clip','provider','exact_normalized','parser_match','decision','seconds'])
        for i,file in enumerate(files,1):
            started=time.monotonic()
            try:
                ref=file.with_suffix('.txt').read_text(encoding='utf-8-sig').strip()
                if not ref:raise ValueError()
                heard,provider,flag=replay(file.read_bytes(),keys,prefs)
                match=bool(heard) and norm(heard)==norm(ref)
                ok=bool(heard) and flag!='repeat' and meaning(ref)==meaning(heard) and (flag!='cancel' or review(ref)=='cancel')
                exact+=match;correct+=ok
                print(i,provider,flag,heard)
            except Exception as exc:
                match=ok=False
                provider='unavailable'
                flag=type(exc).__name__
                print(i,flag)
            writer.writerow([i,provider,match,ok,flag,round(time.monotonic()-started,2)])
    print('Normalized transcript matches',exact,'/',len(files),'Parser matches',correct,'/',len(files))
    print('No screen, recipient, or execution outcome was tested.')
    return 0
if __name__=='__main__':sys.exit(main())
