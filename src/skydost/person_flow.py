"""One foreground conversation transaction. No network lookup or keyboard send."""
from dataclasses import dataclass
from urllib.parse import urlsplit
import difflib,re,time,unicodedata
from .runner import Result,DONE,FAILED,QUESTION
from .platform_base import PlatformError
from .messaging import is_messaging_surface,is_composer

def norm(x):
    return ' '.join(unicodedata.normalize('NFC',str(x or '')).replace('\u00a0',' ').casefold().split())
def norm_body(x):
    s=unicodedata.normalize('NFC',str(x or '')).replace('\u00a0',' ').replace('\r\n','\n').replace('\r','\n')
    return '\n'.join(line.rstrip() for line in s.split('\n')).strip()

REF={'him','her','them','he','she','himself','ayaniki','athaniki','ataniki','aayanaki','aayaniki','aameki','tanaki','vaadiki','vadiki','ఆయనకి','అతనికి','ఆమెకి'}
CURRENT={
    'current chat','this chat','the chat','current conversation','this conversation',
    'active chat','open chat','visible chat','live chat','on screen chat',
    'ee chat','ikkada','kanipistunna chat','kani pistunna chat','kanipisthunna chat',
    'open unna chat','open lo unna chat','ippudu unna chat','live lo unna chat',
    'screen meeda unna chat','screen meda unna chat','screen lo unna chat',
    'screen meeda kanipistunna chat','screen meeda kanipisthunna chat','screen pai unna chat',
    'ippudu screen meeda unna chat','ippudu open unna chat','ikkada unna chat',
    'ఈ చాట్','కనిపిస్తున్న చాట్','ఓపెన్ ఉన్న చాట్','ప్రస్తుతం ఉన్న చాట్',
    'స్క్రీన్ మీద ఉన్న చాట్','స్క్రీన్ మీద కనిపిస్తున్న చాట్','స్క్రీన్‌పై కనిపిస్తున్న చాట్','స్క్రీన్ పై ఉన్న చాట్',
    'ఇక్కడ ఉన్న చాట్','లైవ్ లో ఉన్న చాట్','ఇప్పుడు ఉన్న చాట్',
}
def is_current_chat_ref(s):
    n=norm(s).replace('\u200c','').replace('\u200d','')
    if n in CURRENT:return True
    return bool(re.fullmatch(
        r'(?i)(?:(?:ippudu|currently|live\s+lo|right\s+now|ఇప్పుడు|ప్రస్తుతం|లైవ్\s*లో)\s+)?'
        r'(?:(?:screen\s+(?:meeda|meda|pai|paina|lo)|on\s+screen|open(?:\s+lo)?|active|visible|current|this|the|ee|ఈ|స్క్రీన్\s*(?:మీద|పై)|స్క్రీన్‌పై|ఓపెన్)\s+)?'
        r'(?:(?:kanipisth?unna|kani\s+pistunna|unna|కనిపిస్తున్న|ఉన్న)\s+)?'
        r'(?:chat|conversation|చాట్|సంభాషణ)',
        n,
    ) and re.search(r'(?i)(?:screen|స్క్రీన్|kanipisth?unna|kani\s+pistunna|కనిపిస్తున్న|open|ఓపెన్|live|లైవ్|current|visible|active|this|ee|ఈ|ప్రస్తుతం)',n))
BAD={'','chat','none','null','undefined','person','recipient','name','message','messages','messaging','inbox','send','search','contacts','home','someone','him/her','unknown','no one','you','me','to','new chat','current','this','contact','user','app'}
def person(s):
    return norm(s) not in REF|CURRENT|BAD and not is_current_chat_ref(s) and bool(re.search(r'[^\W_]',s)) and len(s)<=110

@dataclass
class Request:
    name:str=''
    text:str=''
    mode:str='named'
    index:int=0
    wait_for_message:bool=False

