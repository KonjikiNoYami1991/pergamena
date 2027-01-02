# Installare e aggiornare Pergamena su un PC Windows

[English](../en/windows-setup.md) · [MSI per molti PC](windows-msi.md) · [README](../../README.md#italiano)

`Pergamena-<versione>-windows-x64-setup.exe` installa Pergamena e serve anche ad aggiornarla. Scaricalo dalla
[pagina delle versioni](https://github.com/KonjikiNoYami1991/pergamena/releases/latest) e aprilo. Serve Windows 10 a 64 bit
dalla versione 1809, oppure Windows 11.

**Il file non è firmato digitalmente.** La prima volta SmartScreen mostra un avviso: scegli «Ulteriori informazioni», poi
«Esegui comunque». Per controllare il file scaricato, confronta `Get-FileHash <file>` in PowerShell con la riga in
`SHA256SUMS`.

## Solo per me, o per tutto il computer

È la prima domanda del setup.

| | Solo per me | Per tutto il computer |
|---|---|---|
| Diritti di amministratore | non servono | servono |
| Chi può usarla | tu | chiunque abbia un account sul PC |
| Cartella | `%LOCALAPPDATA%\Programs\Pergamena` | `C:\Program Files\Pergamena` |

Poi il setup chiede se elencare Pergamena in «Apri con» e fra le app predefinite, e se mettere un'icona sul desktop. Parla
italiano, inglese, francese, tedesco, spagnolo e portoghese del Brasile, seguendo Windows.

Per usare Pergamena come programma per i PDF: Impostazioni > App > App predefinite > Pergamena. Windows non permette a un setup
di farlo al posto tuo.

## Aggiornare

Scarica il nuovo setup e aprilo. Trova la copia installata, riprende le tue scelte e sostituisce il programma. Le preferenze
non vengono toccate. Pergamena non cerca da sola le versioni nuove.

Per passare da «solo per me» a «per tutto il computer», o viceversa, prima disinstalla. Le preferenze restano.

## Rimuovere

Impostazioni > App > Pergamena. Le tue preferenze restano in `%APPDATA%\Pergamena`, il registro e le lingue OCR scaricate in
`%LOCALAPPDATA%\Pergamena`; se non ti servono più, cancella quelle cartelle.

## Se c'è già un'altra copia

| Sul computer | Che cosa fa il setup |
|---|---|
| una copia fatta da `install.ps1`, installando solo per te | la sostituisce e tiene le preferenze; se Pergamena è aperta, chiede di chiuderla |
| una copia solo per te, installando per tutto il computer | avvisa che ne avresti due |
| una copia per tutto il computer, installando solo per te | chiede conferma |
| l'MSI, installando per tutto il computer | si ferma: aggiorna con un MSI più recente |
| la cartella portatile | la ignora: cancellala se non ti serve più |

Da lì in poi, `install.ps1` non scrive sopra una copia fatta dal setup.

## Installazione silenziosa

```bat
Pergamena-<versione>-windows-x64-setup.exe /CURRENTUSER /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
```

| Opzione | Significato |
|---|---|
| `/CURRENTUSER` | solo per l'utente corrente |
| `/ALLUSERS` | per tutto il computer; lancialo da un prompt di amministratore |
| `/SILENT` | mostra solo l'avanzamento |
| `/VERYSILENT` | non mostra niente |
| `/SUPPRESSMSGBOXES` | risponde da solo ai messaggi, con la scelta prudente |
| `/NORESTART` | non riavvia mai il computer |
| `/TASKS="assoc,desktop"` | `assoc`: «Apri con» e app predefinite; `desktop`: icona sul desktop. `/TASKS=""` per nessuno dei due |
| `/DIR="D:\Programmi miei\Pergamena"` | un'altra cartella, usata solo da Pergamena |
| `/LANG=it` | lingua del setup: `it`, `en`, `fr`, `de`, `es`, `pt` |
| `/LOG="C:\percorso\setup.log"` | scrive un registro |

Un aggiornamento senza `/CURRENTUSER` né `/ALLUSERS` riprende il modo della copia installata. Il codice di uscita `0` vuol dire
fatto; qualsiasi altro, che Pergamena non è stata installata. L'elenco completo è nella
[documentazione di Inno Setup](https://jrsoftware.org/ishelp/topic_setupcmdline.htm) (in inglese).

Per toglierla in silenzio: `unins000.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART` nella cartella di Pergamena.

## Che cosa è stato provato

Su una macchina Windows di GitHub, a ogni modifica degli installatori: installazione silenziosa nei due modi, aggiornamento,
rimozione, sostituzione della copia di `install.ps1`, e il controllo interno del programma dopo ogni installazione.
Su un PC con Windows 11 anche un aggiornamento con Pergamena aperta: il setup la chiude, e non la riapre.

Non provati: gli screen reader nella procedura guidata, e Windows su ARM.
