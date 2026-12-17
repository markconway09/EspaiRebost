"""Primera configuració, des del navegador (la versió instal·lada no té finestra negra per preguntar-ho).

Mentre no hi ha cap administrador, qualsevol pàgina porta a /primera-configuracio/, on es pot:
  - crear l'usuari d'administració, o
  - importar les dades d'una instal·lació anterior (la versió portable o la carpeta «dades»).

Només es pot fer des del MATEIX ordinador servidor (localhost): així ningú de la xarxa WiFi no pot
crear-se l'administrador abans que vosaltres. Les altres adreces veuen un avís.
"""

import shutil
import sqlite3
from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.management import call_command
from django.db import connection
from django.shortcuts import redirect, render
from django.urls import reverse

ADRECES_LOCALS = {"127.0.0.1", "::1"}
_feta = False  # quan ja hi ha un administrador, no es torna a comprovar


def cal_primera_configuracio() -> bool:
    global _feta
    if _feta or not settings.PRIMERA_CONFIGURACIO:
        return False
    if User.objects.filter(is_superuser=True, is_active=True).exists():
        _feta = True
        return False
    return True


def es_local(request) -> bool:
    return request.META.get("REMOTE_ADDR", "") in ADRECES_LOCALS


class PrimeraConfiguracio:
    """Middleware: mentre no hi ha administrador, tot porta a la primera configuració."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ruta = request.path_info
        if (not ruta.startswith(("/primera-configuracio/", "/" + settings.STATIC_URL.strip("/") + "/"))
                and cal_primera_configuracio()):
            return redirect("primera_configuracio")
        return self.get_response(request)


class FormAdministrador(forms.Form):
    username = forms.CharField(label="Nom d'usuari", max_length=150,
                               widget=forms.TextInput(attrs={"autocapitalize": "none", "autofocus": True}))
    first_name = forms.CharField(label="Nom (opcional)", max_length=150, required=False)
    password1 = forms.CharField(label="Contrasenya", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Repetiu la contrasenya",
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_username(self):
        nom = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=nom).exists():
            raise forms.ValidationError("Ja hi ha un usuari amb aquest nom.")
        User.username_validator(nom)
        return nom

    def clean(self):
        dades = super().clean()
        p1, p2 = dades.get("password1"), dades.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Les dues contrasenyes no coincideixen.")
        elif p1:
            try:
                validate_password(p1, User(username=dades.get("username", "")))
            except forms.ValidationError as e:
                self.add_error("password1", e)
        return dades


class FormImportar(forms.Form):
    carpeta = forms.CharField(
        label="Carpeta de les dades anteriors", max_length=500,
        widget=forms.TextInput(attrs={"placeholder": r"p. ex. D:\EspaiRebost-Portable\dades"}))

    def clean_carpeta(self):
        carpeta = Path(self.cleaned_data["carpeta"].strip().strip('"'))
        if carpeta.is_dir() and not (carpeta / "rebost.sqlite3").exists() and (carpeta / "dades").is_dir():
            carpeta = carpeta / "dades"  # han triat la carpeta del programa i no la de les dades
        if not carpeta.is_dir():
            raise forms.ValidationError("No es troba aquesta carpeta.")
        if not (carpeta / "rebost.sqlite3").is_file():
            raise forms.ValidationError("En aquesta carpeta no hi ha el fitxer rebost.sqlite3.")
        if not (carpeta / "clau_xifratge.key").is_file():
            raise forms.ValidationError(
                "En aquesta carpeta no hi ha la clau de xifratge (clau_xifratge.key). "
                "Sense la clau no es poden llegir les famílies: copieu-la a la carpeta i torneu-ho a provar.")
        if carpeta.resolve() == Path(settings.DADES_DIR).resolve():
            raise forms.ValidationError("Aquesta és la carpeta de dades d'aquesta mateixa instal·lació.")
        return carpeta


def _copia_sqlite(origen: Path, desti: Path):
    """Copia una base de dades SQLite sobre una altra amb l'API de còpia (inclou el que hi hagi al -wal)."""
    font = sqlite3.connect(origen)
    dest = sqlite3.connect(desti)
    try:
        with dest:
            font.backup(dest)
    finally:
        dest.close()
        font.close()


