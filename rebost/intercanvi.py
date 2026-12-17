"""Exportar i importar TOTES les dades en un fitxer Excel (una còpia completa que es pot llegir).

El fitxer exportat té un full per a cada cosa: famílies, categories, productes (amb l'estoc), trams de punts,
configuració, usuaris (amb els permisos, l'aparença i la contrasenya xifrada), cites, lliuraments, moviments
d'estoc i el registre d'activitat. Es pot tornar a importar aquí o en una altra instal·lació: és la manera de
passar les dades d'un ordinador a un altre, de restaurar-les o de carregar el catàleg en una instal·lació nova.
També s'importa:
- el registre de Serveis Socials (full «Directori Usuaris»), com l'ordre importar_families;
- el llistat de famílies que es descarrega des de Serveis Socials (Exportar, Excel).

Importar no esborra mai res (només els trams de punts, que se substitueixen sencers pels del fitxer): afegeix
el que és nou i actualitza el que ha canviat. Cada fila es busca per la seva clau: el codi (famílies, categories,
productes), el nom d'usuari, la família i l'hora (cites), la família i l'hora d'inici (lliuraments)… El que hi ha
a la base de dades i no surt al fitxer només s'avisa. L'historial (lliuraments, moviments, activitat) només
s'afegeix: el que ja hi és no es toca. Abans de desar es mostra què es
farà, i ho torna a calcular en confirmar (per si mentrestant ha canviat alguna cosa).
"""

import datetime
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.contrib.auth.hashers import identify_hasher
from django.contrib.auth.models import Permission, User
from django.core.management.base import CommandError
from django.db import models, transaction
from django.utils import timezone

from . import permisos
from .excel import escriure_llibre, llegir_full, noms_fulls
from .models import (Activitat, Categoria, Cita, Configuracio, Habitatge, LiniaLliurament, Lliurament,
                     MovimentEstoc, Preferencies, Producte, TramPunts)

FULL_FAMILIES, FULL_CATEGORIES, FULL_PRODUCTES = "Famílies", "Categories", "Productes"
FULL_TRAMS, FULL_CONFIG, FULL_USUARIS = "Trams de punts", "Configuració", "Usuaris"
FULL_CITES, FULL_LLIURAMENTS, FULL_MOVIMENTS, FULL_ACTIVITAT = "Cites", "Lliuraments", "Moviments d'estoc", "Activitat"
FULLS_COMPLET = (FULL_FAMILIES, FULL_CATEGORIES, FULL_PRODUCTES, FULL_TRAMS, FULL_CONFIG, FULL_USUARIS,
                 FULL_CITES, FULL_LLIURAMENTS, FULL_MOVIMENTS, FULL_ACTIVITAT)
FULL_REGISTRE = "Directori Usuaris"

# (camp, títol de la columna, amplada, tipus). El que hi ha entre parèntesis al títol no compta en llegir.
COL_FAMILIES = [
    ("codi", "Codi", 8, "text"),
    ("nom_principal", "Nom principal", 34, "text"),
    ("nom_suplent", "Nom suplent", 28, "text"),
    ("telefon", "Telèfon", 24, "text"),
    ("actiu", "Actiu", 7, "sino"),
    ("adults", "Adults (13-65)", 9, "enter"),
    ("seniors", "Sèniors (més de 65)", 9, "enter"),
    ("nens", "Nens (4-12)", 9, "enter"),
    ("infants", "Infants (0-3)", 9, "enter"),
    ("halal", "Halal", 7, "sino"),
    ("celiac", "Celíac", 7, "sino"),
    ("lactosa", "Lactosa", 8, "sino"),
    ("alergies", "Al·lèrgies", 20, "text"),
    ("punts_periode", "Punts per període (en blanc: segons els trams)", 12, "enter"),
    ("periodicitat_mesos", "Periodicitat (mesos)", 10, "periodicitat"),
    ("data_inici_periode", "Inici del primer període", 12, "data"),
    ("data_revisio", "Data de revisió", 12, "data"),
    ("comentaris", "Comentaris", 45, "llarg"),
]
COL_CATEGORIES = [
    ("codi", "Codi", 8, "text"),
    ("nom", "Nom", 28, "text"),
    ("descripcio", "Exemples", 50, "text"),
    ("ordre", "Ordre", 8, "enter"),
    ("color", "Color", 10, "text"),
]
COL_PRODUCTES = [
    ("codi", "Codi", 10, "text"),
    ("categoria", "Categoria (codi)", 10, "text"),
    ("nom", "Producte", 30, "text"),
    ("unitat", "Unitat", 22, "text"),
    ("codi_barres", "Codi de barres", 16, "text"),
    ("punts", "Punts per unitat", 9, "num"),
    ("max_petit", "Màxim habitatge petit (en blanc: sense límit)", 12, "enter"),
    ("max_gran", "Màxim habitatge gran (en blanc: sense límit)", 12, "enter"),
    ("estoc_minim", "Estoc mínim", 9, "enter"),
    ("conte_gluten", "Conté gluten", 8, "sino"),
    ("conte_lactosa", "Conté lactosa", 8, "sino"),
    ("es_halal", "És halal", 8, "sino"),
    ("alergens", "Al·lèrgens", 20, "text"),
    ("actiu", "Actiu", 7, "sino"),
    ("estoc", "Estoc", 9, "enter_signe"),
    ("recomptar", "Cal recomptar", 9, "sino"),
]
COL_TRAMS = [
    ("persones_min", "Mínim de persones", 12, "enter"),
    ("persones_max", "Màxim de persones", 12, "enter"),
    ("punts", "Punts per període", 12, "enter"),
]
COL_CONFIG = [
    ("camp", "Opció", 24, "text"),
    ("nom", "Descripció", 55, "text"),
    ("valor", "Valor", 40, "llarg"),
]
COL_USUARIS = [
    ("usuari", "Usuari", 16, "text"),
    ("nom", "Nom", 18, "text"),
    ("cognoms", "Cognoms", 22, "text"),
    ("correu", "Correu electrònic", 26, "text"),
    ("actiu", "Actiu", 7, "sino"),
    ("rol", "Rol", 16, "text"),
    ("permisos", "Permisos (codis, separats per comes)", 60, "llarg"),
    ("tema", "Aparença (clar, fosc, automatic)", 12, "text"),
    ("alta", "Alta", 18, "datahora"),
    ("contrasenya", "Contrasenya (xifrada: no es pot llegir)", 40, "text"),
]
COL_CITES = [
    ("familia", "Família (codi)", 10, "text"),
    ("data_hora", "Dia i hora", 18, "datahora"),
    ("estat", "Estat", 16, "text"),
    ("nota", "Nota", 30, "llarg"),
    ("lliurament", "Lliurament (núm.)", 10, "enter"),
    ("creat", "Creada", 18, "datahora"),
    ("creat_per", "Creada per (usuari)", 14, "text"),
]
COL_LLIURAMENTS = [
    ("num", "Núm.", 8, "enter"),
    ("familia", "Família (codi)", 10, "text"),
    ("estat", "Estat", 12, "text"),
    ("voluntari", "Voluntari (usuari)", 14, "text"),
    ("data_inici", "Inici", 18, "datahora"),
    ("data_finalitzacio", "Finalitzat", 18, "datahora"),
    ("nota", "Nota", 24, "text"),
    ("producte", "Producte (codi)", 12, "text"),
    ("quantitat", "Quantitat", 9, "enter"),
    ("punts_unitat", "Punts per unitat", 9, "num"),
]
COL_MOVIMENTS = [
    ("data", "Data", 18, "datahora"),
    ("producte", "Producte (codi)", 12, "text"),
    ("tipus", "Tipus", 16, "text"),
    ("quantitat", "Quantitat", 9, "enter_signe"),
    ("origen", "Origen", 16, "text"),
    ("nota", "Nota", 30, "text"),
    ("usuari", "Usuari", 14, "text"),
    ("lliurament", "Lliurament (núm.)", 10, "enter"),
]
COL_ACTIVITAT = [
    ("data", "Data", 18, "datahora"),
    ("usuari", "Usuari", 14, "text"),
    ("tipus", "Tipus", 14, "text"),
    ("descripcio", "Descripció", 70, "llarg"),
    ("enllac", "Enllaç", 30, "text"),
]


