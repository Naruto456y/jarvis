# Хук Claude Code: перезапускает Джарвиса, если код изменился.
# Stop (конец ответа): есть файлы новее отметки прошлого перезапуска, чем бы их ни правили.
# Ручной вызов: на входе {"tool_input":{"file_path":...}}.
$raw = [Console]::In.ReadToEnd()
try { $p = ($raw | ConvertFrom-Json).tool_input.file_path } catch { $p = "" }
$root = Split-Path $PSScriptRoot -Parent   # папка проекта, переживает переименования
$stamp = "$root\data\.restart_stamp"

if (-not $p) {
    $since = if (Test-Path $stamp) { (Get-Item $stamp).LastWriteTime } else { [datetime]::MinValue }
    $files = @(Get-ChildItem $root -File) + @("alice_skill", "brain", "desktop", "features", "telegram_bot", "voice", "website" |
        ForEach-Object { Get-ChildItem "$root\$_" -Recurse -File -ErrorAction SilentlyContinue })
    $p = $files | Where-Object { $_.Extension -in ".py", ".js", ".css", ".html", ".json" -and $_.LastWriteTime -gt $since } |
        Select-Object -First 1 -ExpandProperty FullName
}
if (-not $p -or -not $p.Replace("/", "\").StartsWith($root, "OrdinalIgnoreCase")) { exit 0 }
if ($p -match "\\(tests|docs|\.claude)\\|\.md$|\.txt$") { exit 0 }

$python = "C:\Users\Yusuf\AppData\Local\Programs\Python\Python313\python.exe"
$keyboardReset = @"
import importlib.util
import sys
sys.path.insert(0, r'$root')
spec = importlib.util.spec_from_file_location('jarvis_keyboard_reset', r'$root\features\keyboard_color.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.reset_color()
"@
try { & $python -c $keyboardReset } catch {}

Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
    Where-Object { $_.CommandLine -match [regex]::Escape("$root\main.py") } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 800
Start-Process "C:\Users\Yusuf\AppData\Local\Programs\Python\Python313\pythonw.exe" `
    -ArgumentList "`"$root\main.py`"" -WorkingDirectory $root
Set-Content $stamp "" -Encoding ascii
exit 0