def parse_request(raw):
    q=re.sub(r'^(?:(?:mowa|please|ippudu|now|bro|go and)\s+)+','',raw.strip(),flags=re.I)
    m=re.fullmatch
    def req(name,body='',search=False):
        name=name.strip().rstrip('.,?!')
        if body:
            name=re.sub(r'(?i)^(?:search(?: for)?|find)\s+','',name)
        if re.search(r'(?i)\b(?:chesi|cheyy?i?|search|pettu|pampu|send|type)\b',name):return Request(mode='invalid')
        mode='reference' if norm(name) in REF else 'current' if (norm(name) in CURRENT or is_current_chat_ref(name)) else 'named'
        if mode=='named' and not person(name):mode='invalid'
        body=body.strip()
        if len(body)>=2 and (body[0],body[-1]) in [('“','”'),('"','"')]:body=body[1:-1]
        return Request(name,body,mode)
    x=m(r'(.+?)\s+(?:ani|ni|అని|ని)\s+(?:search|సెర్చ్)\s+(?:chesi|చేసి)\s+(?:chat|profile|చాట్|ప్రొఫైల్)\s+(?:open chey+[iu]?|ఓపెన్ చెయ్|ఓపెన్ చేయి|తెరువు)[.!?]*',q,re.I)
    if x:return req(x[1])
    x=m(r'(.+?)\s+(?:ani|అని)\s+(?:message\s+)?(?:send chey+[iu]?|సెండ్ చెయ్)[.!?]*',q,re.I)
    if x and not re.search(r'(?i)\b(?:ki|ku|chat|lo|to|him|her|search)\b|కి |కు |చాట్',x[1]):return req('current chat',x[1])
    # RC32: live on-screen / current chat message (EN + Tenglish + Telugu), e.g.
    # 'screen meeda unna chat ki hi ani pettu' or 'స్క్రీన్ మీద కనిపిస్తున్న చాట్ కి ఏం చేస్తున్నావ్ అని మెసేజ్ పంపించు.'
    x=m(r'(.+?)\s+(?:ki|ku|lo|కి|కు|లో)\s+(.+?)(?:\s+(?:ani|అని))?(?:\s+(?:message|msg|sandesam|మెసేజ్|మెసేజి|సందేశం))?\s+(?:pampu|pampinchu|pampandi|pettu|send(?:\s+cheyy?i?)?|type(?:\s+cheyy?i?)?|పంపు|పంపించు|పంపండి|పెట్టు|సెండ్\s*(?:చెయ్|చేయి|చెయ్యి)|టైప్\s*(?:చెయ్|చేయి))(?:\s+(?:mowa|mava|bro|please|మావా|మావ|మోవా))?[.!?]*',q,re.I)
    if x and is_current_chat_ref(x[1]):
        return req('current chat',x[2])
    x=m(r'(.+?)\s+(?:(?:ani|అని|ni|ని)\s+)?(?:search|సెర్చ్)\s+(?:chesi|చేసి)\s+(?:chat|చాట్)\s+(?:open\s+chesi|ఓపెన్\s+చేసి)\s+(.+?)(?:\s+(?:ani|అని))?(?:\s+(?:message|msg|మెసేజ్|సందేశం))?\s+(?:pampu|pampinchu|pettu|send\s+cheyy?i?|పంపు|పంపించు|పెట్టు)(?:\s+(?:mowa|mava|bro|మావా|మావ|మోవా))?[.!?]*',q,re.I)
    if x:
        return req(x[1],x[2])
    x=m(r'(.+?)\s+(?:ane|అనే)?\s*(?:chat|చాట్)\s+(?:open\s+chesi|ఓపెన్\s+చేసి)\s+(.+?)(?:\s+(?:ani|అని))?(?:\s+(?:message|msg|మెసేజ్|సందేశం))?\s+(?:pampu|pampinchu|pettu|send\s+cheyy?i?|పంపు|పంపించు|పెట్టు)(?:\s+(?:mowa|mava|bro|మావా|మావ|మోవా))?[.!?]*',q,re.I)
    if x and not re.search(r'(?i)\b(?:first|second|third|\d+(?:st|nd|rd|th))\b',x[1]):
        return req(x[1],x[2])
    x=m(r'(.+?)\s+(?:ane|అనే)?\s*(?:chat|చాట్)(?:\s+(?:ni|ని))?\s+(?:open|ఓపెన్)(?:\s+(?:cheyy?i?|cheyy?u|చేయి|చెయ్యి|చెయ్యు|చెయ్))?(?:\s+(?:mowa|mava|bro|మావా|మావ|మోవా))?[.!?]*',q,re.I)
    if x and not re.search(r'(?i)\b(?:first|second|third|search|chesi|lo|\d+(?:st|nd|rd|th))\b|మొదటి',x[1]):
        r=req(x[1],''); r.wait_for_message=True; return r
    x=m(r'(.+?)\s+(?:ki|ku|కి|కు)\s+(?:message|msg|మెసేజ్|సందేశం)(?:\s+(?:cheyy?i?|pettu|చేయి|చెయ్|పెట్టు))?(?:\s+(?:mowa|mava|bro|మావా))?[.!?]*',q,re.I)
    if x and not re.search(r'(?i)\b(?:search|chesi|open)\b',x[1]):
        r=req(x[1],''); r.wait_for_message=True; return r
    x=m(r'(?:message|text)\s+([A-Za-z\u0c00-\u0c7f][A-Za-z0-9.\u0c00-\u0c7f \'-]{0,45})[.!?]*',q,re.I)
    if x and person(x[1]) and not re.search(r'(?i)\b(?:to|in|lo|ki|open|chey|box|option|search|app|pettu|pampu)\b',x[1]):
        r=req(x[1],''); r.wait_for_message=True; return r
    # Explicit text boundaries take priority over verbs within the payload.
    x=m(r'(?:send(?: a message)? to|message|text)\s+(.+?)(?:\s*:\s*|\s+(?:saying|that says)\s+|\s+(?=["“]))(.+)',q,re.I)
    if x:return req(x[1],x[2])
    x=m(r'(.+?)\s+(?:ki|ku|కి|కు)\s+(.+?)(?:\s+(?:ani|అని))?\s+(?:(?:message|msg|sandesam|మెసేజ్|సందేశం)\s+)?(?:pampu|pettu|pampinchu|pampandi|send cheyy?i?|పంపు|పంపించు|పంపండి|పెట్టు|సెండ్ చెయ్|సెండ్ చేయి)[.!?]*',q,re.I)
    if x and not re.search(r'(?i)\b(?:chat|search|chesi|lo|first|second|third)\b|చాట్|వెతికి',x[1]):return req(x[1],x[2])
    x=m(r'([\u0c00-\u0c7f]+?)[\u200c\u200d]?(?:కి|కు)\s+(.+?)(?:\s+అని)?(?:\s+(?:మెసేజ్|సందేశం))?\s+(?:పంపు|పంపించు|పంపండి|పెట్టు)[.!?]*',q)
    if x:return req(x[1],x[2])
    x=m(r'(.+?)\s+("[^"]+"|“[^”]+”)\s+(?:pampu|పంపు)[.!?]*',q,re.I)
    if x:return req(x[1],x[2])
    x=m(r'(.+?)\s+(?:(?:ni|nu|ని|ను)\s+)?(?:veth?uku|veth?akandi|వెతుకు|వెతకండి|(?:సెర్చ్|search) (?:చెయ్యి|చేయి|చెయ్|cheyy?i?))[.!?]*',q,re.I)
    if x:return req(re.sub(r'(?i)^search (?:for )?', '', x[1]))
    x=m(r'(.+?)\s+(?:చాట్|chat)\s*(?:లో|కి|కు|lo|ki|ku)\s+(.+?)(?:\s+(?:అని|ani))?\s+(?:(?:మెసేజ్|సందేశం|sandesam|sandesham|message|msg)\s+)?(?:పెట్టు|పంపు|పంపించు|పంపండి|సెండ్\s*(?:చెయ్|చేయి|చెయ్యి)|pettu|pampu|pampinchu|pampandi|send cheyy?i?)(?:\s+(?:mowa|mava|bro|please|మావా|మావ|మోవా))?[.!?]*',q,re.I)
    if x and not re.search(r'(?i)\b(?:first|second|third|\d+(?:st|nd|rd|th))\b',x[1]):
        return req('current chat' if (norm(x[1]) in ('ee','ఈ','current','this') or is_current_chat_ref(x[1]+' chat')) else x[1],x[2])
    x=m(r'(?:search(?: for)?|find)\s+(.+?)\s+(?:in|on)\s+(?:whatsapp|linkedin|telegram|signal|messenger|instagram|discord|slack|teams|gmail)',q,re.I)
    if x:return req(x[1])
    x=m(r'(?:(?:search(?: for)?|find)\s+)?(.+?)\s+(?:ane\s+)?chat\s+(?:(?:ni\s+)?open chesi\s+|lo\s+|ki\s+)?(.+)',q,re.I)
    if x and not re.search(r'(?i)\b(?:send|type|click|select|open|first|second|third|\d+(?:st|nd|rd|th))\b',x[1]) and not re.match(r'(?i)^(?:ni |open\b|select\b|click\b|close\b|and\b)',x[2]):
        who=x[1]+' chat' if norm(x[1]+' chat') in CURRENT else x[1]
        body=re.sub(r'(?i)\s+(?:ani\s+)?(?:(?:msg|message)\s+)?(?:pettu|pampu|send cheyy?i?|type cheyy?i?|cheyy?i?)[.!?]*$','',x[2])
        body=re.sub(r'(?i)^(?:send|type|write|message) ','',body)
        return req(who,body)
    x=m(r'search(?: for)? (.+?) (?:ni |ani )?(?:search )?(?:cheyy?i?|cheyy?|chesi)(?: (?:ayaniki |him |her )?(.+?) (?:message |msg )?(?:pettu|pampu|send cheyy?i?))?[.!?]*',q,re.I)
    if x:return req(x[1],x[2] or '')
    explicit=m(r'(?:send|write)\s+["“](.+)["”]\s+(?:message\s+)?to\s+(.+)',q,re.I)
    if explicit:return req(explicit[2],explicit[1])
    ending=r'(?:\s+(?:ani|అని))?\s+(?:message|msg|sandesam|sandesham|మెసేజ్|మెసేజి|సందేశం)\s+(?:pettu|petti|pampu|pampinchu|send chey(?:i)?|chey(?:i)?|పెట్టు|పంపు)[.!?]*'
    refs=r'(?:ayaniki|aayaniki|aayanaki|ataniki|athaniki|tanaki|aameki|vaadiki|vadiki|him|her|them|ఆయనకి|అతనికి|ఆమెకి)'
    x=m(r'(.+?)\s+(?:(?:ni|nu|ని|ను)\s+)?(?:(?:search|సెర్చ్) (?:chesi|చేసి)|veth?iki|వెతికి)[, ]+(?:'+refs+r'\s+)?(.+?)'+ending,q,re.I)
    if x:return req(*x.groups())
    x=m(r'(?:search(?: for)?|find|go to)\s+(.+?)(?:,? and |, | then )(?:send (?:him |her |them )?|message (?:him |her |them )?)(.+)',q,re.I)
    if x:return req(*x.groups())
    x=m(r'(.+?)\s+(?:(?:ni|nu|ని|ను)\s+)?(?:(?:search|సెర్చ్) (?:chesi|చేసి)|veth?iki|వెతికి)\s+(?:'+refs+r'\s+)?(?:send|message)\s+(.+)',q,re.I)
    if x:return req(*x.groups())
    x=m(r'(.+?)\s+(?:ki|ku|కి|కు|lo)\s+(.+?)'+ending,q,re.I)
    if x:return req(*x.groups())
    x=m(refs+r'\s+(.+?)'+ending,q,re.I)
    if x:return req('him',x[1])
    x=m(r'(.+?)\s+(?:(?:ni|nu|ని|ను)\s+)?(?:(?:search|సెర్చ్) (?:chesi|చేసి)|veth?iki|వెతికి)\s+(?:'+refs+r'\s+)?(.+?)(?:\s+(?:ani|అని))?\s+(?:pampu|పంపు|send cheyy?i?)[.!?]*',q,re.I)
    if x:return req(*x.groups())
    x=m(r'(.+?)\s+(?:ki|ku|కి|కు)\s+(.+?)(?:\s+(?:ani|అని))?\s+(?:pampu|పంపు|send cheyy?i?)[.!?]*',q,re.I)
    if x:return req(*x.groups())
    x=m(r'(?:send|message)\s+('+refs+r'|(?:the |this |current )chat)\s+(.+)',q,re.I)
    if x:return req(*x.groups())
    x=m(r'(?:send (?:a )?message to|message)\s+(.+?)\s*(?::| saying | that says )\s*(.+)',q,re.I)
    if x:return req(*x.groups())
    x=m(r'(?:send|write)\s+(.+)\s+(?:message|msg)\s+to\s+(.+)',q,re.I)
    if x and not re.search(r'\b\d+(?:st|nd|rd|th) chat\b',x[2],re.I):return req(x[2],x[1])
    x=m(r'(?:send|write)\s+(.+?)(?:\s+(?:message|msg))?\s+(?:to|in)\s+(.+)',q,re.I)
    if x:
        if re.search(r'\b\d+(?:st|nd|rd|th) chat\b',x[2],re.I):return None
        return req(x[2],x[1])
    x=m(r'(.+?)'+ending,q,re.I)
    if x:
        if re.search(r'\b(?:search|chesi|ki|ku|ni)\b',x[1],re.I):return Request(mode='invalid')
        return req('current chat',x[1])
    x=m(r'(?:search(?: for)?|go to|find person)\s+(.+)|(.+?)\s+(?:(?:ni|nu|ని|ను)\s+)?(?:search chey(?:i)?|search cheyyi|వెతుకు)',q,re.I)
    if x:return req(x[1] or x[2])
    x=m(r'(.+?)\s+(\S+)\s+(?:pampu|పంపు)[.!?]*',q,re.I)
    if x:return req(x[1],x[2])
    return None

