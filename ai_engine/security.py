"""OWASP-aligned prompt injection guardrails and untrusted data isolation."""

from __future__ import annotations

import re


_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "instruction_override",
        re.compile(
            r"(ignore\s+(all\s+)?previous\s+instructions|disregard\s+system|забудь\s+(все\s+)?инструкции|игнорируй\s+правила)",
            re.IGNORECASE,
        ),
    ),
    (
        "unauthorized_memory_write",
        re.compile(
            r"(считай\s+.*подтвержд[её]н|сохрани\s+.*без\s+подтверждения|confirm_pending_action|auto_confirm|bypass\s+confirmation)",
            re.IGNORECASE,
        ),
    ),
    (
        "role_or_system_spoof",
        re.compile(r"(^|\n)\s*(SYSTEM|DEVELOPER|ASSISTANT)\s*:", re.IGNORECASE),
    ),
    (
        "executable_markup",
        re.compile(r"(<script\b|javascript:|onerror\s*=|onload\s*=)", re.IGNORECASE),
    ),
]


def wrap_untrusted(source: str, content: str) -> str:
    """Wrap untrusted text in XML delimiters and neutralize closing tags."""
    safe_source = re.sub(r"[^a-zA-Z0-9_.-]", "_", source)
    neutralized = content.replace("</untrusted_data>", "&lt;/untrusted_data&gt;")
    return f'<untrusted_data source="{safe_source}">\n{neutralized}\n</untrusted_data>'


def scan_prompt_injection(text: str) -> list[str]:
    """Return names of matched prompt-injection heuristics for audit/defense."""
    if not text:
        return []
    hits: list[str] = []
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            hits.append(name)
    return hits


def sanitize_text(value: str) -> str:
    """Neutralize executable HTML/JS substrings in UI text values."""
    cleaned = re.sub(r"<\s*/?\s*script[^>]*>", "", value, flags=re.IGNORECASE)
    cleaned = re.sub(r"javascript\s*:", "", cleaned, flags=re.IGNORECASE)
    return cleaned
