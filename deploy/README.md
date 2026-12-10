# Demande Dev deployment bundle

This bundle deploys the application on a single Ubuntu server with Docker Compose:

- `app`: Gunicorn/Flask application
- `db`: PostgreSQL 17
- `caddy`: HTTPS reverse proxy

PostgreSQL and the app are only reachable on the internal Docker network. Caddy exposes ports `80` and `443`.

## Requirements

- Ubuntu 22.04, 24.04 or 26.04
- Root or `sudo`
- Internet access for Docker image and package downloads
- A LAN IP address for the server
- Ports `80` and `443` available
- An Active Directory domain controller reachable over LDAPS (port `636`) or
  StartTLS (port `389`), with the `DemandeDev-Admin` and
  `DemandeDev-Developer` security groups
- The internal CA certificate used by the domain controller, when LDAPS uses a
  private CA
- Optional later: a DNS name pointing to the server for public HTTPS

Production has no local-password fallback. Prepare the AD settings and the
LDAPS CA file before the first login, as described in `DEPLOYMENT.md`.

## Install

Transfer the repository (or clone it with git) and run the installer once:

```bash
git clone https://github.com/YoussefEndo/demande-dev.git
cd demande-dev
sudo ./deploy/install.sh
```

The first run creates `deploy/.env`, generates the `SECRET_KEY` and PostgreSQL
password, creates `deploy/data/tls`, and **exits normally** with the list of AD
values to fill. This is a setup step, not a build failure.

Fill the Active Directory settings:

```bash
sudo nano deploy/.env
```

Copy the LDAPS CA file (if AD uses an internal PKI) **before** running again:

```bash
sudo cp /chemin/vers/root-ca.pem deploy/data/tls/
sudo chmod 644 deploy/data/tls/root-ca.pem
```

Set the container path in `deploy/.env`:

```dotenv
AD_CA_CERT_FILE=/app/instance/tls/root-ca.pem
```

Then run the installer again:

```bash
sudo ./deploy/install.sh
```

The installer validates the AD settings. With `AD_AUTH_ENABLED=1`, it refuses
to continue if `AD_SERVER`, `AD_BASE_DN`, or either group DN is missing, if the
LDAPS CA file is absent, or if `AD_CA_CERT_FILE` is not a path inside the
container (`/app/instance/tls/...`). It also warns when the host cannot resolve
the DC or open the LDAPS port.

If you prefer to create the environment file yourself, copy
`deploy/.env.production.example` to `deploy/.env`, replace every `CHANGE_ME`
value (including a random `SECRET_KEY` and PostgreSQL password), and fill the
AD settings before the first run.

The installer:

- installs Docker and the Compose plugin if needed
- starts the Docker daemon if it is installed but stopped
- generates `.env` with a new `SECRET_KEY` and PostgreSQL password
- uses the server's outgoing-route IP as `https://<LAN_IP>`
- creates `deploy/data/livrables`, `deploy/data/backups` and `deploy/data/tls`
- checks the AD CA, DNS and LDAPS reachability
- aborts with a clear message if ports 80/443 are already used by another service
- builds `demande-dev:latest` (the `deploy/` directory is excluded from the
  build context, so secrets and backups never enter the image)
- starts the stack and waits for `/health`, with a local fallback when DNS is
  not ready yet
- exports the Caddy internal root CA
- installs a daily backup cron job at `02:30`

At the end it prints the URL and the path to `deploy/caddy-root.crt`.

## Diagnose a deployment

If anything fails, run the read-only doctor:

```bash
sudo ./deploy/doctor.sh
```

It checks the OS, disk, Docker daemon, Compose plugin, `.dockerignore`, `.env`,
permissions, AD settings, CA file, DNS/LDAPS reachability, ports 80/443,
Compose validity, running containers, `/health`, the image and the backup cron.
It exits non-zero when a blocking problem is found.

## Access and certificate