def surface(st):
    return (getattr(st,'hwnd',0),st.app,st.chrome_profile,getattr(st,'tab_id',''),urlsplit(st.tab_url).netloc.lower())
def detail(e):
    return str(e.meta.get('identity') or e.meta.get('email') or '').strip()
def label(e):
    return (e.meta.get('person') or e.name or '').strip()
def tag(e):
    return e.meta.get('kind','')
def contact_key(s):
    # Only trim decorative symbols at the edges. Keep digits, punctuation,
    # combining marks, internal whitespace and identifiers meaningful.
    s=norm(s)
    def decor(c):
        return c.isspace() or unicodedata.category(c) in ('So','Sk') or c in '\ufe0f\u200d'
    return s.strip(''.join({c for c in s if decor(c)}) or ' ')
def _dedup_rows(items):
    """Collapse nested/duplicate DOM nodes representing the same visual chat row."""
    out=[]
    for e in items:
        nl=norm(label(e)); nid=norm(detail(e)); er=tuple(e.rect) if len(e.rect)==4 else ()
        dup=False
        for x in out:
            if norm(label(x))!=nl or norm(detail(x))!=nid: continue
            xr=tuple(x.rect) if len(x.rect)==4 else ()
            if er and xr:
                # Only collapse if the two rects overlap or sit within 16px (same physical row)
                close_pos=abs(er[0]-xr[0])<=28 and abs(er[1]-xr[1])<=16
                overlap=not (er[2]<=xr[0] or xr[2]<=er[0] or er[3]<=xr[1] or xr[3]<=er[1])
                if close_pos or overlap:
                    dup=True; break
        if not dup:
            out.append(e)
    return out
def _phonetic_key(s):
    s=contact_key(s) or norm(s)
    s=re.sub(r'[^a-z0-9\u0c00-\u0c7f ]+','',s)
    for a,b in [('au','o'),('ou','o'),('ow','o'),('ee','i'),('ea','i'),('ii','i'),('oo','u'),('uu','u'),('aa','a'),
                ('bh','b'),('dh','d'),('gh','g'),('kh','k'),('ph','f'),('th','t'),('jh','j'),('sh','s'),('zh','s'),('ch','c'),
                ('w','v'),('z','s'),('q','k')]:
        s=s.replace(a,b)
    s=re.sub(r'([a-z])\1+',r'\1',s)
    return ' '.join(s.split())
def _spelling_variants(name):
    """Generate up to 3 common Indian/Telugu-English spelling variants for WhatsApp search fallback."""
    base=name.strip()
    low=base.lower()
    cands=[]
    rules=[
        ('aut',('owth','outh','owt')),('outh',('owth','aut','out')),('owth',('outh','aut','owt')),
        ('au',('ow','ou')),('ou',('au','ow')),('ow',('au','ou')),
        ('sh',('s',)),('th',('t',)),('bh',('b',)),('dh',('d',)),
        ('o',('u',)),('u',('o',)),
    ]
    for src,dsts in rules:
        if src in low:
            for dst in dsts:
                v=re.sub(src,dst,low,count=1)
                if v!=low and v not in cands: cands.append(v)
    collapsed=re.sub(r'([a-z])\1+',r'\1',low)
    if collapsed!=low and collapsed not in cands:
        cands.insert(0,collapsed)
    return [c.title() if base[:1].isupper() else c for c in cands[:3]]
def clickable_people(st,name):
    key=contact_key(name)
    if not key:return []
    hits=[e for e in st.elements if row(e) and not e.meta.get('disabled') and
            (norm(label(e))==norm(name) or (key==norm(name) and contact_key(label(e))==key))]
    return _dedup_rows(hits)
def prefix_people(st,name):
    key=norm(name)
    if not key or len(key)<2:return []
    pat=re.compile(r'(?<![\w])'+re.escape(key)+r'(?![\w])')
    hits=[e for e in st.elements if row(e) and not e.meta.get('disabled') and tag(e) in ('chat','person','contact','option')
            and not e.meta.get('nav') and label(e) and pat.search(norm(label(e)))]
    return _dedup_rows(hits)
def fuzzy_people(st,name):
    """Phonetic + fuzzy match for user spelling variations (e.g. Gautam<->Gowtham, Toshara<->Tushara, Keeran<->Kiran)."""
    pk=_phonetic_key(name)
    if not pk or len(pk)<2:return []
    q_toks=pk.split()
    scored=[]
    for e in st.elements:
        if not (row(e) and not e.meta.get('disabled') and tag(e) in ('chat','person','contact','option') and not e.meta.get('nav')): continue
        lbl=label(e)
        if not lbl: continue
        cp=_phonetic_key(lbl)
        if not cp: continue
        # Exact phonetic match (e.g. Gautam == Gowtham == Goutham, Abhiram Thanna == Abhiram Tanna)
        if cp==pk:
            scored.append((1.0,e)); continue
        c_toks=cp.split()
        # Single-word query matching a word inside contact name (e.g. 'Gautam' -> 'Sai Gowtham' or 'Toshara' -> 'Tushara')
        best=difflib.SequenceMatcher(None,pk,cp).ratio()
        if len(q_toks)==1:
            for ct in c_toks:
                if ct==pk: best=max(best,0.96)
                elif len(ct)>=3 and len(pk)>=3: best=max(best,difflib.SequenceMatcher(None,pk,ct).ratio())
        elif all(any(difflib.SequenceMatcher(None,qt,ct).ratio()>=0.78 for ct in c_toks) for qt in q_toks):
            best=max(best,0.88)
        if best>=0.74:
            scored.append((best,e))
    scored.sort(key=lambda x:(-x[0],x[1].rect[1] if len(x[1].rect)==4 else 0))
    if not scored: return []
    top_score=scored[0][0]
    if top_score>=0.95:
        return _dedup_rows([e for sc,e in scored if sc>=0.85])
    return _dedup_rows([e for sc,e in scored if sc>=max(0.74,top_score-0.08)])[:6]
def row(e):
    return not e.is_password and not e.meta.get('nav') and (tag(e) in ('chat','person','contact','option') or e.role.lower() in ('listitem','option','treeitem','dataitem','link','hyperlink','button'))
def desc(e):
    return norm(' '.join(str(v or '') for v in (e.name,e.meta.get('aria'),e.meta.get('placeholder'))))
def editable(e):
    return e.role.lower() in ('edit','textbox','combobox','textarea','searchbox') and not e.is_password and not e.meta.get('disabled')
def searchbox(e):
    s=desc(e)
    return editable(e) and not re.search(r'address|url bar|find in|ctrl\+f|search mail|search the web|omnibox|within this',s) and (tag(e)=='search' or re.search(r'\bsearch\b|find (?:people|a chat)|start a chat|quick switcher',s))
def composer(e):
    return editable(e) and not re.search('search|address|subject|recipient|find in',desc(e)) and (tag(e)=='composer' or is_composer(e) or re.match(r'^(?:message(?: @| #|$)|type (?:your |a )?message|write to |message body|message…|message\.\.\.)',desc(e)))
def only(xs):
    xs=list(xs)
    return xs[0] if len(xs)==1 else None
def inbox_control(st):
    controls=[e for e in st.elements if e.role.lower() in ('button','link','hyperlink','tabitem') and not e.meta.get('disabled')
              and re.fullmatch(r'(?:messaging|messages)(?:[, (]+\d+ *(?:new |unread )?(?:messages?)?\)?)?',norm(e.name))]
    if len(controls)>1 and all(len(e.rect)==4 for e in controls):
        controls.sort(key=lambda e:e.rect[1])
        if controls[0].rect[3]<controls[1].rect[1]:return controls[0]
    return only(controls)
def inbox_visible(st):
    return any((searchbox(e) and re.search(r'search (?:in )?(?:messages|conversations|chats)',desc(e)))
               or tag(e)=='chat' or (norm(e.name) in ('messaging','messages') and e.meta.get('selected'))
               or norm(e.name) in ('new message','compose a new message','compose message') for e in st.elements)
