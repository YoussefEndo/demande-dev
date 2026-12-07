from datetime import date, datetime, timedelta

from sqlalchemy import and_, func
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    AuditAction,
    AuditLog,
    DevelopmentRequest,
    Livrable,
    LivrableStatut,
    LivrableVersion,
    Notification,
    Priority,
    Projet,
    ProjetStatus,
    Role,
    Status,
    Tache,
    TachePriority,
    TacheStatut,
    User,
)

PROJETS_EN_COURS = (
    ProjetStatus.PLANIFIE,
    ProjetStatus.EN_DEVELOPPEMENT,
    ProjetStatus.EN_TEST,
    ProjetStatus.EN_VALIDATION,
)

PERIODES = {
    "7": 7,
    "30": 30,
    "90": 90,
    "365": 365,
}

PERIODE_LABELS = {
    "7": "7 derniers jours",
    "30": "30 derniers jours",
    "90": "90 derniers jours",
    "365": "12 derniers mois",
}

DEMANDES_A_TRAITER = (Status.SOUMISE, Status.EN_ANALYSE, Status.A_CLARIFIER)


def _comptes(rows, valeurs):
    comptes = {valeur: 0 for valeur in valeurs}
    for valeur, nombre in rows:
        comptes[valeur] = nombre
    return comptes


def _stats_demandes(user):
    base = (
        DevelopmentRequest.visible_for(user)
        .with_only_columns(DevelopmentRequest.id, DevelopmentRequest.statut)
        .subquery()
    )
    rows = db.session.execute(
        db.select(base.c.statut, func.count()).group_by(base.c.statut)
    ).all()
    return _comptes(rows, Status.ALL)


def _stats_projets():
    rows = db.session.execute(
        db.select(Projet.statut, func.count()).group_by(Projet.statut)
    ).all()
    return _comptes(rows, ProjetStatus.ALL)


def _stats_utilisateurs():
    rows = db.session.execute(db.select(User.role, func.count()).group_by(User.role)).all()
    return _comptes(rows, Role.CHOICES)


def _repartition(comptes, labels, ordre, variants=None):
    total = sum(comptes.values())
    resultat = []
    for code in ordre:
        nombre = comptes.get(code, 0)
        resultat.append(
            {
                "code": code,
                "label": labels.get(code, code),
                "count": nombre,
                "percent": round(nombre * 100 / total) if total else 0,
                "variant": (variants or {}).get(code, "neutral"),
            }
        )
    return resultat


def _sous_requete_derniere_version():
    return (
        db.select(
            LivrableVersion.livrable_id,
            func.max(LivrableVersion.numero).label("numero"),
        )
        .group_by(LivrableVersion.livrable_id)
        .subquery("derniere_version")
    )


def _requete_versions(conditions):
    derniere = _sous_requete_derniere_version()
    return (
        db.select(LivrableVersion)
        .join(
            derniere,
            and_(
                derniere.c.livrable_id == LivrableVersion.livrable_id,
                derniere.c.numero == LivrableVersion.numero,
            ),
        )
        .join(Livrable, Livrable.id == LivrableVersion.livrable_id)
        .join(Projet, Projet.id == Livrable.projet_id)
        .where(*conditions)
    )


def _versions_recentes(conditions, limite=8):
    requete = (
        _requete_versions(conditions)
        .options(
            selectinload(LivrableVersion.auteur),
            selectinload(LivrableVersion.livrable)
            .selectinload(Livrable.projet)
            .selectinload(Projet.demande),
        )
        .order_by(LivrableVersion.created_at.desc(), LivrableVersion.id.desc())
        .limit(limite)
    )
    return db.session.execute(requete).scalars().all()


def _compter_versions(conditions):
    derniere = _sous_requete_derniere_version()
    requete = (
        db.select(func.count())
        .select_from(LivrableVersion)
        .join(
            derniere,
            and_(
                derniere.c.livrable_id == LivrableVersion.livrable_id,
                derniere.c.numero == LivrableVersion.numero,
            ),
        )
        .join(Livrable, Livrable.id == LivrableVersion.livrable_id)
        .join(Projet, Projet.id == Livrable.projet_id)
        .where(*conditions)
    )
    return db.session.scalar(requete) or 0


