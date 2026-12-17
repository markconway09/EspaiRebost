"""Xifratge de les dades de les famílies (habitatges).

Les dades personals de cada habitatge es guarden XIFRADES a la base de dades amb
Fernet (AES-128-CBC + HMAC-SHA256, de la biblioteca `cryptography`). Qui obri el
fitxer rebost.sqlite3 (o una còpia de seguretat en un llapis USB) sense la clau
només hi veu text il·legible.

La clau es llegeix, per ordre:
  1. de la variable d'entorn REBOST_CLAU_XIFRATGE, o
  2. del fitxer settings.FITXER_CLAU_XIFRATGE (per defecte dades/clau_xifratge.key),
     que es crea sol la primera vegada.

IMPORTANT: sense la clau, les dades de les famílies NO es poden recuperar.
Les còpies de seguretat NO inclouen la clau: guardeu-ne una còpia a part.
"""

import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import models
from django import forms

PREFIX_TOKEN = "gAAAAA"  # tots els textos xifrats amb Fernet comencen així


class ErrorClau(ImproperlyConfigured):
    pass


def fitxer_clau() -> Path:
    return Path(getattr(settings, "FITXER_CLAU_XIFRATGE", Path(settings.DADES_DIR) / "clau_xifratge.key"))


@lru_cache(maxsize=1)
def _clau() -> str:
    clau = os.environ.get("REBOST_CLAU_XIFRATGE", "").strip()
    if not clau:
        cami = fitxer_clau()
        if cami.exists():
            clau = cami.read_text(encoding="utf-8").strip()
        else:
            cami.parent.mkdir(parents=True, exist_ok=True)
            clau = Fernet.generate_key().decode()
            cami.write_text(clau, encoding="utf-8")
            try:
                os.chmod(cami, 0o600)
            except OSError:
                pass
    return clau


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    try:
        return Fernet(_clau().encode())
    except ValueError as e:
        raise ErrorClau(f"La clau de xifratge no és vàlida ({e}).") from e


def empremta_clau() -> str:
    """Identificador curt de la clau (per comprovar que dues còpies fan servir la mateixa)."""
    _fernet()  # comprova que la clau és vàlida
    return hashlib.sha256(_clau().encode()).hexdigest()[:12].upper()


def text_clau() -> str:
    """La clau en text (per descarregar-ne una còpia des del tauler)."""
    _fernet()
    return _clau()


def origen_clau() -> str:
    return "variable d'entorn REBOST_CLAU_XIFRATGE" if os.environ.get("REBOST_CLAU_XIFRATGE") else str(fitxer_clau())


def xifra(text: str) -> str:
    return _fernet().encrypt(text.encode("utf-8")).decode("ascii")


def desxifra(valor: str) -> str:
    """Desxifra un valor. Els valors antics sense xifrar es retornen tal qual."""
    if not isinstance(valor, str) or not valor.startswith(PREFIX_TOKEN):
        return valor
    try:
        return _fernet().decrypt(valor.encode("ascii")).decode("utf-8")
    except InvalidToken as e:
        raise ErrorClau(
            "No es poden llegir les dades de les famílies: la clau de xifratge no correspon a "
            f"aquesta base de dades. Comproveu el fitxer {origen_clau()}.") from e


def esta_xifrat(valor) -> bool:
    return isinstance(valor, str) and valor.startswith(PREFIX_TOKEN)


class CampXifrat(models.Field):
    """Camp que es guarda xifrat (com a text) i es fa servir com a text, enter o booleà.

    No es pot filtrar ni ordenar per aquests camps a la base de dades (el contingut és
    xifrat): els filtres es fan en Python.
    """

    TIPUS = ("text", "enter", "booleà")

    def __init__(self, *args, tipus="text", longitud=None, multilinia=False, **kwargs):
        if tipus not in self.TIPUS:
            raise ValueError(tipus)
        self.tipus = tipus
        self.longitud = longitud
        self.multilinia = multilinia
        if tipus == "booleà":
            kwargs.setdefault("blank", True)
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        nom, cami, args, kwargs = super().deconstruct()
        kwargs["tipus"] = self.tipus
        if self.longitud:
            kwargs["longitud"] = self.longitud
        if self.multilinia:
            kwargs["multilinia"] = True
        return nom, cami, args, kwargs

    def get_internal_type(self):
        return "TextField"

    # --- conversions -------------------------------------------------------

    def _a_python(self, valor):
        if valor is None:
            return None
        if self.tipus == "enter":
            if isinstance(valor, bool):
                return int(valor)
            if isinstance(valor, int):
                return valor
            return int(str(valor).strip() or 0)
        if self.tipus == "booleà":
            if isinstance(valor, bool):
                return valor
            return str(valor).strip().lower() in ("1", "true", "t", "on", "sí", "si")
        return str(valor)

    def from_db_value(self, valor, expression, connection):
        if valor is None:
            return None
        return self._a_python(desxifra(valor))

    def to_python(self, valor):
        if isinstance(valor, str) and esta_xifrat(valor):
            valor = desxifra(valor)
        return self._a_python(valor)

    def get_prep_value(self, valor):
        valor = super().get_prep_value(valor)
        if valor is None:
            return None
        if esta_xifrat(valor):
            return valor
        valor = self._a_python(valor)
        if self.tipus == "booleà":
            text = "1" if valor else "0"
        else:
            text = str(valor)
        return xifra(text)

    def value_to_string(self, obj):
        return json.dumps(self.value_from_object(obj))

    def formfield(self, **kwargs):
        if self.tipus != "text" or not self.multilinia:
            kwargs.pop("widget", None)  # p. ex. el Textarea que hi posa l'administració
        base = {"required": not self.blank, "label": self.verbose_name.capitalize() if self.verbose_name else None,
                "help_text": self.help_text}
        if self.has_default():
            base["initial"] = self.get_default()
        if self.tipus == "enter":
            return forms.IntegerField(min_value=0, **{**base, **kwargs})
        if self.tipus == "booleà":
            base["required"] = False
            return forms.BooleanField(**{**base, **kwargs})
        if self.multilinia:
            kwargs.setdefault("widget", forms.Textarea)
        return forms.CharField(max_length=self.longitud, **{**base, **kwargs})
