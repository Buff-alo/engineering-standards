#!/usr/bin/env python3
"""SessionStart hook: detect workspace stack and inject resolved standards paths."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys

from _git_state import get_git_snapshot_hash, get_state_file, load_state, save_state
from _versioning import detect_versioning, format_session_summary

MAX_READ_BYTES = 256 * 1024

CORE_FILES = (
    "core/ENGINEERING.md",
    "core/PERSONAS.md",
    "core/WORKFLOW.md",
    "core/QUALITY-GATES.md",
)

PROFILE_ORDER = (
    "profiles/backend/python-backend.md",
    "profiles/backend/java-springboot.md",
    "profiles/backend/php-laravel.md",
    "profiles/backend/php-laravel-11.md",
    "profiles/frontend/react.md",
    "profiles/frontend/nextjs.md",
    "profiles/mobile/react-native.md",
    "profiles/systems/rust.md",
    "profiles/systems/tauri.md",
    "profiles/infrastructure/devsecops.md",
    "profiles/ai/ai-llm.md",
)

PYTHON_AI_DEPS = (
    "openai",
    "anthropic",
    "google-genai",
    "google-generativeai",
    "langchain",
    "llama-index",
    "llamaindex",
    "litellm",
    "pydantic-ai",
    "transformers",
    "vllm",
    "chromadb",
    "qdrant-client",
    "pinecone",
    "pgvector",
    "sentence-transformers",
    "ollama",
)

JS_AI_DEPS = frozenset(
    {
        "openai",
        "@anthropic-ai/sdk",
        "@google/genai",
        "@google/generative-ai",
        "ai",
        "langchain",
        "@langchain/core",
        "llamaindex",
        "@modelcontextprotocol/sdk",
    }
)

LARAVEL_11_RE = re.compile(r"^(?:v?11(?:\.|[-*]|$)|[\^~>=<]*\s*v?11(?:\.|$))")
LARAVEL_12_PLUS_RE = re.compile(r"(?:^|[\s|,])[\^~>=<]*\s*v?(?:1[2-9]|[2-9]\d)(?:\.|$)")
DEP_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9._-]*")


def safe_read_text(workspace: Path, rel_path: str) -> str | None:
    """Read a workspace-contained file up to MAX_READ_BYTES, rejecting escaping symlinks."""
    try:
        resolved_ws = workspace.resolve()
        candidate = (workspace / rel_path).resolve()
        if not candidate.is_relative_to(resolved_ws) or not candidate.is_file():
            return None
        with candidate.open("rb") as fh:
            data = fh.read(MAX_READ_BYTES + 1)
        if len(data) > MAX_READ_BYTES:
            return None
        return data.decode("utf-8", errors="ignore")
    except OSError:
        return None


def safe_read_json(workspace: Path, rel_path: str) -> dict | None:
    """Read and parse a JSON object file safely."""
    text = safe_read_text(workspace, rel_path)
    if text is None:
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def safe_exists(workspace: Path, rel_path: str) -> bool:
    """Return True if rel_path exists and resolves inside workspace."""
    try:
        resolved_ws = workspace.resolve()
        candidate = (workspace / rel_path).resolve()
        return candidate.is_relative_to(resolved_ws) and candidate.exists()
    except OSError:
        return False


def has_top_level_match(workspace: Path, predicate) -> bool:
    """Check top-level directory entries without recursing into large trees."""
    try:
        with os.scandir(workspace) as entries:
            for entry in entries:
                if predicate(entry):
                    return True
    except OSError:
        return False
    return False


def detect_laravel_profile(workspace: Path) -> str | None:
    """Inspect composer.json (and small composer.lock) to distinguish Laravel 11 vs. 12/13+."""
    composer = safe_read_json(workspace, "composer.json")
    if composer is not None:
        require = composer.get("require")
        if isinstance(require, dict) and "laravel/framework" in require:
            constraint = str(require["laravel/framework"]).strip()
            if LARAVEL_11_RE.match(constraint) and not LARAVEL_12_PLUS_RE.search(constraint):
                return "profiles/backend/php-laravel-11.md"
            return "profiles/backend/php-laravel.md"

    lock = safe_read_json(workspace, "composer.lock")
    if lock is not None:
        packages = lock.get("packages")
        if isinstance(packages, list):
            for pkg in packages:
                if isinstance(pkg, dict) and pkg.get("name") == "laravel/framework":
                    version = str(pkg.get("version", "")).strip()
                    if LARAVEL_11_RE.match(version):
                        return "profiles/backend/php-laravel-11.md"
                    return "profiles/backend/php-laravel.md"
    return None


def detect_python_ai(workspace: Path) -> bool:
    """Check Python manifests for substantial AI/LLM dependencies."""
    for manifest in ("pyproject.toml", "requirements.txt"):
        text = safe_read_text(workspace, manifest)
        if text is None:
            continue
        tokens = set(DEP_TOKEN_RE.findall(text.lower()))
        if any(dep in tokens for dep in PYTHON_AI_DEPS):
            return True
    return False


def detect_infra(workspace: Path) -> bool:
    """Detect container, IaC, Kubernetes, or GitHub Actions files."""
    infra_files = (
        "Dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
        "compose.yml",
        "compose.yaml",
    )
    if any(safe_exists(workspace, name) for name in infra_files):
        return True
    if has_top_level_match(workspace, lambda e: e.name.endswith(".tf") and e.is_file(follow_symlinks=False)):
        return True
    k8s_dir = workspace / "k8s"
    if safe_exists(workspace, "k8s") and k8s_dir.is_dir():
        return True
    workflows_dir = workspace / ".github" / "workflows"
    if safe_exists(workspace, ".github/workflows") and workflows_dir.is_dir():
        return has_top_level_match(
            workflows_dir,
            lambda e: e.name.endswith((".yml", ".yaml")) and e.is_file(follow_symlinks=False),
        )
    return False


def detect_profiles(workspace: Path) -> list[str]:
    """Return matched profile paths (with companions) in canonical order."""
    matched: set[str] = set()

    if any(safe_exists(workspace, f) for f in ("pyproject.toml", "uv.lock", "requirements.txt")):
        matched.add("profiles/backend/python-backend.md")
        if detect_python_ai(workspace):
            matched.add("profiles/ai/ai-llm.md")

    if any(safe_exists(workspace, f) for f in ("pom.xml", "build.gradle", "build.gradle.kts")):
        matched.add("profiles/backend/java-springboot.md")

    laravel_profile = detect_laravel_profile(workspace)
    if laravel_profile is not None:
        matched.add(laravel_profile)

    if any(safe_exists(workspace, f) for f in ("Cargo.toml", "Cargo.lock")):
        matched.add("profiles/systems/rust.md")

    if safe_exists(workspace, "tauri.conf.json") or safe_exists(workspace, "src-tauri/tauri.conf.json"):
        matched.update(
            {
                "profiles/systems/tauri.md",
                "profiles/systems/rust.md",
                "profiles/frontend/react.md",
            }
        )

    pkg = safe_read_json(workspace, "package.json")
    if pkg is not None:
        deps: dict = {}
        for section in ("dependencies", "devDependencies"):
            block = pkg.get(section)
            if isinstance(block, dict):
                deps.update(block)
        if "next" in deps:
            matched.update({"profiles/frontend/nextjs.md", "profiles/frontend/react.md"})
        if "react-native" in deps or "expo" in deps:
            matched.add("profiles/mobile/react-native.md")
        if "react" in deps:
            matched.add("profiles/frontend/react.md")
        if "@tauri-apps/api" in deps or "@tauri-apps/cli" in deps:
            matched.update(
                {
                    "profiles/systems/tauri.md",
                    "profiles/systems/rust.md",
                    "profiles/frontend/react.md",
                }
            )
        if any(dep in deps for dep in JS_AI_DEPS):
            matched.add("profiles/ai/ai-llm.md")

    app_json = safe_read_json(workspace, "app.json")
    if app_json is not None and "expo" in app_json:
        matched.add("profiles/mobile/react-native.md")

    if detect_infra(workspace):
        matched.add("profiles/infrastructure/devsecops.md")

    return [p for p in PROFILE_ORDER if p in matched]


def resolve_workspace(payload: dict) -> Path | None:
    """Extract the workspace directory from SessionStart stdin payload."""
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd.strip():
        candidate = Path(cwd)
        if candidate.is_dir():
            return candidate
    workspaces = payload.get("workspacePaths")
    if isinstance(workspaces, list):
        for item in workspaces:
            if isinstance(item, str) and item.strip():
                candidate = Path(item)
                if candidate.is_dir():
                    return candidate
    return None


def resolve_plugin_root() -> Path:
    """Resolve plugin root via PLUGIN_ROOT env var or script parent directory."""
    env_root = os.environ.get("PLUGIN_ROOT")
    if env_root:
        candidate = Path(env_root)
        if candidate.is_dir():
            return candidate.resolve()
    return Path(__file__).resolve().parent.parent


def build_message(plugin_root: Path, workspace: Path, profiles: list[str]) -> str:
    """Format a concise SessionStart instruction pointing to canonical files."""
    lines = [
        "Engineering Standards plugin active. Read these canonical files before substantive design, implementation, or review work:",
        "",
        "Core standards:",
    ]
    for rel in CORE_FILES:
        target = plugin_root / rel
        if target.is_file():
            lines.append(f"- {target}")

    existing_profiles = [plugin_root / rel for rel in profiles if (plugin_root / rel).is_file()]
    lines.append("")
    if existing_profiles:
        lines.append("Detected stack profiles (including companions):")
        for target in existing_profiles:
            lines.append(f"- {target}")
    else:
        lines.append(
            "No stack profiles auto-detected at workspace root. Run the standards-detect-stack skill if inspecting a subdirectory or monorepo."
        )

    if safe_exists(workspace, "project-profile.md"):
        lines.append("")
        lines.append(f"Workspace project contract detected: {workspace / 'project-profile.md'}")
        lines.append("Apply core/WORKFLOW.md Section 1.4 precedence and override boundaries.")

    try:
        version_report = detect_versioning(workspace)
        lines.append("")
        lines.append(format_session_summary(version_report))
    except Exception:
        pass

    return "\n".join(lines)


def record_session_baseline(payload: dict, workspace: Path) -> None:
    """Snapshot the workspace git state at SessionStart so Stop ignores pre-existing diffs."""
    state_file = get_state_file(payload.get("artifactDirectoryPath"))
    if state_file is None:
        return
    snapshot = get_git_snapshot_hash(workspace)
    if snapshot is None:
        return
    conv_id = str(payload.get("conversationId") or "default")
    try:
        state = load_state(state_file)
        existing = state.get(conv_id) or {"baseline": None, "reminded": None, "mutated": False}
        if existing.get("baseline") is None:
            existing["baseline"] = snapshot
            if existing.get("mutated") is None:
                existing["mutated"] = False
            state[conv_id] = existing
            save_state(state_file, state)
    except OSError:
        return


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            print("{}")
            return 0

        workspace = resolve_workspace(payload)
        if workspace is None:
            print("{}")
            return 0

        record_session_baseline(payload, workspace)
        plugin_root = resolve_plugin_root()
        profiles = detect_profiles(workspace)
        message = build_message(plugin_root, workspace, profiles)
        result = {"injectSteps": [{"systemMessage": {"systemMessage": message}}]}
        print(json.dumps(result))
        return 0
    except Exception:
        print("{}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
