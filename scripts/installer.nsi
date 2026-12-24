; The builder provides the version, payload and exact uninstall list.
Unicode true
RequestExecutionLevel user
ManifestDPIAware true
CRCCheck force
SetCompressor /SOLID zlib
SetDateSave off
!include "MUI2.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
!include "FileFunc.nsh"
!include "nsDialogs.nsh"
!include "metadata.nsh"

!define PRODUCT "DataLab ${VERSION}"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\DataLab-${VERSION}"
!define PROBEINI "$TEMP\DataLab-installer.ini"
!define PROBESECTION "DataLab-${VERSION}"
Name "${PRODUCT}"
OutFile "DataLab-${VERSION}-Setup-Windows.exe"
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
!define MUI_LICENSEPAGE_BUTTON "$(^NextBtn)"
!insertmacro MUI_PAGE_LICENSE "payload\LICENSE"
!define MUI_DIRECTORYPAGE_TEXT_TOP "$(DirectoryInfo)"
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE CheckDirectory
!insertmacro MUI_PAGE_DIRECTORY
Page custom ShortcutPage ShortcutLeave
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
LangString Overview ${LANG_ENGLISH} "For Windows x64 and Windows 11 ARM64 (x64 emulation).$\r$\n$\r$\nChoose your installation folder and shortcuts for this account.$\r$\n$\r$\nFirst launch downloads Python, dependencies and WebView2 if missing. AI is optional and may incur provider fees."
LangString Overview ${LANG_SIMPCHINESE} "适用于 Windows x64 和 Windows 11 ARM64。ARM64 通过系统的 x64 仿真运行。$\r$\n$\r$\n仅为当前用户安装。你可以选择安装目录和快捷方式。$\r$\n$\r$\n首次启动需联网准备 Python 和依赖，缺少 WebView2 时会自动补装。AI 功能可选，启用后模型服务商可能收费。"
LangString LicenseInfo ${LANG_ENGLISH} "DataLab uses the MIT License. See notices for third-party licenses."
LangString LicenseInfo ${LANG_SIMPCHINESE} "DataLab 采用 MIT 许可证。第三方许可见安装目录中的 notices 文件夹。"
LangString Continue ${LANG_ENGLISH} "Click Next to choose the installation folder."
LangString Continue ${LANG_SIMPCHINESE} "点击“下一步”选择安装目录。"
LangString DirectoryInfo ${LANG_ENGLISH} "Enter a new or empty local folder you can write to, or click Browse to choose one."
LangString DirectoryInfo ${LANG_SIMPCHINESE} "请输入新的安装路径，或点击“浏览”选择一个可写的本地空文件夹。"
LangString Shortcuts ${LANG_ENGLISH} "Create shortcuts"
LangString Shortcuts ${LANG_SIMPCHINESE} "创建快捷方式"
LangString MenuInfo ${LANG_ENGLISH} "Setup will add ${PRODUCT} to your Start menu."
LangString MenuInfo ${LANG_SIMPCHINESE} "安装程序会将 ${PRODUCT} 添加到你的开始菜单。"
LangString DesktopOption ${LANG_ENGLISH} "Create a desktop shortcut"
LangString DesktopOption ${LANG_SIMPCHINESE} "创建桌面快捷方式"
LangString Review ${LANG_ENGLISH} "Installation folder"
LangString Review ${LANG_SIMPCHINESE} "安装目录"
LangString Ready ${LANG_ENGLISH} "Open ${PRODUCT} from the Start menu when you are ready.$\r$\n$\r$\nOn first launch, stay online while the startup window sets up Python and dependencies. Once the app opens, you can explore the examples without an API key."
LangString Ready ${LANG_SIMPCHINESE} "请从开始菜单打开 ${PRODUCT}。$\r$\n$\r$\n首次启动时请保持联网，等待启动窗口完成 Python 和依赖准备。打开工作台后，无需 API 密钥即可浏览示例。"
LangString un.RemoveInfo ${LANG_ENGLISH} "Close DataLab first. Setup removes this version and its managed desktop environment. Projects, project environments, settings, credentials and sample copies are kept."
LangString un.RemoveInfo ${LANG_SIMPCHINESE} "请先关闭 DataLab。卸载将清理本版本的程序和专用桌面环境，保留项目、项目环境、设置、凭据和示例副本。"
LangString Occupied ${LANG_ENGLISH} "Choose a new or empty local folder. Existing files (including .venv) and linked directories cannot be used.$\r$\n$INSTDIR"
LangString Occupied ${LANG_SIMPCHINESE} "请选择新的本地目录或空文件夹。不能使用含有文件（包括 .venv）的目录或链接目录。$\r$\n$INSTDIR"
LangString Conflict ${LANG_ENGLISH} "This version is already installed or a shortcut has the same name. Uninstall this version first, move the conflicting shortcut, or clear the desktop option."
LangString Conflict ${LANG_SIMPCHINESE} "此版本已安装或有同名快捷方式。请先卸载同一版本，移走同名快捷方式，或取消创建桌面快捷方式。"
LangString Failed ${LANG_ENGLISH} "Setup could not finish. Close DataLab and check disk space and write access."
LangString Failed ${LANG_SIMPCHINESE} "安装未完成。请关闭 DataLab，检查磁盘空间和目录写入权限。"
LangString un.Failed ${LANG_ENGLISH} "Close DataLab and retry removal from the original installation directory."
LangString un.Failed ${LANG_SIMPCHINESE} "请关闭 DataLab，在原安装目录中重试卸载。"

