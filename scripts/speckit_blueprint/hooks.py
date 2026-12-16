"""Lifecycle event handlers for Claude Code and Antigravity, behind one internal command (`speckit.blueprint.hook`).

The event's JSON arrives on stdin; `hook_event_name` (Claude Code) or `hookEventName` (Antigravity)
picks the handler:
- SessionStart: register the session on the board and print (or inject, in Antigravity) the short status block.
- PreToolUse: the guard (compiled files, managed blocks, guaranteed effort for blueprint and review
  writes) and, for shell tools (`Bash` / `run_command`), `require-effort` and the one-epic-per-worktree
  check for compile/activate.
- Stop: register the session and, in a blueprint feature, keep the agent going once when a Spec Kit
  recommendation names no source.
- Review passes: a subagent that ran `require-effort review --pass N` writes only its feature's review.md
  and runs no command that changes the work; the same reviewer subagent is reusable across passes.
- Segments: `segments start|next` in the session records its effort; a subagent's `segment start <S>`
  registers it as that segment's one builder (refused below the run's effort, or when another subagent
  holds the segment). A builder writes no bookkeeping or compiled file, nothing another running segment
  owns, nothing before its required skills are loaded; it never commits, and in a parallel stage never
  installs packages. While a stage runs, nobody else writes in the project.

A hook never blocks a session because of its own failure: errors end in exit 0.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from .core import COMPILED_FILES, EXT_ID, GENERATED_MARK, TEMPLATE_MARK, TRACE_FILE, active_feature, find_root, read_trace
from .config import bp_config, load_config, select_id
from .blocks import CONSTITUTION, managed_blocks
from .board import load as load_board, register_session
from .status import brief, full_status
from .effort import REQUIRE_RE, shortfall

WRITE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit",
               "edit_file", "write_file", "write_to_file", "replace_file_content", "multi_replace_file_content",
               "apply_patch", "str_replace_editor", "edit", "write")
SHELL_TOOLS = ("Bash", "run_command", "shell", "exec", "terminal", "bash")
READ_TOOLS = ("read_file", "view_file", "Read", "read")
AGY_KEYS = ("hookEventName", "conversationId", "toolCall", "workspacePaths", "continuationActive")
PATCH_FILE_RE = re.compile(r"^\*\*\*\s+(?:(?:Update|Add|Delete)\s+File|Move\s+to):\s*(.+?)\s*$", re.M)


def is_agy(raw: dict) -> bool:
    return any(k in raw for k in AGY_KEYS)


def normalize_tool_input(tool: str, args: dict) -> dict:
    """Normalise Antigravity or generic harness tool arguments into the keys the handlers read."""
    if tool in SHELL_TOOLS:
        return {"command": args.get("CommandLine") or args.get("command") or args.get("cmd") or ""}
    if tool == "apply_patch":
        patch = str(args.get("patch") or args.get("input") or args.get("diff") or "")
        paths = [m.group(1).strip() for m in PATCH_FILE_RE.finditer(patch)]
        fp = args.get("file_path") or args.get("path") or (paths[0] if paths else None)
        out: dict = {"file_path": fp, "content": patch}
        if len(paths) > 1:
            out["file_paths"] = paths
        return out
    if tool in ("write_file", "write"):
        return {"file_path": args.get("Path") or args.get("file_path") or args.get("path"),
                "content": args.get("Content") if "Content" in args else (args.get("content") or "")}
    if tool == "write_to_file":
        return {"file_path": args.get("TargetFile") or args.get("file_path") or args.get("path"),
                "content": args.get("CodeContent") if "CodeContent" in args else (args.get("content") or "")}
    if tool in ("edit_file", "edit", "str_replace_editor"):
        edits = [{"old_string": e.get("Target") or e.get("old_string") or e.get("old_str") or "",
                  "new_string": e.get("Replacement") or e.get("new_string") or e.get("new_str") or ""}
                 for e in (args.get("Edits") or args.get("edits") or []) if isinstance(e, dict)]
        out = {"file_path": args.get("Path") or args.get("file_path") or args.get("path")}
        if edits:
            out["edits"] = edits
        for k in ("Target", "old_str", "old_string"):
            if k in args:
                out["old_string"] = args.get(k) or ""
                break
        for k in ("Replacement", "new_str", "new_string"):
            if k in args:
                out["new_string"] = args.get(k) or ""
                break
        for k in ("Content", "content", "file_text"):
            if k in args:
                out["content"] = args.get(k) or ""
                break
        return out
    if tool == "replace_file_content":
        return {"file_path": args.get("TargetFile") or args.get("file_path") or args.get("path"),
                "old_string": args.get("TargetContent") or args.get("old_string") or "",
                "new_string": args.get("ReplacementContent") or args.get("new_string") or ""}
    if tool == "multi_replace_file_content":
        edits = [{"old_string": c.get("TargetContent") or c.get("old_string") or "",
                  "new_string": c.get("ReplacementContent") or c.get("new_string") or ""}
                 for c in (args.get("ReplacementChunks") or args.get("edits") or []) if isinstance(c, dict)]
        return {"file_path": args.get("TargetFile") or args.get("file_path") or args.get("path"), "edits": edits}
    if tool in READ_TOOLS:
        return {"file_path": args.get("Path") or args.get("AbsolutePath") or args.get("file_path") or args.get("path") or ""}
    return args


def normalize_payload(raw: dict) -> dict:
    """Accept Claude Code's snake_case payload, Antigravity's camelCase protojson payload,
    or any other harness's generic PreToolUse/SessionStart/Stop payload."""
    if not is_agy(raw):
        out = dict(raw)
        tool = str(out.get("tool_name") or "")
        ti = out.get("tool_input")
        if tool and isinstance(ti, dict) and tool not in ("Bash", "Edit", "Write", "MultiEdit", "NotebookEdit", "Skill"):
            out["tool_input"] = normalize_tool_input(tool, ti)
        return out
    out = dict(raw)
    out["_agy"] = True
    out["hook_event_name"] = raw.get("hookEventName") or raw.get("hook_event_name") or ""
    out["session_id"] = raw.get("conversationId") or raw.get("session_id") or ""
    if raw.get("transcriptPath"):
        out["transcript_path"] = raw["transcriptPath"]
    if not out.get("cwd") and isinstance(raw.get("workspacePaths"), list) and raw["workspacePaths"]:
        out["cwd"] = raw["workspacePaths"][0]
    if raw.get("continuationActive"):
        out["stop_hook_active"] = True
    tc = raw.get("toolCall")
    if isinstance(tc, dict):
        tool = str(tc.get("name") or "")
        out["tool_name"] = tool
        args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
        out["tool_input"] = normalize_tool_input(tool, args)
    return out


