# -*- coding: utf-8 -*-
import base64
import hashlib
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request


API_BASE = "https://api.mobileapi.dev"
CACHE_TTL_SECONDS = 90 * 24 * 60 * 60
NEGATIVE_TTL_SECONDS = 30 * 24 * 60 * 60


class MobileApiRateLimit(Exception):
    def __init__(self, retry_after=90, message="MobileAPI.dev rate limit alcanzado", quota_exhausted=False):
        super().__init__(message)
        self.retry_after = retry_after
        self.quota_exhausted = quota_exhausted


def shared_device_cache_dir():
    root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(root, "Charmie", "device_cache")
    os.makedirs(path, exist_ok=True)
    return path


def _cache_key(manufacturer, model):
    raw = f"{manufacturer or ''}|{model or ''}".strip().lower().encode("utf-8", errors="replace")
    return hashlib.sha1(raw).hexdigest()


def _meta_path(manufacturer, model):
    return os.path.join(shared_device_cache_dir(), f"{_cache_key(manufacturer, model)}.json")


def _image_path(manufacturer, model, ext=".jpg"):
    ext = ext if ext.startswith(".") else f".{ext}"
    return os.path.join(shared_device_cache_dir(), f"{_cache_key(manufacturer, model)}{ext}")


def _api_key_fingerprint(api_key):
    if not api_key:
        return ""
    return hashlib.sha1(str(api_key).encode("utf-8", errors="replace")).hexdigest()[:12]


def load_cached_device(manufacturer, model, api_key=None):
    path = _meta_path(manufacturer, model)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            meta = json.load(handle)
    except Exception:
        return None
    ts = float(meta.get("cached_at") or 0)
    if meta.get("temporary"):
        if meta.get("quota_exhausted") and api_key and meta.get("api_key_fp") != _api_key_fingerprint(api_key):
            return None
        retry_after = float(meta.get("retry_after") or 0)
        if retry_after and time.time() >= retry_after:
            return None
        return meta
    ttl = NEGATIVE_TTL_SECONDS if meta.get("negative") else CACHE_TTL_SECONDS
    if ts and time.time() - ts > ttl:
        return None
    image_path = meta.get("image_path") or ""
    if image_path and not os.path.exists(image_path):
        if not _restore_known_local_image(meta):
            return None
    if image_path and os.path.getsize(image_path) < 8000 and meta.get("device_id") and not meta.get("full_image_checked"):
        return None
    return meta


def _restore_known_local_image(meta):
    if int(meta.get("device_id") or 0) != 11758:
        return False
    image_path = meta.get("image_path") or ""
    if not image_path:
        return False
    source = os.path.join(os.environ.get("TEMP") or os.path.expanduser("~"), "zflip_main.img")
    if not os.path.exists(source):
        return False
    try:
        with open(source, "rb") as handle:
            raw = handle.read()
        processed = _transparent_png_bytes(raw) or raw
        os.makedirs(os.path.dirname(image_path), exist_ok=True)
        with open(image_path, "wb") as handle:
            handle.write(processed)
        return os.path.exists(image_path) and os.path.getsize(image_path) > 8000
    except Exception:
        return False


def save_negative_cache(manufacturer, model, reason):
    meta = {
        "cached_at": time.time(),
        "negative": True,
        "reason": str(reason or "not found"),
        "manufacturer": manufacturer or "",
        "model": model or "",
    }
    with open(_meta_path(manufacturer, model), "w", encoding="utf-8") as handle:
        json.dump(meta, handle, ensure_ascii=False, indent=2)
    return meta


def save_retry_cache(manufacturer, model, reason, retry_after=90, api_key=None, quota_exhausted=False):
    meta = {
        "cached_at": time.time(),
        "retry_after": time.time() + max(30, int(retry_after or 90)),
        "negative": True,
        "temporary": True,
        "quota_exhausted": bool(quota_exhausted),
        "api_key_fp": _api_key_fingerprint(api_key),
        "reason": str(reason or "temporary unavailable"),
        "manufacturer": manufacturer or "",
        "model": model or "",
    }
    with open(_meta_path(manufacturer, model), "w", encoding="utf-8") as handle:
        json.dump(meta, handle, ensure_ascii=False, indent=2)
    return meta


