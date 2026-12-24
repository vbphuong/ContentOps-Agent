# Content Ops Agent: Kế hoạch build chi tiết

## 0. Tổng quan

### User flow
1. **Thiết lập kênh:** niche, persona, nền tảng, tần suất.
2. **Nạp corpus:** bài viết, caption, transcript, ghi chú của bạn.
3. **Duyệt Style Profile.**
4. **Chọn ý tưởng** do agent đề xuất.
5. **Nhập insight gốc** (bắt buộc).
6. Agent viết script, tự kiểm tra, viết lại nếu chưa đạt.
7. Bạn duyệt script.
8. Hệ thống dựng video.
9. Bạn duyệt, tải về và **tự đăng**, rồi dán link vào app.
10. Nhập số liệu, xem báo cáo, hệ thống cập nhật kiến thức.

### Tech stack đề xuất
| Lớp | Công cụ |
|---|---|
| Ngôn ngữ | Python 3.12 |
| Orchestration | LangGraph |
| Schema | Pydantic |
| API | FastAPI |
| UI | NextJS cho landing page và ReactJS cho phần còn lại |
| Database | PostgreSQL + pgvector |
| Media | TTS API, image API, ffmpeg |
| Theo dõi chi phí, trace | Langfuse |

### Cấu trúc repo
```
content-agent/
├── channels/        # mỗi kênh một file YAML
├── skills/          # hook_writer, script_writer, caption_writer...
├── src/
│   ├── knowledge/   # distill, retrieval
│   ├── graph/       # node và state của LangGraph
│   ├── checks/      # anti-slop
│   ├── media/       # TTS, ảnh, ghép video
│   ├── analytics/   # ingest, report
│   └── api/
├── ui/
├── evals/           # test case và rubric
└── data/
```

### Bảng dữ liệu chính
| Bảng | Trường chính |
|---|---|
| channels | id, niche, persona, platform, config |
| documents | id, channel_id, type, text, embedding |
| style_profiles | id, channel_id, version, json |
| videos | id, channel_id, idea, insight, script, format, group, status, url, cost |
| metrics | video_id, captured_at, views, retention, likes, comments, shares |
| learnings | channel_id, hypothesis, evidence, confidence, status |

Trạng thái video: `idea → insight_needed → drafting → script_review → rendering → video_review → ready → published`.

---

## Đa kênh, đa giọng điệu

Một codebase và một pipeline phục vụ nhiều kênh. Mỗi niche có cấu hình và Style Profile riêng.

| Lớp chung (mọi kênh) | Lớp riêng (từng kênh) |
|---|---|
| Không bịa thông tin | Giọng điệu, xưng hô, nhịp kể |
| Danh sách cụm sáo rỗng cơ bản | Cách mở và kết, từ cấm riêng |
| Quy tắc bản quyền, công bố AI | Format pool, hook library, giọng TTS |
| Code pipeline và schema | Corpus, learnings, ngưỡng anti-slop, rubric giọng |

Ví dụ: trinh thám mở bằng một chi tiết bất thường và giấu đáp án đến cuối. Học thuật mở bằng một câu hỏi, nêu ý chính sớm rồi giải thích từng bước.

```yaml
# channels/trinh_tham.yaml
id: trinh_tham
niche: giải mã vụ án hư cấu
audience: người thích suy luận
platform: youtube_shorts
style_profile: profiles/trinh_tham.json
formats: [hien_truong_truoc, ba_nghi_pham, cu_lat_cuoi]
voice: trầm, chậm
```

Quy tắc khi code: gắn `channel_id` vào mọi dữ liệu, mọi truy xuất đều lọc theo `channel_id`, không viết cứng niche trong prompt. Chạy ổn một kênh rồi mới thêm kênh thứ hai.

## Chuẩn bị trước

- Niche và nền tảng đầu tiên, API key LLM, ngân sách tháng, Python, Git, ffmpeg.
- Data đúng giọng của kênh: mỗi bài một file `.md`. Chưa có thì ghi âm mình nói rồi chuyển thành chữ. Khoảng 10 bài để thử, sau đó tăng lên 20–50.
- Kênh có giọng mới: tự viết 5–10 đoạn mẫu, hoặc bắt đầu bằng bản mô tả giọng viết tay.

```markdown
---
channel: hoc_ai
type: transcript
platform: ghi_am
date: 2026-12-22
topic: dùng AI để ôn thi
---

(Nguyên văn lời của bạn.)
```

---

## Phase 1: Nền móng

**Mục tiêu:** chốt phạm vi và dựng khung dự án.

