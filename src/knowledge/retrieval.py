from __future__ import annotations

import argparse

from openai import OpenAI
from sqlalchemy import select

from src.config import load_settings
from src.db import DocumentRecord, get_session_factory, init_db


DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
BATCH_SIZE = 25


def _doc_text_for_embedding(doc: DocumentRecord) -> str:
    story = (doc.story_text or doc.text).strip()
    return f"Chủ đề: {doc.topic}\n\n{story}"


def embed_channel_documents(
    channel_id: str,
    force: bool = False,
    model: str = DEFAULT_EMBEDDING_MODEL,
) -> int:
    settings = load_settings()
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is missing in .env")
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is missing in .env")

    init_db(settings.database_url)
    SessionLocal = get_session_factory(settings.database_url)
    client = OpenAI(api_key=settings.openai_api_key)

    with SessionLocal() as session:
        stmt = (
            select(DocumentRecord)
            .where(DocumentRecord.channel_id == channel_id)
            .order_by(DocumentRecord.id.asc())
        )
        if not force:
            stmt = stmt.where(DocumentRecord.embedding.is_(None))
        docs = session.execute(stmt).scalars().all()

        if not docs:
            print(f"All documents for '{channel_id}' already have embeddings.")
            return 0

        total_embedded = 0
        for start in range(0, len(docs), BATCH_SIZE):
            batch = docs[start : start + BATCH_SIZE]
            inputs = [_doc_text_for_embedding(doc) for doc in batch]
            resp = client.embeddings.create(model=model, input=inputs)
            for doc, item in zip(batch, resp.data):
                doc.embedding = item.embedding
            session.commit()
            total_embedded += len(batch)
            print(f"Embedded {total_embedded}/{len(docs)} documents for '{channel_id}'...")

    return total_embedded


def retrieve_similar_documents(
    channel_id: str,
    query: str,
    top_k: int = 5,
    model: str = DEFAULT_EMBEDDING_MODEL,
) -> list[dict]:
    settings = load_settings()
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is missing in .env")
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is missing in .env")

    client = OpenAI(api_key=settings.openai_api_key)
    query_vec = client.embeddings.create(model=model, input=[query]).data[0].embedding

    init_db(settings.database_url)
    SessionLocal = get_session_factory(settings.database_url)

    distance = DocumentRecord.embedding.cosine_distance(query_vec).label("distance")
    with SessionLocal() as session:
        rows = session.execute(
            select(DocumentRecord, distance)
            .where(
                DocumentRecord.channel_id == channel_id,
                DocumentRecord.embedding.is_not(None),
            )
            .order_by(distance.asc())
            .limit(top_k)
        ).all()

    results: list[dict] = []
    for doc, dist in rows:
        similarity = max(0.0, min(1.0, 1.0 - float(dist)))
        results.append(
            {
                "id": doc.id,
                "topic": doc.topic,
                "type": doc.type,
                "similarity": round(similarity, 4),
                "story_excerpt": (doc.story_text or doc.text)[:280],
                "definition_text": doc.definition_text,
            }
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate embeddings and search corpus.")
    parser.add_argument("--channel", required=True, help="Channel ID")
    parser.add_argument("--embed", action="store_true", help="Compute and store embeddings")
    parser.add_argument("--force", action="store_true", help="Re-embed all documents")
    parser.add_argument("--query", default="", help="Query text for similarity search")
    parser.add_argument("--top-k", type=int, default=5, help="Number of results to return")
    args = parser.parse_args()

    if args.embed:
        embed_channel_documents(channel_id=args.channel, force=args.force)

    if args.query:
        hits = retrieve_similar_documents(
            channel_id=args.channel,
            query=args.query,
            top_k=args.top_k,
        )
        print(f"\nTop {len(hits)} matches for '{args.query}':")
        for hit in hits:
            print(f"- [{hit['similarity']:.3f}] {hit['id']} | {hit['topic']}")


if __name__ == "__main__":
    main()
