# -*- coding: utf-8 -*-
import re
from functools import lru_cache
from urllib.parse import parse_qsl, unquote, urlsplit

from charmie.themes import theme_qcolor


def endpoint_without_params(endpoint):
    endpoint = (endpoint or "").strip()
    if not endpoint:
        return ""
    try:
        parsed = urlsplit(endpoint)
    except Exception:
        parsed = None
    if parsed and parsed.scheme:
        path = parsed.path.strip("/") or parsed.netloc
        endpoint = path.rsplit("/", 1)[-1] if path else parsed.netloc
    return unquote(endpoint.split("?", 1)[0].split("&", 1)[0].strip())


def endpoint_display(endpoint):
    clean = endpoint_without_params(endpoint)
    if not clean:
        return ""
    tail = clean.rsplit("/", 1)[-1]
    parts = [p for p in tail.split(".") if p]
    if len(parts) >= 2:
        return f"{parts[-2]}/{parts[-1]}"
    if "/" in clean:
        left, right = clean.rsplit("/", 1)
        return f"{left.rsplit('/', 1)[-1]}/{right}"
    return clean


def endpoint_params(endpoint):
    endpoint = endpoint or ""
    query = ""
    try:
        query = urlsplit(endpoint).query
    except Exception:
        pass
    if not query and "?" in endpoint:
        query = endpoint.split("?", 1)[1]
    if not query:
        return []
    return [(unquote(k), unquote(v)) for k, v in parse_qsl(query, keep_blank_values=True)]


def api_time_label(fecha):
    m = re.match(r"(\d{2})-(\d{2})-\d{4}-(\d{2}):(\d{2}):(\d{2})", fecha or "")
    if m:
        month, day, hour, minute, second = m.groups()
        return f"{day}/{month} {hour}:{minute}:{second}"
    return (fecha or "")[:14] or "--/-- --:--"


def status_text_and_color(call):
    if call.get("failed"):
        return "HTTP FAILED", theme_qcolor("#F44747")
    status = call.get("status")
    if status is None:
        return "...", theme_qcolor("#8B949E")
    reason = call.get("status_reason") or {
        200: "OK", 201: "Created", 204: "No Content", 400: "Bad Request",
        401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
        500: "Internal Server Error",
    }.get(status, "")
    color = (
        theme_qcolor("#20EFA3") if status < 300 else
        theme_qcolor("#61AFFE") if status < 400 else
        theme_qcolor("#CE9178") if status < 500 else
        theme_qcolor("#F44747")
    )
    return f"{status} {reason}".strip(), color


@lru_cache(maxsize=256)
def _compile_search_pattern(query, match_case, whole_word, regex):
    """Compila y cachea el patrón de búsqueda por (query, opciones)."""
    flags = 0 if match_case else re.IGNORECASE
    if regex:
        try:
            return re.compile(query, flags)
        except re.error:
            return None
    pattern = re.escape(query)
    if whole_word:
        pattern = r"\b" + pattern + r"\b"
    return re.compile(pattern, flags)


def search_matches_text(text, query, match_case=False, whole_word=False, regex=False):
    if not query:
        return False
    compiled = _compile_search_pattern(query, match_case, whole_word, regex)
    if compiled is None:
        return False
    return compiled.search(text or "") is not None


def search_count_text(text, query, match_case=False, whole_word=False, regex=False):
    if not query:
        return 0
    compiled = _compile_search_pattern(query, match_case, whole_word, regex)
    if compiled is None:
        return 0
    return len(compiled.findall(text or ""))
