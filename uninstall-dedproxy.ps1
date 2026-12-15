# Удаление DedProxy (запускать с правами администратора)
Get-Process | Where-Object { $_.Path -like 'C:\Program Files\DedProxy\*' } | Stop-Process -Force -ErrorAction SilentlyContinue
Stop-Service DedProxyManager -Force -ErrorAction SilentlyContinue
sc.exe delete DedProxyManager | Out-Null
Start-Sleep 2
Get-Process | Where-Object { $_.Path -like 'C:\Program Files\DedProxy\*' } | Stop-Process -Force -ErrorAction SilentlyContinue
Remove-Item 'C:\Program Files\DedProxy' -Recurse -Force -ErrorAction SilentlyContinue
Remove-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'DedProxy' -ErrorAction SilentlyContinue
Remove-ItemProperty 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'DedProxy' -ErrorAction SilentlyContinue
Get-ChildItem "$env:APPDATA\Microsoft\Windows\Start Menu\Programs","$env:ProgramData\Microsoft\Windows\Start Menu\Programs" -Recurse -Filter '*DedProxy*' -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Get-ChildItem "$env:USERPROFILE\Desktop","$env:PUBLIC\Desktop" -Filter '*DedProxy*' -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
$left = Test-Path 'C:\Program Files\DedProxy'
$svc = [bool](Get-Service DedProxyManager -ErrorAction SilentlyContinue)
"DedProxy folder left: $left; service left: $svc" | Out-File "$env:TEMP\dedproxy-uninstall.log" -Encoding utf8
