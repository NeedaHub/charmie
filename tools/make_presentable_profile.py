# -*- coding: utf-8 -*-
"""Genera la versión presentable de un perfil: solo lo observable.

Un perfil completo puede mezclar dos clases de conocimiento:

* lo **observable** desde fuera de la app: formato de log, carpeta, llamadas que
  aparecen en el log, reglas de sesión y explicaciones funcionales;
* **referencias internas**: clases, métodos, ficheros fuente y números de línea,
  y frases que citan cómo se obtuvo ese dato.

Este script deja el perfil original intacto y escribe en otra carpeta una copia
con solo la primera capa, más un informe de lo que ha quitado y de lo que un
humano debería revisar. No decide por nadie qué se puede enseñar: hace
reproducible la separación.

Uso:
    python tools/make_presentable_profile.py profiles/<id> build/perfiles/<id>
"""
import json
import os
import re
import shutil
import sys

# Campos de una traza que apuntan al código fuente y no al log.
TRACE_INTERNAL_FIELDS = ("source_class", "source_method", "source_file", "line", "examples_in_reference_log")
# Claves que solo documentan de dónde salió un dato.
PROVENANCE_KEYS = ("evidence", "generated_from", "reference_logs", "notes")
# Palabras que delatan que una frase habla del origen del dato, no de su significado.
# "APK" a secas es vocabulario normal de Android; delata origen cuando se cita como fuente ("del APK").
PROVENANCE_WORDS = re.compile(
    r"\b(jadx|descompil\w*|desempaquet\w*|decompil\w*|c[oó]digo fuente)\b|\b(?:del|el)\s+apk\b|\.java\b|\.kt\b",
    re.I,
)
# Identificador con forma de clase o miembro: PalabraPalabra, o algo.algo() / Algo.algo
IDENTIFIER = re.compile(r"\b[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+\w*(?:\.\w+)*(?:\(\.*\))?|\b\w+\.\w+\([^)]*\)")
# Términos públicos de Android y de la red que no son internos de ninguna app.
PUBLIC_TERMS = {
    "WorkManager", "OkHttp", "OkHttpClient", "Firebase", "FirebaseMessaging", "Logcat", "JavaScript", "WiFi",
    "ViewModel", "ViewModels", "RecyclerView", "SharedPreferences", "PlayStore", "GitHub", "YouTube", "MobileAPI",
    "PayPal", "WhatsApp", "QRCode", "DataMatrix", "GoogleMaps",
}
SENTENCE_SPLIT = re.compile(r"(?<=[.;:!?])\s+")


def observable_vocabulary(profile, traces):
    """Palabras que aparecen en el propio log (eventos y mensajes): eso es observable."""
    words = set()

    def feed(text):
        for token in re.findall(r"[A-Za-z_][\w.]*", text or ""):
            words.add(token)
            words.update(token.split("."))

    for trace in traces:
        feed(trace.get("event", ""))
        feed(trace.get("message", ""))
    explanations = profile.get("explanations", {})
    for name in explanations.get("event_hints", {}):
        feed(name)
    for item in explanations.get("event_family_hints", []):
        feed(item.get("name", ""))
    for process in profile.get("automatic_processes", []):
        for event in process.get("events", []):
            feed(event)
    for rule in explanations.get("specific_rules", []):
        for values in (rule.get("match") or {}).values():
            for value in values:
                feed(value)
    return words


class Cleaner:
    def __init__(self, vocabulary):
        self.vocabulary = vocabulary
        self.removed = []      # (ruta, texto quitado)
        self.review = []       # (ruta, texto que se conserva pero conviene mirar)

    def internal_identifiers(self, sentence):
        found = []
        for match in IDENTIFIER.finditer(sentence):
            token = match.group(0)
            head = token.split("(")[0]
            parts = [p for p in head.split(".") if p]
            if any(p in PUBLIC_TERMS for p in parts):
                continue
            if head in self.vocabulary or all(p in self.vocabulary for p in parts):
                continue
            found.append(token)
        return found

    def clean_text(self, text, path):
        """Quita las frases que hablan del origen del dato o citan identificadores internos."""
        if not isinstance(text, str) or not text.strip():
            return text
        kept = []
        for sentence in SENTENCE_SPLIT.split(text):
            if PROVENANCE_WORDS.search(sentence) or self.internal_identifiers(sentence):
                self.removed.append((path, sentence.strip()))
            else:
                kept.append(sentence)
        result = " ".join(kept).strip()
        # Una frase cortada por «;» o «:» puede quedar colgando.
        result = re.sub(r"[;:,]\s*$", ".", result)
        return result

    def clean(self, value, path=""):
        if isinstance(value, dict):
            cleaned = {}
            for key, item in value.items():
                if key in PROVENANCE_KEYS:
                    self.removed.append((f"{path}.{key}", json.dumps(item, ensure_ascii=False)[:200]))
                    continue
                if key in ("regex", "event_message_regex", "partial_event_regex", "payload_user_regex") or key.endswith("_regex"):
                    cleaned[key] = item
                    continue
                cleaned[key] = self.clean(item, f"{path}.{key}" if path else key)
            return cleaned
        if isinstance(value, list):
            cleaned = []
            for index, item in enumerate(value):
                result = self.clean(item, f"{path}[{index}]")
                if isinstance(item, str) and item.strip() and not result:
                    continue  # la frase entera era de origen: se va
                cleaned.append(result)
            return cleaned
        if isinstance(value, str):
            return self.clean_text(value, path)
        return value


