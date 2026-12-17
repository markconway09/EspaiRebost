"""Carrega la configuració inicial: els trams de punts (si no n'hi ha) i els rols d'usuari.

No carrega cap categoria ni producte: el catàleg de cada Espai Rebost es crea al programa o
s'importa d'un fitxer (Tauler › Importar i exportar). Es pot executar tantes vegades com calgui.
"""

from django.core.management.base import BaseCommand

from rebost.models import Configuracio, TramPunts
from rebost.permisos import grups_de_rols

# Punts al mes segons les persones de 4 anys o més: (mínim, màxim, punts). Es canvien al programa.
TRAMS_PUNTS = [(1, 1, 125), (2, 2, 135), (3, 3, 155), (4, 4, 170), (5, 5, 215), (6, 6, 225), (7, 7, 255),
               (8, 99, 275)]


class Command(BaseCommand):
    help = "Crea els trams de punts (si no n'hi ha) i els grups dels rols d'usuari."

    def add_arguments(self, parser):
        parser.add_argument("--sobreescriure", action="store_true",
                            help="Torna a posar els trams de punts per defecte.")

    def handle(self, *args, sobreescriure=False, **opts):
        Configuracio.actual()
        if sobreescriure or not TramPunts.objects.exists():
            TramPunts.objects.all().delete()
            for mn, mx, punts in TRAMS_PUNTS:
                TramPunts.objects.create(persones_min=mn, persones_max=mx, punts=punts)
        # Grups dels rols (sense permisos: els permisos van a cada usuari, vegeu rebost/permisos.py)
        grups = grups_de_rols()
        self.stdout.write(self.style.SUCCESS(
            f"Fet: {TramPunts.objects.count()} trams de punts, {len(grups)} rols."))
