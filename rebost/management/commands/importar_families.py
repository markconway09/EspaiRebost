"""Importa o actualitza famílies (habitatges) des d'un Excel de Serveis Socials.

Ús:
    python manage.py importar_families "Registre_Usuaris_Atenció.xlsx" --simulacio   # només mostra què faria
    python manage.py importar_families "Registre_Usuaris_Atenció.xlsx"

Llegeix el full «Directori Usuaris» (o el que es digui amb --full). Les columnes es troben pel títol
de la capçalera, de manera que serveixen les dues versions del full:
    Telèfon · Cognom, Nom [1] · (Cognom, Nom 2) · Menors (0-3) · Menors (4-12) · Adults (13-65)
    · Sèniors (>65) · Punts disponibles · Tècnic referent · Observacions

- Si hi ha la columna «Cognom, Nom 2», és el nom suplent. Si no, i a «Cognom, Nom» hi ha dos noms
  (separats per «/» o per « i »), el primer va a «nom principal» i el segon a «nom suplent».
  Els noms es deixen amb els cognoms primer i sense la coma.
- Els sèniors van a la seva columna; si el full no en té, no es toquen.
- Si els punts són buits, s'hi posen els punts suggerits (Trams de punts: persones de 4 anys o més).
- Les observacions van a «comentaris»; si parlen de gluten o lactosa, es marca l'especificitat.

Famílies que ja hi són (mateix nom principal o, si el nom ha canviat, mateix telèfon):
- s'actualitzen els noms, el telèfon i les persones;
- si canvien les persones i tenien els punts suggerits, s'hi posen els nous punts suggerits
  (amb --recalcular-punts, s'hi posen els suggerits a totes, encara que s'haguessin posat a mà);
- els comentaris només s'omplen si eren buits; la resta de dades (punts posats a mà, halal,
  al·lèrgies, dates…) no es toca.
Les famílies de la base de dades que no surten a l'Excel només s'avisen: no es desactiven ni s'esborren.
"""

import re

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from rebost.excel import llegir_full
from rebost.models import Activitat, Habitatge, TramPunts


def _net(text):
    return re.sub(r"\s+", " ", (text or "").replace("\xa0", " ")).strip()


def _nom(text):
    """«Puig, Marta» → «Puig Marta»."""
    return _net(re.sub(r"\s*,\s*", " ", text or ""))


def _enter(valor):
    valor = _net(valor)
    if not valor:
        return 0
    try:
        return int(float(valor.replace(",", ".")))
    except ValueError:
        raise CommandError(f"«{valor}» no és un número")


def separar_noms(text):
    """«Cognoms Nom» amb un o dos titulars → (nom principal, nom suplent).

    Casos que es reconeixen (els noms van amb els cognoms primer):
        «Bosch Clara / Marc»               → Bosch Clara · Bosch Marc
        «Mas Serra Joan Josep/ Laura»      → Mas Serra Joan Josep · Mas Serra Laura
        «Vidal/ Riera Rosa i Jordi»   → Vidal Rosa · Riera Jordi
        «Puig/Soler Marta/Núria»      → Puig Marta · Soler Núria
        «Ferrer Vila Rosa i Jordi»         → Ferrer Vila Rosa · Ferrer Vila Jordi
    """
    text = _nom(text)
    parts = [_net(p) for p in text.split("/")]

    if len(parts) == 3 and len(parts[1].split()) >= 2:
        # Cognom1 / Cognom2 Nom1 / Nom2
        cognom2, nom1 = parts[1].split(" ", 1)
        return f"{parts[0]} {nom1}", f"{cognom2} {parts[2]}"

    if len(parts) == 2:
        esquerra, dreta = parts
        noms_dreta = re.split(r"\s+i\s+", dreta)
        if len(esquerra.split()) == 1 and len(noms_dreta) == 2 and len(noms_dreta[0].split()) >= 2:
            # Cognom1 / Cognom2 Nom1 i Nom2
            cognom2, nom1 = noms_dreta[0].split(" ", 1)
            return f"{esquerra} {nom1}", f"{cognom2} {noms_dreta[1]}"
        paraules = esquerra.split()
        if len(dreta.split()) >= 3 or len(paraules) < 2:
            # Dos noms complets
            return esquerra, dreta
        # Cognoms Nom1 / Nom2: el suplent porta els mateixos cognoms
        num_cognoms = 1 if len(paraules) == 2 else 2
        return esquerra, f"{' '.join(paraules[:num_cognoms])} {dreta}"

    if len(parts) == 1:
        noms = re.split(r"\s+i\s+", text)
        if len(noms) == 2 and len(noms[0].split()) >= 2 and len(noms[1].split()) == 1:
            # Cognoms Nom1 i Nom2
            cognoms = noms[0].rsplit(" ", 1)[0]
            return noms[0], f"{cognoms} {noms[1]}"
        return text, ""

    raise CommandError(f"No sé separar el nom «{text}»")


