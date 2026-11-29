param([string]$NsisCompiler, [switch]$BundleOnly)

$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
$python = Join-Path $project '.venv/Scripts/python.exe'
$build = Join-Path $project 'build'
$release = Join-Path $project 'release'
$icon = Join-Path $PSScriptRoot 'DesktopWatch.ico'
$version = Join-Path $PSScriptRoot 'windows-version.txt'
$ov = Join-Path $project '.venv/Lib/site-packages/openvino/libs'

& $python (Join-Path $PSScriptRoot 'make_icon.py')
if ($LASTEXITCODE -ne 0) { throw 'Icon creation failed.' }

$options = @(
    '--noconfirm', '--onedir', '--windowed', '--name', 'DesktopWatch',
    '--icon', $icon, '--version-file', $version,
    '--distpath', (Join-Path $build 'app'), '--workpath', (Join-Path $build 'work'),
    '--specpath', $build, '--add-data', "$icon;.",
    '--add-data', "$(Join-Path $project 'LICENSE');.",
    '--add-binary', "$(Join-Path $project 'NativeCamera.exe');.",
    '--add-data', "$(Join-Path $project 'models/*LICENSE.txt');models",
    '--add-data', "$ov/cache.json;openvino/libs"
)
foreach ($model in 'yunet.onnx', 'sface_fp32.onnx', 'yolox.onnx', 'head-pose*', 'gaze-estimation*') {
    $options += @('--add-data', "$(Join-Path $project ('models/' + $model));models")
}
foreach ($dll in 'openvino.dll', 'openvino_intel_cpu_plugin.dll', 'openvino_ir_frontend.dll', 'openvino_onnx_frontend.dll', 'tbb*.dll') {
    $options += @('--add-binary', "$(Join-Path $ov $dll);openvino/libs")
}

& $python -m PyInstaller @options (Join-Path $project 'watch.py')
if ($LASTEXITCODE -ne 0) { throw 'Application packaging failed.' }
& $python (Join-Path $PSScriptRoot 'copy_notices.py') (Join-Path $build 'app/DesktopWatch/_internal/licenses')
if ($LASTEXITCODE -ne 0) { throw 'Redistribution notices could not be included.' }
if ($BundleOnly) { return }

if (-not $NsisCompiler) { $NsisCompiler = 'makensis.exe' }
New-Item -ItemType Directory -Path $release -Force | Out-Null
& $NsisCompiler '/INPUTCHARSET' 'UTF8' '/V3' (Join-Path $PSScriptRoot 'setup.nsi')
if ($LASTEXITCODE -ne 0) { throw 'Installer compilation failed.' }
