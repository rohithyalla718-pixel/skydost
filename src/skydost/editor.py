"""Single native edit-control insertion. Supports arbitrarily long & multiline text.
Never retries an uncertain write."""
from ctypes import wintypes as W
import ctypes as C
from .platform_base import PlatformError
from .pointer import check


def canonical(text):
    return text.replace('\r\n', '\n').replace('\r', '\n')


def insert_once(read, replace, text):
    old, start, end = read()
    data = old.encode("utf-16-le")
    if not 0 <= start <= end <= len(data) // 2:
        raise PlatformError("The editor selection is unavailable.")
    expected = data[:2 * start].decode("utf-16-le") + text + data[2 * end:].decode("utf-16-le")
    if read() != (old, start, end):
        raise PlatformError("The document or caret moved. Nothing inserted.")
    check()
    replace(text)
    return canonical(read()[0]) == canonical(expected)


def edit(p, st, text):
    import uiautomation as auto
    h = st.hwnd
    if p._target_hwnd() != h or p._title(h) != st.window_title:
        raise PlatformError("The Notepad window changed. Nothing inserted.")
    p.activate(h)
    if p._proc_image(h) != "notepad.exe":
        raise PlatformError("Please select the intended Notepad document.")
    u = p.user32
    panes = []

    @C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def child(c, _):
        buf = C.create_unicode_buffer(120)
        u.GetClassNameW(c, buf, 120)
        if buf.value.casefold() in ("edit", "richeditd2dpt", "richedit50w", "richedit20w") and u.IsWindowVisible(c):
            panes.append(c)
        return True

    u.EnumChildWindows(W.HWND(h), child, 0)
    if not panes:
        docs = [e for e in st.elements if e.role == 'Document' and not e.is_password and not e.meta.get('disabled')]
        if len(docs) == 1:
            _, root = p._uia_root()
            if not root:
                raise PlatformError('The Notepad document is unavailable.')
            node = root.DocumentControl(searchDepth=12)
            if not node.Exists(.4) or node.IsPassword or node.IsOffscreen or not node.IsEnabled:
                return False
            node.SetFocus()

            def read_doc():
                p.pointer.guard(h)
                if not node.HasKeyboardFocus or node.IsPassword or node.IsOffscreen:
                    raise PlatformError('Document focus changed.')
                try:
                    return node.GetTextPattern().DocumentRange.GetText(-1).rstrip('\r\n')
                except Exception:
                    return None

            before = read_doc()
            if not text:
                return False
            if (len(text) > 55 or '\n' in text or '\r' in text or '\t' in text) and hasattr(p, 'paste_text'):
                p.paste_text(text)
            else:
                p.type_text(text)
            after = read_doc()
            if after is None:
                return True
            if before is None:
                return canonical(text.strip()) in canonical(after)
            return canonical(text) in canonical(after) or canonical(after) == canonical(before + text)
    if len(panes) != 1:
        raise PlatformError("Select a single Notepad document and close Find or Replace.")
    c = panes[0]
    field = auto.ControlFromHandle(c)
    if field.IsPassword or not field.IsEnabled:
        raise PlatformError("Cannot edit a protected document.")
    field.SetFocus()
    u.GetWindowLongW.argtypes = [W.HWND, C.c_int]
    if u.GetWindowLongW(c, -16) & 0x820:
        raise PlatformError("The document is protected or read-only.")
    send = u.SendMessageTimeoutW
    send.argtypes = [W.HWND, W.UINT, C.c_size_t, C.c_void_p, W.UINT, W.UINT, C.POINTER(C.c_size_t)]
    send.restype = C.c_ssize_t

    def msg(code, w=0, l=None):
        check()
        p.pointer.guard(h)
        if auto.GetFocusedControl().NativeWindowHandle != c:
            raise PlatformError("The editor lost focus. Inspect the document before repeating.")
        result = C.c_size_t()
        if not send(c, code, w, l, 2, 1200, C.byref(result)):
            raise PlatformError("Notepad did not respond. Inspect the document before repeating.")
        return result.value

    def read():
        length = msg(14)
        if length > 5_000_000:
            raise PlatformError("The document is too large to verify safely.")
        buf = C.create_unicode_buffer(length + 2)
        msg(13, len(buf), buf)
        start, end = W.DWORD(), W.DWORD()
        msg(0xB0, C.addressof(start), C.byref(end))
        return buf.value, start.value, end.value

    norm_text = text.replace('\r\n', '\n').replace('\n', '\r\n')
    return insert_once(read, lambda s: msg(0xC2, 1, C.create_unicode_buffer(s)), norm_text)
