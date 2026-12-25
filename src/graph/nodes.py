from __future__ import annotations

import json
import uuid
from typing import Any

from langgraph.types import interrupt
from openai import OpenAI
from pydantic import BaseModel, Field
from sqlalchemy import select

from src.checks.anti_slop import check_anti_slop
from src.config import PROFILES_DIR, load_channel_config, load_settings
from src.db import VideoRecord, get_session_factory, init_db
from src.evals.judge import score_script_with_judge
from src.graph.state import ScriptPipelineState
from src.skills.runner import generate_script


MAX_ATTEMPTS = 3
PASS_AVG_SCORE = 3.5
PASS_HOOK_SCORE = 3


class IdeaCandidate(BaseModel):
    title_word: str = Field(
        description="Từ khóa cảm xúc GỐC bằng tiếng Anh/ngôn ngữ gốc (KHÔNG dịch sang tiếng Việt), ví dụ: Nostalgia, Sonder, Anemoia, Vellichor, Mono no aware, Fernweh, Limerence"
    )
    idea: str = Field(description="Tình huống đời thường cụ thể để kể chuyện (viết bằng tiếng Việt)")
    format_id: str = Field(description="Một format ID trong format pool của kênh")
    why_now: str = Field(description="Lý do ý tưởng này chạm cảm xúc khán giả (viết bằng tiếng Việt)")


class IdeationOutput(BaseModel):
    ideas: list[IdeaCandidate] = Field(min_length=4, max_length=4)


class InsightAndClaimsCheck(BaseModel):
    insight_present: bool = Field(
        description="Insight gốc của chủ kênh có thực sự xuất hiện rõ ràng trong phần kể chuyện không"
    )
    insight_explanation: str = Field(
        description="Giải thích ngắn gọn insight đã xuất hiện thế nào hoặc còn thiếu ở đâu"
    )
    claims_to_verify: list[str] = Field(
        default_factory=list,
        description="Danh sách các claim sự kiện/số liệu/trích dẫn cần người kiểm chứng trước khi đăng",
    )
    rewrite_instructions: str = Field(
        default="",
        description="Góp ý cụ thể để script_writer sửa lại nếu chưa đạt",
    )


def research_node(state: ScriptPipelineState) -> dict[str, Any]:
    channel_id = state["channel_id"]
    config = load_channel_config(channel_id)
    settings = load_settings()

    recent_ideas: list[str] = []
    if settings.database_url:
        try:
            init_db(settings.database_url)
            SessionLocal = get_session_factory(settings.database_url)
            with SessionLocal() as session:
                rows = (
                    session.execute(
                        select(VideoRecord.idea)
                        .where(VideoRecord.channel_id == channel_id)
                        .order_by(VideoRecord.created_at.desc())
                        .limit(10)
                    )
                    .scalars()
                    .all()
                )
                recent_ideas = [r for r in rows if r]
        except Exception:
            recent_ideas = []

    formats_str = ", ".join(config.formats) if config.formats else "tự do"
    notes = (
        f"Kênh: {config.id} ({config.platform}) | Niche: {config.niche}\n"
        f"Khán giả: {config.audience}\n"
        f"Formats khả dụng: {formats_str}\n"
        f"Đã có {len(recent_ideas)} video gần đây cần tránh trùng lặp."
    )
    return {
        "status": "researching",
        "recent_ideas": recent_ideas,
        "research_notes": notes,
        "max_attempts": state.get("max_attempts", MAX_ATTEMPTS),
        "attempts": state.get("attempts", 0),
        "error": "",
    }


