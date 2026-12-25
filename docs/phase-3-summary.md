# Tổng kết Phase 3: Skill & Đánh giá (ContentOps-Agent)

Tài liệu này ghi lại cấu trúc, quyết định thiết kế, mã nguồn và hướng dẫn chấm Phase 3 theo [content-ops-agent-build-plan.md](../content-ops-agent-build-plan.md).

## 1. Các quyết định đã chốt
- **Model:**
  - `gpt-4o`: `script_writer` và `LLM judge`.
  - `gpt-4o-mini`: `hook_writer` và `caption_writer`.
- **Bộ test cố định:** 15 chủ đề chọn cân bằng từ 5 nhóm trong [50_topics.md](../data/sketch_feelings/50_topics.md).
- **Blind A/B + Calibration chung 1 batch:** 15 chủ đề × 2 biến thể (`baseline` vs `styled`) = **15 cặp đọc mù (30 script tổng cộng)**.
- **Giao diện chấm:** tab **Eval & Blind Test** ngay trong React Studio ([ui/app/](../ui/app/)).

## 2. File & mã nguồn đã tạo
- **Skills specs (`skills/`):**
  - [hook_writer.json](../skills/hook_writer.json)
  - [script_writer.json](../skills/script_writer.json)
  - [caption_writer.json](../skills/caption_writer.json)
- **Evals specs (`evals/`):**
  - [sketch_feelings_topics.json](../evals/sketch_feelings_topics.json): 15 chủ đề test cố định.
  - [sketch_feelings_rubric.json](../evals/sketch_feelings_rubric.json): 5 tiêu chí chấm điểm thang 1–5 (`voice_match`, `hook_strength`, `specificity`, `anti_slop`, `definition_clarity`).
- **Backend runners:**
  - [src/skills/runner.py](../src/skills/runner.py): chạy `hook_writer`, `script_writer` (có hoặc không có Style Profile + `pgvector`), `caption_writer`.
  - [src/evals/judge.py](../src/evals/judge.py): LLM judge chấm 5 tiêu chí bằng `gpt-4o`.
  - [src/evals/run_eval.py](../src/evals/run_eval.py): sinh 15 cặp mù (ẩn nhãn trong `blind_key.json`), chấm điểm judge, và tính tỷ lệ thắng + MAE + tương quan Pearson.
  - [src/api/main.py](../src/api/main.py): thêm `/api/channels/{id}/eval`, `/eval/rating`, `/eval/summary`.
- **Frontend:**
  - [ui/app/src/EvalTab.jsx](../ui/app/src/EvalTab.jsx): giao diện đọc mù, chấm 5 tiêu chí, lưu tiến độ và mở nhãn xem tổng kết.

## 3. Kết quả thực tế (15 cặp / 30 script)
- **Blind A/B Test:**
  - **Có Style (`v4` + `pgvector`):** **13 thắng (86.7%)**
  - **Baseline (không Style):** **0 thắng (0%)**
  - **Hòa:** **2** (`t13_unsent_message`, `t15_becoming_older`)
  - Đạt điều kiện hoàn tất Phase 3.
- **Hiệu chuẩn LLM Judge (`gpt-4o`, `n=30` script):**
  - **Overall MAE:** `0.573` | **Pearson:** `0.771`
  - Bias (`judge - human`):
    - `specificity`: `+0.07` (MAE `0.67`) — khớp rất tốt.
    - `definition_clarity`: `-0.20` (MAE `0.93`) — khớp tốt.
    - `hook_strength`: `+0.73` (MAE `1.00`) — hơi dễ dãi, chưa phạt lỗi lệch hook–thân bài.
    - `voice_match`: `+0.83` (MAE `0.83`) — chấm hơi cao.
    - `anti_slop`: `+0.83` (MAE `1.17`) — dễ dãi nhất.

## 4. Hiệu chỉnh đã áp dụng sau đánh giá
- Cập nhật [script_writer.json](../skills/script_writer.json): bắt buộc **tính liên kết Hook–Thân bài** (chi tiết chính ở `hook` phải được khai thác làm trục cảm xúc trong `story_text`).
- Nâng cấp [sketch_feelings_rubric.json](../evals/sketch_feelings_rubric.json) lên `v2` và siết prompt trong [judge.py](../src/evals/judge.py) để giảm bias dễ dãi ở `anti_slop`, `voice_match`, `hook_strength`, đồng thời phạt nặng hook không liên kết với nội dung.
