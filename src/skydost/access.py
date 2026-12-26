"""Numbered choices are bound to one snapshot and must survive a fresh read."""
import re,time
from .runner import Result,QUESTION,DONE,FAILED
NUM={}
for words in [
    'one two three four five six seven eight nine ten',
    'first second third fourth fifth sixth seventh eighth ninth tenth',
    '1st 2nd 3rd 4th 5th 6th 7th 8th 9th 10th',
    'okati rendu moodu nalugu aidu aaru edu enimidi tommidi padi',
    'okato rendo moodo naalugo aido aaro edo enimido tommido pado',
    'ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది పది',
    'ఒకటో రెండో మూడో నాలుగో ఐదో ఆరో ఏడో ఎనిమిదో తొమ్మిదో పదో',
]:
    NUM.update({s:i for i,s in enumerate(words.split(),1)})
NUM.update({
    'okatodi':1,'modati':1,'modatidi':1,'ఒకటోది':1,'మొదటి':1,'మొదటిది':1,
    'rendodi':2,'రెండోది':2,'moododi':3,'మూడోది':3,'naalugu':4,'nalugodi':4,'నాలుగోది':4,
    'ayidu':5,'aidodi':5,'ఐదోది':5,
})
def number(text):
    s=text.strip(' .!?').casefold()
    s=re.sub(r'^(?:number|option|choose|select|pick|click(?: on)?|open)\s+','',s)
    s=re.sub(r'(?:\s+(?:one|di|option|number|mowa|bro|please|meeda|meda|click(?:\s+cheyy?i?)?|open(?:\s+cheyy?i?)?|nokku|మీద|క్లిక్\s*(?:చేయి|చెయ్యి|చెయ్)|ఓపెన్\s*(?:చేయి|చెయ్యి|చెయ్)))+$','',s).strip()
    return int(s) if re.fullmatch(r'\d{1,4}',s) else NUM.get(s)
def is_ui_button_click(text):
    s=' '.join((text or '').strip(' .!?').casefold().split())
    return bool(re.fullmatch(
        r"(?:(?:mowa|please|bro)\s+)?(?:click(?:\s+on)?\s+(?:the\s+)?(?:cancel|don['’]?t\s+ask\s+again|don['’]?t\s+save|no\s+thanks|stop)(?:\s+(?:button|option|checkbox|mowa|bro))?|"
        r"(?:cancel|don['’]?t\s+ask\s+again|don['’]?t\s+save|no\s+thanks|stop)(?:\s+(?:button|option|checkbox))?\s+(?:meeda|meda|pai|paina|మీద)\s+(?:click(?:\s+cheyy?i?)?|క్లిక్(?:\s*(?:చేయి|చెయ్యి|చెయ్))?)(?:\s+(?:mowa|bro|please))?)",
        s,
    ))
def blocked(text):
    from .instant_ff import clean_label
    text = clean_label(text, 2000)
    if is_ui_button_click(text):
        return False
    return bool(re.search(r"(?i)\b(?:mat|nahi|nahin|dont|don't|chey+aku|pampaku|vaddu|oddu|do not|never|cancel)\b|मत |नहीं|వద్దు|చేయకు|చెయ్యకు|పంపకు|కాదు",text))
