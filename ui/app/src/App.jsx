import React, { useEffect, useState } from 'react';
import AntiSlopTab from './AntiSlopTab.jsx';
import EvalTab from './EvalTab.jsx';
import PipelineTab from './PipelineTab.jsx';
import VideoStudioTab from './VideoStudioTab.jsx';

const TABS = [
  { id: 'pipeline', label: 'Script Pipeline' },
  { id: 'video', label: 'Video Studio (9:16)' },
  { id: 'antislop', label: 'Anti-Slop Lab' },
  { id: 'style', label: 'Style Profile' },
  { id: 'hooks', label: 'Hook Library' },
  { id: 'formats', label: 'Format Pool' },
  { id: 'base', label: 'Quy tắc chung (base.json)' },
  { id: 'retrieve', label: 'Truy xuất ví dụ' },
  { id: 'eval', label: 'Eval & Blind Test' },
  { id: 'history', label: 'Lịch sử phiên bản' },
];

function linesToText(arr) {
  return Array.isArray(arr) ? arr.join('\n') : '';
}

function textToLines(str) {
  return str
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean);
}

export default function App() {
  const [channels, setChannels] = useState([]);
  const [channelId, setChannelId] = useState('');
  const [tab, setTab] = useState('style');
  const [profile, setProfile] = useState(null);
  const [versions, setVersions] = useState([]);
  const [baseRulesText, setBaseRulesText] = useState('');
  const [query, setQuery] = useState('');
  const [results, setResults] = useState([]);
  const [status, setStatus] = useState({ type: '', message: '' });
  const [saving, setSaving] = useState(false);

  const activeChannel = channels.find((c) => c.id === channelId);

  function notify(type, message) {
    setStatus({ type, message });
    setTimeout(() => setStatus({ type: '', message: '' }), 5000);
  }

  async function loadChannels() {
    const res = await fetch('/api/channels');
    const data = await res.json();
    setChannels(data);
    if (!channelId && data.length > 0) {
      setChannelId(data[0].id);
    }
  }

  async function loadChannelData(id) {
    if (!id) return;
    try {
      const [pRes, vRes] = await Promise.all([
        fetch(`/api/channels/${id}/profile`),
        fetch(`/api/channels/${id}/profiles`),
      ]);
      if (pRes.ok) {
        setProfile(await pRes.json());
      } else {
        setProfile(null);
      }
      if (vRes.ok) {
        setVersions(await vRes.json());
      }
    } catch (err) {
      notify('err', `Không tải được dữ liệu kênh: ${err.message}`);
    }
  }

  async function loadBaseRules() {
    const res = await fetch('/api/base-rules');
    if (res.ok) {
      const data = await res.json();
      setBaseRulesText(JSON.stringify(data, null, 2));
    }
  }

  useEffect(() => {
    loadChannels();
    loadBaseRules();
  }, []);

  useEffect(() => {
    if (channelId) loadChannelData(channelId);
  }, [channelId]);

  async function handleSaveProfile() {
    if (!profile || !channelId) return;
    setSaving(true);
    try {
      const res = await fetch(`/api/channels/${channelId}/profile`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(profile),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Lưu thất bại');
      setProfile(data.profile);
      await loadChannels();
      await loadChannelData(channelId);
      notify('ok', `Đã lưu phiên bản v${data.version} và đồng bộ formats vào YAML.`);
    } catch (err) {
      notify('err', err.message);
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveBaseRules() {
    setSaving(true);
    try {
      const parsed = JSON.parse(baseRulesText);
      const res = await fetch('/api/base-rules', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ rules: parsed }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Lưu base.json thất bại');
      notify('ok', 'Đã lưu profiles/base.json.');
    } catch (err) {
      notify('err', `JSON không hợp lệ hoặc lỗi lưu: ${err.message}`);
    } finally {
      setSaving(false);
    }
  }

  async function handleLoadVersion(ver) {
    const res = await fetch(`/api/channels/${channelId}/profiles/${ver}`);
    if (res.ok) {
      setProfile(await res.json());
      setTab('style');
      notify('ok', `Đã nạp snapshot phiên bản v${ver}. Chỉnh sửa và lưu để tạo version mới.`);
    }
  }

  async function handleRetrieve(e) {
    e.preventDefault();
    if (!query.trim() || !channelId) return;
    const res = await fetch(`/api/channels/${channelId}/retrieve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query: query.trim(), top_k: 5 }),
    });
    const data = await res.json();
    if (!res.ok) {
      notify('err', data.detail || 'Không thể truy xuất ví dụ');
      return;
    }
    setResults(data.results || []);
  }

  function updateField(key, value) {
    setProfile((prev) => ({ ...prev, [key]: value }));
  }

  function updateNested(section, key, value) {
    setProfile((prev) => ({
      ...prev,
      [section]: { ...(prev[section] || {}), [key]: value },
    }));
  }

  function updateHook(index, key, value) {
    const next = [...(profile.hook_library || [])];
    next[index] = { ...next[index], [key]: value };
    updateField('hook_library', next);
  }

  function addHook() {
    updateField('hook_library', [
      ...(profile.hook_library || []),
      { id: `hook_${Date.now()}`, pattern: '', example: '', best_for: '' },
    ]);
  }

  function removeHook(index) {
    updateField(
      'hook_library',
      (profile.hook_library || []).filter((_, i) => i !== index),
    );
  }

  function updateFormat(index, key, value) {
    const next = [...(profile.formats || [])];
    next[index] = { ...next[index], [key]: value };
    updateField('formats', next);
  }

  function addFormat() {
    updateField('formats', [
      ...(profile.formats || []),
      {
        id: `format_${(profile.formats || []).length + 1}`,
        name: '',
        description: '',
        structure: [],
        best_emotion_types: [],
      },
    ]);
  }

  function removeFormat(index) {
    updateField(
      'formats',
      (profile.formats || []).filter((_, i) => i !== index),
    );
  }

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          <h1>ContentOps Studio</h1>
          <span>Phase 2 — Knowledge Layer</span>
        </div>

        <div className="sidebar-section">
          <label htmlFor="channel-select">Kênh đang chỉnh sửa</label>
          <select
            id="channel-select"
            className="channel-select"
            value={channelId}
            onChange={(e) => setChannelId(e.target.value)}
          >
            {channels.map((ch) => (
              <option key={ch.id} value={ch.id}>
                {ch.id} ({ch.platform})
              </option>
            ))}
          </select>
        </div>

        {activeChannel && (
          <div className="stats-box">
            <div className="stats-row">
              <span>Corpus đã nạp</span>
              <strong>{activeChannel.doc_count}</strong>
            </div>
            <div className="stats-row">
              <span>Đã embedding</span>
              <strong>{activeChannel.embedded_count}</strong>
            </div>
            <div className="stats-row">
              <span>Profile version</span>
              <strong>v{activeChannel.latest_profile_version}</strong>
            </div>
            <div className="stats-row">
              <span>Formats YAML</span>
              <strong>{activeChannel.formats.length}</strong>
            </div>
          </div>
        )}

        <nav className="nav">
          {TABS.map((t) => (
            <button
              key={t.id}
              className={tab === t.id ? 'active' : ''}
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>
      </aside>

      <main className="main">
        <div className="topbar">
          <div>
            <h2>{TABS.find((t) => t.id === tab)?.label}</h2>
            <p>
              {activeChannel
                ? `${activeChannel.niche}`
                : 'Đang tải thông tin kênh...'}
            </p>
          </div>
          <div className="save-bar">
            {tab === 'base' ? (
              <button
                className="btn btn-primary"
                onClick={handleSaveBaseRules}
                disabled={saving}
              >
                {saving ? 'Đang lưu...' : 'Lưu base.json'}
              </button>
            ) : (
              profile &&
              ['style', 'hooks', 'formats'].includes(tab) && (
                <button
                  className="btn btn-primary"
                  onClick={handleSaveProfile}
                  disabled={saving}
                >
                  {saving ? 'Đang lưu...' : 'Lưu phiên bản mới'}
                </button>
              )
            )}
          </div>
        </div>

        {status.message && (
          <div className={`banner ${status.type}`}>
            <span>{status.message}</span>
            <button
              type="button"
              className="banner-close"
              aria-label="Đóng thông báo"
              onClick={() => setStatus({ type: '', message: '' })}
            >
              ×
            </button>
          </div>
        )}

        {!profile && ['style', 'hooks', 'formats'].includes(tab) && (
          <div className="card">
            <h3>Chưa có Style Profile</h3>
            <p className="muted">
              Chạy lệnh sau để trích xuất phiên bản v1 từ corpus:
            </p>
            <pre>python3 -m src.knowledge.distill --channel {channelId || 'sketch_feelings'}</pre>
          </div>
        )}

        {tab === 'style' && profile && (
          <>
            <div className="card">
              <h3>Thông tin phiên bản</h3>
              <div className="grid-2">
                <div className="field">
                  <label>Phiên bản hiện tại</label>
                  <input value={`v${profile.version} (${profile.model_used || 'manual'})`} disabled />
                </div>
                <div className="field">
                  <label>Ghi chú cho lần lưu tiếp theo</label>
                  <input
                    value={profile.note || ''}
                    onChange={(e) => updateField('note', e.target.value)}
                    placeholder="Ví dụ: Chỉnh lại giọng ấm hơn và bỏ từ cấm..."
                  />
                </div>
              </div>
              <div className="field">
                <label>Giọng điệu (mỗi dòng 1 tính từ)</label>
                <textarea
                  value={linesToText(profile.tone)}
                  onChange={(e) => updateField('tone', textToLines(e.target.value))}
                />
              </div>
            </div>

            <div className="card">
              <h3>Nhịp câu & Từ vựng</h3>
              <div className="grid-2">
                <div className="field">
                  <label>Tóm tắt nhịp câu</label>
                  <textarea
                    value={profile.sentence_rhythm?.summary || ''}
                    onChange={(e) =>
                      updateNested('sentence_rhythm', 'summary', e.target.value)
                    }
                  />
                </div>
                <div className="field">
                  <label>Độ dài câu trung bình</label>
                  <input
                    value={profile.sentence_rhythm?.avg_sentence_length || ''}
                    onChange={(e) =>
                      updateNested('sentence_rhythm', 'avg_sentence_length', e.target.value)
                    }
                  />
                  <label style={{ marginTop: 10 }}>Ghi chú nhịp (mỗi dòng 1 ý)</label>
                  <textarea
                    value={linesToText(profile.sentence_rhythm?.pacing_notes)}
                    onChange={(e) =>
                      updateNested('sentence_rhythm', 'pacing_notes', textToLines(e.target.value))
                    }
                  />
                </div>
              </div>

              <div className="grid-2">
                <div className="field">
                  <label>Xưng hô (mỗi dòng 1 mục)</label>
                  <textarea
                    value={linesToText(profile.vocabulary?.pronouns)}
                    onChange={(e) =>
                      updateNested('vocabulary', 'pronouns', textToLines(e.target.value))
                    }
                  />
                </div>
                <div className="field">
                  <label>Từ ngữ ưa dùng (mỗi dòng 1 từ)</label>
                  <textarea
                    value={linesToText(profile.vocabulary?.preferred_words)}
                    onChange={(e) =>
                      updateNested('vocabulary', 'preferred_words', textToLines(e.target.value))
                    }
                  />
                </div>
              </div>
            </div>

            <div className="card">
              <h3>Mở bài, Kết bài & Cụm cấm riêng</h3>
              <div className="grid-2">
                <div className="field">
                  <label>Cách mở bài (mỗi dòng 1 kiểu)</label>
                  <textarea
                    value={linesToText(profile.openings)}
                    onChange={(e) => updateField('openings', textToLines(e.target.value))}
                  />
                </div>
                <div className="field">
                  <label>Cách kết bài (mỗi dòng 1 kiểu)</label>
                  <textarea
                    value={linesToText(profile.endings)}
                    onChange={(e) => updateField('endings', textToLines(e.target.value))}
                  />
                </div>
              </div>
              <div className="field">
                <label>Cụm từ cấm riêng của kênh (mỗi dòng 1 cụm)</label>
                <textarea
                  value={linesToText(profile.banned_phrases)}
                  onChange={(e) => updateField('banned_phrases', textToLines(e.target.value))}
                />
              </div>
            </div>

            <div className="card">
              <h3>Đoạn mẫu tiêu biểu ({(profile.examples || []).length})</h3>
              {(profile.examples || []).map((ex, idx) => (
                <div key={idx} className="item-card">
                  <div className="item-header">
                    <span className="badge">{ex.topic}</span>
                  </div>
                  <p style={{ margin: '0 0 8px' }}>{ex.excerpt}</p>
                  <p className="muted" style={{ margin: 0 }}>
                    Lý do hợp giọng: {ex.why_it_fits}
                  </p>
                </div>
              ))}
            </div>
          </>
        )}

        {tab === 'hooks' && profile && (
          <div className="card">
            <div className="item-header">
              <h3 style={{ margin: 0 }}>
                Hook Library ({(profile.hook_library || []).length})
              </h3>
              <button className="btn btn-sm" onClick={addHook}>
                + Thêm hook
              </button>
            </div>
            {(profile.hook_library || []).map((hook, idx) => (
              <div key={idx} className="item-card">
                <div className="item-header">
                  <span className="badge">{hook.id}</span>
                  <button className="btn btn-danger btn-sm" onClick={() => removeHook(idx)}>
                    Xóa
                  </button>
                </div>
                <div className="grid-2">
                  <div className="field">
                    <label>Mã hook</label>
                    <input
                      value={hook.id || ''}
                      onChange={(e) => updateHook(idx, 'id', e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label>Phù hợp với</label>
                    <input
                      value={hook.best_for || ''}
                      onChange={(e) => updateHook(idx, 'best_for', e.target.value)}
                    />
                  </div>
                </div>
                <div className="field">
                  <label>Mẫu câu hook</label>
                  <input
                    value={hook.pattern || ''}
                    onChange={(e) => updateHook(idx, 'pattern', e.target.value)}
                  />
                </div>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>Ví dụ thực tế</label>
                  <textarea
                    value={hook.example || ''}
                    onChange={(e) => updateHook(idx, 'example', e.target.value)}
                  />
                </div>
              </div>
            ))}
          </div>
        )}

        {tab === 'formats' && profile && (
          <div className="card">
            <div className="item-header">
              <h3 style={{ margin: 0 }}>
                Format Pool ({(profile.formats || []).length})
              </h3>
              <button className="btn btn-sm" onClick={addFormat}>
                + Thêm format
              </button>
            </div>
            <p className="muted">
              Khi bấm Lưu phiên bản mới, danh sách ID format sẽ tự động đồng bộ vào{' '}
              <code>channels/{channelId}.yaml</code>.
            </p>
            {(profile.formats || []).map((fmt, idx) => (
              <div key={idx} className="item-card">
                <div className="item-header">
                  <span className="badge">{fmt.id}</span>
                  <button className="btn btn-danger btn-sm" onClick={() => removeFormat(idx)}>
                    Xóa
                  </button>
                </div>
                <div className="grid-2">
                  <div className="field">
                    <label>Format ID (snake_case)</label>
                    <input
                      value={fmt.id || ''}
                      onChange={(e) => updateFormat(idx, 'id', e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label>Tên hiển thị</label>
                    <input
                      value={fmt.name || ''}
                      onChange={(e) => updateFormat(idx, 'name', e.target.value)}
                    />
                  </div>
                </div>
                <div className="field">
                  <label>Mô tả</label>
                  <input
                    value={fmt.description || ''}
                    onChange={(e) => updateFormat(idx, 'description', e.target.value)}
                  />
                </div>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>Cấu trúc từng bước (mỗi dòng 1 bước)</label>
                  <textarea
                    value={linesToText(fmt.structure)}
                    onChange={(e) =>
                      updateFormat(idx, 'structure', textToLines(e.target.value))
                    }
                  />
                </div>
              </div>
            ))}
          </div>
        )}

        {tab === 'base' && (
          <div className="card">
            <h3>Chỉnh sửa profiles/base.json</h3>
            <p className="muted">
              Quy tắc chung áp dụng cho tất cả kênh: không bịa thông tin, cụm sáo rỗng, bản quyền và công bố AI.
            </p>
            <div className="field">
              <textarea
                className="mono"
                value={baseRulesText}
                onChange={(e) => setBaseRulesText(e.target.value)}
                style={{ minHeight: 420 }}
              />
            </div>
          </div>
        )}

        {tab === 'retrieve' && (
          <div className="card">
            <h3>Thử truy xuất ví dụ liên quan (pgvector)</h3>
            <form className="search-row" onSubmit={handleRetrieve}>
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Nhập chủ đề hoặc cảm xúc, ví dụ: nhớ một nơi mình chưa từng đến..."
              />
              <button className="btn btn-primary" type="submit">
                Tìm kiếm
              </button>
            </form>
            {results.map((hit) => (
              <div key={hit.id} className="item-card">
                <div className="item-header">
                  <strong>{hit.topic}</strong>
                  <span className="badge">cosine {(hit.similarity * 100).toFixed(1)}%</span>
                </div>
                <p style={{ margin: '0 0 8px' }}>{hit.story_excerpt}...</p>
                {hit.definition_text && (
                  <p className="muted" style={{ margin: 0 }}>
                    [DEFINITION] {hit.definition_text}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}

        {tab === 'pipeline' && <PipelineTab channelId={channelId} notify={notify} />}

        {tab === 'video' && <VideoStudioTab channelId={channelId} notify={notify} />}

        {tab === 'antislop' && <AntiSlopTab channelId={channelId} notify={notify} />}

        {tab === 'eval' && <EvalTab channelId={channelId} notify={notify} />}

        {tab === 'history' && (
          <div className="card">
            <h3>Lịch sử phiên bản ({versions.length})</h3>
            {versions.length === 0 && (
              <p className="muted">Chưa có phiên bản nào được lưu.</p>
            )}
            {versions.map((ver) => (
              <div key={ver.id} className="version-row">
                <div>
                  <strong>v{ver.version}</strong>{' '}
                  <span className="muted">
                    — {ver.note || 'Không có ghi chú'} ({ver.hook_count} hooks, {ver.format_count} formats)
                  </span>
                </div>
                <button
                  className="btn btn-sm"
                  onClick={() => handleLoadVersion(ver.version)}
                >
                  Nạp phiên bản
                </button>
              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
