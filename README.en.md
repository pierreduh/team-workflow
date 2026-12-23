# Teamworkflow

[Français](README.md) · English

*Team + work + flow: teamwork that keeps its workflow.*

**For hackathon teams and group projects where everyone codes with AI agents.**

Teamworkflow does two jobs for a team of 2 to 6 people sharing one repository:

- it keeps each person's agents in that person's part of the code;
- it splits the work according to skills, time and AI budget, and says in advance what to drop if time runs out.

> **Early prototype.** It has automated tests, but no real team has used it yet. In French, the tool is called *Équipage* ("crew"), so the command you type is `equipage`. Its commands, messages and settings are in French; this page translates the ones you need.

## The problem

It's 2 a.m. at a hackathon. Alice asks her agent to add a profile picture to the app. The agent notices that the server doesn't store pictures, so it helpfully rewrites the server too. Meanwhile, Bruno's agent is rewriting the same server for the login page.

Both agents did what they were asked. Now the team has two versions of the server, a merge conflict, and nobody who fully understands either one.

One person with several agents can keep the whole plan in their head. Four people with several agents each can't, and their agents don't know about each other.

## The idea

Think of a restaurant kitchen. Each cook has a station. If the pastry chef needs a sauce, they ask the sauce cook instead of reaching over and changing the pot. When it gets busy, everyone already knows which dishes go out first.

| In the kitchen | In your project |
| --- | --- |
| Stations | Each person owns some folders |
| Asking another cook | A short written request to the owner |
| Tasting before serving | The owner approves changes to their part |
| Orders, most urgent first | A task list with priorities |
| Dishes dropped when the kitchen is swamped | A cut line, decided before the rush |

## How it works

```mermaid
flowchart LR
    T["Team file:<br/>who owns what,<br/>time, AI budget"] --> E{{"Teamworkflow"}}
    L["Task list:<br/>priorities"] --> E
    E --> P["Plan: who does what,<br/>and what to drop"]
    P --> W["Everyone builds<br/>with their agents"]
    W --> C{"Only your<br/>own folders?"}
    C -- yes --> M["Tests, then merge"]
    C -- no --> O["Ask the owner"]
    O -- approved --> M
```

### 1. Describe your team

One file, `equipe.yml`, says who owns which folders, how many hours each person has, and which agents they use:

```yaml
domaines:                      # areas of the project
  serveur:
    chemins: [/apps/api/]      # folders in this area
personnes:                     # people
  bruno:
    github: bruno-exemple      # GitHub username
    domaines: [serveur]        # what he owns
    renfort: [donnees]         # where he can help out
    heures: 8                  # hours he has
    agents:
      - {nom: codex-bruno, modele: Codex, jetons: 5M, niveau: 2}
        # name, model, token budget, skill level
```

### 2. Get a plan

List your tasks in `issues.yml`, with a priority and a rough estimate for each. Teamworkflow works out who should do what. This is the result for the example team it comes with, translated and shortened:

```text
1. Database for accounts      -> Bruno   (helping out)
2. Login on the server        -> Bruno
3. Login screen               -> Alice
4. Test the whole login       -> Dana
5. Order history              -> Chloe
6. Dashboard                  -> Dana    (helping out)
7. Profile page               -> Alice

Below the cut line
   CSV export                    not enough time or budget left
```

Important tasks come first. Teamworkflow then keeps people in their own specialty as much as it can, and lightens the load of the busiest person. The CSV export is dropped on paper, before anyone spends the night on it.

### 3. Build, each in your own area

If Alice's agent touches Bruno's server, the check stops it and names the owner:

```text
Teamworkflow: blocked. 1 file outside Alice's area.
- server, owned by Bruno: apps/api/routes.py
```

Alice then has two options: get Bruno's approval, or send him a request that says what she needs. Bruno can accept it, change it or refuse it. Either way, he isn't surprised by changes to his own code.

## Try it

You need Python 3.10 or newer, Git, and a shared GitHub repository.

**One person, once, in the project folder:**

```bash
git clone https://github.com/pierreduh/team-workflow ../team-workflow
pip install ../team-workflow

equipage init                    # creates example files
# edit equipe.yml and issues.yml for your team, then:
equipage valider issues.yml      # checks both files for mistakes
equipage codeowners              # tells GitHub who owns what
equipage repartir issues.yml     # shows the plan
```

Commit and push the new files, including the `.github` folder.

**Then everyone else**, after pulling those files, installs Teamworkflow with the same first two commands. **Each person**, the first one included, turns on the check in their own copy of the project:

```bash
equipage crochet --moi alice     # use your own name from equipe.yml
```

If you installed Teamworkflow in a virtual environment, keep it activated when you commit.

**To ask for a change in someone else's area:**

```bash
equipage demande serveur --de alice --titre "Profile picture" \
  --besoin "The profile page needs to show a photo."
```

This prints a request you can send. Add `--ouvrir github` to open it as a GitHub issue (this uses the [GitHub CLI](https://cli.github.com), `gh`).

**To really block changes**, protect the `main` branch in your GitHub settings: require a review from Code Owners, and require the `domaines` check. Without this, the check on your computer is only a reminder that anyone can skip. For private repositories, these settings may depend on your GitHub plan.

## At a hackathon

1. **Agree on the plan together before any agent starts.** What are you building, and what do the parts exchange? For example, what does the server send to the login screen?
2. **Give every folder one owner.** Files that everyone edits go under `partage` (shared).
3. **Be honest about time.** `heures` means a person's hours, including reading what the agents wrote. Leave some for sleep and for the demo.
4. **Merge small pieces often**, most important first.
5. **When you fall behind, follow the cut line** instead of reopening the debate at 4 a.m.

For a very short event, set `mode: avertir` (warn) in `equipe.yml`. Teamworkflow then points out problems without blocking anyone.

## For a semester project

The same setup works over several weeks, and a few habits matter more:

- update hours and priorities at each meeting, then run the plan again;
- keep blocking on, so that every change is read by someone who knows that part;
- keep the requests: they show who decided what, which helps when you write the report.

## What it can't do

- It checks **which files** change, not whether the code is good. You still need tests.
- It doesn't lock agents in. An agent can still do anything your computer lets it do.
- It doesn't stop an agent that goes over its budget.
- The plan is only as good as your estimates.
- We don't know yet whether it helps real teams. If you try it, [tell us what happened](https://github.com/pierreduh/team-workflow/issues).

## Small glossary

- **Agent:** an AI assistant that edits code by itself, such as Claude Code, Codex or Cursor.
- **Repository:** the shared folder that holds the project and its history.
- **Merge:** adding someone's changes to the common version.
- **Tokens:** the unit that measures how much an AI reads and writes, and often what it costs.

## Going further

The [French page](README.md) has the technical details, the research behind the idea, and how to use Teamworkflow with [Multica](https://github.com/multica-ai/multica), a shared task board for people and agents. Teamworkflow is independent from Multica and works without it.

[MIT](LICENSE) license.
