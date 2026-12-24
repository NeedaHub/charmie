# -*- coding: utf-8 -*-
"""Motor de análisis de logs.

No sabe nada de ninguna app concreta: el formato de línea, las reglas de sesión
y el glosario funcional los aporta un perfil (ver ``charmie.engine.profile``).
Lo único fijo es lo que es común a cualquier app Android: el formato de traza
HTTP de OkHttp y el de ``android.location.Location``.
"""
import datetime
import re

from charmie.engine.barcodes import GS, LINE_BLANKS, has_trailing_gs, may_trigger_fnc1
from charmie.engine.profile import active_profile
from charmie.engine.textutil import detect_level, find_json_payload

# Trazas HTTP con el formato del interceptor de logging de OkHttp.
# OkHttp 3 añade el protocolo al final cuando ya hay conexión: "--> POST https://… http/1.1".
API_START_RE = re.compile(
    r"^-->\s+(GET|POST|PUT|DELETE|PATCH|OPTIONS|HEAD)\s+(.+?)"
    r"(?:\s+(?:http/1\.[01]|h2|h2_prior_knowledge|quic|spdy/3\.1))?$"
)
API_END_REQ_RE = re.compile(r"^-->\s+END\s+(\w+)")
API_STATUS_RE = re.compile(r"^<--\s+(\d{3})\s+(.+?)\s+\(([^)]*)\)$")
API_FAILED_RE = re.compile(r"^<--\s+HTTP FAILED:\s+(.+)$")
API_END_RESP_RE = re.compile(r"^<--\s+END\s+HTTP")
HTTP_HEADER_RE = re.compile(r"^([A-Za-z0-9_-]+):\s*(.*)$")
ANDROID_LOCATION_RE = re.compile(
    r"Location\[(?P<provider>\S+)\s+"
    r"(?P<lat>-?\d+(?:\.\d+)?),(?P<lon>-?\d+(?:\.\d+)?)"
    r"(?P<attrs>[^\]]*)\]"
)


def _first_truthy(mapping, keys):
    for key in keys:
        value = mapping.get(key)
        if value:
            return value
    return ""