def adapt(text):
    s=text.strip(' .!?')
    if blocked(s) or re.search(r'(?i)\b(?:type|send|message|chat|pampu|write|search|play)\b|పంపు|వ్రాయి|ప్లే',s):return text
    s=s.replace('\u200c','').replace('\u200d','')
    aliases={
        'File Explorer':r'(?:ఫైల్|ఫైలు|ఫైల్|file)\s*(?:ఎక్స్\s*ప్లోరర్|ఎక్\s*స్ప్లోరర్|ఎక్స్ప్లోరర్|ఎక్స్ప్లోరరు|ఎక్స్ప్లోరర్|explorer)|ఫైల్ మేనేజర్',
        'Downloads':r'డౌన్\s*లోడ్(?:స్|లు)?|డౌన్లోడ్స్|డౌన్లోడ్లు',
        'Documents':r'డాక్యుమెంట్స్|డాక్యుమెంట్లు','Pictures':r'పిక్చర్స్|చిత్రాలు',
        'Desktop':r'డెస్క్\s*టాప్','Settings':r'సెట్టింగ్స్','Excel':r'ఎక్సెల్|ఎక్సల్',
        'Notepad':r'నోట్\s*ప్యాడ్','Chrome':r'క్రోమ్','YouTube':r'యూట్యూబ్',
        'WhatsApp':r'వాట్సాప్','LinkedIn':r'లింక్డిన్|లింక్డ్ఇన్',
        'Calculator':r'కాలిక్యులేటర్|క్యాలిక్యులేటర్','Edge':r'మైక్రోసాఫ్ట్ ఎడ్జ్'}
    for name,pat in aliases.items():
        s=re.sub(r'(?i)(?<!\S)(?:'+pat+r')(?:ని|ను)?(?=\s|$)',name,s)
    m=re.fullmatch(r'(?i)(?:mowa |మోవా )?(.+?)\s+(?:(?:ని|ను|ni|nu|లో|lo|మీద|meeda|meda)\s+)?(ఓపెన్|ఓపెన్చేయి|ఓపెన్చెయ్|తెరువు|తెరవు|తెరవండి|teruvu|theruvu|teravandi|క్లిక్|click|మూసేయి|మూసెయ్|close|open)(?:\s*(?:చేయి|చెయ్|చెయ్యి|చేయండి|cheyy?i?))?',s)
    if m and not re.search(r'(?i)\b(?:and|chesi|then|option|messaging|messages|tab|lo|scroll|close|open|click)\b',m[1]):
        action=m[2].casefold()
        verb='click' if action in ('క్లిక్','click') else 'close' if action in ('close','మూసేయి','మూసెయ్') else 'open'
        if re.search(r'[\u0c00-\u0c7f]',text) or verb=='click':
            return verb+' '+m[1]
    return s if re.search(r'[\u0c00-\u0c7f]',text) else text
def norm(s):return ' '.join(s.casefold().strip(' .!?').split())
def _dedup_rects(items):
    out=[]
    for e in sorted(items,key=lambda x:(x.rect[1],x.rect[0])):
        l,t,r,b=e.rect
        if any(abs(l-x.rect[0])<=6 and abs(t-x.rect[1])<=6 and abs(r-x.rect[2])<=6 and abs(b-x.rect[3])<=6 for x in out):
            continue
        out.append(e)
    return out
CLICKABLE=('button','link','hyperlink','listitem','dataitem','treeitem','menuitem','tabitem','checkbox','radiobutton','combobox','edit','splitbutton')
SHOW_NUMBERS=re.compile(r'(?i)(?:show|display)\s+(?:the\s+)?numbers|numbers\s+(?:chupinchu|chupi|show(?:\s+che(?:y|yi|yyi))?)|నంబర్లు\s+చూపించు')
def _words(s):
    return ' '.join(w for w in re.findall(r'\w+',s.casefold()) if w not in ('on','the','a'))
def _usable(e):
    return (not e.is_password and not e.meta.get('disabled') and not e.meta.get('offscreen')
            and len(e.rect)==4 and e.rect[2]>e.rect[0] and e.rect[3]>e.rect[1])
def matched(st,label):
    want=norm(label)
    if not want:return []
    if want=='*':
        rows=_dedup_rects([e for e in st.elements if e.role.lower() in CLICKABLE and _usable(e)])
        return rows[:99]
    # A long result title is still the link the person named.
    loose=_words(want)
    if ' ' in loose:
        links=[e for e in st.elements if e.role.lower() in ('link','hyperlink') and _usable(e)
               and f' {loose} ' in f' {_words(e.name)} ']
        if links:return _dedup_rects(links)[:12]
    exact=[];partial=[]
    pat=re.compile(r'(?<![\w])'+re.escape(want)+r'(?![\w])')
    for e in st.elements:
        if e.is_password or e.meta.get('disabled') or e.meta.get('offscreen') or len(e.rect)!=4:continue
        if e.role.lower() in ('window','document','titlebar','pane','scrollbar','statusbar'):continue
        l,t,r,b=e.rect
        if r<=l or b<=t:continue
        shown=norm(e.name)
        if st.app.casefold()=='explorer.exe':
            shown=_exp_stem(shown)
        if shown==want or want in [norm(line) for line in e.name.splitlines()]:
            exact.append(e)
        elif len(want)>=3 and pat.search(shown) and len(shown)<=90:
            partial.append(e)
    def _ord(items):
        dedup=_dedup_rects(items)
        if st.app.casefold()=='explorer.exe':
            dedup.sort(key=lambda x:(0 if (x.role or '').casefold()=='treeitem' or x.rect[0]<210 else 1,x.rect[1],x.rect[0]))
        return dedup
    if want in ('notifications','messaging','my network','jobs','home'):
        controls=[e for e in exact+partial if e.role.lower() in ('button','tabitem','link','hyperlink','menuitem') and
                  re.fullmatch(r'(?:\d+ new (?:messages|notifications)[, ]+)?'+re.escape(want)+r'(?:[, ]+\d+ (?:new )?(?:notifications|messages))?',norm(e.name))]
        if controls:return _ord(controls)
    return _ord(exact) if exact else _ord(partial)[:12]
