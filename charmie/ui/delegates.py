# -*- coding: utf-8 -*-
import re
from collections import OrderedDict

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate

from charmie.engine.barcodes import visible_controls
from charmie.engine.profile import active_profile
from charmie.engine.textutil import MAX_INLINE_JSON_CHARS, MAX_INLINE_MESSAGE_CHARS
from charmie.formatting import api_time_label, endpoint_display, endpoint_params, status_text_and_color
from charmie.themes import active_theme, theme_qcolor

# ── Caché de colores ──────────────────────────────────────────────────────────
# theme_qcolor construye un QColor en cada llamada. Se cachean aquí para que
# paint() no haga lookups de string ni construya objetos en cada frame.
_COLOR_CACHE: dict[str, QColor] = {}


def _c(hex_code: str) -> QColor:
    """Devuelve (y cachea) el QColor correspondiente al hex/token dado."""
    col = _COLOR_CACHE.get(hex_code)
    if col is None:
        col = theme_qcolor(hex_code)
        _COLOR_CACHE[hex_code] = col
    return col


LOG_BACKGROUND = "#17191A"
LOG_ACCENT = "#54DDC1"
LOG_MARK = "#E6D48A"   # marcador de línea: distinto del acento de selección para que se vea encima
CALL_PANEL = "#1F2125"
CALL_CARD = "#1A1C20"
CALL_CARD_BORDER = "#2B2D31"

# Colores de método HTTP — dict constante, se inicializa la primera vez
_METHOD_COLORS: dict[str, QColor] | None = None


def reset_color_cache():
    """Olvida los colores ya resueltos. Hay que llamarla al cambiar de tema."""
    global _METHOD_COLORS
    _COLOR_CACHE.clear()
    _METHOD_COLORS = None


def _get_method_color(method: str) -> QColor:
    global _METHOD_COLORS
    if _METHOD_COLORS is None:
        _METHOD_COLORS = {
            "GET":    _c("#74B8F5"),
            "POST":   _c("#54DDC1"),
            "PATCH":  _c("#E6D48A"),
            "PUT":    _c("#F0A868"),
            "DELETE": _c("#F2706E"),
        }
    return _METHOD_COLORS.get(method, _c("#6B7280"))


# Aviso que se añade a la línea cuando un código leído termina en GS.
TRAILING_GS_NOTICE = "   ⚠ carácter invisible al final (GS)"


