import re
from datetime import date, datetime

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db

USERNAME_INVALIDE = re.compile(r"[^a-z0-9._-]+")


class Role:
    DEMANDEUR = "DEMANDEUR"
    RESPONSABLE_IT = "RESPONSABLE_IT"
    DEVELOPPEUR = "DEVELOPPEUR"
    ADMIN = "ADMIN"

    CHOICES = (DEMANDEUR, RESPONSABLE_IT, DEVELOPPEUR, ADMIN)

    LABELS = {
        DEMANDEUR: "Demandeur",
        RESPONSABLE_IT: "Responsable IT",
        DEVELOPPEUR: "Développeur",
        ADMIN: "Administrateur",
    }

    @classmethod
    def choices(cls):
        return [(value, cls.LABELS[value]) for value in cls.CHOICES]


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(120), nullable=False)
    username = db.Column(db.String(50), nullable=False, unique=True, index=True)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(30), nullable=False, default=Role.DEMANDEUR)
    actif = db.Column(db.Boolean, nullable=False, default=True, index=True)
    derniere_connexion = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    @property
    def is_active(self):
        return bool(self.actif)

    @staticmethod
    def normaliser_username(username):
        return (username or "").strip().lower()

    @classmethod
    def suggerer_username(cls, email):
        local = (email or "").split("@", 1)[0].strip().lower()
        username = USERNAME_INVALIDE.sub("-", local).strip("-._")
        if len(username) < 3:
            username = f"user-{username}".strip("-")
        return username[:50]

    @classmethod
    def get_by_username(cls, username):
        return db.session.execute(
            db.select(cls).filter_by(username=cls.normaliser_username(username))
        ).scalar_one_or_none()

    @classmethod
    def get_by_email(cls, email):
        return db.session.execute(
            db.select(cls).filter_by(email=email.strip().lower())
        ).scalar_one_or_none()

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def role_label(self):
        return Role.LABELS.get(self.role, self.role)

    @property
    def initials(self):
        parts = [part for part in self.nom.split() if part]
        if len(parts) >= 2:
            return (parts[0][0] + parts[-1][0]).upper()
        return parts[0][:2].upper() if parts else "?"


class ParametreApplication(db.Model):
    __tablename__ = "parametres_application"

    DEFAUTS = {
        "nom_application": "Demande Dev",
        "nom_organisation": "",
        "taille_max_fichiers_mo": 20,
        "elements_par_page": 20,
        "afficher_organisation": True,
    }

    id = db.Column(db.Integer, primary_key=True)
    nom_application = db.Column(db.String(80), nullable=False, default="Demande Dev")
    nom_organisation = db.Column(db.String(120), nullable=False, default="")
    taille_max_fichiers_mo = db.Column(db.Integer, nullable=False, default=20)
    elements_par_page = db.Column(db.Integer, nullable=False, default=20)
    afficher_organisation = db.Column(db.Boolean, nullable=False, default=True)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now
    )

    @classmethod
    def obtenir(cls):
        parametres = db.session.get(cls, 1)
        if parametres is None:
            parametres = cls(id=1, **cls.DEFAUTS)
        return parametres

    @property
    def initiales(self):
        parts = [part for part in (self.nom_application or "").split() if part]
        if len(parts) >= 2:
            return (parts[0][0] + parts[-1][0]).upper()
        return (parts[0][:2].upper() if parts else "DD")


class RequestType:
    EVOLUTION = "EVOLUTION"
    CORRECTIF = "CORRECTIF"
    NOUVEAU_PROJET = "NOUVEAU_PROJET"
    MAINTENANCE = "MAINTENANCE"

    ALL = (EVOLUTION, CORRECTIF, NOUVEAU_PROJET, MAINTENANCE)

    LABELS = {
        EVOLUTION: "Évolution",
        CORRECTIF: "Correctif",
        NOUVEAU_PROJET: "Nouveau projet",
        MAINTENANCE: "Maintenance",
    }

    @classmethod
    def choices(cls):
        return [(value, cls.LABELS[value]) for value in cls.ALL]


class Priority:
    BASSE = "BASSE"
    MOYENNE = "MOYENNE"
    HAUTE = "HAUTE"
    CRITIQUE = "CRITIQUE"

    ALL = (BASSE, MOYENNE, HAUTE, CRITIQUE)

    LABELS = {
        BASSE: "Basse",
        MOYENNE: "Moyenne",
        HAUTE: "Haute",
        CRITIQUE: "Critique",
    }

    BADGE_VARIANTS = {
        BASSE: "neutral",
        MOYENNE: "info",
        HAUTE: "warning",
        CRITIQUE: "danger",
    }

    @classmethod
    def choices(cls):
        return [(value, cls.LABELS[value]) for value in cls.ALL]


