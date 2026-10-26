import json
import re
from datetime import datetime

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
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
    CahierCharges,
    CahierSection,
    CahierStatut,
    CahierVersion,
    Role,
    SECTION_DEFINITIONS,
    SECTION_TITRES,
)
from app.permissions import role_required
from app.rendu import rendre_texte_structure
from app.services.ollama import CAHIER_SYSTEM, OllamaClient, OllamaError, cahier_section_system
from app.services.pdf import generer_pdf_cahier

cahier = Blueprint("cahier", __name__, url_prefix="/cahiers")

ROLES_LECTURE = (Role.RESPONSABLE_IT, Role.ADMIN)
MOTIF_SECTION = re.compile(r"\[\[(\w+)\]\]")


def client_ollama(timeout=None):
    return OllamaClient(
        base_url=current_app.config["OLLAMA_BASE_URL"],
        modele=current_app.config["OLLAMA_MODEL"],
        timeout=timeout or current_app.config["OLLAMA_CAHIER_TIMEOUT"],
        connect_timeout=current_app.config["OLLAMA_CONNECT_TIMEOUT"],
        retry_attempts=current_app.config["OLLAMA_RETRY_ATTEMPTS"],
        retry_backoff=current_app.config["OLLAMA_RETRY_BACKOFF"],
    )


def peut_lire(cahier_obj):
    if cahier_obj.demande.demandeur_id == current_user.id:
        return True
    return current_user.role in ROLES_LECTURE


def peut_modifier(cahier_obj):
    return cahier_obj.demande.demandeur_id == current_user.id


def get_cahier_or_404(cahier_id):
    cahier_obj = db.session.get(CahierCharges, cahier_id)
    if cahier_obj is None:
        abort(404)
    if not peut_lire(cahier_obj):
        abort(403)
    return cahier_obj


def get_cahier_edition(cahier_id):
    cahier_obj = get_cahier_or_404(cahier_id)
    if not peut_modifier(cahier_obj):
        abort(403)
    return cahier_obj


def nettoyer_contenu(contenu):
    lignes = [
        ligne
        for ligne in (contenu or "").splitlines()
        if ligne.strip() not in (":", " :")
    ]
    return "\n".join(lignes).strip()


def parser_sections(texte):
    trouves = {}
    positions = list(MOTIF_SECTION.finditer(texte or ""))
    for index, position in enumerate(positions):
        code = position.group(1).lower()
        fin = positions[index + 1].start() if index + 1 < len(positions) else len(texte)
        contenu = nettoyer_contenu(texte[position.end():fin])
        if code in SECTION_TITRES and contenu:
            trouves[code] = contenu
    return trouves


def snapshot_sections(cahier_obj):
    return json.dumps(
        [
            {"code": section.code, "titre": section.titre, "contenu": section.contenu}
            for section in cahier_obj.sections
        ],
        ensure_ascii=False,
    )


def redirection_si_confirme(cahier_obj, destination):
    if cahier_obj.is_confirmed:
        flash(
            "Le cahier des charges confirmé ne peut plus être modifié. "
            "Repassez-le en brouillon pour le retravailler.",
            "error",
        )
        return redirect(destination)
    return None