def _requete_taches_en_retard(user=None):
    requete = (
        db.select(Tache)
        .join(Projet)
        .where(
            Tache.date_limite.is_not(None),
            Tache.date_limite < date.today(),
            Tache.statut != TacheStatut.TERMINE,
            Projet.statut != ProjetStatus.CLOTURE,
        )
    )
    if user is not None:
        requete = requete.where(Tache.assigne_id == user.id)
    return requete


def _taches_en_retard(user=None, limite=8):
    return (
        db.session.execute(
            _requete_taches_en_retard(user)
            .options(selectinload(Tache.projet), selectinload(Tache.assigne))
            .order_by(Tache.date_limite.asc(), Tache.id.asc())
            .limit(limite)
        )
        .scalars()
        .all()
    )


def _compter_taches_en_retard(user=None):
    base = _requete_taches_en_retard(user).subquery()
    return db.session.scalar(db.select(func.count()).select_from(base)) or 0


def _notifications(user, limite=6):
    return (
        db.session.execute(
            db.select(Notification)
            .where(Notification.user_id == user.id)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limite)
        )
        .scalars()
        .all()
    )


def _evenements_audit(limite=10):
    return (
        db.session.execute(
            db.select(AuditLog)
            .where(AuditLog.action.not_in(AuditAction.ACTIONS_TECHNIQUES))
            .options(
                selectinload(AuditLog.user),
                selectinload(AuditLog.projet),
                selectinload(AuditLog.demande),
            )
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limite)
        )
        .scalars()
        .all()
    )


def _filtres_projets(args):
    statut = args.get("statut", "")
    if statut not in ProjetStatus.ALL:
        statut = ""
    priorite = args.get("priorite", "")
    if priorite not in Priority.ALL:
        priorite = ""
    periode = args.get("periode", "")
    if periode not in PERIODES:
        periode = ""

    developpeur = None
    developpeur_id = args.get("developpeur", "")
    if developpeur_id.isdigit():
        candidat = db.session.get(User, int(developpeur_id))
        if candidat is not None and candidat.role == Role.DEVELOPPEUR:
            developpeur = candidat

    return {
        "statut": statut,
        "priorite": priorite,
        "periode": periode,
        "developpeur": developpeur,
        "developpeur_id": developpeur.id if developpeur is not None else "",
    }


def _projets_filtres(user, filtres):
    requete = Projet.visible_pour(user)
    if filtres["statut"]:
        requete = requete.where(Projet.statut == filtres["statut"])
    if filtres["priorite"]:
        requete = requete.where(Projet.priorite == filtres["priorite"])
    if filtres["periode"]:
        seuil = datetime.now() - timedelta(days=PERIODES[filtres["periode"]])
        requete = requete.where(Projet.created_at >= seuil)
    if filtres["developpeur"] is not None:
        requete = requete.where(Projet.equipe.any(User.id == filtres["developpeur"].id))
    return (
        db.session.execute(
            requete.options(
                selectinload(Projet.taches),
                selectinload(Projet.demande),
                selectinload(Projet.responsable),
            )
            .order_by(Projet.created_at.desc(), Projet.id.desc())
            .limit(15)
        )
        .scalars()
        .all()
    )


def _developpeurs():
    return (
        db.session.execute(
            db.select(User)
            .where(User.role == Role.DEVELOPPEUR, User.actif.is_(True))
            .order_by(User.nom)
        )
        .scalars()
        .all()
    )