def build(source_dir, target_dir):
    with open(os.path.join(source_dir, "profile.json"), encoding="utf-8") as f:
        profile = json.load(f)
    traces_file = profile.get("traces_file")
    traces_doc = {}
    if traces_file:
        with open(os.path.join(source_dir, traces_file), encoding="utf-8") as f:
            traces_doc = json.load(f)
    traces = traces_doc.get("traces", [])

    cleaner = Cleaner(observable_vocabulary(profile, traces))

    # Los textos propios del perfil sobre "de dónde sale" cada explicación se quitan:
    # el motor usa entonces sus textos neutros por defecto.
    texts = profile.pop("texts", None)
    if texts:
        for key, text in texts.items():
            cleaner.removed.append((f"texts.{key}", text))

    # Campos que no son prosa: se copian tal cual (son reglas de casado, no explicaciones).
    untouched = {key: profile[key] for key in ("line_format", "session", "json_errors", "barcode_reads", "http", "log_source",
                                                "timestamp", "header_fields", "inline_meta", "event_colors", "level")
                 if key in profile}
    cleaned = cleaner.clean({k: v for k, v in profile.items() if k not in untouched})
    result = {}
    for key in profile:
        result[key] = untouched[key] if key in untouched else cleaned.get(key)

    clean_traces = []
    stripped_refs = 0
    for index, trace in enumerate(traces):
        item = {}
        for key, value in trace.items():
            if key in TRACE_INTERNAL_FIELDS:
                if value not in ("", None, 0):
                    stripped_refs += 1 if key == "source_class" else 0
                continue
            if key == "source":
                continue  # de dónde salió la explicación: no es parte de la explicación
            if key in ("summary", "details"):
                item[key] = cleaner.clean(value, f"traces[{index}].{key}")
            else:
                item[key] = value
        clean_traces.append(item)

    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "profile.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write("\n")
    if traces_file:
        with open(os.path.join(target_dir, traces_file), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"schema_version": traces_doc.get("schema_version", 1), "count": len(clean_traces),
                       "traces": clean_traces}, f, ensure_ascii=False, indent=1)
            f.write("\n")
    plugin = profile.get("plugin")
    if plugin and os.path.isfile(os.path.join(source_dir, plugin)):
        shutil.copy2(os.path.join(source_dir, plugin), os.path.join(target_dir, plugin))

    # Lo que queda y aún puede merecer una mirada humana.
    def scan(value, path=""):
        if isinstance(value, dict):
            for key, item in value.items():
                scan(item, f"{path}.{key}" if path else key)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                scan(item, f"{path}[{index}]")
        elif isinstance(value, str) and (PROVENANCE_WORDS.search(value) or re.search(r"\bcom\.[a-z]+\.[a-z]+", value)):
            cleaner.review.append((path, value))

    scan(result)
    scan({"traces": clean_traces})

    report = os.path.join(target_dir, "INFORME.md")
    with open(report, "w", encoding="utf-8", newline="\n") as f:
        f.write("# Perfil presentable: informe de generación\n\n")
        f.write(f"- Origen: `{source_dir}`\n")
        f.write(f"- Trazas: {len(clean_traces)}; con referencia a clase del código quitada: {stripped_refs}\n")
        f.write(f"- Frases y claves quitadas: {len(cleaner.removed)}\n")
        f.write(f"- Textos que se conservan y conviene revisar a mano: {len(cleaner.review)}\n\n")
        f.write("## Conviene revisar a mano\n\n")
        for path, text in cleaner.review:
            f.write(f"- `{path}`: {text}\n")
        if not cleaner.review:
            f.write("Nada pendiente según las reglas automáticas.\n")
        f.write("\n## Quitado\n\n")
        for path, text in cleaner.removed:
            f.write(f"- `{path}`: {text}\n")
    return len(clean_traces), stripped_refs, len(cleaner.removed), len(cleaner.review), report


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    traces, refs, removed, review, report = build(argv[1], argv[2])
    print(f"trazas: {traces} | referencias a clases quitadas: {refs} | frases o claves quitadas: {removed} | a revisar: {review}")
    print(f"informe: {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
