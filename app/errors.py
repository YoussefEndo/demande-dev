from flask import render_template


def register_error_handlers(app):
    @app.errorhandler(403)
    def forbidden(error):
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
