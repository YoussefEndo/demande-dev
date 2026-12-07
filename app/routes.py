import os
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, logout_user
from sqlalchemy import func, inspect, text
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.forms import (
    AdminParametresForm,
    AdminPasswordResetForm,
    AdminUserCreateForm,
    AdminUserEditForm,
)
from app.i18n import tr
from app.models import (
    AdminAuditAction,
    AdminAuditLog,
    DevelopmentRequest,
    Projet,
    ProjetStatus,
    Role,
    Tache,
    TacheStatut,
    User,
)
from app.permissions import role_required
from app.services.parametres import obtenir_parametres
from app.services.recherche import (
    lire_page,
    paginer,
    parametres_pagination,
    rechercher_q,
    requete_utilisateurs,
)
from app.services.tableau_bord import contexte_tableau_bord

main = Blueprint("main", __name__)

ROLE_VARIANTS = {
    Role.DEMANDEUR: "neutral",
    Role.DEVELOPPEUR: "warning",
    Role.ADMIN: "success",
}


def _utilisateur_ou_404(user_id):
    utilisateur = db.session.get(User, user_id)
    if utilisateur is None:
        abort(404)
    return utilisateur


def _compter_admins_actifs(exclure_id=None):
    requete = db.select(func.count()).select_from(User).where(
        User.role == Role.ADMIN, User.actif.is_(True)
    )
    if exclure_id is not None:
        requete = requete.where(User.id != exclure_id)
    return db.session.scalar(requete) or 0


def _est_dernier_admin_actif(utilisateur):
    return (
        utilisateur.role == Role.ADMIN
        and utilisateur.actif
        and _compter_admins_actifs(exclure_id=utilisateur.id) == 0
    )


def _journaliser(action, cible=None, details=None):
    db.session.add(
        AdminAuditLog(
            acteur_id=current_user.id,
            cible_utilisateur_id=cible.id if cible is not None else None,
            action=action,
            details=details,
        )
    )


@main.route("/health")
def health():
    etat = {
        "status": "ok",
        "database": "ok",
        "migration": "non_initialisee",
        "environment": current_app.config.get("ENVIRONMENT", "unknown"),
        "livrables": "indisponible",
    }
    try:
        db.session.execute(text("SELECT 1"))
        inspecteur = inspect(db.engine)
        if inspecteur.has_table("alembic_version"):
            etat["migration"] = db.session.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar()
        dossier_livrables = Path(current_app.config["LIVRABLES_DOSSIER"])
        if dossier_livrables.is_dir() and os.access(dossier_livrables, os.W_OK):
            etat["livrables"] = "ok"
    except Exception:
        current_app.logger.exception("Echec du controle de sante")
        return jsonify(status="error", database="error"), 503

    environnement = current_app.config.get("ENVIRONMENT")
    if environnement == "production" and etat["livrables"] != "ok":
        etat["status"] = "error"
        return jsonify(etat), 503
    if (
        environnement == "production"
        and etat["migration"] == "non_initialisee"
    ):
        etat["status"] = "error"
        return jsonify(etat), 503

    # Restreindre les détails techniques hors production ou loopback.
    if environnement == "production" and request.remote_addr not in (
        "127.0.0.1",
        "::1",
    ):
        etat.pop("environment", None)
        etat.pop("migration", None)
        etat.pop("livrables", None)
    return jsonify(etat)


@main.route("/")
@login_required
def index():
    contexte = contexte_tableau_bord(current_user, request.args)
    return render_template("dashboard.html", **contexte)


def _compter(requete):
    return db.session.execute(requete).scalar_one()


