from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.forms import (
    LivrableForm,
    LivrableVersionForm,
    ValidationDemandeurForm,
    ValidationLivrableForm,
)
from app.models import (
    AuditAction,
    AuditLog,
    Livrable,
    LivrableStatut,
    LivrableVersion,
    ProjetStatus,
    Role,
    transition_projet_autorisee,
)
from app.permissions import role_required
from app.projets import MODULE_ROLES, get_projet_visible_or_403
from app.services.livrables import (
    chemin_fichier,
    enregistrer_fichier,
    supprimer_fichier,
    valider_liens,
)
from app.services.notifications import notifier

livrables = Blueprint("livrables", __name__, url_prefix="/livrables")


def get_livrable_or_404(livrable_id):
    livrable = db.session.get(Livrable, livrable_id)
    if livrable is None:
        abort(404)
    if not livrable.peut_etre_vu_par(current_user):
        abort(403)
    return livrable


def auditer(projet, action, commentaire=None, ancien_statut=None, nouveau_statut=None):
    db.session.add(
        AuditLog(
            demande_id=projet.demande_id,
            projet_id=projet.id,
            user_id=current_user.id,
            action=action,
            ancien_statut=ancien_statut,
            nouveau_statut=nouveau_statut,
            commentaire=commentaire,
        )
    )


def lien_livrable(livrable):
    return url_for("livrables.detail", livrable_id=livrable.id)


def description_version(livrable, version):
    return f"{livrable.titre} — version {version.numero}"


def construire_version(form, livrable, projet, numero):
    liens, erreur = valider_liens(form.liens.data)
    if erreur:
        form.liens.errors.append(erreur)
        return None, erreur

    infos_fichier, erreur = enregistrer_fichier(form.fichier.data, projet.id)
    if erreur:
        form.fichier.errors.append(erreur)
        return None, erreur

    version = LivrableVersion(
        livrable_id=livrable.id,
        numero=numero,
        description=(form.description.data or "").strip() or None,
        liens=liens,
        auteur_id=current_user.id,
        statut=LivrableStatut.EN_ATTENTE,
    )
    if infos_fichier:
        version.fichier_nom_original = infos_fichier["fichier_nom_original"]
        version.fichier_stocke = infos_fichier["fichier_stocke"]
        version.fichier_mime = infos_fichier["fichier_mime"]
        version.fichier_taille = infos_fichier["fichier_taille"]
    return version, None


@livrables.route("/projet/<int:projet_id>/nouveau", methods=["GET", "POST"])
@login_required
@role_required(Role.DEVELOPPEUR)
def nouveau(projet_id):
    projet = get_projet_visible_or_403(projet_id)
    if not any(membre.id == current_user.id for membre in projet.equipe):
        abort(403)
    if projet.statut == ProjetStatus.CLOTURE:
        flash("Impossible de déposer un livrable sur un projet clôturé.", "error")
        return redirect(url_for("projets.detail", projet_id=projet.id))

    form = LivrableForm()
    if form.validate_on_submit():
        livrable = Livrable(
            projet_id=projet.id,
            titre=form.titre.data.strip(),
            auteur_id=current_user.id,
        )
        db.session.add(livrable)
        db.session.flush()

        version, erreur = construire_version(form, livrable, projet, 1)
        if erreur is None:
            db.session.add(version)
            auditer(
                projet,
                AuditAction.LIVRABLE_SOUMIS,
                commentaire=description_version(livrable, version),
            )
            notifier(
                projet.responsable,
                f"{current_user.nom} a soumis le livrable « {livrable.titre} » "
                f"(v1) pour le projet {projet.reference}.",
                lien=lien_livrable(livrable),
                projet=projet,
                acteur=current_user,
            )
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
                if version.fichier_stocke:
                    supprimer_fichier(version.fichier_stocke)
                raise
            flash(f"Le livrable « {livrable.titre} » a été soumis pour validation.", "success")
            return redirect(lien_livrable(livrable))

        db.session.rollback()

    return render_template("livrables/formulaire.html", form=form, projet=projet, livrable=None)


