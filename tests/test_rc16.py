from pathlib import Path
import runpy,sys
from types import SimpleNamespace as NS
from unittest.mock import patch
from skydost.pointer import Pointer
from skydost.platform_win import WindowsPlatform
from skydost.screen import Element
from skydost.person_flow import clickable_people
from skydost.selftest import Rig,FakePlatform
m=runpy.run_path(str(Path(__file__).with_name('rc14_gate.py')))
Desktop=runpy.run_path(str(Path(__file__).with_name('rc10_sequence.py')))['Desktop']
check=m['check']
def test_brave_filtered():
    for voice in (False,True):
        for cmd in ('click on alex','alex meda click chey','Alex chat lo hi message pettu'):
            case=list(m['CASES'][0]);case[2]='Alex 🎀'
            f=m['Surface'](case)
            f.query='Alex'
            old=f.screen_state
            def state(with_elements=False):
                s=old(with_elements)
                s.app,s.browser='brave.exe','brave'
                s.elements.extend([Element('Group A','ListItem',meta={'person':'Group A','kind':'chat'}),Element('Alex 🎀 is also in this group','Text')])
                return s
            f.screen_state=state
            r=Rig(fake=f)
            try:
                drafting=cmd.startswith('Alex')
                check(r,cmd,voice,'question' if drafting else 'done')
                assert f.log[0]==('click',case[2]) and f.who==case[2] and not f.sent
                if not drafting:check(r,'hi message pettu',voice)
                assert f.draft=='hi'
                check(r,'yes',voice,'done')
                assert f.sent==1
            finally:r.runner.shutdown()
def test_decorated_duplicates():
    s=NS(elements=[Element(x,'ListItem') for x in ['Alex','Alex 🎀','Alex Kumar','Team Alex']])
    assert len(clickable_people(s,'Alex'))==2
    assert len(clickable_people(s,'Alex 🎀'))==1
def test_linkedin_two_buttons():
    for voice in (False,True):
        f=Desktop()
        f.desktop_site='linkedin';f.focused_app='linkedin.exe'
        old=f.screen_state
        def state(with_elements=False):
            s=old(with_elements)
            if with_elements:s.elements.insert(0,Element('Messaging','Button',rect=(1080,900,1260,940),meta={'hwnd':55}))
            return s
        f.screen_state=state
        r=Rig(fake=f)
        try:
            for q in ['messaging open chey','open messaging','మెసేజింగ్ ఓపెన్ చేయి','messaging teruvu']:
                f.desktop_messages=False
                check(r,q,voice,'question')
                assert not f.desktop_messages
                check(r,'one',voice,'done')
                assert f.desktop_messages and f.pointer.pos[1]<900
            check(r,'close it',voice,'done')
            assert f.osclicks==['Messaging']*4+['Close']
        finally:r.runner.shutdown()
def test_pointer_label():
    p=m['Fixture']()
    p.e.name='Messaging';p.e.role='Hyperlink'
    p.uia_hit=Pointer.uia_hit.__get__(p)
    node=NS(IsPassword=False,IsEnabled=True,IsOffscreen=False,Name='Messaging, 2 unread messages',ControlTypeName='TextControl',BoundingRectangle=NS(left=-420,top=110,right=-320,bottom=160))
    with patch.dict(sys.modules,{'uiautomation':NS(ControlFromCursor=lambda:node)}):
        assert p.run() and p.events==[2,4]
def test_background_edge():
    for voice in (False,True):
        f=FakePlatform()
        f.browsers['edge']['running']=True
        orig=f.focus_browser
        f.focus_browser=lambda k:orig(k) if f.launches else False
        f.verify_app=lambda k,prof:f.focused_app=='msedge.exe'
        r=Rig(fake=f)
        try:
            check(r,'open Microsoft Edge',voice,'done')
            assert f.launches and f.focused_app=='msedge.exe'
        finally:r.runner.shutdown()
def test_chatgpt():
    for voice in (False,True):
        for command,expected in [('Chat GPT web llo open chesi hi messsage pettu','hi'),('హాయ్ మెసేజ్ పెట్టు','హాయ్'),('send Hello','Hello')]:
            case=list(m['CASES'][0]);case[0:4]=['ChatGPT','chatgpt.com','ChatGPT',expected]
            f=m['Surface'](case);f.who='ChatGPT'
            r=Rig(fake=f)
            try:
                prompt=check(r,command,voice)
                assert 'ChatGPT' in prompt and f.draft==expected and not f.sent,(prompt,f.log)
                check(r,'yes',voice,'done')
                assert f.history==[expected] and f.sent==1
            finally:r.runner.shutdown()
def test_short_mix():
    from skydost.person_flow import parse_request
    for cmd,who,body in [('Alex ki hi pampu','Alex','hi'),('రాకేష్ కి హాయ్ పంపు','రాకేష్','హాయ్'),('Alex ని వెతికి hi పంపు','Alex','hi')]:
        q=parse_request(cmd)
        assert (q.name,q.text,q.mode)==(who,body,'named')
def test_verified_close_retry():
    from skydost.caption import operate
    for modal in [True,False]:
        d=m['Fixture']()
        p=d.p
        p.pointer=d
        p.user32=d.u
        p._proc_image=lambda h:'brave.exe'
        p._title=lambda h:'test'
        p.click_element=lambda e:d.route(e,'left')
        calls=[]
        p.close_surface=lambda s:calls.append(s.hwnd) or True
        d.u.IsWindow=lambda h:not calls
        d.u.IsWindowEnabled=lambda h:True
        d.u.IsIconic=lambda h:False
        d.u.GetWindow=lambda h,x:77 if modal else 55
        with patch('skydost.caption.native',return_value=(-120,-960,-70,-920)),patch('skydost.caption.test_hit',return_value=20),patch('time.sleep',lambda _:None):
            assert operate(p,NS(hwnd=55,app='brave.exe',window_title='test'),'close')== (not modal)
        assert calls==([] if modal else [55]) and d.events==[2,4]
