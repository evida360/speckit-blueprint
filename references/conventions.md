# Conventions every blueprint command follows

Commands link here instead of repeating it. `blueprint.py` below is
`python3 .specify/extensions/blueprint/scripts/blueprint.py`.

## 1. Facts come from the script

- `blueprint.py status --json` is the state: the current blueprint (`blueprint_id`, `prefix`,
  `blueprint`, `decisions`, `review_checklist`, `sources`), every epic (`state`, `depends`,
  `blocked_by`, `depends_on_retired`, `started`, `repositories`, `tasks_done`/`tasks_total`,
  `review_missing`; a `retired` epic is never next and blocks nothing),
  `next` (with `missing_repositories` and `setup` when the next epic needs repositories this machine
  lacks), `epic_order` (the order `next` takes the epics in: the blueprint's epic order table, or
  blueprint order, with each epic's open dependencies moved before it), the guaranteed `effort` per step
  and `effort_model`, and `blueprints` (every product in the project).
- Several blueprints: pass `--blueprint <id>` to every command, or qualify IDs (`desk:E03`). In files
  shared by blueprints (tasks, commits, the constitution) write IDs with the blueprint's prefix
  (`DESK:DR-03`).
- Never read a blueprint whole. Use `blueprint.py section <n>` and `blueprint.py find <ID>`.
- `check` is the project's gate (the blueprint's §13.4, repeated in each plan.md). With `repositories:` in
  the config, `blueprint.py gate <epic>` runs every repository's gate and records the result.

## 2. IDs written while building

| What | On an epic's branch | On the integration branch |
|---|---|---|
| A decision the spec does not cover | `DR-E03-1`, `DR-E03-2`, … (`blueprint.py context` gives the next) | `DR-nn` |
| An amendment | `A-E03-1`, … | `A-nn` |

Epic-scoped IDs never collide when epics are built in parallel. The decisions log and the Amendments log
are append-only tables; a merge conflict there is resolved by keeping both rows.

## 3. Default hybrid subagent model (dynamic & host-agnostic)

`speckit-blueprint` runs with a lean, role-based hybrid subagent model by default (configured under `agents:`
and `build:` in `blueprint-config.yml`, and reported in `status --json`, `context`, `review-facts` and
`segments next`). Every role's `model` accepts **any** model identifier supported by your agentic host
(default `inherit`, or e.g. `gemini-4-neon`, `gemini-4-carbon`, `pro`, `flash`, `opus`, `sonnet`, `gpt-5.4`),
plus optional per-host `models: {agy: …, claude: …, codex: …}` overrides and custom roles:

| Role | When active | Default `effort` | Default `tier` | Example models |
|---|---|---|---|---|
| **Product & Architect** (`discover` / `amend`) | `/speckit-blueprint-discover`, `/speckit-blueprint-amend` | `max` | `heavy` | `gemini-4-neon` / `opus` / `pro` |
| **Segment Builders** (`builder`, 1–3 parallel) | `/speckit-implement` (`build.mode: segments` by default) | `medium` | `fast` | `gemini-4-carbon` / `sonnet` / `flash` |
| **Independent Reviewer & QA** (`review`) | `/speckit-blueprint-review` (1 reusable subagent across passes) | `max` | `heavy` | cross-family vs builder (`opus` / `gemini-4-neon` / `pro`) |
| **Product Designer** (`design`) | UI epics only (`has_ui: true` / `SCR-` screens) — UI craft & Design QA | `high` | `high` | `gemini-4-neon` / `sonnet` / `pro` |
| **Specialist** (`specialist`, On-Demand) | Only when an epic touches AI prompts/evals or infra/deploy | `high` | `high` | `gemini-4-neon` / `opus` / `pro` |

Technical specialties (stack conventions, database, testing, UX copy) are loaded as **Skills** (`build.skills`
or task skills), not extra subagent handoffs.

1. Start a subagent using your host's subagent tool with the role's configured `model` (or `models[<host>]`,
   omitting `model` when `inherit`) and `effort` when supported.
