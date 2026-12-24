# Perfil de app: referencia de `profile.json`

Un perfil le dice a Charmie dónde están los logs de una app, qué forma tiene cada línea y qué
significa. Solo es obligatorio `id` o `name`; todo lo demás es opcional y se puede ir añadiendo.

- Ejemplo completo y probado: [`ejemplo/profile.json`](ejemplo/profile.json), con su log [`ejemplo/tienda.log`](ejemplo/tienda.log).
- Primeros pasos: [README](../README.md#crear-un-perfil-de-app).

En JSON la barra invertida se escribe doble: `\d` es `"\\d"`. Las expresiones regulares son las de
Python, con grupos `(?P<nombre>...)`.

## Identidad

| Clave | Qué es |
| --- | --- |
| `schema_version` | Versión del formato. Hoy, `1`. |
| `id` | Identificador corto, sin espacios. |
| `name` | Nombre que se ve en la app. |
| `package` | Paquete Android. Lo usan las acciones rápidas (abrir, forzar cierre, borrar datos…). |
| `description` | Texto libre. |

## `log_source`: dónde están los logs

| Clave | Qué es |
| --- | --- |
| `remote_dir` | Carpeta de logs en el móvil. |
| `file_glob` | Qué ficheros son logs. Por defecto, `*.log`. |
| `today_file` | Nombre del log del día, con formato de fecha: `app-%Y-%m-%d.log`. |

## `line_format`: cómo es cada línea

| Clave | Qué es |
| --- | --- |
| `regex` | Expresión de la línea. Cada grupo con nombre es un campo; `event_message` lleva el evento y el mensaje juntos. |
| `fields` | Lista de los grupos de `regex`, menos `event_message`. |
| `event_message_group` | Otro nombre para el grupo `event_message`. |
| `event_message_regex` | Cómo separar evento y mensaje, con los grupos `event` y `message`. Por defecto, `EVENTO - mensaje`. |
| `line_start_marker` | Texto con el que empieza cada línea; lo anterior se descarta. |
| `meta_marker_field` | Campo que, si viene relleno, actualiza los datos de la cabecera. |
| `partial_event_regex`, `partial_fields` | Para líneas cortadas: expresión con el grupo `event_message`, y una expresión por campo con el grupo `value`. |

> **Llama `fecha` al campo de la hora.** El histórico de sesiones y las horas de las llamadas se
> leen de ese campo. En la lista de llamadas solo caben 14 caracteres (`24/12 09:00:14`).

## `timestamp` y `level`

| Clave | Qué es |
| --- | --- |
| `timestamp.field` | Campo con la fecha. Por defecto, `fecha`. |
| `timestamp.formats` | Formatos que se prueban, en orden: `["%d/%m %H:%M:%S.%f"]`. |
| `timestamp.length` | Caracteres de la fecha que se leen. Por defecto, 19: súbelo si lleva milésimas. |
| `level.field` | Campo con el nivel. Sin él, el nivel se deduce del texto. |
| `level.map` | Traducción a `VERBOSE`, `DEBUG`, `INFO`, `WARN` o `ERROR`: `{"E": "ERROR"}`. |

## Lo que se ve

| Clave | Qué es |
| --- | --- |
| `header_fields` | Campos de la cabecera: `[{"key": "usuario", "label": "Usuario"}]`. |
| `inline_meta` | Campos que acompañan a cada línea con «Mostrar metadatos»: `[{"key": "version", "prefix": "v"}]`. |
| `event_colors` | Color por evento: `[{"contains_any": ["RED"], "color": "#B9A2E8"}]`. Manda la primera que encaje. |

## `http` y `json_errors`: llamadas a backend

Charmie reconoce el formato de OkHttp (`--> POST url`, cuerpo, `<-- 200 OK url (12ms)`).

| Clave | Qué es |
| --- | --- |
| `http.event` / `http.events` | Evento, o lista de eventos, que llevan llamadas. |
| `http.event_regex` | Lo mismo, con una expresión: `(?i)^okhttp`. |
| `http.only_events` | `true` para ignorar lo que parezca una llamada en cualquier otro evento. |
| `json_errors.success_keys` | Campo y valores que significan éxito: `{"resultado": [1]}`. Si viene, decide él solo. |
| `json_errors.code_keys` | Campos con código de error: distinto de 0 es error. |
| `json_errors.message_keys` | Campos que, si traen texto, indican error. |
| `json_errors.list_keys` | Listas que, si no están vacías, indican error. |

`code_keys` decide con el primer campo que aparezca; `message_keys` y `list_keys` solo se miran si no hay ninguno.

## `session`: quién estaba dentro y cuándo

| Clave | Qué es |
| --- | --- |
| `user_field` | Campo de la línea con el usuario. |
| `user_placeholders` | Valores que significan «nadie»: `["-"]`. |
| `login.endpoint_contains` | Texto que identifica la llamada de login, en minúsculas y con puntos en vez de barras: `/auth/login` es `auth.login`. |
| `login.request_user_key` | Campo de la petición con el usuario. |
| `login.result_key`, `login.result_user_key` | Objeto de la respuesta con el resultado, y su campo de usuario. |
| `login.error_code_key`, `login.result_error_code_key` | Código de error en la respuesta o dentro de `result_key`: 0 es login correcto. |
| `login.failure_detail_keys`, `login.failure_detail_result_keys` | De dónde sale el motivo de un login fallido. |
| `logout_signals.events` | Eventos que cierran la sesión: `[{"event": "PANTALLA", "messages": ["Login"]}]`. El mensaje debe ser idéntico. |
| `logout_signals.invalid_session_text` | Texto, en minúsculas, que indica sesión caducada. |
| `logout_confirm` | Respuesta que confirma la salida: `{"key": "logout", "equals": true}`. |

Si el usuario no viene en un campo, `user_inference` lo saca del contenido:

| Clave de `user_inference` | Qué es |
| --- | --- |
| `text_patterns` | Expresiones con el grupo `user`. |
| `composite_text_pattern` | `{"regex": "...", "format": "{a}_{b}"}`, con los grupos de la expresión. |
| `payload_user_key`, `payload_user_regex` | Campo del JSON con el usuario y, si hace falta, qué forma debe tener. |
| `payload_nested_keys` | Objetos del JSON en los que seguir buscando. |
| `payload_composite` | Usuario en dos campos: `{"first_keys": [], "second_keys": [], "format": "{0}_{1}"}`. |

## `explanations`: qué significa cada traza

| Clave | Forma de cada elemento |
| --- | --- |
| `page_event` | Nombre del evento que registra cambios de pantalla. |
| `specific_rules` | `{"match": {...}, "summary": "", "details": []}`. Van primero; basta con que se cumpla una condición de `match`. |
| `area_docs`, `operation_docs` | `{"needles": [], "summary": "", "detail": ""}` |
| `event_family_hints` | `{"name": "", "summary": "", "detail": ""}` |
| `family_docs` | `{"needles": [], "summary": "", "details": [], "source": ""}`, o `{"include": "android"}` para colocar ahí las de Android. |
| `event_hints` | Objeto `{"EVENTO": ["resumen", "detalle"]}` |
| `message_hints` | `{"needle": "", "detail": ""}` |
| `keyword_details`, `generic_keyword_details` | `{"contains_any": [], "detail": ""}` |
| `entities` | `{"words": [], "label": ""}` |

Condiciones de `match`: `event_in` (evento exacto), `text_contains_any` (en el mensaje),
`combined_contains_any` (en evento y mensaje) y `text_upper_contains_any` (en el mensaje, sin
distinguir mayúsculas; escríbelo en mayúsculas).

Fuera de `specific_rules`, escribe los textos de búsqueda en minúsculas.

## Otras secciones

| Clave | Qué es |
| --- | --- |
| `barcode_reads` | Lecturas de códigos: `code_regex` (grupo `code`), `mode_regex` (grupo `mode`) y `camera_modes`. |
| `automatic_processes` | Lo que sale en **Ayuda → Procesos automáticos**: `name`, `purpose`, `frequency`, `evidence`, `events`, `details`. |
| `texts` | Sustituye textos del motor (ver `DEFAULT_TEXTS` en `charmie/engine/profile.py`). |
| `traces_file` | Fichero con trazas documentadas: `{"traces": [{"event": "", "message": "", "summary": "", "details": []}]}`. `{...}` en `message` vale por cualquier texto. |
| `plugin` | Módulo `.py` del perfil. Una regla de `specific_rules` lo llama con `"handler": "funcion"`, que recibe `(engine, event, message, rec)` y devuelve `{"summary", "details"}` o `None`. |

> `plugin` es código que se ejecuta dentro de la app: carga solo perfiles de confianza.
