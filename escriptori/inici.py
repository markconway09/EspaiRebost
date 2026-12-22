"""Programa d'escriptori de l'Espai Rebost (el que hi ha dins d'EspaiRebost.exe).

  EspaiRebost.exe                    engega el servidor i posa una icona al costat del rellotge
                                     (Obrir, adreces per a les tauletes, carpeta de dades,
                                     actualitzacions, engegar amb Windows, aturar). No obre
                                     cap finestra negra.
      --inici-windows                (en engegar l'ordinador) no obre el navegador
      --sense-navegador              (després d'una actualització) tampoc

  EspaiRebost-ordres.exe copia       fa una còpia de seguretat
  EspaiRebost-ordres.exe contrasenya canvia la contrasenya d'un usuari
  EspaiRebost-ordres.exe <ordre>     qualsevol ordre de manage.py (p. ex. importar_families ...)

Totes les dades són a %LOCALAPPDATA%\\EspaiRebost (o a REBOST_DADES).
"""

import ctypes
import os
import socket
import sys
import threading
import traceback
import webbrowser
from pathlib import Path

NOM_MUTEX = "EspaiRebostEnMarxa"  # l'instal·lador el fa servir per saber si el programa és en marxa
ES_ORDRES = Path(sys.executable).stem.lower().endswith("-ordres")

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "configuracio.settings")
if getattr(sys, "frozen", False):
    os.chdir(sys._MEIPASS)
else:  # des del codi font: python escriptori/inici.py
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def missatge(text, error=False, pregunta=False):
    """Finestra de Windows amb un missatge. Amb pregunta=True, retorna True si es respon «Sí»."""
    estil = (0x10 if error else 0x20 if pregunta else 0x40) | (0x04 if pregunta else 0)
    estil |= 0x10000 | 0x40000 | 0x2000  # MB_SETFOREGROUND | MB_TOPMOST | MB_TASKMODAL
    resposta = ctypes.windll.user32.MessageBoxW(None, str(text), "Espai Rebost", estil)
    return resposta == 6


def en_un_fil(funcio):
    """Executa `funcio` en un fil a part. Les accions del menú de la icona s'executen dins del
    tractament del clic que envia Windows: una finestra oberta allà pot quedar sense respondre."""
    return lambda *_: threading.Thread(target=funcio, daemon=True).start()


