# Cómo contribuir

Gracias por colaborar en Charmie. Esta guía resume el flujo de trabajo.

## Flujo de trabajo

1. Crea una rama desde `main`:
   ```bash
   git checkout -b feature/mi-cambio
   ```
2. Haz tus cambios y asegúrate de que los tests pasan en local (ver abajo).
3. Haz commit con mensajes claros y abre un Pull Request hacia `main`.
4. El workflow de CI ejecutará los tests automáticamente. No se hace merge hasta que estén en verde.

## Entorno de desarrollo

```bash
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Ejecutar los tests

```bash
set QT_QPA_PLATFORM=offscreen
python tests/test_session_logic.py
python tests/smoke_app.py
```

## Estilo de código

- Python con codificación UTF-8 (ver `.editorconfig`).
- Mantén los cambios enfocados: un PR por funcionalidad o arreglo.

## Publicar versiones

Solo los mantenedores publican releases, creando una etiqueta `vX.Y.Z`:

```bash
git tag v1.2.0
git push origin v1.2.0
```

El workflow `release.yml` se encarga de compilar y publicar el portable.
