from __future__ import annotations

import json
from typing import Any

from openai import OpenAI
from pydantic import BaseModel, Field

from src.config import PROFILES_DIR, ROOT_DIR, load_settings


EVALS_DIR = ROOT_DIR / "evals"
DEFAULT_JUDGE_MODEL = "gpt-4o"


class JudgeScores(BaseModel):
    voice_match: int = Field(ge=1, le=5)
    hook_strength: int = Field(ge=1, le=5)
    specificity: int = Field(ge=1, le=5)
    anti_slop: int = Field(ge=1, le=5)
    definition_clarity: int = Field(ge=1, le=5)
    avg_score: float = Field(ge=1.0, le=5.0)
    reasoning: str


def load_rubric(channel_id: str) -> dict[str, Any]:
    path = EVALS_DIR / f"{channel_id}_rubric.json"
    return json.loads(path.read_text(encoding="utf-8"))


def score_script_with_judge(
    channel_id: str,
    title_word: str,
    topic: str,
    hook: str,
    story_text: str,
    definition_text: str,
    model: str = DEFAULT_JUDGE_MODEL,
) -> JudgeScores:
    settings = load_settings()
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is missing in .env")

    rubric = load_rubric(channel_id)
    profile_path = PROFILES_DIR / f"{channel_id}.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8")) if profile_path.exists() else {}

    criteria_lines = "\n".join(
        f"- `{c['id']}` ({c['label']}): {c['description']}"
        for c in rubric.get("criteria", [])
    )
    openings = "\n".join(f"- {o}" for o in profile.get("openings", []))
    banned = ", ".join(profile.get("banned_phrases", []))

    client = OpenAI(api_key=settings.openai_api_key)
    resp = client.beta.chat.completions.parse(
        model=model,
        messages=[
            {
                "role": "system",
                "content": (
                    "Bạn là giám khảo rất nghiêm khắc chấm kịch bản video ngắn tiếng Việt.\n"
                    "Quy tắc chống chấm dễ dãi:\n"
                    "- Mức 3 là điểm bình thường cho bài ổn nhưng còn chung chung hoặc hơi 'AI'.\n"
                    "- Chỉ cho 4–5 khi kịch bản thật sự chạm cảm xúc, mộc mạc và không có lỗi liên kết.\n"
                    "- Nếu `hook` nêu một chi tiết giác quan/hình ảnh cụ thể mà `story_text` KHÔNG khai thác làm trọng tâm, chấm `hook_strength` tối đa 2.\n"
                    "- Nếu bài có hơi hướng văn mẫu bóng bẩy hoặc triết lý đóng gói sẵn, hạ mạnh `anti_slop` và `voice_match`.\n\n"
                    f"Tiêu chí:\n{criteria_lines}\n\n"
                    f"Tham khảo giọng mở bài chuẩn của kênh:\n{openings}\n\n"
                    f"Cụm từ cấm: {banned}"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Từ khóa cảm xúc: {title_word}\n"
                    f"Chủ đề: {topic}\n\n"
                    f"[HOOK]\n{hook}\n\n"
                    f"[STORY]\n{story_text}\n\n"
                    f"[DEFINITION]\n{definition_text}"
                ),
            },
        ],
        response_format=JudgeScores,
        temperature=0.1,
    )
    parsed = resp.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError("LLM judge returned empty scores")
    vals = [
        parsed.voice_match,
        parsed.hook_strength,
        parsed.specificity,
        parsed.anti_slop,
        parsed.definition_clarity,
    ]
    parsed.avg_score = round(sum(vals) / len(vals), 2)
    return parsed