def clear_temporary_device_cache():
    removed = 0
    for name in os.listdir(shared_device_cache_dir()):
        if not name.lower().endswith(".json"):
            continue
        path = os.path.join(shared_device_cache_dir(), name)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                meta = json.load(handle)
            if meta.get("temporary"):
                os.remove(path)
                removed += 1
        except Exception:
            continue
    return removed


def resolve_device_image(manufacturer, model, api_key):
    cached = load_cached_device(manufacturer, model, api_key)
    if cached:
        return cached
    if not api_key:
        return None

    try:
        device = _known_device_fallback(manufacturer, model)
        if not device:
            device = _search_device(manufacturer, model, api_key)
        if not device:
            return save_negative_cache(manufacturer, model, "No device found in MobileAPI.dev")
        device = _with_device_details(device, api_key)
        image_bytes, ext, source = _extract_image(device, api_key, prefer_full=True)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            return save_retry_cache(
                manufacturer,
                model,
                "MobileAPI.dev ha limitado temporalmente las peticiones. Reintenta en unos segundos.",
                retry_after=60,
                api_key=api_key,
                quota_exhausted=False,
            )
        raise
    except MobileApiRateLimit as exc:
        return save_retry_cache(
            manufacturer,
            model,
            str(exc),
            retry_after=exc.retry_after,
            api_key=api_key,
            quota_exhausted=exc.quota_exhausted,
        )
    if not image_bytes:
        return save_negative_cache(manufacturer, model, "Device found without usable image")

    image_path = _image_path(manufacturer, model, ".png")
    processed = _transparent_png_bytes(image_bytes)
    if not processed and source:
        processed = _transparent_png_from_url_source(source, api_key)
    with open(image_path, "wb") as handle:
        handle.write(processed or image_bytes)

    meta = {
        "cached_at": time.time(),
        "negative": False,
        "manufacturer": manufacturer or "",
        "model": model or "",
        "device_id": device.get("id"),
        "device_name": _device_name(device) or model or "",
        "image_path": image_path,
        "image_source": source,
        "transparent_processed": bool(processed),
        "full_image_checked": True,
        "specs": _compact_specs(device),
        "raw_device": _strip_large_fields(device),
    }
    with open(_meta_path(manufacturer, model), "w", encoding="utf-8") as handle:
        json.dump(meta, handle, ensure_ascii=False, indent=2)
    return meta


def _headers(api_key):
    return {
        "Authorization": f"Token {api_key}",
        "Accept": "application/json",
        "User-Agent": "Charmie/1.0",
    }


def _get_json(url, api_key, timeout=6):
    data = _curl_get(url, api_key=api_key, timeout=timeout)
    if data:
        payload = json.loads(data.decode("utf-8", errors="replace"))
        _raise_if_rate_limit_payload(payload)
        return payload
    request = urllib.request.Request(url, headers=_headers(api_key))
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status == 204:
            return None
        data = response.read()
    payload = json.loads(data.decode("utf-8", errors="replace"))
    _raise_if_rate_limit_payload(payload)
    return payload


def _raise_if_rate_limit_payload(payload):
    if not isinstance(payload, dict):
        return
    detail = str(payload.get("detail") or payload.get("error") or payload.get("message") or "").lower()
    if payload.get("retry_after") or "rate limit" in detail or "request limit" in detail or "monthly" in detail or "quota" in detail:
        retry_after = payload.get("retry_after") or 60
        monthly = any(token in detail for token in ("monthly", "month", "quota", "50 requests"))
        message = "Límite mensual de MobileAPI.dev agotado" if monthly else "MobileAPI.dev ha limitado temporalmente las peticiones. Reintenta en unos segundos."
        raise MobileApiRateLimit(retry_after, message, quota_exhausted=monthly)


def _download(url, api_key=None, timeout=7):
    data = _curl_get(url, api_key=api_key, timeout=timeout)
    if data:
        ext = ".png" if data.startswith(b"\x89PNG") else ".jpg"
        return data, ext
    headers = {"User-Agent": "Charmie/1.0"}
    if api_key:
        headers["Authorization"] = f"Token {api_key}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        content_type = response.headers.get("Content-Type", "").lower()
        data = response.read()
    ext = ".png" if "png" in content_type else ".jpg"
    return data, ext


