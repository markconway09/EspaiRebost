"""Crea dades de PROVA: habitatges d'exemple del document, estoc inicial i usuaris.

NOMÉS per provar el programa. No s'ha d'executar al servidor real.
Els usuaris i contrasenyes de prova es descriuen al README.md.
"""

import datetime
import random

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from decimal import Decimal

from rebost.permisos import ROLS, aplicar
from rebost.models import (Categoria, ErrorLliurament, Habitatge, Lliurament,
                           MovimentEstoc, Producte)

# Catàleg de PROVA (inventat): només perquè es pugui provar la tenda si no hi ha cap producte.
CATALEG_PROVA = {
    ("PX", "Làctics (prova)", "#4a7fb5"): [
        ("PX01", "Llet sencera", "1 l", "1", 6, 10, {"conte_lactosa": True}),
        ("PX02", "Iogurt natural", "pack de 4", "1.5", 2, 3, {"conte_lactosa": True}),
    ],
    ("PY", "Conserves (prova)", "#b5784a"): [
        ("PY01", "Cigrons cuits", "pot de 400 g", "1", 4, 6, {}),
        ("PY02", "Tonyina en oli", "pack de 3", "2", 2, 3, {}),
        ("PY03", "Tomàquet triturat", "pot de 400 g", "0.5", 4, 6, {}),
    ],
    ("PZ", "Esmorzar (prova)", "#8a5bb5"): [
        ("PZ01", "Galetes", "paquet de 500 g", "1.5", 2, 3, {"conte_gluten": True}),
        ("PZ02", "Cereals", "caixa de 375 g", "2", 1, 2, {"conte_gluten": True}),
        ("PZ03", "Cacau en pols", "pot de 400 g", "2", 1, 1, {}),
    ],
}

# Habitatges d'exemple de l'apartat «Expedient habitatge» del document (fictici).
HABITATGES = [
    ("001", "Fernando Sáez", "Guillermina Pérez", 2, 2, 0, "", "cacauets",
     "Al·lèrgia a cacauets. Sempre arribarà tard."),
    ("002", "Gregori Masnou", "Marta Martínez", 3, 1, 1, "C", "", "Només pot venir dimecres."),
    ("003", "Aisha Hazzou", "Brahim Faouzi", 3, 0, 1, "H", "", "Només llegum sec."),
    ("004", "Jorge Williams", "Vanessa Fritz", 1, 1, 0, "L", "",
     "Ha de venir a primera hora. Cap producte amb lactosa."),
    ("005", "Virginia Suárez", "Jorge Suárez", 2, 0, 0, "", "", "Busquen nevera de 2a mà."),
    ("006", "Ildefonso Magra", "Reinaldo Enríquez", 4, 2, 1, "", "", "Una persona gran discapacitada."),
]

# usuari, nom, rol, interruptors (None = els del rol)
USUARIS = [
    ("serveis", "Serveis Socials (prova)", "serveis", None),
    ("gestio", "Gestió Rebost (prova)", "voluntariat",
     ROLS["voluntariat"][3] + ["anullar", "productes", "informes", "configuracio", "categories"]),
    ("voluntari", "Voluntari (prova)", "voluntariat", None),
]
CONTRASENYA_PROVA = "rebost2026"


class Command(BaseCommand):
    help = "Crea dades de prova (habitatges, estoc i usuaris). No ho feu servir al servidor real."

    def handle(self, *args, **opts):
        call_command("carregar_dades_inicials")
        if not Producte.objects.exists():
            for ordre, ((codi_cat, nom_cat, color), productes) in enumerate(CATALEG_PROVA.items(), start=1):
                cat, _ = Categoria.objects.get_or_create(codi=codi_cat, defaults={
                    "nom": nom_cat, "color": color, "ordre": ordre * 10})
                for codi, nom, unitat, punts, petit, gran, extra in productes:
                    Producte.objects.create(codi=codi, categoria=cat, nom=nom, unitat=unitat, punts=Decimal(punts),
                                            max_petit=petit, max_gran=gran, **extra)

        avui = timezone.localdate()
        for codi, nom, suplent, a, n, i, esp, alergies, comentaris in HABITATGES:
            Habitatge.objects.update_or_create(codi=codi, defaults={
                "nom_principal": nom, "nom_suplent": suplent,
                "adults": a, "nens": n, "infants": i,
                "halal": "H" in esp, "celiac": "C" in esp, "lactosa": "L" in esp,
                "alergies": alergies, "comentaris": comentaris,
                "data_inici_periode": avui.replace(day=1),
                "data_revisio": avui + datetime.timedelta(days=180),
                "punts_periode": None,
            })

        admin, creat = User.objects.get_or_create(username="admin", defaults={
            "is_staff": True, "is_superuser": True, "first_name": "Administració"})
        if creat:
            admin.set_password(CONTRASENYA_PROVA)
            admin.save()
        for usuari, nom, rol, interruptors in USUARIS:
            u, creat = User.objects.get_or_create(username=usuari, defaults={"first_name": nom})
            if creat:
                u.set_password(CONTRASENYA_PROVA)
                aplicar(u, rol, interruptors)

        # Estoc inicial aleatori perquè es pugui provar la tenda.
        if not MovimentEstoc.objects.exists():
            rnd = random.Random(42)
            for p in Producte.objects.all():
                q = rnd.choice([0, 3, 8, 15, 25, 40])
                if q:
                    MovimentEstoc.registrar(p, MovimentEstoc.ENTRADA, q, usuari=admin,
                                            origen="Banc dels Aliments", nota="Estoc de prova")
                p.estoc_minim = 5
                p.save(update_fields=["estoc_minim"])

        # Lliuraments de prova repartits pels últims 60 dies, perquè els informes tinguin dades.
        if not Lliurament.objects.exists():
            self._lliuraments_prova(admin)

        self.stdout.write(self.style.SUCCESS(
            f"Dades de prova creades. Usuaris: admin, serveis, gestio, voluntari "
            f"(contrasenya: {CONTRASENYA_PROVA})."))

    def _lliuraments_prova(self, usuari):
        rnd = random.Random(7)
        habitatges = list(Habitatge.objects.all())
        productes = list(Producte.objects.filter(punts__gt=0))
        # Reposem estoc perquè hi hagi de tot
        for p in productes:
            MovimentEstoc.registrar(p, MovimentEstoc.ENTRADA, rnd.choice([20, 40, 60]), usuari=usuari,
                                    origen="Donació", nota="Estoc de prova")
        ara = timezone.now()
        fets = 0
        for dies_enrere in range(60, 0, -1):
            data = ara - datetime.timedelta(days=dies_enrere, hours=rnd.randint(0, 3))
            if data.weekday() not in (1, 3):  # dimarts i dijous
                continue
            for hab in rnd.sample(habitatges, k=min(len(habitatges), rnd.randint(2, 5))):
                lliu = Lliurament.objects.create(habitatge=hab, voluntari=usuari)
                for p in rnd.sample(productes, k=rnd.randint(6, 14)):
                    try:
                        lliu.posar_quantitat(p, rnd.randint(1, 3))
                    except ErrorLliurament:
                        pass
                try:
                    lliu.finalitzar(usuari=usuari)
                except ErrorLliurament:
                    lliu.delete()
                    continue
                # Ho portem a la data del passat
                Lliurament.objects.filter(pk=lliu.pk).update(data_inici=data, data_finalitzacio=data)
                MovimentEstoc.objects.filter(lliurament=lliu).update(data=data)
                fets += 1
        self.stdout.write(f"{fets} lliuraments de prova creats.")
