import re

from flask import current_app
from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateField,
    FileField,
    HiddenField,
    IntegerField,
    PasswordField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import (
    DataRequired,
    Email,
    EqualTo,
    Length,
    NumberRange,
    Optional,
    Regexp,
    ValidationError,
)

from app.i18n import translate
from app.models import Priority, RequestType, Role, TachePriority, User


class BaseForm(FlaskForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self._fields.values():
            if field.label.text:
                field.label.text = translate(field.label.text)
            choices = getattr(field, "choices", None)
            if choices is not None:
                field.choices = [
                    (value, translate(label)) for value, label in choices
                ]

    def validate(self, *args, **kwargs):
        valid = super().validate(*args, **kwargs)
        for field in self._fields.values():
            field.errors[:] = [translate(error) for error in field.errors]
        return valid


def mot_de_passe_fort(form, field):
    valeur = field.data or ""
    if len(valeur) < 10:
        raise ValidationError("Le mot de passe doit contenir au moins 10 caractères.")
    if not re.search(r"[A-Za-z]", valeur) or not re.search(r"\d", valeur):
        raise ValidationError(
            "Le mot de passe doit contenir au moins une lettre et un chiffre."
        )


class LoginForm(BaseForm):
    username = StringField(
        "Nom d'utilisateur",
        validators=[DataRequired(message="Le nom d'utilisateur est requis.")],
    )
    password = PasswordField(
        "Mot de passe",
        validators=[DataRequired(message="Le mot de passe est requis.")],
    )
    remember = BooleanField("Se souvenir de moi")
    submit = SubmitField("Se connecter")


class RegistrationForm(BaseForm):
    nom = StringField(
        "Nom complet",
        validators=[
            DataRequired(message="Le nom est requis."),
            Length(min=2, max=120, message="Le nom doit contenir entre 2 et 120 caractères."),
        ],
    )
    username = StringField(
        "Nom d'utilisateur",
        validators=[
            DataRequired(message="Le nom d'utilisateur est requis."),
            Length(
                min=3,
                max=50,
                message="Le nom d'utilisateur doit contenir entre 3 et 50 caractères.",
            ),
            Regexp(
                r"^[A-Za-z0-9._-]+$",
                message="Seuls les lettres, chiffres, points, tirets et underscores sont autorisés.",
            ),
        ],
    )
    email = StringField(
        "Email",
        validators=[
            DataRequired(message="L'email est requis."),
            Email(message="Adresse email invalide."),
            Length(max=255, message="L'email est trop long."),
        ],
    )
    password = PasswordField(
        "Mot de passe",
        validators=[
            DataRequired(message="Le mot de passe est requis."),
            Length(max=128, message="Le mot de passe est limité à 128 caractères."),
            mot_de_passe_fort,
        ],
    )
    confirm = PasswordField(
        "Confirmation du mot de passe",
        validators=[
            DataRequired(message="La confirmation est requise."),
            EqualTo("password", message="Les mots de passe ne correspondent pas."),
        ],
    )
    submit = SubmitField("Créer mon compte")

    def validate_username(self, field):
        if User.get_by_username(field.data):
            raise ValidationError("Ce nom d'utilisateur est déjà pris.")

    def validate_email(self, field):
        if User.get_by_email(field.data):
            raise ValidationError("Un compte existe déjà avec cet email.")


class DevelopmentRequestForm(BaseForm):
    titre = StringField(
        "Titre",
        validators=[
            DataRequired(message="Le titre est requis."),
            Length(min=5, max=150, message="Le titre doit contenir entre 5 et 150 caractères."),
        ],
    )
    description = TextAreaField("Description")
    type_demande = SelectField(
        "Type",
        choices=RequestType.choices(),
        validators=[DataRequired(message="Le type est requis.")],
    )
    priorite = SelectField(
        "Priorité",
        choices=Priority.choices(),
        validators=[DataRequired(message="La priorité est requise.")],
    )
    confirmer_doublon = HiddenField()
    save_draft = SubmitField("Enregistrer en brouillon")
    submit_request = SubmitField("Soumettre la demande")

    def validate_description(self, field):
        data = (field.data or "").strip()
        if not data and self.submit_request.data:
            raise ValidationError("La description est requise pour soumettre la demande.")
        if len(data) > 5000:
            raise ValidationError("La description est limitée à 5000 caractères.")


class ProjetForm(BaseForm):
    nom = StringField(
        "Nom du projet",
        validators=[
            DataRequired(message="Le nom du projet est requis."),
            Length(min=5, max=150, message="Le nom doit contenir entre 5 et 150 caractères."),
        ],
    )
    description = TextAreaField(
        "Description courte",
        validators=[Length(max=1000, message="La description est limitée à 1000 caractères.")],
    )
    priorite = SelectField(
        "Priorité",
        choices=Priority.choices(),
        validators=[DataRequired(message="La priorité est requise.")],
    )
    date_debut_prevue = DateField(
        "Date de début prévue (facultative)", validators=[Optional()], format="%Y-%m-%d"
    )
    date_fin_prevue = DateField(
        "Date de fin prévue (facultative)", validators=[Optional()], format="%Y-%m-%d"
    )
    submit = SubmitField("Créer le projet")

    def validate_date_fin_prevue(self, field):
        if (
            field.data
            and self.date_debut_prevue.data
            and field.data < self.date_debut_prevue.data
        ):
            raise ValidationError("La date de fin prévue doit être postérieure à la date de début.")


class TacheForm(BaseForm):
    titre = StringField(
        "Titre",
        validators=[
            DataRequired(message="Le titre est requis."),
            Length(min=3, max=150, message="Le titre doit contenir entre 3 et 150 caractères."),
        ],
    )
    description = TextAreaField(
        "Description",
        validators=[Length(max=2000, message="La description est limitée à 2000 caractères.")],
    )
    priorite = SelectField(
        "Priorité",
        choices=TachePriority.choices(),
        validators=[DataRequired(message="La priorité est requise.")],
    )
    assigne_id = SelectField(
        "Assignée à",
        coerce=int,
        choices=[],
        default=0,
        validators=[Optional()],
    )
    date_limite = DateField(
        "Date limite (facultative)", validators=[Optional()], format="%Y-%m-%d"
    )
    submit = SubmitField("Créer la tâche")


class CommentaireForm(BaseForm):
    contenu = TextAreaField(
        "Commentaire",
        validators=[
            DataRequired(message="Le commentaire est requis."),
            Length(
                min=2,
                max=2000,
                message="Le commentaire doit contenir entre 2 et 2000 caractères.",
            ),
        ],
    )
    interne = BooleanField("Commentaire interne (non visible par le demandeur)")
    submit = SubmitField("Publier le commentaire")


class BlocageForm(BaseForm):
    motif = TextAreaField(
        "Motif du blocage",
        validators=[
            DataRequired(message="Le motif du blocage est requis."),
            Length(
                min=5,
                max=2000,
                message="Le motif doit contenir entre 5 et 2000 caractères.",
            ),
        ],
    )
    submit = SubmitField("Signaler le blocage")


class LivrableForm(BaseForm):
    titre = StringField(
        "Titre du livrable",
        validators=[
            DataRequired(message="Le titre est requis."),
            Length(min=3, max=150, message="Le titre doit contenir entre 3 et 150 caractères."),
        ],
    )
    description = TextAreaField(
        "Description",
        validators=[Length(max=5000, message="La description est limitée à 5000 caractères.")],
    )
    liens = TextAreaField(
        "Liens internes (facultatif)",
        validators=[Length(max=4000, message="Les liens sont limités à 4000 caractères.")],
    )
    fichier = FileField("Fichier joint (facultatif)")
    submit = SubmitField("Soumettre le livrable")

    def validate(self, extra_validators=None):
        if not super().validate(extra_validators=extra_validators):
            return False
        fichier = self.fichier.data
        a_un_fichier = bool(fichier and getattr(fichier, "filename", "").strip())
        if (
            not a_un_fichier
            and not (self.description.data or "").strip()
            and not (self.liens.data or "").strip()
        ):
            self.description.errors.append(
                "Ajoutez un fichier, une description ou un lien interne."
            )
            return False
        return True


class LivrableVersionForm(BaseForm):
    description = TextAreaField(
        "Description",
        validators=[Length(max=5000, message="La description est limitée à 5000 caractères.")],
    )
    liens = TextAreaField(
        "Liens internes (facultatif)",
        validators=[Length(max=4000, message="Les liens sont limités à 4000 caractères.")],
    )
    fichier = FileField("Fichier joint (facultatif)")
    submit = SubmitField("Soumettre la nouvelle version")

    def validate(self, extra_validators=None):
        if not super().validate(extra_validators=extra_validators):
            return False
        fichier = self.fichier.data
        a_un_fichier = bool(fichier and getattr(fichier, "filename", "").strip())
        if (
            not a_un_fichier
            and not (self.description.data or "").strip()
            and not (self.liens.data or "").strip()
        ):
            self.description.errors.append(
                "Ajoutez un fichier, une description ou un lien interne."
            )
            return False
        return True


class ValidationLivrableForm(BaseForm):
    commentaire = TextAreaField(
        "Commentaire de validation",
        validators=[Length(max=2000, message="Le commentaire est limité à 2000 caractères.")],
    )
    submit = SubmitField("Enregistrer la décision")


class ValidationDemandeurForm(BaseForm):
    commentaire = TextAreaField(
        "Commentaire (facultatif)",
        validators=[Length(max=2000, message="Le commentaire est limité à 2000 caractères.")],
    )
    submit = SubmitField("Valider la livraison")


class AdminUserCreateForm(BaseForm):
    nom = StringField(
        "Nom complet",
        validators=[
            DataRequired(message="Le nom est requis."),
            Length(min=2, max=120, message="Le nom doit contenir entre 2 et 120 caractères."),
        ],
    )
    username = StringField(
        "Nom d'utilisateur",
        validators=[
            DataRequired(message="Le nom d'utilisateur est requis."),
            Length(
                min=3,
                max=50,
                message="Le nom d'utilisateur doit contenir entre 3 et 50 caractères.",
            ),
            Regexp(
                r"^[A-Za-z0-9._-]+$",
                message="Seuls les lettres, chiffres, points, tirets et underscores sont autorisés.",
            ),
        ],
    )
    email = StringField(
        "Email",
        validators=[
            DataRequired(message="L'email est requis."),
            Email(message="Adresse email invalide."),
            Length(max=255, message="L'email est trop long."),
        ],
    )
    role = SelectField(
        "Rôle",
        choices=Role.choices(),
        validators=[DataRequired(message="Le rôle est requis.")],
    )
    password = PasswordField(
        "Mot de passe temporaire",
        validators=[
            DataRequired(message="Le mot de passe est requis."),
            Length(max=128, message="Le mot de passe est limité à 128 caractères."),
            mot_de_passe_fort,
        ],
    )
    confirm = PasswordField(
        "Confirmation du mot de passe",
        validators=[
            DataRequired(message="La confirmation est requise."),
            EqualTo("password", message="Les mots de passe ne correspondent pas."),
        ],
    )
    actif = BooleanField("Compte actif", default=True)
    submit = SubmitField("Créer l'utilisateur")

    def validate_nom(self, field):
        if len((field.data or "").strip()) < 2:
            raise ValidationError("Le nom doit contenir au moins 2 caractères.")

    def validate_username(self, field):
        if User.get_by_username(field.data):
            raise ValidationError("Ce nom d'utilisateur est déjà pris.")

    def validate_email(self, field):
        if User.get_by_email(field.data):
            raise ValidationError("Un compte existe déjà avec cet email.")


class AdminUserEditForm(BaseForm):
    nom = StringField(
        "Nom complet",
        validators=[
            DataRequired(message="Le nom est requis."),
            Length(min=2, max=120, message="Le nom doit contenir entre 2 et 120 caractères."),
        ],
    )
    email = StringField(
        "Email",
        validators=[
            DataRequired(message="L'email est requis."),
            Email(message="Adresse email invalide."),
            Length(max=255, message="L'email est trop long."),
        ],
    )
    role = SelectField(
        "Rôle",
        choices=Role.choices(),
        validators=[DataRequired(message="Le rôle est requis.")],
    )
    submit = SubmitField("Enregistrer les modifications")

    def __init__(self, *args, utilisateur=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.utilisateur = utilisateur

    def validate_nom(self, field):
        if len((field.data or "").strip()) < 2:
            raise ValidationError("Le nom doit contenir au moins 2 caractères.")

    def validate_email(self, field):
        existant = User.get_by_email(field.data)
        if existant is not None and (
            self.utilisateur is None or existant.id != self.utilisateur.id
        ):
            raise ValidationError("Un compte existe déjà avec cet email.")


class AdminPasswordResetForm(BaseForm):
    password = PasswordField(
        "Nouveau mot de passe",
        validators=[
            DataRequired(message="Le mot de passe est requis."),
            Length(max=128, message="Le mot de passe est limité à 128 caractères."),
            mot_de_passe_fort,
        ],
    )
    confirm = PasswordField(
        "Confirmation du nouveau mot de passe",
        validators=[
            DataRequired(message="La confirmation est requise."),
            EqualTo("password", message="Les mots de passe ne correspondent pas."),
        ],
    )
    submit = SubmitField("Réinitialiser le mot de passe")


class AdminParametresForm(BaseForm):
    nom_application = StringField(
        "Nom de l'application",
        validators=[
            DataRequired(message="Le nom de l'application est requis."),
            Length(
                min=2,
                max=80,
                message="Le nom de l'application doit contenir entre 2 et 80 caractères.",
            ),
        ],
    )
    nom_organisation = StringField(
        "Nom de l'organisation (facultatif)",
        validators=[Length(max=120, message="Le nom de l'organisation est trop long.")],
    )
    elements_par_page = IntegerField(
        "Éléments par page",
        validators=[
            DataRequired(message="Le nombre d'éléments par page est requis."),
            NumberRange(
                min=5, max=100, message="Le nombre d'éléments par page doit être compris entre 5 et 100."
            ),
        ],
    )
    taille_max_fichiers_mo = IntegerField(
        "Taille maximale des fichiers (Mo)",
        validators=[
            DataRequired(message="La taille maximale est requise."),
            NumberRange(
                min=1, max=1024, message="La taille maximale doit être comprise entre 1 et 1024 Mo."
            ),
        ],
    )
    afficher_organisation = BooleanField(
        "Afficher le nom de l'organisation dans le pied de page"
    )
    submit = SubmitField("Enregistrer les paramètres")

    def validate_nom_application(self, field):
        if len((field.data or "").strip()) < 2:
            raise ValidationError(
                "Le nom de l'application doit contenir au moins 2 caractères."
            )

    def validate_taille_max_fichiers_mo(self, field):
        if field.data is None:
            return
        limite_technique = int(
            current_app.config.get("LIVRABLES_TAILLE_MAX", 20 * 1024 * 1024)
        ) // (1024 * 1024)
        if limite_technique > 0 and field.data > limite_technique:
            raise ValidationError(
                f"La limite technique de l'installation est de {limite_technique} Mo."
            )
