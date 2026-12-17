"""Tauler d'administració: un espai a part (com el «Dashboard» d'altres programes) amb el resum,
la configuració, les categories, els trams de punts, els usuaris, les còpies de seguretat,
el xifratge, el registre d'activitat i el manteniment.
"""

import datetime
import io

import re
import sys
from functools import wraps
from pathlib import Path

import django
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.core.management import call_command
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import __version__, actualitzacions, copia_xifrada, intercanvi, xifratge
from . import permisos
from .forms import CategoriaForm, UsuariForm, form_configuracio, seccions
from .models import (Activitat, Categoria, Cita, Configuracio, Habitatge, Lliurament, MovimentEstoc,
                     Producte, TramPunts)

P_CONFIG = "rebost.change_configuracio"
P_CATEGORIES = "rebost.change_categoria"
P_TRAMS = "rebost.change_trampunts"
P_ADMIN = "rebost.administrar"


def _algun(*perms):
    return lambda u: any(u.has_perm(p) for p in perms)


# El menú lateral del tauler: (grup, [(nom de la url, text, icona, qui la veu)])
MENU = [
    ("Tauler", [
        ("tauler", "Resum", "informes", _algun(P_CONFIG, P_CATEGORIES, P_ADMIN)),
    ]),
    ("Configuració", [
        ("tauler_general", "General", "config", _algun(P_CONFIG)),
        ("tauler_tenda", "Tenda i límits", "tenda", _algun(P_CONFIG)),
        ("tauler_families", "Famílies", "habitatges", _algun(P_CONFIG)),
        ("tauler_cataleg", "Catàleg i estoc", "estoc", _algun(P_CONFIG, P_CATEGORIES)),
    ]),
    ("Persones", [
        ("tauler_usuaris", "Usuaris", "usuaris", _algun(P_ADMIN)),
    ]),
    ("Sistema", [
        ("tauler_copies", "Còpies de seguretat", "copia", _algun(P_ADMIN)),
        ("tauler_xifratge", "Xifratge", "cadenat", _algun(P_CONFIG, P_ADMIN)),
        ("tauler_activitat", "Activitat", "lliuraments", _algun(P_ADMIN)),
        ("tauler_manteniment", "Manteniment", "admin", _algun(P_ADMIN)),
        ("tauler_intercanvi", "Importar i exportar", "intercanvi", _algun(P_ADMIN)),
        ("tauler_actualitzacions", "Actualitzacions", "descarregar", _algun(P_ADMIN)),
    ]),
]
PERMIS_PAGINA = {nom: prova for _, items in MENU for nom, _, _, prova in items}


def pot_entrar_tauler(user):
    return user.is_authenticated and PERMIS_PAGINA["tauler"](user)


def menu_per(user):
    return [(grup, [(nom, text, icona) for nom, text, icona, prova in items if prova(user)])
            for grup, items in MENU if any(prova(user) for *_, prova in items)]


def pagina_tauler(nom):
    """Exigeix sessió i el permís de la pàgina del tauler `nom`."""
    def decorador(vista):
        @wraps(vista)
        @login_required
        def embolcall(request, *args, **kwargs):
            if not PERMIS_PAGINA[nom](request.user):
                messages.error(request, "No teniu permís per accedir a aquesta part del tauler.")
                return redirect("tauler" if pot_entrar_tauler(request.user) else "inici")
            return vista(request, *args, **kwargs)
        return embolcall
    return decorador


def render_tauler(request, plantilla, actiu, context):
    context.update({"menu_tauler": menu_per(request.user), "actiu_tauler": actiu})
    return render(request, plantilla, context)


# ---------------------------------------------------------------------------
# Resum
# ---------------------------------------------------------------------------

def _copies():
    carpeta = Path(settings.COPIES_DIR)
    if not carpeta.exists():
        return []
    files = []
    for f in sorted(carpeta.glob("rebost_*.sqlite3"), reverse=True):
        st = f.stat()
        files.append({"nom": f.name, "mida": st.st_size,
                      "data": datetime.datetime.fromtimestamp(st.st_mtime, tz=datetime.timezone.utc)})
    return files


