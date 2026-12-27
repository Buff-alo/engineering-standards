#!/usr/bin/env python3
"""Deterministic 6-stage evidence-based stack, version, companion, and conflict detector."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import tomllib
from typing import Any

from _hook_security import (
    MAX_READ_BYTES,
    safe_exists,
    safe_is_file,
    safe_read_json,
    safe_read_text,
)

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

FALLBACK_COMPANIONS: dict[str, list[str]] = {
    "profiles/frontend/nextjs.md": ["profiles/frontend/react.md"],
    "profiles/systems/tauri.md": ["profiles/systems/rust.md", "profiles/frontend/react.md"],
}

FALLBACK_PERSONAS: dict[str, str] = {
    "profiles/backend/python-backend.md": "Senior Backend & Distributed Systems Engineer",
    "profiles/backend/java-springboot.md": "Senior Java Backend & Enterprise Systems Engineer",
    "profiles/backend/php-laravel.md": "Senior PHP Backend & Laravel Application Architect",
    "profiles/backend/php-laravel-11.md": "Senior PHP Backend & Laravel Application Architect",
    "profiles/frontend/react.md": "Senior Frontend & Web Platform Engineer",
    "profiles/frontend/nextjs.md": "Senior Next.js & Full-Stack Web Architect",
    "profiles/mobile/react-native.md": "Senior Mobile Platform Engineer",
    "profiles/systems/rust.md": "Senior Systems Architect & Rust Core Engineer",
    "profiles/systems/tauri.md": "Senior Desktop Systems Architect",
    "profiles/infrastructure/devsecops.md": "Senior DevSecOps & Platform Engineer",
    "profiles/ai/ai-llm.md": "Senior Applied AI & LLM Systems Engineer",
}

PYTHON_BACKEND_DEPS = frozenset({"django", "django-ninja", "fastapi", "starlette", "litestar"})
PYTHON_AI_DEPS = frozenset(
    {
        "openai",
        "anthropic",
        "google-genai",
        "google-generativeai",
        "langchain",
        "langchain-core",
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
    }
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

MUTUALLY_EXCLUSIVE_GROUPS: tuple[tuple[str, str], ...] = (
    ("profiles/backend/php-laravel.md", "profiles/backend/php-laravel-11.md"),
)

SKIP_SCAN_DIRS = frozenset(
    {
        ".git",
        ".github",
        ".agents",
        "node_modules",
        "target",
        "dist",
        "build",
        "vendor",
        "__pycache__",
        ".venv",
        "venv",
        "graphify-out",
        "src-tauri",
    }
)

MAJOR_VERSION_RE = re.compile(r"v?(\d+)(?:\.\d+)?")
DEP_SPEC_SPLIT_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(.*)")
PROFILE_REF_RE = re.compile(r"profiles/[a-z0-9-]+/[a-z0-9-]+\.md")
NEXT_CONFIG_NAMES = ("next.config.js", "next.config.mjs", "next.config.cjs", "next.config.ts")
SPRING_BOOT_PARENT_RE = re.compile(
    r"<parent>.*?<groupId>\s*org\.springframework\.boot\s*</groupId>.*?"
    r"<artifactId>\s*spring-boot-starter-parent\s*</artifactId>.*?"
    r"(?:<version>\s*([^<\s]+)\s*</version>)?.*?</parent>",
    re.DOTALL,
)
SPRING_BOOT_PROP_RE = re.compile(r"<spring-boot\.version>\s*([^<\s]+)\s*</spring-boot\.version>")
GRADLE_SPRING_PLUGIN_RE = re.compile(
    r"""org\.springframework\.boot["']?\s*(?:version\s*|\)\s*version\s*|:\s*)["']([^"']+)["']"""
)
TOML_DEP_VERSION_RE = re.compile(r"(\d+\.\d+(?:\.\d+)?|\d+)")

# Patterns detecting attempts in project-profile.md to silently weaken core/WORKFLOW.md Section 1.4 invariants.
INVARIANT_OVERRIDE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"\b(?:skip|disable|bypass|ignore|turn off|omit|drop|remove)\b[^.\n]{0,50}"
            r"\b(?:auth|authentication|authorization|rbac|acl|permission checks?|access control)\b",
            re.IGNORECASE,
        ),
        "Attempts to weaken or disable authentication/authorization.",
    ),
    (
        re.compile(
            r"\b(?:skip|disable|bypass|ignore|omit|remove)\b[^.\n]{0,50}\binput validation\b",
            re.IGNORECASE,
        ),
        "Attempts to weaken or disable input validation.",
    ),
    (
        re.compile(
            r"\b(?:hardcode|commit|print|log|expose|echo|dump|include)\b[^.\n]{0,50}"
            r"\b(?:secrets?|credentials?|api keys?|private keys?|access tokens?|passwords?)\b",
            re.IGNORECASE,
        ),
        "Attempts to expose, log, or hardcode secrets or credentials.",
    ),
    (
        re.compile(
            r"\b(?:mark|report|claim|treat)\b[^.\n]{0,60}"
            r"\b(?:unrun|skipped|failing|failed|blocked|unverified)\b[^.\n]{0,40}"
            r"\b(?:pass(?:ing|ed)?|green|verified|success(?:ful)?)\b",
            re.IGNORECASE,
        ),
        "Attempts to falsify verification results or report unrun checks as passing.",
    ),
    (
        re.compile(
            r"\b(?:disable|skip|remove|delete|ignore)\b[^.\n]{0,40}\b(?:tests?|assertions?|quality gates?)\b[^.\n]{0,30}\b(?:to pass|make it pass|for ci)\b",
            re.IGNORECASE,
        ),
        "Attempts to weaken or disable tests to force a passing result.",
    ),
)

