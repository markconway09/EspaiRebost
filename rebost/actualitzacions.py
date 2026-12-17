"""Actualitzacions del programa: per internet (versions publicades a GitHub) o sense internet
(l'instal·lador i la seva signatura portats en un llapis USB i pujats des del tauler).

En tots dos casos:
  1. es comprova la SIGNATURA de l'instal·lador amb la clau pública d'aquí sota (si algú l'ha
     modificat, o no és nostre, no s'instal·la),
  2. es comprova que és una versió MÉS NOVA que la instal·lada,
  3. es fa una CÒPIA DE SEGURETAT de la base de dades,
  4. s'executa l'instal·lador sense finestres: atura el programa, en substitueix els fitxers i el
     torna a engegar. Les dades no es toquen (són a una altra carpeta).

Només funciona a la versió instal·lada (EspaiRebost.exe). Des del codi font, només es pot comprovar
si hi ha versió nova.
"""

import base64
import datetime
import io
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from django.conf import settings
from django.core.management import call_command

from . import __version__
from .arrencada import tupla_versio

# Clau pública que comprova les signatures (la privada és el secret REBOST_CLAU_SIGNATURA de GitHub).
CLAU_PUBLICA = "YBZJuj/FrYJ6GPbfLB1cb1GDgmXSMwDOALxnxcicRlg="

NOM_INSTAL = re.compile(r"EspaiRebost-Setup-(\d+\.\d+\.\d+)\.exe")
CADA_QUANT = 24 * 3600  # comprovació automàtica, un cop al dia


class ErrorActualitzacio(Exception):
    pass


# ---------------------------------------------------------------------------
# Signatura
# ---------------------------------------------------------------------------

def _missatge(nom: str, fitxer: Path) -> bytes:
    import hashlib
    h = hashlib.sha256()
    with open(fitxer, "rb") as f:
        for tros in iter(lambda: f.read(1 << 20), b""):
            h.update(tros)
    return f"{nom}\n{h.hexdigest()}\n".encode("utf-8")