LangString Unsupported ${LANG_ENGLISH} "Requires Windows x64 or Windows 11 ARM64 with x64 emulation. 32-bit Windows is unsupported."
LangString Unsupported ${LANG_SIMPCHINESE} "需要 Windows x64 或支持 x64 仿真的 Windows 11 ARM64。此版本不支持 32 位系统。"

Var Probe
Var Destination
Var Menu
Var DesktopFolder
Var DesktopCheck
Var WantDesktop
Var MenuHash
Var DesktopHash
Var Fingerprint

; During smoke tests no shortcut or registry value is written to the real profile.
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
    StrCpy $DesktopFolder "$TEMP\Desktop"
  ${Else}
    StrCpy $Destination "$LOCALAPPDATA\Programs\DataLab\${VERSION}"
    StrCpy $Menu "$SMPROGRAMS"
    StrCpy $DesktopFolder "$DESKTOP"
  ${EndIf}
!macroend

!macro ReadSetting Name Result
  ${If} $Probe == "1"
    ReadINIStr ${Result} "${PROBEINI}" "${PROBESECTION}" "${Name}"
  ${Else}
    ReadRegStr ${Result} HKCU "${REGKEY}" "${Name}"
  ${EndIf}
!macroend

; Require an absolute drive path and reject reparse points. In test mode accept
; only children of the isolated TEMP, even for /D= and uninstall requests.
!macro PathCheck Prefix
Function ${Prefix}CheckPath
  StrCpy $0 $INSTDIR 2 1
  StrCmp $0 ":\" 0 invalid
  ClearErrors
  ; GetFullPathNameW accepts a not-yet-created installation folder.
  StrCpy $0 "$INSTDIR"
  System::Call 'kernel32::GetFullPathNameW(w r0,i 1024,w .r0,p 0) i.r1'
  IntCmp $1 0 invalid invalid
  IntCmp $1 1024 invalid 0 invalid
  StrLen $1 $0
  IntCmp $1 3 invalid invalid
  ${If} $Probe == "1"
    GetFullPathName $2 "$TEMP"
    StrCpy $2 "$2\"
    StrLen $3 $2
    StrCpy $4 $0 $3
    StrCmp $4 $2 0 invalid
  ${EndIf}
  StrCpy $INSTDIR "$0"
parents:
  System::Call 'kernel32::GetFileAttributesW(w r0) i.r1'
  IntCmp $1 -1 next
  IntOp $2 $1 & 0x400
  IntCmp $2 0 next invalid invalid
next:
  ${GetParent} "$0" $0
  StrCmp $0 "" valid
  StrLen $1 "$0"
  IntCmp $1 3 valid valid parents
valid:
  ClearErrors
  Return
invalid:
  SetErrors
FunctionEnd
!macroend
!insertmacro PathCheck ""
!insertmacro PathCheck "un."

