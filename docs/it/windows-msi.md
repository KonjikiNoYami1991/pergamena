# Installare Pergamena su molti PC Windows (MSI)

[English](../en/windows-msi.md) · [Setup per un solo PC](windows-setup.md) · [README](../../README.md#italiano)

`Pergamena-<versione>-windows-x64.msi` installa Pergamena per tutti gli utenti del computer. È pensato per i criteri di
gruppo (GPO), gli script di avvio, Intune o `msiexec`. Per un solo PC è più comodo il [setup](windows-setup.md): ha una
procedura guidata e può installare senza diritti di amministratore.

- [Prima di cominciare](#prima-di-cominciare)
- [Parametri](#parametri)
- [Criteri di gruppo, senza parametri](#criteri-di-gruppo-senza-parametri)
- [Criteri di gruppo, con i parametri](#criteri-di-gruppo-con-i-parametri)
- [Script di avvio, o msiexec a mano](#script-di-avvio-o-msiexec-a-mano)
- [Aggiornare](#aggiornare)
- [Rimuovere](#rimuovere)
- [Tipi di file](#tipi-di-file)
- [Pergamena come programma predefinito per i PDF](#pergamena-come-programma-predefinito-per-i-pdf)
- [Altre impostazioni, dal registro](#altre-impostazioni-dal-registro)
- [Se c'è già un'altra copia](#se-cè-già-unaltra-copia)
- [Se qualcosa non va](#se-qualcosa-non-va)
- [Che cosa è stato provato](#che-cosa-è-stato-provato)

## Prima di cominciare

- Windows 10 a 64 bit dalla versione 1809, Windows 11, oppure Windows Server dal 2019. Non c'è un pacchetto a 32 bit.
- Installa sempre per tutto il computer, quindi servono i diritti di amministratore. I criteri di gruppo li hanno già.
- **Il pacchetto non è firmato digitalmente.** I criteri di gruppo e `msiexec /qn` lo installano senza chiedere nulla. Se
  apri il file a mano, Windows mostra «Autore sconosciuto», e SmartScreen può fermare una copia scaricata. Le regole di
  AppLocker o App Control che accettano solo file firmati lo bloccano: servirebbe una regola basata sull'impronta del
  file, che cambia a ogni versione. Prima di metterlo in una condivisione, confronta il file con `SHA256SUMS` nella
  pagina della versione.
- Il pacchetto non ha una procedura guidata. Aperto con un doppio clic, installa con le opzioni predefinite.
- I messaggi dell'installatore sono in inglese. Pergamena invece segue la lingua di Windows di ogni utente (italiano,
  inglese, francese, tedesco, spagnolo, portoghese).

## Parametri

Sono tutti facoltativi. I nomi vanno scritti in maiuscolo.

| Proprietà | Valori | Se non la scrivi |
|---|---|---|
| `INSTALLFOLDER` | percorso completo di una cartella usata solo da Pergamena | `C:\Program Files\Pergamena` |
| `STARTMENUSHORTCUT` | `1` sì, `0` no | `1` |
| `DESKTOPSHORTCUT` | `1` sì, `0` no; l'icona è per tutti gli utenti | `0` |
| `FILEASSOC` | `1` registra Pergamena per tutti i [tipi di file che apre](#tipi-di-file): «Apri con» e app predefinite; `0` no | `1` |
| `APPLANGUAGE` | `it`, `en`, `fr`, `de`, `es`, `pt`: la lingua in cui parte Pergamena | segue il Windows di ogni utente |
| `VERIFYONLINE` | `1` o `0`: se la verifica delle firme può usare la rete (Trusted List, OCSP, CRL) | `1` |

`APPLANGUAGE` e `VERIFYONLINE` sono valori di partenza, non blocchi: chi li cambia nelle impostazioni di Pergamena tiene
la propria scelta.

Il pacchetto ricorda i parametri. Un aggiornamento senza parametri usa quelli dell'installazione precedente; un parametro
scritto di nuovo sostituisce il vecchio.

## Criteri di gruppo, senza parametri

Va bene se ti bastano le opzioni predefinite.

1. Metti l'MSI in una cartella condivisa che **i computer** possano leggere. L'installazione avviene all'avvio, prima che
   qualcuno acceda, quindi l'accesso serve all'account del computer: dai a *Domain Computers* la lettura sia sulla
   condivisione sia sulla cartella.
2. In *Gestione Criteri di gruppo* crea un GPO e collegalo all'unità organizzativa che contiene i computer.
3. Modificalo: **Configurazione computer > Criteri > Impostazioni del software > Installazione software**, tasto destro,
   **Nuovo > Pacchetto**. Scrivi il percorso di rete, `\\server\condivisione\Pergamena-<versione>-windows-x64.msi`, non
   uno locale come `C:\…` o `D:\…`.
4. Scegli **Assegnata**.
5. Riavvia un computer di prova. Possono servire due riavvii: con l'accesso rapido, attivo in Windows di serie, al primo
   il computer si accorge soltanto del nuovo pacchetto
   ([Microsoft, in inglese](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-server-2012-R2-and-2012/jj573586(v=ws.11))).
   Usa *Riavvia*, non *Arresta*: con l'avvio rapido, arrestare non è uno spegnimento completo.

Per averlo installato già al primo riavvio, attiva **Configurazione computer > Criteri > Modelli amministrativi > Sistema
> Accesso > Attendi sempre disponibilità rete all'avvio del computer e all'accesso** (in inglese *Always wait for the network at computer startup and
logon*). L'avvio diventa più lento.

Usa la parte computer del criterio. Il pacchetto installa per tutto il computer, e la parte utente non è prevista.

## Criteri di gruppo, con i parametri

Nei criteri di gruppo non c'è un campo per la riga di comando, quindi non puoi scriverci `DESKTOPSHORTCUT=1`. I parametri
viaggiano in una trasformazione, un piccolo file `.mst` che accompagna l'MSI.

**1. Crea la trasformazione.** Scarica
[`New-PergamenaTransform.ps1`](../../packaging/windows/New-PergamenaTransform.ps1), allegato anche a ogni versione, e in
PowerShell, su un PC Windows qualsiasi:

```powershell
powershell -ExecutionPolicy Bypass -Command "& .\New-PergamenaTransform.ps1 -Msi .\Pergamena-<versione>-windows-x64.msi -Mst .\pergamena.mst -Property @{ DESKTOPSHORTCUT = '1'; APPLANGUAGE = 'it' }"
```

Lo script non installa niente e non modifica l'MSI. Se usi già Orca o un altro editor di MSI, ottieni lo stesso risultato
aggiungendo righe alla tabella `Property`.

**2. Metti `pergamena.mst` nella stessa cartella condivisa** dell'MSI.

**3. Aggiungi il pacchetto con l'opzione Avanzata.** I passi sono quelli di prima, ma al punto 4 scegli **Avanzata** invece
di *Assegnata*. Nella finestra che si apre vai nella scheda **Modifiche**, **Aggiungi**, e indica il `.mst` con il suo
percorso di rete. Premi **OK** solo adesso: dopo, la trasformazione non si può più aggiungere né cambiare
([Microsoft, in inglese](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-server-2008-R2-and-2008/cc754879(v=ws.10))).
Per correggerla bisogna aggiungere di nuovo il pacchetto, o aspettare la versione successiva.

Lo stesso `.mst` vale anche per le versioni successive di Pergamena. Lascialo nella condivisione, dove Windows potrebbe
cercarlo ancora.

## Script di avvio, o msiexec a mano

`msiexec` invece accetta i parametri:

```bat
msiexec /i "\\server\condivisione\Pergamena-<versione>-windows-x64.msi" /qn /norestart DESKTOPSHORTCUT=1 APPLANGUAGE=it /l*v "C:\Windows\Temp\pergamena-msi.log"
```

| Opzione | Significato |
|---|---|
| `/i` | installa, o aggiorna se c'è una versione precedente |
| `/qn` | nessuna finestra; `/qb` mostra una barra di avanzamento |
| `/norestart` | non riavvia mai il computer |
| `/l*v "file"` | scrive un registro dettagliato |
| `TRANSFORMS="file.mst"` | usa una trasformazione invece di scrivere i parametri |

I valori con spazi vanno fra virgolette: `INSTALLFOLDER="D:\Programmi miei\Pergamena"`. Codici di uscita: `0` fatto, `3010`
fatto ma serve un riavvio, `1603` non riuscito (anche quando c'è già una versione più nuova), `1618` è in corso un'altra
installazione.

Come script di avvio (**Configurazione computer > Criteri > Impostazioni di Windows > Script > Avvio**) deve evitare di
reinstallare ogni volta. Salva questo come `pergamena.cmd` e cambia le prime due righe:

```bat
set VERSION=0.16.0
set SHARE=\\server\condivisione
for /f "tokens=3" %%v in ('reg query "HKLM\Software\Pergamena\Install" /v Version /reg:64 2^>nul ^| find "Version"') do if "%%v"=="%VERSION%" exit /b 0
msiexec /i "%SHARE%\Pergamena-%VERSION%-windows-x64.msi" /qn /norestart DESKTOPSHORTCUT=1 /l*v "%SystemRoot%\Temp\pergamena-msi.log"
exit /b %errorlevel%
```

Per ogni computer scegli una sola strada: il criterio di installazione del software oppure lo script, non tutti e due.

## Aggiornare

**Con i criteri di gruppo.** Copia il nuovo MSI nella condivisione accanto al vecchio, senza sovrascriverlo. Nello stesso
GPO aggiungi il nuovo pacchetto come la prima volta, con lo stesso `.mst` se lo usi. Poi apri **Proprietà >
Aggiornamenti**: se il vecchio pacchetto non è già elencato, **Aggiungi** e scegli **Il pacchetto può aggiornare il
pacchetto esistente** ([Microsoft, in inglese](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-server-2008-R2-and-2008/cc732892(v=ws.10))).
Al riavvio successivo i computer passano alla versione nuova.

**Con msiexec o uno script.** Lancia il nuovo MSI. La versione vecchia viene tolta nella stessa operazione, e se qualcosa
non riesce Windows la rimette.

Una versione più bassa non si installa mai sopra una più alta. Le preferenze degli utenti restano.

**Per cambiare un parametro** senza cambiare versione: disinstalla, poi installa con i nuovi valori. Per la lingua e la
verifica in rete puoi anche modificare il [registro](#altre-impostazioni-dal-registro).

## Rimuovere

- **Criteri di gruppo:** tasto destro sul pacchetto, **Tutte le attività > Rimuovi**, poi **Disinstalla immediatamente il
  software dagli utenti e dai computer**. Avviene al riavvio successivo. Cancellare il GPO non disinstalla niente.
- **A mano:** `msiexec /x "Pergamena-<versione>-windows-x64.msi" /qn`, oppure Impostazioni > App.

Le preferenze di ogni utente restano in `%APPDATA%\Pergamena`, il registro del programma e le lingue OCR scaricate in
`%LOCALAPPDATA%\Pergamena`.

## Tipi di file

Con `FILEASSOC` lasciato a `1`, Pergamena viene registrata come programma per i file che apre:

| ProgId | Estensioni |
|---|---|
| `Pergamena.Documento` | pdf, xps, oxps, epub, mobi, fb2, cbz |
| `Pergamena.Firmato` | p7m, p7s, xml |
| `Pergamena.Immagine` | png, jpg, jpeg, tif, tiff, bmp, webp, gif, svg |
| `Pergamena.Testo` | txt, md, markdown, log |
| `Pergamena.Ufficio` | i formati di Microsoft Office, LibreOffice e simili, da doc e docx a odt e ods; per aprirli serve LibreOffice sul PC |

L'elenco completo è in [`tipi.json`](../../packaging/windows/tipi.json). `.key` e `.pub` restano fuori apposta: quasi sempre
sono chiavi di cifratura o SSH, non file di Keynote e Publisher. La registrazione non cambia il programma che apre un file con
il doppio clic, a meno che per quel tipo non ce ne fosse nessuno.

## Pergamena come programma predefinito per i PDF

L'MSI aggiunge Pergamena all'elenco dei programmi, ma non può renderla predefinita: Windows lascia la scelta all'utente, o a
un criterio. Il criterio è **Configurazione computer > Criteri > Modelli amministrativi > Componenti di Windows > Esplora
file > Imposta un file di configurazione delle associazioni predefinite** (in inglese *Set a default associations
configuration file*). Indica un file XML leggibile dai computer, per
esempio:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<DefaultAssociations Version="1">
  <Association Identifier=".pdf" ProgId="Pergamena.Documento" ApplicationName="Pergamena" Suggested="true" />
</DefaultAssociations>
```

Aggiungi una riga per ogni estensione che vuoi, con il suo ProgId della tabella qui sopra, per esempio `.p7m` con
`Pergamena.Firmato`. Si applica quando un utente accede, sui computer
uniti a un dominio o a Microsoft Entra. Da Windows 11 22H2 in poi, `Suggested="true"` lo applica una volta sola e poi
lascia la scelta all'utente; senza, Windows lo riapplica a ogni accesso
([Microsoft, in inglese](https://learn.microsoft.com/en-us/windows/client-management/mdm/policy-csp-applicationdefaults)).
Serve `FILEASSOC` lasciato a `1`.

## Altre impostazioni, dal registro

All'avvio Pergamena legge `HKEY_LOCAL_MACHINE\Software\Pergamena\Defaults` (vista a 64 bit). Ogni valore è il punto di
partenza di una preferenza che l'utente non ha ancora cambiato. Puoi scriverli con **Configurazione computer > Preferenze >
Impostazioni di Windows > Registro di sistema**, senza reinstallare.

| Nome | Tipo | Valori |
|---|---|---|
| `language` | REG_SZ | `it`, `en`, `fr`, `de`, `es`, `pt` (quello che scrive `APPLANGUAGE`) |
| `verify_online` | REG_SZ o REG_DWORD | `1`, `0` (quello che scrive `VERIFYONLINE`) |
| `theme` | REG_SZ | `system`, `light`, `dark`, `contrast` |
| `convert_kind` | REG_SZ | formato proposto nelle conversioni, per esempio `docx` o `odt` |
| `ocr_langs` | REG_SZ | lingue dell'OCR, per esempio `ita+eng` |
| `tsa_url` | REG_SZ | indirizzo del servizio di marca temporale proposto quando si firma |
| `reopen_session` | REG_SZ o REG_DWORD | `1` riapre all'avvio gli ultimi documenti |

Gli altri nomi sono in [`settings.py`](../../pergamena/settings.py), sotto `DEFAULTS`. Le prove degli installatori coprono
solo i primi due.

## Se c'è già un'altra copia

| Sul computer | Che cosa fa l'MSI |
|---|---|
| una versione precedente dell'MSI | la sostituisce |
| il setup, installato per tutto il computer | lo toglie, poi installa |
| una copia per un solo utente (setup o `install.ps1`) | non la tocca: è di quell'utente, che avrebbe due voci e di solito aprirebbe la propria. Chiedigli di toglierla da Impostazioni > App, o toglila con uno script di accesso |

Nell'altro verso, dove c'è l'MSI il setup si rifiuta di installare per tutto il computer.

Per togliere la copia di un solo utente con uno script di accesso (Configurazione utente > Criteri > Impostazioni di Windows >
Script > Accesso):

```bat
rem copia fatta dal setup
if exist "%LOCALAPPDATA%\Programs\Pergamena\unins000.exe" "%LOCALAPPDATA%\Programs\Pergamena\unins000.exe" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
rem copia fatta da install.ps1
if exist "%LOCALAPPDATA%\Programs\Pergamena\install.ps1" powershell -NoProfile -ExecutionPolicy Bypass -File "%LOCALAPPDATA%\Programs\Pergamena\install.ps1" -Uninstall
```

## Se qualcosa non va

1. Sul PC, `gpresult /h rapporto.html` da un prompt di amministratore dice se il GPO arriva al computer.
2. Nel Visualizzatore eventi, *Registri di Windows > Sistema* e *Applicazione*, cerca le origini *Application Management
   Group Policy* e *MsiInstaller*.
3. Quasi sempre è un problema di accesso: il pacchetto è stato aggiunto con un percorso locale, oppure *Domain Computers*
   non può leggere la condivisione.
4. Installa a mano con `/l*v` e cerca nel registro `return value 3`: la causa è poco sopra. In un Windows in italiano la
   riga può essere tradotta («valore restituito 3»).
5. Per più dettagli sul criterio, Microsoft descrive il
   [registro di debug della gestione applicazioni](https://learn.microsoft.com/en-us/troubleshoot/windows-server/group-policy/troubleshoot-software-installations-debug-logging) (in inglese).

`C:\Program Files\Pergamena\pergamena.exe --selftest` controlla che il programma installato sia completo; se lo è, il codice
di uscita è `0`.

## Che cosa è stato provato

Su una macchina Windows di GitHub, a ogni modifica degli installatori: installazione silenziosa, ogni parametro sia sulla riga
di comando sia in una trasformazione, registrazione di ogni tipo di file, aggiornamento con i parametri conservati, rifiuto di una versione più bassa, sostituzione della copia del
setup, rimozione, e il controllo interno del programma dopo ogni installazione. Si provano anche i passi che fa un criterio del computer:
pacchetto e trasformazione in una condivisione di rete, account SYSTEM, pacchetto prima annunciato e poi installato, e lo
stesso per l'aggiornamento. Su un PC con Windows 11 lo script di avvio qui sopra è stato eseguito due volte come SYSTEM: la
seconda non ha reinstallato.

Non provati: la distribuzione con un criterio di dominio vero, Intune, AppLocker e App Control, e Windows su ARM. I passi
per i criteri di gruppo seguono la documentazione di Microsoft, e i nomi italiani delle voci possono cambiare un po' da una
versione di Windows all'altra. Se qualcosa non torna,
[apri una segnalazione](https://github.com/KonjikiNoYami1991/pergamena/issues).
