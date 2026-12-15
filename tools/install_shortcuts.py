"""
Ярлыки «Джарвис» → Jarvis.exe с логотипом и тем же AppUserModelID, что ставит main.py:
  • Пуск      — отсюда «Закрепить на панели задач» (окно и значок сольются в одну кнопку);
  • Рабочий стол;
  • Автозагрузка — Jarvis.exe --minimized (окно стартует свёрнутым).

    python tools/install_shortcuts.py            # создать / обновить
    python tools/install_shortcuts.py --remove   # убрать (и из автозагрузки)

Заодно чинит ярлыки, закреплённые на панели задач (fix_pinned): старый «Кеша.lnk» с другим
AppUserModelID рисовал второй значок. Файл переписывается на месте, закрепление остаётся.
"""

import os
import re
import sys
from pathlib import Path

import pythoncom
from win32com.propsys import propsys, pscon
from win32com.shell import shell, shellcon

ROOT = Path(__file__).resolve().parent.parent
EXE = ROOT / "Jarvis.exe"
sys.path.insert(0, str(ROOT))
from config import PERSONA
ICON = ROOT / "Media" / PERSONA["ico"]
NAME = "Джарвис.lnk"
PINNED = Path(os.environ.get("APPDATA", ".")) / "Microsoft" / "Internet Explorer" / "Quick Launch" / "User Pinned" / "TaskBar"
APP_ID = re.search(r'APP_ID = "([^"]+)"', (ROOT / "main.py").read_text(encoding="utf-8")).group(1)


def folders() -> dict:
    get = lambda csidl: Path(shell.SHGetFolderPath(0, csidl, 0, 0))   # учитывает перенос в OneDrive
    return {
        "Пуск": get(shellcon.CSIDL_PROGRAMS),
        "Рабочий стол": get(shellcon.CSIDL_DESKTOPDIRECTORY),
        "Автозагрузка": get(shellcon.CSIDL_STARTUP),
    }


def make(path: Path, args: str = "", exe: Path = EXE, app_id: str = APP_ID):
    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None,
                                      pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
    link.SetPath(str(exe))
    link.SetArguments(args)
    link.SetWorkingDirectory(str(exe.parent))
    link.SetIconLocation(str(ICON), 0)
    link.SetDescription(f"Голосовой помощник {PERSONA['name']}")
    store = link.QueryInterface(propsys.IID_IPropertyStore)
    store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(app_id))
    store.Commit()
    link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), 0)


def read(path: Path):
    """-> (цель, аргументы, AppUserModelID или None) ярлыка."""
    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None,
                                      pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink)
    link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path), 0)
    store = link.QueryInterface(propsys.IID_IPropertyStore)
    return link.GetPath(shell.SLGP_RAWPATH)[0], link.GetArguments(), store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue() or None


def is_ours(target: str, args: str, root: Path = ROOT) -> bool:
    """Ярлык ведёт на Kesha.exe / Jarvis.exe проекта или на его main.py."""
    t = Path(target)
    return (t.parent == root and t.name.lower() in ("kesha.exe", "jarvis.exe")) or \
        str(root / "main.py").lower() in (args or "").lower()


def fix_pinned(folder: Path = PINNED, exe: Path = EXE, app_id: str = APP_ID, root: Path = ROOT) -> list:
    """Переписать закреплённые ярлыки проекта: цель exe, AppUserModelID app_id. -> список исправленных."""
    if not exe.exists() or not Path(folder).is_dir():
        return []
    fixed = []
    pythoncom.CoInitialize()
    try:
        for path in sorted(Path(folder).glob("*.lnk")):
            try:
                target, args, aumid = read(path)
                if not is_ours(target, args, root) or (Path(target) == exe and aumid == app_id):
                    continue
                make(path, "", exe, app_id)
                fixed.append(path)
            except Exception as e:                       # чужой или битый ярлык не мешает остальным
                print(f"[shortcuts] {path.name}: {type(e).__name__}")
    finally:
        pythoncom.CoUninitialize()
    return fixed


def main():
    remove = "--remove" in sys.argv
    if not remove and not EXE.exists():
        sys.exit(f"Нет {EXE} — сначала собери: launcher\\build.bat")
    for title, folder in folders().items():
        path = folder / NAME
        if remove:
            if path.exists():
                path.unlink()
                print(f"Убрал: {title} ({path})")
            continue
        make(path, "--minimized" if title == "Автозагрузка" else "")
        print(f"Готово: {title} ({path})")
    if not remove:
        for path in fix_pinned():
            print(f"Исправил закреплённый на панели задач: {path.name}")


if __name__ == "__main__":
    main()