class ErrorValor(ValueError):
    pass


# ---------------------------------------------------------------------------
# Exportar
# ---------------------------------------------------------------------------

def _per_exportar(obj, camp, tipus):
    if camp == "categoria":
        return obj.categoria.codi
    valor = getattr(obj, camp)
    return "" if valor is None and tipus == "text" else valor


def _local(dt):
    """Data i hora local, sense zona (com es veu a l'Excel)."""
    return timezone.localtime(dt).replace(tzinfo=None, microsecond=0) if dt else None


def _usuari(u):
    return u.get_username() if u else ""


def _text_config(valor):
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
    if isinstance(valor, datetime.time):
        return valor.strftime("%H:%M")
    return "" if valor is None else str(valor)


def _files_config():
    config = Configuracio.actual()
    return [[f.name, str(f.verbose_name), _text_config(getattr(config, f.name))]
            for f in Configuracio._meta.fields if f.name != "id"]


def _files_usuaris():
    temes = dict(Preferencies.objects.values_list("usuari_id", "tema"))
    files = []
    for u in User.objects.order_by("username"):
        codis = sorted(u.user_permissions.filter(content_type__app_label="rebost").values_list("codename", flat=True))
        files.append([u.username, u.first_name, u.last_name, u.email, u.is_active, permisos.rol_de(u),
                      ", ".join(codis), temes.get(u.pk, ""), _local(u.date_joined), u.password])
    return files


def _files_cites():
    return [[c.habitatge.codi, _local(c.data_hora), c.get_estat_display(), c.nota, c.lliurament_id,
             _local(c.creat), _usuari(c.creat_per)]
            for c in Cita.objects.select_related("habitatge", "creat_per").order_by("data_hora", "pk")]


def _files_lliuraments():
    files = []
    qs = (Lliurament.objects.select_related("habitatge", "voluntari").prefetch_related("linies__producte")
          .order_by("data_inici", "pk"))
    for l in qs:
        cap = [l.pk, l.habitatge.codi if l.habitatge else "", l.get_estat_display(), _usuari(l.voluntari),
               _local(l.data_inici), _local(l.data_finalitzacio), l.nota]
        linies = list(l.linies.all())
        if not linies:
            files.append(cap + ["", None, None])
        for li in linies:
            files.append(cap + [li.producte.codi, li.quantitat, li.punts_unitat])
    return files


def _files_moviments():
    return [[_local(m.data), m.producte.codi, m.get_tipus_display(), m.quantitat, m.origen, m.nota,
             _usuari(m.usuari), m.lliurament_id]
            for m in MovimentEstoc.objects.select_related("producte", "usuari").order_by("data", "pk")]


def _files_activitat():
    return [[_local(a.data), a.nom_usuari, a.get_tipus_display(), a.descripcio, a.enllac]
            for a in Activitat.objects.order_by("data", "pk")]


def exporta(color="#2f6b45"):
    """Totes les dades en un sol Excel. Retorna (bytes del .xlsx, {full: files})."""
    def files_de(columnes, qs):
        return [[_per_exportar(o, c, t) for c, _, _, t in columnes] for o in qs]

    taules = [
        (FULL_FAMILIES, COL_FAMILIES, files_de(COL_FAMILIES, Habitatge.objects.order_by("codi"))),
        (FULL_CATEGORIES, COL_CATEGORIES, files_de(COL_CATEGORIES, Categoria.objects.order_by("ordre", "codi"))),
        (FULL_PRODUCTES, COL_PRODUCTES, files_de(COL_PRODUCTES, Producte.objects.select_related("categoria")
                                                 .order_by("categoria__ordre", "categoria__codi", "codi"))),
        (FULL_TRAMS, COL_TRAMS, files_de(COL_TRAMS, TramPunts.objects.all())),
        (FULL_CONFIG, COL_CONFIG, _files_config()),
        (FULL_USUARIS, COL_USUARIS, _files_usuaris()),
        (FULL_CITES, COL_CITES, _files_cites()),
        (FULL_LLIURAMENTS, COL_LLIURAMENTS, _files_lliuraments()),
        (FULL_MOVIMENTS, COL_MOVIMENTS, _files_moviments()),
        (FULL_ACTIVITAT, COL_ACTIVITAT, _files_activitat()),
    ]
    tipus_excel = {"periodicitat": "enter", "enter_signe": "enter"}
    fulls, comptes = [], {}
    for nom, columnes, files in taules:
        fulls.append((nom, [(titol, amplada, tipus_excel.get(t, t)) for _, titol, amplada, t in columnes], files))
        comptes[nom] = len(files)
    return escriure_llibre(fulls, color=color), comptes


# ---------------------------------------------------------------------------
# Llegir els valors
# ---------------------------------------------------------------------------

_SI = {"sí", "si", "s", "x", "1", "true", "vertader", "cert", "yes", "y"}
_NO = {"no", "n", "0", "false", "fals"}
_PERIODICITATS = {nom.lower(): mesos for mesos, nom in Habitatge.PERIODICITATS}


def _net(valor):
    return re.sub(r"[ \t\xa0]+", " ", str(valor)).strip() if valor is not None else ""


def _clau(titol):
    """Títol de columna sense el que hi ha entre parèntesis, en minúscules."""
    return re.sub(r"\s+", " ", re.sub(r"\(.*?\)", "", _net(titol))).strip().lower()


