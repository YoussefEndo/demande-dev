from datetime import date, datetime, timedelta

from flask import url_for
from sqlalchemy import func, or_
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    DevelopmentRequest,
    Priority,
    Projet,
    ProjetStatus,
    RequestType,
    Role,
    Status,
    Tache,
    TachePriority,
    TacheStatut,
    User,
)
from app.services.parametres import elements_par_page

TAILLE_PAGE = 20
RESULTATS_PAR_CATEGORIE = 10
LONGUEUR_MAX_RECHERCHE = 100

PERIODES = {
    "7": 7,
    "30": 30,
    "90": 90,
    "365": 365,
}

PERIODE_CHOICES = [
    ("7", "7 derniers jours"),
    ("30", "30 derniers jours"),
    ("90", "90 derniers jours"),
    ("365", "12 derniers mois"),
]

GROUPES_DEMANDES = {
    "brouillons": (Status.BROUILLON,),
    "en_cours": (Status.SOUMISE, Status.EN_ANALYSE),
    "action": (Status.A_CLARIFIER,),
    "terminees": (Status.APPROUVEE, Status.REFUSEE),
}


def rechercher_q(valeur):
    return (valeur or "").strip()[:LONGUEUR_MAX_RECHERCHE]


def lire_page(args):
    try:
        page = int(args.get("page", "1"))
    except (TypeError, ValueError):
        return 1
    return page if page > 0 else 1


def parametres_pagination(**valeurs):
    return {
        cle: valeur
        for cle, valeur in valeurs.items()
        if valeur not in (None, "", 0, "0")
    }


def _motif_like(q):
    texte = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{texte}%"


def _contient(colonne, motif):
    return colonne.ilike(motif, escape="\\")


def _filtrer_periode(requete, colonne, periode):
    jours = PERIODES.get(periode)
    if jours is None:
        return requete
    seuil = datetime.now() - timedelta(days=jours)
    return requete.where(colonne >= seuil)


def _utilisateur_du_parametre(valeur, role):
    if not (valeur or "").isdigit():
        return None
    utilisateur = db.session.get(User, int(valeur))
    if utilisateur is None or utilisateur.role != role:
        return None
    return utilisateur


def _date_du_parametre(valeur):
    if not valeur:
        return None
    try:
        return date.fromisoformat(valeur)
    except ValueError:
        return None


def filtres_demandes(args, user):
    q = rechercher_q(args.get("q"))
    statut = args.get("statut", "")
    if statut not in Status.ALL:
        statut = ""
    priorite = args.get("priorite", "")
    if priorite not in Priority.ALL:
        priorite = ""
    type_demande = args.get("type_demande", "")
    if type_demande not in RequestType.ALL:
        type_demande = ""
    periode = args.get("periode", "")
    if periode not in PERIODES:
        periode = ""
    groupe = args.get("groupe", "")
    if user.role != Role.DEMANDEUR or groupe not in GROUPES_DEMANDES:
        groupe = ""

    demandeur = None
    if user.role in (Role.RESPONSABLE_IT, Role.ADMIN):
        demandeur = _utilisateur_du_parametre(
            args.get("demandeur", ""), Role.DEMANDEUR
        )

    return {
        "q": q,
        "statut": statut,
        "priorite": priorite,
        "type_demande": type_demande,
        "periode": periode,
        "groupe": groupe,
        "demandeur": demandeur,
        "demandeur_id": demandeur.id if demandeur is not None else "",
    }


def requete_demandes(user, filtres):
    requete = DevelopmentRequest.visible_for(user)
    if filtres["q"]:
        motif = _motif_like(filtres["q"])
        requete = requete.where(
            or_(
                _contient(DevelopmentRequest.titre, motif),
                _contient(DevelopmentRequest.description, motif),
                _contient(DevelopmentRequest.reference, motif),
                DevelopmentRequest.demandeur.has(_contient(User.nom, motif)),
            )
        )
    if filtres.get("groupe"):
        requete = requete.where(
            DevelopmentRequest.statut.in_(GROUPES_DEMANDES[filtres["groupe"]])
        )
    if filtres["statut"]:
        requete = requete.where(DevelopmentRequest.statut == filtres["statut"])
    if filtres["priorite"]:
        requete = requete.where(DevelopmentRequest.priorite == filtres["priorite"])
    if filtres["type_demande"]:
        requete = requete.where(
            DevelopmentRequest.type_demande == filtres["type_demande"]
        )
    requete = _filtrer_periode(
        requete, DevelopmentRequest.created_at, filtres["periode"]
    )
    if filtres["demandeur"] is not None:
        requete = requete.where(
            DevelopmentRequest.demandeur_id == filtres["demandeur"].id
        )
    return requete


