"""Chrome DevTools Protocol client (stdlib only) — RC5 live browse/monitor core.

Why CDP: on the real laptop, Windows UI Automation only exposed Chrome's
window controls (Minimize/Maximize/Back/Forward), never the page links,
chats or message box, so every in-page action failed.  Chrome launched with
--remote-debugging-port=<localhost port> --force-renderer-accessibility
exposes the real DOM instead: SkyDost reads links/buttons/inputs with rects,
clicks/types by element identity, and verifies URL/title/DOM change.

No third-party dependency: HTTP /json endpoints via urllib, and a minimal
RFC 6455 websocket client (masked client frames, fragmentation, ping/pong)
implemented here.  Everything is bounded by socket timeouts; every failure
returns None/False so callers can fall back to UIA/vision/keyboard.
Localhost only — the port is never exposed off the machine.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import urllib.request

# JS run in the page: collect visible interactive elements, tag each with a
# stable data-skydost-id so click/type can address the exact node later.
DOM_SNAPSHOT_JS = r"""
(() => {
  const sel = 'a[href],button,input,textarea,select,[contenteditable="true"],' +
    '[contenteditable=""],[contenteditable="plaintext-only"],[role="button"],[role="link"],[role="listitem"],' +
    '[role="option"],[role="tab"],[role="menuitem"],[role="textbox"],[role="searchbox"],[role="checkbox"],[role="switch"]';
  const out = [];
  let n = 0;
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    if (r.bottom<=0 || r.top>=innerHeight || r.right<=0 || r.left>=innerWidth)continue;
    if (r.width < 2 || r.height < 2 || style.visibility === 'hidden' ||
        style.display === 'none') continue;
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    const _host = (location.hostname || '').toLowerCase();
    const _path = (location.pathname || '').toLowerCase();
    const _isPrivateMsgHost = /(?:^|\.)(?:web\.whatsapp\.com|web\.telegram\.org|mail\.google\.com|outlook\.live\.com|outlook\.office\.com|mail\.yahoo\.com|mail\.proton\.me|messenger\.com|teams\.microsoft\.com|discord\.com|slack\.com)$/.test(_host) || /\/(?:messaging|direct|messages)\b/.test(_path);
    const _isSecurityHost = /(?:bitwarden|1password|lastpass|dashlane|digilocker|uidai|incometax|onlinesbi|hdfcbank|icicibank|axisbank|kotak|netbanking|paytm|phonepe|razorpay|stripe|paypal|accounts\.google\.com|login\.microsoftonline|login\.live\.com)/.test(_host) || /\/(?:login|signin|sign-in|checkout|payment|otp|2fa)\b/.test(_path);
    const isPw = tag === 'input' && type === 'password';
    const host = location.hostname || '';
    const ai = /(?:^|\.)(?:chatgpt\.com|chat\.openai\.com|claude\.ai|gemini\.google\.com|perplexity\.ai|deepseek\.com|copilot\.microsoft\.com|grok\.com|aistudio\.google\.com)$/.test(host);
    const isWa = host==='web.whatsapp.com';
    const rawAria = (el.getAttribute('aria-label') || el.getAttribute('title') || '').trim();
    const waSend = isWa && el.closest('#main footer') && el.matches('button,[role=button]') && (
        el.matches('[data-testid="send"],[data-testid="compose-btn-send"],button[data-tab="11"]') ||
        !!el.querySelector('[data-icon="send"],[data-icon="wds-ic-send-filled"],[data-icon="send-filled"],[data-icon*="send"]') ||
        /\bsend\b/i.test(rawAria));
    const aiSend = ai && el.matches('button,[role=button]') && (
        el.matches('[data-testid="send-button"],[data-testid*="send"],button[type="submit"]') ||
        /^(?:send|send message|send prompt|submit|ask)$/i.test(rawAria));
    const isVoiceCall = el.matches('button,[role=button]') && (
        (isWa && el.closest('#main header') && (!!el.querySelector('[data-icon*="audio-call"],[data-icon*="voice-call"],[data-icon="call"]') || /\b(?:voice|audio) call\b/i.test(rawAria))) ||
        (!isWa && /^(?:voice|audio|start voice|start audio) call\b|^call\b/i.test(rawAria) && !/\bvideo\b/i.test(rawAria)));
    const isVideoCall = el.matches('button,[role=button]') && (
        (isWa && el.closest('#main header') && (!!el.querySelector('[data-icon*="video-call"],[data-icon="video"]') || /\bvideo call\b/i.test(rawAria))) ||
        (!isWa && /\b(?:video call|start video|start video call)\b/i.test(rawAria)));
    const isAttach = el.matches('button,[role=button],label') && (
        (isWa && el.closest('#main footer') && (!!el.querySelector('[data-icon*="attach"],[data-icon*="plus"],[data-icon*="clip"]') || /\b(?:attach|add file|plus)\b/i.test(rawAria))) ||
        (!isWa && (!!el.querySelector('[data-icon*="attach"],[data-icon*="clip"]') || /\b(?:attach(?: files?)?|upload(?: files?| photos?| media| document| from computer)?|add (?:files?|photos?|images?|media|attachment)|insert (?:image|file|photo))\b/i.test(rawAria) || (ai && el.matches('[data-testid*="upload"],[data-testid*="attach"],[data-testid*="composer-plus"]')))));
    const isWaSearch = isWa && !!el.closest('#side') && !el.closest('#pane-side') && (tag==='input' || el.isContentEditable) && !el.querySelector('input,[contenteditable="true"],[contenteditable=""]');
    const isWaComposer = isWa && el.isContentEditable && (!!el.closest('#main footer') || el.matches('[data-testid="conversation-compose-box-input"]')) && !el.querySelector('[contenteditable="true"],[contenteditable=""]');
    const aiComposer = ai && (el.id==='prompt-textarea' || (el.isContentEditable && (tag==='div'||tag==='p')) || tag==='textarea') && !/search/i.test(rawAria);
    const aria = isWaSearch ? (rawAria || 'Search or start a new chat') :
        (isWaComposer || aiComposer) ? (rawAria || 'Type a message') :
        (waSend || aiSend) ? 'Send' :
        isVideoCall ? 'Video call' :
        isVoiceCall ? 'Voice call' :
        isAttach ? (rawAria || 'Attach') :
        (el.getAttribute('aria-label') || '');
    const ph = el.getAttribute('placeholder') ||
      el.getAttribute('data-placeholder') || el.getAttribute('aria-placeholder') ||
      (el.isContentEditable && isWa && (el.closest('#main footer') || el.matches('[data-testid="conversation-compose-box-input"]')) ? 'Type a message' : '') ||
      (aiComposer ? 'Type a prompt' : '');
    const label = isPw ? "" : (aria || ph || el.getAttribute('data-lexical-placeholder') || el.innerText || el.value || el.title || '')
      .replace(/\s+/g, ' ').trim().slice(0, 160);
    if (!label && tag !== 'input' && tag !== 'textarea') continue;
    ++n;
    const prev=el.getAttribute('data-skydost-id')||'';
    const id = /^sd[0-9]+-[a-z0-9]+$/.test(prev) ? prev : 'sd'+n+'-'+Math.random().toString(36).slice(2);
    if(prev!==id) el.setAttribute('data-skydost-id', id);
    let role = el.getAttribute('role') || '';
    if (!role) role = tag === 'a' ? 'Link' : tag === 'button' ? 'Button'
      : (tag === 'input' || tag === 'textarea' || el.isContentEditable)
        ? 'Edit' : 'Text';
    else role = role.charAt(0).toUpperCase() + role.slice(1);
    const inNav = !!el.closest('header,nav,footer,[role="navigation"],[role="banner"]');
    const mainResult = tag === 'a' && !!(
      el.querySelector('h3') || el.closest('#search,#rso,#main') &&
      el.querySelector('h3,h2'));
    let kind = '';
    const conv = el.closest('[class*="msg-conversation"],[class*="conversation-list"],' +
      '[data-testid*="chat"],[aria-label*="conversation" i]');
    const isWaClear = isWa && !!el.closest('#side') && !el.closest('#pane-side') && el.matches('button,[role=button]') && (
        !!el.querySelector('[data-icon="x-alt"],[data-icon="x"],[data-icon="cancel"],[data-icon="x-viewer"],[data-testid="x-alt"]') ||
        /\b(?:cancel search|clear search|clear)\b/i.test(rawAria));
    if (waSend || aiSend) kind = 'send';
    else if (isWaClear) kind = 'clear_search';
    else if (isWaSearch) kind = 'search';
    else if (isVideoCall) kind = 'video_call';
    else if (isVoiceCall) kind = 'voice_call';
    else if (isAttach) kind = 'attach';
    else if (isWaComposer || aiComposer) kind = 'composer';
    else if (!inNav && conv && (role==='Listitem'||el.matches('[data-testid=cell-frame-container],.msg-conversation-listitem')))
      kind = 'chat';
    else if (inNav) kind = 'nav';
    let person='', identity='';
    if(!inNav && ['Listitem','Option','Button','Link','Treeitem'].includes(role)){
      const addr=el.getAttribute('data-email')||el.getAttribute('email')||'';
      const n=el.querySelector('[data-display-name],[data-contact-name],[dir="auto"][title]');
      const email=(el.innerText||'').match(/[\w.+-]+@[\w.-]+\.\w+/);
      identity=addr || (email?email[0]:'');
      person=el.getAttribute('data-display-name') || (n && (n.title||n.innerText)) ||
        (identity ? (el.innerText||'').split(identity)[0].trim().replace(/<$/,'').trim():'');
    }
    out.push({id, label, role, tag, type, kind,person,identity,disabled:!!el.disabled || el.getAttribute('aria-disabled')==='true',
      focused: document.activeElement===el, selected: el.matches('[aria-selected=true],[aria-current=page]'),
      nav: inNav, main_result: mainResult,
      href: el.href || '', placeholder: ph, aria,
      value: (isPw || _isSecurityHost || (el.isContentEditable && !el.textContent && !el.querySelector('img'))) ? '' : String(el.value ?? el.innerText ?? '').replace(/\u00a0/g, ' ').replace(/[ \t]*\n+$/g, '').trim().slice(0,50000),
      is_password: isPw,
      rect: [Math.round(r.left), Math.round(r.top),
             Math.round(r.right), Math.round(r.bottom)]});
    if (out.length >= 420) break;
  }
  // LinkedIn/WhatsApp conversation rows are often plain divs: add them.
  if (/messaging|whatsapp/.test(location.href)) {
    const rows = document.querySelectorAll(
      'li[class*="msg-conversation"],[class*="msg-conversation-card"],' +
      '[data-testid="cell-frame-container"],#pane-side [role="row"],#pane-side [role="listitem"],#pane-side [role="gridcell"],#pane-side [role="button"]');
    const claimed=new Set();
    for (const el of rows) {
      if(el.closest('[aria-hidden=true]'))continue;
      if(el.matches('#pane-side [role=row]') && el.querySelector('[data-testid=cell-frame-container]'))continue;
      if(location.hostname==='web.whatsapp.com' && el.matches('#pane-side [role=gridcell],#pane-side [role=button]') && el.closest('[data-testid=cell-frame-container],[role=listitem]'))continue;
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) continue;
      let nameEl = el.querySelector('[data-testid="cell-frame-title"] span[dir="auto"][title],[data-testid="cell-frame-title"] span[title],[data-testid="cell-frame-title"] span[dir="auto"],[class*="participant-names"],[class*="conversation-card__name"]');
      if(!nameEl){
        for(const cand of el.querySelectorAll('span[dir="auto"][title],span[title]')){
          if(cand.closest('[data-testid="cell-frame-secondary"]'))continue;
          const ct=(cand.title||cand.innerText||'').trim();
          if(ct && !/(?:are|is) also in this group/i.test(ct)){nameEl=cand;break;}
        }
      }
      if(location.hostname==='web.whatsapp.com'){
        if(!nameEl || claimed.has(nameEl) || r.bottom<=0 || r.top>=innerHeight || r.left>=innerWidth || r.right<=0)continue;
        claimed.add(nameEl);
        for(const item of out){
          if(!item.id)continue;
          const child=document.querySelector('[data-skydost-id="'+item.id+'"]');
          if(child && child!==el && el.contains(child))item.nav=true;
        }
      }
      const label = ((nameEl && (nameEl.title || nameEl.innerText)) ||
        el.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 80);
      if (!label) continue;
      if(location.hostname==='web.whatsapp.com'){
        const dupRow=out.find(e=>e.kind==='chat' && e.label===label && Array.isArray(e.rect) && e.rect.length===4 && Math.abs(e.rect[1]-Math.round(r.top))<=14 && Math.abs(e.rect[0]-Math.round(r.left))<=24);
        if(dupRow)continue;
      }
      const prior=out.find(e=>e.id===el.getAttribute('data-skydost-id'));
      if(prior){prior.kind='chat';prior.role='ListItem';prior.nav=false;prior.person=label;continue;}
      ++n;
    const prev=el.getAttribute('data-skydost-id')||'';
    const id = /^sd[0-9]+-[a-z0-9]+$/.test(prev) ? prev : 'sd'+n+'-'+Math.random().toString(36).slice(2);
      if(prev!==id) el.setAttribute('data-skydost-id', id);
      out.push({id, label, role: 'ListItem', tag: el.tagName.toLowerCase(),
        type: '', kind: 'chat', nav: false, main_result: false, href: el.href||'',
        placeholder: '', aria: '', value: '', is_password: false,
        rect: [Math.round(r.left), Math.round(r.top),
               Math.round(r.right), Math.round(r.bottom)]});
    }
  }
  if(document.body){
    const found=new Set();
    function evidence(selector,kind){
      for(const el of document.querySelectorAll(selector)){
        if(found.has(el))continue;
        const r=el.getBoundingClientRect();
        if(!r.width||!r.height||r.bottom<0||r.right<0||r.top>=innerHeight||r.left>=innerWidth||el.closest('[aria-hidden=true]'))continue;
        const identity=el.getAttribute('data-hovercard-id')||el.getAttribute('data-email')||el.getAttribute('email')||'';
        const label=(el.getAttribute('data-display-name')||el.title||el.innerText||el.getAttribute('aria-label')||'').trim();
        if(!label)continue;
        found.add(el);
        out.push({label,role:kind==='header'?'Heading':'Text',kind,identity,person:kind==='recipient'?label.split('<')[0].trim():'',rect:[r.left,r.top,r.right,r.bottom]});
      }
    }
    if(location.hostname==='mail.google.com')evidence('[role=dialog] [data-hovercard-id][role=option], [role=dialog] [email], [data-hovercard-id][data-name][role=option]','recipient');
    if(location.hostname==='web.whatsapp.com'){
      const mh=document.querySelector('#main header');
      if(mh){
        const subRe=/^(?:last seen|online|typing|recording|click here|tap here|business account|official business|select messages|\d+\s+participants?|you|.+?,)/i;
        let tEl=mh.querySelector('[data-testid="conversation-info-header-chat-title"]');
        if(!tEl){
          for(const c of mh.querySelectorAll('span[dir="auto"][title],span[dir="auto"],div[role="button"] span')){
            const txt=(c.title||c.innerText||'').trim();
            const cr=c.getBoundingClientRect();
            if(txt && cr.width>18 && cr.height>4 && !c.closest('[data-testid="avatar"]') && !subRe.test(txt) && !c.closest('[aria-hidden=true]')){tEl=c;break;}
          }
        }
        const _txtWithEmoji = el => {
          const direct = (el.title || '').replace(/\s+/g, ' ').trim();
          if (direct) return direct;
          let acc = '';
          for (const nd of el.childNodes) {
            if (nd.nodeType === 3) acc += nd.textContent || '';
            else if (nd.nodeType === 1) acc += (nd.tagName === 'IMG' ? (nd.alt || '') : (nd.innerText || ''));
          }
          return (acc || el.innerText || '').split('\n')[0].replace(/\s+/g, ' ').trim();
        };
        if(!tEl){
          for(const btn of mh.querySelectorAll('div[role="button"],button')){
            const bl=(btn.getAttribute('aria-label')||'').trim();
            if(/profile details|call|video|search|menu/i.test(bl))continue;
            const txt=_txtWithEmoji(btn);
            const br=btn.getBoundingClientRect();
            if(txt && br.width>24 && br.height>10 && !subRe.test(txt)){tEl=btn;break;}
          }
        }
        if(tEl){
          const tr=tEl.getBoundingClientRect();
          const tLabel=_txtWithEmoji(tEl);
          if(tLabel && tr.width>0 && tr.height>0){
            found.add(tEl);
            out.push({label:tLabel,role:'Heading',kind:'header',identity:'',person:'',rect:[Math.round(tr.left),Math.round(tr.top),Math.round(tr.right),Math.round(tr.bottom)]});
          }
        }
      }
    } else {
      evidence('.msg-thread__link-to-profile,.msg-thread__top-card h2,.msg-convo-wrapper__title,[data-chat-header],[data-testid=conversation-info-header-chat-title],main header h1,main header h2,[role=main] header [role=heading],[data-testid=chat-title],[data-tid=chat-header-title],[data-qa=channel_name],.chat-info .peer-title','header');
    }
    if(/(?:^|\.)(?:chatgpt\.com|chat\.openai\.com|claude\.ai|gemini\.google\.com|perplexity\.ai|deepseek\.com|copilot\.microsoft\.com|grok\.com)$/.test(location.hostname||''))evidence('[data-message-author-role="user"] .whitespace-pre-wrap,[data-testid="user-message"],user-query .query-text,.user-message,.prose-user','outgoing');
    evidence('#main .message-out .selectable-text,#main .message-out [data-testid="msg-text"],#main [data-testid="msg-container"] .message-out .copyable-text,[data-outgoing=true] [dir=auto],[data-message-direction=outgoing],.message.is-out .text-content,.msg-s-message-group--is-self .msg-s-event-listitem__body,[data-testid=outgoing-message],[data-is-own-message=true] [role=paragraph]','outgoing');
  }
  // RC30 Privacy Shield: never crawl visible chat/banking prose on private messaging or security pages.
  if(typeof document.createTreeWalker==='function' && !_isPrivateMsgHost && !_isSecurityHost){
    const walk=document.createTreeWalker(document.body,4);
    let node, budget=1800;
    const used=new Set();
    while((node=walk.nextNode()) && --budget && out.length<620){
      const el=node.parentElement;
      if(!el || used.has(el) || !node.textContent.trim() || el.closest(sel+',script,style,noscript,[aria-hidden=true]') || el.querySelector(sel))continue;
      used.add(el);
      const r=el.getBoundingClientRect();
      if(r.width<2 || r.height<2 || r.top>=innerHeight || r.left>=innerWidth || r.bottom<=0 || r.right<=0 || getComputedStyle(el).visibility!=='visible')continue;
      const label=(el.innerText||'').trim().slice(0,2048);
      if(!label)continue;
      const prev=el.getAttribute('data-skydost-id')||'';
      const id=/^sd[0-9]+-[a-z0-9]+$/.test(prev)?prev:'sd'+(++n)+'-'+Math.random().toString(36).slice(2);
      if(prev!==id)el.setAttribute('data-skydost-id',id);
      out.push({id,label,role:'Text',kind:'prose',rect:[r.left,r.top,r.right,r.bottom].map(Math.round)});
    }
  }
  return JSON.stringify({viewport:[innerWidth,innerHeight,window.devicePixelRatio||1],url: location.href, title: document.title, scrollY: window.scrollY,
                         elements: out});
})()
"""


def _ws_connect(ws_url: str, timeout: float = 4.0):
    """Minimal websocket client handshake. Returns socket or None."""
    try:
        # ws://127.0.0.1:PORT/devtools/page/ID
        rest = ws_url.split("://", 1)[1]
        hostport, _, path = rest.partition("/")
        host, _, port = hostport.partition(":")
        if host not in ("127.0.0.1","localhost"):return None
        sock = socket.create_connection((host, int(port or 80)), timeout=timeout)
        sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\n"
               "Upgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        sock.sendall(req.encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = sock.recv(4096)
            if not chunk:
                sock.close(); return None
            resp += chunk
            if len(resp) > 65536:
                sock.close(); return None
        if b" 101" not in resp.split(b"\r\n", 1)[0]:
            sock.close(); return None
        accept = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        if accept.encode() not in resp:
            sock.close(); return None
        return sock
    except Exception:
        return None


def _ws_send(sock, payload: bytes) -> bool:
    try:
        mask = os.urandom(4)
        header = bytearray([0x81])                    # FIN + text
        ln = len(payload)
        if ln < 126:
            header.append(0x80 | ln)
        elif ln < 65536:
            header.append(0x80 | 126); header += struct.pack(">H", ln)
        else:
            header.append(0x80 | 127); header += struct.pack(">Q", ln)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        sock.sendall(bytes(header) + mask + masked)
        return True
    except Exception:
        return False


def _recv_exact(sock, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("websocket closed")
        buf += chunk
    return buf


def _ws_recv(sock) -> str | None:
    """One complete text message (handles fragmentation + ping)."""
    data = b""
    try:
        while True:
            h = _recv_exact(sock, 2)
            fin, opcode = h[0] & 0x80, h[0] & 0x0F
            ln = h[1] & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", _recv_exact(sock, 2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", _recv_exact(sock, 8))[0]
            payload = _recv_exact(sock, ln) if ln else b""
            if opcode == 0x9:                          # ping -> pong
                mask = os.urandom(4)
                frame = bytes([0x8A, 0x80 | min(len(payload), 125)]) + mask + \
                    bytes(b ^ mask[i % 4] for i, b in enumerate(payload[:125]))
                sock.sendall(frame)
                continue
            if opcode == 0x8:                          # close
                return None
            data += payload
            if fin:
                return data.decode("utf-8", "replace")
    except Exception:
        return None


_DEAD_PORTS: dict[int, float] = {}

class CDP:
    """One Chrome instance's debugging endpoint (localhost only)."""

    def __init__(self, port: int):
        self.port = int(port)
        self._id = 0

    # ------------------------------------------------------------ targets
    def targets(self, timeout: float = 0.35) -> list[dict]:
        import time as _t
        if _DEAD_PORTS.get(self.port, 0.0) > _t.monotonic():
            return []
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{self.port}/json/list",
                    timeout=timeout) as r:
                data = json.loads(r.read(1_000_000).decode("utf-8", "replace"))
            _DEAD_PORTS.pop(self.port, None)
            return [t for t in data if t.get("type") == "page"]
        except Exception:
            _DEAD_PORTS[self.port] = _t.monotonic() + 8.0
            return []

    def alive(self) -> bool:
        return bool(self.targets(timeout=0.35))

    def active_target(self, title_hint: str = "", url_hint: str = "") -> dict | None:
        """The tab the user is actually on. RC5 picked pages[0] and acted
        on a New Tab / extension page. Score by exact title + URL match;
        New Tab / chrome:// / extension pages only when the hint says so."""
        pages = self.targets(timeout=1.0)
        if not pages:
            return None
        hint = (title_hint or "").lower().replace(" - google chrome", "").strip()
        uh = (url_hint or "").lower()
        def score(t):
            title = (t.get("title") or "").lower()
            url = (t.get("url") or "").lower()
            s = 0
            if hint and title == hint:
                s += 100
            elif hint and hint[:40] in title:
                s += 60
            elif hint and title and title[:40] in hint:
                s += 40
            if uh and url == uh:
                s += 100
            elif uh and uh.split("?")[0] in url:
                s += 50
            if url.startswith("http"):
                s += 10
            if url.startswith(("chrome://", "chrome-extension://", "devtools://",
                               "about:")) or title in ("new tab", "extensions"):
                s -= 50
                if hint and hint in title:
                    s += 80          # user really is on that page
            return s
        pages.sort(key=score, reverse=True)
        if hint or uh:
            matches=[t for t in pages if (uh and t.get('url','').lower()==uh) or
                     (t.get('title') and (hint==t['title'].lower() or hint.startswith(t['title'].lower()+' - ')))]
            if len(matches)!=1:return None
            return matches[0]
        return pages[0] if len(pages)==1 else None

    def tab_urls(self) -> list[str]:
        return [t.get("url") or "" for t in self.targets(timeout=1.0)]

    # --------------------------------------------------------------- calls
    def call(self, target: dict, method: str, params: dict | None = None,
             timeout: float = 2.5):
        ws_url = (target or {}).get("webSocketDebuggerUrl") or ""
        if not ws_url:
            return None
        sock = _ws_connect(ws_url, timeout=timeout)
        if sock is None:
            return None
        try:
            self._id += 1
            mid = self._id
            if not _ws_send(sock, json.dumps(
                    {"id": mid, "method": method,
                     "params": params or {}}).encode()):
                return None
            for _ in range(50):                        # skip events
                msg = _ws_recv(sock)
                if msg is None:
                    return None
                try:
                    data = json.loads(msg)
                except Exception:
                    continue
                if data.get("id") == mid:
                    if "error" in data:
                        return None
                    return data.get("result")
            return None
        finally:
            try:
                sock.close()
            except Exception:
                pass

    def evaluate(self, target: dict, expression: str, timeout: float = 2.5):
        res = self.call(target, "Runtime.evaluate",
                        {"expression": expression, "returnByValue": True,
                         "awaitPromise": True}, timeout=timeout)
        try:
            return res["result"].get("value")
        except Exception:
            return None

    # ------------------------------------------------------------- actions
    def snapshot(self, title_hint: str = "", url_hint: str = "") -> dict | None:
        """{url,title,elements:[...]} from the live DOM, or None."""
        target = self.active_target(title_hint, url_hint)
        if not target:
            return None
        raw = self.evaluate(target, DOM_SNAPSHOT_JS)
        if not raw:
            return None
        try:
            data = json.loads(raw)
            data["target"] = target
            return data
        except Exception:
            return None

    def type_into(self, element_id: str, text: str,
                  title_hint: str = "", url_hint: str = "") -> bool:
        """Focus the exact element, insert text, return verified value."""
        target = self.active_target(title_hint, url_hint)
        if not target or not element_id:
            return False
        focus_js = ("(() => { const el = document.querySelector("
                    f"'[data-skydost-id=\"{element_id}\"]');"
                    " if (!el) return false;"
                    " el.scrollIntoView({block:'center'}); el.focus();"
                    " return document.activeElement === el; })()")
        if self.evaluate(target, focus_js) is not True:
            return False
        if self.call(target, "Input.insertText", {"text": text}) is None:
            return False
        read_js = ("(() => { const el = document.querySelector("
                   f"'[data-skydost-id=\"{element_id}\"]');"
                   " if (!el) return '';"
                   " return String(el.value ?? el.innerText ?? ''); })()")
        value = self.evaluate(target, read_js)
        return isinstance(value, str) and text in value

    def activate(self, target: dict) -> bool:
        try:
            tid = (target or {}).get("id") or ""
            if not tid:
                return False
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{self.port}/json/activate/{tid}",
                    timeout=1.0) as r:
                return r.status == 200
        except Exception:
            return False

    def navigate(self, url: str, title_hint: str = "", url_hint: str = "") -> bool:
        target = self.active_target(title_hint, url_hint)
        if not target:
            return False
        from .pointer import check
        if self.evaluate(target,"document.visibilityState==='visible' && document.hasFocus()",timeout=.65) is not True:return False
        check()
        result=self.call(target,"Page.navigate",{"url":url})
        return isinstance(result,dict) and not result.get("errorText")


def pick_free_port(preferred: int = 9222) -> int:
    """Preferred CDP port if free (or already ours), else first free nearby."""
    for port in [preferred] + list(range(9223, 9240)):
        if CDP(port).alive():
            return port
        try:
            with socket.socket() as s:
                s.bind(("127.0.0.1", port))
            return port
        except OSError:
            continue
    return preferred
