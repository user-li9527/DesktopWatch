"""Windows camera capture. Only start vision after a complete frame arrives."""
import struct
import subprocess
import threading
import time
from pathlib import Path
import cv2
import numpy as np
from cv2_enumerate_cameras import enumerate_cameras

HELPER = Path(__file__).with_name("NativeCamera.exe")
FLAGS = subprocess.CREATE_NO_WINDOW

def devices():
    names = {}
    try:
        result = subprocess.run([str(HELPER), "list"], capture_output=True, timeout=8, creationflags=FLAGS)
        for idx, name in enumerate(result.stdout.decode("utf-8-sig").splitlines()):
            if name.strip(): names.setdefault(name, {})["native"] = idx
    except (OSError, subprocess.TimeoutExpired): pass
    try:
        for item in enumerate_cameras(cv2.CAP_DSHOW):
            names.setdefault(item.name, {})["directshow"] = item.index
    except (OSError, RuntimeError): pass
    return dict(sorted(names.items(), key=lambda pair: ("infrared" in pair[0].lower() or " ir " in (" "+pair[0].lower()+" "), pair[0])))

def read_frame(stream):
    header = stream.read(8)
    if not header: return None
    if len(header)!=8: raise ValueError("视频帧头不完整")
    width,height=struct.unpack("<ii",header)
    if not(0<width<=8192 and 0<height<=8192 and width*height<=16000000):
        raise ValueError("视频尺寸无效")
    pixels=stream.read(width*height*4)
    if len(pixels)!=width*height*4: raise ValueError("视频帧中断")
    return cv2.cvtColor(np.frombuffer(pixels,np.uint8).reshape(height,width,4),cv2.COLOR_BGRA2BGR)

class Camera(threading.Thread):
    def __init__(self, vision, name, sources):
        super().__init__(daemon=True)
        self.vision=vision; self.name=name; self.sources=sources; self.done=threading.Event()
        self.latest=None; self.error="正在连接 "+name; self.proc=None
        self.process_lock=threading.Lock()
        self.start()

    def cancel(self):
        with self.process_lock:
            self.done.set()
            proc=self.proc
            if proc and proc.poll() is None: proc.terminate()

    def accept(self, frame):
        h,w=frame.shape[:2]
        if max(h,w)>800:
            scale=800/max(h,w)
            frame=cv2.resize(frame,(round(w*scale),round(h*scale)),interpolation=cv2.INTER_AREA)
        self.latest=(time.monotonic(),frame,self.vision.inspect(frame))

    def native(self,idx,mode):
        with self.process_lock:
            if self.done.is_set():return
            proc=subprocess.Popen([str(HELPER),"stream",str(idx),mode],stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE,creationflags=FLAGS)
            self.proc=proc
        try:
            while not self.done.is_set():
                frame=read_frame(proc.stdout)
                if frame is None:break
                self.accept(frame)
            if self.done.is_set():return
            proc.wait(timeout=2)
            diagnostic=proc.stderr.read().decode("utf-8","replace")
            if "80070005" in diagnostic:
                raise PermissionError("Windows 拒绝访问 "+self.name+"（0x80070005）。请在 Windows「设置 → 隐私和安全性 → 相机」中确认已开启桌面应用的相机访问，再点「重新连接」。")
            raise OSError(diagnostic.split(" ")[0] or "没有画面")
        finally:
            with self.process_lock:
                if proc.poll() is None:proc.terminate()
                proc.wait();proc.stdout.close();proc.stderr.close();self.proc=None

    def run(self):
        try:
            if not self.sources:
                self.error="未找到摄像头。连接设备后点击「重新连接」。";return
            if "native" in self.sources:
                for mode in ("shared","exclusive"):
                    if self.done.is_set():return
                    try:self.native(self.sources["native"],mode);return
                    except PermissionError:raise
                    except (OSError,ValueError,subprocess.TimeoutExpired):self.latest=None
            if self.done.is_set():return
            if "directshow" in self.sources:
                cap=cv2.VideoCapture(self.sources["directshow"],cv2.CAP_DSHOW)
                try:
                    while cap.isOpened() and not self.done.is_set():
                        ok,frame=cap.read()
                        if not ok:break
                        self.accept(frame);self.done.wait(.08)
                finally:cap.release()
            if not self.done.is_set():self.error=self.name+" 无法读取画面。请关闭占用相机的软件或检查物理开关，然后重新连接。"
        except Exception as e:self.error=str(e)[:180]
        finally:self.latest=None
