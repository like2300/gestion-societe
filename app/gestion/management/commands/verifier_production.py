"""
Vérification complète de l'application en production.

Usage (dans app/, avec le venv actif) :

    # Contrôles locaux uniquement (config, e-mails, statiques, base) :
    python manage.py verifier_production

    # + vérifier le site en ligne (https://appsfortesting.alwaysdata.net) :
    python manage.py verifier_production --http

    # + tester la connexion SMTP réelle :
    python manage.py verifier_production --smtp

    # + envoyer un e-mail de test à une adresse :
    python manage.py verifier_production --email vous@exemple.com

    # Tester une autre URL que SITE_URL :
    python manage.py verifier_production --http --url http://127.0.0.1:8080

Chaque contrôle est indépendant : un échec n'interrompt pas la suite.
Le code de sortie est 1 si au moins un contrôle est KO.
"""

import io
import socket
import urllib.request
from urllib.error import HTTPError, URLError

from django.conf import settings
from django.core.mail import get_connection
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connection as db_connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client
from django.urls import resolve
from django.urls.exceptions import Resolver404

OK, KO, SKIP = "OK", "KO", "--"


class Command(BaseCommand):
    help = "Vérifie tous les points de production : config, e-mails SMTP, statiques, médias, base et site en ligne."

    def add_arguments(self, parser):
        parser.add_argument("--url", default=None, help="URL de base du site en ligne (défaut : SITE_URL).")
        parser.add_argument("--http", action="store_true", help="Vérifier aussi le site en ligne via HTTP.")
        parser.add_argument("--smtp", action="store_true", help="Tester la connexion SMTP réelle.")
        parser.add_argument("--email", default=None, metavar="DEST", help="Envoyer un e-mail de test à DEST.")
        parser.add_argument(
            "--no-local", action="store_true", help="Sauter les contrôles locaux (client de test Django)."
        )

    # ------------------------------------------------------------------ outillage

    def handle(self, *args, **options):
        self.results = []  # (section, libellé, statut, détail)

        self.section_config()
        self.section_email(options)
        if not options["no_local"]:
            self.section_statiques()
            self.section_medias()
            self.section_base()
        self.section_check_deploy()
        if options["http"]:
            self.section_site(options["url"] or settings.SITE_URL)

        self.affiche_resume()

    def resultats(self, section, libelle, statut, detail=""):
        self.results.append((section, libelle, statut, detail))
        if statut == OK:
            self.stdout.write(f"  [OK]   {libelle}" + (f" — {detail}" if detail else ""))
        elif statut == KO:
            self.stdout.write(self.style.ERROR(f"  [KO]   {libelle}" + (f" — {detail}" if detail else "")))
        else:
            self.stdout.write(self.style.WARNING(f"  [--]   {libelle}" + (f" — {detail}" if detail else "")))

    def essaie(self, section, libelle, fonction, *args, **kwargs):
        """Exécute un contrôle ; toute exception devient un KO avec le message."""
        try:
            statut, detail = fonction(*args, **kwargs)
        except Exception as e:  # noqa: BLE001
            self.resultats(section, libelle, KO, f"Erreur : {e}")
            return
        self.resultats(section, libelle, statut, detail)

    def affiche_resume(self):
        ko = [r for r in self.results if r[2] == KO]
        ok = [r for r in self.results if r[2] == OK]
        skip = [r for r in self.results if r[2] == SKIP]
        self.stdout.write("")
        if ko:
            self.stdout.write(self.style.ERROR(f"=== RÉSULTAT : {len(ok)} OK, {len(ko)} KO, {len(skip)} ignorés ==="))
            for section, libelle, _, detail in ko:
                self.stdout.write(self.style.ERROR(f"  KO [{section}] {libelle} — {detail}"))
            raise SystemExit(1)
        self.stdout.write(self.style.SUCCESS(f"=== RÉSULTAT : {len(ok)} OK, 0 KO, {len(skip)} ignorés — tout est prêt ==="))

    # ------------------------------------------------------------------ 1. configuration

    def section_config(self):
        self.stdout.write(self.style.MIGRATE_HEADING("\n[1/6] Configuration Django"))
        s = "config"
        self.essaie(s, "DEBUG=False en production", lambda: (OK if not settings.DEBUG else KO,
                    f"DEBUG={settings.DEBUG}" if not settings.DEBUG else "activer DJANGO_DEBUG=False"))
        cle_defaut = "django-insecure-dev-only-key-change-me-before-any-deployment"
        self.essaie(s, "SECRET_KEY personnalisée (pas celle de dev)", lambda: (KO if settings.SECRET_KEY == cle_defaut else OK, ""))
        self.essaie(s, "HOST public dans ALLOWED_HOSTS", lambda: self._c_allowed_hosts())
        self.essaie(s, "Origine CSRF https://… configurée", lambda: self._c_csrf())
        self.essaie(s, "Cookies sécurisés (Secure)", lambda: (
            OK if settings.SESSION_COOKIE_SECURE and settings.CSRF_COOKIE_SECURE else KO,
            "" if settings.SESSION_COOKIE_SECURE and settings.CSRF_COOKIE_SECURE else "SESSION_COOKIE_SECURE/CSRF_COOKIE_SECURE=False"))
        self.essaie(s, "SECURE_PROXY_SSL_HEADER (HTTPS derrière proxy)", lambda: (OK if settings.SECURE_PROXY_SSL_HEADER else SKIP, ""))
        self.essaie(s, "SITE_URL en https", lambda: (
            OK if settings.SITE_URL.startswith("https://") else KO, settings.SITE_URL))

    def _c_allowed_hosts(self):
        host = settings.SITE_URL.split("//")[-1].split("/")[0].split(":")[0]
        ok = any(host == h or (h.startswith(".") and host.endswith(h)) for h in settings.ALLOWED_HOSTS)
        return (OK, f"{host} ∈ ALLOWED_HOSTS") if ok else (KO, f"{host} absent de {settings.ALLOWED_HOSTS}")

    def _c_csrf(self):
        host = settings.SITE_URL.rstrip("/")
        ok = any(host in o for o in settings.CSRF_TRUSTED_ORIGINS)
        return (OK if ok else KO, host if ok else f"{host} absent de DJANGO_CSRF_TRUSTED_ORIGINS")

    # ------------------------------------------------------------------ 2. e-mails

    def section_email(self, options):
        self.stdout.write(self.style.MIGRATE_HEADING("\n[2/6] E-mails / SMTP"))
        s = "email"
        est_console = "console" in settings.EMAIL_BACKEND
        self.essaie(s, "Backend SMTP (pas la console) en production", lambda: (
            KO if est_console else OK,
            "EMAIL_CONSOLE=True (dev)" if est_console else f"{settings.EMAIL_HOST}:{settings.EMAIL_PORT}"))
        if not est_console:
            self.essaie(s, "Serveur / port / TLS configurés", lambda: (
                OK if settings.EMAIL_HOST and settings.EMAIL_PORT and settings.EMAIL_USE_TLS else KO,
                f"{settings.EMAIL_HOST}:{settings.EMAIL_PORT} TLS={settings.EMAIL_USE_TLS}"))
            self.essaie(s, "Identifiants SMTP présents (user + mot de passe)", lambda: (
                OK if settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD else KO,
                settings.EMAIL_HOST_USER if settings.EMAIL_HOST_USER else "EMAIL_HOST_USER vide dans .env"))
            self.essaie(s, "Expéditeur par défaut défini", lambda: (
                OK if "example.com" not in settings.DEFAULT_FROM_EMAIL else KO, settings.DEFAULT_FROM_EMAIL))
            if options["smtp"]:
                self.essaie(s, "Connexion SMTP réelle", self._smtp_connexion)
                if options["email"]:
                    self.essaie(s, f"Envoi d'un e-mail de test à {options['email']}", self._smtp_envoi, options["email"])
        else:
            self.resultats(s, "Backend console (dev) — contrôles SMTP ignorés", SKIP)

    def _smtp_connexion(self):
        conn = get_connection()
        conn.open()  # lève une exception si l'authentification / le serveur échoue
        conn.close()
        return (OK, f"{settings.EMAIL_HOST_USER} connecté")

    def _smtp_envoi(self, dest):
        from django.core.mail import send_mail

        nb = send_mail(
            "[Archi] E-mail de test production",
            "Cet e-mail confirme que l'envoi SMTP fonctionne en production.",
            settings.DEFAULT_FROM_EMAIL,
            [dest],
            fail_silently=False,
        )
        return (OK if nb == 1 else KO, f"envoyé à {dest}")

    # ------------------------------------------------------------------ 3. statiques

    def section_statiques(self):
        self.stdout.write(self.style.MIGRATE_HEADING("\n[3/6] Fichiers statiques"))
        s = "static"
        racine = settings.STATIC_ROOT
        self.essaie(s, "collectstatic effectué (STATIC_ROOT rempli)", lambda: self._s_collecte(racine))
        self.essaie(s, "Fichiers trouvés par les finders", self._s_finders)
        if not settings.DEBUG:
            self.essaie(s, "/static/<fichier> servi par Django (test local)", self._s_serve)

    def _s_collecte(self, racine):
        import os

        total = sum(len(files) for _, _, files in os.walk(racine))
        return (OK if total > 0 else KO, f"{total} fichiers dans {racine.name}/")

    def _s_finders(self):
        from django.contrib.staticfiles import finders

        candidats = ["gestion/globe.js", "unfold/css/styles.css", "gestion/notification.mp3"]
        trouves = [c for c in candidats if finders.find(c)]
        return (OK if trouves else KO, ", ".join(trouves[:2]) if trouves else "aucun fichier trouvé")

    def _s_serve(self):
        # Utiliser un hôte autorisé (celui de SITE_URL) pour le client de test local.
        host = settings.SITE_URL.split("//")[-1].split("/")[0].split(":")[0]
        if host not in settings.ALLOWED_HOSTS:
            host = next((h for h in settings.ALLOWED_HOSTS if not h.startswith(".")), "testserver")
        c = Client(SERVER_NAME=host)
        r = c.get("/static/gestion/globe.js")
        return (OK if r.status_code == 200 else KO, f"HTTP {r.status_code}")

    # ------------------------------------------------------------------ 4. médias

    def section_medias(self):
        self.stdout.write(self.style.MIGRATE_HEADING("\n[4/6] Médias (publics / privés)"))
        s = "media"
        # Les dossiers privés doivent être HORS de MEDIA_ROOT...
        prives = {
            "MESSAGERIE (chat_media)": settings.CHAT_MEDIA_ROOT,
            "LIVRABLES (tache_media)": settings.TACHE_MEDIA_ROOT,
            "DOCUMENTS (private_media)": settings.PRIVATE_MEDIA_ROOT,
        }
        for nom, racine in prives.items():
            hors = settings.MEDIA_ROOT not in racine.parents and racine != settings.MEDIA_ROOT
            self.essaie(s, f"{nom} : hors de MEDIA_ROOT (jamais servi publiquement)", lambda racine=racine, hors=hors: (
                OK if hors else KO, str(racine)))
            self.essaie(s, f"{nom} : dossiers existants", lambda racine=racine: (
                OK if racine.exists() else KO, f"{racine.name}/"))
        # ... et seuls les dossiers d'images déclarés dans config.urls sont publics.
        self.essaie(s, "Routes médias : images publiques, documents privés", self._m_routes)

    def _m_routes(self):
        from config.urls import MEDIAS_PUBLICS

        publics = [f"/media/{dossier}/x.png" for dossier in MEDIAS_PUBLICS]
        prives = [
            "/media/societes/documents/x.pdf",
            "/media/clients/documents/x.pdf",
        ]
        manquants = []
        for url in publics + prives:
            try:
                resolve(url)
                routé = True
            except Resolver404:
                routé = False
            attendu = url in publics
            if routé != attendu:
                manquants.append(url)
        if manquants:
            return (KO, "routes incorrectes : " + ", ".join(manquants))
        return (OK, f"{len(publics)} dossiers d'images publics, {len(prives)} dossiers privés")

    # ------------------------------------------------------------------ 5. base de données

    def section_base(self):
        self.stdout.write(self.style.MIGRATE_HEADING("\n[5/6] Base de données"))
        s = "db"
        self.essaie(s, "Connexion à la base", lambda: self._db_connexion())
        self.essaie(s, "Migrations toutes appliquées", lambda: self._db_migrations())

    def _db_connexion(self):
        with db_connection.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
        nom = str(db_connection.settings_dict["NAME"] or "")
        return (OK, nom.split("/")[-1] if nom else "")

    def _db_migrations(self):
        executant = MigrationExecutor(db_connection)
        plan = executant.migration_plan(executant.loader.graph.leaf_nodes())
        return (OK if not plan else KO, "à jour" if not plan else f"{len(plan)} migration(s) non appliquée(s)")

    # ------------------------------------------------------------------ 6. check --deploy

    def section_check_deploy(self):
        self.stdout.write(self.style.MIGRATE_HEADING("\n[6/6] python manage.py check --deploy"))
        tampon = io.StringIO()
        try:
            call_command("check", "--deploy", stdout=tampon, stderr=tampon)
            sorties = tampon.getvalue().strip()
            self.resultats("deploy", "check --deploy sans erreur bloquante", OK if not sorties else SKIP, sorties or "aucun avertissement")
        except Exception as e:  # noqa: BLE001
            self.resultats("deploy", "check --deploy", KO, str(e))

    # ------------------------------------------------------------------ 7. site en ligne

    def section_site(self, base):
        self.stdout.write(self.style.MIGRATE_HEADING(f"\n[+] Site en ligne : {base}"))
        s = "http"
        self.essaie(s, "Page d'accueil répond", self._http, base + "/", 200)
        self.essaie(s, "Page de connexion /accounts/login/", self._http, base + "/accounts/login/", 200)
        self.essaie(s, "Fichier statique servi en ligne", self._http_statique, base)
        self.essaie(s, "Médias privés inaccessibles en ligne", self._http_prive, base)
        self.essaie(s, "En-tête de sécurité HSTS (si activé)", self._http_hsts, base)

    def _requete(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": "archi-verifier-production/1.0"})
        with urllib.request.urlopen(req, timeout=20) as rep:
            return rep

    def _http(self, url, attendu):
        rep = self._requete(url)
        return (OK if rep.status == attendu else KO, f"HTTP {rep.status}")

    def _http_statique(self, base):
        from django.contrib.staticfiles import finders

        fichier = finders.find("gestion/globe.js") or finders.find("unfold/css/styles.css")
        if not fichier:
            return (SKIP, "aucun fichier statique de référence")
        rel = str(fichier).split("static/")[-1]
        rep = self._requete(f"{base}/static/{rel}")
        return (OK if rep.status == 200 else KO, f"/static/{rel} → HTTP {rep.status}")

    def _http_prive(self, base):
        # Un document confidentiel ne doit PAS être servi publiquement en ligne.
        try:
            rep = self._requete(f"{base}/media/societes/documents/x.pdf")
            statut = rep.status
        except HTTPError as e:
            statut = e.code
        return (OK if statut in (403, 404) else KO, f"/media/societes/documents/… → HTTP {statut}")

    def _http_hsts(self, base):
        rep = self._requete(base + "/")
        hsts = rep.headers.get("Strict-Transport-Security")
        if settings.SECURE_HSTS_SECONDS:
            return (OK if hsts else KO, hsts or "HSTS activé dans .env mais absent de la réponse")
        return (SKIP, "SECURE_HSTS_SECONDS=0 (HSTS désactivé)" if not hsts else f"hsts={hsts}")