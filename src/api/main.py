from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from src.checks.anti_slop import check_anti_slop
from src.config import DATA_DIR, PROFILES_DIR, ROOT_DIR, list_channel_ids, load_channel_config, load_settings
from src.db import DocumentRecord, StyleProfileRecord, VideoRecord, get_session_factory, init_db
from src.evals.run_eval import compute_eval_summary
from src.graph.pipeline import (
    get_pipeline_state,
    list_pipeline_runs,
    resume_pipeline,
    start_pipeline,
)
from src.knowledge.distill import load_base_rules, save_profile_version
from src.knowledge.retrieval import retrieve_similar_documents
from src.media.providers import normalize_audio_to_wav, probe_duration_sec
from src.media.render import render_video
from src.media.storyboard import (
    VideoStoryboard,
    generate_storyboard,
    load_storyboard,
    save_storyboard,
    video_output_dir,
)


EVALS_DIR = ROOT_DIR / "evals"


app = FastAPI(title="ContentOps-Agent API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class RetrieveRequest(BaseModel):
    query: str = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)


class BaseRulesPayload(BaseModel):
    rules: dict[str, Any]


def _get_session_local():
    settings = load_settings()
    if not settings.database_url:
        raise HTTPException(status_code=500, detail="DATABASE_URL is missing in .env")
    init_db(settings.database_url)
    return get_session_factory(settings.database_url)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "phase": "2"}


@app.get("/api/channels")
def list_channels() -> list[dict[str, Any]]:
    SessionLocal = _get_session_local()
    items: list[dict[str, Any]] = []
    with SessionLocal() as session:
        for channel_id in list_channel_ids():
            cfg = load_channel_config(channel_id)
            doc_count = session.execute(
                select(func.count(DocumentRecord.id)).where(
                    DocumentRecord.channel_id == channel_id
                )
            ).scalar() or 0
            embedded_count = session.execute(
                select(func.count(DocumentRecord.id)).where(
                    DocumentRecord.channel_id == channel_id,
                    DocumentRecord.embedding.is_not(None),
                )
            ).scalar() or 0
            latest_version = session.execute(
                select(func.max(StyleProfileRecord.version)).where(
                    StyleProfileRecord.channel_id == channel_id
                )
            ).scalar() or 0
            items.append(
                {
                    "id": cfg.id,
                    "niche": cfg.niche,
                    "audience": cfg.audience,
                    "platform": cfg.platform,
                    "formats": cfg.formats,
                    "max_cost_per_video_usd": cfg.max_cost_per_video_usd,
                    "doc_count": doc_count,
                    "embedded_count": embedded_count,
                    "latest_profile_version": latest_version,
                }
            )
    return items


@app.get("/api/base-rules")
def get_base_rules() -> dict[str, Any]:
    return load_base_rules()


