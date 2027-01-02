<#
.SYNOPSIS
    Installa Pergamena su Windows dai sorgenti, solo per l'utente corrente e senza diritti di amministratore.
.DESCRIPTION
    Dalla cartella dei sorgenti:
        powershell -ExecutionPolicy Bypass -File .\install.ps1
    Senza cartella (solo se il repository e' pubblico):
        irm https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.ps1 | iex
    Per aggiornare si rilancia. Per togliere tutto: Impostazioni > App, oppure install.ps1 -Uninstall
    Scarica uv (astral.sh), una copia privata di Python e le librerie da PyPI. Tutto finisce in
    %LOCALAPPDATA%\Programs\Pergamena. Codici di uscita: 0 fatto, 1 errore.
    I testi sono senza accenti apposta: Windows PowerShell 5.1 legge i file senza BOM con la codifica locale.
#>
[CmdletBinding()]
param([switch]$Uninstall)

& {
    param([bool]$Remove, [string]$Here)
    Set-StrictMode -Version Latest
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'      # con la barra, Windows PowerShell scarica lentissimo

    $repo = 'https://github.com/KonjikiNoYami1991/pergamena'
    $root = Join-Path $env:LOCALAPPDATA 'Programs\Pergamena'
    $venv = Join-Path $root 'venv'
    $exe = Join-Path $venv 'Scripts\pergamena.exe'
    $icon = Join-Path $root 'pergamena.ico'
    $shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Pergamena.lnk'
    $classes = 'HKCU:\Software\Classes'
    $application = "$classes\Applications\pergamena.exe"
    $appPath = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\App Paths\pergamena.exe'
    $capabilities = 'HKCU:\Software\Pergamena\Capabilities'
    $entry = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Pergamena'

    function Set-Key([string]$Path, [hashtable]$Values) {
        if (-not (Test-Path -LiteralPath $Path)) { New-Item -Path $Path -Force | Out-Null }
        foreach ($name in $Values.Keys) {
            $kind = if ($Values[$name] -is [int]) { 'DWord' } else { 'String' }
            New-ItemProperty -LiteralPath $Path -Name $name -Value $Values[$name] -PropertyType $kind -Force | Out-Null
        }
    }

    function Invoke-Step([string]$Text, [string]$Program, [string[]]$Arguments) {
        Write-Host $Text
        & $Program @Arguments
        if ($LASTEXITCODE -ne 0) { throw "$Text non riuscito (codice $LASTEXITCODE)." }
    }

    function Update-Shell {
        # avvisa Esplora risorse che le associazioni sono cambiate
        $code = '[DllImport("shell32.dll")] public static extern void SHChangeNotify(int e, uint f, IntPtr a, IntPtr b);'
        $shell = Add-Type -MemberDefinition $code -Name Shell -Namespace Pergamena -PassThru
        $shell::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero)
    }

    # la stessa cartella puo' essere del setup .exe: mischiare le due copie le romperebbe entrambe
    if (Test-Path -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\io.github.pergamena_pdf.Pergamena_is1') {
        throw 'Pergamena e'' stata installata con il setup: aggiornala con un setup piu'' recente, o prima toglila da Impostazioni > App.'
    }

    $running = @(Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($root + '\', 'OrdinalIgnoreCase') })
    if ($running.Count) { throw 'Pergamena e'' aperta: chiudila e riprova.' }

    if ($Remove) {
        $known = Get-Item -LiteralPath "$capabilities\FileAssociations" -ErrorAction SilentlyContinue
        $progIds = @('Pergamena.Documento')
        foreach ($ext in @(if ($known) { $known.GetValueNames() })) {
            $progId = $known.GetValue($ext)
            $progIds += $progId
            $key = "$classes\$ext\OpenWithProgids"
            if (Test-Path -LiteralPath $key) { Remove-ItemProperty -LiteralPath $key -Name $progId -ErrorAction SilentlyContinue }
            foreach ($path in $key, "$classes\$ext") {           # le chiavi rimaste vuote
                $left = Get-Item -LiteralPath $path -ErrorAction SilentlyContinue
                if ($left -and $left.ValueCount -eq 0 -and $left.SubKeyCount -eq 0) { Remove-Item -LiteralPath $path }
            }
        }
        if ($known) { $known.Close() }
        $own = @($progIds | Select-Object -Unique | ForEach-Object { "$classes\$_" })
        foreach ($path in $own + $application + $appPath + 'HKCU:\Software\Pergamena' + $entry) {
            if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force }
        }
        Remove-ItemProperty -LiteralPath 'HKCU:\Software\RegisteredApplications' -Name 'Pergamena' -ErrorAction SilentlyContinue
        if (Test-Path -LiteralPath $shortcut) { Remove-Item -LiteralPath $shortcut -Force }
        if (Test-Path -LiteralPath $root) { Remove-Item -LiteralPath $root -Recurse -Force }
        Update-Shell
        Write-Host 'Pergamena rimossa. Le preferenze restano in %APPDATA%\Pergamena.'
        return
    }

    if (-not [Environment]::Is64BitOperatingSystem) { throw 'Serve Windows a 64 bit.' }
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    New-Item -ItemType Directory -Path $root -Force | Out-Null
    $work = Join-Path ([IO.Path]::GetTempPath()) ('pergamena-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $work | Out-Null
    $saved = @{}
    foreach ($name in 'UV_UNMANAGED_INSTALL', 'UV_PYTHON_INSTALL_DIR', 'UV_PYTHON_PREFERENCE') {
        $saved[$name] = [Environment]::GetEnvironmentVariable($name)
    }
    try {
        # sorgenti: quelli accanto allo script, altrimenti l'ultima versione di main
        if ($Here -and (Test-Path -LiteralPath (Join-Path $Here 'pyproject.toml'))) {
            $source = $Here
        } else {
            Write-Host 'Scarico i sorgenti da GitHub...'
            $zip = Join-Path $work 'main.zip'
            try { Invoke-WebRequest -Uri "$repo/archive/refs/heads/main.zip" -OutFile $zip -UseBasicParsing }
            catch { throw "Non riesco a scaricare $repo. Se il repository e' privato, clonalo e lancia install.ps1 da li'." }
            Expand-Archive -LiteralPath $zip -DestinationPath $work
            $source = Join-Path $work 'pergamena-main'
        }

        # uv e Python restano nella cartella di Pergamena: niente PATH, niente conflitti con altri Python
        $uv = Join-Path $root 'uv\uv.exe'
        $env:UV_UNMANAGED_INSTALL = Join-Path $root 'uv'
        $env:UV_PYTHON_INSTALL_DIR = Join-Path $root 'python'
        $env:UV_PYTHON_PREFERENCE = 'only-managed'
        if (-not (Test-Path -LiteralPath $uv)) {
            $powershell = (Get-Process -Id $PID).Path
            Invoke-Step 'Scarico uv...' $powershell @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command',
                "`$ProgressPreference = 'SilentlyContinue'; irm https://astral.sh/uv/install.ps1 | iex")
            if (-not (Test-Path -LiteralPath $uv)) { throw 'uv non e'' stato installato.' }
        }
        # Su Windows per ARM si usa il Python x64, che Windows 11 fa girare da solo: alcune librerie
        # (JPEG, Tesseract) non esistono ancora compilate per ARM.
        $wanted = '3.13'
        if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64' -or $env:PROCESSOR_ARCHITEW6432 -eq 'ARM64') {
            $wanted = 'cpython-3.13-windows-x86_64-none'
        }
        Invoke-Step 'Preparo Python...' $uv @('venv', '--quiet', '--clear', '--python', $wanted, $venv)
        $python = Join-Path $venv 'Scripts\python.exe'
        Invoke-Step 'Installo Pergamena e le librerie (circa 250 MB)...' $uv @('pip', 'install', '--quiet', '--python', $python,
            '--constraints', (Join-Path $source 'packaging\requirements.lock'),
            '--overrides', (Join-Path $source 'packaging\overrides.txt'), $source)
        Invoke-Step 'Controllo che funzioni...' $python @('-P', '-m', 'pergamena', '--selftest')
        Invoke-Step 'Creo l''icona...' $python @((Join-Path $source 'packaging\icona.py'), $icon)

        $link = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcut)
        $link.TargetPath = $exe
        $link.IconLocation = $icon
        $link.Description = 'Leggi, annota, modifica, firma e proteggi i PDF'
        $link.Save()

        # 'Apri con' e App predefinite, gli stessi tipi del setup e dell'MSI; la scelta del programma predefinito
        # resta all'utente
        $kinds = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $source 'packaging\windows\tipi.json') | ConvertFrom-Json
        $language = (Get-UICulture).TwoLetterISOLanguageName
        $command = "`"$exe`" `"%1`""
        $types = @{}; $supported = @{}
        foreach ($kind in $kinds.PSObject.Properties | Where-Object { $_.Name -ne '_' }) {
            $progId = $kind.Name
            $called = $kind.Value.PSObject.Properties[$language]
            $called = if ($called) { $called.Value } else { $kind.Value.en }
            Set-Key "$classes\$progId" @{ '(default)' = $called; FriendlyTypeName = $called }
            Set-Key "$classes\$progId\DefaultIcon" @{ '(default)' = $icon }
            Set-Key "$classes\$progId\Application" @{ ApplicationName = 'Pergamena'; ApplicationIcon = $icon }
            Set-Key "$classes\$progId\shell\open\command" @{ '(default)' = $command }
            foreach ($ext in $kind.Value.types) {
                Set-Key "$classes\$ext\OpenWithProgids" @{ $progId = '' }
                $types[$ext] = $progId
                $supported[$ext] = ''
            }
        }
        Set-Key $application @{ FriendlyAppName = 'Pergamena' }
        Set-Key "$application\DefaultIcon" @{ '(default)' = $icon }
        Set-Key "$application\shell\open\command" @{ '(default)' = $command }
        Set-Key "$application\SupportedTypes" $supported
        Set-Key $appPath @{ '(default)' = $exe }
        Set-Key $capabilities @{ ApplicationName = 'Pergamena'; ApplicationDescription = 'PDF reader and editor'; ApplicationIcon = $icon }
        Set-Key "$capabilities\FileAssociations" $types
        Set-Key 'HKCU:\Software\RegisteredApplications' @{ Pergamena = 'Software\Pergamena\Capabilities' }

        $copy = Join-Path $root 'install.ps1'
        Copy-Item -LiteralPath (Join-Path $source 'install.ps1') -Destination $copy -Force
        $version = (& $python -P -c 'import pergamena; print(pergamena.__version__)') | Select-Object -Last 1
        Set-Key $entry @{
            DisplayName = 'Pergamena'; DisplayVersion = "$version"; DisplayIcon = $icon; Publisher = 'Pergamena'
            InstallLocation = $root; URLInfoAbout = $repo; NoModify = 1; NoRepair = 1
            UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$copy`" -Uninstall"
        }
        Update-Shell
    } finally {
        foreach ($name in $saved.Keys) { [Environment]::SetEnvironmentVariable($name, $saved[$name]) }
        Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
    }
    Write-Host ''
    Write-Host "Fatto: Pergamena $version e' nel menu Start."
} $Uninstall.IsPresent $PSScriptRoot