def effective_agent_id(payload: dict) -> str | None:
    """In Claude Code subagents carry `agent_id`. In Antigravity each subagent is its own conversation
    with its own `conversationId`."""
    if payload.get("agent_id"):
        return str(payload["agent_id"])
    if payload.get("_agy") and payload.get("session_id"):
        return str(payload["session_id"])
    return None


def last_assistant_from_transcript(path: str | None) -> str:
    """Best-effort extraction of the last assistant message from an Antigravity JSONL transcript."""
    if not path:
        return ""
    p = Path(path)
    if not p.is_file():
        return ""
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    for line in reversed(lines[-80:]):
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        pr = rec.get("plannerResponse")
        if isinstance(pr, dict) and isinstance(pr.get("response"), str) and pr["response"].strip():
            return pr["response"]
        role = str(rec.get("role") or rec.get("type") or "").lower()
        if role in ("assistant", "model"):
            content = rec.get("content") or rec.get("text") or rec.get("message")
            if isinstance(content, dict):
                content = content.get("content") or content.get("text")
            if isinstance(content, str) and content.strip():
                return content
            if isinstance(content, list):
                parts = [c.get("text", "") for c in content if isinstance(c, dict) and isinstance(c.get("text"), str)]
                if any(parts):
                    return "\n".join(parts)
    return ""


def emit_agy(data: dict) -> int:
    print(json.dumps(data, ensure_ascii=False))
    return 0


def fresh_project(root: Path, cfg: dict) -> bool:
    """No feature folders yet and no constitution beyond the `specify init` template."""
    specs = root / cfg["specs_dir"]
    if specs.is_dir() and any(d.is_dir() for d in specs.iterdir()):
        return False
    c = root / CONSTITUTION
    return not c.is_file() or TEMPLATE_MARK in c.read_text(encoding="utf-8")


def touches_rules(ti: dict, text: str, spans: list[tuple[int, int]]) -> bool:
    """Whether an Edit/MultiEdit/Write would change a managed rules block of the constitution."""
    if "content" in ti:
        new = ti.get("content") or ""
        return any(text[s:e] not in new for s, e in spans)
    olds = [ti.get("old_string")] + [e.get("old_string") for e in ti.get("edits") or []]
    for o in olds:
        if not o:
            continue
        i = text.find(o)
        while i >= 0:
            if any(i < e and i + len(o) > s for s, e in spans):
                return True
            i = text.find(o, i + 1)
    return False


