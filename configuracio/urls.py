from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from rebost.primera import primera_configuracio

urlpatterns = [
    path("admin/", admin.site.urls),
    path("primera-configuracio/", primera_configuracio, name="primera_configuracio"),
    path("entrar/", auth_views.LoginView.as_view(template_name="rebost/entrar.html"), name="login"),
    path("sortir/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("rebost.urls")),
]
