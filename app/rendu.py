import re

from markupsafe import Markup, escape

MOTIF_GRAS = re.compile(r"\*\*(.+?)\*\*")


def _inline(texte):
    return MOTIF_GRAS.sub(r"<strong>\1</strong>", texte)


def rendre_texte_structure(contenu, niveau_titre="h3"):
    morceaux = []
    en_liste = False
    for ligne in (contenu or "").splitlines():
        texte = _inline(escape(ligne.strip()))
        if texte.startswith("## "):
            if en_liste:
                morceaux.append("</ul>")
                en_liste = False
            morceaux.append(f"<{niveau_titre}>{texte[3:]}</{niveau_titre}>")
        elif texte.startswith("- ") or texte.startswith("* "):
            if not en_liste:
                morceaux.append("<ul>")
                en_liste = True
            morceaux.append(f"<li>{texte[2:]}</li>")
        elif texte:
            if en_liste:
                morceaux.append("</ul>")
                en_liste = False
            morceaux.append(f"<p>{texte}</p>")
        elif en_liste:
            morceaux.append("</ul>")
            en_liste = False
    if en_liste:
        morceaux.append("</ul>")
    return Markup("".join(morceaux))
