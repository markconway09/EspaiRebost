"""Tauler de Serveis Socials: famílies, cites (calendari i programació), revisions, horaris i punts.

I el calendari de la tenda (per al voluntariat), que fa servir la mateixa lògica de cites.
"""

import datetime
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import cites as c
from .forms import CitaForm, HorarisForm, TramsFormSet, seccions
from .models import Activitat, Cita, Configuracio, Habitatge, TramPunts


def _te(*perms):
    return lambda u: all(u.has_perm(f"rebost.{p}") for p in perms)


# Menú lateral: (grup, [(url, text, icona, qui la veu)])
MENU = [
    ("Serveis Socials", [
        ("serveis", "Resum", "informes", _te("view_habitatge")),
    ]),
    ("Famílies", [
        ("habitatges", "Famílies", "habitatges", _te("view_habitatge")),
        ("habitatge_nou", "Nova família", "afegir", _te("add_habitatge")),
        ("serveis_revisions", "Revisions", "revisio", _te("view_habitatge")),
    ]),
    ("Cites", [
        ("serveis_calendari", "Calendari", "calendari", _te("view_habitatge", "view_cita")),
        ("serveis_programar", "Programar el mes", "programar", _te("view_habitatge", "add_cita")),
        ("serveis_horaris", "Horaris d'atenció", "rellotge", _te("gestionar_horaris")),
    ]),
    ("Eines", [
        ("serveis_trams", "Trams de punts", "config", _te("change_trampunts")),
        ("exportar_habitatges_xlsx", "Exportar (Excel)", "descarregar", _te("exportar_dades", "view_habitatge")),
    ]),
]
# Pantalles que, al menú, compten com una altra (p. ex. la fitxa d'una família → Famílies)
ACTIU_COM = {"habitatge_detall": "habitatges", "habitatge_editar": "habitatges", "habitatge_esborrar": "habitatges",
             "cita_editar": "serveis_calendari"}


def menu_serveis(request):
    u = request.user
    nom = getattr(request.resolver_match, "url_name", "") or ""
    actiu = ACTIU_COM.get(nom, nom)
    return [(grup, [{"url": url, "text": text, "icona": icona, "actiu": url == actiu}
                    for url, text, icona, prova in items if prova(u)])
            for grup, items in MENU if any(prova(u) for *_, prova in items)]


def cal(*perms):
    """Exigeix tots els permisos (rebost.<codename>)."""
    def decorador(vista):
        @wraps(vista)
        @login_required
        def embolcall(request, *args, **kwargs):
            if not all(request.user.has_perm(f"rebost.{p}") for p in perms):
                messages.error(request, "No teniu permís per accedir a aquesta pantalla.")
                return redirect("inici")
            return vista(request, *args, **kwargs)
        return embolcall
    return decorador


def _mes_de(request):
    avui = timezone.localdate()
    try:
        any_, mes = int(request.GET.get("any", avui.year)), int(request.GET.get("mes", avui.month))
        datetime.date(any_, mes, 1)
    except (TypeError, ValueError):
        any_, mes = avui.year, avui.month
    return any_, mes


def _dia_de(request, any_, mes):
    try:
        return datetime.date.fromisoformat(request.GET.get("dia", ""))
    except ValueError:
        avui = timezone.localdate()
        return avui if (avui.year, avui.month) == (any_, mes) else None


def _tornar(request, defecte):
    seguent = request.POST.get("tornar") or request.GET.get("tornar") or ""
    return seguent if seguent.startswith("/") and not seguent.startswith("//") else defecte


# ---------------------------------------------------------------------------
# Resum
# ---------------------------------------------------------------------------

