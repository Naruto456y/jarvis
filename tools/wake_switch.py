"""Переключить слово, на которое откликается ассистент, и перезапустить его.

    python tools/wake_switch.py both      # оба имени (по умолчанию)
    python tools/wake_switch.py kesha     # только «Кеша»
    python tools/wake_switch.py jarvis    # только «Джарвис»
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

if len(sys.argv) < 2 or sys.argv[1] not in ("both", "kesha", "jarvis"):
    sys.exit(__doc__)
(ROOT / "data" / "wake_profile").write_text(sys.argv[1], encoding="utf-8")
if "--no-restart" not in sys.argv:
    hook = json.dumps({"tool_input": {"file_path": str(ROOT / "config.py")}})
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    str(ROOT / "tools" / "restart_kesha.ps1")], input=hook.encode("utf-8"), check=True)
print("Отклик:", sys.argv[1])
