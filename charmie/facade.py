# -*- coding: utf-8 -*-
"""Fachada del motor de logs para la UI y los workers."""
from charmie.engine.barcodes import LINE_BLANKS, scan_explanation, split_lines
from charmie.engine.log_engine import LogEngine


class EngineFacade:
    def __init__(self, profile=None):
        self.engine = LogEngine(profile)

    def reset(self):
        self.engine.reset()

    def update_device_meta(self, rec):
        """Guarda como metadatos del dispositivo los campos de cabecera de la línea."""
        marker = self.engine.profile.meta_marker_field
        if marker and rec.get(marker):
            self.engine.device_meta.update({
                k: v for k, v in rec.items()
                if k not in ("event", "message", "level", "raw", "_scan")
            })

    def parse_text(self, text):
        self.reset()
        records = []
        for raw_line in split_lines(text):
            raw_line = raw_line.strip(LINE_BLANKS)
            if not raw_line:
                continue
            rec = self.parse_line_into(raw_line, records)
            self.update_device_meta(rec)
        self.engine.all_records = records
        return (
            records,
            list(self.engine.api_calls),
            dict(self.engine.device_meta),
            list(self.engine.login_history),
            self.engine.current_session_user,
        )

    def parse_line_into(self, raw_line, records):
        rec = self.engine._parse_line(raw_line)
        timestamp_field = self.engine.profile.timestamp_field
        if timestamp_field != "fecha":
            # La UI y el motor leen la marca de tiempo siempre de "fecha".
            rec["fecha"] = rec.get(timestamp_field, "")
        rec["idx"] = len(records)
        rec["_raw_lc"] = rec.get("raw", "").lower()
        self.engine._annotate_scan(rec)
        records.append(rec)
        self.engine.all_records = records
        self.engine._process_api_record(rec)
        self.engine._track_session_from_record(rec)
        return rec

    def explain(self, records, rec):
        self.engine.all_records = records
        summary, details, _source = self.engine._explain_log_record(rec)
        if rec.get("_scan"):
            scan_summary, scan_details = scan_explanation(rec["_scan"])
            return scan_summary or summary, scan_details + list(details)
        return summary, details

    def parse_android_location(self, text):
        return self.engine._parse_android_location(text)
