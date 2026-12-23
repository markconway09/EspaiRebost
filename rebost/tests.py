"""Proves de les regles principals: punts, estoc i màxim per persona."""

import datetime
import json
from decimal import Decimal

import tempfile
from pathlib import Path

from django.contrib.auth.models import Group, Permission, User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from django.db import connection

from . import cites, permisos
from .models import (Activitat, Categoria, Cita, Configuracio, ErrorLliurament, Habitatge, Lliurament,
                     MovimentEstoc, Producte, TramPunts, suma_mesos)


class Base(TestCase):
    def setUp(self):
        TramPunts.objects.all().delete()  # la migració 0008 hi posa els trams reals
        TramPunts.objects.create(persones_min=1, persones_max=2, punts=500)
        TramPunts.objects.create(persones_min=3, persones_max=4, punts=700)
        self.cat = Categoria.objects.create(codi="LE", nom="Líquids envasats")
        self.llet = Producte.objects.create(codi="LE01.1", categoria=self.cat, nom="Llet",
                                            unitat="1 litre", punts=3, max_petit=18, max_gran=36)
        self.pizza = Producte.objects.create(codi="RC01", categoria=self.cat, nom="Pizza",
                                             unitat="familiar", punts=12, max_petit=0, max_gran=1)
        MovimentEstoc.registrar(self.llet, MovimentEstoc.ENTRADA, 100)
        MovimentEstoc.registrar(self.pizza, MovimentEstoc.ENTRADA, 2)
        self.hab = Habitatge.objects.create(codi="001", nom_principal="Prova", adults=2, nens=1, infants=1,
                                            data_inici_periode=datetime.date.today().replace(day=1))