def _converteix(text, tipus):
    """Text d'una cel·la → valor (None si és buida). Llança ErrorValor si no s'entén."""
    text = _net(text) if tipus != "llarg" else str(text or "").strip()
    if text == "":
        return None
    if tipus in ("text", "llarg"):
        return re.sub(r"^(\d+)\.0$", r"\1", text)  # un número que l'Excel ha desat com a 12.0
    if tipus in ("enter", "enter_signe"):
        try:
            numero = Decimal(text.replace(",", "."))
        except InvalidOperation:
            raise ErrorValor(f"«{text}» no és un número")
        if numero != numero.to_integral_value():
            raise ErrorValor(f"«{text}» no és un nombre enter")
        if numero < 0 and tipus == "enter":
            raise ErrorValor(f"«{text}» no és un nombre enter positiu")
        return int(numero)
    if tipus == "num":
        try:
            numero = Decimal(text.replace(",", "."))
        except InvalidOperation:
            raise ErrorValor(f"«{text}» no és un número")
        if numero < 0:
            raise ErrorValor(f"«{text}» és negatiu")
        return numero
    if tipus == "sino":
        if text.lower() in _SI:
            return True
        if text.lower() in _NO:
            return False
        raise ErrorValor(f"«{text}» no és Sí ni No")
    if tipus == "periodicitat":
        if text.lower() in _PERIODICITATS:
            return _PERIODICITATS[text.lower()]
        mesos = _converteix(text, "enter")
        if mesos not in dict(Habitatge.PERIODICITATS):
            raise ErrorValor(f"la periodicitat ha de ser 1, 2, 3 o 6 mesos (no «{text}»)")
        return mesos
    if tipus == "data":
        if re.fullmatch(r"\d+(\.\d+)?", text):  # data de l'Excel: dies des del 30-12-1899
            return datetime.date(1899, 12, 30) + datetime.timedelta(days=int(float(text)))
        for format_data in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.datetime.strptime(text, format_data).date()
            except ValueError:
                pass
        raise ErrorValor(f"«{text}» no és una data")
    if tipus == "datahora":
        if re.fullmatch(r"\d+(\.\d+)?", text):  # data i hora de l'Excel: dies (i fracció) des del 30-12-1899
            segons = round(float(text) * 86400)
            local = datetime.datetime(1899, 12, 30) + datetime.timedelta(seconds=segons)
        else:
            local = None
            for format_data in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y %H:%M:%S",
                                "%d/%m/%Y %H:%M", "%Y-%m-%d", "%d/%m/%Y"):
                try:
                    local = datetime.datetime.strptime(text, format_data)
                    break
                except ValueError:
                    pass
            if local is None:
                raise ErrorValor(f"«{text}» no és una data i hora")
        return timezone.make_aware(local)
    if tipus == "hora":
        if re.fullmatch(r"0?(\.\d+)?", text) and text not in ("", "0"):  # hora de l'Excel: fracció del dia
            segons = round(float(text) * 86400) % 86400
            return datetime.time(segons // 3600, segons % 3600 // 60)
        for format_hora in ("%H:%M", "%H:%M:%S"):
            try:
                return datetime.datetime.strptime(text, format_hora).time()
            except ValueError:
                pass
        raise ErrorValor(f"«{text}» no és una hora (ha de ser com 16:30)")
    raise AssertionError(tipus)


def _taula(fitxer, full, columnes, clau="codi"):
    """Files del full com a (número de fila, {camp: text}). Només hi ha els camps de les columnes que hi són.
    La columna `clau` (la que identifica cada fila) és obligatòria."""
    files = llegir_full(fitxer, full)
    num = next((i for i, f in enumerate(files) if any(_net(c) for c in f)), None)
    if num is None:
        return []
    per_titol = {_clau(titol): camp for camp, titol, _, _ in columnes}
    index = {}
    for j, titol in enumerate(files[num]):
        camp = per_titol.get(_clau(titol))
        if camp and camp not in index:
            index[camp] = j
    if clau not in index:
        titol = next(t for c, t, _, _ in columnes if c == clau).split(" (")[0]
        raise ErrorValor(f"al full «{full}» no hi ha la columna «{titol}»")
    return [(n, {camp: (f[j] if j < len(f) else None) for camp, j in index.items()})
            for n, f in enumerate(files[num + 1:], start=num + 2) if any(_net(c) for c in f)]


# ---------------------------------------------------------------------------
# Analitzar el fitxer (què es farà)
# ---------------------------------------------------------------------------

@dataclass
class Canvi:
    codi: str
    nom: str
    nou: bool
    canvis: list = field(default_factory=list)  # [(camp, abans, després)]


@dataclass
class Seccio:
    titol: str
    femeni: bool = True
    canvis: list = field(default_factory=list)      # Canvi (nous i modificats)
    iguals: int = 0
    absents: list = field(default_factory=list)     # textos dels que no surten al fitxer
    esborra_absents: bool = False                   # els que no surten al fitxer s'esborren (trams de punts)

    @property
    def nous(self):
        return [c for c in self.canvis if c.nou]

    @property
    def modificats(self):
        return [c for c in self.canvis if not c.nou]

    @property
    def text_nous(self):
        return "noves" if self.femeni else "nous"

    @property
    def text_modificats(self):
        return "actualitzades" if self.femeni else "actualitzats"


@dataclass
class Pla:
    format: str = ""                                 # "complet" o "registre"
    seccions: list = field(default_factory=list)
    estoc: list = field(default_factory=list)        # (producte, abans, després)
    errors: list = field(default_factory=list)
    avisos: list = field(default_factory=list)
    desar: list = field(default_factory=list)        # objectes a desar, en ordre
    despres: list = field(default_factory=list)      # funcions a cridar un cop desat (permisos, aparença…)
    esborrar: list = field(default_factory=list)     # objectes a esborrar (només trams de punts)
    estoc_directe: bool = False                      # el fitxer porta l'historial: l'estoc es posa sense ajust

    @property
    def hi_ha_canvis(self):
        return bool(self.desar or self.estoc or self.despres or self.esborrar)


def _etiqueta(model, camp):
    if camp == "categoria":
        return "categoria"
    return str(model._meta.get_field(camp).verbose_name)


def _mostra(valor):
    if valor is None or valor == "":
        return "(buit)"
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
    if isinstance(valor, datetime.datetime):
        return _local(valor).strftime("%d/%m/%Y %H:%M") if timezone.is_aware(valor) else valor.strftime("%d/%m/%Y %H:%M")
    if isinstance(valor, datetime.time):
        return valor.strftime("%H:%M")
    if isinstance(valor, datetime.date):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, Decimal):
        return f"{valor.normalize():f}".replace(".", ",")
    text = str(valor)
    return text if len(text) <= 80 else text[:77] + "…"


def _posa_valors(obj, fila, columnes, n, full, errors, omet=()):
    """Posa a obj els valors de la fila; retorna [(camp, abans, després)] dels que canvien."""
    canvis = []
    for camp, _, _, tipus in columnes:
        if camp == "codi" or camp in omet or camp not in fila:
            continue
        try:
            valor = _converteix(fila[camp], tipus)
        except ErrorValor as e:
            errors.append(f"{full}, fila {n}, «{_etiqueta(type(obj), camp)}»: {e}.")
            continue
        model_camp = obj._meta.get_field(camp)
        if valor is None:
            if tipus in ("text", "llarg"):
                valor = None if model_camp.null else ""
            elif not model_camp.null:
                continue  # buit en un camp obligatori (número, data, sí/no): no es toca
        llargada = getattr(model_camp, "longitud", None) or getattr(model_camp, "max_length", None)
        if isinstance(valor, str) and llargada and len(valor) > llargada and tipus != "llarg":
            errors.append(f"{full}, fila {n}, «{_etiqueta(type(obj), camp)}»: massa llarg (màxim {llargada} caràcters).")
            continue
        abans = getattr(obj, camp)
        if isinstance(valor, str) or (valor is None and isinstance(abans, str)):
            diferent = (abans or "") != (valor or "")  # buit i «None» són el mateix en un text
        else:
            diferent = abans != valor  # en un número no: buit (sense límit) no és 0
        if diferent:
            canvis.append((camp, abans, valor))
            setattr(obj, camp, valor)
    return canvis


