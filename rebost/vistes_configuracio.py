"""Esborrat complet de les dades d'una família.

(La configuració, les categories i els trams són ara al tauler: vegeu vistes_tauler.py.)
"""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from .models import Activitat, Habitatge, Lliurament
from .views import cal_permis


@cal_permis("rebost.delete_habitatge")
def habitatge_esborrar(request, habitatge_id):
    h = get_object_or_404(Habitatge, pk=habitatge_id)
    n_lliu = h.lliuraments.exclude(estat=Lliurament.OBERT).count()
    if request.method == "POST":
        if request.POST.get("confirmacio", "").strip().upper() != h.codi.upper():
            messages.error(request, f"Per confirmar-ho, escriviu exactament el codi {h.codi}.")
        else:
            codi = h.codi
            h.esborrar_completament()
            Activitat.registra(request.user, Activitat.FAMILIA,
                               f"Ha esborrat totes les dades de l'habitatge {codi}")
            messages.success(request, f"S'han esborrat totes les dades de l'habitatge {codi}." +
                             (f" Els seus {n_lliu} lliuraments es conserven de manera anònima per a l'estoc "
                              "i els informes." if n_lliu else ""))
            return redirect("habitatges")
    return render(request, "rebost/habitatge_esborrar.html", {"h": h, "n_lliu": n_lliu})
