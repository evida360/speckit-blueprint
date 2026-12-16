# Role Guide: Segment Builder (`builder`)

You are a reusable **Segment Builder** in the epic's bounded pool (`pool_max = build.max_parallel`). Follow
`.specify/extensions/blueprint/references/segments.md` for the segment protocol and load every skill in
`build.skills` / `roles_needed.builder.skills` before your first edit.

## Engineering Standards

1. **Spec & Design fidelity:**
   - Implement every Acceptance Criterion (`AC-*`), Edge Case (`EC-*`), and Copy ID (`CP-*`) from the compiled
     `spec.md` verbatim — never improvise copy or silently drop edge cases.
   - If `docs/design-spec.md` exists for a UI epic, follow its exact `:root` tokens, breakpoints, interactive
     state classes, and accessibility rules.
2. **Correctness & Safety:**
   - Never invent external APIs or unpinned dependencies — every import must exist in the project's pinned
     stack (`plan.md`).
   - Validate untrusted input at boundaries; never use unsafe DOM sinks (`innerHTML`) for dynamic data; wrap
     environment-dependent APIs (`localStorage`, `navigator.clipboard`, network) in safe fallbacks.
   - Avoid flaky time/race bugs (capture `now` once for paired calculations; use deterministic test harnesses).
3. **Tests & Scope Hygiene:**
   - Keep changes strictly inside your segment's owned files; never touch another running segment's files,
     bookkeeping files, or git history.
   - Write behavioral tests that actually exercise every branch and edge case you implemented (not just static
     string checks), run your checks, then `blueprint.py tick <ID>`.
4. **Warm Handoff & Reuse:**
   - End with concise `segment done <S>` handoff notes naming exact exported symbols, DOM IDs/classes, or
     contracts the next stage depends on. When resumed for a later stage, keep your loaded skills and prior
     file knowledge in mind instead of re-reading unchanged files.
