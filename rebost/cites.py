"""Lògica de les cites: franges d'atenció, calendari del mes i eines per programar.

Cada família ve una vegada al mes. Les hores que es proposen surten de la Configuració (dies
d'atenció, obertura, tancament i cada quants minuts). A cada hora s'hi poden posar tantes famílies
com calgui: no hi ha cap límit per franja. Les cites programades d'una família marquen fins quan
dura el seu període: si no en té cap el mes vinent, cal revisar-ne l'expedient.
"""

import calendar
import datetime
from collections import Counter

from django.utils import timezone

from .models import Cita

NOMS_MESOS = ["gener", "febrer", "març", "abril", "maig", "juny", "juliol", "agost", "setembre",
              "octubre", "novembre", "desembre"]
NOMS_DIES = ["Dilluns", "Dimarts", "Dimecres", "Dijous", "Divendres", "Dissabte", "Diumenge"]
NOMS_DIES_CURTS = ["Dl", "Dt", "Dc", "Dj", "Dv", "Ds", "Dg"]
ORDINALS = {1: "1r", 2: "2n", 3: "3r", 4: "4t", 5: "5è"}


def nom_mes(any_, mes):
    nom = NOMS_MESOS[mes - 1]
    return f"{'d’' if nom[0] in 'aeiou' else 'de '}{nom} de {any_}"


def titol_mes(any_, mes):
    return f"{NOMS_MESOS[mes - 1].capitalize()} {any_}"


def mes_seguent(any_, mes, n=1):
    m = mes - 1 + n
    return any_ + m // 12, m % 12 + 1


def rang_mes(any_, mes):
    inici = datetime.date(any_, mes, 1)
    final = datetime.date(any_, mes, calendar.monthrange(any_, mes)[1])
    return inici, final


def _aware(data, hora):
    return timezone.make_aware(datetime.datetime.combine(data, hora))


def es_dia_atencio(config, data):
    return data.isoweekday() in config.llista_dies_atencio()


def franges(config, data):
    """Hores que es proposen per a les cites d'un dia (buit si aquell dia no s'atén)."""
    if not es_dia_atencio(config, data):
        return []
    pas = datetime.timedelta(minutes=max(config.minuts_cita, 5))
    actual = datetime.datetime.combine(data, config.hora_obertura)
    final = datetime.datetime.combine(data, config.hora_tancament)
    sortida = []
    while actual < final:
        sortida.append(actual.time())
        actual += pas
    return sortida


def ocupacio(inici, final):
    """Counter {datetime local (sense segons): nombre de famílies citades} entre dues dates."""
    qs = Cita.objects.filter(data_hora__date__gte=inici, data_hora__date__lte=final, estat__in=Cita.OCUPEN)
    return Counter(timezone.localtime(c).replace(second=0, microsecond=0, tzinfo=None)
                   for c in qs.values_list("data_hora", flat=True))


def per_hores(cites):
    """Agrupa les cites d'un dia per hora: [{"hora", "cites", "n"}] (n = les que no estan anul·lades)."""
    grups = {}
    for ct in cites:
        hora = timezone.localtime(ct.data_hora).time().replace(second=0, microsecond=0)
        grups.setdefault(hora, []).append(ct)
    return [{"hora": h, "cites": llista, "n": sum(1 for x in llista if x.estat != Cita.ANULLADA)}
            for h, llista in sorted(grups.items())]


def recompte(cites):
    """Quantes cites hi ha de cada estat (sense comptar les anul·lades al total)."""
    n = Counter(ct.estat for ct in cites)
    return {"total": sum(v for k, v in n.items() if k != Cita.ANULLADA), "programades": n[Cita.PROGRAMADA],
            "ateses": n[Cita.ATESA], "no": n[Cita.NO_PRESENTADA], "anullades": n[Cita.ANULLADA]}


def dia_nesim(any_, mes, dia_setmana, n):
    """El n-èsim `dia_setmana` (1 = dilluns) del mes; si no n'hi ha tants, l'últim."""
    dies = [d for d in range(1, calendar.monthrange(any_, mes)[1] + 1)
            if datetime.date(any_, mes, d).isoweekday() == dia_setmana]
    return datetime.date(any_, mes, dies[min(n, len(dies)) - 1])


def ordinal_setmana(data):
    return (data.day - 1) // 7 + 1


def descripcio_patro(data_hora, mode):
    local = timezone.localtime(data_hora) if timezone.is_aware(data_hora) else data_hora
    if mode == "setmana":
        return (f"el {ORDINALS[ordinal_setmana(local.date())]} {NOMS_DIES[local.isoweekday() - 1].lower()} "
                f"de cada mes a les {local:%H:%M}")
    return f"el dia {local.day} de cada mes a les {local:%H:%M}"


def dates_mensuals(primera, mesos, mode):
    """Llista de `mesos` dates (una per mes) a partir de `primera` (date), seguint el patró:
    - "dia": el mateix dia del mes (si el mes és més curt, l'últim dia);
    - "setmana": el mateix dia de la setmana i la mateixa setmana (p. ex. el 2n dimarts).
    """
    sortida = []
    for i in range(mesos):
        any_, mes = mes_seguent(primera.year, primera.month, i)
        if mode == "setmana":
            sortida.append(dia_nesim(any_, mes, primera.isoweekday(), ordinal_setmana(primera)))
        else:
            sortida.append(datetime.date(any_, mes, min(primera.day, calendar.monthrange(any_, mes)[1])))
    return sortida


def graella_mes(any_, mes, config, cites):
    """Setmanes del mes (de dilluns a diumenge) amb les cites de cada dia."""
    per_dia = {}
    for c in cites:
        per_dia.setdefault(timezone.localdate(c.data_hora), []).append(c)
    avui = timezone.localdate()
    setmanes = []
    for setmana in calendar.Calendar(firstweekday=0).monthdatescalendar(any_, mes):
        dies = []
        for d in setmana:
            del_dia = [c for c in per_dia.get(d, []) if c.estat != Cita.ANULLADA]
            dies.append({
                "data": d, "del_mes": d.month == mes, "avui": d == avui, "passat": d < avui,
                "atencio": es_dia_atencio(config, d), "cites": del_dia, "hores": per_hores(del_dia),
                "n": len(del_dia), "recompte": recompte(del_dia),
            })
        setmanes.append(dies)
    return setmanes


def avisos_cita(config, data_hora, excepte=None):
    """Avisos (no errors) per a una cita: dia o hora fora de l'horari d'atenció."""
    local = timezone.localtime(data_hora).replace(tzinfo=None)
    avisos = []
    if not es_dia_atencio(config, local.date()):
        avisos.append(f"el {NOMS_DIES[local.isoweekday() - 1].lower()} no és dia d'atenció")
    elif not (config.hora_obertura <= local.time() < config.hora_tancament):
        avisos.append("és fora de l'horari d'atenció")
    return avisos


def crear(habitatge, data_hora, usuari=None, nota=""):
    return Cita.objects.create(habitatge=habitatge, data_hora=data_hora, creat_per=usuari, nota=nota)
