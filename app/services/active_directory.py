"""Active Directory authentication and group-to-role resolution.

The module deliberately isolates all LDAP concerns from the Flask routes so
that authentication can be unit tested with fake connections and so that no
credential is ever kept beyond the lifetime of a login request.
"""

from __future__ import annotations

import re
import socket
import ssl
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable

from app.models import Role

try:  # pragma: no cover - exercised when ldap3 is missing at runtime
    from ldap3 import BASE, NONE, SIMPLE, SUBTREE, Connection, Server, Tls
    from ldap3.core import exceptions as ldap_exceptions
    from ldap3.utils.conv import escape_filter_chars

    LDAP3_DISPONIBLE = True
except ImportError:  # pragma: no cover
    BASE = NONE = SIMPLE = SUBTREE = None
    Connection = Server = Tls = None
    ldap_exceptions = None
    escape_filter_chars = None
    LDAP3_DISPONIBLE = False


SAM_ACCOUNT_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
CONFLICT_POLICIES_ADMIN = {"admin", "admin_wins", "privileged"}
CONFLICT_POLICIES_DEVELOPER = {"developer", "developpeur", "developer_wins"}
CONFLICT_POLICIES_DENY = {"deny", "refuse", "denied", "none"}

USER_ATTRIBUTES = [
    "sAMAccountName",
    "displayName",
    "cn",
    "mail",
    "userPrincipalName",
    "distinguishedName",
    "userAccountControl",
    "lockoutTime",
    "accountExpires",
    "memberOf",
    "objectSid",
    "primaryGroupID",
]

GROUP_ATTRIBUTES = [
    "objectSid",
    "distinguishedName",
    "sAMAccountName",
    "primaryGroupToken",
]

ACCOUNT_DISABLED_FLAG = 0x2
ACCOUNT_LOCKED_FLAG = 0x10
FILETIME_MAX = 9223372036854775807


class ADError(Exception):
    """Base class for controlled Active Directory failures."""

    public_message = "L'authentification est momentanément indisponible."


class ADConfigurationError(ADError):
    public_message = "Le service d'authentification n'est pas correctement configuré."


class ADAuthenticationError(ADError):
    public_message = "Identifiant ou mot de passe incorrect."


class ADInvalidCredentialsError(ADAuthenticationError):
    pass


class ADAccountDisabledError(ADAuthenticationError):
    pass


class ADAccountLockedError(ADAuthenticationError):
    pass


class ADPasswordExpiredError(ADAuthenticationError):
    pass


class ADGroupConflictError(ADAuthenticationError):
    public_message = "Votre compte ne dispose pas d'une habilitation valide."


class ADIdentityError(ADAuthenticationError):
    pass


class ADMissingAttributeError(ADIdentityError):
    pass


class ADUnavailableError(ADError):
    public_message = "Le service d'authentification est momentanément indisponible."


class ADTimeoutError(ADUnavailableError):
    pass


# Short aliases kept for integrations/tests that use a different vocabulary.
ActiveDirectoryError = ADError
LDAPUnavailableError = ADUnavailableError
LDAPTimeoutError = ADTimeoutError


@dataclass(frozen=True)
class ADIdentity:
    username: str
    sam_account_name: str
    display_name: str
    email: str
    distinguished_name: str
    role: str
    group_dns: tuple[str, ...] = field(default_factory=tuple)
    object_sid: str = ""
    enabled: bool = True


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]


def _entry_value(entry: Any, name: str, default: Any = None) -> Any:
    """Read an attribute from an ldap3 Entry or from a mapping used in tests."""
    if entry is None:
        return default
    try:
        attribute = entry[name]
        value = getattr(attribute, "value", attribute)
    except Exception:
        try:
            if hasattr(entry, "get"):
                value = entry.get(name, default)
            else:
                value = getattr(entry, name, default)
        except Exception:
            return default
    if value is None:
        return default
    if isinstance(value, (list, tuple)) and len(value) == 1:
        return value[0]
    return value


def _entry_dn(entry: Any) -> str:
    dn = _entry_value(entry, "distinguishedName")
    if not dn:
        dn = getattr(entry, "entry_dn", "") or getattr(entry, "dn", "")
    return str(dn or "")


def _normalize_dn(dn: Any) -> str:
    return str(dn or "").strip().lower()


