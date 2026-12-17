"""Lectura i escriptura de fitxers Excel (.xlsx) sense dependències externes.

Un .xlsx és un ZIP amb uns quants XML. Aquí només hi ha el que cal per:
- llegir les cel·les d'un full (per importar llistats), i
- escriure un full amb capçalera, amplades, filtres i dates (per exportar).
"""

import datetime
import io
import re
import zipfile
from decimal import Decimal
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------

def _index_columna(lletres):
    n = 0
    for ch in lletres:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def noms_fulls(fitxer):
    with zipfile.ZipFile(fitxer) as z:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        return [s.get("name") for s in wb.find(f"{{{_NS}}}sheets")]


def llegir_full(fitxer, full=None):
    """Retorna les files del full (pel nom o, si no se'n diu cap, el primer) com a llistes de textos.

    Les cel·les buides són None. Els números es tornen com a text tal com estan guardats.
    """
    with zipfile.ZipFile(fitxer) as z:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        fulls = [(s.get("name"), s.get(f"{{{_NS_R}}}id")) for s in wb.find(f"{{{_NS}}}sheets")]
        if full is None:
            nom, rid = fulls[0]
        else:
            trobats = [f for f in fulls if f[0].strip().lower() == full.strip().lower()]
            if not trobats:
                raise ValueError(f"No hi ha cap full «{full}». Fulls: {', '.join(f[0] for f in fulls)}")
            nom, rid = trobats[0]

        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        desti = next(r.get("Target") for r in rels if r.get("Id") == rid)
        desti = desti.lstrip("/")
        if not desti.startswith("xl/"):
            desti = "xl/" + desti

        compartits = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(f"{{{_NS}}}si"):
                compartits.append("".join(t.text or "" for t in si.iter(f"{{{_NS}}}t")))

        files = []
        for fila in ET.fromstring(z.read(desti)).iter(f"{{{_NS}}}row"):
            num_fila = int(fila.get("r")) - 1
            while len(files) < num_fila:
                files.append([])
            valors = []
            for c in fila.findall(f"{{{_NS}}}c"):
                col = _index_columna(re.match(r"[A-Z]+", c.get("r")).group())
                tipus = c.get("t")
                v = c.find(f"{{{_NS}}}v")
                if tipus == "s":
                    valor = compartits[int(v.text)]
                elif tipus == "inlineStr":
                    valor = "".join(t.text or "" for t in c.iter(f"{{{_NS}}}t"))
                else:
                    valor = v.text if v is not None else None
                while len(valors) < col:
                    valors.append(None)
                valors.append(valor)
            files.append(valors)
        return files


# ---------------------------------------------------------------------------
# Escriptura
# ---------------------------------------------------------------------------

# Estils (índex dins de cellXfs a _ESTILS)
_E_CAPCALERA, _E_TEXT, _E_ENTER, _E_NUM, _E_DATA, _E_SINO, _E_TEXT_LLARG, _E_DATA_HORA = range(1, 9)
_ESTIL_PER_TIPUS = {"text": _E_TEXT, "enter": _E_ENTER, "num": _E_NUM, "data": _E_DATA,
                    "sino": _E_SINO, "llarg": _E_TEXT_LLARG, "datahora": _E_DATA_HORA}

_ESTILS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="2"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/><numFmt numFmtId="165" formatCode="dd/mm/yyyy hh:mm:ss"/></numFmts>
<fonts count="2">
<font><sz val="11"/><name val="Calibri"/><family val="2"/></font>
<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/><family val="2"/></font>
</fonts>
<fills count="3">
<fill><patternFill patternType="none"/></fill>
<fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF{color}"/><bgColor indexed="64"/></patternFill></fill>
</fills>
<borders count="2">
<border><left/><right/><top/><bottom/><diagonal/></border>
<border><left style="thin"><color rgb="FFD0D0D0"/></left><right style="thin"><color rgb="FFD0D0D0"/></right><top style="thin"><color rgb="FFD0D0D0"/></top><bottom style="thin"><color rgb="FFD0D0D0"/></bottom><diagonal/></border>
</borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="9">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="49" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="1" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="top"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="top"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="top"/></xf>
<xf numFmtId="49" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="165" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="top"/></xf>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""

_CARACTERS_PROHIBITS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _lletra(col):
    lletres = ""
    col += 1
    while col:
        col, resta = divmod(col - 1, 26)
        lletres = chr(65 + resta) + lletres
    return lletres


def _text(valor):
    return escape(_CARACTERS_PROHIBITS.sub("", str(valor)))