def _usuaris_amb_contrasenya_de_prova():
    """Usuaris de prova (dades_demo) que encara tenen la contrasenya del README. Es desa 10 minuts."""
    resultat = cache.get("tauler_usuaris_prova")
    if resultat is None:
        from .management.commands.dades_demo import CONTRASENYA_PROVA
        resultat = [u.username for u in User.objects.filter(
            is_active=True, username__in=["admin", "serveis", "gestio", "voluntari"])
            if u.check_password(CONTRASENYA_PROVA)]
        cache.set("tauler_usuaris_prova", resultat, 600)
    return resultat


def avisos_administracio(u, copies=None):
    """Avisos per a qui administra: còpies de seguretat, versió nova i usuaris de prova.
    [(to, text, nom d'url, botó)]. També surten a la pantalla d'inici."""
    if not u.has_perm(P_ADMIN):
        return []
    copies = _copies() if copies is None else copies
    avisos = []
    if not copies:
        avisos.append(("perill", "Encara no s'ha fet cap còpia de seguretat.", "tauler_copies", "Fer-ne una"))
    elif timezone.now() - copies[0]["data"] > datetime.timedelta(days=7):
        dies = (timezone.now() - copies[0]["data"]).days
        avisos.append(("avis", f"La darrera còpia de seguretat és de fa {dies} dies.", "tauler_copies", "Fer-ne una"))
    prova = _usuaris_amb_contrasenya_de_prova()
    nova = actualitzacions.versio_nova_disponible()
    if nova:
        avisos.append(("avis", f"Hi ha una versió nova del programa: la {nova} (ara teniu la {__version__}).",
                       "tauler_actualitzacions", "Veure-la"))
    if prova:
        avisos.append(("perill", f"Els usuaris de prova ({', '.join(prova)}) encara tenen la contrasenya del README. "
                                 "Canvieu-la o desactiveu-los.", "tauler_usuaris", "Usuaris"))
    return avisos


@pagina_tauler("tauler")
def tauler(request):
    u = request.user
    avui = timezone.localdate()
    config = Configuracio.actual()
    inici_mes = avui.replace(day=1)

    lliuraments_mes = Lliurament.objects.filter(estat=Lliurament.FINALITZAT, data_finalitzacio__date__gte=inici_mes)
    oberts_vells = Lliurament.objects.filter(estat=Lliurament.OBERT, data_inici__date__lt=avui).count()
    actius = Producte.objects.filter(actiu=True)
    esgotats = actius.filter(estoc__lte=0).count()
    baixos = actius.filter(estoc__gt=0, estoc__lte=F("estoc_minim")).count()
    habitatges = Habitatge.objects.filter(actiu=True)
    revisions = habitatges.filter(data_revisio__isnull=False,
                                  data_revisio__lte=avui + datetime.timedelta(days=config.dies_avis_revisio)).count()

    copies = _copies()
    avisos = avisos_administracio(u, copies)
    try:
        xifratge.empremta_clau()
    except xifratge.ErrorClau as e:
        avisos.append(("perill", f"Problema amb la clau de xifratge: {e}", "tauler_xifratge", "Xifratge"))
    if oberts_vells:
        avisos.append(("avis", f"Hi ha {oberts_vells} cistelles obertes de dies anteriors.", "lliuraments", "Veure-les"))
    if esgotats:
        avisos.append(("avis", f"{esgotats} productes actius estan esgotats.", "estoc", "Estoc"))

    darrera = copies[0] if copies else None
    return render_tauler(request, "rebost/tauler/resum.html", "tauler", {
        "xifres": [
            ("Famílies actives", habitatges.count(), f"{revisions} a revisar aviat" if revisions else "", "habitatges"),
            ("Lliuraments aquest mes", lliuraments_mes.count(),
             f"{lliuraments_mes.values('habitatge').distinct().count()} habitatges", "lliuraments"),
            ("Productes sota el mínim", baixos + esgotats, f"{esgotats} esgotats" if esgotats else "", "estoc"),
            ("Usuaris actius", User.objects.filter(is_active=True).count(), "",
             "tauler_usuaris" if u.has_perm(P_ADMIN) else None),
        ],
        "avisos": avisos,
        "darrera_copia": darrera,
        "activitat": Activitat.objects.select_related("usuari")[:10] if u.has_perm(P_ADMIN) else None,
        "pot_admin": u.has_perm(P_ADMIN),
    })


