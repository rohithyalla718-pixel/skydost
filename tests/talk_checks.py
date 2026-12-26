import unittest,threading,time
from unittest.mock import Mock,patch
from skydost.selftest import Rig
from skydost.talk import *
from skydost.live_voice import review

class Test(unittest.TestCase):
    def setUp(self):
        self.r=Rig()
        self.out=[]
        self.r.asst.speaker=self.r.runner.speaker=Mock()
        self.r.asst.speaker.say.side_effect=lambda d,outcome=None:self.out.append((outcome,phrase(d,outcome)))
        self.r.asst.llm=Mock()
        self.r.asst.llm.ask.return_value="A simple example.||VOICE||ఇది ఒక ఉదాహరణ."
    def tearDown(self):self.r.runner.shutdown()
    def say(self,t):
        r,_,ok=self.r.say(t,voice=True)
        self.assertTrue(ok);return r
    def test_english(self):
        self.say('Open Chrome')
        self.assertEqual(self.out[0][1],"I'm opening chrome.")
    def test_mixed(self):
        self.say('Chrome open chey')
        self.assertIn('ఓపెన్',self.out[0][1])
    def test_telugu(self):
        self.say('క్రోమ్ తెరువు')
        self.assertIn('తెరుస్తున్నాను',self.out[0][1])
    def test_follow(self):
        self.say('Java ante enti')
        self.assertIn('Java',self.out[-1][1])
        self.assertEqual(review('example ivvu'),'ok')
        result=self.say('example ivvu')
        self.assertIn('Java ante enti',self.r.asst.llm.ask.call_args.args[0])
        self.assertEqual(self.out[-1][1],'ఇది ఒక ఉదాహరణ.')
        self.assertEqual(result['message'],'A simple example.')
    def test_explain(self):
        self.say('How do I open Chrome?')
        self.assertFalse(self.r.fake.launches)
        self.r.asst.llm.ask.assert_called_once()
    def test_neg(self):
        self.say('chrome open cheyaku')
        self.assertFalse(self.r.fake.launches)
        self.assertFalse(any('opening' in x for _,x in self.out))
    def test_private(self):
        self.assertFalse(phrase(dict(answer='Your OTP is 123456'),'done'))
        self.assertNotIn('hi',phrase(dict(approval=True),'question'))
    def test_typed(self):
        self.r.say('Java ante enti')
        self.assertFalse(self.out)
    def test_timeout(self):
        self.r.asst.llm.ask.side_effect=__import__('skydost.llm',fromlist=['LLMError']).LLMError('offline')
        self.assertEqual(self.say('What is abcxyz?')['outcome'],'failed')
        self.assertEqual(self.say('Java ante enti')['outcome'],'done')
    def test_reopen(self):
        prefs={'conversation':True}
        finish=threading.Event()
        s=Speaker(prefs,Mock())
        s.followup=lambda gen:finish.set()
        with patch.object(subprocess,'CREATE_NO_WINDOW',0,create=True),patch.object(subprocess,'Popen') as proc:
            proc.return_value.returncode=0
            s.say(dict(answer='Hello'),'done')
            self.assertTrue(finish.wait(2))
            finish.clear()
            s.say(dict(approval=True),'question')
            self.assertFalse(finish.wait(.5))
    def test_stop(self):
        s=Speaker({'conversation':True},Mock())
        s.followup=Mock()
        with patch.object(subprocess,'CREATE_NO_WINDOW',0,create=True),patch.object(subprocess,'Popen') as proc:
            proc.return_value.returncode=0
            s.say(dict(answer='Hello'),'done')
            s.stop()
            time.sleep(.5)
            s.followup.assert_not_called()
if __name__=='__main__':unittest.main(verbosity=2)