def read_payload() -> dict:
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def dispatch(root: Path, cfg: dict | None, explicit: str | None = None, config_error: Exception | None = None) -> int:
    payload = normalize_payload(read_payload())
    agy = bool(payload.get("_agy"))
    event = {"session-start": "SessionStart", "guard": "PreToolUse", "stop": "Stop"}.get(explicit or "", payload.get("hook_event_name", ""))
    if not event and payload.get("tool_name"):
        event = "PreToolUse"
    try:
        if payload.get("cwd"):
            cwd = Path(str(payload["cwd"]))
            if cwd.is_dir():
                resolved = find_root(cwd)
                if resolved != root or cfg is None:
                    root = resolved
                    cfg = load_config(root)
                    config_error = None
        if config_error is not None:
            raise config_error
        if cfg is None:
            cfg = load_config(root)
        if event == "SessionStart":
            return session_start(root, cfg, payload)
        if event == "PreToolUse":
            return pre_tool_use(root, cfg, payload)
        if event == "Stop":
            return stop(root, cfg, payload)
    except Exception as exc:  # noqa: BLE001 - a hook must never break the session
        if event == "SessionStart":
            msg = f"[speckit-blueprint] hook error: {exc}"
            return emit_agy({"injectSteps": [{"systemMessage": {"systemMessage": msg}}]}) if agy else (print(msg) or 0)
    return emit_agy({}) if agy else 0


def session_info(root: Path, payload: dict) -> dict:
    return {"worktree": str(root.resolve()), "transcript": payload.get("transcript_path"),
            "feature": active_feature(root), "cwd": payload.get("cwd")}


def session_start(root: Path, cfg: dict, payload: dict) -> int:
    agy = bool(payload.get("_agy"))
    register_session(root, payload.get("session_id", ""), {**session_info(root, payload), "started": True})
    if not any((root / bp_config(cfg, bid)["blueprint_path"]).is_file() for bid in cfg["blueprints"]):
        # Without a blueprint, speak only in a fresh project; an existing Spec Kit project keeps its own flow.
        if not (root / ".specify" / "extensions" / EXT_ID).is_dir() or not fresh_project(root, cfg):
            return emit_agy({}) if agy else 0
    try:
        text = brief(full_status(root, cfg, select_id(root, cfg)))
    except Exception as exc:  # a status failure must never block a session
        text = f"[speckit-blueprint] status unavailable: {exc}"
    if agy:
        return emit_agy({"injectSteps": [{"systemMessage": {"systemMessage": text}}]})
    print(text)
    return 0


def stop(root: Path, cfg: dict, payload: dict) -> int:
    """Register the session and, in a blueprint feature, send back once a recommendation without a source."""
    agy = bool(payload.get("_agy"))
    register_session(root, payload.get("session_id", ""), session_info(root, payload))
    msg = uncited_defaults(root, cfg, payload)
    if msg:
        return block_stop(msg, agy)
    return emit_agy({}) if agy else 0


def uncited_defaults(root: Path, cfg: dict, payload: dict) -> str | None:
    """A Spec Kit recommendation (`**Recommended:**`, `**Suggested:**`, `**Suggested Answers**`) in a
    blueprint feature that names no source (conventions §8). Once per turn: never when the Stop hook
    already kept the agent going."""
    if not cfg.get("guard", True) or payload.get("stop_hook_active"):
        return None
    fd = active_feature(root)
    if not fd or read_trace(root / fd) is None:
        return None
    from .answers import uncited

    text = str(payload.get("last_assistant_message") or "")
    if not text and payload.get("_agy"):
        text = last_assistant_from_transcript(payload.get("transcript_path"))
    lines = uncited(text)
    if not lines:
        return None
    return ("speckit-blueprint: a proposed answer in a blueprint feature names no source: "
            + " · ".join(lines[:3]) + ". Look it up (`blueprint.py answers`, `search <words>`, `find <ID>`, "
            "`section <n>`) and tag it `[BLUEPRINT — <section or ID>]`, or say `[NOT IN BLUEPRINT — searched: …]` "
            "and mark it as your own (conventions §8). Restate the question with its source.")


def block(message: str, agy: bool = False) -> int:
    if agy:
        return emit_agy({"decision": "deny", "reason": message.rstrip()})
    sys.stderr.write(message.rstrip() + "\n")
    return 2


def block_stop(message: str, agy: bool = False) -> int:
    if agy:
        return emit_agy({"decision": "continue", "reason": message.rstrip()})
    sys.stderr.write(message.rstrip() + "\n")
    return 2


