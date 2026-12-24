# Charmie — pack de assets para modo claro

Variante light del pack de Charmie, preparada para fondos blancos o paneles claros. Mantiene la estructura del pack anterior para que puedas sustituir rutas con pocos cambios, pero ajusta contraste, tonos y fondos de los iconos.

## Cambios principales

- Icono principal nuevo, transparente y sin fondo, con estilo de ribbon angular tipo editor/código — inspirado en la sensación de Visual Studio Code, pero con identidad propia de Charmie.
- Iconos funcionales existentes recoloreados para modo claro: azul/teal más oscuros, cálidos más legibles y detalles blancos sustituidos por tinta navy cuando podían perderse sobre blanco.
- Wordmark light para fondos claros y versión inverse para fondos oscuros.
- Nuevo set `mobile_spec_icons/` para la sección de información del móvil conectado.

## Estructura

- `app_icon/svg/charmie_app_icon.svg`: icono principal light, transparente, sin cuadrado de fondo.
- `app_icon/svg/charmie_app_icon_light_transparent_vscode_style.svg`: alias explícito del icono principal.
- `app_icon/svg/charmie_app_icon_monochrome_currentColor.svg`: versión monocroma con `currentColor`.
- `app_icon/png/desktop/charmie_app_icon_*.png`: PNG transparentes 16, 24, 32, 48, 64, 128, 256, 512 y 1024 px.
- `app_icon/charmie_app_icon.ico`: ICO Windows multi-resolución.
- `app_icon/png/android/*/ic_launcher.png`: mipmaps Android clásicos transparentes.
- `app_icon/adaptive/`: foreground transparente + background claro para Android adaptive icon.
- `wordmark/`: logo horizontal para modo claro e inverse.
- `function_icons/`: mismos iconos del pack anterior en color light + monocromo `currentColor`.
- `mobile_spec_icons/`: nuevos iconos de especificaciones móviles en color, monocromo y PNG.
- `preview/`: hojas de contacto para revisar el set rápidamente.
- `ui_tokens/charmie_light_palette.json`: paleta/tokens usados.

## Iconos funcionales incluidos

- `alert_stream` — alertas/eventos críticos.
- `android_inspector` — inspector Android.
- `backend_calls` — llamadas a backend/API.
- `dashboard_overview` — dashboard.
- `device_mirror` — pantalla móvil / scrcpy.
- `element_ids` — IDs de elementos Android.
- `incident_resolution` — resolución de incidencias.
- `login_history` — histórico de login.
- `logs_realtime` — logs en tiempo real.
- `screenshot_capture` — capturas de pantalla.
- `search_filter` — búsqueda y filtros.

## Iconos de especificaciones móviles incluidos

- `general_info` — General / información.
- `display_screen` — Pantalla.
- `cameras` — Cámaras.
- `performance_chip` — Rendimiento / chip.
- `connectivity` — Conectividad.
- `battery` — Batería.
- `adb_bridge` — ADB / puente Android.
- `os_android` — Sistema operativo Android.
- `thickness` — Grosor.
- `product_code` — Código producto / SKU.
- `device_models` — Modelos.
- `price` — Precio.
- `sar_radiation` — SAR / radiación.
- `release_date` — Fecha de lanzamiento.
- `storage` — Almacenamiento.
- `weight` — Peso.
- `colors_palette` — Colores.
- `ram_memory` — RAM / memoria.
- `chipset` — Chipset.
- `cpu_cores` — CPU / núcleos.
- `gpu_graphics` — GPU / gráficos.
- `resolution` — Resolución.
- `refresh_rate` — Tasa de refresco.
- `network_5g` — Red móvil / 5G.
- `wifi` — Wi-Fi.
- `bluetooth` — Bluetooth.
- `nfc` — NFC.
- `usb_port` — USB / puerto.
- `sim_card` — SIM.
- `gps_location` — GPS / ubicación.
- `sensors` — Sensores.
- `front_camera` — Cámara frontal.
- `rear_camera` — Cámara trasera.
- `aperture` — Apertura.
- `video_recording` — Vídeo.
- `charging` — Carga.
- `waterproof` — Resistencia agua.
- `dimensions` — Dimensiones.
- `screen_size` — Tamaño de pantalla.
- `brightness` — Brillo.
- `security_fingerprint` — Seguridad / huella.

## Paleta light

- Ink Navy: `#0F172A`
- Signal Blue: `#0EA5E9`
- Signal Teal: `#00C2A8`
- Resolve Green: `#10B981`
- Alert Amber: `#F59E0B`
- Danger: `#E11D48`
- Panel Tint: `#E8F7FF`

## Uso recomendado

Para botones o tabs en modo claro, usa los SVG monocromos con `currentColor` cuando quieras controlar estados desde CSS/WPF/Compose. Para tarjetas de specs como las de la captura, usa los SVG color de `mobile_spec_icons/svg/color/` o los PNG de 24/32 px.

El icono principal ya no trae fondo; si lo necesitas como launcher Android adaptativo, usa `adaptive/ic_launcher_foreground.svg` junto con `adaptive/ic_launcher_background.svg`.

## Actualización v1.2

- Reemplazado el icono principal por un diseño nuevo: ribbon angular de código/logs, transparente y sin fondo, con mejor lectura sobre fondos claros.
- Añadidos iconos específicos para cada tarjeta de specs que aparece en las capturas: General, Pantalla, Cámaras, Rendimiento, Conectividad, Batería y ADB.
- Nueva carpeta directa para esos iconos: `mobile_spec_icons/section_specific/`.
- Nuevo mapa de integración: `mobile_spec_icons/spec_icon_map.json`, con equivalencias de sección + título de tarjeta → nombre de asset.
- Los SVG de color están pensados para modo claro; los SVG monocromos usan `currentColor` para que puedas controlarlos desde CSS/WPF/Compose.

### Iconos exactos añadidos para las capturas

General: `general_thickness`, `general_product_code`, `general_models`, `general_price`, `general_sar_eu`.

Pantalla: `display_summary`, `display_type`, `display_size`, `display_resolution`, `display_other`.

Cámaras: `camera_summary`, `camera_main_modules`, `camera_main_features`, `camera_main_video`, `camera_selfie_modules`, `camera_selfie_features`, `camera_selfie_video`.

Rendimiento: `performance_hardware`, `performance_storage`, `performance_os`, `performance_chipset`, `performance_cpu`, `performance_gpu`, `performance_card_slot`, `performance_internal`.

Conectividad: `connectivity_technology`, `connectivity_bands_2g`, `connectivity_bands_3g`, `connectivity_bands_4g`, `connectivity_bands_5g`, `connectivity_speed`, `connectivity_wlan`, `connectivity_bluetooth`, `connectivity_positioning`, `connectivity_nfc`, `connectivity_radio`, `connectivity_usb`, `connectivity_loudspeaker`, `connectivity_audio_jack`, `connectivity_sensors`.

Batería: `battery_summary`, `battery_type`, `battery_charging`.

ADB: `adb_manufacturer`, `adb_model`, `adb_serial`, `adb_android_current`, `adb_product_code`, `adb_device`, `adb_product`, `adb_detected_soc`, `adb_detected_display`, `adb_density`, `adb_current_battery`, `adb_logs_available`, `adb_dimensions`, `adb_weight`, `adb_build`, `adb_sim`, `adb_other`.
