# -*- coding: utf-8 -*-
"""Malt AI akıl yürütme ve görev planlama yardımcıları."""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ReasoningPlan:
    task_type: str
    needs_tools: bool
    steps: List[str] = field(default_factory=list)
    missing_info: List[str] = field(default_factory=list)
    conflicts: List[str] = field(default_factory=list)
    confidence: str = "medium"


class ReasoningEngine:
    def plan(self, prompt: str, *, has_images: bool = False, has_files: bool = False) -> ReasoningPlan:
        text = (prompt or "").strip().lower()
        steps: List[str] = []
        missing: List[str] = []
        conflicts: List[str] = []
        needs_tools = False
        task_type = "chat"
        confidence = "medium"

        if has_images:
            task_type = "vision"
            needs_tools = True
            steps.append("Görsel metriklerini ve içeriğini doğrula.")

        if any(k in text for k in ("karşılaştır", "karsilastir", "vs", "fark")):
            task_type = "comparison"
            needs_tools = True
            steps.append("Hedef URL'leri ayrı ayrı kontrol et ve fark tablosu çıkar.")

        if any(k in text for k in ("tara", "denetle", "alarm", "webhook", "log", "500", "kök neden", "kok neden")):
            task_type = "incident_rca" if any(w in text for w in ("alarm", "500", "log", "kök neden", "kok neden")) else "site_audit"
            needs_tools = True
            steps.extend([
                "İlgili tarama/alarm kayıtlarını ve zaman çizelgesini topla.",
                "Bulguları kanıt seviyesine göre ayır ve kesin hüküm vermeden önce doğrula.",
            ])

        if any(k in text for k in ("araştır", "arastir", "kaynak", "güncel", "guncel")):
            task_type = "research"
            needs_tools = True
            steps.append("Çoklu kaynak taraması yap ve çelişkileri işaretle.")

        if any(k in text for k in ("varyant", "iyileştir", "iyilestir", "afiş", "afis")):
            needs_tools = True
            steps.append("Maliyetli/yan etkili adımda kullanıcı onayı bekle.")

        if not steps:
            steps.append("Bağlamı kontrol et ve doğrudan, kanıta dayalı yanıt üret.")

        if task_type == "comparison" and text.count("http") < 2 and " ve " not in text:
            missing.append("Karşılaştırma için ikinci hedef adres veya bağlam net değil.")

        if ("güvenli" in text or "temiz" in text) and any(w in text for w in ("500", "hata", "sahte", "şüpheli", "supheli")):
            conflicts.append("İstek içinde aynı anda 'güvenli/temiz' ve 'hata/şüpheli' sinyalleri bulunuyor.")

        if needs_tools:
            confidence = "high" if not missing else "low"

        return ReasoningPlan(
            task_type=task_type,
            needs_tools=needs_tools,
            steps=steps,
            missing_info=missing,
            conflicts=conflicts,
            confidence=confidence,
        )

    def summarize_verification(self, tool_results: List[Dict[str, Any]], *, fallback_used: bool = False) -> Dict[str, Any]:
        total = len(tool_results or [])
        errors = [r for r in (tool_results or []) if isinstance(r, dict) and r.get("hata")]
        verified = max(0, total - len(errors))
        notes: List[str] = []
        if errors:
            notes.append(f"{len(errors)}/{total} araç adımında hata alındı; doğrulanamayan bulgular kesin sayılmamalı.")
        if fallback_used:
            notes.append("Birincil servis yerine yedek/fallback yolu kullanıldı.")
        return {
            "checked_tools": total,
            "verified_tools": verified,
            "error_count": len(errors),
            "confidence": "high" if total > 0 and not errors and not fallback_used else ("low" if errors else "medium"),
            "notes": notes,
        }
