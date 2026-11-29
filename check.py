"""Offline checks: only a disposable test window is minimized. No camera or network."""
import json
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
from events import EventGate, other_people_watching
from observer import Scene
from types import SimpleNamespace
from concurrent.futures import Future

class Checks(unittest.TestCase):
    def test_guard_starts_with_multiple_people(self):
        for watching in (True,False):
            with self.subTest(other_person_watching=watching):
                root=tk.Tk()
                with patch.object(watch.Panel,"connect"),patch.object(watch.Panel,"tick"):
                    app=watch.Panel(root)
                now=100.
                frame=np.zeros((64,64,3),np.uint8)
                # Before the first monitored frame, the preview has not counted people.
                preview=self.scene(0,False,watching)
                # The local estimate may incorrectly flag a bystander staring past the display.
                pair=self.scene(2,False,True)
                away=self.scene(2,False,False)
                app.cam=Mock(latest=(now,frame,preview))
                app.desktop=Mock(state=None)
                app.desktop.hide.side_effect=lambda:setattr(app.desktop,"state",{})
                app.desktop.restore.side_effect=lambda:setattr(app.desktop,"state",None)
                app.vision=Mock()
                app.vision.verified.side_effect=lambda before, after, track: track==1
                app.vision.observer.gaze_at_screen.side_effect=lambda frame, face:face.looking
                app.key="dummy"
                app.awaiting_frame=False
                review=Future()

                def observe(scene,elapsed=.1):
                    nonlocal now
                    now+=elapsed
                    app.cam.latest=(now,frame,scene)
                    app.update()

                try:
                    with patch.object(app.shortcut,"ok",True),patch.object(watch.time,"monotonic",side_effect=lambda:now),patch.object(watch,"show_dialog",return_value=True),patch.object(app,"submit_review",return_value=review):
                        app.start()
                        observe(pair)
                        self.assertIsNone(app.desktop.state)
                        observe(pair)
                        self.assertTrue(app.active)
                        self.assertIsNone(app.desktop.state)
                        self.assertIsNone(app.job)
                        observe(away,elapsed=.4)
                        observe(pair,elapsed=.4)
                        observe(pair,elapsed=.5)
                        self.assertIsNone(app.job)
                        self.assertIsNone(app.desktop.state)
                        observe(pair,elapsed=.6)
                        self.assertIs(app.job,review)
                        viewers=["F2"] if watching else []
                        review.set_result((json.dumps(dict(people=2,other_viewers=viewers,uncertain=False)),20))
                        observe(pair)
                        observe(pair)
                        if watching:
                            self.assertIsNotNone(app.desktop.state)
                            self.assertIsNone(app.job)
                            observe(pair,elapsed=55)
                            self.assertTrue(app.active)
                            self.assertIsNotNone(app.desktop.state)
                            obsolete=Future()
                            with patch.object(app,"submit_review",return_value=obsolete):
                                observe(away,elapsed=.6)
                                observe(away,elapsed=1.1)
                                self.assertIs(app.job,obsolete)
                                # The camera sees the person look back before the old reply arrives.
                                observe(pair,elapsed=.4)
                                obsolete.set_result(('{"people":2,"other_viewers":[],"uncertain":false}',9))
                                observe(pair)
                                observe(pair)
                                self.assertIsNotNone(app.desktop.state)
                            pair=away
                            review=Future()
                            with patch.object(app,"submit_review",return_value=review):
                                observe(pair,elapsed=.6)
                                self.assertIsNone(app.job)
                                observe(pair,elapsed=1.1)
                                self.assertIs(app.job,review)
                                self.assertIsNotNone(app.desktop.state)
                                review.set_result(('{"people":2,"other_viewers":[],"uncertain":false}',9))
                                observe(pair)
                                observe(pair)
                        self.assertTrue(app.active)
                        self.assertIsNone(app.desktop.state)
                finally:
                    app.close()

    def test_guard_start_and_return(self):
        root=tk.Tk()
        with patch.object(watch.Panel,"connect"),patch.object(watch.Panel,"tick"):
            app=watch.Panel(root)
        now=[100.]
        requests_sent=[]
        seat_checks=[]
        frame=np.zeros((64,64,3),np.uint8)
        solo=self.scene(1,True)
        app.cam=Mock(latest=(now[0],frame,solo))
        app.desktop=Mock(state=None)
        app.desktop.hide.side_effect=lambda:setattr(app.desktop,"state",{})
        app.desktop.restore.side_effect=lambda:setattr(app.desktop,"state",None)
        app.vision=Mock()
        app.vision.verified.side_effect=lambda first,last,track: (
            track!=2 if any(face.track==track for face in first[2]) else None)
        app.vision.observer.gaze_at_screen.side_effect=lambda frame,face:face.looking
        app.key="dummy"
        app.owner_name="测试本人"
        app.awaiting_frame=False

        def submit(frame,label=None):
            result=Future()
            (seat_checks if label is None else requests_sent).append(result)
            return result

        def observe(scene,elapsed=.1):
            now[0]+=elapsed
            app.cam.latest=(now[0],frame,scene)
            app.update()

        try:
            with patch.object(app.shortcut,"ok",True),patch.object(watch.time,"monotonic",side_effect=lambda:now[0]),patch.object(watch,"show_dialog",return_value=True),patch.object(app,"submit_review",side_effect=submit):
                app.start()
                solo=self.scene(1,False)
                observe(solo)
                observe(solo)
                self.assertTrue(app.armed)
                self.assertIsNone(app.desktop.state)
                calls=app.vision.verified.call_count
                observe(self.scene(1,None))
                self.assertIsNone(app.desktop.state)
                self.assertEqual(app.vision.verified.call_count,calls)
                app.vision.observer.gaze_at_screen.assert_not_called()
                observe(self.scene(1))  # Body count stays at one after a hand covers the face.
                self.assertIsNotNone(app.desktop.state)
                self.assertEqual(len(seat_checks),1)
                seat_checks[0].set_result(('{"seat":"occupied"}',18))
                observe(self.scene(1))
                self.assertIn("座位仍有人",app.status.get())
                self.assertIsNotNone(app.desktop.state)
                self.assertEqual(len(seat_checks),1)
                returned=self.scene(1,False)
                returned[0].track=3
                observe(returned)
                self.assertIsNotNone(app.desktop.state)
                with patch.object(watch,"annotate",wraps=annotate) as draw:
                    observe(returned)
                    self.assertEqual(draw.call_args.args[2:],(3,"测试本人"))
                self.assertIsNone(app.desktop.state)
                observe(self.scene(0))
                self.assertIsNotNone(app.desktop.state)
                self.assertEqual(len(seat_checks),2)
                observe(solo,.01)
                observe(solo,.01)
                self.assertIsNone(app.desktop.state)
                seat_checks[1].set_result(('{"seat":"empty"}',7))
                observe(solo)
                self.assertNotIn("座位无人",app.status.get())
                self.assertIsNone(app.desktop.state)
                self.assertFalse(requests_sent)
                pair=self.scene(2,False,True)
                observe(pair)
                self.assertIsNone(app.desktop.state)
                observe(pair,elapsed=1.1)
                requests_sent.pop().set_result(('{"people":2,"other_viewers":["F2"],"uncertain":false}',0))
                observe(pair)
                observe(pair)
                self.assertIsNotNone(app.desktop.state)
                observe(solo,.01)
                self.assertIsNone(app.desktop.state)
                pair=self.scene(2,False,False)
                observe(pair)
                observe(pair,elapsed=1.1)
                self.assertEqual(len(requests_sent),1)
                self.assertIsNone(app.desktop.state)
                observe(solo,.01)  # A slow group request cannot delay a sole owner.
                self.assertIsNone(app.desktop.state)
                requests_sent[0].set_result(('{"people":2,"other_viewers":["F2"],"uncertain":false}',25))
                observe(solo)
                self.assertEqual(app.tokens,50)
                self.assertIsNone(app.desktop.state)
                observe(pair)
                observe(pair,elapsed=1.1)
                requests_sent[1].set_result(('{"people":2,"other_viewers":[],"uncertain":false}',20))
                observe(pair)
                observe(pair)
                self.assertIsNone(app.desktop.state)
                calls=app.vision.verified.call_count
                observe(self.scene(2,None,True))
                self.assertEqual(app.vision.verified.call_count,calls)
                self.assertEqual(len(requests_sent),2)
                observe(self.scene(0))
                self.assertIsNotNone(app.desktop.state)
                seat_checks[-1].set_result(('{"seat":"empty"}',10))
                observe(self.scene(0))
                self.assertIn("座位无人",app.status.get())
                stranger=self.scene(1,False)
                stranger[0].track=2
                observe(stranger)
                observe(stranger)
                self.assertIsNotNone(app.desktop.state)
        finally:app.close()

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
        for n,others,uncertain,expected in [(2,[],False,False),(1,[],False,None),
                (2,["F2"],False,True),(2,[],True,None),(2,["unknown"],False,None),
                (2,["F1"],False,None)]:
            self.assertIs(other_people_watching(json.dumps(dict(people=n,other_viewers=others,uncertain=uncertain)),pair,1),expected)

    def test_model_and_api(self):
        vision=Vision()
        blank=np.zeros((480,640,3),np.uint8)
        self.assertEqual(vision.inspect(blank),[])
        vec=np.ones(128,np.float32)/np.sqrt(np.float32(128));vision.enroll([vec]*8)
        self.assertEqual(Vision().refs.shape,(8,128));self.assertNotIn(vec.tobytes(),PROFILE.read_bytes())
        raw='{"people":0,"viewers":[],"uncertain":false}'
        response=Mock();response.json.return_value={"choices":[{"message":{"content":raw}}],"usage":{"total_tokens":123}}
        with patch("vision.requests.post",return_value=response) as fake:
            self.assertEqual(cloud("dummy",blank,"F1"),(raw,123))
            self.assertIn("data:image/jpeg;base64,",fake.call_args.kwargs["json"]["messages"][0]["content"][1]["image_url"]["url"])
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
        with patch.object(watch,"show_dialog",side_effect=[False,True]),patch.object(watch.win32api,"ShellExecute") as launch:
            watch.request_admin()
            launch.assert_not_called()
            watch.request_admin()
            self.assertEqual(launch.call_args.args[1],"runas")
            self.assertIn("watch.py",launch.call_args.args[3])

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
        with patch.object(watch.Panel,"connect"),patch.object(watch.Panel,"tick"):
            app=watch.Panel(root)
            root.update()
            app.plot(time.monotonic())
            self.assertTrue(len(app.chart.find_all())>0)
            self.assertEqual(app.chart.cget("background"),watch.SURFACE)
            app.close()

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
