# -*- coding: utf-8 -*-
"""Versionado de Charmie.

    python tools/version.py                   versión actual
    python tools/version.py preparar 1.2.0    cambia la versión y cierra la sección del CHANGELOG
    python tools/version.py comprobar v1.2.0  falla si la etiqueta no coincide con el código
    python tools/version.py notas 1.2.0       imprime las notas de esa versión
"""
import datetime
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
VERSION_FILE = ROOT / "charmie" / "__init__.py"
CHANGELOG = ROOT / "CHANGELOG.md"
UNRELEASED = "## [Sin publicar]"

VERSION_RE = re.compile(r'^__version__ = "([^"]*)"', re.M)
SEMVER_RE = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")


class VersionError(Exception):
    pass


def parse(version):
    match = SEMVER_RE.fullmatch(version)
    if not match:
        raise VersionError(f"«{version}» no es una versión X.Y.Z.")
    return tuple(int(part) for part in match.groups())


def read_version(text):
    match = VERSION_RE.search(text)
    if not match:
        raise VersionError("No encuentro __version__ en charmie/__init__.py.")
    return match.group(1)


def section(changelog, title):
    """Contenido de la sección ``## [title]``, o "" si no existe o está vacía."""
    match = re.search(
        rf"^## \[{re.escape(title)}\][^\n]*\n(.*?)(?=^## \[|^<!--|\Z)", changelog, re.M | re.S
    )
    return match.group(1).strip() if match else ""


def prepare(code, changelog, version, today):
    """(código, changelog) con la versión nueva y lo pendiente pasado a su sección."""
    current = read_version(code)
    if parse(version) <= parse(current):
        raise VersionError(f"La versión nueva ({version}) debe ser mayor que la actual ({current}).")
    if not section(changelog, "Sin publicar"):
        raise VersionError("No hay nada en «Sin publicar» del CHANGELOG: apunta antes los cambios.")
    code = VERSION_RE.sub(f'__version__ = "{version}"', code, count=1)
    changelog = changelog.replace(UNRELEASED, f"{UNRELEASED}\n\n## [{version}] - {today}", 1)
    return code, changelog


def check_tag(tag, code):
    version = read_version(code)
    parse(version)
    if tag != f"v{version}":
        raise VersionError(f"La etiqueta es {tag}, pero el código dice {version}: debería ser v{version}.")
    return version


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    code = VERSION_FILE.read_text(encoding="utf-8")
    changelog = CHANGELOG.read_text(encoding="utf-8")
    if not argv:
        print(read_version(code))
    elif len(argv) == 2 and argv[0] == "preparar":
        today = datetime.date.today().isoformat()
        code, changelog = prepare(code, changelog, argv[1], today)
        VERSION_FILE.write_text(code, encoding="utf-8")
        CHANGELOG.write_text(changelog, encoding="utf-8")
        print(f"Versión {argv[1]} preparada en charmie/__init__.py y CHANGELOG.md.")
    elif len(argv) == 2 and argv[0] == "comprobar":
        print(check_tag(argv[1], code))
    elif len(argv) == 2 and argv[0] == "notas":
        notes = section(changelog, argv[1])
        if not notes:
            raise VersionError(f"El CHANGELOG no tiene notas para la {argv[1]}.")
        print(notes)
    else:
        raise VersionError(__doc__.strip())


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except VersionError as exc:
        raise SystemExit(str(exc))
