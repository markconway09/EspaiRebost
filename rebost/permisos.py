"""Catàleg de permisos que l'administrador pot activar o desactivar per a cada usuari.

Cada interruptor de la pantalla d'usuaris correspon a un o més permisos de Django.
Els ROLS són plantilles: en triar-ne un es marquen els interruptors habituals, però
després es poden afegir o treure permisos un per un. El rol es guarda com a grup
(sense permisos propis), només per saber quina «vista» té cada persona.
"""

from django.contrib.auth.models import Group, Permission

# (clau, text, explicació, [codenames de l'app rebost])
AREES = [
    ("Tenda i estoc (voluntariat)", [
        ("tenda", "Atendre famílies a la tenda",
         "Obrir la cistella d'una família, afegir productes i finalitzar el lliurament.", ["add_lliurament"]),
        ("calendari", "Veure el calendari de cites",
         "Calendari del mes amb les famílies que han de venir cada dia.", ["view_cita"]),
        ("marcar_cites", "Marcar cites com a «no s'ha presentat»",
         "Des del calendari, quan una família no ve.", ["marcar_cites"]),
        ("lliuraments", "Veure els lliuraments fets", "Llistat de lliuraments i el detall de cadascun.",
         ["view_lliurament"]),
        ("anullar", "Anul·lar lliuraments", "Desfer un lliurament ja finalitzat (retorna estoc i punts).",
         ["change_lliurament"]),
        ("estoc", "Veure l'estoc", "Què hi ha al magatzem i la fitxa de cada producte.",
         ["view_producte", "view_categoria"]),
        ("entrades", "Entrades d'estoc i recomptes", "Registrar productes que arriben i fer inventari.",
         ["add_movimentestoc"]),
        ("productes", "Crear i editar productes", "Nom, punts, màxims, codis de barres…",
         ["add_producte", "change_producte"]),
        ("informes", "Informes de la tenda", "Què s'esgota, què surt, compres suggerides i descàrregues CSV.",
         ["view_movimentestoc"]),
        ("etiquetes", "Imprimir etiquetes", "Etiquetes de producte, per a la prestatgeria.", ["imprimir_etiquetes"]),
    ]),
    ("Serveis Socials", [
        ("families", "Veure les famílies", "Entrar al tauler de Serveis Socials i veure els expedients.",
         ["view_habitatge"]),
        ("families_alta", "Donar d'alta famílies", "", ["add_habitatge"]),
        ("families_editar", "Editar les famílies", "Dades, persones, especificitats, punts i revisions.",
         ["change_habitatge"]),
        ("families_esborrar", "Esborrar famílies", "Esborrar definitivament totes les dades d'una família.",
         ["delete_habitatge"]),
        ("cites", "Programar cites", "Posar, moure i treure les cites de cada família.",
         ["view_cita", "add_cita", "change_cita", "delete_cita", "marcar_cites"]),
        ("horaris", "Canviar els horaris d'atenció", "Dies, hores i famílies per franja.", ["gestionar_horaris"]),
        ("trams", "Canviar els trams de punts", "Punts suggerits segons les persones de l'habitatge.",
         ["view_trampunts", "add_trampunts", "change_trampunts", "delete_trampunts"]),
        ("exportar", "Exportar les famílies (Excel / CSV)", "Descarregar el llistat de famílies.", ["exportar_dades"]),
    ]),
    ("Administració", [
        ("configuracio", "Configuració de la tenda i del programa", "Nom, color, regles de la tenda, orígens…",
         ["view_configuracio", "change_configuracio"]),
        ("categories", "Categories de productes", "Crear, editar i esborrar categories.",
         ["view_categoria", "add_categoria", "change_categoria", "delete_categoria"]),
        ("administrar", "Usuaris, còpies, activitat i manteniment",
         "Pot crear usuaris i canviar-ne els permisos. Doneu-lo només a persones de confiança.", ["administrar"]),
    ]),
]
INTERRUPTORS = {clau: (text, ajuda, codis) for _, items in AREES for clau, text, ajuda, codis in items}

ADMINISTRADOR = "administrador"
PERSONALITZAT = "personalitzat"
# clau: (nom del grup, text, explicació, interruptors marcats per defecte)
ROLS = {
    "voluntariat": ("Voluntariat", "Voluntariat",
                    "Tenda, calendari i estoc. No veu el tauler de les famílies.",
                    ["tenda", "calendari", "marcar_cites", "lliuraments", "estoc", "entrades", "etiquetes"]),
    "serveis": ("Serveis Socials", "Serveis Socials",
                "Tauler de Serveis Socials: famílies, cites, punts i revisions. No veu la tenda ni l'estoc.",
                ["families", "families_alta", "families_editar", "families_esborrar", "cites", "horaris",
                 "trams", "exportar"]),
}
NOMS_GRUPS = {nom_grup: clau for clau, (nom_grup, *_resta) in ROLS.items()}


def codis_de(interruptors):
    return sorted({c for i in interruptors for c in INTERRUPTORS[i][2]})


def permisos_de(interruptors):
    return Permission.objects.filter(content_type__app_label="rebost", codename__in=codis_de(interruptors))


def interruptors_de(usuari):
    """Interruptors que té activats un usuari (per permisos directes)."""
    tinc = set(usuari.user_permissions.filter(content_type__app_label="rebost").values_list("codename", flat=True))
    return [clau for clau, (_, _, codis) in INTERRUPTORS.items() if set(codis) <= tinc]


def rol_de(usuari):
    if usuari.is_superuser:
        return ADMINISTRADOR
    for nom in usuari.groups.values_list("name", flat=True):
        if nom in NOMS_GRUPS:
            return NOMS_GRUPS[nom]
    return PERSONALITZAT


def text_rol(usuari):
    clau = rol_de(usuari)
    if clau == ADMINISTRADOR:
        return "Administrador"
    if clau == PERSONALITZAT:
        return "Personalitzat"
    return ROLS[clau][1]


def grups_de_rols():
    """Crea (si cal) els grups dels rols. Els grups no porten permisos: van a cada usuari."""
    return {clau: Group.objects.get_or_create(name=nom)[0] for clau, (nom, *_r) in ROLS.items()}


def aplicar(usuari, rol, interruptors=None):
    """Posa el rol i els permisos d'un usuari (si no es diuen, els per defecte del rol)."""
    grups = grups_de_rols()
    usuari.is_superuser = usuari.is_staff = rol == ADMINISTRADOR
    usuari.save()
    usuari.groups.remove(*grups.values())
    if rol in ROLS:
        usuari.groups.add(grups[rol])
    if interruptors is None:
        interruptors = ROLS[rol][3] if rol in ROLS else []
    usuari.user_permissions.set(permisos_de(interruptors))