def _exp_stem(s):
    return re.split(r'[,\n]|\s+(?:stored locally|pinned to quick access|status:)',norm(s))[0].strip()
def location_label(e,st):
    """Human-friendly place hint matching Windows Voice Access (Sidebar, Quick access, Folder list, Top bar)."""
    role=(e.role or '').casefold()
    l,t,r,b=e.rect if len(e.rect)==4 else (0,0,0,0)
    if st.app.casefold()=='explorer.exe':
        if role=='treeitem' or l<210: return 'Sidebar'
        if 'home' in (st.window_title or '').casefold():
            if t<560: return 'Quick access'
            return 'Recent/Main'
        if t<140: return 'Toolbar'
        return 'Folder list'
    if t<95: return 'Top bar'
    if l<240: return 'Left panel'
    return e.role or 'Item'
def _rect_near(r1,r2,tol=8):
    return len(r1)==4 and len(r2)==4 and all(abs(a-b)<=tol for a,b in zip(r1,r2))
def signature(e):
    return (e.name,e.role,tuple(e.rect),e.meta.get('runtime'),e.meta.get('href'),e.meta.get('id'))
def emit(ctx,rows,st=None):
    if rows:ctx.task.data.setdefault('spoken',{})['choices']=len(rows)
    labels=[]
    for i,e in enumerate(rows,1):
        nm=(e.name or '').strip()[:26] or e.role
        loc=location_label(e,st) if st is not None else ''
        labels.append((i,f'{nm} ({loc})' if loc and st and st.app.casefold()=='explorer.exe' else nm))
    ctx.runner.on_event('badges',{
        'items':[(i,tuple(e.meta.get('badge_rect',e.rect))) for i,e in enumerate(rows,1) if len(e.meta.get('badge_rect',e.rect))==4],
        'labels':labels,
    })
def number_all(a,ctx):
    st=a._screen(ctx,True)
    if getattr(st,'source','')=='private-blind':
        return Result(QUESTION,'Blind Messenger Mode is ON, so I am not reading this chat app.')
    rows=matched(st,'*')
    if not rows:return Result(QUESTION,'I cannot see anything clickable in this window.')
    a.s.numbers=('*',(a._surface(st),st.window_title),[signature(e) for e in rows],time.monotonic()+90)
    emit(ctx,rows,st)
    return Result(QUESTION,f'Say a number from 1 to {len(rows)}.')
