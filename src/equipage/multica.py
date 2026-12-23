"""Échanges avec Multica, par sa ligne de commande `multica`."""

from __future__ import annotations

import json
import shlex
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import ErreurEquipage
from .config import Equipe, Issue
from .sorties import description_issue, jetons

if TYPE_CHECKING:
    from .repartition import Affectation, Plan

PRIORITES = {1: "urgent", 2: "high", 3: "medium"}


class IntrouvableMultica(ErreurEquipage):
    pass


def _appeler(*args: str, entree: str | None = None) -> Any:
    try:
        r = subprocess.run(
            ["multica", *args], input=entree, capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
    except FileNotFoundError:
        raise ErreurEquipage("la commande « multica » n'est pas installée") from None
    if r.returncode:
        genre = IntrouvableMultica if "not found" in r.stderr else ErreurEquipage
        raise genre(f"Multica a refusé « {' '.join(args[:2])} » : {r.stderr.strip()}")
    try:
        return json.loads(r.stdout)
    except ValueError:
        raise ErreurEquipage(f"réponse illisible de « multica {' '.join(args[:2])} »") from None


def lire_journal(chemin: Path) -> dict[str, str]:
    if not chemin.exists():
        return {}
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
    except ValueError:
        donnees = None
    if not isinstance(donnees, dict) or not all(isinstance(v, str) for v in donnees.values()):
        raise ErreurEquipage(f"journal illisible, à corriger ou supprimer : {chemin}")
    return donnees


def commande(a: Affectation, demarrer: bool, bloquantes: list[str]) -> list[str]:
    cmd = [
        "issue", "create",
        "--title", f"[{a.issue.id}] {a.issue.titre}",
        "--priority", PRIORITES.get(a.issue.priorite, "low"),
        "--status", "todo" if demarrer else "backlog",
    ]
    if not demarrer:
        # Le statut « backlog » ne suffit pas : à la création, Multica lance l'agent assigné.
        cmd.append("--no-start")
    if a.agent.multica:
        cmd += ["--assignee", a.agent.multica]
    for b in bloquantes:
        cmd += ["--blocked-by", b]
    return cmd


def apercu(plan: Plan, equipe: Equipe, demarrer: bool) -> str:
    """Script lisible. Les identifiants Multica n'existent qu'à l'exécution."""
    blocs = []
    for a in plan.affectations:
        cmd = ["multica", *commande(a, demarrer, [f"<{b}>" for b in a.issue.apres])]
        cmd += ["--description", description_issue(a.issue, equipe)]
        blocs.append(shlex.join(cmd))
    return "\n\n".join(blocs) + "\n"


def agents_multica() -> dict[str, str]:
    """Nom exact -> identifiant. Un nom porté par deux agents est écarté."""
    vus: dict[str, list[str]] = {}
    for a in _appeler("agent", "list", "--output", "json"):
        vus.setdefault(a["name"], []).append(a["id"])
    return {nom: ids[0] for nom, ids in vus.items() if len(ids) == 1}


def executer(plan: Plan, equipe: Equipe, demarrer: bool, journal: Path) -> dict[str, str]:
    """Crée les issues. Le journal évite les doublons si on relance après une erreur."""
    crees = lire_journal(journal)
    a_creer = [a for a in plan.affectations if a.issue.id not in crees]
    if a_creer:
        # Tout vérifier avant de créer quoi que ce soit.
        connus = agents_multica()
        absents = sorted({a.agent.multica for a in a_creer if a.agent.multica} - connus.keys())
        if absents:
            raise ErreurEquipage(
                f"agents absents de Multica, ou nom en double : {', '.join(absents)}. Rien n'a été créé"
            )
    for a in a_creer:
        cmd = commande(a, demarrer, [crees[b] for b in a.issue.apres])
        if a.agent.multica:  # l'identifiant évite la recherche approximative de --assignee
            i = cmd.index("--assignee")
            cmd[i : i + 2] = ["--assignee-id", connus[a.agent.multica]]
        cmd += ["--description-stdin", "--output", "json"]
        reponse = _appeler(*cmd, entree=description_issue(a.issue, equipe))
        if not isinstance(reponse, dict) or not isinstance(reponse.get("id"), str):
            raise ErreurEquipage(f"réponse inattendue pour {a.issue.id} ; l'issue existe peut-être déjà")
        crees[a.issue.id] = reponse["id"]
        journal.write_text(json.dumps(crees, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return crees


def _journal_rempli(journal: Path) -> dict[str, str]:
    crees = lire_journal(journal)
    if not crees:
        raise ErreurEquipage(f"{journal} est absent ou vide : lancer d'abord « equipage multica --executer »")
    return crees


def lancer(journal: Path) -> list[str]:
    """Démarre les issues prêtes. Multica enchaîne les suivantes quand leurs dépendances finissent.

    Passer une issue de « backlog » à « todo » ne suffit pas toujours : selon les
    réglages de l'espace, « backlog » n'est pas un statut d'attente. Réassigner
    l'agent démarre dans tous les cas. On garde l'agent inscrit dans Multica, au cas
    où l'équipe l'aurait changé. Relancer la commande ne redémarre rien.
    """
    etats = []
    for nom, ident in _journal_rempli(journal).items():
        try:
            etats.append((nom, ident, _appeler("issue", "get", ident, "--output", "json")))
        except IntrouvableMultica:
            continue
    lances = []
    # Les issues en attente d'abord, pour qu'elles partent seules quand leur tour vient.
    for nom, ident, etat in sorted(etats, key=lambda e: not e[2].get("blocked_count")):
        if etat.get("assignee_type") != "agent" or etat.get("status") not in ("backlog", "todo"):
            continue
        if etat["status"] == "backlog":
            _appeler("issue", "status", ident, "todo", "--no-start", "--output", "json")
        if etat.get("blocked_count") or _appeler("issue", "runs", ident, "--output", "json"):
            continue
        _appeler("issue", "assign", ident, "--unassign", "--output", "json")
        _appeler("issue", "assign", ident, "--to-id", etat["assignee_id"], "--output", "json")
        lances.append(nom)
    return lances


def suivi(issues: list[Issue], journal: Path) -> tuple[str, bool]:
    """Compare les jetons consommés dans Multica au budget de chaque issue.

    On compte l'entrée, la sortie et l'écriture de cache. Les lectures de cache,
    souvent énormes et peu coûteuses, sont affichées à part.
    """
    crees = _journal_rempli(journal)
    lignes, depasse, incomplet = [], False, False
    for issue in issues:
        if issue.id not in crees:
            continue
        try:
            u = _appeler("issue", "usage", crees[issue.id], "--output", "json")
        except IntrouvableMultica:
            lignes.append(f"{'?':<8}{issue.id:<10} introuvable dans Multica (supprimée ?)")
            continue
        utilise = sum(int(u.get(f"total_{c}_tokens") or 0) for c in ("input", "output", "cache_write"))
        lus = int(u.get("total_cache_read_tokens") or 0)
        trop = utilise > issue.jetons_k * 1000
        depasse |= trop
        manquants = int(u.get("unreported_task_count") or 0)
        incomplet |= bool(manquants)
        part = f"{100 * utilise / (issue.jetons_k * 1000):.0f} %" if issue.jetons_k else "sans budget"
        lignes.append(
            f"{'DÉPASSÉ' if trop else 'ok':<8}{issue.id:<10}{jetons(round(utilise / 1000)):>9} sur "
            f"{jetons(issue.jetons_k):<8} ({part}), cache lu : {jetons(round(lus / 1000))}"
            + (f", {manquants} exécution(s) sans mesure" if manquants else "")
        )
    if incomplet:
        lignes.append("\nattention : des exécutions n'ont pas transmis leur consommation, le total réel est plus élevé")
    return "\n".join(lignes) + "\n", depasse
