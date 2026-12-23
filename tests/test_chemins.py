import itertools
import subprocess

import pytest

from equipage import ErreurEquipage
from equipage.chemins import correspond


@pytest.mark.parametrize(
    "motif, oui, non",
    [
        ("/apps/web/", ["apps/web/a.ts", "apps/web/x/y"], ["apps/webapp/a", "x/apps/web/a", "apps/web"]),
        ("/db", ["db", "db/a.sql"], ["dbx", "x/db"]),
        ("*.sql", ["a.sql", "x/y/a.sql"], ["a.sqlx"]),
        ("docs/*", ["docs/a.md"], ["docs/x/a.md", "x/docs/a.md"]),
        ("api/", ["api/a", "x/api/a"], ["api", "xapi/a"]),
        ("**/logs", ["logs", "a/logs/x", "a/b/logs"], ["a/logsx"]),
        ("/a/**/z", ["a/z", "a/b/z", "a/b/c/z"], ["a/bz"]),
        ("*", ["a", "x/y"], []),
    ],
)
def test_motifs(motif, oui, non):
    assert [c for c in oui if not correspond(motif, c)] == []
    assert [c for c in non if correspond(motif, c)] == []


@pytest.mark.parametrize("motif", ["", "/", "!a", "a b", "a[1]", "#x", "../a", "a//b", "a?"])
def test_motifs_refuses(motif):
    with pytest.raises(ErreurEquipage):
        correspond(motif, "a")


def test_accord_avec_git(tmp_path):
    """CODEOWNERS suit presque la syntaxe de .gitignore : Git sert donc d'arbitre.

    On écarte les motifs finissant par `/*`, seul cas couvert où GitHub diffère.
    """
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    noms = ["a", "b", "ab", "a.x"]
    chemins = ["/".join(p) for n in (1, 2, 3) for p in itertools.product(noms, repeat=n)]
    segments = ["a", "*", "**", "a*", "*.x"]
    motifs = set()
    for n in (1, 2, 3):
        for p in itertools.product(segments, repeat=n):
            if p[-1] in ("*", "**") and n > 1:
                continue
            for avant, apres in itertools.product(["", "/"], repeat=2):
                motifs.add(avant + "/".join(p) + apres)
    motifs -= {"/*", "/*/", "/**", "**", "**/", "/**/"}
    for motif in sorted(motifs):
        (tmp_path / ".gitignore").write_text(motif + "\n")
        sortie = subprocess.run(
            ["git", "-C", str(tmp_path), "check-ignore", "--no-index", "--stdin"],
            input="\n".join(chemins), capture_output=True, text=True,
        ).stdout.split()
        assert {c for c in chemins if correspond(motif, c)} == set(sortie), motif
