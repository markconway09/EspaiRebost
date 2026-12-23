"""
Configuració del programa Espai Rebost - Gelida Solidària.

Els valors sensibles (clau secreta, mode depuració) es llegeixen de variables
d'entorn perquè al servidor de producció no quedin escrits al codi.
"""

import os
import secrets
import sys
from pathlib import Path

from rebost import __version__ as VERSIO

# Versió instal·lada (EspaiRebost.exe, feta amb PyInstaller): el codi és dins de la carpeta
# del programa i les dades, a part (%LOCALAPPDATA%\EspaiRebost), perquè una actualització
# pugui substituir tot el programa sense tocar-les.
INSTALLAT = bool(getattr(sys, "frozen", False))
BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def _dades_per_defecte():
    if INSTALLAT:
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "EspaiRebost"
    return BASE_DIR / "dades"


# Totes les dades (base de dades, claus, còpies) són en aquesta carpeta.
DADES_DIR = Path(os.environ.get("REBOST_DADES") or _dades_per_defecte())
DADES_DIR.mkdir(parents=True, exist_ok=True)


def _clau_secreta():
    """REBOST_CLAU_SECRETA o, si no n'hi ha, una clau pròpia d'aquesta instal·lació (es crea sola)."""
    clau = os.environ.get("REBOST_CLAU_SECRETA", "").strip()
    if clau:
        return clau
    fitxer = DADES_DIR / "clau_secreta.txt"
    if not fitxer.exists():
        fitxer.write_text(secrets.token_urlsafe(50), encoding="utf-8")
    return fitxer.read_text(encoding="utf-8").strip()


SECRET_KEY = _clau_secreta()

# Mode depuració: actiu per defecte en desenvolupament; al servidor, REBOST_DEPURACIO=0.
DEBUG = os.environ.get("REBOST_DEPURACIO", "0" if INSTALLAT else "1") == "1"

# La xarxa és local i tancada; s'accepta qualsevol nom d'amfitrió de la xarxa interna.
ALLOWED_HOSTS = os.environ.get("REBOST_HOSTS", "*").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "rebost",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "rebost.primera.PrimeraConfiguracio",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "configuracio.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "rebost.context.configuracio",
            ],
            # Les etiquetes pròpies (p. ex. el filtre |punts) es poden fer servir a totes les plantilles.
            "builtins": ["rebost.templatetags.rebost_extres"],
        },
    },
]

WSGI_APPLICATION = "configuracio.wsgi.application"

# Base de dades: un sol fitxer SQLite. Fer-ne còpia de seguretat = copiar el fitxer
# (millor amb l'ordre `python manage.py copia_seguretat`).
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DADES_DIR / "rebost.sqlite3",
        "OPTIONS": {
            # WAL permet que diverses tauletes llegeixin mentre una altra escriu.
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA secure_delete=ON;",
            "transaction_mode": "IMMEDIATE",
            "timeout": 20,
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 6}},
]

# Idioma i zona horària
LANGUAGE_CODE = "ca"
LANGUAGES = [("ca", "Català")]
TIME_ZONE = "Europe/Madrid"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "estatics_recollits"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "inici"
LOGOUT_REDIRECT_URL = "login"

# Sessió llarga: les tauletes no han de tornar a entrar cada estona.
SESSION_COOKIE_AGE = 60 * 60 * 12  # 12 hores

# Formulari enviat des d'una pàgina oberta abans de l'última entrada: una explicació en lloc de l'error 403 de Django.
CSRF_FAILURE_VIEW = "rebost.views.pagina_caducada"

# Clau de xifratge de les dades de les famílies (vegeu rebost/xifratge.py).
# Es crea sola la primera vegada. NO es copia amb les còpies de seguretat: guardeu-ne una còpia a part.
FITXER_CLAU_XIFRATGE = Path(os.environ.get("REBOST_FITXER_CLAU", DADES_DIR / "clau_xifratge.key"))

# Directori on es guarden les còpies de seguretat automàtiques.
COPIES_DIR = Path(os.environ.get("REBOST_COPIES", DADES_DIR / "copies"))

# Primera vegada (versió instal·lada i servidor.py): mentre no hi ha cap administrador, totes les
# pàgines porten a «Primera configuració» (només des del mateix ordinador servidor).
PRIMERA_CONFIGURACIO = os.environ.get("REBOST_PRIMERA_CONFIGURACIO", "1" if INSTALLAT else "0") == "1"

# Actualitzacions: es busquen a les versions publicades («releases») d'aquest repositori de GitHub.
REPO_GITHUB = os.environ.get("REBOST_REPO_GITHUB", "markconway09/EspaiRebost")
ACTUALITZACIONS_DIR = DADES_DIR / "actualitzacions"
# Es comprova sol un cop al dia si hi ha versió nova (si hi ha internet). REBOST_BUSCAR_ACTUALITZACIONS=0 ho desactiva.
BUSCAR_ACTUALITZACIONS = os.environ.get("REBOST_BUSCAR_ACTUALITZACIONS", "1") == "1"
