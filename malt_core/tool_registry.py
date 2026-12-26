# -*- coding: utf-8 -*-
"""Malt AI kayıtlı araç defteri (mevcut TOOLS yapısıyla geriye dönük uyumlu)."""
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: Dict[str, Any]
    handler: Callable[[Any, Dict[str, Any]], Any]
    requires_confirm: bool = False
    risk_level: str = "low"          # "low" | "medium" | "high"
    permission: str = "read"         # "read" | "write" | "external"
    timeout_sec: float = 45.0
    needs: Optional[str] = None


class ToolRegistry:
    def __init__(self) -> None:
        self._specs: Dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._specs[spec.name] = spec

    def register_from_legacy_tools(self, tools_dict: Dict[str, Dict[str, Any]]) -> None:
        high_risk = {"varyant_uret"}
        external_tools = {"web_ara", "sayfa_oku", "baglanti_kontrol", "site_tara", "site_karsilastir", "tarayici_testi"}
        for name, cfg in (tools_dict or {}).items():
            confirm = bool(cfg.get("confirm"))
            risk = "high" if confirm or name in high_risk else ("medium" if name in external_tools else "low")
            perm = "external" if name in external_tools or name == "varyant_uret" else ("write" if name == "hafiza_oner" else "read")
            timeout = 95.0 if name in ("varyant_uret", "tarayici_testi", "site_tara") else 45.0
            self.register(
                ToolSpec(
                    name=name,
                    description=str(cfg.get("desc") or ""),
                    parameters=dict(cfg.get("schema") or {"type": "object", "properties": {}}),
                    handler=cfg["fn"],
                    requires_confirm=confirm,
                    risk_level=risk,
                    permission=perm,
                    timeout_sec=timeout,
                    needs=cfg.get("needs"),
                )
            )

    def get(self, name: str) -> Optional[ToolSpec]:
        return self._specs.get(name)

    def names(self) -> List[str]:
        return list(self._specs.keys())

    def validate_args(self, name: str, args: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        spec = self._specs.get(name)
        if not spec:
            raise KeyError(f"Kayıtsız araç: {name}")
        payload = dict(args or {})
        required: Iterable[str] = spec.parameters.get("required") or []
        missing = [k for k in required if k not in payload or payload[k] in (None, "")]
        if missing:
            raise ValueError(f"Eksik zorunlu parametre(ler): {', '.join(missing)}")
        return payload

    def declarations(self, allowed_names: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
        allow_set = set(allowed_names) if allowed_names is not None else None
        out: List[Dict[str, Any]] = []
        for name, spec in self._specs.items():
            if allow_set is not None and name not in allow_set:
                continue
            out.append({
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.parameters,
            })
        return out
