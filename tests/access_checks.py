import unittest,time
from unittest.mock import Mock,patch
from skydost.selftest import Rig
from skydost.screen import ScreenState,Element
from skydost.live_voice import review
from skydost.access import number
from skydost.person_flow import parse_request
from skydost.partial_local import Preview
import threading
class Access(unittest.TestCase):
    def setUp(self):
        self.r=Rig()
        self.addCleanup(self.r.runner.shutdown)
        self.st=ScreenState(app='explorer.exe',window_title='Home',elements=[
            Element('Downloads','TreeItem',rect=(1,20,110,42)),
            Element('Downloads','ListItem',rect=(210,90,340,152))])
        self.st.hwnd=41
        self.r.fake.screen_state=lambda *args:self.st
        self.clicks=[]
        def click(e,button='left'):
            self.clicks.append((e.rect,button))
            self.st=ScreenState(app='explorer.exe',window_title='Downloads')
            self.st.hwnd=41
            return True
        self.r.fake.click_element=click
    def say(self,t,voice=True):
        result,_,ok=self.r.say(t,voice)
        self.assertTrue(ok)
        return result['outcome']
    def test_english(self):
        self.assertEqual(self.say('open downloads',False),'question')
        self.assertEqual(self.clicks,[])
        self.assertEqual(self.say('one',False),'done')
        self.assertEqual(self.clicks,[((1,20,110,42),'left')])
    def test_telugu_click(self):
        self.assertEqual(review('డౌన్‌లోడ్స్ మీద క్లిక్ చెయ్'),'ok')
        self.assertEqual(self.say('డౌన్‌లోడ్స్ మీద క్లిక్ చెయ్'),'question')
        self.assertEqual(self.say('రెండు'),'done')
        self.assertEqual(self.clicks,[((210,90,340,152),'double')])
    def test_telugu(self):
        self.assertEqual(self.say('డౌన్లోడ్స్ తెరువు'),'question')
        self.assertEqual(self.say('okati'),'done')
    def test_mixed(self):
        self.assertEqual(self.say('downloads open chey'),'question')
        self.assertEqual(self.say('2'),'done')
    def test_change(self):
        self.say('click Downloads')
        self.st.hwnd=76
        self.assertEqual(self.say('one'),'question')
        self.assertFalse(self.clicks)
    def test_moved(self):
        self.say('click Downloads')
        self.st.elements[0].rect=(11,30,120,50)
        self.assertEqual(self.say('one'),'question')
        self.assertFalse(self.clicks)
    def test_out_of_range(self):
        self.say('open Downloads')
        self.assertEqual(self.say('3'),'question')
        self.assertFalse(self.clicks)
    def test_negation(self):
        for t in ['Chrome open cheyaku','Chrome mat kholo','क्रोम मत खोलो','Chrome खोलो नहीं']:
            self.assertEqual(review(t),'cancel',t)
        self.assertEqual(review('క్రోమ్ తెరువు','close'),'repeat')
    def test_unknown(self):
        for t in ['from open chey','xyzqq open chey']:
            self.assertEqual(self.say(t),'question')
        self.assertFalse(self.r.fake.launches)
    def test_draft(self):
        x=parse_request('Sai Gowtham hi pampu')
        self.assertEqual((x.name,x.text),('Sai Gowtham','hi'))
    def test_local_preview(self):
        cb=threading.Event()
        p=Preview(lambda t:cb.set(),threading.Event())
        with patch('skydost.llm.Transcriber._local',return_value='Partial'):
            for i in range(10):p.add(bytes(3200))
            self.assertTrue(cb.wait(1))
if __name__=='__main__':unittest.main(verbosity=2)
