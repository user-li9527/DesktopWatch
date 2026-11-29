"""Local body counting, gaze estimation and geometrical tracking (no identity embeddings)."""
import math
import cv2
import numpy as np
import openvino as ov
from desktop import ROOT

class Face:
    def __init__(self,row):
        self.row=row.copy()
        self.box=tuple(map(int,row[:4]))
        self.looking=None
        self.track=0

class Scene(list):
    count=0

def overlap(a,b):
    x,y,w,h=a;u,v,s,t=b
    inter=max(0,min(x+w,u+s)-max(x,u))*max(0,min(y+h,v+t)-max(y,v))
    return inter/max(1,w*h+s*t-inter)

class Observer:
    def __init__(self):
        core=ov.Core()
        def compile(name):
            return core.compile_model(str(ROOT/"models"/name),"CPU",{"INFERENCE_NUM_THREADS":4,"PERFORMANCE_HINT":"LATENCY","NUM_STREAMS":"1"})
        self.people_net=compile("yolox.onnx")
        self.pose=compile("head-pose-estimation-adas-0001.xml")
        self.gaze=compile("gaze-estimation-adas-0002.xml")
        grids=[];strides=[]
        for stride in (8,16,32):
            y,x=np.mgrid[:640//stride,:640//stride]
            grids.append(np.column_stack((x.ravel(),y.ravel())));strides.extend([stride]*x.size)
        self.grid=np.concatenate(grids);self.stride=np.array(strides)[:,None]
        self.previous=[];self.uid=0

    def bodies(self,frame):
        h,w=frame.shape[:2];scale=640/max(h,w)
        img=np.full((640,640,3),114,np.uint8)
        small=cv2.resize(frame,(max(1,int(w*scale)),max(1,int(h*scale))))
        img[:small.shape[0],:small.shape[1]]=small
        pred=self.people_net(cv2.dnn.blobFromImage(img,swapRB=True))[0][0]
        scores=pred[:,4]*pred[:,5]
        keep=(scores>.38)&(pred[:,5:].argmax(axis=1)==0)
        if not keep.any():return []
        p=pred[keep];s=self.stride[keep]/scale
        wh=np.exp(p[:,2:4])*s
        boxes=np.column_stack(((p[:,:2]+self.grid[keep])*s-wh/2,wh)).astype(int).tolist()
        idx=cv2.dnn.NMSBoxes(boxes,scores[keep].tolist(),.38,.45)
        return [boxes[int(i)] for i in np.asarray(idx).flatten()]

    def gaze_at_screen(self,frame,f):
        x,y,w,h=f.box
        if min(w,h)<48:return None
        def crop(cx,cy,size,out):
            if size<6 or cx-size/2<0 or cy-size/2<0 or cx+size/2>=frame.shape[1] or cy+size/2>=frame.shape[0]:return None
            return cv2.dnn.blobFromImage(cv2.getRectSubPix(frame,(int(size),int(size)),(float(cx),float(cy))),size=(out,out))
        head=crop(x+w/2,y+h/2,max(w,h),60)
        if head is None:return None
        res=self.pose(head)
        angles=np.array([[res[self.pose.output("angle_"+axis+"_fc")].item() for axis in ("y","p","r")]],np.float32)
        eye1,eye2=f.row[4:6],f.row[6:8]
        size=np.linalg.norm(eye1-eye2)*.62
        # Open Model Zoo demo uses the eye on image-left as left_eye_image.
        left,right=sorted((eye1,eye2),key=lambda eye:eye[0])
        a=crop(*left,size,60);b=crop(*right,size,60)
        if a is None or b is None:return None
        gx,gy,gz=self.gaze({"left_eye_image":a,"right_eye_image":b,"head_pose_angles":angles})[0].reshape(3)
        if not np.isfinite((gx,gy,gz)).all():return None
        gz=-gz  # Frontal eyes produce a negative depth component in this model.
        if gz<=0:return False
        horizontal=math.degrees(math.atan2(gx,gz))
        vertical=math.degrees(math.atan2(gy,gz))
        position=(x+w/2)/frame.shape[1]
        return self.is_bystander_direction(position,horizontal,vertical)

    def is_bystander_direction(self,position,horizontal,vertical):
        # The display is below the webcam. The model's vertical axis points up.
        if not -45<=vertical<=12:
            return False
        if .38<=position<=.62:
            return abs(horizontal)<=18
        inward=1 if position<.38 else -1
        if not 8<=inward*horizontal<=42:
            return False
        # Estimate the change in direction to the webcam for an off-center observer.
        offset=math.degrees(math.atan((1-2*position)*math.tan(math.radians(32))))
        return abs(horizontal-offset)<32

    def describe(self,frame,scene):
        bodies=self.bodies(frame)
        # One person box accounts for at most one face; count unmatched faces separately.
        remaining=set(range(len(bodies)));extra=0
        for f in scene:
            x,y,w,h=f.box;cx=x+w/2;cy=y+h/2
            fits=[i for i in remaining if bodies[i][0]<=cx<=bodies[i][0]+bodies[i][2] and bodies[i][1]<=cy<=bodies[i][1]+bodies[i][3]]
            if fits:remaining.remove(min(fits,key=lambda i:bodies[i][2]*bodies[i][3]))
            else:extra+=1
            candidates=[old for old in self.previous if overlap(f.box,old.box)>.35]
            if len(candidates)==1 and sum(overlap(n.box,candidates[0].box)>.35 for n in scene)==1:
                f.track=candidates[0].track
            else:
                self.uid+=1;f.track=self.uid
        scene.count=len(bodies)+extra
        self.previous=scene
