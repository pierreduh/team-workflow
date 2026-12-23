# Modèle de répartition

**Idée.** On parcourt les issues par ordre de priorité. On garde chacune si l'équipe peut encore tout absorber, sinon on la coupe. Parmi les répartitions qui réalisent ce choix, on prend celle qui demande le moins de renforts, puis celle qui soulage le plus la personne la plus occupée.

## Données

- $I$ : issues ; $P$ : personnes ; $A_p$ : agents de la personne $p$ ; $A = \bigcup_p A_p$.
- $h_i$, $j_i$ : temps humain et jetons estimés de l'issue $i$.
- $H_p$ : temps disponible de $p$ ; $J_a$ : jetons disponibles de l'agent $a$.
- $E \subseteq I \times A$ : paires admissibles. $(i,a) \in E$ si la personne de $a$ possède le domaine de $i$ ou s'y déclare en renfort, si le niveau de $a$ suffit, et si $i$ entre seule dans $H_p$ et $J_a$.
- $r_{ia} = 1$ si la paire est un renfort, 0 sinon.
- $D$ : couples $(k,i)$ où $i$ dépend de $k$ (graphe sans cycle, vérifié à la lecture).

Les heures sont comptées en quarts d'heure et les jetons en milliers. Les besoins sont arrondis vers le haut et les capacités vers le bas, donc un plan accepté respecte les valeurs saisies.

## Répartition réalisable

Pour un ensemble $S \subseteq I$, $X(S)$ est l'ensemble des $x \in \{0,1\}^{E}$ tels que

$$\sum_{a : (i,a) \in E} x_{ia} = 1 \quad \forall i \in S, \qquad x_{ia} = 0 \quad \forall i \notin S,$$

$$\sum_{i} j_i\, x_{ia} \le J_a \quad \forall a \in A, \qquad \sum_{a \in A_p} \sum_{i} h_i\, x_{ia} \le H_p \quad \forall p \in P.$$

$S$ est **réalisable** s'il est fermé pour les dépendances ($i \in S$ et $(k,i) \in D$ impliquent $k \in S$) et si $X(S) \neq \emptyset$.

## Étape 1 : ligne de coupe

Les issues sont mises dans un ordre total $i_1, \dots, i_n$ : par priorité, puis par position dans le fichier, en plaçant chaque dépendance avant l'issue qui l'attend. Une dépendance hérite donc de la priorité de son successeur le plus urgent.

On part de $S = \emptyset$. Pour $t = 1, \dots, n$, on ajoute $i_t$ à $S$ si $S \cup \{i_t\}$ est réalisable.

**Proposition.** L'ensemble obtenu est le maximum lexicographique, selon cet ordre, parmi les ensembles réalisables.

*Preuve.* Notons $S^*$ le maximum lexicographique et supposons que les deux choix coïncident sur $i_1, \dots, i_{t-1}$, avec $S = S^* \cap \{i_1,\dots,i_{t-1}\}$.

- Si l'algorithme ajoute $i_t$, alors $S \cup \{i_t\}$ est réalisable et coïncide avec $S^*$ avant $t$. Par maximalité lexicographique, $i_t \in S^*$.
- Si $i_t \in S^*$, alors $S^* \cap \{i_1,\dots,i_t\} = S \cup \{i_t\}$. Cet ensemble est fermé pour les dépendances, car elles précèdent toujours l'issue dans l'ordre. Il admet une répartition : on restreint celle de $S^*$, ce qui ne peut que réduire les charges, puisque $h, j \ge 0$. Il est donc réalisable et l'algorithme ajoute $i_t$.

Les deux choix coïncident donc en $t$, et on conclut par récurrence. $\square$

Une petite issue peut être gardée après la coupe d'une plus grosse : la règle interdit seulement de sacrifier une issue pour une autre placée après elle.

## Étapes 2 et 3

À $S$ fixé, on calcule $R^* = \min_{x \in X(S)} \sum_{(i,a)} r_{ia} x_{ia}$, puis

$$\min_{x \in X(S),\ T \ge 0} T \quad \text{s.c.} \quad \sum_{(i,a)} r_{ia} x_{ia} \le R^*, \qquad \sum_{a \in A_p} \sum_i h_i\, x_{ia} \le H_p\, T \quad \forall p : H_p > 0.$$

Seule la charge maximale est optimisée. Plusieurs plans peuvent être à égalité, et le solveur en choisit un.

## Résolution

Chaque test de réalisabilité et chaque étape est un programme linéaire en nombres entiers, résolu par HiGHS au moyen de `scipy.optimize.milp`. Il y a au plus $n + 2$ résolutions. Décider si $X(S)$ est vide est NP-difficile en général : avec une seule ressource et des agents identiques, on retrouve le *bin packing*. Le nombre d'issues d'une petite équipe reste modeste, et un test couvre 40 issues.

Chaque solution est revérifiée en arithmétique entière. Si une résolution dépasse 60 secondes, l'outil s'arrête avec une erreur plutôt que de présenter un plan non prouvé comme optimal.

## Hypothèses à garder en tête

- Les durées et les jetons sont connus d'avance. Il n'y a ni incertitude ni marge automatique.
- Le modèle vérifie des totaux, pas un calendrier : les dépendances fixent un ordre, mais les attentes ne sont pas calculées.
- Une issue est confiée à un seul agent.
- Le `niveau` d'un agent est un jugement de l'équipe, pas une mesure.
