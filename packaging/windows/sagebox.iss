; Inno Setup script for SageBox. Build it after PyInstaller:
;
;   iscc /DAppVersion=0.1.0-alpha.1 packaging\windows\sagebox.iss
;
; It installs for the current user by default (no administrator rights, nothing outside the user's profile) and offers an
; all-users install in the usual dialog. The installer is not signed yet; docs/packaging.md says what Windows SmartScreen shows.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\SageBox"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif

[Setup]
AppId={{8E0A5B84-4C1B-4B3A-9C9E-6B0A1F9D2C71}
AppName=SageBox
AppVersion={#AppVersion}
AppVerName=SageBox {#AppVersion}
AppPublisher=WireSage
AppPublisherURL=https://github.com/wiresage/sagebox
AppSupportURL=https://github.com/wiresage/sagebox/issues
DefaultDirName={autopf}\SageBox
DefaultGroupName=SageBox
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=SageBox-{#AppVersion}-windows-x64-setup
SetupIconFile=..\icons\sagebox.ico
UninstallDisplayIcon={app}\SageBox.exe
LicenseFile=..\..\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion createallsubdirs

[Icons]
Name: "{autoprograms}\SageBox"; Filename: "{app}\SageBox.exe"
Name: "{autodesktop}\SageBox"; Filename: "{app}\SageBox.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\SageBox.exe"; Description: "Start SageBox"; Flags: nowait postinstall skipifsilent