def _charge_developpeurs():
    developpeurs = _developpeurs()
    if not developpeurs:
        return []
    charge = {
        dev.id: {
            "developpeur": dev,
            "actives": 0,
            "retard": 0,
            "bloquees": 0,
        }
        for dev in developpeurs
    }
    taches = (
        db.session.execute(
            db.select(Tache)
            .where(
                Tache.assigne_id.in_([dev.id for dev in developpeurs]),
                Tache.statut != TacheStatut.TERMINE,
            )
            .options(selectinload(Tache.projet))
        )
        .scalars()
        .all()
    )
    for tache in taches:
        if tache.projet is None or tache.projet.statut == ProjetStatus.CLOTURE:
            continue
        donnees = charge[tache.assigne_id]
        donnees["actives"] += 1
        if tache.date_limite is not None and tache.date_limite < date.today():
            donnees["retard"] += 1
        if tache.bloque:
            donnees["bloquees"] += 1
    return sorted(
        charge.values(),
        key=lambda element: (-element["actives"], element["developpeur"].nom.lower()),
    )


def contexte_responsable(user, args):
    stats_demandes = _stats_demandes(user)
    stats_projets = _stats_projets()
    nb_taches_retard = _compter_taches_en_retard()
    conditions_livrables = [
        LivrableVersion.statut == LivrableStatut.EN_ATTENTE,
        Projet.statut != ProjetStatus.CLOTURE,
    ]
    nb_livrables_attente = _compter_versions(conditions_livrables)
    filtres = _filtres_projets(args)

    demandes_a_traiter = (
        db.session.execute(
            DevelopmentRequest.visible_for(user)
            .where(DevelopmentRequest.statut.in_(DEMANDES_A_TRAITER))
            .options(selectinload(DevelopmentRequest.demandeur))
            .order_by(
                DevelopmentRequest.updated_at.desc(), DevelopmentRequest.id.desc()
            )
            .limit(8)
        )
        .scalars()
        .all()
    )

    return {
        "vue": "dashboard/responsable.html",
        "stats": [
            {"label": "Demandes totales", "value": sum(stats_demandes.values()), "icon": "list"},
            {"label": "En attente d'analyse", "value": stats_demandes[Status.SOUMISE], "icon": "bell"},
            {"label": "À clarifier", "value": stats_demandes[Status.A_CLARIFIER], "icon": "clock"},
            {"label": "Approuvées", "value": stats_demandes[Status.APPROUVEE], "icon": "check"},
            {"label": "Refusées", "value": stats_demandes[Status.REFUSEE], "icon": "close"},
            {
                "label": "Projets en cours",
                "value": sum(stats_projets[statut] for statut in PROJETS_EN_COURS),
                "icon": "folder",
            },
            {"label": "Projets bloqués", "value": stats_projets[ProjetStatus.BLOQUE], "icon": "close"},
            {"label": "Projets en pause", "value": stats_projets[ProjetStatus.EN_PAUSE], "icon": "settings"},
            {"label": "Projets clôturés", "value": stats_projets[ProjetStatus.CLOTURE], "icon": "check"},
            {"label": "Tâches en retard", "value": nb_taches_retard, "icon": "clock"},
            {"label": "Livrables à valider", "value": nb_livrables_attente, "icon": "send"},
        ],
        "filtres": filtres,
        "statut_choices": ProjetStatus.choices(),
        "priorite_choices": Priority.choices(),
        "periode_choices": list(PERIODE_LABELS.items()),
        "developpeurs": _developpeurs(),
        "projets_filtres": _projets_filtres(user, filtres),
        "demandes_a_traiter": demandes_a_traiter,
        "taches_retard": _taches_en_retard(limite=8),
        "charge_developpeurs": _charge_developpeurs(),
        "livrables_attente": _versions_recentes(conditions_livrables, limite=8),
        "evenements": _evenements_audit(limite=10),
        "status_variants": Status.BADGE_VARIANTS,
        "priority_variants": Priority.BADGE_VARIANTS,
        "projet_statut_variants": ProjetStatus.BADGE_VARIANTS,
        "tache_statut_variants": TacheStatut.BADGE_VARIANTS,
        "livrable_statut_variants": LivrableStatut.BADGE_VARIANTS,
    }


