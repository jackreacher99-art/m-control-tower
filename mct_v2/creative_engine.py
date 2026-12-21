# -*- coding: utf-8 -*-
"""mct_v2 görsel zeka ve prompt motoru: yazı/kimlik korumalı promptlar ve varyant üretimi."""
from __future__ import annotations

import base64
import glob
import os
import re
import tempfile
from typing import Optional, Tuple
from urllib.parse import quote

import requests

from .config import HEADERS, S
from .core import Deadline, log, redact

try:
    from magic_hour import Client as MagicHourClient
except Exception:  # pragma: no cover
    MagicHourClient = None

_QUALITY_PROFILES = {
    "ultra": (
        "ultra-sharp photographic clarity, rich brushed 24k gold and dark bronze accents, "
        "controlled studio rim lighting, clean depth of field"
    ),
    "editorial": (
        "refined luxury editorial lighting, balanced contrast, clean material texture, "
        "subtle ambient glow"
    ),
    "kinetic": (
        "high-impact motion-grade visual polish, crisp specular highlights, "
        "clean dark-room separation"
    ),
}

_NEGATIVE_LOCK = (
    "NO altered text, NO extra words, NO gibberish letters, NO logo redesign, "
    "NO cropped edges, NO blur, NO watermark"
)


def normalize_aspect_ratio(aspect_hint: str = "16:9", mode: str = "banner_16_9") -> str:
    hint = (aspect_hint or "").strip()
    if hint in ("16:9", "9:16", "1:1", "4:3", "3:4"):
        return hint
    if mode == "icon_3d":
        return "1:1"
    if mode == "mobile_9_16":
        return "9:16"
    return "16:9"


def build_identity_lock(tone_hint: str = "obsidian-gold") -> str:
    tone = re.sub(r"\s+", " ", (tone_hint or "obsidian-gold")).strip()
    return (
        "STRICT TEXT & IDENTITY LOCK: keep ALL existing poster text, headlines, badges, "
        "numbers, CTAs, and logos 100% untouched, legible, uncropped, and in their original "
        "positions; DO NOT rewrite, translate, add, or remove any text; preserve site identity "
        f"and {tone} color harmony without altering brand DNA"
    )


def build_prompt_en(
    title: str,
    mode: str = "banner_16_9",
    quality: str = "ultra",
    aspect_hint: str = "16:9",
    tone_hint: str = "obsidian-gold",
) -> str:
    """Mevcut yazılara ve marka kimliğine dokunmadan görsel kaliteyi yükselten İngilizce prompt üretir."""
    subject = re.sub(r"\s+", " ", (title or "campaign asset")).strip()
    aspect = normalize_aspect_ratio(aspect_hint, mode)
    q_text = _QUALITY_PROFILES.get(quality, _QUALITY_PROFILES["ultra"])
    lock = build_identity_lock(tone_hint)

    if mode == "icon_3d":
        return (
            f"Subject: 3D UI icon polish for '{subject}' keeping existing silhouette and any "
            f"existing emblem intact. Visuals: {q_text}, {tone_hint} palette. "
            f"Framing: centered {aspect}. {lock}. Negative: {_NEGATIVE_LOCK}."
        )
    if mode == "reimagine_img2img":
        return (
            f"Subject: faithful img2img visual enhancement for '{subject}'. "
            f"Visuals: {q_text}, {tone_hint} palette. Framing: {aspect}. {lock}. "
            f"Negative: {_NEGATIVE_LOCK}."
        )
    if mode == "mobile_9_16":
        return (
            f"Subject: vertical mobile poster visual upgrade for '{subject}' focusing strictly "
            f"on artwork, lighting, and background polish. Framing: 9:16 portrait. "
            f"Visuals: {q_text}. {lock}. Negative: {_NEGATIVE_LOCK}."
        )
    if mode == "vitrin_fix":
        return (
            f"Subject: clean showcase card visual restoration for '{subject}' with crisp artwork "
            f"and accurate version framing. Framing: {aspect}. Visuals: {q_text}. "
            f"Negative: {_NEGATIVE_LOCK}."
        )
    if mode == "key_visual":
        return (
            f"Subject: flagship key visual lighting and material upgrade for '{subject}'. "
            f"Framing: {aspect}. Visuals: {q_text}. {lock}. Negative: {_NEGATIVE_LOCK}."
        )
    return (
        f"Subject: wide promotional poster visual upgrade for '{subject}' focusing strictly "
        f"on background depth, subject sharpness, and premium lighting. Framing: 16:9 widescreen. "
        f"Visuals: {q_text}. {lock}. Negative: {_NEGATIVE_LOCK}."
    )


