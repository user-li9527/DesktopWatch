# 守屏 · DesktopWatch

守屏是一款适用于 Windows 10 和 11（x64）的摄像头隐私工具。检测到本人离开或旁人看向屏幕时，它可以隐藏打开的窗口、任务栏和桌面图标，只留下壁纸。本人通过核验后，守屏会按当前设置恢复窗口。

**[下载 Windows x64 安装包](https://github.com/user-li9527/DesktopWatch/releases/latest)**

## v1.0.16 更新

- 打开预览时只加载人脸检测模型，录入或启动守护时再加载相应模型。同一台电脑上用 640×480 空白帧各测 5 次，视觉模块初始化到完成首帧检测的中位耗时从 473 毫秒降到 18 毫秒。计时不含摄像头连接和应用整体启动。
- 负责异常退出后恢复桌面的后台进程只加载 Windows 恢复功能。桌面状态写入失败后，守屏会在下次最小化窗口前重新保存，便于恢复原来的窗口。
- 摄像头恢复出图后，连接提示会同步刷新。已保存的本人特征无法读取时，可以打开应用并重新录入。
- 开启 DeepSeek 复核时，常规采样只压缩候选注视画面；等待复核结果时仍保留该旁人最近可取得的照片。

## 安装和使用

1. 在 Releases 的 **Assets** 中下载 `DesktopWatch-版本号-x64-Setup.exe`，运行安装向导并选择安装目录。
2. 从桌面或开始菜单打开「守屏」，按提示确认管理员权限和摄像头访问。
3. 在右上角「设置」填写姓名、选择摄像头。
4. 点击「录入本人」，按提示完成录入，再点击「开始守护」。录入用于核验本人，视线检测使用内置规则。
5. 按应急恢复快捷键随时停止守护并恢复桌面。默认是 **Ctrl + Alt + F12**，可在右上角「设置」更改。点击主窗口的 **×** 会恢复桌面并退出。

安装包未签名，Windows 可能显示 SmartScreen 发布者提示。需要锁定电脑时，请使用 Windows 的 **Win + L**。

## 本机守护

「录入本人」下的 **检测到非本人注视时返回桌面** 默认勾选。取消勾选后，守屏只在检测到本人离开时触发自动隐藏。暂时看不清本人的脸或摄像头画面超时时，守屏会等待新的画面确认。

摄像头预览会显示旁人的视线状态。位置以摄像头画面为准，左侧旁人需看向屏幕右半侧，右侧旁人需看向屏幕左半侧，居中的旁人需看向前方。本机守护可离线运行。

## DeepSeek 注视复核与拍照（可选）

此功能默认关闭。在「设置」填写 DeepSeek API Key，勾选 **启用 DeepSeek 注视复核与拍照**，再设置以下时间：

| 设置 | 默认值 | 允许范围 |
| --- | ---: | --- |
| 观察时段 | 10 秒 | 2–60 秒 |
| 累计注视门槛 | 3 秒 | 至少 0.5 秒，且短于观察时段 |
| 照片全屏时长 | 5 秒 | 1–60 秒 |

守屏在最近的观察时段内分别累计每位旁人的注视时间。某人超过门槛时，才把该人的人脸样本发给 DeepSeek Flash。守屏根据模型确认的样本重新计算时长，仍超过门槛才会保存同一人最后可抓取的照片，并全屏显示。按 **Esc** 可以提前关闭照片。

复核依赖网络，可能产生 API 费用。注视时间由抽样画面估算。全屏拍照复核和本机返回桌面的选项可以分别控制。

## 识别与数据

- 人数检测、本人核验和初步视线估计在本机执行。姓名仅用于本机预览。
- API Key、姓名、摄像头选择和本人特征默认保存在当前用户的 `%LOCALAPPDATA%\DesktopWatch`，对应文件由 Windows 加密。卸载会保留这些设置和数据，以便同一账号重装后继续使用。
- 复核通过的照片保存在同一数据目录下的 `gaze-photos`，格式为普通 JPG，可在本机查看或删除。

## 从源码运行

环境为 Windows 10 或 11（x64）、Python 3.13（x64）和可用的本机摄像头。仓库包含模型文件和从 [NativeCamera.cs](NativeCamera.cs) 编译的相机辅助程序。

若要直接运行源码，请在管理员 PowerShell 中执行以下命令。日常使用可从安装后的「守屏」快捷方式启动。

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
