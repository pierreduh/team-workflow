from importlib import resources

import pytest

from equipage.config import lire_equipe, lire_issues

MODELES = resources.files("equipage") / "modeles"


@pytest.fixture
def texte_equipe():
    return (MODELES / "equipe.yml").read_text(encoding="utf-8")


@pytest.fixture
def equipe(texte_equipe):
    return lire_equipe(texte_equipe)


@pytest.fixture
def issues(equipe):
    return lire_issues((MODELES / "issues.yml").read_text(encoding="utf-8"), equipe)
