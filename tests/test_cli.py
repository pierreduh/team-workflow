import json
import os
import sys

import pytest

from equipage.cli import main


@pytest.fixture
def projet(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0
    return tmp_path


def test_parcours(projet, capsys):
    assert main(["valider", "issues.yml"]) == 0
    assert main(["codeowners", "--controler"]) == 1
    assert main(["codeowners"]) == 0
    assert main(["codeowners", "--controler"]) == 0
    capsys.readouterr()
    assert main(["repartir", "issues.yml", "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)["affectations"]) == 7


def test_init_ne_remplace_rien(projet):
    (projet / "equipe.yml").write_text("à moi", encoding="utf-8")
    main(["init"])
    assert (projet / "equipe.yml").read_text(encoding="utf-8") == "à moi"


def test_demande(projet, capsys):
    (projet / "contrat.md").write_text("`avatar_url: string`", encoding="utf-8")
    assert main(["demande", "serveur", "--de", "alice", "--titre", "Avatar", "--besoin", "URL", "--contrat", "contrat.md"]) == 0
    s = capsys.readouterr().out
    assert "bruno-exemple" in s and "avatar_url" in s
    assert main(["demande", "rien", "--de", "alice", "--titre", "A", "--besoin", "B"]) == 2


@pytest.fixture
def faux_multica(projet, monkeypatch):
    """Imite la CLI Multica. Les réponses ont la forme observée sur un vrai serveur."""
    faux = projet / "multica"
    faux.write_text(
        f"""#!{sys.executable}
import json, pathlib, sys
a = sys.argv[1:]
if a[:2] == ["agent", "list"]:
    noms = json.loads(pathlib.Path("agents.json").read_text())
    print(json.dumps([{{"id": f"agent-{{n}}", "name": n}} for n in noms]))
elif a[:2] in (["issue", "get"], ["issue", "runs"]):
    e = json.loads(pathlib.Path("etats.json").read_text()).get(a[2])
    if e is None: sys.exit("The requested resource was not found.")
    print(json.dumps(e if a[1] == "get" else e["runs"]))
elif a[:2] in (["issue", "status"], ["issue", "assign"]):
    with open("actions.txt", "a") as f: print(*a[1:-2], file=f)
    print("{{}}")
elif a[:2] == ["issue", "usage"]:
    if a[2] == "absent": sys.exit("The requested resource was not found.")
    print(pathlib.Path("usage.json").read_text())
else:
    sys.stdin.read()
    j = pathlib.Path("appels.json"); e = json.loads(j.read_text()) if j.exists() else []
    if len(e) == 2 and not pathlib.Path("repare").exists(): sys.exit("panne")
    e.append(a); j.write_text(json.dumps(e)); print(json.dumps({{"id": f"uuid-{{len(e)}}"}}))
"""
    )
    faux.chmod(0o755)
    monkeypatch.setenv("PATH", f"{projet}{os.pathsep}{os.environ['PATH']}")
    (projet / "agents.json").write_text(
        json.dumps(["Claude Alice", "Codex Bruno", "Claude Bruno", "Cursor Chloe", "Claude Dana"])
    )
    return projet


def _appels(projet):
    return json.loads((projet / "appels.json").read_text())


def test_multica_reprend_sans_doublon(faux_multica):
    """La création échoue à la 3e issue ; relancer ne recrée pas les deux premières."""
    cmd = ["multica", "issues.yml", "--executer"]
    assert main(cmd) == 2
    (faux_multica / "repare").touch()
    assert main(cmd) == 0
    appels = _appels(faux_multica)
    assert len(appels) == 7
    api1 = next(a for a in appels if "[API-1]" in " ".join(a))
    assert api1[api1.index("--blocked-by") + 1] == "uuid-1"
    assert api1[api1.index("--assignee-id") + 1] == "agent-Claude Bruno"
    # Observé sur un vrai serveur : « backlog » seul ne retient pas l'agent assigné.
    assert all("--no-start" in a and a[a.index("--status") + 1] == "backlog" for a in appels)


def test_multica_demarrer(faux_multica):
    (faux_multica / "repare").touch()
    assert main(["multica", "issues.yml", "--executer", "--demarrer"]) == 0
    assert all("--no-start" not in a and a[a.index("--status") + 1] == "todo" for a in _appels(faux_multica))


@pytest.mark.parametrize("agents", [["Claude Alice"], ["Claude Alice", "Codex Bruno", "Codex Bruno", "Claude Bruno", "Cursor Chloe", "Claude Dana"]])
def test_multica_agent_absent_ou_ambigu(faux_multica, agents, capsys):
    (faux_multica / "agents.json").write_text(json.dumps(agents))
    assert main(["multica", "issues.yml", "--executer"]) == 2
    assert "Codex Bruno" in capsys.readouterr().err
    assert not (faux_multica / "appels.json").exists()


def test_suivi(faux_multica, capsys):
    assert main(["suivi", "issues.yml"]) == 2  # rien n'a encore été créé
    (faux_multica / ".equipage-multica.json").write_text('{"BD-1": "u1"}')
    usage = {"total_input_tokens": 100_000, "total_output_tokens": 500_000, "total_cache_write_tokens": 0,
             "total_cache_read_tokens": 9_000_000, "unreported_task_count": 0}
    (faux_multica / "usage.json").write_text(json.dumps(usage))
    assert main(["suivi", "issues.yml"]) == 0  # pile au budget de 600 k
    (faux_multica / "usage.json").write_text(json.dumps(usage | {"total_input_tokens": 100_001, "unreported_task_count": 2}))
    capsys.readouterr()
    assert main(["suivi", "issues.yml"]) == 1
    sortie = capsys.readouterr().out
    assert "DÉPASSÉ" in sortie and "2 exécution(s) sans mesure" in sortie


def test_suivi_issue_supprimee(faux_multica, capsys):
    (faux_multica / ".equipage-multica.json").write_text('{"BD-1": "absent"}')
    assert main(["suivi", "issues.yml"]) == 0
    assert "introuvable" in capsys.readouterr().out


def test_lancer(faux_multica, capsys):
    def etat(statut="backlog", bloquee=0, runs=(), genre="agent"):
        return {"status": statut, "blocked_count": bloquee, "runs": list(runs), "assignee_type": genre, "assignee_id": "ag"}

    etats = {
        "prete": etat(), "attente": etat(bloquee=1), "finie": etat("done"), "partie": etat("todo", runs=[{}]),
        "humaine": etat(genre="member"), "interrompue": etat("todo"),
    }
    (faux_multica / "etats.json").write_text(json.dumps(etats))
    (faux_multica / ".equipage-multica.json").write_text(json.dumps({n: n for n in [*etats, "supprimee"]}))
    assert main(["lancer"]) == 0
    assert "Lancées : prete, interrompue" in capsys.readouterr().out
    assert (faux_multica / "actions.txt").read_text().splitlines() == [
        "status attente todo --no-start",
        "status prete todo --no-start",
        "assign prete --unassign",
        "assign prete --to-id ag",
        "assign interrompue --unassign",
        "assign interrompue --to-id ag",
    ]


def test_codeowners_perime_signale(projet, capsys):
    main(["codeowners"])
    texte = (projet / "equipe.yml").read_text(encoding="utf-8")
    (projet / "equipe.yml").write_text(texte.replace("github: bruno-exemple", "github: bruno-2"), encoding="utf-8")
    capsys.readouterr()
    assert main(["valider"]) == 0
    assert "n'est pas à jour" in capsys.readouterr().out
