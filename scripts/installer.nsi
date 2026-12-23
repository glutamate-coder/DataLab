; The builder provides the version, payload and exact uninstall list.
Unicode true
RequestExecutionLevel user
ManifestDPIAware true
CRCCheck force
SetCompressor /SOLID zlib
SetDateSave off
!include "MUI2.nsh"
!include "x64.nsh"
!include "metadata.nsh"

!define PRODUCT "DataLab ${VERSION}"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\DataLab-${VERSION}"
Name "${PRODUCT}"
OutFile "DataLab-${VERSION}-Setup-win-x64.exe"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "DataLab"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "CompanyName" "DataLab contributors"
VIAddVersionKey "FileDescription" "${PRODUCT} Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Copyright (c) 2026 DataLab contributors"

!define MUI_ICON "DataLab.ico"
!define MUI_UNICON "DataLab.ico"
!define MUI_WELCOMEPAGE_TITLE "$(Welcome)"
!define MUI_WELCOMEPAGE_TEXT "$(Overview)"
!insertmacro MUI_PAGE_WELCOME
!define MUI_LICENSEPAGE_TEXT_TOP "$(LicenseInfo)"
!define MUI_LICENSEPAGE_TEXT_BOTTOM "$(Continue)"
!define MUI_LICENSEPAGE_BUTTON "$(^InstallBtn)"
!insertmacro MUI_PAGE_LICENSE "payload\LICENSE"
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TEXT "$(Ready)"
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "$(un.RemoveInfo)"
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "SimpChinese"

LangString Welcome ${LANG_ENGLISH} "Install ${PRODUCT}"
LangString Welcome ${LANG_SIMPCHINESE} "安装 ${PRODUCT}"
LangString Overview ${LANG_ENGLISH} "Explore two examples, penguin body mass and New York flight delays.$\r$\n$\r$\nSetup installs for this account only.$\r$\n$INSTDIR$\r$\n$\r$\nFirst launch needs internet access for Python and dependencies. AI is optional and may incur provider fees."
LangString Overview ${LANG_SIMPCHINESE} "内含企鹅体重比较和纽约航班延误两个完整分析示例。$\r$\n$\r$\n仅为当前用户安装到以下目录。$\r$\n$INSTDIR$\r$\n$\r$\n首次启动需要联网准备 Python 和依赖。AI 功能可选，启用后模型服务商可能收费。"
LangString LicenseInfo ${LANG_ENGLISH} "DataLab uses the MIT License. See notices for third-party licenses."
LangString LicenseInfo ${LANG_SIMPCHINESE} "DataLab 采用 MIT 许可证。第三方许可见安装目录中的 notices 文件夹。"
LangString Continue ${LANG_ENGLISH} "Click Install to add DataLab to your Start menu."
LangString Continue ${LANG_SIMPCHINESE} "点击“安装”将 DataLab 添加到开始菜单。"
LangString Ready ${LANG_ENGLISH} "Open ${PRODUCT} from the Start menu when you are ready.$\r$\n$\r$\nOn first launch, stay online while the terminal sets up Python and dependencies. Once the app opens, you can explore the examples without an API key."
LangString Ready ${LANG_SIMPCHINESE} "请从开始菜单打开 ${PRODUCT}。$\r$\n$\r$\n首次启动时请保持联网，等待命令窗口完成 Python 和依赖准备。打开工作台后，无需 API 密钥即可浏览示例。"
LangString un.RemoveInfo ${LANG_ENGLISH} "Close DataLab before removal. Projects, settings, credentials, sample copies and downloaded environments are kept."
LangString un.RemoveInfo ${LANG_SIMPCHINESE} "卸载前请关闭 DataLab。项目、设置、凭据、示例副本及已下载的运行环境会保留。"
LangString Occupied ${LANG_ENGLISH} "Uninstall this version first. Move remaining files (including .venv) and any conflicting Start menu shortcut before retrying.$\r$\n$INSTDIR"
LangString Occupied ${LANG_SIMPCHINESE} "目标目录或快捷方式已存在。请先卸载同一版本，再移走残留文件（含 .venv）及同名快捷方式后重试。$\r$\n$INSTDIR"
LangString Failed ${LANG_ENGLISH} "Setup could not finish. Close DataLab and check disk space and write access."
LangString Failed ${LANG_SIMPCHINESE} "安装未完成。请关闭 DataLab，检查磁盘空间和目录写入权限。"
LangString un.Failed ${LANG_ENGLISH} "Close DataLab and retry removal from the original installation directory."
LangString un.Failed ${LANG_SIMPCHINESE} "请关闭 DataLab，在原安装目录中重试卸载。"

