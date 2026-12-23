"""Répartition des issues entre les agents de chaque personne.

Le modèle est décrit dans docs/modele.md. En bref, trois objectifs dans un ordre
strict, chacun résolu à l'optimum par un programme linéaire en nombres entiers :

1. retenir les issues dans l'ordre de priorité, sans jamais sacrifier une issue
   pour une autre moins prioritaire ;
2. confier le moins d'issues possible à des renforts ;
3. réduire la charge horaire relative de la personne la plus occupée.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from . import ErreurEquipage
from .config import Agent, Equipe, Issue

LIMITE_SECONDES = 60


@dataclass(frozen=True)
class Affectation:
    issue: Issue
    agent: Agent
    renfort: bool


@dataclass(frozen=True)
class Plan:
    affectations: tuple[Affectation, ...]  # dans l'ordre d'intégration
    coupees: tuple[tuple[Issue, str], ...]

    def charge(self, equipe: Equipe) -> dict[str, tuple[int, int]]:
        """Quarts d'heure utilisés et disponibles, par personne."""
        return {
            p.nom: (
                sum(a.issue.quarts for a in self.affectations if a.agent.personne == p.nom),
                p.quarts,
            )
            for p in equipe.personnes.values()
        }


def ordre(issues: list[Issue]) -> list[Issue]:
    """Ordre de priorité où chaque issue suit ses dépendances.

    Une dépendance hérite donc de la priorité de l'issue qui l'attend. À priorité
    égale, l'ordre du fichier tranche.
    """
    par_id = {i.id: i for i in issues}
    rang = {i.id: (i.priorite, n) for n, i in enumerate(issues)}
    sortie: list[Issue] = []
    vus: set[str] = set()
    for depart in sorted(par_id, key=rang.__getitem__):
        pile = [(depart, False)]
        while pile:
            ident, pret = pile.pop()
            if ident in vus:
                continue
            if pret:
                vus.add(ident)
                sortie.append(par_id[ident])
                continue
            pile.append((ident, True))
            avant = sorted(par_id[ident].apres, key=rang.__getitem__, reverse=True)
            pile += [(a, False) for a in avant if a not in vus]
    return sortie


def _admissible(issue: Issue, agent: Agent, equipe: Equipe) -> bool:
    p = equipe.personnes[agent.personne]
    return (
        issue.domaine in (*p.domaines, *p.renfort)
        and agent.niveau >= issue.niveau
        and issue.jetons_k <= agent.jetons_k
        and issue.quarts <= p.quarts
    )