def ideation_node(state: ScriptPipelineState) -> dict[str, Any]:
    channel_id = state["channel_id"]
    config = load_channel_config(channel_id)
    settings = load_settings()
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is missing in .env")

    profile_path = PROFILES_DIR / f"{channel_id}.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8")) if profile_path.exists() else {}
    all_formats = [f.get("id", "") for f in profile.get("formats", [])] or config.formats
    banned_n = config.anti_slop.ban_last_n_formats

    recent_formats: list[str] = []
    settings_db = load_settings()
    if settings_db.database_url and banned_n > 0:
        try:
            init_db(settings_db.database_url)
            SessionLocal = get_session_factory(settings_db.database_url)
            with SessionLocal() as session:
                recent_formats = [
                    f
                    for f in session.execute(
                        select(VideoRecord.format)
                        .where(VideoRecord.channel_id == channel_id)
                        .order_by(VideoRecord.created_at.desc())
                        .limit(banned_n)
                    )
                    .scalars()
                    .all()
                    if f
                ]
        except Exception:
            recent_formats = []

    allowed_formats = [f for f in all_formats if f not in recent_formats] or all_formats
    format_list = allowed_formats
    recent_text = "\n".join(f"- {r}" for r in state.get("recent_ideas", [])) or "(chưa có)"

    client = OpenAI(api_key=settings.openai_api_key)
    resp = client.beta.chat.completions.parse(
        model="gpt-4o-mini",
        messages=[
            {
                "role": "system",
                "content": (
                    "Bạn là biên tập viên đề xuất ý tưởng cho kênh video ngắn tiếng Việt.\n"
                    "Hãy đề xuất đúng 4 ý tưởng MỚI, đời thường, giàu cảm xúc, mỗi ý tưởng gắn với một format khác nhau trong format pool.\n"
                    "QUY TẮC BẮT BUỘC cho `title_word`:\n"
                    "- `title_word` là tên gọi cảm xúc/khái niệm GỐC (như Nostalgia, Sonder, Kenopsia, Anemoia, Saudade, Hiraeth, Mono no aware, Komorebi, Vellichor, Fernweh, Limerence, Chrysalism, Petrichor, Rückkehrunruhe, Liberosis, Opia, Onism...).\n"
                    "- TUYỆT ĐỐI KHÔNG dịch `title_word` sang tiếng Việt (đó là từ khóa chính hiện trên màn hình mở đầu).\n"
                    "- `idea` và `why_now` viết hoàn toàn bằng tiếng Việt tự nhiên, gần gũi với người trẻ.\n"
                    "- Không lặp lại các ý tưởng đã làm gần đây."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"{state.get('research_notes', '')}\n"
                    f"Format pool: {', '.join(format_list)}\n\n"
                    f"Các video gần đây:\n{recent_text}"
                ),
            },
        ],
        response_format=IdeationOutput,
        temperature=0.8,
    )
    parsed = resp.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError("Ideation returned empty output")
    return {
        "status": "idea_pending",
        "ideas": [i.model_dump() for i in parsed.ideas],
    }


def human_choose_idea_node(state: ScriptPipelineState) -> dict[str, Any]:
    decision = interrupt(
        {
            "step": "choose_idea",
            "channel_id": state["channel_id"],
            "ideas": state.get("ideas", []),
        }
    )
    idea = str(decision.get("idea", "")).strip()
    title_word = str(decision.get("title_word", "")).strip() or "Cảm xúc"
    fmt = str(decision.get("format", "")).strip()
    if not idea:
        raise ValueError("Ý tưởng không được để trống.")
    return {
        "status": "insight_needed",
        "idea": idea,
        "title_word": title_word,
        "format": fmt,
        "error": "",
    }


def human_enter_insight_node(state: ScriptPipelineState) -> dict[str, Any]:
    decision = interrupt(
        {
            "step": "enter_insight",
            "channel_id": state["channel_id"],
            "title_word": state.get("title_word", ""),
            "idea": state.get("idea", ""),
            "format": state.get("format", ""),
        }
    )
    insight = str(decision.get("insight", "")).strip()
    if not insight:
        # Block pipeline strictly when insight is empty
        return {
            "status": "insight_needed",
            "insight": "",
            "error": "Insight gốc là bắt buộc. Pipeline bị chặn khi insight trống.",
        }
    return {
        "status": "drafting",
        "insight": insight,
        "error": "",
    }


