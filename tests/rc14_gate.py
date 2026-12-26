"""Real runner and pointer logic, simulated UI and transcripts. No account actions."""
from pathlib import Path
import runpy
from unittest.mock import patch
from skydost.screen import Element,ScreenState
from skydost.pointer import center,glide
from skydost.selftest import Rig,FakePlatform
from skydost.person_flow import parse_request
Fixture=runpy.run_path(str(Path(__file__).with_name('test_rc8.py')))['Fixture']
CASES=[
('WhatsApp','web.whatsapp.com','Nikhil','hi','Search or start a new chat','Type a message'),
('LinkedIn','linkedin.com','Sai Gowtham Pullabhatla','Hi, are you free?','Search messages','Write a message…'),
('Telegram','','Ananya Rao','See you at 6:45!','Search','Message'),
('Instagram','instagram.com','Asha','Hello 👋','Search people','Message…'),
('Messenger','messenger.com','Divya R','Please call.','Search Messenger','Message input'),
('Discord','','Kiran','Game at 9?','Find a chat','Message @Kiran'),
('Slack','app.slack.com','Maya S','Build #42 is ready.','Search people','Message @Maya'),
('Teams','','Srinivas','Meeting at 10 AM','Search','Type a message'),
('Gmail','mail.google.com','Leela Das','Please review the file.','To','Message Body'),
('Signal','','Arjun','Hi  Arjun!','Search chats','Type a message'),
('OtherChat','','సాయి','ఎలా ఉన్నావు?','Search people','Chat message')]
class Surface(FakePlatform):
    def __init__(self,case):
        super().__init__()
        self.brand,self.host,self.name,self.body,self.search,self.composer=case
        self.hwnd=55
        self.tab='same'
        self.query=self.draft=self.focus=self.who=self.uid=''
        self.history=[]
        self.people=['test@example.invalid'] if self.brand=='Gmail' else ['']
        self.log=[]
        self.sent=0
        self.echo=True
        self.mail=self.brand=='Gmail'
        self.ready=not self.mail
        self.pointer=d=Fixture()
        d.p=self
        self._fg=lambda:self.hwnd
        self.activate=d.guard
        d.web_point=lambda e,h:center(e.rect)
        d.dom=lambda e,mode:d.read()==center(e.rect)
    def screen_state(self,with_elements=False):
        els=[]
        def add(name,role='Button',kind='',value='',identity=''):
            y=25+len(els)*40
            els.append(Element(name,role,value=value,rect=(100,y,320,y+32),source='cdp' if self.host else 'uia',
                meta=dict(kind=kind,identity=identity,hwnd=self.hwnd,focused=self.focus==name)))
        add('Address and search bar','Edit')
        add('Find in page','Edit')
        if not self.ready:add('Compose')
        if self.ready and not (self.mail and self.who):add(self.search,'ComboBox' if self.mail else 'Edit','to' if self.mail else '',self.query)
        if self.query and not self.who:
            add(self.name+' Kumar','ListItem','person')
            for uid in self.people:add(self.name,'Option' if self.mail else 'ListItem','person',identity=uid)
        if self.who:
            add(self.who,'Text' if self.mail else 'Heading','recipient' if self.mail else 'header',identity=self.uid)
            add(self.composer,'Edit','',self.draft)
            add('Send')
            for body in self.history:add(body,'Text','outgoing')
        st=ScreenState(app='chrome.exe' if self.host else self.brand+'.exe',browser='chrome' if self.host else '',
             window_title=self.brand,tab_url='https://'+self.host+'/chat' if self.host else '',elements=els if with_elements else [])
        st.hwnd=self.hwnd
        st.tab_id=self.tab
        return st
    def click_element(self,e,button='left'):
        d=self.pointer
        start=len(d.moves)
        count=len(d.events)
        assert d.route(e,button)
        assert len(d.moves)-start>=16 and d.events[count:]==[2,4] and d.read()==center(e.rect)
        self.log.append(('click',e.name))
        self.focus=e.name
        if e.name=='Compose':self.ready=True
        elif e.name==self.name:
            self.who=e.name
            self.uid=e.meta['identity']
            self.query=''
        elif e.name=='Send':
            assert e.meta['reviewed_send']
            self.sent+=1
            if self.echo:self.history.append(self.draft)
            self.draft=''
        return True
    def dom_type(self,e,text):
        assert self.focus==e.name
        self.log.append(('type',text))
        if self.focus==self.search:self.query=text
        elif self.focus==self.composer:self.draft=text
        else:raise AssertionError('Wrong field')
        return True
    def press_keys(self,keys):raise AssertionError(keys)
