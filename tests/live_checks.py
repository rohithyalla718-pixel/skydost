"""Network-free model protocol, audio capture and real command-runner checks."""
import asyncio,sys,io,wave,threading,unittest
from types import SimpleNamespace as NS
from unittest.mock import patch, Mock
from skydost.live_voice import Turn,review,vocab,sarvam,reset_cooldowns
from skydost.llm import Transcriber,LLMError
from skydost.selftest import Rig
from skydost.voice import Recorder

class Session:
    def __init__(self,parts=('Chrome',' open chey'),label='Open',complete=True):
        self.parts=parts;self.label=label;self.complete=complete
        self.sent=[];self.end=asyncio.Event()
    async def send_realtime_input(self,**kw):
        self.sent.append(kw)
        if kw.get('audio_stream_end') or 'activity_end' in kw:self.end.set()
    async def receive(self):
        for part in self.parts:
            yield NS(server_content=NS(input_transcription=NS(text=part),turn_complete=False))
        await self.end.wait()
        yield NS(server_content=NS(output_transcription=NS(text=self.label),turn_complete=self.complete))
types=NS(ActivityStart=object,ActivityEnd=object,Blob=NS)

def turn(**prefs):
    return Turn({'gemini':'test'},prefs,threading.Event(),Mock())

class Voice(unittest.TestCase):
    def setUp(self): reset_cooldowns()
    def test_stream(self):
        t=turn();s=Session();t.audio.put(b'first');t.audio.put(b'second');t.audio.put(None)
        asyncio.run(t.stream(s,types))
        self.assertEqual([next(iter(x)) for x in s.sent],['audio','audio','audio_stream_end'])
        self.assertTrue(s.sent[2]['audio_stream_end'])
        self.assertEqual(s.sent[0]['audio'].mime_type,'audio/pcm;rate=16000')
        self.assertEqual(s.sent[1]['audio'].data,b'second')
        self.assertEqual((t.text,t.label),('Chrome open chey','open'))
        self.assertEqual(t.partial.call_count,2)
    def test_partial_not_action(self):
        t=turn();t.audio.put(None)
        asyncio.run(t.stream(Session(complete=False),types))
        self.assertFalse(t.text)
    def test_cancel_stream(self):
        t=turn();t.cancel.set()
        with self.assertRaises(asyncio.CancelledError):asyncio.run(t.stream(Session(),types))
        self.assertFalse(t.text)
    def test_voice_immediate_onset(self):
        rec=Recorder()
        chunk=b'\x00\x08'*1600
        stream=Mock()
        def read(n):
            rec.finish.set()
            return chunk,False
        stream.read.side_effect=read
        frames=[]
        with patch.dict(sys.modules,{'sounddevice':NS(RawInputStream=lambda **kw:stream)}):
            wav=rec.record(threading.Event(),on_pcm=frames.append)
        with wave.open(io.BytesIO(wav)) as w:self.assertEqual(w.readframes(1600),chunk)
        self.assertEqual(frames,[chunk])
    def test_negation(self):
        for s in ('Chrome open cheyaku','రాకేష్ కి పంపకు','don’t close it','vaddu mowa','work avvatledu'):
            self.assertEqual(review(s),'cancel')
    def test_conflicting(self):
        for s,label in [('close Chrome','open'),('volume పెంచు','quieter'),('scroll kinda','scroll up'),('what is',''),('Chrome 130',''),('volume taggu','unclear')]:
            self.assertEqual(review(s,label),'repeat')
    def test_mixed(self):
        for s in ['Alex కి meeting at 5 అని message పంపు','open messaging','సందేశాలు తెరువు','Sai Gowtham ni vethuku']:
            self.assertEqual(review(s),'ok')
    def test_sarvam_opt_in(self):
        t=turn(voice_sarvam=True);t.keys['sarvam']='test'
        with patch('skydost.live_voice.sarvam',return_value='మాయ') as api:
            self.assertEqual(t.finish(b'wav'),'మాయ')
            api.assert_called_once()
    def test_sarvam_protocol(self):
        with patch('skydost.live_voice._post',return_value={'transcript':'మాయ'}) as api:
            self.assertEqual(sarvam('test',b'wav',['Maya']),'మాయ')
            body=api.call_args.args[2]
            for token in (b'saaras:v4',b'codemix',b'Maya'):self.assertIn(token,body)
    def test_local_isolation(self):
        t=turn(voice_model='Local voice only',voice_sarvam=True)
        with patch('skydost.live_voice.sarvam') as api,patch.object(Transcriber,'_local',return_value='Hello'),patch.object(Transcriber,'transcribe') as cloud:
            self.assertEqual(t.finish(b'wav'),'Hello')
            cloud.assert_not_called();api.assert_not_called()
    def test_rate_limit(self):
        t=turn();t.keys.update(groq='test',sarvam='test')
        t.started=True;t.done.set();t.errors=['Live 429']
        with patch('skydost.live_voice.sarvam') as api,patch.object(Transcriber,'_groq',return_value='scroll up') as groq:
            self.assertEqual(t.finish(b'wav'),'scroll up')
            api.assert_not_called()
            self.assertEqual(groq.call_args.args[1],'whisper-large-v3')
    def test_no_prompt_examples(self):
        with patch('skydost.llm._post',return_value={'text':'hi','segments':[{'avg_logprob':-2}]}) as post:
            tr=Transcriber({'groq':'test'});tr.transcribe(b'wav')
            self.assertNotIn(b'Chrome open chey',post.call_args.args[2])
            self.assertTrue(tr.uncertain)
    def test_vocabulary(self):
        self.assertEqual(vocab('Alex, మాయ, delete it, yes, Sai Gowtham'),['Alex','మాయ','Sai Gowtham'])
    def test_preview_and_resume(self):
        r=Rig();r.asst.stt=Transcriber({})
        try:
            r.prefs.set('voice_preview',True)
            with patch.object(Turn,'finish',return_value='Chrome open chey'):
                result,_,ok=r.say('unused',voice=True)
                self.assertTrue(ok and result['outcome']=='question' and not r.fake.launches)
            r.prefs.set('voice_preview',False)
            with patch.object(Turn,'finish',side_effect=['Chrome open cheyaku','Java ante enti']):
                self.assertEqual(r.say('',voice=True)[0]['outcome'],'question')
                self.assertFalse(r.fake.launches)
                self.assertEqual(r.say('',voice=True)[0]['outcome'],'done')
                self.assertEqual(r.runner.status,'Ready')
        finally:r.runner.shutdown()
    def test_failure_to_ready(self):
        r=Rig();r.asst.stt=Transcriber({})
        try:
            with patch.object(Turn,'finish',side_effect=LLMError('test')):
                self.assertEqual(r.say('',voice=True)[0]['outcome'],'failed')
            self.assertEqual(r.runner.status,'Ready')
            self.assertEqual(r.say('Java ante enti')[0]['outcome'],'done')
        finally:r.runner.shutdown()
    def test_sdk_context(self):
        class Context:
            def __init__(self,x):self.x=x
            async def __aenter__(self):return self.x
            async def __aexit__(self,*args):pass
        session=Session(('రవి కి ','hi message pettu'),'Draft')
        connect=Mock(return_value=Context(session))
        client=NS(aio=Context(NS(live=NS(connect=connect))))
        genai=NS(Client=Mock(return_value=client),types=types)
        with patch.dict(sys.modules,{'google':NS(genai=genai),'google.genai':genai}):
            t=turn()
            try:
                t.start();t.feed(b'abc')
                self.assertEqual(t.finish(b'fake'),'రవి కి hi message pettu')
                self.assertEqual(t.provider,'gemini-4-live')
                cfg = connect.call_args.kwargs['config']
                self.assertEqual(genai.Client.call_args.kwargs.get('http_options'), {'api_version': 'v1beta'})
                self.assertEqual(cfg['thinking_config']['thinking_level'], 'MINIMAL')
                self.assertIn('Chrome', cfg['input_audio_transcription']['custom_vocabulary'])
                self.assertTrue(cfg['tools'])
            finally:t.close()
    def test_benchmark(self):
        from skydost.voice_bench import meaning,replay
        self.assertNotEqual(meaning('Alex ki Hi pampu'),meaning('Alex ki hi pampu'))
        self.assertNotEqual(meaning('Chrome open chey'),meaning('Chrome open cheyaku'))
        audio=io.BytesIO()
        with wave.open(audio,'wb') as w:
            w.setparams((1,2,16000,0,'NONE',''))
            w.writeframes(bytes(3200))
        with patch.object(Transcriber,'_local',return_value='Java ante enti'):
            self.assertEqual(replay(audio.getvalue(),{},dict(voice_model='Local voice only')),('Java ante enti','local','ok'))
    def test_disagreement_no_action(self):
        r=Rig();r.asst.stt=Transcriber({})
        def mismatch(turn,wav):
            turn.label='close'
            return 'Chrome open chey'
        try:
            with patch.object(Turn,'finish',mismatch):
                result,_,_=r.say('',voice=True)
                self.assertEqual(result['outcome'],'question')
                self.assertFalse(r.fake.launches)
        finally:r.runner.shutdown()
    def test_early_finish(self):
        rec=Recorder()
        stream=Mock()
        chunks=iter([bytes(3200),b'\x00\x08'*1600])
        def read(n):
            rec.finish.set()
            return next(chunks),False
        stream.read.side_effect=read
        with patch.dict(sys.modules,{'sounddevice':NS(RawInputStream=lambda **kw:stream)}):
            rec.record(threading.Event())
        self.assertEqual((rec.stats['early_finish'],rec.stats['frames'],rec.stats['end']),(1,2,'manual'))
    def test_language_guard(self):
        with patch('skydost.llm._post',return_value={'language':'french','text':'Au revoir.'}):
            tr=Transcriber({'groq':'test'})
            tr.transcribe(b'wav')
            self.assertTrue(tr.uncertain)
    def test_voice_sequence(self):
        from skydost.voice import VoiceError
        r=Rig();r.asst.stt=Transcriber({})
        try:
            with patch.object(Turn,'finish',side_effect=[VoiceError('I did not hear anything. Try again.'),'Open Chrome.','Au revoir.','인지','Open Chrome.']):
                for expected in ['failed','done','question','question','done']:
                    result,_,ok=r.say('',voice=True)
                    self.assertTrue(ok)
                    self.assertEqual(result['outcome'],expected,result)
                self.assertNotIn('ai_answer',r.diag.render())
        finally:r.runner.shutdown()
    def test_gemini_direct(self):
        t=turn(voice_model='Gemini direct')
        t.start()
        self.assertFalse(t.started)
        with patch.object(Transcriber,'_gemini',return_value='Telugu songs play chey') as batch:
            self.assertEqual(t.finish(b'clip'),'Telugu songs play chey')
            batch.assert_called_once_with(b'clip','gemini-3.1-flash-lite',5.5)
            self.assertFalse(t.uncertain)
    def test_timeout_reuse(self):
        t=turn();t.started=True
        with patch.object(t.done,'wait',return_value=False),patch.object(Transcriber,'_gemini',return_value='Chrome open chey') as batch:
            self.assertEqual(t.finish(b'clip'),'Chrome open chey')
            self.assertEqual(batch.call_args.args[0],b'clip')
            self.assertIn('Live timeout',t.errors)
    def test_held_mismatch(self):
        for phrase in ['Robin ji','ओपन जय','From a Venture','Макро','तेलू सांग्स प्ले जै']:
            t=turn();t.started=True;t.text=phrase;t.done.set()
            with patch.object(Transcriber,'_gemini',return_value='Open Chrome'):
                t.finish(b'clip')
                self.assertTrue(t.uncertain,phrase)
    def test_cancel_no_reinterpretation(self):
        t=turn();t.started=True;t.text='Chrome open cheyaku';t.done.set()
        with patch.object(Transcriber,'_gemini') as batch:
            self.assertEqual(review(t.finish(b'clip')),'cancel')
            batch.assert_not_called()
    def test_direct_failure(self):
        t=turn(voice_model='Gemini direct');t.keys.update(groq='test')
        with patch.object(Transcriber,'_gemini',side_effect=LLMError('network: write timed out')),patch.object(Transcriber,'_groq',return_value='Java ante enti'):
            self.assertEqual(t.finish(b'clip'),'Java ante enti')
            self.assertIn('Gemini recorded network',t.errors)
if __name__=='__main__':unittest.main(verbosity=2)
