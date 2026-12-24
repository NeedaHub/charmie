# -*- coding: utf-8 -*-
import re

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt

from charmie.formatting import (
    _compile_search_pattern,
    endpoint_display,
    search_matches_text,
)

# Hora dentro de una "fecha" tipo DD-MM-YYYY-HH:MM:SS:ms
_TIME_RE = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})")


class LogListModel(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.records = []
        self.indices = []
        self._index_map = {}   # {record_idx: row} para lookup O(1) en navegacion
        self.filter_text = ""
        self.time_lo = None    # segundos-del-día (int) o None = sin límite inferior
        self.time_hi = None    # segundos-del-día (int) o None = sin límite superior
        self.levels = None     # conjunto de niveles visibles o None = todos
        self.only_marked = False

    def has_filters(self):
        """True si algún filtro puede ocultar registros (el camino rápido no vale)."""
        return bool(
            self.filter_text or self.levels is not None or self.only_marked
            or self.time_lo is not None or self.time_hi is not None
        )

    def _rec_secs(self, rec):
        """Segundos del día de la marca de tiempo del registro (-1 si no se puede)."""
        s = rec.get("_secs", -2)
        if s == -2:
            m = _TIME_RE.search(rec.get("fecha", "") or "")
            s = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))) if m else -1
            rec["_secs"] = s
        return s

    def _rec_passes(self, rec):
        if self.only_marked and not rec.get("_mark"):
            return False
        if self.levels is not None and rec.get("level", "") not in self.levels:
            return False
        if self.filter_text:
            raw_lc = rec.get("_raw_lc")
            if raw_lc is None:
                raw_lc = rec.get("raw", "").lower()
                rec["_raw_lc"] = raw_lc
            if self.filter_text not in raw_lc:
                return False
        if self.time_lo is not None or self.time_hi is not None:
            s = self._rec_secs(rec)
            if s < 0:
                return False
            if self.time_lo is not None and s < self.time_lo:
                return False
            if self.time_hi is not None and s > self.time_hi:
                return False
        return True

    def _recompute(self):
        new_indices = [i for i, rec in enumerate(self.records) if self._rec_passes(rec)]
        if new_indices == self.indices:
            return
        self.beginResetModel()
        self.indices = new_indices
        self._rebuild_index_map()
        self.endResetModel()

    def set_time_window(self, lo, hi):
        """Limita las filas visibles a [lo, hi] segundos del día (None = sin límite)."""
        self.time_lo = lo
        self.time_hi = hi
        self._recompute()

    def set_level_filter(self, levels):
        """Limita las filas a los niveles dados (iterable de "ERROR", "WARN"…); None = todos."""
        self.levels = frozenset(levels) if levels is not None else None
        self._recompute()

    def set_only_marked(self, only):
        self.only_marked = bool(only)
        self._recompute()

    def refresh_filters(self):
        """Recalcula las filas visibles (p. ej. tras desmarcar con «solo marcadas» activo)."""
        self._recompute()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.indices)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        rec = self.records[self.indices[index.row()]]
        if role == Qt.UserRole:
            return rec
        if role == Qt.DisplayRole:
            return rec.get("raw", "")
        if role == Qt.ToolTipRole:
            # La nota se pinta al final de la línea si cabe; el tooltip la muestra siempre
            note = rec.get("_note")
            return f"Nota: {note}" if note else None
        return None

    def _rebuild_index_map(self):
        self._index_map = {rec_idx: row for row, rec_idx in enumerate(self.indices)}

    def set_records(self, records):
        self.beginResetModel()
        self.records = records
        self.filter_text = ""
        if self.has_filters():
            # Los filtros rápidos (nivel, marcadas, hora) siguen activos al cargar otro log
            self.indices = [i for i, rec in enumerate(records) if self._rec_passes(rec)]
        else:
            self.indices = list(range(len(records)))
        self._rebuild_index_map()
        self.endResetModel()

    def set_filter(self, text):
        self.filter_text = (text or "").lower()
        self._recompute()

    def append_filtered(self, start_record_idx, end_record_idx_exclusive):
        """Inserta registros nuevos de forma incremental con beginInsertRows.

        Con filtro activo solo inserta los que pasan el filtro.
        Evita el set_filter() completo que relanzaba un barrido de todos los registros.
        _index_map se actualiza de forma incremental (O(nuevos)) en lugar de
        reconstruirse entero (O(total)) como hacía _rebuild_index_map().
        """
        if start_record_idx >= end_record_idx_exclusive:
            return
        if not self.has_filters():
            row_start = len(self.indices)
            count = end_record_idx_exclusive - start_record_idx
            self.beginInsertRows(QModelIndex(), row_start, row_start + count - 1)
            self.indices.extend(range(start_record_idx, end_record_idx_exclusive))
            # Actualización incremental: solo las entradas nuevas, O(count) no O(total)
            for offset, rec_idx in enumerate(range(start_record_idx, end_record_idx_exclusive)):
                self._index_map[rec_idx] = row_start + offset
            self.endInsertRows()
            return
        passing = []
        for i in range(start_record_idx, end_record_idx_exclusive):
            if self._rec_passes(self.records[i]):
                passing.append(i)
        if not passing:
            return
        row_start = len(self.indices)
        self.beginInsertRows(QModelIndex(), row_start, row_start + len(passing) - 1)
        self.indices.extend(passing)
        # Actualización incremental del mapa: O(passing) no O(total)
        for offset, rec_idx in enumerate(passing):
            self._index_map[rec_idx] = row_start + offset
        self.endInsertRows()

    def record_at(self, row):
        if 0 <= row < len(self.indices):
            return self.records[self.indices[row]]
        return None