@cahier.route("/nouveau", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def nouveau():
    resume_obj = db.session.get(BesoinResume, request.form.get("resume_id", type=int) or 0)
    if resume_obj is None:
        abort(404)
    if resume_obj.conversation.user_id != current_user.id:
        abort(403)
    if not resume_obj.is_confirmed or resume_obj.demande_id is None:
        flash(
            "Le résumé du besoin doit d'abord être confirmé pour rédiger le cahier des charges.",
            "error",
        )
        return redirect(url_for("assistant.resume", conversation_id=resume_obj.conversation_id))
    if resume_obj.demande.cahier is not None:
        flash("Un cahier des charges existe déjà pour cette demande.", "info")
        return redirect(url_for("cahier.detail", cahier_id=resume_obj.demande.cahier.id))

    cahier_obj = CahierCharges(
        demande_id=resume_obj.demande_id,
        resume_id=resume_obj.id,
        auteur_id=current_user.id,
    )
    db.session.add(cahier_obj)
    db.session.flush()
    for position, (code, titre) in enumerate(SECTION_DEFINITIONS, start=1):
        db.session.add(
            CahierSection(
                cahier_id=cahier_obj.id,
                code=code,
                titre=titre,
                position=position,
                contenu="",
            )
        )
    db.session.commit()
    flash(
        "Cahier des charges créé. Générez la première version avec l'assistant IA "
        "ou rédigez les sections manuellement.",
        "success",
    )
    return redirect(url_for("cahier.detail", cahier_id=cahier_obj.id))


@cahier.route("/<int:cahier_id>")
@login_required
@role_required(*MODULE_ROLES)
def detail(cahier_id):
    cahier_obj = get_cahier_or_404(cahier_id)
    return render_template(
        "cahiers/detail.html",
        cahier=cahier_obj,
        peut_modifier=peut_modifier(cahier_obj),
        statut_variants=CahierStatut.BADGE_VARIANTS,
    )


@cahier.route("/<int:cahier_id>/generer", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def generer(cahier_id):
    cahier_obj = get_cahier_edition(cahier_id)
    redirection = redirection_si_confirme(cahier_obj, url_for("cahier.detail", cahier_id=cahier_obj.id))
    if redirection is not None:
        return redirection

    try:
        reponse = client_ollama().chat(
            [
                {"role": "system", "content": CAHIER_SYSTEM},
                {
                    "role": "user",
                    "content": "Résumé du besoin confirmé :\n\n" + cahier_obj.resume.contenu,
                },
            ],
            options={"temperature": 0.3},
        )
    except OllamaError as erreur:
        flash(
            f"Impossible de générer le cahier des charges : {erreur} "
            "Vous pouvez rédiger les sections manuellement.",
            "error",
        )
        return redirect(url_for("cahier.detail", cahier_id=cahier_obj.id))

    sections_parsees = parser_sections(reponse)
    if not sections_parsees:
        flash(
            "L'assistant IA n'a pas respecté le format attendu. Réessayez ou "
            "rédigez les sections manuellement.",
            "error",
        )
        return redirect(url_for("cahier.detail", cahier_id=cahier_obj.id))

    for section in cahier_obj.sections:
        if section.code in sections_parsees:
            section.contenu = sections_parsees[section.code]
    cahier_obj.updated_at = datetime.now()
    db.session.commit()

    if len(sections_parsees) < len(SECTION_DEFINITIONS):
        manquantes = len(SECTION_DEFINITIONS) - len(sections_parsees)
        flash(
            f"Première version générée, mais {manquantes} section(s) n'ont pas été "
            "remplies : complétez-les manuellement ou régénérez-les une par une.",
            "info",
        )
    else:
        flash("La première version du cahier des charges a été générée.", "success")
    return redirect(url_for("cahier.detail", cahier_id=cahier_obj.id))


@cahier.route("/<int:cahier_id>/modifier")
@login_required
@role_required(*MODULE_ROLES)
def modifier(cahier_id):
    cahier_obj = get_cahier_edition(cahier_id)
    redirection = redirection_si_confirme(cahier_obj, url_for("cahier.detail", cahier_id=cahier_obj.id))
    if redirection is not None:
        return redirection
    return render_template("cahiers/modifier.html", cahier=cahier_obj)


@cahier.route("/<int:cahier_id>/sections/<code>", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def enregistrer_section(cahier_id, code):
    cahier_obj = get_cahier_edition(cahier_id)
    redirection = redirection_si_confirme(cahier_obj, url_for("cahier.detail", cahier_id=cahier_obj.id))
    if redirection is not None:
        return redirection
    section = cahier_obj.section(code)
    if section is None:
        abort(404)

    section.contenu = (request.form.get("contenu") or "").strip()
    cahier_obj.updated_at = datetime.now()
    db.session.commit()
    flash(f"Section « {section.titre} » enregistrée.", "success")
    return redirect(url_for("cahier.modifier", cahier_id=cahier_obj.id))


@cahier.route("/<int:cahier_id>/sections/<code>/regenerer", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def regenerer_section(cahier_id, code):
    cahier_obj = get_cahier_edition(cahier_id)
    redirection = redirection_si_confirme(cahier_obj, url_for("cahier.detail", cahier_id=cahier_obj.id))
    if redirection is not None:
        return redirection
    section = cahier_obj.section(code)
    if section is None:
        abort(404)

    try:
        reponse = client_ollama().chat(
            [
                {"role": "system", "content": cahier_section_system(section.titre, section.code)},
                {
                    "role": "user",
                    "content": (
                        "Résumé du besoin confirmé :\n\n"
                        + cahier_obj.resume.contenu
                        + "\n\nVersion actuelle de la section :\n\n"
                        + (section.contenu or "À confirmer")
                    ),
                },
            ],
            options={"temperature": 0.3},
        )
    except OllamaError as erreur:
        flash(f"Impossible de régénérer la section : {erreur}", "error")
        return redirect(url_for("cahier.modifier", cahier_id=cahier_obj.id))

    section.contenu = nettoyer_contenu(MOTIF_SECTION.sub("", reponse))
    cahier_obj.updated_at = datetime.now()
    db.session.commit()
    flash(f"Section « {section.titre} » régénérée par l'assistant IA.", "success")
    return redirect(url_for("cahier.modifier", cahier_id=cahier_obj.id))


@cahier.route("/<int:cahier_id>/confirmer", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def confirmer(cahier_id):
    cahier_obj = get_cahier_edition(cahier_id)
    if cahier_obj.is_confirmed:
        flash("Le cahier des charges est déjà confirmé.", "info")
        return redirect(url_for("cahier.detail", cahier_id=cahier_obj.id))
    if cahier_obj.est_vide:
        flash(
            "Le cahier des charges est vide : générez-le ou rédigez au moins une section.",
            "error",
        )
        return redirect(url_for("cahier.detail", cahier_id=cahier_obj.id))

    cahier_obj.statut = CahierStatut.CONFIRME
    cahier_obj.confirme_par_id = current_user.id
    cahier_obj.confirmed_at = datetime.now()
    cahier_obj.numero_version += 1
    cahier_obj.updated_at = datetime.now()
    db.session.add(
        CahierVersion(
            cahier_id=cahier_obj.id,
            numero=cahier_obj.numero_version,
            contenu=snapshot_sections(cahier_obj),
            auteur_id=current_user.id,
        )
    )
    db.session.commit()
    flash(
        f"Cahier des charges confirmé : version {cahier_obj.numero_version} enregistrée.",
        "success",
    )
    return redirect(url_for("cahier.detail", cahier_id=cahier_obj.id))


@cahier.route("/<int:cahier_id>/reouvrir", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def reouvrir(cahier_id):
    cahier_obj = get_cahier_edition(cahier_id)
    if not cahier_obj.is_confirmed:
        flash("Le cahier des charges est déjà en brouillon.", "info")
        return redirect(url_for("cahier.detail", cahier_id=cahier_obj.id))

    cahier_obj.statut = CahierStatut.BROUILLON
    cahier_obj.updated_at = datetime.now()
    db.session.commit()
    flash(
        "Le cahier des charges est repassé en brouillon. Après modification, "
        "confirmez-le pour créer une nouvelle version.",
        "info",
    )
    return redirect(url_for("cahier.detail", cahier_id=cahier_obj.id))


@cahier.route("/<int:cahier_id>/versions")
@login_required
@role_required(*MODULE_ROLES)
def versions(cahier_id):
    cahier_obj = get_cahier_or_404(cahier_id)
    return render_template("cahiers/versions.html", cahier=cahier_obj)


@cahier.route("/<int:cahier_id>/versions/<int:numero>")
@login_required
@role_required(*MODULE_ROLES)
def version_detail(cahier_id, numero):
    cahier_obj = get_cahier_or_404(cahier_id)
    version = next((v for v in cahier_obj.versions if v.numero == numero), None)
    if version is None:
        abort(404)
    return render_template(
        "cahiers/version.html",
        cahier=cahier_obj,
        version=version,
        sections=json.loads(version.contenu),
    )


@cahier.route("/<int:cahier_id>/export.pdf")
@login_required
@role_required(*MODULE_ROLES)
def export_pdf(cahier_id):
    cahier_obj = get_cahier_or_404(cahier_id)
    pdf = generer_pdf_cahier(cahier_obj, cahier_obj.sections)
    return Response(
        pdf,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename=cahier-{cahier_obj.demande.reference}.pdf"
        },
    )


@cahier.route("/<int:cahier_id>/versions/<int:numero>.pdf")
@login_required
@role_required(*MODULE_ROLES)
def export_pdf_version(cahier_id, numero):
    cahier_obj = get_cahier_or_404(cahier_id)
    version = next((v for v in cahier_obj.versions if v.numero == numero), None)
    if version is None:
        abort(404)
    pdf = generer_pdf_cahier(
        cahier_obj, json.loads(version.contenu), version_label=f"Version {numero}"
    )
    return Response(
        pdf,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": (
                f"inline; filename=cahier-{cahier_obj.demande.reference}-v{numero}.pdf"
            )
        },
    )


@cahier.app_template_filter("cahier_html")
def cahier_html(contenu):
    return rendre_texte_structure(contenu, niveau_titre="h4")