**Việc cần làm**
- Chọn **một** niche và **một** nền tảng. Tránh tài chính, sức khỏe, pháp lý với persona AI.
- Đọc chính sách kiếm tiền, công bố nội dung AI và bản quyền của nền tảng đó trên trang chính thức.
- Dựng repo, database, quản lý API key bằng `.env`.
- Thu thập 20–50 mẫu nội dung do chính bạn viết hoặc nói.
- Đặt trần chi phí cho mỗi video.

**Đầu ra:** repo chạy được, file `channels/<kenh>.yaml`, thư mục `data/<kenh>/`.

**Xong khi:** một lệnh đọc được config và nạp corpus vào database.

## Phase 2: Knowledge Layer

**Mục tiêu:** biến nội dung của bạn thành dữ liệu agent dùng được.

**Việc cần làm**
- Làm sạch và gắn loại cho từng tài liệu.
- Tách lớp quy tắc chung (`profiles/base.json`) và profile riêng từng kênh.
- Trích Style Profile bằng LLM với schema cố định: `tone`, `sentence_rhythm`, `vocabulary`, `openings`, `endings`, `banned_phrases`, `examples`.
- Tạo hook library và 8–12 format video (kể chuyện, so sánh, thí nghiệm, listicle...).
- Lưu embedding để truy xuất ví dụ liên quan.
- UI cho bạn sửa và lưu phiên bản profile.

**Đầu ra:** Style Profile v1, hook library, format pool.

**Xong khi:** bạn đọc profile và thấy đúng giọng mình.

## Phase 3: Skill và đánh giá

**Mục tiêu:** viết từng skill và biết cách chấm chúng.

**Việc cần làm**
- Mỗi skill gồm instruction, ví dụ few-shot, schema đầu ra, rubric.
- Tạo 15–20 chủ đề test cố định cho mỗi kênh trong `evals/`, rubric giọng điệu theo kênh.
- So sánh output có và không có Style Profile.
- Hiệu chuẩn LLM judge: tự chấm khoảng 30 script, so với điểm của judge, chỉnh rubric đến khi khớp chấp nhận được.

**Đầu ra:** `hook_writer`, `script_writer`, `caption_writer`, bảng kết quả eval.

**Xong khi:** bản có style thắng rõ khi bạn đọc mù (không biết bản nào là bản nào).

## Phase 4: Pipeline script

**Mục tiêu:** đi từ ý tưởng đến script được duyệt.

```
research → ideation → [chọn ý] → [nhập insight] → script → critic
                                                    ↑         │ fail (tối đa 3 lần)
                                                    └─────────┘
                                                              │ pass
                                                        [duyệt script]
```

**Việc cần làm**
- Định nghĩa state: idea, insight, format, draft, scores, attempts.
- Dùng interrupt và checkpointer của LangGraph cho các bước chờ người.
- Chặn pipeline khi insight trống.
- Critic kiểm tra insight có thực sự xuất hiện trong script, và đánh dấu claim cần kiểm chứng.

**Đầu ra:** UI từ chọn ý đến duyệt script.

**Xong khi:** làm được 5 script liên tiếp không phải sửa code. **Bắt đầu đăng từ đây**, có thể quay hoặc dựng tay.

## Phase 5: Anti-slop

**Mục tiêu:** phát hiện lặp khuôn.

**Việc cần làm**
- Độ tương đồng embedding với các script cũ cùng kênh.
- Tỷ lệ n-gram trùng và hook trùng.
- Cấm dùng lại format của 2–3 video gần nhất.
- Judge chấm: có chi tiết cụ thể không, có câu sáo không.
- Đặt ngưỡng riêng cho từng kênh.
- Chọn ngưỡng từ dữ liệu: gắn nhãn tay các cặp "quá giống" và "ổn".

**Đầu ra:** node `anti_slop` trả về đạt hay không, kèm lý do.

**Xong khi:** bắt được các bản trùng bạn cố tình cài vào.

## Phase 6: Dựng video

**Mục tiêu:** từ script ra file MP4 dọc 9:16.

**Việc cần làm**
- Tách script thành storyboard: lời đọc, hình, chữ trên màn hình, thời lượng, giọng đọc theo đoạn (`narrator` / `definition`).
- Đọc cấu hình `video_template` và `voices` từ file `channels/<kenh>.yaml` (không viết cứng trong code).
- Sinh giọng đọc, lấy thời lượng thật để canh cảnh.
- Ảnh do AI tạo hoặc ảnh, clip của bạn. Video sinh bằng AI để sau vì thường tốn kém hơn.
- Ghép bằng ffmpeg, thêm phụ đề.
- Cache asset theo hash, chỉ dựng lại cảnh bị sửa.

