from __future__ import annotations

import hashlib
import re
from pathlib import Path

from pydantic import BaseModel


FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n(.*)\Z", re.DOTALL)
DEFINITION_SPLIT_RE = re.compile(r"\n\s*\[DEFINITION\]\s*\n?", re.IGNORECASE)
INLINE_SPACE_RE = re.compile(r"[ \t\u00a0]+")
MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


class CorpusDocument(BaseModel):
    id: str
    channel_id: str
    filename: str
    doc_type: str = "note"
    platform: str = ""
    date: str = ""
    topic: str = ""
    text: str
    story_text: str = ""
    definition_text: str = ""
    char_count: int
    word_count: int
    content_hash: str


def normalize_text(raw: str) -> str:
    """Normalize line endings and redundant whitespace while keeping voice intact."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    lines = [INLINE_SPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    joined = "\n".join(lines).strip()
    return MULTI_NEWLINE_RE.sub("\n\n", joined)


def split_story_and_definition(body: str) -> tuple[str, str]:
    """Split a corpus body into (story_text, definition_text) using [DEFINITION] marker."""
    cleaned = normalize_text(body)
    parts = DEFINITION_SPLIT_RE.split(cleaned, maxsplit=1)
    if len(parts) == 2:
        story = normalize_text(parts[0])
        definition = normalize_text(parts[1])
        return story, definition
    return cleaned, ""


def _parse_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    match = FRONTMATTER_RE.match(raw)
    if not match:
        return {}, raw.strip()
    meta_block, body = match.group(1), match.group(2).strip()
    meta: dict[str, str] = {}
    for line in meta_block.splitlines():
        clean = line.split("#", 1)[0].strip()
        if not clean or ":" not in clean:
            continue
        key, val = clean.split(":", 1)
        meta[key.strip()] = val.strip().strip('"').strip("'")
    return meta, body


def load_corpus_documents(channel_id: str, corpus_dir: Path) -> list[CorpusDocument]:
    if not corpus_dir.exists():
        raise FileNotFoundError(f"Corpus directory not found: {corpus_dir}")

    docs: list[CorpusDocument] = []
    for path in sorted(corpus_dir.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        meta, raw_body = _parse_frontmatter(raw)
        if not raw_body:
            continue
        body = normalize_text(raw_body)
        story_text, definition_text = split_story_and_definition(raw_body)
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
        doc_id = f"{channel_id}:{path.stem}"
        docs.append(
            CorpusDocument(
                id=doc_id,
                channel_id=channel_id,
                filename=path.name,
                doc_type=meta.get("type", "note"),
                platform=meta.get("platform", ""),
                date=meta.get("date", ""),
                topic=meta.get("topic", path.stem),
                text=body,
                story_text=story_text,
                definition_text=definition_text,
                char_count=len(body),
                word_count=len(body.split()),
                content_hash=digest,
            )
        )
    return docs
