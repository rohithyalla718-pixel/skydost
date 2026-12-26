import unittest,threading,os,tempfile,sys,types,asyncio
from unittest.mock import patch,Mock,MagicMock
import numpy as np
from skydost.selftest import Rig
from skydost.llm import Transcriber,LLMError
from skydost.keys import KeyStore
from skydost.live_voice import Turn
from skydost.focus_audio import Focus
from skydost.avatar import Dock
from skydost.voice import Recorder
from skydost.platform_win import WindowsPlatform

class Test(unittest.TestCase):
    def setUp(self):
        self.r=Rig()
        self.addCleanup(self.r.runner.shutdown)
        self.store=KeyStore(self.r.tmp)
        self.store._mem.update(gemini='dummy',groq='dummy',sarvam='',openrouter='')
        self.r.asst.stt=Transcriber(self.store)
        self.r.prefs.set('voice_model','Gemini direct')
    def test_real_store(self):
        with patch('skydost.llm._post',return_value={'candidates':[{'content':{'parts':[{'text':'Open Chrome'}]}}]}) as api:
            r,_,idle=self.r.say('',True)
            self.assertTrue(idle)
            self.assertEqual(r['outcome'],'done',r)
            self.assertEqual(api.call_args.args[1]['x-goog-api-key'],'dummy')
    def test_real_store_fallback(self):
        t=Turn(self.store,self.r.prefs,threading.Event(),Mock())
        with patch.object(Transcriber,'_gemini',side_effect=LLMError('busy')),patch.object(Transcriber,'_groq',return_value='Java ante enti'):
            self.assertEqual(t.finish(b'clip'),'Java ante enti')
            self.assertEqual(self.store.get('gemini'),'dummy')
    def test_live_store(self):
        t=Turn(self.store,{},threading.Event(),Mock());t.started=True;t.done.set()
        with patch.object(Transcriber,'_gemini',return_value='Java ante enti'):
            self.assertEqual(t.finish(b'clip'),'Java ante enti')
    def test_conversation(self):
        self.r.prefs.set('duo',True)
        answer='Speaker 1: Open Chrome\nSpeaker 2: send hi to Nikhil'
        with patch.object(Turn,'start'),patch('skydost.llm._post',return_value={'candidates':[{'content':{'parts':[{'text':answer}]}}]}):
            r,_,ok=self.r.say('',True)
            self.assertTrue(ok)
            self.assertIn(answer,r['message'])
            self.assertNotIn('Nikhil',self.r.diag.render())
            self.assertFalse(self.r.fake.launches)
    def test_local_private(self):
        self.r.prefs.set('duo',True);self.r.prefs.set('voice_model','Local voice only')
        with patch.object(Turn,'start') as start,patch('skydost.llm._post') as api:
            self.assertEqual(self.r.say('',True)[0]['outcome'],'failed')
            api.assert_not_called();start.assert_not_called()
    def test_no_execution_on_partial(self):
        self.r.prefs.set('stream_preview',True)
        with patch.object(Turn,'start',lambda t:t.partial('Open Chrome')),patch.object(Transcriber,'_gemini',return_value='Chrome open cheyaku'):
            self.assertEqual(self.r.say('',True)[0]['outcome'],'question')
            self.assertFalse(self.r.fake.launches)
    def test_full_text(self):
        d=MagicMock()
        d.motion.stopped=False;d.motion.state='Listening'
        long='నేను మాట్లాడుతున్నాను ABC '*100
        Dock.event(d,'partial',{'text':long})
        self.assertIn(long,d.answer)
        d.reply.see.assert_called_with('end')
    def test_excel(self):
        with tempfile.TemporaryDirectory() as base,patch.dict(os.environ,{'ProgramFiles':base}):
            name=os.path.join(base,'Microsoft Office','root','Office16','excel.exe')
            os.makedirs(os.path.dirname(name));open(name,'wb').close()
            with patch('os.walk',side_effect=AssertionError('unexpected walk')):
                self.assertEqual(WindowsPlatform.find_app(None,'excel'),name)
    def test_typed_voice(self):
        self.r.runner.speaker=self.r.asst.speaker=Mock()
        self.r.say('voice use chesi matladu mowa')
        self.assertIn("మాట్లాడుకుందాం",self.r.runner.speaker.say.call_args.args[0]['answer'])
        self.assertFalse(self.r.fake.launches)
    def test_focus(self):
        f=Focus()
        def tone(freq,amp):return (np.sin(2*np.pi*freq*np.arange(1600)/16000)*amp).astype('<i2')
        fan=tone(80,4200)
        for _ in range(3):f.process(fan.tobytes())
        quiet,active=f.process(fan.tobytes())
        self.assertFalse(active)
        self.assertLess(np.std(np.frombuffer(quiet,dtype='<i2')),np.std(fan)*.5)
        for hz in [110]*6+[255]*6:
            out,active=f.process((fan+tone(hz,13000)).tobytes())
            self.assertTrue(active)
        self.assertTrue(f.changed)
    def test_noise_end(self):
        rec=Recorder();rec.focus=True
        rng=np.random.default_rng(1)
        stream=Mock()
        stream.read.side_effect=[((rng.normal(size=1600)*v).astype('<i2').tobytes(),False) for v in [1200]*4+[11000]*6+[1200]*15]
        clock=iter(np.arange(0,10,.1))
        with patch.dict(sys.modules,{'sounddevice':types.SimpleNamespace(RawInputStream=lambda **kw:stream)}),patch('skydost.voice.time.monotonic',side_effect=lambda:next(clock)):
            rec.record(threading.Event())
        self.assertEqual(rec.stats['end'],'silence')
if __name__=='__main__':unittest.main(verbosity=2)
