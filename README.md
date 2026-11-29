# 守屏 · DesktopWatch

守屏是一款 Windows 摄像头隐私守护工具。确认本人后，它根据摄像头画面中的人员变化决定是否显示桌面内容。触发保护时会隐藏打开的窗口、任务栏和桌面图标，只显示壁纸。重新确认本人后，恢复原来的窗口。

**[下载 Windows x64 安装包](https://github.com/user-li9527/DesktopWatch/releases/latest)**

## 安装和使用

1. 在 Releases 下载最新版 Windows x64 安装包，运行安装向导并选择目录。
2. 从桌面或开始菜单打开「守屏」，按提示确认管理员权限和摄像头访问。
3. 在右上角「设置」填写姓名和 DeepSeek API Key，选择摄像头。
4. 点击「录入本人」，按提示完成录入，然后点击「开始守护」。检测到多人时，守屏等待视线状态稳定约 1 秒，再复核其他人是否在看屏幕。等待期间维持当前的桌面状态，确认有人注视屏幕时隐藏桌面。只剩本人并通过核验，或复核确认其他人未注视屏幕后，桌面会自动恢复。
5. 按应急恢复快捷键随时停止守护并恢复桌面。默认是 **Ctrl + Alt + F12**，可在右上角「设置」更改。点击主窗口的 **×** 会恢复桌面并退出。

此版本的安装包尚未签名。Windows 可能显示 SmartScreen 发布者提示。守屏通过隐藏桌面内容提供隐私保护，Windows 的系统锁屏仍可通过 **Win + L** 使用。

## 识别与数据

- 人数检测及本人核验在本机执行。单人场景中的身份核验使用两帧清晰画面。姓名仅用于本机预览。
- 守护期间，识别不到已确认的本人时，守屏隐藏桌面，并发送一帧给 DeepSeek 复核座位是否有人。多人场景可发送画面复核其他人的视线。恢复桌面需要通过本地本人核验。
- API Key、姓名、摄像头选择和人脸特征保存在当前用户的 `%LOCALAPPDATA%\DesktopWatch`，由 Windows 加密。卸载保留该目录，同一账号重装可继续使用原设置。
- 安装包包含运行环境和识别模型。DeepSeek 复核需要网络及用户自己的 API Key。用量图展示 DeepSeek 返回的 Token 用量。

## 从源码运行

环境为 Windows 10 或 11（x64）、Python 3.13（x64）和可用的本机摄像头。仓库包含模型文件和从 [NativeCamera.cs](NativeCamera.cs) 编译的相机辅助程序。

```powershell
py -3.13 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe watch.py
```

运行自动测试：

```powershell
& .\.venv\Scripts\python.exe check.py
```

## 构建安装包

安装 NSIS 3.13，并设置以下命令中的编译器路径：

```powershell
& .\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
& .\packaging\build.ps1 -NsisCompiler "C:\Program Files (x86)\NSIS\makensis.exe"
```

安装包生成在 `release` 目录。

## 许可证

守屏项目的原创源码使用 [MIT 许可证](LICENSE)。第三方模型和运行依赖适用各自的许可证。

| 模型 | 上游 | 授权文本 |
| --- | --- | --- |
| YuNet | [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) | [MIT](models/face_detection_yunet-LICENSE.txt) |
| SFace | [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) | [Apache 2.0](models/face_recognition_sface-LICENSE.txt) |
| YOLOX | [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox) | [Apache 2.0](models/yolox-LICENSE.txt) |
| 头部姿态及视线估计 | [Open Model Zoo](https://github.com/openvinotoolkit/open_model_zoo) | [Apache 2.0](models/open-model-zoo-LICENSE.txt) |

安装版的运行依赖许可证位于安装目录中的 `_internal\licenses`。
