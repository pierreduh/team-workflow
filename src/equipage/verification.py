"""Vérifie que les fichiers modifiés restent dans le domaine de leur auteur."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from urllib.parse import quote

from . import ErreurEquipage
from .chemins import normaliser
from .config import Equipe, Personne


@dataclass(frozen=True)
class Constat:
    chemin: str
    etat: str  # permis | partage | approuve | orphelin | hors_domaine
    domaine: str | None = None


@dataclass(frozen=True)
class Rapport:
    auteur: str
    constats: tuple[Constat, ...]
    equipe: Equipe

    def selon(self, etat: str) -> list[Constat]:
        return [c for c in self.constats if c.etat == etat]

    def fautifs(self) -> list[Constat]:
        """Ce qui demande une action. Un fichier orphelin en fait partie si l'équipe l'a choisi."""
        etats = {"hors_domaine"} | ({"orphelin"} if self.equipe.orphelins == "bloquer" else set())
        return [c for c in self.constats if c.etat in etats]

    @property
    def bloque(self) -> bool:
        return bool(self.fautifs()) and self.equipe.mode == "bloquer"


def verifier(
    equipe: Equipe,
    fichiers: list[str],
    auteur: Personne | None,
    approbateurs: list[Personne] = (),
    nom_auteur: str = "",
) -> Rapport:
    """`auteur=None` désigne un compte inconnu : il n'est propriétaire de rien."""
    # L'approbation de l'auteur ne change rien : s'il était propriétaire, c'est déjà permis.
    noms = {p.nom for p in approbateurs}
    constats = []
    for chemin in dict.fromkeys(map(normaliser, fichiers)):
        genre, domaine = equipe.situer(chemin)
        if genre != "domaine":
            constats.append(Constat(chemin, genre))
            continue
        proprietaires = {p.nom for p in equipe.proprietaires(domaine)}
        if auteur is not None and auteur.nom in proprietaires:
            etat = "permis"
        elif noms & proprietaires:
            etat = "approuve"
        else:
            etat = "hors_domaine"
        constats.append(Constat(chemin, etat, domaine))
    return Rapport(auteur.nom if auteur else (nom_auteur or "inconnu"), tuple(constats), equipe)


# --- Git local -------------------------------------------------------------


def _executer(*commande: str) -> str:
    try:
        r = subprocess.run(commande, capture_output=True, check=False)
    except FileNotFoundError:
        raise ErreurEquipage(f"commande introuvable : {commande[0]}") from None
    if r.returncode:
        detail = r.stderr.decode("utf-8", "replace").strip()
        raise ErreurEquipage(f"« {' '.join(commande[:4])} » a échoué : {detail}")
    return r.stdout.decode("utf-8", "surrogateescape")


def git(*args: str) -> str:
    return _executer("git", *args)


def noms_modifies(sortie: str) -> list[str]:
    """Lit `git diff --name-status -z` : un renommage compte pour ses deux chemins."""
    morceaux = sortie.split("\0")
    fichiers, i = [], 0
    while i < len(morceaux) and morceaux[i]:
        nombre = 2 if morceaux[i][0] in "RC" else 1
        fichiers += morceaux[i + 1 : i + 1 + nombre]
        i += 1 + nombre
    return fichiers


def fichiers_depuis(base: str) -> list[str]:
    if base.startswith("-"):
        raise ErreurEquipage("référence de base invalide")
    return noms_modifies(git("diff", "--name-status", "-z", "-M", f"{base}...HEAD", "--"))


def reference(nom: str) -> str | None:
    try:
        return git("rev-parse", "--verify", "--quiet", f"{nom}^{{commit}}").strip()
    except ErreurEquipage:
        return None


def fichiers_index() -> list[str]:
    """Fichiers prêts à être commités.

    Pendant une fusion, l'index contient aussi le travail déjà accepté de l'autre
    branche. On ne garde que ce qui diffère des deux parents : les conflits résolus.
    """
    options = ("--cached", "--name-status", "-z")
    fichiers = noms_modifies(git("diff", *options, "-M", "--"))
    if autre := reference("MERGE_HEAD"):
        changes = set(noms_modifies(git("diff", *options, "--no-renames", autre, "--")))
        fichiers = [f for f in fichiers if f in changes]
    return fichiers


def config_commit(ref: str) -> str | None:
    """equipe.yml tel qu'il est dans un commit, ou None s'il n'y existe pas."""
    if ref.startswith("-") or not reference(ref):
        raise ErreurEquipage(f"référence Git inconnue : {ref}")
    if not git("ls-tree", "--name-only", ref, "--", ":/equipe.yml").strip():
        return None
    return git("show", f"{ref}:equipe.yml")


# --- Pull request GitHub ---------------------------------------------------


def _api(chemin: str, *options: str) -> str:
    return _executer("gh", "api", *options, chemin)


def _pages(chemin: str) -> list[dict]:
    return [x for page in json.loads(_api(chemin, "--paginate", "--slurp")) for x in page]


def approbations(revues: list[dict], tete: str) -> list[str]:
    """Comptes dont la dernière décision est une approbation du commit de tête.

    Une approbation donnée avant un nouveau commit ne compte plus. Un simple
    commentaire ne change pas la décision précédente.
    """
    derniere: dict[str, dict] = {}
    for revue in sorted(revues, key=lambda r: r.get("submitted_at") or ""):
        if revue["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED") and revue.get("user"):
            derniere[revue["user"]["login"]] = revue
    return [
        login
        for login, r in derniere.items()
        if r["state"] == "APPROVED" and r.get("commit_id") == tete
    ]


@dataclass(frozen=True)
class DonneesPR:
    auteur: str
    base: str
    fichiers: list[str]
    approbateurs: list[str]


def lire_pr(depot: str, numero: int) -> DonneesPR:
    racine = f"repos/{depot}/pulls/{numero}"
    pr = json.loads(_api(racine))
    fichiers = _pages(f"{racine}/files?per_page=100")
    if len(fichiers) != pr["changed_files"]:
        raise ErreurEquipage(
            f"GitHub n'a listé que {len(fichiers)} fichiers sur {pr['changed_files']} : "
            "vérification impossible, découper la PR"
        )
    noms = []
    for f in fichiers:
        noms.append(f["filename"])
        if f.get("previous_filename"):
            noms.append(f["previous_filename"])
    revues = _pages(f"{racine}/reviews?per_page=100")
    return DonneesPR(
        (pr["user"] or {}).get("login", "ghost"), pr["base"]["ref"], noms, approbations(revues, pr["head"]["sha"])
    )


def config_github(depot: str, ref: str) -> str:
    chemin = f"repos/{depot}/contents/equipe.yml?ref={quote(ref, safe='')}"
    return _api(chemin, "-H", "Accept: application/vnd.github.raw+json")