class Status:
    BROUILLON = "BROUILLON"
    SOUMISE = "SOUMISE"
    EN_ANALYSE = "EN_ANALYSE"
    A_CLARIFIER = "A_CLARIFIER"
    APPROUVEE = "APPROUVEE"
    REFUSEE = "REFUSEE"

    ALL = (BROUILLON, SOUMISE, EN_ANALYSE, A_CLARIFIER, APPROUVEE, REFUSEE)

    LABELS = {
        BROUILLON: "Brouillon",
        SOUMISE: "Soumise",
        EN_ANALYSE: "En analyse",
        A_CLARIFIER: "À clarifier",
        APPROUVEE: "Approuvée",
        REFUSEE: "Refusée",
    }

    DEMANDEUR_LABELS = {
        BROUILLON: "Brouillon",
        SOUMISE: "Envoyée",
        EN_ANALYSE: "En cours d'examen",
        A_CLARIFIER: "Complément demandé",
        APPROUVEE: "Acceptée",
        REFUSEE: "Refusée",
    }

    BADGE_VARIANTS = {
        BROUILLON: "neutral",
        SOUMISE: "info",
        EN_ANALYSE: "warning",
        A_CLARIFIER: "warning",
        APPROUVEE: "success",
        REFUSEE: "danger",
    }

    @classmethod
    def choices(cls):
        return [(value, cls.LABELS[value]) for value in cls.ALL]


TRANSITIONS = {
    Status.BROUILLON: (Status.SOUMISE,),
    Status.SOUMISE: (Status.EN_ANALYSE,),
    Status.EN_ANALYSE: (Status.A_CLARIFIER, Status.APPROUVEE, Status.REFUSEE),
    Status.A_CLARIFIER: (Status.SOUMISE,),
    Status.APPROUVEE: (),
    Status.REFUSEE: (),
}


def transition_autorisee(ancien, nouveau):
    return nouveau in TRANSITIONS.get(ancien, ())


class DevelopmentRequest(db.Model):
    __tablename__ = "development_requests"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(20), unique=True, nullable=True, index=True)
    titre = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    type_demande = db.Column(db.String(30), nullable=False, default=RequestType.EVOLUTION)
    priorite = db.Column(db.String(20), nullable=False, default=Priority.MOYENNE)
    statut = db.Column(db.String(20), nullable=False, default=Status.BROUILLON, index=True)
    demandeur_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)
    submitted_at = db.Column(db.DateTime, nullable=True)

    demandeur = db.relationship("User", backref="demandes")

    @classmethod
    def visible_for(cls, user):
        query = db.select(cls)
        if user.role in (Role.RESPONSABLE_IT, Role.ADMIN):
            return query.where(
                db.or_(cls.statut != Status.BROUILLON, cls.demandeur_id == user.id)
            )
        return query.where(cls.demandeur_id == user.id)

    def set_reference(self):
        if not self.reference:
            self.reference = f"DD-{self.id:04d}"

    def is_editable_by(self, user):
        return (
            self.statut in (Status.BROUILLON, Status.A_CLARIFIER)
            and self.demandeur_id == user.id
        )

    @property
    def resume_confirme(self):
        for resume in self.resumes_besoin:
            if resume.is_confirmed:
                return resume
        return None

    @property
    def manques_approbation(self):
        manques = []
        if self.resume_confirme is None:
            manques.append("le résumé du besoin confirmé par le demandeur est requis")
        if self.cahier is None:
            manques.append("le cahier des charges est requis")
        elif not self.cahier.is_confirmed:
            manques.append("le cahier des charges doit être confirmé par le demandeur")
        return manques

    @property
    def type_label(self):
        return RequestType.LABELS.get(self.type_demande, self.type_demande)

    @property
    def priority_label(self):
        return Priority.LABELS.get(self.priorite, self.priorite)

    @property
    def status_label(self):
        return Status.LABELS.get(self.statut, self.statut)

    @property
    def demandeur_status_label(self):
        return Status.DEMANDEUR_LABELS.get(self.statut, self.statut)


class ChatRole:
    USER = "user"
    ASSISTANT = "assistant"


class ChatConversation(db.Model):
    __tablename__ = "chat_conversations"

    id = db.Column(db.Integer, primary_key=True)
    titre = db.Column(db.String(150), nullable=False, default="Nouvelle conversation")
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    demande_id = db.Column(db.Integer, db.ForeignKey("development_requests.id"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

    user = db.relationship("User", backref="conversations")
    demande = db.relationship("DevelopmentRequest", backref="conversations")
    messages = db.relationship(
        "ChatMessage",
        backref="conversation",
        cascade="all, delete-orphan",
        order_by="ChatMessage.id",
    )

    def add_message(self, role, contenu):
        message = ChatMessage(conversation_id=self.id, role=role, contenu=contenu)
        db.session.add(message)
        self.updated_at = datetime.now()
        db.session.flush()
        return message

    def prompt_messages(self, system_prompt, limite=20):
        historique = self.messages[-limite:]
        messages = [{"role": "system", "content": system_prompt}]
        messages += [{"role": m.role, "content": m.contenu} for m in historique]
        return messages


class ChatMessage(db.Model):
    __tablename__ = "chat_messages"

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(
        db.Integer, db.ForeignKey("chat_conversations.id"), nullable=False, index=True
    )
    role = db.Column(db.String(20), nullable=False)
    contenu = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)


class ResumeStatut:
    GENERE = "GENERE"
    CONFIRME = "CONFIRME"

    LABELS = {
        GENERE: "Généré (à relire)",
        CONFIRME: "Confirmé",
    }

    BADGE_VARIANTS = {
        GENERE: "info",
        CONFIRME: "success",
    }


class BesoinResume(db.Model):
    __tablename__ = "besoin_resumes"

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(
        db.Integer, db.ForeignKey("chat_conversations.id"), nullable=False, unique=True
    )
    demande_id = db.Column(db.Integer, db.ForeignKey("development_requests.id"), nullable=True)
    contenu = db.Column(db.Text, nullable=False)
    statut = db.Column(db.String(20), nullable=False, default=ResumeStatut.GENERE)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)
    confirmed_at = db.Column(db.DateTime, nullable=True)

    conversation = db.relationship(
        "ChatConversation",
        backref=db.backref("resume", uselist=False, cascade="all, delete-orphan"),
    )
    demande = db.relationship("DevelopmentRequest", backref="resumes_besoin")

    @property
    def is_confirmed(self):
        return self.statut == ResumeStatut.CONFIRME

    @property
    def statut_label(self):
        return ResumeStatut.LABELS.get(self.statut, self.statut)


