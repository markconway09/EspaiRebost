"""Arrencada del programa des del codi font (sense instal·lar), a Windows o Linux.

Ús:  python servidor.py
Les tauletes hi accedeixen a http://<ip-del-servidor>:8000

(A Windows, el més senzill és instal·lar EspaiRebost-Setup-x.y.z.exe: vegeu README.md.)
"""

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "configuracio.settings")
os.environ.setdefault("REBOST_DEPURACIO", "0")
os.environ.setdefault("REBOST_PRIMERA_CONFIGURACIO", "1")

import django  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.core.wsgi import get_wsgi_application  # noqa: E402
from waitress import serve  # noqa: E402

# IMPORTANT: primer s'actualitzen la base de dades i els fitxers d'estil, i DESPRÉS es
# crea l'aplicació. WhiteNoise apunta la mida de cada fitxer CSS/JS en arrencar; si es
# copien fitxers nous després, els enviaria tallats i l'estil es veuria trencat.
django.setup()

from rebost.arrencada import prepara  # noqa: E402

prepara()
# --clear: s'esborren les còpies antigues i es tornen a copiar totes, perquè una còpia
# vella amb data més nova no es quedi sense actualitzar.
call_command("collectstatic", interactive=False, verbosity=0, clear=True)
aplicacio = get_wsgi_application()

if __name__ == "__main__":
    port = int(os.environ.get("REBOST_PORT", "8000"))
    print(f"Espai Rebost en marxa a http://0.0.0.0:{port}  (Ctrl+C per aturar)")
    serve(aplicacio, host="0.0.0.0", port=port, threads=8)
