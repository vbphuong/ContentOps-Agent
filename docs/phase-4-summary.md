# Tổng kết Phase 4: Pipeline Script (LangGraph)

Tài liệu này ghi lại cấu trúc, quyết định thiết kế và cách sử dụng **Phase 4** theo [content-ops-agent-build-plan.md](../content-ops-agent-build-plan.md).

## 1. Kiến trúc luồng LangGraph
```text
research → ideation → [choose_idea] → [enter_insight] → script → critic
                                             ↑             ↑         │ fail (tối đa 3 lần)
                                      (chặn nếu trống)     └─────────┘
                                                                     │ pass hoặc đủ 3 lần
                                                               [review_script] → videos (ready)
```

## 2. Các quyết định đã chốt
- **Checkpointer:** SQLite cục bộ tại `data/langgraph_checkpoints.db` (`langgraph-checkpoint-sqlite`) — giữ nguyên state đang chờ duyệt ngay cả khi restart backend.
- **Ideation:** `gpt-4o-mini` đề xuất 4 ý tưởng mới kèm `format_id` (tránh trùng các video đã lưu trong DB); cho phép người dùng tự nhập ý tưởng riêng.
- **Chặn insight trống:** node `enter_insight` kiểm tra bắt buộc và giữ người dùng lại nếu `insight` rỗng.
- **Ngưỡng Critic Pass:**
  - `insight_present == True`
  - `avg_score >= 3.5 / 5` (dùng rubric `v2` đã hiệu chuẩn ở Phase 3)
  - `hook_strength >= 3 / 5` (phạt nếu hook không liên kết với thân bài)
  - Tối đa `3` lần viết lại tự động.
- **Claims cần kiểm chứng:** `critic` tổng hợp `claims_to_verify` từ cả `script_writer` và bước kiểm tra độc lập để hiển thị cảnh báo trước khi duyệt.

## 3. Mã nguồn đã tạo/cập nhật
- [src/graph/state.py](../src/graph/state.py): định nghĩa `ScriptPipelineState`.
- [src/graph/nodes.py](../src/graph/nodes.py): toàn bộ node `research`, `ideation`, `choose_idea`, `enter_insight`, `script`, `critic`, `review_script` và router.
- [src/graph/pipeline.py](../src/graph/pipeline.py): biên dịch `StateGraph` với `SqliteSaver`, hàm `start_pipeline`, `resume_pipeline`, `get_pipeline_state`, `list_pipeline_runs`.
- [src/skills/runner.py](../src/skills/runner.py): hỗ trợ truyền `insight`, `format_id`, `critic_feedback` vào `script_writer`.
- [src/api/main.py](../src/api/main.py): thêm `/api/channels/{id}/pipeline/runs`, `/pipeline/start`, `/pipeline/{thread_id}`, `/pipeline/{thread_id}/resume`, `/channels/{id}/videos`.
- [ui/app/src/PipelineTab.jsx](../ui/app/src/PipelineTab.jsx): tab **Script Pipeline** trong React Studio cho toàn bộ luồng từ chọn ý đến duyệt script.

## 4. Cách hoàn tất Phase 4
1. Chạy backend (`python3 -m uvicorn src.api.main:app --reload --port 8000`) và frontend (`cd ui && npm run dev`).
2. Mở `http://localhost:5173` → tab **Script Pipeline**.
3. Bấm **+ Tạo video mới** và hoàn thành **5 script liên tiếp không cần sửa code** để lưu vào bảng `videos` (`status: ready`).
