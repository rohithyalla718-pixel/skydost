"""Fault injection for the pointer used by WindowsPlatform, with no OS input."""
from types import SimpleNamespace
from unittest.mock import patch
import time
from skydost.pointer import Pointer,glide,center,scope
from skydost.platform_base import PlatformError
from skydost.screen import Element,is_message_box
from skydost.cdp import CDP
from skydost.lang import parse
from skydost.selftest import Rig
from skydost.diag import redact

def rejected(fn):
    try:fn()
    except PlatformError:return
    raise AssertionError("An unsafe click was allowed")

class Fixture(Pointer):
    def bounds(self,h):return (-2000,-1000,2000,1600)
    def __init__(self):
        self.pos=(90,120)
        self.current=55
        self.records=[]
        self.moves=[]
        self.events=[]
        self.stuck=0
        self.overlay=False
        self.visible=True
        self.u=SimpleNamespace(SetCursorPos=self.move,mouse_event=lambda flag,*args:self.events.append(flag))
        self.p=SimpleNamespace(_fg=lambda:self.current,activate=self.guard)
        self.e=Element("Inbox","Button",rect=(-420,110,-320,160),meta={'hwnd':55})
    def read(self):return self.pos
    def move(self,x,y):
        self.moves.append((x,y))
        if len(self.moves)>self.stuck:self.pos=(x,y)
        return True
    def owner(self,h):return not self.overlay
    def uia_hit(self,e,focus=False):return self.visible
    def run(self,button="left"):
        with patch("skydost.pointer.time.sleep",lambda _:None),patch("skydost.pointer.log",self.records.append):
            return self.route(self.e,button)

def test_negative_monitor():
    p=Fixture()
    assert p.run() and p.pos==(-370,135) and len(set(p.moves))>=12
    assert p.events==[2,4] and "readback" in p.records[-1]

def test_readback_retries_once():
    p=Fixture()
    p.stuck=16
    assert p.run() and len(p.moves)==32 and p.events==[2,4]

def test_stuck_cursor_never_clicks():
    p=Fixture()
    p.stuck=100
    rejected(p.run)
    assert len(p.moves)==32 and not p.events

def test_overlay_never_clicks():
    p=Fixture()
    p.overlay=True
    rejected(p.run)
    assert not p.events

def test_wrong_element():
    p=Fixture()
    p.visible=False
    rejected(p.run)
    assert not p.events

def test_control_moves_after_glide():
    p=Fixture()
    checks=iter([True,False])
    p.uia_hit=lambda e:next(checks)
    rejected(p.run)
    assert not p.events

def test_focus_changes_midway():
    p=Fixture()
    def move(x,y):
        if len(p.moves)==5:p.current=66
        return p.move(x,y)
    p.u.SetCursorPos=move
    rejected(p.run)
    assert not p.events and len(p.moves)==6

def test_no_password_or_unapproved_send():
    p=Fixture()
    p.e.is_password=True
    rejected(p.run)
    p.e.is_password=False
    p.e.name="Send"
    rejected(p.run)
    assert not p.events and not p.moves

def test_expired_step_never_clicks():
    p=Fixture()
    scope.valid=lambda:False
    try:rejected(p.run)
    finally:del scope.valid
    assert not p.events and not p.moves

def test_right_and_double():
    p=Fixture()
    p.run("right")
    assert p.events==[8,16]
    p.run("double")
    assert p.events[2:]==[2,4,2,4]

def test_browser_untrusted_hit_rejected():
    p=Fixture()
    p.e.source='cdp'
    p.web_point=lambda e,h:(225,188)
    p.dom=lambda e,mode:False
    rejected(p.run)
    assert not p.events

def test_ambiguous_tab():
    c=CDP(9999)
    c.targets=lambda **kw:[dict(title="LinkedIn",id=i,url="https://www.linkedin.com/") for i in range(2)]
    assert c.active_target("LinkedIn - Google Chrome") is None

def test_exact_draft_and_type():
    for q in ("send Hi, Are You Free? message to Ravi","Ravi ki Hi, Are You Free? ani message pampu","type Hi, Are You Free?"):
        assert parse(q)[0].args['text']=="Hi, Are You Free?"
    assert not is_message_box(Element("Search messages","Edit"))
    assert not is_message_box(Element("Write a message","Edit",is_password=True))

