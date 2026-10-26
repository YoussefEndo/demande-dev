from datetime import datetime

from app.extensions import db
from app.models import (
    BesoinResume,
    CahierCharges,
    CahierStatut,
    ChatConversation,
    DevelopmentRequest,
    Priority,
    Projet,
    RequestType,
    ResumeStatut,
    Role,
    Status,
    Tache,
    TachePriority,
    TacheStatut,
    User,
)


def se_deconnecter(client, csrf_token):
    response = client.post(
        "/deconnexion",
        data={"csrf_token": csrf_token("/")},
    )
    assert response.status_code == 302


def test_parcours_demande_jusqua_tache_terminee(client, app, create_user, login, csrf_token):
    demandeur_id = create_user(
        email="diane@test.fr", nom="Diane Demandeur", role=Role.DEMANDEUR
    )
    responsable_id = create_user(
        email="remi@test.fr", nom="Rémi Responsable", role=Role.RESPONSABLE_IT
    )
    developpeur_id = create_user(
        email="karl@test.fr", nom="Karl Développeur", role=Role.DEVELOPPEUR
    )

    login("diane@test.fr")
    token = csrf_token("/demandes/nouvelle")
    response = client.post(
        "/demandes/nouvelle",
        data={
            "csrf_token": token,
            "titre": "Export des rapports mensuels",
            "description": "Permettre l'export CSV des rapports mensuels.",
            "type_demande": RequestType.EVOLUTION,
            "priorite": Priority.MOYENNE,
            "submit_request": "Soumettre la demande",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "a été soumise" in response.get_data(as_text=True)

    with app.app_context():
        demande = db.session.scalar(db.select(DevelopmentRequest))
        demande_id = demande.id
        reference = demande.reference
        assert demande.statut == Status.SOUMISE

    se_deconnecter(client, csrf_token)
    login("remi@test.fr")
    token = csrf_token(f"/demandes/{demande_id}")
    response = client.post(
        f"/responsable/demandes/{demande_id}/analyse",
        data={"csrf_token": token},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "est passée en analyse" in response.get_data(as_text=True)

    with app.app_context():
        demande = db.session.get(DevelopmentRequest, demande_id)
        conversation = ChatConversation(
            user_id=demandeur_id,
            demande_id=demande_id,
            titre=f"Clarification {reference}",
        )
        db.session.add(conversation)
        db.session.flush()
        resume = BesoinResume(
            conversation_id=conversation.id,
            demande_id=demande_id,
            contenu="Exporter les rapports mensuels au format CSV.",
            statut=ResumeStatut.CONFIRME,
            confirmed_at=datetime.now(),
        )
        db.session.add(resume)
        db.session.flush()
        db.session.add(
            CahierCharges(
                demande_id=demande_id,
                resume_id=resume.id,
                auteur_id=responsable_id,
                statut=CahierStatut.CONFIRME,
                confirme_par_id=demandeur_id,
                confirmed_at=datetime.now(),
            )
        )
        db.session.commit()

    token = csrf_token(f"/demandes/{demande_id}")
    response = client.post(
        f"/responsable/demandes/{demande_id}/approbation",
        data={"csrf_token": token},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "a été approuvée" in response.get_data(as_text=True)

    token = csrf_token(f"/projets/nouveau/{demande_id}")
    response = client.post(
        f"/projets/nouveau/{demande_id}",
        data={
            "csrf_token": token,
            "nom": "Projet export mensuel",
            "description": "Exporter les rapports mensuels.",
            "priorite": Priority.MOYENNE,
            "date_debut_prevue": "",
            "date_fin_prevue": "",
            "submit": "Créer le projet",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "a été créé" in response.get_data(as_text=True)

    with app.app_context():
        projet = db.session.scalar(db.select(Projet))
        projet_id = projet.id
        assert projet.reference == "PRJ-0001"

    token = csrf_token(f"/projets/{projet_id}")
    response = client.post(
        f"/projets/{projet_id}/equipe",
        data={"csrf_token": token, "developpeur_id": developpeur_id},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Karl Développeur" in response.get_data(as_text=True)

    token = csrf_token(f"/projets/{projet_id}/taches/nouvelle")
    response = client.post(
        f"/projets/{projet_id}/taches/nouvelle",
        data={
            "csrf_token": token,
            "titre": "Générer le fichier CSV",
            "description": "Implémenter l'export.",
            "priorite": TachePriority.NORMALE,
            "assigne_id": developpeur_id,
            "date_limite": "",
            "submit": "Créer la tâche",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "a été créée" in response.get_data(as_text=True)

    with app.app_context():
        tache = db.session.scalar(db.select(Tache))
        tache_id = tache.id
        assert tache.assigne_id == developpeur_id

    se_deconnecter(client, csrf_token)
    login("karl@test.fr")
    token = csrf_token(f"/projets/{projet_id}")
    response = client.post(
        f"/projets/{projet_id}/taches/{tache_id}/statut",
        data={"csrf_token": token, "statut": TacheStatut.TERMINE},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "est maintenant au statut Terminé" in response.get_data(as_text=True)

    with app.app_context():
        tache = db.session.get(Tache, tache_id)
        demandeur = db.session.get(User, demandeur_id)
        assert tache.statut == TacheStatut.TERMINE
        assert any("est terminée" in n.message for n in demandeur.notifications)

    se_deconnecter(client, csrf_token)
    login("diane@test.fr")
    response = client.get(f"/projets/{projet_id}")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Générer le fichier CSV" in html
    assert "Terminé" in html
