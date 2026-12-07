import time
from datetime import datetime

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import db, limiter
from app.forms import LoginForm, RegistrationForm
from app.models import Role, User
from app.services.active_directory import (
    ADAuthenticationError,
    ADError,
    ADInvalidCredentialsError,
    ADUnavailableError,
    get_active_directory_service,
)

auth = Blueprint("auth", __name__)

MESSAGE_IDENTIFIANTS_INVALIDES = "Nom d'utilisateur ou mot de passe incorrect."


def safe_next_url(target):
    if not target or not target.startswith("/") or target.startswith("//"):
        return None
    return target


def ad_auth_active():
    return bool(current_app.config.get("AD_AUTH_ENABLED"))


def _demarrer_session(user, remember=False):
    session.permanent = True
    session["ad_check_at"] = time.time()
    session["user_info"] = {"username": user.username, "role": user.role}
    session["role"] = user.role
    login_user(user, remember=remember)


def _email_disponible(email, utilisateur):
    if not email:
        return False
    existant = User.get_by_email(email)
    return existant is None or existant.id == utilisateur.id


def _resoudre_utilisateur_ad(identite):
    """Associe une identité AD à un compte local, ou en crée un nouveau.

    Retourne ``(utilisateur, None)`` en cas de succès, ``(None, message)``
    lorsque l'identité entre en conflit avec un compte existant.
    """
    par_dn = User.get_by_ad_dn(identite.distinguished_name)
    par_sam = User.get_by_ad_sam(identite.sam_account_name)

    for lie in (par_dn, par_sam):
        if lie is not None and lie.username != identite.username:
            return None, "Ce compte Active Directory est déjà associé à un autre utilisateur."

    utilisateur = par_dn or par_sam or User.get_by_username(identite.username)

    if utilisateur is None:
        if not _email_disponible(identite.email, None):
            return None, (
                "L'adresse email de ce compte Active Directory est déjà "
                "utilisée par un autre compte. Contactez un administrateur."
            )
        utilisateur = User(
            nom=identite.display_name or identite.sam_account_name,
            username=User.normaliser_username(identite.username),
            email=identite.email,
            role=identite.role,
        )
        utilisateur.set_unusable_password()
        db.session.add(utilisateur)
    else:
        if utilisateur.is_ad and utilisateur.ad_dn and utilisateur.ad_dn != identite.distinguished_name:
            return None, "Ce compte est déjà associé à une autre identité Active Directory."
        if not utilisateur.actif:
            return None, "Ce compte est désactivé. Contactez un administrateur."
        if _email_disponible(identite.email, utilisateur):
            utilisateur.email = identite.email
        utilisateur.nom = identite.display_name or utilisateur.nom
        utilisateur.role = identite.role
        utilisateur.set_unusable_password()

    utilisateur.auth_source = User.AUTH_SOURCE_AD
    utilisateur.ad_dn = identite.distinguished_name
    utilisateur.ad_sam_account_name = identite.sam_account_name
    utilisateur.ad_object_sid = identite.object_sid or None
    utilisateur.ad_last_synced_at = datetime.now()
    utilisateur.derniere_connexion = datetime.now()
    return utilisateur, None


def _connexion_ad(form):
    try:
        identite = get_active_directory_service().authenticate(
            form.username.data, form.password.data
        )
    except ADAuthenticationError:
        flash(MESSAGE_IDENTIFIANTS_INVALIDES, "error")
        return (
            render_template("auth/connexion.html", form=form, ad_auth_enabled=True),
            200,
        )
    except ADUnavailableError:
        flash("Le service d'authentification est momentanément indisponible.", "error")
        return (
            render_template("auth/connexion.html", form=form, ad_auth_enabled=True),
            503,
        )
    except ADError:
        flash("Le service d'authentification n'est pas correctement configuré.", "error")
        return (
            render_template("auth/connexion.html", form=form, ad_auth_enabled=True),
            503,
        )

    utilisateur, erreur = _resoudre_utilisateur_ad(identite)
    if erreur:
        flash(erreur, "error")
        return (
            render_template("auth/connexion.html", form=form, ad_auth_enabled=True),
            200,
        )

    db.session.commit()
    _demarrer_session(utilisateur, remember=bool(form.remember.data))
    return redirect(
        safe_next_url(request.args.get("next")) or url_for("main.index")
    )


