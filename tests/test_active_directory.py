from types import SimpleNamespace

import pytest
from ldap3.core.exceptions import LDAPSocketOpenError

from app.models import Role
from app.services.active_directory import (
    ADAccountDisabledError,
    ADAccountLockedError,
    ADGroupConflictError,
    ADInvalidCredentialsError,
    ADMissingAttributeError,
    ADTimeoutError,
    ADUnavailableError,
    ActiveDirectoryService,
)

BASE_DN = "DC=example,DC=local"
USER_DN = "CN=Alice Martin,OU=Utilisateurs,DC=example,DC=local"
ADMIN_DN = "CN=DemandeDev-Admin,OU=Groupes,DC=example,DC=local"
DEV_DN = "CN=DemandeDev-Developer,OU=Groupes,DC=example,DC=local"
ADMIN_SID = b"\x01\x05\x00\x00\x00\x00\x00\x05\x15\x00\x00\x00\x10\x20\x30\x40"
DEV_SID = b"\x01\x05\x00\x00\x00\x00\x00\x05\x15\x00\x00\x00\x10\x20\x30\x41"


class FakeEntry:
    def __init__(self, dn="", **attributes):
        self.entry_dn = dn
        self.attributes = {name: value for name, value in attributes.items() if value is not None}

    def __getitem__(self, name):
        if name not in self.attributes:
            raise KeyError(name)
        return SimpleNamespace(value=self.attributes[name])

    def get(self, name, default=None):
        return self.attributes.get(name, default)


class FakeDirectory:
    def __init__(
        self,
        *,
        password="Secret123!",
        token_groups=(ADMIN_SID,),
        member_of=(),
        nested_group=None,
        user_attributes=None,
        missing_group_sids=(),
        bind_result=True,
        bind_error=None,
        bind_message="",
    ):
        self.password = password
        self.token_groups = token_groups
        self.member_of = list(member_of)
        self.nested_group = nested_group
        self.missing_group_sids = set(missing_group_sids)
        self.bind_result = bind_result
        self.bind_error = bind_error
        self.bind_message = bind_message
        self.user_attributes = {
            "sAMAccountName": "alice",
            "displayName": "Alice Martin",
            "mail": "alice.martin@example.local",
            "userPrincipalName": "alice@example.local",
            "distinguishedName": USER_DN,
            "userAccountControl": 512,
            "lockoutTime": 0,
            "primaryGroupID": 513,
            "objectSid": b"\x01\x05\x00\x00\x00\x00\x00\x05\x15\x00\x00\x00\x10\x20\x30\x50",
            "memberOf": self.member_of,
        }
        if user_attributes:
            self.user_attributes.update(user_attributes)
        self.group_entries = {
            ADMIN_DN: FakeEntry(
                ADMIN_DN,
                objectSid=ADMIN_SID,
                distinguishedName=ADMIN_DN,
                primaryGroupToken=1101,
            ),
            DEV_DN: FakeEntry(
                DEV_DN,
                objectSid=DEV_SID,
                distinguishedName=DEV_DN,
                primaryGroupToken=1102,
            ),
        }

    def connection(self, user, password):
        directory = self

        class Connection:
            def __init__(self):
                self.entries = []
                self.result = {"result": 0, "description": ""}
                self.bound = False

            def bind(self):
                if directory.bind_error:
                    raise directory.bind_error
                if directory.bind_result and password == directory.password:
                    self.bound = True
                    return True
                self.result = {
                    "result": 49,
                    "description": "invalidCredentials",
                    "message": directory.bind_message,
                }
                return False

            def unbind(self):
                self.bound = False

            def search(self, base, filtre, search_scope=None, attributes=None, **kwargs):
                attributes = list(attributes or [])
                self.entries = []
                if base == BASE_DN:
                    if filtre and filtre.startswith("(sAMAccountName="):
                        self.entries = [FakeEntry(USER_DN, **directory.user_attributes)]
                elif base == USER_DN and "tokenGroups" in attributes:
                    if directory.token_groups is not None:
                        self.entries = [
                            FakeEntry(USER_DN, tokenGroups=list(directory.token_groups))
                        ]
                elif base in directory.group_entries:
                    if "1.2.840.113556.1.4.1941" in (filtre or ""):
                        if directory.nested_group == base:
                            self.entries = [directory.group_entries[base]]
                    elif base in directory.missing_group_sids:
                        self.entries = [
                            FakeEntry(base, distinguishedName=base, primaryGroupToken=None)
                        ]
                    else:
                        self.entries = [directory.group_entries[base]]
                return True

        return Connection()


def configuration(**overrides):
    valeurs = {
        "AD_SERVER": "dc01.example.local",
        "AD_PORT": 636,
        "AD_USE_SSL": True,
        "AD_BASE_DN": BASE_DN,
        "AD_DOMAIN": "example.local",
        "AD_ADMIN_GROUP_DN": ADMIN_DN,
        "AD_DEVELOPER_GROUP_DN": DEV_DN,
        "AD_CONNECT_TIMEOUT": 5,
        "AD_RECEIVE_TIMEOUT": 10,
        "AD_GROUP_CONFLICT_POLICY": "deny",
    }
    valeurs.update(overrides)
    return valeurs


def service_for(directory, **overrides):
    return ActiveDirectoryService(
        configuration(**overrides),
        connection_factory=directory.connection,
    )