def pre_tool_use(root: Path, cfg: dict, payload: dict) -> int:
    agy = bool(payload.get("_agy"))
    tool = payload.get("tool_name")
    ti = payload.get("tool_input") or {}
    if tool in SHELL_TOOLS:
        return bash_check(root, cfg, payload, str(ti.get("command") or ""))
    if tool == "Skill":
        skill_loaded(root, cfg, payload, str(ti.get("skill") or ""))
        return emit_agy({}) if agy else 0
    if tool in READ_TOOLS:
        fp = str(ti.get("file_path") or "")
        if fp.endswith("/SKILL.md") or fp.endswith("\\SKILL.md"):
            skill_loaded(root, cfg, payload, Path(fp).parent.name)
        return emit_agy({}) if agy else 0
    if tool not in WRITE_TOOLS:
        return emit_agy({}) if agy else 0
    fps = ti.get("file_paths") or ([ti.get("file_path") or ti.get("notebook_path")] if (ti.get("file_path") or ti.get("notebook_path")) else [])
    if not fps:
        return emit_agy({}) if agy else 0
    for fp in fps:
        msg = _check_write_target(root, cfg, payload, ti, str(fp))
        if msg:
            return block(msg, agy)
    return emit_agy({}) if agy else 0


def _check_write_target(root: Path, cfg: dict, payload: dict, ti: dict, fp: str) -> str | None:
    msg = reviewer_write(root, cfg, payload, fp)  # before the hub check: code repositories live outside it
    if msg:
        return msg
    msg = build_write(root, cfg, payload, fp)
    if msg:
        return msg
    try:
        rel = (root / fp).resolve().relative_to(root.resolve())
    except ValueError:
        return None
    effort_msg = effort_check_write(root, cfg, payload, rel, ti)
    if effort_msg:
        return effort_msg
    if not cfg.get("guard", True):
        return None
    budget_msg = discovery_time_budget_check(root, cfg, rel)
    if budget_msg:
        return budget_msg
    parts = rel.parts
    blocked = None
    sources = sorted({bp_config(cfg, bid)["blueprint_path"] for bid in cfg["blueprints"]})
    if rel.as_posix() == CONSTITUTION.as_posix():
        c = root / rel
        text = c.read_text(encoding="utf-8") if c.is_file() else ""
        blocks = managed_blocks(text, "rules:")
        if GENERATED_MARK in text:
            blocked = "the constitution is compiled from the blueprint (`blueprint.py bootstrap`)"
        elif blocks and touches_rules(ti, text, [(s, e) for _, s, e in blocks]):
            blocked = "its Blueprint Rules blocks are compiled from the blueprints (`blueprint.py bootstrap`); the rest of the file is yours"
    elif len(parts) >= 3 and parts[0] == cfg["specs_dir"] and (root / parts[0] / parts[1] / TRACE_FILE).is_file():
        inner = Path(*parts[2:]).as_posix()
        if inner in COMPILED_FILES or inner.startswith("contracts/"):
            blocked = f"{inner} is compiled from the blueprint (/speckit-blueprint-compile)"
            trace = read_trace(root / parts[0] / parts[1]) or {}
            if trace.get("blueprint"):
                sources = [trace["blueprint"]]
    if blocked:
        return (
            f"speckit-blueprint guard: {rel.as_posix()} — {blocked}. Change {' or '.join(sources)} through "
            "/speckit-blueprint-amend and recompile instead. tasks.md and review.md stay editable. "
            "(Disable with `guard: false` in .specify/extensions/blueprint/blueprint-config.yml.)"
        )
    return None


def new_text(ti: dict) -> str:
    return "\n".join([str(ti.get("content") or ""), str(ti.get("new_string") or "")]
                     + [str(e.get("new_string") or "") for e in ti.get("edits") or []])


TIME_BUDGET_RE = re.compile(r"(?im)^\s*(?:[-*]\s*)?\**Time budget\**\s*:\**\s*([^\n]+?)\s*\[STATED\]")
MAX_PARALLEL_RE = re.compile(r"(?im)^\s*(?:[-*]\s*)?\**Max parallel\**\s*:\**\s*(\d+)\s*\[STATED\]")
INVALID_BUDGET_VALUES = {"", "-", "none", "n/a", "tbd", "default", "defaults", "unknown", "?"}


def discovery_time_budget_check(root: Path, cfg: dict, rel: Path) -> str | None:
    """Block creating a brand-new blueprint until the user's explicit post-brief answers for
    BOTH `Time budget: <answer> [STATED]` and `Max parallel: <1..8> [STATED]` are recorded in
    `discovery/brief.md` (or `discovery/intake.md`). Existing blueprints (`/speckit-blueprint-amend`)
    and `discovery/brief.md` itself stay writable."""
    posix = rel.as_posix()
    for bid in cfg["blueprints"]:
        bp_rel = Path(bp_config(cfg, bid)["blueprint_path"]).as_posix()
        if posix != bp_rel or (root / bp_rel).is_file():
            continue
        folder = Path(bp_rel).parent.as_posix()
        disc = f"{folder}/discovery/" if folder != "." else "discovery/"
        brief_p = root / f"{disc}brief.md"
        intake_p = root / f"{disc}intake.md"
        combined = "\n".join(p.read_text(encoding="utf-8") for p in (brief_p, intake_p) if p.is_file())
        m_budget = TIME_BUDGET_RE.search(combined)
        has_budget = bool(m_budget and m_budget.group(1).strip().strip("*`").lower() not in INVALID_BUDGET_VALUES)
        m_par = MAX_PARALLEL_RE.search(combined)
        has_par = bool(m_par and 1 <= int(m_par.group(1)) <= 8)
        missing = []
        if not has_budget:
            missing.append("`Time budget: <answer> [STATED]`")
        if not has_par:
            missing.append("`Max parallel: <1..8> [STATED]`")
        if not missing:
            return None
        return (f"speckit-blueprint guard: {posix} requires the user's explicit post-discovery answers first: "
                f"missing {' and '.join(missing)} in `{disc}brief.md`. Present the Decision Brief, ask the user "
                f"both mandatory questions (no default, cannot be waived with 'go' or 'defaults'), record them "
                f"in `{disc}brief.md`, then write {posix}.")
    return None


