Unicode True
!include "MUI2.nsh"
!include "x64.nsh"
!include "LogicLib.nsh"
!include "version.nsh"
!ifndef PAYLOAD
  !error "Define PAYLOAD as the built MeetingScribe folder"
!endif
!ifndef OUTPUT
  !error "Define OUTPUT as the installer destination"
!endif
Name "MeetingScribe"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\MeetingScribe"
InstallDirRegKey HKCU "Software\MeetingScribe" "InstallDir"
RequestExecutionLevel user
SetCompressor zlib
ShowInstDetails show
ShowUninstDetails show
BrandingText "MeetingScribe | Local meeting transcripts"
VIProductVersion "${WINDOWS_VERSION}"
VIAddVersionKey "ProductName" "MeetingScribe"
VIAddVersionKey "FileDescription" "MeetingScribe offline installer"
VIAddVersionKey "FileVersion" "${APP_VERSION}"
VIAddVersionKey "LegalCopyright" "Copyright 2026 millibus"
!define MUI_ICON "${PAYLOAD}\_internal\assets\MeetingScribe.ico"
!define MUI_UNICON "${PAYLOAD}\_internal\assets\MeetingScribe.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TEXT "Install MeetingScribe for your Windows account.$\r$\n$\r$\nIncludes the app, Python runtime, and local English speech models. If needed, setup downloads the Visual C++ prerequisite directly from Microsoft; an internet connection and administrator approval may be required.$\r$\n$\r$\nRecordings and transcripts remain separate and are kept when you uninstall."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${PAYLOAD}\LICENSE.txt"
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\MeetingScribe.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Open MeetingScribe"
!define MUI_FINISHPAGE_TEXT "MeetingScribe is ready.$\r$\n$\r$\nTo pin it: open the app, right-click its taskbar icon, and choose Pin to taskbar.$\r$\n$\r$\nUse Save location to choose the folder for recordings and transcripts.$\r$\n$\r$\nConnect your headset, join Teams, and select the same playback device in MeetingScribe. Try a short recording first."
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  SetShellVarContext current
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "MeetingScribe requires 64-bit Windows (or Windows 11 on ARM with x64 app support)."
    Abort
  ${EndIf}
FunctionEnd

Section "MeetingScribe and offline speech models" Core
  SectionIn RO
  ; Refuse to overwrite a running or otherwise locked executable. Do not stop it:
  ; the user may still be recording or processing a saved meeting.
  IfFileExists "$INSTDIR\MeetingScribe.exe" 0 app_closed
  System::Call 'kernel32::CreateFileW(w "$INSTDIR\MeetingScribe.exe", i 0x40000000, i 0, p 0, i 3, i 0, p 0) p .r0'
  ${If} $0 == -1
    MessageBox MB_ICONSTOP "MeetingScribe is running or its files are locked. Finish recording and processing, close MeetingScribe, then run this installer again."
    Abort
  ${EndIf}
  System::Call 'kernel32::CloseHandle(p r0)'
  app_closed:
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File /oname=install_runtime.ps1 "install_runtime.ps1"
  ExecWait '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "$PLUGINSDIR\install_runtime.ps1"' $0
  ${If} $0 == 3010
    MessageBox MB_ICONINFORMATION "Microsoft runtime setup needs a Windows restart. Restart, then run MeetingScribe setup again."
    SetErrorLevel 3010
    Abort
  ${ElseIf} $0 != 0
    MessageBox MB_ICONSTOP "The Microsoft runtime prerequisite could not be installed. Check your internet connection or contact IT, then retry. Your existing MeetingScribe installation has not been replaced."
    SetErrorLevel 1
    Abort
  ${EndIf}
  SetOutPath "$INSTDIR"
  Delete "$INSTDIR\EVALUATION-TERMS.txt"
  !include "obsolete-files.nsh"
  File /r "${PAYLOAD}\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateDirectory "$SMPROGRAMS\MeetingScribe"
  CreateShortCut "$SMPROGRAMS\MeetingScribe\MeetingScribe.lnk" "$INSTDIR\MeetingScribe.exe" "" "$INSTDIR\MeetingScribe.exe" 0
  CreateShortCut "$SMPROGRAMS\MeetingScribe\Uninstall MeetingScribe.lnk" "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\MeetingScribe" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MeetingScribe" "DisplayName" "MeetingScribe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MeetingScribe" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MeetingScribe" "DisplayIcon" "$INSTDIR\MeetingScribe.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MeetingScribe" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MeetingScribe" "QuietUninstallString" '$\"$INSTDIR\Uninstall.exe$\" /S'
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MeetingScribe" "InstallLocation" "$INSTDIR"
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MeetingScribe" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MeetingScribe" "NoRepair" 1
SectionEnd

Section "Desktop shortcut" Desktop
  CreateShortCut "$DESKTOP\MeetingScribe.lnk" "$INSTDIR\MeetingScribe.exe" "" "$INSTDIR\MeetingScribe.exe" 0
SectionEnd

Function un.onInit
  SetShellVarContext current
FunctionEnd

Section "Uninstall"
  ; Only app-owned files are removed. Recordings and settings are kept.
  Delete "$DESKTOP\MeetingScribe.lnk"
  Delete "$SMPROGRAMS\MeetingScribe\MeetingScribe.lnk"
  Delete "$SMPROGRAMS\MeetingScribe\Uninstall MeetingScribe.lnk"
  RMDir "$SMPROGRAMS\MeetingScribe"
  !include "uninstall-files.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MeetingScribe"
  DeleteRegKey HKCU "Software\MeetingScribe"
SectionEnd
