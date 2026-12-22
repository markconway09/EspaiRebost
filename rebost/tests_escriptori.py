"""Proves del programa d'escriptori que no necessiten ni la icona ni l'instal·lador."""

import sys
import tempfile
import uuid
from pathlib import Path
from unittest import mock, skipUnless

from django.test import SimpleTestCase


@skipUnless(sys.platform == "win32", "només a Windows")
class IniciWindowsTest(SimpleTestCase):
    """«Engegar amb Windows», amb carpetes i una clau de registre de prova: no toca l'inici de l'ordinador."""

    def setUp(self):
        import winreg

        from escriptori import inici_windows
        self.iw, self.winreg = inici_windows, winreg
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.plantilla = Path(temp.name) / "programa" / "inici-windows.lnk"
        self.drecera = Path(temp.name) / "Inici" / inici_windows.NOM  # la carpeta Inici encara no hi és
        self.plantilla.parent.mkdir()
        self.plantilla.write_bytes(b"drecera de prova")
        self.clau = rf"Software\EspaiRebostProves-{uuid.uuid4().hex}"
        winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.clau).Close()
        self.addCleanup(winreg.DeleteKey, winreg.HKEY_CURRENT_USER, self.clau)
        for nom, valor in (("plantilla", lambda: self.plantilla), ("drecera", lambda: self.drecera),
                           ("APROVATS", self.clau)):
            pegat = mock.patch.object(inici_windows, nom, valor)
            pegat.start()
            self.addCleanup(pegat.stop)

    def nota_de_windows(self, primer_byte):
        with self.winreg.OpenKey(self.winreg.HKEY_CURRENT_USER, self.clau, 0, self.winreg.KEY_SET_VALUE) as k:
            self.winreg.SetValueEx(k, self.iw.NOM, 0, self.winreg.REG_BINARY, bytes([primer_byte]) + bytes(11))

    def test_activar_i_desactivar(self):
        self.assertFalse(self.iw.actiu())
        self.iw.posa(True)
        self.assertTrue(self.iw.actiu())
        self.assertEqual(self.drecera.read_bytes(), b"drecera de prova")
        self.iw.posa(False)
        self.assertFalse(self.iw.actiu())
        self.assertFalse(self.drecera.exists())
        self.iw.posa(False)  # ja estava desactivat: no falla

    def test_desactivat_des_de_l_administrador_de_tasques(self):
        self.iw.posa(True)
        self.nota_de_windows(3)
        self.assertFalse(self.iw.actiu())
        self.iw.posa(True)
        self.assertTrue(self.iw.actiu())
        self.nota_de_windows(2)
        self.assertTrue(self.iw.actiu())

    def test_nomes_amb_el_programa_instal_lat(self):
        self.assertFalse(self.iw.possible())
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertTrue(self.iw.possible())
            self.plantilla.unlink()
            self.assertFalse(self.iw.possible())
            self.assertRaises(OSError, self.iw.posa, True)