def test_no_message_if_draft_changes():
    r=Rig()
    f=r.fake
    f.desktop_site="linkedin"
    f.focused_app="linkedin.exe"
    try:
        assert r.say("send Hello! message to Abhiram Tanna")[0]["outcome"]=="question"
        f.compose_text="altered"
        assert r.say("yes")[0]["outcome"]=="failed"
        assert not f.sent_messages and r.runner.status=="Ready"
    finally:r.runner.shutdown()

def test_no_message_if_recipient_changes():
    r=Rig()
    f=r.fake
    f.desktop_site="linkedin"
    f.focused_app="linkedin.exe"
    try:
        assert r.say("send Hello! message to Abhiram Tanna")[0]["outcome"]=="question"
        f.thread_open="Ravi Kumar"
        assert r.say("yes")[0]["outcome"]=="failed"
        assert not f.sent_messages
    finally:r.runner.shutdown()

def test_pointer_export():
    from skydost.pointer import log
    r=Rig()
    def probe():
        log("start=(50, 100) target=(100, 100) readback=(100, 100)")
        return (100,100)
    r.fake.pointer_test=probe
    try:
        assert r.say("pointer test chey")[0]["outcome"]=="done"
        assert "readback=(100, 100)" in r.diag.render()
        assert not r.fake.clicked
    finally:r.runner.shutdown()

def test_redact():
    assert redact("gsk_"+"x"*20)=="[private]"

def test_generic_link_ambiguity():
    assert parse("Link open chey")[0].args["ambiguous"]
    assert parse("1st link click chey")[0].args["n"]==1

def test_measure_renderer_at_multiple_scales():
    import ctypes
    import skydost.pointer as driver
    for dpr in (1,1.25,1.5,2.0):
        p=Fixture()
        p.dom=lambda e,mode:(233,127,1000,600,dpr,None,None)
        p.u.EnumChildWindows=lambda hwnd,callback,arg:callback(100,0)
        p.u.GetClassNameW=lambda hwnd,buf,n:setattr(buf,'value','Chrome_RenderWidgetHostHWND')
        p.u.IsWindowVisible=lambda hwnd:True
        p.bounds=lambda hwnd:(-1720,-150,round(-1720+1000*dpr),round(-150+600*dpr))
        with patch.object(ctypes,'WINFUNCTYPE',lambda *a:lambda f:f,create=True):
            assert p.web_point(p.e,55)==(round(-1720+233*dpr),round(-150+127*dpr))

def test_calibration_without_render_hwnd():
    import ctypes
    p=Fixture()
    p.dom=lambda e,mode:(450,200,1000,600,1.5,500,350)
    p.u.EnumChildWindows=lambda hwnd,callback,arg:None
    p.bounds=lambda hwnd:(-1600,-300,0,900)
    with patch.object(ctypes,'WINFUNCTYPE',lambda *a:lambda f:f,create=True):
        assert p.web_point(p.e,55)==(-875,75)
    assert p.read()==(-800,300)

def test_pointer_test_never_clicks():
    p=Fixture()
    p.p._target_hwnd=lambda:55
    p.bounds=lambda h:(0,0,1000,600)
    assert p.test()==(600,360)
    assert len(p.moves)==32 and not p.events

def test_duplicate_link_names_are_not_a_send():
    p=Fixture()
    for text in ('Send message','Send now','Delete account','Pay now'):
        p.e.name=text
        rejected(p.run)
    assert not p.events

def test_unavailable_screen_no_phantom_success():
    from skydost.platform_win import WindowsPlatform
    p=object.__new__(WindowsPlatform)
    p._target_hwnd=lambda:None
    rejected(lambda:p.activate(None))

def test_one_claimed_link_but_no_pointer():
    r=Rig()
    try:
        r.fake.desktop_site='linkedin'
        r.fake.focused_app='linkedin.exe'
        r.fake.move_pointer=lambda e:False
        response=r.say('messages open chey')[0]
        assert response['outcome']=='failed' and not r.fake.clicked
        assert r.runner.status=='Ready' and r.say('Java ante enti')[0]['outcome']=='done'
    finally:r.runner.shutdown()