2. For `discover`, `amend` and `review`, its prompt starts with: "First run `python3 .specify/extensions/blueprint/scripts/blueprint.py
   require-effort <step>`; if it is refused, stop and return the refusal." On Claude Code a hook checks the
   subagent's real level there. If the subagent returns a refusal, tell the user its reason (for example
   `CLAUDE_CODE_EFFORT_LEVEL` is set) and stop.
3. The subagent cannot see this conversation: give it everything it needs (the user's words verbatim,
   the blueprint id and paths, decisions so far, the checkpoint files to read) and say exactly where to
   stop and what to return.
4. Subagents cannot ask the user anything. At a checkpoint the subagent returns its questions or its
   proposal; you put them to the user (`AskUserQuestion` / `ask_question` for closed questions) and send
   the answers back verbatim to the same subagent (`SendMessage` / `send_message` resumes it with its
   context and effort). If it cannot be resumed (a new session), start a new one at the same level that
   reads the checkpoint files.
5. Relay faithfully: never shorten, reword or decide anything on the user's behalf in between.
6. **Bounded reusable subagent pool (zero context-copy waste):** Never spawn duplicate instances of the
   same role. Pool caps per epic are strict: **1** `discover`/`amend`, **1** `design` (UI epics only),
   **1** `specialist` (AI/DevOps epics only), **1** `review`, and at most **`max_parallel`** (default 3)
   `builder`s. Reuse each warm subagent across stages and review passes via `send_message` / `SendMessage`
   (`segments next` reports `action: resume` + `reuse_agent` when an idle builder is ready); only spawn a
   replacement when a subagent failed or a new session lost it.
7. Building in segments (`build.mode: segments`, the default — references/segments.md) runs up to
   `max_parallel` reusable `builder` subagents per stage using the `model`, `effort` and `reuse_agent`
   that `segments next` prints.
8. The review's fixes are not a guaranteed step: the session that runs the review makes them at its own
   level. Start no subagent with an `effort` for them, and do not ask the user to change their level.

The guard refuses to write a blueprint, its discovery checkpoints or `Status: DONE` in a review below the
configured level, so work done at a lower level cannot slip in.

## 4. Several repositories

- The config's `repositories:` lists them; each epic's `**Repositories**` table says which it changes, in
  which order (providers before consumers), on which base and branch.
- Every task starts with its repository in brackets (`[evida-desk]`) and gives paths relative to that
  repository's root. Work in the path `blueprint.py context` gives for it.
- `blueprint.py repos <epic>`: each repository's branch, uncommitted files, ahead/behind, merged state and
  last gate. Merge the repositories in the table's order and the hub's feature branch last: a DONE visible
  in the hub then means the code is merged everywhere.
- Features are built from the hub only. A session opened in a code repository whose `CLAUDE.md` /
  `AGENTS.md` points to a hub (`workspace link` writes that block) tells the user to open it in the hub
  instead.
- A repository missing on this machine: `blueprint.py workspace setup [<epic>]` clones it from its
  `remote` and fetches the others.

## 5. Epic ordering & branches

- `status` marks epics in progress on another branch (here or on a remote) but not in this checkout as
  `started`, and epics whose dependencies are not done in this checkout as `blocked`; `next` skips both.
  Never compile a `started` epic again: continue it on its branch.
- `next` finishes an epic compiled in this checkout before it starts another, then follows `epic_order`.
- Parallel execution runs inside each epic via `build.mode: segments` (bounded reusable builder pool).

## 6. Lint findings

`blueprint.py lint` runs the structural linter, then checks that compile can resolve every ID each epic
uses and that every repository in the epics' tables is configured. Fix every error (missing ACs, an
`[UNKNOWN → OQ-nn]` with no OQ row, an undefined persona, a stack row without evidence) and every
unresolved ID (define it once in its home section, in a shape compile finds: `how_to_define` in the
output). Fix each warning or justify it in one line. Repeat until it exits 0.

## 7. Always

- Every question carries the default the blueprint decides, tagged with where it says so (§8).

- The project's own rules come first: the constitution's principles outside the managed blocks,
  `CLAUDE.md` and what it imports, `AGENTS.md`. Where they are stricter, follow them.
- Never edit compiled files (`spec.md`, `plan.md`, `research.md`, `data-model.md`, `quickstart.md`,
  `contracts/`, the managed blocks); change the blueprint through `/speckit-blueprint-amend`.
- Never commit or push unless the user asks; follow their git rules and each repository's.
- Everything written into the repositories is in English; talk to the user in their language.

## 8. Questions and their defaults

1. Every question at any step carries the default the blueprint already decides, never a guess of your
   own. This covers this extension's commands and their subagents' checkpoints, and Spec Kit's own
   questions: clarify's Recommended/Suggested answer, specify's `[NEEDS CLARIFICATION]` options, analyze's
   recommendations and its remediation offer, checklist's questions, a plan unknown, the tasks scope, and
   implement's "proceed?".
2. Look first, cheapest first: the feature folder (`spec.md`: ACs, edge cases, copy, success criteria and
   the open questions with their defaults under Assumptions; `plan.md`, `research.md`, `data-model.md`,
   `contracts/`), then the decisions log, then `blueprint.py search <words>`, `find <ID>` and
   `section <n>`. `blueprint.py answers --step <step>` lists all of these for the active feature.
3. Tag the default with its source, in English whatever language you talk in:
   `[BLUEPRINT — §12.4 ENT-Order]`, `[BLUEPRINT — DR-07]`, `[BLUEPRINT — OQ-03 default]`,
   `[BLUEPRINT — E03-S02 AC-4]`, `[BLUEPRINT — DR-E03-2]`. The project's own rules are cited by file.
4. Only when none of them decides it: `[NOT IN BLUEPRINT — searched: <what you looked for, where>]`, then
   ask with no default, or mark the suggestion clearly as your own.
5. A question the blueprint already answers is not asked: state the answer with its tag. Revisiting a
   decided answer is an amendment.
6. Flow questions (the next epic, a refusal, a started epic) default to what the script decided, named as
   such; the epic order itself is the blueprint's.
7. An accepted answer goes where the next session finds it: a product answer (behavior, AC, copy, data,
   scope) is an amendment (`/speckit-blueprint-amend`); a technical one is a `DR-E03-n` whose Context keeps
   the tag. Never an edit to a compiled file.
8. Relay a subagent's questions with their tags.
9. **Interactive Q&A UI:** whenever the host provides a structured question tool (e.g., `ask_question` /
   multiple-choice cards), ALWAYS present discovery, decision-brief (including mandatory `Time budget` and
   `Max parallel`), and HITL relay questions through that interactive tool rather than plain-text lists.

In a blueprint feature, the Stop hook sends back once a reply whose `**Recommended:**`, `**Suggested:**`
or `**Suggested Answers**` names no source.
