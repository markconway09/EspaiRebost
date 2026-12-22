from django.urls import path
from django.views.generic import RedirectView

from . import views, vistes_configuracio as c, vistes_gestio as g, vistes_serveis as s, vistes_tauler as t

urlpatterns = [
    path("", views.inici, name="inici"),
    path("sense-permisos/", views.sense_permisos, name="sense_permisos"),
    path("aparenca/", views.canviar_tema, name="canviar_tema"),
    path("families/<int:habitatge_id>/resum/", views.familia_resum, name="familia_resum"),

    # Tenda
    path("tenda/habitatge/<int:habitatge_id>/", views.botiga, name="botiga"),
    path("tenda/lliurament/<int:lliurament_id>/quantitat/", views.api_quantitat, name="api_quantitat"),
    path("tenda/lliurament/<int:lliurament_id>/finalitzar/", views.botiga_finalitzar,
         name="botiga_finalitzar"),
    path("tenda/lliurament/<int:lliurament_id>/descartar/", views.botiga_anullar, name="botiga_anullar"),

    # Calendari de la tenda (voluntariat)
    path("calendari/", s.calendari, name="calendari"),

    # Tauler de Serveis Socials
    path("serveis/", s.serveis, name="serveis"),
    path("serveis/families-i-cites/", s.serveis_cites_families, name="serveis_cites_families"),
    path("serveis/targetes/", s.serveis_targetes, name="serveis_targetes"),
    path("serveis/revisions/", RedirectView.as_view(pattern_name="serveis_cites_families", permanent=False)),
    path("serveis/calendari/", s.serveis_calendari, name="serveis_calendari"),
    path("serveis/horaris/", s.serveis_horaris, name="serveis_horaris"),
    path("serveis/trams/", s.serveis_trams, name="serveis_trams"),
    path("serveis/cites/nova/", s.cita_nova, name="cita_nova"),
    path("serveis/cites/<int:cita_id>/", s.cita_editar, name="cita_editar"),
    path("serveis/cites/<int:cita_id>/esborrar/", s.cita_esborrar, name="cita_esborrar"),
    path("cites/<int:cita_id>/marcar/", s.cita_marcar, name="cita_marcar"),
    path("habitatges/<int:habitatge_id>/cites/repetir/", s.cita_repetir, name="cita_repetir"),

    # Habitatges
    path("habitatges/", g.habitatges, name="habitatges"),
    path("habitatges/nou/", g.habitatge_nou, name="habitatge_nou"),
    path("habitatges/<int:habitatge_id>/", g.habitatge_detall, name="habitatge_detall"),
    path("habitatges/<int:habitatge_id>/editar/", g.habitatge_editar, name="habitatge_editar"),
    path("habitatges/<int:habitatge_id>/esborrar/", c.habitatge_esborrar, name="habitatge_esborrar"),

    # Lliuraments
    path("lliuraments/", g.lliuraments, name="lliuraments"),
    path("lliuraments/<int:lliurament_id>/", g.lliurament_detall, name="lliurament_detall"),
    path("lliuraments/<int:lliurament_id>/anullar/", g.lliurament_anullar, name="lliurament_anullar"),

    # Estoc
    path("estoc/", g.estoc, name="estoc"),
    path("estoc/entrada/", views.entrada_estoc, name="entrada_estoc"),
    path("estoc/moviment/", g.moviment_rapid, name="moviment_rapid"),
    path("estoc/producte/nou/", g.producte_editar, name="producte_nou"),
    path("estoc/producte/<int:producte_id>/", g.producte_detall, name="producte_detall"),
    path("estoc/producte/<int:producte_id>/editar/", g.producte_editar, name="producte_editar"),

    # Tauler d'administració
    path("tauler/", t.tauler, name="tauler"),
    path("tauler/general/", t.tauler_general, name="tauler_general"),
    path("tauler/tenda/", t.tauler_tenda, name="tauler_tenda"),
    path("tauler/families/", t.tauler_families, name="tauler_families"),
    path("tauler/cataleg/", t.tauler_cataleg, name="tauler_cataleg"),
    path("tauler/cataleg/categoria/nova/", t.categoria_editar, name="categoria_nova"),
    path("tauler/cataleg/categoria/<int:categoria_id>/", t.categoria_editar, name="categoria_editar"),
    path("tauler/cataleg/categoria/<int:categoria_id>/esborrar/", t.categoria_esborrar,
         name="categoria_esborrar"),
    path("tauler/usuaris/", t.tauler_usuaris, name="tauler_usuaris"),
    path("tauler/usuaris/nou/", t.tauler_usuari, name="tauler_usuari_nou"),
    path("tauler/usuaris/<int:usuari_id>/", t.tauler_usuari, name="tauler_usuari"),
    path("tauler/usuaris/<int:usuari_id>/esborrar/", t.tauler_usuari_esborrar, name="tauler_usuari_esborrar"),
    path("tauler/copies/", t.tauler_copies, name="tauler_copies"),
    path("tauler/copies/<str:nom>/descarregar/", t.tauler_copia_descarregar, name="tauler_copia_descarregar"),
    path("tauler/copies/<str:nom>/esborrar/", t.tauler_copia_esborrar, name="tauler_copia_esborrar"),
    path("tauler/xifratge/", t.tauler_xifratge, name="tauler_xifratge"),
    path("tauler/xifratge/clau/", t.tauler_clau_descarregar, name="tauler_clau_descarregar"),
    path("tauler/activitat/", t.tauler_activitat, name="tauler_activitat"),
    path("tauler/manteniment/", t.tauler_manteniment, name="tauler_manteniment"),
    path("tauler/importar-exportar/", t.tauler_intercanvi, name="tauler_intercanvi"),
    path("tauler/actualitzacions/", t.tauler_actualitzacions, name="tauler_actualitzacions"),
    path("tauler/actualitzacions/estat/", t.tauler_actualitzacions_estat, name="tauler_actualitzacions_estat"),
    # Adreça antiga de la configuració
    path("configuracio/", RedirectView.as_view(pattern_name="tauler_general", permanent=False)),

    # Informes i exportacions
    path("informes/", g.informes, name="informes"),
    path("exportar/habitatges.csv", views.exportar_habitatges, name="exportar_habitatges"),
    path("exportar/families.xlsx", views.exportar_habitatges_xlsx, name="exportar_habitatges_xlsx"),
    path("exportar/lliuraments.csv", views.exportar_lliuraments, name="exportar_lliuraments"),
    path("exportar/estoc.csv", views.exportar_estoc, name="exportar_estoc"),

    # Impressió
    path("imprimir/productes/", views.etiquetes_productes, name="etiquetes_productes"),
]