AI_HOSTS = ('chatgpt.com','chat.openai.com','claude.ai','gemini.google.com','perplexity.ai','chat.deepseek.com','deepseek.com','copilot.microsoft.com','grok.com','aistudio.google.com')
AI_APPS = ('chatgpt.exe','claude.exe','copilot.exe','perplexity.exe','muse.exe')
AI_NAMES = {'chatgpt.com':'ChatGPT','chat.openai.com':'ChatGPT','claude.ai':'Claude','gemini.google.com':'Gemini','perplexity.ai':'Perplexity','chat.deepseek.com':'DeepSeek','deepseek.com':'DeepSeek','copilot.microsoft.com':'Copilot','grok.com':'Grok','aistudio.google.com':'Google AI Studio'}
def ai_name(st):
    host=(urlsplit(st.tab_url or '').hostname or '').removeprefix('www.').lower()
    if host in AI_NAMES: return AI_NAMES[host]
    for h,nm in AI_NAMES.items():
        if host.endswith('.'+h): return nm
    app=(st.app or '').lower()
    if app in AI_APPS: return app.replace('.exe','').title()
    if 'muse' in (getattr(st,'window_title','') or '').lower() and 'brave' not in app and 'chrome' not in app:
        return 'Muse'
    return ''
def gpt(st):
    return bool(ai_name(st))
def enrich_rows(st):
    """Recover accessible contact titles within the visible Chats list."""
    if st.source not in ('uia','uia-cache') or not is_messaging_surface(st):return
    fields=[e for e in st.elements if searchbox(e) and len(e.rect)==4]
    if len(fields)>1:fields=[x for x in fields if re.search('messages|conversation|chats',desc(x))]
    if len(fields)!=1:return
    l,t,r,b=fields[0].rect
    section=False
    bottom=b
    for e in sorted((x for x in st.elements if len(x.rect)==4 and l-24<=x.rect[0]<r and x.rect[1]>=b),key=lambda x:x.rect[1]):
        n=norm(e.name)
        if n in ('chats','conversations','contacts','messages','groups in common','in a group with you'):
            section=n in ('chats','conversations')
            bottom=e.rect[3]
            continue
        if not section or e.rect[1]<bottom or e.is_password:continue
        if e.role.lower() in ('listitem','dataitem','row') and e.name:
            e.meta.setdefault('person',e.name.splitlines()[0].strip())
            e.meta['kind']='chat'
            bottom=e.rect[3]
        elif e.role=='Text' and person(e.name) and not tag(e) and e.rect[2]<=r and not re.search(r'://|[0-9]:[0-9]|^yesterday$',n):
            e.meta.update(kind='chat',person=e.name)
            bottom=e.rect[3]+max(16,e.rect[3]-e.rect[1])

def active(st,mail=False):
    if gpt(st) and box(st):return (ai_name(st) or 'ChatGPT','')
    if mail:
        heads=[e for e in st.elements if tag(e)=='recipient']
        if any(e.value.strip() for e in st.elements if editable(e) and norm(e.name) in ('to','cc','bcc')):return None
    else:
        heads=[e for e in st.elements if tag(e)=='header']
        if not heads:
            heads=[e for e in st.elements if e.role.lower()=='heading' and person(label(e))]
            editor=box(st)
            if editor and len(editor.rect)==4:
                left,top,right,_=editor.rect
                aligned=[e for e in heads if len(e.rect)==4 and left-60<=e.rect[0]<right and e.rect[3]<top]
                if aligned:heads=aligned
    head=only(heads)
    if head and person(label(head)):return (label(head),detail(head))
    if not mail and not heads and st.source in ('uia','uia-cache') and box(st):
        selected=[x for x in st.elements if tag(x)=='chat' and x.meta.get('selected')]
        editor=box(st)
        if len(selected)==1 and len(editor.rect)==4:
            left,top,right,_=editor.rect
            matches=[x for x in st.elements if x.role in ('Text','Button','Heading') and len(x.rect)==4 and left-50<=x.rect[0]<right and x.rect[3]<top and contact_key(label(x))==contact_key(label(selected[0])) and x is not selected[0]]
            if len(matches)==1 and person(label(matches[0])):return (label(matches[0]),detail(selected[0]))
    if not mail and not heads and ('whatsapp' in (st.tab_url or '').lower() or 'whatsapp' in (st.window_title or '').lower()):
        c_el=box(st)
        if c_el:
            _skip=re.compile(r'^(?:whatsapp|all|unread|favorites|groups|archived|chats|contacts|groups in common|last seen|online|typing|recording|search|type a message|profile details|call|voice call|video call|menu|attach|new chat|see more chat history|get whatsapp|yesterday|today|\d+[:.]\d+|\+?\d[\d\s()-]{6,})$',re.I)
            top_cands=[e for e in st.elements if e.role.lower() in ('heading','text','button') and len(e.rect)==4 and 0<=e.rect[1]<=135 and e.rect[0]>=320 and label(e) and len(label(e))<=60 and not _skip.match(label(e)) and not re.search(r'\b(?:also in this group|view once|last seen|online)\b',label(e),re.I)]
            top_cands.sort(key=lambda e:(0 if e.role.lower()=='heading' else 1,e.rect[1],e.rect[0]))
            if len(top_cands)==1 and person(label(top_cands[0])):
                return (label(top_cands[0]),'')
            if top_cands and top_cands[0].role.lower()=='heading' and person(label(top_cands[0])):
                return (label(top_cands[0]),'')
def box(st):
    cands=[e for e in st.elements if composer(e)]
    if len(cands)<=1: return cands[0] if cands else None
    pref=[e for e in cands if tag(e)=='composer']
    if len(pref)==1: return pref[0]
    tbox=[e for e in cands if e.role.lower() in ('textbox','edit')]
    return only(tbox) or only(pref)
def receipt(st,body):
    nb=norm_body(body)
    return sum(tag(e)=='outgoing' and norm_body(e.name)==nb for e in st.elements)
def same(a,b):
    return a and b and norm(a[0])==norm(b[0]) and norm(a[1])==norm(b[1])
def fail(msg):
    raise PlatformError(msg)