# ---------------------------------------------------------------------------
# Configuració (General, Tenda, Famílies, Catàleg)
# ---------------------------------------------------------------------------

TITOLS = {"general": "General", "tenda": "Tenda i límits", "families": "Famílies",
          "cataleg": "Catàleg i estoc"}


def _pagina_config(request, pagina, extra=None):
    u = request.user
    config = Configuracio.actual()
    pot_config = u.has_perm(P_CONFIG)
    form = form_configuracio(pagina, instance=config) if pot_config else None

    if request.method == "POST":
        quin = request.POST.get("seccio")
        if quin == "config" and pot_config:
            form = form_configuracio(pagina, request.POST, instance=config)
            if form.is_valid():
                canvis = [form.fields[c].label for c in form.changed_data]
                form.save()
                if canvis:
                    Activitat.registra(u, Activitat.CONFIGURACIO,
                                       f"Ha canviat la configuració ({TITOLS[pagina]}): {', '.join(canvis)}",
                                       reverse(f"tauler_{pagina}"))
                messages.success(request, "S'ha desat la configuració.")
                return redirect(f"tauler_{pagina}")

    context = {"titol": TITOLS[pagina], "pagina": pagina, "form": form,
               "seccions": seccions(form) if form else []}
    context.update(extra or {})
    return render_tauler(request, "rebost/tauler/configuracio.html", f"tauler_{pagina}", context)


def _comprova_trams(formset):
    files = []
    for f in formset.forms:
        if not f.has_changed() and not f.instance.pk:
            continue
        if f.cleaned_data.get("DELETE"):
            continue
        mn, mx = f.cleaned_data.get("persones_min"), f.cleaned_data.get("persones_max")
        if mn is None or mx is None or f.cleaned_data.get("punts") is None:
            return "Completeu totes les columnes de cada tram (o marqueu-lo per esborrar)."
        if mn > mx:
            return f"El tram {mn}–{mx} té el mínim més gran que el màxim."
        files.append((mn, mx))
    files.sort()
    for (a1, b1), (a2, b2) in zip(files, files[1:]):
        if a2 <= b1:
            return f"Els trams {a1}–{b1} i {a2}–{b2} es solapen."
    return None


@pagina_tauler("tauler_general")
def tauler_general(request):
    return _pagina_config(request, "general")


@pagina_tauler("tauler_tenda")
def tauler_tenda(request):
    return _pagina_config(request, "tenda")


@pagina_tauler("tauler_families")
def tauler_families(request):
    return _pagina_config(request, "families")


@pagina_tauler("tauler_cataleg")
def tauler_cataleg(request):
    categories = None
    if request.user.has_perm(P_CATEGORIES):
        categories = Categoria.objects.annotate(n=Count("productes")).order_by("ordre", "codi")
    return _pagina_config(request, "cataleg", {"categories": categories})


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------

@pagina_tauler("tauler_cataleg")
def categoria_editar(request, categoria_id=None):
    if not request.user.has_perm(P_CATEGORIES):
        messages.error(request, "No teniu permís per editar categories.")
        return redirect("tauler_cataleg")
    nova = categoria_id is None
    if nova and not request.user.has_perm("rebost.add_categoria"):
        messages.error(request, "No teniu permís per crear categories.")
        return redirect("tauler_cataleg")
    cat = Categoria() if nova else get_object_or_404(Categoria, pk=categoria_id)
    if nova:
        ultim = Categoria.objects.order_by("-ordre").values_list("ordre", flat=True).first() or 0
        cat.ordre = ultim + 10
    form = CategoriaForm(request.POST or None, instance=cat)
    if request.method == "POST" and form.is_valid():
        antic = Categoria.objects.filter(pk=cat.pk).values_list("codi", flat=True).first() if not nova else None
        cat = form.save()
        Activitat.registra(request.user, Activitat.CATALEG,
                           f"Ha {'creat' if nova else 'editat'} la categoria {cat.codi} · {cat.nom}",
                           reverse("categoria_editar", args=[cat.pk]))
        msg = f"S'ha {'creat' if nova else 'desat'} la categoria {cat.codi} · {cat.nom}."
        if antic and antic != cat.codi:
            msg += (f" Recordeu que els codis dels productes (p. ex. {antic}01) no canvien sols "
                    f"i que cal tornar a imprimir l'etiqueta de prestatgeria.")
        messages.success(request, msg)
        return redirect("tauler_cataleg")
    return render_tauler(request, "rebost/categoria_editar.html", "tauler_cataleg", {
        "form": form, "seccions": seccions(form), "cat": cat, "nova": nova,
        "altres": Categoria.objects.exclude(pk=cat.pk) if cat.pk else [],
        "num_productes": cat.productes.count() if cat.pk else 0,
    })