def _codi(text, full, n, errors, model):
    codi = _converteix(text, "text") or ""
    if not codi:
        errors.append(f"{full}, fila {n}: falta el codi.")
        return None
    maxim = model._meta.get_field("codi").max_length
    if len(codi) > maxim:
        errors.append(f"{full}, fila {n}: el codi «{codi}» és massa llarg (màxim {maxim} caràcters).")
        return None
    return codi


def _registra(pla, seccio, obj, nom, canvis, model, codi=None):
    """Afegeix l'objecte al pla si és nou o ha canviat. `model` None: els canvis ja porten l'etiqueta."""
    codi = obj.codi if codi is None else codi
    if model is not None:
        canvis = [(_etiqueta(model, c), a, d) for c, a, d in canvis]
    if obj.pk is None:
        seccio.canvis.append(Canvi(codi, nom, True))
        pla.desar.append(obj)
    elif canvis:
        seccio.canvis.append(Canvi(codi, nom, False, [(c, _mostra(a), _mostra(d)) for c, a, d in canvis]))
        pla.desar.append(obj)
    else:
        seccio.iguals += 1


def _analitza_categories(pla, fitxer, full):
    seccio = Seccio("Categories")
    pla.seccions.append(seccio)
    existents = {c.codi: c for c in Categoria.objects.all()}
    vistes = {}
    for n, fila in _taula(fitxer, full, COL_CATEGORIES):
        codi = _codi(fila["codi"], full, n, pla.errors, Categoria)
        if codi is None:
            continue
        if codi in vistes:
            pla.errors.append(f"{full}, fila {n}: el codi «{codi}» surt dues vegades.")
            continue
        obj = existents.get(codi) or Categoria(codi=codi)
        if "color" in fila and _net(fila["color"]):
            color = _net(fila["color"])
            color = color if color.startswith("#") else "#" + color
            if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
                pla.errors.append(f"{full}, fila {n}: el color ha de ser com #2f6b45 (no «{_net(fila['color'])}»).")
            fila = {**fila, "color": color.lower()}
        canvis = _posa_valors(obj, fila, COL_CATEGORIES, n, full, pla.errors)
        if not obj.nom:
            pla.errors.append(f"{full}, fila {n}: la categoria «{codi}» no té nom.")
        vistes[codi] = obj
        _registra(pla, seccio, obj, obj.nom, canvis, Categoria)
    seccio.absents = [str(c) for codi, c in existents.items() if codi not in vistes]
    return {**existents, **vistes}


def _analitza_productes(pla, fitxer, full, categories, amb_estoc):
    seccio = Seccio("Productes", femeni=False)
    pla.seccions.append(seccio)
    existents = {p.codi: p for p in Producte.objects.select_related("categoria")}
    barres = {p.codi_barres: p.codi for p in existents.values() if p.codi_barres}
    vistos = {}
    for n, fila in _taula(fitxer, full, COL_PRODUCTES):
        codi = _codi(fila["codi"], full, n, pla.errors, Producte)
        if codi is None:
            continue
        if codi in vistos:
            pla.errors.append(f"{full}, fila {n}: el codi «{codi}» surt dues vegades.")
            continue
        obj = existents.get(codi) or Producte(codi=codi)
        canvis = []
        codi_cat = _converteix(fila.get("categoria"), "text")
        if codi_cat:
            categoria = categories.get(codi_cat)
            if categoria is None:
                pla.errors.append(f"{full}, fila {n}: no hi ha cap categoria amb el codi «{codi_cat}».")
            elif obj.pk is None or obj.categoria_id is None or obj.categoria.codi != codi_cat:
                if obj.pk is not None:
                    canvis.append(("categoria", obj.categoria.codi, codi_cat))
                obj.categoria = categoria
        elif obj.pk is None:
            pla.errors.append(f"{full}, fila {n}: el producte «{codi}» no té categoria.")
        canvis += _posa_valors(obj, fila, COL_PRODUCTES, n, full, pla.errors, omet=("categoria", "estoc"))
        if not obj.nom:
            pla.errors.append(f"{full}, fila {n}: el producte «{codi}» no té nom.")
        if obj.codi_barres:
            altre = barres.get(obj.codi_barres)
            if altre and altre != codi:
                pla.errors.append(f"{full}, fila {n}: el codi de barres {obj.codi_barres} ja és del producte {altre}.")
            barres[obj.codi_barres] = codi
        vistos[codi] = obj
        _registra(pla, seccio, obj, f"{obj.nom} ({obj.unitat})" if obj.unitat else obj.nom, canvis, Producte)
        if amb_estoc and "estoc" in fila:
            try:
                estoc = _converteix(fila["estoc"], "enter_signe")
            except ErrorValor as e:
                pla.errors.append(f"{full}, fila {n}, «estoc»: {e}.")
                continue
            abans = obj.estoc if obj.pk else 0
            if estoc is not None and estoc != abans:
                pla.estoc.append((obj, abans, estoc))
    seccio.absents = [str(p) for codi, p in existents.items() if codi not in vistos]
    return {**existents, **vistos}


def _codi_familia(text):
    codi = _converteix(text, "text") or ""
    return codi.zfill(3) if codi.isdigit() and len(codi) < 3 else codi  # «7» de l'Excel → «007»


def _analitza_families(pla, fitxer, full):
    seccio = Seccio("Famílies")
    pla.seccions.append(seccio)
    existents = {h.codi: h for h in Habitatge.objects.all()}
    per_nom = {h.nom_principal.strip().lower(): h.codi for h in existents.values()}
    vistes = {}
    for n, fila in _taula(fitxer, full, COL_FAMILIES):
        codi = _codi_familia(fila["codi"])
        if not codi:
            pla.errors.append(f"{full}, fila {n}: falta el codi.")
            continue
        if codi in vistes:
            pla.errors.append(f"{full}, fila {n}: el codi «{codi}» surt dues vegades.")
            continue
        obj = existents.get(codi) or Habitatge(codi=codi)
        if obj.pk is None:
            obj.nom_principal = ""
        canvis = _posa_valors(obj, fila, COL_FAMILIES, n, full, pla.errors, omet=("punts_periode",))
        # Punts: en blanc vol dir «els suggerits segons els trams» (com en desar la fitxa)
        if "punts_periode" in fila:
            try:
                punts = _converteix(fila["punts_periode"], "enter")
            except ErrorValor as e:
                pla.errors.append(f"{full}, fila {n}, «punts per període»: {e}.")
                punts = obj.punts_periode
            if punts is None:
                punts = TramPunts.punts_per(obj.persones_computables)
            if punts != obj.punts_periode:
                if obj.pk is not None:
                    canvis.append(("punts_periode", obj.punts_periode, punts))
                obj.punts_periode = punts
        if not obj.nom_principal:
            pla.errors.append(f"{full}, fila {n}: la família «{codi}» no té nom principal.")
        elif obj.pk is None and per_nom.get(obj.nom_principal.strip().lower(), codi) != codi:
            pla.avisos.append(f"{full}, fila {n}: ja hi ha una família amb el nom «{obj.nom_principal}» "
                              f"(codi {per_nom[obj.nom_principal.strip().lower()]}); se'n crearà una altra amb el codi {codi}.")
        if obj.adults + obj.seniors + obj.nens + obj.infants == 0:
            pla.errors.append(f"{full}, fila {n}: la família «{codi}» no té cap persona.")
        vistes[codi] = obj
        _registra(pla, seccio, obj, obj.nom_principal, canvis, Habitatge)
    seccio.absents = [f"{h.codi} · {h.nom_principal}" for codi, h in existents.items() if codi not in vistes]
    return {**existents, **vistes}


