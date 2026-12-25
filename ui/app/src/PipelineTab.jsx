import React, { useEffect, useState } from 'react';

export default function PipelineTab({ channelId, notify }) {
  const [runs, setRuns] = useState([]);
  const [videos, setVideos] = useState([]);
  const [state, setState] = useState(null);
  const [busy, setBusy] = useState(false);

  const [customTitle, setCustomTitle] = useState('');
  const [customIdea, setCustomIdea] = useState('');
  const [insight, setInsight] = useState('');
  const [editedDraft, setEditedDraft] = useState({ hook: '', story_text: '', definition_text: '' });
  const [rewriteFeedback, setRewriteFeedback] = useState('');
  const [editingVideo, setEditingVideo] = useState(null);
  const [dismissedError, setDismissedError] = useState('');
  const [dismissedReadyId, setDismissedReadyId] = useState('');

  async function refreshLists() {
    if (!channelId) return;
    const [rRes, vRes] = await Promise.all([
      fetch(`/api/channels/${channelId}/pipeline/runs`),
      fetch(`/api/channels/${channelId}/videos`),
    ]);
    if (rRes.ok) setRuns(await rRes.json());
    if (vRes.ok) setVideos(await vRes.json());
  }

  useEffect(() => {
    refreshLists();
    setState(null);
  }, [channelId]);

  useEffect(() => {
    if (state?.draft) {
      setEditedDraft({
        hook: state.draft.hook || '',
        story_text: state.draft.story_text || '',
        definition_text: state.draft.definition_text || '',
      });
    }
    if (state?.insight) {
      setInsight(state.insight);
    }
  }, [state?.thread_id, state?.status, state?.attempts]);

  async function handleStart() {
    setBusy(true);
    try {
      const res = await fetch(`/api/channels/${channelId}/pipeline/start`, {
        method: 'POST',
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Không thể bắt đầu pipeline');
      setState(data);
      setInsight('');
      setCustomTitle('');
      setCustomIdea('');
      await refreshLists();
      notify('ok', 'Đã sinh 4 ý tưởng mới. Hãy chọn 1 ý hoặc tự nhập ý tưởng.');
    } catch (err) {
      notify('err', err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleOpenRun(threadId) {
    setBusy(true);
    try {
      const res = await fetch(`/api/pipeline/${threadId}`);
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Không tải được trạng thái');
      setState(data);
    } catch (err) {
      notify('err', err.message);
    } finally {
      setBusy(false);
    }
  }

  async function resume(payload, okMsg) {
    if (!state?.thread_id) return;
    setBusy(true);
    try {
      const res = await fetch(`/api/pipeline/${state.thread_id}/resume`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ payload }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Lỗi khi chạy bước tiếp theo');
      setState(data);
      await refreshLists();
      if (data.error) {
        notify('err', data.error);
      } else if (okMsg) {
        notify('ok', okMsg);
      }
    } catch (err) {
      notify('err', err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveVideoEdit() {
    if (!editingVideo) return;
    setBusy(true);
    try {
      const res = await fetch(`/api/videos/${encodeURIComponent(editingVideo.id)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          idea: editingVideo.idea,
          insight: editingVideo.insight,
          format: editingVideo.format,
          script: editingVideo.script,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Lưu thay đổi thất bại');
      setEditingVideo(null);
      await refreshLists();
      notify('ok', `Đã cập nhật video ${data.id}.`);
    } catch (err) {
      notify('err', err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteVideo(video) {
    const confirmed = window.confirm(
      `Bạn chắc chắn muốn xóa video này?\n\n"${video.idea}"\n\nHành động này không thể hoàn tác.`,
    );
    if (!confirmed) return;

    setBusy(true);
    try {
      const res = await fetch(`/api/videos/${encodeURIComponent(video.id)}`, {
        method: 'DELETE',
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Xóa video thất bại');
      if (editingVideo?.id === video.id) setEditingVideo(null);
      await refreshLists();
      notify('ok', `Đã xóa video ${video.id}.`);
    } catch (err) {
      notify('err', err.message);
    } finally {
      setBusy(false);
    }
  }

  const step = state?.pending_interrupt?.step;

  return (
    <>
      <div className="card">
        <div className="item-header">
          <div>
            <h3 style={{ margin: 0 }}>Pipeline tạo kịch bản (LangGraph)</h3>
            <p className="muted" style={{ margin: '4px 0 0' }}>
              research → ideation → [chọn ý] → [nhập insight] → script → critic (tối đa 3 lần) → [duyệt script]
            </p>
          </div>
          <button className="btn btn-primary" onClick={handleStart} disabled={busy}>
            {busy ? 'Đang chạy...' : '+ Tạo video mới'}
          </button>
        </div>

        {runs.length > 0 && (
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 10 }}>
            {runs.slice(0, 8).map((r) => (
              <button
                key={r.thread_id}
                className={`btn btn-sm ${state?.thread_id === r.thread_id ? 'btn-primary' : ''}`}
                onClick={() => handleOpenRun(r.thread_id)}
              >
                {r.title_word || r.thread_id.slice(-6)} · {r.status}
              </button>
            ))}
          </div>
        )}
      </div>

      {state?.error && dismissedError !== state.error && (
        <div className="banner err">
          <span>{state.error}</span>
          <button
            type="button"
            className="banner-close"
            aria-label="Đóng thông báo"
            onClick={() => setDismissedError(state.error)}
          >
            ×
          </button>
        </div>
      )}

      {step === 'choose_idea' && (
        <div className="card">
          <h3>Bước 1: Chọn ý tưởng</h3>
          <div className="grid-2">
            {(state.ideas || []).map((it, idx) => (
              <div key={idx} className="item-card" style={{ marginBottom: 0 }}>
                <div className="item-header">
                  <strong>{it.title_word}</strong>
                  <span className="badge">{it.format_id}</span>
                </div>
                <p style={{ margin: '0 0 8px' }}>{it.idea}</p>
                <p className="muted" style={{ margin: '0 0 10px' }}>{it.why_now}</p>
                <button
                  className="btn btn-primary btn-sm"
                  disabled={busy}
                  onClick={() =>
                    resume(
                      { title_word: it.title_word, idea: it.idea, format: it.format_id },
                      'Đã chọn ý tưởng. Hãy nhập insight gốc của bạn.',
                    )
                  }
                >
                  Chọn ý này
                </button>
              </div>
            ))}
          </div>

          <div className="item-card" style={{ marginTop: 14, marginBottom: 0 }}>
            <h4 style={{ margin: '0 0 10px' }}>Hoặc tự nhập ý tưởng riêng</h4>
            <div className="grid-2">
              <div className="field">
                <label>Từ khóa cảm xúc</label>
                <input
                  value={customTitle}
                  onChange={(e) => setCustomTitle(e.target.value)}
                  placeholder="Ví dụ: Anemoia"
                />
              </div>
              <div className="field">
                <label>Ý tưởng / tình huống</label>
                <input
                  value={customIdea}
                  onChange={(e) => setCustomIdea(e.target.value)}
                  placeholder="Mô tả ngắn câu chuyện bạn muốn kể..."
                />
              </div>
            </div>
            <button
              className="btn btn-sm"
              disabled={busy || !customIdea.trim()}
              onClick={() =>
                resume(
                  { title_word: customTitle.trim() || 'Cảm xúc', idea: customIdea.trim(), format: '' },
                  'Đã dùng ý tưởng riêng. Hãy nhập insight gốc.',
                )
              }
            >
              Dùng ý tưởng này
            </button>
          </div>
        </div>
      )}

      {step === 'enter_insight' && (
        <div className="card">
          <h3>Bước 2: Nhập insight gốc (bắt buộc)</h3>
          <p className="muted">
            <strong>{state.title_word}</strong> — {state.idea}
          </p>
          <div className="field">
            <label>Góc nhìn / trải nghiệm thật của riêng bạn</label>
            <textarea
              value={insight}
              onChange={(e) => setInsight(e.target.value)}
              placeholder="Ví dụ: Thứ làm mình nhớ không phải người cũ, mà là phiên bản vô tư của chính mình năm 18 tuổi..."
              style={{ minHeight: 110 }}
            />
          </div>
          <button
            className="btn btn-primary"
            disabled={busy}
            onClick={() =>
              resume(
                { insight: insight.trim() },
                insight.trim() ? 'Đã gửi insight. Agent đang viết và tự chấm script...' : '',
              )
            }
          >
            {busy ? 'Agent đang viết & chấm (gpt-4o)...' : 'Gửi insight & tạo script'}
          </button>
        </div>
      )}

      {step === 'review_script' && (
        <div className="card">
          <div className="item-header">
            <div>
              <h3 style={{ margin: 0 }}>Bước 3: Duyệt script — {state.title_word}</h3>
              <p className="muted" style={{ margin: '4px 0 0' }}>
                Số lần thử: {state.attempts}/{state.max_attempts || 3} · Format: {state.format || 'tự chọn'}
              </p>
            </div>
            <span className="badge">
              {state.critic_passed ? 'Critic PASS' : 'Cần bạn xem kỹ'} · {state.scores?.avg_score ?? '--'}/5
            </span>
          </div>

          {state.scores && (
            <div className="stats-box" style={{ marginBottom: 14 }}>
              <div className="stats-row">
                <span>Insight có mặt trong script</span>
                <strong>{state.scores.insight_present ? 'Có ✓' : 'Chưa rõ ✗'}</strong>
              </div>
              <div className="stats-row">
                <span>Voice / Hook / Specificity / Anti-slop / Definition</span>
                <strong>
                  {state.scores.voice_match} / {state.scores.hook_strength} / {state.scores.specificity} / {state.scores.anti_slop} / {state.scores.definition_clarity}
                </strong>
              </div>
              <p className="muted" style={{ margin: '4px 0 0' }}>{state.scores.insight_explanation}</p>
            </div>
          )}

          {state.claims_to_verify?.length > 0 && (
            <div className="banner err">
              <span><strong>Claims cần kiểm chứng:</strong> {state.claims_to_verify.join(' | ')}</span>
            </div>
          )}

          {state.anti_slop && (
            <div className={`banner ${state.anti_slop.passed ? 'ok' : 'err'}`} style={{ display: 'block' }}>
              <strong>Anti-Slop: {state.anti_slop.passed ? 'PASS' : 'FAIL'}</strong>
              <span style={{ marginLeft: 10 }}>
                emb {((state.anti_slop.metrics?.max_embedding_similarity || 0) * 100).toFixed(1)}% ·
                3-gram {((state.anti_slop.metrics?.max_ngram_overlap || 0) * 100).toFixed(1)}% ·
                hook {((state.anti_slop.metrics?.max_hook_similarity || 0) * 100).toFixed(1)}%
              </span>
              {state.anti_slop.reasons?.length > 0 && (
                <ul style={{ margin: '6px 0 10px', paddingLeft: 20 }}>
                  {state.anti_slop.reasons.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              )}
              {!state.anti_slop.passed && (
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  disabled={busy}
                  onClick={() =>
                    resume(
                      {
                        action: 'rewrite',
                        feedback:
                          'Đổi hoàn toàn hook mở đầu và cách triển khai để không lặp video cũ. Loại bỏ câu sáo rỗng, giữ chi tiết giác quan thật và bám sát insight gốc.',
                      },
                      'Đang viết lại script để tránh lặp video cũ và khắc phục lỗi Anti-Slop...',
                    )
                  }
                >
                  {busy ? 'Đang viết lại...' : '↻ Viết lại để sửa lỗi Anti-Slop (tránh lặp video cũ)'}
                </button>
              )}
            </div>
          )}

          <div className="field">
            <label>Hook mở đầu (có thể sửa trực tiếp)</label>
            <textarea
              value={editedDraft.hook}
              onChange={(e) => setEditedDraft((p) => ({ ...p, hook: e.target.value }))}
            />
          </div>
          <div className="field">
            <label>Phần kể chuyện (`story_text`)</label>
            <textarea
              value={editedDraft.story_text}
              onChange={(e) => setEditedDraft((p) => ({ ...p, story_text: e.target.value }))}
              style={{ minHeight: 160 }}
            />
          </div>
          <div className="field">
            <label>Phần định nghĩa (`definition_text` — thuần Việt)</label>
            <textarea
              value={editedDraft.definition_text}
              onChange={(e) => setEditedDraft((p) => ({ ...p, definition_text: e.target.value }))}
            />
          </div>

          <div className="field">
            <label>Góp ý nếu muốn agent viết lại</label>
            <input
              value={rewriteFeedback}
              onChange={(e) => setRewriteFeedback(e.target.value)}
              placeholder="Ví dụ: Rút gọn đoạn giữa, giữ hook gắn với hình ảnh ly cà phê..."
            />
          </div>

          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <button
              className="btn btn-primary"
              disabled={busy}
              onClick={() =>
                resume(
                  { action: 'approve', draft: { ...state.draft, ...editedDraft } },
                  'Đã duyệt script và lưu vào bảng videos (status: ready).',
                )
              }
            >
              Duyệt script & lưu DB
            </button>
            <button
              className="btn"
              disabled={busy}
              onClick={() =>
                resume(
                  { action: 'rewrite', feedback: rewriteFeedback.trim() },
                  'Đang viết lại script theo góp ý của bạn...',
                )
              }
            >
              Yêu cầu viết lại
            </button>
          </div>
        </div>
      )}

      {state?.status === 'ready' && !step && dismissedReadyId !== state.video_id && (
        <div className="banner ok">
          <span>
            Video <strong>{state.video_id}</strong> đã được duyệt và lưu vào PostgreSQL với trạng thái <code>ready</code>.
          </span>
          <button
            type="button"
            className="banner-close"
            aria-label="Đóng thông báo"
            onClick={() => setDismissedReadyId(state.video_id)}
          >
            ×
          </button>
        </div>
      )}

      <div className="card">
        <h3>Video đã duyệt gần đây ({videos.length})</h3>
        {videos.length === 0 && (
          <p className="muted">Chưa có video nào được duyệt. Mục tiêu Phase 4: hoàn thành 5 script liên tiếp.</p>
        )}
        {videos.map((v) => (
          <div key={v.id} className="item-card" style={{ marginBottom: 10 }}>
            <div className="item-header" style={{ alignItems: 'flex-start', gap: 12 }}>
              <div style={{ flex: 1 }}>
                <strong>{v.idea}</strong>
                <div className="muted" style={{ marginTop: 4 }}>
                  {v.format || 'auto'} · Insight: {v.insight}
                </div>
              </div>
              <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexShrink: 0 }}>
                <span className="badge">{v.status}</span>
                <button
                  className="btn btn-sm"
                  disabled={busy}
                  onClick={() => setEditingVideo({ ...v })}
                >
                  Sửa
                </button>
                <button
                  className="btn btn-danger btn-sm"
                  disabled={busy}
                  onClick={() => handleDeleteVideo(v)}
                >
                  Xóa
                </button>
              </div>
            </div>

            {editingVideo?.id === v.id && (
              <div style={{ marginTop: 12, paddingTop: 12, borderTop: '1px solid var(--border)' }}>
                <div className="field">
                  <label>Ý tưởng / Tiêu đề</label>
                  <input
                    value={editingVideo.idea || ''}
                    onChange={(e) => setEditingVideo((p) => ({ ...p, idea: e.target.value }))}
                  />
                </div>
                <div className="grid-2">
                  <div className="field">
                    <label>Format</label>
                    <input
                      value={editingVideo.format || ''}
                      onChange={(e) => setEditingVideo((p) => ({ ...p, format: e.target.value }))}
                    />
                  </div>
                  <div className="field">
                    <label>Insight gốc</label>
                    <input
                      value={editingVideo.insight || ''}
                      onChange={(e) => setEditingVideo((p) => ({ ...p, insight: e.target.value }))}
                    />
                  </div>
                </div>
                <div className="field">
                  <label>Nội dung script</label>
                  <textarea
                    value={editingVideo.script || ''}
                    onChange={(e) => setEditingVideo((p) => ({ ...p, script: e.target.value }))}
                    style={{ minHeight: 220 }}
                  />
                </div>
                <div style={{ display: 'flex', gap: 8 }}>
                  <button className="btn btn-primary btn-sm" disabled={busy} onClick={handleSaveVideoEdit}>
                    Lưu thay đổi
                  </button>
                  <button className="btn btn-sm" disabled={busy} onClick={() => setEditingVideo(null)}>
                    Hủy
                  </button>
                </div>
              </div>
            )}
          </div>
        ))}
      </div>
    </>
  );
}