@cal("view_habitatge")
def serveis(request):
    config = Configuracio.actual()
    avui = timezone.localdate()
    inici, final = c.rang_mes(avui.year, avui.month)
    actives = list(Habitatge.objects.filter(actiu=True))
    cites_mes = Cita.objects.filter(data_hora__date__gte=inici, data_hora__date__lte=final).exclude(
        estat=Cita.ANULLADA)
    amb_cita = set(cites_mes.values_list("habitatge_id", flat=True))
    sense_cita = [h for h in actives if h.pk not in amb_cita]
    limit_revisio = avui + datetime.timedelta(days=config.dies_avis_revisio)
    revisions = sorted([h for h in actives if h.data_revisio and h.data_revisio <= limit_revisio],
                       key=lambda h: h.data_revisio)

    ant_any, ant_mes = c.mes_seguent(avui.year, avui.month, -1)
    a_inici, a_final = c.rang_mes(ant_any, ant_mes)
    assistencia = dict(Cita.objects.filter(data_hora__date__gte=a_inici, data_hora__date__lte=a_final)
                       .values_list("estat").annotate(n=Count("id")))
    passades = assistencia.get(Cita.ATESA, 0) + assistencia.get(Cita.NO_PRESENTADA, 0)

    propers = (Cita.objects.filter(data_hora__date__gte=avui, data_hora__date__lte=avui + datetime.timedelta(days=6))
               .exclude(estat=Cita.ANULLADA).select_related("habitatge"))
    return render(request, "rebost/serveis/resum.html", {
        "xifres": [
            ("Famílies actives", len(actives), f"{sum(h.persones_total for h in actives)} persones", "habitatges"),
            (f"Cites {c.nom_mes(avui.year, avui.month)}", cites_mes.count(),
             f"{cites_mes.filter(estat=Cita.ATESA).count()} ja ateses", "serveis_calendari"),
            ("Sense cita aquest mes", len(sense_cita), "", "serveis_programar" if sense_cita else None),
            ("Revisions pendents", len(revisions), f"en els propers {config.dies_avis_revisio} dies",
             "serveis_revisions"),
        ],
        "propers": propers, "revisions": revisions[:8], "sense_cita": sense_cita[:12], "n_sense_cita": len(sense_cita),
        "assistencia": {"atesa": assistencia.get(Cita.ATESA, 0), "no": assistencia.get(Cita.NO_PRESENTADA, 0),
                        "percent": round(assistencia.get(Cita.ATESA, 0) * 100 / passades) if passades else None,
                        "mes": c.nom_mes(ant_any, ant_mes)},
        "avui": avui,
    })


@cal("view_habitatge")
def serveis_revisions(request):
    config = Configuracio.actual()
    avui = timezone.localdate()
    limit = avui + datetime.timedelta(days=config.dies_avis_revisio)
    actives = Habitatge.objects.filter(actiu=True)
    caducades = sorted([h for h in actives if h.data_revisio and h.data_revisio < avui], key=lambda h: h.data_revisio)
    aviat = sorted([h for h in actives if h.data_revisio and avui <= h.data_revisio <= limit],
                   key=lambda h: h.data_revisio)
    sense = [h for h in actives if not h.data_revisio]
    return render(request, "rebost/serveis/revisions.html", {
        "caducades": caducades, "aviat": aviat, "sense": sense, "dies": config.dies_avis_revisio,
    })


# ---------------------------------------------------------------------------
# Calendari (Serveis Socials i voluntariat)
# ---------------------------------------------------------------------------

def _context_calendari(request, url_nom):
    config = Configuracio.actual()
    any_, mes = _mes_de(request)
    inici, final = c.rang_mes(any_, mes)
    cites_mes = list(Cita.objects.filter(data_hora__date__gte=inici - datetime.timedelta(days=7),
                                         data_hora__date__lte=final + datetime.timedelta(days=7))
                     .select_related("habitatge").order_by("data_hora"))
    dia = _dia_de(request, any_, mes)
    ant, seg = c.mes_seguent(any_, mes, -1), c.mes_seguent(any_, mes, 1)
    del_dia = [x for x in cites_mes if dia and timezone.localdate(x.data_hora) == dia]
    ocup = c.ocupacio(dia, dia) if dia else {}
    franges_dia = [{"hora": h, "n": ocup.get(datetime.datetime.combine(dia, h), 0)}
                   for h in c.franges(config, dia)] if dia else []
    del_mes = [x for x in cites_mes if timezone.localdate(x.data_hora).month == mes]
    return {
        "hores_dia": c.per_hores(del_dia), "recompte_dia": c.recompte(del_dia),
        "config": config, "any": any_, "mes": mes, "titol_mes": c.titol_mes(any_, mes),
        "setmanes": c.graella_mes(any_, mes, config, cites_mes), "noms_dies": list(zip(c.NOMS_DIES, c.NOMS_DIES_CURTS)),
        "ant": ant, "seg": seg, "dia": dia, "del_dia": del_dia, "franges_dia": franges_dia,
        "nom_dia": c.NOMS_DIES[dia.isoweekday() - 1] if dia else "",
        "es_dia_atencio": c.es_dia_atencio(config, dia) if dia else False,
        "url_calendari": reverse(url_nom), "avui": timezone.localdate(),
        "resum_mes": {"total": sum(1 for x in del_mes if x.estat != Cita.ANULLADA),
                      "ateses": sum(1 for x in del_mes if x.estat == Cita.ATESA),
                      "no": sum(1 for x in del_mes if x.estat == Cita.NO_PRESENTADA)},
    }