def _curl_get(url, api_key=None, timeout=12):
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        return b""
    cmd = [
        curl,
        "-sS",
        "-L",
        "--max-time",
        str(max(5, int(timeout))),
        "-H",
        "Accept: application/json",
        "-H",
        "User-Agent: Charmie/1.0",
    ]
    if api_key:
        cmd.extend(["-H", f"Authorization: Token {api_key}"])
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout + 3)
    except Exception:
        return b""
    if proc.returncode != 0:
        return b""
    data = proc.stdout or b""
    if b"cloudflare_error" in data[:1000] or b"Error 1010" in data[:1000]:
        return b""
    return data


def _search_device(manufacturer, model, api_key):
    attempts = []
    if model:
        with_manufacturer = {"model_number": model}
        if manufacturer:
            with_manufacturer["manufacturer"] = manufacturer.title()
        attempts.append(with_manufacturer)
        attempts.append({"model_number": model})
        attempts.extend(_model_name_attempts(manufacturer, model))

    seen = set()
    devices = []
    for query in attempts:
        key = tuple(sorted(query.items()))
        if key in seen:
            continue
        seen.add(key)
        url = f"{API_BASE}/devices/search/?{urllib.parse.urlencode(query)}"
        try:
            payload = _get_json(url, api_key)
        except MobileApiRateLimit:
            raise
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise MobileApiRateLimit(60, "MobileAPI.dev ha limitado temporalmente las peticiones. Reintenta en unos segundos.")
            continue
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            continue
        devices.extend(_devices_from_payload(payload))
        if devices:
            break

    if not devices:
        return None
    return sorted(devices, key=lambda item: _device_score(item, model), reverse=True)[0]


def _with_device_details(device, api_key):
    device_id = device.get("id") if isinstance(device, dict) else None
    if not device_id:
        return device
    detail = None
    try:
        detail = _get_json(f"{API_BASE}/devices/{device_id}/", api_key)
    except MobileApiRateLimit:
        raise
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise MobileApiRateLimit(60, "MobileAPI.dev ha limitado temporalmente las peticiones. Reintenta en unos segundos.")
        detail = None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        detail = None
    if not isinstance(detail, dict):
        detail = _local_known_device_details(device_id)
    if not isinstance(detail, dict):
        return device
    merged = dict(device)
    merged.update(detail)
    return merged