def choix_demandeurs():
    return (
        db.session.execute(
            db.select(User)
            .where(User.role == Role.DEMANDEUR)
            .order_by(User.nom, User.id)
        )
        .scalars()
        .all()
    )


def filtres_projets(args):
    q = rechercher_q(args.get("q"))
    statut = args.get("statut", "")
    if statut not in ProjetStatus.ALL:
        statut = ""
    priorite = args.get("priorite", "")
    if priorite not in Priority.ALL:
        priorite = ""
    periode = args.get("periode", "")
    if periode not in PERIODES:
        periode = ""

    developpeur = _utilisateur_du_parametre(
        args.get("developpeur", ""), Role.DEVELOPPEUR
    )

    return {
        "q": q,
        "statut": statut,
        "priorite": priorite,
        "periode": periode,
        "developpeur": developpeur,
        "developpeur_id": developpeur.id if developpeur is not None else "",
    }


def requete_projets(user, filtres):
    requete = Projet.visible_pour(user)
    if filtres["q"]:
        motif = _motif_like(filtres["q"])
        requete = requete.where(
            or_(
                _contient(Projet.reference, motif),
                _contient(Projet.nom, motif),
                _contient(Projet.description, motif),
                Projet.demande.has(
                    or_(
                        _contient(DevelopmentRequest.reference, motif),
                        _contient(DevelopmentRequest.titre, motif),
                        DevelopmentRequest.demandeur.has(
                            _contient(User.nom, motif)
                        ),
                    )
                ),
            )
        )
    if filtres["statut"]:
        requete = requete.where(Projet.statut == filtres["statut"])
    if filtres["priorite"]:
        requete = requete.where(Projet.priorite == filtres["priorite"])
    requete = _filtrer_periode(requete, Projet.created_at, filtres["periode"])
    if filtres["developpeur"] is not None:
        requete = requete.where(
            Projet.equipe.any(User.id == filtres["developpeur"].id)
        )
    return requete


def choix_developpeurs(user):
    requete = db.select(User).where(User.role == Role.DEVELOPPEUR)
    if user.role not in (Role.RESPONSABLE_IT, Role.ADMIN):
        projets_visibles = Projet.visible_pour(user).with_only_columns(Projet.id)
        requete = requete.where(
            User.projets_affectes.any(Projet.id.in_(projets_visibles))
        )
    return db.session.execute(requete.order_by(User.nom, User.id)).scalars().all()


def filtres_taches(args):
    q = rechercher_q(args.get("q"))
    statut = args.get("statut", "")
    if statut not in TacheStatut.ALL:
        statut = ""
    priorite = args.get("priorite", "")
    if priorite not in TachePriority.ALL:
        priorite = ""
    date_limite = _date_du_parametre(args.get("date_limite", ""))
    assigne = _utilisateur_du_parametre(
        args.get("assigne", ""), Role.DEVELOPPEUR
    )
    return {
        "q": q,
        "statut": statut,
        "priorite": priorite,
        "date_limite": date_limite,
        "assigne": assigne,
        "assigne_id": assigne.id if assigne is not None else "",
        "retard": args.get("retard") == "1",
        "bloquee": args.get("bloquee") == "1",
    }


def requete_taches(user, filtres):
    requete = Tache.visible_pour(user)
    if filtres["q"]:
        motif = _motif_like(filtres["q"])
        requete = requete.where(
            or_(
                _contient(Tache.titre, motif),
                _contient(Tache.description, motif),
                Tache.projet.has(
                    or_(
                        _contient(Projet.reference, motif),
                        _contient(Projet.nom, motif),
                    )
                ),
                Tache.assigne.has(_contient(User.nom, motif)),
            )
        )
    if filtres["statut"]:
        requete = requete.where(Tache.statut == filtres["statut"])
    if filtres["priorite"]:
        requete = requete.where(Tache.priorite == filtres["priorite"])
    if filtres["assigne"] is not None:
        requete = requete.where(Tache.assigne_id == filtres["assigne"].id)
    if filtres["date_limite"] is not None:
        requete = requete.where(Tache.date_limite <= filtres["date_limite"])
    if filtres["retard"]:
        requete = requete.where(
            Tache.date_limite.is_not(None),
            Tache.date_limite < date.today(),
            Tache.statut != TacheStatut.TERMINE,
            Tache.projet.has(Projet.statut != ProjetStatus.CLOTURE),
        )
    if filtres["bloquee"]:
        requete = requete.where(Tache.bloque.is_(True))
    return requete