def _oblida_clau():
    from . import xifratge
    xifratge._clau.cache_clear()
    xifratge._fernet.cache_clear()


def importa_dades(carpeta: Path) -> dict:
    """Porta la base de dades i la clau d'una instal·lació anterior a aquesta. Si la clau no
    correspon a la base de dades, ho deixa tot com estava i llança xifratge.ErrorClau."""
    from . import xifratge
    from .models import Habitatge

    bd = Path(settings.DATABASES["default"]["NAME"])
    clau = xifratge.fitxer_clau()
    reserva_bd = bd.with_name("abans_importar.sqlite3")
    reserva_clau = clau.with_name("abans_importar.key")
    connection.close()
    _copia_sqlite(bd, reserva_bd)
    if clau.exists():
        shutil.copy2(clau, reserva_clau)
    try:
        _copia_sqlite(carpeta / "rebost.sqlite3", bd)
        shutil.copy2(carpeta / "clau_xifratge.key", clau)
        _oblida_clau()
        call_command("migrate", interactive=False, verbosity=0)
        for h in Habitatge.objects.all()[:20]:  # en llegir el nom es desxifra: si la clau no és la bona, falla
            str(h.nom_principal)
    except Exception:
        connection.close()
        _copia_sqlite(reserva_bd, bd)
        if reserva_clau.exists():
            shutil.copy2(reserva_clau, clau)
        else:
            clau.unlink(missing_ok=True)
        _oblida_clau()
        raise
    finally:
        reserva_bd.unlink(missing_ok=True)
        reserva_clau.unlink(missing_ok=True)

    copies = 0
    origen_copies = carpeta / "copies"
    if origen_copies.is_dir():
        desti = Path(settings.COPIES_DIR)
        desti.mkdir(parents=True, exist_ok=True)
        for f in origen_copies.glob("rebost_*.sqlite3"):
            if not (desti / f.name).exists():
                shutil.copy2(f, desti / f.name)
                copies += 1
    return {"families": Habitatge.objects.count(), "copies": copies,
            "administradors": User.objects.filter(is_superuser=True, is_active=True).count()}


def primera_configuracio(request):
    if not cal_primera_configuracio():
        return redirect("inici")
    if not es_local(request):
        return render(request, "rebost/primera_configuracio.html", {"remot": True}, status=403)

    form_admin, form_importar, error_importar = FormAdministrador(), FormImportar(), None
    if request.method == "POST" and request.POST.get("accio") == "administrador":
        form_admin = FormAdministrador(request.POST)
        if form_admin.is_valid():
            d = form_admin.cleaned_data
            usuari = User.objects.create_superuser(d["username"], email="", password=d["password1"],
                                                   first_name=d["first_name"])
            from .models import Activitat
            Activitat.registra(usuari, Activitat.USUARI, "Ha creat l'usuari d'administració (primera configuració)")
            login(request, usuari, backend="django.contrib.auth.backends.ModelBackend")
            return redirect("tauler")
    elif request.POST.get("accio") == "importar":
        form_importar = FormImportar(request.POST)
        if form_importar.is_valid():
            from .xifratge import ErrorClau
            try:
                resum = importa_dades(form_importar.cleaned_data["carpeta"])
            except ErrorClau:
                error_importar = ("La clau de xifratge d'aquesta carpeta no correspon a la seva base de dades. "
                                  "No s'ha importat res.")
            except Exception as e:  # noqa: BLE001 - es mostra a la pantalla
                error_importar = f"No s'han pogut importar les dades: {e}"
            else:
                from django.contrib import messages
                messages.success(request, f"Dades importades: {resum['families']} famílies"
                                 + (f" i {resum['copies']} còpies de seguretat" if resum["copies"] else "")
                                 + ". Entreu amb el vostre usuari de sempre.")
                return redirect(reverse("login"))
    return render(request, "rebost/primera_configuracio.html", {
        "form_admin": form_admin, "form_importar": form_importar, "error_importar": error_importar,
        "dades_dir": settings.DADES_DIR,
    })
