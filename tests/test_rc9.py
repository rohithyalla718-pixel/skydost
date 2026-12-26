import runpy
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
from skydost.caption import operate,HIT
from skydost.editor import insert_once
from skydost.targeting import command,control,resolve_app
from skydost.selftest import Rig
from skydost.screen import Element
base=runpy.run_path(str(Path(__file__).with_name('test_rc8.py')))
Fixture,rejected=base['Fixture'],base['rejected']

def test_caption_driver():
    for action in HIT:
        p=Fixture()
        u=p.u
        p.p.pointer=p
        p.p.user32=u
        p.p._proc_image=lambda h:'linkedin.exe'
        p.p.click_element=lambda e:p.route(e,'left')
        u.IsZoomed=lambda h:(action=='restore')!=bool(4 in p.events)
        u.IsIconic=lambda h:action=='minimize' and 4 in p.events
        u.IsWindow=lambda h:action!='close' or 4 not in p.events
        state=NS(hwnd=55,app='linkedin.exe')
        with patch('skydost.caption.native',return_value=(-120,-960,-70,-920)),patch('skydost.caption.test_hit',return_value=HIT[action]) as hit,patch('time.sleep',lambda _:None):
            assert operate(p.p,state,action), (action,p.events)
            assert p.events==[2,4] and p.pos==(-95,-940)
            p.events.clear()
            hit.side_effect=[HIT[action],0,0]
            rejected(lambda:operate(p.p,state,action))
            assert not p.events
            hit.side_effect=None
            u.IsIconic=lambda h:False
            if action=='minimize':assert not operate(p.p,state,action)

def test_repeat_pointer():
    p=Fixture()
    p.p._target_hwnd=lambda:55
    p.bounds=lambda h:(0,0,1000,600)
    p.overlay=True
    with patch('time.sleep',lambda _:None):
        assert p.test()==p.test()==(600,360)
        rejected(p.run)
        assert not p.events

def test_text_once():
    writes=[]
    read=lambda:('😀X',2,3) if not writes else ('😀hello',7,7)
    assert insert_once(read,writes.append,'hello') and writes==['hello']
    assert not insert_once(read,writes.append,'a') and writes==['hello','a']
    changing=iter([('X',0,1),('X',1,1)])
    rejected(lambda:insert_once(lambda:next(changing),writes.append,'a'))
    assert len(writes)==2

def test_targets():
    for phrase in ['close the llinkedin','close it','mowa linkedin ni close chey']:
        assert command(phrase)[0]=='close_surface'
    for phrase in ['minimize click chey','top right lo - symbol nokku','-','top right lo minus nokku']:
        assert command(phrase)==('caption',{'action':'minimize'})
    assert resolve_app('llinkedin desktop',{'LinkedIn':'app','Uninstall LinkedIn':'bad'})==('LinkedIn','app')
    els=[Element('Options list of Abhiram conversation','Button'),Element('Search','Edit'),Element('Me','Button'),Element('Notifications','Link'),Element('My Network','Link')]
    for i,q in enumerate(['click the search option','click profile option','click notifications','click My Network'],1):
        assert control(els,command(q)[1]['target']) is els[i]
    assert command('chrome')[0]=='open_app'
    assert command('linkedin desktop')[1]['desktop']

def test_stream():
    for voice in [False,True]:
        r=Rig()
        f=r.fake
        def say(q,out='done'):
            result,_,ready=r.say(q,voice=voice)
            assert result['outcome']==out and r.runner.status=='Ready',(q,result)
        try:
            say('open brave')
            f.navigate_browser('brave','https://web.whatsapp.com/')
            say('Brave open chesi ninna cricket score chuupi')
            b=str(f.browsers['brave'])
            assert 'whatsapp' in b and 'yesterday' in b,b
            say('crickbuzz link meeda click chey')
            say('ponter test')
            f.focused_app='linkedin.exe'
            f.desktop_site='linkedin'
            say('andulo messages open chey')
            orig=f._elements_for
            click=f.click_element
            name='Sai Gowtham Pullabhatla'
            def items(*a,**kw):
                els=orig(*a,**kw)
                if name.lower() in str(f.typed).lower():els.append(Element(name,'ListItem',meta={'kind':'chat'}))
                return els
            def choose(e,*a,**kw):
                if e.name==name:
                    f.thread_open=name
                    f.people_query=""  # opening this simulated row clears its filter
                    return True
                return click(e,*a,**kw)
            f._elements_for=items
            f.click_element=choose
            say('ippudu sai gowtham pullabhatla ane chat ni select chey')
            assert f.thread_open==name
            say('send hi message to abhiram tanna','question')
            assert f.compose_text=='hi' and not f.sent_messages and f.thread_open=='Abhiram Tanna'
        finally:r.runner.shutdown()

def test_screen_corners():
    p=Fixture()
    assert p.corners(55,(-1920,-120,0,960))==(90,120)
    assert p.moves[15::16]==[(-1920,-120),(-1,-120),(-1,959),(-1920,959),(90,120)]
    assert not p.events

def test_sections():
    from skydost.screen import ScreenState
    from skydost.targeting import section_visible
    st=ScreenState(elements=[Element('My Network','Link'),Element('Notifications','Button')])
    assert not section_visible(st,'My Network')
    st.elements.append(Element('Manage my network','Text'))
    assert section_visible(st,'My Network') and not section_visible(st,'Notifications')
    st.tab_url='https://www.linkedin.com/notifications/'
    assert section_visible(st,'Notifications')