Var Probe
Var Destination
Var Menu

; During smoke tests only, the child process TEMP holds both installation and shortcut.
!macro Context
  SetShellVarContext current
  SetRegView 64
  ReadEnvStr $Probe "DATALAB_INSTALLER_CHECK"
  ${If} $Probe == "1"
    IfSilent +2
    Abort
    IfFileExists "$TEMP\DataLab-installer.check" +2
    Abort
    StrCpy $Destination "$TEMP\Programs\DataLab\${VERSION}"
    StrCpy $Menu "$TEMP\Start Menu"
  ${Else}
    StrCpy $Destination "$LOCALAPPDATA\Programs\DataLab\${VERSION}"
    StrCpy $Menu "$SMPROGRAMS"
  ${EndIf}
!macroend

Function .onInit
  !insertmacro Context
  StrCpy $INSTDIR "$Destination"
  ${IfNot} ${IsNativeAMD64}
    MessageBox MB_ICONSTOP "DataLab requires Windows x64." /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Section
  IfFileExists "$Menu\${PRODUCT}.lnk" occupied
  ; Accept an empty folder but never install over a previous .venv or personal data.
  IfFileExists "$INSTDIR\*.*" 0 install
  FindFirst $0 $1 "$INSTDIR\*"
check:
  StrCmp $1 "" empty
  StrCmp $1 "." next
  StrCmp $1 ".." next
  FindClose $0
  Goto occupied
next:
  FindNext $0 $1
  Goto check
empty:
  FindClose $0
install:
  ClearErrors
  SetOutPath "$INSTDIR"
  IfErrors failed
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  IfErrors failed
  !include "install.nsh"
  SetOutPath "$INSTDIR"
  CreateDirectory "$Menu"
  CreateShortcut "$Menu\${PRODUCT}.lnk" "$INSTDIR\Start DataLab.cmd" "" "$INSTDIR\Uninstall.exe" 0 SW_SHOWNORMAL "" "${PRODUCT}"
  IfErrors failed
  ${If} $Probe != "1"
    WriteRegStr HKCU "${REGKEY}" "DisplayName" "${PRODUCT}"
    WriteRegStr HKCU "${REGKEY}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "${REGKEY}" "Publisher" "DataLab contributors"
    WriteRegStr HKCU "${REGKEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${REGKEY}" "DisplayIcon" '"$INSTDIR\Uninstall.exe",0'
    WriteRegStr HKCU "${REGKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegStr HKCU "${REGKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
    WriteRegDWORD HKCU "${REGKEY}" "EstimatedSize" ${PAYLOAD_KB}
    WriteRegDWORD HKCU "${REGKEY}" "NoModify" 1
    WriteRegDWORD HKCU "${REGKEY}" "NoRepair" 1
    IfErrors failed
  ${EndIf}
  Goto done
occupied:
  SetErrorLevel 5
  MessageBox MB_ICONSTOP "$(Occupied)" /SD IDOK
  Abort
failed:
  MessageBox MB_ICONSTOP "$(Failed)" /SD IDOK
  Abort
done:
SectionEnd

Function un.onInit
  !insertmacro Context
  GetFullPathName $0 "$INSTDIR"
  GetFullPathName $1 "$Destination"
  ${If} $0 != $1
    MessageBox MB_ICONSTOP "$(un.Failed)" /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Section "Uninstall"
  SetOutPath "$TEMP"
  ClearErrors
  !include "remove.nsh"
  Delete "$Menu\${PRODUCT}.lnk"
  IfErrors failed
  ${If} $Probe != "1"
    DeleteRegKey HKCU "${REGKEY}"
  ${EndIf}
  Delete "$INSTDIR\Uninstall.exe"
  ; Only empty directories are removed. Never recurse into personal files or .venv.
  !include "directories.nsh"
  RMDir "$INSTDIR"
  Goto done
failed:
  MessageBox MB_ICONSTOP "$(un.Failed)" /SD IDOK
  Abort
done:
SectionEnd
