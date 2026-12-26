"""Physical, foreground-only pointer. No UIA Invoke or synthetic DOM click."""
import ctypes
from ctypes import wintypes as W
import time,json,threading
from .platform_base import PlatformError

scope=threading.local()

def check():
    valid=getattr(scope,'valid',None)
    if valid and not valid():raise PlatformError('This step expired. No further input was issued.')

def log(note):
    getattr(scope,'report',lambda x:None)(note)

def center(rect):
    if len(rect)!=4 or rect[2]<=rect[0] or rect[3]<=rect[1]:
        raise PlatformError('The control has no visible bounds.')
    return ((rect[0]+rect[2])//2,(rect[1]+rect[3])//2)

def inside(r,point):
    return len(r)==4 and r[0]<=point[0]<r[2] and r[1]<=point[1]<r[3]

def glide(read,move,target,hit,guard,description,delay=time.sleep,attempts=2,accept=None):
    for attempt in range(attempts):
        guard()
        start=read()
        log(f'{description} attempt={attempt+1} start={start} target={target}')
        for i in range(1,17):
            guard()
            t=i/16
            f=1.0-(1.0-t)**3
            if not move(*(round(a+(b-a)*f) for a,b in zip(start,target))):break
            delay(.002)
        delay(.022)
        guard()
        actual=read()
        ok=(actual==target or (accept is not None and accept(actual) and actual!=start)) and hit()
        log(f'{description} target={target} readback={actual} hit={ok}')
        if ok:
            guard()
            if read()==actual:return actual
    raise PlatformError('Pointer verification failed twice. Nothing was clicked. Bring the control fully into view.')

# The browser must report a trusted OS mouse event over this very node.
# The page cannot supply an arbitrary physical click point.
PROBE=r"""(() => {
 const [id,url,title,href,mode,tag]=ARGS;
 const nodes=document.querySelectorAll('[data-skydost-id="'+id+'"]');
 const e=nodes[0];
 if(nodes.length!==1 || location.href!==url || (!href && document.title!==title) ||
    document.visibilityState!=='visible' ||
    (e.href||'')!==href || e.disabled || e.type==='password')return null;
 if(href && tag && ![e.getAttribute('aria-label'),e.innerText,e.title].some(v=>(v||'').replace(/\s+/g,' ').trim().slice(0,160)===tag))return null;
 if(mode==='refocus'){
   if(!document.hasFocus() || !e.matches('input,textarea,[contenteditable]') || e.readOnly)return null;
   e.focus({preventScroll:true});
   return document.activeElement===e;
 }
 if(mode==='focus'||mode==='value'){
   const a=document.activeElement;
   if(!document.hasFocus() || !a || a.type==='password' || !(a===e || e.contains(a) || (a.isContentEditable && a.contains(e))))return null;
   return mode==='focus'?true:String(a.value ?? a.innerText ?? '');
 }
 if(mode==='init'){
   e.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
   const p={e,x:null,y:null};
   window.__skyHover=p;
   const watch=ev=>{if(ev.isTrusted){p.x=ev.clientX;p.y=ev.clientY;}};
   window.addEventListener('mousemove',watch,true);
   setTimeout(()=>window.removeEventListener('mousemove',watch,true),7000);
 }
 const p=window.__skyHover;
 if(!p || p.e!==e)return null;
 const r=e.getBoundingClientRect();
 const x=(Math.max(0,r.left)+Math.min(innerWidth,r.right))/2;
 const y=(Math.max(0,r.top)+Math.min(innerHeight,r.bottom))/2;
 if(x<0||y<0||x>=innerWidth||y>=innerHeight)return null;

 if(mode==='hit'){
   if(p.x===null || p.x<r.left || p.x>=r.right || p.y<r.top || p.y>=r.bottom)return false;
   const h=document.elementFromPoint(p.x,p.y);
   if(!h)return false;
   const interactive=h.closest('a,button,input,textarea,[role=button]');
   const direct=(e.contains(h) || (h.control===e)) && (e.matches(':hover') || h.matches(':hover'));
   if(direct && (!interactive || interactive===e || !e.contains(interactive)))return true;
   const isField=e.matches('input,textarea,[contenteditable],[role="textbox"],[role="searchbox"]');
   if(isField && !interactive && (h.matches(':hover') || e.matches(':hover'))){
     const pe=e.parentElement;
     const gp=pe && pe.parentElement;
     if((pe && pe.contains(h)) || (gp && gp.contains(h) && !h.closest('[role="listitem"],a,button')))return true;
   }
   return false;
 }
 return [x,y,innerWidth,innerHeight,devicePixelRatio,p.x,p.y];
})()"""

class Pointer:
    def __init__(self,p):
        self.p=p
        self.u=p.user32
        self.u.WindowFromPoint.argtypes=[W.POINT]
        self.u.WindowFromPoint.restype=W.HWND
        self.u.GetAncestor.argtypes=[W.HWND,W.UINT]
        self.u.GetAncestor.restype=W.HWND
        self.u.GetWindowRect.argtypes=[W.HWND,ctypes.POINTER(W.RECT)]
        self.u.GetWindow.argtypes=[W.HWND,W.UINT]
        self.u.GetWindow.restype=W.HWND
    def read(self):
        pt=W.POINT()
        if not self.u.GetCursorPos(ctypes.byref(pt)):raise PlatformError('Cannot read the cursor.')
        return pt.x,pt.y
    def guard(self,hwnd):
        check()
        if not hwnd or self.p._fg()!=hwnd:raise PlatformError('The foreground window changed. Please return to the intended window.')
    def owner(self,hwnd):
        leaf=self.u.WindowFromPoint(W.POINT(*self.read()))
        return bool(leaf and self.u.GetAncestor(leaf,2)==hwnd)
    def bounds(self,h):
        r=W.RECT()
        if not self.u.GetWindowRect(h,ctypes.byref(r)):raise PlatformError('Cannot measure this window.')
        return r.left,r.top,r.right,r.bottom
    def dom(self,e,mode):
        m=e.meta
        args=[m['id'],m['url'],m['title'],m['href'],mode,e.name]
        return self.p._cdp().evaluate(m['target'],PROBE.replace('ARGS',json.dumps(args)),timeout=.85)
    def web_point(self,e,h):
        info=self.dom(e,'init')
        if not info:raise PlatformError('The tab or link changed. Please select the visible tab again.')
        x,y,w,height,scale,_,_=info
        matches=[]
        @ctypes.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
        def child(c,_):
            buf=ctypes.create_unicode_buffer(120)
            self.u.GetClassNameW(c,buf,120)
            if self.u.IsWindowVisible(c) and buf.value=='Chrome_RenderWidgetHostHWND':
                l,t,r,b=self.bounds(c)
                if abs(r-l-w*scale)<30 and abs(b-t-height*scale)<30:matches.append((l,t))
            return True
        self.u.EnumChildWindows(W.HWND(h),child,0)
        if len(matches)==1:
            l,t=matches[0]
            return round(l+x*scale),round(t+y*scale)
        # Calibrate CSS pixels from a physical cursor sample inside the page.
        mid=center(self.bounds(h))
        def sample():
            pos=self.dom(e,'sample')
            return self.owner(h) and bool(pos and pos[5] is not None)
        glide(self.read,self.u.SetCursorPos,mid,sample,lambda:self.guard(h),'viewport calibration')
        info=self.dom(e,'sample')
        if not info or info[5] is None:raise PlatformError('Could not measure the visible browser viewport.')
        x,y,_,_,scale,cx,cy=info
        return round(mid[0]+(x-cx)*scale),round(mid[1]+(y-cy)*scale)
    def uia_hit(self,e,focus=False):
        import uiautomation as auto
        node=(auto.GetFocusedControl() if focus else
              auto.ControlFromCursor() if hasattr(auto,"ControlFromCursor") else auto.ControlFromPoint(*self.read()))
        point=self.read()
        # A child text run or a generic host can be the UIA hit for an
        # accessible parent. Do not accept an unrelated actionable sibling.
        def nav_name(s):
            return re.sub(r'\s*[,·(]?\s*\d+\s*(?:new |unread )?(?:messages?|notifications?)?\)?$','',s.casefold()).strip()
        def exp_stem(s):
            return re.split(r'[,\n]|\s+(?:stored locally|pinned to quick access|status:)',(s or '').casefold())[0].strip()
        import re
        blocked=False
        for _ in range(8):
            if node is None:break
            try:runtime=tuple(node.Element.GetRuntimeId())
            except Exception:runtime=None
            safe=not node.IsPassword and node.IsEnabled and not node.IsOffscreen
            name=(node.Name or "").strip()[:160]
            role=node.ControlTypeName.replace("Control","")
            if not safe:
                if role in ('Image','Text','Custom','Pane') and not focus and not node.IsPassword:
                    node=node.GetParentControl()
                    continue
                return False
            if not focus and e.rect and not inside(e.rect,point):return False
            if not blocked and runtime and runtime==e.meta.get('runtime') and safe:
                if name==e.name or (not focus and name.rstrip(" 0123456789()")==e.name.rstrip(" 0123456789()")):return True
            if not blocked and safe and name and name==e.name and node.ControlTypeName.replace("Control","")==e.role:
                r=node.BoundingRectangle
                fresh=(r.left,r.top,r.right,r.bottom)
                if len(e.rect)==4 and all(abs(a-b)<=2 for a,b in zip(fresh,e.rect)):
                    log("Matched refreshed UI Automation control by name, role and bounds.")
                    return True
            if (not blocked and not focus and e.role in ('Button','Hyperlink','Link','TabItem')
                    and nav_name(e.name) in ('messaging','notifications','my network') and nav_name(e.name)==nav_name(name)
                    and role in ('Text','Image','Hyperlink','Link','Button','TabItem')):
                r=node.BoundingRectangle
                if inside((r.left,r.top,r.right,r.bottom),point) and inside(e.rect,point):
                    log('Verified navigation label and cursor inside both accessible bounds.')
                    return True
            if (not blocked and not focus and exp_stem(e.name) and exp_stem(name)==exp_stem(e.name)
                    and role in ('Text','Image','ListItem','DataItem','TreeItem','Group','Button','Hyperlink','Link')
                    and e.role in ('Text','Image','ListItem','DataItem','TreeItem','Group','Button','Hyperlink','Link')):
                r=node.BoundingRectangle
                if inside((r.left,r.top,r.right,r.bottom),point) and inside(e.rect,point):
                    return True
            if role in ("Button","Hyperlink","Link","MenuItem","Edit","ComboBox","TabItem","CheckBox") and name and name!=e.name:
                blocked=True
            if not blocked and not focus and not e.meta.get("reviewed_send") and role==e.role and name.casefold()==e.name.casefold() and name:
                r=node.BoundingRectangle
                if inside((r.left,r.top,r.right,r.bottom),point):return True
            if role in ('Window','Document'):break
            node=node.GetParentControl()
        if not focus and not blocked and e.rect and inside(e.rect,point) and not e.meta.get("reviewed_send") and hasattr(self.p,'fresh_bounds'):
            return self.p.fresh_bounds(e,point)
        return False
    def route(self,e,button=None):
        if e is None or e.is_password:raise PlatformError('Please handle private fields yourself.')
        import re
        if e.role.lower() not in ("edit","textbox","textarea","searchbox") and not e.meta.get("reviewed_send") and re.search(r"(?i)^(?:send|delete|permanently delete|pay|transfer|buy now|shut down|confirm payment|checkout|place order|voice call|video call|call)\b",e.label().strip()):
            raise PlatformError("This control requires a reviewed action. Nothing clicked.")
        h=e.meta.get('hwnd')
        self.p.activate(h)
        self.guard(h)
        web=e.source=='cdp'
        point=self.web_point(e,h) if web else center(e.rect)
        if hasattr(self.p,"uncover"):self.p.uncover(point)
        def hit():
            if not self.owner(h):
                log("Target is covered by another window.")
                return False
            if e.source=="caption":
                from .caption import native,test_hit,HIT
                action=e.meta.get("caption") or e.meta.get("title_action")
                # Native DWM caption buttons report HTMINBUTTON/HTMAXBUTTON.
                # Some Windows/Brave frames expose custom title controls as UIA
                # buttons instead; accept only their exact runtime identity and
                # fresh bounds after the physical cursor readback.
                if action and inside(e.rect,self.read()) and test_hit(self.u,h,self.read())==HIT[action]:
                    return True
                return bool((e.meta.get("runtime") or e.meta.get("title_action")) and self.uia_hit(e))
            matched=self.dom(e,"hit") is True if web else self.uia_hit(e)
            if not matched:log("Cursor is inside the window but the control identity could not be verified.")
            return matched
        label=e.role+' '+(e.name[:50] if e.role!='Edit' else '[field]')
        if not web:
            try:
                point=glide(self.read,self.u.SetCursorPos,point,hit,lambda:self.guard(h),label,
                            attempts=1,accept=lambda xy:inside(e.rect,xy))
            except PlatformError:
                self.guard(h)
                l,t,r,b=e.rect
                if not button or e.source=='caption' or e.meta.get('reviewed_send') or not inside(e.rect,self.read()):
                    alternate=point
                else:
                    alternate=(point[0],t+int((b-t)*.73))
                point=glide(self.read,self.u.SetCursorPos,alternate,hit,lambda:self.guard(h),label+' retry',
                            attempts=1,accept=lambda xy:inside(e.rect,xy))
        else:
            if self.read()==point:
                self.guard(h)
                l,t,r,b=self.bounds(h)
                self.u.SetCursorPos(point[0]+(3 if point[0]+3<r else -3),point[1])
                time.sleep(.025)
            for attempt in range(2):
                try:
                    point=glide(self.read,self.u.SetCursorPos,point,hit,lambda:self.guard(h),label,attempts=1,
                                accept=lambda xy:inside(self.bounds(h),xy))
                    break
                except PlatformError:
                    self.guard(h)
                    if attempt or self.read()!=point or not self.owner(h):raise
                    sample=self.dom(e,'sample')
                    if not sample or sample[5] is None:raise
                    x,y,w,height,scale,cx,cy=sample
                    dx,dy=round((x-cx)*scale),round((y-cy)*scale)
                    if abs(dx)>180 or abs(dy)>180:raise
                    corrected=(point[0]+dx,point[1]+dy)
                    l,t,r,b=self.bounds(h)
                    if not (l<=corrected[0]<r and t<=corrected[1]<b):raise
                    log(f"Measured pointer correction {point} to {corrected}")
                    if abs(dx) <= 2 and abs(dy) <= 2 and e.role.lower() in ('edit','textbox','searchbox','combobox'):
                        el_l, el_t, el_r, el_b = e.rect if len(e.rect)==4 else (l,t,r,b)
                        alt_x = el_l + max(24, round((el_r - el_l) * 0.32))
                        if l <= alt_x < r and abs(alt_x - point[0]) > 4:
                            corrected = (alt_x, point[1])
                            log(f"Retrying field typing zone at {corrected}")
                    point=corrected
                    if not dx and not dy:
                        self.guard(h)
                        self.u.SetCursorPos(point[0]+(2 if point[0]+2<r else -2),point[1])
        if button:
            if e.meta.get("message_guard") and not self.p.verify_message_at_click(e.meta["message_guard"]):
                raise PlatformError("The recipient or draft changed during pointer movement. Nothing sent.")
            action=e.meta.get("caption") or e.meta.get("title_action")
            if action in ("maximize","restore") and bool(self.u.IsZoomed(W.HWND(h)))!=(action=="restore"):
                raise PlatformError("The window state changed before the click.")
            down,up={'left':(2,4),'double':(2,4),'right':(8,16)}[button]
            for i in range(2 if button=='double' else 1):
                if i:time.sleep(.06)
                if not hit() or self.read()!=point or not self.owner(h):raise PlatformError('The target moved. Input stopped.')
                self.guard(h)
                try:self.u.mouse_event(down,0,0,0,0)
                finally:self.u.mouse_event(up,0,0,0,0)
        return True
    def corners(self,h,rect=None):
        self.p.activate(h)
        self.guard(h)
        if rect is None:
            class MonitorInfo(ctypes.Structure):
                _fields_=[("size",W.DWORD),("display",W.RECT),("work",W.RECT),("flags",W.DWORD)]
            self.u.MonitorFromWindow.restype=W.HANDLE
            mon=self.u.MonitorFromWindow(W.HWND(h),0)
            info=MonitorInfo()
            info.size=ctypes.sizeof(info)
            if not mon or not self.u.GetMonitorInfoW(W.HANDLE(mon),ctypes.byref(info)):
                raise PlatformError("Cannot measure the active display.")
            r=info.display
            rect=r.left,r.top,r.right,r.bottom
        l,t,r,b=rect
        start=self.read()
        for point in ((l,t),(r-1,t),(r-1,b-1),(l,b-1),start):
            glide(self.read,self.u.SetCursorPos,point,lambda:True,lambda:self.guard(h),'display corner test')
        return self.read()
    def test(self):
        h=self.p._target_hwnd()
        self.p.activate(h)
        l,t,r,b=self.bounds(h)
        if hasattr(self.u,"GetSystemMetrics"):
            x,y,w,height=[self.u.GetSystemMetrics(i) for i in (76,77,78,79)]
            l,t,r,b=max(l,x),max(t,y),min(r,x+w),min(b,y+height)
        points=[(l+(r-l)*i//5,t+(b-t)*3//5) for i in (2,3)]
        for point in points:
            glide(self.read,self.u.SetCursorPos,point,lambda:True,lambda:self.guard(h),'pointer test')
        return self.read()