def test_desktop_stream():
    for voice in (True,False):
        r=Rig()
        f=r.fake
        f.installed_apps['LinkedIn']='shell:AppsFolder\\LinkedIn'
        def run(q,out='done'):
            result,_,_=r.say(q,voice=voice)
            assert result['outcome']==out and r.runner.status=='Ready',(q,result)
        try:
            for q in ('close it','close the llinkedin','mowa linkedin ni close chey'):
                run('linkedin desktop')
                assert f.focused_app=='linkedin.exe'
                run('maximize click chey')
                run('restore click chey')
                run('minimize click chey')
                assert f.clicked[-3:]==['Maximize','Restore','Minimize']
                # User brings the test window back via taskbar.
                f.focused_app='linkedin.exe'
                run(q)
                assert f.focused_app!='linkedin.exe'
            run('linkedin desktop')
            run('andulo messages open chey')
            orig=f._elements_for
            def hidden(*a,**kw):
                els=orig(*a,**kw)
                if 'abhiram tanna' not in str(f.typed).lower():
                    return [e for e in els if e.name!='Abhiram Tanna']
                return els
            f._elements_for=hidden
            run('send hi message to abhiram tanna','question')
            assert f.compose_text=='hi' and not f.sent_messages and f.thread_open=='Abhiram Tanna'
            assert 'abhiram tanna' in str(f.typed).lower()
            run('no')
            assert not f.sent_messages
        finally:r.runner.shutdown()

def test_other_commands():
    for voice in (False,True):
        r=Rig()
        try:
            for q in ['open YouTube in Chrome','Chrome open chesi Java tutorials search cheyi','nearby restaurants','volume tagginchu','scroll paiki','scroll kinda','VS Code open chey','terminal open chey','open terminal']:
                res,_,_=r.say(q,voice=voice)
                assert res['outcome']=='done' and r.runner.status=='Ready',(q,res)
                url=r.fake.tabs[r.fake.active]['url']
                if 'YouTube' in q:assert 'youtube.com' in url,url
                if 'tutorials' in q:assert 'q=java+tutorials' in url,url
                if 'nearby' in q:assert '/maps/search/nearby+restaurants' in url,url
            assert r.fake.terminal_visible and r.fake.keystrokes.count('ctrl+backtick')==1
        finally:r.runner.shutdown()

def test_caption_native_layout():
    import ctypes as c
    from skydost.caption import native,test_hit,TitleInfo,INDEX
    for action,idx in [('minimize',2),('maximize',3),('restore',3),('close',5)]:
        def query(u,h,code,arg):
            assert h==55 and code==0x33F
            info=c.cast(arg,c.POINTER(TitleInfo)).contents
            assert info.cbSize==c.sizeof(TitleInfo)
            r=info.rects[idx]
            r.left,r.top,r.right,r.bottom=-350,-130,-300,-100
            return 1
        with patch('skydost.caption.query',query):
            assert native(None,55,action)==(-350,-130,-300,-100)
    with patch('skydost.caption.query',return_value=8) as q:
        assert test_hit(None,55,(-1,-2))==8
        q.assert_called_once_with(None,55,0x84,0xfffeffff)

def test_custom_frame():
    from skydost.caption import resolve
    p=Fixture()
    p.p.user32=p.u
    p.p.pointer=p
    p.bounds=lambda h:(0,0,1920,1080)
    def node(role,**kw):
        return NS(ControlTypeName=role+'Control',IsOffscreen=False,IsEnabled=True,**kw)
    def button(i):
        return node('Button',AutomationId='MinimizeButton',Name='Minimize',
            Element=NS(GetRuntimeId=lambda:[i]),BoundingRectangle=NS(left=1780,top=0,right=1820,bottom=30))
    buttons=[button(1)]
    bar=node('TitleBar',GetChildren=lambda:buttons)
    doc=node('Document',GetChildren=lambda:[button(3)])
    root=node('Window',AutomationId='',GetChildren=lambda:[doc,bar])
    with patch.dict('sys.modules',uiautomation=NS(ControlFromHandle=lambda h:root)),patch('skydost.caption.native',return_value=None):
        assert resolve(p.p,55,'minimize').meta['runtime']==(1,)
        buttons.append(button(2))
        rejected(lambda:resolve(p.p,55,'minimize'))

def test_reported_points():
    from skydost.pointer import glide,Pointer
    p=Fixture()
    for _ in range(2):
        glide(p.read,p.move,(766,685),lambda:True,lambda:p.guard(55),'test',delay=lambda t:None)
        assert p.pos==(766,685)
    node=NS(Name='Notifications',IsEnabled=True,IsOffscreen=False,IsPassword=False,
            Element=NS(GetRuntimeId=lambda:[100]),ControlTypeName='ButtonControl',
            BoundingRectangle=NS(left=971,top=78,right=1011,bottom=118),GetParentControl=lambda:None)
    p.e=Element('Notifications','Button',rect=(971,78,1011,118),meta={'hwnd':55,'runtime':(1,)})
    p.uia_hit=lambda e:Pointer.uia_hit(p,e)
    with patch.dict('sys.modules',uiautomation=NS(ControlFromCursor=lambda:node)):
        assert p.run() and p.run() and p.pos==(991,98)
        node.Name='Options'
        rejected(p.run)
        assert p.events==[2,4,2,4]
