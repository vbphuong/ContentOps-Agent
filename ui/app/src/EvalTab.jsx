import React, { useEffect, useState } from 'react';

export default function EvalTab({ channelId, notify }) {
  const [evalData, setEvalData] = useState(null);
  const [index, setIndex] = useState(0);
  const [winner, setWinner] = useState('');
  const [scoresA, setScoresA] = useState({});
  const [scoresB, setScoresB] = useState({});
  const [note, setNote] = useState('');
  const [summary, setSummary] = useState(null);
  const [saving, setSaving] = useState(false);

  async function loadEval() {
    if (!channelId) return;
    const res = await fetch(`/api/channels/${channelId}/eval`);
    if (res.ok) {
      const data = await res.json();
      setEvalData(data);
    }
  }

  useEffect(() => {
    loadEval();
    setSummary(null);
    setIndex(0);
  }, [channelId]);

  const items = evalData?.items || [];
  const criteria = evalData?.rubric?.criteria || [];
  const current = items[index];
  const savedPairs = evalData?.ratings?.pairs || {};
  const ratedCount = Object.keys(savedPairs).length;

  useEffect(() => {
    if (!current) return;
    const existing = savedPairs[current.topic_id];
    setWinner(existing?.winner || '');
    setScoresA(existing?.scores_a || {});
    setScoresB(existing?.scores_b || {});
    setNote(existing?.note || '');
  }, [current?.topic_id, evalData]);

  async function handleSave() {
    if (!current || !winner) {
      notify('err', 'Hãy chọn Script A, Script B, hoặc Ngang nhau trước khi lưu.');
      return;
    }
    setSaving(true);
    try {
      const res = await fetch(`/api/channels/${channelId}/eval/rating`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          topic_id: current.topic_id,
          winner,
          scores_a: scoresA,
          scores_b: scoresB,
          note,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Lưu đánh giá thất bại');
      await loadEval();
      notify('ok', `Đã lưu đánh giá cho ${current.title_word} (${data.rated_count}/${items.length}).`);
      if (index < items.length - 1) {
        setIndex((i) => i + 1);
      }
    } catch (err) {
      notify('err', err.message);
    } finally {
      setSaving(false);
    }
  }

  async function handleLoadSummary() {
    const res = await fetch(`/api/channels/${channelId}/eval/summary`);
    if (res.ok) {
      setSummary(await res.json());
    }
  }

  if (!evalData?.ready) {
    return (
      <div className="card">
        <h3>Chưa có dữ liệu Blind Eval</h3>
        <p className="muted">Chạy lệnh sau để sinh 15 cặp (30 script) và chấm điểm LLM judge:</p>
        <pre>python3 -m src.evals.run_eval --channel {channelId}</pre>
      </div>
    );
  }

  const renderScriptCard = (side, script, scores, setScores) => (
    <div className="item-card" style={{ marginBottom: 0 }}>
      <div className="item-header">
        <strong>Script {side.toUpperCase()}</strong>
        <span className="badge">Ẩn nhãn</span>
      </div>
      <div className="field">
        <label>Hook mở đầu</label>
        <p style={{ margin: '0 0 8px', fontStyle: 'italic' }}>{script.hook}</p>
      </div>
      <div className="field">
        <label>Câu chuyện</label>
        <p style={{ margin: '0 0 8px', whiteSpace: 'pre-line' }}>{script.story_text}</p>
      </div>
      <div className="field">
        <label>Định nghĩa</label>
        <p className="muted" style={{ margin: 0 }}>{script.definition_text}</p>
      </div>
      <hr style={{ border: 'none', borderTop: '1px solid var(--border)', margin: '12px 0' }} />
      <div style={{ display: 'grid', gap: 8 }}>
        {criteria.map((c) => (
          <div key={c.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 13 }}>
            <span title={c.description}>{c.label}</span>
            <select
              value={scores[c.id] || ''}
              onChange={(e) =>
                setScores((prev) => ({
                  ...prev,
                  [c.id]: Number(e.target.value),
                }))
              }
              style={{ padding: '3px 8px', borderRadius: 6, border: '1px solid var(--border)' }}
            >
              <option value="">--</option>
              {[1, 2, 3, 4, 5].map((n) => (
                <option key={n} value={n}>{n}</option>
              ))}
            </select>
          </div>
        ))}
      </div>
    </div>
  );

  return (
    <>
      <div className="card">
        <div className="item-header" style={{ flexWrap: 'wrap', gap: 10 }}>
          <div>
            <strong>Tiến độ chấm mù:</strong> {ratedCount}/{items.length} cặp ({ratedCount * 2}/{items.length * 2} script)
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <button className="btn btn-sm" onClick={() => setIndex((i) => Math.max(0, i - 1))} disabled={index === 0}>
              ← Trước
            </button>
            <span className="muted">
              {index + 1} / {items.length}
            </span>
            <button
              className="btn btn-sm"
              onClick={() => setIndex((i) => Math.min(items.length - 1, i + 1))}
              disabled={index === items.length - 1}
            >
              Sau →
            </button>
            <button className="btn btn-primary btn-sm" onClick={handleLoadSummary}>
              Mở nhãn & xem tổng kết
            </button>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
          {items.map((it, i) => {
            const done = Boolean(savedPairs[it.topic_id]);
            return (
              <button
                key={it.topic_id}
                className={`btn btn-sm ${i === index ? 'btn-primary' : ''}`}
                style={{ opacity: done && i !== index ? 0.75 : 1 }}
                onClick={() => setIndex(i)}
              >
                {done ? '✓ ' : ''}
                {i + 1}. {it.title_word}
              </button>
            );
          })}
        </div>
      </div>

      {summary && (
        <div className="card">
          <h3>Kết quả mở nhãn & hiệu chuẩn LLM judge</h3>
          <div className="grid-2">
            <div className="stats-box">
              <div className="stats-row"><span>Đã chấm</span><strong>{summary.rated_pairs}/{summary.total_pairs} cặp</strong></div>
              <div className="stats-row"><span>Có Style thắng</span><strong>{summary.styled_wins}</strong></div>
              <div className="stats-row"><span>Không Style thắng</span><strong>{summary.baseline_wins}</strong></div>
              <div className="stats-row"><span>Hòa</span><strong>{summary.ties}</strong></div>
            </div>
            <div className="stats-box">
              <div className="stats-row"><span>Judge TB (Có Style)</span><strong>{summary.styled_judge_avg ?? '--'} / 5</strong></div>
              <div className="stats-row"><span>Judge TB (Baseline)</span><strong>{summary.baseline_judge_avg ?? '--'} / 5</strong></div>
              <div className="stats-row"><span>Số script bạn đã chấm điểm</span><strong>{summary.calibrated_scripts}</strong></div>
              <div className="stats-row"><span>Sai số MAE (Human vs Judge)</span><strong>{summary.judge_mae ?? '--'}</strong></div>
              <div className="stats-row"><span>Tương quan Pearson</span><strong>{summary.judge_pearson ?? '--'}</strong></div>
            </div>
          </div>
        </div>
      )}

      {current && (
        <div className="card">
          <div className="item-header">
            <div>
              <h3 style={{ margin: 0 }}>{current.title_word}</h3>
              <p className="muted" style={{ margin: '4px 0 0' }}>
                [{current.group}] {current.prompt}
              </p>
            </div>
          </div>

          <div className="grid-2" style={{ alignItems: 'start' }}>
            {renderScriptCard('a', current.script_a, scoresA, setScoresA)}
            {renderScriptCard('b', current.script_b, scoresB, setScoresB)}
          </div>

          <div style={{ marginTop: 16 }}>
            <label style={{ display: 'block', fontSize: 12, fontWeight: 600, color: 'var(--text-muted)', marginBottom: 8 }}>
              Bản nào đúng giọng kênh hơn? (chọn mù)
            </label>
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 12 }}>
              {[
                { id: 'a', label: 'Script A hay hơn' },
                { id: 'b', label: 'Script B hay hơn' },
                { id: 'tie', label: 'Ngang nhau' },
              ].map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  className={`btn ${winner === opt.id ? 'btn-primary' : ''}`}
                  onClick={() => setWinner(opt.id)}
                >
                  {opt.label}
                </button>
              ))}
            </div>
            <div className="field">
              <label>Ghi chú (tùy chọn)</label>
              <input
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Ví dụ: Script A mở đầu tự nhiên hơn, Script B hơi văn mẫu..."
              />
            </div>
            <button className="btn btn-primary" onClick={handleSave} disabled={saving}>
              {saving ? 'Đang lưu...' : 'Lưu đánh giá & qua bài tiếp'}
            </button>
          </div>
        </div>
      )}
    </>
  );
}