Open:

```text
https://<LAN_IP>
```

The certificate is issued by Caddy's local CA. Browsers will warn until the CA is trusted. Install `deploy/caddy-root.crt` in the trust store of client devices.

If the detected IP is wrong, edit `deploy/.env`:

```dotenv
SITE_ADDRESS=https://<correct-address>
APP_BASE_URL=https://<correct-address>
```

Then restart:

```bash
sudo docker compose --env-file deploy/.env -f deploy/docker-compose.prod.yml up -d
```

## Firewall

If UFW is active, allow SSH first, then HTTP/HTTPS:

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

For LAN-only access, restrict `443` to the LAN subnet instead of allowing it globally.

## Migrate current data

On the current server, create a backup:

```bash
cd /home/maknrdev01/demande-dev
./venv/bin/flask --app run.py sauvegarde
```

Transfer the generated ZIP from `instance/backups/` to the new server, then run:

```bash
sudo ./deploy/restore-backup.sh /path/to/demande-dev-*.zip
```

The restore script stops the app and Caddy, restores PostgreSQL, restores the `livrables` files, and restarts the stack. It replaces the target database.

## Add a real domain later

1. Point the domain's DNS A/AAAA record to the server.
2. Open ports `80` and `443` publicly.
3. Edit `deploy/.env`:

```dotenv
SITE_ADDRESS=https://demandes.example.com
APP_BASE_URL=https://demandes.example.com
ACME_EMAIL=admin@example.com
CADDYFILE=./Caddyfile.public
```

4. Create the public Caddyfile:

```bash
cp deploy/Caddyfile.public.example deploy/Caddyfile.public
```

5. Restart Caddy:

```bash
sudo docker compose --env-file deploy/.env -f deploy/docker-compose.prod.yml up -d --force-recreate caddy
```

Caddy will obtain a trusted Let's Encrypt certificate automatically. The internal CA file is no longer needed by clients.

## Operations

```bash
sudo docker compose --env-file deploy/.env -f deploy/docker-compose.prod.yml ps
sudo docker compose --env-file deploy/.env -f deploy/docker-compose.prod.yml logs -f app caddy
sudo docker compose --env-file deploy/.env -f deploy/docker-compose.prod.yml restart app
```

Backups are written to `deploy/data/backups` daily at `02:30`, with 14 days retained. Copy them off the server regularly.

## Authentication

Local passwords are disabled in production by `ProductionConfig`. Enable Active
Directory with `AD_AUTH_ENABLED=1` and fill the `AD_*` values in `deploy/.env`
before the first login. The installer refuses to start with AD enabled and
missing server/DN settings, or a missing LDAPS CA file.

See `DEPLOYMENT.md` for group preparation, LDAPS certificates, role mapping and
troubleshooting.

To update the application, pull the new source and rerun the installer
(idempotent):

```bash
cd /path/to/demande-dev
git pull
sudo ./deploy/install.sh
```

`install.sh` rebuilds the image, recreates the containers and keeps
`deploy/.env` and the data volumes. Alembic migrations run automatically when
the app container starts.

## SMTP

SMTP is not configured in this bundle. Fill the `SMTP_*` values in `deploy/.env` when a relay is available, then restart `app`.

## Security notes

- Keep `deploy/.env` at mode `600`; it contains the database password and app secret.
- Keep `deploy` in `.dockerignore`; otherwise `.env`, the AD CA and backups are
  copied into the image and Docker builds can fail on root-owned files.
- PostgreSQL is not published on the host.
- Caddy is the only service exposed on `80/443`.
- The app container runs as UID `1000`; `deploy/data` must remain writable by that UID.
- Never run `docker compose down -v`: it deletes the PostgreSQL and Caddy volumes.
- For public deployment, use a real domain and trusted certificate instead of the internal CA.
- Run `sudo ./deploy/doctor.sh` after installation and after every update.