SECTION_DEFINITIONS = (
    ("contexte", "Contexte et problématique"),
    ("objectifs", "Objectifs du projet"),
    ("utilisateurs", "Utilisateurs et rôles"),
    ("perimetre", "Périmètre fonctionnel"),
    ("fonctionnalites", "Fonctionnalités détaillées"),
    ("user_stories", "User stories et critères d'acceptation"),
    ("regles_metier", "Règles métier"),
    ("exigences", "Exigences non fonctionnelles"),
    ("contraintes", "Contraintes et hypothèses"),
    ("planning", "Planning prévisionnel"),
    ("livrables", "Livrables attendus"),
    ("validation", "Modalités de validation"),
)

SECTION_TITRES = dict(SECTION_DEFINITIONS)


class CahierStatut:
    BROUILLON = "BROUILLON"
    CONFIRME = "CONFIRME"

    LABELS = {
        BROUILLON: "Brouillon",
        CONFIRME: "Confirmé",
    }

    BADGE_VARIANTS = {
        BROUILLON: "neutral",
        CONFIRME: "success",
    }


class CahierCharges(db.Model):
    __tablename__ = "cahiers_charges"

    id = db.Column(db.Integer, primary_key=True)
    demande_id = db.Column(
        db.Integer, db.ForeignKey("development_requests.id"), nullable=False, unique=True
    )
    resume_id = db.Column(db.Integer, db.ForeignKey("besoin_resumes.id"), nullable=False)
    auteur_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    statut = db.Column(db.String(20), nullable=False, default=CahierStatut.BROUILLON)
    numero_version = db.Column(db.Integer, nullable=False, default=0)
    confirme_par_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    confirmed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

    demande = db.relationship(
        "DevelopmentRequest", backref=db.backref("cahier", uselist=False)
    )
    resume = db.relationship(
        "BesoinResume", backref=db.backref("cahiers", cascade="all, delete-orphan")
    )
    auteur = db.relationship("User", foreign_keys=[auteur_id])
    confirme_par = db.relationship("User", foreign_keys=[confirme_par_id])
    sections = db.relationship(
        "CahierSection",
        backref="cahier",
        order_by="CahierSection.position",
        cascade="all, delete-orphan",
    )
    versions = db.relationship(
        "CahierVersion",
        backref="cahier",
        order_by="CahierVersion.numero.desc()",
        cascade="all, delete-orphan",
    )

    @property
    def is_confirmed(self):
        return self.statut == CahierStatut.CONFIRME

    @property
    def statut_label(self):
        return CahierStatut.LABELS.get(self.statut, self.statut)

    @property
    def est_vide(self):
        return all(not (section.contenu or "").strip() for section in self.sections)

    @property
    def version_label(self):
        if self.numero_version:
            return f"Version {self.numero_version}"
        return "Aucune version confirmée"

    def section(self, code):
        for section in self.sections:
            if section.code == code:
                return section
        return None


class CahierSection(db.Model):
    __tablename__ = "cahier_sections"
    __table_args__ = (db.UniqueConstraint("cahier_id", "code"),)

    id = db.Column(db.Integer, primary_key=True)
    cahier_id = db.Column(
        db.Integer, db.ForeignKey("cahiers_charges.id"), nullable=False, index=True
    )
    code = db.Column(db.String(40), nullable=False)
    titre = db.Column(db.String(150), nullable=False)
    contenu = db.Column(db.Text, nullable=False, default="")
    position = db.Column(db.Integer, nullable=False, default=0)


class CahierVersion(db.Model):
    __tablename__ = "cahier_versions"

    id = db.Column(db.Integer, primary_key=True)
    cahier_id = db.Column(
        db.Integer, db.ForeignKey("cahiers_charges.id"), nullable=False, index=True
    )
    numero = db.Column(db.Integer, nullable=False)
    contenu = db.Column(db.Text, nullable=False)
    auteur_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    auteur = db.relationship("User", foreign_keys=[auteur_id])