class ReglesTest(Base):
    def test_punts_suggerits_per_persones(self):
        self.assertEqual(self.hab.punts_periode, 700)  # 4 persones

    def test_punts_compten_persones_de_4_anys_o_mes(self):
        TramPunts.objects.all().delete()
        for n, punts in enumerate([125, 135, 155, 170, 215, 225, 255, 275], start=1):
            TramPunts.objects.create(persones_min=n, persones_max=99 if n == 8 else n, punts=punts)
        def punts(**persones):
            return Habitatge.objects.create(codi=f"T{Habitatge.objects.count()}", nom_principal="x",
                                            **persones).punts_periode
        self.assertEqual(punts(adults=1, seniors=0, nens=0, infants=0), 125)
        self.assertEqual(punts(adults=1, seniors=1, nens=1, infants=3), 155)  # els infants no compten
        self.assertEqual(punts(adults=0, seniors=2, nens=0, infants=0), 135)
        self.assertEqual(punts(adults=5, seniors=1, nens=4, infants=0), 275)  # més de 8: l'últim
        self.assertEqual(punts(adults=0, seniors=0, nens=0, infants=1), 125)  # cap de 4+: el primer

    def test_maxim_segons_tram_sense_infants(self):
        # 2 adults + 1 nen (+1 infant que no compta) = 3 → habitatge petit
        self.assertFalse(self.hab.es_gran())
        self.assertEqual(self.llet.maxim_per(self.hab), 18)
        self.assertEqual(self.pizza.maxim_per(self.hab), 0)
        l = Lliurament.objects.create(habitatge=self.hab)
        # El màxim 0 no impedeix afegir-lo: només avisa
        avisos = l.posar_quantitat(self.pizza, 1)
        self.assertEqual(len(avisos), 1)
        self.assertIn("no correspon", avisos[0])
        l.posar_quantitat(self.pizza, 0)
        # Si la configuració diu que els infants compten, passa a ser gran (4 > 3)
        config = Configuracio.actual()
        config.infants_compten, config.llindar_tram = True, 3
        config.save()
        self.assertTrue(self.hab.es_gran())
        self.assertEqual(self.pizza.maxim_per(self.hab), 1)

    def test_punts_amb_decimals(self):
        self.llet.punts = Decimal("1.5")
        self.llet.save()
        l = Lliurament.objects.create(habitatge=self.hab)
        l.posar_quantitat(self.llet, 3)
        l.finalitzar()
        self.assertEqual(self.hab.punts_disponibles(), Decimal("695.5"))

    def test_superar_el_maxim_nomes_avisa(self):
        l = Lliurament.objects.create(habitatge=self.hab)
        self.assertEqual(l.posar_quantitat(self.llet, 18), [])
        avisos = l.posar_quantitat(self.llet, 19)
        self.assertEqual(len(avisos), 1)
        self.assertIn("Supera el màxim", avisos[0])
        self.assertEqual(l.linies.get(producte=self.llet).quantitat, 19)
        # Treure'n no torna a avisar
        self.assertEqual(l.posar_quantitat(self.llet, 18), [])
        l.posar_quantitat(self.llet, 19)
        l.finalitzar()
        self.llet.refresh_from_db()
        self.assertEqual(self.llet.estoc, 81)

    def test_limits_que_es_fan_complir(self):
        """Tauler › Tenda i límits: amb els interruptors activats, l'estoc i el màxim impedeixen afegir-ne."""
        config = Configuracio.actual()
        l = Lliurament.objects.create(habitatge=self.hab)

        config.limitar_maxim = True
        config.save()
        l.posar_quantitat(self.llet, 18)
        with self.assertRaisesMessage(ErrorLliurament, "Supera el màxim"):
            l.posar_quantitat(self.llet, 19)
        with self.assertRaisesMessage(ErrorLliurament, "no correspon"):
            l.posar_quantitat(self.pizza, 1)  # màxim 0

        # L'estoc es pot fer complir sense fer complir el màxim
        config.limitar_maxim, config.limitar_estoc = False, True
        config.save()
        Producte.objects.filter(pk=self.llet.pk).update(estoc=20)
        self.llet.refresh_from_db()
        self.assertTrue(l.posar_quantitat(self.llet, 20))  # supera el màxim: només avisa
        with self.assertRaisesMessage(ErrorLliurament, "només en queden 20"):
            l.posar_quantitat(self.llet, 21)

        # Mentrestant una altra família se n'endú: no es pot finalitzar fins que se'n treguin, i treure'n sempre es pot
        Producte.objects.filter(pk=self.llet.pk).update(estoc=5)
        self.llet.refresh_from_db()
        with self.assertRaisesMessage(ErrorLliurament, "només en queden 5"):
            l.finalitzar()
        l.refresh_from_db()
        self.assertEqual(l.estat, Lliurament.OBERT)
        l.posar_quantitat(self.llet, 10)
        l.posar_quantitat(self.llet, 5)
        l.finalitzar()
        self.llet.refresh_from_db()
        self.assertEqual((self.llet.estoc, self.llet.recomptar), (0, False))
        nou = Lliurament.objects.create(habitatge=self.hab)
        with self.assertRaisesMessage(ErrorLliurament, "No queda estoc"):
            nou.posar_quantitat(self.llet, 1)

        # El màxim compta el que ja s'ha endut aquest període (5), i també es mira en finalitzar
        Producte.objects.filter(pk=self.llet.pk).update(estoc=100)
        self.llet.refresh_from_db()
        nou.posar_quantitat(self.llet, 14)
        config.limitar_maxim = True
        config.save()
        with self.assertRaisesMessage(ErrorLliurament, "Supera el màxim"):
            nou.finalitzar()
        nou.posar_quantitat(self.llet, 13)
        nou.finalitzar()

    def test_maxim_es_per_periode(self):
        l = Lliurament.objects.create(habitatge=self.hab)
        l.posar_quantitat(self.llet, 10)
        l.finalitzar()
        l2 = Lliurament.objects.create(habitatge=self.hab)
        self.assertEqual(l2.posar_quantitat(self.llet, 8), [])
        avisos = l2.posar_quantitat(self.llet, 9)
        self.assertIn("10 en lliuraments anteriors", avisos[0])

    def test_api_retorna_l_avis_del_maxim(self):
        u = User.objects.create_user("tenda", password="prova12345")
        permisos.aplicar(u, "voluntariat")
        self.client.force_login(u)
        l = Lliurament.objects.create(habitatge=self.hab)
        url = reverse("api_quantitat", args=[l.pk])
        r = self.client.post(url, json.dumps({"producte": self.llet.pk, "quantitat": 19}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.assertEqual(len(r.json()["avisos"]), 1)

    def test_avis_halal(self):
        self.hab.halal = True
        self.hab.save()
        self.llet.es_halal = False
        self.assertEqual(self.llet.avisos_per(self.hab), ["No és halal"])
        self.llet.es_halal = True
        self.assertEqual(self.llet.avisos_per(self.hab), [])

    def test_finalitzar_descompta_estoc_i_punts(self):
        l = Lliurament.objects.create(habitatge=self.hab)
        l.posar_quantitat(self.llet, 5)
        l.finalitzar()
        self.llet.refresh_from_db()
        self.assertEqual(self.llet.estoc, 95)
        self.assertEqual(self.hab.punts_disponibles(), 700 - 15)

    def test_es_pot_superar_l_estoc_i_cal_recomptar(self):
        """Les compres són en persona: si el programa diu que no en queda però n'hi ha, s'afegeix igualment."""
        self.llet.max_petit = None
        self.llet.save()
        self.hab.punts_periode = 1000
        self.hab.save()
        l = Lliurament.objects.create(habitatge=self.hab)
        avisos = l.posar_quantitat(self.llet, 101)
        self.assertTrue(any("negatiu" in a for a in avisos))
        self.assertEqual(l.posar_quantitat(self.llet, 102), [], "l'avís d'estoc només surt la primera vegada")
        l.finalitzar()
        self.llet.refresh_from_db()
        self.assertEqual(self.llet.estoc, -2)
        self.assertTrue(self.llet.recomptar)
        self.assertTrue(Activitat.objects.filter(descripcio__contains="cal recomptar-lo").exists())
        # Un recompte el desmarca
        u = User.objects.create_user("recompte", password="x")
        u.user_permissions.add(Permission.objects.get(codename="add_movimentestoc"))
        self.client.force_login(u)
        self.client.post(reverse("moviment_rapid"), {"producte": self.llet.pk, "mode": "inventari", "quantitat": 7})
        self.llet.refresh_from_db()
        self.assertEqual((self.llet.estoc, self.llet.recomptar), (7, False))

    def test_no_es_poden_superar_els_punts(self):
        self.hab.punts_periode = 10
        self.hab.save()
        l = Lliurament.objects.create(habitatge=self.hab)
        l.posar_quantitat(self.llet, 3)  # 9 punts
        with self.assertRaises(ErrorLliurament):
            l.posar_quantitat(self.llet, 4)  # 12 punts

    def test_anullar_retorna_estoc(self):
        l = Lliurament.objects.create(habitatge=self.hab)
        l.posar_quantitat(self.llet, 5)
        l.finalitzar()
        l.anullar()
        self.llet.refresh_from_db()
        self.assertEqual(self.llet.estoc, 100)
        self.assertEqual(self.hab.punts_disponibles(), 700)

    def test_periode(self):
        self.hab.data_inici_periode = datetime.date(2026, 1, 15)
        self.hab.periodicitat_mesos = 1
        self.assertEqual(self.hab.periode_actual(datetime.date(2026, 3, 10)),
                         (datetime.date(2026, 2, 15), datetime.date(2026, 3, 15)))
        self.assertEqual(suma_mesos(datetime.date(2026, 1, 31), 1), datetime.date(2026, 2, 28))


class XifratgeTest(Base):
    def test_les_dades_es_guarden_xifrades(self):
        self.hab.nom_principal = "Marta Martínez"
        self.hab.halal = True
        self.hab.alergies = "cacauets"
        self.hab.save()
        with connection.cursor() as c:
            c.execute("SELECT nom_principal, halal, adults, alergies FROM rebost_habitatge WHERE id=%s",
                      [self.hab.pk])
            fila = c.fetchone()
        for valor in fila:
            self.assertTrue(valor.startswith("gAAAAA"), valor)
        self.assertNotIn("Mart", "".join(fila))
        h = Habitatge.objects.get(pk=self.hab.pk)
        self.assertEqual((h.nom_principal, h.halal, h.adults, h.alergies), ("Marta Martínez", True, 2, "cacauets"))

    def test_esborrar_completament(self):
        l = Lliurament.objects.create(habitatge=self.hab)
        l.posar_quantitat(self.llet, 2)
        l.finalitzar()
        oberta = Lliurament.objects.create(habitatge=self.hab)
        oberta.posar_quantitat(self.llet, 1)
        self.hab.esborrar_completament()
        self.assertFalse(Habitatge.objects.exists())
        l.refresh_from_db()
        self.assertIsNone(l.habitatge)
        self.assertEqual(l.estat, Lliurament.FINALITZAT)
        oberta.refresh_from_db()
        self.assertEqual(oberta.estat, Lliurament.ANULLAT)
        self.llet.refresh_from_db()
        self.assertEqual(self.llet.estoc, 98)  # l'estoc no canvia


class VistesTest(Base):
    def setUp(self):
        super().setUp()
        self.usuari = User.objects.create_superuser("prova", password="prova12345")
        self.client.force_login(self.usuari)

    def test_pantalles_es_carreguen(self):
        for nom in ["inici", "entrada_estoc", "estoc", "informes", "etiquetes_productes",
                    "exportar_estoc", "exportar_habitatges",
                    "exportar_habitatges_xlsx", "exportar_lliuraments"]:
            self.assertEqual(self.client.get(reverse(nom)).status_code, 200, nom)

    def test_etiquetes_horitzontals_sense_qr(self):
        r = self.client.get(reverse("etiquetes_productes"))
        self.assertContains(r, 'class="etiq-prod"')
        self.assertContains(r, self.llet.nom)
        self.assertNotContains(r, "<svg class=\"qr")
        self.assertNotContains(r, "escaner")
        # Amb totes les categories els productes es poden triar agrupats per categoria
        self.assertContains(r, 'id="tria-productes"')
        self.assertContains(r, "data-tot-grup")
        self.assertContains(r, f'value="{self.llet.pk}" checked')
        self.assertContains(r, 'id="opcions-format"')
        # Amb una sola categoria no cal la casella de grup
        r = self.client.get(reverse("etiquetes_productes"), {"categoria": self.cat.codi})
        self.assertContains(r, f'value="{self.llet.pk}" checked')
        self.assertNotContains(r, "data-tot-grup checked")

    def test_etiquetes_color_i_mida_dels_textos(self):
        self.cat.color = "#aa5500"
        self.cat.save()
        r = self.client.get(reverse("etiquetes_productes"))
        # La franja té el color de la categoria del producte
        self.assertContains(r, f'data-id="{self.llet.pk}" style="border-top-color:#aa5500"')
        # Categoria, nom i unitat tenen cadascun la seva mida
        for clau in ("midaCat", "midaNom", "midaUnitat"):
            self.assertContains(r, f'data-mida-text="{clau}"', count=1)
        for mida in ("petita", "normal", "gran", "molt-gran"):
            self.assertContains(r, f'data-mida="{mida}"', count=3)

    def test_cerca_en_directe_no_obre_la_cistella(self):
        r = self.client.get(reverse("inici"), {"q": "001"}, HTTP_X_REQUESTED_WITH="cerca-viva")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'id="resultats-hab"')
        self.assertFalse(Lliurament.objects.exists())
        # Sense accents també troba el nom
        self.hab.nom_principal = "Marta Martínez"
        self.hab.save()
        for url in [reverse("inici"), reverse("habitatges")]:
            r = self.client.get(url, {"q": "martinez"}, HTTP_X_REQUESTED_WITH="cerca-viva")
            self.assertContains(r, "Marta Martínez")

    def test_flux_tenda(self):
        resum = reverse("familia_resum", args=[self.hab.pk])
        r = self.client.get(reverse("inici"), {"q": "001"})
        self.assertContains(r, f'data-triada="{resum}"')  # Retorn obre el resum, no la cistella
        self.assertContains(self.client.get(resum), reverse("botiga", args=[self.hab.pk]))
        self.assertFalse(Lliurament.objects.exists())
        self.client.get(reverse("botiga", args=[self.hab.pk]))
        lliu = Lliurament.objects.get(habitatge=self.hab, estat=Lliurament.OBERT)
        url = reverse("api_quantitat", args=[lliu.pk])
        r = self.client.post(url, {"codi": "le01.1", "suma": 1}, content_type="application/json")
        self.assertEqual(r.json()["cistella"]["punts_cistella"], 3)
        # Superar el màxim per habitatge només avisa; superar l'estoc sí que s'impedeix
        r = self.client.post(url, {"producte": self.llet.pk, "quantitat": 20},
                             content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["avisos"])
        r = self.client.post(url, {"producte": self.llet.pk, "quantitat": 101},
                             content_type="application/json")
        self.assertEqual(r.status_code, 200)  # més que l'estoc: es pot, amb un avís
        self.assertTrue(any("negatiu" in a for a in r.json()["avisos"]))
        r = self.client.post(url, {"producte": self.llet.pk, "quantitat": 1},
                             content_type="application/json")
        r = self.client.post(reverse("botiga_finalitzar", args=[lliu.pk]))
        self.assertRedirects(r, reverse("lliurament_detall", args=[lliu.pk]) + "?nou=1")
        self.assertEqual(self.client.get(r.url).status_code, 200)
        # Anul·lar des de la pàgina del lliurament retorna l'estoc
        self.client.post(reverse("lliurament_anullar", args=[lliu.pk]))
        self.llet.refresh_from_db()
        self.assertEqual(self.llet.estoc, 100)

    def test_pantalles_de_gestio(self):
        l = Lliurament.objects.create(habitatge=self.hab)
        l.posar_quantitat(self.llet, 2)
        l.finalitzar()
        for url in [reverse("habitatges"), reverse("habitatges") + "?filtre=caducada&estat=tots",
                    reverse("habitatge_detall", args=[self.hab.pk]),
                    reverse("habitatge_editar", args=[self.hab.pk]), reverse("habitatge_nou"),
                    reverse("lliuraments"), reverse("lliuraments") + "?estat=finalitzat&q=001",
                    reverse("lliurament_detall", args=[l.pk]),
                    reverse("producte_detall", args=[self.llet.pk]),
                    reverse("producte_editar", args=[self.llet.pk]), reverse("producte_nou"),
                    reverse("tauler"), reverse("tauler_general"), reverse("tauler_tenda"),
                    reverse("tauler_families"), reverse("tauler_cataleg"), reverse("tauler_usuaris"),
                    reverse("tauler_usuari_nou"), reverse("tauler_usuari", args=[self.usuari.pk]),
                    reverse("tauler_copies"), reverse("tauler_xifratge"), reverse("tauler_activitat"),
                    reverse("tauler_activitat") + "?tipus=familia", reverse("tauler_manteniment"),
                    reverse("categoria_nova"),
                    reverse("categoria_editar", args=[self.cat.pk]),
                    reverse("habitatge_esborrar", args=[self.hab.pk]),
                    reverse("habitatges") + "?filtre=halal"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        for dies in (7, 30, 90, 365):
            self.assertEqual(self.client.get(reverse("informes"), {"dies": dies}).status_code, 200)

    def test_editar_habitatge(self):
        url = reverse("habitatge_editar", args=[self.hab.pk])
        dades = {"codi": "001", "nom_principal": "Nou nom", "adults": 1, "seniors": 0, "nens": 0, "infants": 0,
                 "punts_periode": 300, "periodicitat_mesos": 1, "data_inici_periode": "2026-01-01",
                 "actiu": "on"}
        r = self.client.post(url, dades)
        self.assertRedirects(r, reverse("habitatge_detall", args=[self.hab.pk]))
        self.hab.refresh_from_db()
        self.assertEqual((self.hab.nom_principal, self.hab.punts_periode), ("Nou nom", 300))
        # Sense persones no es pot desar
        r = self.client.post(url, {**dades, "adults": 0})
        self.assertEqual(r.status_code, 200)

    def test_nou_producte_amb_codi_automatic(self):
        Producte.objects.create(codi="LE07.G", categoria=self.cat, nom="Aigua", unitat="1,5 l")
        self.assertEqual(self.cat.seguent_codi(), "LE08")
        r = self.client.get(reverse("producte_nou"), {"categoria": "LE"})
        self.assertContains(r, '"seguent": "LE08"')
        self.assertContains(r, '<option value="nou">Número nou</option>', html=True)
        r = self.client.post(reverse("producte_nou"), {
            "categoria": self.cat.pk, "codi_de": "nou", "nom": "Llet d'avena", "unitat": "1 litre",
            "punts": "1.5", "estoc_minim": 0, "actiu": "on", "estoc_inicial": 10, "origen": "Donació",
            "i_un_altre": "1"})
        self.assertRedirects(r, reverse("producte_nou") + "?categoria=LE", fetch_redirect_response=False)
        p = Producte.objects.get(codi="LE08")
        self.assertEqual((p.estoc, p.punts), (10, Decimal("1.5")))
        self.assertEqual(self.cat.seguent_codi(), "LE09")
        # Nova mida a partir d'un producte existent: copia les dades i ja surt triat a la llista de codis
        r = self.client.get(reverse("producte_nou"), {"basat_en": p.pk})
        self.assertContains(r, f'<option value="{p.pk}" selected>LE08 · Llet d&#x27;avena</option>', html=True)

    def test_producte_com_a_versio_d_un_altre(self):
        altra = Categoria.objects.create(codi="CL", nom="Conserves")
        dades = {"categoria": self.cat.pk, "codi_de": self.llet.pk, "nom": "Llet", "unitat": "Pack",
                 "punts": "3", "estoc_minim": 0, "actiu": "on"}
        url = reverse("producte_nou")

        def error(camp, **canvis):
            total = Producte.objects.count()
            r = self.client.post(url, {**dades, **canvis})
            self.assertEqual(r.status_code, 200)
            self.assertIn(camp, r.context["form"].errors)
            self.assertEqual(Producte.objects.count(), total)

        error("versio")                              # cal dir què va després del punt
        error("versio", versio=".")
        error("versio", versio="1")                  # LE01.1 ja existeix
        error("versio", versio="pack 6")
        error("versio", versio="6.")
        error("codi_de", versio="6", categoria=altra.pk)
        error("codi_de", versio="6", codi_de="LE99")
        # Escrit a mà (l'última opció): cal que hi sigui, que sigui vàlid i que no el tingui cap altre producte
        self.assertEqual(self.client.get(url).context["form"].fields["codi_de"].choices[-1][0], "manual")
        error("codi_manual", codi_de="manual")
        error("codi_manual", codi_de="manual", codi_manual="le01.1")
        error("codi_manual", codi_de="manual", codi_manual="LE 50")
        self.client.post(url, {**dades, "codi_de": "manual", "codi_manual": " le50.x "})
        Producte.objects.get(codi="LE50.X").delete()
        # El codi surt del codi base (LE01.1 → LE01), no de la versió triada
        self.client.post(url, {**dades, "versio": ".g"})
        p = Producte.objects.get(codi="LE01.G")

        # En editar, el codi es manté si no es tria una altra cosa
        url = reverse("producte_editar", args=[p.pk])
        r = self.client.get(url)
        self.assertEqual(r.context["form"]["codi_de"].value() or "actual", "actual")
        self.assertNotContains(r, f'<option value="{p.pk}">')
        self.client.post(url, {**dades, "codi_de": "actual", "nom": "Llet sencera"})
        p.refresh_from_db()
        self.assertEqual((p.codi, p.nom), ("LE01.G", "Llet sencera"))
        self.client.post(url, {**dades, "versio": "12"})
        p.refresh_from_db()
        self.assertEqual(p.codi, "LE01.12")
        self.client.post(url, {**dades, "codi_de": "nou", "versio": "pack 6", "codi_manual": "a b"})  # amagats: no compten
        p.refresh_from_db()
        self.assertEqual(p.codi, "LE02")

    def test_moviment_rapid(self):
        url = reverse("moviment_rapid")
        self.client.post(url, {"producte": self.llet.pk, "mode": "entrada", "quantitat": 12, "origen": "Compra"})
        self.llet.refresh_from_db()
        self.assertEqual(self.llet.estoc, 112)
        self.client.post(url, {"producte": self.llet.pk, "mode": "inventari", "quantitat": 90})
        self.llet.refresh_from_db()
        self.assertEqual(self.llet.estoc, 90)
        r = self.client.post(url, {"producte": self.llet.pk, "mode": "entrada", "quantitat": 1,
                                   "tornar": "https://exemple.com/"})
        self.assertRedirects(r, reverse("estoc"), fetch_redirect_response=False)

    def test_esborrar_habitatge_des_de_la_pantalla(self):
        url = reverse("habitatge_esborrar", args=[self.hab.pk])
        r = self.client.post(url, {"confirmacio": "002"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(Habitatge.objects.exists())
        r = self.client.post(url, {"confirmacio": "001"})
        self.assertRedirects(r, reverse("habitatges"))
        self.assertFalse(Habitatge.objects.exists())

    def test_lliurament_anonim_es_mostra(self):
        l = Lliurament.objects.create(habitatge=self.hab)
        l.posar_quantitat(self.llet, 2)
        l.finalitzar()
        self.hab.esborrar_completament()
        for url in [reverse("lliurament_detall", args=[l.pk]), reverse("lliuraments"),
                    reverse("producte_detall", args=[self.llet.pk]), reverse("exportar_lliuraments"),
                    reverse("informes")]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_categories(self):
        r = self.client.post(reverse("categoria_nova"), {"codi": "nc", "nom": "Nova", "descripcio": "",
                                                         "color": "#123456", "ordre": 5})
        self.assertRedirects(r, reverse("tauler_cataleg"))
        nova = Categoria.objects.get(codi="NC")
        # Amb productes no es pot esborrar sense dir on van
        self.client.post(reverse("categoria_esborrar", args=[self.cat.pk]))
        self.assertTrue(Categoria.objects.filter(pk=self.cat.pk).exists())
        self.client.post(reverse("categoria_esborrar", args=[self.cat.pk]), {"moure_a": nova.pk})
        self.assertFalse(Categoria.objects.filter(pk=self.cat.pk).exists())
        self.llet.refresh_from_db()
        self.assertEqual(self.llet.categoria, nova)

    def test_menu_general_i_de_rol(self):
        def menus(usuari):
            self.client.force_login(usuari)
            c = self.client.get(reverse("estoc")).context
            return [[m["url"] for m in c[k] if not m["nomes_full"]] for k in ("menu_general", "menu_rol")]

        general = ["inici", "calendari", "lliuraments", "estoc"]
        admin = User.objects.create_superuser("cap", password="x")
        self.assertEqual(menus(admin), [general, ["serveis", "informes", "tauler"]])
        voluntari = User.objects.create_user("vol", password="x")
        permisos.aplicar(voluntari, "voluntariat")
        self.assertEqual(menus(voluntari), [general, []])
        self.assertNotContains(self.client.get(reverse("estoc")), 'class="menu-rol"')

    def test_color_per_defecte(self):
        self.client.force_login(User.objects.create_superuser("cap", password="x"))
        Configuracio.objects.update_or_create(pk=Configuracio.actual().pk, defaults={"color_principal": "#aa0000"})
        self.assertContains(self.client.get(reverse("tauler_general")), 'data-color="#2f6b45"')
        self.assertNotContains(self.client.get(reverse("tauler_tenda")), "color-defecte")

    def test_configuracio(self):
        r = self.client.post(reverse("tauler_general"), {
            "seccio": "config", "nom_programa": "Rebost", "nom_entitat": "Prova", "color_principal": "#aa0000"})
        self.assertRedirects(r, reverse("tauler_general"))
        r = self.client.post(reverse("tauler_tenda"), {
            "seccio": "config", "llindar_tram": 3, "avis_poc_estoc": 2, "amagar_no_disponibles": "on",
            "limitar_estoc": "on"})
        self.assertRedirects(r, reverse("tauler_tenda"))
        c = Configuracio.actual()
        self.assertEqual((c.limitar_estoc, c.limitar_maxim), (True, False))
        dades = self.client.get(reverse("botiga", args=[self.hab.pk])).context["dades"]
        self.assertEqual((dades["limitar_estoc"], dades["limitar_maxim"]), (True, False))
        r = self.client.post(reverse("tauler_cataleg"), {
            "seccio": "config", "dies_esgota_rapid": 10, "dies_cobertura_compra": 20, "origens": "Donació\nMercat"})
        self.assertRedirects(r, reverse("tauler_cataleg"))
        c = Configuracio.actual()
        self.assertEqual((c.llindar_tram, c.llista_origens(), c.color_principal, c.infants_compten),
                         (3, ["Donació", "Mercat"], "#aa0000", False))
        self.assertEqual(c.nom_entitat, "Prova")  # una pàgina no toca els camps de les altres
        self.assertContains(self.client.get(reverse("inici")), "Rebost")
        self.assertTrue(Activitat.objects.filter(tipus=Activitat.CONFIGURACIO).exists())
        self.assertRedirects(self.client.get("/configuracio/"), reverse("tauler_general"),
                             fetch_redirect_response=False)
        # Trams de punts
        r = self.client.post(reverse("serveis_trams"), { "trams-TOTAL_FORMS": 3, "trams-INITIAL_FORMS": 2,
            "trams-0-id": TramPunts.objects.all()[0].pk, "trams-0-persones_min": 1, "trams-0-persones_max": 2,
            "trams-0-punts": 50,
            "trams-1-id": TramPunts.objects.all()[1].pk, "trams-1-persones_min": 3, "trams-1-persones_max": 4,
            "trams-1-punts": 70,
            "trams-2-persones_min": 5, "trams-2-persones_max": 99, "trams-2-punts": 90})
        self.assertRedirects(r, reverse("serveis_trams"))
        self.assertEqual(list(TramPunts.objects.values_list("punts", flat=True)), [50, 70, 90])


class TaulerTest(Base):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_superuser("cap", password="prova12345")
        self.client.force_login(self.admin)

    def test_usuaris(self):
        r = self.client.post(reverse("tauler_usuari_nou"), {
            "username": "anna", "first_name": "Anna", "last_name": "", "is_active": "on", "rol": "voluntariat",
            "permisos": ["tenda", "calendari", "estoc"],
            "contrasenya1": "Cistella-Verda-42", "contrasenya2": "Cistella-Verda-42"})
        self.assertRedirects(r, reverse("tauler_usuaris"))
        anna = User.objects.get(username="anna")
        self.assertTrue(anna.check_password("Cistella-Verda-42"))
        self.assertEqual(list(anna.groups.values_list("name", flat=True)), ["Voluntariat"])
        self.assertFalse(anna.is_staff or anna.is_superuser)
        self.assertTrue(anna.has_perm("rebost.add_lliurament") and anna.has_perm("rebost.view_cita"))
        self.assertFalse(anna.has_perm("rebost.add_movimentestoc"))  # «entrades» no s'ha marcat
        self.assertEqual(sorted(permisos.interruptors_de(anna)), ["calendari", "estoc", "tenda"])
        # Contrasenyes que no coincideixen
        r = self.client.post(reverse("tauler_usuari", args=[anna.pk]), {
            "username": "anna", "first_name": "Anna", "is_active": "on", "rol": "voluntariat",
            "contrasenya1": "Una-Altra-77", "contrasenya2": "diferent"})
        self.assertEqual(r.status_code, 200)
        # Passar-la a Serveis Socials, desactivada, sense canviar la contrasenya
        r = self.client.post(reverse("tauler_usuari", args=[anna.pk]), {
            "username": "anna", "first_name": "Anna", "rol": "serveis", "permisos": ["families", "cites"],
            "tema": "fosc"})
        self.assertRedirects(r, reverse("tauler_usuaris"))
        anna = User.objects.get(pk=anna.pk)
        # L'administració també pot triar l'aparença d'una altra persona
        from .models import Preferencies
        self.assertEqual(Preferencies.tema_de(anna), "fosc")
        self.assertContains(self.client.get(reverse("tauler_usuari", args=[anna.pk])),
                            '<option value="fosc" selected>')
        self.assertFalse(anna.is_active)
        self.assertTrue(anna.check_password("Cistella-Verda-42"))
        self.assertEqual(list(anna.groups.values_list("name", flat=True)), ["Serveis Socials"])
        self.assertEqual(sorted(permisos.interruptors_de(anna)), ["calendari", "cites", "families", "marcar_cites"])
        # Ningú no es pot desactivar, treure d'administrador ni esborrar a si mateix
        self.client.post(reverse("tauler_usuari", args=[self.admin.pk]), {"username": "cap", "rol": "voluntariat"})
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active and self.admin.is_superuser)
        self.client.post(reverse("tauler_usuari_esborrar", args=[self.admin.pk]))
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())
        self.client.post(reverse("tauler_usuari_esborrar", args=[anna.pk]))
        self.assertFalse(User.objects.filter(username="anna").exists())
        self.assertEqual(Activitat.objects.filter(tipus=Activitat.USUARI).count(), 3)

    def test_no_admin_no_fa_admins(self):
        gestor = User.objects.create_user("gestor", password="prova12345")
        permisos.aplicar(gestor, permisos.PERSONALITZAT, ["administrar"])
        self.client.force_login(gestor)
        r = self.client.post(reverse("tauler_usuari_nou"), {
            "username": "nou", "is_active": "on", "rol": "administrador",
            "contrasenya1": "Cistella-Verda-42", "contrasenya2": "Cistella-Verda-42"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username="nou").exists())
        # i no es pot treure a si mateix el permís de gestionar usuaris
        r = self.client.post(reverse("tauler_usuari", args=[gestor.pk]), {
            "username": "gestor", "rol": "personalitzat", "permisos": ["tenda"]})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(User.objects.get(pk=gestor.pk).has_perm("rebost.administrar"))

    def test_permisos(self):
        voluntari = User.objects.create_user("vol", password="prova12345")
        self.client.force_login(voluntari)
        self.assertRedirects(self.client.get(reverse("tauler")), reverse("inici"), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("inici")), reverse("sense_permisos"))
        permisos.aplicar(voluntari, "voluntariat")
        r = self.client.get(reverse("inici"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'href="' + reverse("tauler") + '"')
        self.assertNotContains(r, 'href="' + reverse("serveis") + '"')
        gestio = User.objects.create_user("ges", password="prova12345")
        gestio.user_permissions.add(Permission.objects.get(codename="change_configuracio"))
        self.client.force_login(gestio)
        r = self.client.get(reverse("tauler"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, reverse("tauler_usuaris"))
        self.assertRedirects(self.client.get(reverse("tauler_usuaris")), reverse("tauler"),
                             fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("tauler_copies")), reverse("tauler"),
                             fetch_redirect_response=False)

    def test_copies_i_clau(self):
        with tempfile.TemporaryDirectory() as carpeta, self.settings(COPIES_DIR=carpeta):
            r = self.client.post(reverse("tauler_copies"), {"accio": "fer"})
            self.assertRedirects(r, reverse("tauler_copies"))
            noms = [f.name for f in Path(carpeta).iterdir()]
            self.assertEqual(len(noms), 1)
            r = self.client.get(reverse("tauler_copia_descarregar", args=[noms[0]]))
            self.assertEqual(r.status_code, 200)
            r.close()
            self.assertEqual(self.client.get(reverse("tauler_copia_descarregar", args=["x.sqlite3"])).status_code, 404)
            self.client.post(reverse("tauler_copia_esborrar", args=[noms[0]]))
            self.assertEqual(list(Path(carpeta).iterdir()), [])
        # La clau només es descarrega confirmant-ho
        self.assertRedirects(self.client.post(reverse("tauler_clau_descarregar")), reverse("tauler_xifratge"))
        r = self.client.post(reverse("tauler_clau_descarregar"), {"entes": "1"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r["Content-Disposition"])

    def test_activitat_sense_dades_personals(self):
        self.client.post(reverse("habitatge_editar", args=[self.hab.pk]), {
            "codi": "001", "nom_principal": "Marta Secreta", "adults": 1, "seniors": 0, "nens": 0, "infants": 0,
            "periodicitat_mesos": 1, "data_inici_periode": "2026-01-01", "actiu": "on"})
        a = Activitat.objects.get(tipus=Activitat.FAMILIA)
        self.assertIn("001", a.descripcio)
        self.assertNotIn("Marta", a.descripcio)
        self.assertNotContains(self.client.get(reverse("tauler_activitat")), "Marta")

    def test_entrada_queda_registrada(self):
        User.objects.create_user("nou", password="Una-Prova-Llarga-9")
        self.client.logout()
        self.client.post(reverse("login"), {"username": "nou", "password": "Una-Prova-Llarga-9"})
        self.assertTrue(Activitat.objects.filter(tipus=Activitat.ENTRADA, nom_usuari="nou").exists())


class TresVistesTest(Base):
    """Administrador, voluntariat i Serveis Socials veuen pantalles diferents."""

    def setUp(self):
        super().setUp()
        config = Configuracio.actual()
        config.dies_atencio = "1,2,3,4,5"
        config.hora_obertura, config.hora_tancament = datetime.time(10, 0), datetime.time(11, 0)
        config.minuts_cita = 30
        config.save()
        self.vol = User.objects.create_user("vol", password="prova12345")
        permisos.aplicar(self.vol, "voluntariat")
        self.ss = User.objects.create_user("ss", password="prova12345")
        permisos.aplicar(self.ss, "serveis")

    def test_resum_de_la_familia_segons_el_rol(self):
        self.hab.telefon = "600111222"
        self.hab.save()
        resum, cistella = (reverse(n, args=[self.hab.pk]) for n in ("familia_resum", "botiga"))
        fitxa = reverse("habitatge_detall", args=[self.hab.pk])
        self.assertEqual(self.client.get(resum).status_code, 302)  # sense sessió

        # Voluntariat: la cistella, però ni el telèfon ni la fitxa
        self.client.force_login(self.vol)
        r = self.client.get(resum)
        self.assertContains(r, cistella)
        self.assertContains(r, "Properes cites")
        self.assertNotContains(r, "600111222")
        self.assertNotContains(r, fitxa)
        # Serveis Socials: el telèfon i la fitxa, però no la cistella
        self.client.force_login(self.ss)
        r = self.client.get(resum)
        self.assertContains(r, "600111222")
        self.assertContains(r, fitxa)
        self.assertNotContains(r, cistella)
        self.assertContains(self.client.get(reverse("inici"), {"q": "001"}), f'data-triada="{resum}"')
        # Només estoc: ni el cercador ni el resum
        magatzem = User.objects.create_user("mag", password="x")
        permisos.aplicar(magatzem, "voluntariat", ["estoc"])
        self.client.force_login(magatzem)
        self.assertEqual(self.client.get(resum).status_code, 403)
        self.assertNotContains(self.client.get(reverse("inici"), {"q": "001"}), 'id="resultats-hab"')

        # Els noms de les cites d'avui i de les que cal revisar també obren el resum, i els botons hi continuen
        self.client.force_login(self.ss)
        r = self.client.get(reverse("inici"))
        self.assertContains(r, f'class="nom-familia" data-familia="{resum}"', count=1)  # cal revisar
        Cita.objects.create(habitatge=self.hab, data_hora=timezone.now())
        self.assertContains(self.client.get(reverse("inici")), f'class="nom-familia" data-familia="{resum}"', count=1)
        self.client.force_login(self.vol)
        r = self.client.get(reverse("inici"))
        self.assertContains(r, f'class="nom-familia" data-familia="{resum}"', count=1)
        self.assertContains(r, f'<a class="boto petit" href="{cistella}">Atendre</a>')
        # Amb el calendari però sense tenda ni famílies, el nom és només text
        permisos.aplicar(magatzem, "voluntariat", ["calendari"])
        self.client.force_login(User.objects.get(pk=magatzem.pk))
        r = self.client.get(reverse("inici"))
        self.assertContains(r, self.hab.nom_principal)
        self.assertNotContains(r, "data-familia=")

        # Una família inactiva: Serveis Socials la veu, la tenda no
        self.hab.actiu = False
        self.hab.save()
        self.client.force_login(self.vol)
        self.assertEqual(self.client.get(resum).status_code, 403)
        r = self.client.get(reverse("inici"), {"q": "001"})
        self.assertContains(r, "Inactiu")
        self.assertNotContains(r, resum)
        self.client.force_login(self.ss)
        self.assertContains(self.client.get(resum), "Inactiu")

    def test_voluntariat(self):
        self.client.force_login(self.vol)
        self.assertEqual(self.client.get(reverse("inici")).status_code, 200)
        self.assertEqual(self.client.get(reverse("calendari")).status_code, 200)
        for nom in ("serveis", "habitatges", "serveis_calendari", "tauler"):
            self.assertEqual(self.client.get(reverse(nom)).status_code, 302, nom)

    def test_serveis_socials(self):
        self.client.force_login(self.ss)
        r = self.client.get(reverse("inici"))
        self.assertContains(r, "Famílies actives")
        self.assertNotContains(r, "obrir l'expedient d'una família")  # sense la tenda
        for nom in ("serveis", "habitatges", "serveis_cites_families", "serveis_targetes", "serveis_calendari",
                    "serveis_horaris", "serveis_trams", "exportar_habitatges"):
            self.assertEqual(self.client.get(reverse(nom)).status_code, 200, nom)
        self.assertEqual(self.client.get(reverse("habitatge_detall", args=[self.hab.pk])).status_code, 200)
        for nom in ("estoc", "entrada_estoc", "informes", "tauler", "etiquetes_productes"):
            self.assertEqual(self.client.get(reverse(nom)).status_code, 302, nom)
        r = self.client.get(reverse("botiga", args=[self.hab.pk]))
        self.assertEqual(r.status_code, 302)

    def test_cites_mensuals_i_calendari(self):
        self.client.force_login(self.ss)
        dilluns = timezone.localdate() + datetime.timedelta(days=7 - timezone.localdate().weekday())
        r = self.client.post(reverse("cita_repetir", args=[self.hab.pk]), {
            "data": dilluns.isoformat(), "hora": "10:00", "mesos": 3, "mode": "setmana"})
        self.assertRedirects(r, reverse("habitatge_detall", args=[self.hab.pk]) + "#cites",
                             fetch_redirect_response=False)
        dates = [timezone.localtime(x.data_hora) for x in Cita.objects.filter(habitatge=self.hab)]
        self.assertEqual(len(dates), 3)
        self.assertTrue(all(d.isoweekday() == 1 and d.hour == 10 for d in dates))
        self.assertEqual(len({(d.year, d.month) for d in dates}), 3)
        # Tornar-ho a fer no duplica els mesos que ja tenen cita
        self.client.post(reverse("cita_repetir", args=[self.hab.pk]), {
            "data": dilluns.isoformat(), "hora": "10:30", "mesos": 3, "mode": "dia"})
        self.assertEqual(Cita.objects.filter(habitatge=self.hab).count(), 3)
        # El calendari (Serveis Socials i voluntariat) les mostra
        r = self.client.get(reverse("serveis_calendari"), {"any": dilluns.year, "mes": dilluns.month,
                                                           "dia": dilluns.isoformat()})
        self.assertContains(r, '<b class="codi-hab">001</b> Prova')
        self.client.force_login(self.vol)
        r = self.client.get(reverse("calendari"), {"any": dilluns.year, "mes": dilluns.month, "dia": dilluns.isoformat()})
        self.assertContains(r, '<b class="codi-hab">001</b> Prova')
        self.assertContains(r, "Atendre")
        self.assertNotContains(r, reverse("cita_editar", args=[Cita.objects.first().pk]))

    def test_revisio_segons_les_cites(self):
        """Cal revisar una família quan no té cap cita d'avui endavant (sense cap data escrita a mà)."""
        avui = timezone.localdate()
        lluny = avui + datetime.timedelta(days=100)
        h2 = Habitatge.objects.create(codi="002", nom_principal="Família Dos", adults=1,
                                      data_inici_periode=datetime.date(2026, 1, 1))
        Habitatge.objects.create(codi="003", nom_principal="Inactiva", adults=1, actiu=False,
                                 data_inici_periode=datetime.date(2026, 1, 1))
        a_les_10 = lambda d: timezone.make_aware(datetime.datetime.combine(d, datetime.time(10)))
        Cita.objects.create(habitatge=self.hab, data_hora=a_les_10(avui - datetime.timedelta(days=30)))
        Cita.objects.create(habitatge=self.hab, data_hora=a_les_10(lluny))
        # Ni una cita anul·lada ni una de passada compten
        Cita.objects.create(habitatge=h2, data_hora=a_les_10(lluny), estat=Cita.ANULLADA)
        Cita.objects.create(habitatge=h2, data_hora=a_les_10(avui - datetime.timedelta(days=1)))

        self.assertFalse(self.hab.cal_revisio)
        self.assertEqual(self.hab.fi_cites, lluny)  # encara que no en tingui cap el mes vinent
        self.assertTrue(Habitatge.objects.get(pk=h2.pk).cal_revisio)
        self.assertEqual(list(Habitatge.per_revisar().values_list("codi", flat=True)), ["002"])
        families = {h.codi: h for h in Habitatge.amb_cites(Habitatge.objects.all())}
        self.assertEqual(len(families["001"].cites_properes()), 1)
        self.assertFalse(families["003"].cal_revisio)  # les inactives no

        self.client.force_login(self.ss)
        r = self.client.get(reverse("serveis_cites_families"))
        self.assertEqual([h.codi for h in r.context["revisar"]], ["002"])
        self.assertEqual([h.codi for h in r.context["al_dia"]], ["001"])
        self.assertNotContains(r, "Inactiva")
        r = self.client.get(reverse("habitatges"), {"filtre": "revisio"})
        self.assertEqual([f["h"].codi for f in r.context["files"]], ["002"])
        self.assertContains(self.client.get(reverse("habitatge_detall", args=[h2.pk])), "Cal revisar l'expedient")
        # L'adreça antiga de les revisions porta a la pàgina nova
        self.assertRedirects(self.client.get("/serveis/revisions/"), reverse("serveis_cites_families"))

    def test_targetes_amb_les_cites(self):
        dia = timezone.localdate() + datetime.timedelta(days=10)
        Cita.objects.create(habitatge=self.hab, data_hora=timezone.make_aware(
            datetime.datetime.combine(dia, datetime.time(11, 15))))
        self.client.force_login(self.ss)
        r = self.client.get(reverse("serveis_targetes"))
        self.assertContains(r, '<article class="targ"', count=1)
        self.assertContains(r, f'{dia.day}/{dia.month}')
        self.assertContains(r, "11:15")
        self.assertContains(r, 'data-opcio="nomesamb"')
        self.client.force_login(self.vol)
        self.assertEqual(self.client.get(reverse("serveis_targetes")).status_code, 302)

    def test_finalitzar_marca_la_cita_atesa_i_no_presentada(self):
        ara = timezone.now()
        cita = Cita.objects.create(habitatge=self.hab, data_hora=ara)
        self.client.force_login(self.vol)
        l = Lliurament.objects.create(habitatge=self.hab, voluntari=self.vol)
        l.posar_quantitat(self.llet, 1)
        self.client.post(reverse("botiga_finalitzar", args=[l.pk]))
        cita.refresh_from_db()
        self.assertEqual((cita.estat, cita.lliurament_id), (Cita.ATESA, l.pk))
        altra = Cita.objects.create(habitatge=self.hab, data_hora=ara + datetime.timedelta(days=1))
        self.client.post(reverse("cita_marcar", args=[altra.pk]), {"estat": "no_presentada"})
        altra.refresh_from_db()
        self.assertEqual(altra.estat, Cita.NO_PRESENTADA)

    def test_horaris(self):
        self.client.force_login(self.ss)
        r = self.client.post(reverse("serveis_horaris"), {
            "dies": ["2", "4"], "hora_obertura": "17:00", "hora_tancament": "19:00",
            "minuts_cita": 20})
        self.assertRedirects(r, reverse("serveis_horaris"))
        config = Configuracio.actual()
        self.assertEqual(config.llista_dies_atencio(), [2, 4])
        dimarts = datetime.date(2026, 12, 1)
        self.assertEqual(len(cites.franges(config, dimarts)), 6)
        self.assertEqual(cites.franges(config, dimarts + datetime.timedelta(days=1)), [])

    def test_moltes_families_a_la_mateixa_hora(self):
        altres = [Habitatge.objects.create(codi=f"0{n}", nom_principal=f"Família {n}", adults=1,
                                           data_inici_periode=datetime.date(2026, 1, 1)) for n in range(10, 20)]
        dilluns = timezone.localdate() + datetime.timedelta(days=7 - timezone.localdate().weekday())
        self.client.force_login(self.ss)
        r = self.client.post(reverse("cita_nova"), {
            "data": dilluns.isoformat(), "hora": "10:00",
            "habitatge": [self.hab.pk] + [h.pk for h in altres]})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Cita.objects.filter(data_hora__date=dilluns).count(), 11)
        # Tornar-les a afegir el mateix dia no les duplica; també es poden posar per codi
        self.client.post(reverse("cita_nova"), {"data": dilluns.isoformat(), "hora": "10:30", "codi": "001, 010"})
        self.assertEqual(Cita.objects.filter(data_hora__date=dilluns).count(), 11)
        self.assertEqual(cites.avisos_cita(Configuracio.actual(),
                                           timezone.make_aware(datetime.datetime.combine(dilluns, datetime.time(10)))), [])
        # El calendari les mostra agrupades per hora, amb el formulari per afegir-ne més
        r = self.client.get(reverse("serveis_calendari"), {"any": dilluns.year, "mes": dilluns.month,
                                                           "dia": dilluns.isoformat()})
        self.assertContains(r, "11 famílies")
        self.assertContains(r, 'id="families-triar"')

    def test_mode_fosc(self):
        admin = User.objects.create_superuser("adm", password="prova12345")
        self.client.force_login(admin)
        self.assertNotContains(self.client.get(reverse("tauler_general")), 'data-tema="fosc"')
        dades = {"nom_programa": "Espai Rebost", "nom_entitat": "Gelida Solidària", "color_principal": "#2f6b45",
                 "mode_fosc": "on", "seccio": "config"}
        self.client.post(reverse("tauler_general"), dades)
        self.assertTrue(Configuracio.actual().mode_fosc)
        r = self.client.get(reverse("tauler_general"))
        self.assertContains(r, 'data-tema="fosc"')
        self.assertContains(r, 'role="switch"')
        # Qui tria el mode clar per a ella mateixa el manté, encara que el per defecte sigui fosc
        self.client.post(reverse("canviar_tema"), {"tema": "clar"})
        self.assertNotContains(self.client.get(reverse("tauler_general")), 'data-tema="fosc"')

    def test_aparenca_a_tots_els_rols_i_pantalles(self):
        """Totes les persones veuen el selector d'aparença a totes les pantalles que fan servir."""
        rols = {"voluntariat": None, "serveis": None, permisos.ADMINISTRADOR: None, permisos.PERSONALITZAT: []}
        for i, rol in enumerate(rols):
            u = User.objects.create_user(f"rol{i}", password="prova12345")
            permisos.aplicar(u, rol, rols[rol])
            self.client.force_login(u)
            pantalles = ["inici", "calendari", "serveis", "serveis_calendari", "estoc", "lliuraments", "informes",
                         "tauler", "sense_permisos"]
            vistes = 0
            for nom in pantalles:
                r = self.client.get(reverse(nom), follow=True)
                if r.status_code == 200 and r.redirect_chain == []:
                    vistes += 1
                    self.assertContains(r, 'name="tema" value="fosc"', msg_prefix=f"{rol} · {nom}")
            r = self.client.get(reverse("botiga", args=[self.hab.pk]), follow=True)
            if r.redirect_chain == []:
                self.assertContains(r, 'name="tema" value="fosc"', msg_prefix=f"{rol} · botiga")
            self.assertGreater(vistes, 0, rol)

    def test_aparenca_de_cada_persona(self):
        """Qualsevol persona (sense cap permís especial) pot triar clar, fosc o automàtic per a ella mateixa."""
        from .models import Preferencies
        voluntari = User.objects.create_user("tema_vol", password="prova12345")
        altra = User.objects.create_user("tema_altra", password="prova12345")
        self.client.force_login(voluntari)
        r = self.client.get(reverse("sense_permisos"), follow=True)
        self.assertContains(r, 'name="tema" value="fosc"')
        self.assertNotContains(r, 'data-tema="fosc"')
        # Amb JavaScript: resposta JSON; sense: torna a la pàgina d'on venia
        r = self.client.post(reverse("canviar_tema"), {"tema": "fosc"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json(), {"tema": "fosc"})
        self.assertEqual(Preferencies.tema_de(voluntari), "fosc")
        self.assertContains(self.client.get(reverse("sense_permisos"), follow=True), 'data-tema="fosc"')
        r = self.client.post(reverse("canviar_tema"), {"tema": "automatic", "next": "/estoc/"})
        self.assertRedirects(r, "/estoc/", fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("sense_permisos"), follow=True), 'data-tema-triat="automatic"')
        # No es pot fer servir per redirigir fora del programa, ni amb valors estranys
        r = self.client.post(reverse("canviar_tema"), {"tema": "clar", "next": "https://exemple.com/"})
        self.assertRedirects(r, reverse("inici"), fetch_redirect_response=False)
        self.assertEqual(self.client.post(reverse("canviar_tema"), {"tema": "lila"}).status_code, 400)
        # Cada persona té la seva
        self.assertEqual(Preferencies.tema_de(altra), "")
        # Sense sessió (pantalla d'entrar) es recorda en aquest dispositiu
        self.client.logout()
        self.client.post(reverse("canviar_tema"), {"tema": "fosc"})
        self.assertContains(self.client.get(reverse("login")), 'data-tema="fosc"')

    def test_esborrar_familia_esborra_les_cites(self):
        Cita.objects.create(habitatge=self.hab, data_hora=timezone.now())
        self.hab.esborrar_completament()
        self.assertFalse(Cita.objects.exists())

    def test_dates_mensuals(self):
        d = cites.dates_mensuals(datetime.date(2026, 1, 31), 3, "dia")
        self.assertEqual(d, [datetime.date(2026, 1, 31), datetime.date(2026, 2, 28), datetime.date(2026, 3, 31)])
        d = cites.dates_mensuals(datetime.date(2026, 1, 13), 3, "setmana")  # 2n dimarts
        self.assertEqual(d, [datetime.date(2026, 1, 13), datetime.date(2026, 2, 10), datetime.date(2026, 3, 10)])


class PaginaCaducadaTest(Base):
    """Formularis enviats des d'una pàgina oberta abans de l'última entrada (el testimoni CSRF ha canviat)."""

    def setUp(self):
        super().setUp()
        for nom in ("primera", "segona"):
            User.objects.create_superuser(nom, password="prova12345")
        self.client = Client(enforce_csrf_checks=True)

    def testimoni(self, vista="login"):
        return self.client.get(reverse(vista)).context["csrf_token"]

    def entra(self, nom, testimoni):
        return self.client.post(reverse("login"), {"username": nom, "password": "prova12345",
                                                   "csrfmiddlewaretoken": str(testimoni)})

    def test_entrar_dues_vegades_amb_el_mateix_formulari(self):
        t = self.testimoni()
        self.assertRedirects(self.entra("primera", t), reverse("inici"))
        self.assertRedirects(self.entra("primera", t), reverse("inici"))

    def test_entrar_amb_un_altre_usuari_des_d_una_pagina_vella(self):
        t = self.testimoni()
        self.entra("primera", t)
        r = self.entra("segona", t)  # no s'ha de fer veure que ha entrat «segona»
        self.assertContains(r, "Aquesta pàgina ha caducat", status_code=403)
        self.assertContains(r, "la sessió de <b>primera</b>", status_code=403)

    def test_formulari_d_abans_de_tornar_a_entrar(self):
        self.entra("primera", self.testimoni())
        vell = str(self.testimoni("inici"))
        self.entra("segona", self.testimoni())
        pagina = "http://testserver" + reverse("estoc")
        r = self.client.post(reverse("logout"), {"csrfmiddlewaretoken": vell}, headers={"referer": pagina})
        self.assertContains(r, f'href="{pagina}"', status_code=403)
        r = self.client.post(reverse("logout"), {"csrfmiddlewaretoken": vell},
                             headers={"referer": "http://un-altre-lloc.example/"})
        self.assertNotContains(r, "un-altre-lloc", status_code=403)

    def test_sense_galetes(self):
        r = Client(enforce_csrf_checks=True).post(reverse("login"), {"username": "primera"})
        self.assertContains(r, "galetes", status_code=403)

    def test_la_cistella_rep_un_text_que_pot_mostrar(self):
        self.entra("primera", self.testimoni())
        r = self.client.post(reverse("canviar_tema"), "{}", content_type="application/json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("ha caducat", r.json()["error"])


class ExcelTest(Base):
    def test_exportar_families_a_excel(self):
        import io
        from .excel import llegir_full
        self.hab.nom_suplent = "Suplent <&> Prova"
        self.hab.halal = True
        self.hab.save()
        self.client.force_login(User.objects.create_superuser("prova", password="prova12345"))
        r = self.client.get(reverse("exportar_habitatges_xlsx"))
        self.assertEqual(r.status_code, 200)
        self.assertIn(".xlsx", r["Content-Disposition"])
        files = llegir_full(io.BytesIO(r.content))
        self.assertEqual(files[0][:3], ["Codi", "Nom principal", "Nom suplent"])
        self.assertEqual(files[1][:6], ["001", "Prova", "Suplent <&> Prova", None, "Sí", "2"])
        self.assertEqual(files[1][10], "Sí")  # halal

    def test_separar_noms_titular_i_suplent(self):
        from .management.commands.importar_families import separar_noms
        casos = {
            "Abad Pere": ("Abad Pere", ""),
            "Bosch Clara / Marc": ("Bosch Clara", "Bosch Marc"),
            "Mas Serra Joan Josep/ Laura": ("Mas Serra Joan Josep", "Mas Serra Laura"),
            "Camps  Oriol/ Pau": ("Camps Oriol", "Camps Pau"),
            "Vidal/ Riera Rosa i Jordi": ("Vidal Rosa", "Riera Jordi"),
            "Puig/Soler Marta/Núria": ("Puig Marta", "Soler Núria"),
            "Ferrer Vila Rosa i Jordi": ("Ferrer Vila Rosa", "Ferrer Vila Jordi"),
            "Roca Montserrat del Pilar": ("Roca Montserrat del Pilar", ""),
        }
        for text, esperat in casos.items():
            self.assertEqual(separar_noms(text), esperat, text)

    def test_importar_i_actualitzar_families(self):
        from io import StringIO
        from django.core.management import call_command
        from .excel import escriure_xlsx
        columnes = [(t, 10, tipus) for t, tipus in [
            ("Telèfon", "text"), ("Cognom, Nom 1", "text"), ("Cognom, Nom 2", "text"),
            ("Menors (0-3 anys)", "enter"), ("Menors (4-12 anys)", "enter"), ("Adults (13-65)", "enter"),
            ("Sèniors (>65)", "enter"), ("Punts disponibles", "enter"), ("Tècnic Referent", "text"),
            ("Observacions", "text")]]
        fitxer = Path(tempfile.mkdtemp()) / "llista.xlsx"

        def importa(files):
            fitxer.write_bytes(escriure_xlsx("Directori Usuaris", columnes, files))
            call_command("importar_families", str(fitxer), stdout=StringIO())

        importa([["600 000 001", "Puig, Marta", "Soler, Núria", None, None, 1, 1, None, "Referent", None]])
        h = Habitatge.objects.get(codi="002")  # el 001 ja hi és (Base)
        self.assertEqual((h.nom_principal, h.nom_suplent, h.adults, h.seniors, h.punts_periode),
                         ("Puig Marta", "Soler Núria", 1, 1, 500))
        # Canvia el nom (es troba pel telèfon), el suplent i les persones: els punts suggerits es recalculen
        importa([["600000001", "Puig Marta Elena", "Soler Núria", 1, 1, 2, 1, None, "Referent", "Nota"]])
        h.refresh_from_db()
        self.assertEqual((h.nom_principal, h.adults, h.seniors, h.nens, h.infants, h.punts_periode, h.comentaris),
                         ("Puig Marta Elena", 2, 1, 1, 1, 700, "Nota"))
        # Punts posats a mà: només canvien amb --recalcular-punts
        Habitatge.objects.filter(pk=h.pk).update(punts_periode=999)
        importa([["600000001", "Puig Marta Elena", "Soler Núria", 1, 1, 2, 1, None, "Referent", "Nota"]])
        h.refresh_from_db()
        self.assertEqual(h.punts_periode, 999)
        call_command("importar_families", str(fitxer), "--recalcular-punts", stdout=StringIO())
        h.refresh_from_db()
        self.assertEqual(h.punts_periode, 700)
        self.assertEqual(Habitatge.objects.count(), 2)
