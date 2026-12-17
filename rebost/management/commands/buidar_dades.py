"""Buida les dades de prova per començar de zero amb dades reals.

Esborra TOTES les famílies (habitatges), els lliuraments i els moviments d'estoc, i posa
l'estoc de tots els productes a 0. Es conserven els usuaris, la configuració, el catàleg
(categories i productes) i els trams de punts.

Ús:  python manage.py buidar_dades --confirmo
Feu una còpia de seguretat abans (python manage.py copia_seguretat).
"""

from django.contrib.admin.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from rebost.models import (Habitatge, LiniaLliurament, Lliurament, MovimentEstoc,
                           Producte)


class Command(BaseCommand):
    help = "Esborra famílies, lliuraments i moviments d'estoc, i deixa l'estoc de tots els productes a 0."

    def add_arguments(self, parser):
        parser.add_argument("--confirmo", action="store_true",
                            help="Cal posar-ho per confirmar que es vol esborrar tot.")

    def handle(self, *args, confirmo=False, **opts):
        if not confirmo:
            raise CommandError("Això esborra totes les famílies, lliuraments i estoc. "
                               "Afegiu --confirmo si n'esteu segurs.")
        with transaction.atomic():
            tipus = [ContentType.objects.get_for_model(m)
                     for m in (Habitatge, Lliurament, MovimentEstoc)]
            n_log = LogEntry.objects.filter(content_type__in=tipus).delete()[0]
            n_lin = LiniaLliurament.objects.all().delete()[0]
            n_mov = MovimentEstoc.objects.all().delete()[0]
            n_lliu = Lliurament.objects.all().delete()[0]
            n_hab = Habitatge.objects.all().delete()[0]
            n_prod = Producte.objects.update(estoc=0)
        # Elimina de veritat el contingut esborrat del fitxer (no queda res llegible a l'espai lliure).
        with connection.cursor() as c:
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            c.execute("VACUUM")
        self.stdout.write(self.style.SUCCESS(
            f"Esborrats: {n_hab} habitatges, {n_lliu} lliuraments ({n_lin} línies), {n_mov} moviments, "
            f"{n_log} entrades d'historial. Catàleg conservat: {n_prod} productes amb estoc 0."))
