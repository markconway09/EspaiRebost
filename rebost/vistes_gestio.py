"""Pantalles de gestió: habitatges, lliuraments, estoc i informes visuals."""

import datetime
from collections import defaultdict

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import F, Max, Q, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import HabitatgeForm, ProducteForm, seccions
from .models import (Activitat, Categoria, Configuracio, Habitatge, LiniaLliurament, Lliurament,
                     MovimentEstoc, Producte)
from .views import (PERMIS_ESTOC, PERMIS_INFORMES, cal_permis, habitatges_que_coincideixen,
                    opcions_origen)


def _data(text):
    try:
        return datetime.date.fromisoformat(text) if text else None
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Habitatges
# ---------------------------------------------------------------------------

@cal_permis("rebost.view_habitatge")
def habitatges(request):
    q = request.GET.get("q", "").strip()
    estat = request.GET.get("estat", "actius")
    filtre = request.GET.get("filtre", "")
    avui = timezone.localdate()
    config = Configuracio.actual()
    aviat = avui + datetime.timedelta(days=config.dies_avis_revisio)

    qs = Habitatge.objects.annotate(
        darrera_visita=Max("lliuraments__data_finalitzacio",
                           filter=Q(lliuraments__estat=Lliurament.FINALITZAT)))
    if estat == "actius":
        qs = qs.filter(actiu=True)
    elif estat == "inactius":
        qs = qs.filter(actiu=False)
    if q:
        qs = qs.filter(pk__in=habitatges_que_coincideixen(q, amb_comentaris=True))
    if filtre == "caducada":
        qs = qs.filter(data_revisio__lt=avui)
    elif filtre == "aviat":
        qs = qs.filter(data_revisio__gte=avui, data_revisio__lte=aviat)

    # Les especificitats són xifrades: es filtren aquí, un cop desxifrades.
    llista = list(qs)
    if filtre in ("halal", "celiac", "lactosa"):
        llista = [h for h in llista if getattr(h, filtre)]
    elif filtre == "alergies":
        llista = [h for h in llista if h.alergies]

    files = []
    for h in llista:
        gastats = h.punts_gastats()
        total = h.punts_periode or 0
        files.append({
            "h": h, "gastats": gastats, "disponibles": total - gastats,
            "percent": min(100, round(gastats * 100 / total)) if total else 0,
            "revisio_aviat": bool(h.data_revisio and avui <= h.data_revisio <= aviat),
        })

    return render(request, "rebost/habitatges.html", {
        "files": files, "q": q, "estat": estat, "filtre": filtre,
        "num_actius": Habitatge.objects.filter(actiu=True).count(),
        "num_persones": sum(h.persones_total for h in Habitatge.objects.filter(actiu=True)),
        "num_caducades": Habitatge.objects.filter(actiu=True, data_revisio__lt=avui).count(),
        "filtres": [("", "Tots"), ("caducada", "Revisió caducada"), ("aviat", f"Revisió en {config.dies_avis_revisio} dies"),
                    ("halal", "Halal"), ("celiac", "Celíac"), ("lactosa", "Sense lactosa"),
                    ("alergies", "Al·lèrgies")],
    })


@cal_permis("rebost.view_habitatge")
def habitatge_detall(request, habitatge_id):
    h = get_object_or_404(Habitatge, pk=habitatge_id)
    inici, final = h.periode_actual()
    gastats = h.punts_gastats()
    lliuraments = (h.lliuraments.exclude(estat=Lliurament.OBERT)
                   .annotate(unitats=Sum("linies__quantitat"),
                             punts=Sum(F("linies__quantitat") * F("linies__punts_unitat")))
                   .select_related("voluntari").order_by("-data_inici", "-pk")[:50])
    # Productes més agafats per aquest habitatge (últims 6 mesos)
    sis_mesos = timezone.now() - datetime.timedelta(days=182)
    preferits = (LiniaLliurament.objects
                 .filter(lliurament__habitatge=h, lliurament__estat=Lliurament.FINALITZAT,
                         lliurament__data_finalitzacio__gte=sis_mesos)
                 .values("producte__codi", "producte__nom", "producte__unitat")
                 .annotate(t=Sum("quantitat")).order_by("-t")[:8])
    maxim_pref = max((p["t"] for p in preferits), default=0)
    return render(request, "rebost/habitatge_detall.html", {
        "h": h, "inici": inici, "final": final - datetime.timedelta(days=1),
        "gastats": gastats, "disponibles": (h.punts_periode or 0) - gastats,
        "percent": min(100, round(gastats * 100 / h.punts_periode)) if h.punts_periode else 0,
        "lliuraments": lliuraments,
        "preferits": [{**p, "percent": round(p["t"] * 100 / maxim_pref)} for p in preferits],
        **_context_cites(request, h),
    })


