"""The extension config: a stdlib YAML subset, defaults, per-blueprint settings, blueprint selection.

Schema 2 (DESIGN.md "Config, schema 2"). Every key is optional.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from .core import BLUEPRINT_ID_RE, ConfigError, EXT_ID, IMPLICIT_ID, active_feature, read_trace

SCHEMA = 2

DEFAULTS = {
    "schema": SCHEMA,
    "blueprint_path": "docs/BLUEPRINT.md",
    "specs_dir": "specs",
    # Where bootstrap writes the decisions log and the review checklist.
    "decisions_path": "docs/DECISIONS.md",
    "review_checklist_path": "docs/REVIEW-CHECKLIST.md",
    # false: bootstrap does not touch CLAUDE.md (for projects whose CLAUDE.md only imports other files).
    "claude_md": True,
    # auto: write managed block to AGENTS.md when .agents/ or AGENTS.md exists; true: always; false: never.
    "agents_md": "auto",
    # Extra instruction files to maintain the managed blueprint block in (for any harness: GEMINI.md, etc.).
    "rules_files": [],
    # Sections copied into .specify/memory/constitution.md (read by tasks and implement).
    "constitution_sections": ["13.2", "13.5", "13.6", "13.7", "13.9", "13.10", "14.2", "14.3", "14.8", "12.10"],
    # Sections copied into every epic's plan.md "Technical Context".
    "plan_sections": ["12.2", "13.1", "13.3", "13.4"],
    # Second-level resolution: IDs of these types found inside resolved definitions are
    # resolved too (a flow names its copy lines, an edge case names its copy lines).
    "second_level_types": ["CP", "EC"],
    # own: bootstrap writes the whole constitution. append: it keeps the project's constitution and
    # maintains one managed block in it. auto: own for a missing or template constitution, else append.
    "constitution_mode": "auto",
    # append mode: when the managed block is added or its rules change, bump the project's constitution
    # version (minor | patch | none) and set Last Amended, as Spec Kit's constitution governance expects.
    "constitution_version_bump": "minor",
    "guard": True,
    # Repositories the epics change: name -> path (relative to the hub), gate, base, branch_prefix, remote.
    # Empty: the hub is the only repository.
    "repositories": {},
    # Epic branch names are <prefix><feature folder>. None: Spec Kit's git extension's branch_prefix.
    "branch_prefix": None,
    # Steps that run their reasoning in a subagent at a guaranteed level; the rest use the session's.
    "effort": {"discover": "max", "amend": "max", "review": "max"},
    # Model for those subagents: inherit (the session's), or an alias such as opus or sonnet.
    "effort_model": "inherit",
    # The most review passes one review run makes before it stops and asks the user (1 to 20).
    "review_passes": 5,
    # How /speckit-implement builds an epic: segments (default — a deterministic plan of stages; each segment,
    # serial or parallel chain, built by one subagent) or sequential (one session, task after task).
    "build": {"mode": "segments", "max_parallel": 3, "min_chain_tasks": 2, "skills": []},
    # Default hybrid subagent matrix — completely dynamic & host-agnostic.
    # `model` accepts ANY model identifier for your agentic tool (e.g. `inherit`, `gemini-4-neon`,
    # `gemini-4-carbon`, `pro`, `flash`, `opus`, `sonnet`, `gpt-5.4`, ...).
    # Optional `models:` map allows per-host overrides (e.g. `{agy: gemini-4-neon, claude: opus}`).
    # Custom roles can also be added freely.
    "agents": {
        "discover": {"model": "inherit", "effort": "max", "tier": "heavy", "skills": []},
        "amend": {"model": "inherit", "effort": "max", "tier": "heavy", "skills": []},
        "builder": {"model": "inherit", "effort": "medium", "tier": "fast", "skills": []},
        "review": {"model": "inherit", "effort": "max", "tier": "heavy", "skills": []},
        "design": {"model": "inherit", "effort": "high", "tier": "high", "skills": []},
        "specialist": {"model": "inherit", "effort": "high", "tier": "high", "skills": []},
    },
}

BUILD_MODES = ("sequential", "segments")

EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
EFFORT_STEPS = ("discover", "amend", "review")
AGENT_KEYS = ("model", "effort", "tier", "models", "skills")
REPO_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
REPO_KEYS = ("path", "remote", "gate", "base", "branch_prefix")

# The `next.command` values status reports that run at a guaranteed effort, and their `effort` key.
COMMAND_STEP = {
    "speckit-blueprint-discover": "discover",
    "speckit-blueprint-amend": "amend",
    "speckit-blueprint-review": "review",
}


def _split_top(s: str, sep: str = ",") -> list[str]:
    """Split on `sep` outside quotes and brackets."""
    out, depth, quote, cur = [], 0, None, ""
    for ch in s:
        if quote:
            cur += ch
            if ch == quote:
                quote = None
            continue
        if ch in "'\"":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == sep and depth == 0:
            out.append(cur)
            cur = ""
            continue
        cur += ch
    if cur.strip():
        out.append(cur)
    return out


def _parse_scalar(v: str):
    v = v.strip()
    if v in ("true", "True", "yes"):
        return True
    if v in ("false", "False", "no"):
        return False
    if v in ("null", "~"):
        return None
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
        return v[1:-1]
    if v.startswith("[") and v.endswith("]"):
        inner = v[1:-1].strip()
        return [_parse_scalar(x) for x in _split_top(inner)] if inner else []
    if v.startswith("{") and v.endswith("}"):
        out = {}
        for part in _split_top(v[1:-1].strip()):
            k, sep, val = part.partition(":")
            if sep:
                out[k.strip().strip("'\"")] = _parse_scalar(val)
        return out
    return v


KEY_RE = re.compile(r"^([^:#][^:]*):(?:\s+(.*)|)$")


def load_simple_yaml(path: Path) -> dict:
    """The subset this extension's config uses: `key: value`, `key:` + `- item` lists, inline `[a, b]`
    lists and `{k: v}` maps, and nested maps by indentation (`blueprints:` → id → settings)."""
    return parse_simple_yaml(path.read_text(encoding="utf-8")) if path.is_file() else {}


def parse_simple_yaml(text: str) -> dict:
    rows = []
    for raw in text.splitlines():
        if raw.lstrip().startswith("#"):
            continue
        line = raw.split(" #", 1)[0].rstrip()
        if line.strip():
            rows.append((len(line) - len(line.lstrip()), line.strip()))
    out, _ = _yaml_map(rows, 0, rows[0][0]) if rows else ({}, 0)
    return out


def _yaml_list(rows: list, i: int, indent: int) -> tuple[list, int]:
    out = []
    while i < len(rows) and rows[i][0] == indent and rows[i][1].startswith("- "):
        out.append(_parse_scalar(rows[i][1][2:]))
        i += 1
    return out, i


def _yaml_map(rows: list, i: int, indent: int) -> tuple[dict, int]:
    out: dict = {}
    while i < len(rows) and rows[i][0] >= indent:
        ind, text = rows[i]
        m = KEY_RE.match(text)
        if ind > indent or not m:  # stray line: skip it rather than misread it
            i += 1
            continue
        key, val = m.group(1).strip(), (m.group(2) or "").strip()
        i += 1
        if val:
            out[key] = _parse_scalar(val)
        elif i < len(rows) and rows[i][1].startswith("- ") and rows[i][0] >= indent:
            out[key], i = _yaml_list(rows, i, rows[i][0])
        elif i < len(rows) and rows[i][0] > indent:
            out[key], i = _yaml_map(rows, i, rows[i][0])
        else:
            out[key] = []
    return out, i


# Paths that belong to one blueprint: top-level keys in a single-blueprint config, `path`, `decisions`,
# `checklist` per id under `blueprints:`.
PATH_KEYS = ("blueprint_path", "decisions_path", "review_checklist_path")
# Settings a `blueprints:` entry may override; the top-level value (or the default) applies otherwise.
PER_BLUEPRINT_KEYS = ("constitution_sections", "plan_sections", "second_level_types")


def load_config(root: Path) -> dict:
    """The extension config. `blueprints` maps each blueprint id to its own settings; a config without
    that map has one blueprint, IMPLICIT_ID, built from the top-level keys (and `implicit` is true)."""
    ext_dir = root / ".specify" / "extensions" / EXT_ID
    return config_from([load_simple_yaml(ext_dir / f"{EXT_ID}-config.yml"), load_simple_yaml(ext_dir / f"{EXT_ID}-config.local.yml")])


def config_from(raws: list) -> dict:
    """The config from parsed files, later ones on top (the `.local.yml` file overrides)."""
    cfg = dict(DEFAULTS)
    blueprints: dict = {}
    top: set = set()
    effort_src: dict[str, str] = {}  # step -> "effort" | "agents" (tracks which key won last)
    for raw in raws:
        for k, v in raw.items():
            if v == [] and k not in ("rules_files",):
                continue
            if k == "blueprints":
                if not isinstance(v, dict):
                    raise ConfigError("`blueprints` must map each blueprint id to its settings (path, decisions, …)")
                for bid, spec in v.items():
                    spec = spec if isinstance(spec, dict) else {"path": spec}
                    blueprints.setdefault(str(bid), {}).update({sk: sv for sk, sv in spec.items() if sv != []})
            elif k == "repositories" and isinstance(v, dict) and isinstance(cfg.get("repositories"), dict) and k in top:
                cfg[k] = merge_repositories(cfg[k], v)
            elif k == "agents" and isinstance(v, dict) and isinstance(cfg.get("agents"), dict) and k in top:
                merged_a = {r: (dict(s) if isinstance(s, dict) else s) for r, s in cfg[k].items()}
                for role, spec in v.items():
                    if isinstance(spec, dict) and isinstance(merged_a.get(role), dict):
                        cur = dict(merged_a[role])
                        if "models" in spec:
                            if isinstance(spec["models"], dict) and isinstance(cur.get("models"), dict):
                                cur["models"] = {**cur["models"], **spec["models"]}
                            else:
                                cur["models"] = spec["models"]
                        if "skills" in spec:
                            if isinstance(spec["skills"], list) and isinstance(cur.get("skills"), list):
                                cur["skills"] = list(dict.fromkeys([*cur["skills"], *spec["skills"]]))
                            elif isinstance(spec["skills"], str) and spec["skills"].strip() and isinstance(cur.get("skills"), list):
                                cur["skills"] = list(dict.fromkeys([*cur["skills"], spec["skills"].strip()]))
                            else:
                                cur["skills"] = spec["skills"]
                        cur.update({sk: sv for sk, sv in spec.items() if sk not in ("models", "skills")})
                        merged_a[role] = cur
                    else:
                        merged_a[role] = spec
                    if role in EFFORT_STEPS and isinstance(spec, dict) and "effort" in spec:
                        effort_src[role] = "agents"
                cfg[k] = merged_a
            elif k == "build" and isinstance(v, dict) and isinstance(cfg.get("build"), dict) and k in top:
                cur_b = dict(cfg[k])
                if "skills" in v:
                    if isinstance(v["skills"], list) and isinstance(cur_b.get("skills"), list):
                        cur_b["skills"] = list(dict.fromkeys([*cur_b["skills"], *v["skills"]]))
                    elif isinstance(v["skills"], str) and v["skills"].strip() and isinstance(cur_b.get("skills"), list):
                        cur_b["skills"] = list(dict.fromkeys([*cur_b["skills"], v["skills"].strip()]))
                    else:
                        cur_b["skills"] = v["skills"]
                cur_b.update({bk: bv for bk, bv in v.items() if bk != "skills"})
                cfg[k] = cur_b
            else:
                cfg[k] = v
                top.add(k)
                if k == "effort" and isinstance(v, dict):
                    for step in v:
                        if step in EFFORT_STEPS:
                            effort_src[step] = "effort"
                elif k == "agents" and isinstance(v, dict):
                    for step in EFFORT_STEPS:
                        if isinstance(v.get(step), dict) and "effort" in v[step]:
                            effort_src[step] = "agents"
    try:
        schema = int(cfg.get("schema") or SCHEMA)
    except (TypeError, ValueError):
        raise ConfigError("`schema` must be a number")
    if schema > SCHEMA:
        raise ConfigError(f"the config is schema {schema}; this extension reads schema {SCHEMA}. Update the extension.")
    if schema < SCHEMA:
        raise ConfigError(f"the config is schema {schema}; run `blueprint.py migrate` to upgrade it to schema {SCHEMA}")
    cfg["schema"] = schema
    if blueprints:
        clash = sorted(top & set(PATH_KEYS))
        if clash:
            raise ConfigError(
                f"{', '.join(clash)} at the top level of a config with `blueprints:` is ambiguous; "
                "set `path`, `decisions` and `checklist` under each blueprint id instead"
            )
        for bid in blueprints:
            if not BLUEPRINT_ID_RE.match(bid):
                raise ConfigError(f"blueprint id '{bid}' must be lowercase letters, digits and hyphens")
        if cfg.get("default_blueprint") and cfg["default_blueprint"] not in blueprints:
            raise ConfigError(f"default_blueprint '{cfg['default_blueprint']}' is not under `blueprints:`")
        cfg["implicit"] = False
    else:
        env_path = os.environ.get("SPECKIT_BLUEPRINT_BLUEPRINT_PATH")
        if env_path:
            cfg["blueprint_path"] = env_path
        blueprints = {IMPLICIT_ID: {}}
        cfg["implicit"] = True
    cfg["blueprints"] = blueprints
    cfg["effort"] = effort_config(cfg.get("effort"))
    try:
        passes = int(str(cfg.get("review_passes", DEFAULTS["review_passes"])).strip())
    except ValueError:
        passes = 0
    if not 1 <= passes <= 20:
        raise ConfigError(f"review_passes: '{cfg.get('review_passes')}' must be a number of passes (1 to 20)")
    cfg["review_passes"] = passes
    cfg["build"] = build_config(cfg.get("build"))
    raw_agents = cfg.get("agents")
    cfg["agents"] = agents_config(raw_agents, cfg["effort"])
    # Sync effort <-> agents.<step>.effort respecting last-writer-wins across config + .local.yml.
    for step in EFFORT_STEPS:
        if "agents" in top and isinstance(raw_agents, dict) and effort_src.get(step) == "agents" \
                and isinstance(raw_agents.get(step), dict) and "effort" in raw_agents[step]:
            lvl = cfg["agents"][step]["effort"]
            if lvl == "session":
                cfg["effort"].pop(step, None)
            else:
                cfg["effort"][step] = lvl
        elif effort_src.get(step) == "effort":
            cfg["agents"][step]["effort"] = cfg["effort"].get(step, "session")
    # Sync legacy effort_model into agents.{discover,amend,review}.model when role model is still inherit.
    eff_model = str(cfg.get("effort_model") or "inherit").strip() or "inherit"
    if eff_model != "inherit":
        for step in EFFORT_STEPS:
            if cfg["agents"][step].get("model") == "inherit":
                cfg["agents"][step]["model"] = eff_model
    # Track whether agents.builder.effort was explicitly configured by the user.
    cfg["_explicit_builder_effort"] = bool(
        "agents" in top and isinstance(raw_agents, dict)
        and isinstance(raw_agents.get("builder"), dict) and "effort" in raw_agents["builder"]
    )
    # Merge builder role skills with build.skills so the PreToolUse skill gate enforces both.
    merged_skills = list(dict.fromkeys([*(cfg["build"].get("skills") or []), *(cfg["agents"]["builder"].get("skills") or [])]))
    cfg["build"]["skills"] = merged_skills
    cfg["agents"]["builder"]["skills"] = list(merged_skills)
    raw_am = cfg.get("agents_md", "auto")
    if isinstance(raw_am, bool):
        cfg["agents_md"] = raw_am
    else:
        am_s = str(raw_am).strip().lower()
        if am_s not in ("auto", "true", "false"):
            raise ConfigError(f"agents_md: '{raw_am}' must be auto, true or false")
        cfg["agents_md"] = True if am_s == "true" else (False if am_s == "false" else "auto")
    raw_rf = cfg.get("rules_files")
    if raw_rf is None:
        raw_rf = []
    elif isinstance(raw_rf, str):
        raw_rf = [raw_rf] if raw_rf.strip() else []
    elif not isinstance(raw_rf, list):
        raise ConfigError("`rules_files` must be a list of relative file paths (e.g. [AGENTS.md, GEMINI.md])")
    cleaned_rf: list[str] = []
    for item in raw_rf:
        p = Path(str(item).strip())
        if not str(item).strip():
            continue
        if p.is_absolute() or ".." in p.parts:
            raise ConfigError(f"rules_files: '{item}' must be a relative path inside the project root")
        norm = p.as_posix()
        if norm and norm != "." and norm not in cleaned_rf:
            cleaned_rf.append(norm)
    cfg["rules_files"] = cleaned_rf
    cfg["repositories"] = repo_entries(cfg)
    seen: dict = {}
    for bid in blueprints:
        b = bp_config(cfg, bid)
        if b["prefix"] and not re.match(r"^[A-Za-z][A-Za-z0-9]*$", b["prefix"]):
            raise ConfigError(f"prefix '{b['prefix']}' of blueprint '{bid}' must be letters and digits")
        for key in PATH_KEYS:
            p = os.path.normpath(b[key])
            if p in seen:
                raise ConfigError(f"blueprints '{seen[p]}' and '{bid}' both use {p}; give each its own file")
            seen[p] = bid
    return cfg


def effort_config(value) -> dict:
    """The steps that run at a guaranteed level: the defaults, with the config's `effort:` on top. A
    level of `session` (or `none`) takes the step off the list."""
    out = dict(DEFAULTS["effort"])
    if value in (None, [], out):
        return out
    if not isinstance(value, dict):
        raise ConfigError("`effort` must map steps (" + ", ".join(EFFORT_STEPS) + ") to a level")
    for step, level in value.items():
        if step not in EFFORT_STEPS:
            raise ConfigError(
                f"effort: '{step}' cannot run at a guaranteed level (only {', '.join(EFFORT_STEPS)} do; "
                "every other step runs at the session's level)"
            )
        level = str(level).strip().lower()
        if level in ("session", "none", "off", "false"):
            out.pop(step, None)
            continue
        if level not in EFFORT_LEVELS:
            raise ConfigError(f"effort: '{level}' for {step} is not one of {', '.join(EFFORT_LEVELS)} or session")
        out[step] = level
    return out


def build_config(value) -> dict:
    """`build:` with its defaults; every key is optional."""
    out = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULTS["build"].items()}
    if value in (None, [], {}):
        return out
    if isinstance(value, str):
        value = {"mode": value}
    if not isinstance(value, dict):
        raise ConfigError("`build` must be a map (mode, max_parallel, min_chain_tasks, skills)")
    unknown = sorted(set(value) - set(out))
    if unknown:
        raise ConfigError(f"build: unknown key(s) {', '.join(unknown)} (known: {', '.join(out)})")
    mode = str(value.get("mode", out["mode"])).strip().lower()
    if mode not in BUILD_MODES:
        raise ConfigError(f"build.mode: '{mode}' is not one of {', '.join(BUILD_MODES)}")
    out["mode"] = mode
    for key, lo, hi in (("max_parallel", 1, 8), ("min_chain_tasks", 1, 50)):
        if key in value:
            try:
                n = int(str(value[key]).strip())
            except ValueError:
                n = 0
            if not lo <= n <= hi:
                raise ConfigError(f"build.{key}: '{value[key]}' must be a number from {lo} to {hi}")
            out[key] = n
    for key in ("skills",):
        v = value.get(key, [])
        v = [v] if isinstance(v, str) and v else (v or [])
        if not isinstance(v, list):
            raise ConfigError(f"build.{key} must be a list")
        out[key] = [str(x).strip() for x in v if str(x).strip()]
    return out


def effort_rank(level: str | None) -> int:
    return EFFORT_LEVELS.index(level) if level in EFFORT_LEVELS else -1


def agents_config(value, effort_map: dict | None = None) -> dict:
    """Normalise `agents:` role → {model, effort, tier, models?} with dynamic model & role support.
    Accepts any non-empty model string (works with any agentic host: Antigravity, Claude Code, Codex, etc.)
    and any custom role name."""
    out = {role: dict(spec) for role, spec in DEFAULTS["agents"].items()}
    if effort_map:
        for step in EFFORT_STEPS:
            if step in effort_map:
                out[step]["effort"] = effort_map[step]
    if value in (None, [], {}):
        return out
    if not isinstance(value, dict):
        raise ConfigError("`agents` must map role names to {model, effort, tier, models}")
    for role, spec in value.items():
        rname = str(role).strip()
        if not isinstance(spec, dict):
            raise ConfigError(f"agents.{rname} must be a map (model, effort, tier, models, skills)")
        bad = sorted(set(spec) - set(AGENT_KEYS))
        if bad:
            raise ConfigError(f"agents.{rname}: unknown key(s) {', '.join(bad)} (known: {', '.join(AGENT_KEYS)})")
        entry = dict(out.get(rname) or {"model": "inherit", "effort": "medium", "skills": []})
        entry["skills"] = list(entry.get("skills") or [])
        if "model" in spec and spec["model"] is not None:
            if not isinstance(spec["model"], str) or not spec["model"].strip():
                raise ConfigError(f"agents.{rname}.model must be a non-empty string")
            entry["model"] = spec["model"].strip()
        if "effort" in spec and spec["effort"] is not None and str(spec["effort"]).strip():
            lvl = str(spec["effort"]).strip().lower()
            if lvl not in (*EFFORT_LEVELS, "session"):
                raise ConfigError(f"agents.{rname}.effort: '{lvl}' is not one of {', '.join(EFFORT_LEVELS)} or session")
            entry["effort"] = lvl
        if "tier" in spec and spec["tier"] is not None and str(spec["tier"]).strip():
            entry["tier"] = str(spec["tier"]).strip().lower()
        if "models" in spec and spec["models"] is not None:
            if not isinstance(spec["models"], dict):
                raise ConfigError(f"agents.{rname}.models must be a map of host → model name")
            entry["models"] = {str(k).strip(): str(v).strip() for k, v in spec["models"].items() if v is not None and str(v).strip()}
        if "skills" in spec and spec["skills"] is not None:
            sk = [spec["skills"]] if isinstance(spec["skills"], str) and spec["skills"] else spec["skills"]
            if not isinstance(sk, list):
                raise ConfigError(f"agents.{rname}.skills must be a list of skill names")
            added = [str(x).strip() for x in sk if str(x).strip()]
            entry["skills"] = list(dict.fromkeys([*entry["skills"], *added]))
        out[rname] = entry
    return out


def merge_repositories(shared: dict, local: dict) -> dict:
    """The local file's `repositories:` on top of the shared one, setting by setting: `core: {remote: …}` there
    changes core's remote and keeps its path and gate."""
    def as_map(spec) -> dict:
        if isinstance(spec, dict):
            return spec
        return {} if spec in (None, "", [], {}) else {"path": spec}

    out = dict(shared)
    for name, spec in local.items():
        out[name] = {**as_map(out.get(name)), **as_map(spec)}
    return out


