<#
.SYNOPSIS
    Prova su un Windows vero (da amministratore) l'MSI e il setup: installa, aggiorna, toglie, e controlla che cosa resta.
.DESCRIPTION
    -Dist contiene i pacchetti della versione corrente e quelli finti della 99.0.0, fatti con build.ps1.
    Pensata per le macchine di GitHub: toglie ogni copia di Pergamena che trova. Non usarla su un PC con la tua.
#>
[CmdletBinding()]
param([Parameter(Mandatory)][string]$Dist, [switch]$SkipScriptCopy)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Dist = (Resolve-Path $Dist).Path
$logs = Join-Path $Dist 'log'
New-Item -ItemType Directory -Force $logs | Out-Null
$text = Get-Content -Raw -Encoding utf8 (Join-Path $root 'pergamena\__init__.py')
$now = [regex]::Match($text, '__version__ = "([^"]+)"').Groups[1].Value
$next = '99.0.0'
$machine = Join-Path $env:ProgramFiles 'Pergamena'
$user = Join-Path $env:LOCALAPPDATA 'Programs\Pergamena'
$uninstall = 'Software\Microsoft\Windows\CurrentVersion\Uninstall'
$inno = 'io.github.pergamena_pdf.Pergamena_is1'
$script:step = 0

function Assert([bool]$Ok, [string]$What) {
    if (-not $Ok) { throw "NO: $What" }
    Write-Host "  ok: $What"
}
function Title([string]$Text) { Write-Host "`n== $Text" }
function Msi([string[]]$Arguments, [int[]]$Expected = 0) {
    $script:step++
    $log = Join-Path $logs "$($script:step)-msi.log"
    $done = Start-Process msiexec -Wait -PassThru -ArgumentList ($Arguments + '/qn', '/norestart', '/l*v', "`"$log`"")
    Assert ($done.ExitCode -in $Expected) "msiexec $($Arguments -join ' ') -> $($done.ExitCode)"
}
function Setup([string]$Version, [string[]]$Arguments, [bool]$Works = $true) {
    $script:step++
    $log = Join-Path $logs "$($script:step)-setup.log"
    $done = Start-Process (Join-Path $Dist "Pergamena-$Version-windows-x64-setup.exe") -Wait -PassThru -ArgumentList (
        $Arguments + '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=`"$log`"")
    Assert (($done.ExitCode -eq 0) -eq $Works) "setup $Version $($Arguments -join ' ') -> $($done.ExitCode)"
}
function Package([string]$Version) { '"{0}"' -f (Join-Path $Dist "Pergamena-$Version-windows-x64.msi") }
function Value([string]$Key, [string]$Name) {
    $item = Get-Item -LiteralPath "Registry::$Key" -ErrorAction SilentlyContinue
    if ($item) { $item.GetValue($Name); $item.Close() }       # una chiave tenuta aperta non si lascia cancellare
}
function Selftest([string]$Folder) {
    $out = Join-Path $logs 'selftest.txt'
    $done = Start-Process (Join-Path $Folder 'pergamena.exe') '--selftest' -Wait -PassThru -RedirectStandardOutput $out
    $said = Get-Content -Raw -Encoding utf8 $out
    Assert ($done.ExitCode -eq 0) "selftest: $said"
    $said
}
function Installed([string]$Hive) {      # versioni elencate in Impostazioni > App
    @(Get-ChildItem "Registry::$Hive\$uninstall" -ErrorAction SilentlyContinue |
        Where-Object { $_.GetValue('DisplayName') -eq 'Pergamena' } | ForEach-Object { $_.GetValue('DisplayVersion'); $_.Close() })
}
$kinds = Get-Content -Raw -Encoding utf8 (Join-Path $PSScriptRoot 'tipi.json') | ConvertFrom-Json -AsHashtable
$kinds.Remove('_')
function Registered([string]$Hive, [string]$Exe) {      # ogni tipo di file: Apri con, app predefinite, icona, comando
    $wrong = foreach ($prog in $kinds.Keys) {
        $class = "$Hive\Software\Classes\$prog"
        if ((Value "$class\shell\open\command" '') -ne "`"$Exe`" `"%1`"") { "$prog comando" }
        if (-not (Value $class '') -or -not (Value "$class\DefaultIcon" '')) { "$prog nome o icona" }
        foreach ($ext in $kinds[$prog].types) {
            if ($null -eq (Value "$Hive\Software\Classes\$ext\OpenWithProgids" $prog)) { "$ext Apri con" }
            if ((Value "$Hive\Software\Pergamena\Capabilities\FileAssociations" $ext) -ne $prog) { "$ext app predefinite" }
            if ($null -eq (Value "$Hive\Software\Classes\Applications\pergamena.exe\SupportedTypes" $ext)) { "$ext tipi" }
        }
    }
    if ((Value "$Hive\Software\Microsoft\Windows\CurrentVersion\App Paths\pergamena.exe" '') -ne $Exe) { $wrong = @($wrong) + 'App Paths' }
    Assert (-not $wrong) "registrata per tutti i tipi di file ($Hive) $wrong"
}
function Clean([string]$Hive, [string]$Folder) {
    for ($i = 0; $i -lt 10 -and (Test-Path $Folder); $i++) { Start-Sleep 1 }
    $rest = @(Get-ChildItem $Folder -Recurse -Force -ErrorAction SilentlyContinue | Select-Object -First 5 -ExpandProperty FullName)
    Assert (-not (Test-Path $Folder)) "tolta la cartella $Folder $rest"
    Assert (@(Installed $Hive).Count -eq 0) "niente in App ($Hive)"
    $keys = @('Software\Pergamena', 'Software\Classes\Applications\pergamena.exe',
        'Software\Microsoft\Windows\CurrentVersion\App Paths\pergamena.exe') + @($kinds.Keys | ForEach-Object { "Software\Classes\$_" })
    foreach ($key in $keys) {
        Assert (-not (Test-Path "Registry::$Hive\$key")) "tolta $Hive\$key"
    }
    $left = foreach ($prog in $kinds.Keys) { foreach ($ext in $kinds[$prog].types) {
        if ($null -ne (Value "$Hive\Software\Classes\$ext\OpenWithProgids" $prog)) { $ext }
    } }
    Assert (-not $left) "tolta da Apri con $left"
    Assert ($null -eq (Value "$Hive\Software\RegisteredApplications" 'Pergamena')) 'tolta dalle app predefinite'
}
function Remove-Setup([string]$Folder) {
    [GC]::Collect(); [GC]::WaitForPendingFinalizers()
    $done = Start-Process (Join-Path $Folder 'unins000.exe') '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait -PassThru
    Assert ($done.ExitCode -eq 0) "disinstallatore di $Folder"
    for ($i = 0; $i -lt 20 -and (Test-Path $Folder); $i++) { Start-Sleep -Milliseconds 500 }
}
$startAll = Join-Path ([Environment]::GetFolderPath('CommonPrograms')) 'Pergamena.lnk'
$startMine = Join-Path ([Environment]::GetFolderPath('Programs')) 'Pergamena.lnk'
$deskAll = Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) 'Pergamena.lnk'

Title 'MSI senza parametri'
Msi '/i', (Package $now)
Assert ((Installed 'HKEY_LOCAL_MACHINE') -contains $now) 'in App'
Assert ((Get-Item "$machine\pergamena.exe").VersionInfo.FileDescription -eq 'Pergamena') 'nome del programma'
Assert (Test-Path $startAll) 'nel menu Start'
Assert (-not (Test-Path $deskAll)) 'non sul desktop'
Registered 'HKEY_LOCAL_MACHINE' "$machine\pergamena.exe"
Selftest $machine | Out-Null
Setup $now @('/ALLUSERS') $false
Setup $now @('/CURRENTUSER') $false
Msi '/x', (Package $now)
Clean 'HKEY_LOCAL_MACHINE' $machine
Assert (-not (Test-Path $startAll)) 'tolta dal menu Start'

Title 'MSI con una trasformazione, come in un criterio di gruppo'
$mst = Join-Path $Dist 'prova.mst'
Remove-Item $mst -ErrorAction SilentlyContinue
# Windows PowerShell 5.1, quello che c'è in ogni Windows
$make = "& '$PSScriptRoot\New-PergamenaTransform.ps1' -Msi $((Package $now).Replace('"', "'")) -Mst '$mst' " +
    "-Property @{ DESKTOPSHORTCUT = '1'; STARTMENUSHORTCUT = '0'; FILEASSOC = '0'; APPLANGUAGE = 'de'; VERIFYONLINE = '0'; INSTALLFOLDER = 'C:\Programmi prova\Pergamena' }"
powershell -NoProfile -ExecutionPolicy Bypass -Command $make
Assert (Test-Path $mst) 'creata la trasformazione'
$other = 'C:\Programmi prova\Pergamena'
function Options {
    Assert (Test-Path "$other\pergamena.exe") 'cartella scelta'
    Assert (Test-Path $deskAll) 'sul desktop'
    Assert (-not (Test-Path $startAll)) 'non nel menu Start'
    Assert (-not (Test-Path 'HKLM:\Software\Classes\Pergamena.Documento')) 'non in Apri con'
    Assert ((Value 'HKEY_LOCAL_MACHINE\Software\Pergamena\Defaults' 'verify_online') -eq '0') 'verifica in rete spenta'
    Assert ((Selftest $other) -match 'lingua: de ') 'lingua decisa dall''amministratore'
}
Msi '/i', (Package $now), "TRANSFORMS=`"$mst`""
Options
Title 'Aggiornamento MSI: le opzioni restano'
Msi '/i', (Package $next)
Assert ((@(Installed 'HKEY_LOCAL_MACHINE') -join ' ') -eq $next) 'una sola voce in App, la nuova'
Options
Title 'La versione vecchia non passa sopra la nuova'
Msi @('/i', (Package $now)) 1603
Msi '/x', (Package $next)
Clean 'HKEY_LOCAL_MACHINE' $other
Assert (-not (Test-Path $deskAll)) 'tolta dal desktop'
Title 'La stessa trasformazione con una versione più nuova'
Msi '/i', (Package $next), "TRANSFORMS=`"$mst`""
Options
Msi '/x', (Package $next)
Clean 'HKEY_LOCAL_MACHINE' $other

Title 'Come fa un criterio di gruppo: percorso di rete, account SYSTEM, pacchetto prima annunciato e poi installato'
# Un dominio vero qui non c'è. Questi sono i passi che l'estensione «Installazione software» chiede a Windows Installer.
New-SmbShare -Name PergamenaProva -Path $Dist -ReadAccess 'Everyone' | Out-Null
try {
    $share = "\\$env:COMPUTERNAME\PergamenaProva"
    function AsSystem([string]$Arguments) {
        $script:step++
        $log = Join-Path $logs "$($script:step)-system.log"
        $task = @{
            TaskName = 'PergamenaProva'
            Action = New-ScheduledTaskAction -Execute 'msiexec.exe' -Argument "$Arguments /qn /norestart /l*v `"$log`""
            Principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -RunLevel Highest
        }
        Register-ScheduledTask @task -Force | Out-Null
        Start-ScheduledTask -TaskName PergamenaProva
        do { Start-Sleep 1; $state = (Get-ScheduledTask -TaskName PergamenaProva).State } while ($state -eq 'Running')
        $code = (Get-ScheduledTaskInfo -TaskName PergamenaProva).LastTaskResult
        Unregister-ScheduledTask -TaskName PergamenaProva -Confirm:$false
        Assert ($code -eq 0) "SYSTEM: msiexec $Arguments -> $code"
    }
    function Code([string]$Version) {
        $com = New-Object -ComObject WindowsInstaller.Installer
        $db = $com.OpenDatabase((Package $Version).Trim('"'), 0)
        $view = $db.OpenView("SELECT ``Value`` FROM ``Property`` WHERE ``Property`` = 'ProductCode'")
        $view.Execute()
        $view.Fetch().StringData(1)
        $view.Close()
    }
    foreach ($version in $now, $next) {
        AsSystem "/jm `"$share\Pergamena-$version-windows-x64.msi`" /t `"$share\prova.mst`""
        AsSystem "/i $(Code $version)"
        Assert ((@(Installed 'HKEY_LOCAL_MACHINE') -join ' ') -eq $version) "installata la $version"
        Options
    }
    AsSystem "/x $(Code $next)"
    Clean 'HKEY_LOCAL_MACHINE' $other

    Title 'SYSTEM, silenzioso, tutti i parametri sulla riga di comando'
    AsSystem ("/i `"$share\Pergamena-$now-windows-x64.msi`" INSTALLFOLDER=`"$other`" DESKTOPSHORTCUT=1 " +
        'STARTMENUSHORTCUT=0 FILEASSOC=0 APPLANGUAGE=de VERIFYONLINE=0')
    Options
    Title 'Aggiornamento con parametri nuovi: cambiano quelli scritti, resta la cartella'
    AsSystem ("/i `"$share\Pergamena-$next-windows-x64.msi`" DESKTOPSHORTCUT=0 STARTMENUSHORTCUT=1 FILEASSOC=1 " +
        'APPLANGUAGE=fr VERIFYONLINE=1')
    Assert (Test-Path "$other\pergamena.exe") 'cartella rimasta'
    Assert (-not (Test-Path $deskAll)) 'non più sul desktop'
    Assert (Test-Path $startAll) 'nel menu Start'
    Registered 'HKEY_LOCAL_MACHINE' "$other\pergamena.exe"
    Assert ((Value 'HKEY_LOCAL_MACHINE\Software\Pergamena\Defaults' 'verify_online') -eq '1') 'verifica in rete accesa'
    Assert ((Selftest $other) -match 'lingua: fr ') 'lingua cambiata'
    AsSystem "/x $(Code $next)"
    Clean 'HKEY_LOCAL_MACHINE' $other
} finally {
    Remove-SmbShare -Name PergamenaProva -Force
}

Title 'Setup per il solo utente, aggiornamento, rimozione'
Setup $now @('/CURRENTUSER')
Assert ((Installed 'HKEY_CURRENT_USER') -contains $now) 'in App'
Assert (Test-Path $startMine) 'nel menu Start'
Assert (-not (Test-Path $machine)) 'niente in Programmi'
Registered 'HKEY_CURRENT_USER' "$user\pergamena.exe"
Selftest $user | Out-Null
'vecchia' | Set-Content (Join-Path $user '_internal\libreria-vecchia.txt')
Setup $next @()                                    # senza /CURRENTUSER: riprende la scelta di prima
Assert ((@(Installed 'HKEY_CURRENT_USER') -join ' ') -eq $next) 'aggiornata nello stesso posto'
Assert (-not (Test-Path (Join-Path $user '_internal\libreria-vecchia.txt'))) 'tolti i file della versione vecchia'
powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'install.ps1')
Assert ($LASTEXITCODE -ne 0) 'install.ps1 si ferma davanti alla copia del setup'
$opened = Start-Process (Join-Path $user 'pergamena.exe') -PassThru
Start-Sleep 8
Assert (-not $opened.HasExited) 'Pergamena si apre'
$done = Start-Process (Join-Path $user 'unins000.exe') '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait -PassThru
Assert ($done.ExitCode -ne 0 -and (Installed 'HKEY_CURRENT_USER')) "con Pergamena aperta il disinstallatore rinuncia ($($done.ExitCode))"
$opened | Stop-Process -Force
Start-Sleep 2
Remove-Setup $user
Clean 'HKEY_CURRENT_USER' $user

Title 'Setup per tutto il computer, aggiornamento, poi MSI che lo sostituisce'
Setup $now @('/ALLUSERS', '/TASKS=assoc,desktop')
Assert (Test-Path $deskAll) 'sul desktop'
Registered 'HKEY_LOCAL_MACHINE' "$machine\pergamena.exe"
Setup $next @('/ALLUSERS')
Assert (Test-Path $deskAll) 'scelte ricordate'
Setup $now @('/ALLUSERS')                          # il setup accetta anche il ritorno a una versione precedente
Selftest $machine | Out-Null
Msi '/i', (Package $now)
Assert ($null -eq (Value "HKEY_LOCAL_MACHINE\$uninstall\$inno" 'DisplayName')) 'tolta la copia del setup'
Assert (@(Installed 'HKEY_LOCAL_MACHINE').Count -eq 1) 'una sola voce in App'
Selftest $machine | Out-Null
Msi '/x', (Package $now)
Clean 'HKEY_LOCAL_MACHINE' $machine

if (-not $SkipScriptCopy) {
    Title 'Il setup prende il posto della copia di install.ps1'
    powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'install.ps1')
    Assert (Test-Path (Join-Path $user 'venv')) 'copia di install.ps1'
    Registered 'HKEY_CURRENT_USER' (Join-Path $user 'venv\Scripts\pergamena.exe')
    powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $user 'install.ps1') -Uninstall
    Clean 'HKEY_CURRENT_USER' $user
    powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'install.ps1')
    $opened = Start-Process (Join-Path $user 'venv\Scripts\pergamena.exe') -PassThru
    Start-Sleep 8
    Setup $now @('/CURRENTUSER') $false
    Assert (Test-Path (Join-Path $user 'venv\Scripts\pergamena.exe')) 'aperta: non toccata'
    Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($user + '\', 'OrdinalIgnoreCase') } | Stop-Process -Force
    Start-Sleep 2
    Setup $now @('/CURRENTUSER')
    Assert (-not (Test-Path (Join-Path $user 'venv'))) 'tolta la copia di install.ps1'
    Registered 'HKEY_CURRENT_USER' "$user\pergamena.exe"
    Assert (@(Installed 'HKEY_CURRENT_USER').Count -eq 1) 'una sola voce in App'
    Selftest $user | Out-Null
    Remove-Setup $user
    Clean 'HKEY_CURRENT_USER' $user
}
Write-Host "`nTutto in ordine."
