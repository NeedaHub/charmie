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

Los pasos están en el [README](README.md#publicar-una-versión). En cada PR, apunta el cambio en
`CHANGELOG.md`, bajo «Sin publicar».