@livrables.route("/<int:livrable_id>")
@login_required
@role_required(*MODULE_ROLES)
def detail(livrable_id):
    livrable = get_livrable_or_404(livrable_id)
    version = livrable.derniere_version
    projet = livrable.projet

    peut_valider = (
        current_user.role == Role.RESPONSABLE_IT
        and version is not None
        and version.statut == LivrableStatut.EN_ATTENTE
        and projet.statut != ProjetStatus.CLOTURE
    )
    peut_valider_demandeur = (
        current_user.id == projet.demande.demandeur_id
        and version is not None
        and version.statut == LivrableStatut.ACCEPTE
        and not version.demandeur_a_valide
        and projet.statut != ProjetStatus.CLOTURE
    )

    return render_template(
        "livrables/detail.html",
        livrable=livrable,
        version=version,
        projet=projet,
        peut_valider=peut_valider,
        peut_valider_demandeur=peut_valider_demandeur,
        peut_soumettre_version=livrable.peut_soumettre_version(current_user),
        statut_variants=LivrableStatut.BADGE_VARIANTS,
        form_validation=ValidationLivrableForm(),
        form_demandeur=ValidationDemandeurForm(),
    )


@livrables.route("/<int:livrable_id>/versions/nouvelle", methods=["GET", "POST"])
@login_required
@role_required(Role.DEVELOPPEUR)
def nouvelle_version(livrable_id):
    livrable = get_livrable_or_404(livrable_id)
    if not livrable.peut_soumettre_version(current_user):
        abort(403)

    projet = livrable.projet
    version_precedente = livrable.derniere_version
    form = LivrableVersionForm()

    if form.validate_on_submit():
        version, erreur = construire_version(
            form, livrable, projet, version_precedente.numero + 1
        )
        if erreur is None:
            db.session.add(version)
            auditer(
                projet,
                AuditAction.LIVRABLE_SOUMIS,
                commentaire=description_version(livrable, version),
            )
            notifier(
                projet.responsable,
                f"{current_user.nom} a soumis la version {version.numero} du livrable "
                f"« {livrable.titre} » ({projet.reference}).",
                lien=lien_livrable(livrable),
                projet=projet,
                acteur=current_user,
            )
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
                if version.fichier_stocke:
                    supprimer_fichier(version.fichier_stocke)
                raise
            flash(
                f"La version {version.numero} du livrable « {livrable.titre} » a été soumise.",
                "success",
            )
            return redirect(lien_livrable(livrable))

    return render_template(
        "livrables/formulaire.html",
        form=form,
        projet=projet,
        livrable=livrable,
        version_precedente=version_precedente,
    )


@livrables.route("/<int:livrable_id>/validation", methods=["POST"])
@login_required
@role_required(Role.RESPONSABLE_IT)
def valider(livrable_id):
    livrable = get_livrable_or_404(livrable_id)
    projet = livrable.projet
    version = livrable.derniere_version
    if version is None or projet.statut == ProjetStatus.CLOTURE:
        flash("Ce livrable ne peut plus être validé.", "error")
        return redirect(lien_livrable(livrable))
    if version.statut != LivrableStatut.EN_ATTENTE:
        flash("Ce livrable a déjà fait l'objet d'une décision.", "info")
        return redirect(lien_livrable(livrable))

    form = ValidationLivrableForm()
    if not form.validate_on_submit():
        for erreurs in form.errors.values():
            for erreur in erreurs:
                flash(erreur, "error")
        return redirect(lien_livrable(livrable))

    decision = request.form.get("decision", "")
    commentaire = (form.commentaire.data or "").strip()

    if decision == "CORRIGER":
        if len(commentaire) < 5:
            flash(
                "Un commentaire explicatif d'au moins 5 caractères est obligatoire "
                "pour demander des corrections.",
                "error",
            )
            return redirect(lien_livrable(livrable))
        version.statut = LivrableStatut.A_CORRIGER
        version.commentaire_validation = commentaire
        version.valide_par_id = current_user.id
        version.valide_le = datetime.now()
        auditer(
            projet,
            AuditAction.LIVRABLE_A_CORRIGER,
            commentaire=f"{description_version(livrable, version)} : {commentaire[:400]}",
        )
        notifier(
            version.auteur,
            f"Des corrections sont demandées sur le livrable « {livrable.titre} » "
            f"({projet.reference}) : {commentaire[:200]}",
            lien=lien_livrable(livrable),
            projet=projet,
            acteur=current_user,
        )
        message = "Les corrections ont été demandées au développeur."
    elif decision == "ACCEPTER":
        version.statut = LivrableStatut.ACCEPTE
        version.commentaire_validation = commentaire or None
        version.valide_par_id = current_user.id
        version.valide_le = datetime.now()
        auditer(
            projet,
            AuditAction.LIVRABLE_ACCEPTE,
            commentaire=(
                f"{description_version(livrable, version)}"
                + (f" : {commentaire[:400]}" if commentaire else "")
            ),
        )
        notifier(
            version.auteur,
            f"Le livrable « {livrable.titre} » ({projet.reference}) a été accepté "
            "techniquement.",
            lien=lien_livrable(livrable),
            projet=projet,
            acteur=current_user,
        )
        notifier(
            projet.demande.demandeur,
            f"Le livrable « {livrable.titre} » du projet {projet.reference} est prêt "
            "pour votre validation.",
            lien=lien_livrable(livrable),
            projet=projet,
            acteur=current_user,
        )
        message = "Le livrable a été accepté techniquement."
    else:
        flash("Décision de validation invalide.", "error")
        return redirect(lien_livrable(livrable))

    db.session.commit()
    flash(message, "success")
    return redirect(lien_livrable(livrable))


