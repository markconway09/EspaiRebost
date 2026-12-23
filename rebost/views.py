"""Pantalles del programa (pensades per a tauleta) i petites API per a la cistella."""

import csv
import datetime
import json
import unicodedata
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.db.models import Count, F, Q, Sum
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import REASON_NO_CSRF_COOKIE
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .excel import escriure_xlsx
from .models import (Activitat, Categoria, Cita, Configuracio, ErrorLliurament, Habitatge, LiniaLliurament,
                     Lliurament, MovimentEstoc, Preferencies, Producte)


def cal_permis(perm):
    """Exigeix sessió iniciada i un permís; si no, torna a l'inici amb un missatge."""
    def decorador(vista):
        @wraps(vista)
        @login_required
        def embolcall(request, *args, **kwargs):
            if not request.user.has_perm(perm):
                messages.error(request, "No teniu permís per accedir a aquesta pantalla.")
                return redirect("inici")
            return vista(request, *args, **kwargs)
        return embolcall
    return decorador


PERMIS_TENDA = "rebost.add_lliurament"
PERMIS_ESTOC = "rebost.add_movimentestoc"
PERMIS_INFORMES = "rebost.view_movimentestoc"


def num(valor):
    """Decimal → int o float per enviar-lo en JSON (1.50 → 1.5, 3.00 → 3)."""
    if valor is None:
        return None
    f = float(valor)
    return int(f) if f.is_integer() else round(f, 2)


def opcions_origen(config=None):
    config = config or Configuracio.actual()
    return [(o, o) for o in config.llista_origens()]


def normalitza(text):
    """Minúscules i sense accents, per cercar «martinez» i trobar «Martínez»."""
    descomposat = unicodedata.normalize("NFD", text or "")
    return "".join(c for c in descomposat if not unicodedata.combining(c)).lower()


def habitatges_que_coincideixen(q, qs=None, amb_comentaris=False):
    """IDs dels habitatges on totes les paraules de `q` apareixen al codi o als noms."""
    paraules = normalitza(q).split()
    qs = qs if qs is not None else Habitatge.objects.all()
    ids = []
    for pk, *camps in qs.values_list("pk", "codi", "nom_principal", "nom_suplent", "comentaris"):
        text = normalitza(" ".join(camps if amb_comentaris else camps[:3]))
        if all(p in text for p in paraules):
            ids.append(pk)
    return ids


def cerca_producte(codi):
    codi = (codi or "").strip()
    if not codi:
        return None
    return (Producte.objects.filter(codi_barres__iexact=codi).first()
            or Producte.objects.filter(codi__iexact=codi).first())


# ---------------------------------------------------------------------------
# Inici
# ---------------------------------------------------------------------------

def pantalla_inicial(user):
    """None si la persona té accés a alguna pantalla (va a Inici); si no, "sense_permisos"."""
    from .vistes_tauler import pot_entrar_tauler
    perms = (PERMIS_TENDA, "rebost.view_habitatge", "rebost.view_cita", "rebost.view_producte",
             "rebost.view_lliurament", "rebost.view_movimentestoc", "rebost.add_movimentestoc",
             "rebost.imprimir_etiquetes")
    if any(user.has_perm(p) for p in perms) or pot_entrar_tauler(user):
        return None
    return "sense_permisos"


@require_POST
def canviar_tema(request):
    """Aparença (clar, fosc o automàtic) de cada persona, sigui quin sigui el seu rol. Es desa al seu usuari
    i, a més, en una galeta del dispositiu perquè la pantalla d'entrar també la respecti."""
    tema = request.POST.get("tema", "")
    if tema not in dict(Preferencies.TEMES):
        return JsonResponse({"error": "Aparença desconeguda."}, status=400)
    if request.user.is_authenticated:
        Preferencies.objects.update_or_create(usuari=request.user, defaults={"tema": tema})
    seguent = request.POST.get("next", "")
    if request.headers.get("x-requested-with") == "fetch":
        resposta = JsonResponse({"tema": tema})
    elif url_has_allowed_host_and_scheme(seguent, allowed_hosts={request.get_host()},
                                         require_https=request.is_secure()):
        resposta = redirect(seguent)
    else:
        resposta = redirect("inici")
    resposta.set_cookie("tema", tema, max_age=365 * 24 * 3600, samesite="Lax")
    return resposta