class LogItemDelegate(QStyledItemDelegate):
    # Fuentes y métricas compartidas como atributos de clase para no construirlas
    # en cada paint() / sizeHint().
    _font_9: QFont | None = None
    _font_8_bold: QFont | None = None
    _metrics_9: QFontMetrics | None = None

    # Tamaño máximo del LRU de sizes (evita el "thundering herd" del clear() masivo)
    _SIZE_CACHE_MAX = 4000

    @classmethod
    def _init_fonts(cls):
        if cls._font_9 is None:
            cls._font_9 = QFont(["Cascadia Mono", "Consolas"], 9)
            cls._font_8_bold = QFont(["Cascadia Mono", "Consolas"], 8, QFont.Bold)
            cls._metrics_9 = QFontMetrics(cls._font_9)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._init_fonts()
        self.word_wrap = True
        self.show_meta = False
        self.raw_json_view = False
        self.highlight_range = None  # (start_row, end_row) inclusive: bloque API resaltado
        self._size_cache: OrderedDict = OrderedDict()

    def clear_size_cache(self):
        self._size_cache.clear()

    def _meta_text(self, rec):
        meta_parts = [
            f"{prefix}={rec.get(key)}" for key, prefix in active_profile().inline_meta if rec.get(key)
        ]
        return "[" + " ".join(meta_parts) + "] " if meta_parts else ""

    def _event_color(self, event):
        color = _c(active_profile().event_color(event))
        # Un perfil puede traer colores claros pensados para fondo oscuro: en un tema
        # claro se oscurecen para que sigan leyéndose.
        if not active_theme().preserve_legacy_colors and color.lightness() > 150:
            return color.darker(210)
        return color

    def _prefix_width(self, rec, metrics):
        width = 8
        if rec.get("fecha"):
            width += metrics.horizontalAdvance(f"{rec.get('fecha')} ")
        if self.show_meta:
            meta = self._meta_text(rec)
            if meta:
                width += min(metrics.horizontalAdvance(meta), 210)
        if rec.get("event"):
            width += min(metrics.horizontalAdvance(rec.get("event", "")), 170)
            width += metrics.horizontalAdvance("  |  ")
        if rec.get("json"):
            width += metrics.horizontalAdvance("json! " if rec["json"].get("is_error") else "json ")
        return width

    def _json_preview(self, text):
        if self.raw_json_view:
            return text
        text = re.sub(r'([,\{\}\[\]])(?=\S)', r'\1 ', text)
        text = re.sub(r':(?=\S)', ': ', text)
        return text

    def _message_parts(self, rec):
        # Con evento reconocido, un mensaje vacío es vacío de verdad (en logcat, la línea
        # en blanco entre cabeceras y cuerpo de OkHttp); sin él, se enseña la línea entera.
        message = rec.get("message", "") if rec.get("event") else (rec.get("message", "") or rec.get("raw", ""))
        # Un carácter de control no se ve: se pinta su símbolo (la longitud no cambia).
        message = visible_controls(message)
        text, marker = self._inline_parts(message, rec.get("json"))
        if (rec.get("_scan") or {}).get("trailing_gs"):
            text += TRAILING_GS_NOTICE
        return text, marker

    def _inline_parts(self, message, json_info):
        if not json_info:
            if not self.raw_json_view:
                max_message = min(MAX_INLINE_MESSAGE_CHARS, 2600)
                if len(message) > max_message:
                    marker = (
                        f"contenido completo: {len(message)} chars"
                        if ("{" in message or "[" in message)
                        else f"mensaje completo: {len(message)} chars"
                    )
                    return message[:max_message].rstrip() + " ...", marker
            return message, ""
        start = json_info.get("start", 0)
        end = json_info.get("end", start)
        json_text = message[start:end]
        if self.raw_json_view:
            return message[:start] + self._json_preview(json_text) + message[end:], ""
        max_json = min(MAX_INLINE_JSON_CHARS, 1100)
        if len(json_text) <= max_json:
            return message[:start] + self._json_preview(json_text) + message[end:], ""
        return (
            message[:start]
            + self._json_preview(json_text[:max_json])
            + " ..."
            + message[end:],
            f"JSON completo: {len(json_text)} chars",
        )

    def _content_width(self, rec, metrics):
        message, marker = self._message_parts(rec)
        width = self._prefix_width(rec, metrics) + metrics.horizontalAdvance(message) + 28
        if marker:
            width = max(width, metrics.horizontalAdvance(marker) + 44)
        return max(width, 160)

    def sizeHint(self, option, index):
        rec = index.data(Qt.UserRole) or {}
        message, marker = self._message_parts(rec)
        base = 22
        if self.word_wrap:
            cache_key = (
                id(rec),
                max(option.rect.width(), 0),
                bool(self.show_meta),
                bool(self.raw_json_view),
                len(message),
                len(marker),
            )
            cached = self._size_cache.get(cache_key)
            if cached is not None:
                # Mover al final para mantener orden LRU
                self._size_cache.move_to_end(cache_key)
                return QSize(option.rect.width(), cached)
            # Usar QFontMetrics de clase (no construir en cada llamada)
            metrics = self._metrics_9
            remaining_width = option.rect.width() - self._prefix_width(rec, metrics) - 12
            message_line_offset = 18 if remaining_width < 220 else 0
            msg_width = max((option.rect.width() - 20) if message_line_offset else remaining_width, 120)
            text_rect = metrics.boundingRect(QRect(0, 0, msg_width, 1000000), Qt.TextWordWrap, message)
            marker_height = metrics.height() + 5 if marker else 0
            height = max(base, message_line_offset + text_rect.height() + marker_height + 8)
            # LRU: evicción gradual (un elemento a la vez) en lugar de clear() masivo
            if len(self._size_cache) >= self._SIZE_CACHE_MAX:
                self._size_cache.popitem(last=False)
            self._size_cache[cache_key] = height
            return QSize(option.rect.width(), height)
        return QSize(self._content_width(rec, self._metrics_9), base)

    def paint(self, painter, option, index):
        painter.save()
        rect = option.rect
        rec = index.data(Qt.UserRole) or {}
        painter.setClipRect(rect)

        painter.fillRect(rect, _c(LOG_BACKGROUND))
        # Resaltado del bloque de llamada API (petición→respuesta) al pasar el ratón.
        hr = self.highlight_range
        if hr is not None and hr[0] <= index.row() <= hr[1]:
            overlay = QColor(84, 221, 193, 30)  # acento translúcido
            painter.fillRect(rect, overlay)
            painter.fillRect(QRect(rect.left(), rect.top(), 3, rect.height()), _c(LOG_ACCENT))
        if option.state & QStyle.State_Selected:
            painter.fillRect(rect, _c("#1D2F2D"))
            painter.fillRect(QRect(rect.left(), rect.top(), 3, rect.height()), _c(LOG_ACCENT))
        if rec.get("_mark"):
            self._paint_mark(painter, rect)

        x = rect.left() + 8
        base_y = rect.top() + 15
        # Usar fuente cacheada de clase en lugar de construir QFont() aquí
        painter.setFont(self._font_9)
        metrics = painter.fontMetrics()

        fecha = rec.get("fecha", "")
        event = rec.get("event", "")
        message, marker = self._message_parts(rec)
        level = rec.get("level", "")
        json_info = rec.get("json")

        has_meta = any(rec.get(k) for k in active_profile().header_keys)
        if fecha:
            painter.setPen(_c("#6F7C88"))
            date_text = f"{fecha} "
            painter.drawText(x, base_y, date_text)
            x += metrics.horizontalAdvance(date_text)

        if self.show_meta and has_meta:
            meta_text = self._meta_text(rec)
            if meta_text:
                painter.setPen(_c("#8B949E"))
                meta_text = metrics.elidedText(meta_text, Qt.ElideRight, 210)
                painter.drawText(x, base_y, meta_text)
                x += metrics.horizontalAdvance(meta_text)

        if event:
            # La fuente ya está correcta (Consolas 9), no hay que volver a setearla
            painter.setPen(self._event_color(event))
            ev_text = metrics.elidedText(event, Qt.ElideRight, 170)
            painter.drawText(x, base_y, ev_text)
            x += metrics.horizontalAdvance(ev_text)
            painter.setPen(_c("#3A4047"))
            painter.drawText(x, base_y, "  |  ")
            x += metrics.horizontalAdvance("  |  ")

        if json_info:
            is_err = json_info.get("is_error", False)
            badge = "json! " if is_err else "json "
            badge_color = _c("#F2706E") if is_err else _c("#D0A96C")
            painter.setPen(badge_color)
            painter.drawText(x, base_y, badge)
            x += metrics.horizontalAdvance(badge)

        color = (
            _c("#F2706E") if json_info and json_info.get("is_error") else
            _c("#D0A96C") if json_info else
            _c("#F2706E") if level == "ERROR" else
            _c("#E3A56A") if level == "WARN" else
            _c(LOG_ACCENT) if level == "INFO" else
            _c("#8EC5F2") if level == "DEBUG" else
            _c("#D9DDE1")
        )
        painter.setPen(color)
        msg_width = max(rect.right() - x - 12, 40)
        # Fin del mensaje en la primera línea, si cabe entero en ella (None si no):
        # ahí se pinta la nota, sin cambiar la altura calculada en sizeHint.
        msg_end = None
        if self.word_wrap:
            text_x = x
            text_top = rect.top() + 3
            if msg_width < 220:
                text_x = rect.left() + 8
                text_top = rect.top() + 21
                msg_width = max(rect.width() - 20, 120)
            marker_height = metrics.height() + 5 if marker else 0
            text_rect = QRect(text_x, text_top, msg_width, rect.bottom() - text_top - marker_height - 3)
            painter.drawText(text_rect, Qt.TextWordWrap | Qt.AlignTop, message)
            if marker:
                marker_rect = QRect(text_x, rect.bottom() - metrics.height() - 4, msg_width, metrics.height() + 2)
                painter.setPen(_c("#C7A477"))
                painter.setFont(self._font_8_bold)
                painter.drawText(marker_rect, Qt.AlignRight | Qt.AlignVCenter, marker)
            elif text_top == rect.top() + 3 and "\n" not in message:
                advance = metrics.horizontalAdvance(message)
                if advance <= msg_width:
                    msg_end = text_x + advance
        else:
            painter.drawText(x, base_y, message)
            msg_end = x + metrics.horizontalAdvance(message)

        note = rec.get("_note")
        if note and msg_end is not None:
            self._paint_note(painter, rect, base_y, msg_end, note)

        painter.restore()

    def _paint_mark(self, painter, rect):
        """Marcador: barra de acento en el margen izquierdo con una pestaña arriba."""
        color = _c(LOG_MARK)
        painter.fillRect(QRect(rect.left(), rect.top(), 3, rect.height()), color)
        painter.fillRect(QRect(rect.left() + 3, rect.top() + 4, 3, 10), color)

    def _paint_note(self, painter, rect, base_y, msg_end, note):
        """Nota atenuada al final de la primera línea; si no cabe, queda solo el tooltip."""
        painter.setFont(self._font_9)
        metrics = painter.fontMetrics()
        left = msg_end + 18
        avail = rect.right() - 10 - left
        if avail < 60:
            return
        text = metrics.elidedText(f"✎ {note}", Qt.ElideRight, avail)
        painter.setPen(_c("#8B949E"))
        painter.drawText(rect.right() - 10 - metrics.horizontalAdvance(text), base_y, text)


