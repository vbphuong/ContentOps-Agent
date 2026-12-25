from __future__ import annotations

import json
import re
from typing import Any

from openai import OpenAI
from pydantic import BaseModel, Field

from src.config import PROFILES_DIR, ROOT_DIR, load_channel_config, load_settings
from src.knowledge.distill import load_base_rules
from src.knowledge.retrieval import retrieve_similar_documents


SKILLS_DIR = ROOT_DIR / "skills"
LEADING_TAG_RE = re.compile(r"^\s*\[[^\]]+\]\s*")


def _clean_hook_text(text: str) -> str:
    return LEADING_TAG_RE.sub("", text).strip()


class HookCandidate(BaseModel):
    text: str
    pattern_id: str = ""
    angle: str = ""


class HookWriterOutput(BaseModel):
    hooks: list[HookCandidate] = Field(default_factory=list)


class ScriptWriterOutput(BaseModel):
    title_word: str
    hook: str
    story_text: str
    definition_text: str
    format_id: str = ""
    claims_to_verify: list[str] = Field(default_factory=list)


class CaptionWriterOutput(BaseModel):
    title: str
    caption: str
    hashtags: list[str] = Field(default_factory=list)
    ai_disclosure_note: str = ""


def _load_skill(skill_name: str) -> dict[str, Any]:
    path = SKILLS_DIR / f"{skill_name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _load_channel_profile(channel_id: str) -> dict[str, Any]:
    path = PROFILES_DIR / f"{channel_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"Style profile not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _get_client() -> OpenAI:
    settings = load_settings()
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is missing in .env")
    return OpenAI(api_key=settings.openai_api_key)


def generate_hooks(
    channel_id: str,
    topic: str,
    use_style: bool = True,
) -> HookWriterOutput:
    skill = _load_skill("hook_writer")
    config = load_channel_config(channel_id)
    base_rules = load_base_rules()
    client = _get_client()

    if use_style:
        profile = _load_channel_profile(channel_id)
        style_block = (
            f"Giọng điệu: {', '.join(profile.get('tone', []))}\n"
            f"Mẫu mở đầu (openings):\n- " + "\n- ".join(profile.get("openings", [])) + "\n\n"
            f"Hook library (tham khảo cấu trúc, không chép nguyên văn, không in nhãn trong ngoặc vuông):\n"
            + "\n".join(
                f"- Mẫu: {h.get('pattern')} | Ví dụ: {h.get('example')}"
                for h in profile.get("hook_library", [])
            )
            + "\n\n"
            f"Cụm từ cấm: {', '.join(base_rules.get('basic_banned_phrases_vi', []) + profile.get('banned_phrases', []))}"
        )
    else:
        style_block = "Không dùng Style Profile. Hãy viết 3 câu mở đầu ngắn cho video YouTube Shorts."

    resp = client.beta.chat.completions.parse(
        model=skill.get("model", "gpt-4o-mini"),
        messages=[
            {
                "role": "system",
                "content": (
                    "Bạn là biên kịch mở đầu cho video ngắn tiếng Việt.\n"
                    + "\n".join(f"- {ins}" for ins in skill.get("instructions", []))
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Kênh: {config.id} ({config.platform})\n"
                    f"Chủ đề: {topic}\n\n"
                    f"{style_block}"
                ),
            },
        ],
        response_format=HookWriterOutput,
        temperature=0.7,
    )
    parsed = resp.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError("hook_writer returned empty output")
    for item in parsed.hooks:
        item.text = _clean_hook_text(item.text)
    return parsed