@login_required
def sense_permisos(request):
    if pantalla_inicial(request.user) is None:
        return redirect("inici")
    return render(request, "rebost/sense_permisos.html")


def pagina_caducada(request, reason=""):
    """Quan falla la verificació CSRF (CSRF_FAILURE_VIEW). Gairebé sempre és una pàgina oberta abans que algú
    entrés en aquest navegador: cada entrada canvia el testimoni i els formularis d'abans ja no valen."""
    if request.content_type == "application/json":  # la cistella (botiga.js) mostra aquest text
        return JsonResponse({"ok": False, "error": "Aquesta pàgina ha caducat i no s'ha desat el canvi. "
                                                   "Torneu-la a carregar."}, status=403)
    usuari = request.user
    # El formulari d'entrar enviat dues vegades (doble clic, o enrere i entrar): ja s'ha entrat amb el primer
    if (usuari.is_authenticated and request.resolver_match.url_name in ("login", "primera_configuracio")
            and request.POST.get("username", "").strip() == usuari.username):
        return redirect("inici")
    anterior = request.META.get("HTTP_REFERER", "")
    if not url_has_allowed_host_and_scheme(anterior, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
        anterior = reverse("inici")
    return render(request, "rebost/pagina_caducada.html", {
        "anterior": anterior, "sense_galetes": reason == REASON_NO_CSRF_COOKIE}, status=403)


def _salutacio():
    hora = timezone.localtime().hour
    return "Bon dia" if 6 <= hora < 14 else "Bona tarda" if hora < 21 else "Bona nit"


@login_required
def inici(request):
    """Pantalla d'inici: el que cadascú necessita tenir a mà, segons els seus permisos.

    Tenda (obrir l'expedient d'una família, cistelles en curs), cites d'avui, famílies i revisions,
    estoc que s'acaba o cal recomptar, xifres del mes, avisos d'administració i dreceres.
    """
    from . import cites as c
    from .vistes_tauler import avisos_administracio, pot_entrar_tauler

    u = request.user
    desti = pantalla_inicial(u)
    if desti:
        return redirect(desti)
    pot = {clau: u.has_perm(perm) for clau, perm in {
        "tenda": PERMIS_TENDA, "families": "rebost.view_habitatge", "cites": "rebost.view_cita",
        "posar_cites": "rebost.add_cita", "estoc": "rebost.view_producte", "entrades": PERMIS_ESTOC,
        "lliuraments": "rebost.view_lliurament", "informes": PERMIS_INFORMES,
    }.items()}

    # Cercador de famílies: en triar-ne una s'obre el seu resum (familia_resum)
    pot["cercar"] = pot["tenda"] or pot["families"]
    q = request.GET.get("q", "").strip()
    resultats = triada = None
    if q and pot["cercar"]:
        resultats = list(Habitatge.objects.filter(pk__in=habitatges_que_coincideixen(q))
                         .order_by("-actiu", "codi")[:30])
        for h in resultats:
            h.es_pot_veure = pot_veure_familia(u, h)
        # La que s'obre en prémer Retorn: la del codi exacte o, si només en surt una, aquesta
        exactes = [h for h in resultats if h.codi.lower() == q.lower()]
        triada = next((h for h in exactes or (resultats if len(resultats) == 1 else []) if h.es_pot_veure), None)
    cerca = {"q": q, "resultats": resultats, "triada": triada, "pot": pot}
    if request.headers.get("X-Requested-With") == "cerca-viva":
        return render(request, "rebost/inici.html", cerca)

    config = Configuracio.actual()
    avui = timezone.localdate()
    inici_mes = avui.replace(day=1)
    xifres, avisos = [], []
    ctx = {**cerca, "avui": avui, "salutacio": _salutacio(), "pot_tauler": pot_entrar_tauler(u)}

    if pot["tenda"] or pot["lliuraments"]:
        oberts = (Lliurament.objects.filter(estat=Lliurament.OBERT).select_related("habitatge", "voluntari")
                  .annotate(unitats=Sum("linies__quantitat"),
                            punts=Sum(F("linies__quantitat") * F("linies__punts_unitat")))
                  .filter(unitats__gt=0)  # les cistelles buides no cal mostrar-les
                  .order_by("data_inici"))
        ctx["en_curs"] = oberts if pot["tenda"] else None
        fets_avui = Lliurament.objects.filter(estat=Lliurament.FINALITZAT, data_finalitzacio__date=avui)
        ctx["fets_avui"] = fets_avui.count()
        n_fam = fets_avui.values("habitatge").distinct().count()
        xifres.append(("Lliuraments avui", ctx["fets_avui"],
                       f"{n_fam} famíli{'a' if n_fam == 1 else 'es'}" if ctx["fets_avui"] else "",
                       reverse("lliuraments") if pot["lliuraments"] else None))
        vells = sum(1 for l in oberts if timezone.localdate(l.data_inici) < avui)
        if vells:
            avisos.append(("avis", "Hi ha 1 cistella oberta d'un dia anterior." if vells == 1
                           else f"Hi ha {vells} cistelles obertes de dies anteriors.",
                           reverse("lliuraments") if pot["lliuraments"] else "#cistelles", "Veure-les"))

    if pot["cites"]:
        cites_avui = list(Cita.objects.filter(data_hora__date=avui).exclude(estat=Cita.ANULLADA)
                          .select_related("habitatge").order_by("data_hora"))
        for ct in cites_avui:
            ct.habitatge.es_pot_veure = pot_veure_familia(u, ct.habitatge)
        ctx["cites_avui"] = cites_avui
        ctx["url_calendari"] = reverse("serveis_calendari" if pot["families"] and not pot["tenda"] else "calendari")
        r = c.recompte(cites_avui)
        xifres.append(("Famílies citades avui", r["total"],
                       f"{r['ateses']} ateses · {r['programades']} pendents" if r["total"] else
                       ("Avui no és dia d'atenció" if not c.es_dia_atencio(config, avui) else ""),
                       ctx["url_calendari"]))

    if pot["families"]:
        actives = list(Habitatge.objects.filter(actiu=True))
        revisions = Habitatge.amb_cites(Habitatge.per_revisar())
        ctx["revisions"] = revisions[:6]
        ctx["n_revisions"] = len(revisions)
        xifres.append(("Famílies actives", len(actives), f"{sum(h.persones_total for h in actives)} persones",
                       reverse("habitatges")))
        if revisions:
            n = len(revisions)
            avisos.append(("avis", f"{n} famíli{'a activa no té' if n == 1 else 'es actives no tenen'} cap cita "
                                   "programada: cal revisar-ne l'expedient.",
                           reverse("serveis_cites_families"), "Revisar"))

    if pot["estoc"]:
        actius = Producte.objects.filter(actiu=True).select_related("categoria")
        recomptar = list(actius.filter(recomptar=True).order_by("estoc", "codi"))
        esgotats = actius.filter(estoc__lte=0).count()
        baixos = actius.filter(estoc__gt=0, estoc__lte=F("estoc_minim")).count()
        ctx["recomptar"] = recomptar[:8]
        ctx["n_recomptar"] = len(recomptar)
        ctx["sacaben"] = list(actius.filter(estoc__lte=F("estoc_minim"), recomptar=False)
                              .order_by("estoc", "codi")[:8])
        xifres.append(("Productes sota el mínim", esgotats + baixos, f"{esgotats} esgotats" if esgotats else "",
                       reverse("estoc")))
        if recomptar:
            n = len(recomptar)
            avisos.append(("avis", f"{n} producte{'s' if n > 1 else ''} amb l'estoc en negatiu: "
                                   f"cal recomptar-{'los' if n > 1 else 'lo'}.", reverse("estoc") + "#recomptar", "Estoc"))

    if pot["informes"]:
        mes = LiniaLliurament.objects.filter(lliurament__estat=Lliurament.FINALITZAT,
                                             lliurament__data_finalitzacio__date__gte=inici_mes)
        n_mes = Lliurament.objects.filter(estat=Lliurament.FINALITZAT, data_finalitzacio__date__gte=inici_mes).count()
        unitats = mes.aggregate(t=Sum("quantitat"))["t"] or 0
        xifres.append(("Lliuraments aquest mes", n_mes, f"{unitats} unitat{'' if unitats == 1 else 's'}" if unitats else "",
                       reverse("informes")))

    avisos += [(to, text, reverse(url), boto) for to, text, url, boto in avisos_administracio(u)]
    ctx.update({"xifres": xifres, "avisos": avisos})
    return render(request, "rebost/inici.html", ctx)


def pot_veure_familia(user, hab):
    """Qui atén a la tenda només veu les famílies actives (les que pot atendre); qui pot veure els expedients, totes."""
    return user.has_perm("rebost.view_habitatge") or (hab.actiu and user.has_perm(PERMIS_TENDA))


@login_required
def familia_resum(request, habitatge_id):
    """Resum d'una família per a la finestra d'Inici. Cadascú hi veu el que li permeten els seus permisos: a la tenda,
    el mateix que a la capçalera de la cistella; les cites, els lliuraments i les dades de contacte, qui en té permís.
    No obre cap cistella: això només passa en anar-hi."""
    u = request.user
    hab = get_object_or_404(Habitatge, pk=habitatge_id)
    if not pot_veure_familia(u, hab):
        return HttpResponse("No teniu permís per veure aquesta família.", status=403,
                            content_type="text/plain; charset=utf-8")
    inici_p, final_p = hab.periode_actual()
    gastats = hab.punts_gastats()
    fets = hab.lliuraments.filter(estat=Lliurament.FINALITZAT).order_by("-data_finalitzacio")
    ctx = {
        "h": hab, "gastats": gastats, "disponibles": (hab.punts_periode or 0) - gastats,
        "percent": min(100, round(gastats * 100 / hab.punts_periode)) if hab.punts_periode else 0,
        "periode": (inici_p, final_p - datetime.timedelta(days=1)),
        "visites": fets.count(), "darrera": fets.values_list("data_finalitzacio", flat=True).first(),
        "pot_cistella": hab.actiu and u.has_perm(PERMIS_TENDA),
    }
    if ctx["pot_cistella"]:
        ctx["en_curs"] = (LiniaLliurament.objects
                          .filter(lliurament__habitatge=hab, lliurament__estat=Lliurament.OBERT)
                          .aggregate(t=Sum("quantitat"))["t"] or 0)
    if u.has_perm("rebost.view_cita"):
        ctx["cites"] = hab.cites_properes()[:3]
    if u.has_perm("rebost.view_lliurament"):
        ctx["lliuraments"] = fets.annotate(unitats=Sum("linies__quantitat"),
                                           punts=Sum(F("linies__quantitat") * F("linies__punts_unitat")))[:3]
    return render(request, "rebost/_resum_familia.html", ctx)


# ---------------------------------------------------------------------------
# Tenda: lliurament acompanyat amb la tauleta
# ---------------------------------------------------------------------------

def estat_cistella(lliu):
    hab = lliu.habitatge
    linies = list(lliu.linies.select_related("producte__categoria")
                  .order_by("producte__categoria__ordre", "producte__codi"))
    punts_cistella = sum(l.punts for l in linies)
    disponibles = hab.punts_disponibles()
    return {
        "linies": [{
            "producte": l.producte_id,
            "codi": l.producte.codi,
            "categoria": l.producte.categoria.codi,
            "nom": l.producte.nom,
            "unitat": l.producte.unitat,
            "quantitat": l.quantitat,
            "punts": num(l.punts),
        } for l in linies],
        "punts_cistella": num(punts_cistella),
        "punts_disponibles": num(disponibles),
        "punts_restants": num(disponibles - punts_cistella),
        "unitats": sum(l.quantitat for l in linies),
    }


def dades_productes(hab, config=None, amagats=None):
    """Llista de productes amb el que pot endur-se aquest habitatge (per a la tauleta)."""
    config = config or Configuracio.actual()
    productes = Producte.objects.filter(actiu=True).select_related("categoria")
    # Unitats ja agafades en el període per a tots els productes d'una sola consulta
    agafades = dict(
        LiniaLliurament.objects.filter(lliurament__in=hab.lliuraments_periode())
        .values_list("producte").annotate(t=Sum("quantitat"))
    )
    # Productes habituals: en quants lliuraments dels últims 6 mesos els ha agafat
    habituals = dict(
        LiniaLliurament.objects.filter(
            lliurament__habitatge=hab, lliurament__estat=Lliurament.FINALITZAT,
            lliurament__data_finalitzacio__gte=timezone.now() - datetime.timedelta(days=182))
        .values_list("producte").annotate(n=Count("lliurament", distinct=True))
    )
    llista = []
    for p in productes:
        maxim = p.maxim_per(hab, config)
        if maxim == 0 and config.amagar_no_disponibles:
            if amagats is not None:
                amagats.extend([p.codi, p.codi_lectura])
            continue
        llista.append({
            "id": p.pk,
            "codi": p.codi,
            "barres": p.codi_lectura,
            "categoria": p.categoria.codi,
            "nom": p.nom,
            "unitat": p.unitat,
            "punts": num(p.punts),
            "estoc": p.estoc,
            "maxim": maxim,
            "agafades": agafades.get(p.pk, 0),
            "avisos": p.avisos_per(hab),
            "habitual": habituals.get(p.pk, 0) if config.mostrar_habituals else 0,
        })
    return llista


@cal_permis(PERMIS_TENDA)
def botiga(request, habitatge_id):
    hab = get_object_or_404(Habitatge, pk=habitatge_id)
    if not hab.actiu:
        messages.error(request, f"L'habitatge {hab.codi} no està actiu.")
        return redirect("inici")
    # Si ja hi ha un lliurament obert (p. ex. des d'una altra tauleta), es reprèn.
    lliu = hab.lliuraments.filter(estat=Lliurament.OBERT).first()
    if not lliu:
        lliu = Lliurament.objects.create(habitatge=hab, voluntari=request.user)
    inici_p, final_p = hab.periode_actual()
    categories = Categoria.objects.all()
    config = Configuracio.actual()
    amagats = []
    productes = dades_productes(hab, config, amagats)
    return render(request, "rebost/botiga.html", {
        "hab": hab,
        "lliu": lliu,
        "categories": categories,
        "periode": (inici_p, final_p - datetime.timedelta(days=1)),
        "dades": {
            "lliurament": lliu.pk,
            "productes": productes,
            "amagats": amagats,
            "avis_poc_estoc": config.avis_poc_estoc,
            "bloquejar_no_aptes": config.bloquejar_no_aptes,
            "limitar_estoc": config.limitar_estoc,
            "limitar_maxim": config.limitar_maxim,
            "categories": [{"codi": c.codi, "nom": c.nom, "color": c.color} for c in categories],
            "cistella": estat_cistella(lliu),
            "url_inici": reverse("inici"),
        },
        "visites": hab.lliuraments.filter(estat=Lliurament.FINALITZAT).count(),
        "darrera": hab.lliuraments.filter(estat=Lliurament.FINALITZAT)
                      .order_by("-data_finalitzacio").values_list("data_finalitzacio", flat=True).first(),
    })


def _lliurament_obert(request, lliurament_id):
    lliu = get_object_or_404(Lliurament.objects.select_related("habitatge"), pk=lliurament_id)
    if lliu.estat != Lliurament.OBERT:
        raise ErrorLliurament("Aquest lliurament ja està tancat. Torneu a obrir l'expedient.")
    return lliu


@require_POST
@cal_permis(PERMIS_TENDA)
def api_quantitat(request, lliurament_id):
    """Fixa la quantitat d'un producte o en suma (camp `suma`). Retorna l'estat de la cistella."""
    try:
        dades = json.loads(request.body or "{}")
        lliu = _lliurament_obert(request, lliurament_id)
        if "codi" in dades:
            producte = cerca_producte(dades["codi"])
            if not producte:
                raise ErrorLliurament(f"No s'ha trobat cap producte amb el codi «{dades['codi']}».")
        else:
            producte = get_object_or_404(Producte, pk=dades.get("producte"))
        actual = lliu.linies.filter(producte=producte).first()
        actual_q = actual.quantitat if actual else 0
        if "suma" in dades:
            nova = actual_q + int(dades["suma"])
        else:
            nova = int(dades.get("quantitat", 0))
        avisos = lliu.posar_quantitat(producte, max(0, nova))
        return JsonResponse({"ok": True, "producte": producte.pk, "avisos": avisos,
                             "cistella": estat_cistella(lliu)})
    except ErrorLliurament as e:
        resposta = {"ok": False, "error": str(e)}
        try:
            resposta["cistella"] = estat_cistella(Lliurament.objects.get(pk=lliurament_id))
        except Lliurament.DoesNotExist:
            pass
        return JsonResponse(resposta, status=400)
    except (ValueError, TypeError):
        return JsonResponse({"ok": False, "error": "Quantitat no vàlida."}, status=400)


@require_POST
@cal_permis(PERMIS_TENDA)
def botiga_finalitzar(request, lliurament_id):
    lliu = get_object_or_404(Lliurament, pk=lliurament_id)
    try:
        lliu.finalitzar(usuari=request.user)
    except ErrorLliurament as e:
        messages.error(request, str(e))
        return redirect("botiga", habitatge_id=lliu.habitatge_id)
    Cita.marcar_atesa(lliu)
    Activitat.registra(request.user, Activitat.LLIURAMENT,
                       f"Ha finalitzat el lliurament {lliu.pk} de l'habitatge {lliu.habitatge.codi if lliu.habitatge else '—'}",
                       reverse("lliurament_detall", args=[lliu.pk]))
    return redirect(reverse("lliurament_detall", args=[lliu.pk]) + "?nou=1")


@require_POST
@cal_permis(PERMIS_TENDA)
def botiga_anullar(request, lliurament_id):
    lliu = get_object_or_404(Lliurament, pk=lliurament_id, estat=Lliurament.OBERT)
    lliu.anullar(usuari=request.user)
    messages.info(request, "S'ha descartat la cistella.")
    return redirect("inici")


# ---------------------------------------------------------------------------
# Entrada d'estoc i inventari
# ---------------------------------------------------------------------------

@cal_permis(PERMIS_ESTOC)
def entrada_estoc(request):
    producte = None
    codi = request.GET.get("codi", "").strip()
    categoria = None
    if codi:
        producte = cerca_producte(codi)
        if not producte:
            categoria = Categoria.objects.filter(codi__iexact=codi).first()
            if not categoria:
                messages.error(request, f"No s'ha trobat cap producte ni categoria amb el codi «{codi}».")
    if request.GET.get("producte"):
        producte = get_object_or_404(Producte, pk=request.GET["producte"])

    # Els formularis d'aquesta pantalla s'envien a vistes_gestio.moviment_rapid.
    darrers = (MovimentEstoc.objects.filter(tipus__in=[MovimentEstoc.ENTRADA, MovimentEstoc.AJUST])
               .select_related("producte", "usuari")[:15])
    return render(request, "rebost/entrada.html", {
        "producte": producte,
        "categoria": categoria,
        "categories": Categoria.objects.prefetch_related("productes"),
        "origens": opcions_origen(),
        "darrer_origen": request.session.get("darrer_origen", ""),
        "darrers": darrers,
        "productes": Producte.objects.filter(actiu=True).select_related("categoria"),
    })


# ---------------------------------------------------------------------------
# Etiquetes de producte (per imprimir)
# ---------------------------------------------------------------------------

# Parts de l'etiqueta que es poden amagar (les opcions es desen al navegador)
ETIQUETA_MOSTRAR = [
    ("cat", "Nom de la categoria"),
    ("unitat", "Mida o unitat"),
    ("punts", "Punts"),
    ("franja", "Franja amb el color de la categoria"),
    ("tall", "Línies per retallar"),
]

# Textos de l'etiqueta amb mida pròpia (el codi té el seu control a la plantilla)
ETIQUETA_TEXTOS = [
    ("midaCat", "Categoria"),
    ("midaNom", "Nom del producte"),
    ("midaUnitat", "Unitat"),
]
ETIQUETA_MIDES = [("petita", "Petita"), ("normal", "Normal"), ("gran", "Gran"), ("molt-gran", "Molt gran")]


@cal_permis("rebost.imprimir_etiquetes")
def etiquetes_productes(request):
    # Ordenats per categoria perquè el desplegable de productes els pugui agrupar
    qs = Producte.objects.filter(actiu=True).select_related("categoria") \
        .order_by("categoria__ordre", "categoria__codi", "codi")
    cat = request.GET.get("categoria")
    if cat:
        qs = qs.filter(categoria__codi=cat)
    return render(request, "rebost/etiquetes_productes.html", {
        "productes": qs, "categories": Categoria.objects.all(), "cat": cat,
        "mostrar": ETIQUETA_MOSTRAR, "textos": ETIQUETA_TEXTOS, "mides": ETIQUETA_MIDES,
    })


# ---------------------------------------------------------------------------
# Exportacions CSV (per a l'Ajuntament / Serveis Socials)
# ---------------------------------------------------------------------------

def _csv(nom):
    resposta = HttpResponse(content_type="text/csv; charset=utf-8")
    resposta["Content-Disposition"] = f'attachment; filename="{nom}"'
    resposta.write("﻿")  # BOM perquè l'Excel reconegui els accents
    return resposta, csv.writer(resposta, delimiter=";")


@cal_permis("rebost.exportar_dades")
def exportar_habitatges(request):
    resposta, w = _csv(f"habitatges_{timezone.localdate():%Y%m%d}.csv")
    w.writerow(["codi", "nom_principal", "nom_suplent", "telefon", "adults", "seniors", "nens", "infants",
                "halal", "celiac", "lactosa", "alergies", "punts_periode", "periodicitat_mesos",
                "data_inici_periode", "cites_fins_al", "cal_revisio", "actiu", "punts_gastats_periode",
                "punts_disponibles", "comentaris"])
    for h in Habitatge.amb_cites(Habitatge.objects.all()):
        w.writerow([h.codi, h.nom_principal, h.nom_suplent, h.telefon, h.adults, h.seniors, h.nens, h.infants,
                    int(h.halal), int(h.celiac), int(h.lactosa), h.alergies, h.punts_periode,
                    h.periodicitat_mesos, h.data_inici_periode.isoformat(),
                    h.fi_cites.isoformat() if h.fi_cites else "", int(h.cal_revisio), int(h.actiu),
                    num(h.punts_gastats()), num(h.punts_disponibles()), h.comentaris])
    return resposta


@cal_permis("rebost.exportar_dades")
def exportar_habitatges_xlsx(request):
    """Llistat de famílies en Excel, amb les mateixes dades i noms de camp que la fitxa de l'habitatge."""
    periodicitats = dict(Habitatge.PERIODICITATS)
    columnes = [
        ("Codi", 8, "text"), ("Nom principal", 34, "text"), ("Nom suplent", 28, "text"), ("Telèfon", 24, "text"),
        ("Actiu", 7, "sino"),
        ("Adults (13-65)", 9, "enter"), ("Sèniors (més de 65)", 9, "enter"), ("Nens (4-12)", 9, "enter"), ("Infants (0-3)", 9, "enter"),
        ("Total persones", 9, "enter"),
        ("Halal", 7, "sino"), ("Celíac", 7, "sino"), ("Lactosa", 8, "sino"), ("Al·lèrgies", 20, "text"),
        ("Punts per període", 10, "enter"), ("Periodicitat", 12, "text"), ("Inici del primer període", 12, "data"),
        ("Cites fins al", 12, "data"), ("Cal revisar", 8, "sino"), ("Punts gastats (període actual)", 12, "num"),
        ("Punts disponibles", 11, "num"), ("Comentaris", 45, "llarg"),
    ]
    files = [[h.codi, h.nom_principal, h.nom_suplent, h.telefon, h.actiu,
              h.adults, h.seniors, h.nens, h.infants, h.persones_total,
              h.halal, h.celiac, h.lactosa, h.alergies,
              h.punts_periode, periodicitats.get(h.periodicitat_mesos, h.periodicitat_mesos),
              h.data_inici_periode, h.fi_cites, h.cal_revisio, h.punts_gastats(), h.punts_disponibles(), h.comentaris]
             for h in Habitatge.amb_cites(Habitatge.objects.order_by("codi"))]
    color = Configuracio.actual().color_principal or "#2f6b45"
    contingut = escriure_xlsx("Famílies", columnes, files, color=color)
    resposta = HttpResponse(
        contingut, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resposta["Content-Disposition"] = f'attachment; filename="families_{timezone.localdate():%Y%m%d}.xlsx"'
    Activitat.registra(request.user, Activitat.FAMILIA, f"Ha exportat {len(files)} famílies a Excel")
    return resposta


@cal_permis(PERMIS_INFORMES)
def exportar_lliuraments(request):
    resposta, w = _csv(f"lliuraments_{timezone.localdate():%Y%m%d}.csv")
    w.writerow(["lliurament", "data", "habitatge", "producte", "nom", "unitat", "quantitat",
                "punts_unitat", "punts"])
    qs = (Lliurament.objects.filter(estat=Lliurament.FINALITZAT)
          .select_related("habitatge").prefetch_related("linies__producte"))
    for l in qs:
        for li in l.linies.all():
            w.writerow([l.pk, timezone.localtime(l.data_finalitzacio).strftime("%Y-%m-%d %H:%M"),
                        l.habitatge.codi if l.habitatge else "(esborrat)", li.producte.codi, li.producte.nom,
                        li.producte.unitat, li.quantitat, num(li.punts_unitat), num(li.punts)])
    return resposta


@cal_permis("rebost.view_producte")
def exportar_estoc(request):
    resposta, w = _csv(f"estoc_{timezone.localdate():%Y%m%d}.csv")
    w.writerow(["codi", "categoria", "producte", "unitat", "punts", "max_habitatge_petit",
                "max_habitatge_gran", "estoc", "estoc_minim"])
    for p in Producte.objects.select_related("categoria"):
        w.writerow([p.codi, p.categoria.codi, p.nom, p.unitat, num(p.punts),
                    p.max_petit if p.max_petit is not None else "",
                    p.max_gran if p.max_gran is not None else "",
                    p.estoc, p.estoc_minim])
    return resposta
