import sys

# The crash-recovery process only waits on Windows and restores the saved desktop.
if __name__=="__main__" and "--watch-parent" in sys.argv:
    from desktop import watch_parent
    watch_parent(int(sys.argv[-1]))
    sys.exit(0)

import ctypes
from dataclasses import asdict
from datetime import datetime
from io import BytesIO
import json
import os
import subprocess
import threading
import time
import tkinter as tk
from uuid import uuid4
from pathlib import Path
from tkinter import ttk
import cv2
from PIL import Image,ImageTk
import pywintypes
import win32api,win32con,win32event,win32gui
from camera import Camera,devices
from desktop import ROOT,DATA,Desktop,atomic,recover
from vision import Vision,annotate,load,store
from events import EventGate
from gaze_review import GazeReview,ReviewSettings

KEY=DATA/"api.bin"
SETTINGS=DATA/"settings.bin"
BACKGROUND="#101114"
SURFACE="#1b1d22"
TEXT="#edf0f4"
MUTED="#a6aeba"
ACCENT="#66d5b7"
HOTKEY_MODIFIERS={
    "Ctrl + Alt":0x0003,
    "Ctrl + Shift":0x0006,
    "Alt + Shift":0x0005,
    "Ctrl + Alt + Shift":0x0007,
}
HOTKEY_KEYS={key:ord(key) for key in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"}
HOTKEY_KEYS.update({f"F{i}":0x6f+i for i in range(1,13)})
DEFAULT_HOTKEY=("Ctrl + Alt","F12")
GAZE_SAMPLE_INTERVAL=.25


def launch_arguments(*arguments):
    if getattr(sys,"frozen",False):
        return [sys.executable,*arguments]
    return [sys.executable,str(ROOT/"watch.py"),*arguments]


def dark_theme(root):
    icon=ROOT/"DesktopWatch.ico"
    if not icon.is_file():
        icon=ROOT/"packaging"/"DesktopWatch.ico"
    if icon.is_file():
        root.iconbitmap(default=str(icon))
        root.iconbitmap(str(icon))
    root.configure(background=BACKGROUND)
    root.option_add("*TCombobox*Listbox.background",SURFACE)
    root.option_add("*TCombobox*Listbox.foreground",TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground","#303d47")
    root.option_add("*TCombobox*Listbox.selectForeground",TEXT)
    style=ttk.Style(root)
    style.theme_use("clam")
    style.configure(".",background=BACKGROUND,foreground=TEXT,font=("Microsoft YaHei UI",10))
    style.configure("Muted.TLabel",foreground=MUTED)
    style.configure("TEntry",fieldbackground=SURFACE,bordercolor="#414754",insertcolor=TEXT,padding=6)
    style.configure("TSpinbox",fieldbackground=SURFACE,background=SURFACE,foreground=TEXT,
                    arrowcolor=TEXT,bordercolor="#414754",lightcolor=SURFACE,darkcolor=SURFACE,
                    insertcolor=TEXT,selectbackground="#303d47",selectforeground=TEXT,padding=5)
    style.map("TSpinbox",background=[("pressed","#383f49"),("active","#2a3038")])
    style.configure("TCombobox",fieldbackground=SURFACE,background=SURFACE,
                    bordercolor="#414754",arrowcolor=TEXT,padding=5)
    style.map("TCombobox",fieldbackground=[("readonly",SURFACE)],
              foreground=[("readonly",TEXT)],selectbackground=[("readonly",SURFACE)],
              selectforeground=[("readonly",TEXT)])
    style.configure("TButton",background=SURFACE,bordercolor="#414754",
                    lightcolor=SURFACE,darkcolor=SURFACE,padding=(11,6))
    style.map("TButton",background=[("pressed","#383f49"),("active","#2a3038")])
    style.configure("Primary.TButton",background=ACCENT,foreground="#101c19",
                    bordercolor=ACCENT,lightcolor=ACCENT,darkcolor=ACCENT)
    style.map("Primary.TButton",background=[("pressed","#40b493"),("active","#85e7cb")])
    dark_titlebar(root)


def dark_titlebar(window):
    window.update_idletasks()
    get_parent=ctypes.windll.user32.GetParent
    get_parent.argtypes=[ctypes.c_void_p]
    get_parent.restype=ctypes.c_void_p
    hwnd=get_parent(window.winfo_id())
    if hwnd:
        enabled=ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),20,ctypes.byref(enabled),ctypes.sizeof(enabled))
        caption=ctypes.c_uint32(0x141110)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),35,ctypes.byref(caption),ctypes.sizeof(caption))
        caption_text=ctypes.c_uint32(0xf4f0ed)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),36,ctypes.byref(caption_text),ctypes.sizeof(caption_text))


