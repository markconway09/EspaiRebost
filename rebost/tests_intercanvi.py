"""Proves d'exportar i importar (totes les dades en un Excel). Totes les dades són inventades."""

import datetime
import io
import tempfile
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import Permission, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import copia_xifrada, intercanvi, permisos
from .excel import escriure_llibre, llegir_full
from .models import (Activitat, Categoria, Cita, Configuracio, Habitatge, Lliurament, MovimentEstoc, Preferencies,
                     Producte, TramPunts)


def _dades():
    cat = Categoria.objects.create(codi="QA", nom="Conserves", descripcio="Pots i llaunes", ordre=10, color="#aa5500")
    Categoria.objects.create(codi="QB", nom="Esmorzar", ordre=20)
    p = Producte.objects.create(codi="QA01", categoria=cat, nom="Cigrons", unitat="pot de 400 g", punts=Decimal("1.5"),
                                max_petit=0, max_gran=None, estoc_minim=4, conte_gluten=True, es_halal=True,
                                alergens="sèsam", codi_barres="8400000000017")
    MovimentEstoc.registrar(p, MovimentEstoc.ENTRADA, 12)
    Habitatge.objects.create(codi="001", nom_principal="Ferrer Pons Anna", nom_suplent="Ferrer Pons Joan",
                             telefon="600 000 001", adults=2, nens=1, infants=1, halal=True, alergies="ou",
                             periodicitat_mesos=2, data_inici_periode=datetime.date(2026, 3, 1),
                             data_revisio=datetime.date(2027, 1, 15), comentaris="Línia 1\nLínia 2")
    Habitatge.objects.create(codi="002", nom_principal="Roca Vila Pere", adults=1, punts_periode=99, actiu=False,
                             data_inici_periode=datetime.date(2026, 1, 1))


def _fitxer(contingut, nom="dades.xlsx"):
    return SimpleUploadedFile(nom, contingut, content_type="application/octet-stream")


class InstallacioBuidaTest(TestCase):
    def test_no_hi_ha_cap_cataleg_al_codi(self):
        call_command("carregar_dades_inicials", stdout=io.StringIO())
        self.assertFalse(Categoria.objects.exists())
        self.assertFalse(Producte.objects.exists())
        self.assertTrue(TramPunts.objects.exists())


