#define AppVersion GetEnv("SPELLING_BEE_VERSION")
#define DistDir GetEnv("SPELLING_BEE_DIST_DIR")

#if AppVersion == ""
  #error SPELLING_BEE_VERSION must be set before compiling the installer
#endif
#if DistDir == ""
  #error SPELLING_BEE_DIST_DIR must be set before compiling the installer
#endif

[Setup]
AppId={{7717C00C-3F98-43AC-9F44-3B116BE74C13}
AppName=Spelling Bee
AppVersion={#AppVersion}
AppPublisher=Spelling Bee Project
DefaultDirName={localappdata}\Programs\SpellingBee
DefaultGroupName=Spelling Bee
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
CloseApplications=yes
CloseApplicationsFilter=SpellingBee.exe
UninstallDisplayIcon={app}\SpellingBee.exe
OutputDir={#DistDir}
OutputBaseFilename=SpellingBee-Setup
SetupLogging=yes
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
Uninstallable=yes

[Files]
Source: "{#DistDir}\SpellingBee\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Spelling Bee"; Filename: "{app}\SpellingBee.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\Spelling Bee"; Filename: "{app}\SpellingBee.exe"; WorkingDir: "{app}"
Name: "{autoprograms}\Uninstall Spelling Bee"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\SpellingBee.exe"; Description: "Launch Spelling Bee"; Flags: nowait postinstall skipifsilent