class ProjetStatus:
    A_PLANIFIER = "A_PLANIFIER"
    PLANIFIE = "PLANIFIE"
    EN_DEVELOPPEMENT = "EN_DEVELOPPEMENT"
    EN_TEST = "EN_TEST"
    EN_VALIDATION = "EN_VALIDATION"
    LIVRE = "LIVRE"
    CLOTURE = "CLOTURE"
    EN_PAUSE = "EN_PAUSE"
    BLOQUE = "BLOQUE"

    ALL = (
        A_PLANIFIER,
        PLANIFIE,
        EN_DEVELOPPEMENT,
        EN_TEST,
        EN_VALIDATION,
        LIVRE,
        CLOTURE,
        EN_PAUSE,
        BLOQUE,
    )

    LABELS = {
        A_PLANIFIER: "À planifier",
        PLANIFIE: "Planifié",
        EN_DEVELOPPEMENT: "En développement",
        EN_TEST: "En test/QA",
        EN_VALIDATION: "En validation",
        LIVRE: "Livré",
        CLOTURE: "Clôturé",
        EN_PAUSE: "En pause",
        BLOQUE: "Bloqué",
    }

    BADGE_VARIANTS = {
        A_PLANIFIER: "neutral",
        PLANIFIE: "info",
        EN_DEVELOPPEMENT: "info",
        EN_TEST: "warning",
        EN_VALIDATION: "warning",
        LIVRE: "success",
        CLOTURE: "success",
        EN_PAUSE: "neutral",
        BLOQUE: "danger",
    }

    @classmethod
    def choices(cls):
        return [(value, cls.LABELS[value]) for value in cls.ALL]


TRANSITIONS_PROJET = {
    ProjetStatus.A_PLANIFIER: (ProjetStatus.PLANIFIE, ProjetStatus.EN_PAUSE, ProjetStatus.BLOQUE),
    ProjetStatus.PLANIFIE: (
        ProjetStatus.EN_DEVELOPPEMENT,
        ProjetStatus.EN_PAUSE,
        ProjetStatus.BLOQUE,
    ),
    ProjetStatus.EN_DEVELOPPEMENT: (
        ProjetStatus.EN_TEST,
        ProjetStatus.EN_PAUSE,
        ProjetStatus.BLOQUE,
    ),
    ProjetStatus.EN_TEST: (
        ProjetStatus.EN_VALIDATION,
        ProjetStatus.EN_DEVELOPPEMENT,
        ProjetStatus.EN_PAUSE,
        ProjetStatus.BLOQUE,
    ),
    ProjetStatus.EN_VALIDATION: (
        ProjetStatus.LIVRE,
        ProjetStatus.EN_TEST,
        ProjetStatus.EN_PAUSE,
        ProjetStatus.BLOQUE,
    ),
    ProjetStatus.LIVRE: (ProjetStatus.CLOTURE, ProjetStatus.BLOQUE),
    ProjetStatus.CLOTURE: (),
    ProjetStatus.EN_PAUSE: (
        ProjetStatus.PLANIFIE,
        ProjetStatus.EN_DEVELOPPEMENT,
        ProjetStatus.EN_TEST,
        ProjetStatus.EN_VALIDATION,
        ProjetStatus.BLOQUE,
    ),
    ProjetStatus.BLOQUE: (
        ProjetStatus.PLANIFIE,
        ProjetStatus.EN_DEVELOPPEMENT,
        ProjetStatus.EN_TEST,
        ProjetStatus.EN_VALIDATION,
        ProjetStatus.EN_PAUSE,
    ),
}


def transition_projet_autorisee(ancien, nouveau):
    return nouveau in TRANSITIONS_PROJET.get(ancien, ())


class TacheStatut:
    A_FAIRE = "A_FAIRE"
    EN_COURS = "EN_COURS"
    EN_REVUE = "EN_REVUE"
    TERMINE = "TERMINE"

    ALL = (A_FAIRE, EN_COURS, EN_REVUE, TERMINE)

    LABELS = {
        A_FAIRE: "À faire",
        EN_COURS: "En cours",
        EN_REVUE: "En revue",
        TERMINE: "Terminé",
    }

    BADGE_VARIANTS = {
        A_FAIRE: "neutral",
        EN_COURS: "info",
        EN_REVUE: "warning",
        TERMINE: "success",
    }

    @classmethod
    def choices(cls):
        return [(value, cls.LABELS[value]) for value in cls.ALL]


class TachePriority:
    BASSE = "BASSE"
    NORMALE = "NORMALE"
    HAUTE = "HAUTE"

    ALL = (BASSE, NORMALE, HAUTE)

    LABELS = {
        BASSE: "Basse",
        NORMALE: "Normale",
        HAUTE: "Haute",
    }

    BADGE_VARIANTS = {
        BASSE: "neutral",
        NORMALE: "info",
        HAUTE: "danger",
    }

    @classmethod
    def choices(cls):
        return [(value, cls.LABELS[value]) for value in cls.ALL]


projet_membres = db.Table(
    "projet_membres",
    db.Column("projet_id", db.Integer, db.ForeignKey("projets.id"), primary_key=True),
    db.Column("user_id", db.Integer, db.ForeignKey("users.id"), primary_key=True),
)