class ApiDelegate(QStyledItemDelegate):
    # Fuentes cacheadas como atributos de clase
    _font_segoe_8: QFont | None = None
    _font_segoe_9_bold: QFont | None = None

    @classmethod
    def _init_fonts(cls):
        if cls._font_segoe_8 is None:
            cls._font_segoe_8 = QFont("Segoe UI Semibold", 8)
            cls._font_segoe_9_bold = QFont("Segoe UI", 9, QFont.Bold)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._init_fonts()

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), 90)

    def paint(self, painter, option, index):
        painter.save()
        rect = option.rect
        call = index.data(Qt.UserRole) or {}
        painter.fillRect(rect, _c(CALL_PANEL))
        painter.setRenderHint(QPainter.Antialiasing, True)
        # Cada llamada es una tarjeta, como las filas de perfiles de la portada.
        card = rect.adjusted(2, 4, -4, -4)
        selected = bool(option.state & QStyle.State_Selected)
        painter.setPen(QPen(_c(LOG_ACCENT) if selected else _c(CALL_CARD_BORDER), 1))
        painter.setBrush(_c("#1D2F2D") if selected else _c(CALL_CARD))
        painter.drawRoundedRect(card, 10, 10)

        pad = 14
        meta_y = rect.top() + 24
        row_y = rect.top() + 44
        method = (call.get("method") or "?").upper()

        # Valores pre-computados y cacheados en el dict de la call para no
        # repetir urlsplit/regex en cada repintado.
        endpoint = call.get("_display")
        if endpoint is None:
            endpoint = endpoint_display(call.get("endpoint", ""))
            call["_display"] = endpoint

        time_text = call.get("_time_label")
        if time_text is None:
            time_text = api_time_label(call.get("start_fecha", ""))
            call["_time_label"] = time_text

        params = call.get("_params")
        if params is None:
            params = endpoint_params(call.get("endpoint", ""))
            call["_params"] = params

        status, status_color = status_text_and_color(call)
        duration = call.get("duration") or ""
        status_line = status
        if duration:
            status_line += f"   {duration}"
        if params:
            status_line += f"   {len(params)} params"

        # El estado va a la derecha; la hora ocupa lo que quede y se recorta si no cabe.
        painter.setFont(self._font_segoe_9_bold)
        status_width = painter.fontMetrics().horizontalAdvance(status_line)
        painter.setPen(status_color)
        painter.drawText(QRect(rect.left(), meta_y - 10, rect.width() - pad - 4, 18),
                         Qt.AlignRight | Qt.AlignVCenter, status_line)

        painter.setFont(self._font_segoe_8)
        time_width = max(rect.width() - 2 * pad - 4 - status_width - 10, 0)
        painter.setPen(_c("#8B9197"))
        painter.drawText(QRect(rect.left() + pad, meta_y - 10, time_width, 18), Qt.AlignLeft | Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(time_text, Qt.ElideRight, time_width))

        # Método como etiqueta teñida (fondo translúcido y texto del mismo color).
        method_w = max(52, min(74, 30 + len(method) * 7))
        method_rect = QRect(rect.left() + pad, row_y, method_w, 26)
        method_color = _get_method_color(method)
        tint = QColor(method_color)
        tint.setAlpha(38)
        painter.setPen(Qt.NoPen)
        painter.setBrush(tint)
        painter.drawRoundedRect(method_rect, 7, 7)
        painter.setPen(method_color)
        painter.setFont(self._font_segoe_9_bold)
        painter.drawText(method_rect, Qt.AlignCenter, method)

        ep_rect = QRect(method_rect.right() + 10, row_y, rect.right() - method_rect.right() - pad - 14, 26)
        painter.setPen(_c("#E3E6E9"))
        ep_metrics = painter.fontMetrics()
        ep_text = ep_metrics.elidedText(endpoint, Qt.ElideRight, ep_rect.width())
        painter.drawText(ep_rect, Qt.AlignVCenter | Qt.AlignLeft, ep_text)
        painter.restore()

    def _draw_calendar(self, painter, x, y):
        painter.setPen(QPen(_c("#D6DAE2"), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRect(x, y + 3, 13, 12), 2, 2)
        painter.drawLine(x, y + 7, x + 13, y + 7)
        painter.drawLine(x + 4, y, x + 4, y + 5)
        painter.drawLine(x + 9, y, x + 9, y + 5)
