"""Signatura de les actualitzacions (Ed25519).

Cada instal·lador publicat porta al costat un fitxer «.sig» amb la signatura de:
    "<nom del fitxer>\\n<sha256 del fitxer>\\n"
El programa només instal·la una actualització si la signatura és bona amb la CLAU PÚBLICA que porta
a dins (rebost/actualitzacions.py). Així ningú no pot fer passar un fitxer modificat per una
actualització, ni canviar el nom d'un instal·lador antic perquè sembli nou.

La CLAU PRIVADA no és mai al repositori: és un secret de GitHub (REBOST_CLAU_SIGNATURA) i una
còpia de seguretat vostra, fora del projecte.

Ús:
    python escriptori/signatura.py genera <carpeta>     crea una parella de claus nova
    python escriptori/signatura.py signa <instal·lador>  crea <instal·lador>.sig
                                                         (clau privada a la variable REBOST_CLAU_SIGNATURA)
"""

import base64
import hashlib
import os
import sys
from pathlib import Path


def missatge(nom: str, contingut_sha256: str) -> bytes:
    return f"{nom}\n{contingut_sha256}\n".encode("utf-8")


def sha256(fitxer: Path) -> str:
    h = hashlib.sha256()
    with open(fitxer, "rb") as f:
        for tros in iter(lambda: f.read(1 << 20), b""):
            h.update(tros)
    return h.hexdigest()


def genera(carpeta: Path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    carpeta.mkdir(parents=True, exist_ok=True)
    privada = Ed25519PrivateKey.generate()
    pem = privada.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    publica = privada.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    fitxer = carpeta / "clau_signatura_actualitzacions.pem"
    if fitxer.exists():
        sys.exit(f"Ja existeix {fitxer}: no se sobreescriu.")
    fitxer.write_bytes(pem)
    print(f"Clau privada: {fitxer}")
    print(f"Clau pública (per a rebost/actualitzacions.py): {base64.b64encode(publica).decode()}")


def signa(instal: Path):
    from cryptography.hazmat.primitives import serialization

    pem = os.environ.get("REBOST_CLAU_SIGNATURA", "").strip()
    if not pem:
        sys.exit("Falta la clau privada a la variable REBOST_CLAU_SIGNATURA.")
    privada = serialization.load_pem_private_key(pem.encode(), password=None)
    signatura = privada.sign(missatge(instal.name, sha256(instal)))
    sortida = instal.with_name(instal.name + ".sig")
    sortida.write_text(base64.b64encode(signatura).decode() + "\n", encoding="ascii")
    print(f"Signat: {sortida}")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "genera":
        genera(Path(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "signa":
        signa(Path(sys.argv[2]))
    else:
        sys.exit(__doc__)
