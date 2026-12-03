"""Is the Ren'Py tool usable on this machine?  A short-lived, read-only process so the app knows the answer as soon as it opens or a game is chosen,
without waiting for the person to visit Settings and without claiming a task slot.  Nothing is downloaded.

``python -m vntext.renpy_status_cli PARAMS.json`` prints one JSON line {"ok": true, "ready": bool, "path": str, "message": str}.
"""
from __future__ import annotations

import json
import sys


def run(params: dict | None = None) -> dict:
    from vntext.renpy_toolchain import managed_sdk
    try:
        sdk = managed_sdk()
    except Exception as exc:  # noqa: BLE001 - a damaged tool folder is "not ready", with the reason
        return {"ok": True, "ready": False, "path": "", "message": str(exc)[:300]}
    if sdk is None:
        return {"ok": True, "ready": False, "path": "", "message": "Chưa có công cụ Ren'Py trên máy."}
    return {"ok": True, "ready": True, "path": str(sdk.root), "message": "Công cụ Ren'Py đã sẵn sàng."}


def main(argv: list[str]) -> int:
    try:
        result = run()
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "ready": False, "path": "", "message": f"Không kiểm tra được công cụ Ren'Py ({type(exc).__name__})."}
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
