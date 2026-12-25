"""CLI for the Qwen Create API client."""
from __future__ import annotations

import argparse
import json
import sys

from .client import QwenCreateClient, QwenCreateError


def _out(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="qwen-create",
                                description="Unofficial CLI for create.qwen.com (image/video generation)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("login", help="open a browser to log in and capture tokens")
    sub.add_parser("models", help="list image/video models")
    sub.add_parser("credits", help="show credit balance")
    sub.add_parser("user", help="show account info")

    sp = sub.add_parser("assets", help="list generated assets")
    sp.add_argument("--limit", type=int, default=10)

    sp = sub.add_parser("image", help="generate images")
    sp.add_argument("prompt")
    sp.add_argument("--model", default="qwen3")
    sp.add_argument("--size", default="1:1")
    sp.add_argument("--num", type=int, default=1)

    sp = sub.add_parser("video", help="text-to-video")
    sp.add_argument("prompt")
    sp.add_argument("--model", default="happyhorse11")
    sp.add_argument("--scene", default=None)
    sp.add_argument("--duration", type=int, default=5)
    sp.add_argument("--resolution", default="720P")
    sp.add_argument("--wait", action="store_true", help="poll until done")

    sp = sub.add_parser("video-from-frame", help="first-frame image-to-video (needs materialId)")
    sp.add_argument("prompt")
    sp.add_argument("material_id")
    sp.add_argument("--model", default="happyhorse11")

    sp = sub.add_parser("multi-ref", help="multi-reference video (VIP-only feature)")
    sp.add_argument("prompt")
    sp.add_argument("material_ids", nargs="+")
    sp.add_argument("--model", default="happywan")

    sp = sub.add_parser("smart-kf", help="smart keyframe video (VIP-only on HappyWan)")
    sp.add_argument("prompt")
    sp.add_argument("material_ids", nargs="+")
    sp.add_argument("--model", default="happywan")

    sp = sub.add_parser("continue-video", help="continue an existing video")
    sp.add_argument("prompt")
    sp.add_argument("video_url")
    sp.add_argument("--model", default="wan27")
    sp.add_argument("--duration", type=int, default=15)

    sp = sub.add_parser("edit-video", help="edit an existing video")
    sp.add_argument("prompt")
    sp.add_argument("video_url")
    sp.add_argument("--model", default="happyhorse11")

    a = p.parse_args(argv)
    try:
        if a.cmd == "login":
            from .login import run_login
            run_login()
            return 0
        c = QwenCreateClient()
        if a.cmd == "models":
            _out(c.list_models())
        elif a.cmd == "credits":
            _out(c.get_credit_total())
        elif a.cmd == "user":
            _out(c.get_user_info())
        elif a.cmd == "assets":
            _out(c.list_assets(limit=a.limit))
        elif a.cmd == "image":
            _out(c.generate_image(a.prompt, model=a.model, size=a.size, num=a.num))
        elif a.cmd == "video":
            r = c.generate_video(a.prompt, model=a.model, scene=a.scene or "hh11_t2v",
                                 duration=a.duration, resolution=a.resolution)
            _out(r)
            if a.wait:
                rid = (r.get("data") or {}).get("recordId")
                if rid:
                    _out(c.wait_for_video(rid, scene=a.scene or "hh11_t2v"))
        elif a.cmd == "video-from-frame":
            _out(c.video_from_frame(a.prompt, a.material_id, model=a.model))
        elif a.cmd == "multi-ref":
            _out(c.video_multi_ref(a.prompt, a.material_ids, model=a.model))
        elif a.cmd == "smart-kf":
            _out(c.video_smart_kf(a.prompt, a.material_ids, model=a.model))
        elif a.cmd == "continue-video":
            _out(c.continue_video(a.prompt, a.video_url, model=a.model, duration=a.duration))
        elif a.cmd == "edit-video":
            _out(c.edit_video(a.prompt, a.video_url, model=a.model))
    except QwenCreateError as e:
        print(f"error ({e.code}): {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())