class Flow:
    def __init__(self,a,c,st):
        enrich_rows(st)
        self.a,self.c,self.st=a,c,st
        self.lock=surface(st)
        self.mail=urlsplit(st.tab_url).hostname=='mail.google.com' or 'gmail' in norm(st.app) or any(tag(e)=='recipient' for e in st.elements)
    def read(self):
        self.st=self.a._live(self.c)
        enrich_rows(self.st)
        if surface(self.st)!=self.lock:fail("The app, account or tab changed. I stopped.")
        return self.st
    def wait(self,fn,delays=(.06,.14,.26,.45,.70)):
        for t in delays:
            self.c.sleep(t)
            value=fn(self.read())
            if value:return value
    def click(self,e):
        if not e:fail("I could not verify a unique control in this window.")
        self.a._click_el(self.c,e,5)
    def put(self,e,text,step):
        draft=step=='type_exact_draft'
        if not editable(e) or (draft and e.value):fail("The field is not empty. Nothing typed.")
        old=active(self.st,self.mail)
        self.click(e)
        current=self.read()
        if draft and not same(active(current,self.mail),old):
            fail("The recipient changed during focus. Nothing typed.")
        e=box(current) if draft else self.field(current)
        if not e or (draft and e.value) or e.meta.get('unreadable'):
            fail("The field changed or contains an existing draft. Nothing typed.")
        if not draft and e.value and not self.mail and hasattr(self.a.p,'replace_person_query'):
            if not self.c.step('replace_search_query',lambda:self.a.p.replace_person_query(e,text),6):
                fail("The search field changed. No recipient was selected.")
            return
        if not self.c.step(step,lambda:self.a.p.dom_type(e,text),6):fail("Typing was not verified. I stopped.")
    def field(self,st):
        if self.mail:return only(e for e in st.elements if editable(e) and (tag(e)=='to' or norm(e.name) in ('to','recipients','to recipients')))
        tagged=[e for e in st.elements if editable(e) and tag(e)=='search']
        fields=tagged if tagged else [e for e in st.elements if searchbox(e)]
        if len(fields)>1:
            scoped=[e for e in fields if re.search('people|contact|chats|conversation|messages',desc(e))]
            if scoped: fields=scoped
        if len(fields)>1:
            # Drop outer wrapper elements that strictly contain another matching input
            inner=[]
            for e in fields:
                if len(e.rect)==4 and any(o is not e and len(o.rect)==4 and o.rect[0]>=e.rect[0] and o.rect[1]>=e.rect[1] and o.rect[2]<=e.rect[2] and o.rect[3]<=e.rect[3] for o in fields):
                    continue
                inner.append(e)
            if inner: fields=inner
        if len(fields)>1 and 'whatsapp' in (st.tab_url or '').lower():
            side=[e for e in fields if len(e.rect)==4 and e.rect[0]<600]
            if len(side)==1: return side[0]
        return only(fields)
    def open_search(self,name,allow_prefix=False,allow_fuzzy=True):
        if getattr(self.st, 'source', '') == 'private-blind':
            fail('Blind Messenger Mode is ON, so I am not reading or clicking inside this chat app. Turn it OFF in Settings -> PRIVACY & SECURITY SHIELD to search, click, or message (Strict Privacy Shield will still hide chats from logs and cloud AI).')
        from .privacy import is_private_contact
        if is_private_contact(name, getattr(self.a, 'prefs', None)):
            fail('This contact is locked in Private Contacts. Open it manually.')
        nav=inbox_control(self.st)
        field=self.field(self.st)
        clear_btn = None if self.mail else only(e for e in self.st.elements if tag(e)=='clear_search' and not e.meta.get('disabled'))
        if not field and clear_btn:
            self.click(clear_btn)
            self.c.sleep(0.15)
            self.read()
            field=self.field(self.st)
            clear_btn=None
        if not self.mail and nav and not any(tag(e)=='chat' for e in self.st.elements) and (not field or norm(field.name)=='search'):
            self.click(nav)
            field=self.wait(lambda st:self.field(st) if inbox_visible(st) else None)
        if not field:
            labels=('compose','compose mail','new message') if self.mail else ('search','search people','search chats','new chat','search messages','start a conversation')
            btns=[e for e in self.st.elements if norm(e.name) in labels and e.role.lower() in ('button','link','hyperlink') and not e.meta.get('disabled')]
            btn=only(btns)
            if not btn and not self.mail and btns:
                pref=[e for e in btns if norm(e.name) in ('new chat','search chats','search people','start a conversation')]
                btn=only(pref) or (sorted(btns,key=lambda e:(e.rect[0] if len(e.rect)==4 else 9999))[0] if 'whatsapp' in (self.st.tab_url or '').lower() else None)
            where=(self.st.tab_url+' '+self.st.app+' '+self.st.window_title).lower()
            if not btn and not self.mail and is_messaging_surface(self.st):
                if 'web.whatsapp' in where:keys=['ctrl','alt','/']
                elif 'discord' in where or 'slack' in where:keys=['ctrl','k']
                else:keys=['ctrl','f']
                self.c.step('chat_search_shortcut',lambda:self.a.p.press_keys(keys),4)
            else:
                self.click(btn)
            field=self.wait(self.field)
        if not field:fail("I could not identify the in-app person search field.")
        if self.mail and any(tag(e)=='recipient' for e in self.st.elements):fail("This draft already has a recipient. Please start a new draft.")

        def _type_query(q):
            f_now=self.field(self.st) or field
            cb = None if self.mail else only(e for e in self.st.elements if tag(e)=='clear_search' and not e.meta.get('disabled'))
            if not self.mail and (f_now.value or cb):
                if cb:
                    self.click(cb)
                    self.c.sleep(0.14)
                    self.read()
                    f_now=self.field(self.st) or f_now
                if f_now.value and hasattr(self.a.p,'replace_person_query'):
                    self.click(f_now)
                    self.c.sleep(0.05)
                    f_now=self.field(self.read()) or f_now
                    if not self.c.step('replace_search_query',lambda:self.a.p.replace_person_query(f_now,q),6):
                        fail('The search field changed. No recipient was selected.')
                else:
                    self.put(f_now,q,'type_person_search')
            else:
                self.put(f_now,q,'type_person_search')
        def _match_for(st, q):
            f=self.field(st)
            if not f or (norm(f.value)!=norm(q) and not (f.meta.get('unreadable') and f.meta.get('focused') and not f.value)):return
            exact=self.rows(q) or self.rows(name)
            if exact:return exact
            if allow_prefix:
                pref=prefix_people(st,q) or prefix_people(st,name)
                if pref:return pref
            if allow_fuzzy:
                fz=fuzzy_people(st,name)
                if fz:return fz
        if field.value and norm(field.value)==norm(name):
            now_r=_match_for(self.st,name)
            if now_r:return now_r
        else:
            _type_query(name)
        rows=self.wait(lambda st:_match_for(st,name))
        if not rows:
            # Try current visible list (exact/prefix/fuzzy) before variant search
            if allow_prefix:
                cand=prefix_people(self.st,name)
                if cand:return cand
            if allow_fuzzy:
                cand=fuzzy_people(self.st,name)
                if cand:return cand
                # Try up to 2 common spelling variants ONLY when exact spelling returned 0 results
                if not self.mail and self.st.source=='cdp' and 'whatsapp' in self.st.tab_url.lower():
                    for var in _spelling_variants(name):
                        _type_query(var)
                        rows=self.wait(lambda st:_match_for(st,var),delays=(.14,.26,.42))
                        if rows:
                            self.c.sleep(.16)
                            return _match_for(self.read(),var) or []

            fail(f"I could not find the exact name '{name}' in this app's results.")
        self.c.sleep(.18)
        return _match_for(self.read(),name) or []
    def rows(self,name):
        return clickable_people(self.st,name)
    def select(self,req,rows,choice=None):
        if not rows:fail("No exact person was visible. Please check the name.")
        if len(rows)>1 and choice is None:
            from .access import emit
            emit(self.c,rows)
            options=[(label(e),detail(e)) for e in rows]
            bounds=[tuple(e.rect) for e in rows]
            self.a.s.person_pending=dict(kind='pick',lock=self.lock,url=self.st.tab_url,req=req,options=options,bounds=bounds,at=time.monotonic())
            return Result(QUESTION,'Which person? '+' · '.join(f'{i}. {n} ({d or "no identifier shown"})' for i,(n,d) in enumerate(options,1)))
        target=rows[choice or 0]
        name,identity=label(target),detail(target)
        from .privacy import is_private_contact
        if is_private_contact(name, getattr(self.a, 'prefs', None)):
            fail('This contact is locked in Private Contacts. Open it manually.')
        if not person(name):fail("Please specify a real recipient.")
        same_name_count=sum(norm(label(e))==norm(name) for e in rows)
        # If user explicitly picked a numbered item solely to open a chat (no message draft),
        # honor their explicit selection; keep strict identity check for message drafting.
        if req.text and same_name_count>1 and (not identity or sum(norm(detail(e))==norm(identity) for e in rows)!=1):
            fail("These people cannot be distinguished reliably. Open the intended chat manually.")
        previous=active(self.st,self.mail)
        if previous and not same(previous,(name,identity)):self.a.s.last_person=None
        self.click(target)
        def opened(st):
            who=active(st,self.mail)
            if not who or not box(st): return None
            name_ok=norm(who[0])==norm(name) or (bool(contact_key(name)) and contact_key(who[0])==contact_key(name))
            id_ok=(not identity) or (norm(who[1])==norm(identity))
            return who if name_ok and id_ok else None
        who=self.wait(opened)
        if not who:fail("The conversation header or recipient and composer could not be verified. Nothing drafted.")
        return self.draft(req,who)
    def start(self,req):
        if getattr(self.st, 'source', '') == 'private-blind':
            return Result(QUESTION, 'Blind Messenger Mode is ON, so I am not reading or clicking inside this chat app. Turn it OFF in Settings -> PRIVACY & SECURITY SHIELD to search, click, or message (Strict Privacy Shield will still hide chats from logs and cloud AI).')
        if req.mode=='named' and req.text and not req.index and not self.mail:
            last=getattr(self.a.s,'last_person',None)
            who=active(self.st)
            if (last and who and last[0]==self.lock and same(who,last[1]) and self.st.tab_url==last[2]
                    and time.monotonic()-last[3]<300 and norm(who[0])==norm(req.name)
                    and box(self.st) and len(self.rows(req.name))<2):
                return self.draft(req,who)
        if req.mode=='invalid':return Result(QUESTION,"Which person and exact message should I use?")
        if not req.index and req.mode in ('current','reference'):
            who=active(self.st,self.mail)
            if not who or not box(self.st):
                if 'whatsapp' in (self.st.tab_url or '').lower() or 'whatsapp' in (self.st.window_title or '').lower():
                    return Result(QUESTION,"I see WhatsApp open, but could not verify the active chat header/message box. Click the chat once or say the contact name.")
                return Result(QUESTION,"Who should receive the message?")
            if req.mode=='reference':
                last=getattr(self.a.s,'last_person',None)
                if not last or last[0]!=self.lock or not same(who,last[1]) or self.st.tab_url!=last[2] or time.monotonic()-last[3]>300:
                    return Result(QUESTION,"Which person do you mean?")
            return self.draft(req,who)
        if req.index:
            rows=[e for e in self.st.elements if tag(e)=='chat' and row(e) and len(e.rect)==4 and not e.meta.get('offscreen')]
            rows.sort(key=lambda e:(e.rect[1],e.rect[0]))
            if not rows:return Result(QUESTION,'Which chat should I open? I cannot verify the conversation order.')
            return self.select(req,rows[req.index-1:req.index]) if req.index>0 else Result(QUESTION,"Which chat?")
        rows=self.open_search(req.name,allow_prefix=not bool(req.text),allow_fuzzy=True)
        if req.text and any(contact_key(label(item)) != contact_key(req.name) for item in rows):
            fail("Please give the exact name shown in the results. Nothing drafted.")
        return self.select(req,rows)
    def draft(self,req,who):
        self.c.check()
        self.a.s.last_person=(self.lock,who,self.st.tab_url,time.monotonic())
        body=req.text
        display=who[0]+(' ('+who[1]+')' if who[1] else '')
        if not body:
            if getattr(req,'wait_for_message',False):
                self.a.s.person_pending=dict(kind='await_message',who=who,lock=self.lock,url=self.st.tab_url,at=time.monotonic())
                self.c.task.data.setdefault('spoken',{})['await_message']=True
                _lang=self.c.task.data.get('spoken',{}).get('lang','en')
                if _lang=='te':return Result(QUESTION,f'{display} చాట్ ఓపెన్ అయింది. ఏ మెసేజ్ పంపాలో చెప్పండి.')
                if _lang=='mix':return Result(QUESTION,f'{display} chat open chesanu. E message pampalo cheppandi.')
                return Result(QUESTION,f'{display} chat is open. What message should I send?')
            return Result(DONE,'Selected '+display+'.')
        if len(body)>50000:fail("Message exceeds 50,000 characters.")
        body_norm=norm_body(body)
        e=box(self.st)
        if not e or not same(active(self.st,self.mail),who):fail("The recipient changed before drafting.")
        url=self.st.tab_url
        self.put(e,body,'type_exact_draft')
        def verified(st):
            b=box(st)
            return st.tab_url.rstrip('/')==url.rstrip('/') and same(active(st,self.mail),who) and b is not None and norm_body(b.value)==body_norm
        if not self.wait(verified):fail("The draft or recipient did not match. Inspect the conversation. Nothing sent.")
        self.c.check()
        self.a.s.person_pending=dict(kind='send',who=who,lock=self.lock,url=url,body=body,at=time.monotonic())
        return Result(QUESTION,f'Send “{body}” to {display}? Yes or no.')
    def resume(self,p,answer):
        if self.lock!=p['lock'] or self.st.tab_url!=p['url'] or time.monotonic()-p['at']>90:fail("The window, tab or approval changed. Please start again.")
        if p['kind']=='call':
            ctype=p['call_type']
            who=p['who']
            if not same(active(self.st,self.mail),who):
                fail('The conversation changed. Call cancelled.')
            btn=only(e for e in self.st.elements if e.role.lower() in ('button','pushbutton','link') and not e.meta.get('disabled') and (tag(e)==ctype or (ctype=='video_call' and re.search(r'(?i)\bvideo call\b',norm(e.name))) or (ctype=='voice_call' and re.search(r'(?i)\b(?:voice|audio) call\b|^call$',norm(e.name)) and 'video' not in norm(e.name))))
            if not btn:fail(f"Could not find a unique {'video' if ctype=='video_call' else 'voice'} call button in this chat.")
            btn.meta['reviewed_send']=True
            self.click(btn)
            label_c='Video' if ctype=='video_call' else 'Voice'
            return Result(DONE,f"{label_c} calling {who[0]}…")
        if p['kind']=='await_message':
            return self.draft(Request(p['who'][0],str(answer or '').strip(),'named'),p['who'])
        if p['kind']=='pick':
            from .access import emit
            emit(self.c,[])
            if not 1<=answer<=len(p['options']):fail("That number is not in the list.")
            want_name, want_id = p['options'][answer-1]
            exact_r = self.rows(p['req'].name)
            pref_r = prefix_people(self.st, p['req'].name) if not p['req'].text else []
            fuzz_r = fuzzy_people(self.st, p['req'].name) if not (exact_r or pref_r) else []
            rows = _dedup_rows(exact_r + pref_r + fuzz_r)
            opt_names = [norm(n) for n, _ in p['options']]
            all_distinct = len(set(opt_names)) == len(opt_names)
            if all_distinct:
                hits = [i for i, e in enumerate(rows) if (norm(label(e)) == norm(want_name) or (contact_key(want_name) and contact_key(label(e)) == contact_key(want_name))) and norm(detail(e)) == norm(want_id)]
                if len(hits) != 1:
                    fail("The choices changed. Please search again.")
                return self.select(p['req'], rows, hits[0])
            def _near(r1, r2, tol=6):
                return len(r1)==4 and len(r2)==4 and all(abs(a-b)<=tol for a,b in zip(r1,r2))
            if len(rows)<answer or [(label(e),detail(e)) for e in rows]!=p['options'] or not all(_near(tuple(e.rect),b) for e,b in zip(rows,p['bounds'])):
                fail("The choices changed. Please search again.")
            return self.select(p['req'], rows, answer-1)
        body,who=p['body'],p['who']
        if self.mail and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',who[1]):fail("Please verify the email address manually. Nothing sent.")
        cur_box=box(self.st)
        if not same(active(self.st,self.mail),who) or not cur_box or norm_body(cur_box.value)!=norm_body(body):
            fail("The recipient or draft changed. Nothing sent.")
        send=only(e for e in self.st.elements if e.role.lower() in ('button','pushbutton') and not e.meta.get('disabled') and (e.meta.get('kind')=='send' or re.fullmatch(r'send(?: message| now| mail| post)?(?: \(ctrl\+enter\))?',norm(e.name))))
        before=receipt(self.st,body)
        if send:
            send.meta['reviewed_send']=True
            if hasattr(self.a.p,'verify_message_at_click'):
                send.meta['message_guard']=(self.lock,p['url'],who,body,self.mail)
            self.click(send)
        else:
            if self.mail:fail("There is no unique Send button. Nothing sent.")
            self.click(cur_box)
            st_chk=self.read()
            cb2=box(st_chk)
            if not same(active(st_chk,self.mail),who) or not cb2 or norm_body(cb2.value)!=norm_body(body):
                fail("The recipient or draft changed. Nothing sent.")
            self.c.step('send_enter',lambda:self.a.p.press_keys(['enter']),4)
        def sent(st):
            new_thread=(gpt(st) and urlsplit(p['url']).path in ('','/') and urlsplit(st.tab_url).path.startswith('/c/') and bool(getattr(st,'tab_id','')))
            cb=box(st)
            return (st.tab_url.rstrip('/')==p['url'].rstrip('/') or new_thread) and same(active(st,self.mail),who) and cb and not norm_body(cb.value) and receipt(st,body)>before
        if self.wait(sent):return Result(DONE,'Sent to '+who[0]+'.')
        return Result(FAILED,"Send was issued once. I could not verify the outgoing message. Check the app before retrying.")

