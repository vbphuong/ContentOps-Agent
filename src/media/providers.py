from __future__ import annotations

import base64
import hashlib
import subprocess
from pathlib import Path

import requests

from src.config import ROOT_DIR, load_settings


CACHE_DIR = ROOT_DIR / "cache" / "media"
VIETTEL_TTS_URL = "https://viettelai.vn/tts/speech_synthesis"


def _hash_key(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def probe_duration_sec(media_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return round(float((proc.stdout or "0").strip()), 3)


def normalize_audio_to_wav(input_path: Path, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-ar",
        "44100",
        "-ac",
        "2",
        "-c:a",
        "pcm_s16le",
        str(output_path),
    ]
    subprocess.run(cmd, capture_output=True, check=True)
    return output_path


def generate_flux_image(
    prompt: str,
    visual_style: str,
    model: str = "fal-ai/flux/schnell",
) -> tuple[Path, bool]:
    """Generate a vertical 9:16 image via fal.ai Flux with hash cache. Returns (path, was_cached)."""
    settings = load_settings()
    if not settings.falai_api_key:
        raise RuntimeError("FALAI_API_KEY is missing in .env")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    full_prompt = f"{prompt.strip()}, {visual_style.strip()}" if visual_style.strip() else prompt.strip()
    cache_path = CACHE_DIR / f"img_{_hash_key(model + '|' + full_prompt)}.jpg"
    if cache_path.exists() and cache_path.stat().st_size > 1000:
        return cache_path, True

    url = f"https://fal.run/{model}"
    headers = {
        "Authorization": f"Key {settings.falai_api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "prompt": full_prompt,
        "image_size": "portrait_16_9",
        "num_images": 1,
        "enable_safety_checker": True,
    }
    resp = requests.post(url, headers=headers, json=body, timeout=90)
    if resp.status_code != 200:
        raise RuntimeError(f"fal.ai error ({resp.status_code}): {resp.text[:300]}")

    data = resp.json()
    images = data.get("images") or []
    if not images or not images[0].get("url"):
        raise RuntimeError(f"fal.ai returned no image URL: {data}")

    img_bytes = requests.get(images[0]["url"], timeout=60).content
    cache_path.write_bytes(img_bytes)
    return cache_path, False


def generate_flux_kontext_image(
    prompt: str,
    visual_style: str,
    reference_image_path: Path,
    model: str = "fal-ai/flux-pro/kontext",
) -> tuple[Path, bool]:
    """Generate a vertical 9:16 scene keeping the exact character and style from Scene 1 via FLUX Kontext."""
    settings = load_settings()
    if not settings.falai_api_key:
        raise RuntimeError("FALAI_API_KEY is missing in .env")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    ref_bytes = reference_image_path.read_bytes()
    ref_hash = hashlib.sha256(ref_bytes).hexdigest()[:12]

    full_prompt = (
        "Keep the exact same main character (same face, hairstyle, clothing, and age) "
        f"and the exact same art style ({visual_style.strip()}) as the reference image. "
        f"Create a new scene in vertical 9:16 composition, no text, no watermark: {prompt.strip()}"
    )
    cache_path = CACHE_DIR / f"img_ctx_{_hash_key(model + '|' + ref_hash + '|' + full_prompt)}.jpg"
    if cache_path.exists() and cache_path.stat().st_size > 1000:
        return cache_path, True

    b64 = base64.b64encode(ref_bytes).decode("ascii")
    data_uri = f"data:image/jpeg;base64,{b64}"

    url = f"https://fal.run/{model}"
    headers = {
        "Authorization": f"Key {settings.falai_api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "prompt": full_prompt,
        "image_url": data_uri,
        "aspect_ratio": "9:16",
        "output_format": "jpeg",
    }
    resp = requests.post(url, headers=headers, json=body, timeout=120)
    if resp.status_code != 200:
        raise RuntimeError(f"fal.ai kontext error ({resp.status_code}): {resp.text[:300]}")

    data = resp.json()
    images = data.get("images") or []
    if not images or not images[0].get("url"):
        raise RuntimeError(f"fal.ai kontext returned no image URL: {data}")

    img_bytes = requests.get(images[0]["url"], timeout=60).content
    cache_path.write_bytes(img_bytes)
    return cache_path, False


def synthesize_viettel_tts(
    text: str,
    voice_id: str,
    speed: float = 0.9,
) -> tuple[Path, bool]:
    """Synthesize Vietnamese definition TTS via Viettel AI with hash cache. Returns (path, was_cached)."""
    settings = load_settings()
    if not settings.viettel_ai_tts_token:
        raise RuntimeError("VIETTEL_AI_TTS_TOKEN is missing in .env")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    clean_text = text.strip()
    cache_path = CACHE_DIR / f"tts_{_hash_key(f'{voice_id}|{speed}|{clean_text}')}.mp3"
    if cache_path.exists() and cache_path.stat().st_size > 1000:
        return cache_path, True

    payload = {
        "text": clean_text,
        "voice": voice_id,
        "speed": speed,
        "tts_return_option": 3,  # mp3
        "token": settings.viettel_ai_tts_token,
        "without_filter": False,
    }
    resp = requests.post(VIETTEL_TTS_URL, json=payload, timeout=60)
    content_type = resp.headers.get("Content-Type", "")
    if resp.status_code != 200 or "audio" not in content_type.lower():
        raise RuntimeError(
            f"Viettel AI TTS error ({resp.status_code}, {content_type}): {resp.text[:250]}"
        )
    cache_path.write_bytes(resp.content)
    return cache_path, False


def generate_fal_i2v(
    image_path: Path,
    prompt: str,
    model: str = "fal-ai/ltx-2.3/image-to-video",
) -> tuple[Path, bool]:
    """Generate a short vertical 9:16 moving video clip from a still image via fal.ai image-to-video with hash cache."""
    settings = load_settings()
    if not settings.falai_api_key:
        raise RuntimeError("FALAI_API_KEY is missing in .env")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    img_bytes = image_path.read_bytes()
    img_hash = hashlib.sha256(img_bytes).hexdigest()[:12]
    motion_prompt = (
        f"subtle natural cinematic motion strictly matching the scene context and action, "
        f"smooth gentle movement, realistic atmosphere, {prompt.strip()}"
    )
    cache_path = CACHE_DIR / f"vid_{_hash_key(model + '|9:16|' + img_hash + '|' + motion_prompt)}.mp4"
    if cache_path.exists() and cache_path.stat().st_size > 10000:
        return cache_path, True

    b64 = base64.b64encode(img_bytes).decode("ascii")
    data_uri = f"data:image/jpeg;base64,{b64}"

    url = f"https://fal.run/{model}"
    headers = {
        "Authorization": f"Key {settings.falai_api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "image_url": data_uri,
        "prompt": motion_prompt,
        "aspect_ratio": "9:16",
        "resolution": "1080p",
    }
    resp = requests.post(url, headers=headers, json=body, timeout=180)
    if resp.status_code != 200:
        raise RuntimeError(f"fal.ai i2v error ({resp.status_code}): {resp.text[:300]}")

    data = resp.json()
    video_info = data.get("video") or {}
    video_url = video_info.get("url")
    if not video_url:
        raise RuntimeError(f"fal.ai i2v returned no video URL: {data}")

    vid_bytes = requests.get(video_url, timeout=120).content
    cache_path.write_bytes(vid_bytes)
    return cache_path, False