class Projet(db.Model):
    __tablename__ = "projets"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(20), unique=True, nullable=True, index=True)
    nom = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    demande_id = db.Column(
        db.Integer, db.ForeignKey("development_requests.id"), nullable=False, unique=True
    )
    statut = db.Column(db.String(30), nullable=False, default=ProjetStatus.A_PLANIFIER, index=True)
    priorite = db.Column(db.String(20), nullable=False, default=Priority.MOYENNE)
    responsable_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    date_debut_prevue = db.Column(db.Date, nullable=True)
    date_fin_prevue = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

    demande = db.relationship(
        "DevelopmentRequest", backref=db.backref("projet", uselist=False)
    )
    responsable = db.relationship("User", foreign_keys=[responsable_id], backref="projets_geres")
    equipe = db.relationship(
        "User",
        secondary=projet_membres,
        backref="projets_affectes",
        order_by="User.nom",
    )

    @classmethod
    def visible_pour(cls, user):
        query = db.select(cls)
        if user.role in (Role.RESPONSABLE_IT, Role.ADMIN):
            return query
        if user.role == Role.DEMANDEUR:
            return query.join(DevelopmentRequest).where(
                DevelopmentRequest.demandeur_id == user.id
            )
        if user.role == Role.DEVELOPPEUR:
            return query.where(cls.equipe.any(id=user.id))
        return query.where(db.false())

    def set_reference(self):
        if not self.reference:
            self.reference = f"PRJ-{self.id:04d}"

    def peut_etre_vu_par(self, user):
        if user.role in (Role.RESPONSABLE_IT, Role.ADMIN):
            return True
        if user.role == Role.DEMANDEUR:
            return self.demande.demandeur_id == user.id
        if user.role == Role.DEVELOPPEUR:
            return any(membre.id == user.id for membre in self.equipe)
        return False

    @property
    def status_label(self):
        return ProjetStatus.LABELS.get(self.statut, self.statut)

    @property
    def priority_label(self):
        return Priority.LABELS.get(self.priorite, self.priorite)

    @property
    def transitions_possibles(self):
        return list(TRANSITIONS_PROJET.get(self.statut, ()))

    @property
    def taches_terminees(self):
        return sum(1 for tache in self.taches if tache.statut == TacheStatut.TERMINE)

    @property
    def progression(self):
        total = len(self.taches)
        if total == 0:
            return 0
        return round(self.taches_terminees * 100 / total)

    def taches_par_statut(self):
        groupes = {statut: [] for statut in TacheStatut.ALL}
        for tache in self.taches:
            groupes.get(tache.statut, groupes[TacheStatut.A_FAIRE]).append(tache)
        return groupes

    @property
    def livrable_courant(self):
        return self.livrables[0] if self.livrables else None

    @property
    def livraison_validee(self):
        return any(
            version.demandeur_valide_le is not None
            for livrable in self.livrables
            for version in livrable.versions
        )

    @property
    def historique(self):
        return [
            log
            for log in self.audit_logs
            if log.action not in AuditAction.ACTIONS_TECHNIQUES
        ]


