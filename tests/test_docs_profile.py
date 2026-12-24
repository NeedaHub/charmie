# -*- coding: utf-8 -*-
"""El perfil de docs/ejemplo, que la guía enseña como modelo, tiene que funcionar de verdad."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from charmie.engine.profile import load_profile
from charmie.facade import EngineFacade

EXAMPLE = os.path.join(ROOT, "docs", "ejemplo")


def main():
    profile = load_profile(EXAMPLE)
    facade = EngineFacade(profile)
    with open(os.path.join(EXAMPLE, "tienda.log"), encoding="utf-8") as f:
        text = f.read()
    records, calls, _meta, history, user = facade.parse_text(text)

    assert len(records) == len(text.splitlines())
    assert all(rec["fecha"] and rec["event"] for rec in records), "hay líneas que el perfil no entiende"
    levels = {rec["event"]: rec["level"] for rec in records if rec["event"] in ("CONEXION", "PEDIDO", "BASE_DATOS")}
    assert levels["CONEXION"] == "WARN" and levels["BASE_DATOS"] == "DEBUG", levels

    assert [call["status"] for call in calls] == [200, 200, 200, 201]
    assert [call["response_json"]["is_error"] for call in calls] == [False, False, True, False]

    assert len(history) == 1 and user == "", history
    assert history[0]["user"] == "ana" and history[0]["duration"] == "00:04:55", history

    sync = next(rec for rec in records if rec["event"] == "SINCRONIZACION")
    summary, _details = facade.explain(records, sync)
    assert summary.startswith("La app envía los pedidos"), summary
    print("docs profile ok")


if __name__ == "__main__":
    main()
