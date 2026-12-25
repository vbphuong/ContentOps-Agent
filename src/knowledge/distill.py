from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from openai import OpenAI
from sqlalchemy import func, select

from src.config import (
    PROFILES_DIR,
    load_channel_config,
    load_settings,
    update_channel_formats,
)
from src.db import DocumentRecord, StyleProfileRecord, get_session_factory, init_db
from src.knowledge.schemas import ChannelStyleProfile, ExtractedChannelProfile


DEFAULT_DISTILL_MODEL = "gpt-4o-mini"


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_base_rules() -> dict:
    base_path = PROFILES_DIR / "base.json"
    if not base_path.exists():
        return {}
    return json.loads(base_path.read_text(encoding="utf-8"))


def save_profile_version(
    channel_id: str,
    profile_data: dict,
    sync_yaml_formats: bool = True,
) -> tuple[int, Path]:
    """Persist a new version of a channel Style Profile to DB and JSON file."""
    settings = load_settings()
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is missing in .env")

    init_db(settings.database_url)
    SessionLocal = get_session_factory(settings.database_url)

    with SessionLocal() as session:
        current_max = session.execute(
            select(func.max(StyleProfileRecord.version)).where(
                StyleProfileRecord.channel_id == channel_id
            )
        ).scalar()
        next_version = (current_max or 0) + 1

        payload = dict(profile_data)
        payload["channel_id"] = channel_id
        payload["version"] = next_version
        payload["updated_at"] = _utcnow_iso()

        validated = ChannelStyleProfile.model_validate(payload)
        record_id = f"{channel_id}:v{next_version}"

        session.add(
            StyleProfileRecord(
                id=record_id,
                channel_id=channel_id,
                version=next_version,
                profile_json=validated.model_dump(),
            )
        )
        session.commit()

    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    out_path = PROFILES_DIR / f"{channel_id}.json"
    out_path.write_text(
        json.dumps(validated.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if sync_yaml_formats and validated.formats:
        format_ids = [fmt.id for fmt in validated.formats if fmt.id]
        if format_ids:
            update_channel_formats(channel_id, format_ids)

    return next_version, out_path


def _build_corpus_prompt(docs: list[DocumentRecord], max_chars: int = 45000) -> str:
    blocks: list[str] = []
    used = 0
    for idx, doc in enumerate(docs, start=1):
        story = (doc.story_text or doc.text).strip()
        block = f"### Mẫu {idx} [{doc.type}] — {doc.topic}\n{story}"
        if used + len(block) > max_chars:
            break
        blocks.append(block)
        used += len(block)
    return "\n\n".join(blocks)


def distill_channel_profile(
    channel_id: str,
    model: str = DEFAULT_DISTILL_MODEL,
) -> ChannelStyleProfile:
    settings = load_settings()
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is missing in .env")
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is missing in .env")

    config = load_channel_config(channel_id)
    base_rules = load_base_rules()

    init_db(settings.database_url)
    SessionLocal = get_session_factory(settings.database_url)

    with SessionLocal() as session:
        docs = (
            session.execute(
                select(DocumentRecord)
                .where(DocumentRecord.channel_id == channel_id)
                .order_by(DocumentRecord.id.asc())
            )
            .scalars()
            .all()
        )

    if not docs:
        raise RuntimeError(f"No documents found in DB for channel '{channel_id}'. Run ingest first.")

    corpus_text = _build_corpus_prompt(docs)
    base_banned = ", ".join(base_rules.get("basic_banned_phrases_vi", []))

    system_prompt = (
        "Bạn là chuyên gia phân tích giọng văn (brand voice) cho video ngắn tiếng Việt.\n"
        "Hãy trích xuất Style Profile trung thực từ corpus thực tế của chủ kênh.\n"
        "Quy tắc quan trọng:\n"
        "- Giữ đúng giọng tự nhiên của tác giả, không làm văn bóng bẩy kiểu AI.\n"
        "- Không bịa ví dụ không xuất phát từ tinh thần corpus.\n"
        "- Tạo `hook_library` gồm 10-12 mẫu hook mở đầu 1-3 giây đa dạng.\n"
        "- Tạo `formats` gồm 8-10 cấu trúc kể chuyện khác nhau (ID dạng snake_case tiếng Việt không dấu).\n"
        f"- Lớp quy tắc chung đã cấm sẵn các cụm: {base_banned}. "
        "Ở `banned_phrases`, hãy bổ sung các cụm lệch giọng RIÊNG cho kênh này."
    )

    user_prompt = (
        f"Kênh: {config.id}\n"
        f"Niche: {config.niche}\n"
        f"Khán giả: {config.audience}\n"
        f"Nền tảng: {config.platform}\n"
        f"Số tài liệu gốc: {len(docs)}\n\n"
        "Dưới đây là phần kể chuyện đã tách [DEFINITION] từ corpus:\n\n"
        f"{corpus_text}"
    )

    client = OpenAI(api_key=settings.openai_api_key)
    response = client.beta.chat.completions.parse(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format=ExtractedChannelProfile,
        temperature=0.3,
    )

    parsed = response.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError("OpenAI returned empty parsed Style Profile.")

    profile = ChannelStyleProfile(
        channel_id=channel_id,
        version=1,
        model_used=model,
        source_doc_count=len(docs),
        note="Trích xuất tự động từ corpus Phase 2",
        updated_at=_utcnow_iso(),
        **parsed.model_dump(),
    )
    version, out_path = save_profile_version(
        channel_id=channel_id,
        profile_data=profile.model_dump(),
        sync_yaml_formats=True,
    )
    profile.version = version
    print(f"Saved Style Profile v{version} for '{channel_id}' -> {out_path}")
    print(
        f"Extracted: {len(profile.tone)} tones, "
        f"{len(profile.examples)} examples, "
        f"{len(profile.hook_library)} hooks, "
        f"{len(profile.formats)} formats"
    )
    return profile


def main() -> None:
    parser = argparse.ArgumentParser(description="Distill channel Style Profile from corpus.")
    parser.add_argument("--channel", required=True, help="Channel ID")
    parser.add_argument("--model", default=DEFAULT_DISTILL_MODEL, help="OpenAI model name")
    args = parser.parse_args()
    distill_channel_profile(channel_id=args.channel, model=args.model)


if __name__ == "__main__":
    main()
