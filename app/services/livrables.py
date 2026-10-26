import os
from uuid import uuid4

from flask import current_app
from werkzeug.utils import secure_filename

from app.services.parametres import limite_taille_fichiers

EXTENSIONS_DOCUMENTS = {
    "pdf",
    "docx",
    "xlsx",
    "csv",
    "zip",
}

EXTENSIONS_IMAGES = {
    "png",
    "jpg",
    "jpeg",
    "gif",
    "webp",
}

EXTENSIONS_CODE = {
    "txt",
    "md",
    "json",
    "xml",
    "yaml",
    "yml",
    "html",
    "css",
    "js",
    "jsx",
    "ts",
    "tsx",
    "py",
    "java",
    "php",
    "rb",
    "go",
    "rs",
    "c",
    "h",
    "cpp",
    "hpp",
    "cs",
    "sql",
    "sh",
    "toml",
    "ini",
    "cfg",
    "log",
}

EXTENSIONS_AUTORISEES = EXTENSIONS_DOCUMENTS | EXTENSIONS_IMAGES | EXTENSIONS_CODE

MIMES_TEXTE = {
    "text/plain",
    "text/csv",
    "text/xml",
    "text/html",
    "text/css",
    "text/javascript",
    "application/json",
    "application/xml",
    "application/javascript",
    "application/x-httpd-php",
    "application/octet-stream",
}

MIMES_PAR_EXTENSION = {
    "pdf": {"application/pdf"},
    "docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/octet-stream",
    },
    "xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/zip",
        "application/octet-stream",
    },
    "csv": {"text/csv", "application/csv", "text/plain", "application/vnd.ms-excel"},
    "zip": {"application/zip", "application/x-zip-compressed", "application/octet-stream"},
    "png": {"image/png"},
    "jpg": {"image/jpeg", "image/jpg"},
    "jpeg": {"image/jpeg", "image/jpg"},
    "gif": {"image/gif"},
    "webp": {"image/webp"},
}
for _extension in EXTENSIONS_CODE:
    MIMES_PAR_EXTENSION[_extension] = MIMES_TEXTE

NOMBRE_LIENS_MAX = 20
LIEN_LONGUEUR_MAX = 255


def _normaliser_mime(mime):
    return (mime or "").split(";", 1)[0].strip().lower()


def _taille_fichier(fichier):
    position = fichier.stream.tell()
    fichier.stream.seek(0, os.SEEK_END)
    taille = fichier.stream.tell()
    fichier.stream.seek(position)
    return taille


def _signature_valide(fichier, extension):
    if extension in EXTENSIONS_CODE or extension == "csv":
        return True

    fichier.stream.seek(0)
    entete = fichier.stream.read(16)
    fichier.stream.seek(0)

    if extension == "pdf":
        return entete.startswith(b"%PDF-")
    if extension == "png":
        return entete.startswith(b"\x89PNG\r\n\x1a\n")
    if extension in ("jpg", "jpeg"):
        return entete.startswith(b"\xff\xd8\xff")
    if extension == "gif":
        return entete.startswith((b"GIF87a", b"GIF89a"))
    if extension == "webp":
        return entete.startswith(b"RIFF") and entete[8:12] == b"WEBP"
    if extension in ("docx", "xlsx", "zip"):
        return entete.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"))
    return False


def _formater_taille(taille):
    if taille < 1024:
        return f"{taille} o"
    if taille < 1024 * 1024:
        return f"{taille / 1024:.1f} Ko"
    return f"{taille / (1024 * 1024):.1f} Mo"