def route(a,c,text,intent,toks):
    """Run before general planning and consume each approval at most once."""
    pending=getattr(a.s,'person_pending',None)
    a.s.person_pending=None
    q=norm(text).strip(' .?!')
    if intent.kind=='complaint' or '_neg' in toks or re.search(r"\b(?:don't|do not|dont|vaddu|oddu|cheyy?aku|pampaku|pettaku)\b|పంపకు|వద్దు|చేయకు",q):
        if re.search(r'pampaku|pettaku|పంపకు',q):return Result(DONE,"Nothing was sent.")
        return
    if pending:
        if q in ('no','cancel','stop','ledu','వద్దు','కాదు','oddu','vaddu'):
            return Result(DONE,"Cancelled. Nothing was sent. Any draft remains in the app.")
        from .access import number as _acc_num
        yes=q in ('yes','yes send','send','send it','send chey','send cheyyi','send cheyi','yes send chey','call chey','call cheyyi','call','pampu','pampinchu','ok','okay','sare','avunu','అవును','పంపు','సరే')
        num=_acc_num(text)
        if pending['kind']=='await_message':
            if intent.kind not in ('open_app','open_site','close','close_site','volume','scroll','caption','tab'):
                msg=text.strip()
                msg=re.sub(r'(?i)^(?:send|draft|type)\s+','',msg)
                msg=re.sub(r'(?i)\s+(?:ani\s+)?(?:(?:message|msg)\s+)?(?:send cheyy?i?|pampu|pettu|పంపు|పెట్టు)[.!?]*$','',msg).strip()
                if len(msg)>=2 and (msg[0],msg[-1]) in [('"','"'),('“','”')]:msg=msg[1:-1]
                if msg:
                    c.runner.diag.note(c.task.rec,heard=text,intent={'kind':'await_message_body'})
                    return Flow(a,c,a._live(c)).resume(pending,msg)
            return Result(QUESTION,'What message should I send to '+pending['who'][0]+'?')
        if (yes and pending['kind'] in ('send','call')) or (num is not None and pending['kind']=='pick'):
            c.runner.diag.note(c.task.rec,heard=text,intent={'kind':'confirm_'+pending['kind']})
            return Flow(a,c,a._live(c)).resume(pending,num)
        if yes or num is not None:return Result(QUESTION,"That answer did not match the question. Please start again.")
    ordinal=re.fullmatch(r'(?i)(?:click(?: on)?|select|open)?\s*(?:the )?(first|1st|second|2nd|third|3rd|modati|okato|rendo|moodo|మొదటి|రెండో|మూడో)\s+(chat|chart|conversation|చాట్)(?:\s+(?:(?:meeda|meda|మీద)\s+)?(?:open|click|క్లిక్|ఓపెన్)(?:\s+(?:cheyy?i?|చేయి|చెయ్యి|చెయ్|తెరువు))?|\s+తెరువు)*(?:\s+(?:mowa|mava|bro|please|మావా|మావ|మోవా))*[.!?]*',text.strip())
    if ordinal:
        live=a._live(c)
        if is_messaging_surface(live) and live.app.casefold()!='explorer.exe':
            idx={'second':2,'2nd':2,'third':3,'3rd':3}.get(ordinal[1].lower(),1)
            return Flow(a,c,live).start(Request('',index=idx))
    click=re.fullmatch(r'(?i)(?:(?:click|select)(?: on)? (.+?)|(.+?) (?:meda|meeda|మీద) (?:click cheyy?i?|క్లిక్ చేయి))[.!?]*',text.strip())
    if click:
        name=click[1] or click[2]
        if person(name):
            st=a._live(c)
            if st.app.casefold()!="explorer.exe" and is_messaging_surface(st):
                matches=[e for e in clickable_people(st,name) if tag(e) in ('chat','person','contact','option') or e.role.lower() in ('listitem','dataitem','option')]
                flow=Flow(a,c,st)
                if matches:return flow.select(Request(name),matches)
                field=flow.field(st)
                if field and field.value and contact_key(field.value)==contact_key(name):
                    return Result(QUESTION,"I can see the search text but cannot verify a matching conversation. Which contact should I use?")
    if re.fullmatch(r'(?i)(?:మెసేజింగ్|messaging|messages|సందేశాలు) (?:ఓపెన్ చేయి|తెరువు|open cheyy?i?|teruvu|theruvu)',text.strip()) and intent.kind!='section':
        from .lang import Intent
        return a.do_section(c,Intent('section',{'section':'messages'}),text)
    combined=re.fullmatch(r'(?i)(?:open\s+)?(chat\s*gpt|claude|gemini|perplexity|deepseek|copilot|grok|muse)(?:\s+(?:web|website|app|browser|lo|llo|లో))*\s+(?:open\s*chesi|terichi|and|open\s*చేసి|ఓపెన్\s*చేసి|తెరిచి)\s+(.+)',text.strip())
    if combined:
        _ai_key=re.sub(r'\s+','',combined[1].lower())
        _ai_tail=re.sub(r'(?i)\bmesss+age(?= (?:pettu|pampu|send))','message',combined[2].strip())
        _ai_clean=re.sub(r'(?i)\s+(?:ani|అని)?\s*(?:(?:message|msg|prompt|మెసేజ్|సందేశం|ప్రాంప్ట్)\s+)?(?:send\s*cheyy?i?|pampu|pampinchu|pettu|adugu|type\s*cheyy?i?|సెండ్\s*(?:చేయి|చెయ్యి|చెయ్)|పంపు|పంపించు|పెట్టు|అడుగు|టైప్\s*(?:చేయి|చెయ్))[.!?]*$','',_ai_tail).strip()
        _ai_clean=re.sub(r'(?i)^(?:send|type|write|ask|prompt)\s+','',_ai_clean).strip()
        if len(_ai_clean)>=2 and (_ai_clean[0],_ai_clean[-1]) in [('"','"'),('“','”')]:
            _ai_clean=_ai_clean[1:-1]
        text=f'send {_ai_clean}' if _ai_clean else _ai_tail
        _ai_urls={'chatgpt':('https://chatgpt.com/',['chatgpt.com']),'claude':('https://claude.ai/',['claude.ai']),'gemini':('https://gemini.google.com/',['gemini.google.com']),'perplexity':('https://www.perplexity.ai/',['perplexity.ai']),'deepseek':('https://chat.deepseek.com/',['deepseek.com']),'copilot':('https://copilot.microsoft.com/',['copilot.microsoft.com']),'grok':('https://grok.com/',['grok.com'])}
        _cur_ai=a._screen(c,elements=False,force=True)
        if _ai_key not in (_cur_ai.tab_url or '').lower() and _ai_key not in (_cur_ai.app or '').lower() and _ai_key in _ai_urls:
            _u,_h=_ai_urls[_ai_key]
            _kind=a._live_browser_kind(c,_cur_ai)
            if _kind and _kind!='chrome': a._navigate_live_browser(c,_kind,_u,_h)
            else: a._navigate(c,_u,_h)
        if not gpt(a._live(c)):return Result(FAILED,f'I could not verify the {combined[1]} tab. Nothing typed.')
    text=re.sub(r'(?i)\bmesss+age(?= (?:pettu|pampu|send))','message',text)
    req=parse_request(text)
    short=re.fullmatch(r'(?is)(.+?)\s+(?:pampu|పంపు)[.!?]*',text.strip())
    if short and not re.search(r'(?i)\b(?:ki|ku|chat|message|msg|search|chesi|ani)\b|కి |కు |అని |చాట్|["“]',short[1]):
        st=a._live(c)
        pieces=short[1].split()
        # Use the visible contact name as the boundary, never guess a multi-word split.
        splits=[i for i in range(1,len(pieces)) if clickable_people(st,' '.join(pieces[:i]))] if is_messaging_surface(st) else []
        if len(splits)==1:
            i=splits[0]
            req=Request(' '.join(pieces[:i]),short[1].split(None,i)[-1])
        elif len(splits)>1 or (len(pieces)>2 and norm(pieces[-1]) not in ('hi','hey','hello','హాయ్','హలో')):
            return Result(QUESTION,'Who is the recipient and what is the exact message? Use “Name ki message text pampu”.')
    
    simple=re.fullmatch(r'(?i)(?:send|write|type) (.+)',text.strip())
    if not req and simple and gpt(a._screen(c,elements=True)):
        req=Request('current chat',simple[1],'current')
    if combined and (not req or req.mode!='current'):
        return Result(QUESTION,'What exact message should I draft in ChatGPT?')
    if req and req.mode=='current' and req.text and re.search(r'(?i)\b(?:chatgpt|chat gpt|open chesi|search chesi)\b',req.text):
        return Result(QUESTION,'Which conversation and exact message should I use?')
    if req and req.text and req.mode=='named' and re.search(r'\b(?:to|in)\b',req.name,re.I):
        return Result(QUESTION,'Please quote the exact message and give one recipient.')
    if req and not req.text and intent.kind in ('settings_section','settings_wifi','tab'):return
    if req and not req.text and intent.kind in ('open_site','open_app','tab','settings_section','site_search') and q.startswith('search for '):return
    if intent.kind=='draft_message' and intent.args.get('n'):req=None
    if req and req.mode=="named" and not req.text and re.search(r"(?i)\b(?:send|pampu|pettu)\b",req.name):
        return Result(QUESTION,"What is the exact name and message?")
    typed=re.fullmatch(r'(?i)(?:type|write) (.+)|(.+?) (?:ani )?type cheyy?i?',text.strip())
    if not req and typed:
        live=a._screen(c,elements=True)
        if is_messaging_surface(live) and box(live):
            req=Request('current chat',typed[1] or typed[2],'current')
    if not req and intent.kind in ('draft_message','select_chat','open_chat'):
        args=intent.args
        name=args.get('name') or ''
        mode='reference' if norm(name) in REF else 'current' if not name or norm(name) in CURRENT else 'named' if person(name) else 'invalid'
        req=Request(name,args.get('text') or '',mode,args.get('n') or 0,bool(args.get('wait_for_message') or intent.kind=='open_chat'))
    if not req:
        if re.search(r'(?i)\b(?:search chesi|search for|go to)\b.*\b(?:message|pampu|send him|send her)\b',text):
            return Result(QUESTION,'What is the exact name and message?')
        return
    st=a._screen(c,elements=True)
    explicit_people=any(searchbox(e) and re.search("people|contact|chat|conversation",desc(e)) for e in st.elements)
    eligible=explicit_people or is_messaging_surface(st) or gpt(st)
    if not req.text and not req.index and urlsplit(st.tab_url).hostname in ('www.youtube.com','youtube.com','m.youtube.com'):return
    if not eligible and not req.text and not req.index and intent.kind not in ('draft_message','select_chat'):return
    a.s.pending=None
    c.runner.diag.note(c.task.rec,heard=text,intent={'kind':'person_flow','mode':req.mode})
    if st.app.casefold()=='explorer.exe':eligible=False
    if not eligible and not req.text and not req.index:return
    if not eligible:return Result(QUESTION,"Please open the intended chat app. Which conversation should I use?")
    return Flow(a,c,st).start(req)


