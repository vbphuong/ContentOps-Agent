from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from src.config import DATA_DIR
from src.graph.nodes import (
    anti_slop_node,
    critic_node,
    human_choose_idea_node,
    human_enter_insight_node,
    human_review_node,
    ideation_node,
    research_node,
    route_after_anti_slop,
    route_after_insight,
    route_after_review,
    script_node,
)
from src.graph.state import ScriptPipelineState


CHECKPOINT_DB_PATH: Path = DATA_DIR / "langgraph_checkpoints.db"


def _ensure_checkpoint_db() -> sqlite3.Connection:
    CHECKPOINT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(CHECKPOINT_DB_PATH), check_same_thread=False)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS pipeline_runs (
            thread_id TEXT PRIMARY KEY,
            channel_id TEXT NOT NULL,
            title_word TEXT DEFAULT '',
            status TEXT DEFAULT 'started',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.commit()
    return conn


def _build_graph(checkpointer: SqliteSaver):
    builder = StateGraph(ScriptPipelineState)

    builder.add_node("research", research_node)
    builder.add_node("ideation", ideation_node)
    builder.add_node("choose_idea", human_choose_idea_node)
    builder.add_node("enter_insight", human_enter_insight_node)
    builder.add_node("script", script_node)
    builder.add_node("critic", critic_node)
    builder.add_node("anti_slop", anti_slop_node)
    builder.add_node("review_script", human_review_node)

    builder.add_edge(START, "research")
    builder.add_edge("research", "ideation")
    builder.add_edge("ideation", "choose_idea")
    builder.add_edge("choose_idea", "enter_insight")

    builder.add_conditional_edges(
        "enter_insight",
        route_after_insight,
        {"enter_insight": "enter_insight", "script": "script"},
    )
    builder.add_edge("script", "critic")
    builder.add_edge("critic", "anti_slop")
    builder.add_conditional_edges(
        "anti_slop",
        route_after_anti_slop,
        {"script": "script", "review_script": "review_script"},
    )
    builder.add_conditional_edges(
        "review_script",
        route_after_review,
        {"script": "script", "done": END},
    )

    return builder.compile(checkpointer=checkpointer)


def _format_snapshot(conn: sqlite3.Connection, graph, thread_id: str) -> dict[str, Any]:
    config = {"configurable": {"thread_id": thread_id}}
    snap = graph.get_state(config)
    values = dict(snap.values or {})

    pending: dict[str, Any] | None = None
    for task in snap.tasks or ():
        if task.interrupts:
            pending = task.interrupts[0].value
            break

    values["thread_id"] = thread_id
    values["pending_interrupt"] = pending

    conn.execute(
        """
        INSERT INTO pipeline_runs (thread_id, channel_id, title_word, status, updated_at)
        VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(thread_id) DO UPDATE SET
            title_word = excluded.title_word,
            status = excluded.status,
            updated_at = CURRENT_TIMESTAMP
        """,
        (
            thread_id,
            values.get("channel_id", ""),
            values.get("title_word", ""),
            values.get("status", "started"),
        ),
    )
    conn.commit()
    return values


def start_pipeline(channel_id: str) -> dict[str, Any]:
    conn = _ensure_checkpoint_db()
    try:
        saver = SqliteSaver(conn)
        graph = _build_graph(saver)
        thread_id = f"{channel_id}-{uuid.uuid4().hex[:8]}"
        config = {"configurable": {"thread_id": thread_id}}
        graph.invoke({"thread_id": thread_id, "channel_id": channel_id}, config=config)
        return _format_snapshot(conn, graph, thread_id)
    finally:
        conn.close()


def resume_pipeline(thread_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    conn = _ensure_checkpoint_db()
    try:
        saver = SqliteSaver(conn)
        graph = _build_graph(saver)
        config = {"configurable": {"thread_id": thread_id}}
        graph.invoke(Command(resume=payload), config=config)
        return _format_snapshot(conn, graph, thread_id)
    finally:
        conn.close()


def get_pipeline_state(thread_id: str) -> dict[str, Any]:
    conn = _ensure_checkpoint_db()
    try:
        saver = SqliteSaver(conn)
        graph = _build_graph(saver)
        return _format_snapshot(conn, graph, thread_id)
    finally:
        conn.close()


def list_pipeline_runs(channel_id: str | None = None) -> list[dict[str, Any]]:
    conn = _ensure_checkpoint_db()
    try:
        if channel_id:
            rows = conn.execute(
                """
                SELECT thread_id, channel_id, title_word, status, updated_at
                FROM pipeline_runs
                WHERE channel_id = ?
                ORDER BY updated_at DESC
                LIMIT 30
                """,
                (channel_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT thread_id, channel_id, title_word, status, updated_at
                FROM pipeline_runs
                ORDER BY updated_at DESC
                LIMIT 30
                """
            ).fetchall()
        return [
            {
                "thread_id": r[0],
                "channel_id": r[1],
                "title_word": r[2],
                "status": r[3],
                "updated_at": r[4],
            }
            for r in rows
        ]
    finally:
        conn.close()
