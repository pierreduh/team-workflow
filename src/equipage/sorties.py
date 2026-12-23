"""Textes produits par l'outil : CODEOWNERS, consignes, demandes, rapports."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .config import Equipe, Issue, Personne
from .verification import Rapport

if TYPE_CHECKING:  # évite de charger scipy pour une simple vérification
    from .repartition import Plan

ENTETE = "# Produit par `equipage codeowners` à partir de equipe.yml. Ne pas modifier à la main."


def heures(quarts: int) -> str:
    return f"{quarts / 4:g} h".replace(".", ",")


def jetons(milliers: int) -> str:
    return f"{milliers / 1000:g} M".replace(".", ",") if milliers >= 1000 else f"{milliers} k"


def codeowners(equipe: Equipe) -> str:
    lignes = [ENTETE, "# La dernière règle qui correspond l'emporte.", ""]
    precedent: str | None = ""
    for motif, domaine in equipe.regles():
        if domaine != precedent:
            lignes.append(f"# {domaine or 'fichiers partagés, sans propriétaire'}")
            precedent = domaine
        proprietaires = equipe.proprietaires(domaine) if domaine else []
        lignes.append(" ".join([motif, *(f"@{p.github}" for p in proprietaires)]))
    return "\n".join(lignes) + "\n"


def consignes(equipe: Equipe, personne: Personne) -> str:
    """Bloc à coller dans AGENTS.md ou CLAUDE.md. Une aide, pas une protection."""
    lignes = [
        "<!-- equipage:debut -->",
        "## Domaines de l'équipe",
        "",
        f"Tu travailles pour **{personne.nom}**.",
        "",
        "Tu peux modifier :",
        "",
    ]
    siens = [equipe.domaines[d] for d in personne.domaines]
    lignes += [f"- `{c}` ({d.nom})" for d in siens for c in d.chemins] or ["- aucun domaine attitré"]
    lignes += [f"- `{c}` (partagé)" for c in equipe.partage]
    lignes += ["", "Tu ne modifies pas les autres domaines :", ""]
    for d in equipe.domaines.values():
        if d.nom not in personne.domaines:
            noms = ", ".join(p.nom for p in equipe.proprietaires(d.nom))
            lignes.append(f"- {d.nom} ({', '.join(f'`{c}`' for c in d.chemins)}) : {noms}")
    lignes += [
        "",
        "Si tu as besoin d'un changement dans un autre domaine, n'y touche pas. Prépare une demande :",
        "",
        "```",
        f"equipage demande DOMAINE --de {personne.nom} --titre \"...\" --besoin \"...\"",
        "```",
        "<!-- equipage:fin -->",
    ]
    return "\n".join(lignes) + "\n"


def demande(
    equipe: Equipe, de: Personne, domaine: str, besoin: str, contrat: str = "", commit: str = ""
) -> str:
    proprietaires = ", ".join(f"{p.nom} (@{p.github})" for p in equipe.proprietaires(domaine))
    blocs = [
        f"**Demandé par :** {de.nom} (@{de.github})  \n**Domaine :** {domaine}  \n"
        f"**Propriétaire :** {proprietaires}",
        f"## Besoin\n\n{besoin.strip()}",
    ]
    if contrat.strip():
        blocs.append(f"## Contrat proposé\n\n{contrat.strip()}")
    blocs.append(
        "## Décision du propriétaire\n\n- [ ] Accepté tel quel\n- [ ] Accepté avec modifications\n- [ ] Refusé"
    )
    if commit:
        blocs.append(f"Rédigé à partir du commit `{commit}`.")
    return "\n\n".join(blocs) + "\n"


def rapport(r: Rapport) -> str:
    """Markdown lisible dans un terminal comme dans le résumé d'une GitHub Action."""
    hors = r.selon("hors_domaine")
    orphelins = [c.chemin for c in r.selon("orphelin")]
    approuves = [c.chemin for c in r.selon("approuve")]
    if not hors:
        verdict = "bloqué" if r.bloque else "fichiers sans propriétaire" if orphelins else "rien à signaler"
        lignes = [f"**Équipage : {verdict}** ({len(r.constats)} fichier(s), auteur : {r.auteur})"]
    else:
        verdict = "bloqué" if r.bloque else "avertissement"
        lignes = [
            f"**Équipage : {verdict}.** {len(hors)} fichier(s) hors du domaine de {r.auteur}.",
            "",
        ]
        for dom in dict.fromkeys(c.domaine for c in hors):
            noms = ", ".join(f"{p.nom} (@{p.github})" for p in r.equipe.proprietaires(dom))
            lignes.append(f"- **{dom}**, propriétaire : {noms}")
            lignes += [f"  - {_code(c.chemin)}" for c in hors if c.domaine == dom]
        lignes += [
            "",
            "Pour débloquer : obtenir l'approbation du propriétaire sur le dernier commit, "
            "ou retirer ces fichiers et préparer une demande avec `equipage demande`.",
        ]
    if approuves:
        lignes += ["", f"Approuvés par leur propriétaire : {', '.join(map(_code, approuves))}"]
    if orphelins:
        lignes += [
            "",
            f"Sans propriétaire dans equipe.yml, donc sans protection : {', '.join(map(_code, orphelins))}",
        ]
    return "\n".join(lignes) + "\n"