@require_POST
@pagina_tauler("tauler_cataleg")
def categoria_esborrar(request, categoria_id):
    if not request.user.has_perm("rebost.delete_categoria"):
        messages.error(request, "No teniu permís per esborrar categories.")
        return redirect("tauler_cataleg")
    cat = get_object_or_404(Categoria, pk=categoria_id)
    n = cat.productes.count()
    with transaction.atomic():
        desti = None
        if n:
            desti = Categoria.objects.exclude(pk=cat.pk).filter(pk=request.POST.get("moure_a") or 0).first()
            if not desti:
                messages.error(request, f"La categoria {cat.codi} té {n} productes: trieu a quina categoria "
                                        "s'han de passar abans d'esborrar-la.")
                return redirect("categoria_editar", categoria_id=cat.pk)
            Producte.objects.filter(categoria=cat).update(categoria=desti)
        nom = f"{cat.codi} · {cat.nom}"
        cat.delete()
    Activitat.registra(request.user, Activitat.CATALEG, f"Ha esborrat la categoria {nom}" +
                       (f" (els {n} productes han passat a {desti.codi})" if n else ""))
    messages.success(request, f"S'ha esborrat la categoria {nom}." +
                     (f" Els seus {n} productes ara són a {desti.codi} · {desti.nom}." if n else ""))
    return redirect("tauler_cataleg")


# ---------------------------------------------------------------------------
# Usuaris
# ---------------------------------------------------------------------------

@pagina_tauler("tauler_usuaris")
def tauler_usuaris(request):
    usuaris = User.objects.prefetch_related("groups").order_by("-is_active", "username")
    return render_tauler(request, "rebost/tauler/usuaris.html", "tauler_usuaris", {
        "usuaris": [(u, permisos.text_rol(u), len(permisos.interruptors_de(u))) for u in usuaris],
        "rols": permisos.ROLS, "total_permisos": len(permisos.INTERRUPTORS),
    })


@pagina_tauler("tauler_usuaris")
def tauler_usuari(request, usuari_id=None):
    nou = usuari_id is None
    usuari = User() if nou else get_object_or_404(User, pk=usuari_id)
    if usuari.is_superuser and not request.user.is_superuser:
        messages.error(request, "Només un administrador pot editar un altre administrador.")
        return redirect("tauler_usuaris")
    form = UsuariForm(request.POST or None, instance=usuari, editor=request.user)
    if request.method == "POST" and form.is_valid():
        canvi_contrasenya = bool(form.cleaned_data.get("contrasenya1"))
        usuari = form.save()
        if usuari.pk == request.user.pk and canvi_contrasenya:
            update_session_auth_hash(request, usuari)
        cache.delete("tauler_usuaris_prova")
        detall = [f"rol: {permisos.text_rol(usuari)}",
                  f"{len(permisos.interruptors_de(usuari))} permisos"] + \
                 (["contrasenya canviada"] if canvi_contrasenya and not nou else []) + \
                 ([] if usuari.is_active else ["desactivat"])
        Activitat.registra(request.user, Activitat.USUARI,
                           f"Ha {'creat' if nou else 'editat'} l'usuari {usuari.username} ({'; '.join(detall)})",
                           reverse("tauler_usuari", args=[usuari.pk]))
        messages.success(request, f"S'ha {'creat' if nou else 'desat'} l'usuari {usuari.username}.")
        return redirect("tauler_usuaris")
    return render_tauler(request, "rebost/tauler/usuari.html", "tauler_usuaris", {
        "form": form, "seccions": seccions(form), "usuari": usuari, "nou": nou,
        "arees": form.arees(), "rols": permisos.ROLS,
        "plantilles": {clau: r[3] for clau, r in permisos.ROLS.items()},
        "n_lliuraments": Lliurament.objects.filter(voluntari=usuari).count() if not nou else 0,
    })


