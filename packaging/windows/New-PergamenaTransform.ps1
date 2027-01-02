<#
.SYNOPSIS
    Creates a transform (.mst) that carries the installation options of the Pergamena MSI.
    Crea una trasformazione (.mst) con le opzioni di installazione dell'MSI di Pergamena.
.DESCRIPTION
    Group Policy cannot pass properties to an MSI: a transform is the way to do it. Nothing gets installed and the
    MSI is not modified. The transform also fits later versions of Pergamena.
.EXAMPLE
    .\New-PergamenaTransform.ps1 -Msi .\Pergamena-0.16.0-windows-x64.msi -Mst .\pergamena.mst `
        -Property @{ DESKTOPSHORTCUT = '1'; APPLANGUAGE = 'it' }
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Msi,
    [Parameter(Mandatory)][string]$Mst,
    [Parameter(Mandatory)][hashtable]$Property
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$known = 'INSTALLFOLDER', 'DESKTOPSHORTCUT', 'STARTMENUSHORTCUT', 'FILEASSOC', 'APPLANGUAGE', 'VERIFYONLINE'
foreach ($name in $Property.Keys) {
    if ($name -cnotin $known) { throw "Unknown property: $name. Use: $($known -join ', ')" }
    if ("$($Property[$name])" -match "['``\[\]]") { throw "Character not allowed in $name" }
}
$source = (Resolve-Path -LiteralPath $Msi).ProviderPath
$target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Mst)
if (Test-Path -LiteralPath $target) { throw "Already there: $target" }
$copy = Join-Path ([IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString('N') + '.msi')

function Invoke-Com($On, [string]$Name, [object[]]$With) {
    [void]$On.GetType().InvokeMember($Name, 'InvokeMethod', $null, $On, $With)
}
function Open-Database([string]$Path, [int]$Mode) {
    $installer.GetType().InvokeMember('OpenDatabase', 'InvokeMethod', $null, $installer, @($Path, $Mode))
}

$installer = New-Object -ComObject WindowsInstaller.Installer
$old = $new = $view = $null
try {
    Copy-Item -LiteralPath $source -Destination $copy
    (Get-Item -LiteralPath $copy).IsReadOnly = $false
    $old = Open-Database $source 0
    $new = Open-Database $copy 1
    foreach ($name in $Property.Keys) {
        $sql = "INSERT INTO ``Property`` (``Property``, ``Value``) VALUES ('$name', '$($Property[$name])')"
        $view = $new.GetType().InvokeMember('OpenView', 'InvokeMethod', $null, $new, @($sql))
        Invoke-Com $view 'Execute' @()
        Invoke-Com $view 'Close' @()
    }
    Invoke-Com $new 'Commit' @()
    Invoke-Com $new 'GenerateTransform' @($old, $target)
    # 2048: the transform is accepted by every version with the same UpgradeCode
    Invoke-Com $new 'CreateTransformSummaryInfo' @($old, $target, 0, 2048)
} finally {
    foreach ($item in $view, $new, $old, $installer) {
        if ($item) { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($item) }
    }
    [GC]::Collect(); [GC]::WaitForPendingFinalizers()
    Remove-Item -LiteralPath $copy -Force -ErrorAction SilentlyContinue
}
Get-Item -LiteralPath $target
