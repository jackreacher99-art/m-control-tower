from dataclasses import dataclass
from typing import Callable, Dict, List, Optional


@dataclass
class RouteDecision:
    tier: str          # "local" | "cloud" | "vision" | "reasoning"
    provider: str
    model: str
    reason: str


class ModelRouter:
    def __init__(self, probe_fn: Optional[Callable[[str], bool]] = None):
        self.probe_fn = probe_fn or (lambda _p: True)

    def select(self, task_type: str, sensitivity: str = "normal", preferred: str = "") -> RouteDecision:
        if preferred:
            return RouteDecision("preferred", preferred, "configured", "user_preference")
        if task_type == "vision":
            return RouteDecision("vision", "cloud", "vision-capable", "vision_required")
        if sensitivity == "high" and self.probe_fn("ollama"):
            return RouteDecision("local", "ollama", "local-default", "privacy_first")
        if task_type in ("chat", "classification", "doc_summary") and self.probe_fn("ollama"):
            return RouteDecision("local", "ollama", "local-default", "low_latency_local")
        return RouteDecision("cloud", "primary_cloud", "cloud-default", "fallback_or_complex")

    def execute_with_fallback(self, chain: List[Dict], call_fn: Callable[[Dict], dict]) -> dict:
        errors = []
        for cfg in chain:
            try:
                out = call_fn(cfg)
                out["_routed_provider"] = cfg.get("provider", "unknown")
                return out
            except Exception as exc:
                errors.append(f"{cfg.get('provider')}:{type(exc).__name__}")
        raise RuntimeError("Tüm model hedefleri başarısız: " + ", ".join(errors))