def repo_entries(cfg: dict) -> dict:
    """`repositories:` normalised: name -> {name, path, remote, gate, base, branch_prefix}. Paths are as
    written (relative to the hub's main checkout); repos.registry() resolves them."""
    raw = cfg.get("repositories") or {}
    if isinstance(raw, dict) and raw and all(isinstance(v, dict) and "name" in v for v in raw.values()):
        return raw  # already normalized
    if not isinstance(raw, dict):
        raise ConfigError("`repositories` must map each repository name to its settings (path, gate, …)")
    out = {}
    for name, spec in raw.items():
        name = str(name)
        if not REPO_NAME_RE.match(name):
            raise ConfigError(f"repository name '{name}' must be letters, digits, '.', '_' and '-'")
        spec = spec if isinstance(spec, dict) else {"path": spec}
        unknown = sorted(set(spec) - set(REPO_KEYS))
        if unknown:
            raise ConfigError(f"repository '{name}': unknown key(s) {', '.join(unknown)} (known: {', '.join(REPO_KEYS)})")
        out[name] = {
            "name": name,
            "path": str(spec.get("path") or f"../{name}"),
            "remote": str(spec.get("remote") or ""),
            "gate": str(spec.get("gate") or ""),
            "base": str(spec.get("base") or ""),
            "branch_prefix": None if spec.get("branch_prefix") in (None, []) else str(spec.get("branch_prefix")),
        }
    return out