def _context_cites(request, h):
    if not request.user.has_perm("rebost.view_cita"):
        return {}
    from . import cites
    from .vistes_serveis import cites_de
    config = Configuracio.actual()
    # Proposta per a la primera cita: el proper dia d'atenció, a l'hora d'obertura
    d = timezone.localdate()
    for _ in range(14):
        if cites.es_dia_atencio(config, d):
            break
        d += datetime.timedelta(days=1)
    return {"cites": cites_de(h), "proposta_data": d, "proposta_hora": config.hora_obertura}


def _editar_habitatge(request, h):
    form = HabitatgeForm(request.POST or None, instance=h)
    if request.method == "POST" and form.is_valid():
        nou = h.pk is None
        h = form.save()
        Activitat.registra(request.user, Activitat.FAMILIA,
                           f"Ha {'creat' if nou else 'editat'} l'expedient {h.codi}",
                           reverse("habitatge_detall", args=[h.pk]))
        messages.success(request, f"S'ha {'creat' if nou else 'desat'} l'expedient {h.codi}.")
        return redirect("habitatge_detall", habitatge_id=h.pk)
    return render(request, "rebost/habitatge_editar.html", {
        "form": form, "seccions": seccions(form), "h": h,
    })


@cal_permis("rebost.change_habitatge")
def habitatge_editar(request, habitatge_id):
    return _editar_habitatge(request, get_object_or_404(Habitatge, pk=habitatge_id))


@cal_permis("rebost.add_habitatge")
def habitatge_nou(request):
    # Proposa el següent codi numèric lliure
    codis = [int(c) for c in Habitatge.objects.values_list("codi", flat=True) if c.isdigit()]
    seguent = f"{(max(codis) + 1) if codis else 1:03d}"
    h = Habitatge(codi=seguent, data_inici_periode=timezone.localdate().replace(day=1),
                  periodicitat_mesos=Configuracio.actual().periodicitat_defecte)
    return _editar_habitatge(request, h)


# ---------------------------------------------------------------------------
# Lliuraments
# ---------------------------------------------------------------------------

@cal_permis("rebost.view_lliurament")
def lliuraments(request):
    avui = timezone.localdate()
    des = _data(request.GET.get("des")) or avui - datetime.timedelta(days=30)
    fins = _data(request.GET.get("fins")) or avui
    estat = request.GET.get("estat", "")
    q = request.GET.get("q", "").strip()

    qs = (Lliurament.objects.filter(data_inici__date__gte=des, data_inici__date__lte=fins)
          .select_related("habitatge", "voluntari")
          .annotate(unitats=Sum("linies__quantitat"),
                    punts=Sum(F("linies__quantitat") * F("linies__punts_unitat")))
          .order_by("-data_inici"))
    # Una cistella oberta i buida només vol dir que algú ha obert l'expedient: no és un lliurament
    qs = qs.exclude(estat=Lliurament.OBERT, unitats__isnull=True)
    if estat:
        qs = qs.filter(estat=estat)
    if q:
        qs = qs.filter(habitatge__in=habitatges_que_coincideixen(q))

    finalitzats = qs.filter(estat=Lliurament.FINALITZAT)
    resum = LiniaLliurament.objects.filter(lliurament__in=finalitzats).aggregate(
        u=Sum("quantitat"), p=Sum(F("quantitat") * F("punts_unitat")))
    pagina = Paginator(qs, 50).get_page(request.GET.get("pagina"))
    parametres = request.GET.copy()
    parametres.pop("pagina", None)
    return render(request, "rebost/lliuraments.html", {
        "pagina": pagina, "des": des, "fins": fins, "estat": estat, "q": q,
        "estats": Lliurament.ESTATS, "parametres": parametres.urlencode(),
        "num_finalitzats": finalitzats.count(),
        "num_habitatges": finalitzats.exclude(habitatge=None).values("habitatge").distinct().count(),
        "unitats": resum["u"] or 0, "punts": resum["p"] or 0,
    })


