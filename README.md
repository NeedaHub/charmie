# Charmie

> Visor de logs y herramienta de diagnóstico para apps Android, con espejado de pantalla en tiempo real vía scrcpy.

[![CI](https://github.com/jgallegs/CoreWatch/actions/workflows/ci.yml/badge.svg)](https://github.com/jgallegs/CoreWatch/actions/workflows/ci.yml)
[![Release](https://github.com/jgallegs/CoreWatch/actions/workflows/release.yml/badge.svg)](https://github.com/jgallegs/CoreWatch/actions/workflows/release.yml)
[![Última versión](https://img.shields.io/github/v/release/jgallegs/CoreWatch?display_name=tag)](https://github.com/jgallegs/CoreWatch/releases/latest)

> **Nota:** sustituye `OWNER` por tu usuario u organización de GitHub en las URLs de arriba una vez creado el repositorio.

Charmie es una aplicación de escritorio para Windows (PySide6 / Qt) que abre y analiza los logs
de una app Android, reconstruye las sesiones de usuario, decodifica las llamadas a backend y permite
ver la pantalla del dispositivo en directo mediante [scrcpy](https://github.com/Genymobile/scrcpy).

## Características

- **Visor de logs** con resaltado por nivel y evento, búsqueda y filtros.
- **Reconstrucción de sesiones**: detecta logins, logouts inferidos y logins fallidos.
- **Inspección de llamadas a backend**: visor de JSON y generación de comandos `curl`.
- **Espejado del dispositivo** en tiempo real con scrcpy + adb.
- **Inspector de pantalla** Android y panel de especificaciones del dispositivo.
- **Generador de QR y código de barras** (Code128) a partir de texto plano, con copia y exportación a PNG.
- **Modo Logcat**: sin ningún perfil, interpreta `adb logcat` de cualquier app Android (niveles, etiquetas y llamadas OkHttp).
- **Marcadores, notas y filtro por nivel** en el log; **exportación de llamadas** a HAR y a colección de Postman.
- **Paquete de evidencia**: reúne líneas del log, llamadas relacionadas, contexto y capturas en un HTML o PDF.
- **Autorrelleno de formularios** y **macros de pasos**: guarda los campos de una pantalla o una secuencia de acciones y repítelas con un clic.
- **Resaltador de capturas**: marca con recuadros, flechas o trazos lo que quieras señalar antes de copiar la captura.
- **Grabación de pantalla** a MP4 con marcas de inicio y fin en el log.
- **Varios dispositivos** conectados a la vez y **acciones rápidas** sobre la app del perfil (abrir, forzar cierre, borrar datos…).
- **Temas** claro y oscuro.

## Instalación (usuarios)

1. Descarga el `.zip` portable de la [última release](https://github.com/jgallegs/CoreWatch/releases/latest).
2. Descomprímelo donde quieras.
3. Ejecuta `Charmie.exe`.

El portable ya incluye scrcpy y adb, así que no hace falta instalar nada más. Si en algún equipo
quieres reinstalar scrcpy aparte, puedes usar `Instalar_scrcpy.bat` (lo instala con winget).

## Uso

1. Conecta el dispositivo por USB con la depuración por USB activada.
2. Abre Charmie y carga el fichero de log (`Archivo → Abrir`).
3. Para ver la pantalla del dispositivo, usa el botón de espejado.

## Desarrollo

Requisitos: **Python 3.11+** en Windows.

```bash
# Crear entorno e instalar dependencias
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# Ejecutar la app
python log_viewer_qt.py
```

Punto de entrada: `log_viewer_qt.py`. El paquete `charmie/` contiene la lógica (parsing,
modelos, UI, integración con la plataforma y temas).

### Tests

Los tests son scripts que se ejecutan con Qt en modo *offscreen*:

```bash
set QT_QPA_PLATFORM=offscreen
python tests/test_session_logic.py
python tests/test_engine_profiles.py
python tests/test_forms.py
python tests/test_evidence.py
python tests/test_macros.py
python tests/test_export_calls.py
python tests/test_logcat_profile.py
python tests/test_profile_editing.py
python tests/test_app_actions.py
python tests/test_recording.py
python tests/test_presentable_profile.py
python tests/test_barcode_reads.py
python tests/smoke_app.py
```

## Compilar el portable manualmente

El build se hace con [PyInstaller](https://pyinstaller.org/) usando `Charmie.spec`:

```bash
pip install pyinstaller
pyinstaller Charmie.spec
```

El resultado queda en `dist/Charmie/`. En CI este paso se automatiza y se le añade scrcpy
(ver más abajo). En local también puedes usar `Crear_Charmie_EXE.bat`.

## Automatización (GitHub Actions)

El repositorio incluye dos workflows:

- **`ci.yml`** — en cada push y pull request a `main` instala las dependencias y ejecuta los
  tests en Windows.
- **`release.yml`** — al hacer push de una etiqueta `vX.Y.Z` compila el `.exe`, descarga scrcpy,
  arma el `.zip` portable (Charmie + scrcpy + adb) y publica una **GitHub Release** con ese
  artefacto adjunto.

### Publicar una nueva versión

```bash
git tag v1.0.0
git push origin v1.0.0
```

En unos minutos la release aparecerá en la pestaña *Releases* con el portable listo para descargar.

## Estructura del proyecto

```
log_viewer_qt.py        # Punto de entrada (UI principal)
charmie/              # Paquete principal
  engine/               # Motor de logs: no conoce ninguna app concreta
    log_engine.py       #   parseo, sesiones, llamadas HTTP y explicaciones
    profile.py          #   carga del perfil de app activo
    adb.py              #   acceso al dispositivo por adb
  facade.py             # Fachada del motor para la UI
  models.py             # Modelos de datos
  platform.py           # Integración Windows / localización de scrcpy
  themes.py             # Temas claro/oscuro
  ui/                   # Diálogos y widgets
assets/Charmie_Assets # Iconos y recursos
tests/                  # Tests
Charmie.spec          # Configuración de PyInstaller
profiles/               # Perfiles de app (uno por carpeta)
```

## Perfiles de app

La herramienta es genérica: todo lo que sabe de una app concreta está en un **perfil**, una
carpeta dentro de `profiles/` con estos ficheros:

| Fichero | Contenido |
| --- | --- |
| `profile.json` | Carpeta de logs en el dispositivo, formato de línea, reglas de sesión, detección de errores, glosario funcional, colores y textos. |
| `traces.json` | Opcional. Trazas documentadas (evento, mensaje, resumen y detalles). |
| módulo `.py` | Opcional. Explicadores con lógica propia, referenciados desde `profile.json` con `"plugin"`. |

El perfil activo se ve en la cabecera y se cambia en **Archivo → Perfil de app**: lista los
perfiles instalados, permite cargar otro desde una carpeta o trabajar sin perfil. La elección
se recuerda entre sesiones. La variable de entorno `CHARMIE_PROFILE` (ruta a la carpeta) tiene
prioridad sobre lo elegido en el menú. Sin ningún perfil la app arranca igualmente, pero no
interpreta las líneas de log.

El módulo opcional es código Python que se ejecuta dentro de la app: carga solo perfiles de
confianza.

Los perfiles se crean y ajustan desde la propia app (**Archivo → Perfil de app → Editar perfil
activo…**, o el menú «⋮» de cada perfil en la portada): el editor prueba la expresión regular
de línea contra líneas de muestra y enseña en vivo qué campos saca de cada una.

### Versión presentable de un perfil

Un perfil puede mezclar lo observable desde fuera de la app (formato de log, llamadas,
explicaciones funcionales) con referencias internas (clases, ficheros fuente, números de línea).
Para obtener una copia con solo lo primero, sin tocar el original:

```bash
python tools/make_presentable_profile.py profiles/<id> build/perfiles/<id>
```

La carpeta de salida incluye un `INFORME.md` con todo lo que se ha quitado y lo que conviene
revisar a mano.