def git_extension_prefix(root: Path) -> str:
    """`branch_prefix` from Spec Kit's git extension config, if the project uses it."""
    data = load_simple_yaml(root / ".specify" / "extensions" / "git" / "git-config.yml")
    v = data.get("branch_prefix")
    return str(v) if isinstance(v, str) else ""


def branch_prefix_for(cfg: dict, root: Path, repo: dict | None) -> str:
    """A repository's own `branch_prefix`, else the config's, else Spec Kit's git extension's, else ''."""
    cfg = cfg.get("_cfg", cfg)
    if repo and repo.get("branch_prefix") is not None:
        return repo["branch_prefix"]
    if cfg.get("branch_prefix") is not None and cfg.get("branch_prefix") != []:
        return str(cfg["branch_prefix"])
    return git_extension_prefix(root)


def sibling_path(path: str, name: str) -> str:
    """docs/desk/BLUEPRINT.md → docs/desk/DECISIONS.md; docs/DESK-BLUEPRINT.md → docs/DESK-DECISIONS.md."""
    head, tail = os.path.split(path)
    stem = os.path.splitext(tail)[0]
    new = stem.replace("BLUEPRINT", name) if "BLUEPRINT" in stem else f"{stem}-{name}"
    return f"{head}/{new}.md" if head else f"{new}.md"