def check(r,q,voice=False,out='question'):
    result,_,ok=r.say(q,voice=voice)
    assert ok and result['outcome']==out and r.runner.status=='Ready',(q,result)
    return result['message']
def run(case,voice):
    f=Surface(case)
    r=Rig(fake=f)
    try:
        q=f'{f.name} ni search chesi ayaniki {f.body} message pettu'
        if not voice and f.brand!='WhatsApp':q=f'Search for {f.name} and send him {f.body}'
        msg=check(r,q,voice)
        assert f.sent==0 and f.draft==f.body and f.name in msg and f.body in msg,(case,msg,f.log)
        expected=[('click','Compose')] if f.mail else []
        expected+=[('click',f.search),('type',f.name),('click',f.name),('click',f.composer),('type',f.body)]
        assert f.log==expected,f.log
        check(r,'yes',voice,'done')
        assert f.sent==1 and f.history==[f.body] and f.log==expected+[('click','Send')]
        check(r,'yes',voice,'done')
        assert f.sent==1 and not f.keystrokes
        print('PASS',f.brand,'voice transcript' if voice else 'typed','exact draft, approval, one Send, outgoing evidence, Ready',flush=True)
    finally:r.runner.shutdown()
def failures():
    for mode in ('dupes','moved','draft','window','tab','recipient','no','uncertain','pronoun','current','unresolved','missing','telugu','negative'):
        f=Surface(CASES[0]);r=Rig(fake=f)
        try:
            if mode=='negative':
                check(r,'Nikhil ki hi message pampaku',out='done')
                assert not f.log
            elif mode=='telugu':
                msg=check(r,'Nikhil ని వెతికి అతనికి నమస్తే మెసేజ్ పెట్టు')
                assert f.draft=='నమస్తే',msg
            elif mode in ('dupes','moved'):
                f.people=['@alpha','@beta']
                msg=check(r,'Nikhil ki hi message pettu')
                assert '1.' in msg and '2.' in msg and not f.draft
                if mode=='moved':
                    f.people.reverse()
                    check(r,'2',out='failed')
                else:
                    msg=check(r,'2')
                    assert '@beta' in msg and f.uid=='@beta' and f.draft=='hi'
            elif mode in ('current','pronoun','unresolved'):
                if mode=='pronoun':check(r,'go to Nikhil',out='done')
                elif mode=='current':f.who=f.name
                msg=check(r,'current chat lo hi message pettu' if mode=='current' else 'send hi to him')
                if mode=='unresolved':assert not f.log
                else:assert f.name in msg and f.draft=='hi',(msg,f.log)
            elif mode=='missing':
                f.people=[]
                check(r,'search Nikhil',out='failed')
                assert not f.draft
            else:
                check(r,'send hi message to Nikhil')
                if mode=='window':f.hwnd=67
                if mode=='tab':f.tab='other'
                if mode=='recipient':f.who='Vishnu'
                if mode=='draft':f.draft='changed'
                if mode=='uncertain':f.echo=False
                if mode=='no':check(r,'no',out='done')
                else:check(r,'yes',out='failed')
                check(r,'yes',out='done')
            assert f.sent==(1 if mode=='uncertain' else 0),mode
            print('PASS',mode,flush=True)
        finally:r.runner.shutdown()
if __name__=='__main__':
    with patch('skydost.pointer.glide',lambda *args,**kw:glide(*args,delay=lambda _:None,**kw)):
        for case in CASES:
            for voice in [False,True]:run(case,voice)
        failures()