def contexte_developpeur(user):
    projets = (
        db.session.execute(
            Projet.visible_pour(user)
            .options(
                selectinload(Projet.taches),
                selectinload(Projet.demande),
                selectinload(Projet.responsable),
            )
            .order_by(Projet.updated_at.desc(), Projet.id.desc())
        )
        .scalars()
        .all()
    )

    rows_taches = db.session.execute(
        db.select(Tache.statut, func.count())
        .where(Tache.assigne_id == user.id)
        .group_by(Tache.statut)
    ).all()
    stats_taches = _comptes(rows_taches, TacheStatut.ALL)

    taches_assignees = (
        db.session.execute(
            db.select(Tache)
            .join(Projet)
            .where(Tache.assigne_id == user.id)
            .options(selectinload(Tache.projet), selectinload(Tache.assigne))
            .order_by(Tache.updated_at.desc(), Tache.id.desc())
            .limit(12)
        )
        .scalars()
        .all()
    )

    taches_bloquees = (
        db.session.execute(
            db.select(Tache)
            .join(Projet)
            .where(
                Tache.assigne_id == user.id,
                Tache.bloque.is_(True),
                Projet.statut != ProjetStatus.CLOTURE,
            )
            .options(selectinload(Tache.projet))
            .order_by(Tache.updated_at.desc(), Tache.id.desc())
        )
        .scalars()
        .all()
    )

    conditions_livrables = [
        LivrableVersion.statut.in_(
            (LivrableStatut.A_CORRIGER, LivrableStatut.EN_ATTENTE)
        ),
        Projet.statut != ProjetStatus.CLOTURE,
        Projet.equipe.any(User.id == user.id),
    ]

    return {
        "vue": "dashboard/developpeur.html",
        "stats": [
            {"label": "Projets affectés", "value": len(projets), "icon": "folder"},
            {"label": "Tâches à faire", "value": stats_taches[TacheStatut.A_FAIRE], "icon": "list"},
            {"label": "Tâches en cours", "value": stats_taches[TacheStatut.EN_COURS], "icon": "clock"},
            {"label": "Tâches en revue", "value": stats_taches[TacheStatut.EN_REVUE], "icon": "edit"},
            {"label": "Tâches terminées", "value": stats_taches[TacheStatut.TERMINE], "icon": "check"},
            {"label": "Tâches en retard", "value": _compter_taches_en_retard(user), "icon": "clock"},
            {"label": "Tâches bloquées", "value": len(taches_bloquees), "icon": "close"},
        ],
        "projets": projets,
        "taches": taches_assignees,
        "taches_retard": _taches_en_retard(user, limite=8),
        "taches_bloquees": taches_bloquees,
        "livrables": _versions_recentes(conditions_livrables, limite=8),
        "notifications": _notifications(user),
        "projet_statut_variants": ProjetStatus.BADGE_VARIANTS,
        "tache_statut_variants": TacheStatut.BADGE_VARIANTS,
        "tache_priority_variants": TachePriority.BADGE_VARIANTS,
        "livrable_statut_variants": LivrableStatut.BADGE_VARIANTS,
    }