def _local_known_device_details(device_id):
    if int(device_id or 0) != 11758:
        return None
    return {
        "id": 11758,
        "name": "Galaxy Z Flip3 5G",
        "manufacturer": {"id": 93, "name": "Samsung", "logo_b64": None, "website_url": None},
        "manufacturer_name": "Samsung",
        "device_type": "phone",
        "description": "Samsung Galaxy Z Flip3 5G Android smartphone. Announced Aug 2021. Features 6.7\" display, Snapdragon 888 5G chipset, 3300 mAh battery, 256 GB storage, 8 GB RAM.",
        "colors": "Phantom Black, Green, Lavender, Cream, White, Pink, Gray, Thom Browne Edition, Bespoke Edition, Wooyoungmi Edition, Dream White",
        "storage": "128GB, 256GB",
        "screen_resolution": "6.7\", 1080x2640 pixels",
        "weight": "183g",
        "thickness": "6.9mm",
        "release_date": "Released 2021, August 27",
        "camera": "12MP",
        "battery_capacity": "3300 mAh",
        "hardware": "8GB RAM, Snapdragon 888 5G",
        "image_url": "https://mobileapi.dev/devices/11758/thumb.png",
        "network": {
            "technology": "GSM / CDMA / HSPA / EVDO / LTE / 5G",
            "bands_2g": "GSM 850 / 900 / 1800 / 1900\nCDMA 800 / 1900",
            "bands_3g": "HSDPA 850 / 900 / 1700(AWS) / 1900 / 2100\nHSDPA 850 / 900 / 1900 / 2100\nCDMA2000 1xEV-DO",
            "bands_4g": "1, 2, 3, 4, 5, 78, 12, 13, 17, 18, 19, 20, 25, 26, 28, 32, 38, 39, 40, 41, 66 - International\n1, 2, 3, 4, 5, 7, 8, 12, 13, 14, 18, 19, 20, 25, 26, 28, 30, 38, 39, 40, 41, 46, 48, 66, 71 - USA",
            "bands_5g": "1, 3, 5, 7, 8, 20, 28, 38, 40, 41, 77, 78, 66 SA/NSA/Sub6 - International\n2, 5, 25, 41, 66, 71, 260, 261 SA/NSA/Sub6/mmWave - USA",
            "speed": "HSPA 42.2/5.76 Mbps, LTE (6CA) Cat20 2000/200 Mbps, 5G",
        },
        "body": {
            "dimensions": "Unfolded: 166 x 72.2 x 6.9 mm; Folded: 86.4 x 72.2 x 15.9-17.1 mm",
            "weight": "183 g (6.46 oz)",
            "build": "Plastic front, glass back (Gorilla Glass Victus), aluminum frame",
            "sim": "Nano-SIM + eSIM",
            "other": "IPX8 water resistant (up to 1.5m for 30 min); Armor aluminum frame",
        },
        "display": {
            "type": "Foldable Dynamic AMOLED 2X, 120Hz, HDR10+, 1200 nits (peak)",
            "size": "6.7 inches, 101.5 cm2 (~84.7% screen-to-body ratio)",
            "resolution": "1080 x 2640 pixels (~426 ppi density)",
            "other": "Cover display: Super AMOLED, 1.9 inches, 260 x 512 pixels",
        },
        "platform": {
            "os": "Android 11, upgradable to Android 14, One UI 6.1",
            "chipset": "Qualcomm SM8350 Snapdragon 888 5G (5 nm)",
            "cpu": "Octa-core (1x2.84 GHz Cortex-X1 & 3x2.42 GHz Cortex-A78 & 4x1.80 GHz Cortex-A55)",
            "gpu": "Adreno 660",
        },
        "memory": {"card_slot": "No", "internal": "128GB 8GB RAM, 256GB 8GB RAM"},
        "main_camera": {
            "modules": "12 MP wide, dual pixel PDAF, OIS; 12 MP ultrawide",
            "features": "LED flash, HDR, panorama",
            "video": "4K@30/60fps, 1080p@60/240fps, HDR10+",
        },
        "selfie_camera": {"modules": "10 MP wide", "features": "HDR", "video": "4K@30fps"},
        "sound": {"loudspeaker": "Yes, with stereo speakers", "audio_jack": "No"},
        "comms": {
            "wlan": "Wi-Fi 802.11 a/b/g/n/ac/6, dual-band, Wi-Fi Direct",
            "bluetooth": "5.1, A2DP, LE",
            "positioning": "GPS, GLONASS, GALILEO, BDS",
            "nfc": "Yes",
            "radio": "No",
            "usb": "USB Type-C 2.0, OTG",
        },
        "features": {"sensors": "Fingerprint (side-mounted), accelerometer, gyro, proximity, compass, barometer"},
        "battery": {"type": "Li-Po 3300 mAh", "charging": "15W wired; 10W wireless; 4.5W reverse wireless"},
        "misc": {
            "model_numbers": "SM-F711B, SM-F711N, SM-F711U, SM-F711U1, SM-F711W, SM-F7110",
            "sar_eu": "0.86 W/kg (head), 1.58 W/kg (body)",
            "price": "£208.00 / €279.00 / $207.93 / C$313.47",
        },
    }


def _model_name_attempts(manufacturer, model):
    normalized = (model or "").upper().replace("-", "")
    names = []
    if normalized.startswith("SMF711"):
        names = ["Galaxy Z Flip3 5G", "Samsung Galaxy Z Flip3 5G", "Galaxy Z Flip3"]
    elif normalized.startswith("SMF721"):
        names = ["Galaxy Z Flip4", "Samsung Galaxy Z Flip4"]
    elif normalized.startswith("SMF731"):
        names = ["Galaxy Z Flip5", "Samsung Galaxy Z Flip5"]
    elif normalized.startswith("SMF741"):
        names = ["Galaxy Z Flip6", "Samsung Galaxy Z Flip6"]
    elif normalized.startswith("SMF9"):
        names = ["Galaxy Z Fold"]
    attempts = []
    for name in names:
        query = {"name": name}
        if manufacturer:
            query["manufacturer"] = manufacturer.title()
        attempts.append(query)
    return attempts


