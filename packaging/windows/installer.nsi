Unicode True
RequestExecutionLevel user
Name "Hanime1Server"
OutFile "..\..\release\Hanime1Server-${VERSION}-windows-x64-setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Hanime1Server"
Icon "build\app.ico"
UninstallIcon "build\app.ico"
!include "MUI2.nsh"
!define UNINSTALL "Software\Microsoft\Windows\CurrentVersion\Uninstall\Hanime1Server"
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"
Section
  SetOutPath "$INSTDIR"
  File /r "build\dist\Hanime1Server\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${UNINSTALL}" "DisplayName" "Hanime1Server"
  WriteRegStr HKCU "${UNINSTALL}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTALL}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${UNINSTALL}" "DisplayIcon" "$INSTDIR\Hanime1Server.exe"
  CreateShortcut "$SMPROGRAMS\Hanime1Server.lnk" "$INSTDIR\Hanime1Server.exe"
  CreateShortcut "$DESKTOP\Hanime1Server Desktop.lnk" "$INSTDIR\Hanime1Server.exe"
SectionEnd
Section "Uninstall"
  Delete "$SMPROGRAMS\Hanime1Server.lnk"
  Delete "$DESKTOP\Hanime1Server Desktop.lnk"
  Delete "$INSTDIR\Hanime1Server.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir /r "$INSTDIR\_internal"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINSTALL}"
SectionEnd
