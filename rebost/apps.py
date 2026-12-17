from django.apps import AppConfig


class RebostConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "rebost"
    verbose_name = "Espai Rebost"

    def ready(self):
        from django.contrib.auth.signals import user_logged_in

        def entrada(sender, request, user, **kwargs):
            from .models import Activitat
            Activitat.registra(user, Activitat.ENTRADA, "Ha entrat al programa")

        user_logged_in.connect(entrada, dispatch_uid="rebost_registre_entrada")
