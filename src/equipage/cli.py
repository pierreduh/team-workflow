"""Ligne de commande `equipage`."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from importlib import resources
from pathlib import Path

from . import ErreurEquipage, __version__
from . import multica, sorties
from . import verification as v
from .config import Equipe, Personne, charger_equipe, charger_issues, lire_equipe

FICHIER = "equipe.yml"
CROCHET = """#!/bin/sh
# Installé par `equipage crochet`. Refuse un commit hors du domaine de la personne.
if ! command -v equipage >/dev/null 2>&1; then
  echo "Équipage est introuvable : activer son environnement, ou l'installer avec pipx." >&2
  exit 1
fi
exec equipage verifier --index
"""


def _se_placer() -> Path:
    """Va à la racine du projet, pour qu'un sous-dossier donne le même résultat."""
    depart = Path.cwd()
    try:
        racine = Path(v.git("rev-parse", "--show-toplevel").strip())
    except ErreurEquipage:
        racine = next((d for d in (depart, *depart.parents) if (d / FICHIER).is_file()), depart)
    os.chdir(racine)
    return depart


def _relatif(chemin: str, depart: Path) -> str:
    """Chemin donné par l'utilisateur, ramené à la racine du dépôt."""
    return Path(os.path.relpath(os.path.normpath(depart / chemin), Path.cwd())).as_posix()


def _plan(args) -> tuple:
    from .repartition import repartir  # chargé ici : scipy est inutile aux autres commandes

    equipe = charger_equipe(FICHIER)
    issues = charger_issues(args.depart / args.issues, equipe)
    return repartir(issues, equipe), equipe


def _personne(equipe: Equipe, nom: str) -> Personne:
    p = equipe.personnes.get(nom) or equipe.par_compte(nom)
    if p is None:
        raise ErreurEquipage(f"personne inconnue « {nom} » (connues : {', '.join(equipe.personnes)})")
    return p


def _moi(equipe: Equipe, nom: str | None) -> Personne:
    if not nom:
        try:
            nom = v.git("config", "--get", "equipage.personne").strip()
        except ErreurEquipage:
            raise ErreurEquipage(
                "qui es-tu ? Utiliser --auteur NOM ou `git config equipage.personne NOM`"
            ) from None
    return _personne(equipe, nom)


def cmd_init(args) -> int:
    dossier = args.depart / args.dossier
    modeles = resources.files("equipage") / "modeles"
    for nom, cible in (
        ("equipe.yml", "equipe.yml"),
        ("issues.yml", "issues.yml"),
        ("equipage.yml", ".github/workflows/equipage.yml"),
    ):
        chemin = dossier / cible
        if chemin.exists():
            print(f"conservé  {cible} (existe déjà)")
            continue
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text((modeles / nom).read_text(encoding="utf-8"), encoding="utf-8")
        print(f"créé      {cible}")
    print("\nEnsuite : adapter equipe.yml, puis lancer « equipage valider ».")
    return 0


def cmd_valider(args) -> int:
    equipe = charger_equipe(FICHIER)
    for a in equipe.avertissements:
        print(f"attention : {a}")
    genere = Path(".github/CODEOWNERS")
    if genere.exists() and genere.read_text(encoding="utf-8") != sorties.codeowners(equipe):
        print("attention : .github/CODEOWNERS n'est pas à jour, lancer « equipage codeowners »")
    print(f"{FICHIER} : {len(equipe.personnes)} personnes, {len(equipe.domaines)} domaines, mode « {equipe.mode} »")
    if args.issues:
        print(f"{args.issues} : {len(charger_issues(args.depart / args.issues, equipe))} issues, dépendances sans boucle")
    return 0


def cmd_codeowners(args) -> int:
    texte = sorties.codeowners(charger_equipe(FICHIER))
    chemin = Path(args.sortie)
    if args.controler:
        if not chemin.exists() or chemin.read_text(encoding="utf-8") != texte:
            print(f"{chemin} n'est pas à jour : lancer « equipage codeowners »")
            return 1
        print(f"{chemin} est à jour")
        return 0
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte, encoding="utf-8")
    print(f"écrit : {chemin}")
    return 0


