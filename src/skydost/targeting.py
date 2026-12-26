"""Resolve explicit actions before broad conversational fallback."""
import re
from difflib import SequenceMatcher
from .screen import rank_links

def words(s):
    return " ".join(re.findall(r"[^\W_]+",s.casefold()))

def appname(s):
    return re.sub(r'\b(?:desktop|app|application|windows|ni|the)\b',' ',words(s)).strip().replace(' ','')

def similar(a,b):
    return SequenceMatcher(None,a,b).ratio()

def resolve_app(name,inventory):
    q=appname(name)
    if q=="zoomworkplace":q="zoom"
    if not q:return None
    scores=[]
    for label,path in inventory.items():
        k=appname(label)
        if k=="zoomworkplace":k="zoom"
        if not k or re.search(r'\b(?:remove|uninstall|update|setup|installer|repair)\b',words(label)):continue
        score=1 if q==k else .96 if k=='microsoft'+q else similar(q,k) if min(len(q),len(k))>=5 else 0
        if score>=.85:scores.append((score,label,path))
    scores.sort(reverse=True)
    if scores and (len(scores)==1 or scores[0][0]-scores[1][0]>.055):return scores[0][1:]
    return None

def command(text):
    q=words(text)
    q=re.sub(r'\b(?:mowa|mava|bro|correct ga|correctga|mouse tho|mouse thoti|please|ippudu|now)\b',' ',q)
    q=' '.join(q.split())
    m=re.fullmatch(r"go and search for (.+)",text.casefold().strip())
    if m:return 'search',dict(query=m.group(1).strip(),site=None)
    if re.fullmatch(r"go back (?:from|in) (?:whatsapp|linkedin|telegram|instagram|messenger|discord|slack|teams|gmail|chrome|brave|edge|youtube)",q):
        return 'tab',dict(action='back')
    m=re.fullmatch(r"\s*(?:click|open|select)\s+(?:on\s+)?(?:the\s+)?(1st|first|2nd|second|3rd|third)\s+chat\s+and\s+type\s+(.+?)\s*",text.casefold())
    if m:
        n={'1st':1,'first':1,'2nd':2,'second':2,'3rd':3,'third':3}[m[1]]
        return 'draft_message',dict(name='',n=n,text=m[2],site=None)
    q=re.sub(r'\bl+inked+i+n+\b','linkedin',q)
    q=re.sub(r'\b(?:crickbuzz|circkbuzz|crikbuzz|crickbuz)\b','cricbuzz',q)
    local=local_request(text,q)
    if local:return local
    if re.fullmatch(r'(?:open )?(?:youtube (?:in |on |lo )?chrome|chrome lo youtube)(?: open(?: chey| cheyi)?)?',q):
        return 'sequence',dict(steps=['open chrome','open youtube website'])
    from .catalog import SITES as _ALL_SITES
    _site_alt='|'.join(sorted(_ALL_SITES.keys(),key=len,reverse=True))
    _bs=re.fullmatch(rf'(?:open )?(chrome|brave|edge|firefox) lo ({_site_alt})(?: (?:website|web|site))?(?: open(?: chey| cheyi)?)?',q)
    if _bs:return 'sequence',dict(steps=['open '+_bs[1],'open '+_bs[2]+' website'])
    _bs2=re.fullmatch(rf'(?:open )?({_site_alt})(?: (?:website|web|site))? (?:in|on|lo) (chrome|brave|edge|firefox)(?: open(?: chey| cheyi)?)?',q)
    if _bs2:return 'sequence',dict(steps=['open '+_bs2[2],'open '+_bs2[1]+' website'])
    _sw=re.fullmatch(rf'open ({_site_alt}) website',q)
    if _sw:return 'open_site',dict(site=_sw[1])
    if q=='open youtube website':return 'open_site',dict(site='youtube')
    if re.fullmatch(r'(?:search for |show |show me |maps lo )?(?:nearby restaurants|restaurants near me|daggarlo restaurants)(?: search chey| chupi| chupinchu)?',q):
        return 'search',dict(query='nearby restaurants',maps=True)
    if re.fullmatch(r'(?:(?:vs code|vscode) lo )?(?:open (?:the )?)?(?:integrated )?terminal(?: open(?: chey| cheyi)?)?',q):
        return 'terminal',{}
    # Preserve symbols before punctuation cleanup. Only explicit window actions.
    original=text.casefold().strip()
    if not re.search(r"\b(?:what|why|how|explain|file|backup|data|session|type|write|message|send|search|tab|calculate|don't|dont|never|not|no|vaddu|cheyaku|cheyyaku)\b|వద్దు|చేయకు",original):
        cap=re.search(r'\b(minimi[sz]e|maximi[sz]e|restore|minimise|minimize|minimze|maximze)\b',q)
        action=None
        if re.fullmatch(r'(?:close|x|(?:close (?:this |the )?window)|(?:window close))(?: cheyy?i?)?',q):action='close'
        elif cap:action=cap[1].replace('ise','ize').replace('mze','mize')
        elif re.search(r'మినిమైజ్|మైనస్',original):action='minimize'
        elif 'మాక్సిమైజ్' in original:action='maximize'
        elif 'రీస్టోర్' in original:action='restore'
        elif original in ('-','−','–','—','_','minimize') or (re.search(r'(?<!\w)[_−–—-](?!\w)|\bminus\b',original) and re.search(r'click|symbol|top right|nokku|press|button',q)):action='minimize'
        elif re.search(r'\b(close|x) (?:symbol|button|icon)|\bclick (?:the )?close$|top right.*\b(?:x|close)\b',q):action='close'
        if action:return 'caption',dict(action=action)
    if re.fullmatch(r'(?:ponter|pointr|pointer|mouse) test(?: chey| cheyi)?',q):return 'pointer_probe',{}
    m=re.fullmatch(r'(brave|chrome|firefox|edge) (?:open chesi|terichi|open chesi taruvata) (.+)',q)
    if m:return 'sequence',dict(steps=['open '+m[1],m[2]])
    m=re.fullmatch(r'(.+?) (?:ane |ani )?chat (?:ni )?(?:select|open|click)(?: chey| cheyi)?',q)
    if m and m[1] not in ('first','1st','second','2nd','third','3rd'):return 'select_chat',dict(name=m[1].title())
    if re.fullmatch(r'close (?:it|this|this app|this window)|(?:idi|dinni|it) close(?: chey)?',q):return 'close_surface',{}
    m=re.fullmatch(r'(?:close (?:the )?(.+?)|(.+?) (?:ni )?close(?: chey| cheyi)?)',q)
    if m:
        name=m[1] or m[2]
        if name in ('linkedin','whatsapp','linkedin desktop','whatsapp desktop') or name.endswith(' desktop'):
            return 'close_surface',dict(name=appname(name))
    m=re.fullmatch(r'(?:open )?(.+?) desktop(?: open(?: chey)?)?',q)
    if m and m[1] not in ('show','go to','view','switch','minimize','my','the','this','clear','screenshot'):return 'open_any',dict(target=m[1],desktop=True)
    if q=='chrome':return 'open_app',dict(app='chrome')
    if re.fullmatch(r'(?:open )?linkedin(?: open(?: chey)?)?',q):return 'open_site',dict(site='linkedin')
    if re.fullmatch(r'(?:open )?(?:notifications?|my network|profile|search)(?: option)?(?: open(?: chey)?)?',q):
        t=re.sub(r'^open | option| open(?: chey)?$','',q)
        return 'click',dict(target=t,kind='control',ranked=True)
    if 'click' in q.split() and not re.search(r'\b(?:right|double|first|second|third|\d+(?:st|nd|rd|th)?|adi|that|tab|and|yes|avunu)\b',q):
        t=' '.join(x for x in q.split() if x not in {'click','the','option','options','meeda','mida','pai','paina','chey','cheyi','cheyyi','ni','link','button','on','please'})
        if t:return 'click',dict(target=t,kind='link' if 'link' in q.split() else 'control',ranked=True)
    return None