def test_authentification_valide_et_role_admin():
    directory = FakeDirectory(token_groups=(ADMIN_SID,))
    identite = service_for(directory).authenticate("alice", directory.password)

    assert identite.username == "alice"
    assert identite.display_name == "Alice Martin"
    assert identite.email == "alice.martin@example.local"
    assert identite.role == Role.ADMIN
    assert identite.distinguished_name == USER_DN


def test_authentification_role_developpeur():
    directory = FakeDirectory(token_groups=(DEV_SID,))
    assert service_for(directory).authenticate("alice", directory.password).role == Role.DEVELOPER


def test_authentification_role_demandeur_par_defaut():
    directory = FakeDirectory(token_groups=())
    assert (
        service_for(directory).authenticate("alice", directory.password).role
        == Role.DEMANDEUR
    )


def test_appartenance_imbriquee_via_regle_ad():
    directory = FakeDirectory(token_groups=None, nested_group=ADMIN_DN)
    identite = service_for(directory).authenticate("alice", directory.password)
    assert identite.role == Role.ADMIN


def test_repli_dn_si_un_sid_de_groupe_est_illisible():
    directory = FakeDirectory(
        token_groups=(),
        nested_group=ADMIN_DN,
        missing_group_sids=(ADMIN_DN,),
    )
    identite = service_for(directory).authenticate("alice", directory.password)
    assert identite.role == Role.ADMIN


def test_appartenance_directe_memberof():
    directory = FakeDirectory(token_groups=None, member_of=(ADMIN_DN,))
    assert service_for(directory).authenticate("alice", directory.password).role == Role.ADMIN


def test_groupe_principal_ad():
    directory = FakeDirectory(
        token_groups=None,
        user_attributes={"primaryGroupID": 1101},
    )
    assert service_for(directory).authenticate("alice", directory.password).role == Role.ADMIN


def test_conflit_de_groupes_refuse_par_defaut():
    directory = FakeDirectory(token_groups=(ADMIN_SID, DEV_SID))
    with pytest.raises(ADGroupConflictError):
        service_for(directory).authenticate("alice", directory.password)


def test_conflit_de_groupes_politique_admin():
    directory = FakeDirectory(token_groups=(ADMIN_SID, DEV_SID))
    identite = service_for(
        directory, AD_GROUP_CONFLICT_POLICY="admin"
    ).authenticate("alice", directory.password)
    assert identite.role == Role.ADMIN


def test_conflit_de_groupes_politique_developpeur():
    directory = FakeDirectory(token_groups=(ADMIN_SID, DEV_SID))
    identite = service_for(
        directory, AD_GROUP_CONFLICT_POLICY="developer"
    ).authenticate("alice", directory.password)
    assert identite.role == Role.DEVELOPER


def test_mauvais_mot_de_passe():
    directory = FakeDirectory()
    with pytest.raises(ADInvalidCredentialsError):
        service_for(directory).authenticate("alice", "mauvais")


def test_compte_desactive():
    directory = FakeDirectory(user_attributes={"userAccountControl": 514})
    with pytest.raises(ADAccountDisabledError):
        service_for(directory).authenticate("alice", directory.password)


def test_compte_verrouille():
    directory = FakeDirectory(user_attributes={"lockoutTime": 133000000000000000})
    with pytest.raises(ADAccountLockedError):
        service_for(directory).authenticate("alice", directory.password)


def test_attributs_requis_manquants():
    directory = FakeDirectory(user_attributes={"displayName": None})
    directory.user_attributes["sAMAccountName"] = None
    with pytest.raises(ADMissingAttributeError):
        service_for(directory).authenticate("alice", directory.password)


def test_serveur_indisponible():
    directory = FakeDirectory(
        bind_error=LDAPSocketOpenError("socket connection error while opening: refused")
    )
    with pytest.raises(ADUnavailableError):
        service_for(directory).authenticate("alice", directory.password)


def test_delai_depasse():
    directory = FakeDirectory(
        bind_error=LDAPSocketOpenError("socket connection error while opening: timed out")
    )
    with pytest.raises(ADTimeoutError):
        service_for(directory).authenticate("alice", directory.password)


def test_compte_desactive_ldap_533():
    directory = FakeDirectory(
        bind_result=False,
        bind_message=(
            "80090308: LdapErr: DSID-0C09044E, comment: AcceptSecurityContext "
            "error, data 533, v2580"
        ),
    )
    with pytest.raises(ADAccountDisabledError):
        service_for(directory).authenticate("alice", directory.password)


def test_identifiant_invalide_ne_contacte_pas_ldap():
    appels = []

    def factory(user, password):
        appels.append(user)
        raise AssertionError("LDAP ne doit pas être contacté")

    service = ActiveDirectoryService(configuration(), connection_factory=factory)
    with pytest.raises(ADInvalidCredentialsError):
        service.authenticate("alice*(objectClass=*)", "secret")
    assert appels == []


def test_email_de_secours_si_mail_absent():
    directory = FakeDirectory(
        user_attributes={"mail": None, "userPrincipalName": None}
    )
    identite = service_for(directory).authenticate("alice", directory.password)
    assert identite.email == "alice@example.local"


def test_configuration_incomplete():
    service = ActiveDirectoryService({})
    with pytest.raises(Exception):
        service.authenticate("alice", "secret")
