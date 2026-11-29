"""Collect and review a bystander's sampled gaze observations."""
from collections import deque
from concurrent.futures import Future
from dataclasses import dataclass
import math
import threading

import cv2

from vision import confirm_gaze_samples


@dataclass(frozen=True)
class ReviewSettings:
    enabled: bool = False
    window: float = 10
    threshold: float = 3
    display: float = 5

    @classmethod
    def parse(cls, enabled, window, threshold, display):
        window, threshold, display = map(float, (window, threshold, display))
        if not all(map(math.isfinite, (window, threshold, display))) or not (
            2 <= window <= 60 and .5 <= threshold < window and 1 <= display <= 60
        ):
            raise ValueError("观察时段须为 2–60 秒，注视门槛至少 0.5 秒且短于观察时段，显示时长须为 1–60 秒。")
        return cls(enabled is True, window, threshold, display)


@dataclass(frozen=True)
class Sample:
    time: float
    watching: bool
    jpg: bytes
    position: str


def watching_seconds(samples, start, watching):
    return sum(right.time-max(left.time,start)
               for i,(left,right) in enumerate(zip(samples,samples[1:]),1)
               if right.time>start and right.time-left.time<=.8
               and i in watching and i+1 in watching)


def face_photo(frame, face):
    x,y,width,height=face.box
    crop=frame[max(0,y):max(0,y+height),max(0,x):max(0,x+width)]
    if crop.size==0:
        return None
    ok,jpeg=cv2.imencode(".jpg",crop,[cv2.IMWRITE_JPEG_QUALITY,90])
    return jpeg.tobytes() if ok else None


class GazeReview:
    def __init__(self, settings, key):
        self.settings=settings
        self.key=key
        self.samples={}
        self.reviewed={}
        self.next_sample=0.
        self.pending=None

    def observe(self, stamp, frame, faces, gazes, *, displaying=False):
        pending_photo=None
        if self.pending is not None:
            track,_,future=self.pending
            face=next((face for face in faces if face.track==track and track in gazes),None)
            if face is not None:
                pending_photo=face_photo(frame,face)
                if pending_photo is not None:self.pending=(track,pending_photo,future)
        if stamp<self.next_sample:
            return
        self.next_sample=stamp+.45
        start=stamp-self.settings.window
        for track,history in list(self.samples.items()):
            while history and history[0].time<start-.8:
                history.popleft()
            if not history:
                del self.samples[track]
                self.reviewed.pop(track,None)

        for face in faces:
            if face.track not in gazes:
                continue
            looking=gazes[face.track] is True
            photo=None
            if looking:
                photo=pending_photo if self.pending is not None and face.track==self.pending[0] else face_photo(frame,face)
                if photo is None:
                    looking=False
            x,_,width,_=face.box
            center=(x+width/2)/frame.shape[1]
            position="left" if center<.38 else "right" if center>.62 else "center"
            history=self.samples.setdefault(face.track,deque())
            history.append(Sample(stamp,looking,photo or b"",position))
            if self.pending is not None or displaying or stamp<self.reviewed.get(face.track,0):
                continue
            samples=tuple(history)
            watching={i for i,sample in enumerate(samples,1) if sample.watching}
            if watching_seconds(samples,start,watching)>self.settings.threshold:
                latest=photo or face_photo(frame,face)
                if latest is None:
                    continue
                self.submit(face.track,samples,start,watching,latest)
                self.reviewed[face.track]=stamp+self.settings.window

    def submit(self, track, samples, start, watching,latest):
        future=Future()
        self.pending=(track,latest,future)

        def run():
            try:
                frames=[(i,sample.time-start,sample.position,sample.jpg)
                        for i,sample in enumerate(samples,1) if i in watching]
                confirmed,usage=confirm_gaze_samples(self.key,frames)
                elapsed=watching_seconds(samples,start,confirmed & watching)
                future.set_result((elapsed>self.settings.threshold,usage))
            except Exception as exc:
                future.set_exception(exc)

        threading.Thread(target=run,name="gaze review",daemon=True).start()

    def result(self):
        if self.pending is None or not self.pending[2].done():
            return None
        _,photo,future=self.pending
        self.pending=None
        confirmed,usage=future.result()
        return confirmed,photo,usage