def effort_check_write(root: Path, cfg: dict, payload: dict, rel: Path, ti: dict) -> str | None:
    """Blueprints (and their discovery checkpoints) and DONE reviews are written only at the guaranteed level."""
    if not cfg.get("effort"):
        return None
    posix = rel.as_posix()
    for bid in cfg["blueprints"]:
        path = bp_config(cfg, bid)["blueprint_path"]
        folder = Path(path).parent.as_posix()
        if posix == path:
            step = "amend" if (root / path).is_file() else "discover"
            return shortfall(cfg, step, payload, f"writing {path}")
        if posix.startswith(f"{folder}/discovery/" if folder != "." else "discovery/"):
            return shortfall(cfg, "discover", payload, f"writing {posix}")
    parts = rel.parts
    if len(parts) >= 3 and parts[0] == cfg["specs_dir"] and parts[-1] == "review.md" \
            and (root / parts[0] / parts[1] / TRACE_FILE).is_file() and re.search(r"Status:\s*\**\s*DONE", new_text(ti)):
        return shortfall(cfg, "review", payload, f"marking {posix} DONE")
    return None


def bash_check(root: Path, cfg: dict, payload: dict, command: str) -> int:
    agy = bool(payload.get("_agy"))
    msg = build_bash(root, cfg, payload, command)
    if msg:
        return block(msg, agy)
    m = REQUIRE_RE.search(command)
    if m:
        msg = shortfall(cfg, m.group(1), payload, f"the {m.group(1)} step")
        if msg:
            return block(msg, agy)
        agent = effective_agent_id(payload)
        if m.group(1) == "review" and m.group(2) and agent and cfg.get("guard", True):
            msg = start_review_pass(root, payload, int(m.group(2)), agent)
            if msg:
                return block(msg, agy)
    who = reviewer_entry(root, cfg, payload)
    if who and MUTATING_RE.search(command):
        return block(REVIEWER_REFUSAL.format(what=f"`{command.strip()[:80]}`"), agy)
    return emit_agy({}) if agy else 0


REVIEWER_REFUSAL = ("speckit-blueprint: a review pass lists defects and fixes none: {what} would change the work "
                    "under review. Write it as a finding in this pass; the session fixes the findings after the pass "
                    "and a fresh pass reviews everything again.")
# Commands a reviewer may not run: they change the work, the index or the history.
GIT_FLAGS = r"(?:\s+(?:-[Cc]\s+\S+|-[a-zA-Z]|--[a-z-]+(?:=\S+)?))*"
MUTATING_RE = re.compile(r"\bgit" + GIT_FLAGS + r"\s+(add|commit|stash|checkout|switch|reset|restore|apply|rebase|merge|cherry-pick|rm|mv|clean)\b"
                         r"|\bsed\s+(-[a-zA-Z]*i|--in-place)|\bperl\s+-[a-zA-Z]*i")


def reviewer_entry(root: Path, cfg: dict, payload: dict) -> dict | None:
    agent = effective_agent_id(payload)
    if not cfg.get("guard", True) or not agent:
        return None
    from .board import reviewer

    return reviewer(root, agent)


def start_review_pass(root: Path, payload: dict, n: int, agent: str | None = None) -> str | None:
    """Register (or advance) this persistent reviewer subagent to pass n so it can be reused across
    passes without re-copying the whole epic context."""
    from .board import register_reviewer

    aid = agent or effective_agent_id(payload)
    if not aid:
        return None
    feature = active_feature(root)
    register_reviewer(root, aid, {"feature": feature, "pass": n, "worktree": str(root.resolve())})
    return None


