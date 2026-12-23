# Changements

## 0.2.0

Corrections trouvées en attaquant la version 0.1 et en l'essayant sur un vrai serveur Multica.

- **Contournement fermé :** `apps/web/../api/x.py`, `./apps/api/x.py` ou `Apps/API/x.py` échappaient au contrôle.
- **Agents lancés trop tôt :** au statut `backlog`, Multica démarrait quand même l'agent assigné.
- **Règles modifiables :** le crochet lisait `equipe.yml` en cours de modification ; il lit maintenant celui du dernier commit.
- **Fausse alerte :** terminer une fusion reprochait à l'auteur le travail des autres.
- Un agent absent de Multica est signalé avant toute création.
- Les commandes fonctionnent depuis un sous-dossier. Les identifiants numériques sont acceptés.
- Nouveau : `equipage lancer`, `equipage suivi` et le réglage `orphelins`.
- La GitHub Action n'installe plus le solveur.
- Retiré : l'option `--config`. Le fichier est toujours `equipe.yml`, à la racine, donc toujours protégé.

## 0.1.0

Première version.
