# Production deployment and Active Directory guide

This guide covers a complete production deployment on Ubuntu with Docker
Compose, PostgreSQL, Caddy, and Active Directory authentication over LDAPS.

Adjust every example hostname, IP address, distinguished name, and password to
match your environment.

Default paths used below:

```text
Application: /home/maknrdev01/demande-dev
Deployment:  /home/maknrdev01/demande-dev/deploy
```

---

## Table of contents

1. [Prerequisites](#1-prerequisites)
2. [Prepare Active Directory](#2-prepare-active-directory)
3. [Prepare the LDAPS certificate](#3-prepare-the-ldaps-certificate)
4. [Configure the environment](#4-configure-the-environment)
5. [Deploy the stack](#5-deploy-the-stack)
6. [Validate AD and network connectivity](#6-validate-ad-and-network-connectivity)
7. [First login and role checks](#7-first-login-and-role-checks)
8. [Trust the Caddy certificate](#8-trust-the-caddy-certificate)
9. [Role changes and sessions](#9-role-changes-and-sessions)
10. [Backups and updates](#10-backups-and-updates)
11. [Troubleshooting](#11-troubleshooting)
12. [Security checklist](#12-security-checklist)

---

## 1. Prerequisites

Prepare these values before installation:

| Value | Example |
|---|---|
| AD DNS domain | `entreprise.local` |
| AD base DN | `DC=entreprise,DC=local` |
| Domain controller FQDN | `dc01.entreprise.local` |
| Admin security group DN | `CN=DemandeDev-Admin,OU=Groupes,DC=entreprise,DC=local` |
| Developer security group DN | `CN=DemandeDev-Developer,OU=Groupes,DC=entreprise,DC=local` |
| Service account DN, optional | `CN=svc_demandedev,OU=Services,DC=entreprise,DC=local` |
| Root CA file, if internal PKI | `entreprise-root-ca.pem` |
| Server IP or DNS name | `192.168.1.50` or `demandes.entreprise.local` |

Server requirements:

- Ubuntu 22.04, 24.04, or 26.04
- Root or `sudo`
- Internet access for Docker images and package installation
- Ports `80` and `443` available
- TCP `636` from the app server to the domain controller
- Working DNS resolution for the domain controller FQDN
- Synchronized clock
- At least one AD user in the admin security group
- A backup of any existing database

If the server must use AD DNS, verify resolution before deployment:

```bash
getent hosts dc01.entreprise.local
```

---

## 2. Prepare Active Directory

Run these commands on a domain-joined Windows machine with the Active Directory
PowerShell module.

```powershell
Import-Module ActiveDirectory

$domain = Get-ADDomain
$domain.DNSRoot
$domain.DistinguishedName
$domain.NetBIOSName

$domainDN = $domain.DistinguishedName
$groupOU  = "OU=Groupes,$domainDN"
```

Adapt `$groupOU` to your organization. The OU must already exist.

### Create the security groups

Use **Security** groups, not distribution groups. Nested security groups are
supported.

```powershell
New-ADGroup `
  -Name "DemandeDev-Admin" `
  -SamAccountName "DemandeDev-Admin" `
  -GroupScope Global `
  -GroupCategory Security `
  -Path $groupOU `
  -Description "Administrateurs de Demande Dev"

New-ADGroup `
  -Name "DemandeDev-Developer" `
  -SamAccountName "DemandeDev-Developer" `
  -GroupScope Global `
  -GroupCategory Security `
  -Path $groupOU `
  -Description "Developpeurs de Demande Dev"
```

Add users or nested groups:

```powershell
Add-ADGroupMember -Identity "DemandeDev-Admin" -Members "jdupont"
Add-ADGroupMember -Identity "DemandeDev-Developer" -Members "mmartin"

# Example nested group
Add-ADGroupMember -Identity "DemandeDev-Admin" -Members "GG-DemandeDev-Admins"
```

Do not put a user in both groups unless a conflict policy is intentionally
configured. The default is to deny access.

### Retrieve the distinguished names

```powershell
Get-ADGroup -Identity "DemandeDev-Admin" |
  Select-Object -ExpandProperty DistinguishedName

Get-ADGroup -Identity "DemandeDev-Developer" |
  Select-Object -ExpandProperty DistinguishedName
```

Copy these values into `AD_ADMIN_GROUP_DN` and
`AD_DEVELOPER_GROUP_DN`.

### Retrieve the domain controller FQDN

```powershell
Get-ADDomainController -Discover |
  Select-Object -ExpandProperty HostName
```

Use a DNS name that matches the LDAPS certificate. Do not use an IP address
unless the certificate contains that IP in its subject alternative names.

### Optional service account

A service account allows the application to re-read account status and group
membership periodically without asking the user to log in again.

Use least privilege:

- Prefer an existing dedicated service account.
- A standard user can usually read the required AD attributes.
- If AD is hardened, delegate read access on the relevant OU.
- Do not use Domain Admin.
- Do not use a personal interactive administrator account.
- Monitor password expiry.

Get its distinguished name:

```powershell
Get-ADUser -Identity "svc_demandedev" |
  Select-Object -ExpandProperty DistinguishedName
```

`AD_BIND_DN` must be a full distinguished name, not `DOMAIN\user`.

---

## 3. Prepare the LDAPS certificate

The recommended production configuration is LDAPS on port `636` with
certificate validation enabled.

If AD uses an internal Microsoft certificate authority, export the root CA.

On the CA server:

```powershell
certutil -ca.cert C:\Temp\entreprise-root-ca.cer
```

Copy the file to the Linux server and convert it to PEM if needed:

```bash
sudo mkdir -p /home/maknrdev01/demande-dev/deploy/data/tls
openssl x509 -inform DER \
  -in /tmp/entreprise-root-ca.cer \
  -out /home/maknrdev01/demande-dev/deploy/data/tls/entreprise-root-ca.pem
sudo chmod 644 /home/maknrdev01/demande-dev/deploy/data/tls/entreprise-root-ca.pem
```

If the certificate is already PEM, copy it directly.

The file must be readable by the container user, UID `1000`. Do not leave it
mode `600` owned by root.

Test LDAPS from the host:

```bash
openssl s_client \
  -connect dc01.entreprise.local:636 \
  -servername dc01.entreprise.local \
  -CAfile /home/maknrdev01/demande-dev/deploy/data/tls/entreprise-root-ca.pem \
  -verify_return_error </dev/null
```

Expected result:

```text
Verify return code: 0 (ok)
```

If the chain requires an intermediate certificate, concatenate the
intermediates and root into the same PEM file.

---

## 4. Configure the environment

Go to the repository:

```bash
cd /home/maknrdev01/demande-dev
```

For a first installation:

```bash
cp deploy/.env.production.example deploy/.env
chmod 600 deploy/.env
```

If `deploy/.env` already exists, edit it and do not overwrite it.

Generate secrets:

```bash
openssl rand -hex 32   # SECRET_KEY
openssl rand -hex 24   # POSTGRES_PASSWORD
```

Edit the file:

```bash
sudo nano deploy/.env
```

### Core production settings

```dotenv
APP_CONFIG=config.ProductionConfig
SECRET_KEY=<64-character-random-secret>

DATABASE_URL=postgresql+psycopg://demande_dev:<postgres-password>@db:5432/demande_dev
POSTGRES_DB=demande_dev
POSTGRES_USER=demande_dev
POSTGRES_PASSWORD=<postgres-password>

AUTO_CREATE_SCHEMA=0
INITIALISER_DONNEES=1
FLASK_DEBUG=0
TRUST_PROXY=1

APP_BASE_URL=https://192.168.1.50
SITE_ADDRESS=https://192.168.1.50

TLS_ENABLED=0
GUNICORN_BIND=0.0.0.0:8000
```

`TLS_ENABLED=0` is correct because Caddy terminates HTTPS. Do not expose the
Gunicorn port publicly.

### Active Directory settings

```dotenv
AD_AUTH_ENABLED=1
AD_SERVER=dc01.entreprise.local
AD_PORT=636
AD_USE_SSL=1
AD_USE_STARTTLS=0
AD_BASE_DN=DC=entreprise,DC=local
AD_DOMAIN=entreprise.local

AD_ADMIN_GROUP_DN='CN=DemandeDev-Admin,OU=Groupes,DC=entreprise,DC=local'
AD_DEVELOPER_GROUP_DN='CN=DemandeDev-Developer,OU=Groupes,DC=entreprise,DC=local'

AD_CONNECT_TIMEOUT=5
AD_RECEIVE_TIMEOUT=10
AD_USER_SEARCH_FILTER=(sAMAccountName={username})
AD_TLS_VALIDATE=1
AD_CA_CERT_FILE=/app/instance/tls/entreprise-root-ca.pem

# Optional but recommended
AD_BIND_DN='CN=svc_demandedev,OU=Services,DC=entreprise,DC=local'
AD_BIND_PASSWORD='<service-account-password>'

AD_GROUP_CONFLICT_POLICY=deny
AD_REVALIDATE_INTERVAL=300
AD_REVALIDATE_STRICT=0

LOCAL_AUTH_ENABLED=0

SESSION_COOKIE_HTTPONLY=true
SESSION_COOKIE_SECURE=true
SESSION_COOKIE_SAMESITE=Lax
SESSION_LIFETIME=8h
```

Important details:

- `AD_DOMAIN` is the UPN/DNS suffix used to build `username@domain` for plain
  usernames. It is not the base DN.
- `AD_BASE_DN` is normally the domain root distinguished name.
- `AD_ADMIN_GROUP_DN` and `AD_DEVELOPER_GROUP_DN` must be full DNs.
- `AD_BIND_DN` must be a full DN.
- `AD_USER_SEARCH_FILTER` must contain the `{username}` placeholder and no
  other named placeholder.
- Quote values containing spaces, `#`, or `$` with single quotes.
- Do not enable both `AD_USE_SSL=1` and `AD_USE_STARTTLS=1`.
- Keep `AD_TLS_VALIDATE=1` in production.
- Keep `LOCAL_AUTH_ENABLED=0`. Local passwords are disabled by
  `ProductionConfig` regardless.
- The CA path is inside the container, not the host path.

If LDAPS cannot be used and StartTLS is required:

```dotenv
AD_PORT=389
AD_USE_SSL=0
AD_USE_STARTTLS=1
AD_TLS_VALIDATE=1
```

### Check the configuration

```bash
grep -n "CHANGE_ME" deploy/.env
```

The installer aborts if any placeholder remains. Also verify that
`AD_SERVER` is not still `dc01.example.local`.

Validate Docker Compose parsing:

```bash
sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  config > /dev/null
```

---

## 5. Deploy the stack

From the repository root:

```bash
cd /home/maknrdev01/demande-dev
sudo ./deploy/install.sh
```

On the first run the installer creates `deploy/.env`, generates the secrets and
exits normally with the list of AD values still to fill. That is a setup step,
not a deployment failure. After filling `deploy/.env` and copying the CA file,
run the same command again.

The installer:

- installs Docker and Docker Compose if needed
- starts the Docker daemon if it is installed but stopped
- keeps an existing `deploy/.env`
- creates `deploy/data/livrables`, `deploy/data/backups`, and
  `deploy/data/tls` before validating the AD CA
- validates the AD values (server, base DN, group DNs, CA path and PEM format)
- warns when the host cannot resolve the DC or reach the LDAPS port
- aborts with a clear message when ports 80/443 are already in use by another service
- builds `demande-dev:latest` without copying `deploy/` into the image
- starts PostgreSQL, the Flask app, and Caddy
- runs Alembic migrations automatically through `docker-entrypoint.sh`
- waits for `/health`, including a fallback when the DNS name is not ready
- exports the Caddy internal root CA to `deploy/caddy-root.crt`
- installs the daily backup cron job at `02:30` and enables `cron`

If a step fails, run the read-only diagnostic:

```bash
sudo ./deploy/doctor.sh
```

Check container status:

```bash
sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  ps
```

Check health:

```bash
curl -ksS https://192.168.1.50/health
```

Expected result:

```json
{
  "status": "ok",
  "database": "ok"
}
```

Production hides technical details (`environment`, `migration`, `livrables`) from
non-loopback clients. To see them, run the check inside the app container:

```bash
sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  exec -T app curl -fsS http://127.0.0.1:8000/health
```

The migration revision must not be `non_initialisee`.

Follow startup logs:

```bash
sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  logs --tail=150 app
```

A healthy `/health` response does not prove that AD is configured correctly.
Always run the AD checks below.

---

## 6. Validate AD and network connectivity

### Validate required AD settings

```bash
sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  exec -T app python - <<'PY'
from app import create_app
from app.services.active_directory import ActiveDirectoryService

app = create_app()
service = ActiveDirectoryService(app.config)
service.validate_configuration()
print("AD configuration OK")
print("Server:", service.server)
print("Base DN:", service.base_dn)
print("Admin group:", service.admin_group_dn)
print("Developer group:", service.developer_group_dn)
PY
```

This validates presence and basic consistency of the settings. It does not
connect to AD.

### Test DNS and LDAPS from the app container

```bash
sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  exec -T app python - <<'PY'
import socket
import ssl

host = "dc01.entreprise.local"
port = 636
ca_file = "/app/instance/tls/entreprise-root-ca.pem"

print(socket.getaddrinfo(host, port))
context = ssl.create_default_context(cafile=ca_file)

with socket.create_connection((host, port), timeout=5) as raw:
    with context.wrap_socket(raw, server_hostname=host) as tls:
        print("LDAPS OK:", tls.version())
PY
```

Failure meanings:

- DNS error: Docker or host cannot resolve the DC.
- Connection timeout/refused: firewall, routing, or wrong port.
- TLS error: wrong CA path, incomplete chain, hostname mismatch, or expired
  certificate.

---

## 7. First login and role checks

The first login must use an AD account that is already a member of the admin
security group. There is no local production fallback and no local admin
bootstrap.

1. Open `https://192.168.1.50`.
2. Log in with the AD admin account.
3. The application creates the user automatically with `auth_source=AD`.
4. Open `/administration/utilisateurs` and verify the role.
5. Test one developer account and one requester account.

Role mapping:

| AD membership | Application role |
|---|---|
| Admin group | `ADMIN` |
| Developer group | `DEVELOPER` / stored internally as `DEVELOPPEUR` |
| Neither group | `DEMANDEUR` |
| Both groups | denied by default |

Verify the database:

```bash
sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  exec -T db sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
   -c "SELECT username, role, auth_source, ad_sam_account_name FROM users ORDER BY id;"'
```

Expected example:

```text
 username |    role     | auth_source | ad_sam_account_name
----------+-------------+-------------+---------------------
 jdupont  | ADMIN       | AD          | jdupont
 mmartin  | DEVELOPPEUR | AD          | mmartin
```

### Existing local users

An existing local account with the same username as an AD account is linked to
AD at first AD login. Its local password stops working and its role is replaced
by the AD-derived role.

Review existing users before deployment and ensure every production user has a
valid AD account.

### Admin behavior in AD mode

- Manual user creation is disabled.
- Local password reset is disabled.
- Role editing is disabled.
- Account activation/deactivation remains available.
- `create-user` and `seed-demo` CLI commands are blocked.

Manage users, roles, and passwords in Active Directory.

---

## 8. Trust the Caddy certificate

With the default LAN deployment, Caddy uses its own internal CA. Browsers show
a warning until the CA is trusted.

After installation, the root CA is available at:

```text
/home/maknrdev01/demande-dev/deploy/caddy-root.crt
```

Install this file in the trust store of client machines.

### Optional public DNS name

For a trusted public certificate:

1. Point the domain's DNS record to the server.
2. Open ports `80` and `443`.
3. Edit `deploy/.env`:

```dotenv
SITE_ADDRESS=https://demandes.entreprise.com
APP_BASE_URL=https://demandes.entreprise.com
ACME_EMAIL=admin@entreprise.com
CADDYFILE=./Caddyfile.public
```

4. Create the public Caddyfile:

```bash
cp deploy/Caddyfile.public.example deploy/Caddyfile.public
```

5. Recreate Caddy:

```bash
sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  up -d --force-recreate caddy
```

Caddy obtains a trusted certificate automatically.

---

## 9. Role changes and sessions

- Roles are recalculated on every successful AD login.
- With a service account, roles and account status are rechecked every
  `AD_REVALIDATE_INTERVAL` seconds.
- Without a service account, the role remains valid until the session expires.
- Default session lifetime is `8h`.
- A disabled, locked, expired, or deleted AD account revokes the session during
  revalidation.
- A user in both groups is denied by default.

Recommended production settings:

```dotenv
AD_BIND_DN='CN=svc_demandedev,OU=Services,DC=entreprise,DC=local'
AD_BIND_PASSWORD='<service-account-password>'
AD_REVALIDATE_INTERVAL=300
AD_REVALIDATE_STRICT=0
AD_GROUP_CONFLICT_POLICY=deny
SESSION_LIFETIME=8h
```

`AD_REVALIDATE_STRICT=0` means an AD outage does not immediately log everyone
out. With `AD_REVALIDATE_STRICT=1`, an AD outage also closes active sessions.

After changing environment variables, recreate the app:

```bash
sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  up -d --force-recreate app
```

AD group membership changes do not require an application restart.

Changing `AD_ADMIN_GROUP_DN` or `AD_DEVELOPER_GROUP_DN` does require an app
recreate.

---

## 10. Backups and updates

### Manual backup

```bash
sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  exec -T app flask --app run.py sauvegarde

ls -lh /home/maknrdev01/demande-dev/deploy/data/backups
```

Back up `deploy/.env` separately in a secure vault. It contains the database
password and service account password.

### Restore

```bash
sudo ./deploy/restore-backup.sh \
  /home/maknrdev01/demande-dev/deploy/data/backups/demande-dev-YYYYMMDD-HHMMSS.zip
```

The restore script replaces the PostgreSQL database and the delivered files.

### Update the application

```bash
cd /home/maknrdev01/demande-dev
git pull
sudo ./deploy/install.sh
```

The installer rebuilds `demande-dev:latest`, keeps `deploy/.env` and the data
directories, and recreates the containers. Alembic migrations run automatically
when the app container starts.

Check logs after every update:

```bash
sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  logs --tail=200 app
```

### Service operations

```bash
sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  restart app caddy

sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  logs -f app
```

---

## 11. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| App healthy but login returns 503 | `AD_AUTH_ENABLED=0`, or AD unreachable, DNS, firewall, TLS, or timeout | Set `AD_AUTH_ENABLED=1`, then run the AD validation and LDAPS tests |
| “Active Directory not correctly configured” | Missing `AD_SERVER`, base DN, group DNs, or invalid service account | Check `deploy/.env` and app logs |
| Correct AD password rejected | Wrong `AD_DOMAIN`, locked/disabled/expired account, wrong base DN | Try `DOMAIN\user` and `user@domain`; check account state |
| Admin user has no admin menu | Wrong admin group DN or user not in group | Recheck `Get-ADGroup`, membership, and log in again |
| User in both groups is denied | Default conflict policy is `deny` | Remove one membership or set the policy intentionally |
| TLS error | CA path wrong inside container, missing chain, hostname mismatch | Use `/app/instance/tls/...`, fix SAN, keep validation enabled |
| Container cannot resolve the DC | Docker DNS does not use AD DNS | Add AD DNS to the `app` service or fix the host resolver |
| Installer aborts with `CHANGE_ME` | Placeholders remain in `.env` | Replace all `CHANGE_ME` values |
| `error checking context: ... permission denied` during build | `deploy/` is not excluded from the build context and contains root-owned `600`/`700` files | Add `deploy` to `.dockerignore` and rebuild |
| `Cannot connect to the Docker daemon` | Docker is installed but stopped | `sudo systemctl enable --now docker` |
| `bind: address already in use` / Caddy restarts | nginx or apache already uses ports 80/443 | `sudo ss -ltnp \| grep -E ':(80\|443)\b'`, then free the ports |
| Installer times out on `/health` | `SITE_ADDRESS`/`APP_BASE_URL` uses the wrong interface or an unresolvable DNS name | Set both explicitly in `deploy/.env` |
| `AD_CA_CERT_FILE doit être un chemin DANS le conteneur` | A host path was used | Use `/app/instance/tls/<file>.pem` |
| Build takes several minutes at `pip install` | Slow or proxied access to PyPI/Docker Hub | Configure the proxy, check `df -h`, or build the image elsewhere |
| Browser certificate warning | Caddy internal CA is not trusted | Install `deploy/caddy-root.crt` on clients |
| Existing local user cannot log in | Local authentication is disabled in production | Authenticate the same username through AD |
| Role changes not reflected | No service account and session still valid | Wait for next login, configure revalidation, or shorten session lifetime |
| `AD_BIND_DN` is rejected | Used `DOMAIN\user` instead of a full DN | Use the value from `Get-ADUser ... DistinguishedName` |
| Service account password fails | Expired, disabled, or wrong password | Reset/re-enable the account and update `.env` |
| Dollar signs disappear from a password | Docker Compose interpolation | Single-quote the value in `.env` |

Filter AD-related logs:

```bash
sudo docker compose \
  --env-file deploy/.env \
  -f deploy/docker-compose.prod.yml \
  logs app | grep -Ei "AD|LDAP|authentification|habilitation"
```

---

## 12. Security checklist

- [ ] `deploy/.env` is mode `600`.
- [ ] `deploy` is listed in `.dockerignore`; the image does not contain `deploy/.env` or the CA.
- [ ] `sudo ./deploy/doctor.sh` reports 0 errors.
- [ ] `SECRET_KEY` is random and is not the development key.
- [ ] `LOCAL_AUTH_ENABLED=0`.
- [ ] `SESSION_COOKIE_SECURE=true`.
- [ ] `SESSION_COOKIE_HTTPONLY=true`.
- [ ] `SESSION_COOKIE_SAMESITE=Lax`.
- [ ] LDAPS is enabled with `AD_TLS_VALIDATE=1`.
- [ ] The internal CA file is readable by UID `1000`.
- [ ] The service account uses least privilege, not Domain Admin.
- [ ] The service account password is strong and rotation is planned.
- [ ] The admin group contains only intended administrators.
- [ ] No user is unintentionally in both role groups.
- [ ] Firewall allows only the app server to reach DC port `636`.
- [ ] App port `8000` is not exposed publicly.
- [ ] Caddy is the only service exposed on ports `80` and `443`.
- [ ] Backups are working and copied off the server.
- [ ] First admin login and all three role paths have been tested.
- [ ] `deploy/.env` is backed up securely outside the server.
