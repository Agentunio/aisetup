#!/usr/bin/env python3
"""Create and restore portable Claude Code and Codex setup backups."""

from __future__ import annotations

import argparse
import datetime as dt
import getpass
import json
import math
import os
import re
import shutil
import socket
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

try:
    import tomllib
except ModuleNotFoundError as error:
    raise SystemExit("Wymagany jest Python 3.11 lub nowszy.") from error


RAW_HOME_TOKEN = "{{AI_SETUP_HOME}}"
MAX_FILE_SIZE = 25 * 1024 * 1024
MAX_PAYLOAD_SIZE = 250 * 1024 * 1024
IGNORED_NAMES = {
    ".DS_Store",
    ".git",
    ".mcp.json",
    "__pycache__",
    "auth.json",
    ".credentials.json",
    "history.jsonl",
    "mcp.json",
    "mcp.toml",
}
SENSITIVE_DIRECTORY_NAMES = {
    ".aws",
    ".azure",
    ".gnupg",
    ".kube",
    ".ssh",
    ".direnv",
    "keychains",
}
SENSITIVE_FILE_NAMES = {
    ".credentials.json",
    ".dev.vars",
    ".envrc",
    ".git-credentials",
    ".gitconfig",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "auth.json",
    "cookies.json",
    "credentials.json",
    "history.jsonl",
    "secrets.json",
    "settings.local.json",
    "tokens.json",
}
SENSITIVE_FILE_SUFFIXES = {
    ".cer",
    ".crt",
    ".db",
    ".dump",
    ".har",
    ".jks",
    ".kdbx",
    ".key",
    ".keystore",
    ".log",
    ".p12",
    ".pcap",
    ".pcapng",
    ".pem",
    ".pfx",
    ".sqlite",
    ".sqlite3",
}
SENSITIVE_KEY_RE = re.compile(
    r"(?:^|[-_])(?:api[-_]?key|access[-_]?token|refresh[-_]?token|token|password|passwd|"
    r"secret|client[-_]?secret|authorization|auth|bearer|cookie|credential)(?:$|[-_])",
    re.IGNORECASE,
)
SENSITIVE_QUERY_RE = re.compile(
    r"([?&](?:api[-_]?key|access[-_]?token|refresh[-_]?token|token|key|secret|password|"
    r"passwd|authorization|auth|credential)=)([^&#\s]+)",
    re.IGNORECASE,
)
SENSITIVE_ARG_RE = re.compile(
    r"^--?(?P<name>api[-_]?key|access[-_]?token|refresh[-_]?token|token|password|passwd|"
    r"secret|client[-_]?secret|authorization|auth|credential)$",
    re.IGNORECASE,
)
SENSITIVE_INLINE_ARG_RE = re.compile(
    r"^(?P<prefix>--?(?P<name>api[-_]?key|access[-_]?token|refresh[-_]?token|token|"
    r"password|passwd|secret|client[-_]?secret|authorization|auth|credential)=)(?P<value>.+)$",
    re.IGNORECASE,
)
URL_USERINFO_RE = re.compile(
    r"(?P<prefix>\b[a-z][a-z0-9+.-]*://)(?P<userinfo>[^/@\s]+)@",
    re.IGNORECASE,
)
KNOWN_SECRET_PATTERNS = {
    "private key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "OpenAI API key": re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{16,}\b"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    "Slack token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "Google API key": re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
    "Stripe secret key": re.compile(r"\bsk_(?:live|test)_[0-9A-Za-z]{16,}\b"),
    "npm token": re.compile(r"\bnpm_[A-Za-z0-9]{20,}\b"),
    "GitLab token": re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b"),
    "Bearer token": re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{20,}={0,2}"),
}
SCAN_ONLY_SECRET_PATTERNS = {
    "secret assignment": re.compile(
        r"(?i)\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password)"
        r"\b\s*[:=]\s*[\"']?([A-Za-z0-9+/=_-]{20,})"
    )
}
SECRET_ASSIGNMENT_RE = re.compile(
    r"(?im)^[ \t]*(?:export[ \t]+)?(?P<key>(?:[A-Z0-9]+[_-])*(?:api[_-]?key|access[_-]?token|"
    r"refresh[_-]?token|client[_-]?secret|password|passwd|token|secret|credential)|"
    r"database[_-]?url)[ \t]*=[ \t]*(?P<value>[^\r\n#]*)"
)
STRUCTURED_SECRET_RE = re.compile(
    r"(?im)^[ \t]*[\"']?(?P<key>(?:[A-Z0-9]+[_-])*(?:api[_-]?key|access[_-]?token|"
    r"refresh[_-]?token|client[_-]?secret|password|passwd|token|secret|credential)|"
    r"database[_-]?url)[\"']?[ \t]*:(?!:)[ \t]*(?P<value>[^\r\n#]*)"
)
URL_CREDENTIALS_RE = re.compile(
    r"(?i)\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|https?|sftp|ftp)://"
    r"[^\s/:@]+:[^\s/@]+@"
)
EMAIL_RE = re.compile(r"(?i)\b[A-Z0-9._%+-]+@(?P<domain>[A-Z0-9.-]+\.[A-Z]{2,})\b")
POSIX_USER_HOME_RE = re.compile(r"(?<![A-Za-z0-9_])/(?:Users|home)/(?P<user>[^/\s\"'`]+)")
WINDOWS_USER_HOME_RE = re.compile(
    r"(?i)\b[A-Z]:\\Users\\(?P<user>[^\\\s\"'`]+)"
)
SAFE_EMAIL_DOMAINS = {"example.com", "example.net", "example.org", "example.test"}
GENERIC_PRIVATE_IDENTIFIERS = {
    "admin",
    "example",
    "home",
    "localhost",
    "root",
    "runner",
    "unknown",
    "user",
    "username",
}
ALLOWED_PAYLOAD_PATHS = {
    "claude/CLAUDE.md",
    "codex/AGENTS.md",
}
ALLOWED_PAYLOAD_PREFIXES = (
    "claude/agents/",
    "claude/skills/",
    "codex/agents/",
    "codex/skills/",
)


