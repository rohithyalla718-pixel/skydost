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
    '[contenteditable=""],[role="button"],[role="link"],[role="listitem"],' +
    '[role="option"],[role="tab"],[role="menuitem"]';
  const out = [];
  let n = 0;
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    if (r.width < 2 || r.height < 2 || style.visibility === 'hidden' ||
        style.display === 'none') continue;
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    const isPw = tag === 'input' && type === 'password';
    const label = (el.getAttribute('aria-label') || el.innerText ||
      el.value || el.getAttribute('placeholder') || el.title || '')
      .replace(/\s+/g, ' ').trim().slice(0, 160);
    if (!label && tag !== 'input' && tag !== 'textarea') continue;
    const id = 'sd' + (++n);
    el.setAttribute('data-skydost-id', id);
    let role = el.getAttribute('role') || '';
    if (!role) role = tag === 'a' ? 'Link' : tag === 'button' ? 'Button'
      : (tag === 'input' || tag === 'textarea' || el.isContentEditable)
        ? 'Edit' : 'Text';
    else role = role.charAt(0).toUpperCase() + role.slice(1);
    out.push({id, label, role, tag, type,
      href: el.href || '',
      placeholder: el.getAttribute('placeholder') || '',
      aria: el.getAttribute('aria-label') || '',
      value: isPw ? '' : String(el.value ?? el.innerText ?? '')
        .replace(/\s+/g, ' ').trim().slice(0, 200),
      is_password: isPw,
      rect: [Math.round(r.left), Math.round(r.top),
             Math.round(r.right), Math.round(r.bottom)]});
    if (out.length >= 300) break;
  }
  return JSON.stringify({url: location.href, title: document.title,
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


class CDP:
    """One Chrome instance's debugging endpoint (localhost only)."""

    def __init__(self, port: int):
        self.port = int(port)
        self._id = 0

    # ------------------------------------------------------------ targets
    def targets(self, timeout: float = 2.0) -> list[dict]:
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{self.port}/json/list",
                    timeout=timeout) as r:
                data = json.loads(r.read(1_000_000).decode("utf-8", "replace"))
            return [t for t in data if t.get("type") == "page"]
        except Exception:
            return []

    def alive(self) -> bool:
        return bool(self.targets(timeout=1.0))

    def active_target(self, title_hint: str = "") -> dict | None:
        pages = self.targets()
        if not pages:
            return None
        if title_hint:
            hint = title_hint.lower().replace(" - google chrome", "").strip()
            for t in pages:
                if hint and hint[:24] in (t.get("title") or "").lower():
                    return t
        # Chrome lists the most recently used page first in practice.
        return pages[0]

    # --------------------------------------------------------------- calls
    def call(self, target: dict, method: str, params: dict | None = None,
             timeout: float = 5.0):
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

    def evaluate(self, target: dict, expression: str, timeout: float = 5.0):
        res = self.call(target, "Runtime.evaluate",
                        {"expression": expression, "returnByValue": True,
                         "awaitPromise": True}, timeout=timeout)
        try:
            return res["result"].get("value")
        except Exception:
            return None

    # ------------------------------------------------------------- actions
    def snapshot(self, title_hint: str = "") -> dict | None:
        """{url,title,elements:[...]} from the live DOM, or None."""
        target = self.active_target(title_hint)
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

    def click(self, element_id: str, title_hint: str = "") -> bool:
        target = self.active_target(title_hint)
        if not target or not element_id:
            return False
        js = ("(() => { const el = document.querySelector("
              f"'[data-skydost-id=\"{element_id}\"]');"
              " if (!el) return false;"
              " el.scrollIntoView({block:'center'}); el.focus?.();"
              " el.click(); return true; })()")
        return self.evaluate(target, js) is True

    def click_xy(self, x: int, y: int, title_hint: str = "") -> bool:
        target = self.active_target(title_hint)
        if not target:
            return False
        for kind in ("mousePressed", "mouseReleased"):
            if self.call(target, "Input.dispatchMouseEvent",
                         {"type": kind, "x": x, "y": y, "button": "left",
                          "clickCount": 1}) is None:
                return False
        return True

    def type_into(self, element_id: str, text: str,
                  title_hint: str = "") -> bool:
        """Focus the exact element, insert text, return verified value."""
        target = self.active_target(title_hint)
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

    def navigate(self, url: str, title_hint: str = "") -> bool:
        target = self.active_target(title_hint)
        if not target:
            return False
        return self.call(target, "Page.navigate", {"url": url}) is not None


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
