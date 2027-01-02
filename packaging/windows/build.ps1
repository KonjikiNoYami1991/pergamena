<#
.SYNOPSIS
    Crea il setup .exe e il pacchetto .msi dalla cartella fatta da PyInstaller (packaging/macos.spec).
.DESCRIPTION
    pwsh packaging/windows/build.ps1 -App dist\pergamena -Icon dist\pergamena.ico -Out dist
    Servono Python con PySide6, .NET SDK (per WiX) e la rete: WiX 5.0.2 (MS-RL) arriva da nuget.org, Inno Setup 7.1.1 dalla sua pagina
    su GitHub, con impronta controllata. -Version e -Fast servono alle prove.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$App, [Parameter(Mandatory)][string]$Icon, [Parameter(Mandatory)][string]$Out,
    [string]$Version, [switch]$Fast
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$App = (Resolve-Path $App).Path
$Icon = (Resolve-Path $Icon).Path
New-Item -ItemType Directory -Force $Out | Out-Null
$Out = (Resolve-Path $Out).Path
if (-not $Version) {
    $text = Get-Content -Raw -Encoding utf8 (Join-Path $root 'pergamena\__init__.py')
    $Version = [regex]::Match($text, '__version__ = "([^"]+)"').Groups[1].Value
}
$tools = Join-Path ([IO.Path]::GetTempPath()) 'pergamena-attrezzi'
New-Item -ItemType Directory -Force $tools | Out-Null

function Invoke-Tool([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE) { throw "$Program ha risposto $LASTEXITCODE" }
}

$iscc = Join-Path $tools 'inno\ISCC.exe'
if (-not (Test-Path $iscc)) {
    $setup = Join-Path $tools 'innosetup.exe'
    Invoke-WebRequest 'https://github.com/jrsoftware/issrc/releases/download/is-7_1_1/innosetup-7.1.1-x64.exe' -OutFile $setup
    if ((Get-FileHash $setup).Hash -ne '8A5A6711C3766A6E5FB74F280BA0E3551E719CE94538D901FDBD1F8F9920B3F0') {
        throw 'Inno Setup: impronta diversa da quella attesa'
    }
    $done = Start-Process $setup -Wait -PassThru -ArgumentList '/PORTABLE=1', '/CURRENTUSER', '/VERYSILENT',
        '/SUPPRESSMSGBOXES', '/NORESTART', "/DIR=`"$(Join-Path $tools 'inno')`""
    if ($done.ExitCode) { throw "Inno Setup ha risposto $($done.ExitCode)" }
}
$wix = Join-Path $tools 'wix.exe'
if (-not (Test-Path $wix)) { Invoke-Tool dotnet @('tool', 'install', 'wix', '--version', '5.0.2', '--tool-path', $tools) }

# i tipi di file, uguali per setup, MSI e install.ps1
Invoke-Tool python @((Join-Path $PSScriptRoot 'tipi.py'), $tools)
Invoke-Tool python @((Join-Path $PSScriptRoot 'immagini.py'), $tools)
$iss = @('/Qp', "/DPictures=$tools", "/DTypes=$tools\tipi.iss", "/DAppVersion=$Version", "/DApp=$App", "/DIcon=$Icon", "/DOut=$Out")
if ($Fast) { $iss += '/DCompression=lzma2/fast' }
Invoke-Tool $iscc ($iss + (Join-Path $PSScriptRoot 'pergamena.iss'))

$msi = Join-Path $Out "Pergamena-$Version-windows-x64.msi"
Invoke-Tool $wix @('build', (Join-Path $PSScriptRoot 'pergamena.wxs'), (Join-Path $tools 'tipi.wxs'), '-arch', 'x64', '-pdbtype', 'none', '-o', $msi,
    '-d', "Version=$Version", '-d', "App=$App", '-d', "Icon=$Icon", '-d', "Root=$root",
    '-d', "Compression=$(if ($Fast) { 'low' } else { 'high' })")
Get-ChildItem $Out -File | Where-Object Name -like "Pergamena-$Version-*" | Select-Object Name, Length | Format-Table
