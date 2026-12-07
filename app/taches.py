from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.forms import BlocageForm, CommentaireForm, TacheForm
from app.models import (
    AuditAction,
    AuditLog,
    CommentaireTache,
    Role,
    Tache,
    TacheStatut,
    User,
)
from app.permissions import role_required
from app.projets import MODULE_ROLES, get_projet_visible_or_403
from app.services.notifications import notifier, notifier_tache

taches = Blueprint("taches", __name__, url_prefix="/projets")


def get_tache_or_404(projet, tache_id):
    tache = db.session.get(Tache, tache_id)
    if tache is None or tache.projet_id != projet.id:
        abort(404)
    return tache


def get_commentaire_or_404(tache, commentaire_id):
    commentaire = db.session.get(CommentaireTache, commentaire_id)
    if commentaire is None or commentaire.tache_id != tache.id:
        abort(404)
    return commentaire


def lien_tache(projet, tache):
    return f"{url_for('projets.detail', projet_id=projet.id)}#tache-{tache.id}"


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


def choix_developpeurs(projet):
    if current_user.role == Role.DEVELOPPEUR:
        return [(current_user.id, current_user.nom)]
    return [(0, "Non assignée")] + [(membre.id, membre.nom) for membre in projet.equipe]


@taches.route("/<int:projet_id>/taches/nouvelle", methods=["GET", "POST"])
@login_required
@role_required(Role.DEVELOPPEUR, Role.ADMIN)
def nouvelle(projet_id):
    projet = get_projet_visible_or_403(projet_id)
    form = TacheForm()
    form.assigne_id.choices = choix_developpeurs(projet)

    if form.validate_on_submit():
        tache = Tache(
            projet_id=projet.id,
            titre=form.titre.data.strip(),
            description=(form.description.data or "").strip() or None,
            statut=TacheStatut.A_FAIRE,
            priorite=form.priorite.data,
            assigne_id=form.assigne_id.data or None,
            date_limite=form.date_limite.data,
        )
        db.session.add(tache)
        db.session.flush()
        auditer(projet, AuditAction.CREATION_TACHE, commentaire=tache.titre)
        if tache.assigne is not None:
            auditer(projet, AuditAction.AFFECTATION_TACHE, commentaire=tache.assigne.nom)
            notifier(
                tache.assigne,
                f"{current_user.nom} vous a assigné la tâche « {tache.titre} » "
                f"({projet.reference}).",
                lien=lien_tache(projet, tache),
                projet=projet,
                acteur=current_user,
            )
        db.session.commit()
        flash(f"La tâche « {tache.titre} » a été créée.", "success")
        return redirect(url_for("projets.detail", projet_id=projet.id))

    return render_template("taches/formulaire.html", form=form, projet=projet, tache=None)


@taches.route("/<int:projet_id>/taches/<int:tache_id>/modifier", methods=["GET", "POST"])
@login_required
@role_required(Role.DEVELOPPEUR, Role.ADMIN)
def modifier(projet_id, tache_id):
    projet = get_projet_visible_or_403(projet_id)
    tache = get_tache_or_404(projet, tache_id)
    if current_user.role == Role.DEVELOPPEUR and tache.assigne_id != current_user.id:
        abort(403)
    form = TacheForm(obj=tache)
    form.assigne_id.choices = choix_developpeurs(projet)
    form.submit.label.text = "Enregistrer les modifications"
    if request.method == "GET":
        form.assigne_id.data = tache.assigne_id or 0

    if form.validate_on_submit():
        ancien_assigne = tache.assigne
        nouveau_assigne_id = form.assigne_id.data or None
        tache.titre = form.titre.data.strip()
        tache.description = (form.description.data or "").strip() or None
        tache.priorite = form.priorite.data
        tache.date_limite = form.date_limite.data
        tache.assigne_id = nouveau_assigne_id

        auditer(projet, AuditAction.MODIFICATION_TACHE, commentaire=tache.titre)
        if nouveau_assigne_id is not None:
            if ancien_assigne is None or ancien_assigne.id != nouveau_assigne_id:
                nouveau_assigne = db.session.get(User, nouveau_assigne_id)
                auditer(projet, AuditAction.AFFECTATION_TACHE, commentaire=nouveau_assigne.nom)
                notifier(
                    nouveau_assigne,
                    f"{current_user.nom} vous a assigné la tâche « {tache.titre} » "
                    f"({projet.reference}).",
                    lien=lien_tache(projet, tache),
                    projet=projet,
                    acteur=current_user,
                )
        elif ancien_assigne is not None:
            auditer(
                projet,
                AuditAction.AFFECTATION_TACHE,
                commentaire=f"Désassignée de {ancien_assigne.nom}",
            )
        db.session.commit()
        flash(f"La tâche « {tache.titre} » a été mise à jour.", "success")
        return redirect(url_for("projets.detail", projet_id=projet.id))

    return render_template("taches/formulaire.html", form=form, projet=projet, tache=tache)


