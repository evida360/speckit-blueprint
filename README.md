# speckit-blueprint

A [Spec Kit](https://github.com/github/spec-kit) extension that combines two things that are usually
traded off against each other:

- **Deep product discovery**, bundled as a self-contained skill package:
  intake, web research, competitor benchmarking, ranked architecture drivers, a verified and pinned stack,
  the quality gate, personas, flows, screens, UX copy, edge cases, and epics → stories → Given/When/Then
  acceptance criteria → tests. The result is one evidence-backed blueprint per product.
- **Token-efficient, drift-free implementation** from Spec Kit: each epic is built from a small feature
  folder (`spec.md`, `plan.md`, `tasks.md`, …) instead of a 100-page document.

The bridge is a deterministic compiler. `/speckit-blueprint-compile E03` resolves every ID the epic uses
(personas, flows, screens, copy lines, entities, endpoints, integrations, edge cases, decisions, risks,
open questions, sources) to its definition and writes a Spec Kit feature folder with exactly that. Around
it: one model for one to many repositories, parallel segment execution via a bounded reusable subagent pool,
additive per-role skills, and reasoning effort guaranteed where it pays.

Status: **0.7.2, Harness-Agnostic (Claude Code, Antigravity, Codex, DeepSeek, Gemini CLI, Cursor, …)**. Tested against Spec Kit 1.2.4+ with the bundled discovery method.

## Tested end to end

With 0.2, a one-paragraph idea (a personal expense tracker with monthly reports) was taken from nothing to
a finished v1 with a coding agent, every session started with "continue" in a fresh session:

| Stage | Outcome |
|---|---|
| Discover | 7 intake questions with defaults, web research with pinned versions, decision brief, a 133 KB blueprint (4 epics, 12 stories) that lints clean with every ID resolvable |
| Bootstrap | Constitution, review checklist, decisions log, root-instructions block |
| 4 epics × (plan session + build session) | 130/130 tasks ticked, every epic reviewed `Status: DONE`, 217 tests green at 97.8% coverage |
| Human gates | One manual terminal check stopped the flow until the user confirmed; no commit or push without approval |

The whole run used about $13 of model usage at API prices, discovery included.

With 0.3, two more runs, every step a fresh headless session: an amendment under a finished epic
(reported and decided by the user, not recompiled silently), and a project built with plain Spec Kit
that adopted the extension (its constitution and hand-written feature untouched). A planning repository
with two code repositories (provider `core`, consumer `cli`) built a cross-repository feature with every
task naming its repository and the provider changed first. Since 0.4 the extension runs a real
three-product, nine-repository project.

## Why

In blueprint-driven builds, most of a session's cost is re-reading context: every model call re-reads
everything already loaded. A session that opens a 100-page blueprint and greps it for the sections its
epic needs pays for those sections on every call that follows. On a full example blueprint (581 KB, 9
epics), compiled feature folders are 63–127 KB each, and the compile itself
costs no model tokens. The extension keeps that rule everywhere: whatever a script can decide (the next
step, paths, branches, readiness, gates) is decided by the script, not by the model reading prose.

## Install

Requires Python 3.9+, Spec Kit 1.2+ and git.

```bash
uv tool install specify-cli --from git+https://github.com/github/spec-kit.git@v1.2.4
# Claude Code:
specify init my-product --integration claude
# or Antigravity:
specify init my-product --integration agy
cd my-product
specify extension add blueprint --from https://github.com/mohsensamiei/speckit-blueprint/archive/refs/heads/master.zip
# Antigravity only: register lifecycle hooks in .agents/hooks.json (also done automatically by bootstrap):
python3 .specify/extensions/blueprint/scripts/blueprint.py hooks install --target agy
```

Installing from a URL asks for confirmation once (answer `y`). For development, install from a local
clone with `specify extension add --dev /path/to/speckit-blueprint`.

Installing registers nine commands as skills (`/speckit-blueprint-…` in `.claude/skills/` or `.agents/skills/`), two Spec Kit hooks
around `/speckit-implement`, one after `/speckit-tasks` (the task graph), six answers hooks before Spec
Kit's questioning commands (specify, clarify, plan, tasks, analyze, checklist), and three lifecycle hooks
(session start, tool use, stop) behind one internal handler — in `.claude/settings.json` for Claude Code
and `.agents/hooks.json` for Antigravity.

## How you use it

You mostly talk in plain language; the `speckit-blueprint-flow` skill reads the project state
(`blueprint.py status`) and runs the right step.

```
"I want an app that …"          → /speckit-blueprint-discover   intake → research → decision brief → blueprint
                                  blueprint.py bootstrap         constitution rules, checklist, decisions log, CLAUDE.md
"continue"  (per epic)          → /speckit-blueprint-compile E03
                                  /speckit-tasks → /speckit-analyze
"continue"  (fresh session)     → /speckit-implement
                                     before: /speckit-blueprint-context  spec.md, rules, preconditions
                                     after:  /speckit-blueprint-review   review passes at max that fix nothing,
                                                                         fixes here, until a pass is clean
"clients should also get SMS"   → /speckit-blueprint-amend       edit the blueprint in place, recompile affected epics
"I'm on a new machine"          → blueprint.py workspace setup
"where are we?"                 → a table per blueprint (`blueprint.py status`)
```

Every question asked along the way, by this extension or by Spec Kit's own commands (clarify's
Recommended option, specify's Suggested Answers, analyze's recommendations, checklist's defaults), proposes
the answer the blueprint already decided, tagged with where (`[BLUEPRINT — §12.4 ENT-Order]`). Only when
nothing decides it does it say `[NOT IN BLUEPRINT — searched: …]` and mark the suggestion as its own. A
Stop hook sends back once a recommendation that names no source; `blueprint.py search <words>` finds the
line to cite.

Every new session starts with a short status block, so "continue" is enough. You still approve the
decision brief, product-changing amendments, migrations, and every commit and push.

"continue" finishes an epic compiled in the checkout before it starts another. A new epic comes in the
order of the blueprint's epic order table (§16.1, its Order column), or in blueprint order when there is
no table; either way an epic another one depends on comes first, so an epic an amendment appended at the
end of the file is built when the plan needs it. `status --json` shows the order as `epic_order`.

An amendment that drops an epic retires it: the heading stays as a marker, its title the word `Retired`
(`## Epic 08 — Retired (amended A-01)`), so its ID is never reused. Status reports it `retired`: it is
never next, compile refuses it, and it counts in no progress.

| Command | Role |
|---|---|
| `speckit-blueprint-flow` | The natural-language entry; routes by the project's state |
| `speckit-blueprint-discover` | Idea → blueprint, at a guaranteed effort |
| `speckit-blueprint-amend` | Deliberate change to a blueprint, at a guaranteed effort |
| `speckit-blueprint-compile` | One epic → feature folder |
| `speckit-blueprint-context` | `before_implement` hook |
| `speckit-blueprint-review` | `after_implement` hook: the review loop (full passes at a guaranteed effort that fix nothing; fixes at the session's level) |
| `speckit-blueprint-answers` | `before_specify/clarify/plan/tasks/analyze/checklist` hooks: proposed answers come from the blueprint, tagged |
| `speckit-blueprint-graph` | `after_tasks` hook: validates the task dependency graph and shows the parallel segment stage plan |
| `speckit-blueprint-hook` | Internal: Claude Code & Antigravity lifecycle events |

## One model for one to many repositories

A **hub** is the repository where Spec Kit and this extension are installed: it holds the blueprints,
specs, constitution and the list of repositories. Code repositories stay ordinary repositories; nothing of
the extension is installed in them. A single-repository project is a hub whose only repository is itself;
a monorepo lists its folders as repositories.

```yaml
# .specify/extensions/blueprint/blueprint-config.yml
repositories:
  wiki: {path: ., branch_prefix: docs/}
  desk: {path: ../desk, remote: ../desk.git, gate: make check, base: main, branch_prefix: feat/}
  id:   {path: ../id, remote: git@github.com:acme/id.git, gate: make lint test}
```

`path` defaults to `../<name>`. `remote` is where `workspace setup` clones the repository from: a URL, or
one relative to the hub's own (`../desk.git`, as git's submodules allow), so the same config serves SSH
and HTTPS clones.

Each epic says which repositories it changes, in order (providers before consumers):

```
**Repositories**

| Repository | Order | Role | Base | Branch | Contracts |
|---|---|---|---|---|---|
| `id` | 1 | Provides the session API | | | provides API-21 |
| `desk` | 2 | Consumes it | | | consumes API-21 |
```

- Compile checks the names, gives each repository its branch (`<branch_prefix><feature folder>`, Spec
  Kit's convention; a Branch cell wins) and base, and writes spec.md "Target Repositories" and plan.md
  "Repositories". Every task starts with its repository in brackets and gives paths relative to it.
- `blueprint.py repos E03` shows each repository's branch, uncommitted files, ahead/behind and merged
  state; `blueprint.py gate E03` runs every repository's gate and records the result.
- Sessions start in the hub, even for an epic that changes one repository: the specs and hooks
  are there. Merge the repositories in the table's order and the hub's branch last, so a DONE visible in
  the hub means the code is merged everywhere.
- Work that belongs to no blueprint stays each repository's own business.

## End-to-End Flow & Architecture

The core design trades heavy upfront reasoning during discovery for cheap, deterministic, parallel execution
during implementation — so even smaller/faster models can implement tasks reliably, followed by a strict
high-effort review loop:

1. **Discovery (the bundled skill in a heavy/max subagent)** — `/speckit-blueprint-discover` runs intake,
   web research, competitor benchmarking, architecture drivers, and produces `discovery/brief.md` (including
   additive **Recommended Skills per Role**).
2. **Two strict post-discovery questions (no defaults)** — After showing the Decision Brief and *before*
   writing a new `BLUEPRINT.md`, a `PreToolUse` hook enforces that the user has explicitly answered:
   - **Time budget / deadline** (`Time budget: <answer> [STATED]`)
   - **Max parallel concurrency** (`Max parallel: <1..8> [STATED]`, persisted to `build.max_parallel`)
3. **Bootstrap & Compile** — `blueprint.py bootstrap` writes constitution rules, review checklist, decisions
   log, `CLAUDE.md` / `AGENTS.md` / `rules_files`, and installs hooks (`.claude/settings.json`,
   `.agents/hooks.json`). `/speckit-blueprint-compile <epic>` deterministically compiles one epic into a
   lean Spec Kit feature folder (`spec.md`, `plan.md`, `contracts/`, …) at zero model-token cost.
4. **Spec Kit planning with blueprint defaults & task dependencies** — Spec Kit's questioning commands
   (`specify`, `clarify`, `plan`, `tasks`, `analyze`, `checklist`) are preceded by `/speckit-blueprint-answers`,
   which proposes answers from the blueprint tagged `[BLUEPRINT — §…]` (a `Stop` hook blocks uncited
   recommendations). `/speckit-tasks` writes explicit task dependencies (`(depends on T004)`) and file paths
   so `blueprint.py tasks-graph` partitions open tasks into serial trunks, parallel chains, and joins.
5. **Parallel implementation via a bounded reusable subagent pool** — `build.mode: segments` (the default)
   dispatches stages through `segments start` / `segments next` / `segments join`. Builders are capped at
   `max_parallel` and **reused across stages** (`action: resume` + `reuse_agent`, preserving loaded skills
   without cold-start context copying). `roles_needed` deterministically activates `design` (UI/screen cues)
   and `specialist` (AI/DevOps cues) alongside `builder` and `review`. Hooks keep every builder
   strictly inside its owned files and out of `git`/installs while sibling segments run.
6. **Review loop until clean** — `/speckit-blueprint-review` runs a dedicated `review` subagent at `effort: max`
   (reused across passes, blocked from editing code — can write only `review.md`). If findings exist, the
   main session fixes them at its own level and runs the next review pass until a pass records `Status: DONE`
   with full AC/checklist/DoD evidence and zero open/fixed findings.
7. **Main session as sole Human-in-the-Loop (HITL) orchestrator** — Subagents never talk directly to the
   user or to each other. Discovery/amend subagents pause at checkpoints; segment builders record questions
   via `segment ask`. The **main session** batches all waiting questions (`segments status`), asks the user
   with blueprint defaults, records answers (`segments answer`), and relays them back to the exact subagent.

### Predefined Subagent Team & Additive Skills

Configured under `agents:` in `blueprint-config.yml` (overridable per machine in `blueprint-config.local.yml`):

| Role | Default Effort / Tier | Pool | Role Guide | Activation |
|---|---|---|---|---|
| `discover` | `max` / `heavy` | 1 | `commands/discover.md` | Idea → `BLUEPRINT.md` |
| `amend` | `max` / `heavy` | 1 | `commands/amend.md` | Blueprint amendments |
| `builder` | `medium` / `fast` | `max_parallel` (reusable) | [references/roles/builder.md](references/roles/builder.md) | Every segment stage |
| `review` | `max` / `heavy` | 1 (reusable across passes) | `commands/review.md` | Post-build review loop |
| `design` | `high` / `high` | 1 (reusable) | [references/roles/design.md](references/roles/design.md) | Deterministic UI/screen/CSS cues |
| `specialist` | `high` / `high` | 1 (reusable) | [references/roles/specialist.md](references/roles/specialist.md) | Deterministic AI/DevOps cues |

- **Any model, any harness:** `model` accepts any string (`inherit`, `gemini-4-neon`, `gemini-4-carbon`,
  `opus`, `sonnet`, `gpt-5.4`, `deepseek-reasoner`, …) plus per-host `models: {agy: …, claude: …, codex: …}`
  and custom roles.
- **Additive skills rule:** Default per-role `skills: [...]` are **never** wiped when project skill discovery
  finds nothing. `agents.<role>.skills` and `build.skills` in `blueprint-config.local.yml` merge **additively**
  on top of base config defaults (and `agents.builder.skills` merges with `build.skills`). Meanwhile,
  `status`/`context`/`review-facts` surface discovered project skills (`available_skills` from `.agents/skills`,
  `.claude/skills`, `.codex/skills`, `.gemini/skills`, `.cursor/skills`, excluding `speckit-*`) and user-level
  `global_skills` so discovery's `Recommended Skills per Role` can append them into config without overriding
  defaults. For builders, `PreToolUse` enforces that every required skill's `SKILL.md` is read before the
  first code edit.

## Building one epic in segments (default)

Default (`build: {mode: segments}` in the extension config; set `mode: sequential` to opt out). The tasks step
writes each task's files and real dependencies (`(depends on T004)`), and `blueprint.py tasks-graph` plans
the open tasks into stages: a serial trunk that opens the chains, chains built at the same time, joins that
need several of them. The session running `/speckit-implement` only orchestrates. **Every segment, serial
ones included, is built by a bounded reusable subagent pool** (at most `max_parallel` builders, resumed across
stages instead of cold-starting new instances, plus one reusable designer/specialist when `roles_needed`
activates them and one reusable reviewer across passes), using the dynamic `agents:` role matrix and additive
per-role skills. Subagents cannot talk to you: their questions come to you through the session, with the
blueprint's defaults, and the answers go back to the same subagent. A hook keeps each segment to its own
files and out of git; each join runs the gates. See [references/segments.md](references/segments.md).

## Epic dependencies

- `**Depends on** E00, E02` is read (`E00 to E17` and `E20 and E21` too): an epic is `blocked` until its
  dependencies are DONE in the checkout. A dependency on a retired epic counts as met; status lists it
  (`depends_on_retired`) so an amendment can drop it.
- Decisions and amendments made while building are numbered within the epic (`DR-E03-1`, `A-E03-1`), so
  branches never collide on numbers.

## A new machine, or one repository on its own

A code repository on its own holds code only; features are built from the hub, and getting it is one
clone:

1. Clone the hub next to the repository you have (`git clone <hub url> ../wiki`). Paths default to
   `../<name>`, so the hub finds that repository without a setting.
2. `blueprint.py workspace setup` clones every repository missing on this machine from its `remote` and
   fetches the others; `workspace setup E03` limits it to one epic's repositories.
3. Check out the epic's branch in the hub and each repository it touches to continue pushed work.

`status` marks an epic whose branch exists, here or on a remote, but whose folder is not in this checkout
as `started`: in progress on that branch (beside the one you are on, on another machine, or by someone
else). It moves on to the next ready epic instead of offering to compile that one again, and says how to
continue it, or, when the base branch already has its folder, that a pull or merge is all it takes. The
same holds in a single repository with a branch per feature: back on main, an epic in progress on its
branch shows as `started`. Status also names the repositories the next epic needs that are not on this
machine.

So that a session opened in a code repository knows where to go, `blueprint.py workspace link` writes a
short block into each code repository's `CLAUDE.md` (and `AGENTS.md` when `.agents/` exists): which hub
specifies its features, how to clone it, and that features are built from there. It never commits; commit
the file in each repository.

Not supported, on purpose: building a feature without access to the hub (give read access; the hub holds
documents), and specs kept inside the code repositories. An epic that changes two repositories would need
its spec split or copied, and status and the board would be scattered; see
[docs/DESIGN.md](docs/DESIGN.md).

## Guaranteed effort

Discovery decides the product and a review is the last line before a human reads a large diff, so they
are worth the highest effort; implementation follows a decided spec and is where most tokens go.

```yaml
effort:          # steps that must run at a set level; everything else uses the session's level
  discover: max
  amend: max
  review: max
effort_model: inherit
```

A listed step runs its reasoning in a subagent started at that level, whatever the session's level is.
Subagents cannot talk to the user, so discover and amend run in rounds: the subagent works up to a
checkpoint (intake questions, the decision brief, a drafted amendment) and returns; the main session asks
you; your answer goes back to the same subagent.

The review is a loop. Each pass runs in a dedicated `review` subagent at `effort.review` (reused across
passes in the bounded pool) that did not write the code and fixes nothing: it goes through every story, AC,
checklist item and Definition of Done line to the end and lists every defect in `review.md`. The main
session then fixes them all at its own level (whatever you chose; only the review is pinned), and the next
pass reviews everything again, until a pass finds nothing (`review_passes`, default 5, caps one run). A hook
keeps the reviewer from writing anything but `review.md` or running mutating commands, and status counts an
epic done only when its last pass covered everything and found nothing. A hook checks the agent's real level
when reported by the host: if something lowers it (`CLAUDE_CODE_EFFORT_LEVEL`, an organization cap, the
model), the step stops and says why, and the guard refuses to write a blueprint or a DONE review below the
level.

## Adding it to an existing Spec Kit project

The extension can join a project that already has its own constitution, features and workflow:

- **Constitution.** Bootstrap does not rewrite a constitution the project wrote. It adds one managed block
  per blueprint (before `## Governance`) that applies only to features compiled from that blueprint and
  yields to the project's principles, bumps the version (`constitution_version_bump`) and sets Last
  Amended. Set `constitution_mode` to force `own` or `append`.
- **Existing features.** The hooks do nothing for feature folders without `.blueprint.json`. Compiled
  epics continue the project's feature numbering.
- **Project rules.** The commands read the constitution's own principles, `CLAUDE.md` and `AGENTS.md`
  first and follow them where they are stricter.
- **Existing files.** `docs/REVIEW-CHECKLIST.md` is left alone if the project has its own; `CLAUDE.md`
  only gains a managed block (or nothing, with `claude_md: false`); `docs/DECISIONS.md` is created only if
  missing. Every path can move (`blueprint_path`, `decisions_path`, `review_checklist_path`).
- **Discovery.** With an existing product, discover runs in brownfield mode: the repositories are the
  first source, what exists is summarized rather than re-decided, and the blueprint covers only the new
  idea.
- **Session start.** Without a blueprint, the status block says nothing in a project that already has
  features or its own constitution.

## Several blueprints in one project

A hub can hold one blueprint per product:

```yaml
default_blueprint: one
blueprints:
  one:
    path: docs/BLUEPRINT.md
  desk:
    path: docs/desk/BLUEPRINT.md
    number_base: 500
    sources: [desk]
```

Each blueprint has its own decisions log and review checklist (next to its file by default), its own
constitution and `CLAUDE.md` blocks, its own folder numbers (`number_base`) and an ID prefix used where
two products' IDs meet (`DESK:DR-03`). Every command takes `--blueprint <id>` or a qualified argument
(`compile desk:E01`, `find DESK:DR-03`) and defaults to the active feature's blueprint. An epic may depend
on another blueprint's epic (`**Depends on** one:E18`).

### Next to the standalone skill

The extension ships a self-contained discovery method, so the standalone skill is not needed in a Spec
Kit project, but it does not have to be removed: inside a project with the extension, the flow and
discover skills say to use them instead. Outside Spec Kit projects the standalone skill works as before.

## What compile produces

| File | Content |
|---|---|
| `spec.md` | Epic context; Target Repositories; each story as a prioritised user story with its ACs, edge cases and tests verbatim; resolved edge cases; Definition of Done as success criteria; personas, flows, screens with their copy tables, metrics; open questions with defaults |
| `plan.md` | Goal; blueprint §12.2, §13.1, §13.3, §13.4 (configurable); Repositories (order, base, branch, contracts); the stories' tasks as "Blueprint Task Seeds" that `/speckit-tasks` keeps by ID; preconditions and `[VERIFY-AT-BUILD]` lines; risks |
| `research.md` | Decision records, architecture drivers, fitness functions and sources the epic references |
| `data-model.md` | §12.4 conventions and the entities the epic touches |
| `contracts/` | API rows (with §12.5 conventions) and integration cards |
| `quickstart.md` | Epic-level tests and manual checks |
| `.blueprint.json` | Trace: blueprint id and hash, a hash per resolved definition (staleness), dependencies, repositories with branches, ACs per story |

The constitution rules come from §12.10, §13.2, §13.5–13.7, §13.9–13.10, §14.2, §14.3 and §14.8 plus five
fixed principles; the review checklist is §14.4.

## Configuration

`.specify/extensions/blueprint/blueprint-config.yml` (see [config-template.yml](config-template.yml)):
blueprints, repositories, branch prefix, dynamic `agents:` role matrix, sections compiled into the
constitution and every plan, guaranteed effort per step, segment build settings, `agents_md`, `rules_files`,
and the guard. A `.local.yml` next to it overrides it for one machine (deep-merging `repositories`, `agents`,
and `build`, with `skills` merged additively).

## Helper script

`.specify/extensions/blueprint/scripts/blueprint.py` (standard library only):

```bash
blueprint.py status [--json|--brief]        # state per epic and the next step
blueprint.py compile E03 [--force]          # feature folder for one epic
blueprint.py bootstrap [--skip-lint]        # constitution rules, checklist, decisions log, CLAUDE.md block
blueprint.py activate E03                   # make a compiled epic the active feature
blueprint.py context | review-facts         # facts for the implement hooks (review-facts: the review loop)
blueprint.py answers --step clarify         # where a question's default comes from (the answers hooks)
blueprint.py search integer cents           # blueprint lines with every word, and the section/ID to cite
blueprint.py section 14.4 | find ENT-Order  # read part of a blueprint
blueprint.py lint | refs | stale | epics    # structure, references, staleness
blueprint.py accept E01 --note "…"          # a built epic stays as built after a blueprint change
blueprint.py repos E03 | gate E03           # repositories' git state; run their gates
blueprint.py workspace setup [E03] | link   # clone and fetch the repositories here; point them to the hub
blueprint.py tasks-graph [--json] [--check] # the task graph's findings and the stage plan
blueprint.py segments start|next|status|answer S2b|join|stop   # orchestrate a build in segments
blueprint.py segment start|ask|done S2b     # a segment's subagent: brief, questions, handoff
blueprint.py tick T012 | decision add       # tick under a lock; a DR-E03-n numbered under a lock
blueprint.py exclusive db -- npm run test:int   # one command at a time across segments
blueprint.py hooks install [--target agy]   # register Antigravity lifecycle hooks in .agents/hooks.json
blueprint.py migrate [--apply]              # upgrade a 0.4 project
blueprint.py --help | <command> --help      # every command, or one command's usage (it runs nothing)
# with several blueprints: --blueprint <id> on any command, or desk:E03 / DESK:DR-03
```

## Upgrading from 0.5

1. Add the extension again (`specify extension add …`, this release) so Spec Kit registers all nine commands
   and their hooks.
2. Status reports the constitution outdated once (two fixed principles changed): run
   `blueprint.py bootstrap --blueprint <id>`, which also updates the `CLAUDE.md` block.
3. Folders compiled before 0.6 keep the 0.5 rule for DONE (every AC has evidence); folders compiled from
   0.6 on also need a complete review pass that found nothing.

## Upgrading from 0.4

1. Update the extension (`specify extension add …`, this release).
2. Run `blueprint.py migrate`: a dry run listing what it will change (config `schema: 2`, a
   `repositories:` map from the names your blueprints and tasks use, each epic's repository fields as a
   table with the old prose kept as notes, ids on traces and managed blocks) and anything it could not
   convert. Compiled epics stay as built: the conversion is recorded in each trace's `accepted` list
   instead of reporting the epic changed since compile. A review that said `Status: DONE` keeps counting
   as done without an evidence entry per AC while review.md is unchanged (`review_before_0_5` in the
   trace). Review it, then `blueprint.py migrate --apply` and check the diff.
3. Run `blueprint.py bootstrap --blueprint <id>` for each blueprint, so the managed blocks use this
   version's wording; then `blueprint.py status`.

## Development

```bash
python3 -m unittest discover -s tests -v
```

The tests run the script against [tests/fixtures/mini-blueprint.md](tests/fixtures/mini-blueprint.md),
real git repositories and worktrees in temporary folders, and synthetic agent transcripts.
[docs/DESIGN.md](docs/DESIGN.md) records the design and the reasons behind it.

## Keeping the bundled skill current

[skill/](skill) is a self-contained copy of the discovery method (its `SKILL.md`, `references/`,
`scripts/`, `assets/` and `LICENSE`) recorded in [skill/MANIFEST.json](skill/MANIFEST.json). It is adapted
for a general, international audience and kept in step by hand. This extension's changes live in its own
files, each of which reads the bundled copy and states where it differs:

| File | Changes to the bundled copy |
|---|---|
| [commands/discover.md](commands/discover.md) | Runs the bundled `SKILL.md` in subagent rounds; adds the incremental and brownfield modes; replaces phase 4 (lint, bootstrap) and phase 5 (Spec Kit flow) |
| [references/speckit-flow.md](references/speckit-flow.md) | Overrides `blueprint-template.md` where compile and the Spec Kit flow need it |
| [scripts/lint_blueprint.py](scripts/lint_blueprint.py) | Loads the bundled linter and drops the warnings it lists in `DROPPED` |

To update, name the archive explicitly; the repository stores no source location:

```bash
python3 tools/sync_skill.py --from <https://host/path/to/archive.tar.gz> <label>
python3 -m unittest discover -s tests -v
git diff -- skill/
```

Review the incoming text before committing: a sync can bring back wording that does not fit a general,
international audience. The tests fail if the copy was edited without updating the manifest or an anchor
is gone.

## Limitations

- Lifecycle hooks are wired out-of-the-box for Claude Code (`.claude/settings.json`) and Antigravity
  (`.agents/hooks.json`). Other agentic harnesses (Codex, Gemini CLI, Cursor, DeepSeek, etc.) can use the
  same CLI, `AGENTS.md` / `rules_files`, dynamic `agents:` matrix, and generic hook tool normalization
  (`apply_patch`, `str_replace_editor`, `shell`, `exec`, `terminal`), wiring their own hook runner to
  `blueprint.py hook`.
- Compile relies on the blueprint conventions in `skill/references/blueprint-template.md`
  and `references/speckit-flow.md`. Blueprints written by hand in another shape resolve fewer IDs;
  `blueprint.py refs` shows which.

## Credits and license

MIT — see [LICENSE](LICENSE). The discovery method, references and linter include material from a
community skill (MIT, © 2026 Mahdi); see [NOTICE](NOTICE).
