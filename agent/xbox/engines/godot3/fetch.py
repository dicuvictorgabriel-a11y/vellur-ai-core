#!/usr/bin/env python3
"""Installs the pinned Godot 3.6 headless editor and its two UWP export templates (agent/xbox/engines/godot3/engine.json).

  python3 fetch.py DEST        → DEST/godot (headless editor), DEST/godot-render (X11 runtime for playtests),
                                 DEST/templates/uwp_x64_{release,debug}.zip

Used by agent/Dockerfile and CI. Stdlib only. The editor zip is checked against Godot's published SHA-512. From the
607 MB export-template archive only the UWP templates are read, with HTTP range requests (the zip central directory,
then each member), and each one is checked against its pinned SHA-256. Any mismatch stops with exit code 1 and leaves
nothing installed.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import struct
import sys
import time
import urllib.request
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = json.loads((HERE / "engine.json").read_text())


def get(url: str, rng: tuple[int, int] | None = None, tries: int = 4) -> bytes:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"Range": f"bytes={rng[0]}-{rng[1]}"} if rng else {})
            with urllib.request.urlopen(req, timeout=300) as r:
                data = r.read()
            if rng and len(data) != rng[1] - rng[0] + 1:
                raise OSError(f"short range read ({len(data)} bytes)")
            return data
        except OSError as e:
            if i == tries - 1:
                raise
            print(f"retry {url.rsplit('/', 1)[-1]}: {e}", file=sys.stderr)
            time.sleep(5 * (i + 1))
    raise AssertionError


def size_of(url: str) -> int:
    with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=120) as r:
        return int(r.headers["Content-Length"])


def remote_members(url: str, wanted: dict) -> dict:
    """Reads only the named members of a remote zip archive."""
    size = size_of(url)
    tail = get(url, (max(0, size - 65536), size - 1))
    i = tail.rfind(b"PK\x05\x06")
    if i < 0:
        raise SystemExit("templates archive: end of central directory not found")
    cd_size, cd_off = struct.unpack_from("<II", tail, i + 12)
    if cd_off == 0xFFFFFFFF:
        j = tail.rfind(b"PK\x06\x06")
        cd_size, cd_off = struct.unpack_from("<QQ", tail, j + 40)
    cd = get(url, (cd_off, cd_off + cd_size - 1))
    found, p = {}, 0
    while cd[p:p + 4] == b"PK\x01\x02":
        method, = struct.unpack_from("<H", cd, p + 10)
        csize, usize = struct.unpack_from("<II", cd, p + 20)
        n, e, c = struct.unpack_from("<HHH", cd, p + 28)
        off, = struct.unpack_from("<I", cd, p + 42)
        name = cd[p + 46:p + 46 + n].decode()
        if name in wanted:
            found[name] = (method, csize, usize, off)
        p += 46 + n + e + c
    out = {}
    for name, sha in wanted.items():
        if name not in found:
            raise SystemExit(f"templates archive: {name} missing")
        method, csize, usize, off = found[name]
        hdr = get(url, (off, off + 29))
        n, e = struct.unpack_from("<HH", hdr, 26)
        start = off + 30 + n + e
        raw = get(url, (start, start + csize - 1))
        data = raw if method == 0 else zlib.decompress(raw, -15) if method == 8 else None
        if data is None or len(data) != usize:
            raise SystemExit(f"templates archive: cannot read {name} (method {method})")
        got = hashlib.sha256(data).hexdigest()
        if got != sha:
            raise SystemExit(f"{name}: SHA-256 mismatch ({got})")
        out[name] = data
        print(f"ok {name} ({len(data) // 1048576} MB, sha256 verified)")
    return out


def binary(key: str) -> bytes:
    spec = SPEC["downloads"][key]
    blob = get(spec["url"])
    got = hashlib.sha512(blob).hexdigest()
    if got != spec["sha512"]:
        raise SystemExit(f"{key}: SHA-512 mismatch ({got})")
    exe = zipfile.ZipFile(io.BytesIO(blob)).read(spec["member"])
    print(f"ok {key} {SPEC['version']} ({len(exe) // 1048576} MB, sha512 verified)")
    return exe


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    dest = Path(argv[1])
    ed = SPEC["downloads"]["editor"]
    exe = binary("editor")
    render = binary("renderer") if "renderer" in SPEC["downloads"] else None
    tp = SPEC["downloads"]["templates"]
    members = remote_members(tp["url"], {**tp["members"], **(tp.get("web_members") or {})})
    (dest / "templates").mkdir(parents=True, exist_ok=True)
    for name, data in members.items():
        (dest / "templates" / Path(name).name).write_bytes(data)
    (dest / "templates" / "version.txt").write_text(SPEC["version"].replace("-", ".") + "\n")
    tmp = dest / f".{ed['install_as']}.tmp"
    tmp.write_bytes(exe)
    os.chmod(tmp, 0o755)
    os.replace(tmp, dest / ed["install_as"])
    if render is not None:
        rd = SPEC["downloads"]["renderer"]
        tmp = dest / f".{rd['install_as']}.tmp"
        tmp.write_bytes(render)
        os.chmod(tmp, 0o755)
        os.replace(tmp, dest / rd["install_as"])
    (dest / "engine.json").write_text(json.dumps(SPEC, indent=1))
    print(f"installed Godot {SPEC['version']} in {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