def control(elements,target,url='',link=False):
    q=words(target)
    if not q:return None
    links=rank_links(elements,url)
    if link:
        for e in links:
            if q in words(e.label()).split() or q in words(e.meta.get('href','')).split():return e
    scored=[]
    q={'wi fi':'wifi'}.get(q,q)
    for e in (links if link else elements):
        label=words(e.name)
        if not label or e.is_password or e.role in ('Window','Pane','Document'):continue
        label=re.sub(r'\bwi fi\b','wifi',label)
        if q=='search' and e.role in ('Edit','ComboBox') and label.startswith(('find a setting','find settings','search settings','search box')):label='search'
        if q=='wifi' and (e.role in ('CheckBox','ToggleButton','Switch') or 'toggle' in label):continue
        if q=='search' and ('option'  in label or 'conversation' in label or 'search' not in label.split()):continue
        if q=='profile' and ('edit profile' in label or 'profile views' in label):continue
        opts=[q]
        if q=='profile':opts+=['view profile','me','my profile']
        if q=='notifications':opts+=['notification']
        score=max(100 if label==k else 85 if label.startswith(k+' ') else 73 if (' '+k+' ') in (' '+label+' ') else 70 if len(k)>=5 and similar(label,k)>.86 else 0 for k in opts)
        if not score:continue
        if e.role in ('Link','Hyperlink','Button','TabItem'):score+=7
        if q=='search' and e.role in ('Edit','ComboBox'):score+=20
        if e.role=='Text':score-=12
        scored.append((score,e))
    scored.sort(key=lambda row:-row[0])
    if not scored or (len(scored)>1 and scored[0][0]==scored[1][0]):return None
    return scored[0][1]