def _stats_profil(user):
    projets_visibles = Projet.visible_pour(user).subquery()
    if user.role == Role.DEMANDEUR:
        return [
            (
                _compter(
                    db.select(func.count())
                    .select_from(DevelopmentRequest)
                    .where(DevelopmentRequest.demandeur_id == user.id)
                ),
                tr("demande(s) déposée(s)"),
                "file",
            ),
            (
                _compter(db.select(func.count()).select_from(projets_visibles)),
                tr("projet(s) en cours"),
                "folder",
            ),
        ]
    if user.role == Role.DEVELOPPEUR:
        return [
            (
                _compter(db.select(func.count()).select_from(projets_visibles)),
                tr("projet(s) affecté(s)"),
                "folder",
            ),
            (
                _compter(
                    db.select(func.count())
                    .select_from(Tache)
                    .where(
                        Tache.assigne_id == user.id,
                        Tache.statut != TacheStatut.TERMINE,
                    )
                ),
                tr("tâche(s) active(s)"),
                "check",
            ),
        ]
    return [
        (
            _compter(
                db.select(func.count())
                .select_from(Projet)
                .where(Projet.statut != ProjetStatus.CLOTURE)
            ),
            tr("projet(s) en cours de suivi"),
            "folder",
        ),
        (
            _compter(
                db.select(func.count())
                .select_from(DevelopmentRequest)
                .where(
                    DevelopmentRequest.statut.in_(
                        ["SOUMISE", "EN_ANALYSE", "A_CLARIFIER", "APPROUVEE"]
                    )
                )
            ),
            tr("demande(s) à traiter"),
            "inbox",
        ),
    ]


@main.route("/profil")
@login_required
def profil():
    if current_user.role == Role.DEMANDEUR:
        espace_label = tr("Espace demandeur")
        liens_profil = [
            (tr("Mes demandes"), url_for("demandes.liste")),
            (tr("Mes projets"), url_for("projets.liste")),
        ]
    elif current_user.role == Role.DEVELOPPEUR:
        espace_label = tr("Espace développeur")
        liens_profil = [
            (tr("Mes projets"), url_for("projets.liste")),
            (tr("Mes tâches"), url_for("recherche.taches")),
        ]
    else:
        espace_label = tr("Espace IT")
        liens_profil = [
            (tr("Gérer les utilisateurs"), url_for("main.admin_utilisateurs")),
            (tr("Journal d'audit"), url_for("main.admin_audit")),
            (tr("Paramètres"), url_for("main.admin_parametres")),
        ]

    return render_template(
        "profil.html",
        espace_label=espace_label,
        stats_profil=_stats_profil(current_user),
        liens_profil=liens_profil,
    )


@main.route("/administration/utilisateurs")
@login_required
@role_required(Role.ADMIN)
def admin_utilisateurs():
    q = rechercher_q(request.args.get("q"))
    role = request.args.get("role", "")
    if role not in Role.CHOICES:
        role = ""
    statut = request.args.get("statut", "")
    if statut not in ("actif", "inactif"):
        statut = ""

    requete = requete_utilisateurs(q)
    if role:
        requete = requete.where(User.role == role)
    if statut == "actif":
        requete = requete.where(User.actif.is_(True))
    elif statut == "inactif":
        requete = requete.where(User.actif.is_(False))

    pagination = paginer(requete.order_by(User.id.desc()), lire_page(request.args))
    return render_template(
        "admin/utilisateurs.html",
        users=pagination.items,
        pagination=pagination,
        params_pagination=parametres_pagination(q=q, role=role, statut=statut),
        filtre_q=q,
        filtre_role=role,
        filtre_statut=statut,
        role_choices=[("", "Tous les rôles")] + Role.choices(),
        statut_choices=[
            ("", "Tous les statuts"),
            ("actif", "Actifs"),
            ("inactif", "Désactivés"),
        ],
        role_variants=ROLE_VARIANTS,
    )


