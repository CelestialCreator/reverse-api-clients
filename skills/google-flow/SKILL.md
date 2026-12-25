---
name: google-flow
description: Generate AI images and videos on flow.google.com (Google Flow / Veo / Omni) via the flow_client.py script — text-to-image, text-to-video with credit-approval handling. Use when the user asks to create/generate images or videos with Google Flow.
---

# Google Flow generation (flow_client.py)

Generate AI images/videos on flow.google.com from pi, via the client script at
`google_flow/flow_client.py` (path relative to this skill's package root — the
installed reverse-api-clients repo).

## Setup (once)

```bash
pip install playwright && playwright install chromium   # if not already present
python <repo>/google_flow/flow_client.py login   # opens a browser; sign in with Google; profile saved
```

Auth = persistent browser profile (`google_flow/.pw-profile/`) + in-page requests.
Pure `requests` gets 401 (TLS fingerprint enforcement) — never try it.
If generations suddenly 400/stop working, re-run `login` (session expired).

## Commands

```bash
python <repo>/google_flow/flow_client.py generate --mode image --prompt "a red cube on a white table"
python <repo>/google_flow/flow_client.py generate --mode video --prompt "a paper boat in the rain" --timeout 300 --save out/boat.mp4
python <repo>/google_flow/flow_client.py models     # model config
python <repo>/google_flow/flow_client.py projects   # recent projects (json)
```

- Output: `{"project": url, "image": url|null, "video": url|null, "saved": path|null}`.
- Video takes ~1-4 min; the script handles the credit-approval dialog automatically.
- Video urls are signed (`Expires=` ~1h) — download with `--save` promptly.
- Rapid consecutive generations can be silently dropped by Google (project created,
  gen never registered) — if the image url comes back null, retry once.
- Generation is UI-mediated by design (the app builds the webchannel message; the
  client rewrites its body in flight). Do not attempt hand-crafted webchannel calls —
  Google kills channels it didn't build (silent 400s). Details: `<repo>/google_flow/README.md`.