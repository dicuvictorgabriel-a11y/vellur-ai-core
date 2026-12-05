"""Signs and inspects one Xbox package in a short-lived process (docs/XBOX.md).

  python xbox_sign.py SRC.msix KEY.pfx DST.msix   → prints one JSON line: ok, problems, identity, signed, verified, signer

openappx holds whole packages in memory several times while signing and inspecting (≈ +130 MB for a 16 MB Godot
package). Running it here keeps that memory out of the controller process, frees it when the process exits, and marks
this process as the first one to stop if the container runs out of memory, so the controller itself survives and the
build is recorded as failed instead of the controller being killed and restarting in a loop (incident 2026-12-05).
The private key stays inside the controller container: this process reads it from the same data volume.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__, file=sys.stderr)
        return 2
    try:   # raising one's own OOM score needs no privilege: the kernel kills this process before the controller
        Path("/proc/self/oom_score_adj").write_text("1000")
    except OSError:
        pass
    from openappx.inspect import inspect_package
    from openappx.sign.signer import load_pfx, sign_package
    src, pfx, dst = (Path(a) for a in argv[1:])
    sign_package(src, load_pfx(pfx), dst)
    r = inspect_package(dst)
    sig = r.get("signature") or {}
    print(json.dumps({"ok": not r.get("problems"), "problems": [str(p) for p in (r.get("problems") or [])][:10],
                      "identity": r.get("identity") or {}, "signed": bool(r.get("signed")),
                      "verified": sig.get("verified") or [], "signer": ((sig.get("certificate") or {}).get("subject"))}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