@main.route("/administration/utilisateurs/nouveau", methods=["GET", "POST"])
@login_required
@role_required(Role.ADMIN)
def admin_utilisateur_nouveau():
    form = AdminUserCreateForm()
    if form.validate_on_submit():
        utilisateur = User(
            nom=form.nom.data.strip(),
            username=User.normaliser_username(form.username.data),
            email=form.email.data.strip().lower(),
            role=form.role.data,
            actif=bool(form.actif.data) if "actif" in request.form else False,
        )
        utilisateur.set_password(form.password.data)
        db.session.add(utilisateur)
        db.session.flush()
        _journaliser(
            AdminAuditAction.UTILISATEUR_CREE,
            cible=utilisateur,
            details=f"Compte créé avec le rôle {utilisateur.role_label}.",
        )
        db.session.commit()
        flash(f"Le compte de {utilisateur.nom} a été créé.", "success")
        return redirect(url_for("main.admin_utilisateurs"))

    return render_template(
        "admin/utilisateur_formulaire.html",
        form=form,
        mode_creation=True,
        utilisateur=None,
    )


@main.route(
    "/administration/utilisateurs/<int:user_id>/modifier", methods=["GET", "POST"]
)
@login_required
@role_required(Role.ADMIN)
def admin_utilisateur_modifier(user_id):
    utilisateur = _utilisateur_ou_404(user_id)
    form = AdminUserEditForm(obj=utilisateur, utilisateur=utilisateur)

    if form.validate_on_submit():
        ancien_role = utilisateur.role
        nouveau_role = form.role.data
        if (
            nouveau_role != Role.ADMIN
            and _est_dernier_admin_actif(utilisateur)
        ):
            form.role.errors.append(
                "Impossible de retirer le rôle ADMIN au dernier administrateur actif."
            )
        else:
            modifications = []
            nom = form.nom.data.strip()
            email = form.email.data.strip().lower()
            if utilisateur.nom != nom:
                modifications.append("nom")
            if utilisateur.email != email:
                modifications.append("email")
            if utilisateur.role != nouveau_role:
                modifications.append("rôle")

            if not modifications:
                flash("Aucune modification n'a été enregistrée.", "info")
                return redirect(url_for("main.admin_utilisateurs"))

            utilisateur.nom = nom
            utilisateur.email = email
            utilisateur.role = nouveau_role
            _journaliser(
                AdminAuditAction.UTILISATEUR_MODIFIE,
                cible=utilisateur,
                details="Champs modifiés : " + ", ".join(modifications) + ".",
            )
            if ancien_role != nouveau_role:
                _journaliser(
                    AdminAuditAction.ROLE_MODIFIE,
                    cible=utilisateur,
                    details=(
                        f"{Role.LABELS.get(ancien_role, ancien_role)} → "
                        f"{Role.LABELS.get(nouveau_role, nouveau_role)}."
                    ),
                )
            db.session.commit()
            flash(f"Le compte de {utilisateur.nom} a été mis à jour.", "success")
            if utilisateur.id == current_user.id and utilisateur.role != Role.ADMIN:
                flash(
                    "Votre compte n'est plus administrateur. Vous avez été redirigé.",
                    "info",
                )
                return redirect(url_for("main.index"))
            return redirect(url_for("main.admin_utilisateurs"))

    return render_template(
        "admin/utilisateur_formulaire.html",
        form=form,
        mode_creation=False,
        utilisateur=utilisateur,
    )


@main.route(
    "/administration/utilisateurs/<int:user_id>/statut", methods=["POST"]
)
@login_required
@role_required(Role.ADMIN)
def admin_utilisateur_statut(user_id):
    utilisateur = _utilisateur_ou_404(user_id)
    if utilisateur.actif and _est_dernier_admin_actif(utilisateur):
        flash(
            "Impossible de désactiver le dernier administrateur actif.",
            "error",
        )
        return redirect(url_for("main.admin_utilisateurs"))

    est_utilisateur_courant = utilisateur.id == current_user.id
    utilisateur.actif = not utilisateur.actif
    action = (
        AdminAuditAction.UTILISATEUR_ACTIVE
        if utilisateur.actif
        else AdminAuditAction.UTILISATEUR_DESACTIVE
    )
    _journaliser(
        action,
        cible=utilisateur,
        details="Compte activé." if utilisateur.actif else "Compte désactivé.",
    )
    db.session.commit()

    if not utilisateur.actif and est_utilisateur_courant:
        logout_user()
        flash(
            "Votre compte a été désactivé. Contactez un autre administrateur.",
            "info",
        )
        return redirect(url_for("auth.login"))

    etat = "activé" if utilisateur.actif else "désactivé"
    flash(f"Le compte de {utilisateur.nom} a été {etat}.", "success")
    return redirect(url_for("main.admin_utilisateurs"))