def contexte_demandeur(user):
    demandes = (
        db.session.execute(
            db.select(DevelopmentRequest)
            .where(DevelopmentRequest.demandeur_id == user.id)
            .options(selectinload(DevelopmentRequest.demandeur))
            .order_by(DevelopmentRequest.updated_at.desc(), DevelopmentRequest.id.desc())
        )
        .scalars()
        .all()
    )
    stats_demandes = {
        statut: sum(1 for demande in demandes if demande.statut == statut)
        for statut in Status.ALL
    }

    projets = (
        db.session.execute(
            Projet.visible_pour(user)
            .options(
                selectinload(Projet.taches),
                selectinload(Projet.demande),
                selectinload(Projet.responsable),
            )
            .order_by(Projet.updated_at.desc(), Projet.id.desc())
        )
        .scalars()
        .all()
    )

    conditions_livrables = [
        LivrableVersion.statut == LivrableStatut.ACCEPTE,
        LivrableVersion.demandeur_valide_le.is_(None),
        Projet.statut != ProjetStatus.CLOTURE,
        Projet.demande.has(DevelopmentRequest.demandeur_id == user.id),
    ]

    demandes_en_cours = sum(
        stats_demandes[statut]
        for statut in (Status.SOUMISE, Status.EN_ANALYSE, Status.A_CLARIFIER)
    )
    demandes_traitees = stats_demandes[Status.APPROUVEE] + stats_demandes[Status.REFUSEE]

    return {
        "vue": "dashboard/demandeur.html",
        "stats": [
            {"label": "Demandes en cours", "value": demandes_en_cours, "icon": "clock"},
            {"label": "Demandes traitées", "value": demandes_traitees, "icon": "check"},
            {
                "label": "Projets actifs",
                "value": sum(
                    1 for projet in projets if projet.statut != ProjetStatus.CLOTURE
                ),
                "icon": "folder",
            },
        ],
        "demandes_recentes": demandes[:5],
        "total_demandes": len(demandes),
        "demandes_a_clarifier": [
            demande for demande in demandes if demande.statut == Status.A_CLARIFIER
        ],
        "brouillons": [
            demande for demande in demandes if demande.statut == Status.BROUILLON
        ],
        "projets": projets,
        "livrables": _versions_recentes(conditions_livrables, limite=5),
        "status_variants": Status.BADGE_VARIANTS,
        "projet_statut_variants": ProjetStatus.BADGE_VARIANTS,
        "livrable_statut_variants": LivrableStatut.BADGE_VARIANTS,
    }


def contexte_admin(user):
    stats_demandes = _stats_demandes(user)
    stats_projets = _stats_projets()
    stats_utilisateurs = _stats_utilisateurs()

    demandes_a_traiter = sum(
        stats_demandes[statut]
        for statut in (Status.SOUMISE, Status.EN_ANALYSE, Status.A_CLARIFIER)
    )
    a_convertir = stats_demandes[Status.APPROUVEE]
    projets_en_cours = sum(
        stats_projets[statut]
        for statut in (
            ProjetStatus.PLANIFIE,
            ProjetStatus.EN_DEVELOPPEMENT,
            ProjetStatus.EN_TEST,
            ProjetStatus.EN_VALIDATION,
        )
    )
    projets_sans_equipe = db.session.scalar(
        db.select(func.count(Projet.id)).where(
            Projet.statut != ProjetStatus.CLOTURE,
            ~Projet.equipe.any(),
        )
    ) or 0

    return {
        "vue": "dashboard/admin.html",
        "stats": [
            {
                "label": "Utilisateurs",
                "value": sum(stats_utilisateurs.values()),
                "icon": "users",
            },
            {
                "label": "Demandes",
                "value": sum(stats_demandes.values()),
                "icon": "list",
            },
            {
                "label": "Projets",
                "value": sum(stats_projets.values()),
                "icon": "folder",
            },
            {
                "label": "Projets clôturés",
                "value": stats_projets[ProjetStatus.CLOTURE],
                "icon": "check",
            },
            {
                "label": "Demandes à traiter",
                "value": demandes_a_traiter,
                "icon": "inbox",
            },
            {
                "label": "À convertir en projet",
                "value": a_convertir,
                "icon": "folder",
            },
            {
                "label": "Projets sans équipe",
                "value": projets_sans_equipe,
                "icon": "users",
            },
            {
                "label": "Projets en cours",
                "value": projets_en_cours,
                "icon": "clock",
            },
        ],
        "utilisateurs_par_role": _repartition(
            stats_utilisateurs, Role.LABELS, Role.CHOICES
        ),
        "demandes_par_statut": _repartition(
            stats_demandes, Status.LABELS, Status.ALL, Status.BADGE_VARIANTS
        ),
        "projets_par_statut": _repartition(
            stats_projets,
            ProjetStatus.LABELS,
            ProjetStatus.ALL,
            ProjetStatus.BADGE_VARIANTS,
        ),
        "evenements": _evenements_audit(limite=12),
    }


def contexte_tableau_bord(user, args):
    if user.role == Role.DEVELOPPEUR:
        return contexte_developpeur(user)
    if user.role == Role.ADMIN:
        return contexte_admin(user)
    return contexte_demandeur(user)