def _families_per_triar(dia, del_dia):
    """Famílies actives per al cercador del formulari «Afegir famílies» d'un dia."""
    inici, final = c.rang_mes(dia.year, dia.month)
    amb_cita_mes = {}
    for ct in (Cita.objects.filter(data_hora__date__gte=inici, data_hora__date__lte=final)
               .exclude(estat__in=[Cita.ANULLADA, Cita.NO_PRESENTADA]).order_by("data_hora")):
        amb_cita_mes.setdefault(ct.habitatge_id, timezone.localtime(ct.data_hora))
    aquest_dia = {ct.habitatge_id for ct in del_dia if ct.estat != Cita.ANULLADA}
    sortida = []
    for h in Habitatge.objects.filter(actiu=True).order_by("codi"):
        cita = amb_cita_mes.get(h.pk)
        sortida.append({
            "id": h.pk, "codi": h.codi, "nom": h.nom_principal, "persones": h.persones_total,
            "aquest_dia": h.pk in aquest_dia,
            "cita_mes": f"{cita:%d/%m} a les {cita:%H:%M}" if cita else "",
        })
    return sortida


@cal("view_habitatge", "view_cita")
def serveis_calendari(request):
    ctx = _context_calendari(request, "serveis_calendari")
    ctx["mode"] = "serveis"
    if ctx["dia"] and request.user.has_perm("rebost.add_cita"):
        ctx["families_triar"] = _families_per_triar(ctx["dia"], ctx["del_dia"])
    return render(request, "rebost/serveis/calendari.html", ctx)


@cal("view_cita")
def calendari(request):
    ctx = _context_calendari(request, "calendari")
    ctx["mode"] = "tenda"
    return render(request, "rebost/calendari.html", ctx)


# ---------------------------------------------------------------------------
# Cites: crear, repetir cada mes, editar, esborrar, marcar
# ---------------------------------------------------------------------------

def _data_hora(data_txt, hora_txt):
    try:
        data = datetime.date.fromisoformat(data_txt)
        hora = datetime.time.fromisoformat(hora_txt)
    except (TypeError, ValueError):
        return None
    return timezone.make_aware(datetime.datetime.combine(data, hora.replace(second=0, microsecond=0)))


