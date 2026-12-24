# -*- coding: utf-8 -*-
import os
import sys


APP_NAME = "Charmie"
APP_SETTINGS_NAME = "Charmie"
RELEASES_URL = "https://github.com/NeedaHub/charmie/releases"
ASSET_ROOT = os.path.join("assets", "Charmie_Assets")
APP_ICON_PATH = os.path.join(ASSET_ROOT, "app_icon", "charmie_app_icon.ico")
APP_ICON_PNG_PATH = os.path.join(ASSET_ROOT, "app_icon", "png", "desktop", "charmie_app_icon_64.png")
APP_MASCOT_PATH = os.path.join(ASSET_ROOT, "brand", "charmie_logo.svg")
LOGIN_HISTORY_ICON_PATH = os.path.join(ASSET_ROOT, "function_icons", "png", "24px", "login_history_24.png")
BACKEND_CALLS_ICON_PATH = os.path.join(ASSET_ROOT, "function_icons", "png", "32px", "backend_calls_32.png")
DEVICE_MIRROR_ICON_PATH = os.path.join(ASSET_ROOT, "function_icons", "png", "32px", "device_mirror_32.png")
ANDROID_INSPECTOR_ICON_PATH = os.path.join(ASSET_ROOT, "function_icons", "png", "32px", "android_inspector_32.png")
FUNCTION_ICON_SVG_DIR = os.path.join(ASSET_ROOT, "function_icons", "svg", "color")
FUNCTION_ICON_PNG_DIR = os.path.join(ASSET_ROOT, "function_icons", "png")
DEVICE_SPEC_ICON_DIR = os.path.join(ASSET_ROOT, "mobile_spec_icons", "section_specific", "png", "32px")

CREATE_NO_WINDOW = 0x08000000


def resource_path(*parts):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, *parts)


def hidden_subprocess_kwargs(extra=0):
    if os.name != "nt":
        return {}
    return {"creationflags": CREATE_NO_WINDOW | int(extra or 0)}
