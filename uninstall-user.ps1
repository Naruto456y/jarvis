# Удаление программ уровня пользователя (без админа)
$ErrorActionPreference = 'Continue'

Write-Output '== hnLauncher'
$hn = "$env:LOCALAPPDATA\Programs\hnLauncher"
if (Test-Path "$hn\unins000.exe") {
    Start-Process "$hn\unins000.exe" -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -Wait
}
Start-Sleep 2
if (Test-Path $hn) { Remove-Item $hn -Recurse -Force -ErrorAction SilentlyContinue }
Remove-Item "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\hnLauncher.lnk" -Force -ErrorAction SilentlyContinue
Write-Output ("hnLauncher folder left: " + (Test-Path $hn))

Write-Output '== Jarvis HUD'
$jv = "$env:LOCALAPPDATA\JarvisVoice"
Get-Process | Where-Object { $_.Path -like "$jv\*" } | Stop-Process -Force -ErrorAction SilentlyContinue
if (Test-Path "$jv\Update.exe") {
    Start-Process "$jv\Update.exe" -ArgumentList '--uninstall','--silent' -Wait
}
Start-Sleep 3
if (Test-Path $jv) { Remove-Item $jv -Recurse -Force -ErrorAction SilentlyContinue }
Remove-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'ClaudeWakeWord' -ErrorAction SilentlyContinue
Write-Output ("JarvisVoice folder left: " + (Test-Path $jv))

Write-Output '== Aqua Voice dead Run entry'
Remove-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'com.squirrel.aqua-voice.AquaVoice' -ErrorAction SilentlyContinue

Write-Output '== Run entries now'
(Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run').PSObject.Properties | Where-Object { $_.Name -notlike 'PS*' } | ForEach-Object { $_.Name }
Write-Output '== DONE'