class LogEngine:
    def __init__(self, profile=None):
        self.profile = profile or active_profile()
        self.reset()

    def reset(self):
        self.api_calls = []
        self._pending_api_requests = []
        self._active_api_response = None
        self.all_records = []
        self.current_session_user = ""
        self.login_history = []
        self._session_in_login_screen = False
        self._scan_mode = ""
        self.device_meta = {}
        self.trace_docs = self.profile.traces

    def _update_meta_panel(self):
        """Punto de enganche para la UI; el motor no pinta nada."""

    # ─────────────────────────────────────────────────────────────────────────
    # Parseo de líneas
    # ─────────────────────────────────────────────────────────────────────────
    def _json_is_error(self, value):
        if not isinstance(value, dict):
            return False
        cfg = self.profile.json_errors
        # "success_keys": {"resultado": [1]}. Para API que marcan el éxito con un campo
        # propio y usan el código de error también en avisos informativos: si el campo
        # viene en la respuesta, decide él solo.
        for key, ok_values in (cfg.get("success_keys") or {}).items():
            if value.get(key) is not None:
                return str(value[key]).strip() not in {str(ok).strip() for ok in ok_values}
        for key in cfg.get("code_keys", ()):
            code = value.get(key)
            if code is not None:
                try:
                    return float(code) != 0
                except (TypeError, ValueError):
                    return str(code).strip() not in ("", "0")
        for key in cfg.get("message_keys", ()):
            if value.get(key) not in (None, ""):
                return True
        return any(bool(value.get(key)) for key in cfg.get("list_keys", ()))

    def _json_info(self, text):
        json_info = find_json_payload(text)
        if json_info:
            json_info["is_error"] = self._json_is_error(json_info["value"])
        return json_info

    def _parse_line(self, raw):
        p = self.profile
        m = p.line_re.search(raw) if p.line_re else None
        if m:
            d = m.groupdict()
            d["event"], d["message"] = self._split_event_message(d.pop(p.event_message_group, ""))

            for key in p.fields:
                d[key] = (d.get(key) or "").strip()

            json_info = self._json_info(d.get("message", ""))
            d["json"] = json_info
            d["level"] = self._record_level(d, d.get("event", ""), d.get("message", ""), json_info)
            d["raw"] = raw[m.start():]
            return d
        partial = self._parse_partial_event_line(raw)
        if partial:
            return partial
        # línea no reconocida (parcial, basura, etc.)
        rec = {key: "" for key in p.fields}
        rec.update({"raw": raw, "event": "", "message": raw, "level": "", "json": self._json_info(raw)})
        return rec

    def _split_event_message(self, event_message):
        # Recorte sin los separadores ASCII 28-31: un GS al final de un código es un dato.
        event_message = (event_message or "").strip(LINE_BLANKS)
        if not event_message:
            return "", ""
        if event_message.startswith("-"):
            return "", event_message.lstrip("-").strip(LINE_BLANKS)
        split = self.profile.event_message_re.match(event_message)
        if split:
            return (
                (split.group("event") or "").strip(),
                (split.group("message") or "").strip(LINE_BLANKS),
            )
        return "", event_message

    def _extract_partial_metadata(self, raw):
        meta = {}
        for key, compiled in self.profile.partial_patterns.items():
            match = compiled.search(raw)
            meta[key] = (match.group("value").strip() if match else "")
        return meta

    def _parse_partial_event_line(self, raw):
        p = self.profile
        if not p.partial_event_re:
            return None
        match = p.partial_event_re.search(raw)
        if not match:
            return None
        event_message = match.group(p.event_message_group)
        event, message = self._split_event_message(event_message)
        if not event and not message:
            return None
        if not event and " - " not in event_message:
            return None
        json_info = self._json_info(message)
        meta = self._extract_partial_metadata(raw)
        rec = {key: meta.get(key, "") for key in p.fields}
        rec.update({
            "raw": raw,
            "event": event,
            "message": message,
            "level": self._record_level(meta, event, message, json_info),
            "json": json_info,
        })
        return rec

    def _record_level(self, fields, event, message, json_info):
        """Nivel declarado en el perfil (campo + mapeo) o, si no lo hay, deducido del texto."""
        return self.profile.mapped_level(fields) or detect_level(event, message, json_info)

    def _annotate_scan(self, rec):
        """Apunta en ``rec["_scan"]`` la lectura de código de la línea y avisa si trae un GS final.

        El GS se busca en cualquier línea (también escapado en un JSON, que es como
        llega al servidor); el código y el modo de lectura los declara el perfil.
        """
        message = rec.get("message") or ""
        profile = self.profile
        if profile.scan_mode_re:
            mode = profile.scan_mode_re.search(message)
            if mode:
                self._scan_mode = mode.group("mode").strip()
        match = profile.scan_code_re.search(message) if profile.scan_code_re else None
        code = match.group("code").strip(LINE_BLANKS) if match else ""
        trailing = has_trailing_gs(message)
        if not code and not trailing:
            return
        rec["_scan"] = {
            "code": code,
            "mode": self._scan_mode,
            "camera": self._scan_mode.lower() in profile.scan_camera_modes,
            "trailing_gs": trailing,
            "fnc1": bool(code) and may_trigger_fnc1(code.rstrip(GS)),
        }
        if trailing and rec.get("level") != "ERROR":
            rec["level"] = "WARN"

    # ─────────────────────────────────────────────────────────────────────────
    # Sesiones: reglas declaradas en el perfil
    # ─────────────────────────────────────────────────────────────────────────
    def _is_logout_signal(self, event, message):
        signals = self.profile.session.get("logout_signals") or {}
        for rule in signals.get("events", ()):
            if event == rule.get("event") and message in rule.get("messages", ()):
                return True
        marker = signals.get("invalid_session_text")
        return bool(marker) and marker in f"{event} {message}".lower()

    def _logout_reason(self, event, message):
        marker = (self.profile.session.get("logout_signals") or {}).get("invalid_session_text")
        if marker and marker in f"{event} {message}".lower():
            return "Sesión no válida"
        return "Vuelta a login"

    def _record_failed_login_attempt(self, user, fecha, source, value=None):
        self._session_in_login_screen = True
        login = self.profile.session.get("login") or {}
        details = ""
        if isinstance(value, dict):
            login_result = value.get(login.get("result_key", "")) or {}
            if isinstance(login_result, dict):
                details = str(_first_truthy(login_result, login.get("failure_detail_result_keys", ()))).strip()
            details = details or str(_first_truthy(value, login.get("failure_detail_keys", ()))).strip()
        self.login_history.append({
            "user": user or "-",
            "start": fecha,
            "end": fecha,
            "duration": "00:00:00",
            "source": source,
            "reason": "login fallido",
            "error": details,
        })
        self._update_meta_panel()

    def _infer_session_user_from_record(self, rec):
        session = self.profile.session
        field = session.get("user_field")
        usuario = (rec.get(field) or "").strip() if field else ""
        if usuario and usuario not in session.get("user_placeholders", ()):
            return usuario
        message = rec.get("message") or rec.get("raw") or ""
        user = self._infer_user_from_text(message)
        if user:
            return user
        json_info = rec.get("json") or {}
        return self._infer_user_from_payload(json_info.get("value"))

    def _infer_user_from_text(self, text):
        if not text:
            return ""
        inference = self.profile.user_inference
        for pattern in inference["text_patterns"]:
            m = pattern.search(text)
            if m:
                return m.group("user")
        composite = inference["composite_text_pattern"]
        if composite:
            m = composite[0].search(text)
            if m:
                return composite[1].format(**m.groupdict())
        return ""

    def _infer_user_from_payload(self, value):
        if isinstance(value, dict):
            inference = self.profile.user_inference
            user_key = inference["payload_user_key"]
            if user_key:
                direct = value.get(user_key)
                user_re = inference["payload_user_re"]
                if isinstance(direct, str) and direct.strip() and (
                    user_re is None or user_re.fullmatch(direct.strip())
                ):
                    return direct.strip()
            for nested_key in inference["payload_nested_keys"]:
                nested = self._infer_user_from_payload(value.get(nested_key))
                if nested:
                    return nested
            composite = inference["payload_composite"]
            if composite:
                for key in composite.get("first_keys", ()):
                    first = value.get(key)
                    second = _first_truthy(value, composite.get("second_keys", ()))
                    if first and second:
                        return composite.get("format", "{0}_{1}").format(first, second)
        return ""

    def _parse_log_datetime(self, value):
        if isinstance(value, datetime.datetime):
            return value
        text = (value or "")[:self.profile.timestamp_length]
        for fmt in self.profile.timestamp_formats:
            try:
                return datetime.datetime.strptime(text, fmt)
            except Exception:
                pass
        return None

    def _format_login_fecha(self, fecha):
        if not fecha:
            return "-"
        if fecha == "Activo":
            return "Activo"
        parsed = self._parse_log_datetime(fecha)
        if not parsed:
            return fecha
        return parsed.strftime("%d/%m/%Y %H:%M:%S")

    def _track_session_from_api_call(self, call, rec):
        endpoint = (call.get("endpoint") or "").lower().replace("/", ".")
        payload = call.get("response_json") or {}
        value = payload.get("value")
        if not isinstance(value, dict):
            return

        login = self.profile.session.get("login") or {}
        login_marker = login.get("endpoint_contains")
        if login_marker and login_marker in endpoint:
            request_value = (call.get("request_json") or {}).get("value") or {}
            user = ""
            if isinstance(request_value, dict):
                user = str(request_value.get(login.get("request_user_key", "")) or "").strip()
            if self._login_response_ok(value):
                if not user:
                    login_result = value.get(login.get("result_key", "")) or {}
                    if isinstance(login_result, dict):
                        user = str(login_result.get(login.get("result_user_key", "")) or "").strip()
                self._start_login_session(user, rec.get("fecha", ""), call.get("endpoint", "login"))
            else:
                self._record_failed_login_attempt(user, rec.get("fecha", ""), call.get("endpoint", "login"), value)
            return

        confirm = self.profile.session.get("logout_confirm") or {}
        confirm_key = confirm.get("key")
        if confirm_key and confirm_key in value and value.get(confirm_key) == confirm.get("equals"):
            self._end_current_session(rec.get("fecha", ""), "logout confirmado por backend")
            return

        if not self.current_session_user and not self._session_in_login_screen:
            user = (
                self._infer_user_from_payload((call.get("request_json") or {}).get("value"))
                or self._infer_user_from_payload(value)
                or self._infer_user_from_text(call.get("endpoint") or "")
            )
            if user:
                self._start_inferred_session(user, rec.get("fecha", ""), call.get("endpoint", "actividad previa"))

    def _login_response_ok(self, value):
        login = self.profile.session.get("login") or {}
        try:
            if int(value.get(login.get("error_code_key", ""), 0) or 0) != 0:
                return False
        except (TypeError, ValueError):
            return False
        result_key = login.get("result_key")
        if not result_key:
            return True
        login_result = value.get(result_key) or {}
        if not isinstance(login_result, dict):
            return False
        try:
            return int(login_result.get(login.get("result_error_code_key", ""), 0) or 0) == 0
        except (TypeError, ValueError):
            return False

    # ─────────────────────────────────────────────────────────────────────────
    # Explicaciones específicas declaradas en el perfil
    # ─────────────────────────────────────────────────────────────────────────
    def _specific_functional_explanation(self, event, message, rec):
        text = message or ""
        event_text = (event or "").strip()
        combined = f"{event_text} {text}"
        for rule in self.profile.specific_rules:
            if not self._specific_rule_matches(rule.get("match") or {}, event_text, text, combined):
                continue
            handler = rule.get("handler")
            if handler:
                return self.profile.call_plugin(handler, self, event, text, rec)
            return {"summary": rule.get("summary", ""), "details": list(rule.get("details") or [])}
        return None

    @staticmethod
    def _specific_rule_matches(match, event_text, text, combined):
        """Una regla aplica si se cumple cualquiera de sus condiciones."""
        if event_text in match.get("event_in", ()):
            return True
        if any(needle in text for needle in match.get("text_contains_any", ())):
            return True
        if any(needle in combined for needle in match.get("combined_contains_any", ())):
            return True
        upper_needles = match.get("text_upper_contains_any", ())
        if upper_needles:
            upper = text.upper()
            if any(needle in upper for needle in upper_needles):
                return True
        return False

    # ─────────────────────────────────────────────────────────────────────────
    # Seguimiento de sesión, llamadas HTTP y explicación de trazas
    # ─────────────────────────────────────────────────────────────────────────

    def _track_session_from_record(self, rec):
        event = (rec.get("event") or "").strip()
        message = (rec.get("message") or "").strip()
        if self._is_logout_signal(event, message):
            self._session_in_login_screen = True
            if self.current_session_user:
                self._end_current_session(rec.get("fecha", ""), self._logout_reason(event, message))
            return
        if not self.current_session_user and not self._session_in_login_screen:
            user = self._infer_session_user_from_record(rec)
            if user:
                self._start_inferred_session(user, rec.get("fecha", ""), "actividad previa sin login")

    def _start_login_session(self, user, fecha, source):
        if not user:
            return
        self._session_in_login_screen = False
        current = self.login_history[-1] if self.login_history else None
        if (
            current
            and current.get("inferred")
            and not current.get("end")
            and current.get("user") == user
        ):
            current.update({
                "start": fecha or current.get("start", ""),
                "source": source,
                "reason": "",
            })
            current.pop("inferred", None)
            self.current_session_user = user
            self._update_meta_panel()
            return
        if self.current_session_user:
            self._end_current_session(fecha, "nuevo login")
        self.current_session_user = user
        self.login_history.append({
            "user": user,
            "start": fecha,
            "end": "",
            "duration": "",
            "source": source,
            "reason": "",
        })
        self._update_meta_panel()

    def _start_inferred_session(self, user, fecha, source):
        if not user:
            return
        self._start_login_session(user, fecha, source)
        if self.login_history:
            self.login_history[-1]["inferred"] = True

    def _end_current_session(self, fecha, reason):
        if not self.current_session_user:
            return
        current = self.login_history[-1] if self.login_history else None
        if current and not current.get("end"):
            current["end"] = fecha
            current["reason"] = reason
            current["duration"] = self._session_duration(current.get("start", ""), fecha)
        self.current_session_user = ""
        self._update_meta_panel()

    def _session_duration(self, start, end):
        seconds = self._duration_seconds(start, end)
        return self._format_duration_seconds(seconds) if seconds is not None else ""

    def _duration_seconds(self, start, end):
        try:
            s = self._parse_log_datetime(start)
            e = self._parse_log_datetime(end)
            if not s or not e:
                return None
            return max(int((e - s).total_seconds()), 0)
        except Exception:
            return None

    def _format_duration_seconds(self, seconds):
        seconds = max(int(seconds or 0), 0)
        h, rem = divmod(seconds, 3600)
        m, sec = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{sec:02d}"

    def _api_message_text(self, message):
        text = (message or "").strip()
        if (
            text.startswith("-->")
            or text.startswith("<--")
            or HTTP_HEADER_RE.match(text)
            or text.lower().startswith("json ")
        ):
            return text
        separator = re.search(
            r"(?:→|(?<!-)->)\s*((?:-->|<--|json\s+|[A-Za-z0-9_-]+:\s).+)$",
            text,
            re.IGNORECASE,
        )
        if separator:
            candidate = separator.group(1).strip()
            if candidate:
                return candidate
        return text

    def _process_api_record(self, rec):
        message = self._api_message_text(rec.get("message", ""))
        is_api_line = (
            API_START_RE.match(message)
            or API_END_REQ_RE.match(message)
            or API_STATUS_RE.match(message)
            or API_FAILED_RE.match(message)
            or API_END_RESP_RE.match(message)
            or HTTP_HEADER_RE.match(message)
            or message.lower().startswith("json ")
            or rec.get("json")
        )
        if not self.profile.is_http_event(rec.get("event")):
            if self.profile.http_only_events:
                # Cada línea trae su evento: lo que no es HTTP no continúa la respuesta.
                return
            if not is_api_line:
                self._capture_active_response_text(rec)
                return

        idx = rec.get("idx")

        m = API_START_RE.match(message)
        if m:
            method, endpoint = m.groups()
            call = {
                "id": len(self.api_calls) + 1,
                "method": method,
                "endpoint": endpoint.strip(),
                "start_fecha": rec.get("fecha", ""),
                "start_idx": idx,
                "end_idx": idx,
                "request_headers": [],
                "response_headers": [],
                "request_json": None,
                "response_json": None,
                "response_text": "",
                "status": None,
                "status_reason": "",
                "duration": "",
                "failed": "",
                "complete": False,
                "request_complete": False,
                "response_started": False,
            }
            self.api_calls.append(call)
            self._pending_api_requests.append(call)
            return

        m = API_END_REQ_RE.match(message)
        if m:
            call = self._find_pending_request_for_end(m.group(1))
            if call:
                call["request_complete"] = True
                call["end_idx"] = idx
            return

        m = API_STATUS_RE.match(message)
        if m:
            status, status_text, duration = m.groups()
            endpoint, reason = self._split_status_endpoint(status_text.strip())
            call = self._find_pending_request_for_response(endpoint.strip())
            if call:
                call["status"] = int(status)
                call["status_reason"] = reason
                call["duration"] = duration
                call["response_started"] = True
                call["end_idx"] = idx
                self._active_api_response = call
            return

        m = API_FAILED_RE.match(message)
        if m:
            call = next((c for c in reversed(self._pending_api_requests)
                         if c is not self._active_api_response), None)
            if call and call in self._pending_api_requests:
                self._pending_api_requests.remove(call)
            if call:
                call["failed"] = m.group(1)
                call["complete"] = True
                call["end_idx"] = idx
                if self._active_api_response is call:
                    self._active_api_response = None
            return

        if API_END_RESP_RE.match(message):
            call = self._active_api_response
            if call:
                call["complete"] = True
                call["end_idx"] = idx
                if call in self._pending_api_requests:
                    self._pending_api_requests.remove(call)
                self._active_api_response = None
            return

        header = HTTP_HEADER_RE.match(message)
        if header:
            item = (header.group(1), header.group(2))
            request_call = next((c for c in reversed(self._pending_api_requests)
                                 if not c.get("request_complete")), None)
            if request_call:
                request_call["request_headers"].append(item)
                request_call["end_idx"] = idx
            elif self._active_api_response and self._active_api_response.get("response_started"):
                self._active_api_response["response_headers"].append(item)
                self._active_api_response["end_idx"] = idx
            return

        json_info = rec.get("json")
        if not json_info and ("{" in message or "[" in message):
            json_info = find_json_payload(message)
            if json_info:
                json_info["is_error"] = self._json_is_error(json_info["value"])
        if json_info:
            payload = {
                "text": json_info.get("text", ""),
                "value": json_info.get("value"),
                "idx": idx,
                "is_error": json_info.get("is_error", False),
            }
            request_call = next((c for c in reversed(self._pending_api_requests)
                                 if not c.get("request_json") and not c.get("request_complete")), None)
            if request_call:
                request_call["request_json"] = payload
                request_call["end_idx"] = idx
            elif self._active_api_response and self._active_api_response.get("response_started"):
                self._active_api_response["response_json"] = payload
                self._active_api_response["end_idx"] = idx
                self._track_session_from_api_call(self._active_api_response, rec)

    def _split_status_endpoint(self, status_text):
        parts = status_text.split()
        if not parts:
            return "", ""
        endpoint_idx = next((i for i, part in enumerate(parts) if "." in part), len(parts) - 1)
        endpoint = parts[endpoint_idx]
        reason = " ".join(parts[:endpoint_idx] + parts[endpoint_idx + 1:])
        return endpoint, reason

    def _capture_active_response_text(self, rec):
        call = self._active_api_response
        if not call or not call.get("response_started"):
            return
        text = rec.get("message") or rec.get("raw") or ""
        if not text:
            return
        call["response_text"] = (call.get("response_text", "") + text + "\n")[-20000:]
        call["end_idx"] = rec.get("idx", call.get("end_idx"))

    def _find_pending_request_for_end(self, method):
        for call in reversed(self._pending_api_requests):
            if call.get("method") == method and not call.get("request_complete"):
                return call
        return self._pending_api_requests[-1] if self._pending_api_requests else None

    def _find_pending_request_for_response(self, endpoint):
        for call in self._pending_api_requests:
            if call.get("endpoint") == endpoint:
                return call
        for call in self._pending_api_requests:
            if call.get("request_complete"):
                return call
        return self._pending_api_requests[0] if self._pending_api_requests else None

    def _parse_android_location(self, text):
        match = ANDROID_LOCATION_RE.search(text or "")
        if not match:
            return None
        attrs = {}
        flags = []
        for token in match.group("attrs").strip().split():
            if "=" not in token:
                flags.append(token)
                continue
            key, value = token.split("=", 1)
            attrs[key] = value
        try:
            lat = float(match.group("lat"))
            lon = float(match.group("lon"))
        except ValueError:
            return None
        return {
            "provider": match.group("provider"),
            "lat": lat,
            "lon": lon,
            "attrs": attrs,
            "flags": flags,
        }

    def _active_session_duration(self, start):
        return self._format_duration_seconds(self._active_session_seconds(start))

    def _active_session_seconds(self, start):
        now = datetime.datetime.now()
        seconds = self._duration_seconds(start, now)
        if seconds:
            return seconds
        fallback = self._last_log_fecha_after(start)
        if fallback:
            fallback_seconds = self._duration_seconds(start, fallback)
            if fallback_seconds is not None:
                return fallback_seconds
        return seconds or 0

    def _login_state_label(self, reason):
        text = (reason or "").strip()
        normalized = text.lower()
        labels = {
            "vuelta a login": "Vuelta a login",
            "logout confirmado por backend": "Logout confirmado por backend",
            "sesión no válida": "Sesión no válida",
            "sesión no valida": "Sesión no válida",
            "nuevo login": "Nuevo login",
            "login fallido": "Login fallido",
            "finalizado": "Finalizado",
            "conectado": "Conectado",
        }
        return labels.get(normalized, text[:1].upper() + text[1:] if text else "-")

    def _last_log_fecha_after(self, start):
        start_dt = self._parse_log_datetime(start)
        if not start_dt:
            return ""
        for rec in reversed(self.all_records):
            fecha = rec.get("fecha")
            if not fecha:
                continue
            fecha_dt = self._parse_log_datetime(fecha)
            if not fecha_dt:
                continue
            if fecha_dt >= start_dt:
                return fecha
        return ""

    def _explain_log_record(self, rec):
        event = rec.get("event", "") or ""
        message = rec.get("message", "") or rec.get("raw", "")
        clean_event = "" if event.strip().lower() == "null" else event.strip()
        combined = f"{event} {message}".lower()
        specific = self._specific_functional_explanation(clean_event, message, rec)
        if specific:
            return specific["summary"], specific["details"], self.profile.text("source_specific")
        trace_matches = self._find_trace_docs(clean_event or event, message)
        location = self._parse_android_location(message) or self._parse_android_location(rec.get("raw", ""))
        family = self._family_explanation_for(clean_event, message)

        event_hint = self.profile.event_hints.get(clean_event)
        details = []
        source = self.profile.text("source_default")

        if location:
            summary = "Lectura de ubicación Android del terminal."
            details.extend(self._android_location_details(location))
            source = "Basado en android.location.Location (https://developer.android.com/reference/android/location/Location)."
            if trace_matches:
                source += "\n" + self._format_trace_source(trace_matches)
        elif trace_matches:
            first = trace_matches[0]
            functional = self._functional_doc_for_trace(first, clean_event, message)
            summary = functional["summary"]
            source = self._format_trace_source(trace_matches)
            details.extend(functional["details"])
        elif family:
            summary = family["summary"]
            details.extend(family["details"])
            source = family["source"]
        else:
            first = None

        if event_hint and not trace_matches:
            if not location:
                summary = event_hint[0]
            details.append(event_hint[1])
        elif not trace_matches and not family:
            summary = self._generic_trace_summary(clean_event, message)
            details.extend(self._generic_trace_details(clean_event, message))

        for needle, explanation in self.profile.message_hints:
            if needle.lower() in combined:
                details.append(explanation)

        if "success" in combined:
            if not trace_matches:
                details.append("El resultado marcado por la app fue correcto.")
        if "error" in combined:
            if not trace_matches:
                details.append("La app lo marco como error o fallo funcional.")
        if "local" in combined:
            details.append("No parece una llamada de red directa; apunta a lectura/escritura en base de datos local.")
        if "remote" in combined or "call" in combined:
            details.append("Probablemente participa en una llamada a backend o sincronización remota.")
        for words, detail in self.profile.keyword_details:
            if any(word in combined for word in words):
                details.append(detail)

        if "android" in combined or "activity" in combined or "worker" in combined or "firebase" in combined or "logcat" in combined:
            details.append("Concepto contrastado con documentacion oficial Android/Firebase.")

        if not details:
            details.extend(self._generic_trace_details(clean_event, message))

        # Eliminar duplicados conservando orden.
        seen = set()
        unique = []
        for item in details:
            if item not in seen:
                unique.append(item)
                seen.add(item)
        return summary, unique, source

    def _functional_doc_for_trace(self, trace, event, message):
        documented_summary = (trace.get("summary") or "").strip()
        documented_details = trace.get("details") or []
        if documented_summary:
            details = list(documented_details) if isinstance(documented_details, list) else [str(documented_details)]
            detail = self._trace_result_detail((trace.get("level") or "").upper(), message)
            if detail:
                details.append(detail)
            return {"summary": documented_summary, "details": details}

        area = self._area_doc(event, message, trace)
        operation = self._operation_doc(event, message, trace)
        event_family = self._event_family_doc(event, message)
        level = (trace.get("level") or "").upper()

        if area and operation:
            area_title = area["summary"].rstrip(".").lower()
            summary = f"{operation['summary'].rstrip('.')} en {area_title}."
            details = [
                area["detail"],
                operation["detail"],
            ]
        elif operation:
            summary = operation["summary"]
            details = [operation["detail"]]
        elif area:
            summary = area["summary"]
            details = [area["detail"]]
        elif event_family:
            summary = event_family["summary"]
            details = event_family["details"]
        elif self._looks_like_screen_event(event, message):
            screen = event or message
            summary = f"Pantalla funcional: {screen}."
            details = [
                "La app registra entrada o presencia en esta pantalla para trazar navegación y contexto de usuario.",
                "Si aparece junto a errores o llamadas, sirve para saber en que punto del flujo operativo estaba el terminal.",
            ]
        else:
            summary = self._generic_trace_summary(event, message)
            details = self._generic_trace_details(event, message)

        detail = self._trace_result_detail(level, message)
        if detail:
            details.append(detail)
        entity = self._entity_detail(event, message, trace)
        if entity:
            details.append(entity)
        if "pending" in f"{event} {message} {trace.get('source_class', '')}".lower():
            details.append("Al ser una operación pendiente, revisa si hay llamadas HTTP asociadas y si la cola local queda vacía después de sincronizar.")
        return {"summary": summary, "details": details}

    def _area_doc(self, event, message, trace=None):
        text = self._trace_text(event, message, trace)
        for needles, summary, detail in self.profile.area_docs:
            if any(needle in text for needle in needles):
                return {"summary": summary, "detail": detail}
        return None

    def _operation_doc(self, event, message, trace=None):
        text = self._trace_text(event, message, trace)
        for needles, summary, detail in self.profile.operation_docs:
            if any(needle in text for needle in needles):
                return {"summary": summary, "detail": detail}
        return None

    def _trace_text(self, event, message, trace=None):
        parts = [event or "", message or ""]
        if trace:
            parts.extend([
                trace.get("event", ""),
                trace.get("message", ""),
                trace.get("source_class", ""),
                trace.get("source_method", ""),
            ])
        return " ".join(parts).lower()

    def _trace_result_detail(self, level, message):
        text = (message or "").lower()
        if level == "SUCCESS" or "success" in text:
            return "La operación ha terminado sin error técnico en este punto; revisa las trazas posteriores para ver si actualiza estado local, sincroniza backend o limpia pendientes."
        if level == "ERROR" or "error" in text or "failed" in text:
            return "La traza indica un fallo técnico en esta fase. Funcionalmente conviene revisar si deja datos pendientes, bloquea la pantalla o lanza una llamada de reintento."
        if re.search(r"\b(start|init)\b", text):
            return "Marca el inicio de una operación; normalmente debería aparecer después una traza de éxito, error o finalización."
        if re.search(r"\b(end|finish)\b", text):
            return "Marca el final de una operación iniciada antes en el mismo flujo."
        return None

    def _entity_detail(self, event, message, trace=None):
        text = self._trace_text(event, message, trace)
        entities = []
        for words, label in self.profile.entities:
            if any(word in text for word in words):
                entities.append(label)
        if not entities:
            return None
        return "Entidades funcionales afectadas: " + ", ".join(dict.fromkeys(entities)) + "."

    def _android_location_details(self, location):
        attrs = location.get("attrs", {})
        details = [
            f"Proveedor: {location['provider']}. En Android puede ser gps, network, passive o fused; fused combina varias fuentes para estimar una posición.",
            f"Coordenadas: latitud {location['lat']}, longitud {location['lon']}. Se pueden abrir directamente en Google Maps desde el menu contextual.",
        ]
        if "hAcc" in attrs:
            details.append(f"hAcc: precisión horizontal estimada en metros. Aquí es {attrs['hAcc']} m; la ubicación real debería caer aproximadamente dentro de ese radio.")
        if "vAcc" in attrs:
            details.append(f"vAcc: precisión vertical/altitud estimada en metros. Aquí es {attrs['vAcc']} m.")
        if "alt" in attrs:
            details.append(f"alt: altitud reportada por Android en metros sobre el elipsoide WGS84. Aquí es {attrs['alt']} m.")
        if "et" in attrs:
            details.append(f"et: elapsed realtime del fix, es decir, tiempo monotono desde el arranque del dispositivo asociado a esa posición. Aquí aparece como {attrs['et']}.")
        if "vel" in attrs:
            details.append(f"vel: velocidad estimada del dispositivo en metros/segúndo. Aquí es {attrs['vel']}.")
        if "sAcc" in attrs:
            details.append(f"sAcc: precisión estimada de la velocidad en metros/segúndo. Aquí es {attrs['sAcc']}.")
        if "bear" in attrs:
            details.append(f"bear: rumbo/dirección del movimiento en grados. Aquí es {attrs['bear']}.")
        if "bAcc" in attrs:
            details.append(f"bAcc: precisión estimada del rumbo en grados. Aquí es {attrs['bAcc']}.")
        if "mock" in location.get("flags", []):
            details.append("mock: Android marca la posición como simulada o inyectada, no como lectura física normal del proveedor.")
        unknown = [k for k in attrs if k not in {"hAcc", "vAcc", "alt", "et", "vel", "sAcc", "bear", "bAcc"}]
        for key in unknown:
            details.append(f"{key}: campo adicional incluido por Android o por el proveedor de ubicación. Valor registrado: {attrs[key]}.")
        details.append("Funcionalmente sirve para diagnosticar donde estaba el terminal cuando la app registró la operativa o sincronización.")
        return details

    def _family_explanation_for(self, event, message):
        combined = f"{event} {message}".lower()
        page_doc = self._page_navigation_doc(event, message)
        if page_doc:
            return page_doc
        event_family = self._event_family_doc(event, message)
        if event_family:
            return event_family
        area = self._area_doc(event, message)
        operation = self._operation_doc(event, message)
        if area and operation:
            return {
                "summary": f"{operation['summary'].rstrip('.')} en {area['summary'].rstrip('.').lower()}.",
                "details": [area["detail"], operation["detail"]],
                "source": self.profile.text("source_area_operation"),
            }
        if operation:
            return {
                "summary": operation["summary"],
                "details": [operation["detail"]],
                "source": self.profile.text("source_operation"),
            }
        if area:
            return {
                "summary": area["summary"],
                "details": [area["detail"]],
                "source": self.profile.text("source_area"),
            }
        for family in self.profile.family_docs:
            if any(needle in combined for needle in family["needles"]):
                return family
        if self._looks_like_screen_event(event, message):
            screen = event or message
            return {
                "summary": f"Traza de navegación o estado de pantalla: {screen}.",
                "details": [
                    "Indica que la app está entrando, actualizando o registrando una pantalla funcional.",
                    "En Android estas transiciones suelen estar ligadas al ciclo de vida de Activity/Fragment y a ViewModels de pantalla.",
                ],
                "source": "Inferido por nombre de pantalla y documentacion Android de ciclo de vida.",
            }
        if self._looks_like_http_trace(event, message):
            return {
                "summary": "Traza de comunicación con backend o API externa.",
                "details": [
                    "Representa una request/response, estado HTTP, cabecera o payload.",
                    "Revisa el panel lateral de llamadas para ver endpoint, request y response agrupados.",
                ],
                "source": "Inferido por formato HTTP/logcat y parser de llamadas de la aplicación.",
            }
        return None

    def _page_navigation_doc(self, event, message):
        if not self.profile.page_event or event != self.profile.page_event:
            return None
        area = self._area_doc(message, "")
        if area:
            return {
                "summary": f"Navegacion a {area['summary'].rstrip('.').lower()}.",
                "details": [
                    area["detail"],
                    "La traza indica que la app acaba de mostrar esa pantalla o registrar la navegación hacia ella.",
                ],
                "source": self.profile.text("source_area"),
            }
        return {
            "summary": f"Navegacion a pantalla: {message}.",
            "details": [
                "La app registra que el usuario ha entrado o vuelto a esta pantalla.",
                "Sirve para ubicar en que parte del flujo estaba el terminal cuando aparecen llamadas, errores o cambios de estado posteriores.",
            ],
            "source": f"Inferido por evento {self.profile.page_event} de navegación.",
        }

    def _event_family_doc(self, event, message):
        combined = f"{event} {message}".lower()
        for name, summary, detail in self.profile.event_family_hints:
            if event == name or name.lower() in combined:
                return {
                    "summary": summary,
                    "details": [detail],
                    "source": self.profile.text("source_event_family"),
                }
        return None

    def _looks_like_screen_event(self, event, message):
        text = f"{event} {message}".lower()
        screen_words = (" view", "fragment", "screen", "page", "activity", "login", "flow")
        return any(word in text for word in screen_words)

    def _looks_like_http_trace(self, event, message):
        text = f"{event} {message}".lower()
        return (
            (self.profile.has_http_events and self.profile.is_http_event(event))
            or text.startswith("--> ")
            or text.startswith("<-- ")
            or "http" in text
            or "api" in text
            or "endpoint" in text
            or "response" in text
            or "request" in text
        )

    def _generic_trace_summary(self, event, message):
        text = f"{event} {message}".lower()
        label = event or "evento sin tag funcional"
        if any(word in text for word in ("get ", "load", "read", "consulta", "buscar")):
            return f"Lectura o consulta de datos: {label}."
        if any(word in text for word in ("set ", "save", "insert", "update", "write", "guardar")):
            return f"Actualización o guardado de datos: {label}."
        if any(word in text for word in ("delete", "remove", "clear", "clean", "borrar", "limpiar")):
            return f"Limpieza o borrado de datos: {label}."
        if any(word in text for word in ("sync", "call", "remote", "backend", "server")):
            return f"Sincronización o comunicación remota: {label}."
        if any(word in text for word in ("success", "error", "failed", "start", "end")):
            return f"Estado de una operación interna: {label}."
        return f"Traza técnica/funcional identificada como {label}."

    def _generic_trace_details(self, event, message):
        text = f"{event} {message}".lower()
        details = []
        if event:
            details.append(f"El tag/evento que emite la app es {event}.")
        else:
            details.append("La traza no trae tag funcional claro; se interpreta por el texto del mensaje.")
        if "start" in text:
            details.append("Marca el inicio de una operación.")
        if "end" in text:
            details.append("Marca el final de una operación.")
        if "success" in text:
            details.append("La operación terminó correctamente según la app.")
        if "error" in text or "failed" in text:
            details.append("La operación terminó con fallo o excepción según la app.")
        if any(word in text for word in ("local", "database", "dao", "caché", "room")):
            details.append("Afecta a datos locales del terminal o caché.")
        if any(word in text for word in ("remote", "backend", "api", "http", "server", "call")):
            details.append("Afecta a comunicación con backend/API o sincronización remota.")
        for words, detail in self.profile.generic_keyword_details:
            if any(word in text for word in words):
                details.append(detail)
        if not details:
            details.append(self.profile.text("generic_no_description"))
        return details

    def _find_trace_docs(self, event, message):
        matches = []
        for doc in getattr(self, "trace_docs", []):
            if self._trace_doc_matches(doc, event, message):
                matches.append(doc)
        matches.sort(key=lambda d: (
            0 if d.get("event") == event else 1,
            0 if d.get("message") == message else 1,
            d.get("source_class", ""),
            d.get("line", 0),
        ))
        return matches[:6]

    def _trace_doc_matches(self, doc, event, message):
        doc_event = doc.get("event", "")
        doc_message = doc.get("message", "")
        if doc_event and doc_event != event:
            return False
        if not doc_event and event:
            # La traza documentada no fija evento: vale para cualquiera.
            pass
        return self._message_pattern_matches(doc_message, message)

    def _message_pattern_matches(self, pattern, message):
        if pattern == message:
            return True
        if "{...}" in pattern:
            regex = "^" + re.escape(pattern).replace("\\{\\.\\.\\.\\}", ".*") + "$"
            return re.match(regex, message) is not None
        return pattern and (pattern in message or message in pattern)

    def _format_trace_source(self, traces):
        if any(trace.get("source_class") or trace.get("source_file") for trace in traces):
            lines = [self.profile.text("trace_source_header_code")]
        else:
            lines = [self.profile.text("trace_source_header_doc")]
        for trace in traces:
            cls = trace.get("source_class", "")
            method = trace.get("source_method", "")
            line = trace.get("line", "")
            msg = trace.get("message", "")
            where = cls or trace.get("source_file", "") or trace.get("source", "")
            if method:
                where += f".{method}()"
            if line:
                where += f":{line}"
            if not where:
                where = "Documentación funcional del visor"
            lines.append(f"- {where} | {msg}")
        return "\n".join(lines)
