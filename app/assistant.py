from datetime import datetime

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from app.demandes import MODULE_ROLES
from app.extensions import db
from app.models import (
    BesoinResume,
    ChatConversation,
    ChatRole,
    DevelopmentRequest,
    Priority,
    RequestType,
    ResumeStatut,
    Status,
)
from app.permissions import role_required
from app.rendu import rendre_texte_structure
from app.services.ollama import (
    OllamaClient,
    OllamaError,
    OllamaIndisponible,
    OllamaModeleAbsent,
    STRUCTURATION_SYSTEM,
    SYSTEM_PROMPT,
)

assistant = Blueprint("assistant", __name__, url_prefix="/assistant")

TITRE_PAR_DEFAUT = "Nouvelle conversation"
MESSAGE_ACCUEIL = (
    "Bonjour ! Je suis l'assistant Demande Dev. Décrivez votre besoin en quelques mots "
    "(en français ou en Darija, comme vous préférez). Je vous poserai ensuite des questions "
    "pour préciser le problème, les utilisateurs concernés, les fonctionnalités attendues, "
    "les règles métier et les contraintes."
)
LONGUEUR_MESSAGE_MAX = 2000


def client_ollama():
    return OllamaClient(
        base_url=current_app.config["OLLAMA_BASE_URL"],
        modele=current_app.config["OLLAMA_MODEL"],
        timeout=current_app.config["OLLAMA_TIMEOUT"],
        connect_timeout=current_app.config["OLLAMA_CONNECT_TIMEOUT"],
        retry_attempts=current_app.config["OLLAMA_RETRY_ATTEMPTS"],
        retry_backoff=current_app.config["OLLAMA_RETRY_BACKOFF"],
    )


def get_conversation_or_404(conversation_id):
    conversation = db.session.get(ChatConversation, conversation_id)
    if conversation is None:
        abort(404)
    if conversation.user_id != current_user.id:
        abort(403)
    return conversation


def get_resume_or_redirect(conversation):
    resume = conversation.resume
    if resume is None:
        flash("Générez d'abord le résumé du besoin.", "info")
        return None, redirect(url_for("assistant.chat", conversation_id=conversation.id))
    return resume, None


def transcription_conversation(conversation, limite=40):
    lignes = []
    for message in conversation.messages[-limite:]:
        auteur = "Demandeur" if message.role == ChatRole.USER else "Assistant"
        lignes.append(f"{auteur} : {message.contenu}")
    return "\n\n".join(lignes)


@assistant.app_template_filter("resume_html")
def resume_html(contenu):
    return rendre_texte_structure(contenu)


@assistant.route("")
@login_required
@role_required(*MODULE_ROLES)
def liste():
    conversations = (
        db.session.execute(
            db.select(ChatConversation)
            .where(ChatConversation.user_id == current_user.id)
            .order_by(ChatConversation.updated_at.desc())
        )
        .scalars()
        .all()
    )
    return render_template("assistant/liste.html", conversations=conversations)


