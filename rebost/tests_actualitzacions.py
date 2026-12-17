"""Proves de les actualitzacions (signatura), la primera configuració i l'arrencada."""

import base64
import tempfile
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from . import __version__, actualitzacions, arrencada, primera


class SignaturaTest(TestCase):
    def setUp(self):
        self.clau = Ed25519PrivateKey.generate()
        publica = self.clau.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        self.patch = mock.patch.object(actualitzacions, "CLAU_PUBLICA", base64.b64encode(publica).decode())
        self.patch.start()
        self.carpeta = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.patch.stop()
        self.carpeta.cleanup()

    def instal(self, versio, contingut=b"MZ instal.lador de prova"):
        f = Path(self.carpeta.name) / f"EspaiRebost-Setup-{versio}.exe"
        f.write_bytes(contingut)
        sig = base64.b64encode(self.clau.sign(actualitzacions._missatge(f.name, f))).decode()
        return f, sig

    def test_signatura_bona(self):
        f, sig = self.instal("99.0.0")
        self.assertEqual(actualitzacions.verifica(f, sig), "99.0.0")

    def test_fitxer_modificat(self):
        f, sig = self.instal("99.0.0")
        f.write_bytes(b"MZ un altre contingut")
        with self.assertRaisesMessage(actualitzacions.ErrorActualitzacio, "signatura no és vàlida"):
            actualitzacions.verifica(f, sig)

    def test_nom_canviat_no_serveix(self):
        f, sig = self.instal("99.0.0")
        nou = f.with_name("EspaiRebost-Setup-99.0.1.exe")
        f.rename(nou)
        with self.assertRaises(actualitzacions.ErrorActualitzacio):
            actualitzacions.verifica(nou, sig)

    def test_signat_amb_una_altra_clau(self):
        f, _ = self.instal("99.0.0")
        altra = base64.b64encode(Ed25519PrivateKey.generate().sign(actualitzacions._missatge(f.name, f))).decode()
        with self.assertRaises(actualitzacions.ErrorActualitzacio):
            actualitzacions.verifica(f, altra)

    def test_versio_no_mes_nova(self):
        f, sig = self.instal(__version__)
        with self.assertRaisesMessage(actualitzacions.ErrorActualitzacio, "no és més nova"):
            actualitzacions.verifica(f, sig)

    def test_nom_que_no_es_instal(self):
        f = Path(self.carpeta.name) / "virus.exe"
        f.write_bytes(b"x")
        with self.assertRaises(actualitzacions.ErrorActualitzacio):
            actualitzacions.verifica(f, "AAAA")

    def test_des_del_codi_font_no_s_installa(self):
        f, sig = self.instal("99.0.0")
        with self.assertRaisesMessage(actualitzacions.ErrorActualitzacio, "versió instal·lada"):
            actualitzacions.aplica(f, sig)


@override_settings(PRIMERA_CONFIGURACIO=True)
class PrimeraConfiguracioTest(TestCase):
    def setUp(self):
        primera._feta = False

    def tearDown(self):
        primera._feta = False

    def test_sense_administrador_porta_a_la_primera_configuracio(self):
        r = self.client.get("/")
        self.assertRedirects(r, reverse("primera_configuracio"))

    def test_des_d_una_tauleta_no_es_pot(self):
        r = self.client.get(reverse("primera_configuracio"), REMOTE_ADDR="192.168.8.20")
        self.assertEqual(r.status_code, 403)
        r = self.client.post(reverse("primera_configuracio"), {
            "accio": "administrador", "username": "intrus", "password1": "una-clau-llarga",
            "password2": "una-clau-llarga"}, REMOTE_ADDR="192.168.8.20")
        self.assertFalse(User.objects.exists())

    def test_crear_administrador(self):
        r = self.client.post(reverse("primera_configuracio"), {
            "accio": "administrador", "username": "responsable", "first_name": "Anna",
            "password1": "una-clau-llarga", "password2": "una-clau-llarga"})
        self.assertRedirects(r, reverse("tauler"), fetch_redirect_response=False)
        self.assertTrue(User.objects.get(username="responsable").is_superuser)
        self.assertEqual(self.client.get(reverse("primera_configuracio")).status_code, 302)

    def test_contrasenyes_diferents(self):
        r = self.client.post(reverse("primera_configuracio"), {
            "accio": "administrador", "username": "responsable",
            "password1": "una-clau-llarga", "password2": "una-altra-clau"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_importar_carpeta_sense_clau(self):
        with tempfile.TemporaryDirectory() as carpeta:
            (Path(carpeta) / "rebost.sqlite3").write_bytes(b"")
            r = self.client.post(reverse("primera_configuracio"), {"accio": "importar", "carpeta": carpeta})
        self.assertContains(r, "clau de xifratge")


class ArrencadaTest(TestCase):
    def test_tupla_versio(self):
        self.assertGreater(arrencada.tupla_versio("v1.10.0"), arrencada.tupla_versio("1.9.3"))

    def test_no_engega_amb_dades_d_una_versio_mes_nova(self):
        with tempfile.TemporaryDirectory() as carpeta, self.settings(DADES_DIR=Path(carpeta)):
            (Path(carpeta) / "versio.txt").write_text("99.0.0", encoding="utf-8")
            with self.assertRaises(arrencada.VersioMesNova):
                arrencada.prepara()


class PaginaActualitzacionsTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", password="x")
        self.client.force_login(self.admin)

    def test_pagina(self):
        with tempfile.TemporaryDirectory() as carpeta, self.settings(ACTUALITZACIONS_DIR=Path(carpeta)):
            r = self.client.get(reverse("tauler_actualitzacions"))
            self.assertContains(r, __version__)
            r = self.client.get(reverse("tauler_actualitzacions_estat"))
            self.assertEqual(r.json()["versio"], __version__)

    def test_comprovar_sense_internet(self):
        with tempfile.TemporaryDirectory() as carpeta, self.settings(ACTUALITZACIONS_DIR=Path(carpeta)), \
                mock.patch.object(actualitzacions.urllib.request, "urlopen",
                                  side_effect=actualitzacions.urllib.error.URLError("sense xarxa")):
            r = self.client.post(reverse("tauler_actualitzacions"), {"accio": "comprovar"}, follow=True)
            self.assertContains(r, "connectar amb GitHub. Detall: sense xarxa")