class SetupError(RuntimeError):
    pass


class BuildReport:
    def __init__(self) -> None:
        self.redactions: list[str] = []
        self.warnings: list[str] = []
        self.required_environment: set[str] = set()

    def redact(self, path: Iterable[str], environment_name: str) -> None:
        dotted = ".".join(path)
        self.redactions.append(dotted)
        self.required_environment.add(environment_name)


def blocked_portable_path_reason(path: Path) -> str | None:
    lowered_parts = [part.casefold() for part in path.parts]
    if any(part in SENSITIVE_DIRECTORY_NAMES for part in lowered_parts):
        return "katalog poświadczeń"
    name = path.name.casefold()
    if name in {".mcp.json", "mcp.json", "mcp.toml"}:
        return "konfigurację MCP"
    if name == ".env" or name.startswith(".env."):
        return "plik środowiskowy"
    if name in SENSITIVE_FILE_NAMES or re.fullmatch(r"id_(?:rsa|dsa|ecdsa|ed25519)(?:\.pub)?", name):
        return "plik poświadczeń"
    if Path(name).suffix in SENSITIVE_FILE_SUFFIXES:
        return "wrażliwy format pliku"
    return None


def read_portable_text(path: Path) -> str:
    data = path.read_bytes()
    if b"\x00" in data:
        raise SetupError(f"Plik binarny nie może trafić do payloadu: {path}")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise SetupError(f"Payload obsługuje wyłącznie pliki tekstowe UTF-8: {path}") from error


def local_private_identifiers(home: Path) -> set[str]:
    candidates = {
        home.name,
        getpass.getuser(),
        os.environ.get("LOGNAME", ""),
        os.environ.get("USER", ""),
        socket.gethostname(),
    }
    return {
        value
        for candidate in candidates
        if (value := candidate.strip())
        and len(value) >= 4
        and value.casefold() not in GENERIC_PRIVATE_IDENTIFIERS
    }


def is_placeholder_secret(value: str) -> bool:
    raw = value.strip()
    if not raw.startswith(("\"", "'")) and re.match(
        r"[A-Za-z_$][A-Za-z0-9_.$:-]*(?:\(|::|->)", raw
    ):
        return True
    normalized = raw.strip("\"'").strip()
    lowered = normalized.casefold()
    if not normalized or normalized.startswith(("$", "{{", "<")):
        return True
    if lowered in {
        "false",
        "none",
        "null",
        "secure_password",
        "true",
    }:
        return True
    if any(
        marker in lowered
        for marker in (
            "change_me",
            "changeme",
            "dummy",
            "example",
            "not-a-real",
            "placeholder",
            "replace_me",
            "your_",
            "xxxxx",
        )
    ):
        return True
    return lowered.startswith(("config(", "env(", "getenv(", "os.environ"))


def contains_private_identifier(value: str, identifier: str) -> bool:
    return bool(
        re.search(
            rf"(?<![A-Za-z0-9]){re.escape(identifier)}(?![A-Za-z0-9])",
            value,
            re.IGNORECASE,
        )
    )


def filename_timestamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def ensure_python_version() -> None:
    if sys.version_info < (3, 11):
        raise SetupError("Wymagany jest Python 3.11 lub nowszy.")