def handle(a,ctx,text,it):
    s=a.s
    old=getattr(s,'numbers',None)
    s.numbers=None
    n=number(text)
    if old:
        emit(ctx,[])
        if n is not None:
            label,key,sigs,until=old
            if time.monotonic()>until or not 1<=n<=len(sigs):return Result(QUESTION,'Which control should I locate again?')
            st=a._live(ctx);rows=matched(st,label)
            if key!=(a._surface(st),st.window_title) or len(rows)<n:
                return Result(QUESTION,'The window or choices changed. Which item should I find again?')
            chosen=rows[n-1]; old_sig=sigs[n-1]
            if norm(chosen.name)!=norm(old_sig[0]) or not _rect_near(chosen.rect,old_sig[2],tol=4):
                return Result(QUESTION,'The window or choices changed. Which item should I find again?')
            return activate(a,ctx,st,chosen)
    if SHOW_NUMBERS.fullmatch(text.strip(' .!?')):
        return number_all(a,ctx)
    if n is not None and not s.person_pending and not s.pending:
        st=a._screen(ctx,True)
        if st.browser or st.tab_url:
            from . import lang
            return a.do_click(ctx,lang.Intent('click',{'n':n,'kind':'link'}),text)
        return number_all(a,ctx)
    if s.pending or s.person_pending or it.negated or blocked(text):return
    explicit=re.fullmatch(r'(?i)(?:click(?:[_ ]name| on)?|select|open|go to|switch to|show)\s+(?:the )?(.+?)[.!?]*',text.strip())
    if it.kind=='section' and it.args.get('section') in ('messages','inbox') and not re.search(r'(?i)\b(?:chat|send|pampu|pampinchu|pettu|ani)\b|చాట్|అనే|పంపు|పంపించు|పెట్టు', text):
        explicit=['','Messaging']
    if it.kind not in ('open_any','click') and not explicit:return
    if it.kind in ('open_app','open_site','draft_message','select_chat','close_app'):return
    label=(explicit[1].strip('"“”') if explicit else it.args.get('target',''))
    if not label or re.search(r'(?i)\b(send|pay|delete|remove|shutdown|purchase|transfer|confirm|password|otp|buy|submit|reset|erase)\b',label):return
    st=a._screen(ctx,True)
    if getattr(st,'source','')=='private-blind':
        return Result(QUESTION,'Blind Messenger Mode is ON, so I am not reading or clicking inside this chat app. Turn it OFF in Settings -> PRIVACY & SECURITY SHIELD to click items.')
    explorer=st.app.casefold()=='explorer.exe' and st.window_title!='Program Manager'

    rows=matched(st,label)
    if not rows and it.kind in ('click','open_any') and it.args.get('target'):
        label=it.args['target']
        rows=matched(st,label)
    if not rows:
        if explorer and norm(label) in ('downloads','documents','desktop','pictures','videos','music','home','gallery'):
            return Result(QUESTION,"I cannot see that folder in this Explorer window. Could you show it?")
        return
    if len(rows)>1:
        s.numbers=(label,(a._surface(st),st.window_title),[signature(e) for e in rows],time.monotonic()+45)
        emit(ctx,rows,st)
        opts=' · '.join(f'{i}. {_exp_stem(e.name) if explorer else (e.name or e.role).strip()[:28]} ({location_label(e,st)})' for i,e in enumerate(rows[:6],1))
        return Result(QUESTION,f'Which {label}? Say a number from 1 to {len(rows)}: {opts}')
    if not explorer and it.kind=='click' and explicit and len(rows)==1 and not re.search(r'\b(link|result)\b',text.casefold()):
        return activate(a,ctx,st,rows[0])
    if explorer and it.kind in ("open_any","click"):return activate(a,ctx,st,rows[0])
