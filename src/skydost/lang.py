"""Understanding: English + Telugu script + Roman Telugu + Tanglish.

Pipeline:  raw text -> canonical tokens -> intent.
Canonical operator tokens start with '_' (e.g. _open, _play, _neg).
No network, no model: deterministic, instant, testable.  Anything that is
not a device command falls through to the AI answer path.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field

from .catalog import APPS, SITES, SECTION_ALIASES

# ---------------------------------------------------------------- vocabulary
def _m(canon: str, words: str) -> dict:
    return {w: canon for w in words.split()}

ROMAN: dict[str, str] = {}
for canon, words in {
    "_open": "open launch start run opn teruvu teravandi teruvandi teravu terichi",
    "_play": "play plei ple vinu vinipinchu vinipinchandi vinandi playing",
    "_put": "pettu pettandi pettara pettava petti pettey pettaru",
    "_close": "close exit quit mooyi moyi muyyi mooseyi moosey mooseyandi",
    "_up": "penchu penchandi pencu pencandi peragali increase raise up louder peddaga pedda ekkuva",
    "_down": "taggu tagginchu tagginchandi taggandi decrease lower down reduce quieter takkuva thakkuva",
    "_mute": "mute silent",
    "_unmute": "unmute",
    "_pause": "aapu aapandi aagu aagandi aapey pause stop halt",
    "_next": "next tarvata taruvata tarvaata",
    "_prev": "previous prev",
    "_search": "search vetuku vetakandi vedhuku vethuku vethakandi",
    "_q": ("enti emiti ento emi emito ela ekkada evaru enduku entha eppudu what who "
           "why how when where which explain define meaning cheppu cheppandi "
           "telupu telupandi tell"),
    "_ante": "ante anta",
    "_andulo": "andulo andhulo daanilo danilo adilo idilo andulone",
    "_yes": "yes yeah yep ok okay sare avunu avuna haan aamen confirm",
    "_no": "no nope",
    "_neg": "vaddu vaddhu vadhu vaddandi dont donot never cancel nevermind",
}.items():
    ROMAN.update(_m(canon, words))

TELUGU: dict[str, str] = {}
for canon, words in {
    "chrome": "క్రోమ్ క్రోమ్‌ క్రోం",
    "_open": "ఓపెన్ తెరువు తెరవండి తెరవు తెరుచు తెరిచి ఓపెన్చేయి",
    "_do": "చేయి చెయ్యి చేయండి చెయ్ చేయు చెయ్యండి చేసి చేయవా చేస్తావా",
    "_neg": "చేయకు చేయకండి చేయొద్దు చెయ్యకు చెయ్యకండి చెయ్యొద్దు వద్దు వద్ధు చేయవద్దు",
    "_play": "ప్లే వినిపించు వినిపించండి వినిపించవా",
    "_put": "పెట్టు పెట్టండి పెట్టవా",
    "telugu": "తెలుగు",
    "song": "సాంగ్ సాంగ్స్ పాట పాటలు పాటల పాట్లు",
    "1": "మొదటి మొదటిది ఒకటో ఒకటి ఒకటవ",
    "2": "రెండో రెండవ రెండు రెండవది",
    "3": "మూడో మూడవ మూడు మూడవది",
    "4": "నాలుగో నాలుగవ నాలుగు",
    "5": "ఐదో ఐదవ ఐదు అయిదో",
    "linkedin": "లింక్డ్ఇన్ లింక్డిన్ లింకెడిన్ లింక్డ్‌ఇన్",
    "youtube": "యూట్యూబ్ యూట్యూబ్‌",
    "gmail": "జీమెయిల్ జిమెయిల్ జీమెయిల్‌",
    "google": "గూగుల్",
    "whatsapp": "వాట్సాప్ వాట్సప్",
    "_andulo": "అందులో అందులోనే దానిలో",
    "messages": "మెసేజెస్ మెసేజ్‌లు మెసేజ్లు మెసేజ్ మెసేజులు సందేశాలు సందేశం",
    "notifications": "నోటిఫికేషన్స్ నోటిఫికేషన్లు నోటిఫికేషన్",
    "volume": "వాల్యూమ్ సౌండ్ శబ్దం",
    "_up": "పెంచు పెంచండి పెంచవా",
    "_down": "తగ్గించు తగ్గించండి తగ్గు తగ్గించవా",
    "_mute": "మ్యూట్",
    "_pause": "ఆపు ఆపండి ఆగు",
    "_next": "తర్వాత తరువాత నెక్స్ట్",
    "_ante": "అంటే",
    "_q": "ఏంటి ఏమిటి ఏమిటీ ఎవరు ఎలా ఎందుకు ఎక్కడ ఎప్పుడు చెప్పు చెప్పండి ఎంత",
    "java": "జావా",
    "python": "పైథాన్",
    "notepad": "నోట్‌ప్యాడ్ నోట్ప్యాడ్",
    "calculator": "కాలిక్యులేటర్",
    "_yes": "అవును సరే",
}.items():
    TELUGU.update(_m(canon, words))

BIGRAMS = [
    (r"\bgoogle chrome\b", "chrome"), (r"\bfile explorer\b", "explorer"),
    (r"\btask manager\b", "taskmgr"), (r"\bcommand prompt\b", "cmd"),
    (r"\bvisual studio code\b", "vscode"), (r"\bwhatsapp web\b", "whatsapp"),
    (r"\bdo not\b", "_neg"), (r"\bnever mind\b", "_neg"),
    (r"\bwhat is\b", "_q"), (r"\bwhat's\b", "_q"),
    (r"\blinked in\b", "linkedin"), (r"\bplay list\b", "playlist"),
    (r"లింక్డ్ ఇన్", "linkedin"),
]

FILLER = set("""a an the to of in on at for is are me my please pls hey hi skydost now option
 sky dost ni ki ku lo lone ee aa oka okka naaku naku meeru nuvvu na nenu
 chestunna chesthunna daniki idi adi ippudu inka konchem one ones mowa bro
 kanipistunna kanipistundi kanipisthundi visible current page lo lone""".split())

SONGISH = {"song", "songs", "paata", "paatalu", "pata", "patalu", "music",
           "video", "videos", "vedio", "track", "tracks", "gaanam", "playlist"}
VOLUME = {"volume", "sound", "audio", "vol"}
ORDINALS = {
    "first": 1, "1st": 1, "okati": 1, "modati": 1, "modatidi": 1, "okato": 1,
    "second": 2, "2nd": 2, "rendu": 2, "rendo": 2, "rendava": 2, "rendavadi": 2,
    "third": 3, "3rd": 3, "moodu": 3, "moodo": 3, "moodava": 3, "mudo": 3, "mudava": 3,
    "fourth": 4, "4th": 4, "naalugu": 4, "naalugo": 4, "nalugo": 4, "naalugava": 4,
    "fifth": 5, "5th": 5, "aidu": 5, "aido": 5, "aidava": 5, "ayidava": 5,
    "sixth": 6, "6th": 6, "aaru": 6, "aarava": 6, "aaro": 6,
    "seventh": 7, "7th": 7, "edu": 7, "edava": 7, "edo": 7,
    "eighth": 8, "8th": 8, "enimidi": 8, "enimidava": 8,
    "ninth": 9, "9th": 9, "tommidi": 9, "tommidava": 9,
    "tenth": 10, "10th": 10, "padi": 10, "padava": 10,
}
NEG_RE = re.compile(r"^chey{1,2}(a(ku|kandi|kunda|kudadu|ddu|dhu)|o(d{1,2}h?u|ddandi))$")
DO_RE = re.compile(r"^(chey+|chei|chesi|chesey|chestava|chestara|chesthava)[a-z]*$")
NUM_RE = re.compile(r"^(\d{1,3})(st|nd|rd|th|va|vadi|vo|o)?$")

APP_WORDS: dict[str, str] = {}
for _k in APPS:
    APP_WORDS[_k] = _k
APP_WORDS.update({"krome": "chrome", "chromi": "chrome", "crome": "chrome", "chrom": "chrome", "calc": "calculator", "files": "explorer",
                  "mspaint": "paint", "ppt": "powerpoint", "code": "vscode",
                  "notpad": "notepad", "nottepad": "notepad", "explore": "explorer"})
SITE_WORDS: dict[str, str] = {k: k for k in SITES}
SITE_WORDS.update({"cricbuz":"cricbuzz","cricbuzzz":"cricbuzz","circkbuzz":"cricbuzz",
                   "crickbuzz":"cricbuzz","cricbuss":"cricbuzz","cricbuzzz":"cricbuzz","espn":"espncricinfo","gfg":"geeksforgeeks","x": "twitter", "fb": "facebook", "insta": "instagram",
                   "yt": "youtube", "mail": "gmail", "email": "gmail",
                   "linkdin": "linkedin", "linkedn": "linkedin", "gitub": "github"})
SECTION_WORDS = {
    "messages": "messages", "message": "messages", "messaging": "messages",
    "msg": "messages", "msgs": "messages", "dm": "messages", "dms": "messages",
    "inbox": "messages", "chats": "messages", "chat": "messages",
    "notifications": "notifications", "notification": "notifications",
    "notifs": "notifications", "alerts": "notifications",
    "jobs": "jobs", "job": "jobs", "network": "network", "connections": "network",
    "compose": "compose", "sent": "sent", "subscriptions": "subscriptions",
    "history": "history", "trending": "trending", "shorts": "shorts",
    "library": "library", "pulls": "pulls", "issues": "issues", "home": "home",
    "feed": "home",
}


@dataclass
class Intent:
    kind: str
    args: dict = field(default_factory=dict)
    negated: bool = False

    def as_dict(self) -> dict:
        return {"kind": self.kind, "args": self.args, "negated": self.negated}


# ------------------------------------------------------------- tokenisation
def _clean(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "")
    t = t.replace("\u200c", "").replace("\u200d", "")      # ZWNJ / ZWJ
    t = re.sub(r"[\"'`“”‘’]", "", t) if False else t
    t = t.lower()
    t = re.sub(r"[.,!?;:()\[\]{}|\\/\"“”‘’`~^*+=<>]", " ", t)
    t = t.replace("-", " ").replace("_", " ")
    for pat, rep in BIGRAMS:
        t = re.sub(pat, f" {rep} ", t)
    return re.sub(r"\s+", " ", t).strip()


def _split_suffix(tok: str, known: set[str]) -> list[str]:
    """youtubelo -> youtube lo ; messageslu -> messages ; chromeni -> chrome."""
    for suf in ("lone", "lo", "ni", "ki", "ku", "lu", "nu", "ga"):
        if tok.endswith(suf) and len(tok) > len(suf) + 2:
            base = tok[: -len(suf)]
            if base in known or base.rstrip("s") in known:
                return [base]
    return [tok]


def tokens(text: str) -> list[str]:
    known = (set(APP_WORDS) | set(SITE_WORDS) | set(SECTION_WORDS) | SONGISH | VOLUME
             | set(ROMAN) | set(ORDINALS))
    out: list[str] = []
    for raw in _clean(text).split():
        # Telugu script: strip trailing vibhakti when the stem is known
        if raw in TELUGU:
            out.append(TELUGU[raw]); continue
        if any("\u0c00" <= c <= "\u0c7f" for c in raw):
            hit = None
            for cut in range(1, 4):
                if len(raw) > cut and raw[:-cut] in TELUGU:
                    hit = TELUGU[raw[:-cut]]; break
            if hit:
                out.append(hit); continue
            if raw.startswith(("చేయక", "చెయ్యక", "చేయొద్", "చెయ్యొద్")):
                out.append("_neg"); continue
            if raw.startswith(("చేయ", "చెయ్")):
                out.append("_do"); continue
            out.append(raw); continue
        if NEG_RE.match(raw):
            out.append("_neg"); continue
        for part in _split_suffix(raw, known):
            if part in ("chromi","krome","crome","chrom"):
                out.append("chrome")
            elif part in ROMAN:
                out.append(ROMAN[part])
            elif DO_RE.match(part):
                out.append("_do")
            else:
                out.append(part)
    return out


_VOCAB = sorted(set(APP_WORDS) | set(SITE_WORDS) | set(SECTION_WORDS) | SONGISH | VOLUME
                | set(ROMAN) | set(ORDINALS))


def _fuzzy(toks: list[str]) -> list[str]:
    out = []
    for t in toks:
        if t.startswith("_") or len(t) < 4 or t.isdigit() or t in _VOCAB or \
                any("\u0c00" <= c <= "\u0c7f" for c in t):
            out.append(t); continue
        m = difflib.get_close_matches(t, _VOCAB, n=1, cutoff=0.84)
        if m:
            w = m[0]
            out.append(ROMAN.get(w, w))
        else:
            out.append(t)
    return out



# ------------------------------------------------------------- RC4 helpers
_SPELL = {"crciket":"cricket","cricet":"cricket","criket":"cricket","crickettt":"cricket",
 "sons":"songs","songz":"songs","vedio":"video","youtub":"youtube","linkdin":"linkedin",
 "googl":"google","serch":"search","scroe":"score","scre":"score","weathr":"weather",
 "wether":"weather","prce":"price","newz":"news","matchs":"matches","mathces":"matches"}
_DAY = {"ninna":"yesterday","nina":"yesterday","ivvala":"today","ivalla":"today",
        "ivala":"today","repu":"tomorrow","reppu":"tomorrow"}
_SHOW = {"chupi","chuupi","chuppi","chuppii","chupii","chupinchu","chupinchandi",
         "chupinchava","chudu","chuduu","chudandi","choodu","choodandi","show",
         "display","check","cheyyi","cheyi"}
_LIVE = {"score","scores","weather","news","price","prices","rate","rates","result","results",
         "match","matches","live","temperature","gold","petrol","diesel","stock","share"}

def clean_query(text: str) -> str:
    """Tanglish/misspelled request -> clean search query, never the raw prompt."""
    toks = _clean(text).split()
    out = []
    for t in toks:
        t = _SPELL.get(t, t)
        if t in _DAY:
            out.append(_DAY[t]); continue
        if t in _SHOW or t in ("search","chesi","chey","cheyyi","cheyi","please","pls",
                               "ippudu","now","me","naaku","naku","kavali","want",
                               "mowa","bro","kanipistunna","kanipistundi"):
            continue
        if t in ROMAN and ROMAN[t].startswith("_"):
            continue
        out.append(t)
    return " ".join(out).strip()

COMPLAINT = {"avvaledu","avvatledu","avvatledhu","avvaledhu","avvadu","avvataledu",
             "pani","cheyyatledu","cheyyataledu","workavvatledu","error","errors",
             "vastundi","vastunayi","vastunnayi","fail","failed","avvatam","ledu"}

def is_complaint(text: str) -> bool:
    words = set(_clean(text).split())
    if words & {"avvaledu","avvatledu","avvatledhu","avvaledhu","avvataledu",
                "cheyyatledu","cheyyataledu","workavvatledu"}:
        return True
    return bool(words & {"error","errors"} and words & {"vastundi","vastunayi",
                "vastunnayi","vastunnai"}) or "work avvatledu" in _clean(text)

def _raw_words(text: str) -> list[str]:
    return _clean(text).split()

# ------------------------------------------------------------------ intents
def _ordinal(toks: list[str]) -> int | None:
    for i, t in enumerate(toks):
        if t in ORDINALS:
            return ORDINALS[t]
        if t.isdigit() and 1 <= int(t) <= 50 and i + 1 < len(toks) and \
                (toks[i + 1] in SONGISH or toks[i + 1] in ("_put", "_play")):
            return int(t)
        m = NUM_RE.match(t)
        if m and m.group(2):
            return int(m.group(1))
        if t in ("number", "no", "#") and i + 1 < len(toks) and toks[i + 1].isdigit():
            return int(toks[i + 1])
    return None


def _content(toks: list[str]) -> list[str]:
    return [t for t in toks if not t.startswith("_") and t not in FILLER]



def _draft_message(toks, site, ordn):
    """send hi message to priya sharma | now send hi message to the 1st chat
    | priya ki hi ani message pampu | priya sharma ki message pampu hi ani"""
    words = [t for t in toks]
    plain = [t for t in words if not t.startswith("_")]
    if "message" not in plain and "msg" not in plain:
        return None
    if not (set(plain) & {"send","pampu","pampandi","pampinchu","draft","write","type"} or "_put" in words):
        return None
    # Tanglish: ippudu 1st chat ki hi message ani send chey |
    #           priya ki hi message ani send chey
    if "ani" in plain and "ki" in plain and plain.index("ki") < plain.index("ani"):
        head = plain[:plain.index("ki")]
        mid = plain[plain.index("ki")+1:plain.index("ani")]
        text = " ".join(w for w in mid if w not in ("message","msg"))
        if ordn and any(w in ("chat","conversation") for w in head):
            return Intent("draft_message", {"name":"","n":ordn,
                                            "text":text or "hi","site":site})
        name = " ".join(w for w in head if w not in FILLER and w not in SITE_WORDS
                        and w not in ("chat","conversation"))
        if name and text:
            return Intent("draft_message", {"name":name.title(),"text":text,
                                            "site":site})
    # Tanglish: <name> ki <text> ani message pampu
    if "ani" in plain and "ki" in plain and plain.index("ki") < plain.index("ani"):
        name = " ".join(plain[:plain.index("ki")])
        text = " ".join(plain[plain.index("ani")+0:plain.index("ani")])  # placeholder
        text = " ".join(plain[plain.index("ki")+1:plain.index("ani")])
        name = " ".join(w for w in name.split() if w not in FILLER and w not in SITE_WORDS)
        if name and text:
            return Intent("draft_message", {"name":name.title(),"text":text,"site":site})
    # English: [now] send <text> message to [the] <nth chat|name>
    if "send" in plain or "draft" in plain or "write" in plain:
        try:
            mi = plain.index("message") if "message" in plain else plain.index("msg")
        except ValueError:
            return None
        verb_i = next((i for i,w in enumerate(plain) if w in ("send","draft","write")), 0)
        text = " ".join(w for w in plain[verb_i+1:mi] if w not in ("a","the","now"))
        rest = plain[mi+1:]
        if rest and rest[0] == "to":
            rest = rest[1:]
        rest = [w for w in rest if w not in ("the","now")]
        if ordn and any(w in ("chat","conversation","person","one") for w in rest):
            return Intent("draft_message", {"name":"","n":ordn,"text":text or "hi","site":site})
        name = " ".join(w for w in rest if w not in SITE_WORDS and w not in FILLER)
        if name:
            return Intent("draft_message", {"name":name.title(),"text":text,"site":site})
        if text:
            return Intent("draft_message", {"name":"","text":text,"site":site})
    return None

def _parse_tokens(toks: list[str]) -> Intent | None:
    has = set(toks)
    ordn = _ordinal(toks)
    content = _content(toks)
    app = next((APP_WORDS[t] for t in toks if t in APP_WORDS), None)
    site = next((SITE_WORDS[t] for t in toks if t in SITE_WORDS), None)
    section = None
    for t in toks:
        if t in SECTION_WORDS:
            section = SECTION_WORDS[t]; break
        if t.rstrip("s") in SECTION_WORDS and len(t) > 4:
            section = SECTION_WORDS[t.rstrip("s")]; break
    song = bool(has & SONGISH)
    verb_play = bool(has & {"_play"}) or ("_put" in has and (song or ordn))
    ctx_ref = "_andulo" in has
    imperative_open = bool(has & {"_open", "_close", "_play"})

    raw = " ".join(toks)
    # --- RC4: Chrome profile by name, NEVER a LinkedIn person
    if "chrome" in has and "profile" in has:
        words = [t for t in toks if t not in ("_open","_do","chrome","profile","with","lo","lone","in","the","now")]
        words = [w for w in words if not w.startswith("_")]
        if words:
            return Intent("chrome_profile", {"name": " ".join(words).title()})
    # --- RC5: Windows Settings actions, never Google
    if "settings" in has and ("wifi" in has or "wi" in has):
        return Intent("settings_wifi", {"on": "off" not in has})
    if "wifi" in has and has & {"on","off","_do","_open"}:
        return Intent("settings_wifi", {"on": "off" not in has})
    # --- RC5: "3rd tab lo linkedin open chey" = tab N, then navigate site
    if "tab" in has and ordn and site:
        return Intent("tab_site", {"n": ordn, "site": site})
    if "tab" in has and ordn and app:
        return Intent("tab_site", {"n": ordn, "app": app})
    # --- RC4: tab / browser control
    if "tab" in has or raw in ("refresh","reload","back","forward","go back","go forward"):
        if "new" in has: return Intent("tab", {"action":"new"})
        if "_close" in has: return Intent("tab", {"action":"close"})
        if "next" in has or "_next" in has: return Intent("tab", {"action":"next"})
        if "previous" in has or "prev" in has or "_prev" in has: return Intent("tab", {"action":"prev"})
        if "reopen" in has or "restore" in has: return Intent("tab", {"action":"reopen"})
        if ordn: return Intent("tab", {"action":"goto","n":ordn})
    if has & {"refresh","reload"}:
        return Intent("tab", {"action":"refresh"})
    if raw in ("back","go back","venakki","venakki vellu") or (has=={"back"}):
        return Intent("tab", {"action":"back"})
    if raw in ("forward","go forward","mundhuki"):
        return Intent("tab", {"action":"forward"})
    if "address" in has and "bar" in has:
        q = " ".join(x for x in content if x not in ("address","bar"))
        return Intent("tab", {"action":"address","query":q})
    # --- RC4: close a site/tab (youtube close chey), not "which app?"
    if "_close" in has and site and app is None:
        return Intent("close_site", {"site": site})
    # --- RC4: draft/send message, many phrasings
    dm = _draft_message(toks, site, ordn)
    if dm:
        return dm
    # --- RC4: click nth link/result/chat, or named link in current page
    if has & {"click","tap"}:
        kind_word = next((w for w in ("link","result","chat","button","video") if w in has), "")
        if ordn and kind_word:
            return Intent("click", {"target":"", "n":ordn, "kind":kind_word})
        target = " ".join(x for x in toks if not x.startswith("_") and x not in ("click","tap","button","link","yes"))
        if target:
            return Intent("click", {"target":target, "n":ordn, "kind":kind_word})
    _plain_join = " ".join(t for t in toks if not t.startswith("_"))
    if has & {"_open","_do"} and any(k in _plain_join.replace(" ","")
            for k in ("scorecard","livescore","indiamatch","indiamatches")) \
            and not site and app in (None, "chrome"):
        target = ("scorecard" if "score" in _plain_join and "card" in _plain_join
                  else "live scores" if "live" in _plain_join
                  else "india matches")
        return Intent("click", {"target": target, "kind": "link"})
    if "link" in has and has & {"_open","_do"}:
        if ordn:
            return Intent("click", {"target":"", "n":ordn, "kind":"link"})
        target = " ".join(x for x in content
                          if x not in ("link","chrome","ayina","open") and x not in APP_WORDS)
        if target:
            return Intent("click", {"target":target, "kind":"link"})
    # site + in-page target + show/live -> planner with live context
    if site and (set(toks) & _SHOW or "score" in toks) and "_open" not in has:
        rest=[t for t in toks if not t.startswith("_") and t not in SITE_WORDS
              and t not in ("lo","lone","chudu","chupi","show")]
        if rest:
            return Intent("plan", {})
    if "page" in toks and ("video" in toks) and has & {"_play","_do"}:
        return Intent("plan", {})
    if "settings" in toks and len([t for t in toks if not t.startswith("_")]) > 1:
        return Intent("plan", {})
    # --- RC4: live-info / show -> clean Google search, never chat refusal
    plain = [t for t in toks if not t.startswith("_")]
    if "_open" not in has and ((set(plain) & _SHOW) or (set(plain) & _LIVE and has & {"_search","_do","_q"} ) or
       (set(plain) & {"score","weather","news"} and not imperative_open)):
        q = clean_query(" ".join(plain))
        if q:
            return Intent("search", {"query":q, "site":None})

    # RC3 Jarvis intents -------------------------------------------------
    # screen question: answer from the actual foreground screen
    if ("see" in has or "screen" in has or "kanipistundi" in has
            or "kanipisthundi" in has) and not imperative_open:
        return Intent("screen", {"question": " ".join(toks)})
    # sign in to a site (in the exact Chrome profile)
    if has & {"signin", "login"} and site:
        return Intent("signin", {"site": site})
    # person/profile target: "alex example profile open chey"
    if "profile" in has and has & {"_open", "_do", "_search"}:
        name = " ".join(x for x in content
                        if x not in ("profile",) and x not in SITE_WORDS)
        if name:
            return Intent("open_profile", {"name": name.title(), "site": site or "linkedin"})
    # draft a message: "arun kumar ki hi bro ani message pampu"
    if section == "messages" and ("ani" in toks or "message" in toks) and \
            has & {"_do", "_put", "pampu", "pampandi", "send", "chey"}:
        pass  # handled below after section check ordering guard
    if "message" in toks and has & {"pampu", "pampandi", "send"}:
        before = toks[:toks.index("message")]
        name = " ".join(x for x in before if x not in FILLER and x not in ("ani",))
        text = ""
        if "ani" in before:
            head = before[:before.index("ani")]
            if "ki" in head:
                name = " ".join(x for x in head[:head.index("ki")] if x not in FILLER)
                text = " ".join(head[head.index("ki") + 1:])
            else:
                name = " ".join(x for x in head if x not in FILLER)
        if name:
            return Intent("draft_message", {"name": name.title(), "text": text,
                                            "site": site or "linkedin"})
    # scroll current page/app
    if "scroll" in has:
        direction = "up" if has & {"_up", "paiki", "paina"} else "down"
        return Intent("scroll", {"direction": direction})
    # click a visible thing: "message button click chey"
    if has & {"click", "tap"}:
        target = " ".join(x for x in content if x not in ("click", "tap", "button"))
        if target:
            return Intent("click", {"target": target})
    # "search for linkedin" = open LinkedIn; "search X in linkedin" = in-site
    if "_search" in has and site:
        q = clean_query(" ".join(x for x in content if x not in SITE_WORDS))
        if not q:
            return Intent("open_site", {"site": site})
        return Intent("site_search", {"query": q, "site": site})


    # confirmations
    if has <= {"_yes", "_do"} and "_yes" in has:
        return Intent("yes")
    if "_no" in has and len(toks) <= 2:
        return Intent("no")

    # volume
    if has & VOLUME or ((has & {"_up", "_down", "_mute", "_unmute"}) and not song
                        and not ordn and not (app or site)):
        nums = [int(t) for t in toks if t.isdigit()]
        if "_mute" in has:
            return Intent("volume", {"op": "mute"})
        if "_unmute" in has:
            return Intent("volume", {"op": "unmute"})
        if "_up" in has:
            return Intent("volume", {"op": "up", "amount": nums[0] if nums else 10})
        if "_down" in has:
            return Intent("volume", {"op": "down", "amount": nums[0] if nums else 10})
        if nums:
            return Intent("volume", {"op": "set", "amount": min(100, nums[0])})
        return Intent("volume", {"op": "ask"})

    # next / previous / pause while music context
    if "_next" in has and (song or len(toks) <= 3):
        return Intent("music_step", {"delta": +1})
    if "_prev" in has and (song or len(toks) <= 3):
        return Intent("music_step", {"delta": -1})
    if ("_pause" in has) and not (app or site) and (song or len(toks) <= 3):
        return Intent("music_pause")

    # question
    is_q = bool(has & {"_q", "_ante"})
    imperative = bool(has & {"_open", "_play", "_put", "_close", "_search", "_up", "_down"})
    if is_q and not imperative:
        topic = " ".join(_content(toks))
        return Intent("ask", {"topic": topic})

    # play a specific numbered result
    if ordn and (song or verb_play or "_put" in has or "_do" in has) and not site and not app:
        return Intent("play_nth", {"n": ordn})

    # play something
    if verb_play or ("_put" in has and content and not (app or site)):
        q = clean_query(" ".join(t for t in content if t not in SITE_WORDS and t not in APP_WORDS))
        return Intent("play", {"query": q.strip()})

    # search
    if "_search" in has:
        q = clean_query(" ".join(t for t in content if t not in SITE_WORDS))
        if site and not q:
            return Intent("open_site", {"site": site})
        return Intent("search", {"query": q.strip(), "site": site})

    # type exact text into current app/page: "hello ani type chey" / "type hello"
    if "type" in has:
        words=[t for t in toks if not t.startswith("_")]
        if "ani" in words:
            txt=" ".join(words[:words.index("ani")])
        else:
            txt=" ".join(words[words.index("type")+1:]) if "type" in words else ""
        if txt:
            return Intent("type_text", {"text":txt})
    # close
    if "_close" in has:
        return Intent("close", {"app": app or site})

    # open an app / site / section
    wants_open = "_open" in has or "_do" in has or "_put" in has
    if section and (site or ctx_ref or wants_open or len(content) <= 2) and not app:
        return Intent("section", {"site": site, "section": section, "ctx": ctx_ref})
    if app and (wants_open or len(content) <= 1):
        return Intent("open_app", {"app": app})
    if site and (wants_open or len(content) <= 1):
        return Intent("open_site", {"site": site})
    if "_open" in has:
        return Intent("open_any", {"target": " ".join(x for x in content if x not in ("option",))})
    return None


def parse(text: str) -> tuple[Intent, list[str]]:
    if is_complaint(text):
        return Intent("complaint", {"text": text.strip()}), tokens(text)
    # voice mishears of "chrome" in an open command: from/crom/krom open chey
    _w = _clean(text).split()
    if _w and _w[0] in ("from","crom","krom","krome","chrom") and \
            any(w in ("open","teruvu","teravu") for w in _w[1:]):
        return Intent("open_app", {"app": "chrome", "misheard": _w[0]}), tokens(text)
    # "open circkbuzz and check the live score": stay ON the site, never
    # turn the second half into a Google search.
    _m = re.match(r"^(?:open\s+)?(\w+)\s+and\s+(?:check|show|chudu|chupi)\s+"
                  r"(?:the\s+)?(.+)$", _clean(text))
    if _m and _m.group(1) in SITE_WORDS:
        site = SITE_WORDS[_m.group(1)]
        target = clean_query(_m.group(2)) or _m.group(2)
        return Intent("sequence", {"steps": [f"open {site}",
                                             f"open {target}"]}), tokens(text)
    # multi-step: "open cricbuzz and open the india matches"
    cleaned = _clean(text)
    if " and " in cleaned and "message" not in cleaned:
        parts = [p.strip() for p in cleaned.split(" and ") if p.strip()]
        if len(parts) >= 2:
            sub = [parse(p)[0] for p in parts]
            if all(i.kind not in ("chat","ask") for i in sub):
                return Intent("sequence", {"steps": parts}), tokens(text)
    toks = tokens(text)
    negated = "_neg" in toks
    work = [t for t in toks if t != "_neg"]
    intent = _parse_tokens(work)
    if intent is None:
        work2 = _fuzzy(work)
        if work2 != work:
            intent = _parse_tokens(work2)
            if intent:
                work = work2
    if intent is None:
        intent = Intent("chat", {"text": text.strip()})
    if negated:
        if intent.kind in ("chat", "ask", "yes", "no"):
            intent = Intent("cancel")
        else:
            intent.negated = True
    return intent, toks


def describe(intent: Intent) -> str:
    """Short English phrase used when a command is negated."""
    k, a = intent.kind, intent.args
    if k == "open_app":
        return f"open {APPS[a['app']][2]}"
    if k == "open_site":
        return f"open {SITES[a['site']]['name']}"
    if k in ("play", "play_nth"):
        return "play that"
    if k == "volume":
        return "change the volume"
    if k == "close":
        return "close it"
    if k == "open_profile":
        return f"open {a.get('name','that')} profile"
    if k == "draft_message":
        return "draft that message"
    if k == "scroll":
        return "scroll"
    if k == "chrome_profile":
        return f"open Chrome with {a.get('name','that')} profile"
    if k in ("open_any","click","tab","tab_site","settings_wifi","complaint",
             "close_site","type_text","sequence"):
        return "do that"
    return "do that"