@main.route(
    "/administration/utilisateurs/<int:user_id>/mot-de-passe",
    methods=["GET", "POST"],
)
@login_required
@role_required(Role.ADMIN)
def admin_utilisateur_mot_de_passe(user_id):
    utilisateur = _utilisateur_ou_404(user_id)
    form = AdminPasswordResetForm()
    if form.validate_on_submit():
        utilisateur.set_password(form.password.data)
        _journaliser(
            AdminAuditAction.MOT_DE_PASSE_REINITIALISE,
            cible=utilisateur,
            details="Mot de passe réinitialisé par un administrateur.",
        )
        db.session.commit()
        flash(
            f"Le mot de passe de {utilisateur.nom} a été réinitialisé.",
            "success",
        )
        return redirect(url_for("main.admin_utilisateurs"))

    return render_template(
        "admin/reinitialiser_mot_de_passe.html",
        form=form,
        utilisateur=utilisateur,
    )


@main.route("/administration/parametres", methods=["GET", "POST"])
@login_required
@role_required(Role.ADMIN)
def admin_parametres():
    parametres = obtenir_parametres()
    form = AdminParametresForm(obj=parametres)

    if form.validate_on_submit():
        nom_application = form.nom_application.data.strip()
        nom_organisation = (form.nom_organisation.data or "").strip()
        elements_par_page = form.elements_par_page.data
        taille_max_fichiers_mo = form.taille_max_fichiers_mo.data
        afficher_organisation = form.afficher_organisation.data

        modifications = []
        if parametres.nom_application != nom_application:
            modifications.append("Nom de l'application")
        if parametres.nom_organisation != nom_organisation:
            modifications.append("Nom de l'organisation")
        if parametres.elements_par_page != elements_par_page:
            modifications.append("Éléments par page")
        if parametres.taille_max_fichiers_mo != taille_max_fichiers_mo:
            modifications.append("Taille maximale des fichiers")
        if parametres.afficher_organisation != afficher_organisation:
            modifications.append("Affichage de l'organisation")

        if modifications:
            parametres.nom_application = nom_application
            parametres.nom_organisation = nom_organisation
            parametres.elements_par_page = elements_par_page
            parametres.taille_max_fichiers_mo = taille_max_fichiers_mo
            parametres.afficher_organisation = afficher_organisation
            _journaliser(
                AdminAuditAction.PARAMETRES_MODIFIES,
                details="Paramètres modifiés : " + ", ".join(modifications) + ".",
            )
            db.session.commit()
            flash("Les paramètres généraux ont été enregistrés.", "success")
        else:
            flash("Aucune modification n'a été enregistrée.", "info")
        return redirect(url_for("main.admin_parametres"))

    return render_template("admin/parametres.html", form=form)


@main.route("/administration/audit")
@login_required
@role_required(Role.ADMIN)
def admin_audit():
    pagination = paginer(
        db.select(AdminAuditLog)
        .options(
            selectinload(AdminAuditLog.acteur),
            selectinload(AdminAuditLog.cible_utilisateur),
        )
        .order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc()),
        lire_page(request.args),
    )
    return render_template(
        "admin/audit.html",
        entrees=pagination.items,
        pagination=pagination,
        params_pagination=parametres_pagination(),
    )