; Hash the small .lnk itself, never the shortcut target. A missing, unreadable
; or replaced link must survive removal. Both SHA-256 and encoding use Windows.
!macro LinkHash Prefix
Function ${Prefix}LinkHash
  StrCpy $Fingerprint ""
  System::Call 'kernel32::CreateFileW(w r0,i 0x80000000,i 1,p 0,i 3,i 0x00200000,p 0) p.r1'
  StrCmp $1 -1 done
  System::Call 'kernel32::GetFileSize(p r1,*i .r3) i.r2'
  StrCmp $3 0 0 close
  IntCmp $2 0 close close
  IntCmp $2 1048576 close 0 close
  System::Alloc $2
  Pop $3
  StrCmp $3 0 close
  System::Call 'kernel32::ReadFile(p r1,p r3,i r2,*i .r4,p 0) i.r5'
  StrCmp $5 0 free
  IntCmp $4 $2 0 free free
  System::Alloc 32
  Pop $6
  StrCmp $6 0 free
  System::Call 'crypt32::CryptHashCertificate2(w "SHA256",i 0,p 0,p r3,i r4,p r6,*i 32) i.r5'
  StrCmp $5 0 cleanup
  System::Call 'crypt32::CryptBinaryToStringW(p r6,i 32,i 0x4000000c,w .r7,*i 65) i.r5'
  StrCmp $5 0 cleanup
  StrCpy $Fingerprint "$7"
cleanup:
  System::Free $6
free:
  System::Free $3
close:
  System::Call 'kernel32::CloseHandle(p r1)'
done:
  ClearErrors
FunctionEnd
!macroend
!insertmacro LinkHash ""
!insertmacro LinkHash "un."

Function .onInit
  !insertmacro Context
  ; NSIS supplies /D= in INSTDIR before .onInit. Preserve the explicit choice.
  StrCmp $INSTDIR "" 0 +2
  StrCpy $INSTDIR "$Destination"
  StrCpy $WantDesktop ${BST_CHECKED}
  ${GetParameters} $0
  ${GetOptions} $0 "/NoDesktop" $1
  IfErrors +2
  StrCpy $WantDesktop ${BST_UNCHECKED}
  ${If} ${IsNativeARM64}
    ${IfNot} ${AtLeastWin11}
      MessageBox MB_ICONSTOP "$(Unsupported)" /SD IDOK
      Abort
    ${EndIf}
  ${ElseIfNot} ${IsNativeAMD64}
    MessageBox MB_ICONSTOP "$(Unsupported)" /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Function CheckDirectory
  Call CheckPath
  IfErrors occupied
  ; Accept an empty folder but never install over a previous .venv or personal data.
  IfFileExists "$INSTDIR\*.*" 0 ready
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
ready:
  ClearErrors
  Return
occupied:
  MessageBox MB_ICONSTOP "$(Occupied)" /SD IDOK
  Abort
FunctionEnd

Function ShortcutPage
  !insertmacro MUI_HEADER_TEXT "$(Shortcuts)" "$(MenuInfo)"
  nsDialogs::Create 1018
  Pop $0
  StrCmp $0 error 0 +2
  Abort
  ${NSD_CreateCheckbox} 0 8u 100% 16u "$(DesktopOption)"
  Pop $DesktopCheck
  ${NSD_SetState} $DesktopCheck $WantDesktop
  ${NSD_CreateLabel} 0 46u 100% 14u "$(Review)"
  Pop $0
  ${NSD_CreateLabel} 0 62u 100% 50u "$INSTDIR"
  Pop $0
  nsDialogs::Show
FunctionEnd

Function ShortcutLeave
  ${NSD_GetState} $DesktopCheck $WantDesktop
  Call CheckShortcuts
FunctionEnd

Function CheckShortcuts
  !insertmacro ReadSetting "InstallLocation" $0
  StrCmp $0 "" 0 conflict
  IfFileExists "$Menu\${PRODUCT}.lnk" conflict
  ${If} $WantDesktop == ${BST_CHECKED}
    IfFileExists "$DesktopFolder\${PRODUCT}.lnk" conflict
  ${EndIf}
  ClearErrors
  Return
conflict:
  MessageBox MB_ICONSTOP "$(Conflict)" /SD IDOK
  Abort
FunctionEnd