def _telefon(text):
    numeros = [re.sub(r"\s+", "", t) for t in _net(text).split("/")]
    return " / ".join(n for n in numeros if n)


# Títol de la capçalera (en minúscules, sense espais de més) → camp
_COLUMNES = [
    ("telefon", lambda t: t.startswith("tel")),
    ("nom2", lambda t: t.startswith("cognom") and t.endswith("2")),
    ("nom", lambda t: t.startswith("cognom")),
    ("infants", lambda t: "0-3" in t),
    ("nens", lambda t: "4-12" in t),
    ("adults", lambda t: t.startswith("adult")),
    ("seniors", lambda t: t.startswith("sènior") or t.startswith("senior")),
    ("punts", lambda t: t.startswith("punts")),
    ("observacions", lambda t: t.startswith("observaci")),
]
_OBLIGATORIES = ["telefon", "nom", "infants", "nens", "adults"]



def _columnes(capcalera):
    columnes = {}
    for i, titol in enumerate(capcalera):
        titol = _net(titol).lower()
        for camp, coincideix in _COLUMNES:
            if titol and camp not in columnes and coincideix(titol):
                columnes[camp] = i
                break
    falten = [c for c in _OBLIGATORIES if c not in columnes]
    if falten:
        raise CommandError(f"A la capçalera hi falten columnes: {', '.join(falten)}")
    return columnes


def planifica_registre(files, recalcular_punts=False):
    """Compara les files del full «Directori Usuaris» amb la base de dades, sense desar res.

    Retorna (noves, canviades, absents, avisos): famílies noves (sense desar), famílies canviades amb
    {camp: (abans, després)} (ja modificades, sense desar), les de la base de dades que no hi surten i avisos."""
    # La capçalera és la fila on hi ha una columna «Cognom, Nom…»
    try:
        num_capcalera = next(i for i, f in enumerate(files)
                             if any(_net(c).lower().startswith("cognom") for c in f))
    except StopIteration:
        raise CommandError("No he trobat la fila de capçalera («Telèfon», «Cognom, Nom»…).")
    col = _columnes(files[num_capcalera])

    def valor(fila, camp):
        i = col.get(camp)
        return fila[i] if i is not None and i < len(fila) else None

    existents = list(Habitatge.objects.all())
    per_nom = {h.nom_principal.strip().lower(): h for h in existents}
    per_telefon = {}
    for h in existents:
        if h.telefon:
            per_telefon.setdefault(h.telefon.split(" / ")[0], []).append(h)
    numeros = [int(h.codi) for h in existents if h.codi.isdigit()]
    seguent = max(numeros, default=0) + 1
    inici_periode = timezone.localdate().replace(day=1)

    noves, canviades, vistes, avisos = [], [], set(), []
    for num_fila, fila in enumerate(files[num_capcalera + 1:], start=num_capcalera + 2):
        if not _net(valor(fila, "nom")):
            continue
        if _nom(valor(fila, "nom2")):
            principal, suplent = _nom(valor(fila, "nom")), _nom(valor(fila, "nom2"))
        else:
            principal, suplent = separar_noms(valor(fila, "nom"))
        telefon = _telefon(valor(fila, "telefon"))
        infants, nens = _enter(valor(fila, "infants")), _enter(valor(fila, "nens"))
        adults = _enter(valor(fila, "adults"))
        if adults + _enter(valor(fila, "seniors")) + nens + infants == 0:
            raise CommandError(f"Fila {num_fila} ({principal}): no hi ha cap persona.")
        observacions = _net(valor(fila, "observacions"))
        punts = _enter(valor(fila, "punts")) or None
        dades = dict(nom_principal=principal, nom_suplent=suplent, telefon=telefon,
                     adults=adults, nens=nens, infants=infants)
        if "seniors" in col:
            dades["seniors"] = _enter(valor(fila, "seniors"))

        # Família que ja hi és: pel nom o, si el nom ha canviat, pel telèfon (si només n'hi ha una)
        h = per_nom.get(principal.lower())
        if h is None and telefon:
            candidates = [c for c in per_telefon.get(telefon.split(" / ")[0], []) if c.pk not in vistes]
            h = candidates[0] if len(candidates) == 1 else None
        if h is not None:
            if h.pk is None or h.pk in vistes:
                avisos.append(f"Fila {num_fila}: «{principal}» surt dues vegades a l'Excel; només es fa servir la primera.")
                continue
            vistes.add(h.pk)
            canvis = {c: (getattr(h, c), v) for c, v in dades.items() if getattr(h, c) != v}
            suggerits_abans = TramPunts.punts_per(h.persones_computables)
            suggerits = TramPunts.punts_per(
                sum(dades.get(c, getattr(h, c)) for c in ("adults", "seniors", "nens")))
            if observacions and not h.comentaris:
                canvis["comentaris"] = (h.comentaris, observacions)
            if punts and punts != h.punts_periode:
                canvis["punts_periode"] = (h.punts_periode, punts)
            elif suggerits != h.punts_periode and (recalcular_punts or h.punts_periode == suggerits_abans):
                canvis["punts_periode"] = (h.punts_periode, suggerits)
            if canvis:
                for camp, (_, nou) in canvis.items():
                    setattr(h, camp, nou)
                canviades.append((h, canvis))
            continue

        nova = Habitatge(
            codi=f"{seguent:03d}", data_inici_periode=inici_periode, punts_periode=punts,
            comentaris=observacions,
            celiac="gluten" in observacions.lower() or "celíac" in observacions.lower(),
            lactosa="lactosa" in observacions.lower(), **dades)
        noves.append(nova)
        per_nom[principal.lower()] = nova
        seguent += 1

    absents = [h for h in existents if h.pk not in vistes]
    return noves, canviades, absents, avisos