class _Modele:
    """x[i, a] = 1 si l'issue i est confiée à l'agent a ; t = charge relative maximale."""

    def __init__(self, issues: list[Issue], equipe: Equipe):
        self.issues, self.equipe = issues, equipe
        self.agents = [a for p in equipe.personnes.values() for a in p.agents]
        self.paires = [
            (i, a)
            for i, issue in enumerate(issues)
            for a, agent in enumerate(self.agents)
            if _admissible(issue, agent, equipe)
        ]
        self.n = len(self.paires)
        self.renfort = np.array(
            [
                float(issues[i].domaine not in equipe.personnes[self.agents[a].personne].domaines)
                for i, a in self.paires
            ]
        )

    def resoudre(self, objectif: str, max_renforts: int | None = None) -> list[tuple[int, int]] | None:
        if not self.issues:
            return []
        if len({i for i, _ in self.paires}) < len(self.issues):
            return None
        n = self.n
        lignes, bas, haut = [], [], []

        def ajouter(coefs: np.ndarray, t: float, mini: float, maxi: float) -> None:
            lignes.append(np.append(coefs, t))
            bas.append(mini)
            haut.append(maxi)

        for i in range(len(self.issues)):
            ajouter(np.array([float(k == i) for k, _ in self.paires]), 0, 1, 1)
        for a, agent in enumerate(self.agents):
            coefs = [self.issues[i].jetons_k if b == a else 0.0 for i, b in self.paires]
            ajouter(np.array(coefs, float), 0, -np.inf, agent.jetons_k)
        for p in self.equipe.personnes.values():
            coefs = np.array(
                [
                    self.issues[i].quarts if self.agents[a].personne == p.nom else 0.0
                    for i, a in self.paires
                ],
                float,
            )
            ajouter(coefs, 0, -np.inf, p.quarts)
            if objectif == "equilibre" and p.quarts:
                ajouter(coefs / p.quarts, -1, -np.inf, 0)
        if max_renforts is not None:
            ajouter(self.renfort, 0, -np.inf, max_renforts)

        cout = np.zeros(n + 1)
        if objectif == "renforts":
            cout[:n] = self.renfort
        elif objectif == "equilibre":
            cout[n] = 1
        res = milp(
            cout,
            constraints=LinearConstraint(np.array(lignes), bas, haut),
            integrality=np.append(np.ones(n), 0),
            bounds=Bounds(np.zeros(n + 1), np.ones(n + 1)),
            options={"time_limit": LIMITE_SECONDES, "mip_rel_gap": 0},
        )
        if res.status == 2:
            return None
        if res.status != 0:
            raise ErreurEquipage(f"répartition non résolue à l'optimum : {res.message}")
        choix = [paire for paire, v in zip(self.paires, res.x[:n]) if v > 0.5]
        self._controler(choix)
        return choix

    def _controler(self, choix: list[tuple[int, int]]) -> None:
        """Revérifie la solution en entiers, sans se fier aux tolérances du solveur."""
        ok = sorted(i for i, _ in choix) == list(range(len(self.issues)))
        for a, agent in enumerate(self.agents):
            ok &= sum(self.issues[i].jetons_k for i, b in choix if b == a) <= agent.jetons_k
        for p in self.equipe.personnes.values():
            siens = [i for i, a in choix if self.agents[a].personne == p.nom]
            ok &= sum(self.issues[i].quarts for i in siens) <= p.quarts
        if not ok:
            raise ErreurEquipage("le solveur a rendu une solution non réalisable")


def _raison(issue: Issue, equipe: Equipe) -> str:
    agents = [a for p in equipe.personnes.values() for a in p.agents]
    candidats = [
        a
        for a in agents
        if issue.domaine in (*equipe.personnes[a.personne].domaines, *equipe.personnes[a.personne].renfort)
    ]
    if not candidats:
        return f"aucun agent ne couvre le domaine « {issue.domaine} »"
    if not any(a.niveau >= issue.niveau for a in candidats):
        return f"aucun agent du domaine n'a le niveau {issue.niveau}"
    if not any(_admissible(issue, a, equipe) for a in candidats):
        return "trop grosse pour le temps ou les jetons d'une seule personne : à découper"
    return "plus assez de temps ou de jetons après les issues plus prioritaires"


def repartir(issues: list[Issue], equipe: Equipe) -> Plan:
    retenues: list[Issue] = []
    coupees: list[tuple[Issue, str]] = []
    noms_coupes: set[str] = set()
    for issue in ordre(issues):
        bloquantes = [a for a in issue.apres if a in noms_coupes]
        if bloquantes:
            raison = "dépend d'une issue coupée : " + ", ".join(bloquantes)
        elif _Modele([*retenues, issue], equipe).resoudre("faisable") is not None:
            retenues.append(issue)
            continue
        else:
            raison = _raison(issue, equipe)
        coupees.append((issue, raison))
        noms_coupes.add(issue.id)

    modele = _Modele(retenues, equipe)
    minimum = modele.resoudre("renforts") or []
    renforts = sum(
        retenues[i].domaine not in equipe.personnes[modele.agents[a].personne].domaines
        for i, a in minimum
    )
    choix = dict(modele.resoudre("equilibre", renforts) or [])
    affectations = []
    for i, issue in enumerate(retenues):
        agent = modele.agents[choix[i]]
        en_renfort = issue.domaine not in equipe.personnes[agent.personne].domaines
        affectations.append(Affectation(issue, agent, en_renfort))
    return Plan(tuple(affectations), tuple(coupees))