def show_dialog(parent,title,message,accept="确定",cancel=None):
    own_root=parent is None
    if own_root:
        parent=tk.Tk()
        parent.withdraw()
        dark_theme(parent)
    dialog=tk.Toplevel(parent)
    dialog.withdraw()
    dialog.title(title)
    dialog.configure(background=BACKGROUND)
    dialog.resizable(False,False)
    if parent.winfo_viewable():
        dialog.transient(parent)
    accepted=False

    def finish(result=False):
        nonlocal accepted
        accepted=result
        dialog.destroy()

    content=ttk.Frame(dialog,padding=(24,22,24,16))
    content.pack(fill="both",expand=True)
    ttk.Label(content,text=message,wraplength=440,justify="left").pack(anchor="w")
    buttons=ttk.Frame(content)
    buttons.pack(fill="x",pady=(22,0))
    if cancel:
        cancel_button=ttk.Button(buttons,text=cancel,width=8,command=finish)
        cancel_button.pack(side="right")
    accept_button=ttk.Button(buttons,text=accept,width=8,style="Primary.TButton",
                             command=lambda:finish(True))
    accept_button.pack(side="right",padx=(0,8) if cancel else 0)
    dialog.protocol("WM_DELETE_WINDOW",finish)
    dialog.bind("<Escape>",lambda event:finish())
    dialog.bind("<Return>",lambda event:finish(not cancel or dialog.focus_get()!=cancel_button))
    try:
        dark_titlebar(dialog)
        if parent.winfo_viewable():
            x=parent.winfo_rootx()+(parent.winfo_width()-dialog.winfo_reqwidth())//2
            y=parent.winfo_rooty()+(parent.winfo_height()-dialog.winfo_reqheight())//2
        else:
            x=(dialog.winfo_screenwidth()-dialog.winfo_reqwidth())//2
            y=(dialog.winfo_screenheight()-dialog.winfo_reqheight())//2
        dialog.geometry(f"+{max(0,x)}+{max(0,y)}")
        dialog.deiconify()
        dialog.wait_visibility()
        dialog.grab_set()
        accept_button.focus_set()
        dialog.wait_window()
        return accepted
    finally:
        if own_root:
            parent.destroy()

class EmergencyKey(threading.Thread):
    """Receive WM_HOTKEY on its own queue so Tk never consumes it."""
    def __init__(self,combo=DEFAULT_HOTKEY):
        super().__init__(daemon=True)
        self.combo=combo
        self.ready=threading.Event()
        self.pressed=threading.Event()
        self.stopped=threading.Event()
        self.ok=False
        self.start();self.ready.wait(2)

    @property
    def label(self):
        return " + ".join(self.combo)

    def run(self):
        from ctypes import wintypes as wt
        msg=wt.MSG();u=ctypes.windll.user32
        self.tid=ctypes.windll.kernel32.GetCurrentThreadId()
        u.PeekMessageW(ctypes.byref(msg),None,0,0,0)
        modifiers,key=self.combo
        self.ok=bool(u.RegisterHotKey(None,0x2a1,0x4000|HOTKEY_MODIFIERS[modifiers],HOTKEY_KEYS[key]))
        self.ready.set()
        if self.ok:
            try:
                while not self.stopped.is_set() and u.GetMessageW(ctypes.byref(msg),None,0,0)>0:
                    if msg.message==0x312:self.pressed.set()
            finally:u.UnregisterHotKey(None,0x2a1)
    def finish(self):
        self.stopped.set()
        if self.ok:ctypes.windll.user32.PostThreadMessageW(self.tid,0x12,0,0)
        self.join(timeout=.5)

