"""Panell d'administració (Serveis Socials i coordinació de l'Espai Rebost)."""

from django.contrib import admin, messages
from django.utils.html import format_html

from .models import (Activitat, Cita, Categoria, Configuracio, Habitatge, LiniaLliurament, Lliurament,
                     MovimentEstoc, Producte, TramPunts)

admin.site.site_header = "Espai Rebost · Gelida Solidària"
admin.site.site_title = "Espai Rebost"
admin.site.index_title = "Administració"
admin.site.site_url = "/"


@admin.register(Cita)
class CitaAdmin(admin.ModelAdmin):
    list_display = ("data_hora", "habitatge", "estat")
    list_filter = ("estat",)
    date_hierarchy = "data_hora"
    raw_id_fields = ("habitatge", "lliurament")


@admin.register(Activitat)
class ActivitatAdmin(admin.ModelAdmin):
    list_display = ("data", "nom_usuari", "tipus", "descripcio")
    list_filter = ("tipus",)
    search_fields = ("nom_usuari", "descripcio")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Configuracio)
class ConfiguracioAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return not Configuracio.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TramPunts)
class TramPuntsAdmin(admin.ModelAdmin):
    list_display = ["persones_min", "persones_max", "punts"]
    list_editable = ["punts"]
    list_display_links = ["persones_min"]


@admin.register(Habitatge)
class HabitatgeAdmin(admin.ModelAdmin):
    list_display = ["codi", "nom_principal", "nom_suplent", "adults", "seniors", "nens", "infants",
                    "especificitats_curt", "punts_periode", "disponibles", "revisio", "actiu"]
    # Els noms i les especificitats són xifrats: no es pot filtrar ni cercar per ells a la base de dades.
    # (La cerca per nom es fa a la pantalla Famílies.)
    list_filter = ["actiu", "periodicitat_mesos"]
    search_fields = ["codi"]
    readonly_fields = ["resum_punts", "creat", "modificat"]
    fieldsets = [
        ("Identificació", {"fields": ["codi", "nom_principal", "nom_suplent", "telefon", "actiu"]}),
        ("Composició de l'habitatge", {"fields": [("adults", "seniors", "nens", "infants")]}),
        ("Especificitats", {"fields": [("halal", "celiac", "lactosa"), "alergies"]}),
        ("Punts i períodes", {"fields": ["punts_periode", "periodicitat_mesos",
                                         "data_inici_periode", "data_revisio", "resum_punts"]}),
        ("Altres", {"fields": ["comentaris", "creat", "modificat"]}),
    ]

    @admin.display(description="especificitats")
    def especificitats_curt(self, obj):
        return ", ".join(obj.especificitats()) or "—"

    @admin.display(description="disponibles")
    def disponibles(self, obj):
        return obj.punts_disponibles()

    @admin.display(description="revisió", ordering="data_revisio")
    def revisio(self, obj):
        if not obj.data_revisio:
            return "—"
        if obj.revisio_caducada:
            return format_html('<b style="color:#b00">{} (caducada)</b>',
                               obj.data_revisio.strftime("%d/%m/%Y"))
        return obj.data_revisio.strftime("%d/%m/%Y")

    @admin.display(description="situació del període actual")
    def resum_punts(self, obj):
        if not obj.pk:
            return "—"
        inici, final = obj.periode_actual()
        return (f"Període del {inici:%d/%m/%Y} al {final:%d/%m/%Y} (no inclòs). "
                f"Punts gastats: {obj.punts_gastats()} · disponibles: {obj.punts_disponibles()}")


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ["codi", "nom", "descripcio", "ordre", "color", "num_productes"]
    list_editable = ["ordre", "color"]

    @admin.display(description="productes")
    def num_productes(self, obj):
        return obj.productes.count()


@admin.register(Producte)
class ProducteAdmin(admin.ModelAdmin):
    list_display = ["codi", "nom", "unitat", "categoria", "punts", "max_petit",
                    "max_gran", "estoc", "estoc_minim", "actiu"]
    list_editable = ["punts", "max_petit", "max_gran", "estoc_minim", "actiu"]
    list_filter = ["categoria", "actiu", "conte_gluten", "conte_lactosa", "es_halal"]
    search_fields = ["codi", "nom", "unitat", "codi_barres"]
    readonly_fields = ["estoc"]
    list_per_page = 200
    fieldsets = [
        (None, {"fields": ["codi", "categoria", "nom", "unitat", "codi_barres", "actiu"]}),
        ("Punts i límits", {"fields": ["punts", "max_petit", "max_gran"]}),
        ("Estoc", {"fields": ["estoc", "estoc_minim"],
                   "description": "L'estoc només canvia amb entrades, sortides o ajustos d'inventari."}),
        ("Informació dietètica", {"fields": [("conte_gluten", "conte_lactosa", "es_halal"), "alergens"]}),
    ]


@admin.register(MovimentEstoc)
class MovimentEstocAdmin(admin.ModelAdmin):
    list_display = ["data", "tipus", "producte", "quantitat", "origen", "usuari", "lliurament", "nota"]
    list_filter = ["tipus", "origen", "producte__categoria"]
    search_fields = ["producte__codi", "producte__nom", "nota"]
    date_hierarchy = "data"

    # Els moviments són un registre històric: no es poden editar ni esborrar a mà.
    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False


class LiniaInline(admin.TabularInline):
    model = LiniaLliurament
    extra = 0
    readonly_fields = ["producte", "quantitat", "punts_unitat", "punts"]
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Lliurament)
class LliuramentAdmin(admin.ModelAdmin):
    list_display = ["id", "data_inici", "habitatge", "estat", "unitats", "punts", "voluntari"]
    list_filter = ["estat"]
    search_fields = ["habitatge__codi"]
    date_hierarchy = "data_inici"
    inlines = [LiniaInline]
    readonly_fields = ["habitatge", "estat", "voluntari", "data_inici", "data_finalitzacio"]
    actions = ["accio_anullar"]

    @admin.display(description="unitats")
    def unitats(self, obj):
        return obj.unitats_total

    @admin.display(description="punts")
    def punts(self, obj):
        return obj.punts_total

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Anul·lar els lliuraments seleccionats (retorna l'estoc)")
    def accio_anullar(self, request, queryset):
        n = 0
        for lliu in queryset.exclude(estat=Lliurament.ANULLAT):
            lliu.anullar(usuari=request.user)
            n += 1
        self.message_user(request, f"S'han anul·lat {n} lliuraments.", messages.SUCCESS)