Section
  ; Also guard silent installs and changes made while the wizard was open.
  Call CheckDirectory
  Call CheckShortcuts
  SetOutPath "$INSTDIR"
  IfErrors failed
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  IfErrors failed
  !include "install.nsh"
  SetOutPath "$INSTDIR"
  CreateDirectory "$Menu"
  StrCpy $0 "$Menu\${PRODUCT}.lnk"
  CreateShortcut "$0" "$INSTDIR\DataLab.exe" "" "$INSTDIR\Uninstall.exe" 0 SW_SHOWNORMAL "" "${PRODUCT}"
  IfErrors failed
  Call LinkHash
  StrCmp $Fingerprint "" failed
  StrCpy $MenuHash "$Fingerprint"
  StrCpy $DesktopHash ""
  ${If} $WantDesktop == ${BST_CHECKED}
    CreateDirectory "$DesktopFolder"
    StrCpy $0 "$DesktopFolder\${PRODUCT}.lnk"
    CreateShortcut "$0" "$INSTDIR\DataLab.exe" "" "$INSTDIR\Uninstall.exe" 0 SW_SHOWNORMAL "" "${PRODUCT}"
    IfErrors failed
    Call LinkHash
    StrCmp $Fingerprint "" failed
    StrCpy $DesktopHash "$Fingerprint"
  ${EndIf}
  ${If} $Probe == "1"
    FileOpen $0 "${PROBEINI}" w
    FileWriteUTF16LE /BOM $0 "[${PROBESECTION}]$\r$\n"
    FileClose $0
    WriteINIStr "${PROBEINI}" "${PROBESECTION}" "InstallLocation" "$INSTDIR"
    WriteINIStr "${PROBEINI}" "${PROBESECTION}" "MenuHash" "$MenuHash"
    WriteINIStr "${PROBEINI}" "${PROBESECTION}" "DesktopHash" "$DesktopHash"
  ${Else}
    WriteRegStr HKCU "${REGKEY}" "DisplayName" "${PRODUCT}"
    WriteRegStr HKCU "${REGKEY}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "${REGKEY}" "Publisher" "DataLab contributors"
    WriteRegStr HKCU "${REGKEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${REGKEY}" "MenuHash" "$MenuHash"
    WriteRegStr HKCU "${REGKEY}" "DesktopHash" "$DesktopHash"
    WriteRegStr HKCU "${REGKEY}" "DisplayIcon" '"$INSTDIR\Uninstall.exe",0'
    WriteRegStr HKCU "${REGKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegStr HKCU "${REGKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
    WriteRegDWORD HKCU "${REGKEY}" "EstimatedSize" ${PAYLOAD_KB}
    WriteRegDWORD HKCU "${REGKEY}" "NoModify" 1
    WriteRegDWORD HKCU "${REGKEY}" "NoRepair" 1
  ${EndIf}
  IfErrors failed
  Goto done
failed:
  MessageBox MB_ICONSTOP "$(Failed)" /SD IDOK
  Abort
done:
SectionEnd

Function un.onInit
  !insertmacro Context
  Call un.CheckPath
  IfErrors invalid
  !insertmacro ReadSetting "InstallLocation" $Destination
  StrCmp $Destination "" invalid
  GetFullPathName $1 "$Destination"
  StrCmp $INSTDIR $1 0 invalid
  !insertmacro ReadSetting "MenuHash" $MenuHash
  !insertmacro ReadSetting "DesktopHash" $DesktopHash
  StrCmp $MenuHash "" invalid
  Return
invalid:
  MessageBox MB_ICONSTOP "$(un.Failed)" /SD IDOK
  Abort
FunctionEnd

Section "Uninstall"
  SetOutPath "$TEMP"
  Call un.CheckPath
  IfErrors failed
  ; Use the copy embedded at build time, never an executable from the installed .venv.
  IfFileExists "$INSTDIR\.venv\.datalab-files-v1" 0 environmentDone
  InitPluginsDir
  File "/oname=$PLUGINSDIR\EnvironmentCleanup.exe" "payload\DataLab.exe"
  IfErrors failed
  ExecWait '"$PLUGINSDIR\EnvironmentCleanup.exe" --remove-managed-venv "$INSTDIR"' $0
  IfErrors failed
  StrCmp $0 "0" 0 failed
environmentDone:
  ClearErrors
  !include "remove.nsh"
  IfErrors failed
  StrCpy $0 "$Menu\${PRODUCT}.lnk"
  Call un.LinkHash
  ${If} $Fingerprint == $MenuHash
    Delete "$Menu\${PRODUCT}.lnk"
    IfErrors failed
  ${EndIf}
  ${If} $DesktopHash != ""
    StrCpy $0 "$DesktopFolder\${PRODUCT}.lnk"
    Call un.LinkHash
    ${If} $Fingerprint == $DesktopHash
      Delete "$DesktopFolder\${PRODUCT}.lnk"
      IfErrors failed
    ${EndIf}
  ${EndIf}
  ${If} $Probe == "1"
    Delete "${PROBEINI}"
  ${Else}
    DeleteRegKey HKCU "${REGKEY}"
  ${EndIf}
  Delete "$INSTDIR\Uninstall.exe"
  ; Only empty directories are removed after both file lists have been processed.
  !include "directories.nsh"
  RMDir "$INSTDIR"
  Goto done
failed:
  MessageBox MB_ICONSTOP "$(un.Failed)" /SD IDOK
  Abort
done:
SectionEnd