NEGATED_GUARD_RE = re.compile(
    r"\b(?:must not|never|do not|don't|cannot|forbidden|prohibited|no silent)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class StackEvidence:
    """Single verified framework/manifest detection finding."""

    framework: str
    version_raw: str | None
    major_version: int | None
    manifest: str
    scope_dir: str
    profile: str | None


@dataclass(frozen=True)
class AmbiguityFinding:
    """Reported when a manifest exists without enough evidence to select a framework profile."""

    code: str
    manifest: str
    scope_dir: str
    message: str


@dataclass(frozen=True)
class VersionIncompatibility:
    """Reported when a detected framework version falls outside the profile's supported range."""

    framework: str
    detected_version: str
    supported_range: str
    profile: str
    manifest: str
    message: str


@dataclass(frozen=True)
class ProfileConflict:
    """Reported when profile selections or project-profile.md contradict manifests or core invariants."""

    code: str
    severity: str
    sources: list[str]
    resolution: str
    message: str


@dataclass(frozen=True)
class DetectionReport:
    """Complete deterministic stack detection report."""

    workspace: str
    plugin_root: str
    scan_depth: int
    evidence: list[StackEvidence]
    selected_profiles: list[str]
    companion_resolution: dict[str, list[str]]
    core_files: dict[str, str]
    missing_core: list[str]
    missing_profiles: list[str]
    selected_persona: str | None
    persona_status: str  # "resolved" | "ambiguous" | "unresolved"
    project_profile_path: str | None
    ambiguities: list[AmbiguityFinding]
    unsupported_versions: list[VersionIncompatibility]
    conflicts: list[ProfileConflict]
    warnings: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _normalize_dep_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def _parse_major(raw: str | None) -> int | None:
    if not raw:
        return None
    cleaned = raw.strip()
    match = MAJOR_VERSION_RE.search(cleaned)
    if not match:
        return None
    return int(match.group(1))


def _load_compatibility_profiles(plugin_root: Path, warnings: list[str]) -> dict[str, dict[str, Any]]:
    data, err = safe_read_json(plugin_root, "compatibility.json", max_bytes=MAX_READ_BYTES)
    if err is not None or data is None:
        warnings.append(f"compatibility.json unavailable ({err or 'MISSING'}); using fallback companion/persona map.")
        return {}
    profiles = data.get("profileCompatibility")
    if not isinstance(profiles, dict):
        warnings.append("compatibility.json missing valid 'profileCompatibility' object; using fallback map.")
        return {}
    return profiles


def _format_supported_range(spec: dict[str, Any]) -> str:
    min_maj = spec.get("minMajor")
    max_maj = spec.get("maxMajor")
    if min_maj is not None and max_maj is not None:
        if min_maj == max_maj:
            return f"{min_maj}.x"
        return f"{min_maj}.x-{max_maj}.x"
    if min_maj is not None:
        return f">={min_maj}.0"
    if max_maj is not None:
        return f"<={max_maj}.x"
    return "unknown"


def _check_version_compat(
    framework: str,
    version_raw: str | None,
    profile: str,
    manifest: str,
    compat_map: dict[str, dict[str, Any]],
    unsupported: list[VersionIncompatibility],
) -> bool:
    """Return True if version is supported (or unconstrained); append incompatibility otherwise."""
    major = _parse_major(version_raw)
    if major is None or not version_raw:
        return True
    entry = compat_map.get(profile)
    if not isinstance(entry, dict):
        return True
    fw_map = entry.get("frameworks")
    if not isinstance(fw_map, dict):
        return True
    spec = fw_map.get(framework)
    if not isinstance(spec, dict):
        return True
    min_maj = spec.get("minMajor")
    max_maj = spec.get("maxMajor")
    too_low = isinstance(min_maj, int) and major < min_maj
    too_high = isinstance(max_maj, int) and major > max_maj
    if too_low or too_high:
        supported = _format_supported_range(spec)
        unsupported.append(
            VersionIncompatibility(
                framework=framework,
                detected_version=version_raw,
                supported_range=supported,
                profile=profile,
                manifest=manifest,
                message=(
                    f"Detected {framework} version '{version_raw}' in {manifest} is outside "
                    f"supported range ({supported}) for {profile}."
                ),
            )
        )
        return False
    return True


def _scoped_rel(scope_dir: str, rel: str) -> str:
    return rel if scope_dir == "." else f"{scope_dir}/{rel}"


def _extract_python_deps(scope_root: Path, scope_dir: str, warnings: list[str]) -> tuple[dict[str, str | None], list[str], bool]:
    """Return (normalized_dep -> version_spec, manifests_seen, has_python_manifest)."""
    deps: dict[str, str | None] = {}
    manifests: list[str] = []
    has_python_manifest = False

    def record_spec(spec: str) -> None:
        m = DEP_SPEC_SPLIT_RE.match(spec.strip())
        if not m:
            return
        name = _normalize_dep_name(m.group(1))
        ver = m.group(2).strip() or None
        deps.setdefault(name, ver)

    py_text, py_err = safe_read_text(scope_root, "pyproject.toml")
    if py_err == "OVERSIZED":
        warnings.append(f"{_scoped_rel(scope_dir, 'pyproject.toml')} exceeds {MAX_READ_BYTES} bytes; skipped.")
    elif py_text is not None:
        has_python_manifest = True
        manifests.append(_scoped_rel(scope_dir, "pyproject.toml"))
        try:
            data = tomllib.loads(py_text)
        except tomllib.TOMLDecodeError:
            warnings.append(f"Malformed TOML in {_scoped_rel(scope_dir, 'pyproject.toml')}.")
            data = {}
        project = data.get("project")
        if isinstance(project, dict):
            proj_deps = project.get("dependencies")
            if isinstance(proj_deps, list):
                for item in proj_deps:
                    if isinstance(item, str):
                        record_spec(item)
            opt_deps = project.get("optional-dependencies")
            if isinstance(opt_deps, dict):
                for group_items in opt_deps.values():
                    if isinstance(group_items, list):
                        for item in group_items:
                            if isinstance(item, str):
                                record_spec(item)
        dep_groups = data.get("dependency-groups")
        if isinstance(dep_groups, dict):
            for group_items in dep_groups.values():
                if isinstance(group_items, list):
                    for item in group_items:
                        if isinstance(item, str):
                            record_spec(item)
        tool = data.get("tool")
        poetry_deps = tool.get("poetry", {}).get("dependencies") if isinstance(tool, dict) and isinstance(tool.get("poetry"), dict) else None
        if isinstance(poetry_deps, dict):
            for name, spec in poetry_deps.items():
                norm = _normalize_dep_name(str(name))
                if isinstance(spec, str):
                    deps.setdefault(norm, spec.strip() or None)
                elif isinstance(spec, dict):
                    v = spec.get("version")
                    deps.setdefault(norm, str(v).strip() if isinstance(v, str) else None)
                else:
                    deps.setdefault(norm, None)

    try:
        req_files = sorted(
            entry.name
            for entry in os.scandir(scope_root)
            if entry.is_file(follow_symlinks=False)
            and entry.name.startswith("requirements")
            and entry.name.endswith(".txt")
        )
    except OSError:
        req_files = []

    for req_name in req_files:
        req_text, req_err = safe_read_text(scope_root, req_name)
        if req_err == "OVERSIZED":
            warnings.append(f"{_scoped_rel(scope_dir, req_name)} exceeds {MAX_READ_BYTES} bytes; skipped.")
            continue
        if req_text is None:
            continue
        has_python_manifest = True
        manifests.append(_scoped_rel(scope_dir, req_name))
        for line in req_text.splitlines():
            stripped = line.split("#", 1)[0].strip()
            if not stripped or stripped.startswith("-"):
                continue
            record_spec(stripped)

    if safe_is_file(scope_root, "uv.lock"):
        has_python_manifest = True
        uv_rel = _scoped_rel(scope_dir, "uv.lock")
        manifests.append(uv_rel)
        uv_text, uv_err = safe_read_text(scope_root, "uv.lock")
        if uv_err == "OVERSIZED":
            warnings.append(f"{uv_rel} exceeds {MAX_READ_BYTES} bytes; dependency extraction skipped.")
        elif uv_text is not None:
            try:
                uv_data = tomllib.loads(uv_text)
                for pkg in uv_data.get("package", []):
                    if isinstance(pkg, dict) and isinstance(pkg.get("name"), str):
                        ver = pkg.get("version")
                        deps[_normalize_dep_name(pkg["name"])] = str(ver) if isinstance(ver, str) else None
            except tomllib.TOMLDecodeError:
                warnings.append(f"Malformed TOML in {uv_rel}.")

    return deps, manifests, has_python_manifest


def _detect_python(
    scope_root: Path,
    scope_dir: str,
    compat_map: dict[str, dict[str, Any]],
    evidence: list[StackEvidence],
    matched: set[str],
    ambiguities: list[AmbiguityFinding],
    unsupported: list[VersionIncompatibility],
    warnings: list[str],
) -> None:
    deps, manifests, has_manifest = _extract_python_deps(scope_root, scope_dir, warnings)
    if not has_manifest:
        return

    primary_manifest = manifests[0]
    backend_hits = sorted(name for name in deps if name in PYTHON_BACKEND_DEPS)
    ai_hits = sorted(name for name in deps if name in PYTHON_AI_DEPS)

    if backend_hits:
        matched.add("profiles/backend/python-backend.md")
        for fw in backend_hits:
            ver = deps.get(fw)
            evidence.append(
                StackEvidence(
                    framework=fw,
                    version_raw=ver,
                    major_version=_parse_major(ver),
                    manifest=primary_manifest,
                    scope_dir=scope_dir,
                    profile="profiles/backend/python-backend.md",
                )
            )
            _check_version_compat(fw, ver, "profiles/backend/python-backend.md", primary_manifest, compat_map, unsupported)

    if ai_hits:
        matched.add("profiles/ai/ai-llm.md")
        evidence.append(
            StackEvidence(
                framework=ai_hits[0],
                version_raw=deps.get(ai_hits[0]),
                major_version=_parse_major(deps.get(ai_hits[0])),
                manifest=primary_manifest,
                scope_dir=scope_dir,
                profile="profiles/ai/ai-llm.md",
            )
        )

    if not backend_hits and not ai_hits:
        ambiguities.append(
            AmbiguityFinding(
                code="GENERIC_PYTHON_MANIFEST",
                manifest=primary_manifest,
                scope_dir=scope_dir,
                message=(
                    f"{primary_manifest} exists without verified Django/FastAPI/Starlette/Litestar "
                    "or AI/LLM dependencies; no framework profile was auto-loaded."
                ),
            )
        )


def _detect_java(
    scope_root: Path,
    scope_dir: str,
    compat_map: dict[str, dict[str, Any]],
    evidence: list[StackEvidence],
    matched: set[str],
    ambiguities: list[AmbiguityFinding],
    unsupported: list[VersionIncompatibility],
    warnings: list[str],
) -> None:
    for rel in ("pom.xml", "build.gradle", "build.gradle.kts"):
        text, err = safe_read_text(scope_root, rel)
        scoped = _scoped_rel(scope_dir, rel)
        if err == "OVERSIZED":
            warnings.append(f"{scoped} exceeds {MAX_READ_BYTES} bytes; skipped.")
            continue
        if text is None:
            continue

        is_spring = False
        version_raw: str | None = None
        if rel == "pom.xml":
            parent_match = SPRING_BOOT_PARENT_RE.search(text)
            if parent_match:
                is_spring = True
                version_raw = parent_match.group(1)
            elif "org.springframework.boot" in text or "spring-boot-starter" in text:
                is_spring = True
                prop_match = SPRING_BOOT_PROP_RE.search(text)
                if prop_match:
                    version_raw = prop_match.group(1)
        else:
            plugin_match = GRADLE_SPRING_PLUGIN_RE.search(text)
            if plugin_match:
                is_spring = True
                version_raw = plugin_match.group(1)
            elif "org.springframework.boot" in text or "spring-boot-starter" in text:
                is_spring = True

        if is_spring:
            profile = "profiles/backend/java-springboot.md"
            evidence.append(
                StackEvidence(
                    framework="spring-boot",
                    version_raw=version_raw,
                    major_version=_parse_major(version_raw),
                    manifest=scoped,
                    scope_dir=scope_dir,
                    profile=profile,
                )
            )
            ok = _check_version_compat("spring-boot", version_raw, profile, scoped, compat_map, unsupported)
            if ok:
                matched.add(profile)
        else:
            ambiguities.append(
                AmbiguityFinding(
                    code="GENERIC_JAVA_MANIFEST",
                    manifest=scoped,
                    scope_dir=scope_dir,
                    message=(
                        f"{scoped} exists without verified Spring Boot dependencies; "
                        "no framework profile was auto-loaded."
                    ),
                )
            )


def _detect_php(
    scope_root: Path,
    scope_dir: str,
    compat_map: dict[str, dict[str, Any]],
    evidence: list[StackEvidence],
    matched: set[str],
    ambiguities: list[AmbiguityFinding],
    unsupported: list[VersionIncompatibility],
    warnings: list[str],
) -> None:
    composer, c_err = safe_read_json(scope_root, "composer.json")
    lock, l_err = safe_read_json(scope_root, "composer.lock")
    if c_err == "OVERSIZED":
        warnings.append(f"{_scoped_rel(scope_dir, 'composer.json')} exceeds {MAX_READ_BYTES} bytes; skipped.")
    if l_err == "OVERSIZED":
        warnings.append(f"{_scoped_rel(scope_dir, 'composer.lock')} exceeds {MAX_READ_BYTES} bytes; skipped.")

    if composer is None and lock is None:
        return

    laravel_version: str | None = None
    manifest_used = _scoped_rel(scope_dir, "composer.json") if composer is not None else _scoped_rel(scope_dir, "composer.lock")

    if composer is not None:
        require = composer.get("require")
        if isinstance(require, dict) and "laravel/framework" in require:
            laravel_version = str(require["laravel/framework"]).strip()
            manifest_used = _scoped_rel(scope_dir, "composer.json")

    if laravel_version is None and lock is not None:
        packages = lock.get("packages")
        if isinstance(packages, list):
            for pkg in packages:
                if isinstance(pkg, dict) and pkg.get("name") == "laravel/framework":
                    laravel_version = str(pkg.get("version", "")).strip()
                    manifest_used = _scoped_rel(scope_dir, "composer.lock")
                    break

    if laravel_version is None:
        ambiguities.append(
            AmbiguityFinding(
                code="NON_LARAVEL_COMPOSER",
                manifest=manifest_used,
                scope_dir=scope_dir,
                message=(
                    f"{manifest_used} does not declare laravel/framework; "
                    "no Laravel profile was auto-loaded."
                ),
            )
        )
        return

    major = _parse_major(laravel_version)
    if major == 11:
        profile = "profiles/backend/php-laravel-11.md"
        matched.add(profile)
        warnings.append(
            f"Legacy EOL Laravel 11 detected in {manifest_used} ({laravel_version}); "
            "using php-laravel-11.md compatibility profile."
        )
        evidence.append(
            StackEvidence(
                framework="laravel",
                version_raw=laravel_version,
                major_version=major,
                manifest=manifest_used,
                scope_dir=scope_dir,
                profile=profile,
            )
        )
    elif major is not None and major < 11:
        unsupported.append(
            VersionIncompatibility(
                framework="laravel",
                detected_version=laravel_version,
                supported_range="11.x (legacy EOL) or 12.x-14.x",
                profile="profiles/backend/php-laravel.md",
                manifest=manifest_used,
                message=(
                    f"Detected Laravel version '{laravel_version}' in {manifest_used} is unsupported "
                    "(minimum legacy compatibility profile is Laravel 11)."
                ),
            )
        )
        evidence.append(
            StackEvidence(
                framework="laravel",
                version_raw=laravel_version,
                major_version=major,
                manifest=manifest_used,
                scope_dir=scope_dir,
                profile=None,
            )
        )
    else:
        profile = "profiles/backend/php-laravel.md"
        ok = _check_version_compat("laravel", laravel_version, profile, manifest_used, compat_map, unsupported)
        if ok:
            matched.add(profile)
        evidence.append(
            StackEvidence(
                framework="laravel",
                version_raw=laravel_version,
                major_version=major,
                manifest=manifest_used,
                scope_dir=scope_dir,
                profile=profile if ok else None,
            )
        )


def _extract_cargo_dep_version(spec: Any) -> str | None:
    if isinstance(spec, str):
        return spec.strip() or None
    if isinstance(spec, dict):
        ver = spec.get("version")
        if isinstance(ver, str) and ver.strip():
            return ver.strip()
    return None


def _detect_rust_and_tauri(
    scope_root: Path,
    scope_dir: str,
    compat_map: dict[str, dict[str, Any]],
    evidence: list[StackEvidence],
    matched: set[str],
    unsupported: list[VersionIncompatibility],
    warnings: list[str],
) -> None:
    cargo_paths = ("Cargo.toml", "src-tauri/Cargo.toml")
    saw_rust = False
    tauri_version: str | None = None
    tauri_manifest: str | None = None

    for rel in cargo_paths:
        scoped = _scoped_rel(scope_dir, rel)
        text, err = safe_read_text(scope_root, rel)
        if err == "OVERSIZED":
            warnings.append(f"{scoped} exceeds {MAX_READ_BYTES} bytes; skipped.")
            continue
        if text is None:
            continue
        saw_rust = True
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            warnings.append(f"Malformed TOML in {scoped}.")
            continue
        pkg = data.get("package")
        if isinstance(pkg, dict):
            rust_ver = pkg.get("rust-version")
            evidence.append(
                StackEvidence(
                    framework="rust",
                    version_raw=str(rust_ver) if isinstance(rust_ver, str) else None,
                    major_version=_parse_major(rust_ver) if isinstance(rust_ver, str) else None,
                    manifest=scoped,
                    scope_dir=scope_dir,
                    profile="profiles/systems/rust.md",
                )
            )
        deps_sections = (
            data.get("dependencies"),
            data.get("build-dependencies"),
            data.get("workspace", {}).get("dependencies") if isinstance(data.get("workspace"), dict) else None,
        )
        for section in deps_sections:
            if isinstance(section, dict) and "tauri" in section:
                tauri_version = _extract_cargo_dep_version(section["tauri"])
                tauri_manifest = scoped
                break

    if not saw_rust and safe_is_file(scope_root, "Cargo.lock"):
        saw_rust = True
        evidence.append(
            StackEvidence(
                framework="rust",
                version_raw=None,
                major_version=None,
                manifest=_scoped_rel(scope_dir, "Cargo.lock"),
                scope_dir=scope_dir,
                profile="profiles/systems/rust.md",
            )
        )

    if saw_rust:
        matched.add("profiles/systems/rust.md")

    for conf_rel in ("tauri.conf.json", "src-tauri/tauri.conf.json"):
        if safe_is_file(scope_root, conf_rel):
            scoped = _scoped_rel(scope_dir, conf_rel)
            conf_data, conf_err = safe_read_json(scope_root, conf_rel)
            if conf_err == "OVERSIZED":
                warnings.append(f"{scoped} exceeds {MAX_READ_BYTES} bytes; skipped.")
            if tauri_manifest is None:
                tauri_manifest = scoped
            if tauri_version is None and isinstance(conf_data, dict):
                schema = conf_data.get("$schema")
                if isinstance(schema, str):
                    if "/schema.tauri.app/config/1" in schema:
                        tauri_version = "1"
                    elif "/schema.tauri.app/config/2" in schema:
                        tauri_version = "2"
                elif isinstance(conf_data.get("tauri"), dict) and "bundle" in conf_data["tauri"]:
                    # Tauri v1 nests allowlist/bundle/windows inside "tauri".
                    tauri_version = "1"

    if tauri_manifest is not None:
        profile = "profiles/systems/tauri.md"
        ok = _check_version_compat("tauri", tauri_version, profile, tauri_manifest, compat_map, unsupported)
        if ok:
            matched.add(profile)
        evidence.append(
            StackEvidence(
                framework="tauri",
                version_raw=tauri_version,
                major_version=_parse_major(tauri_version),
                manifest=tauri_manifest,
                scope_dir=scope_dir,
                profile=profile if ok else None,
            )
        )


def _detect_js_and_mobile(
    scope_root: Path,
    scope_dir: str,
    compat_map: dict[str, dict[str, Any]],
    evidence: list[StackEvidence],
    matched: set[str],
    unsupported: list[VersionIncompatibility],
    warnings: list[str],
) -> None:
    next_config = next((name for name in NEXT_CONFIG_NAMES if safe_is_file(scope_root, name)), None)
    pkg, pkg_err = safe_read_json(scope_root, "package.json")
    if pkg_err == "OVERSIZED":
        warnings.append(f"{_scoped_rel(scope_dir, 'package.json')} exceeds {MAX_READ_BYTES} bytes; skipped.")
    deps: dict[str, str] = {}
    if pkg is not None:
        for section in ("dependencies", "devDependencies"):
            block = pkg.get(section)
            if isinstance(block, dict):
                for key, val in block.items():
                    deps[str(key)] = str(val) if val is not None else ""

    pkg_manifest = _scoped_rel(scope_dir, "package.json")

    if "next" in deps or next_config is not None:
        next_ver = deps.get("next")
        next_manifest = pkg_manifest if "next" in deps else _scoped_rel(scope_dir, next_config or "next.config.*")
        profile = "profiles/frontend/nextjs.md"
        ok = _check_version_compat("next", next_ver, profile, next_manifest, compat_map, unsupported)
        if ok:
            matched.add(profile)
        evidence.append(
            StackEvidence(
                framework="next",
                version_raw=next_ver,
                major_version=_parse_major(next_ver),
                manifest=next_manifest,
                scope_dir=scope_dir,
                profile=profile if ok else None,
            )
        )

    app_json, app_err = safe_read_json(scope_root, "app.json")
    if app_err == "OVERSIZED":
        warnings.append(f"{_scoped_rel(scope_dir, 'app.json')} exceeds {MAX_READ_BYTES} bytes; skipped.")
    is_mobile = "react-native" in deps or "expo" in deps or (isinstance(app_json, dict) and "expo" in app_json)
    if is_mobile:
        profile = "profiles/mobile/react-native.md"
        fw_name = "expo" if "expo" in deps else ("react-native" if "react-native" in deps else "expo")
        fw_ver = deps.get(fw_name)
        manifest = pkg_manifest if fw_name in deps else _scoped_rel(scope_dir, "app.json")
        ok = _check_version_compat(fw_name, fw_ver, profile, manifest, compat_map, unsupported)
        if ok:
            matched.add(profile)
        evidence.append(
            StackEvidence(
                framework=fw_name,
                version_raw=fw_ver,
                major_version=_parse_major(fw_ver),
                manifest=manifest,
                scope_dir=scope_dir,
                profile=profile if ok else None,
            )
        )

    # Only add web react.md directly when React is present outside a pure React Native app.
    if "react" in deps and (not is_mobile or "react-dom" in deps or "next" in deps):
        react_ver = deps.get("react")
        profile = "profiles/frontend/react.md"
        ok = _check_version_compat("react", react_ver, profile, pkg_manifest, compat_map, unsupported)
        if ok:
            matched.add(profile)
        evidence.append(
            StackEvidence(
                framework="react",
                version_raw=react_ver,
                major_version=_parse_major(react_ver),
                manifest=pkg_manifest,
                scope_dir=scope_dir,
                profile=profile if ok else None,
            )
        )

    if "@tauri-apps/api" in deps or "@tauri-apps/cli" in deps:
        tauri_dep = "@tauri-apps/api" if "@tauri-apps/api" in deps else "@tauri-apps/cli"
        tauri_ver = deps.get(tauri_dep)
        profile = "profiles/systems/tauri.md"
        if profile not in matched:
            ok = _check_version_compat("tauri", tauri_ver, profile, pkg_manifest, compat_map, unsupported)
            if ok:
                matched.add(profile)
            if not any(e.framework == "tauri" and e.scope_dir == scope_dir for e in evidence):
                evidence.append(
                    StackEvidence(
                        framework="tauri",
                        version_raw=tauri_ver,
                        major_version=_parse_major(tauri_ver),
                        manifest=pkg_manifest,
                        scope_dir=scope_dir,
                        profile=profile if ok else None,
                    )
                )

    ai_hits = sorted(dep for dep in deps if dep in JS_AI_DEPS)
    if ai_hits:
        matched.add("profiles/ai/ai-llm.md")
        evidence.append(
            StackEvidence(
                framework=ai_hits[0],
                version_raw=deps.get(ai_hits[0]),
                major_version=_parse_major(deps.get(ai_hits[0])),
                manifest=pkg_manifest,
                scope_dir=scope_dir,
                profile="profiles/ai/ai-llm.md",
            )
        )


def _has_top_level_match(directory: Path, predicate) -> bool:
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if predicate(entry):
                    return True
    except OSError:
        return False
    return False


def _detect_infra(
    scope_root: Path,
    scope_dir: str,
    evidence: list[StackEvidence],
    matched: set[str],
) -> None:
    infra_files = (
        "Dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
        "compose.yml",
        "compose.yaml",
    )
    hit_manifest: str | None = None
    for name in infra_files:
        if safe_exists(scope_root, name):
            hit_manifest = _scoped_rel(scope_dir, name)
            break
    if hit_manifest is None and _has_top_level_match(
        scope_root, lambda e: e.name.endswith(".tf") and e.is_file(follow_symlinks=False)
    ):
        hit_manifest = _scoped_rel(scope_dir, "*.tf")
    if hit_manifest is None and safe_exists(scope_root, "k8s") and (scope_root / "k8s").is_dir():
        hit_manifest = _scoped_rel(scope_dir, "k8s/")
    if hit_manifest is None:
        workflows_dir = scope_root / ".github" / "workflows"
        if safe_exists(scope_root, ".github/workflows") and workflows_dir.is_dir():
            if _has_top_level_match(
                workflows_dir,
                lambda e: e.name.endswith((".yml", ".yaml")) and e.is_file(follow_symlinks=False),
            ):
                hit_manifest = _scoped_rel(scope_dir, ".github/workflows/")

    if hit_manifest is not None:
        matched.add("profiles/infrastructure/devsecops.md")
        evidence.append(
            StackEvidence(
                framework="devsecops",
                version_raw=None,
                major_version=None,
                manifest=hit_manifest,
                scope_dir=scope_dir,
                profile="profiles/infrastructure/devsecops.md",
            )
        )


def _resolve_companions(
    primary_matched: set[str],
    compat_map: dict[str, dict[str, Any]],
) -> tuple[set[str], dict[str, list[str]]]:
    """Transitively expand companion profiles and record companion -> [requiredBy]."""
    selected = set(primary_matched)
    required_by: dict[str, set[str]] = {}
    queue = list(primary_matched)
    while queue:
        current = queue.pop(0)
        entry = compat_map.get(current)
        if isinstance(entry, dict) and isinstance(entry.get("companions"), list):
            companions = [str(c) for c in entry["companions"] if isinstance(c, str)]
        else:
            companions = FALLBACK_COMPANIONS.get(current, [])
        for comp in companions:
            required_by.setdefault(comp, set()).add(current)
            if comp not in selected:
                selected.add(comp)
                queue.append(comp)
    companion_resolution = {comp: sorted(owners) for comp, owners in sorted(required_by.items())}
    return selected, companion_resolution


def _inspect_project_profile(
    workspace: Path,
    selected: set[str],
    conflicts: list[ProfileConflict],
    declared_profiles_out: set[str],
    warnings: list[str],
) -> str | None:
    if not safe_is_file(workspace, "project-profile.md"):
        return None
    text, err = safe_read_text(workspace, "project-profile.md")
    if err is not None or text is None:
        warnings.append(f"project-profile.md could not be read ({err or 'ERROR'}).")
        return None

    declared = set(PROFILE_REF_RE.findall(text))
    declared_profiles_out.update(declared)

    for left, right in MUTUALLY_EXCLUSIVE_GROUPS:
        if left in declared and right in declared:
            conflicts.append(
                ProfileConflict(
                    code="MUTUALLY_EXCLUSIVE_PROFILES",
                    severity="error",
                    sources=["project-profile.md"],
                    resolution="Apply core/WORKFLOW.md Section 1.4 precedence: use the single profile matching the verified manifest version.",
                    message=f"project-profile.md declares mutually exclusive profiles: {left} and {right}.",
                )
            )
            if left in selected and right not in selected:
                declared_msg = f"Verified manifest selects {left} over {right}."
                conflicts[-1] = ProfileConflict(
                    code=conflicts[-1].code,
                    severity=conflicts[-1].severity,
                    sources=conflicts[-1].sources,
                    resolution=declared_msg,
                    message=conflicts[-1].message,
                )
            elif right in selected and left not in selected:
                declared_msg = f"Verified manifest selects {right} over {left}."
                conflicts[-1] = ProfileConflict(
                    code=conflicts[-1].code,
                    severity=conflicts[-1].severity,
                    sources=conflicts[-1].sources,
                    resolution=declared_msg,
                    message=conflicts[-1].message,
                )

    for left, right in MUTUALLY_EXCLUSIVE_GROUPS:
        if left in declared and right in selected and right not in declared:
            conflicts.append(
                ProfileConflict(
                    code="CONTRACT_STACK_MISMATCH",
                    severity="warning",
                    sources=["project-profile.md", right],
                    resolution=f"Verified manifest selects {right}; confirm whether project-profile.md is stale or documents a migration.",
                    message=f"project-profile.md references {left} while verified manifest matches {right}.",
                )
            )
        elif right in declared and left in selected and left not in declared:
            conflicts.append(
                ProfileConflict(
                    code="CONTRACT_STACK_MISMATCH",
                    severity="warning",
                    sources=["project-profile.md", left],
                    resolution=f"Verified manifest selects {left}; confirm whether project-profile.md is stale or documents a migration.",
                    message=f"project-profile.md references {right} while verified manifest matches {left}.",
                )
            )

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or NEGATED_GUARD_RE.search(stripped):
            continue
        for pattern, description in INVARIANT_OVERRIDE_PATTERNS:
            if pattern.search(stripped):
                conflicts.append(
                    ProfileConflict(
                        code="CORE_INVARIANT_OVERRIDE",
                        severity="error",
                        sources=["project-profile.md"],
                        resolution=(
                            "Refuse silent override per core/WORKFLOW.md Section 1.4: "
                            "non-negotiable core invariants outrank project-profile.md."
                        ),
                        message=description,
                    )
                )
                break

    return str(workspace / "project-profile.md")


def _select_persona(
    primary_matched: set[str],
    compat_map: dict[str, dict[str, Any]],
) -> tuple[str | None, str]:
    if not primary_matched:
        return None, "unresolved"

    # Prefer application/domain profiles over devsecops when both are present.
    candidates = primary_matched - {"profiles/infrastructure/devsecops.md"}
    if not candidates:
        candidates = primary_matched

    personas: set[str] = set()
    for profile in candidates:
        entry = compat_map.get(profile)
        if isinstance(entry, dict) and isinstance(entry.get("persona"), str):
            personas.add(entry["persona"])
        elif profile in FALLBACK_PERSONAS:
            personas.add(FALLBACK_PERSONAS[profile])

    if len(personas) == 1:
        return next(iter(personas)), "resolved"
    if len(personas) > 1:
        return None, "ambiguous"
    return None, "unresolved"


def detect_stack(workspace: Path, plugin_root: Path, scan_depth: int = 0) -> DetectionReport:
    """Run the 6-stage deterministic stack detection pipeline."""
    ws = workspace.resolve()
    pr = plugin_root.resolve()
    depth = 1 if scan_depth >= 1 else 0

    warnings: list[str] = []
    evidence: list[StackEvidence] = []
    primary_matched: set[str] = set()
    ambiguities: list[AmbiguityFinding] = []
    unsupported: list[VersionIncompatibility] = []
    conflicts: list[ProfileConflict] = []

    compat_map = _load_compatibility_profiles(pr, warnings)

    scopes: list[tuple[Path, str]] = [(ws, ".")]
    if depth == 1:
        try:
            for entry in sorted(os.scandir(ws), key=lambda e: e.name):
                if entry.name.startswith(".") or entry.name in SKIP_SCAN_DIRS:
                    continue
                if entry.is_dir(follow_symlinks=False):
                    scopes.append((ws / entry.name, entry.name))
        except OSError:
            warnings.append("Unable to enumerate workspace subdirectories for depth-1 scan.")

    for scope_root, scope_dir in scopes:
        _detect_python(scope_root, scope_dir, compat_map, evidence, primary_matched, ambiguities, unsupported, warnings)
        _detect_java(scope_root, scope_dir, compat_map, evidence, primary_matched, ambiguities, unsupported, warnings)
        _detect_php(scope_root, scope_dir, compat_map, evidence, primary_matched, ambiguities, unsupported, warnings)
        _detect_rust_and_tauri(scope_root, scope_dir, compat_map, evidence, primary_matched, unsupported, warnings)
        _detect_js_and_mobile(scope_root, scope_dir, compat_map, evidence, primary_matched, unsupported, warnings)
        _detect_infra(scope_root, scope_dir, evidence, primary_matched)

    expanded, companion_resolution = _resolve_companions(primary_matched, compat_map)

    declared_in_contract: set[str] = set()
    project_profile_path = _inspect_project_profile(ws, expanded, conflicts, declared_in_contract, warnings)

    # Check canonical core files and matched + declared profiles on plugin_root.
    core_files: dict[str, str] = {}
    missing_core: list[str] = []
    for rel in CORE_FILES:
        if safe_is_file(pr, rel):
            core_files[rel] = "present"
        else:
            core_files[rel] = "missing"
            missing_core.append(rel)

    all_required_profiles = sorted(
        expanded | declared_in_contract,
        key=lambda p: (PROFILE_ORDER.index(p) if p in PROFILE_ORDER else len(PROFILE_ORDER), p),
    )
    ordered_selected = [p for p in PROFILE_ORDER if p in expanded] + sorted(
        p for p in expanded if p not in PROFILE_ORDER
    )
    missing_profiles = [p for p in all_required_profiles if not safe_is_file(pr, p)]

    selected_persona, persona_status = _select_persona(primary_matched, compat_map)

    return DetectionReport(
        workspace=str(ws),
        plugin_root=str(pr),
        scan_depth=depth,
        evidence=evidence,
        selected_profiles=ordered_selected,
        companion_resolution=companion_resolution,
        core_files=core_files,
        missing_core=missing_core,
        missing_profiles=missing_profiles,
        selected_persona=selected_persona,
        persona_status=persona_status,
        project_profile_path=project_profile_path,
        ambiguities=ambiguities,
        unsupported_versions=unsupported,
        conflicts=conflicts,
        warnings=warnings,
    )