class IntercanviTest(TestCase):
    def setUp(self):
        _dades()

    def _instantania(self):
        return (
            [(c.codi, c.nom, c.descripcio, c.ordre, c.color) for c in Categoria.objects.order_by("codi")],
            [(p.codi, p.categoria.codi, p.nom, p.unitat, p.codi_barres, p.punts, p.max_petit, p.max_gran,
              p.estoc_minim, p.conte_gluten, p.conte_lactosa, p.es_halal, p.alergens, p.actiu, p.estoc)
             for p in Producte.objects.order_by("codi")],
            [(h.codi, h.nom_principal, h.nom_suplent, h.telefon, h.actiu, h.adults, h.seniors, h.nens, h.infants,
              h.halal, h.celiac, h.lactosa, h.alergies, h.punts_periode, h.periodicitat_mesos,
              h.data_inici_periode, h.data_revisio, h.comentaris) for h in Habitatge.objects.order_by("codi")],
        )

    def test_exportar_i_tornar_a_importar_en_una_installacio_buida(self):
        abans = self._instantania()
        contingut, comptes = intercanvi.exporta()
        self.assertEqual({k: comptes[k] for k in ("Famílies", "Categories", "Productes", "Moviments d'estoc")},
                         {"Famílies": 2, "Categories": 2, "Productes": 1, "Moviments d'estoc": 1})
        # Instal·lació nova: sense res
        MovimentEstoc.objects.all().delete()
        Producte.objects.all().delete()
        Categoria.objects.all().delete()
        Habitatge.objects.all().delete()

        pla = intercanvi.analitza(io.BytesIO(contingut))
        self.assertEqual(pla.errors, [])
        resum = {s.titol: (len(s.nous), len(s.modificats)) for s in pla.seccions}
        self.assertEqual({k: resum[k] for k in ("Categories", "Productes", "Famílies", "Moviments d'estoc")},
                         {"Categories": (2, 0), "Productes": (1, 0), "Famílies": (2, 0), "Moviments d'estoc": (1, 0)})
        self.assertEqual(resum["Trams de punts"], (0, 0))
        self.assertFalse(Producte.objects.exists(), "analitzar no ha de desar res")
        intercanvi.aplica(pla, None, "dades.xlsx")
        self.assertEqual(self._instantania(), abans)

        # Tornar-lo a importar no canvia res
        pla = intercanvi.analitza(io.BytesIO(contingut))
        self.assertFalse(pla.hi_ha_canvis)

    def test_copia_completa(self):
        """Usuaris, aparença, configuració, trams, cites, lliuraments, moviments i activitat: tot torna igual."""
        u = User.objects.create_user("voluntaria", password="una-contrasenya-llarga", first_name="Marta",
                                     email="marta@example.org")
        permisos.aplicar(u, "voluntariat")
        Preferencies.objects.create(usuari=u, tema="fosc")
        User.objects.create_superuser("cap", password="una-altra-contrasenya")
        config = Configuracio.actual()
        config.nom_entitat, config.minuts_cita, config.families_per_hora = "Entitat de prova", 20, 3
        config.save()
        TramPunts.objects.all().delete()
        TramPunts.objects.create(persones_min=1, persones_max=3, punts=40)
        TramPunts.objects.create(persones_min=4, persones_max=20, punts=70)
        hab = Habitatge.objects.get(codi="001")
        hab.punts_periode = 500
        hab.save()
        p = Producte.objects.get(codi="QA01")
        p.max_petit = None
        p.save()
        lliu = Lliurament.objects.create(habitatge=hab, voluntari=u)
        lliu.posar_quantitat(p, 15)  # més del que hi ha: l'estoc queda a -3 i cal recomptar
        lliu.finalitzar(usuari=u)
        Cita.objects.create(habitatge=hab, data_hora=timezone.now().replace(microsecond=0), estat=Cita.ATESA,
                            lliurament=lliu, nota="Ve amb la germana", creat_per=u)
        Activitat.registra(u, Activitat.LLIURAMENT, "Ha finalitzat un lliurament de prova")

        def instantania():
            return (
                self._instantania(),
                [(x.username, x.first_name, x.email, x.is_active, x.is_superuser, x.password, permisos.rol_de(x),
                  sorted(x.user_permissions.values_list("codename", flat=True)), Preferencies.tema_de(x))
                 for x in User.objects.order_by("username")],
                [(f.name, getattr(Configuracio.actual(), f.name)) for f in Configuracio._meta.fields],
                list(TramPunts.objects.values_list("persones_min", "persones_max", "punts")),
                [(c.habitatge.codi, c.data_hora, c.estat, c.nota, c.lliurament.data_inici.replace(microsecond=0),
                  c.creat_per.username) for c in Cita.objects.all()],
                [(l.habitatge.codi, l.estat, l.voluntari.username, l.data_inici.replace(microsecond=0),
                  [(li.producte.codi, li.quantitat, li.punts_unitat) for li in l.linies.all()])
                 for l in Lliurament.objects.all()],
                sorted((m.producte.codi, m.tipus, m.quantitat, m.data.replace(microsecond=0), bool(m.lliurament_id))
                       for m in MovimentEstoc.objects.all()),
                list(Producte.objects.values_list("codi", "estoc", "recomptar")),
                sorted((a.data.replace(microsecond=0), a.nom_usuari, a.descripcio) for a in Activitat.objects.all()),
            )

        abans = instantania()
        self.assertEqual(abans[7], [("QA01", -3, True)])
        contingut, comptes = intercanvi.exporta()
        self.assertEqual((comptes["Usuaris"], comptes["Cites"], comptes["Lliuraments"]), (2, 1, 1))

        # Una instal·lació nova, buida
        for model in (Activitat, Cita, MovimentEstoc, Lliurament, Producte, Categoria, Habitatge, Preferencies,
                      TramPunts, Configuracio):
            model.objects.all().delete()
        User.objects.all().delete()

        pla = intercanvi.analitza(io.BytesIO(contingut))
        self.assertEqual(pla.errors, [])
        intercanvi.aplica(pla, None, "copia.xlsx")
        Activitat.objects.filter(descripcio__startswith="Ha importat").delete()
        self.assertEqual(instantania(), abans)
        self.assertTrue(self.client.login(username="voluntaria", password="una-contrasenya-llarga"))

        # Tornar-lo a importar no canvia res
        pla = intercanvi.analitza(io.BytesIO(contingut))
        self.assertEqual(pla.errors, [])
        self.assertFalse(pla.hi_ha_canvis, [(s.titol, s.canvis) for s in pla.seccions if s.canvis])

    def test_no_toca_l_usuari_que_importa(self):
        jo = User.objects.create_superuser("jo", password="la-meva-contrasenya")
        contingut, _ = intercanvi.exporta()
        jo.set_password("una-de-nova-123")
        jo.save()
        pla = intercanvi.analitza(io.BytesIO(contingut), usuari=jo)
        self.assertTrue(any("la vostra contrasenya no es canvia" in a for a in pla.avisos))
        intercanvi.aplica(pla, jo, "x.xlsx")
        self.assertTrue(User.objects.get(username="jo").check_password("una-de-nova-123"))

    def test_actualitza_sense_esborrar_i_avisa_dels_que_no_hi_son(self):
        contingut, _ = intercanvi.exporta()
        fulls = {nom: llegir_full(io.BytesIO(contingut), nom) for nom in ("Famílies", "Productes")}
        families = fulls["Famílies"][:2]           # capçalera + la primera família (falta la 002)
        families[1][4] = "No"                      # Actiu
        families[1][5] = "3"                       # Adults
        families[1][13] = None                     # Punts: en blanc = segons els trams
        productes = fulls["Productes"]
        productes[1][5] = "2,5"                    # Punts per unitat
        productes[1][7] = "0"                      # Màxim gran: de sense límit a 0
        productes[1][14] = "20"                    # Estoc
        capcalera = lambda files: [(t, 10, "text") for t in files[0]]
        nou = escriure_llibre([("Famílies", capcalera(families), families[1:]),
                               ("Productes", capcalera(productes), productes[1:])])

        pla = intercanvi.analitza(io.BytesIO(nou))
        self.assertEqual(pla.errors, [])
        families_s, productes_s = pla.seccions[1], pla.seccions[0]
        self.assertEqual(families_s.absents, ["002 · Roca Vila Pere"])
        self.assertEqual(len(families_s.modificats), 1)
        canvis = {c for c, _, _ in families_s.modificats[0].canvis}
        self.assertEqual(canvis, {"actiu", "adults (13-65)", "punts per període"})
        self.assertEqual({c for c, _, _ in productes_s.modificats[0].canvis},
                         {"punts per unitat", "màxim habitatge gran"})
        intercanvi.aplica(pla, None, "nou.xlsx")

        h = Habitatge.objects.get(codi="001")
        self.assertFalse(h.actiu)
        self.assertEqual(h.adults, 3)
        self.assertEqual(h.punts_periode, TramPunts.punts_per(h.persones_computables))
        self.assertTrue(Habitatge.objects.filter(codi="002").exists())
        p = Producte.objects.get(codi="QA01")
        self.assertEqual((p.punts, p.max_gran, p.estoc), (Decimal("2.5"), 0, 20))
        self.assertTrue(MovimentEstoc.objects.filter(producte=p, tipus=MovimentEstoc.AJUST, quantitat=8).exists())
        self.assertTrue(Activitat.objects.filter(descripcio__startswith="Ha importat el fitxer nou.xlsx").exists())

    def test_sense_estoc_no_toca_l_estoc(self):
        contingut, _ = intercanvi.exporta()
        Producte.objects.filter(codi="QA01").update(estoc=3)
        pla = intercanvi.analitza(io.BytesIO(contingut), amb_estoc=False)
        self.assertEqual(pla.estoc, [])
        self.assertEqual(len(intercanvi.analitza(io.BytesIO(contingut)).estoc), 1)

    def test_errors_no_importen_res(self):
        files = [["QA02", "ZZ", "Llenties", "pot", None, "1", None, None, "0", "potser", "No", "Sí", None, "Sí", "5"]]
        columnes = [(t, 10, "text") for _, t, _, _ in intercanvi.COL_PRODUCTES]
        pla = intercanvi.analitza(io.BytesIO(escriure_llibre([("Productes", columnes, files)])))
        self.assertEqual(len(pla.errors), 2, pla.errors)
        self.assertIn("ZZ", pla.errors[0])
        self.assertIn("potser", pla.errors[1])
        with self.assertRaises(ValueError):
            intercanvi.aplica(pla, None, "x.xlsx")
        self.assertFalse(Producte.objects.filter(codi="QA02").exists())

    def test_fitxer_que_no_es_excel(self):
        pla = intercanvi.analitza(io.BytesIO(b"no soc un excel"))
        self.assertIn("No s'ha pogut llegir", pla.errors[0])

    def test_llistat_de_serveis_socials(self):
        """El llistat que es descarrega des de Serveis Socials també s'importa (periodicitat amb el nom)."""
        self.client.force_login(User.objects.create_superuser("prova", password="prova12345"))
        contingut = self.client.get(reverse("exportar_habitatges_xlsx")).content
        Habitatge.objects.filter(codi="001").update(periodicitat_mesos=1)
        pla = intercanvi.analitza(io.BytesIO(contingut))
        self.assertEqual(pla.errors, [])
        self.assertEqual([c for c, _, _ in pla.seccions[0].modificats[0].canvis], ["periodicitat dels punts"])

    def test_registre_de_serveis_socials(self):
        capcalera = ["Telèfon", "Cognom, Nom 1", "Cognom, Nom 2", "Menors (0-3 anys)", "Menors (4-12 anys)",
                     "Adults (13-65)", "Sèniors (>65)", "Punts disponibles", "Tècnic Referent", "Observacions"]
        files = [["600000001", "Ferrer Pons Anna", "Ferrer Pons Joan", "1", "1", "3", "", "", "Referent", ""],
                 ["600000009", "Serra Mas Laia", "", "", "", "1", "1", "", "Referent", "Celíaca"]]
        contingut = escriure_llibre([("Directori Usuaris", [(t, 10, "text") for t in capcalera], files)])
        pla = intercanvi.analitza(io.BytesIO(contingut))
        self.assertEqual(pla.format, "registre")
        s = pla.seccions[0]
        self.assertEqual((len(s.nous), len(s.modificats), s.absents), (1, 1, ["002 · Roca Vila Pere"]))
        intercanvi.aplica(pla, None, "registre.xlsx")
        self.assertEqual(Habitatge.objects.get(codi="001").adults, 3)
        nova = [h for h in Habitatge.objects.all() if "Laia" in h.nom_principal]  # el nom és xifrat
        self.assertEqual(len(nova), 1)
        self.assertTrue(nova[0].celiac)


