# Demande Dev

Application Flask de gestion des demandes de développement interne.

## Rôles

- `DEMANDEUR` : dépose et suit ses demandes, accepte les livraisons.
- `DEVELOPPEUR` : travaille sur les tâches et livrables qui lui sont assignés.
- `ADMIN` : gère les demandes, projets, équipes, tâches et livrables, ainsi que les utilisateurs, paramètres et journaux d'audit.

## Installation locale

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# éditer .env (SECRET_KEY, DATABASE_URL)
flask --app run.py db upgrade
python run.py
```

L'application est disponible sur http://127.0.0.1:5000.

## Tests

```bash
venv/bin/python -m pytest -q
venv/bin/python -m compileall -q app
```

## Docker

Développement local :

```bash
cp .env.example .env
docker compose up --build
```

L'application écoute sur `http://localhost:8000` (port modifiable via `APP_PORT`).
Les conteneurs utilisent un réseau bridge et ne partagent pas le réseau de l'hôte.

Déploiement production (Docker Compose, PostgreSQL, Caddy, HTTPS) :

```bash
git clone https://github.com/YoussefEndo/demande-dev.git
cd demande-dev
sudo ./deploy/install.sh     # génère deploy/.env puis s'arrête
sudo nano deploy/.env        # renseigner Active Directory
sudo ./deploy/install.sh     # construit l'image et démarre la stack
```

Voir `deploy/README.md` pour l'installation détaillée, `deploy/DEPLOYMENT.md`
pour Active Directory, et `sudo ./deploy/doctor.sh` pour diagnostiquer un
déploiement.

## Sauvegarde

Les sauvegardes sont gérées par la CLI :

```bash
flask --app run.py sauvegarde --dossier ./backups --garder 14
```

## Authentification Active Directory

Désactivée par défaut en développement (`AD_AUTH_ENABLED=0`). Renseigner les
variables `AD_*` dans `.env` pour l'activer ; l'inscription locale est alors
masquée. En production, Active Directory est obligatoire : les mots de passe
locaux sont toujours refusés.

Après activation :
- l'authentification utilise LDAPS ou StartTLS (jamais de LDAP en clair) ;
- le rôle est déduit des groupes AD (`ADMIN`, `DEVELOPPEUR`, sinon `DEMANDEUR`) ;
- les sessions sont revalidées toutes les `AD_REVALIDATE_INTERVAL` secondes ;
- `LOCAL_AUTH_ENABLED=0` en production : les mots de passe locaux sont refusés.

Consulter `deploy/DEPLOYMENT.md` pour la préparation des groupes AD, du
certificat LDAPS et la validation de bout en bout.

## Notes de production

- Utiliser une `SECRET_KEY` forte et `SESSION_COOKIE_SECURE=1`.
- `memory://` pour le rate limiting est par processus ; utiliser Redis pour plusieurs workers.
- Exécuter `flask db upgrade` à chaque déploiement.
- En production, `LOCAL_AUTH_ENABLED` est forcé à `false` par `ProductionConfig`.
