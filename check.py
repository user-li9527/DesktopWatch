"""Offline checks: only a disposable test window is minimized. No camera or network."""
import json
import math
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch,Mock
from pathlib import Path
sandbox=tempfile.TemporaryDirectory()
os.environ["LOCALAPPDATA"]=sandbox.name
import numpy as np
import cv2
import tkinter as tk
import desktop
import watch
from vision import Vision, annotate, cloud, PROFILE
from PIL import ImageDraw
from events import EventGate, confirmed_viewer_tracks
from observer import Face, Observer, Scene
from gaze_review import GazeReview,ReviewSettings,Sample,watching_seconds
from types import SimpleNamespace
from contextlib import contextmanager

class Checks(unittest.TestCase):
    def test_unreadable_saved_profile_allows_new_enrollment(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"profile.bin"
            path.write_bytes(b"invalid protected data")
            with patch("vision.PROFILE",path):
                vision=Vision()
                self.assertIsNone(vision.refs)
                self.assertTrue(vision.profile_error)
                self.assertEqual(path.read_bytes(),b"invalid protected data")
                vector=np.full(128,1/np.sqrt(128),dtype=np.float32)
                vision.enroll([vector]*8)
                np.testing.assert_equal(Vision().refs,np.stack([vector]*8))

    def test_recovery_process_does_not_load_camera_or_gui(self):
        import subprocess
        script="""
import runpy, sys, os
from unittest.mock import patch
sys.argv=['watch.py','--watch-parent',str(os.getpid())]
with patch('win32event.WaitForSingleObject'):
    try:
        runpy.run_path('watch.py',run_name='__main__')
    except SystemExit as exc:
        assert not exc.code
assert not {'cv2','openvino','tkinter'}.intersection(sys.modules)
"""
        result=subprocess.run([sys.executable,"-c",script],cwd=watch.ROOT,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_preview_only_loads_face_detection(self):
        with patch("vision.Observer") as observer, patch("vision.cv2.FaceRecognizerSF.create") as recognizer:
            vision=Vision()
            frame=np.zeros((64,64,3),np.uint8)
            vision.inspect(frame)
            observer.assert_not_called()
            recognizer.assert_not_called()
            vision.monitoring=True
            vision.inspect(frame)
            vision.inspect(frame)
            observer.assert_called_once()
            self.assertEqual(observer.return_value.describe.call_count,2)

    def test_preview_recovers_its_connection_hint(self):
        with self.guard() as (app,observe,api):
            app.cam.error="测试断流"
            app.cam.latest=None
            app.update()
            self.assertEqual(app.hint.get(),"测试断流")
            observe(self.scene(1,False))
            self.assertIn("已连接",app.hint.get())

    def test_review_skips_encoding_unwatched_samples(self):
        review=GazeReview(ReviewSettings.parse(True,4,1,2),"dummy")
        frame=np.zeros((64,64,3),np.uint8)
        scene=self.scene(1,False)
        with patch("gaze_review.cv2.imencode",wraps=cv2.imencode) as encode:
            for i,state in enumerate([True,False,None,True]):
                review.observe(100+i*.5,frame,scene,{1:state})
            self.assertEqual(encode.call_count,2)
            self.assertIsNone(review.pending)

    def test_failed_journal_update_is_retried_before_minimizing(self):
        root=tk.Tk()
        root.title("DesktopWatch journal test")
        root.update()
        hwnd=desktop.w.GetParent(root.winfo_id())
        try:
            with patch.object(desktop,"tops",return_value=[]) as windows, patch.object(desktop,"shell_windows",return_value=[]), patch.object(desktop.w,"GetForegroundWindow",return_value=hwnd):
                guard=desktop.Desktop()
                guard.hide()
                windows.return_value=[hwnd]
                with patch.object(desktop,"atomic",side_effect=PermissionError):
                    with self.assertRaises(PermissionError):
                        guard.hide()
                self.assertFalse(desktop.w.IsIconic(hwnd))
                guard.hide()
                self.assertTrue(desktop.w.IsIconic(hwnd))
                guard.restore()
                self.assertFalse(desktop.w.IsIconic(hwnd))
        finally:
            root.destroy()
            desktop.JOURNAL.unlink(missing_ok=True)

    def test_gaze_review_tracks_people_separately_and_keeps_latest_photo(self):
        settings=ReviewSettings.parse(True,4,1,2)
        review=GazeReview(settings,"dummy")
        frame=np.zeros((64,64,3),np.uint8)
        pair=self.scene(2,True,True)
        initial=[{1:True,2:False},{1:True,2:True},{1:True,2:True}]
        with patch("gaze_review.confirm_gaze_samples",side_effect=lambda key,frames:({f[0] for f in frames},10)) as api:
            for i,gazes in enumerate(initial):
                review.observe(100+i*.5,frame,pair,gazes)
            self.assertIsNone(review.pending)  # Exactly the threshold is insufficient.
            review.observe(101.5,frame,pair,{1:True,2:False})
            self.assertEqual(review.pending[0],1)
            review.pending[2].result(timeout=2)
            frame.fill(200)
            review.observe(102,frame,pair,{1:False,2:False})
            confirmed,photo,usage=review.result()
            self.assertTrue(confirmed)
            self.assertEqual(usage,10)
            image=cv2.imdecode(np.frombuffer(photo,np.uint8),cv2.IMREAD_COLOR)
            self.assertEqual(image.shape,(20,20,3))
            self.assertEqual(int(image.mean()),200)
            api.assert_called_once()
        samples=[Sample(t,True,b"","center") for t in (0,.5,1,2,2.5)]
        self.assertEqual(watching_seconds(samples,.25,{1,2,3,4,5}),1.25)
        self.assertEqual(watching_seconds(samples,0,{1,3,4,5}),.5)

    def test_camera_and_below_count_as_watching(self):
        observer=Observer.__new__(Observer)
        observer.pose=Mock(return_value={axis:np.zeros(1) for axis in ("y","p","r")})
        observer.pose.output.side_effect=lambda name:name[6]
        observer.gaze=Mock()
        frame=np.zeros((200,200,3),np.uint8)
        face=Face(np.array([50,50,100,100,80,95,120,95],np.float32))
        for horizontal,vertical,expected in ((0,0,True),(0,-40,True),(0,-55,False),
                                             (0,24,False),(40,-20,False)):
            with self.subTest(horizontal=horizontal,vertical=vertical):
                observer.gaze.return_value=[np.array([math.tan(math.radians(horizontal)),
                                                      math.tan(math.radians(vertical)),-1])]
                self.assertIs(observer.gaze_at_screen(frame,face),expected)

    def test_bystanders_must_look_toward_the_screen_from_their_side(self):
        observer=Observer.__new__(Observer)
        for position,angle,expected in ((.2,22,True),(.2,0,False),(.2,-22,False),(.2,65,False),
                                        (.8,-22,True),(.8,0,False),(.8,22,False),(.8,-65,False),
                                        (.5,0,True),(.5,25,False),(.5,-25,False)):
            with self.subTest(position=position,angle=angle):
                self.assertIs(observer.is_bystander_direction(position,angle,-10),expected)

    def test_gaze_labels_on_camera_preview(self):
        frame=np.zeros((120,480,3),np.uint8)
        scene=self.scene(3,True,False,None)
        with patch.object(ImageDraw.ImageDraw,"text",autospec=True) as draw:
            annotate(frame,scene,1,"本人",gazes={1:True,2:False,3:None})
        self.assertEqual([call.args[2] for call in draw.call_args_list],
                         ["本人 · 注视","F2 · 未注视","F3 · 待确认"])

    def test_guard_starts_with_multiple_people(self):
        for looking in (True,False,None):
            with self.subTest(other_person_looking=looking):
                with self.guard(key="stored-key") as (app,observe,api):
                    pair=self.scene(2,False,looking)
                    observe(pair)
                    observe(pair)
                    self.assertTrue(app.active)
                    self.assertEqual(app.desktop.state is not None,looking is True)
                    self.assertEqual(app.preview_gazes,{2:looking})
                    observe(self.scene(2,False,True),.3)
                    self.assertIsNotNone(app.desktop.state)
                    observe(self.scene(2,False,None),.3)
                    self.assertIsNotNone(app.desktop.state)
                    observe(self.scene(2,True,False),.3)
                    self.assertIsNone(app.desktop.state)
                    api.assert_not_called()

    def test_guard_start_and_return(self):
        with self.guard() as (app,observe,api):
            solo=self.scene(1,True)
            observe(solo)
            observe(solo)
            self.assertTrue(app.armed)
            self.assertIsNone(app.desktop.state)
            calls=app.vision.verified.call_count
            observe(self.scene(1,None))
            self.assertEqual(app.vision.verified.call_count,calls)
            self.assertIsNone(app.desktop.state)
            observe(self.scene(1))
            self.assertIsNotNone(app.desktop.state)
            observe(self.scene(1))
            returned=self.scene(1,False)
            returned[0].track=3
            observe(returned)
            with patch.object(watch,"annotate",wraps=annotate) as draw:
                observe(returned)
                self.assertEqual(draw.call_args.args[2:],(3,"Owner"))
                self.assertEqual(draw.call_args.kwargs["gazes"],{})
            self.assertIsNone(app.desktop.state)
            observe(self.scene(0))
            self.assertIsNotNone(app.desktop.state)
            stranger=self.scene(1,True)
            stranger[0].track=2
            observe(stranger)
            observe(stranger)
            self.assertIsNotNone(app.desktop.state)
            observe(solo)
            observe(solo)
            self.assertIsNone(app.desktop.state)
            api.assert_not_called()

    def test_only_a_stranger_looking_triggers_at_start(self):
        with self.guard() as (app,observe,api):
            stranger=self.scene(1,False)
            stranger[0].track=2
            observe(stranger)
            observe(stranger)
            self.assertIsNone(app.desktop.state)
            looking=self.scene(1,True)
            looking[0].track=2
            observe(looking,.3)
            self.assertIsNotNone(app.desktop.state)
            api.assert_not_called()

    def test_only_owner_departure_hides_when_bystander_option_is_off(self):
        with self.guard() as (app,observe,api):
            app.hide_on_bystander.set(False)
            pair=self.scene(2,False,True)
            observe(pair)
            observe(pair)
            self.assertIsNone(app.desktop.state)
            self.assertEqual(app.preview_gazes,{2:True})
            app.cam.latest=None
            app.update()
            self.assertIsNone(app.desktop.state)
            observe(pair)
            observe(pair)
            stranger=self.scene(2,True)
            stranger[0].track=2
            observe(stranger)  # The owner may still be the second detected body.
            observe(stranger)
            self.assertIsNone(app.desktop.state)
            stranger.count=1
            observe(stranger)
            self.assertIsNotNone(app.desktop.state)
            observe(pair)
            observe(pair)
            self.assertIsNone(app.desktop.state)
            observe(self.scene(0))
            self.assertIsNotNone(app.desktop.state)
            api.assert_not_called()

    @contextmanager
    def guard(self,key=""):
        root=tk.Tk()
        with patch.object(watch.Panel,"connect"),patch.object(watch.Panel,"tick"):
            app=watch.Panel(root)
        now=100.
        frame=np.zeros((64,64,3),np.uint8)
        app.cam=Mock(latest=(now,frame,self.scene(0)))
        app.desktop=Mock(state=None)
        app.desktop.hide.side_effect=lambda:setattr(app.desktop,"state",{})
        app.desktop.restore.side_effect=lambda:setattr(app.desktop,"state",None)
        app.vision=Mock()
        app.vision.verified.side_effect=lambda first,last,track: (
            track!=2 if any(face.track==track for face in first[2]) else None)
        app.vision.observer.gaze_at_screen.side_effect=lambda frame,face:face.looking
        app.key=key
        app.owner_name="Owner"
        app.awaiting_frame=False

        def observe(scene,elapsed=.1):
            nonlocal now
            now+=elapsed
            app.cam.latest=(now,frame,scene)
            app.update()

        try:
            with patch.object(app.shortcut,"ok",True),patch.object(watch.time,"monotonic",side_effect=lambda:now),patch.object(watch,"show_dialog",return_value=True),patch("vision.requests.post",side_effect=AssertionError("Guard contacted the API")) as api:
                app.start()
                self.assertTrue(app.active)
                yield app,observe,api
        finally:
            app.close()

    def scene(self, count, *looks):
        scene = Scene(SimpleNamespace(track=i + 1, looking=look, box=(0, 0, 20, 20))
                      for i, look in enumerate(looks))
        scene.count = count
        return scene

    def test_immediate_count_changes(self):
        gate=EventGate()
        for event,count in enumerate((0,1,2,3,2,1,0,2),start=1):
            for _ in range(2):
                gate.observe(self.scene(count))
                self.assertEqual(gate.count,count)
                self.assertEqual(gate.event,event)

    def test_group_reply(self):
        pair=self.scene(2,False,False)
        for n,others,uncertain,expected in [(2,[],False,set()),(1,[],False,None),
                (2,["F2"],False,{2}),(2,[],True,None),(2,["unknown"],False,None),
                (2,["F1"],False,None)]:
            self.assertEqual(confirmed_viewer_tracks(json.dumps(dict(people=n,other_viewers=others,uncertain=uncertain)),pair,1),expected)

    def test_model_and_api(self):
        vision=Vision()
        blank=np.zeros((480,640,3),np.uint8)
        self.assertEqual(vision.inspect(blank),[])
        vec=np.ones(128,np.float32)/np.sqrt(np.float32(128));vision.enroll([vec]*8)
        self.assertEqual(Vision().refs.shape,(8,128));self.assertNotIn(vec.tobytes(),PROFILE.read_bytes())
        raw='{"people":0,"viewers":[],"uncertain":false}'
        response=Mock();response.json.return_value={"choices":[{"message":{"content":raw}}],"usage":{"total_tokens":123}}
        with patch("vision.requests.post",return_value=response) as fake:
            previous=np.full_like(blank,255)
            self.assertEqual(cloud("dummy",blank,"F1",previous),(raw,123))
            parts=fake.call_args.kwargs["json"]["messages"][0]["content"]
            self.assertEqual([part["type"] for part in parts],["text","image_url","image_url"])
            self.assertIn("turning",parts[0]["text"])
            self.assertIn("screen directly below",parts[0]["text"])
            self.assertNotEqual(parts[1]["image_url"],parts[2]["image_url"])
            self.assertIn("data:image/jpeg;base64,",parts[2]["image_url"]["url"])
            self.assertEqual(cloud("dummy",blank),(raw,123))
            prompt=fake.call_args.kwargs["json"]["messages"][0]["content"][0]["text"]
            self.assertIn("occupied, empty, or uncertain",prompt)
            self.assertIn("face is covered",prompt)
        self.assertEqual(vision.rec.feature(blank[:112,:112].copy()).shape,(1,128))

    def test_verify_owner_without_a_gaze_measurement(self):
        vision=Vision.__new__(Vision)
        vector=np.ones(128,np.float32)/np.sqrt(128)
        vision.refs=np.stack([vector]*8)
        vision.clear_crop=Mock(return_value=np.zeros((112,112,3),np.uint8))
        vision.feature=Mock(return_value=vector)
        self.assertTrue(vision.verified((1,None,self.scene(1,False)),(1.1,None,self.scene(1,None)),1))
        self.assertEqual(vision.feature.call_count,2)
    def test_restore_test_window(self):
        root=tk.Tk();root.title("DesktopWatch isolated window test");root.update()
        w=desktop.w; h=w.GetParent(root.winfo_id());before=w.GetWindowPlacement(h)
        try:
            with patch.object(desktop,"tops",return_value=[h]),patch.object(desktop,"shell_windows",return_value=[]),patch.object(w,"GetForegroundWindow",return_value=h):
                d=desktop.Desktop();d.hide();root.update()
                self.assertTrue(w.IsIconic(h));d.restore();root.update()
                self.assertFalse(w.IsIconic(h));self.assertEqual(before[4],w.GetWindowPlacement(h)[4]);self.assertFalse(desktop.JOURNAL.exists())
        finally:root.destroy()
    def test_native_camera_preview(self):
        root=tk.Tk()
        frame=np.zeros((480,640,3),np.uint8)
        class NativeCameraStub:
            def __init__(self,vision,name,sources):
                self.name=name
                self.sources=sources
                self.latest=(time.monotonic(),frame,vision.inspect(frame))
                self.error="Windows 拒绝访问（0x80070005）"
            def cancel(self):pass
        with patch.object(watch,"devices",return_value={"测试摄像头":{"native":0}}),patch.object(watch,"Camera",NativeCameraStub),patch.object(watch.Panel,"tick"):
            panel=watch.Panel(root)
        try:
            panel.update()
            self.assertEqual(panel.cam.sources,{"native":0})
            self.assertGreater(panel.photo.width(),0)
            panel.cam.latest=None
            panel.update()
            self.assertIn("0x80070005",panel.hint.get())
            self.assertFalse(panel.preview.cget("image"))
        finally:panel.close()

    def test_startup_requests_admin_only_after_consent(self):
        with tempfile.TemporaryDirectory(dir=sandbox.name) as directory:
            root=Path(directory)
            exe=root/"build/app/DesktopWatch/DesktopWatch.exe"
            exe.parent.mkdir(parents=True)
            exe.touch()
            with patch.object(watch,"ROOT",root),patch.object(watch.sys,"frozen",False,create=True),patch.object(watch,"show_dialog",side_effect=[False,True]),patch.object(watch.win32api,"ShellExecute") as launch:
                watch.request_admin()
                launch.assert_not_called()
                watch.request_admin()
                self.assertEqual(launch.call_args.args[1:5],("runas",str(exe),"",str(exe.parent)))
            with patch.object(watch.sys,"frozen",True,create=True),patch.object(watch.sys,"executable",str(exe)),patch.object(watch,"show_dialog",return_value=True),patch.object(watch.win32api,"ShellExecute") as launch:
                watch.request_admin()
                self.assertEqual(launch.call_args.args[1:5],("runas",str(exe),"",str(exe.parent)))
            exe.unlink()
            with patch.object(watch,"ROOT",root),patch.object(watch.sys,"frozen",False,create=True),patch.object(watch,"show_dialog") as message,patch.object(watch.win32api,"ShellExecute") as launch:
                watch.request_admin()
                launch.assert_not_called()
                self.assertIn("安装",message.call_args.args[2])

    def test_dark_confirmation_buttons(self):
        root=tk.Tk()
        watch.dark_theme(root)
        try:
            for label,expected in (("取消",False),("确定",True)):
                colors=[]
                def click():
                    dialog=root.winfo_children()[0]
                    colors.append(dialog.cget("background"))
                    content=dialog.winfo_children()[0]
                    buttons=content.winfo_children()[-1]
                    next(button for button in buttons.winfo_children()
                         if button.cget("text")==label).invoke()
                root.after(100,click)
                result=watch.show_dialog(root,"开始守护","确认启动",cancel="取消")
                self.assertEqual(result,expected)
                self.assertEqual(colors,[watch.BACKGROUND])
        finally:
            root.destroy()

    def test_panel(self):
        root=tk.Tk()
        path=Path(sandbox.name)/"guard-option-settings.bin"
        with patch.object(watch.Panel,"connect"),patch.object(watch.Panel,"tick"),patch.object(watch,"SETTINGS",path):
            app=watch.Panel(root)
            root.update()
            form=root.winfo_children()[0]
            self.assertFalse(any(isinstance(widget,tk.Canvas) for widget in form.winfo_children()))
            buttons=next(widget for widget in form.winfo_children() if widget.grid_slaves(row=1))
            option=buttons.grid_slaves(row=1,column=0)[0]
            self.assertTrue(app.hide_on_bystander.get())
            option.invoke()
            self.assertFalse(app.hide_on_bystander.get())
            app.close()
            app=watch.Panel(tk.Tk())
            try:
                self.assertFalse(app.hide_on_bystander.get())
            finally:app.close()

    def test_settings_save_and_close(self):
        from tkinter import ttk
        root=tk.Tk()
        path=Path(sandbox.name)/"test-settings.bin"
        old_key=Path(sandbox.name)/"test-legacy-api.bin"
        watch.store(old_key,b"existing-key")
        registrations=[]
        def register(combo):
            shortcut=Mock(combo=combo,label=" + ".join(combo),ok=combo!=("Ctrl + Shift","F9"))
            shortcut.pressed.is_set.return_value=False
            registrations.append(shortcut)
            return shortcut

        with patch.object(watch,"KEY",old_key),patch.object(watch,"SETTINGS",path),patch.object(watch,"EmergencyKey",side_effect=register),patch.object(watch.Panel,"connect"),patch.object(watch.Panel,"tick"):
            app=watch.Panel(root)
            app.camera_name.set("测试摄像头")
            app.device_choices={"测试摄像头":{"native":0}}
            self.assertEqual(app.key,"existing-key")
            app.open_settings()
            form=app.settings_window.winfo_children()[0]
            self.assertNotIn("导入视线校准",[w.cget("text") for w in form.winfo_children() if isinstance(w,ttk.Button)])
            entries=[w for w in form.winfo_children() if isinstance(w,ttk.Entry) and not isinstance(w,ttk.Combobox)]
            self.assertEqual(entries[1].get(),"existing-key")
            entries[0].insert(0,"王小明")
            combos=[w for w in form.winfo_children() if isinstance(w,ttk.Combobox)]
            camera,modifiers,key=combos
            self.assertEqual((modifiers.get(),key.get()),watch.DEFAULT_HOTKEY)
            modifiers.set("Ctrl + Shift")
            key.set("F9")
            save=next(w for w in form.winfo_children() if isinstance(w,ttk.Button) and w.cget("text")=="保存")
            original=app.shortcut
            save.invoke()
            self.assertIs(app.shortcut,original)
            self.assertFalse(path.exists())
            original.finish.assert_not_called()
            registrations[-1].finish.assert_called_once()
            key.set("K")
            with patch.object(watch,"store",side_effect=PermissionError):
                save.invoke()
                self.assertIs(app.shortcut,original)
                registrations[-1].finish.assert_called_once()
            save.invoke()
            self.assertEqual(app.owner_name,"王小明")
            self.assertEqual(app.shortcut.combo,("Ctrl + Shift","K"))
            self.assertIn("Ctrl + Shift + K",app.recovery_hint.get())
            original.finish.assert_called_once()
            self.assertNotIn(b"existing-key",path.read_bytes())
            app.open_settings()
            camera=Mock()
            desktop=Mock()
            app.cam=camera
            app.desktop=desktop
            root.tk.call(root.protocol("WM_DELETE_WINDOW"))
            camera.cancel.assert_called_once()
            desktop.restore.assert_called_once()
            root=tk.Tk()
            app=watch.Panel(root)
            try:
                self.assertEqual((app.owner_name,app.key,app.preferred_camera),("王小明","existing-key","测试摄像头"))
                self.assertEqual(app.shortcut.combo,("Ctrl + Shift","K"))
            finally:app.close()

    def test_name_only_in_local_preview(self):
        face=SimpleNamespace(track=9,box=(60,50,80,80))
        frame=np.full((180,200,3),125,np.uint8)
        numeric=annotate(frame,[face])
        self.assertTrue(np.array_equal(numeric,annotate(frame,[face],8,"王小明")))
        named=annotate(frame,[face],9,"王小明")
        self.assertFalse(np.array_equal(numeric,named))
        self.assertTrue(np.any(named[22:49,85:130]!=frame[22:49,85:130]))
        self.assertTrue(np.array_equal(named[22:47,60:65],frame[22:47,60:65]))

if __name__=="__main__":unittest.main()
