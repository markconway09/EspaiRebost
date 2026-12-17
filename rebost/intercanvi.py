"""Exportar i importar dades en un fitxer Excel: famílies, categories i productes (amb l'estoc).

El fitxer exportat té tres fulls (Famílies, Categories i Productes) i es pot tornar a importar aquí o en
una altra instal·lació: és la manera de passar les dades d'un ordinador a un altre o de carregar el catàleg
en una instal·lació nova. També s'importa:
- el registre de Serveis Socials (full «Directori Usuaris»), com l'ordre importar_families;
- el llistat de famílies que es descarrega des de Serveis Socials (Exportar, Excel).

Importar no esborra mai res: afegeix el que és nou i actualitza el que ha canviat (cada fila es busca pel
codi). El que hi ha a la base de dades i no surt al fitxer només s'avisa. Abans de desar es mostra què es
farà, i ho torna a calcular en confirmar (per si mentrestant ha canviat alguna cosa).
"""

import datetime
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.core.management.base import CommandError
from django.db import transaction

from .excel import escriure_llibre, llegir_full, noms_fulls
from .models import Activitat, Categoria, Habitatge, MovimentEstoc, Producte, TramPunts

FULL_FAMILIES, FULL_CATEGORIES, FULL_PRODUCTES = "Famílies", "Categories", "Productes"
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
    ("estoc", "Estoc", 9, "enter"),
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


def exporta(color="#2f6b45"):
    """Retorna (bytes del .xlsx, {full: files})."""
    taules = [
        (FULL_FAMILIES, COL_FAMILIES, Habitatge.objects.order_by("codi")),
        (FULL_CATEGORIES, COL_CATEGORIES, Categoria.objects.order_by("ordre", "codi")),
        (FULL_PRODUCTES, COL_PRODUCTES, Producte.objects.select_related("categoria")
         .order_by("categoria__ordre", "categoria__codi", "codi")),
    ]
    fulls, comptes = [], {}
    for nom, columnes, qs in taules:
        files = [[_per_exportar(o, c, t) for c, _, _, t in columnes] for o in qs]
        tipus_excel = {"periodicitat": "enter"}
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
    if tipus == "enter":
        try:
            numero = Decimal(text.replace(",", "."))
        except InvalidOperation:
            raise ErrorValor(f"«{text}» no és un número")
        if numero != numero.to_integral_value() or numero < 0:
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
    raise AssertionError(tipus)


def _taula(fitxer, full, columnes):
    """Files del full com a (número de fila, {camp: text}). Només hi ha els camps de les columnes que hi són."""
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
    if "codi" not in index:
        raise ErrorValor(f"al full «{full}» no hi ha la columna «Codi»")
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

    @property
    def hi_ha_canvis(self):
        return bool(self.desar or self.estoc)


def _etiqueta(model, camp):
    if camp == "categoria":
        return "categoria"
    return str(model._meta.get_field(camp).verbose_name)


def _mostra(valor):
    if valor is None or valor == "":
        return "(buit)"
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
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


def _registra(pla, seccio, obj, nom, canvis, model):
    if obj.pk is None:
        seccio.canvis.append(Canvi(obj.codi, nom, True))
        pla.desar.append(obj)
    elif canvis:
        seccio.canvis.append(Canvi(obj.codi, nom, False,
                                   [(_etiqueta(model, c), _mostra(a), _mostra(d)) for c, a, d in canvis]))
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
                estoc = _converteix(fila["estoc"], "enter")
            except ErrorValor as e:
                pla.errors.append(f"{full}, fila {n}, «estoc»: {e}.")
                continue
            abans = obj.estoc if obj.pk else 0
            if estoc is not None and estoc != abans:
                pla.estoc.append((obj, abans, estoc))
    seccio.absents = [str(p) for codi, p in existents.items() if codi not in vistos]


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


def analitza(fitxer, amb_estoc=True):
    """Llegeix el fitxer i compara cada fila amb la base de dades. No desa res."""
    pla = Pla()
    try:
        fulls = {n.strip().lower(): n for n in noms_fulls(fitxer)}
        if any(nom.lower() in fulls for nom in (FULL_FAMILIES, FULL_CATEGORIES, FULL_PRODUCTES)):
            pla.format = "complet"
            categories = {c.codi: c for c in Categoria.objects.all()}
            if FULL_CATEGORIES.lower() in fulls:
                categories = _analitza_categories(pla, fitxer, fulls[FULL_CATEGORIES.lower()])
            if FULL_PRODUCTES.lower() in fulls:
                _analitza_productes(pla, fitxer, fulls[FULL_PRODUCTES.lower()], categories, amb_estoc)
            if FULL_FAMILIES.lower() in fulls:
                _analitza_families(pla, fitxer, fulls[FULL_FAMILIES.lower()])
        elif FULL_REGISTRE.lower() in fulls:
            pla.format = "registre"
            _analitza_registre(pla, fitxer, fulls[FULL_REGISTRE.lower()])
        else:
            pla.errors.append("El fitxer no té cap full conegut. Ha de tenir els fulls «Famílies», «Categories» o "
                              "«Productes» (com el que s'exporta aquí), o el full «Directori Usuaris» del registre.")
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
        for obj in pla.desar:
            obj.save()
        for producte, abans, despres in pla.estoc:
            MovimentEstoc.registrar(producte, MovimentEstoc.AJUST, despres - producte.estoc, usuari=usuari,
                                    nota=f"Importat del fitxer {nom_fitxer}"[:200])
        parts = []
        for s in pla.seccions:
            if s.canvis:
                parts.append(f"{s.titol.lower()}: {len(s.nous)} {s.text_nous}, {len(s.modificats)} {s.text_modificats}")
        if pla.estoc:
            parts.append(f"estoc de {len(pla.estoc)} productes")
        resum = "; ".join(parts) or "no hi havia res a canviar"
        Activitat.registra(usuari, Activitat.SISTEMA, f"Ha importat el fitxer {nom_fitxer} ({resum})"[:300])
    return resum