@require_POST
@pagina_tauler("tauler_usuaris")
def tauler_usuari_esborrar(request, usuari_id):
    usuari = get_object_or_404(User, pk=usuari_id)
    if usuari.pk == request.user.pk:
        messages.error(request, "No us podeu esborrar a vosaltres mateixos.")
    elif usuari.is_superuser and not request.user.is_superuser:
        messages.error(request, "Només un administrador pot esborrar un altre administrador.")
    else:
        nom = usuari.username
        usuari.delete()
        cache.delete("tauler_usuaris_prova")
        Activitat.registra(request.user, Activitat.USUARI, f"Ha esborrat l'usuari {nom}")
        messages.success(request, f"S'ha esborrat l'usuari {nom}. Els seus lliuraments i moviments es conserven "
                                  "sense nom d'usuari.")
        return redirect("tauler_usuaris")
    return redirect("tauler_usuari", usuari_id=usuari.pk)


# ---------------------------------------------------------------------------
# Còpies de seguretat
# ---------------------------------------------------------------------------

NOM_COPIA = re.compile(r"rebost_\d{8}_\d{6}\.sqlite3")


def _fitxer_copia(nom):
    if not NOM_COPIA.fullmatch(nom):
        raise Http404
    fitxer = Path(settings.COPIES_DIR) / nom
    if not fitxer.is_file():
        raise Http404
    return fitxer


@pagina_tauler("tauler_copies")
def tauler_copies(request):
    if request.method == "POST" and request.POST.get("accio") == "fer":
        sortida = io.StringIO()
        try:
            call_command("copia_seguretat", stdout=sortida)
        except Exception as e:  # noqa: BLE001 - es mostra l'error a la pantalla
            messages.error(request, f"No s'ha pogut fer la còpia: {e}")
        else:
            nom = _copies()[0]["nom"]
            Activitat.registra(request.user, Activitat.SISTEMA, f"Ha fet una còpia de seguretat ({nom})")
            messages.success(request, f"Còpia feta: {nom}.")
        return redirect("tauler_copies")
    copies = _copies()
    return render_tauler(request, "rebost/tauler/copies.html", "tauler_copies", {
        "copies": copies, "carpeta": settings.COPIES_DIR, "total": sum(c["mida"] for c in copies),
        "origen_clau": xifratge.origen_clau(),
    })


@pagina_tauler("tauler_copies")
def tauler_copia_descarregar(request, nom):
    fitxer = _fitxer_copia(nom)
    Activitat.registra(request.user, Activitat.SISTEMA, f"Ha descarregat la còpia {nom}")
    return FileResponse(open(fitxer, "rb"), as_attachment=True, filename=nom)


@require_POST
@pagina_tauler("tauler_copies")
def tauler_copia_esborrar(request, nom):
    fitxer = _fitxer_copia(nom)
    fitxer.unlink()
    Activitat.registra(request.user, Activitat.SISTEMA, f"Ha esborrat la còpia {nom}")
    messages.success(request, f"S'ha esborrat la còpia {nom}.")
    return redirect("tauler_copies")


# ---------------------------------------------------------------------------
# Xifratge
# ---------------------------------------------------------------------------

@pagina_tauler("tauler_xifratge")
def tauler_xifratge(request):
    try:
        empremta, error = xifratge.empremta_clau(), None
    except xifratge.ErrorClau as e:
        empremta, error = None, str(e)
    return render_tauler(request, "rebost/tauler/xifratge.html", "tauler_xifratge", {
        "empremta": empremta, "origen": xifratge.origen_clau(), "error": error,
        "habitatges": Habitatge.objects.count(), "pot_descarregar": request.user.has_perm(P_ADMIN),
    })