@require_POST
@cal("view_habitatge", "add_cita")
def cita_nova(request):
    """Posa una cita a una o més famílies el mateix dia i hora (no hi ha límit de famílies per hora).

    Les famílies arriben com a `habitatge` (id, es pot repetir) o com a `codi` (codis d'expedient
    separats per comes o espais).
    """
    config = Configuracio.actual()
    tornar = _tornar(request, reverse("serveis_calendari"))
    ids = [x for x in request.POST.getlist("habitatge") if x.isdigit()]
    codis = [x for x in request.POST.get("codi", "").replace(",", " ").split() if x]
    families = list(Habitatge.objects.filter(pk__in=ids)) if ids else []
    no_trobats = []
    for codi in codis:
        h = Habitatge.objects.filter(codi__iexact=codi).first()
        if h:
            families.append(h)
        else:
            no_trobats.append(codi)
    families = list({h.pk: h for h in families}.values())
    dh = _data_hora(request.POST.get("data"), request.POST.get("hora"))
    if no_trobats:
        messages.error(request, "No s'ha trobat cap família amb el codi " +
                       ", ".join(f"«{x}»" for x in no_trobats) + ".")
    if not families:
        if not no_trobats:
            messages.error(request, "Trieu almenys una família.")
        return redirect(tornar)
    if not dh:
        messages.error(request, "Indiqueu el dia i l'hora de la cita.")
        return redirect(tornar)

    local = timezone.localtime(dh)
    inici, final = c.rang_mes(dh.year, dh.month)
    nota = request.POST.get("nota", "")[:300]
    posades, ja_hi_eren, altres_mes = [], [], []
    for h in sorted(families, key=lambda x: x.codi):
        cites_mes = (Cita.objects.filter(habitatge=h, data_hora__date__gte=inici, data_hora__date__lte=final)
                     .exclude(estat__in=[Cita.ANULLADA, Cita.NO_PRESENTADA]))
        if cites_mes.filter(data_hora__date=local.date()).exists():
            ja_hi_eren.append(h.codi)
            continue
        ja = cites_mes.order_by("data_hora").first()
        if ja:
            altres_mes.append(f"{h.codi} ({timezone.localtime(ja.data_hora):%d/%m %H:%M})")
        c.crear(h, dh, request.user, nota)
        posades.append(h.codi)

    if posades:
        Activitat.registra(request.user, Activitat.CITES,
                           f"Ha posat cita a {len(posades)} habitatge{'s' if len(posades) > 1 else ''} "
                           f"({', '.join(posades)}) el {local:%d/%m/%Y %H:%M}",
                           f"{reverse('serveis_calendari')}?any={local.year}&mes={local.month}&dia={local:%Y-%m-%d}")
    avisos = c.avisos_cita(config, dh) if posades else []
    parts = []
    if posades:
        parts.append(f"Cita posada el {local:%d/%m/%Y a les %H:%M}: {', '.join(posades)}.")
    if ja_hi_eren:
        parts.append(f"Ja tenien cita aquest dia (no s'han tocat): {', '.join(ja_hi_eren)}.")
    if altres_mes:
        parts.append(f"Atenció, aquest mes ja tenien una altra cita: {', '.join(altres_mes)}.")
    if avisos:
        parts.append("Avís: " + "; ".join(avisos) + ".")
    if not posades:
        messages.warning(request, " ".join(parts))
    elif ja_hi_eren or altres_mes or avisos:
        messages.warning(request, " ".join(parts))
    else:
        messages.success(request, " ".join(parts))
    return redirect(tornar)


@require_POST
@cal("view_habitatge", "add_cita")
def cita_repetir(request, habitatge_id):
    h = get_object_or_404(Habitatge, pk=habitatge_id)
    config = Configuracio.actual()
    dh = _data_hora(request.POST.get("data"), request.POST.get("hora"))
    tornar = reverse("habitatge_detall", args=[h.pk]) + "#cites"
    try:
        mesos = max(1, min(24, int(request.POST.get("mesos", 12))))
    except ValueError:
        mesos = 12
    mode = "setmana" if request.POST.get("mode") == "setmana" else "dia"
    if not dh:
        messages.error(request, "Indiqueu el dia i l'hora de la primera cita.")
        return redirect(tornar)
    hora = timezone.localtime(dh).time()
    substituir = bool(request.POST.get("substituir"))
    dates = c.dates_mensuals(timezone.localdate(dh), mesos, mode)
    if substituir:
        Cita.objects.filter(habitatge=h, estat=Cita.PROGRAMADA, data_hora__date__gte=dates[0]).delete()
    creades, saltades, avisos = 0, [], []
    for d in dates:
        inici, final = c.rang_mes(d.year, d.month)
        if (Cita.objects.filter(habitatge=h, data_hora__date__gte=inici, data_hora__date__lte=final)
                .exclude(estat=Cita.ANULLADA).exists()):
            saltades.append(c.titol_mes(d.year, d.month))
            continue
        nova = timezone.make_aware(datetime.datetime.combine(d, hora))
        for a in c.avisos_cita(config, nova):
            avisos.append(f"{d:%d/%m}: {a}")
        c.crear(h, nova, request.user)
        creades += 1
    Activitat.registra(request.user, Activitat.CITES,
                       f"Ha programat {creades} cites mensuals per a l'habitatge {h.codi} "
                       f"({c.descripcio_patro(dh, mode)})", reverse("habitatge_detall", args=[h.pk]))
    msg = f"S'han posat {creades} cites: {c.descripcio_patro(dh, mode)}."
    if saltades:
        msg += f" No s'han tocat els mesos que ja tenien cita ({', '.join(saltades)})."
    if avisos:
        messages.warning(request, msg + " Avisos: " + "; ".join(avisos[:6]) + ("…" if len(avisos) > 6 else ""))
    else:
        messages.success(request, msg)
    return redirect(tornar)


