import io

from app.extensions import db
from app.models import (
    AuditAction,
    AuditLog,
    Livrable,
    LivrableStatut,
    LivrableVersion,
    Notification,
    ProjetStatus,
    Role,
    Status,
)
from tests.test_projets import affecter_dev, creer_projet, jeton_page

PDF = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF"


def creer_contexte(app, create_user, create_demande, statut=ProjetStatus.EN_DEVELOPPEMENT):
    demandeur_id = create_user(email="client@test.fr", nom="Claire Client")
    responsable_id = create_user(
        email="responsable@test.fr", nom="Rémi Responsable", role=Role.RESPONSABLE_IT
    )
    dev_id = create_user(email="dev@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
    autre_dev_id = create_user(
        email="autre-dev@test.fr", nom="Nina Dev", role=Role.DEVELOPPEUR
    )
    autre_demandeur_id = create_user(email="autre-client@test.fr", nom="Omar Autre")
    demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
    projet_id = creer_projet(app, demande_id, responsable_id, statut=statut)
    affecter_dev(app, projet_id, dev_id)
    return {
        "demandeur_id": demandeur_id,
        "responsable_id": responsable_id,
        "dev_id": dev_id,
        "autre_dev_id": autre_dev_id,
        "autre_demandeur_id": autre_demandeur_id,
        "demande_id": demande_id,
        "projet_id": projet_id,
    }


def poster(client, url, token_url, **donnees):
    payload = {"csrf_token": jeton_page(client, token_url)}
    payload.update(donnees)
    return client.post(url, data=payload, follow_redirects=True)


def deposer(client, projet_id, **donnees):
    payload = {
        "titre": "Livrable de test",
        "description": "Contenu textuel du livrable.",
        "liens": "",
    }
    payload.update(donnees)
    return poster(
        client,
        f"/livrables/projet/{projet_id}/nouveau",
        f"/projets/{projet_id}",
        **payload,
    )


def livrable_en_base(app, projet_id):
    from sqlalchemy.orm import selectinload

    with app.app_context():
        return (
            db.session.execute(
                db.select(Livrable)
                .options(selectinload(Livrable.versions))
                .where(Livrable.projet_id == projet_id)
            )
            .scalars()
            .one()
        )


def versions_en_base(app, livrable_id):
    with app.app_context():
        return (
            db.session.execute(
                db.select(LivrableVersion)
                .where(LivrableVersion.livrable_id == livrable_id)
                .order_by(LivrableVersion.numero)
            )
            .scalars()
            .all()
        )


def projet_en_base(app, projet_id):
    from app.models import Projet

    with app.app_context():
        return db.session.get(Projet, projet_id)


def audits(app, projet_id, action=None):
    with app.app_context():
        requete = db.select(AuditLog).where(AuditLog.projet_id == projet_id)
        if action is not None:
            requete = requete.where(AuditLog.action == action)
        return db.session.execute(requete.order_by(AuditLog.id)).scalars().all()


def accepter_livrable(client, livrable_id, commentaire="Conforme."):
    return poster(
        client,
        f"/livrables/{livrable_id}/validation",
        f"/livrables/{livrable_id}",
        decision="ACCEPTER",
        commentaire=commentaire,
    )


class TestDepotLivrable:
    def test_acces_reserve_au_developpeur_affecte(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        url = f"/livrables/projet/{ctx['projet_id']}/nouveau"

        login("dev@test.fr")
        assert client.get(url).status_code == 200

        from tests.test_projets import deconnecter

        deconnecter(client)
        login("autre-dev@test.fr")
        assert client.get(url).status_code == 403

        deconnecter(client)
        login("responsable@test.fr")
        assert client.get(url).status_code == 403

        deconnecter(client)
        assert client.get(url).status_code == 302

    def test_livrable_textuel_avec_liens_internes(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        response = deposer(
            client,
            ctx["projet_id"],
            titre="Documentation API",
            description="Le guide d'intégration est prêt.",
            liens=f"/projets/{ctx['projet_id']}\n/demandes/{ctx['demande_id']}",
        )
        assert "a été soumis pour validation" in response.get_data(as_text=True)

        livrable = livrable_en_base(app, ctx["projet_id"])
        assert livrable.titre == "Documentation API"
        assert livrable.statut == LivrableStatut.EN_ATTENTE
        assert livrable.auteur_id == ctx["dev_id"]
        versions = versions_en_base(app, livrable.id)
        assert len(versions) == 1
        assert versions[0].numero == 1
        assert versions[0].fichier_stocke is None
        assert versions[0].liens_internes == [
            f"/projets/{ctx['projet_id']}",
            f"/demandes/{ctx['demande_id']}",
        ]

        actions = [entree.action for entree in audits(app, ctx["projet_id"])]
        assert AuditAction.LIVRABLE_SOUMIS in actions
        with app.app_context():
            notifications = db.session.execute(
                db.select(Notification).where(Notification.user_id == ctx["responsable_id"])
            ).scalars().all()
        assert any("Livrable de test" in n.message or "Documentation API" in n.message for n in notifications)

    def test_lien_externe_refuse(self, client, app, create_user, create_demande, login):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        response = deposer(
            client,
            ctx["projet_id"],
            titre="Lien interdit",
            description="",
            liens="https://evil.example.com",
        )
        assert "chemin interne" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.scalar(db.select(db.func.count(Livrable.id))) == 0

    def test_livrable_sans_contenu_refuse(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        response = deposer(
            client, ctx["projet_id"], titre="Vide", description="", liens=""
        )
        assert "Ajoutez un fichier" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.scalar(db.select(db.func.count(Livrable.id))) == 0

    def test_fichier_pdf_accepte_et_telechargeable(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        response = deposer(
            client,
            ctx["projet_id"],
            titre="Spécifications PDF",
            description="",
            fichier=(io.BytesIO(PDF), "specifications.pdf", "application/pdf"),
        )
        assert "a été soumis pour validation" in response.get_data(as_text=True)

        livrable = livrable_en_base(app, ctx["projet_id"])
        version = versions_en_base(app, livrable.id)[0]
        assert version.fichier_nom_original == "specifications.pdf"
        assert version.fichier_stocke != "specifications.pdf"
        assert version.fichier_stocke.endswith(".pdf")
        assert version.fichier_taille == len(PDF)
        assert version.fichier_mime == "application/pdf"

        chemin = f"{app.config['LIVRABLES_DOSSIER']}/{version.fichier_stocke}"
        with open(chemin, "rb") as fichier:
            assert fichier.read() == PDF

        telechargement = client.get(
            f"/livrables/{livrable.id}/versions/{version.id}/fichier"
        )
        assert telechargement.status_code == 200
        assert telechargement.data == PDF
        assert "attachment" in telechargement.headers["Content-Disposition"]
        assert "specifications.pdf" in telechargement.headers["Content-Disposition"]
        assert telechargement.headers["X-Content-Type-Options"] == "nosniff"

    def test_extension_interdite_refusee(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        response = deposer(
            client,
            ctx["projet_id"],
            titre="Programme",
            description="",
            fichier=(io.BytesIO(b"MZ..."), "virus.exe", "application/octet-stream"),
        )
        assert "Format de fichier non autorisé" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.scalar(db.select(db.func.count(Livrable.id))) == 0

    def test_type_mime_incoherent_refuse(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        response = deposer(
            client,
            ctx["projet_id"],
            titre="Faux PDF",
            description="",
            fichier=(io.BytesIO(PDF), "faux.pdf", "text/plain"),
        )
        assert "type MIME" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.scalar(db.select(db.func.count(Livrable.id))) == 0

    def test_signature_fichier_invalide_refusee(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        response = deposer(
            client,
            ctx["projet_id"],
            titre="Faux PDF",
            description="",
            fichier=(io.BytesIO(b"pas un pdf"), "faux.pdf", "application/pdf"),
        )
        assert "contenu du fichier" in response.get_data(as_text=True)

    def test_taille_maximale_configurable(
        self, client, app, create_user, create_demande, login
    ):
        app.config["LIVRABLES_TAILLE_MAX"] = 10
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        response = deposer(
            client,
            ctx["projet_id"],
            titre="Trop gros",
            description="",
            fichier=(io.BytesIO(PDF), "gros.pdf", "application/pdf"),
        )
        assert "taille maximale" in response.get_data(as_text=True)

    def test_nom_de_fichier_avec_chemin_refuse(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        response = deposer(
            client,
            ctx["projet_id"],
            titre="Traversée",
            description="",
            fichier=(io.BytesIO(PDF), "../../evil.pdf", "application/pdf"),
        )
        assert "ne doit pas contenir de chemin" in response.get_data(as_text=True)


class TestValidationTechnique:
    def test_responsable_accepte_le_livrable(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        deposer(client, ctx["projet_id"])
        livrable = livrable_en_base(app, ctx["projet_id"])
        version = versions_en_base(app, livrable.id)[0]

        from tests.test_projets import deconnecter

        deconnecter(client)
        login("responsable@test.fr")
        response = accepter_livrable(client, livrable.id, "Livraison conforme.")
        assert "accepté techniquement" in response.get_data(as_text=True)

        version = versions_en_base(app, livrable.id)[0]
        assert version.statut == LivrableStatut.ACCEPTE
        assert version.valide_par_id == ctx["responsable_id"]
        assert version.valide_le is not None
        assert version.commentaire_validation == "Livraison conforme."

        actions = [entree.action for entree in audits(app, ctx["projet_id"])]
        assert AuditAction.LIVRABLE_ACCEPTE in actions

    def test_correction_sans_commentaire_refusee(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        deposer(client, ctx["projet_id"])
        livrable = livrable_en_base(app, ctx["projet_id"])

        from tests.test_projets import deconnecter

        deconnecter(client)
        login("responsable@test.fr")
        response = poster(
            client,
            f"/livrables/{livrable.id}/validation",
            f"/livrables/{livrable.id}",
            decision="CORRIGER",
            commentaire="",
        )
        assert "obligatoire" in response.get_data(as_text=True)
        assert versions_en_base(app, livrable.id)[0].statut == LivrableStatut.EN_ATTENTE

    def test_correction_avec_commentaire(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        deposer(client, ctx["projet_id"])
        livrable = livrable_en_base(app, ctx["projet_id"])

        from tests.test_projets import deconnecter

        deconnecter(client)
        login("responsable@test.fr")
        response = poster(
            client,
            f"/livrables/{livrable.id}/validation",
            f"/livrables/{livrable.id}",
            decision="CORRIGER",
            commentaire="Merci de corriger les erreurs de pagination.",
        )
        assert "corrections ont été demandées" in response.get_data(as_text=True)
        version = versions_en_base(app, livrable.id)[0]
        assert version.statut == LivrableStatut.A_CORRIGER
        assert "pagination" in version.commentaire_validation
        actions = [entree.action for entree in audits(app, ctx["projet_id"])]
        assert AuditAction.LIVRABLE_A_CORRIGER in actions

    def test_non_responsable_ne_peut_pas_valider(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        deposer(client, ctx["projet_id"])
        livrable = livrable_en_base(app, ctx["projet_id"])

        from tests.test_projets import deconnecter

        deconnecter(client)
        login("dev@test.fr")
        response = accepter_livrable(client, livrable.id)
        assert response.status_code == 403


class TestVersions:
    def test_nouvelle_version_conserve_lhistorique(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        deposer(client, ctx["projet_id"])
        livrable = livrable_en_base(app, ctx["projet_id"])

        from tests.test_projets import deconnecter

        deconnecter(client)
        login("responsable@test.fr")
        poster(
            client,
            f"/livrables/{livrable.id}/validation",
            f"/livrables/{livrable.id}",
            decision="CORRIGER",
            commentaire="Corrigez la section 2.",
        )

        deconnecter(client)
        login("dev@test.fr")
        assert client.get(f"/livrables/{livrable.id}/versions/nouvelle").status_code == 200
        response = poster(
            client,
            f"/livrables/{livrable.id}/versions/nouvelle",
            f"/livrables/{livrable.id}",
            description="Correction apportée à la section 2.",
            liens="",
            fichier=(io.BytesIO(PDF), "version-2.pdf", "application/pdf"),
        )
        assert "version 2" in response.get_data(as_text=True)

        versions = versions_en_base(app, livrable.id)
        assert len(versions) == 2
        assert versions[0].statut == LivrableStatut.A_CORRIGER
        assert versions[0].commentaire_validation == "Corrigez la section 2."
        assert versions[1].numero == 2
        assert versions[1].statut == LivrableStatut.EN_ATTENTE
        assert versions[1].fichier_stocke is not None
        assert livrable_en_base(app, ctx["projet_id"]).statut == LivrableStatut.EN_ATTENTE

    def test_nouvelle_version_interdite_si_acceptee(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        deposer(client, ctx["projet_id"])
        livrable = livrable_en_base(app, ctx["projet_id"])

        from tests.test_projets import deconnecter

        deconnecter(client)
        login("responsable@test.fr")
        accepter_livrable(client, livrable.id)

        deconnecter(client)
        login("dev@test.fr")
        assert client.get(f"/livrables/{livrable.id}/versions/nouvelle").status_code == 403


class TestValidationDemandeurEtCloture:
    def test_demandeur_valide_et_projet_passe_livre(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(
            app, create_user, create_demande, statut=ProjetStatus.EN_VALIDATION
        )
        login("dev@test.fr")
        deposer(client, ctx["projet_id"])
        livrable = livrable_en_base(app, ctx["projet_id"])

        from tests.test_projets import deconnecter

        deconnecter(client)
        login("responsable@test.fr")
        accepter_livrable(client, livrable.id)

        deconnecter(client)
        login("client@test.fr")
        response = poster(
            client,
            f"/livrables/{livrable.id}/validation-demandeur",
            f"/livrables/{livrable.id}",
            commentaire="Livraison conforme au besoin.",
        )
        assert "validée" in response.get_data(as_text=True)

        version = versions_en_base(app, livrable.id)[0]
        assert version.demandeur_id == ctx["demandeur_id"]
        assert version.demandeur_valide_le is not None
        assert version.commentaire_demandeur == "Livraison conforme au besoin."
        assert projet_en_base(app, ctx["projet_id"]).statut == ProjetStatus.LIVRE

        actions = [entree.action for entree in audits(app, ctx["projet_id"])]
        assert AuditAction.LIVRABLE_VALIDE_DEMANDEUR in actions
        assert AuditAction.TRANSITION_PROJET in actions

    def test_validation_demandeur_avant_validation_technique_refusee(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        deposer(client, ctx["projet_id"])
        livrable = livrable_en_base(app, ctx["projet_id"])

        from tests.test_projets import deconnecter

        deconnecter(client)
        login("client@test.fr")
        response = poster(
            client,
            f"/livrables/{livrable.id}/validation-demandeur",
            f"/livrables/{livrable.id}",
            commentaire="",
        )
        assert "validation technique" in response.get_data(as_text=True)
        assert versions_en_base(app, livrable.id)[0].demandeur_valide_le is None

    def test_autre_demandeur_ne_peut_pas_valider(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(
            app, create_user, create_demande, statut=ProjetStatus.EN_VALIDATION
        )
        login("dev@test.fr")
        deposer(client, ctx["projet_id"])
        livrable = livrable_en_base(app, ctx["projet_id"])

        from tests.test_projets import deconnecter

        deconnecter(client)
        login("responsable@test.fr")
        accepter_livrable(client, livrable.id)
        deconnecter(client)
        login("autre-client@test.fr")
        response = poster(
            client,
            f"/livrables/{livrable.id}/validation-demandeur",
            f"/livrables/{livrable.id}",
            commentaire="",
        )
        assert response.status_code == 403

    def test_cloture_apres_validation_demandeur(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(
            app, create_user, create_demande, statut=ProjetStatus.EN_VALIDATION
        )
        login("dev@test.fr")
        deposer(client, ctx["projet_id"])
        livrable = livrable_en_base(app, ctx["projet_id"])

        from tests.test_projets import deconnecter

        deconnecter(client)
        login("responsable@test.fr")
        accepter_livrable(client, livrable.id)
        deconnecter(client)
        login("client@test.fr")
        poster(
            client,
            f"/livrables/{livrable.id}/validation-demandeur",
            f"/livrables/{livrable.id}",
            commentaire="",
        )
        assert projet_en_base(app, ctx["projet_id"]).statut == ProjetStatus.LIVRE

        deconnecter(client)
        login("responsable@test.fr")
        poster(
            client,
            f"/projets/{ctx['projet_id']}/statut",
            f"/projets/{ctx['projet_id']}",
            statut=ProjetStatus.CLOTURE,
        )
        assert projet_en_base(app, ctx["projet_id"]).statut == ProjetStatus.CLOTURE
        actions = [entree.action for entree in audits(app, ctx["projet_id"])]
        assert AuditAction.CLOTURE_PROJET in actions

    def test_telechargement_protege_par_les_droits_du_projet(
        self, client, app, create_user, create_demande, login
    ):
        ctx = creer_contexte(app, create_user, create_demande)
        login("dev@test.fr")
        deposer(
            client,
            ctx["projet_id"],
            titre="Archive",
            description="",
            fichier=(io.BytesIO(PDF), "archive.pdf", "application/pdf"),
        )
        livrable = livrable_en_base(app, ctx["projet_id"])
        version = versions_en_base(app, livrable.id)[0]
        url = f"/livrables/{livrable.id}/versions/{version.id}/fichier"
        assert client.get(url).status_code == 200

        from tests.test_projets import deconnecter

        deconnecter(client)
        login("autre-client@test.fr")
        assert client.get(url).status_code == 403

        deconnecter(client)
        assert client.get(url).status_code == 302