class Panel:
    def __init__(self,root):
        self.root=root;root.title("守屏 · 摄像头隐私守护");root.geometry("740x570");root.minsize(590,550)
        dark_theme(root)
        self.vision=Vision();self.desktop=Desktop()
        self.active=False;self.armed=False;self.pending_enroll=False;self.samples=[]
        self.owner_loss=False;self.owner_seen=False
        self.last_stamp=0.;self.last_watch=0.;self.previous_observation=None
        self.preview_gazes={};self.next_preview_gaze=0.
        self.cam=None;self.camera_name=tk.StringVar()
        self.hide_on_bystander=tk.BooleanVar(root,value=True)
        self.review_settings=ReviewSettings();self.review=None
        self.photo_window=None;self.photo_timer=None
        self.hint=tk.StringVar();self.status=tk.StringVar(value="尚未开始守护")
        self.settings_window=None
        self.device_choices={}
        self.key,self.owner_name,self.preferred_camera="","",""
        shortcut=DEFAULT_HOTKEY
        try:
            if SETTINGS.exists():
                settings=json.loads(load(SETTINGS))
                self.key=settings.get("api_key","")
                self.owner_name=settings.get("owner_name","")
                self.preferred_camera=settings.get("camera","")
                self.hide_on_bystander.set(settings.get("hide_on_bystander") is not False)
                saved_review=settings.get("gaze_review",{})
                if isinstance(saved_review,dict):
                    try:
                        self.review_settings=ReviewSettings.parse(**saved_review) if saved_review else ReviewSettings()
                    except (TypeError,ValueError):pass
                saved=settings.get("hotkey")
                if (isinstance(saved,list) and len(saved)==2 and all(isinstance(value,str) for value in saved)
                        and saved[0] in HOTKEY_MODIFIERS and saved[1] in HOTKEY_KEYS):
                    shortcut=tuple(saved)
            elif KEY.exists():
                self.key=load(KEY).decode()
        except (OSError,ValueError,AttributeError,pywintypes.error):pass
        frm=ttk.Frame(root,padding=18);frm.pack(fill="both",expand=True)
        header=ttk.Frame(frm)
        header.pack(fill="x",pady=(0,10))
        ttk.Label(header,text="使用守屏时请以管理员身份运行",style="Muted.TLabel").pack(side="left")
        ttk.Button(header,text="⚙  设置",command=self.open_settings).pack(side="right")
        self.preview=ttk.Label(frm,anchor="center",background=SURFACE);self.preview.pack(fill="x")
        ttk.Label(frm,textvariable=self.hint,wraplength=540).pack(anchor="w",pady=(8,0))
        ttk.Label(frm,textvariable=self.status,font=("Microsoft YaHei UI",12,"bold")).pack(anchor="w",pady=3)
        buttons=ttk.Frame(frm);buttons.pack(fill="x",pady=6)
        for column,(caption,action) in enumerate((("录入本人",self.enroll),("开始守护",self.start),("停止并恢复桌面",self.stop))):
            style="Primary.TButton" if action==self.start else "TButton"
            ttk.Button(buttons,text=caption,command=action,style=style).grid(row=0,column=column,sticky="w",padx=(0,6))
        ttk.Checkbutton(buttons,text="检测到非本人注视时返回桌面",variable=self.hide_on_bystander,
                        command=self.remember_guard_option).grid(row=1,column=0,columnspan=3,sticky="w",pady=(8,0))
        self.recovery_hint=tk.StringVar(root)
        ttk.Label(frm,textvariable=self.recovery_hint,style="Muted.TLabel").pack(anchor="w")
        self.review_note=tk.StringVar(root,value="DeepSeek 复核已关闭")
        ttk.Label(frm,textvariable=self.review_note,wraplength=540).pack(anchor="w",pady=(10,4))
        if self.review_settings.enabled:self.review_note.set("DeepSeek 复核将在开始守护后启用")
        self.hint.set("已载入本人特征" if self.vision.refs is not None else "首次使用：正对摄像头，点击「录入本人」")
        self.shortcut=EmergencyKey(shortcut)
        self.show_shortcut()
        if not self.shortcut.ok:self.status.set("应急快捷键不可用，请在「设置」中更换组合")
        self.connect(self.preferred_camera)
        root.protocol("WM_DELETE_WINDOW",self.close);self.tick_id=root.after(100,self.tick)

    def show_shortcut(self):
        if self.shortcut.ok:
            self.recovery_hint.set(f"停止守护并恢复桌面：{self.shortcut.label}")
        else:
            self.recovery_hint.set(f"{self.shortcut.label} 不可用，请在「设置」中更换组合。")

    def write_settings(self,settings):
        values={"gaze_review":asdict(self.review_settings),**settings,"hide_on_bystander":self.hide_on_bystander.get()}
        store(SETTINGS,json.dumps(values,ensure_ascii=False).encode("utf-8"))

    def remember_guard_option(self):
        try:
            self.write_settings({"owner_name":self.owner_name,"api_key":self.key,
                                 "camera":self.preferred_camera,"hotkey":list(self.shortcut.combo)})
        except (OSError,pywintypes.error):
            show_dialog(self.root,"未保存选项","本次运行已应用该选项。保存失败，重新打开守屏后会恢复原设置。")

    def open_settings(self):
        if self.settings_window is not None and self.settings_window.winfo_exists():
            self.settings_window.lift()
            self.settings_window.focus_set()
            return
        window=tk.Toplevel(self.root)
        self.settings_window=window
        window.title("守屏设置")
        window.configure(background=BACKGROUND)
        window.transient(self.root)
        window.resizable(False,False)
        form=ttk.Frame(window,padding=22)
        form.pack(fill="both",expand=True)
        name=tk.StringVar(window,value=self.owner_name)
        key=tk.StringVar(window,value=self.key)
        camera=tk.StringVar(window,value=self.camera_name.get())
        for row,(label,value,mask) in enumerate((
                ("用户姓名",name,""),("DeepSeek API Key",key,"●"))):
            ttk.Label(form,text=label).grid(row=row,column=0,sticky="w",padx=(0,14),pady=6)
            ttk.Entry(form,textvariable=value,show=mask,width=36).grid(row=row,column=1,columnspan=2,sticky="ew",pady=6)
        ttk.Label(form,text="摄像头").grid(row=2,column=0,sticky="w",padx=(0,14),pady=6)
        device_box=ttk.Combobox(form,textvariable=camera,values=list(self.device_choices),width=23,state="readonly")
        device_box.grid(row=2,column=1,sticky="ew",pady=6)
        modifiers=tk.StringVar(window,value=self.shortcut.combo[0])
        shortcut_key=tk.StringVar(window,value=self.shortcut.combo[1])
        ttk.Label(form,text="应急恢复快捷键").grid(row=3,column=0,sticky="w",padx=(0,14),pady=6)
        ttk.Combobox(form,textvariable=modifiers,values=list(HOTKEY_MODIFIERS),width=23,state="readonly").grid(
            row=3,column=1,sticky="ew",pady=6)
        ttk.Combobox(form,textvariable=shortcut_key,values=list(HOTKEY_KEYS),width=8,state="readonly").grid(
            row=3,column=2,sticky="ew",padx=(8,0))
        review_enabled=tk.BooleanVar(window,value=self.review_settings.enabled)
        ttk.Checkbutton(form,text="启用 DeepSeek 注视复核与拍照",variable=review_enabled).grid(
            row=4,column=0,columnspan=3,sticky="w",pady=(12,6))
        durations=[]
        for row,(label,value) in enumerate((("观察时段（秒）",self.review_settings.window),
                                            ("累计注视门槛（秒）",self.review_settings.threshold),
                                            ("照片全屏时长（秒）",self.review_settings.display)),5):
            duration=tk.StringVar(window,value=str(value))
            durations.append(duration)
            ttk.Label(form,text=label).grid(row=row,column=0,sticky="w",padx=(0,14),pady=3)
            ttk.Spinbox(form,textvariable=duration,from_=.5,to=60,increment=.5,width=8).grid(row=row,column=1,sticky="w")
        status=tk.StringVar(window)

        def reconnect():
            if self.active:
                status.set("请先停止守护，再重新连接摄像头。")
                return
            self.connect(camera.get())
            device_box.configure(values=list(self.device_choices))
            camera.set(self.camera_name.get())

        def save():
            selected_name=name.get().strip()
            try:
                review=ReviewSettings.parse(review_enabled.get(),*(item.get() for item in durations))
            except ValueError:
                status.set("请填写有效的秒数：观察时段 2–60，门槛至少 0.5 且短于观察时段，全屏时长 1–60。")
                return
            if review.enabled and not key.get().strip():
                status.set("启用 DeepSeek 复核时请填写 API Key。")
                return
            if len(selected_name)>32:
                status.set("用户姓名最多 32 个字符。")
                return
            selected_camera=camera.get()
            if self.active and selected_camera!=self.camera_name.get():
                status.set("请先停止守护，再切换摄像头。")
                return
            combo=(modifiers.get(),shortcut_key.get())
            old_shortcut=self.shortcut
            candidate=None
            if combo!=old_shortcut.combo or not old_shortcut.ok:
                candidate=EmergencyKey(combo)
                if not candidate.ok:
                    candidate.finish()
                    status.set(f"{candidate.label} 已被占用或不可用，请选择其他组合。")
                    return
            try:
                if selected_camera!=self.camera_name.get() and not self.connect(selected_camera):
                    status.set("摄像头暂时无法切换，请稍后重试。")
                    return
                settings={"owner_name":selected_name,"api_key":key.get().strip(),
                          "camera":self.camera_name.get(),"hotkey":list(combo),"gaze_review":asdict(review)}
                self.write_settings(settings)
                if candidate is not None:
                    self.shortcut=candidate
                    candidate=None
                    old_shortcut.finish()
                    if old_shortcut.pressed.is_set():self.shortcut.pressed.set()
                    self.show_shortcut()
                    if not old_shortcut.ok and not self.active:self.status.set("尚未开始守护")
            except (OSError,pywintypes.error):
                status.set("保存设置失败，请检查本机的文件权限。")
                return
            finally:
                if candidate is not None:candidate.finish()
            self.owner_name=settings["owner_name"]
            review_changed=review!=self.review_settings or self.key!=settings["api_key"]
            self.key=settings["api_key"]
            self.review_settings=review
            self.preferred_camera=settings["camera"]
            if review_changed:self.reset_review()
            window.destroy()

        ttk.Button(form,text="重新连接",command=reconnect).grid(row=2,column=2,padx=(8,0))
        ttk.Label(form,text="达到门槛后会向 DeepSeek 发送该旁人的人脸样本。复核通过后，照片仅保存在本机。",
                  style="Muted.TLabel",wraplength=410).grid(row=8,columnspan=3,sticky="w",pady=(8,0))
        ttk.Label(form,textvariable=self.hint,style="Muted.TLabel",wraplength=410).grid(row=9,columnspan=3,sticky="w",pady=(8,0))
        ttk.Label(form,textvariable=status,wraplength=410).grid(row=10,columnspan=3,sticky="w",pady=(4,0))
        ttk.Button(form,text="保存",style="Primary.TButton",command=save).grid(row=11,column=2,sticky="e",pady=(12,0))
        window.bind("<Escape>",lambda event:window.destroy())
        dark_titlebar(window)

    def connect(self,selected=""):
        if self.active:return False
        if self.cam:
            self.cam.cancel();self.cam.join(timeout=1.2)
            if self.cam.is_alive():
                self.hint.set("正在释放摄像头，请稍后再点重新连接。")
                return False
        self.device_choices=devices()
        name=selected if selected in self.device_choices else next(iter(self.device_choices),"")
        self.camera_name.set(name)
        self.pending_enroll=False;self.cam=Camera(self.vision,name,self.device_choices.get(name,{}))
        self.awaiting_frame=True
        return True

    def enroll(self):
        if self.active:return
        if self.vision.refs is not None and not show_dialog(self.root,"重新录入","用新的本人样本替换原来的登记？",accept="是",cancel="否"):return
        self.pending_enroll=True;self.samples=[];self.sample_time=0
        self.hint.set("请独自面向镜头，缓慢左右转头，保持光线充足")
    def start(self):
        if self.active:return
        shot=self.cam.latest if self.cam else None
        if not self.shortcut.ok or self.vision.refs is None or self.pending_enroll or shot is None or time.monotonic()-shot[0]>=1.5:
            show_dialog(self.root,"开始条件","请确认应急快捷键可用、摄像头已连接并完成本人录入。");return
        rule=("检测到本人离开或旁人朝屏幕方向看时，守屏会返回桌面。" if self.hide_on_bystander.get()
              else "检测到本人离开时，守屏会返回桌面。")
        if self.review_settings.enabled and self.key:
            rule+=" 达到注视门槛后，会向 DeepSeek 发送该旁人的人脸样本。复核通过后会在本机保存并全屏显示照片。"
        if not show_dialog(self.root,"开始守护","请让摄像头看清本人的脸。"+rule+f"{self.shortcut.label} 可随时停止并恢复。",cancel="取消"):return
        shot=self.cam.latest
        if shot is None or time.monotonic()-shot[0]>=1.5:
            show_dialog(self.root,"摄像头已断开","请在「设置」中重新连接摄像头。")
            return
        self.gate=EventGate();self.active=True;self.vision.monitoring=True;self.last_stamp=shot[0]
        self.previous_observation=None
        self.preview_gazes={};self.next_preview_gaze=0.
        self.armed=False
        self.owner_loss=False;self.owner_seen=False
        self.reset_review()
        self.status.set("启动自检 · 请让摄像头看清本人的脸，桌面仍可见")
    def stop(self,reason=""):
        self.active=False;self.vision.monitoring=False;self.desktop.restore()
        self.armed=False
        self.owner_loss=False;self.owner_seen=False
        self.reset_review()
        self.status.set(reason or "已停止守护，桌面已恢复")
    def close(self):
        self.root.after_cancel(self.tick_id)
        try:
            self.stop()
        finally:
            if self.cam:self.cam.cancel()
            self.shortcut.finish()
            self.root.destroy()

    def tick(self):
        try:self.update()
        except Exception as e:
            self.status.set("检测异常："+str(e)[:150])
            if self.armed and self.hide_on_bystander.get():self.desktop.hide()
            elif self.active:self.stop("启动自检失败 · "+str(e)[:100])
        self.tick_id=self.root.after(100,self.tick)
    def consider_event(self,previous,shot):
        gate=self.gate
        stamp,_,scene=shot
        if gate.owner is not None or previous is None or not scene or stamp<gate.retry_at:
            return
        matches=[(face.track,self.vision.verified(previous,shot,face.track)) for face in scene]
        gate.known_others.update(track for track,matched in matches if matched is False)
        owners=[track for track,matched in matches if matched is True]
        if len(owners)==1:
            gate.owner=owners[0]
            return
        if any(matched is None for _,matched in matches):
            gate.detail="等待两帧清晰人脸"
        else:
            gate.retry_at=stamp+.8
            gate.detail="等待确认本人"

    def preview_gaze_states(self,stamp,frame,faces):
        gate=self.gate
        bystanders={face.track:face for face in faces if face.track!=gate.owner
                    and (gate.owner is not None or face.track in gate.known_others)}
        if stamp>=self.next_preview_gaze or bystanders.keys()!=self.preview_gazes.keys():
            self.preview_gazes={track:self.vision.observer.gaze_at_screen(frame,face)
                                for track,face in bystanders.items()}
            self.next_preview_gaze=stamp+GAZE_SAMPLE_INTERVAL
        return self.preview_gazes

    def reset_review(self):
        self.close_photo()
        self.review=None
        if self.active and self.review_settings.enabled and self.key:
            self.review=GazeReview(self.review_settings,self.key)
            self.review_note.set("正在本机累计旁人注视时间")
        else:
            self.review_note.set("DeepSeek 复核未运行" if self.review_settings.enabled else "DeepSeek 复核已关闭")

    def close_photo(self):
        if self.photo_timer is not None:
            self.root.after_cancel(self.photo_timer)
            self.photo_timer=None
        if self.photo_window is not None:
            self.photo_window.destroy()
            self.photo_window=None
            self.desktop.excluded_window=None

    def show_photo(self,jpeg):
        directory=DATA/"gaze-photos"
        directory.mkdir(exist_ok=True)
        path=directory/(datetime.now().strftime("%Y%m%d-%H%M%S-")+uuid4().hex[:8]+".jpg")
        atomic(path,jpeg)
        self.close_photo()
        display=tk.Toplevel(self.root)
        display.configure(bg="black")
        display.title("守屏 · 已确认注视")
        display.attributes("-fullscreen",True)
        display.attributes("-topmost",True)
        image=Image.open(BytesIO(jpeg))
        scale=min(display.winfo_screenwidth()/image.width,(display.winfo_screenheight()-60)/image.height)
        image=image.resize((max(1,int(image.width*scale)),max(1,int(image.height*scale))),Image.Resampling.LANCZOS)
        display.photo=ImageTk.PhotoImage(image)
        ttk.Button(display,text="关闭照片（Esc）",command=self.close_photo).pack(side="bottom",pady=8)
        tk.Label(display,image=display.photo,bg="black").pack(fill="both",expand=True)
        display.bind("<Escape>",lambda event:self.close_photo())
        display.protocol("WM_DELETE_WINDOW",self.close_photo)
        self.photo_window=display
        display.update_idletasks()
        self.desktop.excluded_window=win32gui.GetParent(display.winfo_id())
        display.focus_set()
        self.photo_timer=self.root.after(round(self.review_settings.display*1000),self.close_photo)
        self.review_note.set(f"已保存注视照片 · {path.name}")

    def finish_gaze_review(self):
        try:
            result=self.review.result()
            if result is None:return
            confirmed,jpeg,usage=result
            if confirmed:
                self.show_photo(jpeg)
            else:
                self.review_note.set("DeepSeek 复核后，累计注视未超过门槛")
            if type(usage) is int:
                self.review_note.set(self.review_note.get()+f" · {usage} tokens")
        except Exception:
            self.review_note.set("DeepSeek 复核或照片保存失败，请检查 API Key、网络和本机文件权限。")

    def apply_guard(self,gazes):
        gate=self.gate
        if gate.owner is not None:
            self.owner_loss=False
            self.armed=True;self.owner_seen=True
        if not self.hide_on_bystander.get():
            if gate.owner is not None or not self.owner_seen:
                if self.desktop.state is not None:self.desktop.restore()
                return "守护中 · 本人已验证" if gate.owner is not None else "等待核验本人"
            # A body without a verified face may still be the owner.
            if gate.count==len(gate.known_others):
                if self.desktop.state is None:self.desktop.hide()
                return "检测到本人已离开"
            return "等待确认本人是否离开"
        if gate.owner is not None:
            others=[watching for track,watching in gazes.items() if track!=gate.owner]
            if any(watching is True for watching in others):
                if self.desktop.state is None:self.desktop.hide()
                return "本地检测到旁人注视屏幕"
            if len(others)==gate.count-1 and all(watching is False for watching in others):
                if self.desktop.state is not None:self.desktop.restore()
                return "守护中 · 本人已验证" + (" · 旁人未注视" if others else "")
            return "本人已验证 · 旁人视线待确认"
        outsider_looking=any(gazes.get(track) is True for track in gate.known_others)
        self.armed=self.armed or outsider_looking
        if self.armed and (outsider_looking or self.owner_loss or gate.count==0):
            if self.desktop.state is None:self.desktop.hide()
        if outsider_looking:return "本地检测到旁人注视屏幕"
        if gate.count==0:return "无人"
        if self.owner_loss:return "等待重新确认本人"
        return gate.detail or "等待核验本人"

    def update(self):
        if self.shortcut.pressed.is_set():
            self.shortcut.pressed.clear()
            if self.active:self.stop("已停止并恢复 · "+self.status.get())
        now=time.monotonic()
        if self.cam is None:return
        shot=self.cam.latest
        fresh=shot is not None and now-shot[0]<1.5
        if fresh and shot[0]!=self.last_stamp:
            if self.awaiting_frame:
                hint="已连接 "+self.camera_name.get()
                if self.vision.refs is None:
                    hint+="，本人特征无法读取，请重新录入" if self.vision.profile_error else "，请点击「录入本人」"
                elif not self.active:
                    hint+="，可以开始检测"
                self.hint.set(hint)
                self.awaiting_frame=False
            stamp,frame,faces=shot;self.last_stamp=stamp
            if self.pending_enroll and now-self.sample_time>=.45:
                vec=self.vision.embedding(frame,faces[0]) if len(faces)==1 else None
                eligible=vec is not None and (not self.samples or vec@self.samples[0]>.48)
                if eligible:
                    self.samples.append(vec);self.sample_time=now
                    if len(self.samples)>=8:
                        self.vision.enroll(self.samples);self.pending_enroll=False;self.hint.set("本人录入完成，已加密保存")
                    else:self.hint.set("录入 %d / 8：保持清晰并略微转头"%len(self.samples))
                else:self.hint.set("请让本人单独靠近镜头并保持清晰")
            owner_track=None
            gazes=None
            if self.active:
                previous=self.previous_observation
                self.previous_observation=shot
                if self.gate.observe(faces,recovering=self.owner_loss):
                    self.owner_loss=True
                self.consider_event(previous,shot)
                gazes=self.preview_gaze_states(stamp,frame,faces)
                if self.review is not None:
                    pending=self.review.pending is not None
                    self.review.observe(stamp,frame,faces,gazes,displaying=self.photo_window is not None)
                    if not pending and self.review.pending is not None:
                        self.review_note.set("已达到注视门槛 · DeepSeek 正在复核")
                detail=self.apply_guard(gazes)
                owner_track=self.gate.owner
                prefix="" if self.armed else "启动自检 · "
                self.status.set(prefix+"本地人数 %d · %s"%(faces.count,detail))
            picture=annotate(frame,faces,owner_track,self.owner_name,gazes=gazes)
            image=Image.fromarray(cv2.cvtColor(picture,cv2.COLOR_BGR2RGB));image.thumbnail((480,320))
            self.photo=ImageTk.PhotoImage(image);self.preview.configure(image=self.photo)
        if not fresh:
            self.awaiting_frame=True
            self.previous_observation=None
            self.preview.configure(image="");self.hint.set(self.cam.error if shot is None else "摄像头画面超时")
            if self.active:
                if self.armed and self.hide_on_bystander.get() and self.desktop.state is None:self.desktop.hide()
                if self.gate.owner is not None:self.owner_loss=True
                self.status.set("摄像头没有新画面 · "+self.hint.get())
                if self.gate.count is not None:self.gate=EventGate()
                self.preview_gazes={};self.next_preview_gaze=0.
        if self.review is not None:self.finish_gaze_review()
        if now-self.last_watch>.5:
            self.last_watch=now
            if self.armed and self.desktop.state is not None:self.desktop.hide()

