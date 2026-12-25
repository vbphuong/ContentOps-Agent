from __future__ import annotations

from typing import Any, TypedDict


class ScriptPipelineState(TypedDict, total=False):
    thread_id: str
    channel_id: str
    status: str
    research_notes: str
    recent_ideas: list[str]
    ideas: list[dict[str, Any]]
    idea: str
    title_word: str
    format: str
    insight: str
    draft: dict[str, Any]
    scores: dict[str, Any]
    critic_passed: bool
    critic_feedback: str
    anti_slop: dict[str, Any]
    claims_to_verify: list[str]
    attempts: int
    max_attempts: int
    approved: bool
    video_id: str
    pending_interrupt: dict[str, Any] | None
    error: str
