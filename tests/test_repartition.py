"""Compare la répartition à une énumération complète sur de petits cas aléatoires."""

import itertools
import random

from equipage.config import Agent, Domaine, Equipe, Issue, Personne
from equipage.repartition import ordre, repartir


def _cas(graine):
    r = random.Random(graine)
    doms = ["d0", "d1", "d2"]
    personnes = {}
    for n, dom in enumerate(doms):
        agents = tuple(
            Agent(f"a{n}{k}", f"p{n}", r.randint(2, 9), niveau=r.randint(1, 2)) for k in range(r.randint(1, 2))
        )
        renfort = tuple(d for d in doms if d != dom and r.random() < 0.4)
        personnes[f"p{n}"] = Personne(f"p{n}", f"g{n}", (dom,), renfort, r.randint(3, 12), agents)
    equipe = Equipe({d: Domaine(d, (f"/{d}/",)) for d in doms}, personnes, "p0")
    issues = []
    for i in range(r.randint(1, 6)):
        apres = tuple(f"i{j}" for j in range(i) if r.random() < 0.25)
        issues.append(
            Issue(f"i{i}", "t", r.choice(doms), r.randint(1, 3), r.randint(0, 6), r.randint(0, 5), r.randint(1, 2), apres)
        )
    r.shuffle(issues)
    return equipe, issues


def _enumerer(equipe, issues):
    """Meilleur (issues retenues dans l'ordre, renforts, charge max) par force brute."""
    agents = [a for p in equipe.personnes.values() for a in p.agents]
    rang = ordre(issues)
    meilleur = None
    for choix in itertools.product([None, *agents], repeat=len(rang)):
        pris = {i.id for i, a in zip(rang, choix) if a}
        ok = all(a is None or set(i.apres) <= pris for i, a in zip(rang, choix))
        renforts = 0
        for i, a in zip(rang, choix):
            if a:
                p = equipe.personnes[a.personne]
                ok = ok and a.niveau >= i.niveau and i.domaine in (*p.domaines, *p.renfort)
                renforts += i.domaine not in p.domaines
        for a in agents:
            ok = ok and sum(i.jetons_k for i, b in zip(rang, choix) if b is a) <= a.jetons_k
        charge = 0.0
        for p in equipe.personnes.values():
            q = sum(i.quarts for i, b in zip(rang, choix) if b and b.personne == p.nom)
            ok = ok and q <= p.quarts
            charge = max(charge, q / p.quarts)
        if ok:
            cle = (tuple(a is None for a in choix), renforts, round(charge, 9))
            meilleur = cle if meilleur is None else min(meilleur, cle)
    return meilleur


def test_optimal_contre_enumeration():
    coupes = renforts = 0
    for graine in range(120):
        equipe, issues = _cas(graine)
        plan = repartir(issues, equipe)
        pris = {a.issue.id: a for a in plan.affectations}
        charge = max(u / t for u, t in plan.charge(equipe).values())
        obtenu = (
            tuple(i.id not in pris for i in ordre(issues)),
            sum(a.renfort for a in plan.affectations),
            round(charge, 9),
        )
        assert obtenu == _enumerer(equipe, issues), graine
        assert len(pris) + len(plan.coupees) == len(issues)
        coupes += len(plan.coupees)
        renforts += obtenu[1]
    assert coupes > 50 and renforts > 20  # les cas exercent bien les deux mécanismes


def test_dependance_avant_et_priorite_heritee(equipe):
    def i(ident, prio, *apres):
        return Issue(ident, "t", "serveur", prio, 1, 1, 1, apres)

    issues = [i("tard", 3), i("urgent", 1, "socle"), i("moyen", 2), i("socle", 4)]
    assert [x.id for x in ordre(issues)] == ["socle", "urgent", "moyen", "tard"]


def test_exemple(equipe, issues):
    plan = repartir(issues, equipe)
    assert [i.id for i, _ in plan.coupees] == ["API-2"]
    assert sum(a.renfort for a in plan.affectations) == 2


def test_taille_realiste(equipe):
    """40 issues pour l'équipe d'exemple : le calcul doit rester interactif."""
    r = random.Random(1)
    issues = [
        Issue(f"i{n}", "t", r.choice(list(equipe.domaines)), r.randint(1, 4), r.randint(1, 5), r.randint(50, 500))
        for n in range(40)
    ]
    plan = repartir(issues, equipe)
    assert plan.affectations and plan.coupees