@livrables.route("/<int:livrable_id>/validation-demandeur", methods=["POST"])
@login_required
@role_required(Role.DEMANDEUR)
def valider_demandeur(livrable_id):
    livrable = get_livrable_or_404(livrable_id)
    projet = livrable.projet
    version = livrable.derniere_version

    if projet.demande.demandeur_id != current_user.id:
        abort(403)
    if version is None or projet.statut == ProjetStatus.CLOTURE:
        flash("Cette livraison ne peut plus être validée.", "error")
        return redirect(lien_livrable(livrable))
    if version.statut != LivrableStatut.ACCEPTE:
        flash("La validation technique du Responsable IT est requise avant la vôtre.", "error")
        return redirect(lien_livrable(livrable))
    if version.demandeur_a_valide:
        flash("Vous avez déjà validé cette livraison.", "info")
        return redirect(lien_livrable(livrable))

    form = ValidationDemandeurForm()
    if not form.validate_on_submit():
        for erreurs in form.errors.values():
            for erreur in erreurs:
                flash(erreur, "error")
        return redirect(lien_livrable(livrable))

    commentaire = (form.commentaire.data or "").strip()
    version.demandeur_id = current_user.id
    version.demandeur_valide_le = datetime.now()
    version.commentaire_demandeur = commentaire or None
    auditer(
        projet,
        AuditAction.LIVRABLE_VALIDE_DEMANDEUR,
        commentaire=(
            description_version(livrable, version)
            + (f" : {commentaire[:400]}" if commentaire else "")
        ),
    )

    if projet.statut == ProjetStatus.EN_VALIDATION and transition_projet_autorisee(
        projet.statut, ProjetStatus.LIVRE
    ):
        ancien = projet.statut
        projet.statut = ProjetStatus.LIVRE
        auditer(
            projet,
            AuditAction.TRANSITION_PROJET,
            commentaire="Livraison validée par le demandeur.",
            ancien_statut=ancien,
            nouveau_statut=ProjetStatus.LIVRE,
        )

    notifier(
        version.auteur,
        f"Le demandeur a validé la livraison « {livrable.titre} » "
        f"du projet {projet.reference}.",
        lien=lien_livrable(livrable),
        projet=projet,
        acteur=current_user,
    )
    notifier(
        projet.responsable,
        f"La livraison « {livrable.titre} » du projet {projet.reference} a été validée "
        "par le demandeur.",
        lien=lien_livrable(livrable),
        projet=projet,
        acteur=current_user,
    )
    db.session.commit()
    flash("La livraison a été validée. Le projet peut être clôturé.", "success")
    return redirect(lien_livrable(livrable))


@livrables.route("/<int:livrable_id>/versions/<int:version_id>/fichier")
@login_required
@role_required(*MODULE_ROLES)
def telecharger(livrable_id, version_id):
    livrable = get_livrable_or_404(livrable_id)
    version = db.session.get(LivrableVersion, version_id)
    if version is None or version.livrable_id != livrable.id:
        abort(404)

    chemin = chemin_fichier(version)
    if chemin is None:
        abort(404)

    response = send_file(
        chemin,
        as_attachment=True,
        download_name=version.fichier_nom_original,
        mimetype=version.fichier_mime or "application/octet-stream",
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response