**Flow mẫu cho kênh `sketch_feelings` (cấu hình riêng trong YAML):**
1. **Intro ngắn (2–2.5s):** giữ cảnh mở đầu nhưng làm mờ nền, hiện duy nhất từ khóa cảm xúc (ví dụ: *Nostalgia*), rồi chuyển dần sang cảnh rõ.
2. **Câu chuyện:** dùng giọng độc thoại chính của kênh, kết hợp hình nhân vật và bối cảnh AI tạo khớp với từng cảnh trong script.
3. **Định nghĩa:** chèn khoảng lặng ngắn (`0.6s`), rồi chuyển sang 1 trong 2 giọng (nam hoặc nữ) để đọc định nghĩa của cảm xúc đó.

**Đầu ra:** MP4 kèm caption, hashtag, ghi chú công bố AI.

**Xong khi:** video đúng tiếng, đúng phụ đề, chi phí dưới trần.

## Phase 7: Duyệt và quản lý kênh

**Mục tiêu:** dùng được hằng ngày.

**Việc cần làm**
- Màn hình danh sách video theo trạng thái.
- Duyệt, yêu cầu sửa từng cảnh, tải về.
- Lịch đăng và nhắc việc. Bạn tự đăng rồi dán URL.
- Thêm kênh thứ hai (giọng khác hẳn) chỉ bằng YAML, data và profile, không sửa code. Dữ liệu tách riêng. Không đăng trùng một video lên nhiều kênh.
- Đăng tự động qua API là phần tùy chọn về sau: app chưa được audit có thể chỉ đăng được ở chế độ riêng tư (YouTube, TikTok).

**Xong khi:** một video đi hết flow trên UI, và cùng một chủ đề chạy ở hai kênh cho ra hai giọng phân biệt rõ.

## Phase 8: Analytics và learning loop

**Mục tiêu:** số liệu quay lại cải thiện nội dung.

**Việc cần làm**
- Bắt đầu bằng import CSV hoặc nhập tay, sau đó mới nối YouTube Analytics API.
- Lấy số liệu ở mốc cố định (24 giờ, 7 ngày) để so sánh công bằng.
- Report agent: code tính toán, LLM chỉ diễn giải.
- Mỗi kết luận lưu thành giả thuyết, kèm cỡ mẫu và độ tin cậy.
- Ideation truy xuất learnings. Bạn duyệt trước khi áp dụng.

**Đầu ra:** báo cáo hằng tuần.

**Xong khi:** mỗi gợi ý truy ngược được về video và số liệu cụ thể.

## Phase 9: Thí nghiệm

**Mục tiêu:** đo xem hệ thống đầy đủ có tốt hơn không.

| Nhóm | Cấu hình |
|---|---|
| A | Prompt chung, không style, không insight |
| B | Style Profile và skill, không insight |
| C | Style, insight, anti-slop |

**Việc cần làm**
- Chốt giả thuyết và metric chính (ví dụ retention) trước khi chạy.
- Ít nhất 20–30 video mỗi nhóm nếu kịp, tức 60–90 video. Nếu không kịp, giảm còn hai nhóm A và C.
- Đăng xen kẽ, khung giờ tương đương, chủ đề cân bằng giữa các nhóm.
- Nhóm A và B ít đóng góp gốc: đăng số lượng vừa phải, cân nhắc rủi ro cho kênh, hoặc chỉ đánh giá bằng người xem mù.
- Blind test với 20–30 người: đoán video nào do AI làm, chấm mức slop.

**Đầu ra:** bảng dữ liệu đầy đủ, kể cả video thất bại.

## Phase 10: Phân tích và công bố

**Việc cần làm**
- Kiểm định phi tham số và bootstrap CI. Chọn kiểm định theo thiết kế: Wilcoxon signed-rank cho dữ liệu ghép cặp, Mann-Whitney hoặc Kruskal-Wallis cho nhóm độc lập.
- Nêu rõ giới hạn: mẫu nhỏ, view dao động mạnh, thuật toán thay đổi.
- Viết README, sơ đồ kiến trúc, blog, video demo.

**Xong khi:** người khác đọc README hiểu được hệ thống làm gì, kết quả ra sao.

---

## MVP nếu thiếu thời gian

Phase 1 → 2 → 3 → 4, cộng anti-slop đơn giản. Kết quả là app viết script đúng giọng bạn, còn video bạn dựng tay.

## Rủi ro cần theo dõi

| Rủi ro | Cách giảm |
|---|---|
| Nội dung lặp khuôn, không được kiếm tiền | Insight bắt buộc, anti-slop, format pool |
| Thông tin sai | Đánh dấu claim, bạn kiểm chứng |
| Bản quyền | Chỉ dùng nhạc, footage có quyền |
| Chi phí tăng | Trần chi phí, cache, giới hạn số lần viết lại |
| Phạm vi phình to | Một kênh, một nền tảng đến khi chạy ổn |

*Chính sách và API của nền tảng có thể thay đổi, hãy kiểm tra lại trên trang chính thức trước khi làm phần liên quan.*
