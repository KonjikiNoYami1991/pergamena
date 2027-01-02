param([string]$Setup, [string]$Out)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing, UIAutomationClient, UIAutomationTypes
New-Item -ItemType Directory -Force $Out | Out-Null
function Shot($n){ $b=[Windows.Forms.Screen]::PrimaryScreen.Bounds; $i=New-Object Drawing.Bitmap $b.Width,$b.Height; $g=[Drawing.Graphics]::FromImage($i); $g.CopyFromScreen(0,0,0,0,$i.Size); $i.Save("$Out\$n.png"); $g.Dispose(); $i.Dispose() }
function Names($n){ # testo e nome accessibile dei controlli
  $root=[Windows.Automation.AutomationElement]::RootElement
  $wins=$root.FindAll('Children',[Windows.Automation.Condition]::TrueCondition) | Where-Object { $_.Current.Name -match 'Pergamena|Setup|Install' }
  foreach($w in $wins){ "[$n] WIN $($w.Current.Name)"; $w.FindAll('Descendants',[Windows.Automation.Condition]::TrueCondition) | ForEach-Object { "   $($_.Current.ControlType.ProgrammaticName) | $($_.Current.Name) | focus=$($_.Current.HasKeyboardFocus)" } } }
foreach($l in 'it','de','fr','es','pt','en'){
  # niente /CURRENTUSER: la prima domanda si vede solo nella lingua di Windows
  $p=Start-Process $Setup "/CURRENTUSER","/LANG=$l" -PassThru; Start-Sleep 6
  for($s=1;$s -le 4;$s++){ Shot "$l-$s"; if($l -eq 'it'){ Names "$l-$s" | Out-File "$Out\nomi.txt" -Append }
    if($s -lt 4){ [Windows.Forms.SendKeys]::SendWait('{ENTER}'); Start-Sleep $(2) } }
  Get-Process | Where-Object { $_.Name -match 'setup|^is-|pergamena' } | Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep 2
  $u="$env:LOCALAPPDATA\Programs\Pergamena\unins000.exe"; if(Test-Path $u){ Start-Process $u '/VERYSILENT','/SUPPRESSMSGBOXES' -Wait; Start-Sleep 2 }
}
$p=Start-Process $Setup -PassThru; Start-Sleep 6; Shot 'modo'; Names 'modo' | Out-File "$Out\nomi.txt" -Append
Get-Process | Where-Object { $_.Name -match 'setup|^is-' } | Stop-Process -Force -ErrorAction SilentlyContinue