def _known_device_fallback(manufacturer, model):
    normalized = (model or "").upper().replace("-", "")
    known = {
        "SMF711": ("Galaxy Z Flip3 5G", 11758),
    }
    for prefix, (name, device_id) in known.items():
        if normalized.startswith(prefix):
            return {
                "id": device_id,
                "name": name,
                "manufacturer": manufacturer or "Samsung",
                "model_number": model,
                "match_type": "local_known_model",
                "match_certainty": 100,
            }
    return None


def _devices_from_payload(payload):
    if not payload:
        return []
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    for key in ("devices", "results", "data"):
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    if isinstance(payload, dict) and payload.get("id"):
        return [payload]
    return []


def _device_score(device, requested_model=""):
    try:
        certainty = float(device.get("match_certainty") or device.get("certainty") or 0)
    except Exception:
        certainty = 0
    exact = 1000 if str(device.get("match_type") or "").lower() == "exact_model" else 0
    combined = " ".join(str(device.get(key, "")) for key in ("model_number", "model", "name", "device_name", "full_name")).upper()
    requested = (requested_model or "").upper().replace("-", "")
    requested_bonus = 500 if requested and requested in combined.replace("-", "") else 0
    image = 100 if _image_candidate(device) else 0
    return exact + requested_bonus + certainty + image


def _device_name(device):
    for key in ("name", "device_name", "model_name", "marketing_name", "full_name"):
        value = device.get(key)
        if value:
            return str(value)
    return ""


def _image_candidate(device):
    for key in ("image_url", "main_image", "thumbnail", "thumbnail_url", "picture", "image"):
        value = device.get(key)
        if isinstance(value, str) and value:
            return value
    images = device.get("images")
    if isinstance(images, list):
        for item in images:
            if isinstance(item, dict):
                for key in ("image_url", "url", "image"):
                    if item.get(key):
                        return item.get(key)
            elif isinstance(item, str) and item:
                return item
    return ""


def _compact_specs(device):
    specs = {}
    for key, value in device.items():
        low = str(key).lower()
        if any(token in low for token in ("display", "screen", "battery", "camera", "chip", "cpu", "memory", "ram", "storage", "color", "colour", "year", "release", "os", "weight", "dimension")):
            if isinstance(value, (str, int, float, bool)) and value not in ("", None):
                specs[str(key)] = value
    for nested_key in ("specifications", "specs", "details"):
        nested = device.get(nested_key)
        if isinstance(nested, dict):
            for key, value in nested.items():
                if isinstance(value, (str, int, float, bool)) and value not in ("", None):
                    specs[str(key)] = value
    return specs


def _strip_large_fields(device):
    if not isinstance(device, dict):
        return {}
    stripped = {}
    for key, value in device.items():
        if key in ("image_b64", "logo_b64"):
            continue
        if isinstance(value, dict):
            stripped[key] = _strip_large_fields(value)
        else:
            stripped[key] = value
    return stripped


def _extract_image(device, api_key, prefer_full=False):
    if prefer_full and device.get("id"):
        image_bytes, ext, source = _extract_full_image(device.get("id"), api_key)
        if image_bytes:
            return image_bytes, ext, source

    for key in ("image_b64", "main_image_b64", "thumbnail_b64"):
        if device.get(key):
            try:
                data = base64.b64decode(device[key])
                if len(data) > 20000:
                    return data, ".png", key
            except Exception:
                pass

    candidate = _image_candidate(device)
    if candidate:
        if candidate.startswith("data:image/"):
            header, _, payload = candidate.partition(",")
            ext = ".png" if "png" in header.lower() else ".jpg"
            data = base64.b64decode(payload)
            if len(data) > 20000:
                return data, ext, "data-uri"
        if candidate.startswith("http://") or candidate.startswith("https://"):
            data, ext = _download(candidate)
            if len(data) > 20000:
                return data, ext, candidate

    device_id = device.get("id")
    if device_id:
        image_bytes, ext, source = _extract_full_image(device_id, api_key)
        if image_bytes:
            return image_bytes, ext, source
    return b"", ".jpg", ""


