"""- Producte: «no és halal» passa a «és halal» (marcat = sí que ho és).
  Els productes del catàleg inicial queden marcats segons NO_HALAL; la resta, a l'inrevés del que tenien.
- Configuració: s'acaba el límit de famílies per franja (s'hi poden posar totes les que calgui)
  i s'afegeix el mode fosc.
"""

from django.db import migrations, models

from rebost.cataleg_inicial import NO_HALAL, PRODUCTES

CODIS_CATALEG = {p[0] for productes in PRODUCTES.values() for p in productes}


def halal_endavant(apps, schema_editor):
    Producte = apps.get_model("rebost", "Producte")
    for p in Producte.objects.all():
        if p.codi in CODIS_CATALEG:
            p.es_halal = p.codi not in NO_HALAL
        else:
            p.es_halal = not p.no_halal
        p.save(update_fields=["es_halal"])


def halal_enrere(apps, schema_editor):
    Producte = apps.get_model("rebost", "Producte")
    for p in Producte.objects.all():
        p.no_halal = not p.es_halal
        p.save(update_fields=["no_halal"])


class Migration(migrations.Migration):

    dependencies = [
        ("rebost", "0005_rols_i_permisos_per_usuari"),
    ]

    operations = [
        migrations.AddField(
            model_name="producte",
            name="es_halal",
            field=models.BooleanField(
                default=False, verbose_name="és halal",
                help_text="Marqueu-ho si el producte és apte per a una família halal. Els productes que no són "
                          "aliments (neteja, higiene…) també es marquen."),
        ),
        migrations.RunPython(halal_endavant, halal_enrere),
        migrations.RemoveField(model_name="producte", name="no_halal"),
        migrations.RemoveField(model_name="configuracio", name="families_per_franja"),
        migrations.AlterField(
            model_name="configuracio",
            name="minuts_cita",
            field=models.PositiveSmallIntegerField(
                default=30, verbose_name="hores cada … minuts",
                help_text="Les hores que es proposen en posar una cita (p. ex. cada 30 minuts: 16:00, 16:30…). "
                          "A cada hora s'hi poden posar tantes famílies com calgui."),
        ),
        migrations.AddField(
            model_name="configuracio",
            name="mode_fosc",
            field=models.BooleanField(
                default=False, verbose_name="mode fosc",
                help_text="Fons fosc i text clar a totes les pantalles i tauletes. Cansa menys la vista amb poca llum."),
        ),
    ]