class Tache(db.Model):
    __tablename__ = "taches"

    id = db.Column(db.Integer, primary_key=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projets.id"), nullable=False, index=True)
    titre = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    statut = db.Column(db.String(20), nullable=False, default=TacheStatut.A_FAIRE, index=True)
    priorite = db.Column(db.String(20), nullable=False, default=TachePriority.NORMALE)
    assigne_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    date_limite = db.Column(db.Date, nullable=True)
    bloque = db.Column(db.Boolean, nullable=False, default=False)
    blocage_motif = db.Column(db.Text, nullable=True)
    bloque_le = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

    projet = db.relationship(
        "Projet",
        backref=db.backref(
            "taches",
            order_by="Tache.created_at.asc(), Tache.id.asc()",
            cascade="all, delete-orphan",
        ),
    )
    assigne = db.relationship("User", foreign_keys=[assigne_id], backref="taches_assignees")
    commentaires = db.relationship(
        "CommentaireTache",
        backref="tache",
        order_by="CommentaireTache.created_at.asc(), CommentaireTache.id.asc()",
        cascade="all, delete-orphan",
    )

    @classmethod
    def visible_pour(cls, user):
        return db.select(cls).where(
            cls.projet_id.in_(Projet.visible_pour(user).with_only_columns(Projet.id))
        )

    @property
    def en_retard(self):
        return bool(
            self.date_limite
            and self.statut != TacheStatut.TERMINE
            and self.date_limite < date.today()
        )

    @property
    def statut_label(self):
        return TacheStatut.LABELS.get(self.statut, self.statut)

    @property
    def priority_label(self):
        return TachePriority.LABELS.get(self.priorite, self.priorite)

    def peut_changer_statut(self, user):
        if user.role == Role.RESPONSABLE_IT:
            return True
        return user.role == Role.DEVELOPPEUR and self.assigne_id == user.id

    def peut_commenter(self, user):
        if user.role == Role.RESPONSABLE_IT:
            return True
        return user.role == Role.DEVELOPPEUR and self.projet.peut_etre_vu_par(user)

    def commentaires_visibles(self, user):
        if user.role == Role.DEMANDEUR:
            return [commentaire for commentaire in self.commentaires if not commentaire.interne]
        return list(self.commentaires)

    def peut_signaler_blocage(self, user):
        return (
            user.role == Role.DEVELOPPEUR
            and self.assigne_id == user.id
            and not self.bloque
        )

    def peut_resoudre_blocage(self, user):
        return (
            user.role == Role.DEVELOPPEUR
            and self.assigne_id == user.id
            and self.bloque
        )


class CommentaireTache(db.Model):
    __tablename__ = "commentaires_taches"

    id = db.Column(db.Integer, primary_key=True)
    tache_id = db.Column(db.Integer, db.ForeignKey("taches.id"), nullable=False, index=True)
    auteur_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    contenu = db.Column(db.Text, nullable=False)
    interne = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

    auteur = db.relationship("User", backref="commentaires_taches")

    def peut_etre_modifie_par(self, user):
        return self.auteur_id == user.id


class LivrableStatut:
    EN_ATTENTE = "EN_ATTENTE"
    ACCEPTE = "ACCEPTE"
    A_CORRIGER = "A_CORRIGER"

    ALL = (EN_ATTENTE, ACCEPTE, A_CORRIGER)

    LABELS = {
        EN_ATTENTE: "En attente de validation",
        ACCEPTE: "Accepté",
        A_CORRIGER: "À corriger",
    }

    BADGE_VARIANTS = {
        EN_ATTENTE: "warning",
        ACCEPTE: "success",
        A_CORRIGER: "danger",
    }


class Livrable(db.Model):
    __tablename__ = "livrables"

    id = db.Column(db.Integer, primary_key=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projets.id"), nullable=False, index=True)
    titre = db.Column(db.String(150), nullable=False)
    auteur_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

    projet = db.relationship(
        "Projet",
        backref=db.backref(
            "livrables",
            order_by="Livrable.created_at.desc(), Livrable.id.desc()",
            cascade="all, delete-orphan",
        ),
    )
    auteur = db.relationship("User", foreign_keys=[auteur_id], backref="livrables_deposes")
    versions = db.relationship(
        "LivrableVersion",
        backref="livrable",
        order_by="LivrableVersion.numero.desc()",
        cascade="all, delete-orphan",
    )

    @property
    def derniere_version(self):
        return self.versions[0] if self.versions else None

    @property
    def statut(self):
        version = self.derniere_version
        return version.statut if version is not None else None

    @property
    def statut_label(self):
        return LivrableStatut.LABELS.get(self.statut, self.statut)

    @property
    def nombre_versions(self):
        return len(self.versions)

    def peut_etre_vu_par(self, user):
        return self.projet.peut_etre_vu_par(user)

    def peut_soumettre_version(self, user):
        version = self.derniere_version
        return (
            self.projet.statut != ProjetStatus.CLOTURE
            and user.role == Role.DEVELOPPEUR
            and any(membre.id == user.id for membre in self.projet.equipe)
            and version is not None
            and version.statut == LivrableStatut.A_CORRIGER
        )


class LivrableVersion(db.Model):
    __tablename__ = "livrable_versions"
    __table_args__ = (db.UniqueConstraint("livrable_id", "numero"),)

    id = db.Column(db.Integer, primary_key=True)
    livrable_id = db.Column(
        db.Integer, db.ForeignKey("livrables.id"), nullable=False, index=True
    )
    numero = db.Column(db.Integer, nullable=False)
    description = db.Column(db.Text, nullable=True)
    liens = db.Column(db.Text, nullable=True)
    fichier_nom_original = db.Column(db.String(255), nullable=True)
    fichier_stocke = db.Column(db.String(255), nullable=True)
    fichier_mime = db.Column(db.String(120), nullable=True)
    fichier_taille = db.Column(db.Integer, nullable=True)
    auteur_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    statut = db.Column(
        db.String(20), nullable=False, default=LivrableStatut.EN_ATTENTE, index=True
    )
    commentaire_validation = db.Column(db.Text, nullable=True)
    valide_par_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    valide_le = db.Column(db.DateTime, nullable=True)
    demandeur_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    demandeur_valide_le = db.Column(db.DateTime, nullable=True)
    commentaire_demandeur = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    auteur = db.relationship("User", foreign_keys=[auteur_id], backref="versions_livrables")
    valide_par = db.relationship("User", foreign_keys=[valide_par_id])
    demandeur = db.relationship("User", foreign_keys=[demandeur_id])

    @property
    def statut_label(self):
        return LivrableStatut.LABELS.get(self.statut, self.statut)

    @property
    def fichier_extension(self):
        if not self.fichier_nom_original or "." not in self.fichier_nom_original:
            return ""
        return self.fichier_nom_original.rsplit(".", 1)[-1].lower()

    @property
    def fichier_taille_lisible(self):
        taille = self.fichier_taille or 0
        if taille < 1024:
            return f"{taille} o"
        if taille < 1024 * 1024:
            return f"{taille / 1024:.1f} Ko"
        return f"{taille / (1024 * 1024):.1f} Mo"

    @property
    def liens_internes(self):
        return [ligne.strip() for ligne in (self.liens or "").splitlines() if ligne.strip()]

    @property
    def demandeur_a_valide(self):
        return self.demandeur_valide_le is not None


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    projet_id = db.Column(db.Integer, db.ForeignKey("projets.id"), nullable=True, index=True)
    message = db.Column(db.String(255), nullable=False)
    lien = db.Column(db.String(255), nullable=True)
    lu = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)

    user = db.relationship("User", backref="notifications")
    projet = db.relationship("Projet", backref="notifications")

    @classmethod
    def non_lues_pour(cls, user):
        if not user or not getattr(user, "is_authenticated", False):
            return 0
        return db.session.scalar(
            db.select(db.func.count(cls.id)).where(
                cls.user_id == user.id, cls.lu.is_(False)
            )
        )


class AuditAction:
    SOUMISSION = "SOUMISSION"
    PRISE_EN_ANALYSE = "PRISE_EN_ANALYSE"
    CLARIFICATION = "CLARIFICATION"
    RENVOI = "RENVOI"
    APPROBATION = "APPROBATION"
    REFUS = "REFUS"
    COMMENTAIRE_INTERNE = "COMMENTAIRE_INTERNE"
    CREATION_PROJET = "CREATION_PROJET"
    TRANSITION_PROJET = "TRANSITION_PROJET"
    AFFECTATION_DEVELOPPEUR = "AFFECTATION_DEVELOPPEUR"
    DESAFFECTATION_DEVELOPPEUR = "DESAFFECTATION_DEVELOPPEUR"
    CREATION_TACHE = "CREATION_TACHE"
    MODIFICATION_TACHE = "MODIFICATION_TACHE"
    SUPPRESSION_TACHE = "SUPPRESSION_TACHE"
    AFFECTATION_TACHE = "AFFECTATION_TACHE"
    STATUT_TACHE = "STATUT_TACHE"
    COMMENTAIRE_AJOUTE = "COMMENTAIRE_AJOUTE"
    COMMENTAIRE_MODIFIE = "COMMENTAIRE_MODIFIE"
    COMMENTAIRE_SUPPRIME = "COMMENTAIRE_SUPPRIME"
    BLOCAGE_SIGNALE = "BLOCAGE_SIGNALE"
    BLOCAGE_RESOLU = "BLOCAGE_RESOLU"
    LIVRABLE_SOUMIS = "LIVRABLE_SOUMIS"
    LIVRABLE_ACCEPTE = "LIVRABLE_ACCEPTE"
    LIVRABLE_A_CORRIGER = "LIVRABLE_A_CORRIGER"
    LIVRABLE_VALIDE_DEMANDEUR = "LIVRABLE_VALIDE_DEMANDEUR"
    CLOTURE_PROJET = "CLOTURE_PROJET"
    NOTIFICATION_CREEE = "NOTIFICATION_CREEE"
    NOTIFICATION_LUE = "NOTIFICATION_LUE"

    LABELS = {
        SOUMISSION: "Soumission de la demande",
        PRISE_EN_ANALYSE: "Prise en analyse",
        CLARIFICATION: "Demande de clarification",
        RENVOI: "Renvoi après clarification",
        APPROBATION: "Approbation de la demande",
        REFUS: "Refus de la demande",
        COMMENTAIRE_INTERNE: "Commentaire interne IT",
        CREATION_PROJET: "Création du projet",
        TRANSITION_PROJET: "Changement de statut du projet",
        AFFECTATION_DEVELOPPEUR: "Développeur affecté au projet",
        DESAFFECTATION_DEVELOPPEUR: "Développeur retiré du projet",
        CREATION_TACHE: "Création de la tâche",
        MODIFICATION_TACHE: "Modification de la tâche",
        SUPPRESSION_TACHE: "Suppression de la tâche",
        AFFECTATION_TACHE: "Affectation de la tâche",
        STATUT_TACHE: "Changement de statut de la tâche",
        COMMENTAIRE_AJOUTE: "Commentaire ajouté à la tâche",
        COMMENTAIRE_MODIFIE: "Commentaire modifié",
        COMMENTAIRE_SUPPRIME: "Commentaire supprimé",
        BLOCAGE_SIGNALE: "Blocage signalé sur la tâche",
        BLOCAGE_RESOLU: "Blocage résolu",
        LIVRABLE_SOUMIS: "Livrable soumis",
        LIVRABLE_ACCEPTE: "Livrable accepté par le Responsable IT",
        LIVRABLE_A_CORRIGER: "Corrections demandées sur le livrable",
        LIVRABLE_VALIDE_DEMANDEUR: "Livraison validée par le demandeur",
        CLOTURE_PROJET: "Clôture du projet",
        NOTIFICATION_CREEE: "Notification envoyée",
        NOTIFICATION_LUE: "Notification lue",
    }

    ACTIONS_TECHNIQUES = (NOTIFICATION_CREEE, NOTIFICATION_LUE)


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    demande_id = db.Column(
        db.Integer, db.ForeignKey("development_requests.id"), nullable=False, index=True
    )
    projet_id = db.Column(db.Integer, db.ForeignKey("projets.id"), nullable=True, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    action = db.Column(db.String(30), nullable=False)
    ancien_statut = db.Column(db.String(20), nullable=True)
    nouveau_statut = db.Column(db.String(20), nullable=True)
    commentaire = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)

    user = db.relationship("User", backref="actions_audit")
    demande = db.relationship(
        "DevelopmentRequest",
        backref=db.backref(
            "audit_logs", order_by="AuditLog.created_at.desc(), AuditLog.id.desc()"
        ),
    )
    projet = db.relationship(
        "Projet",
        backref=db.backref(
            "audit_logs", order_by="AuditLog.created_at.desc(), AuditLog.id.desc()"
        ),
    )

    @property
    def action_label(self):
        return AuditAction.LABELS.get(self.action, self.action)

    @property
    def ancien_label(self):
        if not self.ancien_statut:
            return None
        return (
            Status.LABELS.get(self.ancien_statut)
            or ProjetStatus.LABELS.get(self.ancien_statut)
            or TacheStatut.LABELS.get(self.ancien_statut, self.ancien_statut)
        )

    @property
    def nouveau_label(self):
        if not self.nouveau_statut:
            return None
        return (
            Status.LABELS.get(self.nouveau_statut)
            or ProjetStatus.LABELS.get(self.nouveau_statut)
            or TacheStatut.LABELS.get(self.nouveau_statut, self.nouveau_statut)
        )


class AdminAuditAction:
    UTILISATEUR_CREE = "UTILISATEUR_CREE"
    UTILISATEUR_MODIFIE = "UTILISATEUR_MODIFIE"
    ROLE_MODIFIE = "ROLE_MODIFIE"
    UTILISATEUR_ACTIVE = "UTILISATEUR_ACTIVE"
    UTILISATEUR_DESACTIVE = "UTILISATEUR_DESACTIVE"
    MOT_DE_PASSE_REINITIALISE = "MOT_DE_PASSE_REINITIALISE"
    PARAMETRES_MODIFIES = "PARAMETRES_MODIFIES"

    LABELS = {
        UTILISATEUR_CREE: "Création d'un utilisateur",
        UTILISATEUR_MODIFIE: "Modification d'un utilisateur",
        ROLE_MODIFIE: "Changement de rôle",
        UTILISATEUR_ACTIVE: "Activation d'un compte",
        UTILISATEUR_DESACTIVE: "Désactivation d'un compte",
        MOT_DE_PASSE_REINITIALISE: "Réinitialisation de mot de passe",
        PARAMETRES_MODIFIES: "Modification des paramètres",
    }

    VARIANTS = {
        UTILISATEUR_CREE: "success",
        UTILISATEUR_MODIFIE: "info",
        ROLE_MODIFIE: "warning",
        UTILISATEUR_ACTIVE: "success",
        UTILISATEUR_DESACTIVE: "danger",
        MOT_DE_PASSE_REINITIALISE: "warning",
        PARAMETRES_MODIFIES: "info",
    }


class AdminAuditLog(db.Model):
    __tablename__ = "admin_audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    acteur_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, index=True
    )
    cible_utilisateur_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=True, index=True
    )
    action = db.Column(db.String(50), nullable=False, index=True)
    details = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)

    acteur = db.relationship("User", foreign_keys=[acteur_id])
    cible_utilisateur = db.relationship("User", foreign_keys=[cible_utilisateur_id])

    @property
    def action_label(self):
        return AdminAuditAction.LABELS.get(self.action, self.action)

    @property
    def action_variant(self):
        return AdminAuditAction.VARIANTS.get(self.action, "neutral")