def generate_script(
    channel_id: str,
    topic: str,
    title_word: str = "",
    use_style: bool = True,
    top_k_examples: int = 2,
    insight: str = "",
    format_id: str = "",
    critic_feedback: str = "",
) -> ScriptWriterOutput:
    skill = _load_skill("script_writer")
    config = load_channel_config(channel_id)
    base_rules = load_base_rules()
    client = _get_client()

    include_en = config.voices.definition_include_english_word
    def_rule = (
        "Phần `definition_text` có thể nhắc từ tiếng Anh."
        if include_en
        else "Phần `definition_text` KHÔNG đọc từ tiếng Anh; viết thuần Việt 1–2 câu bắt đầu tự nhiên kiểu 'Đây là cảm giác...'."
    )

    if use_style:
        profile = _load_channel_profile(channel_id)
        try:
            similar_docs = retrieve_similar_documents(
                channel_id=channel_id,
                query=f"{title_word} {topic}",
                top_k=top_k_examples,
            )
        except Exception:
            similar_docs = []

        examples_text = "\n\n".join(
            f"--- Ví dụ gần nhất ({doc['topic']}) ---\n{doc['story_excerpt']}"
            for doc in similar_docs
        )
        hooks_text = "\n".join(
            f"- Mẫu: {h.get('pattern')} | Ví dụ: {h.get('example')}"
            for h in profile.get("hook_library", [])[:8]
        )
        formats_text = ", ".join(f.get("id", "") for f in profile.get("formats", []))
        banned = ", ".join(
            sorted(set(base_rules.get("basic_banned_phrases_vi", []) + profile.get("banned_phrases", [])))
        )

        system_prompt = (
            "Bạn là biên kịch chính của kênh video ngắn tiếng Việt.\n"
            + "\n".join(f"- {ins}" for ins in skill.get("instructions", []))
            + f"\n- {def_rule}\n"
            f"- Format pool có sẵn: {formats_text}.\n"
            f"- Cụm từ cấm tuyệt đối: {banned}."
        )
        insight_block = (
            f"\n### Insight gốc BẮT BUỘC của chủ kênh\n{insight.strip()}\n"
            "(Phải thể hiện tự nhiên, rõ ràng insight này trong phần kể chuyện `story_text`.)\n"
            if insight.strip()
            else ""
        )
        format_block = (
            f"\n### Format được chọn\n{format_id}\n"
            if format_id.strip()
            else ""
        )
        feedback_block = (
            f"\n### Góp ý cần sửa từ lần kiểm tra trước\n{critic_feedback.strip()}\n"
            "(Sửa triệt để các lỗi trên, giữ nguyên tinh thần insight gốc.)\n"
            if critic_feedback.strip()
            else ""
        )
        user_prompt = (
            f"Kênh: {config.id} | Niche: {config.niche}\n"
            f"Khán giả: {config.audience}\n"
            f"Từ khóa cảm xúc (title_word): {title_word}\n"
            f"Chủ đề: {topic}\n"
            f"{format_block}"
            f"{insight_block}"
            f"{feedback_block}\n"
            f"### Style Profile\n"
            f"- Tone: {', '.join(profile.get('tone', []))}\n"
            f"- Nhịp câu: {profile.get('sentence_rhythm', {}).get('summary', '')} "
            f"({profile.get('sentence_rhythm', {}).get('avg_sentence_length', '')})\n"
            f"- Xưng hô: {', '.join(profile.get('vocabulary', {}).get('pronouns', []))}\n"
            f"- Openings tham khảo:\n- " + "\n- ".join(profile.get("openings", [])) + "\n"
            f"- Endings tham khảo:\n- " + "\n- ".join(profile.get("endings", [])) + "\n\n"
            f"### Hook Library (học cấu trúc, KHÔNG chép nguyên văn)\n{hooks_text}\n\n"
            f"### Ví dụ liên quan từ corpus (học giọng kể, KHÔNG chép lại cốt truyện)\n{examples_text}\n\n"
            "Hãy viết 1 kịch bản hoàn chỉnh đúng giọng kênh."
        )
    else:
        system_prompt = (
            "Bạn là trợ lý viết kịch bản video ngắn YouTube Shorts bằng tiếng Việt.\n"
            f"- {def_rule}\n"
            "- Độ dài phần kể chuyện khoảng 240–360 từ."
        )
        user_prompt = (
            f"Từ khóa cảm xúc (title_word): {title_word}\n"
            f"Chủ đề: {topic}\n"
            "Hãy viết 1 kịch bản video ngắn gồm hook, story_text và definition_text."
        )

    resp = client.beta.chat.completions.parse(
        model=skill.get("model", "gpt-4o"),
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format=ScriptWriterOutput,
        temperature=0.65,
    )
    parsed = resp.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError("script_writer returned empty output")
    parsed.hook = _clean_hook_text(parsed.hook)
    parsed.story_text = _clean_hook_text(parsed.story_text)
    return parsed


def generate_caption(
    channel_id: str,
    title_word: str,
    story_text: str,
) -> CaptionWriterOutput:
    skill = _load_skill("caption_writer")
    config = load_channel_config(channel_id)
    base_rules = load_base_rules()
    client = _get_client()

    ai_note = base_rules.get("ai_disclosure_rules", {}).get("studio_setting", "")
    resp = client.beta.chat.completions.parse(
        model=skill.get("model", "gpt-4o-mini"),
        messages=[
            {
                "role": "system",
                "content": "\n".join(f"- {ins}" for ins in skill.get("instructions", [])),
            },
            {
                "role": "user",
                "content": (
                    f"Kênh: {config.id} ({config.platform})\n"
                    f"Từ khóa: {title_word}\n"
                    f"Nội dung video:\n{story_text}\n\n"
                    f"Nhắc công bố AI: {ai_note}"
                ),
            },
        ],
        response_format=CaptionWriterOutput,
        temperature=0.5,
    )
    if resp.choices[0].message.parsed is None:
        raise RuntimeError("caption_writer returned empty output")
    return resp.choices[0].message.parsed