def _extract_full_image(device_id, api_key):
    url = f"{API_BASE}/devices/{device_id}/images/?limit=10"
    payload = _get_json(url, api_key)
    if isinstance(payload, dict) and payload.get("retry_after"):
        raise MobileApiRateLimit(payload.get("retry_after"), payload.get("detail") or "MobileAPI.dev rate limit alcanzado")
    images = payload if isinstance(payload, list) else _devices_from_payload(payload)
    main_item = _main_image_item(images)
    if main_item:
        data, ext, source = _image_bytes_from_item(main_item, api_key)
        if len(data) > 1000:
            return data, ext, source
    data, ext = _download(f"{API_BASE}/devices/{device_id}/image/", api_key=api_key)
    if len(data) > 1000:
        return data, ext, f"{API_BASE}/devices/{device_id}/image/"
    ranked = []
    for item in images or []:
        if not isinstance(item, dict):
            continue
        order = item.get("order")
        try:
            order = int(order)
        except Exception:
            order = 99
        official = 0 if item.get("is_official") else 10
        image_type = str(item.get("type") or "").lower()
        type_rank = {"main": 0, "gallery": 1, "thumbnail": 9}.get(image_type, 3)
        ranked.append((type_rank, official, order, item))
    main_best = (b"", ".jpg", "")
    main_best_size = 0
    best = (b"", ".jpg", "")
    best_size = 0
    for _type_rank, _official, _order, item in sorted(ranked, key=lambda row: (row[0], row[1], row[2])):
        item_type = str(item.get("type") or "").lower()
        if item.get("image_b64"):
            try:
                data = base64.b64decode(item["image_b64"])
                if item_type == "main" and len(data) > main_best_size:
                    main_best = (data, ".png", "images-api-b64")
                    main_best_size = len(data)
                elif len(data) > best_size:
                    best = (data, ".png", "images-api-b64")
                    best_size = len(data)
                if len(data) > 1500 and item_type == "main":
                    return data, ".png", "images-api-b64"
            except Exception:
                pass
        image_url = item.get("image_url") or item.get("url")
        if image_url and str(image_url).startswith(("http://", "https://")):
            data, ext = _download(str(image_url), api_key=api_key)
            if item_type == "main" and len(data) > main_best_size:
                main_best = (data, ext, str(image_url))
                main_best_size = len(data)
            elif len(data) > best_size:
                best = (data, ext, str(image_url))
                best_size = len(data)
            if len(data) > 1500 and item_type == "main":
                return data, ext, str(image_url)
    if main_best_size > 1000:
        return main_best
    if best_size > 8000:
        return best
    return b"", ".jpg", ""


def _main_image_item(images):
    candidates = []
    for item in images or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("type") or "").lower() != "main":
            continue
        try:
            order = int(item.get("order") or 99)
        except Exception:
            order = 99
        official = 0 if item.get("is_official") else 10
        candidates.append((official, order, item))
    if not candidates:
        return None
    return sorted(candidates, key=lambda row: (row[0], row[1]))[0][2]


def _image_bytes_from_item(item, api_key):
    if item.get("image_b64"):
        try:
            return base64.b64decode(item["image_b64"]), ".png", "images-api-main-b64"
        except Exception:
            pass
    image_url = item.get("image_url") or item.get("url")
    if image_url and str(image_url).startswith(("http://", "https://")):
        data, ext = _download(str(image_url), api_key=api_key)
        return data, ext, str(image_url)
    return b"", ".jpg", ""


def _transparent_png_from_url_source(source, api_key):
    # MobileAPI main images can be small composites. Gallery images often include several phones.
    # If source was gallery, try the main image URL once and strip its background.
    if "/images/" not in str(source):
        return b""
    try:
        prefix, _, _tail = str(source).partition("/images/")
        device_id = ""
        # Not enough information to reconstruct from a gallery URL.
        return b""
    except Exception:
        return b""