def default_id(cfg: dict) -> str:
    cfg = cfg.get("_cfg", cfg)
    return cfg.get("default_blueprint") or next(iter(cfg["blueprints"]))


def bp_config(cfg: dict, bid: str | None = None) -> dict:
    """The config with one blueprint's settings filled in: blueprint_path, decisions_path,
    review_checklist_path, the section lists, prefix, sources, number_base. `_cfg` keeps the whole
    config for lookups across blueprints."""
    cfg = cfg.get("_cfg", cfg)
    bid = bid or default_id(cfg)
    spec = cfg["blueprints"][bid]
    b = dict(cfg)
    if cfg["implicit"]:
        path, decisions, checklist, prefix = cfg["blueprint_path"], cfg["decisions_path"], cfg["review_checklist_path"], ""
    else:
        path = str(spec.get("path") or f"docs/{bid}/BLUEPRINT.md")
        decisions = str(spec.get("decisions") or sibling_path(path, "DECISIONS"))
        checklist = str(spec.get("checklist") or sibling_path(path, "REVIEW-CHECKLIST"))
        prefix = spec.get("prefix")
        if prefix is None:
            prefix = bid.upper().replace("-", "") if len(cfg["blueprints"]) > 1 else ""
    sources = spec.get("sources") or []
    try:
        number_base = int(spec.get("number_base") or 0)
    except ValueError:
        raise ConfigError(f"number_base of blueprint '{bid}' must be a number")
    b.update(
        {k: spec.get(k, cfg.get(k)) for k in PER_BLUEPRINT_KEYS},
        _cfg=cfg,
        id=bid,
        blueprint_path=path,
        decisions_path=decisions,
        review_checklist_path=checklist,
        prefix=str(prefix or ""),
        sources=[str(s) for s in (sources if isinstance(sources, list) else [sources])],
        number_base=number_base,
        is_default=(bid == default_id(cfg)),
        multi=len(cfg["blueprints"]) > 1,
    )
    return b


