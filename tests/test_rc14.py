from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace as NS
import runpy
from skydost.screen import Element,ScreenState,ChromeProfile
from skydost.platform_win import WindowsPlatform
from skydost.person_flow import parse_request,person
from skydost.selftest import Rig,FakePlatform
base14=runpy.run_path(str(Path(__file__).with_name('test_rc8.py')))

def test_offset_correction():
    p=base14['Fixture']()
    p.e.source='cdp'
    p.web_point=lambda e,h:(1210,309)
    p.bounds=lambda h:(790,57,1850,1140)
    p.dom=lambda e,mode: [400,30,900,750,1.25,384,62] if mode=='sample' else p.read()==(1230,269)
    assert p.run() and p.pos==(1230,269) and p.events==[2,4]

def test_send_guard_during_glide():
    p=base14['Fixture']()
    p.e.name='Send'
    p.e.meta.update(message_guard=('old',),reviewed_send=True)
    p.p.verify_message_at_click=lambda _:False
    base14['rejected'](p.run)
    assert p.moves and not p.events

def test_toolbar_profile():
    profile=ChromeProfile('Profile 1','Test User')
    p=NS(user32=NS(IsWindowVisible=lambda h:True,IsIconic=lambda h:False),_fg=lambda:123,_proc_image=lambda h:'chrome.exe',_title=lambda h:'YouTube',
         chrome_profiles=lambda:[profile,ChromeProfile('Profile 2','Other User')])
    p._uia_elements=lambda n,toolbar:([Element('Signed in as Test User','Button')] if toolbar else [],'uia')
    assert WindowsPlatform.verify_app(p,'chrome',profile)
    p._uia_elements=lambda n,toolbar:([Element('Signed in as Other User','Button')],'uia')
    assert not WindowsPlatform.verify_app(p,'chrome',profile)

def test_names_and_text():
    for name in ['Maya','Abhiram Tanna',"O’Neil",'సాయి','A. Kumar','Zoe-Ann']:
        for body in ['Hi!', 'Are you free at 7:30?', 'Please  call me.','రేపు కలుద్దాం','Hello 😊']:
            req=parse_request(f'{name} ni search chesi ayaniki {body} message pettu')
            assert (req.name,req.text)==(name,body)
    for x in ('Him','Chat','None','null','current chat'):assert not person(x)
    assert parse_request('send "Come to the shop" to Sam').text=='Come to the shop'

def test_youtube_focus():
    class Tube(FakePlatform):
        def screen_state(self,with_elements=False):
            st=ScreenState(app='chrome.exe',window_title='YouTube',browser='chrome',tab_url=self.url,
               elements=[Element('Address and search bar','Edit'),Element('Search','Combobox',value=self.query,meta={'focused':self.focus}),Element('Search','Button')])
            st.tab_id='yt'
            return st
        def click_element(self,e):
            assert e.name=='Search' and e.role=='Combobox'
            self.focus=True
            self.clicked.append(e.name)
            return True
        def dom_type(self,e,text):
            assert self.focus
            self.query=text
            return True
        def submit_search(self,e,query):
            assert self.query==query=='telugu songs'
            self.url='https://www.youtube.com/results?search_query=telugu+songs'
            return True
    for focus,q in [(False,'search for telugu songs'),(True,'common search for telugu songs')]:
        f=Tube()
        f.focus=focus
        f.query=''
        f.url='https://www.youtube.com/'
        r=Rig(fake=f)
        try:
            res,_,ok=r.say(q)
            assert ok and res['outcome']=='done' and '/results?' in f.url,(q,res)
            assert f.clicked==['Search'] and not f.keystrokes
        finally:r.runner.shutdown()