def _code(chemin: str) -> str:
    sain = "".join(c if c.isprintable() and c != "`" else "?" for c in chemin)
    return f"`{sain}`"


def plan_texte(plan: Plan, equipe: Equipe) -> str:
    lignes = ["Ordre d'intégration", ""]
    for n, a in enumerate(plan.affectations, 1):
        i = a.issue
        marque = "  [renfort]" if a.renfort else ""
        lignes.append(
            f"{n:>3}. {i.id:<10} {i.titre[:44]:<44} -> {a.agent.personne} / {a.agent.nom}"
            f"  ({heures(i.quarts)}, {jetons(i.jetons_k)}){marque}"
        )
    if not plan.affectations:
        lignes.append("  aucune issue retenue")
    lignes += ["", "Charge", ""]
    for p in equipe.personnes.values():
        utilise, total = plan.charge(equipe)[p.nom]
        part = f"{100 * utilise / total:.0f} %" if total else "indisponible"
        lignes.append(f"  {p.nom:<10} {heures(utilise)} sur {heures(total)} ({part})")
        for agent in p.agents:
            j = sum(a.issue.jetons_k for a in plan.affectations if a.agent.nom == agent.nom)
            lignes.append(f"    {agent.nom:<20} {jetons(j)} jetons sur {jetons(agent.jetons_k)}")
    if plan.coupees:
        lignes += ["", "Sous la ligne de coupe", ""]
        lignes += [f"  {i.id:<10} {i.titre[:44]:<44} {raison}" for i, raison in plan.coupees]
    return "\n".join(lignes) + "\n"


def plan_json(plan: Plan) -> dict:
    return {
        "affectations": [
            {
                "ordre": n,
                "issue": a.issue.id,
                "personne": a.agent.personne,
                "agent": a.agent.nom,
                "renfort": a.renfort,
            }
            for n, a in enumerate(plan.affectations, 1)
        ],
        "coupees": [{"issue": i.id, "raison": r} for i, r in plan.coupees],
    }


def description_issue(issue: Issue, equipe: Equipe) -> str:
    chemins = ", ".join(f"`{c}`" for c in equipe.domaines[issue.domaine].chemins)
    blocs = [issue.description.strip()] if issue.description.strip() else []
    blocs.append(f"**Domaine :** {issue.domaine} ({chemins}). Ne rien modifier ailleurs sans demande.")
    if issue.criteres:
        blocs.append("## Critères d'acceptation\n\n" + "\n".join(f"- [ ] {c}" for c in issue.criteres))
    blocs.append(f"Budget prévu : {heures(issue.quarts)} humaines, {jetons(issue.jetons_k)} jetons.")
    return "\n\n".join(blocs) + "\n"
