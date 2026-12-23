# Équipage

Équipage aide une équipe de 2 à 6 personnes, chacune avec ses propres agents de programmation, à travailler dans le même dépôt. Un fichier `equipe.yml` dit qui possède quoi et avec quelles ressources. L'outil en tire deux choses :

- **une protection des domaines** : une modification hors du domaine de son auteur est signalée, puis bloquée tant que le propriétaire ne l'a pas approuvée ;
- **une répartition des issues** selon les spécialités, les jetons, le temps et les priorités.

Il complète [Multica](https://github.com/multica-ai/multica) et GitHub, mais fonctionne aussi sans Multica. Ce projet est indépendant : il n'est ni affilié à Multica ni approuvé par ses auteurs.

*English: a small CLI and GitHub Action that keeps each teammate's coding agents inside their own area of a repository, and assigns issues by skill, token budget and available time.*

> **État : prototype 0.2.** Les échanges avec Multica ont été essayés sur un vrai serveur local, compilé depuis ses sources du 22 décembre 2026, avec des agents simulés. L'outil n'a pas encore servi à une vraie équipe et la GitHub Action n'a pas encore tourné sur GitHub.

## Lacunes visées

Constats faits sur le code et la documentation de Multica le 22 décembre 2026.

| Dans Multica | Avec Équipage |
| --- | --- |
| Aucune règle ne limite un agent à certains dossiers | `CODEOWNERS` généré, vérification avant commit et dans les pull requests |
| Pas de budget de jetons par membre ([#7536](https://github.com/multica-ai/multica/issues/7536)) | Budgets pris en compte pour répartir, puis dépassements signalés par `equipage suivi`. Rien n'arrête un agent en cours |
| Pas de répartition selon le temps et les spécialités de chacun | Répartition calculée, avec une ligne de coupe annoncée d'avance |
| Une demande vers le domaine d'un autre reste informelle | Demande structurée : besoin, contrat proposé, décision du propriétaire |

## Installation

Python 3.10 ou plus récent.

```bash
git clone https://github.com/pierreduh/team-workflow
pip install ./team-workflow
```

## Démarrer

Dans votre projet :

```bash
equipage init                 # crée equipe.yml, issues.yml et le workflow GitHub
# adapter equipe.yml, puis :
equipage valider issues.yml
equipage codeowners           # écrit .github/CODEOWNERS
equipage crochet --moi alice  # chaque personne, une fois, dans son clone
```

Extrait de `equipe.yml` :

```yaml
domaines:
  serveur:
    chemins: [/apps/api/]
personnes:
  bruno:
    github: bruno-exemple
    domaines: [serveur]      # il en est propriétaire
    renfort: [donnees]       # il peut aider ici, avec l'accord du propriétaire
    heures: 8                # temps humain disponible
    agents:
      - {nom: codex-bruno, modele: Codex, jetons: 5M, niveau: 2}
```

## Protéger les domaines

```console
$ equipage verifier --auteur alice apps/web/page.tsx apps/api/routes.py
**Équipage : bloqué.** 1 fichier(s) hors du domaine de alice.

- **serveur**, propriétaire : bruno (@bruno-exemple)
  - `apps/api/routes.py`
```

La même règle s'applique à trois endroits :

1. **Avant le commit**, par le crochet Git, avec les règles du dernier commit. Il agit aussi dans les worktrees des agents. `git commit --no-verify` le contourne : c'est un rappel rapide, pas une barrière.
2. **Dans la pull request**, par la GitHub Action. Elle lit `equipe.yml` sur la branche de base : une PR ne peut donc pas élargir ses propres droits. Une approbation compte seulement si elle porte sur le dernier commit.
3. **À la fusion**, par GitHub, si la branche est protégée.

Le troisième point est le seul qui bloque vraiment. Dans les réglages du dépôt, protégez `main` et exigez la revue des *Code Owners* ainsi que la vérification `domaines`. La disponibilité de ces réglages pour un dépôt privé dépend de votre forfait GitHub. Si un ancien échec reste affiché après une approbation, relancez la vérification.

Quand un agent a besoin d'un changement ailleurs :

```bash
equipage demande serveur --de alice --titre "Champ avatar" \
  --besoin "Le profil doit afficher une photo." --contrat contrat.md
```

La commande affiche la demande. `--ouvrir github` ou `--ouvrir multica` crée l'issue. `equipage consignes --pour alice` produit aussi un bloc pour `AGENTS.md` ; il aide l'agent, mais ne le contraint pas.

## Répartir les issues

```console
$ equipage repartir issues.yml
  1. BD-1    Schéma des comptes et des sessions   -> bruno / codex-bruno   [renfort]
  2. API-1   Contrat et routes de connexion       -> bruno / claude-bruno
  3. WEB-1   Écran de connexion                   -> alice / claude-alice
  ...
Sous la ligne de coupe
  API-2      Exportation en CSV    plus assez de temps ou de jetons
```

(Sortie abrégée.) Trois objectifs sont optimisés dans cet ordre :

1. respecter les priorités : une issue n'est jamais sacrifiée pour une autre moins prioritaire ;
2. limiter les renforts hors spécialité ;
3. alléger la personne la plus occupée.

Le [modèle mathématique](docs/modele.md) précise les hypothèses. Les estimations d'heures et de jetons sont les vôtres : un plan optimal avec de mauvaises estimations reste un mauvais plan.

## Avec Multica

```bash
equipage multica issues.yml              # aperçu, ne crée rien
equipage multica issues.yml --executer   # crée les issues sans lancer d'agent
equipage lancer                          # après relecture : démarre les issues prêtes
equipage suivi issues.yml                # jetons consommés contre budget
```

L'outil appelle la commande `multica`, déjà installée et connectée. Il transmet les priorités, les dépendances et l'agent choisi. Quand une issue se termine, Multica lance celles qui l'attendaient.

- Tous les agents sont vérifiés avant la première création. Si une création échoue ensuite, relancer la commande reprend où elle s'est arrêtée.
- La correspondance est gardée dans `.equipage-multica.json`. Ajoutez-la au dépôt si plusieurs personnes doivent lancer ou suivre les issues.
- Le suivi compte l'entrée, la sortie et l'écriture de cache. Il affiche à part les lectures de cache. Il renvoie le code 1 en cas de dépassement.

**À savoir :** dans un espace Multica récent, créer une issue assignée au statut `backlog` démarre l'agent. C'est pourquoi Équipage utilise `--no-start`.

## Limites

- Équipage contrôle les **chemins**, pas le sens du code. Deux changements permis peuvent rester incompatibles : il faut des tests.
- Ce n'est pas un bac à sable. Un agent garde les accès de la machine où il tourne.
- Les pull requests d'un robot partagé doivent être rattachées à une personne (clé `comptes`). Sinon, l'auteur est inconnu et n'a aucun domaine.
- L'Action se fie à l'auteur de la pull request. Si une autre personne y pousse des commits, ils comptent comme les siens.
- Un fichier sans propriétaire est signalé, mais permis. Écrire `orphelins: bloquer` pour tout couvrir.
- Les motifs acceptés sont ceux de `CODEOWNERS`, sans espaces.
- L'hypothèse de départ, que des domaines imposés aident une équipe humaine, reste à tester.

## D'où vient l'idée

- Un ordre de priorité et une règle de coupe font passer un leader de 38 % à 95 % du meilleur plan, dans un scénario simulé ([Paliskara et al., 2026](https://arxiv.org/abs/2610.00583)).
- Des rôles donnés seulement par consigne ne produisent pas le processus voulu de façon fiable ([Granitzer et al., 2026](https://arxiv.org/abs/2611.00689)).
- Connaître l'exigence de l'autre aide plus qu'une simple messagerie ([Mediratta et al., 2026](https://arxiv.org/abs/2611.00314)).

Ces études n'évaluent pas Équipage.

## Développer

```bash
pip install -e ".[dev]"
pytest
```

La répartition est comparée à une énumération complète sur 120 petits cas aléatoires, et la lecture des motifs à celle de Git. D'autres tests abîment les fichiers au hasard, renomment, fusionnent et tentent de contourner les règles dans de vrais dépôts Git.

Licence [MIT](LICENSE).