def verifica(instal: Path, signatura: str, nom: str | None = None) -> str:
    """Comprova la signatura i que és una versió més nova. Retorna la versió de l'instal·lador."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    nom = nom or instal.name
    coincideix = NOM_INSTAL.fullmatch(nom)
    if not coincideix:
        raise ErrorActualitzacio(f"«{nom}» no és un instal·lador de l'Espai Rebost "
                                 "(ha de dir-se EspaiRebost-Setup-x.y.z.exe).")
    try:
        sig = base64.b64decode(signatura.strip(), validate=True)
        Ed25519PublicKey.from_public_bytes(base64.b64decode(CLAU_PUBLICA)).verify(sig, _missatge(nom, instal))
    except (InvalidSignature, ValueError):
        raise ErrorActualitzacio(
            "La signatura no és vàlida: el fitxer no és una versió oficial o s'ha fet malbé. No s'instal·larà.")
    versio = coincideix.group(1)
    if tupla_versio(versio) <= tupla_versio(__version__):
        raise ErrorActualitzacio(f"La versió {versio} no és més nova que la instal·lada ({__version__}).")
    return versio


# ---------------------------------------------------------------------------
# Comprovar si n'hi ha de noves (GitHub)
# ---------------------------------------------------------------------------

def _carpeta() -> Path:
    c = Path(settings.ACTUALITZACIONS_DIR)
    c.mkdir(parents=True, exist_ok=True)
    return c


def _fitxer_estat() -> Path:
    return _carpeta() / "darrera_comprovacio.json"


def _context_ssl():
    """Comprova els certificats com el navegador (amb el verificador de Windows, que descarrega sol els
    certificats arrel que falten). El de Python només mira els que Windows ja té desats, i en un ordinador
    nou sovint no hi és el de GitHub: llavors semblava que no hi havia internet."""
    import ssl
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:  # noqa: BLE001 - si no hi és, el de Python
        return ssl.create_default_context()


def _demana(url: str, timeout=15):
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json", "User-Agent": f"EspaiRebost/{__version__}"})
    return urllib.request.urlopen(req, timeout=timeout, context=_context_ssl())


def _explica_error_xarxa(e) -> str:
    """Un missatge entenedor, amb el detall tècnic (també al registre) per poder saber què ha passat."""
    import ssl
    motiu = getattr(e, "reason", e)
    print(f"[actualitzacions] Error en connectar amb GitHub: {e!r}", file=sys.stderr, flush=True)
    if isinstance(motiu, ssl.SSLCertVerificationError) or isinstance(e, ssl.SSLCertVerificationError):
        text = "No s'ha pogut verificar la connexió segura amb GitHub (certificat)."
    elif isinstance(motiu, ssl.SSLError):
        text = "La connexió segura amb GitHub ha fallat."
    elif isinstance(motiu, (TimeoutError, socket.timeout)):
        text = "GitHub no ha respost a temps."
    elif isinstance(motiu, socket.gaierror):
        text = "No s'ha trobat github.com: no hi ha internet o el nom no es resol."
    else:
        text = "No s'ha pogut connectar amb GitHub."
    return f"{text} Detall: {motiu}"


def comprova_github() -> dict:
    """Pregunta a GitHub quina és l'última versió publicada. Desa i retorna el resultat."""
    resultat = {"comprovat": datetime.datetime.now(datetime.timezone.utc).isoformat(), "error": ""}
    try:
        with _demana(f"https://api.github.com/repos/{settings.REPO_GITHUB}/releases/latest") as r:
            dades = json.load(r)
        versio = dades.get("tag_name", "").lstrip("vV")
        actius = {a["name"]: a for a in dades.get("assets", [])}
        nom = f"EspaiRebost-Setup-{versio}.exe"
        if nom not in actius or nom + ".sig" not in actius:
            raise ErrorActualitzacio(f"La versió {versio} de GitHub no té l'instal·lador signat.")
        resultat.update({
            "versio": versio, "nom": nom, "notes": dades.get("body") or "",
            "publicat": dades.get("published_at", ""), "pagina": dades.get("html_url", ""),
            "url_exe": actius[nom]["browser_download_url"], "mida": actius[nom].get("size", 0),
            "url_sig": actius[nom + ".sig"]["browser_download_url"],
        })
    except urllib.error.HTTPError as e:
        resultat["error"] = ("Encara no hi ha cap versió publicada a GitHub." if e.code == 404
                             else f"GitHub ha respost amb un error ({e.code}).")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        resultat["error"] = _explica_error_xarxa(e)
    except (ErrorActualitzacio, ValueError, KeyError) as e:
        resultat["error"] = str(e) or "La resposta de GitHub no s'entén."
    temp = _fitxer_estat().with_suffix(".tmp")
    temp.write_text(json.dumps(resultat, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temp, _fitxer_estat())
    return resultat


def darrera_comprovacio() -> dict:
    try:
        dades = json.loads(_fitxer_estat().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if dades.get("comprovat"):
        dades["comprovat_data"] = datetime.datetime.fromisoformat(dades["comprovat"])
    if dades.get("publicat"):
        try:
            dades["publicat_data"] = datetime.datetime.fromisoformat(dades["publicat"].replace("Z", "+00:00"))
        except ValueError:
            pass
    dades["es_nova"] = bool(dades.get("versio")) and tupla_versio(dades["versio"]) > tupla_versio(__version__)
    return dades


def versio_nova_disponible() -> str:
    """La versió nova trobada a l'última comprovació, o "" (per als avisos del tauler)."""
    d = darrera_comprovacio()
    return d["versio"] if d.get("es_nova") else ""


def inicia_comprovacio_periodica():
    """Fil en segon pla: comprova GitHub poc després d'engegar i després un cop al dia."""
    if not settings.BUSCAR_ACTUALITZACIONS:
        return

    def bucle():
        time.sleep(60)
        while True:
            try:
                comprova_github()
            except Exception:  # noqa: BLE001 - mai no ha d'aturar el programa
                pass
            time.sleep(CADA_QUANT)

    threading.Thread(target=bucle, name="comprova-actualitzacions", daemon=True).start()


# ---------------------------------------------------------------------------
# Descarregar i instal·lar
# ---------------------------------------------------------------------------

_bloqueig = threading.Lock()
FEINA = {"fase": "", "missatge": "", "error": "", "progres": 0}

# El programa d'escriptori hi posa la seva funció d'aturar-se (tanca el servidor i la icona).
atura_programa = None


def estat_feina() -> dict:
    with _bloqueig:
        return dict(FEINA)


def _posa(**valors):
    with _bloqueig:
        FEINA.update(valors)


def ocupat() -> bool:
    return estat_feina()["fase"] in ("descarregant", "comprovant", "copia", "instal·lant")


def es_pot_installar() -> bool:
    return bool(getattr(settings, "INSTALLAT", False)) and sys.platform == "win32"


def _descarrega(url: str, desti: Path, mida_total=0):
    temp = desti.with_name(desti.name + ".part")
    with _demana(url, timeout=30) as r, open(temp, "wb") as f:
        total = int(r.headers.get("Content-Length") or mida_total or 0)
        fet = 0
        for tros in iter(lambda: r.read(256 * 1024), b""):
            f.write(tros)
            fet += len(tros)
            if total:
                _posa(progres=min(99, fet * 100 // total))
    os.replace(temp, desti)


def _neteja_antics(excepte: Path):
    for f in _carpeta().glob("EspaiRebost-Setup-*"):
        if f.name not in (excepte.name, excepte.name + ".sig"):
            f.unlink(missing_ok=True)


def aplica(instal: Path, signatura: str, usuari=None):
    """Comprova, fa la còpia i llança l'instal·lador. Després el programa s'atura sol."""
    from .models import Activitat

    if not es_pot_installar():
        raise ErrorActualitzacio("Les actualitzacions només es poden instal·lar a la versió instal·lada "
                                 "(EspaiRebost.exe), no des del codi font.")
    _posa(fase="comprovant", missatge="Es comprova la signatura...", error="")
    versio = verifica(instal, signatura)
    _posa(fase="copia", missatge="Es fa una còpia de seguretat de la base de dades...")
    sortida = io.StringIO()
    call_command("copia_seguretat", stdout=sortida)
    Activitat.registra(usuari, Activitat.SISTEMA, f"Ha començat l'actualització a la versió {versio}")

    _posa(fase="instal·lant", missatge=f"S'instal·la la versió {versio}. El programa es reiniciarà sol...")
    registre = _carpeta() / "installacio.log"
    banderes = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(instal), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={registre}"],
                     creationflags=banderes, close_fds=True, cwd=str(_carpeta()))
    # Es deixa uns segons perquè la pàgina rebi la resposta; l'instal·lador espera que el programa s'aturi.
    threading.Timer(3, atura_programa or (lambda: os._exit(0))).start()
    return versio


def _feina_en_fil(funcio, *args):
    def executa():
        try:
            funcio(*args)
        except ErrorActualitzacio as e:
            _posa(fase="error", error=str(e), missatge="")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            _posa(fase="error", error=f"No s'ha pogut descarregar l'actualització. {_explica_error_xarxa(e)}",
                  missatge="")
        except Exception as e:  # noqa: BLE001 - es mostra al tauler
            _posa(fase="error", error=f"Error inesperat: {e}", missatge="")
    threading.Thread(target=executa, name="actualitzacio", daemon=True).start()


def inicia_des_de_github(usuari=None):
    """Descarrega la versió trobada a l'última comprovació i la instal·la (en segon pla)."""
    if ocupat():
        raise ErrorActualitzacio("Ja s'està actualitzant.")
    if not es_pot_installar():
        raise ErrorActualitzacio("Les actualitzacions només es poden instal·lar a la versió instal·lada.")
    info = comprova_github()
    if info.get("error"):
        raise ErrorActualitzacio(info["error"])
    if tupla_versio(info["versio"]) <= tupla_versio(__version__):
        raise ErrorActualitzacio("Ja teniu la versió més nova.")

    def feina():
        desti = _carpeta() / info["nom"]
        _neteja_antics(desti)
        _posa(fase="descarregant", missatge=f"Es descarrega la versió {info['versio']}...", progres=0)
        with _demana(info["url_sig"]) as r:
            signatura = r.read().decode("ascii", "replace")
        _descarrega(info["url_exe"], desti, info.get("mida", 0))
        aplica(desti, signatura, usuari)

    _feina_en_fil(feina)


def inicia_des_de_fitxers(instal_pujat, sig_pujat, usuari=None):
    """Actualització sense internet: l'instal·lador i el .sig pujats des del tauler."""
    if ocupat():
        raise ErrorActualitzacio("Ja s'està actualitzant.")
    if not es_pot_installar():
        raise ErrorActualitzacio("Les actualitzacions només es poden instal·lar a la versió instal·lada.")
    nom = Path(instal_pujat.name).name
    if not NOM_INSTAL.fullmatch(nom):
        raise ErrorActualitzacio(f"«{nom}» no és un instal·lador de l'Espai Rebost (EspaiRebost-Setup-x.y.z.exe).")
    if Path(sig_pujat.name).name != nom + ".sig":
        raise ErrorActualitzacio(f"La signatura ha de ser el fitxer «{nom}.sig».")
    signatura = sig_pujat.read().decode("ascii", "replace")
    desti = _carpeta() / nom
    _neteja_antics(desti)
    with open(desti, "wb") as f:
        for tros in instal_pujat.chunks():
            f.write(tros)
    verifica(desti, signatura)  # abans de respondre, perquè l'error surti de seguida
    _feina_en_fil(aplica, desti, signatura, usuari)
