param($Setup)
$user="$env:LOCALAPPDATA\Programs\Pergamena"
function Dump($t){ "--- $t"; reg query HKCU\Software\Pergamena /s 2>&1 | Select-Object -First 12; reg query HKCU\Software\Classes\Pergamena.Documento /s 2>&1 | Select-Object -First 4 }
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 | Select-Object -Last 1
Dump 'dopo install.ps1'
$p=Start-Process $Setup '/CURRENTUSER','/VERYSILENT','/SUPPRESSMSGBOXES',"/LOG=$PWD\foto\caso-setup.log" -Wait -PassThru; "setup $($p.ExitCode)"
Dump 'dopo il setup'
$p=Start-Process "$user\unins000.exe" '/VERYSILENT','/SUPPRESSMSGBOXES',"/LOG=$PWD\foto\caso-unins.log" -Wait -PassThru; "unins $($p.ExitCode)"
Start-Sleep 5
Dump 'dopo la rimozione'
