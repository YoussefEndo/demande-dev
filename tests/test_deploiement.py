from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]


def test_dossier_deploy_exclu_du_contexte_docker():
    """Le bundle deploy/ contient des secrets : il ne doit jamais entrer dans l'image."""
    motifs = {
        ligne.strip()
        for ligne in (RACINE / ".dockerignore").read_text(encoding="utf-8").splitlines()
    }
    assert motifs & {"deploy", "/deploy", "deploy/", "/deploy/"}


def test_scripts_de_deploiement_presents():
    assert (RACINE / "deploy" / "install.sh").is_file()
    assert (RACINE / "deploy" / "doctor.sh").is_file()
    assert (RACINE / "deploy" / "restore-backup.sh").is_file()