def resolve_id(cfg: dict, key: str) -> str:
    """A blueprint id from an id or a prefix, case-insensitive."""
    cfg = cfg.get("_cfg", cfg)
    for bid in cfg["blueprints"]:
        prefix = bp_config(cfg, bid)["prefix"]
        if key.lower() == bid or (prefix and key.upper() == prefix.upper()):
            return bid
    raise ConfigError(f"no blueprint '{key}' in the config (configured: {', '.join(cfg['blueprints'])})")


def split_qualified(cfg: dict, token: str) -> tuple[str | None, str]:
    """`desk:E01` or `DESK:DR-03` → ('desk', 'E01'); an unqualified token → (None, token)."""
    left, sep, right = token.partition(":")
    if sep and left and right:
        return resolve_id(cfg, left), right
    return None, token


def trace_blueprint_id(cfg: dict, trace: dict) -> str | None:
    """The blueprint a compiled feature belongs to: its `blueprint_id` (schema 2 writes it always). A
    trace without one is a legacy folder: `blueprint.py migrate` adds it; until then it belongs to the
    blueprint whose path it was compiled from."""
    cfg = cfg.get("_cfg", cfg)
    bid = trace.get("blueprint_id")
    if bid in cfg["blueprints"]:
        return bid
    if bid == IMPLICIT_ID and cfg["implicit"]:
        return IMPLICIT_ID
    rel = trace.get("blueprint")
    if (not bid or bid == IMPLICIT_ID) and rel:
        for other in cfg["blueprints"]:
            if os.path.normpath(bp_config(cfg, other)["blueprint_path"]) == os.path.normpath(rel):
                return other
    return None


def active_blueprint_id(root: Path, cfg: dict) -> str | None:
    fd = active_feature(root)
    trace = read_trace(root / fd) if fd else None
    return trace_blueprint_id(cfg, trace) if trace else None


def select_id(root: Path, cfg: dict, wanted: str | None = None) -> str:
    """--blueprint, else SPECKIT_BLUEPRINT, else the active feature's blueprint, else the default."""
    wanted = wanted or os.environ.get("SPECKIT_BLUEPRINT")
    if wanted:
        return resolve_id(cfg, wanted)
    return active_blueprint_id(root, cfg) or default_id(cfg)
