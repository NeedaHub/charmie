<div align="center">

<img src="assets/Charmie_Assets/app_icon/png/desktop/charmie_app_icon_256.png" width="150" alt="Logo de Charmie: un camaleón sobre un móvil">

# Charmie

**Visor de logs y diagnóstico para apps Android, con la pantalla del móvil en directo.**

[![Última versión](https://img.shields.io/github/v/release/NeedaHub/charmie?display_name=tag&label=versi%C3%B3n)](https://github.com/NeedaHub/charmie/releases/latest)
[![CI](https://github.com/NeedaHub/charmie/actions/workflows/ci.yml/badge.svg)](https://github.com/NeedaHub/charmie/actions/workflows/ci.yml)

### [⬇ Descargar para Windows](https://github.com/NeedaHub/charmie/releases/latest)

[Instalación](#instalación) · [Uso](#uso) · [Crear un perfil](#crear-un-perfil-de-app) · [Desarrollo](#desarrollo)

</div>

![Visor de Charmie con un log abierto y sus llamadas a backend](docs/capturas/visor.png)

Charmie abre los logs de una app Android, reconstruye las sesiones de usuario, agrupa las llamadas a
backend y enseña la pantalla del dispositivo con [scrcpy](https://github.com/Genymobile/scrcpy).
Lo que sabe de cada app está en un [perfil JSON](#crear-un-perfil-de-app); sin perfil, lee `adb logcat`.

## Capturas

| Portada | Detalle de una llamada |
| --- | --- |
| ![Portada con los perfiles y el dispositivo](docs/capturas/portada.png) | ![Respuesta JSON de una llamada con error](docs/capturas/llamada.png) |
| **Editor de perfiles** | **Tema claro** |
| ![Editor de perfiles con vista previa de las líneas](docs/capturas/editor-perfil.png) | ![Visor con el tema claro](docs/capturas/visor-claro.png) |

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

## Instalación

En la [última versión](https://github.com/NeedaHub/charmie/releases/latest) hay dos descargas para Windows de 64 bits:

| Fichero | Para qué |
| --- | --- |
| `Charmie_Setup_X.Y.Z.exe` | **Instalador.** No pide permisos de administrador. |
| `Charmie_Portable_X.Y.Z.zip` | Portable: se descomprime y se abre `Charmie.exe`. |

Las dos incluyen scrcpy y adb.

- **Aviso de Windows:** el instalador no está firmado, así que SmartScreen puede avisar al abrirlo.
  `SHA256SUMS.txt` permite comprobar la descarga con `Get-FileHash`.
- **Actualizar:** ejecuta el instalador nuevo encima. La versión instalada está en **Ayuda → Acerca de Charmie**.
- **Tus datos:** perfiles y registro están en `%LOCALAPPDATA%\Charmie`; actualizar o desinstalar no los borra.

## Uso

1. Conecta el móvil por USB con la depuración USB activada, o abre un log guardado con **Archivo → Abrir archivo…**.
2. Elige el perfil de tu app en la portada o en **Archivo → Perfil de app**.
3. Pulsa **Conectar en directo** para seguir el log, o **Abrir pantalla** para ver el móvil al lado.

## Crear un perfil de app

Un perfil es una carpeta con un `profile.json`. Lo más cómodo es **Nuevo perfil** en la portada: el
editor prueba la expresión regular con líneas reales y enseña qué saca de cada una. También se puede
escribir a mano y cargarlo con **Importar .json**.

Para una app cuyos logs son así:

```text
24/12 09:00:15.020 | I | ana | 1.4.0 | PANTALLA - Catálogo
24/12 09:00:15.110 | I | ana | 1.4.0 | RED - --> GET https://api.ejemplo.test/productos?pagina=1
```

basta con este `profile.json`:

```json
{
  "schema_version": 1,
  "id": "mi-tienda",
  "name": "Mi Tienda",
  "package": "com.ejemplo.mitienda",
  "log_source": {
    "remote_dir": "/sdcard/Android/data/com.ejemplo.mitienda/files/logs",
    "file_glob": "*.log",
    "today_file": "tienda-%Y-%m-%d.log"
  },
  "line_format": {
    "regex": "^(?P<fecha>\\d{2}/\\d{2} \\d{2}:\\d{2}:\\d{2}\\.\\d{3}) \\| (?P<nivel>[DIWE]) \\| (?P<usuario>\\S+) \\| (?P<version>\\S+) \\| (?P<event_message>.*)$",
    "fields": ["fecha", "nivel", "usuario", "version"]
  },
  "timestamp": {"field": "fecha", "formats": ["%d/%m %H:%M:%S.%f"], "length": 18},
  "level": {"field": "nivel", "map": {"D": "DEBUG", "I": "INFO", "W": "WARN", "E": "ERROR"}},
  "http": {"event": "RED"}
}
```

| Sección | Qué indica |
| --- | --- |
| `id`, `name`, `package` | Quién es la app. |
| `log_source` | En qué carpeta del móvil deja los logs y cómo se llaman. |
| `line_format` | La forma de cada línea. Cada grupo `(?P<campo>...)` es un campo; `event_message` lleva `EVENTO - mensaje`. |
| `timestamp`, `level` | Cómo leer la fecha y el nivel. |
| `http` | Qué evento lleva las llamadas a backend. |

**Tres detalles que suelen fallar:**

- En JSON la barra invertida va doble: `\d` se escribe `\\d`.
- El campo de la hora tiene que llamarse `fecha`, o no habrá histórico de sesiones.
- `fields` lista todos los grupos menos `event_message`.

A partir de ahí se pueden añadir sesiones, detección de errores, cabecera, colores y explicaciones:

- 📖 [Referencia de todas las claves](docs/perfiles.md)
- 🧪 [Ejemplo completo](docs/ejemplo/profile.json) y [su log](docs/ejemplo/tienda.log), para abrirlos y trastear

**Dónde se guardan:** los que crees en la app, en `%LOCALAPPDATA%\Charmie\profiles`. La variable de
entorno `CHARMIE_PROFILE` (ruta a la carpeta del perfil) manda sobre lo elegido en el menú.

### Versión presentable de un perfil

Un perfil puede mezclar lo observable desde fuera de la app (formato de log, llamadas,
explicaciones funcionales) con referencias internas (clases, ficheros fuente, números de línea).
Para obtener una copia con solo lo primero, sin tocar el original:

```bash
python tools/make_presentable_profile.py profiles/<id> build/perfiles/<id>
```

La carpeta de salida incluye un `INFORME.md` con todo lo que se ha quitado y lo que conviene
revisar a mano.

## Desarrollo

Requisitos: **Python 3.12** en Windows.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python log_viewer_qt.py
```

Los tests son scripts sueltos; la lista está en [`ci.yml`](.github/workflows/ci.yml):

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python tests/test_engine_profiles.py
python tests/smoke_app.py
```

Los que necesitan un perfil que no está en el repositorio avisan con `OMITIDO`.

Para rehacer las capturas de este README: `python tools/capturas.py`.

### Compilar

```powershell
pip install pyinstaller
pyinstaller --noconfirm Charmie.spec
```

El programa queda en `dist\Charmie`. El instalador y el portable los genera GitHub Actions, que les añade
scrcpy. Para probarlos sin publicar nada: **Actions → Release → Run workflow**.

### Publicar una versión

Los números son [X.Y.Z](https://semver.org/lang/es/): **X** si rompe perfiles o datos, **Y** si añade algo, **Z** si solo arregla.

1. Apunta los cambios en `CHANGELOG.md`, bajo «Sin publicar».
2. Cambia la versión:
   ```powershell
   python tools/version.py preparar 1.1.0
   ```
3. Haz commit, y después etiqueta y sube:
   ```powershell
   git tag v1.1.0
   git push origin main v1.1.0
   ```

GitHub compila, prueba el instalador y publica la release con las notas del CHANGELOG. Si la
etiqueta y el código no coinciden, no se publica.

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
installer/              # Instalador (Inno Setup)
tools/version.py        # Versionado
tools/capturas.py       # Capturas de este README
docs/                   # Guía de perfiles, ejemplo y capturas
profiles/               # Perfiles de app (uno por carpeta)
```