@app.put("/api/base-rules")
def update_base_rules(payload: BaseRulesPayload) -> dict[str, Any]:
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    out_path = PROFILES_DIR / "base.json"
    out_path.write_text(
        json.dumps(payload.rules, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {"status": "saved", "path": str(out_path), "rules": payload.rules}


@app.get("/api/channels/{channel_id}/profile")
def get_latest_profile(channel_id: str) -> dict[str, Any]:
    SessionLocal = _get_session_local()
    with SessionLocal() as session:
        record = (
            session.execute(
                select(StyleProfileRecord)
                .where(StyleProfileRecord.channel_id == channel_id)
                .order_by(StyleProfileRecord.version.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        if record:
            return record.profile_json

    json_path = PROFILES_DIR / f"{channel_id}.json"
    if json_path.exists():
        return json.loads(json_path.read_text(encoding="utf-8"))

    raise HTTPException(status_code=404, detail=f"No style profile found for '{channel_id}'")


@app.get("/api/channels/{channel_id}/profiles")
def list_profile_versions(channel_id: str) -> list[dict[str, Any]]:
    SessionLocal = _get_session_local()
    with SessionLocal() as session:
        records = (
            session.execute(
                select(StyleProfileRecord)
                .where(StyleProfileRecord.channel_id == channel_id)
                .order_by(StyleProfileRecord.version.desc())
            )
            .scalars()
            .all()
        )
        return [
            {
                "id": rec.id,
                "version": rec.version,
                "note": (rec.profile_json or {}).get("note", ""),
                "model_used": (rec.profile_json or {}).get("model_used", ""),
                "updated_at": (rec.profile_json or {}).get("updated_at", rec.created_at.isoformat()),
                "format_count": len((rec.profile_json or {}).get("formats", [])),
                "hook_count": len((rec.profile_json or {}).get("hook_library", [])),
            }
            for rec in records
        ]


@app.get("/api/channels/{channel_id}/profiles/{version}")
def get_profile_version(channel_id: str, version: int) -> dict[str, Any]:
    SessionLocal = _get_session_local()
    with SessionLocal() as session:
        record = (
            session.execute(
                select(StyleProfileRecord).where(
                    StyleProfileRecord.channel_id == channel_id,
                    StyleProfileRecord.version == version,
                )
            )
            .scalars()
            .first()
        )
        if not record:
            raise HTTPException(status_code=404, detail=f"Profile version {version} not found")
        return record.profile_json


@app.put("/api/channels/{channel_id}/profile")
def save_edited_profile(channel_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        version, out_path = save_profile_version(
            channel_id=channel_id,
            profile_data=payload,
            sync_yaml_formats=True,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = json.loads(out_path.read_text(encoding="utf-8"))
    return {"status": "saved", "version": version, "profile": saved}


@app.get("/api/channels/{channel_id}/documents")
def list_channel_documents(channel_id: str) -> list[dict[str, Any]]:
    SessionLocal = _get_session_local()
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
        return [
            {
                "id": d.id,
                "type": d.type,
                "platform": d.platform,
                "date": d.date,
                "topic": d.topic,
                "story_text": d.story_text or d.text,
                "definition_text": d.definition_text or "",
                "has_embedding": d.embedding is not None,
            }
            for d in docs
        ]


@app.post("/api/channels/{channel_id}/retrieve")
def search_similar_documents(channel_id: str, payload: RetrieveRequest) -> dict[str, Any]:
    try:
        hits = retrieve_similar_documents(
            channel_id=channel_id,
            query=payload.query,
            top_k=payload.top_k,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"query": payload.query, "results": hits}


class EvalRatingPayload(BaseModel):
    topic_id: str
    winner: str = Field(pattern="^(a|b|tie)$")
    scores_a: dict[str, int] = Field(default_factory=dict)
    scores_b: dict[str, int] = Field(default_factory=dict)
    note: str = ""


@app.get("/api/channels/{channel_id}/eval")
def get_blind_eval(channel_id: str) -> dict[str, Any]:
    blind_path = EVALS_DIR / f"{channel_id}_blind_eval.json"
    rubric_path = EVALS_DIR / f"{channel_id}_rubric.json"
    ratings_path = EVALS_DIR / f"{channel_id}_human_ratings.json"

    if not blind_path.exists():
        return {"ready": False, "items": [], "rubric": {}, "ratings": {"pairs": {}}}

    blind_data = json.loads(blind_path.read_text(encoding="utf-8"))
    rubric_data = (
        json.loads(rubric_path.read_text(encoding="utf-8")) if rubric_path.exists() else {}
    )
    ratings_data = (
        json.loads(ratings_path.read_text(encoding="utf-8"))
        if ratings_path.exists()
        else {"pairs": {}}
    )
    return {
        "ready": True,
        "meta": {
            "topic_count": blind_data.get("topic_count", 0),
            "script_count": blind_data.get("script_count", 0),
            "writer_model": blind_data.get("writer_model", ""),
            "judge_model": blind_data.get("judge_model", ""),
            "generated_at": blind_data.get("generated_at", ""),
        },
        "items": blind_data.get("items", []),
        "rubric": rubric_data,
        "ratings": ratings_data,
    }


@app.put("/api/channels/{channel_id}/eval/rating")
def save_eval_rating(channel_id: str, payload: EvalRatingPayload) -> dict[str, Any]:
    ratings_path = EVALS_DIR / f"{channel_id}_human_ratings.json"
    if ratings_path.exists():
        ratings_data = json.loads(ratings_path.read_text(encoding="utf-8"))
    else:
        ratings_data = {"channel_id": channel_id, "pairs": {}}

    ratings_data.setdefault("pairs", {})[payload.topic_id] = {
        "winner": payload.winner,
        "scores_a": payload.scores_a,
        "scores_b": payload.scores_b,
        "note": payload.note,
    }
    ratings_path.write_text(
        json.dumps(ratings_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {"status": "saved", "rated_count": len(ratings_data["pairs"])}


@app.get("/api/channels/{channel_id}/eval/summary")
def get_eval_summary(channel_id: str) -> dict[str, Any]:
    return compute_eval_summary(channel_id)


class ResumePipelinePayload(BaseModel):
    payload: dict[str, Any]


@app.get("/api/channels/{channel_id}/pipeline/runs")
def api_list_pipeline_runs(channel_id: str) -> list[dict[str, Any]]:
    return list_pipeline_runs(channel_id=channel_id)


@app.post("/api/channels/{channel_id}/pipeline/start")
def api_start_pipeline(channel_id: str) -> dict[str, Any]:
    try:
        return start_pipeline(channel_id=channel_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/pipeline/{thread_id}")
def api_get_pipeline_state(thread_id: str) -> dict[str, Any]:
    try:
        return get_pipeline_state(thread_id=thread_id)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/pipeline/{thread_id}/resume")
def api_resume_pipeline(thread_id: str, body: ResumePipelinePayload) -> dict[str, Any]:
    try:
        return resume_pipeline(thread_id=thread_id, payload=body.payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class VideoUpdatePayload(BaseModel):
    idea: str | None = None
    insight: str | None = None
    script: str | None = None
    format: str | None = None
    status: str | None = None


@app.get("/api/channels/{channel_id}/videos")
def list_channel_videos(channel_id: str) -> list[dict[str, Any]]:
    SessionLocal = _get_session_local()
    with SessionLocal() as session:
        rows = (
            session.execute(
                select(VideoRecord)
                .where(VideoRecord.channel_id == channel_id)
                .order_by(VideoRecord.created_at.desc())
            )
            .scalars()
            .all()
        )
        return [
            {
                "id": v.id,
                "idea": v.idea,
                "insight": v.insight,
                "script": v.script,
                "format": v.format,
                "status": v.status,
                "created_at": v.created_at.isoformat(),
            }
            for v in rows
        ]


@app.put("/api/videos/{video_id}")
def update_video(video_id: str, body: VideoUpdatePayload) -> dict[str, Any]:
    SessionLocal = _get_session_local()
    with SessionLocal() as session:
        video = session.get(VideoRecord, video_id)
        if not video:
            raise HTTPException(status_code=404, detail=f"Video not found: {video_id}")
        if body.idea is not None:
            video.idea = body.idea
        if body.insight is not None:
            video.insight = body.insight
        if body.script is not None:
            video.script = body.script
        if body.format is not None:
            video.format = body.format
        if body.status is not None:
            video.status = body.status
        session.commit()
        session.refresh(video)
        return {
            "id": video.id,
            "idea": video.idea,
            "insight": video.insight,
            "script": video.script,
            "format": video.format,
            "status": video.status,
            "created_at": video.created_at.isoformat(),
        }


@app.delete("/api/videos/{video_id}")
def delete_video(video_id: str) -> dict[str, str]:
    SessionLocal = _get_session_local()
    with SessionLocal() as session:
        video = session.get(VideoRecord, video_id)
        if not video:
            raise HTTPException(status_code=404, detail=f"Video not found: {video_id}")
        session.delete(video)
        session.commit()
    return {"status": "deleted", "id": video_id}


class AntiSlopCheckPayload(BaseModel):
    hook: str = ""
    story_text: str = ""
    format_id: str = ""
    check_embedding: bool = True


@app.get("/api/channels/{channel_id}/anti-slop/config")
def get_anti_slop_config(channel_id: str) -> dict[str, Any]:
    cfg = load_channel_config(channel_id).anti_slop
    SessionLocal = _get_session_local()
    with SessionLocal() as session:
        recent_formats = [
            f
            for f in session.execute(
                select(VideoRecord.format)
                .where(VideoRecord.channel_id == channel_id)
                .order_by(VideoRecord.created_at.desc())
                .limit(cfg.ban_last_n_formats)
            )
            .scalars()
            .all()
            if f
        ]
    return {
        "thresholds": cfg.model_dump(),
        "recent_banned_formats": recent_formats,
    }


@app.post("/api/channels/{channel_id}/anti-slop/check")
def api_check_anti_slop(channel_id: str, body: AntiSlopCheckPayload) -> dict[str, Any]:
    try:
        result = check_anti_slop(
            channel_id=channel_id,
            hook=body.hook,
            story_text=body.story_text,
            format_id=body.format_id,
            check_embedding=body.check_embedding,
        )
        return result.model_dump()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class RenderVideoPayload(BaseModel):
    definition_voice: str = "definition_female"
    music_filename: str = ""
    burn_subtitles: bool = True
    narrator_mode: str = "upload"
    motion_mode: str = "ken_burns"
    consistent_character: bool = True


def _get_video_record(video_id: str) -> VideoRecord:
    SessionLocal = _get_session_local()
    with SessionLocal() as session:
        video = session.get(VideoRecord, video_id)
        if not video:
            raise HTTPException(status_code=404, detail=f"Video not found: {video_id}")
        return video


@app.get("/api/channels/{channel_id}/assets/music")
def list_music_assets(channel_id: str) -> list[str]:
    music_dir = DATA_DIR / channel_id / "assets" / "music"
    if not music_dir.exists():
        return []
    return sorted(
        p.name
        for p in music_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".mp3", ".wav", ".m4a", ".ogg"}
    )


@app.get("/api/videos/{video_id}/media")
def get_video_media(video_id: str) -> dict[str, Any]:
    video = _get_video_record(video_id)
    sb = load_storyboard(video.channel_id, video.id)
    out_dir = video_output_dir(video.channel_id, video.id)
    cap_path = out_dir / "caption.json"
    caption = json.loads(cap_path.read_text(encoding="utf-8")) if cap_path.exists() else {}
    mp4_exists = (out_dir / "output.mp4").exists()
    audio_exists = bool(sb and sb.narrator_audio_path and (ROOT_DIR / sb.narrator_audio_path).exists()) or bool(
        sb and sb.narrator_audio_path and __import__("pathlib").Path(sb.narrator_audio_path).exists()
    )
    return {
        "video": {
            "id": video.id,
            "channel_id": video.channel_id,
            "idea": video.idea,
            "format": video.format,
            "status": video.status,
            "cost": video.cost,
        },
        "storyboard": sb.model_dump() if sb else None,
        "has_narrator_audio": audio_exists,
        "has_output_mp4": mp4_exists,
        "caption": caption,
    }


@app.post("/api/videos/{video_id}/storyboard")
def api_generate_storyboard(video_id: str) -> dict[str, Any]:
    video = _get_video_record(video_id)
    try:
        sb = generate_storyboard(
            channel_id=video.channel_id,
            video_id=video.id,
            idea=video.idea,
            script_blob=video.script,
        )
        return sb.model_dump()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.put("/api/videos/{video_id}/storyboard")
def api_save_storyboard(video_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    video = _get_video_record(video_id)
    payload["video_id"] = video.id
    payload["channel_id"] = video.channel_id
    try:
        sb = VideoStoryboard.model_validate(payload)
        save_storyboard(sb)
        return sb.model_dump()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/videos/{video_id}/narrator-audio")
async def api_upload_narrator_audio(video_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    video = _get_video_record(video_id)
    sb = load_storyboard(video.channel_id, video.id)
    if sb is None:
        raise HTTPException(status_code=400, detail="Hãy tạo storyboard trước khi tải/ghi âm giọng đọc.")

    out_dir = video_output_dir(video.channel_id, video.id)
    suffix = (file.filename or "recording.webm").rsplit(".", 1)[-1].lower()
    if suffix not in {"webm", "wav", "mp3", "m4a", "ogg", "aac"}:
        suffix = "webm"
    raw_path = out_dir / f"narrator_raw.{suffix}"
    wav_path = out_dir / "narrator_saved.wav"

    raw_bytes = await file.read()
    raw_path.write_bytes(raw_bytes)
    try:
        normalize_audio_to_wav(raw_path, wav_path)
        dur = probe_duration_sec(wav_path)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Không xử lý được file âm thanh: {exc}") from exc

    sb.narrator_audio_path = str(wav_path)
    sb.narrator_duration_sec = dur
    save_storyboard(sb)
    return {"status": "saved", "duration_sec": dur, "path": str(wav_path)}


@app.get("/api/videos/{video_id}/narrator-audio")
def api_get_narrator_audio(video_id: str):
    video = _get_video_record(video_id)
    wav_path = video_output_dir(video.channel_id, video.id) / "narrator_saved.wav"
    if not wav_path.exists():
        raise HTTPException(status_code=404, detail="Chưa có bản ghi âm giọng đọc.")
    return FileResponse(str(wav_path), media_type="audio/wav", filename="narrator.wav")


@app.post("/api/videos/{video_id}/render")
def api_render_video(video_id: str, body: RenderVideoPayload) -> dict[str, Any]:
    video = _get_video_record(video_id)
    sb = load_storyboard(video.channel_id, video.id)
    if sb is None:
        raise HTTPException(status_code=400, detail="Chưa có storyboard.")
    try:
        report = render_video(
            sb=sb,
            definition_voice=body.definition_voice,
            music_filename=body.music_filename,
            burn_subtitles=body.burn_subtitles,
            narrator_mode=body.narrator_mode,
            motion_mode=body.motion_mode,
            consistent_character=body.consistent_character,
        )
        SessionLocal = _get_session_local()
        with SessionLocal() as session:
            rec = session.get(VideoRecord, video_id)
            if rec:
                rec.status = "video_review"
                rec.cost = float(report.get("estimated_cost_usd", 0.0))
                session.commit()
        return report
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/videos/{video_id}/output.mp4")
def api_get_output_mp4(video_id: str):
    video = _get_video_record(video_id)
    mp4_path = video_output_dir(video.channel_id, video.id) / "output.mp4"
    if not mp4_path.exists():
        raise HTTPException(status_code=404, detail="Chưa có file video đã dựng.")
    return FileResponse(str(mp4_path), media_type="video/mp4", filename=f"{video_id.replace(':', '_')}.mp4")