def script_node(state: ScriptPipelineState) -> dict[str, Any]:
    attempts = state.get("attempts", 0) + 1
    draft_obj = generate_script(
        channel_id=state["channel_id"],
        topic=state["idea"],
        title_word=state.get("title_word", ""),
        use_style=True,
        top_k_examples=2,
        insight=state.get("insight", ""),
        format_id=state.get("format", ""),
        critic_feedback=state.get("critic_feedback", ""),
    )
    return {
        "status": "drafting",
        "draft": draft_obj.model_dump(),
        "attempts": attempts,
    }


def _check_insight_and_claims(
    idea: str,
    insight: str,
    draft: dict[str, Any],
) -> InsightAndClaimsCheck:
    settings = load_settings()
    client = OpenAI(api_key=settings.openai_api_key)
    resp = client.beta.chat.completions.parse(
        model="gpt-4o-mini",
        messages=[
            {
                "role": "system",
                "content": (
                    "Bạn là biên tập viên kiểm tra kịch bản video ngắn.\n"
                    "1. Kiểm tra xem `insight gốc` của chủ kênh có thực sự xuất hiện và được truyền tải rõ trong `story_text` hay không.\n"
                    "2. Đánh dấu mọi claim sự kiện/số liệu/trích dẫn có thể cần người kiểm chứng.\n"
                    "3. Nếu thiếu insight hoặc lệch, viết góp ý sửa cụ thể ngắn gọn."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Ý tưởng: {idea}\n"
                    f"Insight gốc bắt buộc: {insight}\n\n"
                    f"[HOOK]\n{draft.get('hook', '')}\n\n"
                    f"[STORY]\n{draft.get('story_text', '')}\n\n"
                    f"[DEFINITION]\n{draft.get('definition_text', '')}"
                ),
            },
        ],
        response_format=InsightAndClaimsCheck,
        temperature=0.1,
    )
    parsed = resp.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError("Insight/claims check returned empty output")
    return parsed


def critic_node(state: ScriptPipelineState) -> dict[str, Any]:
    draft = state.get("draft", {})
    judge = score_script_with_judge(
        channel_id=state["channel_id"],
        title_word=state.get("title_word", ""),
        topic=state.get("idea", ""),
        hook=draft.get("hook", ""),
        story_text=draft.get("story_text", ""),
        definition_text=draft.get("definition_text", ""),
    )
    insight_check = _check_insight_and_claims(
        idea=state.get("idea", ""),
        insight=state.get("insight", ""),
        draft=draft,
    )

    scores = judge.model_dump()
    scores["insight_present"] = insight_check.insight_present
    scores["insight_explanation"] = insight_check.insight_explanation

    passed = (
        insight_check.insight_present
        and judge.avg_score >= PASS_AVG_SCORE
        and judge.hook_strength >= PASS_HOOK_SCORE
    )

    feedback_parts: list[str] = []
    if not insight_check.insight_present:
        feedback_parts.append(f"Thiếu insight gốc: {insight_check.insight_explanation}")
    if judge.hook_strength < PASS_HOOK_SCORE:
        feedback_parts.append(
            f"Hook yếu hoặc không liên kết với thân bài (điểm {judge.hook_strength}/5)."
        )
    if judge.avg_score < PASS_AVG_SCORE:
        feedback_parts.append(f"Điểm trung bình thấp ({judge.avg_score}/5): {judge.reasoning}")
    if insight_check.rewrite_instructions:
        feedback_parts.append(insight_check.rewrite_instructions)

    claims = sorted(
        set(list(draft.get("claims_to_verify", [])) + list(insight_check.claims_to_verify))
    )

    return {
        "scores": scores,
        "critic_passed": passed,
        "critic_feedback": "\n".join(feedback_parts) if not passed else "",
        "claims_to_verify": claims,
        "status": "script_review" if passed or state.get("attempts", 0) >= state.get("max_attempts", MAX_ATTEMPTS) else "drafting",
    }