@cal("view_habitatge", "change_cita")
def cita_editar(request, cita_id):
    cita = get_object_or_404(Cita.objects.select_related("habitatge"), pk=cita_id)
    form = CitaForm(request.POST or None, instance=cita)
    tornar = _tornar(request, reverse("habitatge_detall", args=[cita.habitatge_id]) + "#cites")
    if request.method == "POST" and form.is_valid():
        cita = form.save()
        Activitat.registra(request.user, Activitat.CITES,
                           f"Ha canviat la cita de l'habitatge {cita.habitatge.codi} "
                           f"({timezone.localtime(cita.data_hora):%d/%m/%Y %H:%M}, {cita.get_estat_display().lower()})",
                           reverse("habitatge_detall", args=[cita.habitatge_id]))
        avisos = c.avisos_cita(Configuracio.actual(), cita.data_hora, excepte=cita)
        if avisos and cita.estat == Cita.PROGRAMADA:
            messages.warning(request, "S'ha desat la cita. Avís: " + "; ".join(avisos) + ".")
        else:
            messages.success(request, "S'ha desat la cita.")
        return redirect(tornar)
    return render(request, "rebost/serveis/cita_editar.html", {
        "form": form, "seccions": seccions(form), "cita": cita, "h": cita.habitatge, "tornar": tornar,
    })


@require_POST
@cal("view_habitatge", "delete_cita")
def cita_esborrar(request, cita_id):
    cita = get_object_or_404(Cita.objects.select_related("habitatge"), pk=cita_id)
    codi, quan = cita.habitatge.codi, timezone.localtime(cita.data_hora)
    tornar = _tornar(request, reverse("habitatge_detall", args=[cita.habitatge_id]) + "#cites")
    cita.delete()
    Activitat.registra(request.user, Activitat.CITES,
                       f"Ha tret la cita de l'habitatge {codi} del {quan:%d/%m/%Y %H:%M}")
    messages.success(request, f"S'ha tret la cita del {quan:%d/%m/%Y a les %H:%M}.")
    return redirect(tornar)


@require_POST
@cal("marcar_cites")
def cita_marcar(request, cita_id):
    """Des del calendari: «no s'ha presentat», o tornar-la a «programada»."""
    cita = get_object_or_404(Cita.objects.select_related("habitatge"), pk=cita_id)
    estat = request.POST.get("estat")
    tornar = _tornar(request, reverse("calendari"))
    if estat not in (Cita.NO_PRESENTADA, Cita.PROGRAMADA, Cita.ATESA):
        return redirect(tornar)
    cita.estat = estat
    cita.save(update_fields=["estat"])
    Activitat.registra(request.user, Activitat.CITES,
                       f"Ha marcat la cita de l'habitatge {cita.habitatge.codi} "
                       f"({timezone.localtime(cita.data_hora):%d/%m %H:%M}) com a «{cita.get_estat_display().lower()}»")
    messages.success(request, f"{cita.habitatge.codi}: {cita.get_estat_display().lower()}.")
    return redirect(tornar)


# ---------------------------------------------------------------------------
# Programar el mes (totes les famílies d'un cop)
# ---------------------------------------------------------------------------

