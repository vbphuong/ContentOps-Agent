from __future__ import annotations

import json
import math
import re
from difflib import SequenceMatcher
from typing import Any

from openai import OpenAI
from pydantic import BaseModel, Field
from sqlalchemy import select

from src.config import PROFILES_DIR, load_channel_config, load_settings
from src.db import VideoRecord, get_session_factory, init_db
from src.knowledge.distill import load_base_rules


TOKEN_RE = re.compile(r"\w+", re.UNICODE)
HOOK_SECTION_RE = re.compile(r"\[HOOK\]\s*(.*?)(?:\n\s*\[STORY\]|\Z)", re.DOTALL | re.IGNORECASE)
STORY_SECTION_RE = re.compile(r"\[STORY\]\s*(.*?)(?:\n\s*\[DEFINITION\]|\Z)", re.DOTALL | re.IGNORECASE)


class AntiSlopResult(BaseModel):
    passed: bool
    reasons: list[str] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    thresholds: dict[str, Any] = Field(default_factory=dict)
    recent_banned_formats: list[str] = Field(default_factory=list)
    matched_video_id: str = ""


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in TOKEN_RE.findall(text or "")]


def _ngrams(tokens: list[str], n: int = 3) -> set[tuple[str, ...]]:
    if len(tokens) < n:
        return set()
    return {tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}


def compute_ngram_overlap(text_a: str, text_b: str, n: int = 3) -> float:
    ga = _ngrams(_tokenize(text_a), n=n)
    gb = _ngrams(_tokenize(text_b), n=n)
    if not ga or not gb:
        return 0.0
    inter = len(ga & gb)
    return round(inter / min(len(ga), len(gb)), 4)


def compute_hook_similarity(hook_a: str, hook_b: str) -> float:
    ta = _tokenize(hook_a)
    tb = _tokenize(hook_b)
    if not ta or not tb:
        return 0.0
    set_a, set_b = set(ta), set(tb)
    jaccard = len(set_a & set_b) / max(1, len(set_a | set_b))
    seq = SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio()
    return round(max(jaccard, seq), 4)


def _extract_section(script_blob: str, pattern: re.Pattern[str]) -> str:
    match = pattern.search(script_blob or "")
    return match.group(1).strip() if match else ""


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    na = math.sqrt(sum(a * a for a in vec_a))
    nb = math.sqrt(sum(b * b for b in vec_b))
    if na == 0 or nb == 0:
        return 0.0
    return round(dot / (na * nb), 4)


def _load_recent_videos(channel_id: str, limit: int = 20) -> list[VideoRecord]:
    settings = load_settings()
    if not settings.database_url:
        return []
    init_db(settings.database_url)
    SessionLocal = get_session_factory(settings.database_url)
    with SessionLocal() as session:
        return (
            session.execute(
                select(VideoRecord)
                .where(VideoRecord.channel_id == channel_id)
                .order_by(VideoRecord.created_at.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )


def _find_banned_phrases(channel_id: str, text: str) -> list[str]:
    base_rules = load_base_rules()
    profile_path = PROFILES_DIR / f"{channel_id}.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8")) if profile_path.exists() else {}
    phrases = sorted(
        set(
            list(base_rules.get("basic_banned_phrases_vi", []))
            + list(profile.get("banned_phrases", []))
        )
    )
    lower = (text or "").lower()
    return [p for p in phrases if p and p.lower() in lower]