@cal_permis("rebost.view_lliurament")
def lliurament_detall(request, lliurament_id):
    lliu = get_object_or_404(Lliurament.objects.select_related("habitatge", "voluntari"), pk=lliurament_id)
    linies = list(lliu.linies.select_related("producte__categoria")
                  .order_by("producte__categoria__ordre", "producte__codi"))
    grups = defaultdict(list)
    for l in linies:
        grups[l.producte.categoria].append(l)
    per_categoria = [{"cat": c, "linies": ls, "unitats": sum(l.quantitat for l in ls),
                      "punts": sum(l.punts for l in ls)} for c, ls in grups.items()]
    total_punts = sum(l.punts for l in linies)
    for g in per_categoria:
        g["percent"] = round(g["punts"] * 100 / total_punts) if total_punts else 0
    anterior = seguent = None
    if lliu.habitatge_id:  # els lliuraments anònims (família esborrada) no s'encadenen
        anterior = (Lliurament.objects.filter(habitatge=lliu.habitatge, data_inici__lt=lliu.data_inici)
                    .exclude(estat=Lliurament.OBERT).order_by("-data_inici").first())
        seguent = (Lliurament.objects.filter(habitatge=lliu.habitatge, data_inici__gt=lliu.data_inici)
                   .exclude(estat=Lliurament.OBERT).order_by("data_inici").first())
    return render(request, "rebost/lliurament_detall.html", {
        "lliu": lliu, "hab": lliu.habitatge, "per_categoria": per_categoria,
        "unitats": sum(l.quantitat for l in linies), "punts": total_punts,
        "anterior": anterior, "seguent": seguent,
        "acabat_de_fer": request.GET.get("nou") == "1",
    })


@require_POST
@cal_permis("rebost.change_lliurament")
def lliurament_anullar(request, lliurament_id):
    lliu = get_object_or_404(Lliurament, pk=lliurament_id)
    if lliu.estat == Lliurament.ANULLAT:
        messages.info(request, "Aquest lliurament ja estava anul·lat.")
    else:
        retorna = lliu.estat == Lliurament.FINALITZAT
        lliu.anullar(usuari=request.user)
        Activitat.registra(request.user, Activitat.LLIURAMENT, f"Ha anul·lat el lliurament {lliu.pk}",
                           reverse("lliurament_detall", args=[lliu.pk]))
        messages.success(request, "Lliurament anul·lat." +
                         (" Els productes s'han retornat a l'estoc i els punts a l'habitatge." if retorna else ""))
    return redirect("lliurament_detall", lliurament_id=lliu.pk)


# ---------------------------------------------------------------------------
# Estoc
# ---------------------------------------------------------------------------

def _sortides_per_producte(dies):
    des_de = timezone.now() - datetime.timedelta(days=dies)
    return {p: -t for p, t in MovimentEstoc.objects.filter(tipus=MovimentEstoc.SORTIDA, data__gte=des_de)
            .values_list("producte").annotate(t=Sum("quantitat"))}


def _estat_estoc(p):
    if p.estoc <= 0:
        return "esgotat"
    if p.estoc <= p.estoc_minim:
        return "baix"
    return "ok"