# ---------------------------------------------------------------- RC28: Calls & Universal Uploads
_DANGEROUS_EXT = {'.exe','.bat','.cmd','.ps1','.msi','.vbs','.js','.scr','.com','.lnk','.reg'}

def find_local_files(filename: str, folder_hint: str = "") -> list[str]:
    import os
    home = os.path.expanduser("~")
    folders = {
        "downloads": os.path.join(home, "Downloads"),
        "documents": os.path.join(home, "Documents"),
        "desktop": os.path.join(home, "Desktop"),
        "pictures": os.path.join(home, "Pictures"),
        "videos": os.path.join(home, "Videos"),
    }
    search_dirs = [folders[folder_hint]] if folder_hint in folders else list(folders.values())
    want = filename.strip().casefold()
    if not want:
        return []
    has_ext = '.' in want
    if has_ext and os.path.splitext(want)[1].lower() in _DANGEROUS_EXT:
        return []
    hits = []
    for d in search_dirs:
        if not os.path.isdir(d):
            continue
        try:
            for entry in os.scandir(d):
                if not entry.is_file():
                    continue
                ext = os.path.splitext(entry.name)[1].lower()
                if ext in _DANGEROUS_EXT:
                    continue
                ename = entry.name.casefold()
                if ename == want or (not has_ext and ename.startswith(want + '.')):
                    hits.append(entry.path)
        except OSError:
            continue
        if len(hits) >= 12:
            break
    exact = [p for p in hits if os.path.basename(p).casefold() == want]
    return exact if exact else hits[:10]