def _analitza_registre(pla, fitxer, full):
    from .management.commands.importar_families import planifica_registre

    seccio = Seccio("Famílies")
    pla.seccions.append(seccio)
    try:
        noves, canviades, absents, avisos = planifica_registre(llegir_full(fitxer, full))
    except CommandError as e:
        pla.errors.append(f"{full}: {e}")
        return
    pla.avisos += avisos
    for h in noves:
        seccio.canvis.append(Canvi(h.codi, h.nom_principal, True))
        pla.desar.append(h)
    for h, canvis in canviades:
        seccio.canvis.append(Canvi(h.codi, h.nom_principal, False,
                                   [(_etiqueta(Habitatge, c), _mostra(a), _mostra(d)) for c, (a, d) in canvis.items()]))
        pla.desar.append(h)
    seccio.iguals = Habitatge.objects.count() - len(canviades) - len(absents)
    seccio.absents = [f"{h.codi} · {h.nom_principal}" for h in absents]


# ---------------------------------------------------------------------------
# Còpia completa: usuaris, configuració, trams, cites, lliuraments, moviments i activitat
# ---------------------------------------------------------------------------

def _seg(dt):
    """Data i hora al segon (és la precisió del fitxer), per comparar."""
    return timezone.localtime(dt).replace(microsecond=0) if dt else None


def _tria(text, opcions, defecte=None):
    """Valor d'unes opcions de Django a partir de la clau o del text («Finalitzat» o «finalitzat»)."""
    net = _net(text).lower()
    if not net:
        return defecte
    for clau, nom in opcions:
        if net in (str(clau).lower(), str(nom).lower()):
            return clau
    raise ErrorValor(f"«{_net(text)}» no és cap de: {', '.join(str(n) for _, n in opcions)}")


def _llegeix(pla, full, n, fila, camp, tipus, titol, obligatori=False):
    """Valor convertit d'una cel·la (o None). Els errors van al pla."""
    try:
        valor = _converteix(fila.get(camp), tipus)
    except ErrorValor as e:
        pla.errors.append(f"{full}, fila {n}, «{titol}»: {e}.")
        return None
    if valor is None and obligatori:
        pla.errors.append(f"{full}, fila {n}: falta «{titol}».")
    return valor


def _nom_rol(clau):
    return {permisos.ADMINISTRADOR: "Administrador", permisos.PERSONALITZAT: "Personalitzat"}.get(
        clau, permisos.ROLS.get(clau, ("", clau))[1])


def _posa_permisos(usuari, rol, codis):
    grups = permisos.grups_de_rols()
    usuari.is_superuser = usuari.is_staff = rol == permisos.ADMINISTRADOR
    usuari.save(update_fields=["is_superuser", "is_staff"])
    usuari.groups.remove(*grups.values())
    if rol in permisos.ROLS:
        usuari.groups.add(grups[rol])
    usuari.user_permissions.set(Permission.objects.filter(content_type__app_label="rebost", codename__in=codis))


def _analitza_usuaris(pla, fitxer, full, usuari_actual):
    seccio = Seccio("Usuaris", femeni=False)
    pla.seccions.append(seccio)
    existents = {u.username: u for u in User.objects.all()}
    temes = dict(Preferencies.objects.values_list("usuari_id", "tema"))
    codis_valids = set(Permission.objects.filter(content_type__app_label="rebost").values_list("codename", flat=True))
    rols = [(permisos.ADMINISTRADOR, "Administrador"), (permisos.PERSONALITZAT, "Personalitzat")] + \
        [(clau, nom) for clau, (_g, nom, *_r) in permisos.ROLS.items()]
    vistos = {}
    for n, fila in _taula(fitxer, full, COL_USUARIS, clau="usuari"):
        nom = _converteix(fila["usuari"], "text")
        if not nom or len(nom) > 150:
            pla.errors.append(f"{full}, fila {n}: falta el nom d'usuari o és massa llarg.")
            continue
        if nom in vistos:
            pla.errors.append(f"{full}, fila {n}: l'usuari «{nom}» surt dues vegades.")
            continue
        obj = existents.get(nom) or User(username=nom)
        jo = usuari_actual is not None and obj.pk is not None and obj.pk == usuari_actual.pk
        canvis = []
        for camp, attr, titol in (("nom", "first_name", "nom"), ("cognoms", "last_name", "cognoms"),
                                  ("correu", "email", "correu electrònic")):
            if camp in fila:
                valor = _llegeix(pla, full, n, fila, camp, "text", titol) or ""
                if valor != getattr(obj, attr):
                    canvis.append((titol, getattr(obj, attr), valor))
                    setattr(obj, attr, valor)
        if "actiu" in fila:
            actiu = _llegeix(pla, full, n, fila, "actiu", "sino", "actiu")
            if actiu is not None and actiu != obj.is_active:
                if jo:
                    pla.avisos.append(f"{full}, fila {n}: el vostre usuari no es desactiva (sou qui importa).")
                else:
                    canvis.append(("actiu", obj.is_active, actiu))
                    obj.is_active = actiu

        # Rol i permisos (es posen després de desar l'usuari)
        rol_abans = permisos.rol_de(obj) if obj.pk else None
        codis_abans = set(obj.user_permissions.filter(content_type__app_label="rebost")
                          .values_list("codename", flat=True)) if obj.pk else set()
        rol, codis = rol_abans or permisos.PERSONALITZAT, set(codis_abans)
        if "rol" in fila:
            try:
                rol = _tria(fila["rol"], rols, rol)
            except ErrorValor as e:
                pla.errors.append(f"{full}, fila {n}, «rol»: {e}.")
        if "permisos" in fila:
            codis = {c for c in re.split(r"[\s,;]+", _net(fila["permisos"])) if c}
            desconeguts = codis - codis_valids
            if desconeguts:
                pla.avisos.append(f"{full}, fila {n}: permisos que no existeixen en aquesta versió (no es posen): "
                                  f"{', '.join(sorted(desconeguts))}.")
                codis -= desconeguts
        if obj.pk is None or (rol, codis) != (rol_abans, codis_abans):
            if jo:
                pla.avisos.append(f"{full}, fila {n}: els vostres propis permisos no es canvien (sou qui importa).")
            else:
                if obj.pk is not None:
                    canvis.append(("rol i permisos", f"{_nom_rol(rol_abans)} ({len(codis_abans)} permisos)",
                                   f"{_nom_rol(rol)} ({len(codis)} permisos)"))
                pla.despres.append(lambda u=obj, r=rol, c=codis: _posa_permisos(u, r, c))

        if "tema" in fila:
            try:
                tema = _tria(fila["tema"], Preferencies.TEMES, "")
            except ErrorValor as e:
                pla.errors.append(f"{full}, fila {n}, «aparença»: {e}.")
                tema = None
            if tema is not None and tema != temes.get(obj.pk, ""):
                if obj.pk is not None:
                    canvis.append(("aparença", temes.get(obj.pk, ""), tema))
                pla.despres.append(lambda u=obj, t=tema: Preferencies.objects.update_or_create(
                    usuari=u, defaults={"tema": t}))

        contrasenya = _converteix(fila.get("contrasenya"), "text") if "contrasenya" in fila else None
        if contrasenya and contrasenya != obj.password:
            try:
                identify_hasher(contrasenya)
            except ValueError:
                pla.errors.append(f"{full}, fila {n}: la contrasenya de «{nom}» no és una contrasenya xifrada "
                                  "vàlida (no es pot escriure la contrasenya tal qual: poseu-la després al programa).")
            else:
                if jo:
                    pla.avisos.append(f"{full}, fila {n}: la vostra contrasenya no es canvia (sou qui importa).")
                else:
                    if obj.pk is not None:
                        canvis.append(("contrasenya", "(la d'ara)", "(la del fitxer)"))
                    obj.password = contrasenya
        if obj.pk is None:
            if not obj.password:
                obj.set_unusable_password()
                pla.avisos.append(f"{full}, fila {n}: l'usuari nou «{nom}» no té contrasenya; no podrà entrar fins "
                                  "que un administrador li'n posi una.")
            alta = _llegeix(pla, full, n, fila, "alta", "datahora", "alta") if "alta" in fila else None
            if alta:
                obj.date_joined = alta
        vistos[nom] = obj
        complet = " ".join(x for x in (obj.first_name, obj.last_name) if x)
        _registra(pla, seccio, obj, complet, canvis, None, codi=nom)
    seccio.absents = [nom for nom in existents if nom not in vistos]
    return {**existents, **vistos}


