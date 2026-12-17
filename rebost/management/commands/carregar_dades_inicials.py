"""Carrega categories, productes, trams de punts i els rols d'usuari.

Es pot executar tantes vegades com calgui: no duplica res ni sobreescriu els
punts o màxims que ja s'hagin canviat a mà (excepte amb --sobreescriure).
"""

from decimal import Decimal

from django.core.management.base import BaseCommand

from rebost.cataleg_inicial import (CATEGORIES, CONTE_GLUTEN, CONTE_LACTOSA, NO_HALAL,
                                    PRODUCTES, TRAMS_PUNTS)
from rebost.models import Categoria, Configuracio, Producte, TramPunts
from rebost.permisos import grups_de_rols

class Command(BaseCommand):
    help = "Carrega el catàleg inicial de productes, els trams de punts i els grups d'usuaris."

    def add_arguments(self, parser):
        parser.add_argument("--sobreescriure", action="store_true",
                            help="Torna a posar els noms, punts i màxims del catàleg inicial.")

    def handle(self, *args, sobreescriure=False, **opts):
        for ordre, (codi, nom, desc, color) in enumerate(CATEGORIES, start=1):
            Categoria.objects.update_or_create(
                codi=codi, defaults={"nom": nom, "descripcio": desc, "ordre": ordre * 10, "color": color})

        nous = 0
        for codi_cat, productes in PRODUCTES.items():
            cat = Categoria.objects.get(codi=codi_cat)
            for codi, nom, unitat, punts, max_petit, max_gran in productes:
                valors = {
                    "punts": Decimal(punts),
                    "max_petit": max_petit,
                    "max_gran": max_gran,
                    "conte_gluten": codi in CONTE_GLUTEN,
                    "conte_lactosa": codi in CONTE_LACTOSA,
                    "es_halal": codi not in NO_HALAL,
                }
                p, creat = Producte.objects.get_or_create(
                    codi=codi, defaults={"categoria": cat, "nom": nom, "unitat": unitat, **valors})
                if creat:
                    nous += 1
                elif sobreescriure:
                    valors |= {"categoria": cat, "nom": nom, "unitat": unitat}
                    for k, v in valors.items():
                        setattr(p, k, v)
                    p.save()

        Configuracio.actual()

        if sobreescriure or not TramPunts.objects.exists():
            TramPunts.objects.all().delete()
            for mn, mx, punts in TRAMS_PUNTS:
                TramPunts.objects.create(persones_min=mn, persones_max=mx, punts=punts)

        # Grups dels rols (sense permisos: els permisos van a cada usuari, vegeu rebost/permisos.py)
        grups = grups_de_rols()

        self.stdout.write(self.style.SUCCESS(
            f"Fet: {Categoria.objects.count()} categories, {Producte.objects.count()} productes "
            f"({nous} de nous), {TramPunts.objects.count()} trams de punts, {len(grups)} rols."))
