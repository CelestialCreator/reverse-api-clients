"""Google Flow (flow.google.com) reverse-engineered client.

Auth: browser profile (.pw-profile) + in-page requests. Pure `requests`
gets 401 (TLS fingerprint enforcement); everything here runs inside the
page via evaluate().

Generation path (verified 2026-12-25):
  Hand-crafted webchannel POSTs are dead (open returns 200+c but the
  channel silently 400s on every message — ~20 variants tried). The app's
  own channel works, so generate() lets the app build+send and rewrites
  its XHR body (prompt/mode) in flight. Minimal DOM surface: video mode
  needs one quick-action-card click; trigger is placeholder char + Enter.
  Video gen then shows a credit-approval dialog ("Generate 1 video,
  costing 12 credits?") ~10s after submit — click Approve — and the
  result lands as a <video> whose currentSrc is a signed
  flow-content.google URL.
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any

FLOW_URL = "https://flow.google.com"
PROFILE = Path(__file__).parent / ".pw-profile"


class FlowError(RuntimeError):
    pass


class FlowClient:
    def __init__(self):
        self._pw = None
        self._ctx = None
        self._page = None
        self._at: str | None = None

    # ---- browser ----
    def _ensure(self):
        if self._page:
            return self._page
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._ctx = self._pw.chromium.launch_persistent_context(str(PROFILE), headless=True)
        page = self._ctx.new_page()
        # capture the `at` CSRF token from the page's own batchexecute traffic
        # (attach CDP BEFORE goto — load-time RPCs fire immediately)
        cdp = self._ctx.new_cdp_session(page)
        cdp.send("Network.enable")

        def on_req(p):
            pd = p["request"].get("postData") or ""
            m = re.search(r"(?:^|&)at=([^&]+)", pd)
            if m:
                self._at = urllib.parse.unquote(m.group(1))
        cdp.on("Network.requestWillBeSent", on_req)
        page.goto(FLOW_URL + "/", wait_until="domcontentloaded", timeout=60000)
        deadline = time.time() + 30
        while time.time() < deadline and not self._at:
            page.wait_for_timeout(500)
        if not self._at:
            raise FlowError("no `at` token captured — reload the page")
        self._page = page
        return page

    def close(self):
        if self._ctx:
            self._ctx.close()
        if self._pw:
            self._pw.stop()

    # ---- RPC ----
    def rpc(self, rpcid: str, payload: Any) -> Any:
        """Call a flow.google.com batchexecute RPC via in-page fetch."""
        page = self._ensure()
        inner = json.dumps(payload)
        js = """async ([rpcid, inner, at]) => {
          const body = 'f.req=' + encodeURIComponent(JSON.stringify([[[rpcid, inner, null, 'generic']]]))
            + '&at=' + encodeURIComponent(at) + '&';
          const res = await fetch('/_/AiSandboxAngularFrontend/data/batchexecute?rpcids=' + rpcid
            + '&source-path=/&hl=en', {method: 'POST', body, credentials: 'include',
            headers: {'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8'}});
          return res.status + '\\n' + await res.text();
        }"""
        raw = page.evaluate(js, [rpcid, inner, self._at])
        status, _, text = raw.partition("\n")
        if status != "200":
            raise FlowError(f"batchexecute {rpcid} -> {status}: {text[:200]}")
        m = re.search(r'\["wrb\.fr","%s","((?:[^"\\]|\\.)*)"' % rpcid, text)
        if not m:
            raise FlowError(f"batchexecute {rpcid}: unexpected response: {text[:200]}")
        return json.loads(json.loads('"' + m.group(1) + '"'))

    # ---- high-level ----
    def model_config(self) -> Any:
        return self.rpc("Yizz8d", [])

    def list_projects(self) -> Any:
        return self.rpc("UpteDb", ["projects/*", 21, None, 3, None, None, [1]])

    def generate(self, prompt: str, mode: str = "image",
                 timeout: int = 360, save: str | None = None) -> dict:
        """Run a generation; returns {"project": url, "video": signed url | None}.

        mode: "image" | "video". Video: clicks the Create Video card, approves
        the credit dialog, waits for the clip, extracts its CDN url.
        """
        page = self._ensure()
        page.goto(FLOW_URL + "/", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_selector(".ProseMirror", timeout=30000)
        if mode == "video":
            page.evaluate("""() => {
              [...document.querySelectorAll('button.quick-action-card')]
                .find(c => /create video/i.test(c.textContent)).click();
            }""")
            page.wait_for_timeout(2000)
        # rewrite the app's outgoing webchannel body with our prompt
        # (video mode: tree prompt gets "Create a video: " prefix; the marker
        #  ["create_video", <raw prompt>] keeps the raw prompt)
        tree_prompt = f"Create a video: {prompt}" if mode == "video" else prompt
        page.evaluate("""([prompt, raw]) => {
          window.__proj = null;
          const oo = XMLHttpRequest.prototype.open;
          XMLHttpRequest.prototype.open = function (m, u) { this._url = u; return oo.apply(this, arguments); };
          const os = XMLHttpRequest.prototype.send;
          XMLHttpRequest.prototype.send = function (body) {
            if (this._url && this._url.includes('streamCreationAgentChat')
                && typeof body === 'string' && body.includes('req0___data__')) {
              const m = body.match(/req0___data__=([^&]*)/);
              try {
                const data = JSON.parse(decodeURIComponent(m[1]));
                // ONLY rewrite the gen message (head elem starts with uuid+tree).
                // Image: data[0]=[uuid,tree]; video: data[0]=[uuid,tree,null*6,marker].
                // The approval message is [null,null,["credit_perm..."]] — rewriting
                // it throws and the confirmation times out server-side.
                if (Array.isArray(data[0]) && data[0].length >= 2 && Array.isArray(data[0][1])) {
                  data[0][1] = [[[[prompt]]]];
                  // video marker ["create_video", <prompt>] lives at data[0][8]
                  if (Array.isArray(data[0][8]) && data[0][8][0] === 'create_video')
                    data[0][8][1] = raw;
                  window.__proj = data[data.length - 1][0];
                  body = body.replace(m[1], encodeURIComponent(JSON.stringify(data)));
                }
              } catch (e) {}
            }
            return os.call(this, body);
          };
        }""", [tree_prompt, prompt])
        page.focus(".ProseMirror")
        page.evaluate("""() => document.execCommand('insertText', false, 'x')""")
        page.keyboard.press("Enter")
        pid = None
        deadline = time.time() + 60
        while time.time() < deadline and not pid:
            page.wait_for_timeout(1000)
            pid = page.evaluate("() => window.__proj")
        if not pid:
            raise FlowError("generation not submitted (no webchannel body captured)")
        project_url = f"{FLOW_URL}/project/{pid.split('/', 1)[1]}"
        if mode != "video":
            # image mode: no credit dialog; media lands as <img> (lh3/googleusercontent)
            deadline = time.time() + timeout
            img = None
            while time.time() < deadline and not img:
                page.wait_for_timeout(5000)
                img = page.evaluate("""() => {
                  const im = [...document.querySelectorAll('img')]
                    .map(i => i.src).find(s => /flow\.google\.com\/asb\/|googleusercontent|flow-content/.test(s));
                  return im || null;
                }""")
            return {"project": project_url, "image": img}
        # credit-approval dialog ~8-10s after submit — but it does NOT always
        # appear (sometimes gen starts straight away). Two traps:
        #  - button accessible name is "checkApprove" (icon text concatenated),
        #    so match with a regex, not exact "Approve".
        #  - "Thinking" shows optimistically at t=0 BEFORE the dialog, so don't
        #    accept start-text as success until 15s have passed.
        deadline = time.time() + 120
        t0 = time.time()
        approved = False
        saw_dialog = False
        while time.time() < deadline and not approved:
            page.wait_for_timeout(2000)
            if page.evaluate("() => /cancelled|timed out/.test(document.body.innerText)"):
                raise FlowError("generation cancelled (confirmation timed out)")
            if page.evaluate("() => /costing \\d+ credits/.test(document.body.innerText)"):
                saw_dialog = True
            btn = page.get_by_role("button", name=re.compile(r"^(?:check)?approve$", re.I))
            if btn.count():
                btn.first.click(timeout=5000)
                page.wait_for_timeout(3000)
                continue
            if saw_dialog:
                continue  # dialog was there — keep retrying until it clears
            if time.time() - t0 > 15 and page.evaluate(
                    "() => /generation has started|Thinking/i.test(document.body.innerText)"):
                approved = True
                break
        if not approved and not page.evaluate(
                "() => /generation has started|Thinking/i.test(document.body.innerText)"):
            raise FlowError("no approval dialog and no start signal within 120s")
        # wait for the media card (play_circle), open player, poll for signed url
        deadline = time.time() + timeout
        while time.time() < deadline:
            page.wait_for_timeout(5000)
            if page.evaluate("""() => [...document.querySelectorAll('*')].some(
                    e => e.children.length === 0 && (e.textContent || '').trim() === 'play_circle')"""):
                break
        else:
            raise FlowError("media card never appeared within timeout")
        page.evaluate("""() => {
          const el = [...document.querySelectorAll('*')]
            .find(e => e.children.length === 0 && (e.textContent || '').trim() === 'play_circle');
          if (el) el.click();
        }""")
        while time.time() < deadline:
            page.wait_for_timeout(5000)
            src = page.evaluate("""() => {
              const v = document.querySelector('video');
              return v ? (v.currentSrc || v.src) : null;
            }""")
            if src:
                break
        else:
            raise FlowError("video url never appeared within timeout")
        saved = None
        if save:
            import urllib.request
            Path(save).parent.mkdir(parents=True, exist_ok=True)
            urllib.request.urlretrieve(src, save)
            saved = str(save)
        return {"project": project_url, "video": src, "saved": saved}


def main():
    import argparse
    p = argparse.ArgumentParser(description="Google Flow client (reverse-engineered)")
    p.add_argument("cmd", choices=["login", "models", "projects", "generate"])
    p.add_argument("--prompt", default="a cat walking in the rain")
    p.add_argument("--mode", choices=["image", "video"], default="image")
    p.add_argument("--timeout", type=int, default=360)
    p.add_argument("--save", default=None,
                   help="video mode: also download the clip to this path")
    a = p.parse_args()
    if a.cmd == "login":
        # one-time interactive Google sign-in; persists into .pw-profile
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            ctx = pw.chromium.launch_persistent_context(str(PROFILE), headless=False)
            page = ctx.new_page()
            page.goto(FLOW_URL + "/", timeout=60000)
            print("Log in with Google in the opened window…")
            page.wait_for_selector(".ProseMirror", timeout=300000)
            print("logged in — profile saved to", PROFILE)
            ctx.close()
        return
    c = FlowClient()
    try:
        if a.cmd == "models":
            print(json.dumps(c.model_config()))
        elif a.cmd == "projects":
            print(json.dumps(c.list_projects()))
        elif a.cmd == "generate":
            print(json.dumps(c.generate(a.prompt, a.mode, a.timeout, a.save)))
    finally:
        c.close()


if __name__ == "__main__":
    main()