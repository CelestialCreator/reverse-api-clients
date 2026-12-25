# reverse-api-clients

Unofficial reverse-engineered Python clients for web AI services. Currently:
[Qwen Create](#qwen-create) · [Google Flow](#google-flow)

> **Disclaimer:** reverse-engineered, unofficial. May violate the service's Terms of Service —
> use at your own risk, on your own account, within your credit limits. May break when the site
> changes. Not affiliated with Qwen/Alibaba/Google.

## Qwen Create

Unofficial Python client + CLI for [Qwen Create](https://create.qwen.com) — AI image and video
generation (HappyHorse, HappyWan, Wan, Seedance models) via the site's web API.

## Install

```bash
pip install git+https://github.com/CelestialCreator/reverse-api-clients.git
# optional, only for the browser login flow:
pip install "git+https://github.com/CelestialCreator/reverse-api-clients.git[login]" && playwright install chromium

# (not on PyPI yet — use the git URLs above)
```

## Login

```bash
qwen-create login
```

Opens a persistent browser window — sign in (Google/email), and the CLI captures the session
token into `~/.config/qwen-create/.env`. The client then auto-refreshes the token and persists
the rotated cookies, so one login lasts (until you also refresh in a regular browser — the
refresh chain is single-consumer; a browser refresh revokes the CLI's copy).

Credentials can also live in `./.env` (takes precedence) — see `.env.example`.

## Usage

```bash
qwen-create models                         # list models
qwen-create credits                        # credit balance
qwen-create assets --limit 10              # your generated assets (materialIds, CDN urls)

qwen-create image "a blue whale breaching"                    # text-to-image
qwen-create video "a fox running through snow" --wait         # text-to-video
qwen-create video-from-frame "it starts running" <materialId> # first-frame i2v
qwen-create multi-ref "prompt" <id1> <id2>                    # multi-reference (VIP)
qwen-create smart-kf "prompt" <id1> <id2>                     # keyframes (VIP on HappyWan)
qwen-create continue-video "prompt" <videoUrl>                # continue a video
qwen-create edit-video "make it night" <videoUrl>             # edit a video
```

Reference modes take **materialIds** (from `qwen-create assets` → `result_images[].material_id`),
not URLs. For local files, upload once through the website UI, then grab the id from Assets.

### As a Python library

```python
from qwen_create import QwenCreateClient

c = QwenCreateClient()
r = c.generate_image("a blue whale breaching", model="qwen3")
v = c.video_from_frame("the fox starts running", material_id="...")
```

### As a pi package (skill)

```bash
pi install git:github.com/CelestialCreator/reverse-api-clients
```

Adds the `qwen-create` skill so the agent can drive the CLI for you.

## What works / what's VIP

| Feature | Free accounts |
|---|---|
| qwen3 images | ✅ |
| HappyHorse 1.1 video (t2v, first-frame, multi-ref) | ✅ |
| HappyWan / Wan 3.0 / Seedance video | VIP (`15003`) |
| Keyframes (smart_kf) on HappyWan | VIP |
| continue/edit video (wan27 etc.) | ✅ (costs credits) |

Errors: `15001` = insufficient credits (daily refresh), `1003` = video submit throttle (~25s),
`1013`/revoked = run `qwen-create login` again.

## Notes

- Token lifetime ~15 min; auto-refreshed. Rotated `auth-session` cookie persisted to .env.
- Upload of local files is browser-only (the site's security SDK signs uploads); the CLI
  therefore works with materialIds from existing assets or website-uploaded files.

## Google Flow

Reverse-engineered client for [Google Flow](https://flow.google.com) (Veo/Omni image & video
generation). Auth via a persistent browser profile + in-page requests (pure `requests` gets
401 — TLS fingerprint enforcement). Hand-crafted webchannel POSTs are dead (Google kills
channels it didn't build), so the client lets the app send and rewrites its XHR body in flight.

```bash
python google_flow/flow_client.py generate --mode video --prompt "a paper boat in the rain" --save out/boat.mp4
python google_flow/flow_client.py generate --mode image --prompt "a red cube on a white table"
python google_flow/flow_client.py projects   # list projects
```

Details, wire shapes, and gotchas: [google_flow/README.md](google_flow/README.md).