@cal_permis("rebost.view_producte")
def estoc(request):
    sortides = _sortides_per_producte(30)
    productes = list(Producte.objects.filter(actiu=True).select_related("categoria"))
    maxim_global = max((p.estoc for p in productes), default=1) or 1
    files = []
    for p in productes:
        sortit = sortides.get(p.pk, 0)
        ritme = sortit / 30
        escala = max(p.estoc_minim * 3, 1) if p.estoc_minim else maxim_global
        files.append({
            "p": p, "estat": _estat_estoc(p), "sortit": sortit,
            "dies": round(p.estoc / ritme) if ritme and p.estoc > 0 else None,
            "percent": max(0, min(100, round(p.estoc * 100 / escala))),
            "percent_minim": round(p.estoc_minim * 100 / escala) if p.estoc_minim else None,
        })
    comptes = defaultdict(int)
    for f in files:
        comptes[f["estat"]] += 1
        comptes["recomptar"] += f["p"].recomptar
    return render(request, "rebost/estoc.html", {
        "files": files, "categories": Categoria.objects.all(), "comptes": comptes,
        "origens": opcions_origen(), "total": len(files),
        "pot_moure": request.user.has_perm(PERMIS_ESTOC),
    })


@require_POST
@cal_permis(PERMIS_ESTOC)
def moviment_rapid(request):
    """Entrada o recompte des de la llista d'estoc o la fitxa del producte."""
    p = get_object_or_404(Producte, pk=request.POST.get("producte"))
    tornar = request.POST.get("tornar") or reverse("estoc")
    if not tornar.startswith("/"):
        tornar = reverse("estoc")
    try:
        quantitat = int(request.POST.get("quantitat", ""))
    except ValueError:
        messages.error(request, "Escriviu una quantitat vàlida.")
        return redirect(tornar)
    nota = request.POST.get("nota", "")[:200]
    if request.POST.get("mode") == "inventari":
        if quantitat < 0:
            messages.error(request, "L'estoc comptat no pot ser negatiu.")
            return redirect(tornar)
        dif = quantitat - p.estoc
        p.marcar_recomptat()
        if dif:
            MovimentEstoc.registrar(p, MovimentEstoc.AJUST, dif, usuari=request.user,
                                    nota=nota or "Recompte d'inventari")
            Activitat.registra(request.user, Activitat.ESTOC,
                               f"Recompte de {p.codi}: estoc fixat a {quantitat} ({'+' if dif > 0 else ''}{dif})",
                               reverse("producte_detall", args=[p.pk]))
        messages.success(request, f"{p.codi} · {p.nom}: estoc fixat a {quantitat} "
                                  f"({'+' if dif > 0 else ''}{dif}).")
    else:
        if quantitat <= 0:
            messages.error(request, "La quantitat d'entrada ha de ser més gran que zero.")
            return redirect(tornar)
        origen = request.POST.get("origen", "")
        request.session["darrer_origen"] = origen
        MovimentEstoc.registrar(p, MovimentEstoc.ENTRADA, quantitat, usuari=request.user,
                                origen=origen, nota=nota)
        Activitat.registra(request.user, Activitat.ESTOC,
                           f"Entrada de {quantitat} × {p.codi}" + (f" ({origen})" if origen else ""),
                           reverse("producte_detall", args=[p.pk]))
        messages.success(request, f"+{quantitat} {p.codi} · {p.nom} ({p.unitat}). Estoc: {p.estoc}.")
    return redirect(tornar)


