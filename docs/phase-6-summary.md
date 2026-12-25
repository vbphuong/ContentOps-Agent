# Tổng kết Phase 6: Dựng Video MP4 9:16 (ContentOps-Agent)

Tài liệu này ghi lại kiến trúc, quyết định thiết kế và cách sử dụng **Phase 6** theo [content-ops-agent-build-plan.md](../content-ops-agent-build-plan.md).

## 1. Các quyết định đã chốt
- **Giọng đọc `narrator` (Hook + Story):** dùng **giọng thật của bạn** (ghi âm trực tiếp trên web bằng `MediaRecorder` hoặc tải file lên) — không dùng clone giọng ElevenLabs.
- **Giọng đọc `[DEFINITION]`:** dùng **Viettel AI TTS**, cho phép bạn tự chọn **Nam (Nam Khánh `hn-namkhanh`)** hoặc **Nữ (Phương Trang `hn-phuongtrang`)**.
- **Tạo ảnh AI:** `fal.ai` **`fal-ai/flux/schnell`** (~`$0.003`/ảnh dọc `9:16`), cache theo hash (`cache/media/`) để không tốn tiền tạo lại ảnh cũ.
- **Phong cách hình ảnh mặc định (cấu hình trong YAML):** `warm hand-drawn ink sketch and soft watercolor illustration`.
- **Canh thời lượng:** chia tỷ lệ theo số từ trên tổng độ dài file ghi âm thật (`ffprobe`), cho phép chỉnh tay giây từng cảnh.
- **Intro & phụ đề & nhạc nền:**
  - Intro `2.5s` làm mờ nền (`gblur`), hiện duy nhất `title_word` (*Komorebi*...).
  - Render chữ tiếng Việt bằng **Pillow PNG overlay** (vì `ffmpeg` local không bật `libass`/`drawtext`).
  - Chọn nhạc nền nhẹ từ `data/sketch_feelings/assets/music/` và bật/tắt phụ đề trên UI.

## 2. Mã nguồn đã tạo
- [src/media/storyboard.py](../src/media/storyboard.py): tách script thành 5–7 cảnh kể + 1 cảnh định nghĩa (`gpt-4o-mini`), lưu `outputs/<kenh>/<video_id>/storyboard.json`.
- [src/media/providers.py](../src/media/providers.py): client `fal.ai` Flux (`FALAI_API_KEY`), Viettel AI TTS, `ffprobe`, `ffmpeg` normalize WAV, cache theo SHA-256.
- [src/media/render.py](../src/media/render.py): ghép MP4 dọc `1080x1920`, intro blur, phụ đề Pillow, khoảng lặng `0.6s`, nhạc nền fade-out và tự sinh `caption.json`.
- [src/api/main.py](../src/api/main.py): endpoints `/assets/music`, `/videos/{id}/media`, `/storyboard`, `/narrator-audio` (upload & stream), `/render`, `/output.mp4`.
- [ui/app/src/VideoStudioTab.jsx](../ui/app/src/VideoStudioTab.jsx): tab **Video Studio (9:16)** có ghi âm mic trực tiếp, nghe lại, chọn giọng Viettel AI, sửa prompt từng cảnh, xem trước và tải MP4.

## 3. Cách sử dụng
1. Mở React Studio (`http://localhost:5173`) → tab **Video Studio (9:16)**.
2. Chọn 1 video đã duyệt (ví dụ: `Komorebi`).
3. Bấm **Bước 1: Tạo storyboard** → chỉnh prompt ảnh nếu cần.
4. Ở **Bước 2**, bấm **● Bắt đầu ghi âm** (hoặc **Tải file âm thanh**) → nghe lại → **Lưu bản ghi âm này**.
5. Ở **Bước 3**, chọn giọng **Nam / Nữ**, chọn nhạc nền, bật phụ đề → bấm **Dựng video MP4 (9:16)**.
6. Ở **Bước 4**, xem trước trực tiếp, tải MP4, copy caption + hashtags + ghi chú công bố AI.
