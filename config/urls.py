from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.accounts.urls")),
    path("clientes/", include("apps.clients.urls")),
    path("inventario/", include("apps.inventory.urls")),
    path("citas/", include("apps.appointments.urls")),
    path("clinica/", include("apps.clinical.urls")),
    path("pos/", include("apps.pos.urls")),
    path("reportes/", include("apps.reports.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif getattr(settings, "SERVE_LOCAL_MEDIA", False):
    urlpatterns += [
        re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]
