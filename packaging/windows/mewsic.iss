; The installer of Mewsic for Windows (Inno Setup 6). Built by .github/workflows/windows.yml:
;   ISCC /DVersion=2.1 /DBundle=<the folder bundle.py made> /DOut=<where to put the installer> packaging\windows\mewsic.iss
;
; It installs for the person who runs it only, into their own programs folder, and asks for no administrator rights.
; It puts Mewsic into the "Open with" lists of music and playlist files, and never makes itself the app that opens them:
; that stays the user's choice (Windows' Settings, Default apps). What Mewsic stores (its index, settings, covers) is
; not in the installation folder but in %LOCALAPPDATA%\Mewsic, and an uninstall leaves it there.
#ifndef Version
  #error Version is not set
#endif
#ifndef Bundle
  #error Bundle is not set
#endif
#ifndef Out
  #define Out "."
#endif
#ifndef Version4
  #define Version4 Version + ".0.0"
#endif
#define AppId "io.github.ednaybers.Mewsic"

[Setup]
AppId={{6F0B7C0E-6C0B-4E0B-9C7E-4D6577736963}
AppName=Mewsic
AppVersion={#Version}
AppVerName=Mewsic {#Version}
AppPublisher=Ed Naybers
AppPublisherURL=https://github.com/EdNaybers/mewsic
AppSupportURL=https://github.com/EdNaybers/mewsic/issues
AppUpdatesURL=https://github.com/EdNaybers/mewsic/releases
AppCopyright=Copyright (c) 2026 Ed Naybers
VersionInfoVersion={#Version4}
VersionInfoDescription=Mewsic setup
DefaultDirName={autopf}\Mewsic
DefaultGroupName=Mewsic
DisableProgramGroupPage=yes
DisableDirPage=auto
DisableReadyPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
WizardStyle=modern
SetupIconFile=mewsic.ico
UninstallDisplayIcon={app}\Mewsic.exe
UninstallDisplayName=Mewsic
OutputDir={#Out}
OutputBaseFilename=Mewsic-{#Version}-setup
Compression=lzma2/ultra64
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=1
AppMutex=MewsicPlayerIsRunning
CloseApplications=no
ChangesAssociations=yes
ShowLanguageDialog=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
FinishedLabel=Mewsic is installed. It asks for your music folder when it first starts; your music files are only ever read.

[Tasks]
Name: "desktopicon"; Description: "Put a shortcut on the desktop"; Flags: unchecked

[InstallDelete]
; an update replaces the program as a whole, so that nothing of the version before stays behind (what Mewsic stores is elsewhere).
; Only where the folder is Mewsic's and nobody else's: folders of these names are common (see the code at the end)
Type: filesandordirs; Name: "{app}\app"; Check: MayTidy
Type: filesandordirs; Name: "{app}\bin"; Check: MayTidy
Type: filesandordirs; Name: "{app}\lib"; Check: MayTidy
Type: filesandordirs; Name: "{app}\share"; Check: MayTidy
Type: filesandordirs; Name: "{app}\etc"; Check: MayTidy

[Files]
Source: "{#Bundle}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Mewsic"; Filename: "{app}\Mewsic.exe"; AppUserModelID: "{#AppId}"; Comment: "Puts on whole albums at random"
Name: "{autodesktop}\Mewsic"; Filename: "{app}\Mewsic.exe"; AppUserModelID: "{#AppId}"; Comment: "Puts on whole albums at random"; Tasks: desktopicon

[Run]
Filename: "{app}\Mewsic.exe"; Description: "Start Mewsic"; Flags: nowait postinstall skipifsilent

[Registry]
; "Open with": Mewsic as one of the apps for these kinds of files. Nothing here changes which app opens them on a double-click.
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "Mewsic"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\Mewsic.exe,0"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Mewsic.exe"" ""%1"""
Root: HKA; Subkey: "Software\Classes\Mewsic.AudioFile"; ValueType: string; ValueName: ""; ValueData: "Music file"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Mewsic.AudioFile\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\Mewsic.exe,0"
Root: HKA; Subkey: "Software\Classes\Mewsic.AudioFile\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Mewsic.exe"" ""%1"""
Root: HKA; Subkey: "Software\Classes\Mewsic.Playlist"; ValueType: string; ValueName: ""; ValueData: "Playlist"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Mewsic.Playlist\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\Mewsic.exe,0"
Root: HKA; Subkey: "Software\Classes\Mewsic.Playlist\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Mewsic.exe"" ""%1"""
; Windows' Settings, Default apps: Mewsic is listed there, for whoever wants to choose it.
Root: HKA; Subkey: "Software\Mewsic"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "Mewsic"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Mewsic\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "The music player that puts on whole albums at random"
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "Mewsic"; ValueData: "Software\Mewsic\Capabilities"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".flac"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.flac"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.flac\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".flac"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".mp3"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.mp3"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.mp3\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".mp3"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".ogg"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.ogg"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.ogg\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".ogg"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".oga"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.oga"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.oga\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".oga"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".opus"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.opus"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.opus\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".opus"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".m4a"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.m4a"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.m4a\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".m4a"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".aac"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.aac"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.aac\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".aac"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".wav"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.wav"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.wav\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".wav"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".aiff"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.aiff"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.aiff\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".aiff"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".aif"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.aif"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.aif\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".aif"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".wv"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.wv"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.wv\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".wv"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".ape"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.ape"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.ape\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".ape"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".wma"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.wma"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.wma\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".wma"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".dsf"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.dsf"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.dsf\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".dsf"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".mka"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.mka"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.mka\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.AudioFile"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".mka"; ValueData: "Mewsic.AudioFile"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".m3u"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.m3u"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.m3u\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.Playlist"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".m3u"; ValueData: "Mewsic.Playlist"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".m3u8"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.m3u8"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.m3u8\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.Playlist"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".m3u8"; ValueData: "Mewsic.Playlist"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".pls"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.pls"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.pls\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.Playlist"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".pls"; ValueData: "Mewsic.Playlist"
Root: HKA; Subkey: "Software\Classes\Applications\Mewsic.exe\SupportedTypes"; ValueType: string; ValueName: ".xspf"; ValueData: ""
Root: HKA; Subkey: "Software\Classes\.xspf"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Classes\.xspf\OpenWithProgids"; ValueType: string; ValueName: "Mewsic.Playlist"; ValueData: ""; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Mewsic\Capabilities\FileAssociations"; ValueType: string; ValueName: ".xspf"; ValueData: "Mewsic.Playlist"

[Code]
// Mewsic's folder is Mewsic's alone. It is not installed into a folder that holds other things: an update clears out bin, lib
// and the like before it writes the new ones, and those could be somebody else's.
var
  Tidy: Boolean;

// What is in a folder: 0 nothing, 1 Mewsic and nothing else, 2 Mewsic and other things beside it, 3 other things
function Holds(Dir: String): Integer;
var
  F: TFindRec;
  N: String;
  Any, Other: Boolean;
begin
  Any := False;
  Other := False;
  if FindFirst(AddBackslash(Dir) + '*', F) then
  begin
    try
      repeat
        N := Lowercase(F.Name);
        if (N <> '.') and (N <> '..') and (N <> 'desktop.ini') and (N <> 'thumbs.db') then
        begin
          Any := True;
          if (Pos('|' + N + '|', '|app|bin|lib|share|etc|data|mewsic.exe|mewsic-console.exe|') = 0) and (Pos('unins', N) <> 1) then
            Other := True;
        end;
      until not FindNext(F);
    finally
      FindClose(F);
    end;
  end;
  if not Any then
    Result := 0
  else if not FileExists(AddBackslash(Dir) + 'Mewsic.exe') then
    Result := 3
  else if Other then
    Result := 2
  else
    Result := 1;
end;

function NotThere(Dir: String): String;
begin
  Result := 'There are other files in ' + Dir + '.' + #13#10 + #13#10 + 'Mewsic needs a folder of its own. Please choose another one, or a new folder in this one.';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and not WizardSilent and (Holds(WizardDirValue) = 3) then
  begin
    MsgBox(NotThere(WizardDirValue), mbError, MB_OK);
    Result := False;
  end;
end;

// The same once more for whoever installs without the window (/SILENT, /DIR=...): it ends here, and nothing has been written
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if Holds(WizardDirValue) = 3 then
    Result := NotThere(WizardDirValue);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    Tidy := Holds(ExpandConstant('{app}')) = 1;       // looked at once, before the first of them is cleared out
end;

function MayTidy: Boolean;
begin
  Result := Tidy;
end;
