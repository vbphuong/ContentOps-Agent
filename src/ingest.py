from __future__ import annotations

import argparse
from collections import Counter

from src.config import DATA_DIR, load_channel_config, load_settings
from src.db import ChannelRecord, DocumentRecord, get_session_factory, init_db
from src.knowledge.corpus import load_corpus_documents


def run_ingest(channel_id: str, dry_run: bool = False) -> None:
    config = load_channel_config(channel_id)
    corpus_dir = DATA_DIR / channel_id / "corpus"
    docs = load_corpus_documents(channel_id, corpus_dir)

    type_counts = Counter(d.doc_type for d in docs)
    total_chars = sum(d.char_count for d in docs)
    avg_chars = total_chars // len(docs) if docs else 0

    print(f"Channel: {config.id} ({config.platform})")
    print(f"Niche: {config.niche}")
    print(f"Max cost/video: ${config.max_cost_per_video_usd:.2f}")
    print(f"Corpus docs: {len(docs)} | avg chars: {avg_chars} | types: {dict(type_counts)}")

    if dry_run:
        print("Dry run complete (no database writes).")
        return

    settings = load_settings()
    if not settings.database_url:
        raise SystemExit("ERROR: DATABASE_URL is missing in .env")

    init_db(settings.database_url)
    SessionLocal = get_session_factory(settings.database_url)

    with SessionLocal() as session:
        session.merge(
            ChannelRecord(
                id=config.id,
                niche=config.niche,
                persona=config.audience,
                platform=config.platform,
                config=config.raw_config(),
            )
        )
        for doc in docs:
            session.merge(
                DocumentRecord(
                    id=doc.id,
                    channel_id=doc.channel_id,
                    type=doc.doc_type,
                    platform=doc.platform,
                    date=doc.date,
                    topic=doc.topic,
                    text=doc.text,
                    story_text=doc.story_text,
                    definition_text=doc.definition_text,
                    content_hash=doc.content_hash,
                )
            )
        session.commit()

    print(f"Ingested channel '{config.id}' and {len(docs)} documents into database.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Load channel config and ingest corpus into DB.")
    parser.add_argument("--channel", required=True, help="Channel ID matching channels/<id>.yaml")
    parser.add_argument("--dry-run", action="store_true", help="Validate config and corpus without DB write")
    args = parser.parse_args()
    run_ingest(channel_id=args.channel, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
