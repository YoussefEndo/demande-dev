from flask import jsonify, render_template, request


def _veut_du_json():
    accept = request.headers.get("Accept", "")
    return "application/json" in accept


def register_error_handlers(app):
    @app.errorhandler(401)
    def non_authentifie(error):
        if _veut_du_json():
            return jsonify(erreur="authentification_requise"), 401
        return (
            render_template(
                "erreur.html",
                code=401,
                titre="Authentification requise",
                message="Connectez-vous pour accéder à cette page.",
            ),
            401,
        )

    @app.errorhandler(403)
    def forbidden(error):
        if _veut_du_json():
            return jsonify(erreur="acces_refuse"), 403
        return (
            render_template(
                "erreur.html",
                code=403,
                titre="Accès refusé",
                message="Vous n'avez pas les permissions nécessaires pour accéder à cette page.",
            ),
            403,
        )

    @app.errorhandler(404)
    def not_found(error):
        return (
            render_template(
                "erreur.html",
                code=404,
                titre="Page introuvable",
                message="La page demandée n'existe pas ou a été déplacée.",
            ),
            404,
        )

    @app.errorhandler(500)
    def internal_server_error(error):
        if _veut_du_json():
            return jsonify(erreur="erreur_interne"), 500
        return (
            render_template(
                "erreur.html",
                code=500,
                titre="Erreur interne",
                message="Une erreur est survenue. Réessayez ou contactez un administrateur.",
            ),
            500,
        )

    @app.errorhandler(400)
    def bad_request(error):
        description = str(getattr(error, "description", error))
        if "csrf" in description.lower():
            message = "Jeton CSRF manquant ou invalide. Rechargez la page et réessayez."
        else:
            message = "Requête invalide."
        if _veut_du_json():
            return jsonify(erreur="requête_invalide"), 400
        return (
            render_template(
                "erreur.html",
                code=400,
                titre="Requête invalide",
                message=message,
            ),
            400,
        )

    @app.errorhandler(429)
    def too_many_requests(error):
        return (
            render_template(
                "erreur.html",
                code=429,
                titre="Trop de tentatives",
                message="Veuillez patienter avant de réessayer.",
            ),
            429,
        )
