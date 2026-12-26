"""Window chrome is separate from site links. No guessed caption coordinates."""
import ctypes as C
from ctypes import wintypes as W
import time,re
from .pointer import check,log,center
from .screen import Element
from .platform_base import PlatformError

INDEX={'minimize':2,'maximize':3,'restore':3,'close':5}
HIT={'minimize':8,'maximize':9,'restore':9,'close':20}
class TitleInfo(C.Structure):
    _fields_=[('cbSize',W.DWORD),('bar',W.RECT),('states',W.DWORD*6),('rects',W.RECT*6)]

def query(u,h,code,l):
    result=C.c_size_t()
    send=u.SendMessageTimeoutW
    send.argtypes=[W.HWND,W.UINT,C.c_size_t,C.c_void_p,W.UINT,W.UINT,C.POINTER(C.c_size_t)]
    send.restype=C.c_ssize_t
    if not send(h,code,0,l,2,160,C.byref(result)):return None
    return result.value

def native(u,h,action):
    info=TitleInfo()
    info.cbSize=C.sizeof(info)
    if query(u,h,0x33F,C.byref(info)) is None:return
    i=INDEX[action]
    if info.states[i] & (1|0x8000|0x10000):return
    r=info.rects[i]
    if r.right<=r.left or r.bottom<=r.top:return
    return (r.left,r.top,r.right,r.bottom)

def test_hit(u,h,point):
    x,y=point
    return query(u,h,0x84,(x&65535)|((y&65535)<<16))

def resolve(p,h,action):
    p.pointer.guard(h)
    rect=native(p.user32,h,action)
    if rect and test_hit(p.user32,h,center(rect))==HIT[action]:
        return Element(action.title(),"Button",rect=rect,source="caption",
                       meta={"hwnd":h,"caption":action})
    # Some custom frames omit TITLEBARINFOEX but implement WM_NCHITTEST.
    # Probe only. A coordinate is never authorized by geometry alone.
    if hasattr(p.user32,'GetWindowRect') and hasattr(p.user32,'SendMessageTimeoutW'):
        left,top,right,bottom=p.pointer.bounds(h)
        try:scale=(p.user32.GetDpiForWindow(W.HWND(h)) or 96)/96
        except Exception:scale=1
        end=time.monotonic()+.48
        for dy in (16,25,10,34):
            for dx in (22,69,115,36,55,85,103,131,149,165):
                if time.monotonic()>end:break
                check()
                x,y=right-round(dx*scale),top+round(dy*scale)
                if left<x<right and top<y<bottom and test_hit(p.user32,h,(x,y))==HIT[action]:
                    return Element(action.title(),"Button",rect=(x-1,y-1,x+2,y+2),source="caption",
                                   meta={"hwnd":h,"caption":action})
    # Custom frames can return HTCLIENT. Only use a real title-bar button,
    # never a document, tab close, dialog content or unrelated matching text.
    import uiautomation as auto
    l,t,r,b=p.pointer.bounds(h)
    try:dpi=p.user32.GetDpiForWindow(W.HWND(h))
    except Exception:dpi=96
    height=round(75*(dpi or 96)/96)
    root=auto.ControlFromHandle(h)
    queue=[(root,False)]
    found={}
    for _ in range(420):
        if not queue:break
        check()
        node,bar=queue.pop(0)
        try:
            role=node.ControlTypeName
            if role in ('DocumentControl','TabItemControl','ListControl','EditControl'):continue
            if role=='ButtonControl':
                if node.IsOffscreen or not node.IsEnabled:continue
                name=node.Name.strip()
                aid=node.AutomationId.casefold()
                normalized=name.casefold().replace('restore down','restore')
                if not (normalized==action or normalized.startswith(action+' ') or normalized.endswith(' '+action)
                        or aid.replace('_','') in (action+'button','system'+action,action)):continue
                if re.search(r'\b(tab|panel|sidebar|dialog|menu|search|popup)\b',normalized):continue
                a=node.BoundingRectangle
                xy=(a.left,a.top,a.right,a.bottom)
                x,y=center(xy)
                if not (t<=y<=t+height and l<=x<r):continue
                if not (bar or (x>r-5*height and normalized in (action+' settings','settings '+action,action)) or action in aid or aid in ('minimizebutton','maximizebutton','restorebutton','closebutton') or (rect and center(rect)==(x,y))):continue
                try:runtime=tuple(node.Element.GetRuntimeId())
                except Exception:runtime=None
                found[runtime or xy]=Element(name,"Button",rect=xy,meta={"hwnd":h,"runtime":runtime,"title_action":action})
            else:
                frame=bar or role=='TitleBarControl' or 'titlebar' in (node.AutomationId or '').lower()
                queue.extend((c,frame) for c in node.GetChildren()[:90])
        except Exception:continue
    if len(found)==1:return next(iter(found.values()))
    raise PlatformError("The title-bar "+action+" button could not be uniquely identified. No click was issued.")

def operate(p,st,action):
    h=st.hwnd
    u=p.user32
    if not h or p._proc_image(h)!=st.app:raise PlatformError("The intended window changed.")
    p.activate(h)
    maximized=lambda:bool(u.IsZoomed(W.HWND(h)))
    if action=='maximize' and maximized() and p._fg()==h:return True
    if action in ('restore','maximize') and maximized()!=(action=='restore'):
        raise PlatformError("The requested button is unavailable in this window state.")
    try:
        target=resolve(p,h,action)
        log(f"Window={h} app={st.app} caption={action} bounds={target.rect}")
        clicked = bool(p.click_element(target))
    except PlatformError:
        if action not in ('minimize','maximize','restore') or not hasattr(u,'ShowWindow') or p._fg()!=h or p._proc_image(h)!=st.app:
            raise
        clicked = False
    if not clicked:
        if action in ('minimize','maximize','restore') and hasattr(u,'ShowWindow') and u.IsWindow(W.HWND(h)) and p._fg()==h and p._proc_image(h)==st.app:
            sw_cmd = {'minimize': 6, 'maximize': 3, 'restore': 9}[action]
            log(f"Window={h} app={st.app} caption={action} ShowWindow({sw_cmd})")
            u.ShowWindow(W.HWND(h), sw_cmd)
            for _ in range(16):
                check()
                if action=='minimize' and bool(u.IsIconic(W.HWND(h))): return True
                if action=='maximize' and bool(u.IsZoomed(W.HWND(h))): return True
                if action=='restore' and not bool(u.IsIconic(W.HWND(h))) and not bool(u.IsZoomed(W.HWND(h))): return True
                time.sleep(.05)
        return False
    for _ in range(16 if action=="close" else 32):
        check()
        exists=bool(u.IsWindow(W.HWND(h)))
        if action=='close' and not exists:return True
        if exists and p._proc_image(h)==st.app:
            minimized=bool(u.IsIconic(W.HWND(h)))
            if action=='minimize' and minimized:return True
            if action in ('restore','maximize') and not minimized and maximized()==(action=='maximize') and p._fg()==h:return True
        time.sleep(.08)
    if (action=='close' and hasattr(p,'close_surface') and p._fg()==h and u.IsWindow(W.HWND(h))
            and p._proc_image(h)==st.app and u.IsWindowEnabled(W.HWND(h)) and not u.IsIconic(W.HWND(h))
            and u.GetWindow(W.HWND(h),6) in (None,0,h) and p._title(h)==st.window_title):
        check()
        log("Close button left the same active window visible. Requesting a normal WM_CLOSE once.")
        return p.close_surface(st) and not u.IsWindow(W.HWND(h))
    return False
