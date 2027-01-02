; Installatore per Windows (Inno Setup 7): solo per l'utente, senza diritti di amministratore, oppure per tutto il
; computer. Si crea con build.ps1. Le scelte e i parametri sono spiegati in docs/it/windows-setup.md.
#ifndef AppVersion
  #error Manca /DAppVersion
#endif
#ifndef Compression
  #define Compression "lzma2/max"
#endif
#define AppKey "io.github.pergamena_pdf.Pergamena"
#define Repo "https://github.com/KonjikiNoYami1991/pergamena"

[Setup]
AppId={#AppKey}
AppName=Pergamena
AppVersion={#AppVersion}
AppVerName=Pergamena {#AppVersion}
AppPublisher=Pergamena
AppPublisherURL={#Repo}
AppSupportURL={#Repo}/issues
AppUpdatesURL={#Repo}/releases/latest
VersionInfoVersion={#AppVersion}
UninstallDisplayName=Pergamena
UninstallDisplayIcon={app}\pergamena.exe
SetupIconFile={#Icon}
DefaultDirName={autopf}\Pergamena
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
SetupArchitecture=x64
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
ChangesAssociations=yes
CloseApplications=yes
RestartApplications=no
SetupMutex={#AppKey}.Setup
WizardStyle=modern dynamic
ShowLanguageDialog=auto
Compression={#Compression}
SolidCompression=yes
OutputDir={#Out}
OutputBaseFilename=Pergamena-{#AppVersion}-windows-x64-setup

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[CustomMessages]
en.Assoc=Show Pergamena under "Open with" and in Default apps (PDF, P7M, XPS, EPUB)
it.Assoc=Mostra Pergamena in «Apri con» e fra le app predefinite (PDF, P7M, XPS, EPUB)
fr.Assoc=Afficher Pergamena dans « Ouvrir avec » et dans les applications par défaut (PDF, P7M, XPS, EPUB)
de.Assoc=Pergamena unter „Öffnen mit“ und in den Standard-Apps anzeigen (PDF, P7M, XPS, EPUB)
es.Assoc=Mostrar Pergamena en «Abrir con» y en las aplicaciones predeterminadas (PDF, P7M, XPS, EPUB)
pt.Assoc=Mostrar o Pergamena em "Abrir com" e nos aplicativos padrão (PDF, P7M, XPS, EPUB)
en.Document=Pergamena document
it.Document=Documento di Pergamena
fr.Document=Document Pergamena
de.Document=Pergamena-Dokument
es.Document=Documento de Pergamena
pt.Document=Documento do Pergamena
en.About=Read, annotate, edit, sign and protect PDF files
it.About=Leggi, annota, modifica, firma e proteggi i PDF
fr.About=Lire, annoter, modifier, signer et protéger les PDF
de.About=PDF-Dateien lesen, kommentieren, bearbeiten, signieren und schützen
es.About=Leer, anotar, editar, firmar y proteger archivos PDF
pt.About=Ler, anotar, editar, assinar e proteger arquivos PDF
en.MsiHere=Pergamena was installed on this computer with the MSI package, usually by an administrator.%n%nUpdate it with a newer MSI, or uninstall it first from Settings > Apps.
it.MsiHere=Su questo computer Pergamena è stata installata con il pacchetto MSI, di solito da un amministratore.%n%nAggiornala con un MSI più recente, oppure prima disinstallala da Impostazioni > App.
fr.MsiHere=Pergamena a été installé sur cet ordinateur avec le paquet MSI, généralement par un administrateur.%n%nMettez-le à jour avec un MSI plus récent, ou désinstallez-le d'abord dans Paramètres > Applications.
de.MsiHere=Pergamena wurde auf diesem Computer mit dem MSI-Paket installiert, meist von einem Administrator.%n%nAktualisieren Sie es mit einem neueren MSI oder deinstallieren Sie es zuerst unter Einstellungen > Apps.
es.MsiHere=Pergamena se instaló en este equipo con el paquete MSI, normalmente por un administrador.%n%nActualícelo con un MSI más reciente o desinstálelo antes en Configuración > Aplicaciones.
pt.MsiHere=O Pergamena foi instalado neste computador com o pacote MSI, geralmente por um administrador.%n%nAtualize-o com um MSI mais recente ou desinstale-o antes em Configurações > Aplicativos.
en.AllHere=Pergamena is already installed for everyone on this computer. A second copy just for you would be updated separately.%n%nInstall it anyway?
it.AllHere=Pergamena è già installata per tutti su questo computer. Una seconda copia solo per te andrebbe aggiornata a parte.%n%nVuoi installarla lo stesso?
fr.AllHere=Pergamena est déjà installé pour tous sur cet ordinateur. Une seconde copie rien que pour vous devrait être mise à jour séparément.%n%nL'installer quand même ?
de.AllHere=Pergamena ist auf diesem Computer bereits für alle installiert. Eine zweite Kopie nur für Sie müsste separat aktualisiert werden.%n%nTrotzdem installieren?
es.AllHere=Pergamena ya está instalado para todos en este equipo. Una segunda copia solo para usted tendría que actualizarse aparte.%n%n¿Instalarla de todos modos?
pt.AllHere=O Pergamena já está instalado para todos neste computador. Uma segunda cópia só para você teria de ser atualizada à parte.%n%nInstalar mesmo assim?
en.UserHere=There is already a copy of Pergamena just for you. It will stay next to the one for the whole computer: you can remove it from Settings > Apps.%n%nContinue?
it.UserHere=C'è già una copia di Pergamena solo per te. Resterà accanto a quella per tutto il computer: puoi toglierla da Impostazioni > App.%n%nContinuare?
fr.UserHere=Il existe déjà une copie de Pergamena rien que pour vous. Elle restera à côté de celle de l'ordinateur : vous pouvez la supprimer dans Paramètres > Applications.%n%nContinuer ?
de.UserHere=Es gibt bereits eine Kopie von Pergamena nur für Sie. Sie bleibt neben der Kopie für den ganzen Computer bestehen: Sie können sie unter Einstellungen > Apps entfernen.%n%nFortfahren?
es.UserHere=Ya hay una copia de Pergamena solo para usted. Permanecerá junto a la de todo el equipo: puede quitarla en Configuración > Aplicaciones.%n%n¿Continuar?
pt.UserHere=Já existe uma cópia do Pergamena só para você. Ela ficará ao lado da cópia de todo o computador: você pode removê-la em Configurações > Aplicativos.%n%nContinuar?
en.CloseIt=Pergamena is open, or its folder is in use. Close it and try again.
it.CloseIt=Pergamena è aperta, oppure la sua cartella è in uso. Chiudila e riprova.
fr.CloseIt=Pergamena est ouvert, ou son dossier est utilisé. Fermez-le et réessayez.
de.CloseIt=Pergamena ist geöffnet oder der Ordner wird verwendet. Schließen Sie das Programm und versuchen Sie es erneut.
es.CloseIt=Pergamena está abierto o su carpeta está en uso. Ciérrelo e inténtelo de nuevo.
pt.CloseIt=O Pergamena está aberto ou a pasta dele está em uso. Feche-o e tente novamente.

[Tasks]
Name: "assoc"; Description: "{cm:Assoc}"
Name: "desktop"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[InstallDelete]
; le librerie della versione precedente: quelle che non servono più non devono restare
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#App}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\..\THIRD-PARTY.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Pergamena"; Filename: "{app}\pergamena.exe"; Comment: "{cm:About}"; AppUserModelID: "{#AppKey}"
Name: "{autodesktop}\Pergamena"; Filename: "{app}\pergamena.exe"; Comment: "{cm:About}"; AppUserModelID: "{#AppKey}"; Tasks: desktop

[Registry]
; gli stessi nomi di install.ps1 e dell'MSI: «Apri con» e app predefinite. Quella predefinita la sceglie l'utente.
#define Classes "Software\Classes"
#define Id "Pergamena.Documento"
Root: HKA; Subkey: "{#Classes}\{#Id}"; ValueType: string; ValueData: "{cm:Document}"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "{#Classes}\{#Id}"; ValueType: string; ValueName: "FriendlyTypeName"; ValueData: "{cm:Document}"; Tasks: assoc
Root: HKA; Subkey: "{#Classes}\{#Id}\DefaultIcon"; ValueType: string; ValueData: "{app}\pergamena.exe,0"; Tasks: assoc
Root: HKA; Subkey: "{#Classes}\{#Id}\Application"; ValueType: string; ValueName: "ApplicationName"; ValueData: "Pergamena"; Tasks: assoc
Root: HKA; Subkey: "{#Classes}\{#Id}\Application"; ValueType: string; ValueName: "ApplicationIcon"; ValueData: "{app}\pergamena.exe,0"; Tasks: assoc
Root: HKA; Subkey: "{#Classes}\{#Id}\shell\open\command"; ValueType: string; ValueData: """{app}\pergamena.exe"" ""%1"""; Tasks: assoc
Root: HKA; Subkey: "Software\Pergamena"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Pergamena\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "Pergamena"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Pergamena\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "{cm:About}"; Tasks: assoc
Root: HKA; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "Pergamena"; ValueData: "Software\Pergamena\Capabilities"; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "{#Classes}\.pdf\OpenWithProgids"; ValueType: string; ValueName: "{#Id}"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Pergamena\Capabilities\FileAssociations"; ValueType: string; ValueName: ".pdf"; ValueData: "{#Id}"; Tasks: assoc
Root: HKA; Subkey: "{#Classes}\.p7m\OpenWithProgids"; ValueType: string; ValueName: "{#Id}"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Pergamena\Capabilities\FileAssociations"; ValueType: string; ValueName: ".p7m"; ValueData: "{#Id}"; Tasks: assoc
Root: HKA; Subkey: "{#Classes}\.xps\OpenWithProgids"; ValueType: string; ValueName: "{#Id}"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Pergamena\Capabilities\FileAssociations"; ValueType: string; ValueName: ".xps"; ValueData: "{#Id}"; Tasks: assoc
Root: HKA; Subkey: "{#Classes}\.epub\OpenWithProgids"; ValueType: string; ValueName: "{#Id}"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Pergamena\Capabilities\FileAssociations"; ValueType: string; ValueName: ".epub"; ValueData: "{#Id}"; Tasks: assoc

[Run]
Filename: "{app}\pergamena.exe"; Description: "{cm:LaunchProgram,Pergamena}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
const
  Uninst = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\';
  OwnKey = Uninst + '{#AppKey}_is1';

{ La copia messa da install.ps1: stessa cartella proposta qui per il solo utente, ma fatta di Python e librerie. }
function ScriptCopy: Boolean;
var
  Command: String;
begin
  Result := RegQueryStringValue(HKCU, Uninst + 'Pergamena', 'UninstallString', Command)
    and (Pos('install.ps1', Command) > 0);
end;

function InitializeSetup: Boolean;
begin
  Result := True;
  if RegKeyExists(HKLM64, 'Software\Pergamena\Install') then begin
    if IsAdminInstallMode then begin
      SuppressibleMsgBox(CustomMessage('MsiHere'), mbError, MB_OK, IDOK);
      Result := False;
    end else
      Result := SuppressibleMsgBox(CustomMessage('AllHere'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES;
  end else if not IsAdminInstallMode and RegKeyExists(HKLM64, OwnKey) then
    Result := SuppressibleMsgBox(CustomMessage('AllHere'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES
  else if IsAdminInstallMode and (ScriptCopy or RegKeyExists(HKCU, OwnKey)) then
    Result := SuppressibleMsgBox(CustomMessage('UserHere'), mbConfirmation, MB_YESNO, IDYES) = IDYES;
  if not Result then
    Log('Altra copia di Pergamena: installazione non fatta.');
end;

{ Un programma in esecuzione non si può aprire in scrittura. Il solo cambio di nome della cartella non basta a
  capirlo: Windows 11 lo permette anche con il programma aperto. }
function InUse(Name: String): Boolean;
var
  Stream: TFileStream;
begin
  Result := False;
  if FileExists(Name) then
    try
      Stream := TFileStream.Create(Name, $0012);      { lettura e scrittura, in esclusiva }
      Stream.Free;
    except
      Result := True;
    end;
end;

{ Toglie la copia di install.ps1, se nessuno la sta usando: o tutto o niente. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Root, Old: String;
begin
  Result := '';
  if IsAdminInstallMode or not ScriptCopy then
    exit;
  Root := ExpandConstant('{localappdata}\Programs\Pergamena');
  if DirExists(Root) then begin
    Old := Root + '.old';
    DelTree(Old, True, True, True);
    if InUse(Root + '\venv\Scripts\pergamena.exe') or InUse(Root + '\venv\Scripts\pythonw.exe')
      or InUse(Root + '\venv\Scripts\python.exe') or not RenameFile(Root, Old) then begin
      Result := CustomMessage('CloseIt');
      exit;
    end;
    if not DelTree(Old, True, True, True) then
      Log('Resta qualcosa in ' + Old);
  end;
  RegDeleteKeyIncludingSubkeys(HKCU, Uninst + 'Pergamena');
  Log('Tolta la copia installata con install.ps1.');
end;