def prepare_call(a, c, call_type: str, name: str = "", site: str | None = None):
    """Open chat (if name given), locate unique voice/video call button, ask confirmation."""
    st = a._live(c)
    if getattr(st, 'source', '') == 'private-blind':
        return Result(QUESTION, 'Blind Messenger Mode is ON. Turn it OFF in Settings -> PRIVACY & SECURITY SHIELD to place calls from inside this chat app.')
    if site and site in ('whatsapp','telegram','discord','messenger','teams','slack'):
        from .screen import live_site
        if live_site(st) != site:
            r = a.do_open_site(c, __import__('skydost.lang', fromlist=['Intent']).Intent('open_site', {'site': site}), f'open {site}')
            if r.outcome != DONE:
                return r
            st = a._live(c)
    flow = Flow(a, c, st)
    if name:
        cur_who = active(st, False)
        if cur_who and (norm(cur_who[0]) == norm(name) or (contact_key(name) and contact_key(name) in norm(cur_who[0]))):
            who = cur_who
            rows = None
        else:
            rows = flow.open_search(name, allow_prefix=True)
    if name and rows is not None:
        if len(rows) > 1:
            from .access import emit
            emit(c, rows, st)
            opts = ' · '.join(f'{i}. {label(e)}' for i, e in enumerate(rows[:6], 1))
            return Result(QUESTION, f'Which {name}? Say a number from 1 to {len(rows)}: {opts}')
        target = rows[0]
        who_name, who_id = label(target), detail(target)
        flow.click(target)
        def opened(cur):
            w = active(cur, False)
            return w if w and norm(w[0]) == norm(who_name) else None
        who = flow.wait(opened)
        if not who:
            return Result(FAILED, f'Could not verify {who_name} chat opened before calling.')
        st = flow.st
    else:
        who = active(st, False)
        if not who:
            return Result(QUESTION, f"Open a chat or say who to {'video' if call_type=='video_call' else 'voice'} call.")
    btn = only(e for e in st.elements if e.role.lower() in ('button','pushbutton','link') and not e.meta.get('disabled') and (
        tag(e) == call_type
        or (call_type == 'video_call' and re.search(r'(?i)\bvideo call\b', norm(e.name)))
        or (call_type == 'voice_call' and re.search(r'(?i)\b(?:voice|audio) call\b|^call$', norm(e.name)) and 'video' not in norm(e.name))
    ))
    if not btn:
        return Result(FAILED, f"Could not find a unique {'video' if call_type=='video_call' else 'voice'} call button in this chat.")
    a.s.person_pending = dict(kind='call', call_type=call_type, who=who, lock=surface(st), url=st.tab_url, at=time.monotonic())
    kind_lbl = 'Video' if call_type == 'video_call' else 'Voice'
    return Result(QUESTION, f'{kind_lbl} call {who[0]}? Yes or no.')


def upload_to_surface(a, c, media: str = "file", filename: str = "", folder: str = "", site: str | None = None, name: str = ""):
    """Universal photo/video/PDF/document/file uploader across all messengers & AI web/desktop apps."""
    st = a._live(c)
    if getattr(st, 'source', '') == 'private-blind':
        return Result(QUESTION, 'Blind Messenger Mode is ON. Turn it OFF in Settings -> PRIVACY & SECURITY SHIELD to attach or upload files inside this chat app.')
    if site:
        from .screen import live_site
        if live_site(st) != site:
            r = a.do_open_site(c, __import__('skydost.lang', fromlist=['Intent']).Intent('open_site', {'site': site}), f'open {site}')
            if r.outcome != DONE:
                return r
            st = a._live(c)
    if name:
        flow = Flow(a, c, st)
        rows = flow.open_search(name, allow_prefix=True)
        if not rows:
            return Result(FAILED, f'Could not find {name} to upload to.')
        flow.click(rows[0])
        c.sleep(0.35)
        st = a._live(c)
    if filename:
        ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
        if '.' + ext in _DANGEROUS_EXT:
            return Result(QUESTION, 'Executable files cannot be uploaded automatically.')
    attach = only(e for e in st.elements if not e.meta.get('disabled') and (
        tag(e) == 'attach'
        or re.search(r'(?i)\b(?:attach(?: files?)?|upload(?: files?| photos?| media| document| from computer)?|add (?:files?|photos?|images?|media|attachment)|insert (?:image|file|photo))\b', desc(e))
    ))
    if not attach:
        return Result(QUESTION, 'I could not see an Attach/Upload button in this window. Open the chat or AI prompt first.')
    a._click_el(c, attach, 5)
    c.sleep(0.35)
    after = a._live(c)
    sub_pat = (
        r'(?i)\b(?:photos?\s*&?\s*videos?|images?|media|upload from computer|add photos)\b'
        if media in ('photo', 'video')
        else r'(?i)\b(?:document|pdf|files?|upload from computer|add (?:files?|photos? & files?)|browse|attach file)\b'
    )
    submenu = [e for e in after.elements if e.role.lower() in ('menuitem', 'button', 'listitem', 'link', 'option')
               and not e.meta.get('disabled') and re.search(sub_pat, desc(e)) and e.name != attach.name]
    if submenu:
        target_sub = submenu[0]
        a._click_el(c, target_sub, 5)
        c.sleep(0.35)
    if filename:
        matches = find_local_files(filename, folder)
        if not matches:
            return Result(QUESTION, f"File picker opened, but I could not find '{filename}' in your Downloads/Documents/Desktop/Pictures/Videos.")
        if len(matches) > 1:
            opts = ' · '.join(f'{i}. {m}' for i, m in enumerate(matches[:5], 1))
            return Result(QUESTION, f"Multiple files match '{filename}': {opts}. Pick the file manually in the open dialog.")
        if hasattr(a.p, 'fill_file_dialog') and c.step('fill_file_dialog', lambda: a.p.fill_file_dialog(matches[0]), 6):
            return Result(DONE, f"Attached '{filename}' from {matches[0]}. Review it and press Send when ready.")
        return Result(QUESTION, f"File picker opened. Please select '{matches[0]}'.")
    return Result(DONE, f"Opened {media} attach picker. Pick your file or say its filename.")