class ApiListModel(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.calls = []
        self.indices = []
        self.filter_text = ""
        # Opciones de filtro actuales (para append_calls incremental)
        self._filter_match_case = False
        self._filter_whole_word = False
        self._filter_regex = False

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.indices)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        call = self.calls[self.indices[index.row()]]
        if role == Qt.UserRole:
            return call
        if role == Qt.DisplayRole:
            # Cachear endpoint_display en el dict de la call
            disp = call.get("_display")
            if disp is None:
                disp = endpoint_display(call.get("endpoint", ""))
                call["_display"] = disp
            return disp
        return None

    def set_calls(self, calls):
        self.beginResetModel()
        self.calls = calls
        self.indices = list(range(len(calls)))
        self.filter_text = ""
        self._filter_match_case = False
        self._filter_whole_word = False
        self._filter_regex = False
        self.endResetModel()

    @staticmethod
    def _build_call_haystack(call):
        """Construye y cachea el haystack de busqueda de una call."""
        haystack_raw = call.get("_search_raw")
        if haystack_raw is None:
            parts = [
                call.get("method", ""),
                call.get("endpoint", ""),
                str(call.get("status") or ""),
                call.get("status_reason", ""),
                call.get("duration", ""),
                str(call.get("failed", "")),
            ]
            for key in ("request_json", "response_json"):
                payload = call.get(key) or {}
                if payload.get("text"):
                    parts.append(payload["text"])
            if call.get("response_text"):
                parts.append(call["response_text"])
            haystack_raw = " ".join(parts)
            call["_search_raw"] = haystack_raw
            call["_search_lc"] = haystack_raw.lower()
        return haystack_raw

    def set_filter(self, text, match_case=False, whole_word=False, regex=False):
        query = text or ""
        self._filter_match_case = match_case
        self._filter_whole_word = whole_word
        self._filter_regex = regex

        if not query:
            self.beginResetModel()
            self.filter_text = query
            self.indices = list(range(len(self.calls)))
            self.endResetModel()
            return

        # Pre-compilar el patron una vez antes del bucle
        compiled = _compile_search_pattern(query, match_case, whole_word, regex)
        use_lc = compiled is not None and not match_case

        result = []
        for i, call in enumerate(self.calls):
            haystack_raw = self._build_call_haystack(call)
            if compiled is None:
                matched = False
            elif use_lc:
                matched = compiled.search(call.get("_search_lc", haystack_raw.lower())) is not None
            else:
                matched = compiled.search(haystack_raw) is not None
            if matched:
                result.append(i)

        self.beginResetModel()
        self.filter_text = query
        self.indices = result
        self.endResetModel()

    def append_calls(self, new_calls):
        """Anade nuevas calls incrementalmente sin resetear el modelo completo."""
        if not new_calls:
            return
        old_count = len(self.calls)
        self.calls.extend(new_calls)

        if not self.filter_text:
            row_start = len(self.indices)
            self.beginInsertRows(QModelIndex(), row_start, row_start + len(new_calls) - 1)
            self.indices.extend(range(old_count, old_count + len(new_calls)))
            self.endInsertRows()
            return

        compiled = _compile_search_pattern(
            self.filter_text,
            self._filter_match_case,
            self._filter_whole_word,
            self._filter_regex,
        )
        use_lc = compiled is not None and not self._filter_match_case

        passing = []
        for i, call in enumerate(new_calls, old_count):
            haystack_raw = self._build_call_haystack(call)
            if compiled is None:
                matched = False
            elif use_lc:
                matched = compiled.search(call.get("_search_lc", haystack_raw.lower())) is not None
            else:
                matched = compiled.search(haystack_raw) is not None
            if matched:
                passing.append(i)

        if passing:
            row_start = len(self.indices)
            self.beginInsertRows(QModelIndex(), row_start, row_start + len(passing) - 1)
            self.indices.extend(passing)
            self.endInsertRows()
