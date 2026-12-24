# -*- coding: utf-8 -*-
"""La versión presentable de un perfil no lleva referencias internas y sigue funcionando."""
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (ROOT, os.path.join(ROOT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import make_presentable_profile as presentable
from charmie.engine.profile import discover_profiles, load_profile
from charmie.facade import EngineFacade

FORBIDDEN = re.compile(r"jadx|descompil|desempaquet|decompil|\bdel apk\b|\.java\b", re.I)


def strings(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, str):
        yield value


def check_profile(source_dir):
    with tempfile.TemporaryDirectory() as tmp:
        target = os.path.join(tmp, "perfil")
        presentable.build(source_dir, target)
        with open(os.path.join(target, "profile.json"), encoding="utf-8") as f:
            data = json.load(f)
        assert "texts" not in data
        for process in data.get("automatic_processes", []):
            assert "evidence" not in process
        traces_file = data.get("traces_file")
        traces = []
        if traces_file:
            with open(os.path.join(target, traces_file), encoding="utf-8") as f:
                traces = json.load(f)["traces"]
            with open(os.path.join(source_dir, traces_file), encoding="utf-8") as f:
                assert len(traces) == len(json.load(f)["traces"])
        for trace in traces:
            assert not set(trace) & set(presentable.TRACE_INTERNAL_FIELDS), trace
            assert "source" not in trace
        prose = [s for key, value in data.items() if key != "line_format" for s in strings(value)]
        prose += [s for trace in traces for key in ("summary", "details") for s in strings(trace.get(key, ""))]
        leaked = [s for s in prose if FORBIDDEN.search(s)]
        assert not leaked, leaked[:3]
        assert os.path.isfile(os.path.join(target, "INFORME.md"))

        # El perfil generado se carga y explica trazas sin citar el origen de los datos.
        profile = load_profile(target)
        facade = EngineFacade(profile)
        sample = [t for t in traces if t.get("event") and "{...}" not in t.get("message", "")][:60]
        text = "\n".join(f"{t['event']} - {t['message']}" for t in sample) or "linea de prueba"
        records, _calls, _meta, _history, _user = facade.parse_text(text)
        for rec in records:
            _summary, _details, source = facade.engine._explain_log_record(rec)
            assert not FORBIDDEN.search(source), source


def main():
    checked = 0
    for path in discover_profiles():
        if os.path.isfile(os.path.join(path, "profile.json")):
            check_profile(path)
            checked += 1
    print(f"presentable profile ok ({checked} perfiles)")


if __name__ == "__main__":
    main()
