import unittest
from unittest.mock import patch,Mock
from types import SimpleNamespace as NS
from rc14_gate import Surface,check,Rig,ScreenState,Element
from skydost.platform_win import WindowsPlatform as Win
from skydost.live_voice import revised
from skydost.llm import Transcriber
from skydost.avatar import Dock
class Release(unittest.TestCase):
    def rig(self,**kw):
        r=Rig(**kw)
        self.addCleanup(r.runner.shutdown)
        return r
    def test_message(self):
        for voice in (False,True):
            for person,body,cmd in [('Sam','Repu 5 ki kaluddam!','Sam ki Repu 5 ki kaluddam! ani pampu'),('రాకేష్','రేపు కలుద్దాం','రాకేష్‌కి రేపు కలుద్దాం అని పంపు'),('Anu Rao','Call me at 7:30.','Message Anu Rao: Call me at 7:30.')]:
                f=Surface(('WhatsApp','web.whatsapp.com',person,body,'Search or start a new chat','Type a message'))
                r=self.rig(fake=f)
                msg=check(r,cmd,voice)
                self.assertEqual((f.sent,f.draft),(0,body),msg)
                self.assertIn(person,msg)
                check(r,'yes',voice,'done')
                check(r,'yes',voice,'done')
                self.assertEqual((f.sent,f.history),(1,[body]))
    def test_first(self):
        f=Surface(('WhatsApp','web.whatsapp.com','Sam 🖤','','Search chats','Type a message'))
        f.query='Sam'
        old=f.screen_state
        def state(*a):
            st=old(*a)
            for e in st.elements:
                if e.name==f.name and e.role=='ListItem':e.meta['kind']='chat'
            return st
        f.screen_state=state
        check(self.rig(fake=f),'click on first chart',True,'done')
        self.assertEqual(f.log,[('click',f.name)])
    def test_explorer(self):
        for cmd in ('Open File Explorer','File Explorer open chey','ఫైల్ ఎక్స్‌ప్లోరర్ తెరువు'):
            r=self.rig()
            handles=[]
            r.fake.folder_in_front=lambda:71 if handles else 0
            r.fake.focus_app=lambda image:True
            r.fake.start_folder=lambda:handles.append(71)
            check(r,cmd,True,'done')
            self.assertEqual(handles,[71])
    def test_shell(self):
        for cls in ('Progman','WorkerW','CabinetWClass','ExploreWClass'):
            u=NS(IsWindowVisible=lambda h:True,GetClassNameW=lambda h,b,n:setattr(b,'value',cls))
            self.assertEqual(Win.folder_handle(NS(user32=u,_proc_image=lambda h:'explorer.exe'),71),cls.endswith('Class'))
    def test_numbers(self):
        for voice in (True,False):
            for app,label in [('explorer.exe','Downloads'),('other.exe','View my saved items'),('chrome.exe','Account')]:
                r=self.rig()
                st=ScreenState(app=app,window_title='Home',elements=[Element(label,k,rect=(10,y,180,y+15)) for k,y in [('Text',50),('Button',130)]])
                st.hwnd=22
                r.fake.screen_state=lambda *a:st
                clicks=[]
                def click(e,*a):
                    clicks.append(e.rect)
                    st.elements[1]=Element(label,'Button',rect=e.rect,meta={'selected':True})
                    st.window_title=label
                    return True
                r.fake.click_element=click
                msg=check(r,'click on '+label+'.',voice)
                self.assertIn('1 to 2',msg)
                self.assertFalse(clicks)
                check(r,'rendu',voice,'done')
                self.assertEqual(clicks,[(10,130,180,145)])
    def test_corrections(self):
        self.assertEqual(revised('Open Edge delete last word Chrome'),'Open Chrome')
        self.assertEqual(revised('Open Chromee last letter teesey'),'Open Chrome')
        self.assertEqual(revised('నేను రేపు చివరి పదం తీసేయి ఈరోజు'),'నేను ఈరోజు')
    def test_manual(self):
        d=Mock(editable_voice=(3,'Open Edge'))
        d.runner.current=NS(id=3,finished=False,data={})
        Dock.correct_voice(d)
        d.stop.assert_called_once()
        d.entry.insert.assert_called_once_with(0,'Open Edge')
        d.runner.submit.assert_not_called()
    def test_literal(self):
        for v in [False,True]:
            r=self.rig()
            st=ScreenState(app='notepad.exe',window_title='Untitled')
            st.hwnd=32
            writes=[]
            r.fake.screen_state=lambda *a:st
            r.fake.editor_insert=lambda st,val:writes.append(val) or True
            for cmd,body in [('Type hi, what are you doing? Are you eaten or not?','hi, what are you doing? Are you eaten or not?'),('రేపు కలుద్దామా? అని టైప్ చెయ్','రేపు కలుద్దామా?'),('How are you? ani type chey','How are you?')]:
                check(r,cmd,v,'done')
                self.assertEqual(writes.pop(),body)
                self.assertFalse(writes)
    def test_browser(self):
        for v in (False,True):
            for kind in ('edge','brave','firefox','chrome'):
                with self.subTest(kind=kind,v=v):
                    r=self.rig()
                    r.fake.launch_browser(kind)
                    check(r,'search for WhatsApp',v,'done')
                    st=r.fake.screen_state(True)
                    from skydost.universal import BROWSERS
                    self.assertEqual(st.app,BROWSERS[kind]["exe"])
                    self.assertEqual(st.tab_url.rstrip('/'),'https://web.whatsapp.com')
    def test_real_address_logic(self):
        import sys
        from skydost.platform_win import VK
        from skydost.universal import BROWSERS
        for kind,info in BROWSERS.items():
            typed=[];taps=[]
            field=NS(IsPassword=False,IsEnabled=True,ControlTypeName='EditControl',Name='Search or enter web address',NativeWindowHandle=0,GetParentControl=lambda:NS(ControlTypeName='WindowControl',NativeWindowHandle=52),GetValuePattern=lambda:NS(Value=''.join(typed)))
            def send(vk=0,char=None,up=False):
                if char and not up:typed.append(char)
            p=NS(_proc_image=lambda h:info['exe'],pointer=Mock(),_tap=taps.append,_send=send)
            with patch.dict(sys.modules,{'uiautomation':NS(GetFocusedControl=lambda:field)}),patch('time.sleep'):
                self.assertTrue(Win.address_navigation(p,52,'https://web.whatsapp.com/'))
                self.assertEqual(''.join(typed),'https://web.whatsapp.com/')
                self.assertEqual(taps.count(VK['enter']),1)
                field.Name='Search messages'
                with self.assertRaisesRegex(Exception,'address bar'):Win.address_navigation(p,52,'https://web.whatsapp.com/')
                self.assertEqual(taps.count(VK['enter']),1)
    def test_new_note(self):
        r=self.rig()
        r.fake.fresh_note=Mock(return_value=True)
        check(r,'open new notepad',True,'done')
        r.fake.fresh_note.assert_called_once()
    def test_retry(self):
        with patch('skydost.llm._post',side_effect=[dict(language='urdu',text='کرو'),dict(language='telugu',text='క్రోమ్ తెరువు')]) as post:
            self.assertEqual(Transcriber({'groq':'test'}).transcribe(b'wav'),'క్రోమ్ తెరువు')
            self.assertEqual(post.call_count,2)
if __name__=='__main__':unittest.main()