def migrer_username():
    from sqlalchemy import inspect, text

    inspecteur = inspect(db.engine)
    if "users" not in inspecteur.get_table_names():
        return
    colonnes = {colonne["name"] for colonne in inspecteur.get_columns("users")}
    if "username" in colonnes:
        return

    with db.engine.begin() as connexion:
        connexion.execute(text("ALTER TABLE users ADD COLUMN username VARCHAR(50)"))
        lignes = connexion.execute(text("SELECT id, email FROM users")).fetchall()
        utilises = set()
        for identifiant, email in lignes:
            base = User.suggerer_username(email) or f"user-{identifiant}"
            candidat = base
            suffixe = 2
            while candidat in utilises:
                candidat = f"{base}{suffixe}"
                suffixe += 1
            utilises.add(candidat)
            connexion.execute(
                text("UPDATE users SET username = :username WHERE id = :identifiant"),
                {"username": candidat, "identifiant": identifiant},
            )
        connexion.execute(
            text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username ON users (username)")
        )


def migrer_utilisateurs():
    from sqlalchemy import inspect, text

    inspecteur = inspect(db.engine)
    if "users" not in inspecteur.get_table_names():
        return
    colonnes = {colonne["name"] for colonne in inspecteur.get_columns("users")}
    instructions = []
    if "actif" not in colonnes:
        instructions.append(
            "ALTER TABLE users ADD COLUMN actif BOOLEAN NOT NULL DEFAULT 1"
        )
    if "derniere_connexion" not in colonnes:
        instructions.append(
            "ALTER TABLE users ADD COLUMN derniere_connexion DATETIME"
        )
    if instructions:
        with db.engine.begin() as connexion:
            for instruction in instructions:
                connexion.execute(text(instruction))
    with db.engine.begin() as connexion:
        connexion.execute(
            text("CREATE INDEX IF NOT EXISTS ix_users_actif ON users (actif)")
        )