class CopiaXifradaTest(TestCase):
    def test_xifra_i_desxifra(self):
        xifrat = copia_xifrada.xifra(b"dades de prova", "secreta123")
        self.assertTrue(xifrat.startswith(copia_xifrada.CAPCALERA))
        self.assertNotIn(b"dades de prova", xifrat)
        self.assertEqual(copia_xifrada.desxifra(xifrat, "secreta123"), b"dades de prova")
        self.assertNotEqual(xifrat, copia_xifrada.xifra(b"dades de prova", "secreta123"))  # sal nova cada vegada

    def test_contrasenya_dolenta_o_fitxer_malmes(self):
        xifrat = copia_xifrada.xifra(b"dades de prova", "secreta123")
        with self.assertRaises(copia_xifrada.ErrorCopia):
            copia_xifrada.desxifra(xifrat, "secreta124")
        with self.assertRaises(copia_xifrada.ErrorCopia):
            copia_xifrada.desxifra(xifrat[:-5] + b"AAAAA", "secreta123")
        with self.assertRaises(copia_xifrada.ErrorCopia):
            copia_xifrada.desxifra(b"PK\x03\x04 un excel", "secreta123")

    def test_contrasenya_massa_curta(self):
        with self.assertRaises(copia_xifrada.ErrorCopia):
            copia_xifrada.xifra(b"x", "curta")


