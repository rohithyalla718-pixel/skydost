"""Offline integrated command streams. Inject window observations and OS calls."""
import runpy
from pathlib import Path
from unittest.mock import patch
from skydost.selftest import Rig
from skydost.platform_fake import FakePlatform
from skydost.screen import Element,ScreenState
from skydost.pointer import glide,center
from skydost.caption import operate,HIT
from skydost.editor import insert_once
from skydost.targeting import resolve_app
from skydost.platform_win import WindowsPlatform
Fixture=runpy.run_path(str(Path(__file__).with_name('test_rc8.py')))['Fixture']
class Desktop(FakePlatform):
    def __init__(self):
        super().__init__()
        self.pointer=d=Fixture()
        self.user32=u=d.u
        d.p=self
        self._fg=lambda:55
        self.activate=d.guard
        self._target_hwnd=self._fg
        self._proc_image=lambda h:self.focused_app
        self._title=lambda h:"Settings"
        d.bounds=lambda h:(0,0,1600,1000)
        corners=d.corners
        d.corners=lambda h:corners(h,(0,0,1600,1000))
        d.web_point=lambda e,h:center(e.rect)
        d.dom=lambda e,m: d.read()==center(e.rect)
        self.osclicks=[]
        self.section='Start'
        self.offset=0
        self.scans=0
        self.state='normal'
        self.insertions=[]
        self.installed_apps['LinkedIn']='shell:AppsFolder\\LinkedIn'
        self.installed_apps['Zoom Workplace']='Zoom.exe'
        self.find_app_orig=self.find_app
        self.find_app=lambda k:None if k=='zoom' else self.find_app_orig(k)
        self.installed_app=lambda n:resolve_app(n,self.installed_apps)
        self.verify_installed=lambda name:self.focused_app=='zoom.exe' if name=='Zoom Workplace' else self.focused_app=='linkedin.exe'
        u.IsZoomed=lambda h:self.state=='maximize'
        u.IsIconic=lambda h:self.state=='minimize'
        u.IsWindow=lambda h:self.state!='close'
    def pointer_test(self):return self.pointer.test()
    def open_settings(self,page=''):
        super().open_settings(page)
        self.focused_app='applicationframehost.exe'
        self.state='normal'
        return True
    def screen_state(self,with_elements=False):
        st=super().screen_state(with_elements)
        if self.focused_app=='applicationframehost.exe':
            labels=['Apps','Accounts','Windows Update','Pick date','Home','Network & internet','Wi-Fi']
            if self.offset:labels+=['Proxy','Update history','Advanced options','Data usage','Custom panel']
            els=[Element('Find a setting','Edit',meta={'focused':self.section=='Find a setting'})]
            els.extend(Element(x,'Button',meta={'selected':self.section==x}) for x in labels)
            els.append(Element(self.section+' page','Text'))
            st=ScreenState(app=self.focused_app,window_title='Settings',elements=els if with_elements else [])
        st.hwnd=55
        for i,e in enumerate(st.elements):
            if not e.rect:e.rect=(200,30+i*48,480,70+i*48)
            e.meta['hwnd']=55
        return st
    def scroll_content(self,h,direction):
        assert self.focused_app=='applicationframehost.exe'
        self.offset=direction=='down'
        self.scans+=1
        return True
    def click_element(self,e,button='left'):
        p=self.pointer
        n=len(p.moves)
        m=len(p.events)
        def event(flag,*a):
            p.events.append(flag)
            if flag==4 and e.source=='caption':self.state=e.meta['caption']
        self.user32.mouse_event=event
        assert p.route(e,button)
        assert p.events[m:]==[2,4] and len(p.moves[n:])>=16 and p.read()==center(e.rect)
        self.osclicks.append(e.name)
        if e.source=='caption':return True
        if self.focused_app=='applicationframehost.exe':
            self.section=e.name
            return True
        return super().click_element(e)
    def caption_action(self,st,action):
        with patch('skydost.caption.native',return_value=(1400,0,1440,36)),patch('skydost.caption.test_hit',return_value=HIT[action]):
            ok=operate(self,st,action)
            if action=='close':self.focused_app=self.desktop_site=''
            return ok
    def editor_insert(self,st,text):
        def read():return self.doc_text,len(self.doc_text),len(self.doc_text)
        def write(s):
            self.insertions.append(s)
            self.doc_text+=s
        return insert_once(read,write,text)
def stream(voice):
    f=Desktop()
    r=Rig(fake=f)
    def say(q,expected=None,out='done'):
        n=len(f.osclicks)
        res,_,ok=r.say(q,voice=voice)
        clicks=f.osclicks[n:]
        print('voice' if voice else 'typed',q,res['outcome'],clicks,flush=True)
        assert ok and res['outcome']==out and r.runner.status=='Ready',(q,res)
        if expected is not None:assert clicks==expected,(q,clicks,expected)
    try:
        say('open settings',[])
        assert WindowsPlatform.verify_app(f,'settings',None)
        for q in ('pointer test','pointer test','ponter test','pointer corners test'):say(q,[])
        for q,action in [('maximize','Maximize'),('restore','Restore'),('peddadi','Maximize'),('minimize','Minimize')]:
            say(q,[action])
        f.state='normal' # simulate taskbar restore
        for q,target in [('go to search bar in Settings','Find a setting'),('click search','Find a setting'),('click Apps','Apps'),('click Accounts','Accounts'),('click Windows Update','Windows Update'),('click Pick date','Pick date'),('click Home','Home'),('click network','Network & internet'),('click wifi','Wi-Fi'),('click proxy','Proxy'),('click update history','Update history'),('click advaned options','Advanced options'),('click data usage','Data usage'),('click advanced options','Advanced options'),('click custom panel','Custom panel')]:
            say(q,[target])
            assert f.section==target and not f.tabs
        assert f.scans>0
        say('close settings',['Close'])
        say('open zoom workplace',[])
        assert f.focused_app=='zoom.exe'
        say('open notepad',[])
        say('type Hello Sam!',[])
        assert f.doc_text=='Hello Sam!' and len(f.insertions)==1
        say('linkedin desktop',[])
        say('andulo messages open chey',['Messaging'])
        say('send hi message to abhiram tanna',['Search messages','Abhiram Tanna','Write a message'],'question')
        assert not f.sent_messages and f.compose_text=='hi'
        say('no',[])
        say('close the llinkedin',['Close'])
        for browser,q in [('brave','1st link mouse click'),('chrome','navigate to 1st link')]:
            say(browser+' open chesi ninna cricket score chuupi',[])
            i=len(f.osclicks)
            say(q)
            assert len(f.osclicks)==i+1 and 'cricbuzz' in f.osclicks[-1].lower()
            assert 'cricbuzz.com' in f.screen_state().tab_url
        say('Chrome open cheyaku',[])
        say('work avvatledu',[],'question')
        assert not f.sent_messages
        print('PASS',voice,len(f.osclicks),'pointer clicks')
    finally:r.runner.shutdown()
if __name__=='__main__':
    with patch('skydost.pointer.glide',lambda *args,**kw:glide(*args,delay=lambda _:None,**kw)):
        stream(False)
        stream(True)
