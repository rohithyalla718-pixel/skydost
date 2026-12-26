from skydost.person_flow import parse_request,enrich_rows,fuzzy_people,active
from skydost.screen import ScreenState,Element
from skydost.selftest import Rig
from skydost.lang import parse
from unittest.mock import Mock
for cmd,name in [('Gautam ani search chesi chat open chey.','Gautam'),('Sai Gowtham ni search chesi chat open chey','Sai Gowtham'),('రవి అని సెర్చ్ చేసి చాట్ తెరువు','రవి')]:
    assert parse_request(cmd).name==name
    assert parse(cmd)[0].args['name']==name
print("PASS clean names")
st=ScreenState(app="brave.exe",tab_url="https://web.whatsapp.com/",source="uia-cache")
st.elements=[Element('Search','Edit',value='Gautam',rect=(94,173,628,221)),Element('Chats','Text',rect=(96,301,140,320)),Element('Gautham Kumar!','Text',rect=(170,346,291,369)),Element('Contacts','Text',rect=(96,501,185,525))]
enrich_rows(st)
assert fuzzy_people(st,'Gautam')==[st.elements[2]],st.elements
assert not active(st)
print("PASS result and missing composer")
for brand in ('WhatsApp','LinkedIn'):
    st.window_title=brand
    st.elements=[Element('Write a message','Edit',rect=(620,800,950,850),meta={'kind':'composer'}),Element('Gautham Kumar!','Heading',rect=(660,140,825,169)),Element('Chats','Heading',rect=(94,142,205,170))]
    assert active(st)[0]=='Gautham Kumar!'
    assert parse_request('Hi ani send chey').text=='Hi'
    print('PASS',brand)
for voice in (False,True):
    r=Rig()
    f=r.fake
    f.video_playing=lambda v:v=='playerNext'
    f.fetch=Mock(side_effect=AssertionError('unexpected search'))
    ids=['old']
    def screen(*args):
        state=ScreenState(app="brave.exe",tab_url="https://www.youtube.com/watch?v="+ids[-1],source='uia-cache')
        state.tab_id='original'
        state.hwnd=123
        return state
    f.screen_state=screen
    def press(keys):
        assert keys==['shift','n']
        ids.append('playerNext')
        return True
    f.press_keys=press
    result,_,idle=r.say('Next song play chey.',voice)
    assert idle and result['outcome']=='done' and ids==['old','playerNext'],result
    f.fetch.assert_not_called()
    r.runner.shutdown()
    print('PASS live Next',voice)
from skydost.access import activate,matched
s=ScreenState(app='linkedin.exe',elements=[Element('0 notifications total','Text',rect=(10,50,80,80)),Element('2 new notifications Notifications','Hyperlink',rect=(300,50,390,90)),Element('Jobs, 0 new notifications','Hyperlink',rect=(180,50,250,90))])
assert matched(s,'notifications')==[s.elements[1]]
print('PASS navigation counts')
rig=Rig()
a=rig.asst
ctx=Mock()
loading=ScreenState(app='linkedin.exe')
a._click_verified=Mock(return_value=loading)
a._live=Mock(return_value=ScreenState(app='linkedin.exe',elements=[Element('Easy Apply','Button'),Element('Company','Button')]))
assert activate(a,ctx,s,Element('View jobs','Hyperlink')).outcome=='done'
a._click_verified.assert_called_once()
a._live=Mock(return_value=ScreenState(app='notepad.exe'))
assert activate(a,ctx,s,Element('View jobs','Hyperlink')).outcome=='failed'
rig.runner.shutdown()
print('PASS delayed jobs and switched window')