@assistant.route("/nouvelle", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def nouvelle():
    conversation = ChatConversation(user_id=current_user.id, titre=TITRE_PAR_DEFAUT)
    db.session.add(conversation)
    db.session.flush()
    conversation.add_message(ChatRole.ASSISTANT, MESSAGE_ACCUEIL)
    db.session.commit()
    return redirect(url_for("assistant.chat", conversation_id=conversation.id))


@assistant.route("/<int:conversation_id>")
@login_required
@role_required(*MODULE_ROLES)
def chat(conversation_id):
    conversation = get_conversation_or_404(conversation_id)
    return render_template(
        "assistant/chat.html",
        conversation=conversation,
        resume_variants=ResumeStatut.BADGE_VARIANTS,
    )


@assistant.route("/<int:conversation_id>/messages", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def envoyer_message(conversation_id):
    conversation = get_conversation_or_404(conversation_id)

    donnees = request.get_json(silent=True) or {}
    texte = (donnees.get("message") or "").strip()
    if not texte:
        return jsonify(erreur="Le message est vide."), 400
    if len(texte) > LONGUEUR_MESSAGE_MAX:
        return jsonify(erreur="Le message est trop long (2000 caractères maximum)."), 400

    conversation.add_message(ChatRole.USER, texte)
    if conversation.titre == TITRE_PAR_DEFAUT:
        conversation.titre = texte[:80]
    db.session.commit()

    try:
        reponse = client_ollama().chat(conversation.prompt_messages(SYSTEM_PROMPT))
    except OllamaModeleAbsent as erreur:
        return jsonify(erreur=str(erreur)), 503
    except OllamaIndisponible as erreur:
        return jsonify(erreur=str(erreur)), 503
    except OllamaError as erreur:
        return jsonify(erreur=str(erreur)), 502

    conversation.add_message(ChatRole.ASSISTANT, reponse)
    db.session.commit()
    return jsonify(reponse=reponse, titre=conversation.titre)


@assistant.route("/depuis-demande/<int:demande_id>", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def depuis_demande(demande_id):
    demande = db.session.get(DevelopmentRequest, demande_id)
    if demande is None:
        abort(404)
    if not demande.is_editable_by(current_user):
        abort(403)

    conversation = ChatConversation(
        user_id=current_user.id,
        demande_id=demande.id,
        titre=f"Clarification {demande.reference}",
    )
    db.session.add(conversation)
    db.session.flush()
    conversation.add_message(ChatRole.ASSISTANT, MESSAGE_ACCUEIL)
    db.session.commit()
    return redirect(url_for("assistant.chat", conversation_id=conversation.id))


@assistant.route("/<int:conversation_id>/resume")
@login_required
@role_required(*MODULE_ROLES)
def resume(conversation_id):
    conversation = get_conversation_or_404(conversation_id)
    resume_obj, redirection = get_resume_or_redirect(conversation)
    if redirection is not None:
        return redirection
    edition = request.args.get("edition") == "1"
    return render_template(
        "assistant/resume.html",
        conversation=conversation,
        resume=resume_obj,
        edition=edition,
        resume_variants=ResumeStatut.BADGE_VARIANTS,
    )


@assistant.route("/<int:conversation_id>/resume/generer", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def generer_resume(conversation_id):
    conversation = get_conversation_or_404(conversation_id)
    if conversation.resume is not None and conversation.resume.is_confirmed:
        flash("Le résumé du besoin est déjà confirmé et ne peut plus être régénéré.", "error")
        return redirect(url_for("assistant.resume", conversation_id=conversation.id))

    if not any(m.role == ChatRole.USER for m in conversation.messages):
        flash(
            "Conversation insuffisante : échangez d'abord avec l'assistant avant de générer le résumé.",
            "error",
        )
        return redirect(url_for("assistant.chat", conversation_id=conversation.id))

    try:
        contenu = client_ollama().chat(
            [
                {"role": "system", "content": STRUCTURATION_SYSTEM},
                {
                    "role": "user",
                    "content": "Voici la conversation :\n\n" + transcription_conversation(conversation),
                },
            ],
            options={"temperature": 0.3},
        )
    except OllamaError as erreur:
        flash(f"Impossible de générer le résumé : {erreur}", "error")
        return redirect(url_for("assistant.chat", conversation_id=conversation.id))

    if conversation.resume is None:
        db.session.add(BesoinResume(conversation_id=conversation.id, contenu=contenu))
    else:
        conversation.resume.contenu = contenu
        conversation.resume.statut = ResumeStatut.GENERE
        conversation.resume.confirmed_at = None
    db.session.commit()
    flash("Le résumé du besoin a été généré. Relisez-le et modifiez-le si nécessaire.", "success")
    return redirect(url_for("assistant.resume", conversation_id=conversation.id))


@assistant.route("/<int:conversation_id>/resume/modifier", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def modifier_resume(conversation_id):
    conversation = get_conversation_or_404(conversation_id)
    resume_obj, redirection = get_resume_or_redirect(conversation)
    if redirection is not None:
        return redirection
    if resume_obj.is_confirmed:
        flash("Le résumé confirmé ne peut plus être modifié.", "error")
        return redirect(url_for("assistant.resume", conversation_id=conversation.id))

    contenu = (request.form.get("contenu") or "").strip()
    if not contenu:
        flash("Le résumé ne peut pas être vide.", "error")
        return redirect(url_for("assistant.resume", conversation_id=conversation.id, edition=1))

    resume_obj.contenu = contenu
    db.session.commit()
    flash("Les modifications du résumé ont été enregistrées.", "success")
    return redirect(url_for("assistant.resume", conversation_id=conversation.id))


@assistant.route("/<int:conversation_id>/resume/confirmer", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def confirmer_resume(conversation_id):
    conversation = get_conversation_or_404(conversation_id)
    resume_obj, redirection = get_resume_or_redirect(conversation)
    if redirection is not None:
        return redirection
    if resume_obj.is_confirmed:
        flash("Le besoin est déjà confirmé.", "info")
        return redirect(url_for("assistant.resume", conversation_id=conversation.id))
    if not (resume_obj.contenu or "").strip():
        flash("Le résumé est vide : complétez-le avant de confirmer le besoin.", "error")
        return redirect(url_for("assistant.resume", conversation_id=conversation.id, edition=1))

    demande = conversation.demande
    if demande is None:
        demande = DevelopmentRequest(
            demandeur_id=current_user.id,
            titre=conversation.titre[:150] or "Besoin clarifié par l'assistant",
            description=resume_obj.contenu,
            statut=Status.BROUILLON,
            type_demande=RequestType.EVOLUTION,
            priorite=Priority.MOYENNE,
        )
        db.session.add(demande)
        db.session.flush()
        demande.set_reference()
        conversation.demande_id = demande.id
    elif not (demande.description or "").strip():
        demande.description = resume_obj.contenu

    resume_obj.demande_id = demande.id
    resume_obj.statut = ResumeStatut.CONFIRME
    resume_obj.confirmed_at = datetime.now()
    db.session.commit()
    flash(f"Le besoin a été confirmé et associé à la demande {demande.reference}.", "success")
    return redirect(url_for("assistant.resume", conversation_id=conversation.id))


@assistant.route("/statut")
@login_required
@role_required(*MODULE_ROLES)
def statut():
    try:
        modele_installe = client_ollama().modele_installe()
    except OllamaIndisponible as erreur:
        return jsonify(disponible=False, modele=None, message=str(erreur))
    if not modele_installe:
        modele = current_app.config["OLLAMA_MODEL"]
        return jsonify(
            disponible=False,
            modele=modele,
            message=f"Le modèle « {modele} » n'est pas installé. Lancez : ollama pull {modele}",
        )
    return jsonify(disponible=True, modele=current_app.config["OLLAMA_MODEL"], message="")