@cal_permis("rebost.view_producte")
def producte_detall(request, producte_id):
    p = get_object_or_404(Producte.objects.select_related("categoria"), pk=producte_id)
    avui = timezone.localdate()
    inici = avui - datetime.timedelta(days=29)
    per_dia = dict(MovimentEstoc.objects.filter(producte=p, tipus=MovimentEstoc.SORTIDA,
                                                data__date__gte=inici)
                   .annotate(dia=TruncDate("data")).values_list("dia").annotate(t=Sum("quantitat")))
    columnes = []
    for i in range(30):
        d = inici + datetime.timedelta(days=i)
        columnes.append({"etiqueta": d.strftime("%d/%m"), "valor": -(per_dia.get(d) or 0),
                         "mostrar": i % 7 == 0 or i == 29})
    sortit = sum(c["valor"] for c in columnes)
    ritme = sortit / 30
    moviments = Paginator(p.moviments.select_related("usuari", "lliurament__habitatge"), 25) \
        .get_page(request.GET.get("pagina"))
    return render(request, "rebost/producte_detall.html", {
        "p": p, "estat": _estat_estoc(p), "sortit": sortit,
        "dies": round(p.estoc / ritme) if ritme and p.estoc > 0 else None,
        "grafic": _escala_columnes(columnes), "moviments": moviments,
        "origens": opcions_origen(),
        "darrer_origen": request.session.get("darrer_origen", ""),
    })


CAMPS_COPIABLES = ["categoria", "nom", "unitat", "punts", "max_petit", "max_gran",
                   "estoc_minim", "conte_gluten", "conte_lactosa", "es_halal", "alergens"]


@cal_permis("rebost.change_producte")
def producte_editar(request, producte_id=None):
    nou = producte_id is None
    if not nou:
        p = get_object_or_404(Producte, pk=producte_id)
        form = ProducteForm(request.POST or None, instance=p)
    else:
        if not request.user.has_perm("rebost.add_producte"):
            messages.error(request, "No teniu permís per crear productes.")
            return redirect("estoc")
        p = Producte()
        inicials = {}
        model = None
        if request.GET.get("basat_en"):
            # Nova mida d'un producte existent: es copien les dades i el codi base
            model = Producte.objects.filter(pk=request.GET["basat_en"]).first()
            if model:
                inicials = {c: getattr(model, c) for c in CAMPS_COPIABLES}
                inicials["codi"] = model.codi.split(".")[0] + "."
        else:
            cat = Categoria.objects.filter(codi=request.GET.get("categoria", "")).first()
            if cat:
                inicials = {"categoria": cat, "codi": cat.seguent_codi()}
        inicials["origen"] = request.session.get("darrer_origen", "")
        form = ProducteForm(request.POST or None, instance=p, initial=inicials)

    if request.method == "POST" and form.is_valid():
        p = form.save()
        if nou and form.cleaned_data.get("estoc_inicial"):
            origen = form.cleaned_data.get("origen", "")
            request.session["darrer_origen"] = origen
            MovimentEstoc.registrar(p, MovimentEstoc.ENTRADA, form.cleaned_data["estoc_inicial"],
                                    usuari=request.user, origen=origen, nota="Estoc inicial")
        Activitat.registra(request.user, Activitat.CATALEG,
                           f"Ha {'creat' if nou else 'editat'} el producte {p.codi} · {p.nom}",
                           reverse("producte_detall", args=[p.pk]))
        messages.success(request, f"S'ha {'creat' if nou else 'desat'} {p.codi} · {p.nom} ({p.unitat}).")
        if nou and "i_un_altre" in request.POST:
            return redirect(f"{reverse('producte_nou')}?categoria={p.categoria.codi}")
        return redirect("producte_detall", producte_id=p.pk)

    categories = Categoria.objects.all()
    return render(request, "rebost/producte_editar.html", {
        "form": form, "seccions": seccions(form), "p": p, "nou": nou,
        "basat_en": model if nou else None,
        "suggeriments": {str(c.pk): {"codi": c.codi, "seguent": c.seguent_codi(), "color": c.color, "nom": c.nom}
                         for c in categories},
        "productes_base": Producte.objects.filter(actiu=True).select_related("categoria") if nou else None,
    })


# ---------------------------------------------------------------------------
# Informes
# ---------------------------------------------------------------------------