def _generate_with_magic_hour_sdk(title: str, prompt: str, aspect_ratio: str = "1:1") -> str:
    mh_token = (os.getenv("MAGIC_HOUR_API_KEY") or "").strip()
    if not mh_token or MagicHourClient is None:
        return ""
    model = (os.getenv("MAGICHOUR_IMAGE_MODEL") or "z-image-turbo").strip()
    resolution = (os.getenv("MAGICHOUR_RESOLUTION") or "640px").strip()

    with tempfile.TemporaryDirectory() as tmpdir:
        client = MagicHourClient(token=mh_token)
        res = client.v1.ai_image_generator.generate(
            image_count=1,
            style={"prompt": prompt, "tool": "general"},
            aspect_ratio=aspect_ratio,
            model=model,
            name=(title or "Asset")[:80],
            resolution=resolution,
            wait_for_completion=True,
            download_outputs=True,
            download_directory=tmpdir,
        )
        files = []
        for ext in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
            files.extend(glob.glob(os.path.join(tmpdir, ext)))
        if files:
            chosen = files[0]
            ext = os.path.splitext(chosen)[1].lower().lstrip(".") or "png"
            mime = "image/jpeg" if ext == "jpg" else f"image/{ext}"
            with open(chosen, "rb") as fh:
                return f"data:{mime};base64,{base64.b64encode(fh.read()).decode('ascii')}"
        for attr in ("image_url", "output_url", "url"):
            val = getattr(res, attr, None)
            if isinstance(val, str) and val.startswith(("http://", "https://")):
                return val
    return ""


def _generate_with_pollinations(prompt: str, deadline: Optional[Deadline] = None) -> Tuple[str, str]:
    poll_key = (os.getenv("POLLINATIONS_API_KEY") or os.getenv("POLLINATIONS_KEY") or "").strip()
    poll_model = (os.getenv("POLLINATIONS_IMAGE_MODEL") or "flux").strip()
    encoded = quote(prompt, safe="")
    timeout = deadline.clip(min(25.0, S.variant_timeout)) if deadline else min(25.0, S.variant_timeout)

    if poll_key:
        try:
            r = requests.get(
                f"https://gen.pollinations.ai/image/{encoded}",
                params={"model": poll_model, "width": 768, "height": 768, "nologo": "true"},
                headers={"Authorization": f"Bearer {poll_key}", **HEADERS},
                timeout=timeout,
            )
            ctype = (r.headers.get("Content-Type") or "").lower()
            if r.ok and "image/" in ctype and len(r.content) > 512:
                return f"data:{ctype};base64,{base64.b64encode(r.content).decode('ascii')}", f"Pollinations ({poll_model})"
        except Exception as e:
            log.info("pollinations gen hata: %s", redact(type(e).__name__))

    try:
        r = requests.get(
            f"https://image.pollinations.ai/prompt/{encoded}",
            params={"width": 768, "height": 768, "nologo": "true"},
            headers=HEADERS,
            timeout=timeout,
        )
        ctype = (r.headers.get("Content-Type") or "").lower()
        if r.ok and "image/" in ctype and len(r.content) > 512:
            return f"data:{ctype};base64,{base64.b64encode(r.content).decode('ascii')}", "Pollinations Classic"
    except Exception as e:
        log.info("pollinations classic hata: %s", redact(type(e).__name__))

    return "", ""


def generate_creative_variant(
    title: str,
    prompt: str,
    *,
    aspect_hint: str = "16:9",
    deadline: Optional[Deadline] = None,
) -> Tuple[str, str]:
    """Önce Magic Hour SDK, başarısız olursa Pollinations ile görsel varyant üretir."""
    aspect = normalize_aspect_ratio(aspect_hint)
    try:
        mh_img = _generate_with_magic_hour_sdk(title, prompt, aspect_ratio=aspect)
        if mh_img:
            return mh_img, "Magic Hour SDK"
    except Exception as e:
        log.warning("magic_hour hata: %s", redact(type(e).__name__))

    return _generate_with_pollinations(prompt, deadline=deadline)
