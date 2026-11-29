"""Track occupancy transitions from camera frames."""
import json


class EventGate:
    def __init__(self):
        self.count = None
        self.event = 0
        self.version = 0
        self.signature = None
        self.owner = None
        self.used = False
        self.requests = 0
        self.local_failures = 0
        self.retry_at = 0
        self.detail = ""
        self.review_track = None
        self.gazes = None
        self.gaze_started_at = 0
        self.next_gaze_check = 0
        self.other_viewers = False

    def observe(self, scene, recovering=False):
        tracks = tuple(sorted(face.track for face in scene))
        lost_owner = self.owner is not None and self.owner not in tracks
        signature = (scene.count, tracks)
        changed = self.signature != signature
        if changed:
            self.version += 1
            self.signature = signature

        if scene.count == self.count and not lost_owner and not (changed and (recovering or scene.count>1)):
            return False

        self.count = scene.count
        self.event += 1
        self.owner = None
        self.used = False
        self.requests = self.local_failures = 0
        self.retry_at = 0
        self.detail = ""
        self.review_track = None
        self.gazes = None
        self.gaze_started_at = 0
        self.next_gaze_check = 0
        self.other_viewers = False
        return lost_owner


def presence(content):
    answer=json.loads(content)
    if isinstance(answer,dict):
        result=answer.get("seat")
        if result in ("occupied","empty","uncertain"):
            return result
    raise ValueError("座位检测结果格式异常")


def other_people_watching(content, scene, track):
    answer = json.loads(content)
    if (not isinstance(answer,dict) or type(answer.get("people")) is not int
            or answer["people"]!=scene.count or answer.get("uncertain") is not False
            or not any(face.track==track for face in scene)):
        return None
    labels={f"F{i}" for i,face in enumerate(scene,start=1) if face.track!=track}
    if scene.count>len(scene):
        labels.add("unknown")
    viewers=answer.get("other_viewers")
    if not isinstance(viewers,list) or any(not isinstance(label,str) or label not in labels for label in viewers):
        return None
    return bool(viewers)
