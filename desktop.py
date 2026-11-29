import ctypes
import json
import tempfile
import os
from pathlib import Path
import win32gui as w
import win32process
import win32con as c
import pywintypes

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("LOCALAPPDATA", str(ROOT))) / "DesktopWatch"
try:
    DATA.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryFile(dir=DATA): pass
except OSError:
    DATA = ROOT / "用户设置"
    DATA.mkdir(exist_ok=True)
JOURNAL = DATA / "window-state.json"

def atomic(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)

def tops():
    out = []
    w.EnumWindows(lambda h,_: out.append(h) or True, None)
    return out

def info(h):
    return [h, win32process.GetWindowThreadProcessId(h)[1], w.GetClassName(h)]

def same(item):
    try:
        return w.IsWindow(item[0]) and info(item[0]) == item[:3]
    except pywintypes.error:
        return False

def shell_windows():
    for h in tops():
        cls = w.GetClassName(h)
        if cls in ("Shell_TrayWnd","Shell_SecondaryTrayWnd"):
            yield h
        if cls in ("Progman","WorkerW"):
            view=w.FindWindowEx(h,0,"SHELLDLL_DefView",None)
            if view:
                icons=w.FindWindowEx(view,0,"SysListView32",None)
                if icons: yield icons

def recover():
    if not JOURNAL.exists(): return
    s=json.loads(JOURNAL.read_text(encoding="utf-8"))
    for item in s["shell"]:
        if same(item): w.ShowWindow(item[0],c.SW_SHOWNOACTIVATE)
    for item in reversed(s["apps"]):
        if same(item):
            try:
                flags,cmd,mini,maxi,rect=item[3]
                w.SetWindowPlacement(item[0],(flags,cmd,tuple(mini),tuple(maxi),tuple(rect)))
            except pywintypes.error: pass
    if s["front"] and same(s["front"]):
        try: w.SetForegroundWindow(s["front"][0])
        except pywintypes.error: pass
    JOURNAL.unlink(missing_ok=True)

def watch_parent(pid):
    import win32api
    import win32event
    handle=win32api.OpenProcess(0x100000,False,pid)
    try:
        win32event.WaitForSingleObject(handle,win32event.INFINITE)
        recover()
    finally:
        handle.Close()

class Desktop:
    def __init__(self): self.state=None;self.excluded_window=None
    def hide(self):
        if self.state is None:
            h=w.GetForegroundWindow()
            s={"front":info(h) if h else [],"apps":[],"shell":[]}
        else:
            s={**self.state,"apps":self.state["apps"].copy(),"shell":self.state["shell"].copy()}
        apps=[];shell=[]
        for h in tops():
            if h==self.excluded_window:continue
            try:
                if not w.IsWindowVisible(h) or w.IsIconic(h):continue
                if w.GetWindowLong(h,c.GWL_EXSTYLE)&c.WS_EX_TOOLWINDOW:continue
                if w.GetClassName(h) in ("Progman","WorkerW","Shell_TrayWnd","Shell_SecondaryTrayWnd"):continue
                if not w.GetWindowText(h):continue
                cloaked=ctypes.c_int()
                ctypes.windll.dwmapi.DwmGetWindowAttribute(ctypes.c_void_p(h),14,ctypes.byref(cloaked),4)
                if not cloaked.value:apps.append(info(h)+[w.GetWindowPlacement(h)])
            except pywintypes.error:continue
        for h in shell_windows():
            if w.IsWindowVisible(h): shell.append(info(h))
        changed=not JOURNAL.exists()
        for group,found in (("apps",apps),("shell",shell)):
            known={tuple(i[:3]) for i in s[group]}
            for i in found:
                if tuple(i[:3]) not in known:s[group].append(i);changed=True
        if changed:atomic(JOURNAL,json.dumps(s).encode())
        self.state=s
        for i in apps:
            if same(i):w.ShowWindow(i[0],c.SW_SHOWMINNOACTIVE)
        for i in shell:
            if same(i):w.ShowWindow(i[0],c.SW_HIDE)
    def restore(self):
        if self.state is not None:recover();self.state=None
