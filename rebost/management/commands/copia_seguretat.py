"""Fa una còpia de seguretat consistent de la base de dades (es pot fer amb el programa en marxa).

Ús:  python manage.py copia_seguretat [--desti D:/copies] [--conservar 30]
Al servidor es programa cada nit (vegeu README.md).
"""

import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = "Copia la base de dades a la carpeta de còpies (o a --desti, p. ex. un llapis USB)."

    def add_arguments(self, parser):
        parser.add_argument("--desti", help="Carpeta de destinació (per defecte, dades/copies).")
        parser.add_argument("--conservar", type=int, default=30,
                            help="Nombre de còpies a conservar en aquella carpeta (per defecte 30).")

    def handle(self, *args, desti=None, conservar=30, **opts):
        origen = Path(settings.DATABASES["default"]["NAME"])
        carpeta = Path(desti) if desti else Path(settings.COPIES_DIR)
        carpeta.mkdir(parents=True, exist_ok=True)
        fitxer = carpeta / f"rebost_{timezone.localtime():%Y%m%d_%H%M%S}.sqlite3"

        font = sqlite3.connect(origen)
        dest = sqlite3.connect(fitxer)
        with dest:
            font.backup(dest)  # còpia segura encara que hi hagi tauletes escrivint
        dest.close()
        font.close()

        copies = sorted(carpeta.glob("rebost_*.sqlite3"))
        for vella in copies[:-conservar] if conservar > 0 else []:
            vella.unlink()

        self.stdout.write(self.style.SUCCESS(f"Còpia feta: {fitxer}"))
        from rebost.xifratge import origen_clau
        self.stdout.write(
            "Recordeu: les dades de les famílies van xifrades i la còpia NO porta la clau "
            f"({origen_clau()}). Guardeu-ne una còpia a part: sense la clau, no es poden recuperar.")