@require_POST
@pagina_tauler("tauler_copies")
def tauler_clau_descarregar(request):
    if not request.POST.get("entes"):
        messages.error(request, "Marqueu la casella per confirmar que guardareu la clau en un lloc segur.")
        return redirect("tauler_xifratge")
    try:
        clau = xifratge.text_clau()
    except xifratge.ErrorClau as e:
        messages.error(request, str(e))
        return redirect("tauler_xifratge")
    Activitat.registra(request.user, Activitat.SISTEMA, "Ha descarregat una còpia de la clau de xifratge")
    resposta = HttpResponse(clau + "\n", content_type="application/octet-stream")
    resposta["Content-Disposition"] = 'attachment; filename="clau_xifratge.key"'
    resposta["Cache-Control"] = "no-store"
    return resposta


# ---------------------------------------------------------------------------
# Activitat
# ---------------------------------------------------------------------------

@pagina_tauler("tauler_activitat")
def tauler_activitat(request):
    Activitat.neteja()
    qs = Activitat.objects.all()
    tipus = request.GET.get("tipus", "")
    qui = request.GET.get("usuari", "")
    if tipus:
        qs = qs.filter(tipus=tipus)
    if qui:
        qs = qs.filter(nom_usuari=qui)
    pagina = Paginator(qs, 50).get_page(request.GET.get("pagina"))
    return render_tauler(request, "rebost/tauler/activitat.html", "tauler_activitat", {
        "pagina": pagina, "tipus": Activitat.TIPUS, "tipus_actiu": tipus, "usuari_actiu": qui,
        "usuaris": Activitat.objects.exclude(nom_usuari="").order_by("nom_usuari")
        .values_list("nom_usuari", flat=True).distinct(),
        "dies": Activitat.DIES_CONSERVAR,
    })


# ---------------------------------------------------------------------------
# Manteniment
# ---------------------------------------------------------------------------

FRASE_BUIDAR = "ESBORRAR TOT"


@pagina_tauler("tauler_manteniment")
def tauler_manteniment(request):
    if request.method == "POST" and request.POST.get("accio") == "buidar":
        if not request.user.is_superuser:
            messages.error(request, "Només un administrador pot buidar les dades.")
        elif request.POST.get("confirmacio", "").strip().upper() != FRASE_BUIDAR:
            messages.error(request, f"Per confirmar-ho, escriviu exactament «{FRASE_BUIDAR}».")
        else:
            sortida = io.StringIO()
            call_command("copia_seguretat", stdout=sortida)
            copia = _copies()[0]["nom"]
            call_command("buidar_dades", confirmo=True, stdout=sortida)
            Activitat.registra(request.user, Activitat.SISTEMA,
                               f"Ha buidat totes les famílies, lliuraments i estoc (còpia prèvia: {copia})")
            messages.success(request, f"S'han buidat les dades. Abans s'ha fet la còpia {copia}.")
            return redirect("tauler_manteniment")

    bd = Path(settings.DATABASES["default"]["NAME"])
    return render_tauler(request, "rebost/tauler/manteniment.html", "tauler_manteniment", {
        "frase": FRASE_BUIDAR,
        "mida_bd": bd.stat().st_size if bd.exists() else 0, "cami_bd": bd, "dades_dir": settings.DADES_DIR,
        "comptes": [("Famílies", Habitatge.objects.count()), ("Lliuraments", Lliurament.objects.count()),
                    ("Moviments d'estoc", MovimentEstoc.objects.count()), ("Productes", Producte.objects.count()),
                    ("Categories", Categoria.objects.count()), ("Usuaris", User.objects.count()),
                    ("Línies d'activitat", Activitat.objects.count())],
        "versions": f"Espai Rebost {__version__} · Python {sys.version.split()[0]} · Django {django.get_version()}",
        "pot_buidar": request.user.is_superuser,
    })


