# Tổng kết Phase 5: Anti-Slop (ContentOps-Agent)

Tài liệu này ghi lại kiến trúc, ngưỡng cấu hình và kết quả kiểm tra **Phase 5** theo [content-ops-agent-build-plan.md](../content-ops-agent-build-plan.md).

## 1. Các kiểm tra đã tích hợp
Node `anti_slop` nằm ngay sau `critic` trong LangGraph (`script → critic → anti_slop → review_script`). Nếu trượt và chưa đủ `3` lần thử, pipeline tự trả về `script` kèm lý do cụ thể.

Các lớp kiểm tra:
1. **Cấm lặp format gần nhất:** đối chiếu `ban_last_n_formats` video mới nhất trong bảng `videos` cùng kênh (và lọc sẵn ngay từ bước `ideation`).
2. **Cụm từ cấm / sáo rỗng:** gộp `basic_banned_phrases_vi` (`profiles/base.json`) và `banned_phrases` (`profiles/<kenh>.json`).
3. **Tỷ lệ 3-gram trùng:** so khớp trực tiếp với các script cũ cùng kênh.
4. **Độ giống hook:** tính `max(Jaccard, SequenceMatcher)` giữa hook mới và các hook cũ.
5. **Độ tương đồng embedding:** tính cosine similarity (`text-embedding-3-small`) với các video gần nhất cùng kênh.
6. **Điểm chất lượng từ judge:** kiểm tra `specificity` và `anti_slop` đạt ngưỡng tối thiểu.

## 2. Ngưỡng cấu hình riêng (`channels/sketch_feelings.yaml`)
```yaml
anti_slop:
  ban_last_n_formats: 2
  max_embedding_similarity: 0.85
  max_ngram_overlap: 0.15
  max_hook_similarity: 0.60
  min_specificity_score: 3
  min_anti_slop_score: 3
```

## 3. Mã nguồn đã tạo/cập nhật
- [src/checks/anti_slop.py](../src/checks/anti_slop.py): module kiểm tra `check_anti_slop()` trả về `AntiSlopResult`.
- [src/config.py](../src/config.py) & [channels/sketch_feelings.yaml](../channels/sketch_feelings.yaml): thêm `AntiSlopConfig`.
- [src/graph/nodes.py](../src/graph/nodes.py) & [src/graph/pipeline.py](../src/graph/pipeline.py): tích hợp `anti_slop_node` và router.
- [src/api/main.py](../src/api/main.py): thêm `GET /api/channels/{id}/anti-slop/config` và `POST /api/channels/{id}/anti-slop/check`.
- [ui/app/src/AntiSlopTab.jsx](../ui/app/src/AntiSlopTab.jsx): tab **Anti-Slop Lab** cho phép dán bản nháp hoặc bấm **Nạp bản trùng cố ý từ video cũ** để kiểm chứng.
- [ui/app/src/PipelineTab.jsx](../ui/app/src/PipelineTab.jsx): hiển thị kết quả Anti-Slop ngay ở bước duyệt script.

## 4. Cách chốt Phase 5
1. Mở React Studio → tab **Anti-Slop Lab**.
2. Bấm **Nạp bản trùng cố ý từ video cũ** → **Chạy kiểm tra Anti-Slop** để xác nhận hệ thống chặn đúng (`FAIL`).
3. Thử sửa nội dung/format thành bài mới hẳn để xác nhận trả `PASS`, sau đó tinh chỉnh ngưỡng trong `channels/sketch_feelings.yaml` nếu cần.
