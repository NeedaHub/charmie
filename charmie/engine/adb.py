# -*- coding: utf-8 -*-
"""Acceso al dispositivo Android por adb."""
import os
import shlex
import subprocess

from charmie.resources import hidden_subprocess_kwargs, resource_path

POLL_INTERVAL_S = 1.5


def find_adb():
    try:
        r = subprocess.run(
            ["adb", "version"],
            capture_output=True,
            timeout=5,
            **hidden_subprocess_kwargs(),
        )
        if r.returncode == 0:
            return "adb"
    except Exception:
        pass
    for p in [
        os.path.join(os.environ.get("LOCALAPPDATA",""), "Android","Sdk","platform-tools","adb.exe"),
        r"C:\Program Files\Android\platform-tools\adb.exe",
        r"C:\Android\platform-tools\adb.exe",
        # El que viene con scrcpy en el instalador y el portable.
        resource_path("tools", "scrcpy", "adb.exe"),
    ]:
        if os.path.isfile(p):
            return p
    return None

def adb_run(adb, *args, timeout=15):
    r = subprocess.run(
        [adb] + list(args),
        capture_output=True,
        timeout=timeout,
        encoding="utf-8",
        errors="replace",
        **hidden_subprocess_kwargs(),
    )
    return r.stdout, r.stderr, r.returncode

def adb_tail_bytes(adb, remote_path, offset, device_id="", timeout=25):
    quoted_path = shlex.quote(remote_path)
    cmd = [adb]
    if device_id:
        cmd.extend(["-s", device_id])
    cmd.extend([
        "exec-out",
        "sh",
        "-c",
        f"tail -c +{max(int(offset), 0) + 1} {quoted_path} 2>/dev/null",
    ])
    return subprocess.run(
        cmd,
        capture_output=True,
        timeout=timeout,
        **hidden_subprocess_kwargs(),
    )