def _analitza_config(pla, fitxer, full):
    seccio = Seccio("Configuració")
    pla.seccions.append(seccio)
    config = Configuracio.objects.filter(pk=1).first() or Configuracio(pk=1)
    camps = {f.name: f for f in Configuracio._meta.fields if f.name != "id"}
    canvis = []
    for n, fila in _taula(fitxer, full, COL_CONFIG, clau="camp"):
        nom = _net(fila["camp"])
        f = camps.get(nom)
        if f is None:
            pla.avisos.append(f"{full}, fila {n}: l'opció «{nom}» no existeix en aquesta versió; no es té en compte.")
            continue
        if isinstance(f, models.BooleanField):
            tipus = "sino"
        elif isinstance(f, models.TimeField):
            tipus = "hora"
        elif isinstance(f, (models.IntegerField, models.PositiveSmallIntegerField)):
            tipus = "enter"
        else:
            tipus = "llarg" if isinstance(f, models.TextField) else "text"
        valor = _llegeix(pla, full, n, fila, "valor", tipus, str(f.verbose_name))
        if valor is None:
            if tipus not in ("text", "llarg"):
                continue
            valor = ""
        if f.choices and valor not in dict(f.choices):
            pla.errors.append(f"{full}, fila {n}: «{valor}» no és un valor vàlid per a «{f.verbose_name}».")
            continue
        if isinstance(valor, str) and f.max_length and len(valor) > f.max_length:
            pla.errors.append(f"{full}, fila {n}: «{f.verbose_name}» és massa llarg (màxim {f.max_length}).")
            continue
        if nom == "color_principal" and not re.fullmatch(r"#[0-9A-Fa-f]{6}", valor):
            pla.errors.append(f"{full}, fila {n}: el color ha de ser com #2f6b45 (no «{valor}»).")
            continue
        abans = getattr(config, nom)
        if abans != valor:
            canvis.append((str(f.verbose_name), abans, valor))
            setattr(config, nom, valor)
    if canvis or config.pk is None or not Configuracio.objects.filter(pk=1).exists():
        seccio.canvis.append(Canvi("", "Opcions del programa", False,
                                   [(c, _mostra(a), _mostra(d)) for c, a, d in canvis]))
        pla.desar.append(config)
    else:
        seccio.iguals = 1


def _analitza_trams(pla, fitxer, full):
    """Els trams se substitueixen sencers: els que no surten al fitxer s'esborren (si no, se solaparien)."""
    seccio = Seccio("Trams de punts", femeni=False, esborra_absents=True)
    pla.seccions.append(seccio)
    existents = {(t.persones_min, t.persones_max): t for t in TramPunts.objects.all()}
    vistos = {}
    for n, fila in _taula(fitxer, full, COL_TRAMS, clau="persones_min"):
        minim = _llegeix(pla, full, n, fila, "persones_min", "enter", "persones (mínim)", True)
        maxim = _llegeix(pla, full, n, fila, "persones_max", "enter", "persones (màxim)", True)
        punts = _llegeix(pla, full, n, fila, "punts", "enter", "punts per període", True)
        if None in (minim, maxim, punts):
            continue
        if minim > maxim:
            pla.errors.append(f"{full}, fila {n}: el mínim de persones és més gran que el màxim.")
            continue
        clau = (minim, maxim)
        if clau in vistos:
            pla.errors.append(f"{full}, fila {n}: el tram {minim}–{maxim} surt dues vegades.")
            continue
        obj = existents.get(clau) or TramPunts(persones_min=minim, persones_max=maxim, punts=punts)
        canvis = []
        if obj.pk and obj.punts != punts:
            canvis.append(("punts per període", obj.punts, punts))
            obj.punts = punts
        vistos[clau] = obj
        _registra(pla, seccio, obj, "persones", canvis, None, codi=f"{minim}–{maxim}")
    ordenats = sorted(vistos)
    for (a_min, a_max), (b_min, b_max) in zip(ordenats, ordenats[1:]):
        if b_min <= a_max:
            pla.errors.append(f"{full}: els trams {a_min}–{a_max} i {b_min}–{b_max} se solapen.")
    if vistos:
        absents = [t for clau, t in existents.items() if clau not in vistos]
        seccio.absents = [str(t) for t in absents]
        pla.esborrar += absents


