"""Motifs de chemins, avec la même lecture que le fichier CODEOWNERS de GitHub.

Le dernier motif qui correspond l'emporte. Les formes que CODEOWNERS n'accepte
pas (`!`, `[ ]`) ou qui sont ambiguës (espaces, `#`) sont refusées, pour que
`equipage verifier` et GitHub ne se contredisent pas.
"""

from __future__ import annotations

import posixpath
import re
from functools import lru_cache

from . import ErreurEquipage

_INTERDITS = re.compile(r"[\s#!\[\]\\?]")


def valider_motif(motif: str) -> None:
    if not isinstance(motif, str) or not motif.strip("/"):
        raise ErreurEquipage(f"motif de chemin vide ou invalide : {motif!r}")
    if _INTERDITS.search(motif):
        raise ErreurEquipage(
            f"motif {motif!r} : les espaces et les caractères # ! ? [ ] \\ ne sont pas acceptés"
        )
    if any(s in ("", ".", "..") for s in motif.strip("/").split("/")):
        raise ErreurEquipage(f"motif {motif!r} : segment vide, « . » ou « .. »")


def _segment(segment: str) -> str:
    return "".join("[^/]*" if c == "*" else re.escape(c) for c in re.sub(r"\*+", "*", segment))


@lru_cache(maxsize=None)
def compiler(motif: str) -> re.Pattern[str]:
    valider_motif(motif)
    dossier = motif.endswith("/")
    coeur = motif.rstrip("/")
    ancre = "/" in coeur  # une barre au début ou au milieu ancre le motif à la racine
    segments = coeur.lstrip("/").split("/")
    expr = "" if ancre else "(?:.*/)?"
    for i, segment in enumerate(segments):
        dernier = i == len(segments) - 1
        if segment == "**":
            expr += ".+" if dernier else "(?:.*/)?"
        else:
            expr += _segment(segment) + ("" if dernier else "/")
    if dossier:
        expr += "/.+"
    elif segments[-1] not in ("*", "**"):
        expr += "(?:/.*)?"  # un nom sans barre finale désigne aussi un dossier
    # `docs/*` ne vise que les fichiers directement dans docs/, comme sur GitHub.
    return re.compile(expr, re.DOTALL)


def correspond(motif: str, chemin: str) -> bool:
    return compiler(motif).fullmatch(chemin) is not None


def normaliser(chemin: str) -> str:
    """Chemin relatif à la racine du dépôt, sans `./` ni `..`."""
    propre = posixpath.normpath(chemin)
    if propre in (".", "..") or propre.startswith(("../", "/")):
        raise ErreurEquipage(f"chemin hors du dépôt : {chemin}")
    return propre
