from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from openai import OpenAI
from pydantic import BaseModel, Field

from src.config import ROOT_DIR, load_channel_config, load_settings


OUTPUTS_DIR = ROOT_DIR / "outputs"
HOOK_RE = re.compile(r"\[HOOK\]\s*(.*?)(?:\n\s*\[STORY\]|\Z)", re.DOTALL | re.IGNORECASE)
STORY_RE = re.compile(r"\[STORY\]\s*(.*?)(?:\n\s*\[DEFINITION\]|\Z)", re.DOTALL | re.IGNORECASE)
DEF_RE = re.compile(r"\[DEFINITION\]\s*(.*)\Z", re.DOTALL | re.IGNORECASE)


class StoryboardScene(BaseModel):
    index: int
    role: Literal["narrator", "definition"] = "narrator"
    narration: str = Field(description="Lời đọc tiếng Việt của cảnh này")
    image_prompt: str = Field(description="Prompt tạo ảnh TIẾNG ANH cụ thể, giàu ánh sáng/bối cảnh, KHÔNG chứa chữ")
    on_screen_text: str = Field(default="", description="Phụ đề/chữ ngắn hiển thị trên màn hình")
    duration_sec: float | None = Field(default=None, description="Ghi đè thời lượng giây (tùy chọn)")


class StoryboardNarrationList(BaseModel):
    scenes: list[StoryboardScene] = Field(min_length=4, max_length=9)


class VideoStoryboard(BaseModel):
    video_id: str
    channel_id: str
    title_word: str
    visual_style: str
    scenes: list[StoryboardScene]
    narrator_audio_path: str = ""
    narrator_duration_sec: float = 0.0
    definition_voice: str = "definition_female"
    music_filename: str = ""
    burn_subtitles: bool = True
    output_mp4_path: str = ""
    estimated_cost_usd: float = 0.0


def video_output_dir(channel_id: str, video_id: str) -> Path:
    safe_id = video_id.replace(":", "_").replace("/", "_")
    d = OUTPUTS_DIR / channel_id / safe_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def storyboard_path(channel_id: str, video_id: str) -> Path:
    return video_output_dir(channel_id, video_id) / "storyboard.json"


def _extract_part(blob: str, pattern: re.Pattern[str]) -> str:
    m = pattern.search(blob or "")
    return m.group(1).strip() if m else ""


def parse_script_sections(idea: str, script_blob: str) -> tuple[str, str, str, str]:
    title_word = (idea or "").split("—", 1)[0].strip() or "Feelings"
    hook = _extract_part(script_blob, HOOK_RE)
    story = _extract_part(script_blob, STORY_RE) or script_blob.strip()
    definition = _extract_part(script_blob, DEF_RE)
    return title_word, hook, story, definition


def generate_storyboard(
    channel_id: str,
    video_id: str,
    idea: str,
    script_blob: str,
) -> VideoStoryboard:
    settings = load_settings()
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is missing in .env")

    cfg = load_channel_config(channel_id)
    title_word, hook, story, definition = parse_script_sections(idea, script_blob)
    narration_full = f"{hook}\n\n{story}".strip()

    client = OpenAI(api_key=settings.openai_api_key)
    resp = client.beta.chat.completions.parse(
        model="gpt-4o-mini",
        messages=[
            {
                "role": "system",
                "content": (
                    "Bạn là đạo diễn hình ảnh cho video dọc 9:16 tiếng Việt.\n"
                    "Hãy chia phần kể chuyện thành 5–7 cảnh liên tiếp (giữ NGUYÊN toàn bộ lời đọc gốc, không lược bỏ, không bịa thêm).\n"
                    "Cảnh 1 nên bắt đầu đúng bằng hook mở đầu.\n"
                    "Mỗi cảnh cần:\n"
                    "- `role`: luôn đặt là `narrator` (cảnh definition sẽ được gắn tự động sau).\n"
                    "- `narration`: đúng đoạn lời đọc tiếng Việt tương ứng.\n"
                    "- `image_prompt`: mô tả hình ảnh BẰNG TIẾNG ANH cụ thể (nhân vật, góc máy, ánh sáng, cảm xúc), "
                    "KHÔNG có chữ/text trong ảnh, hòa hợp với phong cách kênh.\n"
                    "- `on_screen_text`: đoạn phụ đề ngắn gọn từ `narration` (giữ tiếng Việt có dấu)."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Từ khóa mở đầu: {title_word}\n"
                    f"Phong cách hình ảnh của kênh: {cfg.video_template.visual_style}\n\n"
                    f"Phần lời kể cần tách cảnh:\n{narration_full}"
                ),
            },
        ],
        response_format=StoryboardNarrationList,
        temperature=0.4,
    )
    parsed = resp.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError("Storyboard generator returned empty output")

    scenes: list[StoryboardScene] = []
    for idx, sc in enumerate(parsed.scenes, start=1):
        scenes.append(
            StoryboardScene(
                index=idx,
                role="narrator",
                narration=sc.narration.strip(),
                image_prompt=sc.image_prompt.strip(),
                on_screen_text=(sc.on_screen_text or sc.narration).strip(),
                duration_sec=None,
            )
        )

    if definition:
        def_prompt_resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Write a single concise English image prompt (1 sentence, no text in image) "
                        "for a calm, poetic closing scene representing the feeling described."
                    ),
                },
                {"role": "user", "content": f"Feeling: {title_word}\nDefinition: {definition}"},
            ],
            temperature=0.4,
        )
        def_prompt = (def_prompt_resp.choices[0].message.content or "").strip()
        scenes.append(
            StoryboardScene(
                index=len(scenes) + 1,
                role="definition",
                narration=definition,
                image_prompt=def_prompt
                or f"quiet poetic empty room bathed in gentle evening sunlight, evoking {title_word}",
                on_screen_text=definition,
                duration_sec=None,
            )
        )

    sb = VideoStoryboard(
        video_id=video_id,
        channel_id=channel_id,
        title_word=title_word,
        visual_style=cfg.video_template.visual_style,
        scenes=scenes,
    )
    save_storyboard(sb)
    return sb


def save_storyboard(sb: VideoStoryboard) -> Path:
    path = storyboard_path(sb.channel_id, sb.video_id)
    path.write_text(
        json.dumps(sb.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def load_storyboard(channel_id: str, video_id: str) -> VideoStoryboard | None:
    path = storyboard_path(channel_id, video_id)
    if not path.exists():
        return None
    return VideoStoryboard.model_validate(json.loads(path.read_text(encoding="utf-8")))
