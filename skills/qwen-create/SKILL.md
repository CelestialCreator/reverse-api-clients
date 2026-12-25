---
name: qwen-create
description: Generate AI images and videos on create.qwen.com via the qwen-create CLI (text-to-image, text-to-video, first-frame i2v, multi-reference, video continue/edit). Use when the user asks to create/generate images or videos with Qwen Create.
---

# Qwen Create generation (qwen-create CLI)

Generate AI images/videos on create.qwen.com from pi, via the `qwen-create` CLI.

## Setup (once)

```bash
pip install git+https://github.com/CelestialCreator/reverse-api-clients.git          # or: pip install git+https://github.com/CelestialCreator/reverse-api-clients
pip install playwright && playwright install chromium   # only for `login`
qwen-create login                      # opens a browser; log in; tokens saved to ~/.config/qwen-create/.env
```

The client auto-refreshes the session token (rotated cookies are persisted back to .env).
If you get "Login authentication failed" / "Token is revoked", run `qwen-create login` again.
Do NOT also refresh the session in a regular browser — the refresh chain is single-consumer;
a browser refresh revokes the CLI's copy.

## Commands

```bash
qwen-create models                          # list image/video models
qwen-create credits                         # credit balance
qwen-create assets --limit 10               # list generated assets (incl. material_id, cdn urls)
qwen-create image "a blue whale breaching"  # text-to-image (model qwen3)
qwen-create video "a fox running" --wait    # text-to-video, poll until done
qwen-create video-from-frame "prompt" <materialId>          # first-frame i2v (HappyHorse 1.1, free)
qwen-create multi-ref "prompt" <id1> <id2>                  # multi-reference (VIP-only)
qwen-create smart-kf "prompt" <id1> <id2>                  # smart keyframes (VIP on HappyWan)
qwen-create continue-video "prompt" <videoUrl>             # continue an existing video
qwen-create edit-video "prompt" <videoUrl>                 # edit an existing video
```

## Getting materialIds / video urls

Reference-based modes need `materialId` (32-hex), not URLs:
- generated assets: `qwen-create assets` → `content.extra.result_images[].material_id` / `result_videos[]` (also gives `cdn_url` for continue/edit).
- local files: upload through the create.qwen.com website UI first, then find the material in Assets.

## Notes / troubleshooting

- `15003 Members only` → model/feature is VIP-only (multi-ref & keyframes on HappyWan; most video models). Free: HappyHorse 1.1 (First Frame + Multi-Ref modes), qwen3 images.
- `15001 Insufficient credits` → daily credit refresh; check `qwen-create credits`.
- `1003 throttled` → max ~1 video submit per ~25s.
- Video models: happyhorse11 (free), happywan/happywan-prime/wan3.0/seedance* (VIP).
- Unofficial reverse-engineered client — may break when the site changes; use responsibly.