class Command(BaseCommand):
    help = "Importa o actualitza famílies del full «Directori Usuaris» d'un Excel de Serveis Socials."

    def add_arguments(self, parser):
        parser.add_argument("fitxer", help="Fitxer .xlsx")
        parser.add_argument("--full", default="Directori Usuaris", help="Nom del full (per defecte «Directori Usuaris»).")
        parser.add_argument("--simulacio", action="store_true", help="Mostra què faria, sense desar res.")
        parser.add_argument("--recalcular-punts", action="store_true",
                            help="Posa a totes les famílies de l'Excel els punts suggerits segons els trams.")

    def handle(self, *args, fitxer, full, simulacio, recalcular_punts=False, **opts):
        try:
            files = llegir_full(fitxer, full)
        except (OSError, ValueError, KeyError) as e:
            raise CommandError(f"No s'ha pogut llegir l'Excel: {e}")

        noves, canviades, absents, avisos = planifica_registre(files, recalcular_punts)
        for avis in avisos:
            self.stdout.write(self.style.WARNING(avis))
        for h in noves:
            linia = (f"NOVA {h.codi}  {h.nom_principal:<40} suplent: {h.nom_suplent or '—':<28} "
                     f"tel: {h.telefon:<24} A{h.adults} S{h.seniors} N{h.nens} I{h.infants}")
            if h.celiac or h.lactosa:
                linia += "  [" + ", ".join(e for e, s in (("celíac", h.celiac), ("lactosa", h.lactosa)) if s) + "]"
            self.stdout.write(linia)
        for h, canvis in canviades:
            self.stdout.write(f"CANVI {h.codi}  " + " · ".join(
                f"{camp}: «{abans}» → «{despres}»" for camp, (abans, despres) in canvis.items()))
        for h in absents:
            self.stdout.write(self.style.WARNING(
                f"{h.codi} {h.nom_principal} no surt a l'Excel (no s'hi fa res)."))

        resum = f"{len(noves)} noves, {len(canviades)} actualitzades, {len(absents)} que no surten a l'Excel"
        if simulacio:
            self.stdout.write(self.style.NOTICE(f"Simulació: {resum}. No s'ha desat res."))
            return
        with transaction.atomic():
            for h in noves:
                h.save()
            for h, _ in canviades:
                h.save()
            if noves:
                Activitat.registra(None, Activitat.FAMILIA,
                                   f"S'han importat {len(noves)} famílies de l'Excel "
                                   f"(expedients {noves[0].codi}–{noves[-1].codi})")
            if canviades:
                Activitat.registra(None, Activitat.FAMILIA,
                                   f"S'han actualitzat {len(canviades)} famílies de l'Excel (expedients "
                                   + ", ".join(h.codi for h, _ in canviades) + ")")
        self.stdout.write(self.style.SUCCESS(f"Fet: {resum}."))