@cal("view_habitatge", "add_cita")
def serveis_programar(request):
    config = Configuracio.actual()
    avui = timezone.localdate()
    any_, mes = _mes_de(request) if request.method == "GET" else (int(request.POST["any"]), int(request.POST["mes"]))
    if (any_, mes) < (avui.year, avui.month):
        messages.error(request, "No es poden programar mesos passats.")
        return redirect("serveis_programar")
    proposta = c.proposta_mes(any_, mes, config)

    if request.method == "POST":
        triats = set(request.POST.getlist("habitatge"))
        creades = 0
        for h, quan, _motiu in proposta:
            if quan and str(h.pk) in triats:
                c.crear(h, timezone.make_aware(quan), request.user)
                creades += 1
        Activitat.registra(request.user, Activitat.CITES,
                           f"Ha programat {creades} cites {c.nom_mes(any_, mes)}",
                           f"{reverse('serveis_calendari')}?any={any_}&mes={mes}")
        messages.success(request, f"S'han posat {creades} cites {c.nom_mes(any_, mes)}.")
        return redirect(f"{reverse('serveis_calendari')}?any={any_}&mes={mes}")

    inici, final = c.rang_mes(any_, mes)
    ja = Cita.objects.filter(data_hora__date__gte=inici, data_hora__date__lte=final).exclude(
        estat=Cita.ANULLADA).count()
    seguents = [c.mes_seguent(avui.year, avui.month, i) for i in range(4)]
    return render(request, "rebost/serveis/programar.html", {
        "any": any_, "mes": mes, "titol_mes": c.titol_mes(any_, mes), "nom_mes": c.nom_mes(any_, mes),
        "proposta": proposta, "possibles": sum(1 for _h, q, _m in proposta if q), "ja": ja,
        "seguents": [(a, m, c.titol_mes(a, m)) for a, m in seguents], "config": config,
        "sense_horari": not config.llista_dies_atencio(),
    })


# ---------------------------------------------------------------------------
# Horaris i trams
# ---------------------------------------------------------------------------

@cal("gestionar_horaris")
def serveis_horaris(request):
    config = Configuracio.actual()
    form = HorarisForm(request.POST or None, instance=config)
    if request.method == "POST" and form.is_valid():
        form.save()
        Activitat.registra(request.user, Activitat.CONFIGURACIO, "Ha canviat els horaris d'atenció",
                           reverse("serveis_horaris"))
        messages.success(request, "S'han desat els horaris d'atenció.")
        return redirect("serveis_horaris")
    avui = timezone.localdate()
    exemple = []
    if config.llista_dies_atencio():
        d = avui
        while not c.es_dia_atencio(config, d):
            d += datetime.timedelta(days=1)
        exemple = c.franges(config, d)
    inici, final = c.rang_mes(avui.year, avui.month)
    dies_mes = sum(1 for i in range((final - inici).days + 1)
                   if c.es_dia_atencio(config, inici + datetime.timedelta(days=i)))
    actives = Habitatge.objects.filter(actiu=True).count()
    return render(request, "rebost/serveis/horaris.html", {
        "form": form, "seccions": seccions(form), "exemple": exemple,
        "dies": ", ".join(c.NOMS_DIES[d - 1].lower() for d in config.llista_dies_atencio()),
        "dies_mes": dies_mes, "actives": actives,
        "per_dia": -(-actives // dies_mes) if dies_mes else 0,
        "config": config, "capacitat_dia": len(exemple) * max(1, config.families_per_hora),
    })


@cal("change_trampunts")
def serveis_trams(request):
    from .vistes_tauler import _comprova_trams
    trams = TramsFormSet(request.POST or None, queryset=TramPunts.objects.all(), prefix="trams")
    if request.method == "POST" and trams.is_valid():
        errors = _comprova_trams(trams)
        if errors:
            messages.error(request, errors)
        else:
            trams.save()
            Activitat.registra(request.user, Activitat.CONFIGURACIO, "Ha canviat els trams de punts",
                               reverse("serveis_trams"))
            messages.success(request, "S'han desat els trams de punts.")
            return redirect("serveis_trams")
    return render(request, "rebost/serveis/trams.html", {"trams": trams})


def cites_de(habitatge):
    """Per a la fitxa de la família: properes i passades (les darreres 12)."""
    avui = timezone.localdate()
    qs = habitatge.cites.all()
    return {"properes": list(qs.filter(data_hora__date__gte=avui).exclude(estat=Cita.ANULLADA)),
            "passades": list(qs.filter(Q(data_hora__date__lt=avui) | Q(estat=Cita.ANULLADA))
                             .order_by("-data_hora")[:12])}