def check_anti_slop(
    channel_id: str,
    hook: str,
    story_text: str,
    format_id: str = "",
    scores: dict[str, Any] | None = None,
    check_embedding: bool = True,
    exclude_video_id: str = "",
) -> AntiSlopResult:
    cfg = load_channel_config(channel_id).anti_slop
    videos = [v for v in _load_recent_videos(channel_id, limit=25) if v.id != exclude_video_id]

    recent_banned_formats = [
        v.format for v in videos[: cfg.ban_last_n_formats] if v.format
    ]

    reasons: list[str] = []
    max_ngram = 0.0
    max_hook = 0.0
    max_emb = 0.0
    matched_video_id = ""

    # 1. Format rotation check
    if format_id and format_id in recent_banned_formats:
        reasons.append(
            f"Lặp format '{format_id}' đã dùng trong {cfg.ban_last_n_formats} video gần nhất."
        )

    # 2. Banned phrases check
    full_text = f"{hook}\n{story_text}".strip()
    banned_hits = _find_banned_phrases(channel_id, full_text)
    if banned_hits:
        reasons.append(f"Chứa cụm từ cấm / sáo rỗng: {', '.join(banned_hits)}.")

    # 3. Lexical n-gram & hook overlap against prior channel videos
    for v in videos:
        old_hook = _extract_section(v.script, HOOK_SECTION_RE)
        old_story = _extract_section(v.script, STORY_SECTION_RE) or v.script

        ngram_ratio = compute_ngram_overlap(story_text, old_story, n=3)
        if ngram_ratio > max_ngram:
            max_ngram = ngram_ratio
            if ngram_ratio > cfg.max_ngram_overlap:
                matched_video_id = v.id

        hook_sim = compute_hook_similarity(hook, old_hook)
        if hook_sim > max_hook:
            max_hook = hook_sim
            if hook_sim > cfg.max_hook_similarity:
                matched_video_id = v.id

    if max_ngram > cfg.max_ngram_overlap:
        reasons.append(
            f"Tỷ lệ trùng 3-gram quá cao ({max_ngram:.1%} > {cfg.max_ngram_overlap:.0%}) so với video cũ."
        )
    if max_hook > cfg.max_hook_similarity:
        reasons.append(
            f"Hook quá giống video cũ ({max_hook:.1%} > {cfg.max_hook_similarity:.0%})."
        )

    # 4. Embedding cosine similarity check (OpenAI text-embedding-3-small)
    settings = load_settings()
    if check_embedding and videos and settings.openai_api_key and full_text:
        try:
            client = OpenAI(api_key=settings.openai_api_key)
            compare_videos = videos[:12]
            inputs = [full_text] + [
                f"{_extract_section(v.script, HOOK_SECTION_RE)}\n{_extract_section(v.script, STORY_SECTION_RE) or v.script}".strip()
                for v in compare_videos
            ]
            resp = client.embeddings.create(model="text-embedding-3-small", input=inputs)
            target_vec = resp.data[0].embedding
            for v, item in zip(compare_videos, resp.data[1:]):
                sim = _cosine_similarity(target_vec, item.embedding)
                if sim > max_emb:
                    max_emb = sim
                    if sim > cfg.max_embedding_similarity:
                        matched_video_id = v.id
            if max_emb > cfg.max_embedding_similarity:
                reasons.append(
                    f"Độ tương đồng ngữ nghĩa quá cao ({max_emb:.1%} > {cfg.max_embedding_similarity:.0%}) với video cũ."
                )
        except Exception as exc:
            reasons.append(f"Không kiểm tra được embedding similarity: {exc}")

    # 5. Judge specificity & anti-slop scores (when provided by critic_node)
    if isinstance(scores, dict):
        spec_score = scores.get("specificity")
        slop_score = scores.get("anti_slop")
        if isinstance(spec_score, (int, float)) and spec_score < cfg.min_specificity_score:
            reasons.append(
                f"Điểm chi tiết cụ thể (specificity) thấp ({spec_score}/5 < {cfg.min_specificity_score})."
            )
        if isinstance(slop_score, (int, float)) and slop_score < cfg.min_anti_slop_score:
            reasons.append(
                f"Điểm chống sáo rỗng (anti_slop) thấp ({slop_score}/5 < {cfg.min_anti_slop_score})."
            )

    return AntiSlopResult(
        passed=len(reasons) == 0,
        reasons=reasons,
        metrics={
            "max_embedding_similarity": max_emb,
            "max_ngram_overlap": max_ngram,
            "max_hook_similarity": max_hook,
            "banned_phrase_hits": banned_hits,
            "compared_video_count": len(videos),
        },
        thresholds=cfg.model_dump(),
        recent_banned_formats=recent_banned_formats,
        matched_video_id=matched_video_id,
    )
