import random

import pytest
import yaml

from equipage import ErreurEquipage
from equipage.config import charger_equipe, lire_equipe, lire_issues, lire_jetons
from equipage.sorties import codeowners


def test_exemple_valide(equipe, issues):
    assert len(equipe.personnes) == 4 and len(issues) == 8
    assert equipe.avertissements == ()


@pytest.mark.parametrize(
    "avant, apres, message",
    [
        ("version: 1", "version: 2", "version"),
        ("mode: bloquer ", "mode: bloqeur ", "mode"),
        ("heures: 10 ", "heurs: 10 ", "clé inconnue"),
        ("domaines: [serveur]", "domaines: [servuer]", "domaine inconnu"),
        ("github: bruno-exemple", "github: Alice-Exemple", "appartient déjà"),
        ("nom: codex-bruno", "nom: claude-alice", "répété"),
        ("domaines: [donnees]", "domaines: []", "aucune personne"),
        ("responsable: dana", "responsable: zoe", "responsable"),
        ("  bruno:", "  alice:", "clé répétée"),
        ("jetons: 5M", "jetons: beaucoup", "jetons"),
        ("heures: 8", "heures: -8", "négative"),
        ("heures: 8", "heures: .nan", "nombre"),
    ],
)
def test_erreurs_claires(texte_equipe, avant, apres, message):
    assert avant in texte_equipe
    with pytest.raises(ErreurEquipage, match=message):
        lire_equipe(texte_equipe.replace(avant, apres, 1))


@pytest.mark.parametrize("texte", ["", "[]", "a: [", "version: 1\ndomaines: [x]", "{[a]: 1}"])
def test_yaml_invalide(texte):
    with pytest.raises(ErreurEquipage):
        lire_equipe(texte)


def test_jetons():
    assert lire_jetons("1.5M", "") == 1_500_000
    assert lire_jetons("800k", "") == 800_000
    assert lire_jetons(12, "") == 12


def _issue(ident, **autres):
    champs = {"titre": "t", "domaine": "serveur", "priorite": 1, "heures": 1, "jetons": 1000} | autres
    return f"  - id: {ident}\n" + "".join(f"    {c}: {v}\n" for c, v in champs.items())


def test_issues_boucle_et_inconnue(equipe):
    with pytest.raises(ErreurEquipage, match="boucle"):
        lire_issues("issues:\n" + _issue("A", apres="[B]") + _issue("B", apres="[A]"), equipe)
    with pytest.raises(ErreurEquipage, match="dépendance inconnue"):
        lire_issues("issues:\n" + _issue("A", apres="[Z]"), equipe)
    with pytest.raises(ErreurEquipage, match="domaine inconnu"):
        lire_issues("issues:\n" + _issue("A", domaine="gouvernance"), equipe)


def test_gouvernance_ne_se_contourne_pas(texte_equipe):
    """Même un domaine qui réclame tout ne prend pas equipe.yml ni les workflows."""
    e = lire_equipe(texte_equipe.replace("chemins: [/apps/web/]", 'chemins: ["*"]'))
    assert e.situer("equipe.yml") == ("domaine", "gouvernance")
    assert e.situer(".github/workflows/x.yml") == ("domaine", "gouvernance")
    assert codeowners(e).rstrip().endswith("/.github/ @dana-exemple")


def test_bom_crlf_et_identifiants_numeriques(texte_equipe, tmp_path):
    f = tmp_path / "equipe.yml"
    f.write_bytes(b"\xef\xbb\xbf" + texte_equipe.replace("\n", "\r\n").encode())
    e = charger_equipe(f)
    issues = lire_issues("issues:\n" + _issue(1) + _issue(2, apres="[1]") + _issue(3, apres=2), e)
    assert [i.apres for i in issues] == [(), ("1",), ("2",)]


def test_donnees_abimees_sans_trace(texte_equipe):
    """Un fichier abîmé donne une ErreurEquipage, jamais une autre exception."""
    r = random.Random(0)
    lignes = texte_equipe.splitlines()
    remplacements = ["", "x", "- a", "  - [1, {b: 2}]", "a: b: c", "null", "true: 1", "    agents: 3", "domaines: 2020-01-01"]
    for _ in range(400):
        copie = list(lignes)
        for _ in range(r.randint(1, 3)):
            copie[r.randrange(len(copie))] = r.choice(remplacements)
        try:
            equipe = lire_equipe("\n".join(copie))
            codeowners(equipe)
        except ErreurEquipage:
            pass


def test_issues_abimees_sans_trace(equipe):
    valeurs = [None, True, -1, 1.5, "x", [], {}, [[1]], "[", float("inf"), "2020-01-01"]
    base = {"id": "A", "titre": "t", "domaine": "serveur", "priorite": 1, "heures": 1, "jetons": 1,
            "niveau": 1, "apres": [], "criteres": [], "description": ""}
    for champ in base:
        for valeur in valeurs:
            try:
                lire_issues(yaml.safe_dump({"issues": [base | {champ: valeur}]}), equipe)
            except ErreurEquipage:
                pass
