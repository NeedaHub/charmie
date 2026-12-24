# Changelog

Todos los cambios notables de este proyecto se documentan aquí.

El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/)
y el proyecto usa [versionado semántico](https://semver.org/lang/es/).

## [Sin publicar]

### Añadido
- Configuración del repositorio: README, guía de contribución, plantillas de issues/PR.
- Integración continua (CI) que ejecuta los tests en Windows.
- Workflow de release que compila el portable con PyInstaller, incluye scrcpy y publica
  una GitHub Release al etiquetar `vX.Y.Z`.
- Perfiles de app: el formato de log, las reglas de sesión y el glosario funcional de cada
  app se cargan desde una carpeta de `profiles/` en lugar de estar en el código.

- La app pasa a llamarse Charmie, con logo, portada y visor nuevos.
- Modo Logcat sin perfil y editor de perfiles con vista previa en vivo.
- Marcadores y notas en el log, filtro por nivel y exportación de llamadas a HAR y Postman.
- Paquete de evidencia en HTML y PDF.
- Autorrelleno de formularios (con contraseñas cifradas) y macros de pasos.
- Resaltador de capturas y grabación de pantalla con marcas en el log.
- Selector de dispositivo cuando hay varios conectados y acciones rápidas sobre la app del perfil.
- Herramienta para generar la versión presentable de un perfil.
- Aviso en el log cuando un código leído llega con un carácter invisible al final (GS), con explicación del fallo
  de ML Kit que lo causa, y opción en el generador de códigos de barras para provocarlo.
- Registro de errores en `%LOCALAPPDATA%\Charmie\charmie.log`.

### Cambiado
- El motor de logs pasa a `charmie/engine/` y deja de depender de una app concreta.
- `trace_docs.json` se mueve a `profiles/core/traces.json`.

### Eliminado
- `log_viewer.py`, la interfaz Tk antigua. Su lógica de parseo vive ahora en el motor.

<!--
## [1.0.0] - AAAA-MM-DD
### Añadido
- Primera versión pública.
-->
