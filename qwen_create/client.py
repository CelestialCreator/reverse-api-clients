"""Reverse-engineered Python API client for Qwen Create (https://create.qwen.com).

Public endpoints work immediately with zero setup.
AI image and video generation endpoints on https://sg-quark-ai-studio.qwen.com
require an authenticated session (Bearer access token from https://auth.qwen.com).
"""

from __future__ import annotations

import os
import time
import random
import string
import uuid
from dataclasses import dataclass, field
from email.utils import formatdate
from pathlib import Path
from typing import Any, Optional

import requests

# Production API base URLs (observed in network traffic & app bundles)
PORTAL_BASE_URL = "https://create.qwen.com"
AUTH_BASE_URL = "https://auth.qwen.ai"
AGENT_TEAM_BASE_URL = "https://intl-ai-studio-agent-team-api.qwen.com"
AI_STUDIO_BASE_URL = "https://sg-quark-ai-studio.qwen.com"
SEC_BASE_URL = "https://sec.qwen.com"

# Record status enum (from bundle module 73171)
STATUS_SUCCESS = 1
STATUS_PROCESSING = 2
STATUS_FAIL = 3

# Known API business error codes (from bundle)
ERROR_CODES: dict[int, str] = {
    1003: "Video request throttled (too frequent)",
    1018: "Content audit failed / policy violation",
    429: "Server busy / rate limited",
    10005: "Account error — please sign in again",
    10030: "Video demand limit reached",
    15001: "Insufficient credits",
    15003: "VIP-only model — subscription required",
    15004: "Insufficient credits (VIP)",
    15005: "Insufficient credits (non-VIP)",
}

# Image models observed in UI / bundle enum (module 85172)
IMAGE_MODELS: dict[str, str] = {
    "GPT Image 2": "gptImage2",
    "Qwen-Image 3.0 Pro": "qwen3_full",
    "Qwen-Image 3.0": "qwen3",
    "Wan 2.7-Image Pro": "wan27_image_pro",
    "Wan 2.7-Image": "wan27_image",
    "Qwen-Image 2.0": "qwen2",
}

# Video models observed in UI / bundle enum (module 85172)
VIDEO_MODELS: dict[str, str] = {
    "HappyWan Prime": "happywan_prime",
    "HappyWan": "happywan",
    "Wan 3.0 Prime": "wan3.0-video-prime",
    "Wan 3.0": "wan3.0-video",
    "Seedance 2.0": "seedance",
    "Seedance 2.0 Fast": "seedance_fast",
    "Seedance 2.0 Mini": "seedance_mini",
    "HappyHorse 1.1": "happyhorse11",
}

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def _resolve_env_path(env_path: Optional[Path]) -> Path:
    if env_path is not None:
        return env_path
    for cand in (Path.cwd() / ".env", Path.home() / ".config" / "qwen-create" / ".env"):
        if cand.is_file():
            return cand
    return Path.cwd() / ".env"


def _load_dotenv(env_path: Optional[Path] = None) -> dict[str, str]:
    """Load key=value pairs from .env beside this script without external deps.

    Environment variables only fill in names that the .env file does not set.
    """
    if env_path is None:
        for cand in (Path.cwd() / ".env", Path.home() / ".config" / "qwen-create" / ".env"):
            if cand.is_file():
                env_path = cand
                break
        else:
            env_path = Path.cwd() / ".env"
    path = env_path
    values: dict[str, str] = {}
    if path.is_file():
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                values[key] = val
    for key in (
        "QWEN_CREATE_ACCESS_TOKEN",
        "QWEN_CREATE_CTOKEN",
        "QWEN_CREATE_SN",
        "QWEN_CREATE_ACW_TC",
        "QWEN_CREATE_EXT_DVIDN",
        "QWEN_CREATE_AUTH_COOKIE",
        "QWEN_CREATE_LANGUAGE",
        "QWEN_CREATE_PR",
        "QWEN_CREATE_FR",
        "QWEN_CREATE_BIZ_ID",
    ):
        if key not in values and key in os.environ:
            values[key] = os.environ[key]
    return values


