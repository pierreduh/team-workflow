import json
import os
import subprocess
import sys

import pytest

from equipage import ErreurEquipage
from equipage import verification as v
from equipage.cli import main
from equipage.config import lire_equipe


def _etats(r):
    return {c.chemin: c.etat for c in r.constats}


def test_domaines(equipe):
    p = equipe.personnes
    fichiers = ["apps/web/a.ts", "apps/api/a.py", "package-lock.json", "divers.txt"]
    r = v.verifier(equipe, fichiers, p["alice"])
    assert _etats(r) == {
        "apps/web/a.ts": "permis", "apps/api/a.py": "hors_domaine",
        "package-lock.json": "partage", "divers.txt": "orphelin",
    }
    assert r.bloque
    assert not v.verifier(equipe, fichiers, p["alice"], [p["bruno"]]).bloque
    assert v.verifier(equipe, fichiers, p["alice"], [p["chloe"]]).bloque


def test_auto_approbation_et_renfort(equipe):
    p = equipe.personnes
    assert v.verifier(equipe, ["e2e/x"], p["alice"], [p["alice"]]).bloque  # renfort sans accord
    assert v.verifier(equipe, ["apps/web/x"], None, [], "inconnu").bloque


@pytest.mark.parametrize("chemin", ["./apps/api/x", "apps/web/../api/x", "apps//api/x", "Apps/API/x", "APPS/api/x"])
def test_variantes_de_chemin(equipe, chemin):
    """Trouvé en attaquant la version 0.1 : ces écritures échappaient au contrôle."""
    assert v.verifier(equipe, [chemin], equipe.personnes["alice"]).bloque


def test_variantes_de_gouvernance(equipe):
    assert v.verifier(equipe, [".GitHub/workflows/x.yml"], equipe.personnes["alice"]).bloque


@pytest.mark.parametrize("chemin", ["../x", "/etc/passwd", ".", "a/../.."])
def test_hors_du_depot(equipe, chemin):
    with pytest.raises(ErreurEquipage, match="hors du dépôt"):
        v.verifier(equipe, [chemin], equipe.personnes["alice"])


def test_orphelins(texte_equipe, equipe):
    p = equipe.personnes["alice"]
    assert not v.verifier(equipe, ["divers.txt"], p).bloque
    strict = lire_equipe(texte_equipe.replace("orphelins: avertir", "orphelins: bloquer"))
    assert v.verifier(strict, ["divers.txt"], p).bloque
    assert not v.verifier(strict, ["README.md"], p).bloque


def test_mode_avertir(texte_equipe):
    e = lire_equipe(texte_equipe.replace("mode: bloquer", "mode: avertir"))
    r = v.verifier(e, ["db/x"], e.personnes["alice"])
    assert r.selon("hors_domaine") and not r.bloque


def _revue(login, etat, commit="tete", date="1"):
    return {"user": {"login": login}, "state": etat, "commit_id": commit, "submitted_at": date}


@pytest.mark.parametrize(
    "revues, attendu",
    [
        ([_revue("b", "APPROVED")], ["b"]),
        ([_revue("b", "APPROVED", "ancien")], []),
        ([_revue("b", "APPROVED"), _revue("b", "COMMENTED", date="2")], ["b"]),
        ([_revue("b", "APPROVED"), _revue("b", "CHANGES_REQUESTED", date="2")], []),
        ([_revue("b", "DISMISSED")], []),
        ([_revue("b", "APPROVED", date="2"), _revue("b", "CHANGES_REQUESTED", date="1")], ["b"]),
        ([{"user": None, "state": "APPROVED", "commit_id": "tete"}], []),
    ],
)
def test_approbations(revues, attendu):
    assert v.approbations(revues, "tete") == attendu


def test_renommage():
    assert v.noms_modifies("M\0a\0R100\0b\0c\0D\0d\0") == ["a", "b", "c", "d"]


# --- pull request, avec un faux `gh` -------------------------------------


