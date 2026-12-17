"""Els permisos passen dels grups a cada usuari (així es poden activar i desactivar un per un).

- «Voluntariat de tenda» passa a dir-se «Voluntariat»; els usuaris de «Gestió Espai Rebost» hi passen
  conservant tots els seus permisos.
- Cada usuari rep directament els permisos que tenia pel grup, més els nous (calendari, etiquetes,
  cites, targetes, exportar…) segons el seu rol.
- Els grups es queden sense permisos: només indiquen el rol.
"""

from django.contrib.auth.management import create_permissions
from django.db import migrations

EXTRA_VOLUNTARIAT = ["view_cita", "marcar_cites", "imprimir_etiquetes"]
EXTRA_SERVEIS = ["view_cita", "add_cita", "change_cita", "delete_cita", "marcar_cites",
                 "gestionar_horaris", "imprimir_targetes", "exportar_dades"]


def endavant(apps, schema_editor):
    for app_config in apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, apps=apps, verbosity=0)
        app_config.models_module = None

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    User = apps.get_model("auth", "User")

    def perms(codis):
        return list(Permission.objects.filter(content_type__app_label="rebost", codename__in=codis))

    voluntariat = Group.objects.filter(name="Voluntariat").first()
    antic = Group.objects.filter(name="Voluntariat de tenda").first()
    if antic and not voluntariat:
        antic.name = "Voluntariat"
        antic.save()
        voluntariat = antic
    elif not voluntariat:
        voluntariat = Group.objects.create(name="Voluntariat")
    serveis, _ = Group.objects.get_or_create(name="Serveis Socials")
    gestio = Group.objects.filter(name="Gestió Espai Rebost").first()

    for u in User.objects.filter(is_superuser=False):
        grups = set(u.groups.values_list("pk", flat=True))
        noves = []
        for g in Group.objects.filter(pk__in=grups):
            noves += list(g.permissions.all())
        if voluntariat.pk in grups or (gestio and gestio.pk in grups):
            noves += perms(EXTRA_VOLUNTARIAT)
            if gestio and gestio.pk in grups:
                u.groups.remove(gestio)
                u.groups.add(voluntariat)
        if serveis.pk in grups:
            noves += perms(EXTRA_SERVEIS)
        if noves:
            u.user_permissions.add(*noves)

    for g in (voluntariat, serveis):
        g.permissions.clear()
    if gestio:
        gestio.delete()
    if antic and antic.pk != voluntariat.pk:
        antic.permissions.clear()


class Migration(migrations.Migration):
    dependencies = [
        ("rebost", "0004_cites_horaris_permisos"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [migrations.RunPython(endavant, migrations.RunPython.noop)]
