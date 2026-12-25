import React, { useEffect, useState } from 'react';

export default function AntiSlopTab({ channelId, notify }) {
  const [config, setConfig] = useState(null);
  const [videos, setVideos] = useState([]);
  const [hook, setHook] = useState('');
  const [storyText, setStoryText] = useState('');
  const [formatId, setFormatId] = useState('');
  const [checkEmbedding, setCheckEmbedding] = useState(true);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);

  async function loadData() {
    if (!channelId) return;
    const [cRes, vRes] = await Promise.all([
      fetch(`/api/channels/${channelId}/anti-slop/config`),
      fetch(`/api/channels/${channelId}/videos`),
    ]);
    if (cRes.ok) setConfig(await cRes.json());
    if (vRes.ok) setVideos(await vRes.json());
  }

  useEffect(() => {
    loadData();
    setResult(null);
  }, [channelId]);

  function loadDuplicateSample() {
    if (!videos.length) {
      notify('err', 'Chưa có video cũ trong DB để tạo bản trùng thử.');
      return;
    }
    const v = videos[0];
    const script = v.script || '';
    const hookMatch = script.match(/\[HOOK\]\s*([\s\S]*?)(?:\n\s*\[STORY\]|$)/i);
    const storyMatch = script.match(/\[STORY\]\s*([\s\S]*?)(?:\n\s*\[DEFINITION\]|$)/i);
    setHook(hookMatch ? hookMatch[1].trim() : '');
    setStoryText(storyMatch ? storyMatch[1].trim() : script);
    setFormatId(v.format || '');
    setResult(null);
    notify('ok', `Đã nạp bản trùng cố ý từ video "${v.idea}". Bấm Chạy kiểm tra để xem.`);
  }

  async function handleCheck(e) {
    e.preventDefault();
    if (!hook.trim() && !storyText.trim()) {
      notify('err', 'Hãy nhập hook hoặc nội dung để kiểm tra.');
      return;
    }
    setBusy(true);
    try {
      const res = await fetch(`/api/channels/${channelId}/anti-slop/check`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          hook,
          story_text: storyText,
          format_id: formatId,
          check_embedding: checkEmbedding,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Kiểm tra thất bại');
      setResult(data);
    } catch (err) {
      notify('err', err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="card">
        <div className="item-header">
          <div>
            <h3 style={{ margin: 0 }}>Cấu hình ngưỡng Anti-Slop (`channels/{channelId}.yaml`)</h3>
            <p className="muted" style={{ margin: '4px 0 0' }}>
              Chỉnh ngưỡng trực tiếp trong file YAML cho từng kênh nếu cần siết hoặc nới.
            </p>
          </div>
          <button className="btn btn-sm" onClick={loadDuplicateSample}>
            Nạp bản trùng cố ý từ video cũ
          </button>
        </div>

        {config && (
          <div className="grid-2" style={{ marginTop: 10 }}>
            <div className="stats-box">
              <div className="stats-row">
                <span>Cấm lặp format gần nhất</span>
                <strong>{config.thresholds.ban_last_n_formats} video</strong>
              </div>
              <div className="stats-row">
                <span>Ngưỡng embedding tối đa</span>
                <strong>{(config.thresholds.max_embedding_similarity * 100).toFixed(0)}%</strong>
              </div>
              <div className="stats-row">
                <span>Ngưỡng 3-gram tối đa</span>
                <strong>{(config.thresholds.max_ngram_overlap * 100).toFixed(0)}%</strong>
              </div>
            </div>
            <div className="stats-box">
              <div className="stats-row">
                <span>Ngưỡng giống hook tối đa</span>
                <strong>{(config.thresholds.max_hook_similarity * 100).toFixed(0)}%</strong>
              </div>
              <div className="stats-row">
                <span>Điểm specificity / anti_slop tối thiểu</span>
                <strong>
                  {config.thresholds.min_specificity_score} / {config.thresholds.min_anti_slop_score}
                </strong>
              </div>
              <div className="stats-row">
                <span>Format đang bị tạm khóa</span>
                <strong>{config.recent_banned_formats.join(', ') || 'Chưa có'}</strong>
              </div>
            </div>
          </div>
        )}
      </div>

      <div className="card">
        <h3>Kiểm tra bản nháp</h3>
        <form onSubmit={handleCheck}>
          <div className="field">
            <label>Format ID</label>
            <input
              value={formatId}
              onChange={(e) => setFormatId(e.target.value)}
              placeholder="Ví dụ: mot_cau_chuyen_ngan"
            />
          </div>
          <div className="field">
            <label>Hook mở đầu</label>
            <textarea value={hook} onChange={(e) => setHook(e.target.value)} />
          </div>
          <div className="field">
            <label>Phần kể chuyện (`story_text`)</label>
            <textarea
              value={storyText}
              onChange={(e) => setStoryText(e.target.value)}
              style={{ minHeight: 160 }}
            />
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
            <label style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 13 }}>
              <input
                type="checkbox"
                checked={checkEmbedding}
                onChange={(e) => setCheckEmbedding(e.target.checked)}
              />
              Kiểm tra độ tương đồng ngữ nghĩa (OpenAI embedding)
            </label>
            <button className="btn btn-primary" type="submit" disabled={busy}>
              {busy ? 'Đang kiểm tra...' : 'Chạy kiểm tra Anti-Slop'}
            </button>
          </div>
        </form>
      </div>

      {result && (
        <div className="card">
          <div className="item-header">
            <h3 style={{ margin: 0 }}>Kết quả kiểm tra</h3>
            <span className="badge">
              {result.passed ? 'PASS — Đạt' : 'FAIL — Phát hiện lặp khuôn'}
            </span>
          </div>

          <div className="stats-box" style={{ marginBottom: 12 }}>
            <div className="stats-row">
              <span>Embedding similarity cao nhất</span>
              <strong>{(result.metrics.max_embedding_similarity * 100).toFixed(1)}%</strong>
            </div>
            <div className="stats-row">
              <span>Trùng 3-gram cao nhất</span>
              <strong>{(result.metrics.max_ngram_overlap * 100).toFixed(1)}%</strong>
            </div>
            <div className="stats-row">
              <span>Giống hook cao nhất</span>
              <strong>{(result.metrics.max_hook_similarity * 100).toFixed(1)}%</strong>
            </div>
            <div className="stats-row">
              <span>Số video đã đối chiếu</span>
              <strong>{result.metrics.compared_video_count}</strong>
            </div>
          </div>

          {result.reasons.length > 0 ? (
            <div className="banner err" style={{ display: 'block' }}>
              <strong>Lý do bị chặn:</strong>
              <ul style={{ margin: '6px 0 0', paddingLeft: 20 }}>
                {result.reasons.map((r, i) => (
                  <li key={i}>{r}</li>
                ))}
              </ul>
            </div>
          ) : (
            <div className="banner ok">Không phát hiện trùng lặp, lặp format hay cụm từ cấm.</div>
          )}
        </div>
      )}
    </>
  );
}
