; Instal·lador de l'Espai Rebost (Inno Setup 6). Es compila amb escriptori/construir.py:
;     ISCC /DVersio=1.2.1 installador.iss   ->  dist\EspaiRebost-Setup-1.2.1.exe
;
; - S'instal·la per a l'usuari (no demana permisos d'administrador): així el mateix programa es pot
;   actualitzar sol des del tauler, sense que ningú hagi d'acceptar cap avís de Windows al servidor.
; - El programa va a %LOCALAPPDATA%\Programs\EspaiRebost. Les DADES són a %LOCALAPPDATA%\EspaiRebost
;   i l'instal·lador no les toca mai. En desinstal·lar es pregunta si s'han d'esborrar (per defecte, no).
; - El mateix fitxer serveix per instal·lar la primera vegada i per actualitzar (també en silenci:
;   /VERYSILENT, que és com el llança el tauler).

#ifndef Versio
  #define Versio "0.0.0"
#endif

[Setup]
AppId={{A4ADC2F3-48FB-42F4-8D42-5D492C1C505A}
AppName=Espai Rebost
AppVersion={#Versio}
AppVerName=Espai Rebost {#Versio}
AppPublisher=Gelida Solidària
VersionInfoVersion={#Versio}
DefaultDirName={localappdata}\Programs\EspaiRebost
DefaultGroupName=Espai Rebost
PrivilegesRequired=lowest
DisableDirPage=yes
DisableProgramGroupPage=yes
UsedUserAreasWarning=no
OutputDir=..\dist
OutputBaseFilename=EspaiRebost-Setup-{#Versio}
SetupIconFile=..\build\icona.ico
UninstallDisplayIcon={app}\EspaiRebost.exe
UninstallDisplayName=Espai Rebost
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no
ShowLanguageDialog=no

[Languages]
Name: "ca"; MessagesFile: "compiler:Languages\Catalan.isl"

[Tasks]
Name: "inici"; Description: "Engegar l'Espai Rebost sol en encendre l'ordinador (recomanat al servidor)"
Name: "escriptori"; Description: "Icona a l'escriptori"

[InstallDelete]
; Es treu la versió anterior del programa (no les dades) perquè no hi quedin fitxers vells.
Type: filesandordirs; Name: "{app}\_internal"
; Si en tornar a instal·lar es desmarca «Engegar sol», es treu la drecera que hi hagués.
Type: files; Name: "{userstartup}\Espai Rebost.lnk"; Tasks: not inici; Check: not WizardSilent

[Files]
Source: "..\dist\EspaiRebost\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Espai Rebost"; Filename: "{app}\EspaiRebost.exe"
Name: "{group}\Còpia de seguretat"; Filename: "{app}\EspaiRebost-ordres.exe"; Parameters: "copia"
Name: "{group}\Canviar una contrasenya"; Filename: "{app}\EspaiRebost-ordres.exe"; Parameters: "contrasenya"
Name: "{group}\Carpeta de dades"; Filename: "{localappdata}\EspaiRebost"
Name: "{userdesktop}\Espai Rebost"; Filename: "{app}\EspaiRebost.exe"; Tasks: escriptori
Name: "{userstartup}\Espai Rebost"; Filename: "{app}\EspaiRebost.exe"; Parameters: "--inici-windows"; Tasks: inici; Check: PosaInici
; La mateixa drecera, per copiar-la des del menú de la icona («Engegar amb Windows», escriptori\inici_windows.py).
Name: "{app}\inici-windows"; Filename: "{app}\EspaiRebost.exe"; Parameters: "--inici-windows"

[Dirs]
Name: "{localappdata}\EspaiRebost"; Flags: uninsneveruninstall

[Run]
; Actualització en silenci (des del tauler): es torna a engegar sense obrir el navegador.
Filename: "{app}\EspaiRebost.exe"; Parameters: "--sense-navegador"; Flags: nowait; Check: WizardSilent
Filename: "{app}\EspaiRebost.exe"; Description: "Engegar l'Espai Rebost ara"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM EspaiRebost.exe"; Flags: runhidden; RunOnceId: "AturarPrograma"

[UninstallDelete]
Type: files; Name: "{userstartup}\Espai Rebost.lnk"
Type: filesandordirs; Name: "{app}\_internal"

[Code]
const
  Mutex = 'EspaiRebostEnMarxa';
  CarpetaDades = '{localappdata}\EspaiRebost';
  ClauDesinstal = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{A4ADC2F3-48FB-42F4-8D42-5D492C1C505A}_is1';

var
  EsborrarDades: Boolean;
  { «Engegar sol» també es tria des del menú de la icona: en actualitzar mana el que hi ha ara, no el que
    es va marcar en instal·lar. Es mira abans de tocar res. }
  Actualitza, IniciaSol, TasquesPosades: Boolean;

function TrosVersio(var S: String): Integer;
var
  P: Integer;
begin
  P := Pos('.', S);
  if P = 0 then begin
    Result := StrToIntDef(S, 0);
    S := '';
  end else begin
    Result := StrToIntDef(Copy(S, 1, P - 1), 0);
    Delete(S, 1, P);
  end;
end;

{ 1 si A és més nova que B, -1 si és més antiga, 0 si és la mateixa }
function ComparaVersions(A, B: String): Integer;
var
  I, X, Y: Integer;
begin
  Result := 0;
  for I := 1 to 3 do begin
    X := TrosVersio(A);
    Y := TrosVersio(B);
    if X > Y then begin Result := 1; exit; end;
    if X < Y then begin Result := -1; exit; end;
  end;
end;

function InitializeSetup(): Boolean;
var
  Anterior: String;
begin
  Result := True;
  Actualitza := RegQueryStringValue(HKCU, ClauDesinstal, 'DisplayVersion', Anterior);
  IniciaSol := FileExists(ExpandConstant('{userstartup}\Espai Rebost.lnk'));
  if Actualitza and
     (ComparaVersions(Anterior, '{#Versio}') > 0) then
  begin
    if WizardSilent() then
      Result := False
    else
      Result := MsgBox('Ja hi ha instal·lada la versió ' + Anterior + ', que és més nova que aquesta ({#Versio}).' + #13#10#13#10 +
        'Una versió antiga no pot obrir dades que ja ha fet servir una de més nova: després caldrà restaurar ' +
        'una còpia de seguretat feta abans d''actualitzar.' + #13#10#13#10 + 'Voleu continuar igualment?',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
  end;
end;

{ En una actualització en silenci no es torna a posar la drecera si s'havia tret des del menú de la icona. }
function PosaInici(): Boolean;
begin
  Result := IniciaSol or not (Actualitza and WizardSilent());
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  { Només el primer cop: si es torna enrere, es respecta el que s'hagi marcat. }
  if (CurPageID = wpSelectTasks) and Actualitza and not TasquesPosades then begin
    TasquesPosades := True;
    if IniciaSol then
      WizardSelectTasks('inici')
    else
      WizardSelectTasks('!inici');
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  I, Codi: Integer;
begin
  Result := '';
  if not CheckForMutexes(Mutex) then exit;

  if WizardSilent() then begin
    { L'ha llançat el tauler: el programa s'atura sol en pocs segons. }
    for I := 1 to 40 do begin
      Sleep(500);
      if not CheckForMutexes(Mutex) then exit;
    end;
  end else begin
    if MsgBox('L''Espai Rebost està en marxa. Per instal·lar aquesta versió s''ha d''aturar uns moments ' +
              '(les tauletes s''hauran de tornar a carregar).' + #13#10#13#10 + 'L''aturem ara?',
              mbConfirmation, MB_YESNO) = IDNO then begin
      Result := 'Atureu l''Espai Rebost (icona del costat del rellotge › Aturar) i torneu a obrir l''instal·lador.';
      exit;
    end;
  end;

  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM EspaiRebost.exe', '', SW_HIDE, ewWaitUntilTerminated, Codi);
  for I := 1 to 20 do begin
    if not CheckForMutexes(Mutex) then break;
    Sleep(500);
  end;
  Sleep(1000);
end;

{ Desinstal·lar: per defecte les dades es conserven. Només s'esborren si es diu que sí dues vegades
  (la resposta per defecte és «No»). En silenci no s'esborren mai. }
function InitializeUninstall(): Boolean;
var
  Carpeta: String;
begin
  Result := True;
  EsborrarDades := False;
  if UninstallSilent() then exit;
  Carpeta := ExpandConstant(CarpetaDades);
  if not DirExists(Carpeta) then exit;
  if MsgBox('Voleu esborrar també les DADES de l''Espai Rebost?' + #13#10#13#10 +
            'Si responeu «No» (recomanat), les famílies, els lliuraments, l''estoc, els usuaris i les còpies ' +
            'de seguretat es queden a l''ordinador, a ' + Carpeta + '. Si torneu a instal·lar el programa, hi tornaran a ser.' + #13#10#13#10 +
            'ABANS D''ESBORRAR-LES, FEU UNA CÒPIA DE SEGURETAT i guardeu-la fora d''aquest ordinador (per exemple, ' +
            'en un llapis USB): Tauler › Importar i exportar › Còpia completa, o copieu la carpeta de dades sencera. ' +
            'Les còpies de seguretat de la carpeta «copies» també s''esborrarien.',
            mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    EsborrarDades := MsgBox('Segur que voleu esborrar TOTES les dades i les còpies de seguretat?' + #13#10#13#10 +
                            'Això no es podrà desfer. Si no teniu cap còpia fora d''aquest ordinador, responeu «No».',
                            mbError, MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Carpeta: String;
begin
  if (CurUninstallStep <> usPostUninstall) or not EsborrarDades then exit;
  Carpeta := ExpandConstant(CarpetaDades);
  if DirExists(Carpeta) and not DelTree(Carpeta, True, True, True) then
    MsgBox('No s''han pogut esborrar totes les dades. Podeu esborrar a mà la carpeta ' + Carpeta + '.',
           mbInformation, MB_OK);
end;
