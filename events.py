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

    def observe(self, scene, recovering=False):
        tracks = tuple(sorted(face.track for face in scene))
        lost_owner = self.owner is not None and self.owner not in tracks
        signature = (scene.count, tracks)
        changed = self.signature != signature
        if changed:
            self.version += 1
            self.signature = signature

        if scene.count == self.count and not lost_owner and not (recovering and changed):
            return False

        self.count = scene.count
        self.event += 1
        self.owner = None
        self.used = False
        self.requests = self.local_failures = 0
        self.retry_at = 0
        self.detail = ""
        return lost_owner


def presence(content):
    answer=json.loads(content)
    if isinstance(answer,dict):
        result=answer.get("seat")
        if result in ("occupied","empty","uncertain"):
            return result
    raise ValueError("座位检测结果格式异常")


def agrees(content, scene, track):
    answer = json.loads(content)
    return (type(answer.get("people")) is int and answer["people"] == scene.count
            and answer.get("uncertain") is False and answer.get("other_viewers") == []
            and any(face.track == track for face in scene))