def _normalize_sid(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).hex()
    return str(value).strip().lower()


def _filetime_to_datetime(value: Any) -> datetime | None:
    try:
        ticks = int(value)
    except (TypeError, ValueError):
        return None
    if ticks <= 0 or ticks >= FILETIME_MAX:
        return None
    try:
        return datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(
            microseconds=ticks // 10
        )
    except (OverflowError, ValueError):
        return None


def _is_timeout_message(message: str) -> bool:
    texte = (message or "").lower()
    return "timed out" in texte or "timeout" in texte or "time-out" in texte


class ActiveDirectoryService:
    """Authenticate a user and resolve the application role from AD groups."""

    def __init__(self, config: Any, connection_factory: Callable | None = None):
        self.config = config
        self._connection_factory = connection_factory
        self.server = str(self._get("AD_SERVER", "") or "").strip()
        self.port = int(self._get("AD_PORT", 636) or 636)
        self.use_ssl = bool(self._get("AD_USE_SSL", True))
        self.use_starttls = bool(self._get("AD_USE_STARTTLS", False))
        self.base_dn = str(self._get("AD_BASE_DN", "") or "").strip()
        self.domain = str(self._get("AD_DOMAIN", "") or "").strip()
        self.admin_group_dn = str(self._get("AD_ADMIN_GROUP_DN", "") or "").strip()
        self.developer_group_dn = str(
            self._get("AD_DEVELOPER_GROUP_DN", "") or ""
        ).strip()
        self.connect_timeout = float(self._get("AD_CONNECT_TIMEOUT", 5) or 5)
        self.receive_timeout = float(self._get("AD_RECEIVE_TIMEOUT", 10) or 10)
        self.user_search_filter = str(
            self._get("AD_USER_SEARCH_FILTER", "(sAMAccountName={username})")
            or "(sAMAccountName={username})"
        )
        self.tls_validate = bool(self._get("AD_TLS_VALIDATE", True))
        self.ca_cert_file = str(self._get("AD_CA_CERT_FILE", "") or "").strip()
        self.bind_dn = str(self._get("AD_BIND_DN", "") or "").strip()
        self.bind_password = self._get("AD_BIND_PASSWORD", "") or ""
        self.conflict_policy = str(
            self._get("AD_GROUP_CONFLICT_POLICY", "deny") or "deny"
        ).strip().lower()

    def _get(self, name: str, default: Any = None) -> Any:
        if hasattr(self.config, "get"):
            return self.config.get(name, default)
        return getattr(self.config, name, default)

    # -- Public API -------------------------------------------------------
    def validate_configuration(self) -> None:
        if not LDAP3_DISPONIBLE:
            raise ADConfigurationError(
                "La dépendance ldap3 est absente. Installez les dépendances de l'application."
            )
        manquants = [
            nom
            for nom, valeur in (
                ("AD_SERVER", self.server),
                ("AD_BASE_DN", self.base_dn),
                ("AD_ADMIN_GROUP_DN", self.admin_group_dn),
                ("AD_DEVELOPER_GROUP_DN", self.developer_group_dn),
            )
            if not valeur
        ]
        if manquants:
            raise ADConfigurationError(
                "Configuration Active Directory incomplète : " + ", ".join(manquants)
            )
        if self.connect_timeout <= 0 or self.receive_timeout <= 0:
            raise ADConfigurationError(
                "AD_CONNECT_TIMEOUT et AD_RECEIVE_TIMEOUT doivent être positifs."
            )
        if not self.use_ssl and not self.use_starttls:
            raise ADConfigurationError(
                "Activez AD_USE_SSL ou AD_USE_STARTTLS : le LDAP en clair est refusé."
            )
        if self.use_ssl and self.use_starttls:
            raise ADConfigurationError(
                "AD_USE_SSL et AD_USE_STARTTLS sont exclusifs."
            )
        if self.conflict_policy not in (
            CONFLICT_POLICIES_ADMIN
            | CONFLICT_POLICIES_DEVELOPER
            | CONFLICT_POLICIES_DENY
        ):
            raise ADConfigurationError(
                "AD_GROUP_CONFLICT_POLICY doit valoir deny, admin ou developer."
            )
        if "{username}" not in self.user_search_filter:
            raise ADConfigurationError(
                "AD_USER_SEARCH_FILTER doit contenir le paramètre {username}."
            )
        try:
            self.user_search_filter.format(username="test")
        except (KeyError, IndexError, ValueError) as erreur:
            raise ADConfigurationError(
                "AD_USER_SEARCH_FILTER doit contenir uniquement {username}."
            ) from erreur

    def authenticate(self, username: str, password: str) -> ADIdentity:
        self.validate_configuration()
        sam = self._extract_sam(username)
        if not sam or not password:
            raise ADInvalidCredentialsError("Identifiant ou mot de passe vide.")
        if not SAM_ACCOUNT_RE.match(sam):
            raise ADInvalidCredentialsError("Identifiant invalide.")

        connexion = self._bind_user(username, password)
        try:
            entry = self._find_user(connexion, sam)
            self._assert_account_enabled(entry)
            role, groupes = self._resolve_role(connexion, entry)
            return self._build_identity(entry, role, groupes)
        finally:
            self._unbind(connexion)

    def revalidate(self, sam_account_name: str) -> ADIdentity | None:
        """Re-read account status and groups using the optional service account.

        Returns ``None`` when no service account is configured: in that mode the
        role is refreshed at the next interactive login instead.
        """
        if not self.bind_dn or not self.bind_password:
            return None
        self.validate_configuration()
        connexion = self._bind_service_account()
        try:
            entry = self._find_user(connexion, sam_account_name)
            self._assert_account_enabled(entry)
            role, groupes = self._resolve_role(connexion, entry)
            return self._build_identity(entry, role, groupes)
        finally:
            self._unbind(connexion)

    def resolve_role(self, admin_member: bool, developer_member: bool) -> str:
        if admin_member and developer_member:
            if self.conflict_policy in CONFLICT_POLICIES_ADMIN:
                return Role.ADMIN
            if self.conflict_policy in CONFLICT_POLICIES_DEVELOPER:
                return Role.DEVELOPER
            raise ADGroupConflictError(
                "L'utilisateur appartient aux groupes ADMIN et DEVELOPER."
            )
        if admin_member:
            return Role.ADMIN
        if developer_member:
            return Role.DEVELOPER
        return Role.DEMANDEUR

    # -- Connection helpers ----------------------------------------------
    def _default_connection(self, user: str, password: str):
        if not LDAP3_DISPONIBLE:  # pragma: no cover
            raise ADConfigurationError("ldap3 n'est pas installé.")
        validate = ssl.CERT_REQUIRED if self.tls_validate else ssl.CERT_NONE
        try:
            tls = Tls(
                validate=validate,
                ca_certs_file=self.ca_cert_file or None,
            )
            server = Server(
                self.server,
                port=self.port,
                use_ssl=self.use_ssl,
                connect_timeout=self.connect_timeout,
                tls=tls,
                get_info=NONE,
            )
            return Connection(
                server,
                user=user,
                password=password,
                authentication=SIMPLE,
                receive_timeout=self.receive_timeout,
                auto_bind=False,
                raise_exceptions=False,
                read_only=True,
            )
        except (ldap_exceptions.LDAPException, OSError, ValueError) as erreur:
            raise self._map_exception(erreur) from erreur

    def _create_connection(self, user: str, password: str):
        if self._connection_factory is not None:
            return self._connection_factory(user, password)
        return self._default_connection(user, password)

    def _bind_user(self, username: str, password: str):
        bind_user = username.strip()
        if (
            self.domain
            and "\\" not in bind_user
            and "@" not in bind_user
            and "=" not in bind_user
        ):
            bind_user = f"{bind_user}@{self.domain}"
        return self._bind(bind_user, password, service_account=False)

    def _bind_service_account(self):
        return self._bind(
            self.bind_dn, self.bind_password, service_account=True
        )

    def _bind(self, bind_user: str, password: str, *, service_account: bool):
        try:
            connexion = self._create_connection(bind_user, password)
        except ADError:
            raise
        except Exception as erreur:  # pragma: no cover - defensive
            raise self._map_exception(erreur) from erreur
        try:
            if self.use_starttls and not self.use_ssl:
                if not getattr(connexion, "open")() or not getattr(
                    connexion, "start_tls"
                )():
                    raise self._result_error(
                        getattr(connexion, "result", None),
                        service_account=service_account,
                    )
            if not connexion.bind():
                raise self._result_error(
                    getattr(connexion, "result", None),
                    service_account=service_account,
                )
        except ADError:
            self._unbind(connexion)
            raise
        except Exception as erreur:
            self._unbind(connexion)
            raise self._map_exception(erreur) from erreur
        return connexion

    def _unbind(self, connexion: Any) -> None:
        try:
            connexion.unbind()
        except Exception:
            pass

    def _result_error(
        self, result: dict | None, *, service_account: bool = False
    ) -> ADError:
        result = result or {}
        code = result.get("result")
        description = str(result.get("description") or "")
        message = str(result.get("message") or "")
        sub_code = self._ad_sub_code(message) or self._ad_sub_code(description)

        if code in (3, 4):
            return ADTimeoutError("Délai LDAP dépassé.")
        if code in (51, 52, 53):
            return ADUnavailableError("Serveur LDAP indisponible.")
        if sub_code == "533":
            return ADAccountDisabledError("Compte Active Directory désactivé.")
        if sub_code == "701":
            return ADAccountDisabledError("Compte Active Directory expiré.")
        if sub_code == "775":
            return ADAccountLockedError("Compte Active Directory verrouillé.")
        if sub_code in {"532", "773"}:
            return ADPasswordExpiredError(
                "Mot de passe Active Directory expiré ou à changer."
            )
        if sub_code in {"525", "52e", "530", "531"} or code == 49:
            if service_account:
                return ADConfigurationError(
                    "Le compte de service Active Directory est invalide."
                )
            return ADInvalidCredentialsError("Identifiants Active Directory invalides.")
        if code == 8:
            return ADConfigurationError(
                "Le serveur LDAP exige une connexion sécurisée."
            )
        if code == 32:
            return ADConfigurationError("AD_BASE_DN est introuvable.")
        return ADUnavailableError(
            f"Échec LDAP ({description or code or 'inconnu'})."
        )

    @staticmethod
    def _ad_sub_code(message: str) -> str | None:
        correspondance = re.search(r"data\s+([0-9a-fA-F]{3})", message or "")
        return correspondance.group(1).lower() if correspondance else None

    def _map_exception(self, erreur: Exception) -> ADError:
        if isinstance(erreur, ADError):
            return erreur
        if isinstance(erreur, (socket.timeout, TimeoutError)):
            return ADTimeoutError("Délai LDAP dépassé.")
        if ldap_exceptions is not None:
            if isinstance(erreur, ldap_exceptions.LDAPResponseTimeoutError):
                return ADTimeoutError("Délai LDAP dépassé.")
            if isinstance(erreur, ldap_exceptions.LDAPInvalidCredentialsResult):
                return ADInvalidCredentialsError(
                    "Identifiants Active Directory invalides."
                )
            if isinstance(erreur, ldap_exceptions.LDAPOperationResult):
                return self._result_error(
                    {"result": erreur.result, "description": erreur.description}
                )
            if isinstance(
                erreur,
                (
                    ldap_exceptions.LDAPSocketOpenError,
                    ldap_exceptions.LDAPSocketReceiveError,
                    ldap_exceptions.LDAPSocketSendError,
                    ldap_exceptions.LDAPSessionTerminatedByServerError,
                    ldap_exceptions.LDAPCommunicationError,
                ),
            ):
                if _is_timeout_message(str(erreur)):
                    return ADTimeoutError("Délai LDAP dépassé.")
                return ADUnavailableError("Serveur LDAP indisponible.")
            if isinstance(
                erreur,
                (
                    ldap_exceptions.LDAPConfigurationError,
                    ldap_exceptions.LDAPSSLConfigurationError,
                    ldap_exceptions.LDAPInvalidServerError,
                ),
            ):
                return ADConfigurationError(str(erreur))
        if _is_timeout_message(str(erreur)):
            return ADTimeoutError("Délai LDAP dépassé.")
        return ADUnavailableError("Serveur LDAP indisponible.")

    # -- Directory operations --------------------------------------------
    def _search(self, connexion: Any, *args, **kwargs):
        try:
            return bool(connexion.search(*args, **kwargs))
        except ADError:
            raise
        except Exception as erreur:
            raise self._map_exception(erreur) from erreur

    def _find_user(self, connexion: Any, sam: str):
        try:
            filtre = self.user_search_filter.format(
                username=escape_filter_chars(sam) if escape_filter_chars else sam
            )
        except (KeyError, IndexError, ValueError) as erreur:
            raise ADConfigurationError(
                "AD_USER_SEARCH_FILTER doit contenir uniquement {username}."
            ) from erreur
        self._search(
            connexion,
            self.base_dn,
            filtre,
            search_scope=SUBTREE,
            attributes=USER_ATTRIBUTES,
            size_limit=2,
        )
        entrees = list(getattr(connexion, "entries", []) or [])
        if not entrees:
            result = getattr(connexion, "result", None) or {}
            if result.get("result") not in (None, 0):
                raise self._result_error(result)
            raise ADInvalidCredentialsError("Compte Active Directory introuvable.")
        if len(entrees) > 1:
            raise ADIdentityError("Plusieurs comptes Active Directory correspondent.")
        return entrees[0]

    def _assert_account_enabled(self, entry: Any) -> None:
        dn = _entry_dn(entry)
        sam = _entry_value(entry, "sAMAccountName")
        if not dn or not sam:
            raise ADMissingAttributeError(
                "Le compte Active Directory ne contient pas les attributs requis."
            )

        try:
            uac = int(_entry_value(entry, "userAccountControl", 0) or 0)
        except (TypeError, ValueError):
            uac = 0
        if uac & ACCOUNT_DISABLED_FLAG or uac & ACCOUNT_LOCKED_FLAG:
            raise ADAccountDisabledError("Compte Active Directory désactivé ou verrouillé.")

        try:
            lockout = int(_entry_value(entry, "lockoutTime", 0) or 0)
        except (TypeError, ValueError):
            lockout = 0
        if lockout > 0:
            raise ADAccountLockedError("Compte Active Directory verrouillé.")

        expiration = _filetime_to_datetime(_entry_value(entry, "accountExpires"))
        if expiration is not None and expiration <= datetime.now(timezone.utc):
            raise ADAccountDisabledError("Compte Active Directory expiré.")

    def _resolve_role(self, connexion: Any, entry: Any) -> tuple[str, tuple[str, ...]]:
        groupes: dict[str, str] = {}
        if self.admin_group_dn:
            groupes[Role.ADMIN] = self.admin_group_dn
        if self.developer_group_dn:
            groupes[Role.DEVELOPER] = self.developer_group_dn

        correspondances: set[str] = set()
        membres_token = self._token_groups(connexion, entry)
        if membres_token is not None:
            groupes_sans_sid: dict[str, str] = {}
            sid_lus = False
            for role, dn in groupes.items():
                sid_groupe = self._group_sid(connexion, dn)
                if sid_groupe:
                    sid_lus = True
                    if sid_groupe in membres_token:
                        correspondances.add(role)
                else:
                    groupes_sans_sid[role] = dn
            if not sid_lus:
                # tokenGroups could not be cross-checked at all: fall back to
                # DN based checks for every configured group.
                correspondances = self._dn_membership(connexion, entry, groupes)
            elif groupes_sans_sid:
                # Only the groups whose SID was unreadable need a DN fallback;
                # keep the matches already obtained from tokenGroups.
                correspondances |= self._dn_membership(
                    connexion, entry, groupes_sans_sid
                )
        else:
            # tokenGroups is unavailable: use memberOf, primary group and the
            # recursive AD matching rule.
            correspondances = self._dn_membership(connexion, entry, groupes)

        role = self.resolve_role(
            Role.ADMIN in correspondances, Role.DEVELOPER in correspondances
        )
        return role, tuple(groupes[role_correspondant] for role_correspondant in correspondances)

    def _token_groups(self, connexion: Any, entry: Any) -> set[str] | None:
        dn = _entry_dn(entry)
        if not dn:
            return None
        self._search(
            connexion,
            dn,
            "(objectClass=*)",
            search_scope=BASE,
            attributes=["tokenGroups"],
            size_limit=1,
        )
        entrees = list(getattr(connexion, "entries", []) or [])
        if not entrees:
            return None
        valeur = _entry_value(entrees[0], "tokenGroups")
        if valeur is None:
            return None
        return {_normalize_sid(element) for element in _as_list(valeur) if element}

    def _group_sid(self, connexion: Any, group_dn: str) -> str:
        self._search(
            connexion,
            group_dn,
            "(objectClass=*)",
            search_scope=BASE,
            attributes=GROUP_ATTRIBUTES,
            size_limit=1,
        )
        entrees = list(getattr(connexion, "entries", []) or [])
        if not entrees:
            return ""
        return _normalize_sid(_entry_value(entrees[0], "objectSid"))

    def _dn_membership(
        self, connexion: Any, entry: Any, groupes: dict[str, str]
    ) -> set[str]:
        correspondances: set[str] = set()
        member_of = {
            _normalize_dn(dn)
            for dn in _as_list(_entry_value(entry, "memberOf", []))
            if dn
        }
        dn_utilisateur = _entry_dn(entry)
        try:
            groupe_primaire = int(_entry_value(entry, "primaryGroupID", 0) or 0)
        except (TypeError, ValueError):
            groupe_primaire = 0

        for role, dn_groupe in groupes.items():
            dn_normalise = _normalize_dn(dn_groupe)
            if dn_normalise and dn_normalise in member_of:
                correspondances.add(role)
                continue
            if self._primary_group_matches(connexion, dn_groupe, groupe_primaire):
                correspondances.add(role)
                continue
            if dn_utilisateur and self._nested_member(
                connexion, dn_groupe, dn_utilisateur
            ):
                correspondances.add(role)
        return correspondances

    def _primary_group_matches(
        self, connexion: Any, group_dn: str, primary_group_id: int
    ) -> bool:
        if not primary_group_id:
            return False
        self._search(
            connexion,
            group_dn,
            "(objectClass=*)",
            search_scope=BASE,
            attributes=GROUP_ATTRIBUTES,
            size_limit=1,
        )
        entrees = list(getattr(connexion, "entries", []) or [])
        if not entrees:
            return False
        try:
            jeton = int(_entry_value(entrees[0], "primaryGroupToken", 0) or 0)
        except (TypeError, ValueError):
            return False
        return jeton == primary_group_id

    def _nested_member(self, connexion: Any, group_dn: str, user_dn: str) -> bool:
        filtre = (
            "(member:1.2.840.113556.1.4.1941:="
            + (escape_filter_chars(user_dn) if escape_filter_chars else user_dn)
            + ")"
        )
        self._search(
            connexion,
            group_dn,
            filtre,
            search_scope=BASE,
            attributes=["distinguishedName"],
            size_limit=1,
        )
        return bool(list(getattr(connexion, "entries", []) or []))

    def _build_identity(
        self, entry: Any, role: str, groupes: tuple[str, ...]
    ) -> ADIdentity:
        sam = str(_entry_value(entry, "sAMAccountName") or "").strip()
        dn = _entry_dn(entry)
        if not sam or not dn:
            raise ADMissingAttributeError(
                "Le compte Active Directory ne contient pas les attributs requis."
            )
        display_name = str(
            _entry_value(entry, "displayName")
            or _entry_value(entry, "cn")
            or sam
        ).strip()
        email = str(
            _entry_value(entry, "mail")
            or _entry_value(entry, "userPrincipalName")
            or ""
        ).strip().lower()
        if not email:
            domaine = self.domain or "ad.local"
            email = f"{sam.lower()}@{domaine.lower()}"
        sid = _normalize_sid(_entry_value(entry, "objectSid"))
        return ADIdentity(
            username=sam.strip().lower(),
            sam_account_name=sam.strip(),
            display_name=display_name,
            email=email,
            distinguished_name=dn,
            role=role,
            group_dns=groupes,
            object_sid=sid,
        )

    def _extract_sam(self, username: str) -> str:
        valeur = (username or "").strip()
        if not valeur:
            return ""
        if "\\" in valeur:
            valeur = valeur.rsplit("\\", 1)[-1]
        elif "@" in valeur:
            valeur = valeur.split("@", 1)[0]
        return valeur.strip()


def get_active_directory_service(config: Any = None) -> ActiveDirectoryService:
    if config is None:
        from flask import current_app

        config = current_app.config
    return ActiveDirectoryService(config)
