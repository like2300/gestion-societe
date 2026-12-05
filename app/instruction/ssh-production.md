# Accès SSH au serveur de production

## Serveur

- Hôte : `ssh-appsfortesting.alwaysdata.net`
- Utilisateur : `appsfortesting`
- Dossier personnel : `/home/appsfortesting/`
- Application : `/home/appsfortesting/app/`
- Log uWSGI : `/home/appsfortesting/admin/logs/uwsgi/1109354.log`

## Clé SSH autorisée

La clé reste autorisée sur le serveur. Ne la supprimez pas pendant le travail.

- Clé privée sur cette machine : `/home/omerlinks/.ssh/id_ed25519_opencode`
- Clé publique :
  `ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIIhkNTeJ5efL1VH8hYewHKnerT2iKpL5K0SnL4pVd3hq opencode-diag-2026-12-05`
- Empreinte : `SHA256:9MC50Mb/px4oQ5mLqALTKhE0+/wugpadH1QibcVC75s`
- Annotation dans l'admin : `opencode-diag-2026-12-05`
- ID de la clé dans l'admin : `7184`

Ne mettez jamais la clé privée dans le dépôt Git. Mettez seulement la clé publique dans ce fichier.

## Connexion

1. Ouvrez un terminal.
2. Lancez cette commande :

```bash
ssh -i ~/.ssh/id_ed25519_opencode appsfortesting@ssh-appsfortesting.alwaysdata.net
```

3. Vérifiez l'invite de commande : `appsfortesting@…`.

Un autre agent de codage sur cette machine utilise la même commande. Aucun mot de passe n'est nécessaire.

## Si l'agent de codage change de machine

1. Créez une paire de clés sur la nouvelle machine.
2. Ouvrez la page des clés SSH :
   `https://admin.alwaysdata.com/account/ssh/565306/key/add/`
3. Collez la clé publique de la nouvelle machine.
4. Ajoutez une annotation avec la date et le nom de l'agent.
5. Testez la connexion avec la nouvelle clé.
6. Supprimez l'ancienne clé seulement après un test réussi.

## Suppression de la clé

1. Ouvrez :
   `https://admin.alwaysdata.com/account/ssh/565306/key/7184/delete/`
2. Confirmez la suppression.
3. Supprimez la clé privée locale si elle ne sert plus.

## Contrôles utiles

1. Voir les erreurs uWSGI :

```bash
grep -iE "traceback|error|smtp" ~/admin/logs/uwsgi/1109354.log | tail -30
```

2. Voir la configuration des e-mails :

```bash
cd ~/app && venv/bin/python manage.py shell -c "from django.conf import settings; print(settings.EMAIL_BACKEND, settings.DEFAULT_FROM_EMAIL)"
```

3. Tester la connexion SMTP et envoyer un e-mail :

```bash
cd ~/app && venv/bin/python manage.py verifier_production --smtp --email vous@exemple.com
```

4. Vérifier une image de société en production :

```bash
curl -I https://appsfortesting.alwaysdata.net/media/societes/logos/hope-e526e259.png
```
