"""Fitxers .rebost: la còpia completa (l'Excel d'intercanvi) xifrada amb una contrasenya.

La contrasenya la tria qui exporta i s'ha de tornar a escriure per importar. No depèn de la clau de la
instal·lació (dades/clau_xifratge.key), així que el fitxer es pot portar a un altre ordinador.

Format: CAPCALERA (8 bytes) + sal (16 bytes) + text xifrat amb Fernet (AES-128-CBC + HMAC-SHA256).
La clau de Fernet surt de la contrasenya amb scrypt (lent a propòsit, perquè no es pugui endevinar provant-ne
moltes). Si la contrasenya no és la bona, l'HMAC no quadra i no es desxifra res.
"""

import base64
import os

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

EXTENSIO = ".rebost"
CAPCALERA = b"EREBOST1"
MIDA_SAL = 16
LLARGADA_MINIMA = 8


class ErrorCopia(Exception):
    """El fitxer no és una còpia .rebost o la contrasenya no és la bona (el missatge es pot ensenyar)."""


def _fernet(contrasenya: str, sal: bytes) -> Fernet:
    kdf = Scrypt(salt=sal, length=32, n=2 ** 15, r=8, p=1)
    return Fernet(base64.urlsafe_b64encode(kdf.derive(contrasenya.encode("utf-8"))))


def es_copia_xifrada(contingut: bytes) -> bool:
    return contingut.startswith(CAPCALERA)


def xifra(contingut: bytes, contrasenya: str) -> bytes:
    if len(contrasenya) < LLARGADA_MINIMA:
        raise ErrorCopia(f"La contrasenya ha de tenir com a mínim {LLARGADA_MINIMA} caràcters.")
    sal = os.urandom(MIDA_SAL)
    return CAPCALERA + sal + _fernet(contrasenya, sal).encrypt(contingut)


def desxifra(contingut: bytes, contrasenya: str) -> bytes:
    if not es_copia_xifrada(contingut):
        raise ErrorCopia("Aquest fitxer no és una còpia de l'Espai Rebost (.rebost).")
    sal = contingut[len(CAPCALERA):len(CAPCALERA) + MIDA_SAL]
    try:
        return _fernet(contrasenya, sal).decrypt(contingut[len(CAPCALERA) + MIDA_SAL:])
    except InvalidToken:
        raise ErrorCopia("La contrasenya no és correcta (o el fitxer està malmès).") from None
