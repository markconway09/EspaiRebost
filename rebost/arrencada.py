"""Preparació en engegar el programa (EspaiRebost.exe i servidor.py).

1. Si la versió ha canviat des de l'última vegada (una actualització, o la primera vegada amb dades
   importades), es fa una CÒPIA DE SEGURETAT abans de tocar res: les migracions no es poden desfer,
   i aquesta còpia és la manera de tornar enrere.
2. Es refusa engegar una versió MÉS ANTIGA que la que ja ha fet servir aquestes dades.
3. S'apliquen les migracions i es crea la configuració inicial (trams de punts i rols), si no hi és.
   No es carrega cap producte: el catàleg es crea al programa o s'importa d'un fitxer.
"""

import io
import re
import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management import call_command

from . import __version__


class VersioMesNova(Exception):
    """Les dades ja les ha fet servir una versió més nova del programa."""


def tupla_versio(text: str) -> tuple:
    """«v1.10.2» -> (1, 10, 2), per comparar versions."""
    return tuple(int(n) for n in re.findall(r"\d+", text or "")[:3])


def fitxer_versio() -> Path:
    return Path(settings.DADES_DIR) / "versio.txt"


def versio_anterior() -> str:
    f = fitxer_versio()
    return f.read_text(encoding="utf-8").strip() if f.exists() else ""


def _te_dades(bd: Path) -> bool:
    """Si la base de dades ja té les taules del programa (no és nova de trinca)."""
    if not bd.exists() or bd.stat().st_size == 0:
        return False
    try:
        con = sqlite3.connect(f"file:{bd.as_posix()}?mode=ro", uri=True)
        try:
            return con.execute("SELECT 1 FROM sqlite_master WHERE name='rebost_habitatge'").fetchone() is not None
        finally:
            con.close()
    except sqlite3.Error:
        return True  # si no es pot saber, millor fer la còpia


def prepara(sortida=None) -> str | None:
    """Prepara la base de dades per a aquesta versió. Retorna el nom de la còpia feta, si se n'ha fet."""
    sortida = sortida or io.StringIO()
    anterior = versio_anterior()
    if anterior and tupla_versio(anterior) > tupla_versio(__version__):
        raise VersioMesNova(
            f"Aquestes dades les ha fet servir la versió {anterior} i aquest programa és la {__version__}, "
            "més antiga. Instal·leu la versió " f"{anterior} o una de més nova.")

    copia = None
    bd = Path(settings.DATABASES["default"]["NAME"])
    if anterior != __version__ and _te_dades(bd):
        call_command("copia_seguretat", stdout=sortida)
        copies = sorted(Path(settings.COPIES_DIR).glob("rebost_*.sqlite3"))
        copia = copies[-1].name if copies else None

    call_command("migrate", interactive=False, verbosity=0, stdout=sortida)

    call_command("carregar_dades_inicials", stdout=sortida)

    if anterior != __version__:
        fitxer_versio().write_text(__version__, encoding="utf-8")
        if anterior and copia:
            from .models import Activitat
            Activitat.registra(None, Activitat.SISTEMA,
                               f"Actualitzat de la versió {anterior} a la {__version__} (còpia prèvia: {copia})")
    return copia
