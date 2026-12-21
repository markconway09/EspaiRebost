"""Etiquetes de plantilla pròpies."""

import os

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def estatic(cami):
    """Com {% static %}, però hi afegeix ?v=<data del fitxer>.

    Així, quan es modifica el CSS o el JavaScript, el navegador (i la tauleta)
    descarrega la versió nova en lloc de fer servir la que tenia guardada.
    """
    url = static(cami)
    fitxer = finders.find(cami)
    if fitxer:
        url += f"?v={int(os.path.getmtime(fitxer))}"
    return url


@register.filter
def punts(valor):
    """Punts sense zeros sobrers i amb coma decimal: 3.00 → 3 · 1.50 → 1,5."""
    from decimal import Decimal, InvalidOperation

    if valor in (None, ""):
        return "0"
    try:
        d = Decimal(str(valor)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return valor
    text = f"{d:f}".rstrip("0").rstrip(".") if "." in f"{d:f}" else f"{d:f}"
    return text.replace(".", ",") or "0"


@register.filter
def data_llarga(valor):
    """«7 de gener», «4 d'abril» (dia i hora en hora local)."""
    from django.utils import timezone
    from ..cites import NOMS_MESOS
    if not valor:
        return ""
    if hasattr(valor, "tzinfo") and timezone.is_aware(valor):
        valor = timezone.localtime(valor)
    nom = NOMS_MESOS[valor.month - 1]
    return f"{valor.day} {'d’' if nom[0] in 'aeiou' else 'de '}{nom}"