def ja_en_marxa() -> bool:
    """Crea el mutex del programa. Si ja existia, ja hi ha un Espai Rebost en marxa."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    global _mutex
    _mutex = k32.CreateMutexW(None, False, NOM_MUTEX)  # es manté obert fins que el programa s'atura
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


def ips_locals():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:  # la IP de la xarxa principal (no envia res: UDP sense connexió real)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith(("127.", "169.254.")))


def registre_a_fitxer(dades: Path):
    """Sense finestra no hi ha on escriure: tot el que el programa diu va a registre.txt."""
    fitxer = dades / "registre.txt"
    if fitxer.exists() and fitxer.stat().st_size > 2_000_000:
        os.replace(fitxer, dades / "registre.anterior.txt")
    sortida = open(fitxer, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = sortida
    return fitxer


# ---------------------------------------------------------------------------
# EspaiRebost-ordres.exe
# ---------------------------------------------------------------------------

def ordres(args):
    from django.core.management import execute_from_command_line

    if not args:
        print(__doc__)
        return
    espera = args[0] in ("copia", "contrasenya")
    try:
        if args[0] == "copia":
            print("Es fa una còpia de seguretat de la base de dades...\n")
            args = ["copia_seguretat"] + args[1:]
        elif args[0] == "contrasenya":
            nom = input("Nom d'usuari: ").strip()
            args = ["changepassword", nom]
        execute_from_command_line(["EspaiRebost-ordres"] + args)
    finally:
        if espera:
            input("\nPremeu Retorn per tancar aquesta finestra.")


# ---------------------------------------------------------------------------
# EspaiRebost.exe
# ---------------------------------------------------------------------------

def engega():
    from django.conf import settings

    dades = Path(settings.DADES_DIR)
    if getattr(sys, "frozen", False):
        registre_a_fitxer(dades)
    port = int(os.environ.get("REBOST_PORT", "8000"))
    local = f"http://localhost:{port}"

    if ja_en_marxa():  # una segona vegada: només s'obre el navegador
        webbrowser.open(local)
        return

    import django
    django.setup()
    from rebost import __version__, actualitzacions
    from rebost.arrencada import VersioMesNova, prepara

    print(f"\n=== Espai Rebost {__version__} · dades a {dades}")
    try:
        prepara(sys.stdout)
    except VersioMesNova as e:
        missatge(f"No es pot engegar el programa.\n\n{e}", error=True)
        return

    from django.core.wsgi import get_wsgi_application
    from waitress.server import create_server

    try:
        servidor = create_server(get_wsgi_application(), host="0.0.0.0", port=port, threads=8)
    except OSError as e:
        missatge(f"No es pot fer servir el port {port}: potser ja hi ha un altre programa que l'usa.\n\n{e}",
                 error=True)
        return
    threading.Thread(target=servidor.run, name="servidor", daemon=True).start()
    print(f"En marxa: {local}  ·  tauletes: {', '.join(f'http://{ip}:{port}' for ip in ips_locals())}")

    import inici_windows
    import pystray
    from icona import dibuixa

    def obre(ruta=""):
        return lambda *_: webbrowser.open(local + ruta)

    def atura(*_):
        print("S'atura el programa.", flush=True)
        threading.Timer(5, os._exit, args=[0]).start()  # passi el que passi, en 5 s s'ha aturat
        try:
            icona.stop()
            servidor.close()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        finally:
            os._exit(0)

    def demana_aturar():
        print("Es demana si s'ha d'aturar.", flush=True)
        si = missatge("Si l'atureu, les tauletes deixaran de funcionar fins que el torneu a engegar.\n\n"
                      "Aturar l'Espai Rebost?", pregunta=True)
        print(f"Resposta: {'sí' if si else 'no'}.", flush=True)
        if si:
            atura()

    def adreces():
        ips = ips_locals()
        if not ips:
            yield pystray.MenuItem("(sense xarxa)", None, enabled=False)
        for ip in ips:
            url = f"http://{ip}:{port}"
            yield pystray.MenuItem(url, lambda *_, u=url: webbrowser.open(u))

    def canvia_inici(*_):
        try:
            inici_windows.posa(not inici_windows.actiu())
            print(f"Engegar amb Windows: {'sí' if inici_windows.actiu() else 'no'}.", flush=True)
        except OSError as e:
            traceback.print_exc()
            text = f"No s'ha pogut canviar si l'Espai Rebost s'engega amb Windows.\n\n{e}"
            en_un_fil(lambda: missatge(text, error=True))()

    class Icona(pystray.Icon):
        def _on_notify(self, wparam, lparam):
            """El menú es torna a fer cada cop que s'obre: les adreces poden haver canviat, i «Engegar amb
            Windows» també es pot treure des de l'Administrador de tasques."""
            if lparam == 0x0205:  # WM_RBUTTONUP
                self.update_menu()
            return super()._on_notify(wparam, lparam)

    menu = pystray.Menu(
        pystray.MenuItem("Obrir l'Espai Rebost", obre(), default=True),
        pystray.MenuItem("Adreces per a les tauletes", pystray.Menu(adreces)),
        pystray.MenuItem("Carpeta de dades", lambda *_: os.startfile(dades)),
        pystray.MenuItem("Actualitzacions…", obre("/tauler/actualitzacions/")),
        pystray.MenuItem("Engegar amb Windows", canvia_inici, checked=lambda _: inici_windows.actiu(),
                         visible=inici_windows.possible()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(f"Versió {__version__}", None, enabled=False),
        pystray.MenuItem("Aturar l'Espai Rebost", en_un_fil(demana_aturar)),
    )
    icona = Icona("EspaiRebost", dibuixa(64), f"Espai Rebost {__version__} · en marxa", menu)
    actualitzacions.atura_programa = atura
    actualitzacions.inicia_comprovacio_periodica()

    def quan_visible(ic):
        ic.visible = True
        if "--sense-navegador" in sys.argv:
            ic.notify(f"Espai Rebost {__version__} en marxa.", "Espai Rebost")
        elif "--inici-windows" not in sys.argv:
            threading.Timer(1.0, webbrowser.open, args=[local]).start()

    icona.run(setup=quan_visible)


def main():
    if ES_ORDRES or (len(sys.argv) > 1 and sys.argv[1] == "manage"):
        args = sys.argv[1:]
        ordres(args[1:] if args[:1] == ["manage"] else args)
        return
    try:
        engega()
    except Exception:  # noqa: BLE001 - sense finestra, l'error s'ha de veure d'alguna manera
        traceback.print_exc()
        missatge("L'Espai Rebost no s'ha pogut engegar.\n\n" + traceback.format_exc(limit=3)
                 + "\nMés detalls al fitxer registre.txt de la carpeta de dades.", error=True)
        os._exit(1)


if __name__ == "__main__":
    main()