def _analitza_lliuraments(pla, fitxer, full, families, productes, usuaris):
    """Els lliuraments que ja hi són (mateixa família i hora d'inici) no es toquen. Retorna {núm.: lliurament}."""
    seccio = Seccio("Lliuraments", femeni=False)
    pla.seccions.append(seccio)
    existents = {(l.habitatge.codi if l.habitatge else "", _seg(l.data_inici)): l
                 for l in Lliurament.objects.select_related("habitatge")}
    grups = {}
    for n, fila in _taula(fitxer, full, COL_LLIURAMENTS, clau="num"):
        num = _llegeix(pla, full, n, fila, "num", "enter", "núm.", True)
        if num is not None:
            grups.setdefault(num, []).append((n, fila))
    mapa, vistos = {}, set()
    for num, files in grups.items():
        n, fila = files[0]
        inici = _llegeix(pla, full, n, fila, "data_inici", "datahora", "inici", True)
        if inici is None:
            continue
        codi = _codi_familia(fila.get("familia"))
        clau = (codi, _seg(inici))
        if clau in existents:
            mapa[num] = existents[clau]
            seccio.iguals += 1
            vistos.add(clau)
            continue
        if clau in vistos:
            pla.errors.append(f"{full}, fila {n}: el lliurament de {codi or '(sense família)'} del "
                              f"{_mostra(inici)} surt dues vegades amb números diferents.")
            continue
        vistos.add(clau)
        hab = None
        if codi:
            hab = families.get(codi)
            if hab is None:
                pla.errors.append(f"{full}, fila {n}: no hi ha cap família amb el codi «{codi}».")
                continue
        try:
            estat = _tria(fila.get("estat"), Lliurament.ESTATS, Lliurament.FINALITZAT)
        except ErrorValor as e:
            pla.errors.append(f"{full}, fila {n}, «estat»: {e}.")
            continue
        nom_vol = _converteix(fila.get("voluntari"), "text")
        obj = Lliurament(habitatge=hab, estat=estat, voluntari=usuaris.get(nom_vol) if nom_vol else None,
                         data_inici=inici, nota=(_converteix(fila.get("nota"), "text") or "")[:200],
                         data_finalitzacio=_llegeix(pla, full, n, fila, "data_finalitzacio", "datahora", "finalitzat"))
        pla.desar.append(obj)
        productes_lliu = set()
        for n2, f2 in files:
            codi_p = _converteix(f2.get("producte"), "text")
            if not codi_p:
                continue
            producte = productes.get(codi_p)
            if producte is None:
                pla.errors.append(f"{full}, fila {n2}: no hi ha cap producte amb el codi «{codi_p}».")
                continue
            if codi_p in productes_lliu:
                pla.errors.append(f"{full}, fila {n2}: el producte «{codi_p}» surt dues vegades al lliurament {num}.")
                continue
            productes_lliu.add(codi_p)
            quantitat = _llegeix(pla, full, n2, f2, "quantitat", "enter", "quantitat", True)
            punts = _llegeix(pla, full, n2, f2, "punts_unitat", "num", "punts per unitat")
            if quantitat:
                pla.desar.append(LiniaLliurament(lliurament=obj, producte=producte, quantitat=quantitat,
                                                 punts_unitat=producte.punts if punts is None else punts))
        seccio.canvis.append(Canvi(f"núm. {num}", f"{codi or '(sense família)'} · {_mostra(inici)} · "
                                                  f"{dict(Lliurament.ESTATS)[estat].lower()}", True))
        mapa[num] = obj
    seccio.absents = [f"{codi or '(sense família)'} · {_mostra(inici)}" for (codi, inici) in existents
                      if (codi, inici) not in vistos]
    return mapa


def _analitza_cites(pla, fitxer, full, families, usuaris, lliuraments):
    seccio = Seccio("Cites")
    pla.seccions.append(seccio)
    existents = {(c.habitatge.codi, _seg(c.data_hora)): c for c in Cita.objects.select_related("habitatge")}
    vistes = set()
    for n, fila in _taula(fitxer, full, COL_CITES, clau="familia"):
        codi = _codi_familia(fila.get("familia"))
        data_hora = _llegeix(pla, full, n, fila, "data_hora", "datahora", "dia i hora", True)
        if not codi or data_hora is None:
            if not codi:
                pla.errors.append(f"{full}, fila {n}: falta la família.")
            continue
        hab = families.get(codi)
        if hab is None:
            pla.errors.append(f"{full}, fila {n}: no hi ha cap família amb el codi «{codi}».")
            continue
        clau = (codi, _seg(data_hora))
        if clau in vistes:
            pla.errors.append(f"{full}, fila {n}: la cita de {codi} del {_mostra(data_hora)} surt dues vegades.")
            continue
        vistes.add(clau)
        try:
            estat = _tria(fila.get("estat"), Cita.ESTATS, Cita.PROGRAMADA)
        except ErrorValor as e:
            pla.errors.append(f"{full}, fila {n}, «estat»: {e}.")
            continue
        nota = (_converteix(fila.get("nota"), "llarg") or "")[:300]
        num = _llegeix(pla, full, n, fila, "lliurament", "enter", "lliurament")
        lliu = lliuraments.get(num) if num is not None else None
        obj = existents.get(clau)
        if obj is None:
            nom_creador = _converteix(fila.get("creat_per"), "text")
            obj = Cita(habitatge=hab, data_hora=data_hora, estat=estat, nota=nota, lliurament=lliu,
                       creat_per=usuaris.get(nom_creador) if nom_creador else None)
            creat = _llegeix(pla, full, n, fila, "creat", "datahora", "creada")
            if creat:
                pla.despres.append(lambda c=obj, d=creat: Cita.objects.filter(pk=c.pk).update(creat=d))
            _registra(pla, seccio, obj, f"{_mostra(data_hora)} · {hab.nom_principal}", [], None, codi=codi)
            continue
        canvis = []
        if obj.estat != estat:
            canvis.append(("estat", obj.get_estat_display(), dict(Cita.ESTATS)[estat]))
            obj.estat = estat
        if (obj.nota or "") != nota:
            canvis.append(("nota", obj.nota, nota))
            obj.nota = nota
        if lliu is not None and obj.lliurament_id is None:
            canvis.append(("lliurament", "", f"núm. {num}"))
            obj.lliurament = lliu
        _registra(pla, seccio, obj, f"{_mostra(data_hora)} · {hab.nom_principal}", canvis, None, codi=codi)
    seccio.absents = [f"{codi} · {_mostra(dh)}" for codi, dh in existents if (codi, dh) not in vistes]


def _analitza_moviments(pla, fitxer, full, productes, usuaris, lliuraments):
    """Historial d'estoc: només s'hi afegeixen els moviments que no hi són. No canvien l'estoc (el posa el
    full de productes)."""
    seccio = Seccio("Moviments d'estoc", femeni=False)
    pla.seccions.append(seccio)
    pla.estoc_directe = True

    def clau_lliu(l):
        return (l.habitatge.codi if l.habitatge else "", _seg(l.data_inici)) if l else None

    existents = {(m.producte.codi, _seg(m.data), m.tipus, m.quantitat, clau_lliu(m.lliurament))
                 for m in MovimentEstoc.objects.select_related("producte", "lliurament__habitatge")}
    tipus_opcions = MovimentEstoc.TIPUS + [(MovimentEstoc.SORTIDA, "Sortida")]
    for n, fila in _taula(fitxer, full, COL_MOVIMENTS, clau="producte"):
        codi = _converteix(fila.get("producte"), "text")
        producte = productes.get(codi) if codi else None
        if producte is None:
            pla.errors.append(f"{full}, fila {n}: no hi ha cap producte amb el codi «{codi or ''}».")
            continue
        data = _llegeix(pla, full, n, fila, "data", "datahora", "data", True)
        quantitat = _llegeix(pla, full, n, fila, "quantitat", "enter_signe", "quantitat", True)
        try:
            tipus = _tria(fila.get("tipus"), tipus_opcions)
        except ErrorValor as e:
            pla.errors.append(f"{full}, fila {n}, «tipus»: {e}.")
            continue
        if data is None or quantitat is None or tipus is None:
            if tipus is None:
                pla.errors.append(f"{full}, fila {n}: falta el tipus.")
            continue
        num = _llegeix(pla, full, n, fila, "lliurament", "enter", "lliurament")
        lliu = lliuraments.get(num) if num is not None else None
        if lliu is not None and lliu.pk is None:
            clau_l = (lliu.habitatge.codi if lliu.habitatge else "", _seg(lliu.data_inici))
        else:
            clau_l = clau_lliu(lliu)
        clau = (codi, _seg(data), tipus, quantitat, clau_l)
        if clau in existents:
            seccio.iguals += 1
            continue
        existents.add(clau)
        nom_usuari = _converteix(fila.get("usuari"), "text")
        obj = MovimentEstoc(producte=producte, tipus=tipus, quantitat=quantitat, data=data, lliurament=lliu,
                            origen=(_converteix(fila.get("origen"), "text") or "")[:60],
                            nota=(_converteix(fila.get("nota"), "text") or "")[:200],
                            usuari=usuaris.get(nom_usuari) if nom_usuari else None)
        pla.desar.append(obj)
        seccio.canvis.append(Canvi(codi, f"{_mostra(data)} · {dict(MovimentEstoc.TIPUS)[tipus].lower()} "
                                         f"{'+' if quantitat > 0 else ''}{quantitat}", True))


