---
description: "Before /speckit-implement on a blueprint feature (hook): load its spec and rules and check its preconditions. Does nothing for other features."
---

# Load build context (before_implement hook)

`/speckit-implement` reads tasks.md, plan.md and the design files, but not spec.md, which holds the
acceptance criteria, edge cases and exact copy that decide whether the work is right. This hook puts it
in front of the implementation. Follow `.specify/extensions/blueprint/references/conventions.md`.

## User Input

```text
$ARGUMENTS
```

## Steps

1. Run `blueprint.py context`. If `applies` is false, say nothing, change nothing and return to
   `/speckit-implement`.
2. Run its `rules_command`: the rules that govern this feature (other blueprints' blocks do not apply).
3. Read the file at `spec` in full, once. With `build.mode: segments`, skip this: the segments' subagents
   read their own stories.
4. If `problems` is not empty (dependencies not done here, the blueprint changed since compile, a
   repository missing or on the wrong branch), stop and report them, each with the default its facts give
   (conventions §8); the user decides.
5. Re-check every `[VERIFY-AT-BUILD]` item in `preconditions_and_verify_at_build` that this epic depends
   on (a search or a sandbox request), and record `✔ date` or `✘ date + what changed` under a
   `## VERIFY-AT-BUILD` heading at the top of the feature's `review.md` (create it with
   `Status: IN PROGRESS` as its first line). A `✘`: stop and report, recommending the blueprint's own
   fallback for it (`blueprint.py find INT-…` / `R-…`) with its tag.
6. Check `roles_needed`, `available_skills` and `global_skills` in the context facts:
   - Every subagent you dispatch MUST read its role guide (`roles_needed.<role>.guide`) and load its
     configured `roles_needed.<role>.skills` (plus any matching domain skill from `available_skills` /
     `global_skills`) before its first edit or audit.
   - If `design` is present (UI epic), engage the single reusable `design` subagent (`pool_max: 1`) before
     UI tasks begin (following `references/roles/design.md` Phase A) and reuse that same subagent later
     during `/speckit-blueprint-review` for Phase B Design QA — never spawn a second designer.
   - If `specialist` is present (`domains`: `ai` / `devops`), engage the single reusable `specialist`
     subagent (`pool_max: 1`) for the epic's specialist tasks or contract checks and reuse it if needed.
   With `build.mode: segments` (the default, when tasks are open), you orchestrate and build nothing
   yourself: implement's checklist gate and setup verification run as usual, then its execution steps
   (phase-by-phase execution, progress tracking, completion validation) are the segment loop in
   `.specify/extensions/blueprint/references/segments.md`, section "Orchestrator": `blueprint.py segments
   start`, then each stage's bounded reusable builder pool (`action: resume` reuses warm builders via
   `send_message` / `SendMessage`; `action: spawn` only up to `max_parallel`), their questions to the user
   and back, and the joins. You write no code and tick no task; the rules below are the segments' and are
   in their brief. When `segments next` reports done, go to step 8.
   With `build.mode: sequential`, hold these rules for the whole implementation (the constitution has the
   rest):
   - Tick each task `[X]` in tasks.md as soon as it is done and its gate is green, one at a time. The ticks
     are the resume point and the progress shown in `blueprint.py status`.
   - Each task works in its repository (`repositories[].path` in the context facts) and gives paths
     relative to it. After a task, run that repository's gate (`blueprint.py gate <epic> --repo <name>`
     when the config has one); keep it green and never weaken it.
   - A question while building: look it up first (conventions §8); only a decision nothing in the
     feature folder, the decisions log or the blueprint covers gets a record. Its ID is
     `next_decision_id`, its Context keeps `[NOT IN BLUEPRINT — searched: …]`; add its record and index
     row to `decisions_log` in the same commit (`blueprint.py decision add` does both).
   - Implement's "some checklists are incomplete, proceed?" is recommended from the unchecked items'
     blueprint IDs: proceed only when none of them is an AC, an edge case or a Definition of Done line. An AC that is wrong or impossible: stop and use
     `/speckit-blueprint-amend`.
   - Read source files over 200 lines by range (`grep -n` first); do not re-read unchanged files. Anything
     outside the feature folder: `blueprint.py section` / `find`, not the blueprint.
   - Lines that mention `PROGRESS.md` map to ticked tasks and `review.md`.
7. If the session is already long (another epic was built in it, or a few hundred thousand tokens of
   context), say so and suggest finishing the current story, then continuing in a fresh session with
   "continue"; `/speckit-implement` resumes from the first unchecked task.
8. Return to `/speckit-implement`.