@override_settings(DADES_DIR=tempfile.mkdtemp())
class PaginaIntercanviTest(TestCase):
    def setUp(self):
        _dades()
        self.client.force_login(User.objects.create_superuser("admin2", password="prova12345"))
        self.url = reverse("tauler_intercanvi")

    def test_cal_ser_administrador(self):
        self.client.force_login(User.objects.create_user("voluntari2", password="prova12345"))
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)

    def test_exportar_en_excel_sense_xifrar(self):
        r = self.client.post(self.url, {"accio": "exportar", "format": "excel"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("espai_rebost_dades_", r["Content-Disposition"])
        self.assertIn(".xlsx", r["Content-Disposition"])
        self.assertEqual(llegir_full(io.BytesIO(r.content), "Productes")[1][0], "QA01")

    def test_exportar_xifrat(self):
        r = self.client.post(self.url, {"accio": "exportar", "contrasenya": "secreta123", "contrasenya2": "secreta123"})
        self.assertEqual(r.status_code, 200)
        self.assertIn(".rebost", r["Content-Disposition"])
        self.assertNotIn(b"Ferrer Pons", r.content)
        self.assertNotIn(b"QA01", r.content)
        excel = copia_xifrada.desxifra(r.content, "secreta123")
        self.assertEqual(llegir_full(io.BytesIO(excel), "Productes")[1][0], "QA01")

    def test_exportar_xifrat_demana_una_bona_contrasenya(self):
        r = self.client.post(self.url, {"accio": "exportar", "contrasenya": "curta", "contrasenya2": "curta"},
                             follow=True)
        self.assertContains(r, "com a mínim 8 caràcters")
        r = self.client.post(self.url, {"accio": "exportar", "contrasenya": "secreta123", "contrasenya2": "altra1234"},
                             follow=True)
        self.assertContains(r, "no coincideixen")
        r = self.client.post(self.url, {"accio": "exportar"}, follow=True)
        self.assertContains(r, "com a mínim 8 caràcters")

    def test_importar_fitxer_xifrat(self):
        xifrat = copia_xifrada.xifra(intercanvi.exporta()[0], "secreta123")
        Producte.objects.filter(codi="QA01").update(nom="Canviat")
        r = self.client.post(self.url, {"accio": "analitzar", "contrasenya": "secreta123",
                                        "fitxer": _fitxer(xifrat, "copia.rebost")}, follow=True)
        self.assertContains(r, "importarà de <code>copia.rebost</code>")
        self.assertContains(r, "Canviat → <b>Cigrons</b>")

    def test_importar_fitxer_xifrat_amb_contrasenya_dolenta(self):
        xifrat = copia_xifrada.xifra(intercanvi.exporta()[0], "secreta123")
        r = self.client.post(self.url, {"accio": "analitzar", "contrasenya": "dolenta123",
                                        "fitxer": _fitxer(xifrat, "copia.rebost")}, follow=True)
        self.assertContains(r, "La contrasenya no és correcta")
        self.assertNotIn("importacio", self.client.session)

    def test_importar_rebost_que_no_ho_es(self):
        r = self.client.post(self.url, {"accio": "analitzar", "contrasenya": "secreta123",
                                        "fitxer": _fitxer(b"no res", "copia.rebost")}, follow=True)
        self.assertContains(r, "no és una còpia de l")
        self.assertNotIn("importacio", self.client.session)

    @mock.patch("rebost.vistes_tauler.call_command")
    def test_revisar_i_importar(self, copia):
        contingut, _ = intercanvi.exporta()
        Producte.objects.filter(codi="QA01").update(nom="Canviat")
        r = self.client.post(self.url, {"accio": "analitzar", "fitxer": _fitxer(contingut), "estoc": "on"}, follow=True)
        self.assertContains(r, "importarà de <code>dades.xlsx</code>")
        self.assertContains(r, "Canviat → <b>Cigrons</b>")
        self.assertEqual(Producte.objects.get(codi="QA01").nom, "Canviat")  # encara no s'ha desat

        ident = self.client.session["importacio"]["id"]
        r = self.client.post(self.url, {"accio": "confirmar", "id": ident}, follow=True)
        self.assertContains(r, "Importat (productes: 0 nous, 1 actualitzats)")
        copia.assert_called_once()
        self.assertEqual(Producte.objects.get(codi="QA01").nom, "Cigrons")
        self.assertNotIn("importacio", self.client.session)
        from django.conf import settings
        from pathlib import Path
        self.assertFalse((Path(settings.DADES_DIR) / "importacions" / f"{ident}.xlsx").exists())

    def test_cancellar_esborra_el_fitxer(self):
        from django.conf import settings
        from pathlib import Path
        contingut, _ = intercanvi.exporta()
        self.client.post(self.url, {"accio": "analitzar", "fitxer": _fitxer(contingut)})
        ident = self.client.session["importacio"]["id"]
        cami = Path(settings.DADES_DIR) / "importacions" / f"{ident}.xlsx"
        self.assertTrue(cami.exists())
        self.client.post(self.url, {"accio": "cancellar"})
        self.assertFalse(cami.exists())
        self.assertNotIn("importacio", self.client.session)

    def test_fitxer_amb_errors_no_es_pot_importar(self):
        columnes = [(t, 10, "text") for _, t, _, _ in intercanvi.COL_CATEGORIES]
        contingut = escriure_llibre([("Categories", columnes, [["QC", "", "", "", "vermell"]])])
        r = self.client.post(self.url, {"accio": "analitzar", "fitxer": _fitxer(contingut)}, follow=True)
        self.assertContains(r, "El fitxer té errors")
        self.assertNotContains(r, 'value="confirmar"')