def cmd_verifier(args) -> int:
    if args.pr is not None:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.depot or ""):
            raise ErreurEquipage("--pr demande --depot PROPRIETAIRE/NOM")
        pr = v.lire_pr(args.depot, args.pr)
        # Les règles viennent de la branche de base : une PR ne peut pas changer les siennes.
        try:
            texte = v.config_github(args.depot, pr.base)
        except ErreurEquipage as e:
            if "HTTP 404" not in str(e):
                raise
            print(f"{FICHIER} n'existe pas encore sur la branche de base : rien à vérifier.")
            return 0
        equipe = lire_equipe(texte, f"{FICHIER} (base)")
        auteur, nom, fichiers = equipe.par_compte(pr.auteur), pr.auteur, pr.fichiers
        approb = [p for login in pr.approbateurs if (p := equipe.par_compte(login))]
    else:
        # --base et --index lisent les règles déjà acceptées, pas celles en cours de modification.
        ref = args.base or ("HEAD" if args.index else None)
        if ref == "HEAD" and not v.reference("HEAD"):
            print("Premier commit du dépôt : rien à vérifier.")
            return 0
        if ref:
            texte = v.config_commit(ref)
            if texte is None:
                print(f"{FICHIER} n'existe pas encore dans {ref} : rien à vérifier.")
                return 0
            equipe = lire_equipe(texte, f"{FICHIER} ({ref})")
            fichiers = v.fichiers_depuis(ref) if args.base else v.fichiers_index()
        else:
            if not args.fichiers:
                raise ErreurEquipage("rien à vérifier : donner des fichiers, --base, --index ou --pr")
            equipe = charger_equipe(FICHIER)
            fichiers = [_relatif(f, args.depart) for f in args.fichiers]
        auteur, nom = _moi(equipe, args.auteur), ""
        approb = [_personne(equipe, a) for a in args.approuve_par]
    r = v.verifier(equipe, fichiers, auteur, approb, nom)
    texte = sorties.rapport(r)
    print(texte, end="")
    if resume := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(resume, "a", encoding="utf-8") as f:
            f.write(texte)
    return 1 if r.bloque else 0


def cmd_crochet(args) -> int:
    p = _personne(charger_equipe(FICHIER), args.moi)
    chemin = Path(v.git("rev-parse", "--git-path", "hooks/pre-commit").strip())
    if chemin.exists() and chemin.read_text(encoding="utf-8", errors="replace") != CROCHET:
        raise ErreurEquipage(f"{chemin} existe déjà : y ajouter « equipage verifier --index »")
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(CROCHET, encoding="utf-8")
    chemin.chmod(0o755)
    v.git("config", "equipage.personne", p.nom)
    print(f"crochet installé pour {p.nom} : {chemin}")
    return 0


def cmd_consignes(args) -> int:
    equipe = charger_equipe(FICHIER)
    print(sorties.consignes(equipe, _personne(equipe, args.pour)), end="")
    return 0


def cmd_demande(args) -> int:
    equipe = charger_equipe(FICHIER)
    if args.domaine not in equipe.domaines:
        raise ErreurEquipage(f"domaine inconnu « {args.domaine} » (connus : {', '.join(equipe.domaines)})")
    de = _moi(equipe, args.de)
    contrat = (args.depart / args.contrat).read_text(encoding="utf-8") if args.contrat else ""
    try:
        commit = v.git("rev-parse", "--short=12", "HEAD").strip()
    except ErreurEquipage:
        commit = ""
    corps = sorties.demande(equipe, de, args.domaine, args.besoin, contrat, commit)
    titre = f"[{args.domaine}] {args.titre}"
    if not args.ouvrir:
        print(f"{titre}\n\n{corps}", end="")
        return 0
    proprietaires = equipe.proprietaires(args.domaine)
    if args.ouvrir == "github":
        cmd = ["gh", "issue", "create", "--title", titre, "--body-file", "-"]
        for p in proprietaires:
            cmd += ["--assignee", p.github]
    else:
        cmd = ["multica", "issue", "create", "--title", titre, "--status", "backlog", "--description-stdin"]
        if proprietaires[0].multica:
            cmd += ["--assignee", proprietaires[0].multica]
    try:
        return subprocess.run(cmd, input=corps, text=True, encoding="utf-8").returncode
    except FileNotFoundError:
        raise ErreurEquipage(f"la commande « {cmd[0]} » n'est pas installée") from None


def cmd_repartir(args) -> int:
    plan, equipe = _plan(args)
    if args.json:
        print(json.dumps(sorties.plan_json(plan), ensure_ascii=False, indent=2))
    else:
        print(sorties.plan_texte(plan, equipe), end="")
    return 0


def cmd_multica(args) -> int:
    plan, equipe = _plan(args)
    for a in dict.fromkeys(a.agent for a in plan.affectations):
        if not a.multica:
            print(f"attention : l'agent « {a.nom} » n'a pas de nom Multica, ses issues seront sans responsable", file=sys.stderr)
    if not args.executer:
        print(multica.apercu(plan, equipe, args.demarrer), end="")
        print("\n# Aperçu seulement. Ajouter --executer pour créer ces issues.")
        return 0
    crees = multica.executer(plan, equipe, args.demarrer, Path(args.journal))
    print(f"{len(crees)} issues dans Multica (correspondance : {args.journal})")
    if not args.demarrer:
        print("Aucun agent n'est lancé. Relire le plan, puis : equipage lancer")
    return 0