def request_admin():
    target=Path(sys.executable) if getattr(sys,"frozen",False) else ROOT/"build/app/DesktopWatch/DesktopWatch.exe"
    if not target.is_file():
        show_dialog(None,"请从守屏应用启动","请使用安装后的「守屏」快捷方式。若要直接运行源码，请先构建守屏，或从已取得管理员权限的终端启动。")
        return
    approved=show_dialog(
        None,"守屏 · 需要管理员权限",
        "使用守屏时请以管理员身份运行。\n\n点击「是」后，请在 Windows 的权限提示中确认。确认后会直接连接本机摄像头。",
        accept="是",cancel="否",
    )
    if not approved:return
    try:
        win32api.ShellExecute(0,"runas",str(target),"",str(target.parent),win32con.SW_SHOWNORMAL)
    except pywintypes.error:
        show_dialog(None,"守屏未启动","未能以管理员身份启动。请重新打开桌面上的「守屏」，并确认 Windows 的权限提示。")


def main():
    if "--package-check" in sys.argv:
        import numpy as np
        from camera import HELPER
        vision=Vision()
        vision.monitoring=True
        scene=vision.inspect(np.zeros((480,640,3),np.uint8))
        if scene.count or vision.rec.feature(np.zeros((112,112,3),np.uint8)).shape!=(1,128):
            raise RuntimeError("本地视觉模型自检失败")
        subprocess.run([str(HELPER),"list"],capture_output=True,check=True,timeout=12,creationflags=0x08000000)
        return
    if not getattr(sys,"frozen",False):
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p("DesktopWatch.Guard"))
    if not ctypes.windll.shell32.IsUserAnAdmin():
        request_admin()
        return
    mutex=win32event.CreateMutex(None,False,"Local\\DesktopWatchSingleInstance")
    if win32api.GetLastError()==183:
        show_dialog(None,"守屏已打开","请先退出正在运行的守屏窗口，再重新启动。")
        return
    recover()
    subprocess.Popen(launch_arguments("--watch-parent",str(os.getpid())),creationflags=0x08000000)
    root=tk.Tk()
    try:Panel(root);root.mainloop()
    finally:recover()

if __name__=="__main__":
    try:main()
    except Exception as e:
        if "--package-check" in sys.argv:raise
        if "--watch-parent" not in sys.argv:show_dialog(None,"守屏启动失败",str(e))