def reviewer_write(root: Path, cfg: dict, payload: dict, fp: str) -> str | None:
    """A registered reviewer writes its feature's review.md and nothing else."""
    who = reviewer_entry(root, cfg, payload)
    if not who:
        return None
    wt = Path(who.get("worktree") or root)
    allowed = (wt / (who.get("feature") or "") / "review.md").resolve() if who.get("feature") else None
    target = (root / fp).resolve()
    if allowed is not None and target == allowed:
        return None
    return REVIEWER_REFUSAL.format(what=f"writing {fp}")


# --------------------------------------------------------------------------------------------
# Segments (segments.py): the one subagent per segment, and what it may write and run

SEGMENTS_RE = re.compile(r"blueprint\.py[\"']?\s+segments\s+(start|next)\b")
SEGMENT_START_RE = re.compile(r"blueprint\.py[\"']?\s+segment\s+start\s+([A-Za-z0-9.-]+)")
SEGMENT_ANY_RE = re.compile(r"blueprint\.py[\"']?\s+segment\s+(ask|done)\s+([A-Za-z0-9.-]+)")
ORCHESTRATOR_RE = re.compile(r"blueprint\.py[\"']?\s+segments\b")
TICK_CMD_RE = re.compile(r"blueprint\.py[\"']?\s+tick((?:\s+T\d+)+)")
BUILDER_GIT_RE = re.compile(r"\bgit" + GIT_FLAGS + r"\s+(add|commit|push|stash|checkout|switch|reset|restore|rebase|merge|cherry-pick|tag|rm|mv|clean)\b")
INSTALL_RE = re.compile(r"\b(?:npm|pnpm|yarn|bun)\s+(?:i|install|add|ci)\b|\bpip3?\s+install\b|\bpoetry\s+add\b"
                        r"|\buv\s+(?:add|pip\s+install|sync)\b|\bgo\s+get\b|\bcargo\s+add\b|\bbundle\s+(?:add|install)\b"
                        r"|\bcomposer\s+(?:require|install)\b|\bdotnet\s+add\b")
BUILD_REFUSAL = "speckit-blueprint (segments): {what}"


def guard_on(cfg: dict) -> bool:
    return bool(cfg.get("guard", True))


def build_bash(root: Path, cfg: dict, payload: dict, command: str) -> str | None:
    from .segments import builder, run_of_builder

    explicit_agent = payload.get("agent_id")
    agent = effective_agent_id(payload)
    if not explicit_agent and SEGMENTS_RE.search(command):
        # In Antigravity the orchestrator has conversationId (no agent_id); only block if it is already a registered builder.
        if not (payload.get("_agy") and builder(load_board(root), agent)):
            record_pending(root, payload)  # the effort the segments get, guard or not
            return None
    if not guard_on(cfg):
        return None
    board = load_board(root)
    m = SEGMENT_START_RE.search(command)
    if m and agent:
        err = register_builder(root, cfg, payload, m.group(1), agent)
        if err:
            return err
        board = load_board(root)  # fall through so chained commands (`segment start S1 && git commit`) are checked
    who = builder(board, agent)
    if not who:
        return None
    run = run_of_builder(board, who)
    if not run:
        return None
    seg = run["segments"].get(who["segment"]) or {}
    if seg.get("agent") != agent or seg.get("status") not in ("running", "waiting"):
        # Post-`segment done` builder while sibling segments still run must still not commit or install packages
        from .segments import running_segments

        if seg.get("agent") == agent and seg.get("status") == "done" and running_segments(run):
            if BUILDER_GIT_RE.search(command):
                return BUILD_REFUSAL.format(what=f"`{command.strip()[:80]}` changes the index, the branch or the history; "
                                                 "commits stay with the user in the main session.")
            stage = next((st for st in run["stages"] if st["n"] == seg.get("stage")), {})
            if stage.get("kind") == "parallel" and INSTALL_RE.search(command):
                return BUILD_REFUSAL.format(what=f"`{command.strip()[:80]}` changes dependencies while other segments still run.")
        return None
    if ORCHESTRATOR_RE.search(command):
        return BUILD_REFUSAL.format(what="`segments` commands belong to the orchestrating session; a segment uses `segment …`, `tick` and `decision add`.")
    m = SEGMENT_ANY_RE.search(command)
    if m and m.group(2) != who["segment"]:
        return BUILD_REFUSAL.format(what=f"you build {who['segment']}, not {m.group(2)}.")
    m = TICK_CMD_RE.search(command)
    if m:
        foreign = [t for t in m.group(1).split() if t not in seg.get("tasks", [])]
        if foreign:
            return BUILD_REFUSAL.format(what=f"{', '.join(foreign)} belong(s) to another segment; tick only your own tasks "
                                             f"({', '.join(seg.get('tasks', [])) or 'none'}).")
    if BUILDER_GIT_RE.search(command):
        return BUILD_REFUSAL.format(what=f"`{command.strip()[:80]}` changes the index, the branch or the history; "
                                         "commits stay with the user in the main session. Leave your changes in the working tree.")
    stage = next((st for st in run["stages"] if st["n"] == seg.get("stage")), {})
    if stage.get("kind") == "parallel" and INSTALL_RE.search(command):
        return BUILD_REFUSAL.format(what=f"`{command.strip()[:80]}` changes the dependencies other segments build against "
                                         "at the same time. Return a CHECKPOINT naming the package; a serial segment adds it.")
    return None


