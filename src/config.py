from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parent.parent
CHANNELS_DIR = ROOT_DIR / "channels"
DATA_DIR = ROOT_DIR / "data"
PROFILES_DIR = ROOT_DIR / "profiles"


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str = ""
    viettel_ai_tts_token: str = ""
    image_api_key: str = ""
    falai_api_key: str = ""
    database_url: str = ""


class VoiceConfig(BaseModel):
    provider: str = ""
    description: str = ""
    tts_voice_id: str = ""
    speed: float = 1.0


class VoicesConfig(BaseModel):
    narrator: VoiceConfig = Field(default_factory=VoiceConfig)
    definition_male: VoiceConfig = Field(default_factory=VoiceConfig)
    definition_female: VoiceConfig = Field(default_factory=VoiceConfig)
    definition_selection: str = "alternate"
    definition_include_english_word: bool = False
    pause_before_definition_sec: float = 0.6


class OpeningTemplate(BaseModel):
    duration_sec: float = 0.0
    background_blur: bool = False
    blur_strength: int = 0
    show_title_word: bool = False
    transition_to_clear: str = "none"


class VideoTemplate(BaseModel):
    opening: OpeningTemplate = Field(default_factory=OpeningTemplate)
    visual_style: str = (
        "warm hand-drawn ink sketch and soft watercolor illustration, "
        "muted nostalgic palette, gentle sunlight, cozy everyday mood, no text, no watermark"
    )
    image_model: str = "fal-ai/flux/schnell"
    image_cost_usd: float = 0.003


class AntiSlopConfig(BaseModel):
    ban_last_n_formats: int = 2
    max_embedding_similarity: float = 0.85
    max_ngram_overlap: float = 0.15
    max_hook_similarity: float = 0.60
    min_specificity_score: int = 3
    min_anti_slop_score: int = 3


class ChannelConfig(BaseModel):
    id: str
    niche: str = ""
    audience: str = ""
    platform: str = ""
    style_profile: str = ""
    formats: list[str] = Field(default_factory=list)
    voices: VoicesConfig = Field(default_factory=VoicesConfig)
    max_cost_per_video_usd: float = 0.50
    video_template: VideoTemplate = Field(default_factory=VideoTemplate)
    anti_slop: AntiSlopConfig = Field(default_factory=AntiSlopConfig)

    def raw_config(self) -> dict[str, Any]:
        return self.model_dump()


def load_settings() -> AppSettings:
    return AppSettings()


def load_channel_config(channel_id: str) -> ChannelConfig:
    yaml_path = CHANNELS_DIR / f"{channel_id}.yaml"
    if not yaml_path.exists():
        raise FileNotFoundError(f"Channel config not found: {yaml_path}")
    data = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
    return ChannelConfig.model_validate(data)


def list_channel_ids() -> list[str]:
    return sorted(
        path.stem
        for path in CHANNELS_DIR.glob("*.yaml")
        if not path.stem.startswith("_")
    )


def update_channel_formats(channel_id: str, format_ids: list[str]) -> None:
    """Update the `formats:` line in channels/<channel_id>.yaml while preserving comments."""
    import re

    yaml_path = CHANNELS_DIR / f"{channel_id}.yaml"
    if not yaml_path.exists():
        raise FileNotFoundError(f"Channel config not found: {yaml_path}")

    raw = yaml_path.read_text(encoding="utf-8")
    formatted_list = "[" + ", ".join(format_ids) + "]"
    new_line = f"formats: {formatted_list}"

    pattern = re.compile(r"^formats:\s*.*$", re.MULTILINE)
    if pattern.search(raw):
        updated = pattern.sub(new_line, raw, count=1)
    else:
        updated = raw.rstrip() + "\n" + new_line + "\n"
    yaml_path.write_text(updated, encoding="utf-8")
