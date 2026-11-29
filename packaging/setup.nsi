Unicode true
Name "守屏"
OutFile "..\release\DesktopWatch-1.0.15-x64-Setup.exe"
InstallDir "$PROGRAMFILES64\DesktopWatch"
RequestExecutionLevel admin
SetCompressor /SOLID lzma
BrandingText "守屏 1.0.15"

!include "MUI2.nsh"
!include "x64.nsh"

!define APP_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\DesktopWatch"
!define MUI_ICON "DesktopWatch.ico"
!define MUI_UNICON "DesktopWatch.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\DesktopWatch.exe"
!define MUI_FINISHPAGE_RUN_TEXT "打开守屏"
!define MUI_FINISHPAGE_RUN_NOTCHECKED

!insertmacro MUI_PAGE_WELCOME
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE CheckInstallDirectory
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

VIProductVersion "1.0.15.0"
VIAddVersionKey /LANG=${LANG_SIMPCHINESE} "ProductName" "守屏"
VIAddVersionKey /LANG=${LANG_SIMPCHINESE} "FileDescription" "守屏安装程序"
VIAddVersionKey /LANG=${LANG_SIMPCHINESE} "FileVersion" "1.0.15"
VIAddVersionKey /LANG=${LANG_SIMPCHINESE} "ProductVersion" "1.0.15"

!macro RequireClosed
  System::Call 'kernel32::OpenMutexW(i 0x100000, i 0, w "Local\DesktopWatchSingleInstance") p.r0'
  ${If} $0 != 0
    System::Call 'kernel32::CloseHandle(p r0)'
    MessageBox MB_OK|MB_ICONEXCLAMATION "请先关闭正在运行的守屏，再继续。" /SD IDOK
    Abort
  ${EndIf}
!macroend

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_OK|MB_ICONSTOP "守屏需要 64 位 Windows。" /SD IDOK
    Abort
  ${EndIf}
  SetRegView 64
  SetShellVarContext all
  ReadRegStr $0 HKLM "${APP_KEY}" "InstallLocation"
  ${If} $0 != ""
    StrCpy $INSTDIR $0
  ${EndIf}
  !insertmacro RequireClosed
FunctionEnd

Function CheckInstallDirectory
  ReadRegStr $0 HKLM "${APP_KEY}" "InstallLocation"
  ${If} $0 != ""
    GetFullPathName $0 "$0"
    GetFullPathName $1 "$INSTDIR"
    ${If} $1 != $0
      MessageBox MB_OK|MB_ICONEXCLAMATION "守屏已安装在 $0。更新请沿用原路径。如需更换，请先卸载旧版本。" /SD IDOK
      Abort
    ${EndIf}
    Return
  ${EndIf}

  FindFirst $0 $1 "$INSTDIR\*"
  ${While} $1 != ""
    ${If} $1 != "."
    ${AndIf} $1 != ".."
      FindClose $0
      MessageBox MB_OK|MB_ICONEXCLAMATION "请选择空文件夹，或在其他位置创建一个新的守屏文件夹。" /SD IDOK
      Abort
    ${EndIf}
    FindNext $0 $1
  ${EndWhile}
  FindClose $0
FunctionEnd

Section "守屏"
  Call CheckInstallDirectory
  SetOutPath "$INSTDIR"
  File /r "..\build\app\DesktopWatch\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortCut "$DESKTOP\守屏.lnk" "$INSTDIR\DesktopWatch.exe" "" "$INSTDIR\DesktopWatch.exe" 0
  CreateShortCut "$SMPROGRAMS\守屏.lnk" "$INSTDIR\DesktopWatch.exe" "" "$INSTDIR\DesktopWatch.exe" 0
  WriteRegStr HKLM "${APP_KEY}" "DisplayName" "守屏"
  WriteRegStr HKLM "${APP_KEY}" "DisplayVersion" "1.0.15"
  WriteRegStr HKLM "${APP_KEY}" "DisplayIcon" "$INSTDIR\DesktopWatch.exe,0"
  WriteRegStr HKLM "${APP_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${APP_KEY}" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegDWORD HKLM "${APP_KEY}" "NoModify" 1
  WriteRegDWORD HKLM "${APP_KEY}" "NoRepair" 1
SectionEnd

Function un.onInit
  SetRegView 64
  SetShellVarContext all
  !insertmacro RequireClosed
FunctionEnd

Section "Uninstall"
  Delete "$DESKTOP\守屏.lnk"
  Delete "$SMPROGRAMS\守屏.lnk"
  Delete "$INSTDIR\DesktopWatch.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir /r "$INSTDIR\_internal"
  RMDir "$INSTDIR"
  DeleteRegKey HKLM "${APP_KEY}"
SectionEnd