def _escala_columnes(columnes):
    """Afegeix l'alçada en % i els valors de l'eix a una llista de columnes."""
    maxim = max((c["valor"] for c in columnes), default=0)
    sostre = _sostre_net(maxim)
    for c in columnes:
        c["percent"] = round(c["valor"] * 100 / sostre, 1) if sostre else 0
    meitat = sostre // 2 if sostre >= 2 else None
    return {"columnes": columnes, "sostre": sostre, "meitat": meitat,
            # posició de la línia del mig, mesurada des de dalt
            "meitat_top": round(100 - meitat * 100 / sostre, 1) if meitat else None}


def _sostre_net(valor):
    """Arrodoneix cap amunt a un número 'net' per a l'eix (1, 2, 5, 10, 20, 50…)."""
    if valor <= 0:
        return 0
    passos = [1, 2, 5]
    base = 1
    while True:
        for p in passos:
            if p * base >= valor:
                return p * base
        base *= 10


def _barres(parells, limit=None):
    """[(etiqueta, valor, extra)] → files per a un gràfic de barres horitzontals."""
    parells = sorted(parells, key=lambda x: -x[1])
    if limit:
        parells = parells[:limit]
    maxim = max((v for _, v, _ in parells), default=0)
    return [{"etiqueta": e, "valor": v, "extra": x,
             "percent": round(v * 100 / maxim, 1) if maxim else 0} for e, v, x in parells]


