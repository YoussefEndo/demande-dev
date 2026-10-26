from flask import Blueprint, render_template, request
from flask_login import current_user, login_required
from sqlalchemy.orm import selectinload

from app.models import (
    ProjetStatus,
    Role,
    Status,
    Tache,
    TachePriority,
    TacheStatut,
)
from app.permissions import role_required
from app.services.recherche import (
    choix_developpeurs,
    filtres_taches,
    lire_page,
    paginer,
    parametres_pagination,
    recherche_globale,
    rechercher_q,
    requete_taches,
)

recherche = Blueprint("recherche", __name__)


@recherche.route("/recherche")
@login_required
def index():
    q = rechercher_q(request.args.get("q"))
    categories, total = recherche_globale(current_user, q)
    return render_template(
        "recherche.html",
        q=q,
        categories=categories,
        total=total,
        status_variants=Status.BADGE_VARIANTS,
        projet_statut_variants=ProjetStatus.BADGE_VARIANTS,
        tache_statut_variants=TacheStatut.BADGE_VARIANTS,
    )


@recherche.route("/taches")
@login_required
@role_required(*Role.CHOICES)
def taches():
    filtres = filtres_taches(request.args)
    requete = requete_taches(current_user, filtres).options(
        selectinload(Tache.projet),
        selectinload(Tache.assigne),
    )
    pagination = paginer(
        requete.order_by(Tache.updated_at.desc(), Tache.id.desc()),
        lire_page(request.args),
    )

    params = parametres_pagination(
        q=filtres["q"],
        statut=filtres["statut"],
        priorite=filtres["priorite"],
        assigne=filtres["assigne_id"],
        date_limite=(
            filtres["date_limite"].isoformat()
            if filtres["date_limite"] is not None
            else ""
        ),
        retard="1" if filtres["retard"] else "",
        bloquee="1" if filtres["bloquee"] else "",
    )

    return render_template(
        "taches/liste.html",
        taches=pagination.items,
        pagination=pagination,
        params_pagination=params,
        filtres=filtres,
        statut_choices=TacheStatut.choices(),
        priorite_choices=TachePriority.choices(),
        assigne_choices=choix_developpeurs(current_user),
        tache_statut_variants=TacheStatut.BADGE_VARIANTS,
        tache_priority_variants=TachePriority.BADGE_VARIANTS,
    )
