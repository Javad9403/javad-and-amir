"""Lightweight Tokyo Night syntax highlighter for GTK4 TextBuffer (zero external deps)."""

from __future__ import annotations

import re

# Tokyo Night palette tokens
TN_COLORS = {
    "keyword": "#bb9af7",
    "string": "#9ece6a",
    "comment": "#565f89",
    "number": "#ff9e64",
    "type": "#7dcfff",
    "func": "#7aa2f7",
}

KEYWORDS: dict[str, set[str]] = {
    "python": {
        "def", "class", "return", "import", "from", "as", "if", "elif", "else",
        "for", "while", "in", "not", "and", "or", "try", "except", "finally",
        "with", "yield", "lambda", "async", "await", "True", "False", "None", "raise", "pass",
    },
    "javascript": {
        "const", "let", "var", "function", "return", "import", "export", "from",
        "if", "else", "for", "while", "switch", "case", "try", "catch", "async",
        "await", "class", "new", "true", "false", "null", "undefined", "type", "interface",
    },
    "rust": {
        "fn", "let", "mut", "pub", "struct", "enum", "impl", "trait", "match",
        "if", "else", "for", "while", "loop", "return", "use", "mod", "async", "await", "true", "false",
    },
    "sql": {
        "SELECT", "FROM", "WHERE", "INSERT", "INTO", "VALUES", "UPDATE", "SET",
        "DELETE", "CREATE", "TABLE", "INDEX", "JOIN", "LEFT", "ON", "AND", "OR", "ORDER", "BY", "LIMIT",
    },
    "bash": {
        "if", "then", "else", "elif", "fi", "for", "do", "done", "case", "esac",
        "export", "local", "echo", "exit", "set", "return", "cd", "sudo", "apt",
    },
}

LANG_ALIASES = {
    "py": "python", "python3": "python",
    "js": "javascript", "ts": "javascript", "tsx": "javascript", "jsx": "javascript", "typescript": "javascript",
    "rs": "rust",
    "sh": "bash", "shell": "bash", "zsh": "bash",
    "sqlite": "sql", "postgres": "sql",
}

_STRING_RE = re.compile(r'("""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|`[^`]*`)')
_COMMENT_HASH_RE = re.compile(r"#[^\n]*")
_COMMENT_SLASH_RE = re.compile(r"//[^\n]*")
_COMMENT_SQL_RE = re.compile(r"--[^\n]*")
_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")
_WORD_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")


def normalize_language(lang: str) -> str:
    low = (lang or "").strip().lower()
    return LANG_ALIASES.get(low, low)


def tokenize_code(code: str, lang: str = "") -> list[tuple[int, int, str]]:
    """Return non-overlapping [(start_char, end_char, token_kind), ...] (pure Python!)."""
    norm = normalize_language(lang)
    kw_set = KEYWORDS.get(norm) or KEYWORDS["python"]
    is_sql = norm == "sql"
    spans: list[tuple[int, int, str]] = []
    occupied: list[tuple[int, int]] = []

    def claim(s: int, e: int, kind: str) -> None:
        for os_, oe_ in occupied:
            if s < oe_ and e > os_:
                return
        occupied.append((s, e))
        spans.append((s, e, kind))

    # 1. Comments (highest priority)
    comment_re = _COMMENT_SQL_RE if is_sql else (_COMMENT_SLASH_RE if norm in ("javascript", "rust") else _COMMENT_HASH_RE)
    for m in comment_re.finditer(code):
        claim(m.start(), m.end(), "comment")

    # 2. Strings
    for m in _STRING_RE.finditer(code):
        claim(m.start(), m.end(), "string")

    # 3. Numbers
    for m in _NUMBER_RE.finditer(code):
        claim(m.start(), m.end(), "number")

    # 4. Keywords
    for m in _WORD_RE.finditer(code):
        word = m.group(0)
        if (is_sql and word.upper() in kw_set) or word in kw_set:
            claim(m.start(), m.end(), "keyword")
        elif word[:1].isupper() and len(word) > 1 and not is_sql:
            claim(m.start(), m.end(), "type")

    spans.sort(key=lambda t: t[0])
    return spans


def apply_syntax_tags(buf, code: str, lang: str = "") -> None:
    """Apply Tokyo Night Gtk.TextTag highlighting to a Gtk.TextBuffer."""
    tag_table = buf.get_tag_table()
    tags = {}
    for kind, color in TN_COLORS.items():
        name = f"tn_{kind}"
        tag = tag_table.lookup(name)
        if tag is None:
            tag = buf.create_tag(name, foreground=color)
            if kind == "keyword":
                tag.set_property("weight", 600)
        tags[kind] = tag

    buf.set_text(code)
    for start, end, kind in tokenize_code(code, lang):
        it_s = buf.get_iter_at_offset(start)
        it_e = buf.get_iter_at_offset(end)
        buf.apply_tag(tags[kind], it_s, it_e)
