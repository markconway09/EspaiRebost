"""«Engegar amb Windows»: l'opció del menú de la icona del costat del rellotge.

És la drecera «Espai Rebost» de la carpeta Inici de Windows, la mateixa que posa l'instal·lador si es marca en
instal·lar. L'instal·lador en deixa sempre una còpia a la carpeta del programa (inici-windows.lnk): activar-ho
és copiar-la a la carpeta Inici, i desactivar-ho és treure-la d'allà.
"""

import ctypes
import shutil
import sys
import winreg
from pathlib import Path

NOM = "Espai Rebost.lnk"
# Si algú ho desactiva des de l'Administrador de tasques, Windows deixa la drecera i ho apunta aquí
APROVATS = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"


def plantilla() -> Path:
    return Path(sys.executable).parent / "inici-windows.lnk"


def drecera() -> Path:
    cami = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 7, None, 0, cami) != 0:  # 7 = CSIDL_STARTUP
        raise OSError("No s'ha trobat la carpeta Inici de Windows.")
    return Path(cami.value) / NOM


def possible() -> bool:
    """Només amb el programa instal·lat (des del codi font no hi ha cap drecera per copiar)."""
    return bool(getattr(sys, "frozen", False)) and plantilla().is_file()


def _desactivat_per_windows() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APROVATS) as clau:
            valor, _tipus = winreg.QueryValueEx(clau, NOM)
    except OSError:
        return False  # no n'hi ha cap nota: està activat
    return bool(valor) and bool(valor[0] & 1)  # 02… activat, 03… desactivat


def _oblida_nota_de_windows():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APROVATS, 0, winreg.KEY_SET_VALUE) as clau:
            winreg.DeleteValue(clau, NOM)
    except FileNotFoundError:
        pass


def actiu() -> bool:
    try:
        return drecera().is_file() and not _desactivat_per_windows()
    except OSError:
        return False


def posa(activa: bool):
    """Activa o desactiva que el programa s'engegui sol. Llença OSError si Windows no ho permet."""
    desti = drecera()
    if activa:
        desti.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(plantilla(), desti)
    else:
        desti.unlink(missing_ok=True)
    _oblida_nota_de_windows()