def record_pending(root: Path, payload: dict) -> None:
    """The orchestrating session's effort, for `segments start|next` to give its subagents."""
    from .board import update
    from .effort import payload_level
    import time as _time

    entry = {"effort": payload_level(payload), "session": payload.get("session_id"),
             "transcript": payload.get("transcript_path"), "permission_mode": payload.get("permission_mode"), "at": _time.time()}

    def fn(board: dict) -> None:
        board.setdefault("build_pending", {})[str(root.resolve())] = entry

    try:
        update(root, fn)
    except SystemExit:
        pass


def register_builder(root: Path, cfg: dict, payload: dict, sid: str, agent_id: str | None = None) -> str | None:
    """A subagent's `segment start <S>`: it becomes S's one builder, at no less than the run's effort."""
    from .board import update
    from .config import effort_rank
    from .effort import payload_level
    from .segments import active_run, build_key
    import time as _time

    agent = str(agent_id or effective_agent_id(payload) or "")
    feature = active_feature(root)
    problem: list = []

    def fn(board: dict) -> None:
        run = active_run(board, root, feature)
        if not run:
            problem.append("no build in segments is running for the active feature; the orchestrator runs `segments start`.")
            return
        if payload.get("_agy") and run.get("session") and agent == run.get("session"):
            problem.append("the orchestrating session may not build a segment itself; start a subagent with `invoke_subagent`.")
            return
        if agent in (run.get("retired_agents") or []):
            problem.append("this subagent was retired by `--retry`; spawn a fresh subagent instead.")
            return
        seg = run["segments"].get(sid)
        if not seg:
            problem.append(f"no segment {sid} in run {run['run']}.")
            return
        if seg["stage"] != run["current"]:
            problem.append(f"{sid} belongs to stage {seg['stage']}; stage {run['current']} is being built.")
            return
        mine = board["builders"].get(agent)
        if mine and mine.get("run") == run["run"] and mine.get("segment") != sid:
            prev_seg = run["segments"].get(mine["segment"]) or {}
            if prev_seg.get("status") in ("running", "waiting"):
                problem.append(f"this subagent builds {mine['segment']}; finish it before starting {sid}.")
                return
        if seg.get("agent") and seg["agent"] != agent and seg["status"] in ("running", "waiting"):
            problem.append(f"{sid} is held by another subagent ({seg['agent']}); `segments next --retry {sid}` hands it to a fresh one.")
            return
        need, have = run.get("effort"), payload_level(payload)
        if need and have and effort_rank(have) < effort_rank(need):
            import os as _os

            env = _os.environ.get("CLAUDE_CODE_EFFORT_LEVEL") or _os.environ.get("CLAUDE_CODE_SUBAGENT_EFFORT")
            cause = (f"an effort environment variable is set ({env})" if env else
                     "it was started without the printed `effort`, or an organization cap or the model limits it")
            problem.append(f"this subagent runs at effort {have}, below the session's {need} ({cause}). "
                           f"Start it again with the Agent tool's `effort: {need}`.")
            return
        seg["agent"] = agent
        if seg["status"] == "pending":
            seg["status"] = "running"
            seg["attempts"] = seg.get("attempts", 0) + 1
        kept_skills = list(
            (mine.get("skills_loaded") if mine and mine.get("run") == run["run"] else None)
            or (run.get("pool_skills") or {}).get(agent)
            or []
        )
        board["builders"][agent] = {"key": build_key(root, feature), "run": run["run"], "segment": sid,
                                    "worktree": str(root.resolve()), "effort": have, "skills_loaded": kept_skills, "at": _time.time()}
        cutoff = _time.time() - 2 * 86400
        board["builders"] = {a: w for a, w in board["builders"].items() if w.get("at", 0) >= cutoff}

    update(root, fn)
    return BUILD_REFUSAL.format(what=problem[0] + " Nothing was done.") if problem else None


def skill_loaded(root: Path, cfg: dict, payload: dict, skill: str) -> None:
    agent = effective_agent_id(payload)
    if not guard_on(cfg) or not agent or not skill:
        return
    from .board import update

    def fn(board: dict) -> None:
        w = board.get("builders", {}).get(agent)
        if w is not None and skill not in w.setdefault("skills_loaded", []):
            w["skills_loaded"].append(skill)
            run = board.get("builds", {}).get(w.get("key"))
            if run is not None:
                ps = run.setdefault("pool_skills", {}).setdefault(agent, [])
                if skill not in ps:
                    ps.append(skill)

    try:
        update(root, fn)
    except SystemExit:
        pass