@pytest.fixture
def faux_gh(tmp_path, monkeypatch, texte_equipe):
    etat = {
        "pr": {"user": {"login": "Alice-Exemple"}, "base": {"ref": "ver/1 a"}, "head": {"sha": "t"}, "changed_files": 1},
        "files": [[{"filename": "apps/api/x.py"}]],
        "reviews": [[]],
        "config": texte_equipe,
    }
    fichier = tmp_path / "etat.json"
    gh = tmp_path / "gh"
    gh.write_text(
        f"""#!{sys.executable}
import json, sys
e = json.load(open({str(fichier)!r}))
u = sys.argv[-1] if sys.argv[-1].startswith("repos/") else next(a for a in sys.argv if a.startswith("repos/"))
if "/contents/" in u:
    assert u.endswith("equipe.yml?ref=ver%2F1%20a")
    if e["config"] is None:
        sys.exit("gh: Not Found (HTTP 404)")
    sys.stdout.reconfigure(encoding="utf-8")
    print(e["config"])
elif "/files" in u: print(json.dumps(e["files"]))
elif "/reviews" in u: print(json.dumps(e["reviews"]))
else: print(json.dumps(e["pr"]))
"""
    )
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)

    def lancer(**changements):
        fichier.write_text(json.dumps(etat | changements))
        return main(["verifier", "--depot", "o/r", "--pr", "7"])

    return lancer


def test_pr(faux_gh, capsys):
    assert faux_gh() == 1
    assert "@bruno-exemple" in capsys.readouterr().out
    assert faux_gh(reviews=[[_revue("bruno-exemple", "APPROVED", "t")]]) == 0
    assert faux_gh(reviews=[[_revue("bruno-exemple", "APPROVED", "vieux")]]) == 1
    # renommer un fichier hors d'un domaine compte aussi comme y toucher
    assert faux_gh(files=[[{"filename": "apps/web/x", "previous_filename": "db/x"}]]) == 1
    assert faux_gh(config=None) == 0
    assert faux_gh(files=[[]]) == 2  # liste tronquée : on refuse de conclure


# --- vrai dépôt Git ------------------------------------------------------


class Depot:
    def __init__(self, dossier):
        self.dossier = dossier
        self.env = os.environ | {
            "PATH": os.path.dirname(sys.executable) + os.pathsep + os.environ["PATH"],
            "GIT_CONFIG_GLOBAL": os.devnull,
        }
        for r in ("AUTHOR", "COMMITTER"):
            self.env |= {f"GIT_{r}_NAME": "T", f"GIT_{r}_EMAIL": "t@example.org"}
        dossier.mkdir()
        self("git", "init", "-qb", "main")

    def __call__(self, *cmd, ou=None, **env):
        return subprocess.run(
            cmd, cwd=ou or self.dossier, env=self.env | env, capture_output=True, text=True, encoding="utf-8"
        )

    def ecrire(self, nom, texte="x\n", ou=None):
        fichier = (ou or self.dossier) / nom
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_text(texte, encoding="utf-8")
        self("git", "add", "-A", ou=ou)

    def commit(self, *options, ou=None):
        r = self("git", "commit", "-qm", "x", *options, ou=ou)
        return r.returncode == 0, r.stdout + r.stderr


@pytest.fixture
def depot(tmp_path, texte_equipe):
    d = Depot(tmp_path / "depot")
    d.ecrire("equipe.yml", texte_equipe)
    assert d.commit()[0]
    assert d("equipage", "crochet", "--moi", "alice").returncode == 0
    return d


def test_crochet_dans_un_worktree(depot, tmp_path):
    arbre = tmp_path / "agent"
    assert depot("git", "worktree", "add", "-qb", "agent", str(arbre)).returncode == 0
    depot.ecrire("apps/web/a.ts", ou=arbre)
    assert depot.commit(ou=arbre)[0]
    depot.ecrire("apps/api/a.py", ou=arbre)
    ok, sortie = depot.commit(ou=arbre)
    assert not ok and "serveur" in sortie