def environment_name(key: str, fallback: str = "AI_SETUP_SECRET") -> str:
    normalized = re.sub(r"[^A-Za-z0-9]+", "_", key).strip("_").upper()
    if not normalized:
        return fallback
    if normalized[0].isdigit():
        normalized = f"AI_SETUP_{normalized}"
    return normalized


def is_sensitive_key(key: str) -> bool:
    canonical = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key)
    lowered = canonical.lower()
    if lowered.endswith("_env_var") or lowered in {"env_vars", "startup_timeout_sec"}:
        return False
    return bool(SENSITIVE_KEY_RE.search(canonical))


def replace_secret_fragments(value: str, env_name: str, report: BuildReport, path: list[str]) -> str:
    private_key_pattern = KNOWN_SECRET_PATTERNS["private key"]
    if private_key_pattern.search(value):
        report.redact(path, env_name)
        return f"${{{env_name}}}"
    inline_argument = SENSITIVE_INLINE_ARG_RE.fullmatch(value)
    if inline_argument:
        argument_env = environment_name(inline_argument.group("name"))
        report.redact(path, argument_env)
        return f'{inline_argument.group("prefix")}${{{argument_env}}}'

    changed = False

    def replace_query(match: re.Match[str]) -> str:
        nonlocal changed
        changed = True
        return f"{match.group(1)}${{{env_name}}}"

    value = SENSITIVE_QUERY_RE.sub(replace_query, value)

    def replace_userinfo(match: re.Match[str]) -> str:
        nonlocal changed
        userinfo = match.group("userinfo")
        if re.fullmatch(r"\$\{[A-Za-z_][A-Za-z0-9_]*}", userinfo):
            return match.group(0)
        changed = True
        if ":" in userinfo:
            username, _ = userinfo.split(":", 1)
            return f'{match.group("prefix")}{username}:${{{env_name}}}@'
        return f'{match.group("prefix")}${{{env_name}}}@'

    value = URL_USERINFO_RE.sub(replace_userinfo, value)
    for label, pattern in KNOWN_SECRET_PATTERNS.items():
        if label == "private key":
            continue
        if pattern.search(value):
            value = pattern.sub(f"${{{env_name}}}", value)
            changed = True
    if changed:
        report.redact(path, env_name)
    return value


def tokenize_home(value: Any, home: Path) -> Any:
    if isinstance(value, str):
        home_text = str(home)
        if value == home_text:
            return "${HOME}"
        if value.startswith(f"{home_text}{os.sep}"):
            return "${HOME}" + value[len(home_text) :]
        return value
    if isinstance(value, list):
        return [tokenize_home(item, home) for item in value]
    if isinstance(value, dict):
        return {
            (
                "${HOME}" + key[len(str(home)) :]
                if isinstance(key, str) and key.startswith(f"{home}{os.sep}")
                else key
            ): tokenize_home(item, home)
            for key, item in value.items()
        }
    return value


def sanitize_structured(
    value: Any,
    home: Path,
    report: BuildReport,
    path: list[str] | None = None,
    parent_key: str = "",
) -> Any:
    current_path = path or []
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for raw_key, item in value.items():
            key = str(raw_key)
            item_path = [*current_path, key]
            inside_environment_header_map = bool(current_path) and current_path[-1] == "env_http_headers"
            if is_sensitive_key(key) and not inside_environment_header_map:
                if isinstance(item, str) and re.fullmatch(r"\$\{([A-Za-z_][A-Za-z0-9_]*)}", item):
                    env_name = item[2:-1]
                    result[key] = item
                    report.redact(item_path, env_name)
                    continue
                env_name = environment_name(key)
                result[key] = f"${{{env_name}}}"
                report.redact(item_path, env_name)
                continue
            result[key] = sanitize_structured(item, home, report, item_path, key)
        return tokenize_home(result, home)
    if isinstance(value, list):
        result_list: list[Any] = []
        previous_sensitive_env: str | None = None
        for index, item in enumerate(value):
            item_path = [*current_path, str(index)]
            if previous_sensitive_env and isinstance(item, str):
                result_list.append(f"${{{previous_sensitive_env}}}")
                report.redact(item_path, previous_sensitive_env)
                previous_sensitive_env = None
                continue
            result_list.append(sanitize_structured(item, home, report, item_path, parent_key))
            argument = SENSITIVE_ARG_RE.fullmatch(item) if isinstance(item, str) else None
            previous_sensitive_env = environment_name(argument.group("name")) if argument else None
        return result_list
    if isinstance(value, str):
        env_name = environment_name(parent_key or "AI_SETUP_SECRET")
        return tokenize_home(replace_secret_fragments(value, env_name, report, current_path), home)
    return value


def sanitize_codex_agent_config(data: dict[str, Any], home: Path, report: BuildReport) -> dict[str, Any]:
    sanitized = dict(data)
    if "mcp_servers" in sanitized:
        sanitized.pop("mcp_servers")
        report.warnings.append("Pominięto sekcję mcp_servers z konfiguracji agenta Codex.")
    return sanitize_structured(sanitized, home, report, ["codex", "agents"])