@taches.route("/<int:projet_id>/taches/<int:tache_id>/supprimer", methods=["POST"])
@login_required
@role_required(Role.DEVELOPPEUR, Role.ADMIN)
def supprimer(projet_id, tache_id):
    projet = get_projet_visible_or_403(projet_id)
    tache = get_tache_or_404(projet, tache_id)
    if current_user.role == Role.DEVELOPPEUR and tache.assigne_id != current_user.id:
        abort(403)
    titre = tache.titre
    db.session.delete(tache)
    auditer(projet, AuditAction.SUPPRESSION_TACHE, commentaire=titre)
    db.session.commit()
    flash(f"La tâche « {titre} » a été supprimée.", "success")
    return redirect(url_for("projets.detail", projet_id=projet.id))


@taches.route("/<int:projet_id>/taches/<int:tache_id>/statut", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def changer_statut(projet_id, tache_id):
    projet = get_projet_visible_or_403(projet_id)
    tache = get_tache_or_404(projet, tache_id)
    if not tache.peut_changer_statut(current_user):
        abort(403)

    cible = request.form.get("statut", "")
    if cible not in TacheStatut.ALL:
        flash("Statut de tâche invalide.", "error")
        return redirect(url_for("projets.detail", projet_id=projet.id))

    if cible == tache.statut:
        flash(f"La tâche « {tache.titre} » est déjà au statut {tache.statut_label}.", "info")
        return redirect(url_for("projets.detail", projet_id=projet.id))

    ancien = tache.statut
    tache.statut = cible
    auditer(
        projet,
        AuditAction.STATUT_TACHE,
        commentaire=tache.titre,
        ancien_statut=ancien,
        nouveau_statut=cible,
    )
    notifier_tache(
        tache,
        f"{current_user.nom} a fait passer la tâche « {tache.titre} » "
        f"({projet.reference}) au statut {tache.statut_label}.",
        acteur=current_user,
    )
    if cible == TacheStatut.TERMINE:
        notifier(
            projet.demande.demandeur,
            f"Une tâche du projet {projet.reference} est terminée : « {tache.titre} ».",
            lien=lien_tache(projet, tache),
            projet=projet,
            acteur=current_user,
        )
    db.session.commit()
    flash(
        f"La tâche « {tache.titre} » est maintenant au statut {tache.statut_label}.",
        "success",
    )
    return redirect(url_for("projets.detail", projet_id=projet.id))


def apercu_commentaire(tache, commentaire):
    if commentaire.interne:
        return f"{tache.titre} : commentaire interne (non divulgué)"
    return f"{tache.titre} : {commentaire.contenu[:400]}"


@taches.route("/<int:projet_id>/taches/<int:tache_id>/commentaires", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def ajouter_commentaire(projet_id, tache_id):
    projet = get_projet_visible_or_403(projet_id)
    tache = get_tache_or_404(projet, tache_id)
    if not tache.peut_commenter(current_user):
        abort(403)

    form = CommentaireForm()
    if form.validate_on_submit():
        commentaire = CommentaireTache(
            tache_id=tache.id,
            auteur_id=current_user.id,
            contenu=form.contenu.data.strip(),
            interne=form.interne.data,
        )
        db.session.add(commentaire)
        db.session.flush()
        auditer(
            projet,
            AuditAction.COMMENTAIRE_AJOUTE,
            commentaire=apercu_commentaire(tache, commentaire),
        )
        notifier_tache(
            tache,
            f"{current_user.nom} a commenté la tâche « {tache.titre} » "
            f"({projet.reference}).",
            acteur=current_user,
            inclure_demandeur=not commentaire.interne,
        )
        db.session.commit()
        flash("Le commentaire a été ajouté.", "success")
    else:
        for erreurs in form.errors.values():
            for erreur in erreurs:
                flash(erreur, "error")

    return redirect(lien_tache(projet, tache))


@taches.route(
    "/<int:projet_id>/taches/<int:tache_id>/commentaires/<int:commentaire_id>/modifier",
    methods=["GET", "POST"],
)
@login_required
@role_required(*MODULE_ROLES)
def modifier_commentaire(projet_id, tache_id, commentaire_id):
    projet = get_projet_visible_or_403(projet_id)
    tache = get_tache_or_404(projet, tache_id)
    commentaire = get_commentaire_or_404(tache, commentaire_id)
    if not commentaire.peut_etre_modifie_par(current_user):
        abort(403)

    form = CommentaireForm(obj=commentaire)
    form.submit.label.text = "Enregistrer le commentaire"
    if form.validate_on_submit():
        commentaire.contenu = form.contenu.data.strip()
        commentaire.interne = form.interne.data
        auditer(
            projet,
            AuditAction.COMMENTAIRE_MODIFIE,
            commentaire=apercu_commentaire(tache, commentaire),
        )
        db.session.commit()
        flash("Le commentaire a été mis à jour.", "success")
        return redirect(lien_tache(projet, tache))

    return render_template(
        "taches/commentaire_formulaire.html",
        form=form,
        projet=projet,
        tache=tache,
        commentaire=commentaire,
    )


@taches.route(
    "/<int:projet_id>/taches/<int:tache_id>/commentaires/<int:commentaire_id>/supprimer",
    methods=["POST"],
)
@login_required
@role_required(*MODULE_ROLES)
def supprimer_commentaire(projet_id, tache_id, commentaire_id):
    projet = get_projet_visible_or_403(projet_id)
    tache = get_tache_or_404(projet, tache_id)
    commentaire = get_commentaire_or_404(tache, commentaire_id)
    if not commentaire.peut_etre_modifie_par(current_user):
        abort(403)

    apercu = apercu_commentaire(tache, commentaire)
    db.session.delete(commentaire)
    auditer(projet, AuditAction.COMMENTAIRE_SUPPRIME, commentaire=apercu)
    db.session.commit()
    flash("Le commentaire a été supprimé.", "success")
    return redirect(lien_tache(projet, tache))


@taches.route("/<int:projet_id>/taches/<int:tache_id>/blocage", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def signaler_blocage(projet_id, tache_id):
    projet = get_projet_visible_or_403(projet_id)
    tache = get_tache_or_404(projet, tache_id)
    if not tache.peut_signaler_blocage(current_user):
        abort(403)

    form = BlocageForm()
    if form.validate_on_submit():
        tache.bloque = True
        tache.blocage_motif = form.motif.data.strip()
        tache.bloque_le = datetime.now()
        auditer(
            projet,
            AuditAction.BLOCAGE_SIGNALE,
            commentaire=f"{tache.titre} : {tache.blocage_motif[:400]}",
        )
        notifier(
            projet.responsable,
            f"{current_user.nom} a signalé un blocage sur la tâche « {tache.titre} » "
            f"({projet.reference}).",
            lien=lien_tache(projet, tache),
            projet=projet,
            acteur=current_user,
        )
        db.session.commit()
        flash(f"Le blocage de la tâche « {tache.titre} » a été signalé.", "success")
    else:
        for erreurs in form.errors.values():
            for erreur in erreurs:
                flash(erreur, "error")

    return redirect(lien_tache(projet, tache))


@taches.route("/<int:projet_id>/taches/<int:tache_id>/deblocage", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def resoudre_blocage(projet_id, tache_id):
    projet = get_projet_visible_or_403(projet_id)
    tache = get_tache_or_404(projet, tache_id)
    if not tache.peut_resoudre_blocage(current_user):
        abort(403)

    tache.bloque = False
    tache.blocage_motif = None
    tache.bloque_le = None
    auditer(projet, AuditAction.BLOCAGE_RESOLU, commentaire=tache.titre)
    notifier(
        projet.responsable,
        f"{current_user.nom} a résolu le blocage de la tâche « {tache.titre} » "
        f"({projet.reference}).",
        lien=lien_tache(projet, tache),
        projet=projet,
        acteur=current_user,
    )
    db.session.commit()
    flash(f"Le blocage de la tâche « {tache.titre} » a été résolu.", "success")
    return redirect(lien_tache(projet, tache))