def anti_slop_node(state: ScriptPipelineState) -> dict[str, Any]:
    draft = state.get("draft", {})
    result = check_anti_slop(
        channel_id=state["channel_id"],
        hook=draft.get("hook", ""),
        story_text=draft.get("story_text", ""),
        format_id=state.get("format", ""),
        scores=state.get("scores", {}),
        check_embedding=True,
    )
    existing_feedback = state.get("critic_feedback", "").strip()
    combined_feedback = existing_feedback
    if not result.passed:
        slop_note = "Lỗi Anti-Slop:\n- " + "\n- ".join(result.reasons)
        combined_feedback = f"{existing_feedback}\n\n{slop_note}".strip()

    overall_passed = bool(state.get("critic_passed")) and result.passed
    reached_limit = state.get("attempts", 0) >= state.get("max_attempts", MAX_ATTEMPTS)
    return {
        "anti_slop": result.model_dump(),
        "critic_passed": overall_passed,
        "critic_feedback": combined_feedback if not overall_passed else "",
        "status": "script_review" if overall_passed or reached_limit else "drafting",
    }


def human_review_node(state: ScriptPipelineState) -> dict[str, Any]:
    decision = interrupt(
        {
            "step": "review_script",
            "channel_id": state["channel_id"],
            "title_word": state.get("title_word", ""),
            "idea": state.get("idea", ""),
            "insight": state.get("insight", ""),
            "format": state.get("format", ""),
            "draft": state.get("draft", {}),
            "scores": state.get("scores", {}),
            "anti_slop": state.get("anti_slop", {}),
            "attempts": state.get("attempts", 0),
            "claims_to_verify": state.get("claims_to_verify", []),
        }
    )
    action = str(decision.get("action", "approve")).strip().lower()
    if action == "rewrite":
        auto_reasons = list((state.get("anti_slop") or {}).get("reasons", []))
        user_feedback = str(decision.get("feedback", "")).strip()
        parts: list[str] = []
        if user_feedback:
            parts.append(user_feedback)
        if auto_reasons:
            parts.append("Phải khắc phục triệt để các lỗi Anti-Slop sau (không lặp hook/cách diễn đạt/cấu trúc của video cũ):\n- " + "\n- ".join(auto_reasons))
        if not parts:
            parts.append("Hãy viết lại tự nhiên hơn, đổi hook mới hoàn toàn và bám sát insight gốc.")
        return {
            "status": "drafting",
            "approved": False,
            "critic_feedback": "\n\n".join(parts),
            "attempts": 0,
        }

    edited_draft = decision.get("draft") or state.get("draft", {})
    video_id = f"{state['channel_id']}:{uuid.uuid4().hex[:10]}"
    script_blob = (
        f"[HOOK]\n{edited_draft.get('hook', '')}\n\n"
        f"[STORY]\n{edited_draft.get('story_text', '')}\n\n"
        f"[DEFINITION]\n{edited_draft.get('definition_text', '')}"
    )

    settings = load_settings()
    if settings.database_url:
        init_db(settings.database_url)
        SessionLocal = get_session_factory(settings.database_url)
        with SessionLocal() as session:
            session.add(
                VideoRecord(
                    id=video_id,
                    channel_id=state["channel_id"],
                    idea=f"{state.get('title_word', '')} — {state.get('idea', '')}",
                    insight=state.get("insight", ""),
                    script=script_blob,
                    format=state.get("format", ""),
                    group="C",
                    status="ready",
                    url="",
                    cost=0.0,
                )
            )
            session.commit()

    return {
        "status": "ready",
        "approved": True,
        "draft": edited_draft,
        "video_id": video_id,
    }


def route_after_insight(state: ScriptPipelineState) -> str:
    if not state.get("insight", "").strip():
        return "enter_insight"
    return "script"


def route_after_anti_slop(state: ScriptPipelineState) -> str:
    if state.get("critic_passed"):
        return "review_script"
    if state.get("attempts", 0) >= state.get("max_attempts", MAX_ATTEMPTS):
        return "review_script"
    return "script"


def route_after_review(state: ScriptPipelineState) -> str:
    if state.get("approved"):
        return "done"
    return "script"