def test_on_ne_change_pas_ses_propres_regles(depot, texte_equipe):
    """Ni dans le même commit, ni en supprimant equipe.yml, ni en contournant le crochet."""
    large = texte_equipe.replace("domaines: [interface]", "domaines: [interface, serveur]")
    depot("git", "checkout", "-qb", "triche")
    depot.ecrire("equipe.yml", large)
    depot.ecrire("apps/api/a.py")
    ok, sortie = depot.commit()
    assert not ok and "serveur" in sortie and "gouvernance" in sortie
    depot("git", "rm", "-qf", "equipe.yml")
    assert not depot.commit()[0]
    assert depot.commit("--no-verify")[0]
    r = depot("equipage", "verifier", "--base", "main")
    assert r.returncode == 1 and "serveur" in r.stdout and "gouvernance" in r.stdout


def test_fusion_du_travail_des_autres(depot):
    """Fusionner main ne doit pas reprocher à Alice le travail déjà accepté de Bruno."""
    depot.ecrire("apps/web/a.ts", "base\n")
    depot.ecrire("apps/api/a.py", "base\n")
    assert depot.commit("--no-verify")[0]
    depot("git", "checkout", "-qb", "alice")
    depot.ecrire("apps/web/a.ts", "alice\n")
    assert depot.commit()[0]
    depot("git", "checkout", "-q", "main")
    depot.ecrire("apps/web/a.ts", "autre\n")
    depot.ecrire("apps/api/a.py", "bruno\n")
    assert depot.commit("--no-verify")[0]
    depot("git", "checkout", "-q", "alice")
    assert depot("git", "merge", "main").returncode != 0  # conflit voulu dans apps/web
    depot.ecrire("apps/web/a.ts", "résolu\n")
    ok, sortie = depot.commit()
    assert ok, sortie
    # Mais profiter de la fusion pour modifier le serveur reste refusé.
    depot("git", "reset", "-q", "--hard", "HEAD~1")
    depot("git", "merge", "main")
    depot.ecrire("apps/web/a.ts", "résolu\n")
    depot.ecrire("apps/api/a.py", "alice\n")
    assert not depot.commit()[0]


def test_sous_dossier(depot):
    depot.ecrire("apps/web/page.ts")
    ou = depot.dossier / "apps" / "web"
    assert depot("equipage", "verifier", "page.ts", ou=ou).returncode == 0
    r = depot("equipage", "verifier", "../api/x.py", ou=ou)
    assert r.returncode == 1 and "apps/api/x.py" in r.stdout
    assert depot("equipage", "verifier", "--index", ou=ou).returncode == 0


def test_premier_commit_et_projet_sans_regles(tmp_path):
    d = Depot(tmp_path / "neuf")
    assert d("equipage", "init").returncode == 0
    assert d("equipage", "crochet", "--moi", "alice").returncode == 0
    d("git", "add", "-A")
    assert d.commit()[0]
    d("git", "rm", "-q", "--cached", "equipe.yml")
    assert not d.commit()[0]


def test_crochet_sans_equipage_installe(depot):
    depot.ecrire("apps/web/a.ts")
    r = depot("git", "commit", "-qm", "x", PATH="/usr/bin:/bin")
    assert r.returncode != 0 and "introuvable" in r.stderr


def test_crochet_existant_conserve(depot):
    crochet = depot.dossier / ".git" / "hooks" / "pre-commit"
    crochet.write_text("#!/bin/sh\necho à moi\n", encoding="utf-8")
    assert depot("equipage", "crochet", "--moi", "alice").returncode == 2
    assert "à moi" in crochet.read_text(encoding="utf-8")


def test_noms_de_fichiers_difficiles(depot):
    for nom in ("apps/api/é à.py", "apps/api/ligne\nretour.py", "apps/api/-x", "apps/api/`a`.py"):
        depot.ecrire(nom)
        ok, sortie = depot.commit()
        assert not ok and "serveur" in sortie, nom
        depot("git", "reset", "-q", "--hard")


def test_base_refuse_une_option():
    with pytest.raises(ErreurEquipage):
        v.fichiers_depuis("--output=/tmp/x")