# ---------------------------------------------------------------------------
# Actualitzacions
# ---------------------------------------------------------------------------

@pagina_tauler("tauler_actualitzacions")
def tauler_actualitzacions(request):
    accio = request.POST.get("accio") if request.method == "POST" else None
    try:
        if accio == "comprovar":
            info = actualitzacions.comprova_github()
            if info.get("error"):
                messages.error(request, info["error"])
            elif actualitzacions.darrera_comprovacio().get("es_nova"):
                messages.success(request, f"Hi ha una versió nova: la {info['versio']}.")
            else:
                messages.success(request, f"Ja teniu la versió més nova ({__version__}).")
            return redirect("tauler_actualitzacions")
        if accio == "github":
            actualitzacions.inicia_des_de_github(request.user)
            return redirect("tauler_actualitzacions")
        if accio == "fitxer":
            fitxers = request.FILES.getlist("fitxers")
            instal = next((f for f in fitxers if f.name.lower().endswith(".exe")), None)
            sig = next((f for f in fitxers if f.name.lower().endswith(".sig")), None)
            if not instal or not sig:
                messages.error(request, "Cal triar els DOS fitxers: l'instal·lador (.exe) i la seva signatura (.exe.sig).")
            else:
                actualitzacions.inicia_des_de_fitxers(instal, sig, request.user)
            return redirect("tauler_actualitzacions")
    except actualitzacions.ErrorActualitzacio as e:
        messages.error(request, str(e))
        return redirect("tauler_actualitzacions")

    return render_tauler(request, "rebost/tauler/actualitzacions.html", "tauler_actualitzacions", {
        "versio": __version__, "comprovacio": actualitzacions.darrera_comprovacio(),
        "feina": actualitzacions.estat_feina(), "pot_installar": actualitzacions.es_pot_installar(),
        "repo": settings.REPO_GITHUB,
    })


@pagina_tauler("tauler_actualitzacions")
def tauler_actualitzacions_estat(request):
    """Per a la pàgina mentre s'actualitza: en quin punt està (i la versió que respon)."""
    return JsonResponse({**actualitzacions.estat_feina(), "versio": __version__})


# ---------------------------------------------------------------------------
# Importar i exportar (famílies, categories i productes en un Excel)
# ---------------------------------------------------------------------------

def _carpeta_importacions():
    carpeta = Path(settings.DADES_DIR) / "importacions"
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


def _esborra_importacio(request):
    """Treu de la sessió el fitxer pujat i l'esborra (té dades personals sense xifrar).
    També esborra els que hagin quedat d'altres vegades (de més d'un dia)."""
    info = request.session.pop("importacio", None)
    carpeta = _carpeta_importacions()
    if info:
        (carpeta / f"{info['id']}.xlsx").unlink(missing_ok=True)
    limit = timezone.now().timestamp() - 86400
    for f in carpeta.glob("*.xlsx"):
        if f.stat().st_mtime < limit:
            f.unlink(missing_ok=True)