@auth.route("/inscription", methods=["GET", "POST"])
def register():
    if ad_auth_active():
        return redirect(url_for("auth.login"))
    if not current_app.config.get("LOCAL_AUTH_ENABLED", True):
        return redirect(url_for("auth.login"))
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))

    form = RegistrationForm()
    if form.validate_on_submit():
        user = User(
            nom=form.nom.data.strip(),
            username=User.normaliser_username(form.username.data),
            email=form.email.data.strip().lower(),
            role=Role.DEMANDEUR,
        )
        user.set_password(form.password.data)
        user.derniere_connexion = datetime.now()
        db.session.add(user)
        db.session.commit()
        _demarrer_session(user)
        flash(f"Bienvenue {user.nom}, votre compte a été créé.", "success")
        return redirect(url_for("main.index"))

    return render_template("auth/inscription.html", form=form)


@auth.route("/connexion", methods=["GET", "POST"])
@limiter.limit(lambda: current_app.config["LOGIN_RATE_LIMIT"], methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))

    form = LoginForm()
    local_auth_enabled = bool(current_app.config.get("LOCAL_AUTH_ENABLED", True))
    if not ad_auth_active() and not local_auth_enabled:
        return (
            render_template(
                "auth/connexion.html",
                form=form,
                ad_auth_enabled=False,
                local_auth_enabled=False,
            ),
            503,
        )

    if form.validate_on_submit():
        if ad_auth_active():
            return _connexion_ad(form)

        user = User.get_by_username(form.username.data)
        if user is None or not user.check_password(form.password.data):
            flash(MESSAGE_IDENTIFIANTS_INVALIDES, "error")
        elif not user.actif:
            flash(
                "Ce compte est désactivé. Contactez un administrateur pour le réactiver.",
                "error",
            )
        else:
            user.derniere_connexion = datetime.now()
            db.session.commit()
            _demarrer_session(user, remember=bool(form.remember.data))
            next_page = safe_next_url(request.args.get("next"))
            return redirect(next_page or url_for("main.index"))

    return render_template(
        "auth/connexion.html",
        form=form,
        ad_auth_enabled=ad_auth_active(),
        local_auth_enabled=local_auth_enabled,
    )


@auth.route("/deconnexion", methods=["POST"])
@login_required
def logout():
    logout_user()
    session.pop("ad_check_at", None)
    flash("Vous êtes déconnecté.", "success")
    return redirect(url_for("auth.login"))


def revalider_session_ad():
    """Rafraîchit le rôle AD périodiquement et révoque les sessions invalides."""
    if not ad_auth_active():
        return None
    if not current_user.is_authenticated or not current_user.is_ad:
        return None
    if request.endpoint in ("auth.login", "auth.logout", "static"):
        return None

    intervalle = int(current_app.config.get("AD_REVALIDATE_INTERVAL", 300))
    if intervalle <= 0:
        return None
    dernier = session.get("ad_check_at") or 0
    if time.time() - dernier < intervalle:
        return None

    from app.services import active_directory as module_ad

    try:
        identite = module_ad.get_active_directory_service().revalidate(
            current_user.ad_sam_account_name
        )
    except ADInvalidCredentialsError:
        logout_user()
        session.pop("ad_check_at", None)
        flash("Votre session a expiré. Veuillez vous reconnecter.", "info")
        return redirect(url_for("auth.login"))
    except ADUnavailableError:
        if current_app.config.get("AD_REVALIDATE_STRICT"):
            logout_user()
            session.pop("ad_check_at", None)
            flash(
                "Le service d'authentification est indisponible. Veuillez vous reconnecter.",
                "info",
            )
            return redirect(url_for("auth.login"))
        # Annuaire momentanément indisponible : on ne coupe pas la session.
        return None
    except ADError:
        return None

    if identite is None:
        session["ad_check_at"] = time.time()
        return None

    current_user.role = identite.role
    current_user.nom = identite.display_name or current_user.nom
    current_user.ad_dn = identite.distinguished_name
    current_user.ad_sam_account_name = identite.sam_account_name
    current_user.ad_last_synced_at = datetime.now()
    session["ad_check_at"] = time.time()
    db.session.commit()
    return None