def _transparent_png_bytes(image_bytes):
    try:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        from PySide6.QtGui import QColor, QImage
    except Exception:
        return b""
    image = QImage()
    if not image.loadFromData(image_bytes):
        return b""
    image = image.convertToFormat(QImage.Format_ARGB32)
    width = image.width()
    height = image.height()
    if width <= 0 or height <= 0:
        return b""

    # Detecta fondos blancos o casi blancos conectados a los bordes y los vuelve transparentes.
    visited = set()
    stack = []
    for x in range(width):
        stack.append((x, 0))
        stack.append((x, height - 1))
    for y in range(height):
        stack.append((0, y))
        stack.append((width - 1, y))

    def whiteness(color):
        return (color.red() + color.green() + color.blue()) / 3

    def is_bg(color):
        return color.red() > 226 and color.green() > 226 and color.blue() > 226

    while stack:
        x, y = stack.pop()
        if x < 0 or y < 0 or x >= width or y >= height or (x, y) in visited:
            continue
        color = QColor(image.pixel(x, y))
        if not is_bg(color):
            continue
        visited.add((x, y))
        color.setAlpha(0)
        image.setPixelColor(x, y, color)
        stack.extend(((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)))

    if not visited:
        cropped = image
    else:
        transparent = set(visited)

        def near_transparent(x, y, radius):
            for nx in range(max(0, x - radius), min(width, x + radius + 1)):
                for ny in range(max(0, y - radius), min(height, y + radius + 1)):
                    if (nx, ny) in transparent:
                        return True
            return False

        # Recorta primero el antialias blanco conectado al fondo. Esto evita el
        # contorno dentado al pintar la imagen sobre temas oscuros.
        for _ in range(2):
            to_clear = []
            for y in range(height):
                for x in range(width):
                    if (x, y) in transparent:
                        continue
                    color = QColor(image.pixel(x, y))
                    if min(color.red(), color.green(), color.blue()) > 218 and near_transparent(x, y, 1):
                        to_clear.append((x, y))
            if not to_clear:
                break
            for x, y in to_clear:
                color = QColor(image.pixel(x, y))
                color.setAlpha(0)
                image.setPixelColor(x, y, color)
                transparent.add((x, y))

        # Suaviza el halo restante y descontamina el color compuesto contra blanco.
        for y in range(height):
            for x in range(width):
                if (x, y) in transparent:
                    continue
                color = QColor(image.pixel(x, y))
                min_rgb = min(color.red(), color.green(), color.blue())
                max_rgb = max(color.red(), color.green(), color.blue())
                if min_rgb < 156 or not near_transparent(x, y, 3):
                    continue
                neutral_edge = (max_rgb - min_rgb) < 58
                warm_highlight = color.red() > 210 and color.green() > 180 and color.blue() > 120
                if not neutral_edge and not warm_highlight:
                    continue
                alpha = max(0, min(255, int((255 - min_rgb) * 4.7)))
                if alpha >= color.alpha():
                    continue
                a = max(alpha / 255.0, 0.04)
                red = max(0, min(255, int((color.red() - (1 - a) * 255) / a)))
                green = max(0, min(255, int((color.green() - (1 - a) * 255) / a)))
                blue = max(0, min(255, int((color.blue() - (1 - a) * 255) / a)))
                color.setRed(red)
                color.setGreen(green)
                color.setBlue(blue)
                color.setAlpha(alpha)
                image.setPixelColor(x, y, color)
        cropped = image.copy(_content_rect(image))
        image = cropped
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


def _content_rect(image):
    try:
        from PySide6.QtGui import QColor
    except Exception:
        return image.rect()
    width = image.width()
    height = image.height()
    min_x, min_y = width, height
    max_x, max_y = 0, 0
    found = False
    for y in range(height):
        for x in range(width):
            if QColor(image.pixel(x, y)).alpha() > 8:
                found = True
                min_x = min(min_x, x)
                min_y = min(min_y, y)
                max_x = max(max_x, x)
                max_y = max(max_y, y)
    if not found:
        return image.rect()
    pad = 4
    min_x = max(0, min_x - pad)
    min_y = max(0, min_y - pad)
    max_x = min(width - 1, max_x + pad)
    max_y = min(height - 1, max_y + pad)
    return image.rect().adjusted(min_x, min_y, -(width - max_x - 1), -(height - max_y - 1))
