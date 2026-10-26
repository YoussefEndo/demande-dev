from datetime import datetime

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import db, limiter
from app.forms import LoginForm, RegistrationForm
from app.models import Role, User

auth = Blueprint("auth", __name__)


def safe_next_url(target):
    if not target or not target.startswith("/") or target.startswith("//"):
        return None
    return target


@auth.route("/inscription", methods=["GET", "POST"])
def register():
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
        login_user(user)
        flash(f"Bienvenue {user.nom}, votre compte a été créé.", "success")
        return redirect(url_for("main.index"))

    return render_template("auth/inscription.html", form=form)


@auth.route("/connexion", methods=["GET", "POST"])
@limiter.limit(lambda: current_app.config["LOGIN_RATE_LIMIT"], methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))

    form = LoginForm()
    if form.validate_on_submit():
        user = User.get_by_username(form.username.data)
        if user is None or not user.check_password(form.password.data):
            flash("Nom d'utilisateur ou mot de passe incorrect.", "error")
        elif not user.actif:
            flash(
                "Ce compte est désactivé. Contactez un administrateur pour le réactiver.",
                "error",
            )
        else:
            user.derniere_connexion = datetime.now()
            db.session.commit()
            login_user(user, remember=form.remember.data)
            next_page = safe_next_url(request.args.get("next"))
            return redirect(next_page or url_for("main.index"))

    return render_template("auth/connexion.html", form=form)


@auth.route("/deconnexion", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("Vous êtes déconnecté.", "success")
    return redirect(url_for("auth.login"))
