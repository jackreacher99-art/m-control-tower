from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional


@dataclass(frozen=True)
class RouteDecision:
    task_type: str
    mode: str          # local | cloud | hybrid
    primary_hint: str
    verify_with_second_opinion: bool


class HybridModelRouter:
    def __init__(self, status_provider: Callable[[], Dict[str, Any]]):
        self._status_provider = status_provider

    def route(self, task_type: str, *, sensitive: bool = False) -> RouteDecision:
        st = self._status_provider() or {}
        mode = str(st.get("mode") or "Offline").lower()
        verify = task_type in {"incident_rca", "site_audit", "code_review", "research"}
        if sensitive and mode in {"local", "hybrid"}:
            return RouteDecision(task_type, "local", "ollama", verify)
        if task_type in {"research", "comparison"}:
            return RouteDecision(task_type, "hybrid" if mode == "hybrid" else "cloud", "primary", verify)
        return RouteDecision(task_type, mode, "primary", False)


def build_second_opinion_summary(first_text: str, second_text: str, *, sources: Optional[List[str]] = None) -> Dict[str, Any]:
    src = list(dict.fromkeys(sources or []))
    agrees = bool(first_text.strip() and second_text.strip())
    confidence = "medium" if (agrees and src) else ("low" if not src else "low")
    return {
        "first_assessment": (first_text or "")[:1200],
        "second_assessment": (second_text or "")[:1200],
        "sources_count": len(src),
        "conflicts_detected": not agrees,
        "confidence": confidence,
        "note": "İki modelin uzlaşması tek başına doğruluk kanıtı değildir; kaynak/test kaydı gerekir.",
    }
