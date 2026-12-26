# -*- coding: utf-8 -*-
"""Yerel model sağlayıcısı (Ollama / vLLM uyumlu adaptör)."""
import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional


class LocalProviderError(Exception):
    pass


class OllamaProvider:
    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = (base_url or os.getenv("MALT_LOCAL_BASE_URL") or "http://127.0.0.1:11434").rstrip("/")
        self.model = (model or os.getenv("MALT_LOCAL_MODEL") or "").strip()
        self.timeout = float(timeout)

    def is_available(self) -> bool:
        try:
            req = urllib.request.Request(f"{self.base_url}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=min(5.0, self.timeout)) as resp:
                if resp.status != 200:
                    return False
                data = json.loads(resp.read().decode("utf-8", "replace"))
                if not self.model:
                    return bool(data.get("models"))
                names = [str(m.get("name") or "") for m in (data.get("models") or [])]
                return any(n == self.model or n.startswith(self.model + ":") for n in names)
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            return False

    def chat(self, messages: List[Dict[str, Any]], system: str = "", timeout: Optional[float] = None) -> Dict[str, Any]:
        if not self.model:
            raise LocalProviderError("MALT_LOCAL_MODEL tanımlı değil.")
        payload_msgs = ([{"role": "system", "content": system}] if system else []) + [
            {"role": m.get("role", "user"), "content": m.get("content", "")}
            for m in messages
            if isinstance(m.get("content"), str)
        ]
        body = json.dumps({
            "model": self.model,
            "messages": payload_msgs,
            "stream": False,
            "options": {"temperature": 0.2},
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=float(timeout or self.timeout)) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
        except Exception as exc:
            raise LocalProviderError(f"Yerel model çağrısı başarısız: {type(exc).__name__}") from exc

        msg = data.get("message") or {}
        return {
            "text": (msg.get("content") or "").strip(),
            "tool_calls": [],
            "model": f"ollama:{self.model}",
        }
