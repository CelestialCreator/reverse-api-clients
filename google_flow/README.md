# google_flow

Reverse-engineered Google Flow (flow.google.com) client.



Auth via browser profile (`.pw-profile`, persistent Chromium context) + in-page
requests. Pure `requests` gets 401 (TLS fingerprint enforcement).

```bash
# one-time Google sign-in (headed browser; profile -> .pw-profile/)
python google_flow/flow_client.py login

# generation (video: returns project + signed CDN url; --save downloads the clip)
python google_flow/flow_client.py generate --mode video --prompt "a paper boat in the rain" --timeout 300 --save out/boat.mp4
python google_flow/flow_client.py generate --mode image --prompt "a red cube on a white table"  # returns image url (flow.google.com/asb/*)

# read RPCs
python google_flow/flow_client.py models      # Yizz8d — model config
python google_flow/flow_client.py projects    # UpteDb — project list
```

### How generation works (verified 2026-12-25)

Hand-crafted webchannel POSTs are dead: open returns 200+SID but the channel
silently 400s every message (~20 variants tried — tokens, headers, RIDs, gs,
XHR vs fetch). So `generate()` lets the app build+send and rewrites its XHR
body in flight. DOM surface: video mode = one `button.quick-action-card` click
("Create Video"); trigger = placeholder char + trusted Enter.

Wire shapes (`req0___data__`, JSON):
- image: top-level 6: `[[uuid, [[[[prompt]]]], null, null, null, null, ["projects/<id>", null, [recaptchaTok,1], null,null,1]]`
- video: top-level 6 but `data[0] = [uuid, tree, null×6, ["create_video", rawPrompt]]` (9 elems)
  (tree prompt prefixed `"Create a video: "`; marker keeps raw prompt)
- approval (credit dialog, ~8-10s after submit, NOT always shown):
  webchannel msg `[null,null,["credit_perm_batch_2_call_..."]]` — never rewrite it.

Approve button accessible name is `checkApprove` (icon text concatenated) —
match `^(?:check)?approve$` case-insensitively. "Thinking" shows optimistically
at t=0 before the dialog; don't treat it as success until ~15s.

Result: media card (`play_circle` leaf) → click → `<video>.currentSrc` =
signed `flow-content.google/video/<uuid>?Expires=...&Signature=...` URL
(plain download, no cookies; `--save PATH` fetches it). Image results land as
`<img src="https://flow.google.com/asb/...">` (s1600 variants) — extracted by
the client. Gen takes ~1-4 min (video).
