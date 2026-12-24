# -*- coding: utf-8 -*-
"""Versionado: una sola fuente, y la etiqueta y el CHANGELOG tienen que cuadrar con ella."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)

import version as v
from charmie import __version__

CODE = '__version__ = "1.0.0"\n'
CHANGELOG = "# Changelog\n\n## [Sin publicar]\n\n### Añadido\n- Algo.\n\n## [1.0.0] - 2026-01-01\n- Vieja.\n"


def fails(fn, *args):
    try:
        fn(*args)
    except v.VersionError:
        return True
    return False


def main():
    assert v.read_version(v.VERSION_FILE.read_text(encoding="utf-8")) == __version__
    v.parse(__version__)

    code, changelog = v.prepare(CODE, CHANGELOG, "1.1.0", "2026-02-03")
    assert v.read_version(code) == "1.1.0"
    assert "## [1.1.0] - 2026-02-03" in changelog
    assert v.section(changelog, "Sin publicar") == ""
    assert v.section(changelog, "1.1.0") == "### Añadido\n- Algo."
    assert v.section(changelog, "1.0.0") == "- Vieja."

    assert fails(v.prepare, CODE, CHANGELOG, "1.0.0", "x"), "la misma versión no vale"
    assert fails(v.prepare, CODE, CHANGELOG, "0.9.0", "x"), "no se puede bajar"
    assert fails(v.prepare, CODE, CHANGELOG, "1.1", "x"), "tiene que ser X.Y.Z"
    assert fails(v.prepare, code, changelog, "1.2.0", "x"), "sin cambios apuntados no se publica"

    assert v.check_tag("v1.1.0", code) == "1.1.0"
    assert fails(v.check_tag, "v1.2.0", code) and fails(v.check_tag, "1.1.0", code)
    print("version ok")


if __name__ == "__main__":
    main()
