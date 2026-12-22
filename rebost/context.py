"""Variables per a totes les plantilles: la configuració (`config`), els menús segons els permisos
de cada persona (`menu_general`, `menu_rol`, `menu_inferior`, `menu_serveis`) i si pot entrar al tauler (`pot_tauler`)."""

from django.db.utils import OperationalError, ProgrammingError
from django.utils.functional import SimpleLazyObject

from .models import Configuracio, Preferencies


def _te(u, *perms):
    return all(u.has_perm(f"rebost.{p}") for p in perms)


def mostra_calendari_voluntariat(u):
    """El calendari de la tenda: per a qui atén a la tenda (Serveis Socials té el seu, al tauler)."""
    return _te(u, "view_cita") and (_te(u, "add_lliurament") or not _te(u, "view_habitatge"))


# (url, text, icona, prova, noms d'url que el marquen com a actiu, només al menú complet, de rol)
# «De rol»: pantalles que no té el voluntariat per defecte. A la barra van a part, a la dreta, i el
# Tauler d'administració (que s'afegeix al final) sempre és l'última.
MENU_PRINCIPAL = [
    ("inici", "Inici", "inici", lambda u: True, ("inici", "botiga", "sense_permisos"), False, False),
    ("calendari", "Calendari", "calendari", mostra_calendari_voluntariat, ("calendari",), False, False),
    ("serveis", "Serveis Socials", "habitatges", lambda u: _te(u, "view_habitatge"),
     ("serveis", "habitatge", "cita"), False, True),
    ("lliuraments", "Lliuraments", "lliuraments", lambda u: _te(u, "view_lliurament"), ("lliurament",), False,
     False),
    ("estoc", "Estoc", "estoc", lambda u: _te(u, "view_producte"), ("estoc", "producte", "moviment"), False,
     False),
    ("entrada_estoc", "Entrada d'estoc", "entrada", lambda u: _te(u, "add_movimentestoc"), ("entrada_estoc",), True,
     False),
    ("informes", "Informes", "informes", lambda u: _te(u, "view_movimentestoc"), ("informes",), False, True),
    ("etiquetes_productes", "Etiquetes de producte", "etiqueta", lambda u: _te(u, "imprimir_etiquetes"),
     ("etiquetes_productes",), True, False),
]


def _actiu(nom_url, prefixos):
    return bool(nom_url) and any(nom_url == p or nom_url.startswith(p) for p in prefixos)


def _menu_principal(request):
    from .vistes_tauler import pot_entrar_tauler
    u = request.user
    nom = getattr(request.resolver_match, "url_name", "") or ""
    items = [{"url": url, "text": text, "icona": icona, "actiu": _actiu(nom, prefixos),
              "nomes_full": nomes_full, "de_rol": de_rol}
             for url, text, icona, prova, prefixos, nomes_full, de_rol in MENU_PRINCIPAL if prova(u)]
    if pot_entrar_tauler(u):
        items.append({"url": "tauler", "text": "Tauler d'administració", "icona": "tauler",
                      "actiu": nom.startswith("tauler") or nom.startswith("categoria"), "nomes_full": False,
                      "de_rol": True})
    return items


def configuracio(request):
    from .vistes_serveis import menu_serveis
    from .vistes_tauler import pot_entrar_tauler
    user = getattr(request, "user", None)
    autenticat = bool(user and user.is_authenticated)
    principal = SimpleLazyObject(lambda: _menu_principal(request) if autenticat else [])
    variables = {
        "pot_tauler": bool(autenticat and pot_entrar_tauler(user)),
        "menu_general": SimpleLazyObject(lambda: [m for m in principal if not m["de_rol"]]),
        "menu_rol": SimpleLazyObject(lambda: [m for m in principal if m["de_rol"]]),
        "menu_inferior": SimpleLazyObject(lambda: [m for m in principal if not m["nomes_full"]][:4]),
        "menu_serveis": SimpleLazyObject(lambda: menu_serveis(request) if autenticat else []),
    }
    try:
        variables["config"] = Configuracio.actual()
        tema = Preferencies.tema_de(user) if autenticat else ""
    except (OperationalError, ProgrammingError):  # encara no s'ha fet el migrate
        variables["config"] = Configuracio()
        tema = ""
    variables["tema"] = tema_efectiu(request, tema, variables["config"], autenticat)
    return variables


TEMES_VALIDS = {Preferencies.CLAR, Preferencies.FOSC, Preferencies.AUTOMATIC}


def tema_efectiu(request, tema_usuari, config, autenticat):
    """clar, fosc o automatic: el de la persona; sense sessió, el darrer triat en aquest dispositiu
    (galeta, per a la pantalla d'entrar); si no, el de Tauler › General."""
    if tema_usuari in TEMES_VALIDS:
        return tema_usuari
    galeta = request.COOKIES.get("tema", "")
    if not autenticat and galeta in TEMES_VALIDS:
        return galeta
    return Preferencies.FOSC if config.mode_fosc else Preferencies.CLAR