def _cella(ref, valor, tipus):
    estil = _ESTIL_PER_TIPUS[tipus]
    if valor is None or valor == "":
        return f'<c r="{ref}" s="{estil}"/>'
    if tipus == "sino":
        valor = "Sí" if valor else "No"
    if tipus == "datahora" and isinstance(valor, datetime.datetime):
        dies = (valor.replace(tzinfo=None) - datetime.datetime(1899, 12, 30)).total_seconds() / 86400
        return f'<c r="{ref}" s="{estil}"><v>{dies!r}</v></c>'
    if tipus == "data" and isinstance(valor, datetime.date):
        dies = (valor - datetime.date(1899, 12, 30)).days
        return f'<c r="{ref}" s="{estil}"><v>{dies}</v></c>'
    if tipus in ("enter", "num") and isinstance(valor, (int, float, Decimal)) and not isinstance(valor, bool):
        return f'<c r="{ref}" s="{estil}"><v>{valor}</v></c>'
    return f'<c r="{ref}" s="{estil}" t="inlineStr"><is><t xml:space="preserve">{_text(valor)}</t></is></c>'


def escriure_xlsx(nom_full, columnes, files, color="2F6B45"):
    """Crea un .xlsx d'un sol full i en retorna els bytes.

    columnes: llista de (títol, amplada, tipus); tipus és text, llarg, enter, num, data, datahora o sino.
    files: llista de llistes de valors, en el mateix ordre que les columnes.
    """
    return escriure_llibre([(nom_full, columnes, files)], color=color)


def _xml_full(columnes, files):
    ultima = _lletra(len(columnes) - 1)
    num_files = len(files) + 1
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{amplada}" customWidth="1"/>'
                   for i, (_, amplada, _) in enumerate(columnes))
    xml_files = ['<row r="1" ht="30" customHeight="1">' + "".join(
        f'<c r="{_lletra(i)}1" s="{_E_CAPCALERA}" t="inlineStr"><is><t>{_text(titol)}</t></is></c>'
        for i, (titol, _, _) in enumerate(columnes)) + "</row>"]
    for n, fila in enumerate(files, start=2):
        xml_files.append(f'<row r="{n}">' + "".join(
            _cella(f"{_lletra(i)}{n}", valor, columnes[i][2]) for i, valor in enumerate(fila)) + "</row>")
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<worksheet xmlns="{_NS}" xmlns:r="{_NS_R}">'
        f'<dimension ref="A1:{ultima}{num_files}"/>'
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '<selection pane="bottomLeft" activeCell="A2" sqref="A2"/></sheetView></sheetViews>'
        '<sheetFormatPr defaultRowHeight="15"/>'
        f'<cols>{cols}</cols>'
        f'<sheetData>{"".join(xml_files)}</sheetData>'
        f'<autoFilter ref="A1:{ultima}{num_files}"/>'
        '<pageMargins left="0.5" right="0.5" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
        '<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/>'
        '</worksheet>'
    ), f"$A$1:${ultima}${num_files}"


def escriure_llibre(fulls, color="2F6B45"):
    """Crea un .xlsx amb diversos fulls i en retorna els bytes. fulls: llista de (nom, columnes, files)."""
    noms, xmls, rangs = [], [], []
    for nom_full, columnes, files in fulls:
        nom = re.sub(r"[\[\]:*?/\\]", "", nom_full)[:31] or f"Full{len(noms) + 1}"
        xml, rang = _xml_full(columnes, files)
        noms.append(nom); xmls.append(xml); rangs.append(rang)

    llibre = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{_NS}" xmlns:r="{_NS_R}"><sheets>'
        + "".join(f'<sheet name="{_text(nom)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, nom in enumerate(noms))
        + '</sheets><definedNames>'
        + "".join(f'<definedName name="_xlnm._FilterDatabase" localSheetId="{i}" hidden="1">'
                  f"'{_text(nom)}'!{rangs[i]}</definedName>" for i, nom in enumerate(noms))
        + "".join(f"<definedName name=\"_xlnm.Print_Titles\" localSheetId=\"{i}\">'{_text(nom)}'!$1:$1</definedName>"
                  for i, nom in enumerate(noms))
        + '</definedNames></workbook>'
    )
    tipus_contingut = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        + "".join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
                  'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                  for i in range(len(noms)))
        + '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '</Types>'
    )
    rels_arrel = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_NS_PKG}">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
        'officeDocument" Target="xl/workbook.xml"/></Relationships>'
    )
    rels_llibre = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_NS_PKG}">'
        + "".join(f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                  f'relationships/worksheet" Target="worksheets/sheet{i + 1}.xml"/>' for i in range(len(noms)))
        + f'<Relationship Id="rId{len(noms) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/styles" Target="styles.xml"/></Relationships>'
    )

    color = re.sub(r"[^0-9A-Fa-f]", "", color)[:6].upper().rjust(6, "0")
    sortida = io.BytesIO()
    with zipfile.ZipFile(sortida, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", tipus_contingut)
        z.writestr("_rels/.rels", rels_arrel)
        z.writestr("xl/workbook.xml", llibre)
        z.writestr("xl/_rels/workbook.xml.rels", rels_llibre)
        z.writestr("xl/styles.xml", _ESTILS.replace("{color}", color))
        for i, xml in enumerate(xmls):
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", xml)
    return sortida.getvalue()