def cmd_lancer(args) -> int:
    lances = multica.lancer(Path(args.journal))
    print(f"Lancées : {', '.join(lances)}" if lances else "Rien à lancer : issues déjà parties ou en attente.")
    return 0


def cmd_suivi(args) -> int:
    issues = charger_issues(args.depart / args.issues, charger_equipe(FICHIER))
    texte, depasse = multica.suivi(issues, Path(args.journal))
    print(texte, end="")
    return 1 if depasse else 0


def analyseur() -> argparse.ArgumentParser:
    a = argparse.ArgumentParser(prog="equipage", description="Coordonner une équipe dont chaque membre pilote ses agents.")
    a.add_argument("--version", action="version", version=__version__)
    s = a.add_subparsers(dest="commande", required=True, metavar="COMMANDE")

    c = s.add_parser("init", help="crée des fichiers d'exemple à adapter")
    c.add_argument("dossier", nargs="?", default=".")
    c.set_defaults(f=cmd_init)

    c = s.add_parser("valider", help="vérifie equipe.yml et, au besoin, les issues")
    c.add_argument("issues", nargs="?")
    c.set_defaults(f=cmd_valider)

    c = s.add_parser("codeowners", help="produit le fichier CODEOWNERS de GitHub")
    c.add_argument("--sortie", default=".github/CODEOWNERS")
    c.add_argument("--controler", action="store_true", help="échoue si le fichier n'est pas à jour")
    c.set_defaults(f=cmd_codeowners)

    c = s.add_parser("verifier", help="signale les fichiers hors du domaine de l'auteur")
    c.add_argument("fichiers", nargs="*")
    g = c.add_mutually_exclusive_group()
    g.add_argument("--base", metavar="REF", help="compare HEAD à cette branche")
    g.add_argument("--index", action="store_true", help="vérifie les fichiers prêts à être commités")
    g.add_argument("--pr", type=int, metavar="N", help="vérifie une pull request (demande gh)")
    c.add_argument("--depot", help="PROPRIETAIRE/NOM, avec --pr")
    c.add_argument("--auteur", help="personne ou compte GitHub")
    c.add_argument("--approuve-par", action="append", default=[], metavar="NOM", help="simule une approbation")
    c.set_defaults(f=cmd_verifier)

    c = s.add_parser("crochet", help="installe la vérification avant chaque commit")
    c.add_argument("--moi", required=True, metavar="NOM")
    c.set_defaults(f=cmd_crochet)

    c = s.add_parser("consignes", help="produit le bloc à coller dans AGENTS.md")
    c.add_argument("--pour", required=True, metavar="NOM")
    c.set_defaults(f=cmd_consignes)

    c = s.add_parser("demande", help="prépare une demande au propriétaire d'un domaine")
    c.add_argument("domaine")
    c.add_argument("--de", metavar="NOM")
    c.add_argument("--titre", required=True)
    c.add_argument("--besoin", required=True)
    c.add_argument("--contrat", metavar="FICHIER", help="interface proposée, en Markdown")
    c.add_argument("--ouvrir", choices=["github", "multica"], help="crée l'issue au lieu de l'afficher")
    c.set_defaults(f=cmd_demande)

    c = s.add_parser("repartir", help="répartit les issues selon spécialités, jetons et temps")
    c.add_argument("issues")
    c.add_argument("--json", action="store_true")
    c.set_defaults(f=cmd_repartir)

    c = s.add_parser("multica", help="crée les issues réparties dans Multica (aperçu par défaut)")
    c.add_argument("issues")
    c.add_argument("--demarrer", action="store_true", help="lance aussitôt les agents des issues sans dépendance")
    c.add_argument("--executer", action="store_true")
    c.add_argument("--journal", default=".equipage-multica.json")
    c.set_defaults(f=cmd_multica)

    c = s.add_parser("lancer", help="démarre dans Multica les issues prêtes, après relecture du plan")
    c.add_argument("--journal", default=".equipage-multica.json")
    c.set_defaults(f=cmd_lancer)

    c = s.add_parser("suivi", help="compare les jetons consommés dans Multica au budget prévu")
    c.add_argument("issues")
    c.add_argument("--journal", default=".equipage-multica.json")
    c.set_defaults(f=cmd_suivi)
    return a


def main(argv: list[str] | None = None) -> int:
    for flux in (sys.stdout, sys.stderr):
        if hasattr(flux, "reconfigure"):
            flux.reconfigure(encoding="utf-8", errors="replace")
    args = analyseur().parse_args(argv)
    try:
        args.depart = _se_placer()
        return args.f(args)
    except (ErreurEquipage, OSError, UnicodeDecodeError) as e:
        print(f"erreur : {e}", file=sys.stderr)
        return 2
