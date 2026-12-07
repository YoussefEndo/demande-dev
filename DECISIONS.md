# Décisions de refactorisation

## Fusion des rôles métier et administration

- `DEMANDEUR` : données propres.
- `DEVELOPPEUR` : travail qui lui est assigné.
- `ADMIN` : workflow métier complet (analyse, conversion, statuts projet, équipes,
  tâches, validation des livrables et commentaires) et administration technique
  (utilisateurs, paramètres et audit).

Les anciens comptes `RESPONSABLE_IT` sont convertis en `ADMIN` par une migration
de données; les comptes et leurs identifiants sont conservés.

## Active Directory

- `Role.DEVELOPER` est un alias de `Role.DEVELOPPEUR` pour compatibilité avec le connecteur AD.
- Les comptes AD ont un mot de passe inutilisable (`password_hash` préfixé par `!`) et `auth_source = AUTH_SOURCE_AD`.
- L'inscription locale est désactivée quand `AD_AUTH_ENABLED` est actif.
- En production, `LOCAL_AUTH_ENABLED` est toujours `false` : l'annuaire est le
  seul moyen de connexion et aucun compte administrateur local n'est créé.
- Les sessions AD sont revalidées toutes les `AD_REVALIDATE_INTERVAL` secondes.
  Une indisponibilité de l'annuaire ne déconnecte pas les utilisateurs sauf si
  `AD_REVALIDATE_STRICT=1`.

## Déploiement

- Le développement et la production utilisent un réseau Docker bridge. Aucun
  conteneur ne partage le réseau de l'hôte.
- En production, Caddy termine HTTPS sur les ports 80/443 et relaie vers
  Gunicorn en HTTP sur le réseau interne. `TLS_ENABLED=0` dans ce cas.
- `docker-entrypoint.sh` applique `flask db upgrade` à chaque démarrage. Les
  migrations sont idempotentes et protégées par le healthcheck du conteneur.
- Les fichiers déposés et les sauvegardes sont écrits dans des volumes montés
  appartenant à l'UID 1000 (utilisateur non privilégié du conteneur).
- Le rate limiting `memory://` est propre à chaque processus. Pour plusieurs
  workers Gunicorn, utiliser un stockage partagé (Redis) ou un seul worker.