def protected_tab(st):
    from urllib.parse import urlsplit
    url=(st.tab_url or '').casefold()
    host=urlsplit(url if '://' in url else 'https://'+url).hostname or ''
    return (host in ('web.whatsapp.com','mail.google.com','web.telegram.org','teams.microsoft.com','discord.com','chatgpt.com','messenger.com')
        or '/messaging' in url or re.search(r'\b(?:whatsapp|messaging|messenger|telegram|discord|chatgpt)\b',st.window_title,re.I) is not None)

def section_visible(state,label):
    from urllib.parse import urlsplit
    key='mynetwork' if 'my network' in words(label) else 'notifications'
    if key in urlsplit(state.tab_url).path.lower().strip('/').split('/'):return True
    if words(state.window_title).replace(' ','').startswith(key):return True
    for e in state.elements:
        name=words(e.name).replace(' ','')
        if name.startswith(key) and (e.meta.get('selected') or e.role=='Heading'):return True
        if key=='mynetwork' and name in ('managemynetwork','manageyournetwork','growyournetwork'):return True
        if key=='notifications' and name=='manageyournotifications':return True
    return False

def settings_window(app,title):
    return app.lower()=='systemsettings.exe' or (app.lower()=='applicationframehost.exe' and re.search(r'(^|[-–—] )settings($| [-–—])',title.strip(),re.I) is not None)

def local_request(text,q):
    if re.fullmatch(r'(?:open (?:the )?(?:windows|system|pc|laptop) settings|(?:windows|system|pc|laptop) settings(?: open(?: chey)?)?|సెట్టింగ్స్ ఓపెన్ చేయి)',q) or text.strip()=='విండోస్ సెట్టింగ్స్ ఓపెన్ చేయి':
        return 'open_app',dict(app='settings',force_desktop=True)
    if re.fullmatch(r'close (?:the )?(?:windows )?settings(?: app)?|(?:windows )?settings(?: ni)? close(?: chey| cheyi)?',q):
        return 'close_settings',{}
    if re.fullmatch(r'(?:open )?zoom(?: workplace)?(?: app)?(?: open(?: chey| cheyi)?)?',q):return 'open_app',dict(app='zoom')
    if re.fullmatch(r'(?:window |idi |settings )?(?:peddadi|peddadhi|pedda|full size)(?: ga)?(?: chey| cheyi| cheyyi)?',q) or text.strip()=='పెద్దది చేయి':return 'caption',dict(action='maximize')
    if re.fullmatch(r'(?:window |idi |settings )?(?:chinnadi|chinnadhi|chinna)(?: ga)?(?: chey| cheyi| cheyyi)?',q):return 'caption',dict(action='minimize')
    if re.fullmatch(r'(?:navigate to|go to|click|open|mouse click|click on)? ?(?:the )?(?:1st|first) (?:result )?link(?: meeda)?(?: mouse)?(?: click| open| navigate)?(?: chey| cheyi)?',q):
        return 'click',dict(n=1,kind='link')
    if re.fullmatch(r'(?:(?:go to|focus|click|navigate to|open|click on) )?(?:the )?(?:settings )?(?:search bar|search box|find a setting)(?: in settings)?(?: ki)?(?: vellu| click chey)?',q):
        return 'click',dict(target='search',kind='control',ranked=True)
    m=re.fullmatch(r'(?:(?:click on|click|open|navigate to|go to) )?(?:the )?(wi fi|wifi|proxy|update history|advan\w* options?|data usage|windows update|apps|accounts|pick date|home|network(?: and internet)?)(?: meeda)?(?: click| open)?(?: chey| cheyi)?',q)
    if m:
        t=m[1]
        if t.startswith('advan'):t='advanced options'
        return 'click',dict(target=t,kind='control',ranked=True)
    m_loki=re.fullmatch(r'(?:(.+?)\s+(?:loki|lo ki)\s+(?:vellu|velu|vellandi))',q)
    if not m_loki:
        m_loki=re.fullmatch(r'(.+?)\s+లోకి\s+(?:వెళ్ళు|వెళ్లు|వెళ్ళండి|వెళ్లండి)[.!?]*',text.strip().casefold())
    if m_loki:
        t=re.sub(r'\s+(?:option|page|section|folder)$','',m_loki[1].strip())
        t=re.sub(r'^wi[\s-]+fi$','wifi',t)
        if t and not re.search(r'\b(?:send|delete|password|otp|pay|bank)\b',t):
            return 'click',dict(target=t,kind='control',ranked=True)
    m=re.fullmatch(r'(?:navigate to|go to|click on) (?:the )?(.{2,65})',q)
    if m and q!='go to system option' and not re.search(r'\b(?:chrome|brave|youtube|linkedin|site|website|google|tab|link|send|delete|password)\b',m[1]):
        return 'click',dict(target=m[1],kind='control',ranked=True)
