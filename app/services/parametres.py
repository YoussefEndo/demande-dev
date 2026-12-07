from flask import current_app, g, has_request_context

from app.models import ParametreApplication

TAILLE_PAGE_DEFAUT = 20
TAILLE_PAGE_MIN = 5
TAILLE_PAGE_MAX = 100


def obtenir_parametres():
    if has_request_context() and hasattr(g, "_parametres_app"):
        return g._parametres_app
    parametres = ParametreApplication.obtenir()
    if has_request_context():
        g._parametres_app = parametres
    return parametres


def elements_par_page(parametres=None):
    parametres = parametres or obtenir_parametres()
    try:
        valeur = int(parametres.elements_par_page)
    except (TypeError, ValueError):
        return TAILLE_PAGE_DEFAUT
    if TAILLE_PAGE_MIN <= valeur <= TAILLE_PAGE_MAX:
        return valeur
    return TAILLE_PAGE_DEFAUT


def limite_taille_fichiers(parametres=None):
    parametres = parametres or obtenir_parametres()
    limite_technique = int(
        current_app.config.get("LIVRABLES_TAILLE_MAX", 20 * 1024 * 1024)
    )
    try:
        limite_parametre = int(parametres.taille_max_fichiers_mo) * 1024 * 1024
    except (TypeError, ValueError):
        limite_parametre = limite_technique
    if limite_technique <= 0:
        return max(0, limite_parametre)
    return min(limite_technique, max(0, limite_parametre))
