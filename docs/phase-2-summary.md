# Tổng kết Phase 2: Knowledge Layer (ContentOps-Agent)

Tài liệu này ghi lại cấu trúc, quyết định thiết kế, mã nguồn và kết quả kiểm tra của **Phase 2** theo [content-ops-agent-build-plan.md](../content-ops-agent-build-plan.md).

## 1. Các quyết định đã chốt
- **Làm sạch corpus:** tách riêng phần kể (`story_text`) và phần định nghĩa `[DEFINITION]` (`definition_text`), chỉ chuẩn hóa khoảng trắng/xuống dòng.
- **Model & provider:** OpenAI `gpt-4o-mini` để trích Style Profile / `hook_library` / `formats`; `text-embedding-3-small` (`1536` chiều) cho embedding.
- **Vector DB:** chuyển cột `documents.embedding` sang `pgvector` `Vector(1536)` để truy vấn cosine trực tiếp bằng SQL.
- **Cấu trúc lưu trữ:** gộp `hook_library` và `formats` trong `profiles/<channel_id>.json`, đồng thời đồng bộ danh sách ID `formats` vào `channels/<channel_id>.yaml`.
- **Giao diện:** FastAPI (`src/api/`) + ReactJS Studio (`ui/app/`) + khung NextJS Landing Page (`ui/landing/`).

## 2. File & mã nguồn đã tạo/cập nhật
- [profiles/base.json](../profiles/base.json): quy tắc chung mọi kênh (không bịa, cụm sáo rỗng tiếng Việt, bản quyền, công bố nội dung AI YouTube Shorts).
- [profiles/sketch_feelings.json](../profiles/sketch_feelings.json): Style Profile `v1` (`8` tone, `3` ví dụ, `12` hooks, `8` formats).
- [channels/sketch_feelings.yaml](../channels/sketch_feelings.yaml): đã đồng bộ 8 format ID.
- [src/knowledge/corpus.py](../src/knowledge/corpus.py): thêm `normalize_text()` và `split_story_and_definition()`.
- [src/knowledge/schemas.py](../src/knowledge/schemas.py): schema Pydantic cho Style Profile, `HookItem`, `VideoFormat`.
- [src/knowledge/distill.py](../src/knowledge/distill.py): CLI trích xuất profile bằng OpenAI và lưu phiên bản vào DB + JSON + YAML.
- [src/knowledge/retrieval.py](../src/knowledge/retrieval.py): CLI tạo embedding `text-embedding-3-small` và truy xuất cosine similarity qua `pgvector`.
- [src/db.py](../src/db.py): thêm `story_text`, `definition_text`, migrate `embedding` sang `Vector(1536)`.
- [src/api/main.py](../src/api/main.py): FastAPI endpoints cho channels, `base.json`, profile versioning, documents và retrieval.
- [ui/app/](../ui/app/): ReactJS (Vite) Studio để chỉnh sửa Style Profile, Hook Library, Format Pool, `base.json`, thử truy xuất `pgvector` và xem lịch sử phiên bản.
- [ui/landing/](../ui/landing/): khung NextJS App Router landing page giới thiệu ContentOps-Agent.

## 3. Kết quả kiểm tra thực tế
- **Corpus split:** `50/50` bài của `sketch_feelings` tách thành công `story_text` và `definition_text`.
- **Ingest PostgreSQL:** đã migrate schema và nạp `50` tài liệu sạch vào DB.
- **Distill Style Profile:** trích xuất thành công `sketch_feelings:v1` (`8` tones, `3` examples, `12` hooks, `8` formats).
- **Embeddings & pgvector:** tạo embedding cho `50/50` tài liệu. Test truy vấn `"cảm giác nhớ quá khứ không quay lại được"` trả top 3:
  - `0.610` — `01_nostalgia`
  - `0.594` — `05_saudade`
  - `0.555` — `06_hiraeth`
- **FastAPI:** kiểm tra `/api/health`, `/api/channels`, `/api/base-rules`, `/api/channels/sketch_feelings/profiles`, `/api/channels/sketch_feelings/documents` đều trả kết quả hợp lệ.

## 4. Cách chạy local
```bash
# 1. Backend API (port 8000)
python3 -m uvicorn src.api.main:app --reload --port 8000

# 2. React Studio (port 5173)
cd ui/app && npm install && npm run dev

# 3. NextJS Landing Page (port 3000)
cd ui/landing && npm install && npm run dev
```

## 5. Lưu ý để rà soát trước Phase 3
- Bạn nên mở **React Studio** để đọc lại `profiles/sketch_feelings.json` và chỉnh các mục `openings`, `endings`, `hook_library`, `formats` cho đúng giọng bạn nhất.
- Lưu ý bản trích xuất v1 có một vài `openings`/`endings`/`banned_phrases` còn hơi chung hoặc trùng với `profiles/base.json`. Bạn có thể sửa trực tiếp trên UI và bấm **Lưu phiên bản mới** để tạo `v2`.
- Đọc lại và cập nhật `profiles/base.json` nếu bạn có trích dẫn chính sách mới nhất của YouTube.