def activate(a,ctx,st,el):
    ctx.check()
    if re.search(r'(?i)\b(send|pay|delete|remove|shutdown|purchase|transfer|confirm|password|otp|buy|submit|reset|erase)\b|పంపు|తొలగించు',el.name):
        return Result(QUESTION,'Please use the specific action and confirm its details.')
    if st.app.casefold()=='explorer.exe':
        expected=re.split(r'[,\n]|\s+(?:stored locally|pinned to quick access)',norm(el.name))[0].strip()
        orig_title=st.window_title
        # "Start of Quick Access - Desktop (pinned)" opens a window titled "Desktop".
        expected=re.sub(r'^start of quick access\s*-\s*','',re.sub(r'\s*\([^)]*\)\s*$','',expected)).strip() or expected
        orig_surface=a._surface(st)[:2]
        double=el.role.casefold() in ('listitem','dataitem')
        if double:
            if re.search(r'\.(?:exe|bat|cmd|ps1|lnk|vbs|js|msi|scr|com)$',el.name,re.I):return Result(QUESTION,'Please open this executable manually.')
            if not ctx.step('open_explorer_item',lambda:a.p.click_element(el,'double'),4):return Result(FAILED,'The item could not be clicked safely.')
        else:a._click_el(ctx,el)
        def _title_now():
            return a.p._title(st.hwnd) if (hasattr(a.p,'_title') and getattr(st,'hwnd',0)) else ''
        for attempt_dbl in (False, True):
            for pause in (.15,.35,.55):
                ctx.sleep(pause)
                t_now=_title_now()
                if t_now and t_now!=orig_title and norm(t_now.split(' - ')[0])==expected:
                    return Result(DONE,f'{el.name} is open.')
                after=a._live(ctx)
                if after.app.casefold()=='explorer.exe' and after.window_title!=orig_title and norm(after.window_title.split(' - ')[0])==expected:
                    return Result(DONE,f'{el.name} is open.')
                if a._surface(after)[:2]!=orig_surface:
                    return Result(FAILED,'I clicked the item but could not verify its destination.')
                if after.window_title!=orig_title and norm(after.window_title.split(' - ')[0])==expected:
                    return Result(DONE,f'{el.name} is open.')
                if any(e.meta.get('selected') and signature(e)==signature(el) for e in after.elements) and not el.meta.get('selected') and not double and el.role.lower() not in ("treeitem","listitem","dataitem"):
                    return Result(DONE,f'{el.name} is selected.')
            if not attempt_dbl and not double and el.role.casefold() in ('text','image','group','button') and not re.search(r'\.(?:exe|bat|cmd|ps1|lnk|vbs|js|msi|scr|com)$',el.name,re.I):
                ctx.step('open_explorer_tile_double',lambda:a.p.click_element(el,'double'),4)
                continue
            break
        return Result(FAILED,'I clicked the item but could not verify its destination.')
    after=a._click_verified(ctx,el,el.name)
    if after and a._surface(st)[:2]==a._surface(after)[:2]:
        name=norm(el.name)
        if name in ('view jobs','jobs','new jobs') and 'linkedin' in (st.app+st.tab_url+st.window_title).lower():
            def jobs_visible(screen):
                labels={norm(item.name) for item in screen.elements}
                return ('easy apply' in labels and bool(labels & {'company','experience level','date posted','job type'})) or any(
                    norm(item.name)=='jobs' and item.meta.get('selected') for item in screen.elements)
            if not jobs_visible(st):
                for delay in (0,.25,.55):
                    if delay:
                        ctx.sleep(delay)
                        after=a._live(ctx)
                    if a._surface(st)[:2]!=a._surface(after)[:2] or getattr(st,'tab_id','')!=getattr(after,'tab_id',''):break
                    if jobs_visible(after):return Result(DONE,'LinkedIn jobs are visible.')
        if name in ('notifications','my network') or name.endswith(' notifications notifications'):
            from .targeting import section_visible
            if section_visible(after,name) and not section_visible(st,name):
                return Result(DONE,'The requested section is visible.')
    if (after and not st.tab_url and not after.tab_url and norm(el.name)
            and a._surface(st)[:2] == a._surface(after)[:2]
            and norm(after.window_title) != norm(st.window_title)
            and norm(after.window_title) == norm(el.name) + ' dialog'):
        return Result(DONE, f'Clicked {el.name}. The matching dialog is visible.')
    if after and norm(el.name)=='messaging' and a._surface(st)[:2]==a._surface(after)[:2]:
        from .person_flow import inbox_visible
        if inbox_visible(after):return Result(DONE,'Messaging is open.')
    if after and (any(signature(e)==signature(el) and e.meta.get('selected') and not el.meta.get('selected') for e in after.elements) or (el.meta.get('href') and el.meta.get('href')==after.tab_url!=st.tab_url)):
        return Result(DONE,'The selected destination is visible.')
    # RC41: UIA/uia-cache hyperlinks & buttons (e.g., YouTube Home) have no href metadata.
    # _click_verified() only returns non-None when URL, title, or page text actually changed.
    if after and a._surface(st)[:2]==a._surface(after)[:2]:
        _lname=norm(el.name)
        _is_li_jobs=_lname in ('view jobs','jobs','new jobs') and 'linkedin' in (st.app+st.tab_url+st.window_title).lower()
        if not _is_li_jobs and (
            (after.tab_url and after.tab_url!=st.tab_url)
            or (after.window_title and after.window_title!=st.window_title)
            or (el.source in ('uia','uia-cache') and el.role.lower() in ('hyperlink','link','button') and after.text_blob()!=st.text_blob())
        ):
            return Result(DONE,f"Clicked '{el.name}'.")
    return Result(FAILED,'The selected control was clicked but the result is unverified.')

def explicit_question(text):
    return False

def grounded_open(text,label):
    # A Live "open" label may identify a new language. Require a verbatim
    # named target and another recognition of the action before using it.
    from .catalog import APPS,SITES
    if label!='open' or blocked(text) or len(text.split())>7 or explicit_question(text):return None
    names={v[2] for v in APPS.values()}|{v['name'] for v in SITES.values()}
    hits=[name for name in names if re.search(r'(?i)(?<!\w)'+re.escape(name)+r'(?!\w)',text)]
    return hits[0] if len(hits)==1 else None