class QwenCreateError(RuntimeError):
    """Raised when a Qwen Create API request fails."""

    def __init__(self, message: str, code: Optional[int | str] = None, payload: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.payload = payload


@dataclass
class QwenCreateConfig:
    """Runtime configuration loaded from .env."""

    access_token: str = ""
    ctoken: str = ""
    sn: str = ""
    acw_tc: str = ""
    ext_dvidn: str = ""
    auth_cookie: str = ""
    qwenai_cookies: dict = field(default_factory=dict)
    language: str = "en-US"
    pr: str = "kkpcweb"
    fr: str = "win"
    biz_id: str = "ai_image"
    env_path: Optional[Path] = None

    @classmethod
    def from_env(cls, env_path: Optional[Path] = None) -> "QwenCreateConfig":
        env = _load_dotenv(env_path)
        return cls(
            access_token=env.get("QWEN_CREATE_ACCESS_TOKEN", ""),
            ctoken=env.get("QWEN_CREATE_CTOKEN", ""),
            sn=env.get("QWEN_CREATE_SN", ""),
            acw_tc=env.get("QWEN_CREATE_ACW_TC", ""),
            ext_dvidn=env.get("QWEN_CREATE_EXT_DVIDN", ""),
            auth_cookie=env.get("QWEN_CREATE_AUTH_COOKIE", ""),
            qwenai_cookies=dict(kv.split("=", 1) for kv in env.get("QWEN_CREATE_QWENAI_COOKIES", "").split("; ") if "=" in kv),
            language=env.get("QWEN_CREATE_LANGUAGE", "en-US") or "en-US",
            pr=env.get("QWEN_CREATE_PR", "kkpcweb") or "kkpcweb",
            fr=env.get("QWEN_CREATE_FR", "win") or "win",
            biz_id=env.get("QWEN_CREATE_BIZ_ID", "ai_image") or "ai_image",
            env_path=_resolve_env_path(env_path),
        )


class QwenCreateClient:
    """HTTP client wrapping Qwen Create's public and authenticated APIs."""

    def __init__(
        self,
        config: Optional[QwenCreateConfig] = None,
        timeout: int = 60,
    ) -> None:
        self.config = config or QwenCreateConfig.from_env()
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept": "application/json",
                "Referer": f"{PORTAL_BASE_URL}/",
                "Origin": PORTAL_BASE_URL,
            }
        )
        self._apply_cookies()

    def _apply_cookies(self) -> None:
        if self.config.ctoken:
            self.session.cookies.set("ctoken", self.config.ctoken, domain="create.qwen.com")
        if self.config.sn:
            self.session.cookies.set("sn", self.config.sn, domain="create.qwen.com")
        if self.config.acw_tc:
            self.session.cookies.set("acw_tc", self.config.acw_tc, domain="auth.qwen.ai")
        if self.config.ext_dvidn:
            self.session.cookies.set("_ON_EXT_DVIDN", self.config.ext_dvidn, domain=".qwen.com")
        for name in ("refresh_token", "tfstk"):
            if self.config.qwenai_cookies.get(name):
                self.session.cookies.set(name, self.config.qwenai_cookies[name], domain=".qwen.ai")
        if self.config.auth_cookie:
            for pair in self.config.auth_cookie.split(";"):
                if "=" in pair:
                    name, value = pair.split("=", 1)
                    name = name.strip()
                    if name:
                        self.session.cookies.set(name, value.strip(), domain="auth.qwen.ai")

    def _auth_headers(self) -> dict[str, str]:
        return {
            "X-Request-Id": str(uuid.uuid4()),
            "Content-Type": "application/json",
            "source": "create_web",
            "version": "0.0.1",
            "timezone": formatdate(usegmt=True),
            "x-request-origin": PORTAL_BASE_URL,
        }

    def _studio_params(self, req_id: Optional[str] = None) -> dict[str, str]:
        return {
            "biz_id": self.config.biz_id,
            "pr": self.config.pr,
            "fr": self.config.fr,
            "ai_ts": str(int(time.time() * 1000)),
            # chid observed on sec.qwen.com calls: ms timestamp + 10 random alnum chars
            "chid": f"{int(time.time() * 1000)}{''.join(random.choices(string.ascii_lowercase + string.digits, k=10))}",
            "req_id": req_id or str(uuid.uuid4()),
        }

    def _bearer_headers(self) -> dict[str, str]:
        headers = {
            "Cache-Control": "no-cache",
            "Content-Type": "application/json",
        }
        if self.config.access_token:
            headers["Authorization"] = f"Bearer {self.config.access_token}"
        return headers

    def _ensure_token(self) -> str:
        """Return an access token, attempting refresh if none is loaded."""
        if not self.config.access_token:
            refreshed = self.refresh_access_token()
            if refreshed:
                self.config.access_token = refreshed
        if not self.config.access_token:
            raise QwenCreateError(
                "Authentication required: set QWEN_CREATE_ACCESS_TOKEN (or a valid "
                "QWEN_CREATE_AUTH_COOKIE) in .env. Qwen Create blocks image and video "
                "generation for unauthenticated users.",
                code="NOT_LOGIN",
            )
        return self.config.access_token

    def _post_studio(
        self,
        path: str,
        payload: dict[str, Any],
        req_id: Optional[str] = None,
        retry_auth: bool = True,
    ) -> dict[str, Any]:
        """POST to sg-quark-ai-studio.qwen.com with automatic token refresh on 401/403."""
        self._ensure_token()
        rid = req_id or str(uuid.uuid4())
        # studio endpoints require chid in the JSON payload (bundles: chid:(0,Ee.yk)())
        payload.setdefault("chid", f"{int(time.time() * 1000)}{''.join(random.choices(string.ascii_lowercase + string.digits, k=10))}")
        url = f"{AI_STUDIO_BASE_URL}{path}"
        resp = self.session.post(
            url,
            params=self._studio_params(rid),
            json=payload,
            headers=self._bearer_headers(),
            timeout=self.timeout,
        )
        if resp.status_code in (401, 403) and retry_auth:
            refreshed = self.refresh_access_token()
            if refreshed:
                self.config.access_token = refreshed
                return self._post_studio(path, payload, req_id=rid, retry_auth=False)
        resp.raise_for_status()
        data = resp.json()
        code = data.get("code")
        if code in (10005, 1013) and retry_auth:
            refreshed = self.refresh_access_token()
            if refreshed:
                self.config.access_token = refreshed
                return self._post_studio(path, payload, req_id=rid, retry_auth=False)
        if code not in (0, None):
            detail = ERROR_CODES.get(code, data.get("msg") or f"API error code {code}")
            raise QwenCreateError(f"{path} failed ({code}): {detail}", code=code, payload=data)
        return data

    # ------------------------------------------------------------------
    # Public / Portal / Agent Team endpoints (captured live)
    # ------------------------------------------------------------------

    def get_user_info(self) -> dict[str, Any]:
        """GET https://create.qwen.com/api/account/qianwen/userInfo."""
        resp = self.session.get(f"{PORTAL_BASE_URL}/api/account/qianwen/userInfo", timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def get_user_cms(self) -> dict[str, Any]:
        """GET https://create.qwen.com/api/getUserCms."""
        resp = self.session.get(f"{PORTAL_BASE_URL}/api/getUserCms", timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def list_session_templates(self, language: Optional[str] = None) -> dict[str, Any]:
        """POST https://intl-ai-studio-agent-team-api.qwen.com/api/v1/session-templates/list."""
        req_id = str(uuid.uuid4())
        payload = {
            "reqId": f"req_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}",
            "chid": uuid.uuid4().hex,
            "language": language or self.config.language,
        }
        headers = {
            "Content-Type": "application/json",
            "Cache-Control": "no-cache",
            "x-sso-tenant-id": "qwen",
            "x-sso-user-id": "",
        }
        resp = self.session.post(
            f"{AGENT_TEAM_BASE_URL}/api/v1/session-templates/list",
            params=self._studio_params(req_id),
            json=payload,
            headers=headers,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def list_recommended_agents(self, language: Optional[str] = None) -> dict[str, Any]:
        """POST https://intl-ai-studio-agent-team-api.qwen.com/api/v1/agents/recommended."""
        req_id = str(uuid.uuid4())
        payload = {
            "reqId": f"req_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}",
            "chid": uuid.uuid4().hex,
            "language": language or self.config.language,
        }
        headers = {
            "Content-Type": "application/json",
            "Cache-Control": "no-cache",
            "x-sso-tenant-id": "qwen",
            "x-sso-user-id": "",
        }
        resp = self.session.post(
            f"{AGENT_TEAM_BASE_URL}/api/v1/agents/recommended",
            params=self._studio_params(req_id),
            json=payload,
            headers=headers,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def get_security_timestamp(self) -> dict[str, Any]:
        """GET https://sec.qwen.com/api/calibration/getMillisTimeStamp."""
        params = {
            "t": str(int(time.time() * 1000)),
            "chid": f"{int(time.time() * 1000)}{uuid.uuid4().hex[:10]}",
        }
        resp = self.session.get(
            f"{SEC_BASE_URL}/api/calibration/getMillisTimeStamp",
            params=params,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------
    # Authentication endpoints (captured live + from auth bundle)
    # ------------------------------------------------------------------

    def refresh_access_token(self) -> Optional[str]:
        """GET https://auth.qwen.com/api/v2/auths/refresh.

        Returns the refreshed Bearer access token string, or None when unauthenticated.
        Note: the endpoint returns HTTP 200 even on auth failure, signalling 401 via
        the `x-actual-status-code` header and `success: false` JSON field.
        """
        resp = self.session.get(
            f"{AUTH_BASE_URL}/api/v2/auths/refresh",
            headers=self._auth_headers(),
            timeout=10,
        )
        if resp.status_code == 401 or resp.headers.get("X-Actual-Status-Code") == "401":
            return None
        resp.raise_for_status()
        body = resp.json()
        if not body.get("success"):
            code = str((body.get("data") or {}).get("code", "")).upper()
            if code in ("UNAUTHORIZED", "INVALID_TOKEN"):
                return None
            raise QwenCreateError(f"Unexpected refresh response: {body}", code=code, payload=body)
        token = (body.get("data") or {}).get("access_token")
        if isinstance(token, str) and token and not any(ch.isspace() for ch in token):
            self.config.access_token = token
            self._persist_rotated_cookies()
            return token
        return None

    def _persist_rotated_cookies(self) -> None:
        """Refresh tokens ROTATE on every use; write the new values back to .env
        so the chain survives. Only this client should consume the chain — a
        browser refresh rotates it too and revokes the .env copy."""
        if not self.config.env_path or not self.config.env_path.is_file():
            return
        ck = self.session.cookies.get_dict()
        qwenai = "; ".join(f"{n}={ck[n]}" for n in ("refresh_token", "tfstk") if ck.get(n))
        authpairs = "; ".join(f"{n}={ck[n]}" for n in ("auth-session", "acw_tc") if ck.get(n))
        import re as _re
        txt = self.config.env_path.read_text(encoding="utf-8")
        if qwenai:
            self.config.qwenai_cookies = dict(kv.split("=", 1) for kv in qwenai.split("; "))
            txt = _re.sub(r"(?m)^QWEN_CREATE_QWENAI_COOKIES=.*$",
                          "QWEN_CREATE_QWENAI_COOKIES=" + qwenai, txt)
        if authpairs:
            self.config.auth_cookie = authpairs
            txt = _re.sub(r"(?m)^QWEN_CREATE_AUTH_COOKIE=.*$",
                          "QWEN_CREATE_AUTH_COOKIE=" + authpairs, txt)
        self.config.env_path.write_text(txt, encoding="utf-8")

    def request_email_otp(self, email: str, accept_terms: bool = True) -> dict[str, Any]:
        """POST https://auth.qwen.com/api/v2/auths/otp/email/request."""
        resp = self.session.post(
            f"{AUTH_BASE_URL}/api/v2/auths/otp/email/request",
            headers=self._auth_headers(),
            json={
                "identifier": email,
                "language": self.config.language,
                "accept_terms": accept_terms,
            },
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def verify_email_otp(self, email: str, code: str) -> dict[str, Any]:
        """POST https://auth.qwen.com/api/v2/auths/otp/email/verify.

        Stores the returned `access_token` on the client on success.
        """
        resp = self.session.post(
            f"{AUTH_BASE_URL}/api/v2/auths/otp/email/verify",
            headers=self._auth_headers(),
            json={"identifier": email, "code": code},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        body = resp.json()
        token = body.get("access_token")
        if isinstance(token, str) and token:
            self.config.access_token = token
        return body

    # ------------------------------------------------------------------
    # Authenticated AI Studio endpoints (extracted from production bundles)
    # ------------------------------------------------------------------

    def get_credit_total(self) -> dict[str, Any]:
        """POST https://sg-quark-ai-studio.qwen.com/api/web/credit/total."""
        return self._post_studio("/api/web/credit/total", {})

    def list_assets(
        self,
        media_type: str = "ALL",
        tab: str = "ALL",
        limit: int = 10,
        include_scenes: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """POST https://sg-quark-ai-studio.qwen.com/api/web/assets/v1/list.

        Each item in `data.list` contains `record_id`, `status` (1=Success,
        2=Processing, 3=Fail), and `extra.result_images` / `extra.result_videos`.
        """
        # full scene list captured from authenticated UI traffic (2026-12-24)
        all_scenes = "txt_to_image,mj_txt_to_image,mj_image_to_image,qwen_image_to_image,qwen_txt_to_image,qwen2_t2i,qwen2_i2i,AI_STUDIO,qwen_full_txt_to_image,qwen_full_image_to_image,z_image_txt_to_image,wan27_image_pro_txt_to_image,wan27_image_txt_to_image,wan27_image,wan27_image_pro,gpt_image_2_t2i,gpt_image_2_i2i,qwen3_full_t2i,qwen3_full_i2i,qwen3_t2i,qwen3_i2i,txt_to_video,first_frame_image_to_video,frame_image_to_video,multi_image_to_video,wan2_first_frame_to_video,wan2_txt_to_video,wan22_flash_first_frame_itv,wan22_flash_frame_itv,wan25_txt_to_video,wan25_first_frame_itv,mj_first_frame_itv,mj_frame_itv,wan26_txt_to_video,wan26_image_to_video,wan26_video_to_video,wan26_multi_ref_video,wan27_t2v,wan27_first_frame_i2v,wan27_frame_i2v,wan27_multi_ref_video,wan30_t2v,wan30_first_frame_i2v,wan30_frame_i2v,wan30_multi_ref_video,wan30_omni_ref_others,wan30_smart_kf,wan30_prime_t2v,wan30_prime_first_frame_i2v,wan30_prime_frame_i2v,wan30_prime_multi_ref_video,wan30_prime_omni_ref_others,wan30_vid_edit,wan30_prime_vid_edit,hh_t2v,hh_first_frame_i2v,hh_multi_ref_video,hh11_t2v,hh11_first_frame_i2v,hh11_frame_i2v,hh11_multi_ref_video,seedance_t2v,seedance_i2v,seedance_v2v,seedance_fast_t2v,seedance_fast_i2v,seedance_fast_v2v,seedance_mini_t2v,seedance_mini_i2v,seedance_mini_v2v,seedance_vid_edit,seedance_fast_vid_edit,seedance_mini_vid_edit,wan22_sync_lip,wan22_action_replace,wan22_role_replace,wan22_flash_action_replace,wan22_flash_role_replace,wan27_vid_cont,wan27_vid_edit,hh_vid_edit,txt_image_to_video,happywan_prime_t2v,happywan_prime_first_frame_i2v,happywan_prime_last_frame_i2v,happywan_prime_frame_i2v,happywan_prime_omni_ref_img,happywan_prime_omni_ref_others,happywan_prime_multi_ref_video,happywan_t2v,happywan_first_frame_i2v,happywan_last_frame_i2v,happywan_frame_i2v,happywan_omni_ref_image_only,happywan_omni_ref_others,happywan_multi_ref_video"
        payload: dict[str, Any] = {
            "limit": limit,
            "tab": tab,
            "includeFailed": True,
            "offset": None,
            "type": media_type,
            "includeScenes": ",".join(include_scenes) if include_scenes else all_scenes,
            "browserId": "0ca5f24f3d17b9ede14f52139d8c66fd",
            "platform": "pc",
            "language": self.config.language or "en-US",
        }
        return self._post_studio("/api/web/assets/v1/list", payload)

    def generate_image(
        self,
        prompt: str,
        model: str = "qwen3",
        root_model: Optional[str] = None,
        size: str = "1:1",
        num: int = 1,
        resolution: Optional[str] = None,
        attachments: Optional[list[dict[str, Any]]] = None,
        features: Optional[list[str]] = None,
        material_id: Optional[str] = None,
        template_id: Optional[str] = None,
        use_async: bool = False,
        req_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Submit an AI image generation job.

        Endpoints (from bundles 1835.9e11d7.js & 4427.500e65.js):
          - Sync/standard: POST /api/web/ai/image/function
          - Async query:   POST /api/web/v2/1/ai/image/query/function (adds `use_async: true`)

        Returns the server response containing `data.recordId` on success.
        """
        rid = req_id or str(uuid.uuid4())
        params: dict[str, Any] = {"size": size, "num": num}
        if resolution:
            params["resolution"] = resolution
        if features:
            params["features"] = features
        if attachments:
            params["attachments"] = attachments

        payload: dict[str, Any] = {
            "model": model,
            "rootModel": root_model or model,
            "reqId": rid,
            "prompt": prompt,
            "platform": "pc",
            "params": params,
        }
        if material_id:
            payload["materialId"] = material_id
        if template_id:
            payload["templateId"] = template_id

        path = "/api/web/v2/1/ai/image/query/function" if use_async else "/api/web/ai/image/function"
        if use_async:
            payload["use_async"] = True
        return self._post_studio(path, payload, req_id=rid)

    # --- model listing + video continuation/editing (bundle 7321/9777 enums) ---
    # genMode -> attachmentType mapping from bundle: smart_kf->2, multi_ref/vid_cont/vid_edit->1, else flFrame->0
    GEN_MODE_ATTACHMENT_TYPE = {"smart_kf": 2, "multi_ref": 1, "vid_cont": 1, "vid_edit": 1}

    def list_models(self) -> dict[str, Any]:
        """Static model catalog observed in UI/bundles. VIP-only models fail with code 15003."""
        return {"image": dict(IMAGE_MODELS), "video": dict(VIDEO_MODELS)}

    # --- reference-attachment modes (UI-captured payloads, 2026-12-25) ---
    # attachments need {type:"image", materialId:<32hex>} — CDN/url attachments rejected.
    # materialId comes from upload (oss/callback response) or from asset list (result_images[].material_id).

    def video_from_frame(self, prompt: str, material_id: str, model: str = "happyhorse11",
                         **kw: Any) -> dict[str, Any]:
        """First-frame image-to-video (VERIFIED shape 2026-12-25, reached credit check).
        HappyHorse 1.1 = free model; scenes hh11_first_frame_i2v / hh11_frame_i2v."""
        return self.generate_video(prompt, model=model, scene="hh11_first_frame_i2v",
                                   gen_mode="flFrame", size="origin",
                                   attachments=[{"type": "image", "materialId": material_id}],
                                   attachment_type=0, **kw)

    def video_multi_ref(self, prompt: str, material_ids: list, model: str = "happywan",
                        **kw: Any) -> dict[str, Any]:
        """Multi-reference video (UI-exact shape captured 2026-12-25).
        NOTE: VIP-only feature — non-VIP accounts get 15003."""
        return self.generate_video(prompt, model=model, scene=None, gen_mode="multi_ref",
                                   size="origin",
                                   attachments=[{"type": "image", "materialId": m} for m in material_ids],
                                   attachment_type=1, **kw)

    def video_smart_kf(self, prompt: str, material_ids: list, model: str = "happywan",
                       **kw: Any) -> dict[str, Any]:
        """Smart keyframes (UI mode "Keyframes"): interpolates between keyframes.
        Shape mirrors multi_ref with genMode smart_kf / attachmentType 2; VIP-only on HappyWan."""
        return self.generate_video(prompt, model=model, scene=None, gen_mode="smart_kf",
                                   size="origin",
                                   attachments=[{"type": "image", "materialId": m} for m in material_ids],
                                   attachment_type=2, **kw)

    def continue_video(self, prompt: str, video_url: str, model: str = "wan27",
                       duration: int = 15, **kw: Any) -> dict[str, Any]:
        """Longer video: continue an existing video (genMode vid_cont).

        wan27_vid_cont is the only continuation scene (fixed 15s); costs more credits.
        Attachment shape {type:"url", id:<cdn_url>} verified 2026-12-24 (reached credit check).
        """
        return self.generate_video(prompt, model=model, scene="wan27_vid_cont", gen_mode="vid_cont",
                                   attachments=[{"type": "url", "id": video_url}],
                                   attachment_type=self.GEN_MODE_ATTACHMENT_TYPE["vid_cont"],
                                   duration=duration, **kw)

    def edit_video(self, prompt: str, video_url: str, model: str = "happyhorse11",
                   scene: str = "hh_vid_edit", **kw: Any) -> dict[str, Any]:
        """Video editing (genMode vid_edit). Edit scenes: hh_vid_edit, wan27_vid_edit,
        wan30_vid_edit, seedance_*_vid_edit."""
        return self.generate_video(prompt, model=model, scene=scene, gen_mode="vid_edit",
                                   attachments=[{"type": "url", "id": video_url}],
                                   attachment_type=self.GEN_MODE_ATTACHMENT_TYPE["vid_edit"], **kw)

    def generate_video(
        self,
        prompt: str,
        model: str = "happyhorse11",
        root_model: Optional[str] = None,
        scene: Optional[str] = "hh11_t2v",
        size: str = "16:9",
        resolution: str = "720P",
        duration: int = 5,
        audio: Optional[bool] = None,
        attachments: Optional[list[dict[str, Any]]] = None,
        attachment_type: Optional[int] = None,
        gen_mode: Optional[str] = None,
        template_id: Optional[str] = None,
        req_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Submit an AI video generation job.

        Endpoint (from bundle 7321.8f1e92.js & 9777.11c1fa.js):
          - POST /api/web/ai/video/function

        Returns the server response containing `data.recordId` on success.
        """
        rid = req_id or str(uuid.uuid4())
        params: dict[str, Any] = {
            "size": size,
            "resolution": resolution,
            "duration": duration,
            "attachments": attachments or [],
        }
        if audio is not None:
            params["audio"] = audio
        if attachment_type is not None:
            params["attachmentType"] = attachment_type

        payload: dict[str, Any] = {
            "model": model,
            "rootModel": root_model or model,
            "prompt": prompt,
            "originPrompt": prompt,
            "platform": "pc",
            "params": params,
        }
        if scene:
            payload["scene"] = scene
        if gen_mode:
            payload["genMode"] = gen_mode
        if template_id:
            payload["templateId"] = template_id

        return self._post_studio("/api/web/ai/video/function", payload, req_id=rid)

    def query_video_record(self, record_id: str, scene: str = "hh11_t2v") -> dict[str, Any]:
        """POST https://sg-quark-ai-studio.qwen.com/api/web/ai/video/record/query."""
        return self._post_studio(
            "/api/web/ai/video/record/query",
            {"recordId": record_id, "scene": scene},
        )

    def wait_for_video(
        self,
        record_id: str,
        scene: str = "hh11_t2v",
        poll_interval: float = 5.0,
        timeout_seconds: float = 300.0,
    ) -> dict[str, Any]:
        """Poll video generation status until it succeeds or fails."""
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            resp = self.query_video_record(record_id=record_id, scene=scene)
            data = resp.get("data") or {}
            status = data.get("status")
            if status in (STATUS_SUCCESS, STATUS_FAIL, "finish", "failed", "auditFailed"):
                return data
            time.sleep(poll_interval)
        raise TimeoutError(f"Video task {record_id} did not finish within {timeout_seconds}s")


def main() -> None:
    client = QwenCreateClient()

    print("1) Checking session user info (create.qwen.com)...")
    user_info = client.get_user_info()
    print("   userInfo:", user_info)

    print("2) Checking CMS flags...")
    cms = client.get_user_cms()
    print("   getUserCms keys:", list((cms.get("data") or {}).keys()))

    print("3) Listing session templates (intl-ai-studio-agent-team-api.qwen.com)...")
    templates = client.list_session_templates()
    items = templates.get("data") or []
    print(f"   templates ({len(items)}):", [item.get("template_title") for item in items])

    print("4) Listing recommended agents...")
    agents = client.list_recommended_agents()
    agent_items = (agents.get("data") or {}).get("items") or []
    print(f"   recommended agents ({len(agent_items)}):", [a.get("name") for a in agent_items[:5]])

    print("5) Checking auth refresh token (auth.qwen.com)...")
    token = client.refresh_access_token()
    print("   authenticated token available:", bool(token or client.config.access_token))

    print("6) Checking security timestamp calibration (sec.qwen.com)...")
    ts = client.get_security_timestamp()
    print("   calibration status:", ts.get("code"), "server_ms:", (ts.get("data") or {}).get("millisTimeStamp"))

    if client.config.access_token:
        print("7) Submitting example image generation ('a red fox in snow')...")
        result = client.generate_image(prompt="a red fox in snow", model="qwen3", size="1:1", num=1)
        print("   image task:", result)
    else:
        print(
            "\nNote: Login is required for image/video generation. "
            "Set QWEN_CREATE_ACCESS_TOKEN (or QWEN_CREATE_AUTH_COOKIE) in .env "
            "to call generate_image() and generate_video()."
        )


if __name__ == "__main__":
    main()