@pagina_tauler("tauler_intercanvi")
def tauler_intercanvi(request):
    import secrets

    accio = request.POST.get("accio") if request.method == "POST" else None
    if accio == "exportar":
        en_excel = request.POST.get("format") == "excel"
        contrasenya = request.POST.get("contrasenya", "")
        if not en_excel:
            if len(contrasenya) < copia_xifrada.LLARGADA_MINIMA:
                messages.error(request, f"La contrasenya ha de tenir com a mínim "
                                        f"{copia_xifrada.LLARGADA_MINIMA} caràcters.")
                return redirect("tauler_intercanvi")
            if contrasenya != request.POST.get("contrasenya2", ""):
                messages.error(request, "Les dues contrasenyes no coincideixen.")
                return redirect("tauler_intercanvi")
        color = Configuracio.actual().color_principal or "#2f6b45"
        contingut, comptes = intercanvi.exporta(color=color)
        Activitat.registra(request.user, Activitat.SISTEMA,
                           ("Ha exportat les dades a un Excel sense xifrar (" if en_excel else
                            "Ha exportat les dades a un fitxer xifrat (") + ", ".join(
                               f"{n} {nom.lower()}" for nom, n in comptes.items()) + ")")
        nom = f"espai_rebost_dades_{timezone.localdate():%Y%m%d}"
        if en_excel:
            resposta = HttpResponse(
                contingut, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            resposta["Content-Disposition"] = f'attachment; filename="{nom}.xlsx"'
        else:
            resposta = HttpResponse(copia_xifrada.xifra(contingut, contrasenya),
                                    content_type="application/octet-stream")
            resposta["Content-Disposition"] = f'attachment; filename="{nom}{copia_xifrada.EXTENSIO}"'
        return resposta

    if accio == "analitzar":
        fitxer = request.FILES.get("fitxer")
        nom_fitxer = fitxer.name.lower() if fitxer else ""
        if not nom_fitxer.endswith((".xlsx", copia_xifrada.EXTENSIO)):
            messages.error(request, "Trieu una còpia de l'Espai Rebost (.rebost) o un fitxer d'Excel (.xlsx).")
            return redirect("tauler_intercanvi")
        contingut = fitxer.read()
        if copia_xifrada.es_copia_xifrada(contingut):
            try:
                contingut = copia_xifrada.desxifra(contingut, request.POST.get("contrasenya", ""))
            except copia_xifrada.ErrorCopia as e:
                messages.error(request, str(e))
                return redirect("tauler_intercanvi")
        elif nom_fitxer.endswith(copia_xifrada.EXTENSIO):
            messages.error(request, "Aquest fitxer no és una còpia de l'Espai Rebost (.rebost).")
            return redirect("tauler_intercanvi")
        _esborra_importacio(request)
        ident = secrets.token_hex(8)
        with open(_carpeta_importacions() / f"{ident}.xlsx", "wb") as desti:
            desti.write(contingut)
        request.session["importacio"] = {"id": ident, "nom": Path(fitxer.name).name[:120],
                                         "estoc": bool(request.POST.get("estoc")),
                                         "usuaris": bool(request.POST.get("usuaris"))}
        return redirect("tauler_intercanvi")

    info = request.session.get("importacio")
    cami = _carpeta_importacions() / f"{info['id']}.xlsx" if info else None
    if info and not cami.exists():
        _esborra_importacio(request)
        info = None

    if accio == "cancellar":
        _esborra_importacio(request)
        messages.info(request, "No s'ha importat res.")
        return redirect("tauler_intercanvi")

    if accio == "confirmar":
        if not info or request.POST.get("id") != info["id"]:
            messages.error(request, "Aquesta importació ja no hi és. Torneu a pujar el fitxer.")
            return redirect("tauler_intercanvi")
        pla = intercanvi.analitza(cami, amb_estoc=info["estoc"], amb_usuaris=info.get("usuaris", False),
                                  usuari=request.user)
        if pla.errors:
            messages.error(request, "El fitxer té errors: no s'ha importat res.")
            return redirect("tauler_intercanvi")
        try:
            call_command("copia_seguretat", stdout=io.StringIO())
        except Exception as e:  # noqa: BLE001 - sense còpia no s'importa
            messages.error(request, f"No s'ha pogut fer la còpia de seguretat abans d'importar: {e}")
            return redirect("tauler_intercanvi")
        resum = intercanvi.aplica(pla, request.user, info["nom"])
        _esborra_importacio(request)
        messages.success(request, f"Importat ({resum}). Abans s'ha fet una còpia de seguretat.")
        return redirect("tauler_intercanvi")

    context = {"comptes": {"families": Habitatge.objects.count(), "categories": Categoria.objects.count(),
                           "productes": Producte.objects.count(), "usuaris": User.objects.count(),
                           "cites": Cita.objects.count(), "lliuraments": Lliurament.objects.count(),
                           "moviments": MovimentEstoc.objects.count()},
               "llargada_minima": copia_xifrada.LLARGADA_MINIMA}
    if info:
        context.update(importacio=info, pla=intercanvi.analitza(
            cami, amb_estoc=info["estoc"], amb_usuaris=info.get("usuaris", False), usuari=request.user))
    return render_tauler(request, "rebost/tauler/intercanvi.html", "tauler_intercanvi", context)