@cal_permis(PERMIS_INFORMES)
def informes(request):
    try:
        dies = int(request.GET.get("dies", 30))
    except ValueError:
        dies = 30
    if dies not in (7, 30, 90, 365):
        dies = 30
    ara = timezone.now()
    avui = timezone.localdate()
    des_de = ara - datetime.timedelta(days=dies)

    finalitzats = Lliurament.objects.filter(estat=Lliurament.FINALITZAT, data_finalitzacio__gte=des_de)
    linies = LiniaLliurament.objects.filter(lliurament__in=finalitzats)
    totals = linies.aggregate(u=Sum("quantitat"), p=Sum(F("quantitat") * F("punts_unitat")))
    hab_ids = set(finalitzats.exclude(habitatge=None).values_list("habitatge", flat=True))
    config = Configuracio.actual()
    limit_rapid, cobertura = config.dies_esgota_rapid, config.dies_cobertura_compra
    persones = sum(h.persones_total for h in Habitatge.objects.filter(pk__in=hab_ids))

    # --- Lliuraments al llarg del temps (per dia, setmana o mes) ---
    per_dia = defaultdict(int)
    for d in finalitzats.annotate(dia=TruncDate("data_finalitzacio")).values_list("dia", flat=True):
        per_dia[d] += 1
    inici = avui - datetime.timedelta(days=dies - 1)
    if dies <= 31:
        agrup, columnes = "dia", []
        for i in range(dies):
            d = inici + datetime.timedelta(days=i)
            columnes.append({"etiqueta": d.strftime("%d/%m"), "valor": per_dia.get(d, 0),
                             "mostrar": dies <= 7 or i % 5 == 0 or i == dies - 1})
    elif dies <= 120:
        agrup, columnes = "setmana", []
        dilluns = inici - datetime.timedelta(days=inici.weekday())
        while dilluns <= avui:
            v = sum(per_dia.get(dilluns + datetime.timedelta(days=k), 0) for k in range(7))
            columnes.append({"etiqueta": dilluns.strftime("%d/%m"), "valor": v, "mostrar": True})
            dilluns += datetime.timedelta(days=7)
        for i, c in enumerate(columnes):
            c["mostrar"] = i % 2 == 0 or i == len(columnes) - 1
    else:
        agrup, columnes = "mes", []
        mesos = ["gen", "feb", "març", "abr", "maig", "juny", "jul", "ag", "set", "oct", "nov", "des"]
        y, m = inici.year, inici.month
        while (y, m) <= (avui.year, avui.month):
            v = sum(n for d, n in per_dia.items() if d.year == y and d.month == m)
            columnes.append({"etiqueta": f"{mesos[m - 1]} {str(y)[2:]}", "valor": v, "mostrar": True})
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)

    # --- Per categoria i per producte ---
    per_cat = linies.values("producte__categoria__codi", "producte__categoria__nom") \
        .annotate(t=Sum("quantitat"), p=Sum(F("quantitat") * F("punts_unitat")))
    barres_cat = _barres([(f'{c["producte__categoria__codi"]} · {c["producte__categoria__nom"]}', c["t"],
                           f'{c["p"]} punts') for c in per_cat])
    per_prod = linies.values("producte__codi", "producte__nom", "producte__unitat").annotate(t=Sum("quantitat"))
    barres_prod = _barres([(f'{p["producte__nom"]} · {p["producte__unitat"]}', p["t"], p["producte__codi"])
                           for p in per_prod], limit=10)

    # --- Estat de cada producte ---
    sortides = _sortides_per_producte(dies)
    entrades = {p: t for p, t in MovimentEstoc.objects.filter(tipus=MovimentEstoc.ENTRADA, data__gte=des_de)
                .values_list("producte").annotate(t=Sum("quantitat"))}
    files = []
    for p in Producte.objects.filter(actiu=True).select_related("categoria"):
        sortit = sortides.get(p.pk, 0)
        ritme = sortit / dies
        dies_estoc = (p.estoc / ritme) if ritme else None
        if p.estoc <= 0 and sortit > 0:
            estat = "esgotat"
        elif dies_estoc is not None and dies_estoc < limit_rapid:
            estat = "rapid"
        elif sortit == 0:
            estat = "sense"
        elif ritme * 30 < max(2, p.estoc * 0.1):
            estat = "lent"
        else:
            estat = "normal"
        comprar = p.estoc <= p.estoc_minim or estat in ("esgotat", "rapid")
        files.append({
            "p": p, "sortit": sortit, "entrat": entrades.get(p.pk, 0), "estat": estat,
            "dies_estoc": round(dies_estoc) if dies_estoc is not None else None,
            "percent_dies": min(100, round(dies_estoc * 100 / 60)) if dies_estoc is not None else 100,
            "comprar": comprar,
            "suggerit": max(0, round(ritme * cobertura) - p.estoc, p.estoc_minim - p.estoc) if comprar else 0,
        })

    grups = [
        {"id": "comprar", "titol": "Cal comprar", "icona": "🛒", "to": "perill",
         "explicacio": f"Sota l'estoc mínim, esgotats o que s'acabaran en menys de {limit_rapid} dies. "
                       f"La quantitat suggerida cobreix {cobertura} dies.",
         "files": sorted([f for f in files if f["comprar"]], key=lambda f: (f["dies_estoc"] or 0))},
        {"id": "rapid", "titol": "S'esgoten ràpid", "icona": "⚡", "to": "avis",
         "explicacio": f"Al ritme actual, l'estoc dura menys de {limit_rapid} dies (o ja s'ha acabat).",
         "files": sorted([f for f in files if f["estat"] in ("esgotat", "rapid")],
                         key=lambda f: (f["dies_estoc"] or 0))},
        {"id": "lent", "titol": "Poca sortida", "icona": "🐢", "to": "neutre",
         "explicacio": "Surten, però molt poc en relació amb l'estoc que hi ha.",
         "files": sorted([f for f in files if f["estat"] == "lent"], key=lambda f: f["sortit"])},
        {"id": "sense", "titol": "Sense sortida", "icona": "⛔", "to": "neutre",
         "explicacio": "No n'ha sortit cap unitat en aquest període.",
         "files": sorted([f for f in files if f["estat"] == "sense"], key=lambda f: -f["p"].estoc)},
    ]

    return render(request, "rebost/informes.html", {
        "dies": dies, "periodes": [(7, "7 dies"), (30, "30 dies"), (90, "90 dies"), (365, "1 any")],
        "num_lliuraments": finalitzats.count(), "num_habitatges": len(hab_ids),
        "num_persones": persones, "unitats": totals["u"] or 0, "punts": totals["p"] or 0,
        "temps": _escala_columnes(columnes), "agrup": agrup,
        "barres_cat": barres_cat, "barres_prod": barres_prod, "grups": grups,
    })
