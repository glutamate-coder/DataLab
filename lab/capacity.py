"""Read context metadata for the configured model, without sending a chat completion."""

from __future__ import annotations

import ipaddress
import re
import threading
import time
from urllib.parse import quote, urlsplit

import httpx

DEFAULT = 32768


def capacity(entry, model):
    if not isinstance(entry, dict) or entry.get("id") != model:
        return None
    keys = (
        "context_window",
        "context_length",
        "max_context_length",
        "max_context_tokens",
        "max_model_len",
        "max_position_embeddings",
        "context_window_size",
        "n_ctx",
        "input_token_limit",
        "max_input_tokens",
    )
    for obj in (
        entry,
        entry.get("top_provider"),
        entry.get("model_info"),
        entry.get("metadata"),
        entry.get("config"),
    ):
        if not isinstance(obj, dict):
            continue
        for name in keys:
            n = obj.get(name)
            if isinstance(n, str) and n.isascii() and n.isdecimal() and len(n) <= 8:
                n = int(n)
            if type(n) is int and 1024 <= n <= 100_000_000:
                return n
    return None


URL_ERROR = "请使用 HTTPS 或本机回环 HTTP 地址，不含凭据、查询参数、片段、空格或相对路径。"


def endpoint(value):
    """Validate the exact destination used by both metadata and completion requests."""
    if (
        not isinstance(value, str)
        or not value.isascii()
        or re.search(r"[\x00-\x20\x7f\\@%?#]", value)
    ):
        raise ValueError(URL_ERROR)
    try:
        parts = urlsplit(value)
        host, port = parts.hostname, parts.port
        if not host or parts.netloc.endswith(":") or port == 0:
            raise ValueError
        if ":" in host:
            ipaddress.IPv6Address(host)
            authority = "[" + host + "]"
        else:
            authority = host
            if not all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in host.split(".")
            ):
                raise ValueError
        if port is not None:
            authority += ":" + str(port)
        if parts.netloc.lower() != authority or parts.scheme not in ("https", "http"):
            raise ValueError
        if parts.scheme == "http" and host not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError
        if "//" in parts.path or any(k in (".", "..") for k in parts.path.split("/")):
            raise ValueError
        url = parts.scheme + "://" + authority + parts.path.rstrip("/")
        parsed = httpx.URL(url)
        if parsed.host != host or parsed.path.rstrip("/") != parts.path.rstrip("/"):
            raise ValueError
    except (ValueError, httpx.InvalidURL):
        raise ValueError(URL_ERROR) from None
    return url


def metadata(url, model, key):
    """Read only model information. Never echo an endpoint, model ID, or response body."""
    base = endpoint(url).removesuffix("/chat/completions") + "/models"
    headers = {"Authorization": "Bearer " + key} if key else {}
    found = listed = False
    size = None
    error = "未读到有效的模型信息。请核对 API 地址以及服务商是否支持模型查询。"
    for address in (base + "/" + quote(model, safe=""), base):
        try:
            response = httpx.get(address, headers=headers, follow_redirects=False, timeout=3)
            status = response.status_code
            if status in (401, 403):
                error = "模型信息接口拒绝访问，请检查该地址的 API 密钥及查询权限。"
                break
            if 300 <= status < 400 or status == 429:
                error = (
                    "模型查询过于频繁，请稍后重试。"
                    if status == 429
                    else "接口返回重定向，已停止。请直接填写最终服务地址。"
                )
                break
            if not response.is_success:
                error = f"模型信息接口返回 HTTP {status}，请核对服务地址和模型名称。"
                continue
            payload = response.json()
        except (httpx.HTTPError, httpx.InvalidURL):
            error = "连接模型信息接口失败，请核对地址、网络或证书。"
            break
        except (ValueError, RecursionError):
            continue
        if isinstance(payload, dict):
            if payload.get("error"):
                continue
            payload = payload.get("data", payload)
        if payload == [] and address == base:
            listed = True
        entries = payload if isinstance(payload, list) else [payload]
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
                continue
            if not entry["id"].strip() or "choices" in entry:
                continue
            listed = True
            if entry["id"] == model:
                found = True
                size = capacity(entry, model)
                if size:
                    break
        if size:
            break
    if not listed:
        raise ValueError(error)
    message = (
        "已找到模型，接口可用。"
        if found
        else "已连接模型信息接口，返回的列表中未找到所填模型。请核对模型名称。"
    )
    return {
        "ok": True,
        "model_found": found,
        "context_window": size or DEFAULT,
        "window_source": "provider" if size else "estimate",
        "message": message + "尚未验证对话能力。",
    }


def discover(url, model, key):
    if not model or model in (".", ".."):
        return None
    try:
        result = metadata(url, model, key)
    except ValueError:
        return None
    return result["context_window"] if result["window_source"] == "provider" else None


class Window:
    """Shared among workers for one saved endpoint and model, replaced on settings changes."""

    def __init__(self):
        self.lock = threading.Lock()
        self.expiry = 0
        self.result = {"context_window": DEFAULT, "window_source": "pending"}

    def __deepcopy__(self, memo):
        return self

    def lookup(self, url, model, key):
        with self.lock:
            if time.monotonic() >= self.expiry:
                size = discover(url, model, key)
                self.result = {
                    "context_window": size or DEFAULT,
                    "window_source": "provider" if size else "estimate",
                }
                self.expiry = time.monotonic() + (3600 if size else 600)
            return self.result