def read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise SetupError(f"Nie można odczytać TOML {path}: {error}") from error


def toml_key(key: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_-]+", key):
        return key
    return json.dumps(key, ensure_ascii=False)


def toml_string(value: str) -> str:
    if "\n" not in value:
        return json.dumps(value, ensure_ascii=False)

    escaped: list[str] = []
    for character in value:
        codepoint = ord(character)
        if character == "\n":
            escaped.append(character)
        elif character == "\\":
            escaped.append("\\\\")
        elif character == '"':
            escaped.append('\\"')
        elif codepoint < 0x20 or codepoint == 0x7F:
            escaped.append(f"\\u{codepoint:04X}")
        else:
            escaped.append(character)
    return '"""\n' + "".join(escaped) + '"""'


def toml_value(value: Any) -> str:
    if isinstance(value, str):
        return toml_string(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value):
            return "nan"
        if math.isinf(value):
            return "+inf" if value > 0 else "-inf"
        return repr(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, list):
        if any(isinstance(item, dict) for item in value):
            raise SetupError("Nieobsługiwana zagnieżdżona tabela TOML w tablicy wartości.")
        return "[" + ", ".join(toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        entries = ", ".join(f"{toml_key(str(key))} = {toml_value(item)}" for key, item in value.items())
        return "{ " + entries + " }"
    raise SetupError(f"Nieobsługiwany typ TOML: {type(value).__name__}")


def dump_toml(data: dict[str, Any]) -> str:
    lines: list[str] = []

    def write_table(table: dict[str, Any], path: list[str], include_header: bool) -> None:
        scalar_items = [
            (key, value)
            for key, value in table.items()
            if not isinstance(value, dict) and not is_table_array(value)
        ]
        table_items = [(key, value) for key, value in table.items() if isinstance(value, dict)]
        array_table_items = [(key, value) for key, value in table.items() if is_table_array(value)]
        if include_header:
            if lines and lines[-1] != "":
                lines.append("")
            lines.append("[" + ".".join(toml_key(part) for part in path) + "]")
        for key, value in scalar_items:
            lines.append(f"{toml_key(str(key))} = {toml_value(value)}")
        for key, value in table_items:
            write_table(value, [*path, str(key)], True)
        for key, values in array_table_items:
            for item in values:
                if lines and lines[-1] != "":
                    lines.append("")
                item_path = [*path, str(key)]
                lines.append("[[" + ".".join(toml_key(part) for part in item_path) + "]]")
                write_table(item, item_path, False)

    write_table(data, [], False)
    return "\n".join(lines).rstrip() + "\n"


def is_table_array(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(item, dict) for item in value)


def write_text_atomic(path: Path, content: str, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_name, mode)
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def assert_regular_source(path: Path) -> None:
    if path.is_symlink():
        raise SetupError(f"Pomijam symlink poza kontrolowanym payloadem: {path}")
    if not path.is_file():
        raise SetupError(f"Oczekiwano zwykłego pliku: {path}")
    if path.stat().st_size > MAX_FILE_SIZE:
        raise SetupError(f"Plik przekracza limit {MAX_FILE_SIZE} bajtów: {path}")


def copy_plain_file(source: Path, destination: Path) -> None:
    assert_regular_source(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination, follow_symlinks=False)


def copy_portable_file(source: Path, destination: Path, home: Path) -> None:
    assert_regular_source(source)
    content = read_portable_text(source)
    portable_content = content.replace(str(home), RAW_HOME_TOKEN)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(portable_content, encoding="utf-8")
    shutil.copystat(source, destination, follow_symlinks=False)


def copy_plain_tree(source: Path, destination: Path, report: BuildReport, home: Path) -> None:
    if source.is_symlink():
        report.warnings.append(f"Pominięto symlink: {source.name}")
        return
    for root, directories, files in os.walk(source, followlinks=False):
        root_path = Path(root)
        relative_root = root_path.relative_to(source)
        kept_directories: list[str] = []
        for name in directories:
            child = root_path / name
            relative = relative_root / name
            if name in IGNORED_NAMES or blocked_portable_path_reason(relative) or child.is_symlink():
                report.warnings.append(f"Pominięto katalog lub symlink: {source.name}/{relative_root / name}")
                continue
            kept_directories.append(name)
        directories[:] = kept_directories
        for name in files:
            source_file = root_path / name
            relative = relative_root / name
            reason = blocked_portable_path_reason(relative)
            if name in IGNORED_NAMES or reason or source_file.is_symlink():
                report.warnings.append(f"Pominięto plik lub symlink: {source.name}/{relative_root / name}")
                continue
            copy_portable_file(source_file, destination / relative_root / name, home)


def copy_codex_agent_tree(source: Path, destination: Path, home: Path, report: BuildReport) -> None:
    if source.is_symlink():
        report.warnings.append(f"Pominięto symlink: {source.name}")
        return
    for root, directories, files in os.walk(source, followlinks=False):
        root_path = Path(root)
        relative_root = root_path.relative_to(source)
        kept_directories: list[str] = []
        for name in directories:
            child = root_path / name
            relative = relative_root / name
            if name in IGNORED_NAMES or blocked_portable_path_reason(relative) or child.is_symlink():
                report.warnings.append(f"Pominięto katalog lub symlink: {source.name}/{relative}")
                continue
            kept_directories.append(name)
        directories[:] = kept_directories
        for name in files:
            source_file = root_path / name
            relative = relative_root / name
            reason = blocked_portable_path_reason(relative)
            if name in IGNORED_NAMES or reason or source_file.is_symlink():
                report.warnings.append(f"Pominięto plik lub symlink: {source.name}/{relative_root / name}")
                continue
            destination_file = destination / relative_root / name
            if source_file.suffix == ".toml":
                export_toml(source_file, destination_file, home, report, True)
            else:
                copy_portable_file(source_file, destination_file, home)


def export_toml(source: Path, destination: Path, home: Path, report: BuildReport, codex_agent: bool) -> None:
    data = read_toml(source)
    sanitized = (
        sanitize_codex_agent_config(data, home, report)
        if codex_agent
        else sanitize_structured(data, home, report)
    )
    write_text_atomic(destination, dump_toml(sanitized), 0o600)


def build_payload(home: Path, claude_dir: Path, codex_dir: Path, destination: Path) -> BuildReport:
    report = BuildReport()
    destination.mkdir(parents=True, exist_ok=True)
    claude_payload = destination / "claude"
    codex_payload = destination / "codex"

    claude_instructions = claude_dir / "CLAUDE.md"
    if claude_instructions.is_file():
        copy_portable_file(claude_instructions, claude_payload / "CLAUDE.md", home)
    for name in ("agents", "skills"):
        source = claude_dir / name
        if source.is_dir():
            copy_plain_tree(source, claude_payload / name, report, home)

    codex_instructions = codex_dir / "AGENTS.md"
    if codex_instructions.is_file():
        copy_portable_file(codex_instructions, codex_payload / "AGENTS.md", home)
    codex_agents = codex_dir / "agents"
    if codex_agents.is_dir():
        copy_codex_agent_tree(codex_agents, codex_payload / "agents", home, report)
    codex_skills = home / ".agents" / "skills"
    if codex_skills.is_dir():
        copy_plain_tree(codex_skills, codex_payload / "skills", report, home)
    validate_payload(destination)
    scan_payload_for_secrets(destination, local_private_identifiers(home))
    return report


def payload_files(payload: Path) -> list[Path]:
    return sorted(path for path in payload.rglob("*") if path.is_file())


def validate_payload(payload: Path) -> None:
    if not payload.is_dir() or payload.is_symlink():
        raise SetupError(f"Nieprawidłowy katalog payload: {payload}")
    total_size = 0
    for path in payload.rglob("*"):
        if path.is_symlink():
            raise SetupError(f"Payload nie może zawierać symlinków: {path}")
        if not path.is_file() and not path.is_dir():
            raise SetupError(f"Payload zawiera niedozwolony typ pliku: {path}")
        if not path.is_file():
            continue
        relative = path.relative_to(payload).as_posix()
        if relative not in ALLOWED_PAYLOAD_PATHS and not relative.startswith(ALLOWED_PAYLOAD_PREFIXES):
            raise SetupError(f"Niedozwolona ścieżka w payloadzie: {relative}")
        blocked_reason = blocked_portable_path_reason(Path(relative))
        if blocked_reason:
            raise SetupError(f"Payload zawiera {blocked_reason}: {relative}")
        size = path.stat().st_size
        if size > MAX_FILE_SIZE:
            raise SetupError(f"Plik payloadu przekracza limit: {relative}")
        total_size += size
        if total_size > MAX_PAYLOAD_SIZE:
            raise SetupError("Payload przekracza maksymalny rozmiar.")
        read_portable_text(path)
    for toml_path in (payload / "codex").rglob("*.toml") if (payload / "codex").is_dir() else []:
        config = read_toml(toml_path)
        if "mcp_servers" in config:
            raise SetupError(f"Payload nie może zawierać konfiguracji MCP: {toml_path}")


def scan_payload_for_secrets(payload: Path, private_identifiers: Iterable[str] = ()) -> None:
    findings: list[str] = []
    identifiers = {
        value.casefold()
        for value in private_identifiers
        if len(value.strip()) >= 4 and value.casefold() not in GENERIC_PRIVATE_IDENTIFIERS
    }
    for path in payload_files(payload):
        relative = path.relative_to(payload).as_posix()
        content = read_portable_text(path)
        for label, pattern in {**KNOWN_SECRET_PATTERNS, **SCAN_ONLY_SECRET_PATTERNS}.items():
            if pattern.search(content):
                findings.append(f"{relative}: {label}")
        if URL_CREDENTIALS_RE.search(content):
            findings.append(f"{relative}: dane logowania w URL")
        for match in SECRET_ASSIGNMENT_RE.finditer(content):
            if not is_placeholder_secret(match.group("value")):
                findings.append(f"{relative}: jawna wartość {match.group('key')}")
                break
        for match in STRUCTURED_SECRET_RE.finditer(content):
            if not is_placeholder_secret(match.group("value").rstrip(",")):
                findings.append(f"{relative}: jawna wartość {match.group('key')}")
                break
        for match in EMAIL_RE.finditer(content):
            domain = match.group("domain").casefold()
            if domain not in SAFE_EMAIL_DOMAINS and not domain.endswith((".invalid", ".test")):
                findings.append(f"{relative}: adres e-mail")
                break
        if POSIX_USER_HOME_RE.search(content) or WINDOWS_USER_HOME_RE.search(content):
            findings.append(f"{relative}: bezwzględna ścieżka katalogu użytkownika")
        if any(
            contains_private_identifier(content, identifier)
            or contains_private_identifier(relative, identifier)
            for identifier in identifiers
        ):
            findings.append(f"{relative}: lokalny identyfikator użytkownika lub urządzenia")
    if findings:
        raise SetupError("Wykryto potencjalne sekrety lub dane prywatne:\n- " + "\n- ".join(sorted(set(findings))))


def replace_directory_atomic(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.parent / f".{destination.name}.new-{os.getpid()}"
    previous = destination.parent / f".{destination.name}.old-{os.getpid()}"
    if temporary.exists():
        shutil.rmtree(temporary)
    shutil.copytree(source, temporary)
    try:
        if destination.exists():
            os.replace(destination, previous)
        os.replace(temporary, destination)
        if previous.exists():
            shutil.rmtree(previous)
    except Exception:
        if destination.exists() and previous.exists():
            shutil.rmtree(destination)
        if previous.exists():
            os.replace(previous, destination)
        raise
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


def clean_tar_info(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = 0
    info.gid = 0
    info.uname = ""
    info.gname = ""
    info.mtime = 0
    if info.isfile():
        info.mode = 0o700 if info.mode & 0o100 else 0o600
    elif info.isdir():
        info.mode = 0o700
    return info


def write_archive(payload: Path, output: Path) -> None:
    if output.exists():
        raise SetupError(f"Plik backupu już istnieje: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(f".{output.name}.tmp-{os.getpid()}")
    try:
        with tarfile.open(temporary, "w:gz") as archive:
            archive.add(payload, arcname="payload", recursive=True, filter=clean_tar_info)
        os.chmod(temporary, 0o600)
        os.replace(temporary, output)
    finally:
        if temporary.exists():
            temporary.unlink()


def safe_extract_archive(archive_path: Path, destination: Path) -> None:
    try:
        archive = tarfile.open(archive_path, "r:*")
    except (OSError, tarfile.TarError) as error:
        raise SetupError(f"Nie można otworzyć archiwum {archive_path}: {error}") from error
    with archive:
        members = archive.getmembers()
        total_size = 0
        seen_paths: set[str] = set()
        for member in members:
            relative = PurePosixPath(member.name)
            if (
                member.name in {"", "."}
                or "\\" in member.name
                or relative.is_absolute()
                or ".." in relative.parts
                or member.name in seen_paths
            ):
                raise SetupError(f"Niebezpieczna ścieżka w archiwum: {member.name}")
            seen_paths.add(member.name)
            if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
                raise SetupError(f"Niedozwolony typ wpisu w archiwum: {member.name}")
            total_size += member.size
            if member.size > MAX_FILE_SIZE or total_size > MAX_PAYLOAD_SIZE:
                raise SetupError("Archiwum przekracza limit rozmiaru.")
        destination.mkdir(parents=True, exist_ok=True)
        for member in members:
            target = destination.joinpath(*PurePosixPath(member.name).parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                os.chmod(target, 0o700)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                raise SetupError(f"Nie można odczytać pliku z archiwum: {member.name}")
            with source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            os.chmod(target, 0o700 if member.mode & 0o100 else 0o600)


def resolve_source(source: Path, temporary_root: Path) -> Path:
    if source.is_file():
        safe_extract_archive(source, temporary_root)
        payload = temporary_root / "payload"
        extracted_entries = {path.name for path in temporary_root.iterdir()}
        if extracted_entries != {"payload"}:
            raise SetupError("Archiwum backupu może zawierać wyłącznie katalog payload/.")
        return payload
    if source.is_dir():
        if source.name == "payload":
            return source
        payload = source / "payload"
        if payload.is_dir():
            return payload
    raise SetupError(f"Źródło nie jest payloadem ani archiwum backupu: {source}")


def target_paths(home: Path, claude_dir: Path, codex_dir: Path) -> dict[str, Path]:
    return {
        "claude/CLAUDE.md": claude_dir / "CLAUDE.md",
        "claude/agents": claude_dir / "agents",
        "claude/skills": claude_dir / "skills",
        "codex/AGENTS.md": codex_dir / "AGENTS.md",
        "codex/agents": codex_dir / "agents",
        "codex/skills": home / ".agents" / "skills",
    }


def existing_restore_targets(payload: Path, targets: dict[str, Path]) -> list[tuple[str, Path]]:
    result: list[tuple[str, Path]] = []
    for relative, target in targets.items():
        if (payload / relative).exists() and target.exists():
            result.append((relative, target))
    return result


def refuse_symlink_path(path: Path, home: Path) -> None:
    current = path
    while current != current.parent:
        if current.is_symlink():
            raise SetupError(f"Cel prowadzi przez symlink; restore został zatrzymany: {path}")
        if current == home:
            return
        current = current.parent


def create_restore_point(payload: Path, targets: dict[str, Path], home: Path) -> Path | None:
    existing = existing_restore_targets(payload, targets)
    if not existing:
        return None
    restore_point_root = home / ".ai-setup" / "restore-points"
    restore_point = restore_point_root / filename_timestamp()
    suffix = 1
    while restore_point.exists():
        restore_point = restore_point_root / f"{filename_timestamp()}-{suffix}"
        suffix += 1
    restore_point.mkdir(parents=True, mode=0o700)
    os.chmod(restore_point, 0o700)
    for relative, target in existing:
        destination = restore_point / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        if target.is_dir():
            shutil.copytree(target, destination, symlinks=True)
        else:
            shutil.copy2(target, destination, follow_symlinks=False)
            os.chmod(destination, 0o600)
    notice = (
        "Local restore point created before applying a portable setup.\n"
        "It may contain private agent or skill files from the target device.\n"
        "This directory must not be committed or shared.\n"
    )
    write_text_atomic(restore_point / "PRIVATE-RESTORE-POINT.txt", notice, 0o600)
    return restore_point


def copy_restored_file(source: Path, destination: Path, home: Path) -> None:
    assert_regular_source(source)
    refuse_symlink_path(destination, home)
    try:
        content = source.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        copy_plain_file(source, destination)
        return
    restored_content = content.replace(RAW_HOME_TOKEN, str(home))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(restored_content, encoding="utf-8")
    os.chmod(destination, source.stat().st_mode & 0o777)


def copy_payload_directory(source: Path, target: Path, replace: bool, home: Path) -> None:
    if replace and target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    for path in source.rglob("*"):
        relative = path.relative_to(source)
        destination = target / relative
        refuse_symlink_path(destination, home)
        if path.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
        elif path.is_file():
            copy_restored_file(path, destination, home)


def restore_payload(
    payload: Path,
    home: Path,
    claude_dir: Path,
    codex_dir: Path,
    dry_run: bool,
    replace: bool,
) -> Path | None:
    targets = target_paths(home, claude_dir, codex_dir)
    actions = [(relative, target) for relative, target in targets.items() if (payload / relative).exists()]
    for _, target in actions:
        refuse_symlink_path(target, home)
    if dry_run:
        print("Plan instalacji:")
        for relative, target in actions:
            print(f"- {relative} -> {target}")
        return None
    restore_point = create_restore_point(payload, targets, home)
    claude_dir.mkdir(parents=True, exist_ok=True)
    codex_dir.mkdir(parents=True, exist_ok=True)
    for relative, target in actions:
        source = payload / relative
        if source.is_dir():
            copy_payload_directory(source, target, replace, home)
        else:
            copy_restored_file(source, target, home)
    return restore_point


def default_directories(home: Path, args: argparse.Namespace) -> tuple[Path, Path]:
    if args.claude_dir:
        claude_dir = Path(args.claude_dir).expanduser().resolve()
    elif args.home:
        claude_dir = home / ".claude"
    else:
        claude_dir = Path(os.environ.get("CLAUDE_CONFIG_DIR", home / ".claude")).expanduser().resolve()
    if args.codex_dir:
        codex_dir = Path(args.codex_dir).expanduser().resolve()
    elif args.home:
        codex_dir = home / ".codex"
    else:
        codex_dir = Path(os.environ.get("CODEX_HOME", home / ".codex")).expanduser().resolve()
    return claude_dir, codex_dir


def print_build_report(report: BuildReport) -> None:
    for warning in sorted(set(report.warnings)):
        print(f"Ostrzeżenie: {warning}")
    if report.redactions:
        print(f"Zastąpiono sekrety w {len(set(report.redactions))} polach konfiguracji.")
    if report.required_environment:
        print("Wymagane zmienne po restore: " + ", ".join(sorted(report.required_environment)))


def command_backup(args: argparse.Namespace, repository: Path) -> None:
    home = Path(args.home).expanduser().resolve() if args.home else Path.home().resolve()
    claude_dir, codex_dir = default_directories(home, args)
    with tempfile.TemporaryDirectory(prefix="ai-setup-build-") as temporary:
        temporary_root = Path(temporary)
        payload = temporary_root / "payload"
        report = build_payload(home, claude_dir, codex_dir, payload)
        if args.project:
            destination = repository / "payload"
            replace_directory_atomic(payload, destination)
            print(f"Zaktualizowano payload projektu: {destination}")
            print_build_report(report)
            return
        output = Path(args.output).expanduser() if args.output else repository / "backups"
        if output.suffixes[-2:] != [".tar", ".gz"]:
            output = output / f"ai-setup-{filename_timestamp()}.tar.gz"
        output = output.resolve()
        write_archive(payload, output)
        print(f"Utworzono przenośny backup: {output}")
        print_build_report(report)


def command_restore(args: argparse.Namespace, repository: Path) -> None:
    home = Path(args.home).expanduser().resolve() if args.home else Path.home().resolve()
    claude_dir, codex_dir = default_directories(home, args)
    source = Path(args.source).expanduser().resolve() if args.source else repository.resolve()
    with tempfile.TemporaryDirectory(prefix="ai-setup-restore-") as temporary:
        payload = resolve_source(source, Path(temporary))
        validate_payload(payload)
        scan_payload_for_secrets(payload, local_private_identifiers(home))
        restore_point = restore_payload(payload, home, claude_dir, codex_dir, args.dry_run, args.replace)
        if args.dry_run:
            return
        print("Globalne instrukcje, agenci i skille zostały zainstalowane.")
        if restore_point:
            print(f"Lokalny punkt przywracania: {restore_point}")


def command_verify(args: argparse.Namespace, repository: Path) -> None:
    source = Path(args.source).expanduser().resolve() if args.source else repository.resolve()
    with tempfile.TemporaryDirectory(prefix="ai-setup-verify-") as temporary:
        payload = resolve_source(source, Path(temporary))
        validate_payload(payload)
        scan_payload_for_secrets(payload, local_private_identifiers(Path.home().resolve()))
        print("Payload jest poprawny i nie zawiera rozpoznanych sekretów ani danych prywatnych.")


def add_location_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--home", help="Alternatywny katalog HOME, przydatny w testach.")
    parser.add_argument("--claude-dir", help="Nadpisuje CLAUDE_CONFIG_DIR.")
    parser.add_argument("--codex-dir", help="Nadpisuje CODEX_HOME.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Przenośny backup globalnych instrukcji, agentów i skilli Claude Code oraz Codex."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    backup = subparsers.add_parser("backup", help="Utwórz sanitizowany backup bieżącego setupu.")
    backup.add_argument("-o", "--output", help="Plik .tar.gz albo katalog docelowy.")
    backup.add_argument("--project", action="store_true", help="Zaktualizuj payload/ w tym repo.")
    add_location_arguments(backup)

    restore = subparsers.add_parser("restore", help="Zainstaluj setup z repo lub backupu .tar.gz.")
    restore.add_argument("source", nargs="?", help="Repo, katalog payload albo archiwum; domyślnie bieżące repo.")
    restore.add_argument("--dry-run", action="store_true", help="Pokaż plan bez zapisywania plików.")
    restore.add_argument("--replace", action="store_true", help="Usuń dodatkowe pliki w katalogach agents/skills.")
    add_location_arguments(restore)

    verify = subparsers.add_parser("verify", help="Sprawdź strukturę i potencjalne sekrety.")
    verify.add_argument("source", nargs="?", help="Repo, katalog payload albo archiwum; domyślnie bieżące repo.")
    return parser


def main() -> int:
    ensure_python_version()
    parser = build_parser()
    args = parser.parse_args()
    repository = Path(__file__).resolve().parent.parent
    try:
        if args.command == "backup":
            command_backup(args, repository)
        elif args.command == "restore":
            command_restore(args, repository)
        elif args.command == "verify":
            command_verify(args, repository)
        return 0
    except SetupError as error:
        print(f"Błąd: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