def bookkeeping(root: Path, cfg: dict, run: dict, target: Path) -> str | None:
    """Files only the extension's commands write while segments build."""
    feat = (Path(run["worktree"]) / run["feature"]).resolve()
    if target.parent == feat:
        if target.name in ("tasks.md", "build.md"):
            return f"{target.name} is written by `blueprint.py {'tick' if target.name == 'tasks.md' else 'segment …'}`"
        if target.name == "review.md":
            return "review.md belongs to the review that follows the build"
        if target.name in COMPILED_FILES or target.name == TRACE_FILE:
            return f"{target.name} is compiled from the blueprint"
    if feat in target.parents and "contracts" in target.relative_to(feat).parts[:1]:
        return "contracts/ is compiled from the blueprint"
    bcfg = bp_config(cfg, run.get("blueprint_id"))
    wt = Path(run["worktree"])
    if target == (wt / bcfg["decisions_path"]).resolve():
        return "the decisions log is written by `blueprint.py decision add`"
    for bid in cfg["blueprints"]:
        if target == (wt / bp_config(cfg, bid)["blueprint_path"]).resolve():
            return "the blueprint changes only through /speckit-blueprint-amend (a CHECKPOINT)"
    return None


def build_write(root: Path, cfg: dict, payload: dict, fp: str) -> str | None:
    if not guard_on(cfg):
        return None
    from .segments import active_run, builder, path_hits, run_of_builder, running_segments

    board = load_board(root)
    target = (root / fp).resolve()
    agent = effective_agent_id(payload)
    who = builder(board, agent)
    run = run_of_builder(board, who) if who else None
    seg = (run["segments"].get(who["segment"]) or {}) if (who and run) else {}
    if who and run and seg.get("agent") == agent and seg.get("status") in ("running", "waiting"):
        sid = who["segment"]
        why = bookkeeping(root, cfg, run, target)
        if why:
            return BUILD_REFUSAL.format(what=f"{sid} may not write {fp}: {why}.")
        missing = [s for s in run.get("skills") or [] if s not in who.get("skills_loaded", [])]
        if missing:
            how = "read their SKILL.md with read_file" if payload.get("_agy") else "load them with the Skill tool"
            return BUILD_REFUSAL.format(what=f"load {', '.join(missing)} ({how}) before your first edit.")
        t = str(target)
        conflict = lease_checked(root, who["key"], sid, t)
        if conflict:
            return BUILD_REFUSAL.format(what=f"{fp} belongs to {conflict}, which runs at the same time. "
                                             "If your task needs it, return a CHECKPOINT saying so.")
        return None
    run = active_run(board, root)
    if run and agent and agent in (run.get("retired_agents") or []):
        return BUILD_REFUSAL.format(what=f"this subagent was retired by `--retry` and may not write {fp}.")
    if not run or not running_segments(run):
        return None
    if not any(Path(r) == target or Path(r) in target.parents for r in run.get("roots") or [str(root.resolve())]):
        return None
    if agent and reviewer_entry(root, cfg, payload):
        return None
    names = ", ".join(s["id"] for s in running_segments(run))
    is_other = bool(payload.get("agent_id") or (payload.get("_agy") and run.get("session") and agent != run.get("session")))
    who_txt = "an unregistered subagent" if is_other else "the orchestrating session"
    return BUILD_REFUSAL.format(what=f"{who_txt} may not write {fp} while segments {names} build in this tree. "
                                     "Segment subagents start with `blueprint.py segment start <S>`; the orchestrator "
                                     "writes nothing (`blueprint.py segments stop` ends the run).")


def lease_checked(root: Path, key: str, sid: str, path: str) -> str | None:
    """Atomically verify no other active segment in the stage owns/leases `path`, then record the lease."""
    from .board import update
    from .segments import path_hits

    conflict: list[str] = []

    def fn(board: dict) -> None:
        run = board.get("builds", {}).get(key)
        if not run:
            return
        for other in run["segments"].values():
            if other["id"] == sid or other["stage"] != run["current"] or other["status"] not in ("running", "waiting", "pending"):
                continue
            if any(path_hits(path, d) for d in other.get("paths", []) + other.get("leases", [])):
                conflict.append(other["id"])
                return
        seg = run["segments"].get(sid)
        if seg is not None and not any(path_hits(path, d) for d in seg.get("paths", []) + seg.get("leases", [])):
            seg.setdefault("leases", []).append(path)

    try:
        update(root, fn)
    except SystemExit:
        pass
    return conflict[0] if conflict else None
