"""Browser login flow: open a persistent Chromium, let the user sign in, capture tokens.

Requires: pip install playwright && playwright install chromium
"""
from __future__ import annotations

import re
from pathlib import Path

PROFILE_DIR = Path.home() / ".config" / "qwen-create" / "profile"
ENV_PATH = Path.home() / ".config" / "qwen-create" / ".env"


def run_login(timeout_s: int = 300) -> None:
    from playwright.async_api import async_playwright  # lazy: optional dep
    import asyncio

    async def _run() -> None:
        async with async_playwright() as pw:
            ctx = await pw.chromium.launch_persistent_context(str(PROFILE_DIR), headless=False)
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()
            cdp = await ctx.new_cdp_session(page)
            await cdp.send("Network.enable")
            tok: dict = {}

            def on_req(p):
                if "sg-quark-ai-studio" in p["request"]["url"]:
                    for k, v in p["request"].get("headers", {}).items():
                        if k.lower() == "authorization" and v.startswith("Bearer "):
                            tok["t"] = v[7:]

            cdp.on("Network.requestWillBeSent", on_req)
            await page.goto("https://create.qwen.com", wait_until="domcontentloaded")
            print("Log in in the opened browser window...", flush=True)
            for _ in range(timeout_s // 2):
                await page.wait_for_timeout(2000)
                try:
                    body = await page.inner_text("body")
                except Exception:
                    continue
                if "Sign in" not in body and tok.get("t"):
                    break
            if not tok.get("t"):
                print("Login not detected in time — aborting.", flush=True)
                await ctx.close()
                raise SystemExit(1)
            cks = await ctx.cookies()
            by = {c["name"]: c["value"] for c in cks}
            ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
            lines = [f"QWEN_CREATE_ACCESS_TOKEN={tok['t']}"]
            qwenai = "; ".join(f"{n}={by[n]}" for n in ("refresh_token", "tfstk") if by.get(n))
            if qwenai:
                lines.append(f"QWEN_CREATE_QWENAI_COOKIES={qwenai}")
            authpairs = "; ".join(f"{n}={by[n]}" for n in ("auth-session", "acw_tc") if by.get(n))
            if authpairs:
                lines.append(f"QWEN_CREATE_AUTH_COOKIE={authpairs}")
            ENV_PATH.write_text("\n".join(lines) + "\n")
            print(f"Saved credentials to {ENV_PATH}", flush=True)
            await page.wait_for_timeout(2000)
            await ctx.close()

    asyncio.run(_run())