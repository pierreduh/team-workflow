"""Lecture et validation de equipe.yml et de issues.yml."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import ErreurEquipage
from .chemins import compiler, correspond, valider_motif

GOUVERNANCE = "gouvernance"
MOTIFS_GOUVERNANCE = ("/equipe.yml", "/CODEOWNERS", "/docs/CODEOWNERS", "/.github/")
_LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})(?:\[bot\])?")
_NOM = re.compile(r"[\w][\w.-]*")


@dataclass(frozen=True)
class Agent:
    nom: str
    personne: str
    jetons_k: int  # milliers de jetons, arrondis vers le bas
    modele: str = ""
    niveau: int = 1
    multica: str = ""


@dataclass(frozen=True)
class Personne:
    nom: str
    github: str
    domaines: tuple[str, ...]
    renfort: tuple[str, ...]
    quarts: int  # quarts d'heure disponibles, arrondis vers le bas
    agents: tuple[Agent, ...]
    comptes: tuple[str, ...] = ()  # comptes de robots qui agissent pour elle
    multica: str = ""


@dataclass(frozen=True)
class Domaine:
    nom: str
    chemins: tuple[str, ...]
    description: str = ""


@dataclass(frozen=True)
class Equipe:
    domaines: dict[str, Domaine]
    personnes: dict[str, Personne]
    responsable: str
    partage: tuple[str, ...] = ()
    mode: str = "bloquer"
    orphelins: str = "avertir"
    avertissements: tuple[str, ...] = field(default=())

    def proprietaires(self, domaine: str) -> list[Personne]:
        if domaine == GOUVERNANCE:
            return [self.personnes[self.responsable]]
        return [p for p in self.personnes.values() if domaine in p.domaines]

    def regles(self) -> list[tuple[str, str | None]]:
        """Couples (motif, domaine), dans l'ordre : la dernière règle l'emporte."""
        regles: list[tuple[str, str | None]] = [
            (motif, d.nom) for d in self.domaines.values() for motif in d.chemins
        ]
        regles += [(motif, None) for motif in self.partage]
        regles += [(motif, GOUVERNANCE) for motif in MOTIFS_GOUVERNANCE]
        return regles

    def situer(self, chemin: str) -> tuple[str, str | None]:
        """Renvoie ("domaine", nom), ("partage", None) ou ("orphelin", None)."""
        for sans_casse in (False, True):
            trouve = None
            for motif, domaine in self.regles():
                if correspond(motif, chemin) or (
                    sans_casse and compiler(motif.casefold()).fullmatch(chemin.casefold())
                ):
                    trouve = ("domaine", domaine) if domaine else ("partage", None)
            # Deuxième passage : sur macOS et Windows, Apps/Api/ et apps/api/ sont le
            # même dossier. Une variante de casse ne doit pas échapper à son domaine.
            if trouve:
                return trouve
        return ("orphelin", None)

    def par_compte(self, login: str) -> Personne | None:
        cible = login.lstrip("@").casefold()
        for p in self.personnes.values():
            if cible in {c.casefold() for c in (p.github, *p.comptes)}:
                return p
        return None


@dataclass(frozen=True)
class Issue:
    id: str
    titre: str
    domaine: str
    priorite: int
    quarts: int  # arrondis vers le haut
    jetons_k: int  # arrondis vers le haut
    niveau: int = 1
    apres: tuple[str, ...] = ()
    description: str = ""
    criteres: tuple[str, ...] = ()


# --- outils de lecture -----------------------------------------------------


class _Chargeur(yaml.SafeLoader):
    """Refuse les clés répétées, que YAML écraserait en silence."""


def _objet(chargeur: _Chargeur, noeud: yaml.MappingNode) -> dict:
    vus = set()
    for cle, _ in noeud.value:
        nom = chargeur.construct_object(cle)
        if nom in vus:
            raise ErreurEquipage(f"clé répétée « {nom} » (ligne {cle.start_mark.line + 1})")
        vus.add(nom)
    return yaml.SafeLoader.construct_mapping(chargeur, noeud, deep=True)


_Chargeur.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _objet)


def _yaml(texte: str, source: str) -> dict[str, Any]:
    try:
        donnees = yaml.load(texte, Loader=_Chargeur)  # noqa: S506 (dérivé de SafeLoader)
    except ErreurEquipage as e:
        raise ErreurEquipage(f"{source} : {e}") from None
    except (yaml.YAMLError, TypeError) as e:
        raise ErreurEquipage(f"{source} : YAML illisible ({e})") from None
    if not isinstance(donnees, dict):
        raise ErreurEquipage(f"{source} : le fichier doit contenir des clés (« domaines: », etc.)")
    return donnees


def _cles(objet: Any, permises: set[str], ou: str) -> dict[str, Any]:
    if objet is None:
        return {}
    if not isinstance(objet, dict):
        raise ErreurEquipage(f"{ou} : un groupe de clés est attendu")
    inconnues = [str(c) for c in objet if c not in permises]
    if inconnues:
        raise ErreurEquipage(
            f"{ou} : clé inconnue « {inconnues[0]} » (permises : {', '.join(sorted(permises))})"
        )
    return objet


def _table(objet: Any, ou: str) -> dict[Any, Any]:
    if objet is not None and not isinstance(objet, dict):
        raise ErreurEquipage(f"{ou} : un groupe de clés est attendu")
    return objet or {}


def _liste(valeur: Any, ou: str) -> tuple[str, ...]:
    if valeur is None:
        return ()
    if isinstance(valeur, (str, int)) and not isinstance(valeur, bool):
        valeur = [valeur]
    if isinstance(valeur, list):  # un identifiant comme 12 est lu comme un nombre par YAML
        valeur = [str(v) if type(v) is int else v for v in valeur]
    if not isinstance(valeur, list) or not all(isinstance(v, str) for v in valeur):
        raise ErreurEquipage(f"{ou} : une liste de textes est attendue")
    return tuple(valeur)


def _nombre(valeur: Any, ou: str) -> float:
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)) or not math.isfinite(valeur):
        raise ErreurEquipage(f"{ou} : un nombre est attendu, reçu {valeur!r}")
    if valeur < 0:
        raise ErreurEquipage(f"{ou} : la valeur ne peut pas être négative")
    return float(valeur)


def _entier(valeur: Any, ou: str) -> int:
    n = _nombre(valeur, ou)
    if n != int(n) or n < 1:
        raise ErreurEquipage(f"{ou} : un entier supérieur ou égal à 1 est attendu")
    return int(n)


def lire_jetons(valeur: Any, ou: str) -> float:
    """Accepte 800000, « 800k » ou « 1.5M »."""
    if isinstance(valeur, str):
        m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*([kKmM])\s*", valeur)
        if not m:
            raise ErreurEquipage(f"{ou} : écrire par exemple 800000, 800k ou 1.5M")
        return float(m[1].replace(",", ".")) * (1e3 if m[2] in "kK" else 1e6)
    return _nombre(valeur, ou)


def _bas(x: float) -> int:
    return math.floor(x + 1e-9)


def _haut(x: float) -> int:
    return math.ceil(x - 1e-9)


# --- equipe.yml ------------------------------------------------------------


def lire_equipe(texte: str, source: str = "equipe.yml") -> Equipe:
    d = _cles(
        _yaml(texte, source),
        {"version", "mode", "orphelins", "responsable", "domaines", "personnes", "partage"},
        source,
    )
    if d.get("version") != 1:
        raise ErreurEquipage(f"{source} : « version: 1 » est attendu")
    mode = d.get("mode", "bloquer")
    if mode not in ("bloquer", "avertir"):
        raise ErreurEquipage(f"{source} : mode doit être « bloquer » ou « avertir »")

    orphelins = d.get("orphelins", "avertir")
    if orphelins not in ("bloquer", "avertir"):
        raise ErreurEquipage(f"{source} : orphelins doit être « bloquer » ou « avertir »")

    domaines: dict[str, Domaine] = {}
    for nom, brut in _table(d.get("domaines"), "domaines").items():
        ou = f"domaine « {nom} »"
        if not isinstance(nom, str) or not _NOM.fullmatch(nom):
            raise ErreurEquipage(f"{ou} : nom invalide")
        if nom == GOUVERNANCE:
            raise ErreurEquipage(f"{ou} : ce nom est réservé")
        brut = _cles(brut, {"chemins", "description"}, ou)
        chemins = _liste(brut.get("chemins"), f"{ou}, chemins")
        if not chemins:
            raise ErreurEquipage(f"{ou} : au moins un chemin est nécessaire")
        for motif in chemins:
            valider_motif(motif)
        domaines[nom] = Domaine(nom, chemins, str(brut.get("description") or ""))
    if not domaines:
        raise ErreurEquipage(f"{source} : aucun domaine")

    personnes: dict[str, Personne] = {}
    logins: dict[str, str] = {}
    agents_vus: set[str] = set()
    for nom, brut in _table(d.get("personnes"), "personnes").items():
        ou = f"personne « {nom} »"
        if not isinstance(nom, str) or not _NOM.fullmatch(nom):
            raise ErreurEquipage(f"{ou} : nom invalide")
        brut = _cles(
            brut, {"github", "comptes", "domaines", "renfort", "heures", "agents", "multica"}, ou
        )
        github = str(brut.get("github") or "").lstrip("@")
        comptes = tuple(c.lstrip("@") for c in _liste(brut.get("comptes"), f"{ou}, comptes"))
        for login in (github, *comptes):
            if not _LOGIN.fullmatch(login):
                raise ErreurEquipage(f"{ou} : compte GitHub invalide « {login} »")
            autre = logins.setdefault(login.casefold(), nom)
            if autre != nom:
                raise ErreurEquipage(f"{ou} : le compte « {login} » appartient déjà à « {autre} »")
        siens = _liste(brut.get("domaines"), f"{ou}, domaines")
        renfort = _liste(brut.get("renfort"), f"{ou}, renfort")
        for dom in (*siens, *renfort):
            if dom not in domaines:
                raise ErreurEquipage(f"{ou} : domaine inconnu « {dom} »")
        agents = []
        if not isinstance(brut.get("agents") or [], list):
            raise ErreurEquipage(f"{ou}, agents : une liste est attendue")
        for a in brut.get("agents") or []:
            a = _cles(a, {"nom", "modele", "jetons", "niveau", "multica"}, f"{ou}, agents")
            nom_agent = str(a.get("nom") or "")
            if not nom_agent or nom_agent in agents_vus:
                raise ErreurEquipage(f"{ou} : nom d'agent absent ou répété « {nom_agent} »")
            agents_vus.add(nom_agent)
            oa = f"agent « {nom_agent} »"
            agents.append(
                Agent(
                    nom_agent,
                    nom,
                    _bas(lire_jetons(a.get("jetons", 0), f"{oa}, jetons") / 1000),
                    str(a.get("modele") or ""),
                    _entier(a.get("niveau", 1), f"{oa}, niveau"),
                    str(a.get("multica") or ""),
                )
            )
        personnes[nom] = Personne(
            nom,
            github,
            siens,
            tuple(r for r in renfort if r not in siens),
            _bas(_nombre(brut.get("heures", 0), f"{ou}, heures") * 4),
            tuple(agents),
            comptes,
            str(brut.get("multica") or ""),
        )
    if not personnes:
        raise ErreurEquipage(f"{source} : aucune personne")

    responsable = d.get("responsable")
    if not isinstance(responsable, str) or responsable not in personnes:
        raise ErreurEquipage(f"{source} : « responsable » doit nommer une des personnes")
    partage = _liste(d.get("partage"), "partage")
    for motif in partage:
        valider_motif(motif)

    avertissements = []
    if not 2 <= len(personnes) <= 6:
        avertissements.append(f"{len(personnes)} personne(s) : l'outil vise les équipes de 2 à 6")
    equipe = Equipe(domaines, personnes, responsable, partage, mode, orphelins)
    for dom in domaines:
        if not equipe.proprietaires(dom):
            raise ErreurEquipage(f"domaine « {dom} » : aucune personne n'en est propriétaire")
    for p in personnes.values():
        if not p.agents:
            avertissements.append(f"« {p.nom} » n'a aucun agent : aucune issue ne lui sera confiée")
    return Equipe(domaines, personnes, responsable, partage, mode, orphelins, tuple(avertissements))


# --- issues.yml ------------------------------------------------------------


def lire_issues(texte: str, equipe: Equipe, source: str = "issues.yml") -> list[Issue]:
    d = _cles(_yaml(texte, source), {"issues"}, source)
    brutes = d.get("issues")
    if not isinstance(brutes, list) or not brutes:
        raise ErreurEquipage(f"{source} : « issues » doit être une liste non vide")
    issues: dict[str, Issue] = {}
    champs = {
        "id", "titre", "domaine", "priorite", "heures", "jetons", "niveau",
        "apres", "description", "criteres",
    }
    for i, b in enumerate(brutes, 1):
        b = _cles(b, champs, f"issue n° {i}")
        ident = str(b.get("id") or "")
        ou = f"issue « {ident or i} »"
        if not _NOM.fullmatch(ident) or ident in issues:
            raise ErreurEquipage(f"{ou} : identifiant absent, invalide ou répété")
        if not b.get("titre"):
            raise ErreurEquipage(f"{ou} : titre absent")
        if not isinstance(b.get("domaine"), str) or b["domaine"] not in equipe.domaines:
            raise ErreurEquipage(f"{ou} : domaine inconnu « {b.get('domaine')} »")
        for champ in ("priorite", "heures", "jetons"):
            if champ not in b:
                raise ErreurEquipage(f"{ou} : « {champ} » est obligatoire")
        issues[ident] = Issue(
            ident,
            str(b["titre"]),
            b["domaine"],
            _entier(b["priorite"], f"{ou}, priorite"),
            _haut(_nombre(b["heures"], f"{ou}, heures") * 4),
            _haut(lire_jetons(b["jetons"], f"{ou}, jetons") / 1000),
            _entier(b.get("niveau", 1), f"{ou}, niveau"),
            _liste(b.get("apres"), f"{ou}, apres"),
            str(b.get("description") or ""),
            _liste(b.get("criteres"), f"{ou}, criteres"),
        )
    for issue in issues.values():
        for avant in issue.apres:
            if avant not in issues:
                raise ErreurEquipage(f"issue « {issue.id} » : dépendance inconnue « {avant} »")
    _refuser_cycles(issues)
    return list(issues.values())


def _refuser_cycles(issues: dict[str, Issue]) -> None:
    restantes = {i.id: set(i.apres) for i in issues.values()}
    while restantes:
        libres = {i for i, avant in restantes.items() if not avant}
        if not libres:
            raise ErreurEquipage(
                "dépendances en boucle ou bloquées par une boucle : " + ", ".join(sorted(restantes))
            )
        restantes = {i: avant - libres for i, avant in restantes.items() if i not in libres}


def charger_equipe(chemin: str | Path) -> Equipe:
    return lire_equipe(_texte(chemin), str(chemin))


def charger_issues(chemin: str | Path, equipe: Equipe) -> list[Issue]:
    return lire_issues(_texte(chemin), equipe, str(chemin))


def _texte(chemin: str | Path) -> str:
    try:
        return Path(chemin).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise ErreurEquipage(f"impossible de lire {chemin} : {e}") from None
