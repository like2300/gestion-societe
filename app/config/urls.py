import re

from django.conf import settings
from django.contrib import admin
from django.contrib.staticfiles import views as staticfiles_views
from django.urls import include, path, re_path
from django.views.static import serve as fichier_statique

from gestion import backoffice, seo
from gestion.urls_public import backoffice_urls, vitrine

urlpatterns = [
    # Référencement
    path("robots.txt", seo.robots, name="robots"),
    path("sitemap.xml", seo.sitemap, name="sitemap"),
    path("og-image.png", seo.og_image, name="og_image"),
    # Racine : site vitrine public (présentation, tarifs, inscription) + paiement par lien
    *vitrine,
    # Back-office de l'équipe SaaS (abonnements, paiements, sociétés)
    path("backoffice/", include(backoffice_urls)),
    # /admin/ : tableau de bord de l'équipe (ventes, demandes d'offre, activations) ;
    # les données brutes restent accessibles dans l'admin Django (/admin/gestion/…)
    path("admin/", backoffice.index, name="admin_tableau"),
    path("admin/", admin.site.urls),
    # Allauth : /accounts/login/, /accounts/signup/, /accounts/logout/,
    # /accounts/password/reset/...
    path("accounts/", include("allauth.urls")),
    # Gestionnaire de société : /gestion/...
    path("gestion/", include("gestion.urls")),
]

# AlwaysData : le service Python ne sert pas /static/ ni /media/ seul.
# Django cherche les fichiers statiques dans STATIC_ROOT et dans les dossiers
# static/ des applications.
MEDIAS_PUBLICS = (
    "vitrine",             # images de la vitrine chargées dans l'admin
    "societes/logos",      # logo de la société dans le dashboard
    "employes/photos",     # photos des employés
    "profils/photos",      # photos de profil
    "clients/logos",       # logos des clients
    "planning",            # images des événements du planning
)
CHEMINS_MEDIAS_PUBLICS = "|".join(re.escape(dossier) for dossier in MEDIAS_PUBLICS)

urlpatterns += [
    re_path(r"^static/(?P<path>.*)$", staticfiles_views.serve, {"insecure": True}),
    # Seuls les dossiers ci-dessus sont publics. Les documents confidentiels
    # sont hors de MEDIA_ROOT (PRIVATE_MEDIA_ROOT) et passent par une vue protégée.
    re_path(
        rf"^media/(?P<path>(?:{CHEMINS_MEDIAS_PUBLICS})/.*)$",
        fichier_statique,
        {"document_root": settings.MEDIA_ROOT},
    ),
]
