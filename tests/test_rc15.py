import runpy
from pathlib import Path
from unittest.mock import patch
from skydost.person_flow import parse_request
from skydost.lang import parse
from skydost.selftest import Rig
m=runpy.run_path(str(Path(__file__).with_name('rc14_gate.py')))
def test_offset_and_repeat():
    for role in ['Company','YouTube search','Maximize']:
        p=m['Fixture']()
        p.e.name=role
        p.u.SetCursorPos=lambda x,y:p.move(x+7,y)
        for i in range(2):
            p.pos=(66,32)
            p.run()
        assert p.events==[2,4]*2
def test_names():
    for name in ('Alex','Sai Gowtham','Maya Devi','నిఖిల్'):
        for q in ('search {} ni search chey','search for {} in LinkedIn','search {}','{} ni search cheyi'):
            assert parse_request(q.format(name)).name==name
        for q in ('{} chat hi','{} chat lo hi message pettu','search {} ki hi message pettu','{} chat open chesi hi send chey'):
            r=parse_request(q.format(name))
            assert (r.name,r.text)==(name,'hi'),(q,r)
def test_caption_commands():
    for q,action in [('minimise','minimize'),('maximize chey','maximize'),('window close chey','close'),('peddadi','maximize'),('-','minimize')]:
        assert parse(q)[0].args.get('action')==action,q
def test_followup():
    for voice in (False,True):
        for index,name in enumerate(('Alex','Sai Gowtham')):
            case=list(m['CASES'][index])
            case[2:4]=[name,'hi']
            f=m['Surface'](case)
            r=Rig(fake=f)
            check=m['check']
            try:
                check(r,'search '+name,voice,'done')
                assert f.who==name and [t for t in f.log if t[0]=='type']==[('type',name)]
                msg=check(r,'hi type chey',voice)
                assert name in msg and f.draft=='hi' and f.sent==0,(msg,f.log)
                check(r,'yes',voice,'done')
                assert f.sent==1
                msg=check(r,name+' chat lo hi message pettu',voice)
                assert name in msg and f.draft=='hi' and f.sent==1,(msg,f.log)
                check(r,'no',voice,'done')
                assert f.sent==1
            finally:r.runner.shutdown()
def test_native_probe_and_state():
    from types import SimpleNamespace as NS
    from skydost.caption import operate,HIT
    for image in ('SystemSettings.exe','chrome.exe','brave.exe','CustomWindow.exe'):
        for action,code in HIT.items():
            d=m['Fixture']()
            u=d.u
            d.p.pointer=d
            d.p.user32=u
            d.p._proc_image=lambda h:image
            d.p.click_element=lambda e:d.route(e,'left')
            u.GetWindowRect=u.SendMessageTimeoutW=True
            u.GetDpiForWindow=lambda h:144
            u.IsZoomed=lambda h:(action=='restore')!=bool(4 in d.events)
            u.IsIconic=lambda h:action=='minimize' and 4 in d.events
            u.IsWindow=lambda h:action!='close' or 4 not in d.events
            d.bounds=lambda h:(-1800,-600,-200,400)
            point=(-200-round({'close':22,'restore':69,'maximize':69,'minimize':115}[action]*1.5),-576)
            with patch('skydost.caption.native',return_value=None),patch('skydost.caption.test_hit',side_effect=lambda u,h,pos:code if pos==point else 1),patch('time.sleep',lambda _:None):
                assert operate(d.p,NS(hwnd=55,app=image),action)
                assert d.pos==point and d.events==[2,4]
def test_chrome_repeat():
    for voice in (False,True):
        r=Rig()
        try:
            for q in ['Chrome open chey','maximise','restore','chrome close chey','Chrome open chey','minimise']:
                m['check'](r,q,voice,'done')
                if 'close' in q:assert not r.fake.chrome_running()
            assert r.fake.clicked[-4:]==['Maximize','Restore','Close','Minimize']
        finally:r.runner.shutdown()

def test_multilingual_conversations():
    cases=[
      ('Alex','meeting at 5','Alex ని search chey','Alex కి meeting at 5 అని message పంపు'),
      ('రవి','Hello ఎలా ఉన్నావు?','రవి ni సెర్చ్ chey','రవి ni search chesi ayaniki Hello ఎలా ఉన్నావు? message pettu'),
      ('Maya','hi','Maya ని search చేయి','Maya ని search చేసి hi message పంపు'),
      ('Alex','hi','Search for Alex','Send hi to Alex'),
      ('సాయి గౌతమ్','హాయ్','సాయి గౌతమ్ ని వెతుకు','సాయి గౌతమ్ చాట్ లో హాయ్ మెసేజ్ పెట్టు'),
      ('Maya Rao','ela unnav?','Maya Rao ni vethuku','Maya Rao ki ela unnav? ani sandesam pampu'),
      ('Sai Gowtham','Hi there!','Sai Gowtham ni search chey','Sai Gowtham chat lo Hi there! message pettu'),
      ('రాకేష్','హాయ్','రాకేష్ ని సెర్చ్ చేయి','రాకేష్ కి హాయ్ అని సందేశం పంపు')]
    for voice in (False,True):
        for name,body,search,command in cases:
            case=list(m['CASES'][0])
            case[2:4]=[name,body]
            f=m['Surface'](case)
            r=Rig(fake=f)
            try:
                for q,b in [(search,''),(command,body)]:
                    x=parse_request(q)
                    assert x and (x.name,x.mode,x.text)==(name,'named',b),(q,x)
                m['check'](r,search,voice,'done')
                assert f.who==name and ('type',name) in f.log
                prompt=m['check'](r,command,voice)
                assert name in prompt and body in prompt and f.draft==body and f.sent==0
                m['check'](r,'yes',voice,'done')
                assert f.sent==1 and f.history==[body]
            finally:r.runner.shutdown()