def requete_utilisateurs(q):
    requete = db.select(User)
    if q:
        motif = _motif_like(q)
        requete = requete.where(
            or_(
                _contient(User.nom, motif),
                _contient(User.username, motif),
                _contient(User.email, motif),
            )
        )
    return requete


def paginer(requete, page):
    taille_page = elements_par_page()
    pagination = db.paginate(
        requete, page=page, per_page=taille_page, error_out=False
    )
    if pagination.pages and page > pagination.pages:
        pagination = db.paginate(
            requete,
            page=pagination.pages,
            per_page=taille_page,
            error_out=False,
        )
    return pagination


def _total(requete, colonne):
    sous_requete = requete.order_by(None).with_only_columns(colonne).subquery()
    return db.session.scalar(db.select(func.count()).select_from(sous_requete)) or 0


def recherche_globale(user, q, limite=RESULTATS_PAR_CATEGORIE):
    if not q:
        return [], 0

    categories = []

    if user.role in (Role.DEMANDEUR, Role.RESPONSABLE_IT, Role.ADMIN):
        filtres = {
            "q": q,
            "statut": "",
            "priorite": "",
            "type_demande": "",
            "periode": "",
            "demandeur": None,
        }
        requete = requete_demandes(user, filtres)
        total = _total(requete, DevelopmentRequest.id)
        if total:
            resultats = (
                db.session.execute(
                    requete.options(selectinload(DevelopmentRequest.demandeur))
                    .order_by(
                        DevelopmentRequest.updated_at.desc(),
                        DevelopmentRequest.id.desc(),
                    )
                    .limit(limite)
                )
                .scalars()
                .all()
            )
            categories.append(
                {
                    "cle": "demandes",
                    "label": "Demandes",
                    "total": total,
                    "resultats": resultats,
                    "lien": url_for("demandes.liste", q=q),
                }
            )

    filtres = {
        "q": q,
        "statut": "",
        "priorite": "",
        "periode": "",
        "developpeur": None,
    }
    requete = requete_projets(user, filtres)
    total = _total(requete, Projet.id)
    if total:
        resultats = (
            db.session.execute(
                requete.options(
                    selectinload(Projet.demande),
                    selectinload(Projet.responsable),
                )
                .order_by(Projet.updated_at.desc(), Projet.id.desc())
                .limit(limite)
            )
            .scalars()
            .all()
        )
        categories.append(
            {
                "cle": "projets",
                "label": "Projets",
                "total": total,
                "resultats": resultats,
                "lien": url_for("projets.liste", q=q),
            }
        )

    filtres = {
        "q": q,
        "statut": "",
        "priorite": "",
        "date_limite": None,
        "assigne": None,
        "retard": False,
        "bloquee": False,
    }
    requete = requete_taches(user, filtres)
    total = _total(requete, Tache.id)
    if total:
        resultats = (
            db.session.execute(
                requete.options(
                    selectinload(Tache.projet),
                    selectinload(Tache.assigne),
                )
                .order_by(Tache.updated_at.desc(), Tache.id.desc())
                .limit(limite)
            )
            .scalars()
            .all()
        )
        categories.append(
            {
                "cle": "taches",
                "label": "Tâches",
                "total": total,
                "resultats": resultats,
                "lien": url_for("recherche.taches", q=q),
            }
        )

    if user.role == Role.ADMIN:
        requete = requete_utilisateurs(q)
        total = _total(requete, User.id)
        if total:
            resultats = (
                db.session.execute(
                    requete.order_by(User.nom, User.id).limit(limite)
                )
                .scalars()
                .all()
            )
            categories.append(
                {
                    "cle": "utilisateurs",
                    "label": "Utilisateurs",
                    "total": total,
                    "resultats": resultats,
                    "lien": url_for("main.admin_utilisateurs", q=q),
                }
            )

    return categories, sum(categorie["total"] for categorie in categories)