def _analitza_activitat(pla, fitxer, full, usuaris):
    seccio = Seccio("Activitat")
    pla.seccions.append(seccio)
    existents = {(_seg(a.data), a.nom_usuari, a.descripcio) for a in Activitat.objects.all()}
    for n, fila in _taula(fitxer, full, COL_ACTIVITAT, clau="descripcio"):
        data = _llegeix(pla, full, n, fila, "data", "datahora", "data", True)
        descripcio = (_converteix(fila.get("descripcio"), "llarg") or "")[:300]
        if data is None or not descripcio:
            continue
        nom = (_converteix(fila.get("usuari"), "text") or "")[:150]
        clau = (_seg(data), nom, descripcio)
        if clau in existents:
            seccio.iguals += 1
            continue
        existents.add(clau)
        try:
            tipus = _tria(fila.get("tipus"), Activitat.TIPUS, Activitat.SISTEMA)
        except ErrorValor as e:
            pla.errors.append(f"{full}, fila {n}, «tipus»: {e}.")
            continue
        obj = Activitat(data=data, usuari=usuaris.get(nom) if nom else None, nom_usuari=nom, tipus=tipus,
                        descripcio=descripcio, enllac=(_converteix(fila.get("enllac"), "text") or "")[:200])
        pla.desar.append(obj)
        seccio.canvis.append(Canvi(_mostra(data), f"{nom} · {descripcio}"[:120], True))


def analitza(fitxer, amb_estoc=True, amb_usuaris=True, usuari=None):
    """Llegeix el fitxer i compara cada fila amb la base de dades. No desa res.

    `usuari` és qui importa: el seu propi usuari (contrasenya, permisos, actiu) no es toca mai.
    """
    pla = Pla()
    try:
        fulls = {n.strip().lower(): n for n in noms_fulls(fitxer)}
        te = lambda nom: nom.lower() in fulls  # noqa: E731
        if any(te(nom) for nom in FULLS_COMPLET):
            pla.format = "complet"
            usuaris = {u.username: u for u in User.objects.all()}
            if te(FULL_USUARIS) and amb_usuaris:
                usuaris = _analitza_usuaris(pla, fitxer, fulls[FULL_USUARIS.lower()], usuari)
            if te(FULL_CONFIG):
                _analitza_config(pla, fitxer, fulls[FULL_CONFIG.lower()])
            if te(FULL_TRAMS):
                _analitza_trams(pla, fitxer, fulls[FULL_TRAMS.lower()])
            categories = {c.codi: c for c in Categoria.objects.all()}
            if te(FULL_CATEGORIES):
                categories = _analitza_categories(pla, fitxer, fulls[FULL_CATEGORIES.lower()])
            productes = {p.codi: p for p in Producte.objects.all()}
            if te(FULL_PRODUCTES):
                productes = _analitza_productes(pla, fitxer, fulls[FULL_PRODUCTES.lower()], categories, amb_estoc)
            families = {h.codi: h for h in Habitatge.objects.all()} if any(
                te(f) for f in (FULL_LLIURAMENTS, FULL_CITES)) else {}
            if te(FULL_FAMILIES):
                families = _analitza_families(pla, fitxer, fulls[FULL_FAMILIES.lower()])
            lliuraments = {}
            if te(FULL_LLIURAMENTS):
                lliuraments = _analitza_lliuraments(pla, fitxer, fulls[FULL_LLIURAMENTS.lower()], families,
                                                    productes, usuaris)
            if te(FULL_CITES):
                _analitza_cites(pla, fitxer, fulls[FULL_CITES.lower()], families, usuaris, lliuraments)
            if te(FULL_MOVIMENTS):
                _analitza_moviments(pla, fitxer, fulls[FULL_MOVIMENTS.lower()], productes, usuaris, lliuraments)
            if te(FULL_ACTIVITAT):
                _analitza_activitat(pla, fitxer, fulls[FULL_ACTIVITAT.lower()], usuaris)
        elif te(FULL_REGISTRE):
            pla.format = "registre"
            _analitza_registre(pla, fitxer, fulls[FULL_REGISTRE.lower()])
        else:
            pla.errors.append("El fitxer no té cap full conegut. Ha de tenir els fulls «Famílies», «Categories», "
                              "«Productes»… (com el que s'exporta aquí), o el full «Directori Usuaris» del registre.")
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError):
        pla.errors.append("No s'ha pogut llegir el fitxer. Ha de ser un Excel (.xlsx).")
    except ErrorValor as e:
        pla.errors.append(f"El fitxer no és correcte: {e}.")
    return pla


# ---------------------------------------------------------------------------
# Desar
# ---------------------------------------------------------------------------

def aplica(pla, usuari, nom_fitxer):
    """Desa tot el que diu el pla (en una sola transacció) i retorna un resum."""
    if pla.errors:
        raise ValueError("El fitxer té errors: no s'importa res.")
    with transaction.atomic():
        for obj in pla.esborrar:
            obj.delete()
        for obj in pla.desar:
            obj.save()
        for accio in pla.despres:
            accio()
        for producte, abans, despres in pla.estoc:
            if pla.estoc_directe:
                # El fitxer porta l'historial de moviments: l'estoc és el del fitxer, sense cap ajust afegit.
                Producte.objects.filter(pk=producte.pk).update(estoc=despres)
            else:
                MovimentEstoc.registrar(producte, MovimentEstoc.AJUST, despres - producte.estoc, usuari=usuari,
                                        nota=f"Importat del fitxer {nom_fitxer}"[:200])
        parts = []
        for s in pla.seccions:
            if s.canvis:
                parts.append(f"{s.titol.lower()}: {len(s.nous)} {s.text_nous}, {len(s.modificats)} {s.text_modificats}")
            if s.esborra_absents and s.absents:
                parts.append(f"{s.titol.lower()}: {len(s.absents)} esborrats")
        if pla.estoc:
            parts.append(f"estoc de {len(pla.estoc)} productes")
        resum = "; ".join(parts) or "no hi havia res a canviar"
        Activitat.registra(usuari, Activitat.SISTEMA, f"Ha importat el fitxer {nom_fitxer} ({resum})"[:300])
    return resum