def valider_fichier(fichier):
    if fichier is None or not (fichier.filename or "").strip():
        return None, None

    nom_original = fichier.filename.strip()
    if len(nom_original) > 255:
        return None, "Le nom du fichier est trop long (255 caractères maximum)."
    if any(ord(caractere) < 32 for caractere in nom_original):
        return None, "Le nom du fichier contient des caractères interdits."
    if "/" in nom_original or "\\" in nom_original or ".." in nom_original:
        return None, "Le nom du fichier ne doit pas contenir de chemin."

    nom_securise = secure_filename(nom_original)
    if not nom_securise or "." not in nom_securise:
        return None, "Le fichier doit avoir une extension autorisée."

    extension = nom_securise.rsplit(".", 1)[-1].lower()
    if extension not in EXTENSIONS_AUTORISEES:
        return None, (
            "Format de fichier non autorisé. Formats acceptés : PDF, DOCX, XLSX, CSV, "
            "ZIP, images et fichiers de code usuels."
        )

    mime = _normaliser_mime(fichier.mimetype)
    if mime and mime not in MIMES_PAR_EXTENSION[extension]:
        return None, "Le type MIME du fichier ne correspond pas à son extension."

    taille = _taille_fichier(fichier)
    taille_max = limite_taille_fichiers()
    if taille <= 0:
        return None, "Le fichier est vide."
    if taille > taille_max:
        return None, (
            f"Le fichier dépasse la taille maximale autorisée de {_formater_taille(taille_max)}."
        )

    if not _signature_valide(fichier, extension):
        return None, "Le contenu du fichier ne correspond pas au format annoncé."

    return (
        {
            "fichier_nom_original": nom_original,
            "fichier_mime": mime or "application/octet-stream",
            "fichier_taille": taille,
            "extension": extension,
        },
        None,
    )


def enregistrer_fichier(fichier, projet_id):
    infos, erreur = valider_fichier(fichier)
    if erreur:
        return None, erreur
    if infos is None:
        return None, None

    dossier_relatif = f"projet-{projet_id}"
    nom_stocke = f"{uuid4().hex}.{infos['extension']}"
    chemin_relatif = os.path.join(dossier_relatif, nom_stocke)
    dossier_absolu = os.path.join(
        current_app.config["LIVRABLES_DOSSIER"], dossier_relatif
    )
    os.makedirs(dossier_absolu, mode=0o750, exist_ok=True)

    fichier.stream.seek(0)
    fichier.save(os.path.join(dossier_absolu, nom_stocke))
    infos["fichier_stocke"] = chemin_relatif
    return infos, None


def supprimer_fichier(chemin_relatif):
    if not chemin_relatif:
        return
    root = os.path.abspath(current_app.config["LIVRABLES_DOSSIER"])
    chemin = os.path.abspath(os.path.join(root, chemin_relatif))
    if os.path.commonpath([root, chemin]) != root:
        return
    if os.path.isfile(chemin):
        os.remove(chemin)


def chemin_fichier(version):
    if not version.fichier_stocke:
        return None
    root = os.path.abspath(current_app.config["LIVRABLES_DOSSIER"])
    chemin = os.path.abspath(os.path.join(root, version.fichier_stocke))
    if os.path.commonpath([root, chemin]) != root:
        return None
    if not os.path.isfile(chemin):
        return None
    return chemin


def valider_liens(texte):
    lignes = [ligne.strip() for ligne in (texte or "").splitlines() if ligne.strip()]
    if len(lignes) > NOMBRE_LIENS_MAX:
        return None, f"Vous pouvez ajouter au maximum {NOMBRE_LIENS_MAX} liens internes."
    for lien in lignes:
        if not lien.startswith("/") or lien.startswith("//"):
            return None, "Chaque lien doit être un chemin interne commençant par « / »."
        if len(lien) > LIEN_LONGUEUR_MAX:
            return None, "Un lien interne est trop long (255 caractères maximum)."
        if any(caractere.isspace() for caractere in lien):
            return None, "Les liens internes ne doivent pas contenir d'espaces."
        if "\\" in lien:
            return None, "Les liens internes doivent utiliser des barres obliques « / »."
    return "\n".join(lignes) or None, None