def initialiser_parametres():
    from flask import current_app

    if db.session.get(ParametreApplication, 1) is not None:
        return

    taille_max = int(
        current_app.config.get("LIVRABLES_TAILLE_MAX", 20 * 1024 * 1024)
    )
    parametres = ParametreApplication(
        id=1,
        nom_application=ParametreApplication.DEFAUTS["nom_application"],
        nom_organisation=ParametreApplication.DEFAUTS["nom_organisation"],
        taille_max_fichiers_mo=max(1, taille_max // (1024 * 1024)),
        elements_par_page=ParametreApplication.DEFAUTS["elements_par_page"],
        afficher_organisation=ParametreApplication.DEFAUTS["afficher_organisation"],
    )
    db.session.add(parametres)
    db.session.commit()


def creer_index_recherche():
    from sqlalchemy import text

    instructions = (
        "CREATE INDEX IF NOT EXISTS ix_development_requests_created_at_recherche "
        "ON development_requests (created_at)",
        "CREATE INDEX IF NOT EXISTS ix_projets_created_at_recherche "
        "ON projets (created_at)",
        "CREATE INDEX IF NOT EXISTS ix_taches_date_limite_recherche "
        "ON taches (date_limite)",
        "CREATE INDEX IF NOT EXISTS ix_taches_updated_at_recherche "
        "ON taches (updated_at)",
    )
    with db.engine.begin() as connexion:
        for instruction in instructions:
            connexion.execute(text(instruction))
