# Tổng kết Phase 1: Nền móng (ContentOps-Agent)

Tài liệu này ghi lại toàn bộ cấu trúc, quyết định thiết kế, mã nguồn và kết quả kiểm tra của **Phase 1** theo [content-ops-agent-build-plan.md](../content-ops-agent-build-plan.md).

## 1. Phạm vi & kênh đầu tiên
- **Channel ID:** `sketch_feelings`
- **Niche:** kể chuyện đời thường ngắn để phác họa và gọi tên một cảm xúc (mỗi video gói gọn trong 1 feeling).
- **Nền tảng mục tiêu:** `youtube_shorts`
- **Trần chi phí mỗi video:** `$0.50`
- **Cấu hình chính:** [channels/sketch_feelings.yaml](../channels/sketch_feelings.yaml)
- **Mẫu tái sử dụng cho kênh sau:** [channels/_template.yaml](../channels/_template.yaml)

### Quy tắc mở đầu & 3 giọng đọc (riêng kênh `sketch_feelings`)
- **Flow mẫu cho 1 video:**
  1. **Intro ngắn (`2.5s`):** giữ cảnh mở đầu nhưng làm mờ nền (`blur_strength: 18`), hiện duy nhất từ cảm xúc (ví dụ: `Nostalgia`), rồi chuyển dần (`fade`) sang cảnh rõ.
  2. **Câu chuyện:** dùng giọng độc thoại chính (`narrator`), kết hợp nhân vật và bối cảnh AI tạo khớp script.
  3. **Định nghĩa:** chèn khoảng lặng `0.6s`, luân phiên 1 trong 2 giọng (`definition_male` hoặc `definition_female`) để đọc định nghĩa thuần Việt kiểu *"Đây là cảm giác..."* (`definition_include_english_word: false`).
- **Giọng đọc đã cấu hình:**
  - `narrator`: chờ gắn `tts_voice_id` sau khi clone giọng từ 5 file mẫu.
  - `definition_male`: Viettel AI `hn-namkhanh` (Nam Khánh, `speed: 0.9`).
  - `definition_female`: Viettel AI `hn-phuongtrang` (Phương Trang, `speed: 0.9`).

## 2. Cấu trúc thư mục đã tạo
```text
ContentOps-Agent/
├── channels/
│   ├── _template.yaml
│   └── sketch_feelings.yaml
├── data/
│   ├── _template/
│   └── sketch_feelings/
│       ├── 50_topics.md
│       ├── corpus/                 # 50 file .md đã điền đủ
│       └── assets/
│           ├── backgrounds/        # 3 ảnh nền
│           ├── broll/              # 5 clip dọc 9:16
│           ├── music/              # 5 track nhạc nền
│           ├── sfx/                # 4 file whoosh .wav (đã tách từ file gộp)
│           ├── voice_samples/      # 5 mẫu narrator + các file test (bị .gitignore chặn)
│           └── manifest.json       # đã điền tên file và thời lượng thật
├── docs/
│   └── phase-1-summary.md
├── evals/
├── profiles/
├── skills/
├── src/
│   ├── knowledge/
│   │   └── corpus.py
│   ├── analytics/
│   ├── api/
│   ├── checks/
│   ├── graph/
│   ├── media/
│   ├── config.py
│   ├── db.py
│   └── ingest.py
├── ui/
├── .env.example
├── .gitignore
└── requirements.txt
```

## 3. Mã nguồn nền móng đã xây
- [src/config.py](../src/config.py): đọc `.env` bằng `pydantic-settings` và parse `channels/<id>.yaml` thành `ChannelConfig`.
- [src/knowledge/corpus.py](../src/knowledge/corpus.py): parse frontmatter Markdown và tạo `CorpusDocument` kèm `content_hash`, `char_count`, `word_count`.
- [src/db.py](../src/db.py): định nghĩa 6 bảng SQLAlchemy (`channels`, `documents`, `style_profiles`, `videos`, `metrics`, `learnings`), bật extension `vector`, tự chuyển `postgresql+psycopg://` sang `postgresql+psycopg2://` khi chưa cài `psycopg` v3.
- [src/ingest.py](../src/ingest.py): CLI `python3 -m src.ingest --channel <id>` (hỗ trợ `--dry-run`) để đọc config và upsert dữ liệu vào database.

## 4. Dữ liệu & bảo mật
- **Corpus:** **50/50** file `.md` trong `data/sketch_feelings/corpus/` đã có nội dung đầy đủ (không còn placeholder), trung bình **960 ký tự/bài** (`transcript: 48`, `note: 1`, `article: 1`).
- **Asset manifest:** [data/sketch_feelings/assets/manifest.json](../data/sketch_feelings/assets/manifest.json) đã lưu danh sách file và thời lượng đo được (`backgrounds: 3`, `broll: 5`, `music: 5`, `sfx: 4`, `voice_samples: 7`).
- **Bảo mật:** [.gitignore](../.gitignore) chặn `.env` và `data/*/assets/voice_samples/`; [.env.example](../.env.example) chỉ giữ tên biến mẫu.

## 5. Kết quả kiểm tra thực tế
- **Python:** `3.12.9`
- **Git & GitHub:** đã nối remote `origin` (`main`).
- **`ffmpeg`:** đã cài (`/usr/local/bin/ffmpeg`, version `9.1`).
- **Database ingest:** chạy thành công `python3 -m src.ingest --channel sketch_feelings`, nạp **1 kênh (`sketch_feelings`) + 50 tài liệu** vào PostgreSQL.
- **Viettel AI TTS:** gọi API thành công, tạo 2 file nghe thử thuần Việt (`hn-namkhanh`, `hn-phuongtrang`).
- **ElevenLabs API:** kết nối thành công `/v1/voices` (**21 giọng** khả dụng) và tạo thành công file test `elevenlabs_test.mp3` bằng `eleven_multilingual_v2`.

## 6. Việc còn lại (chuyển sang Phase 2 & Phase 6)
- [ ] Thay `IMAGE_API_KEY` bằng API key tạo ảnh thật trước Phase 6.
- [ ] Điền `license`, `credit` (nếu có) và rà soát `mood` trong [manifest.json](../data/sketch_feelings/assets/manifest.json).
- [ ] Nâng cấp ElevenLabs lên **Starter** khi bắt đầu Phase 6 để clone giọng `narrator` từ 5 file mẫu (~4.8 phút), rồi điền `tts_voice_id` vào YAML.
- [ ] Đọc lại chính sách YouTube chính thức (kiếm tiền, nội dung lặp lại, công bố AI, bản quyền) để đưa quy tắc chung vào `profiles/base.json` ở Phase 2.
