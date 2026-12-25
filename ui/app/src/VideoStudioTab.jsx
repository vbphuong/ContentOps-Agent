import React, { useEffect, useRef, useState } from 'react';

export default function VideoStudioTab({ channelId, notify }) {
  const [videos, setVideos] = useState([]);
  const [selectedId, setSelectedId] = useState('');
  const [musicList, setMusicList] = useState([]);
  const [media, setMedia] = useState(null);
  const [storyboard, setStoryboard] = useState(null);
  const [busy, setBusy] = useState(false);

  const [defVoice, setDefVoice] = useState('definition_female');
  const [narratorMode, setNarratorMode] = useState('upload');
  const [motionMode, setMotionMode] = useState('ken_burns');
  const [consistentCharacter, setConsistentCharacter] = useState(true);
  const [musicFile, setMusicFile] = useState('');
  const [burnSubtitles, setBurnSubtitles] = useState(true);
  const [audioBust, setAudioBust] = useState(0);
  const [videoBust, setVideoBust] = useState(0);

  // Browser microphone recording state
  const [recording, setRecording] = useState(false);
  const [recordedBlob, setRecordedBlob] = useState(null);
  const [recordedUrl, setRecordedUrl] = useState('');
  const recorderRef = useRef(null);
  const chunksRef = useRef([]);

  async function loadLists() {
    if (!channelId) return;
    const [vRes, mRes] = await Promise.all([
      fetch(`/api/channels/${channelId}/videos`),
      fetch(`/api/channels/${channelId}/assets/music`),
    ]);
    if (vRes.ok) {
      const vData = await vRes.json();
      setVideos(vData);
      if (!selectedId && vData.length > 0) setSelectedId(vData[0].id);
    }
    if (mRes.ok) {
      const mData = await mRes.json();
      setMusicList(mData);
    }
  }

  async function loadMedia(vid) {
    if (!vid) return;
    const res = await fetch(`/api/videos/${encodeURIComponent(vid)}/media`);
    if (res.ok) {
      const data = await res.json();
      setMedia(data);
      setStoryboard(data.storyboard);
      if (data.storyboard) {
        setDefVoice(data.storyboard.definition_voice || 'definition_female');
        setMusicFile(data.storyboard.music_filename || '');
        setBurnSubtitles(data.storyboard.burn_subtitles ?? true);
      }
    }
  }

  useEffect(() => {
    loadLists();
    setSelectedId('');
    setMedia(null);
    setStoryboard(null);
  }, [channelId]);

  useEffect(() => {
    setMedia(null);
    setStoryboard(null);
    if (selectedId) {
      loadMedia(selectedId);
      setRecordedBlob(null);
      setRecordedUrl('');
    }
  }, [selectedId]);

  async function handleGenerateStoryboard() {
    if (!selectedId) return;
    setBusy(true);
    try {
      const res = await fetch(`/api/videos/${encodeURIComponent(selectedId)}/storyboard`, {
        method: 'POST',
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Không tạo được storyboard');
      setStoryboard(data);
      await loadMedia(selectedId);
      notify('ok', `Đã tạo storyboard gồm ${data.scenes.length} cảnh.`);
    } catch (err) {
      notify('err', err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveStoryboard() {
    if (!selectedId || !storyboard) return;
    setBusy(true);
    try {
      const res = await fetch(`/api/videos/${encodeURIComponent(selectedId)}/storyboard`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(storyboard),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Lưu storyboard thất bại');
      setStoryboard(data);
      notify('ok', 'Đã lưu thay đổi storyboard.');
    } catch (err) {
      notify('err', err.message);
    } finally {
      setBusy(false);
    }
  }

  function updateScene(idx, key, val) {
    setStoryboard((prev) => {
      const next = [...prev.scenes];
      next[idx] = { ...next[idx], [key]: val };
      return { ...prev, scenes: next };
    });
  }

  async function startRecording() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };
      recorder.onstop = () => {
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || 'audio/webm' });
        setRecordedBlob(blob);
        setRecordedUrl(URL.createObjectURL(blob));
        stream.getTracks().forEach((t) => t.stop());
      };
      recorderRef.current = recorder;
      recorder.start();
      setRecording(true);
    } catch (err) {
      notify('err', `Không truy cập được microphone: ${err.message}`);
    }
  }

  function stopRecording() {
    if (recorderRef.current && recording) {
      recorderRef.current.stop();
      setRecording(false);
    }
  }

  async function uploadAudioBlob(blob, filename) {
    if (!selectedId || !blob) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('file', blob, filename);
      const res = await fetch(`/api/videos/${encodeURIComponent(selectedId)}/narrator-audio`, {
        method: 'POST',
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Tải lên file ghi âm thất bại');
      await loadMedia(selectedId);
      setAudioBust((n) => n + 1);
      notify('ok', `Đã lưu giọng đọc (${data.duration_sec}s).`);
    } catch (err) {
      notify('err', err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleFileInput(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    await uploadAudioBlob(file, file.name);
  }

  async function handleRender() {
    if (!selectedId) return;
    setBusy(true);
    try {
      if (storyboard) {
        await fetch(`/api/videos/${encodeURIComponent(selectedId)}/storyboard`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(storyboard),
        });
      }
      const res = await fetch(`/api/videos/${encodeURIComponent(selectedId)}/render`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          definition_voice: defVoice,
          music_filename: musicFile,
          burn_subtitles: burnSubtitles,
          narrator_mode: narratorMode,
          motion_mode: motionMode,
          consistent_character: consistentCharacter,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Dựng video thất bại');
      await loadMedia(selectedId);
      await loadLists();
      setVideoBust((n) => n + 1);
      notify(
        'ok',
        `Dựng video xong (${data.duration_sec}s, ảnh mới: ${data.new_images_generated}, chi phí ước tính: $${data.estimated_cost_usd}).`,
      );
    } catch (err) {
      notify('err', err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="card">
        <div className="item-header" style={{ flexWrap: 'wrap', gap: 10 }}>
          <div style={{ flex: 1, minWidth: 260 }}>
            <label style={{ display: 'block', fontSize: 12, fontWeight: 600, color: 'var(--text-muted)', marginBottom: 6 }}>
              Chọn video đã duyệt
            </label>
            <select
              className="channel-select"
              value={selectedId}
              onChange={(e) => setSelectedId(e.target.value)}
            >
              {videos.map((v) => (
                <option key={v.id} value={v.id}>
                  [{v.status}] {v.idea.slice(0, 72)}
                </option>
              ))}
            </select>
          </div>
          <button
            className="btn btn-primary"
            disabled={busy || !selectedId}
            onClick={handleGenerateStoryboard}
          >
            {storyboard ? 'Tạo lại storyboard' : 'Bước 1: Tạo storyboard'}
          </button>
        </div>
        {videos.length === 0 && (
          <p className="muted" style={{ marginBottom: 0 }}>
            Chưa có video nào trong DB. Hãy duyệt ít nhất 1 script ở tab <strong>Script Pipeline</strong>.
          </p>
        )}
      </div>

      {storyboard && (
        <>
          <div className="card">
            <div className="item-header">
              <div>
                <h3 style={{ margin: 0 }}>Bước 2: Giọng đọc của bạn (Hook + Story)</h3>
                <p className="muted" style={{ margin: '4px 0 0' }}>
                  Ghi âm trực tiếp ngay trên web, nghe lại, hoặc tải file âm thanh có sẵn.
                </p>
              </div>
              {media?.has_narrator_audio && (
                <span className="badge">Đã có audio · {storyboard.narrator_duration_sec}s</span>
              )}
            </div>

            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center', marginBottom: 12 }}>
              {!recording ? (
                <button className="btn btn-primary btn-sm" type="button" onClick={startRecording} disabled={busy}>
                  ● Bắt đầu ghi âm
                </button>
              ) : (
                <button className="btn btn-danger btn-sm" type="button" onClick={stopRecording}>
                  ■ Dừng ghi âm
                </button>
              )}

              <label className="btn btn-sm" style={{ cursor: 'pointer' }}>
                Tải file âm thanh
                <input
                  type="file"
                  accept="audio/*"
                  onChange={handleFileInput}
                  style={{ display: 'none' }}
                />
              </label>
            </div>

            {recordedUrl && (
              <div className="item-card" style={{ marginBottom: 12 }}>
                <div className="item-header">
                  <strong>Bản ghi mới (chưa lưu)</strong>
                  <button
                    className="btn btn-primary btn-sm"
                    disabled={busy}
                    onClick={() => uploadAudioBlob(recordedBlob, 'recording.webm')}
                  >
                    Lưu bản ghi âm này
                  </button>
                </div>
                <audio controls src={recordedUrl} style={{ width: '100%' }} />
              </div>
            )}

            {media?.has_narrator_audio && (
              <div className="item-card" style={{ marginBottom: 0 }}>
                <strong style={{ display: 'block', marginBottom: 6 }}>
                  Giọng đọc đã lưu ({storyboard.narrator_duration_sec}s)
                </strong>
                <audio
                  controls
                  src={`/api/videos/${encodeURIComponent(selectedId)}/narrator-audio?t=${audioBust}`}
                  style={{ width: '100%' }}
                />
              </div>
            )}
          </div>

          <div className="card">
            <div className="item-header">
              <h3 style={{ margin: 0 }}>Storyboard ({storyboard.scenes.length} cảnh)</h3>
              <button className="btn btn-sm" disabled={busy} onClick={handleSaveStoryboard}>
                Lưu storyboard
              </button>
            </div>
            <p className="muted" style={{ marginTop: 0 }}>
              Chỉnh sửa prompt tiếng Anh để đổi hình minh họa từng cảnh (ảnh không đổi sẽ được lấy từ cache miễn phí).
            </p>

            {storyboard.scenes.map((sc, idx) => (
              <div key={sc.index} className="item-card">
                <div className="item-header">
                  <strong>
                    Cảnh {sc.index} {sc.role === 'definition' ? '(Định nghĩa — Viettel AI)' : '(Narrator — giọng bạn)'}
                  </strong>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    <span className="muted" style={{ fontSize: 12 }}>Giây (tùy chọn):</span>
                    <input
                      type="number"
                      step="0.1"
                      min="1"
                      placeholder="auto"
                      value={sc.duration_sec ?? ''}
                      onChange={(e) =>
                        updateScene(idx, 'duration_sec', e.target.value ? Number(e.target.value) : null)
                      }
                      style={{ width: 76, padding: '4px 6px' }}
                    />
                  </div>
                </div>
                <div className="field">
                  <label>Lời đọc / phụ đề</label>
                  <textarea
                    value={sc.narration}
                    onChange={(e) => {
                      updateScene(idx, 'narration', e.target.value);
                      updateScene(idx, 'on_screen_text', e.target.value);
                    }}
                    style={{ minHeight: 64 }}
                  />
                </div>
                <div className="field" style={{ marginBottom: 0 }}>
                  <label>Prompt tạo ảnh (Flux — 9:16)</label>
                  <textarea
                    value={sc.image_prompt}
                    onChange={(e) => updateScene(idx, 'image_prompt', e.target.value)}
                    style={{ minHeight: 60 }}
                  />
                </div>
              </div>
            ))}
          </div>

          <div className="card">
            <h3>Bước 3: Giọng đọc, Chuyển động & Dựng video MP4 (9:16)</h3>
            <div className="grid-2">
              <div className="field">
                <label>Giọng đọc Hook + Story (toàn video)</label>
                <select
                  className="channel-select"
                  value={narratorMode}
                  onChange={(e) => setNarratorMode(e.target.value)}
                >
                  <option value="upload">Dùng giọng của bạn (đã ghi âm / tải lên ở Bước 2)</option>
                  <option value="tts_male">Đọc full bằng Nam — Nam Khánh (Viettel AI)</option>
                  <option value="tts_female">Đọc full bằng Nữ — Phương Trang (Viettel AI)</option>
                </select>
              </div>
              <div className="field">
                <label>Giọng đọc phần [DEFINITION] (Viettel AI)</label>
                <select
                  className="channel-select"
                  value={defVoice}
                  onChange={(e) => setDefVoice(e.target.value)}
                >
                  <option value="definition_female">Nữ — Phương Trang (hn-phuongtrang)</option>
                  <option value="definition_male">Nam — Nam Khánh (hn-namkhanh)</option>
                </select>
              </div>
            </div>
            <div className="grid-2">
              <div className="field">
                <label>Chuyển động hình ảnh</label>
                <select
                  className="channel-select"
                  value={motionMode}
                  onChange={(e) => setMotionMode(e.target.value)}
                >
                  <option value="ken_burns">Ken Burns zoom mượt (miễn phí, $0)</option>
                  <option value="ai_video">AI Video chuyển động theo ngữ cảnh từng cảnh (fal.ai LTX-Video)</option>
                </select>
              </div>
              <div className="field">
                <label>Nhạc nền (`assets/music/`)</label>
                <select
                  className="channel-select"
                  value={musicFile}
                  onChange={(e) => setMusicFile(e.target.value)}
                >
                  <option value="">Không dùng nhạc nền</option>
                  {musicList.map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
              </div>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
                <label style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 13 }}>
                  <input
                    type="checkbox"
                    checked={burnSubtitles}
                    onChange={(e) => setBurnSubtitles(e.target.checked)}
                  />
                  Chèn phụ đề tiếng Việt + SFX (`whoosh`)
                </label>
                <label style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 13 }}>
                  <input
                    type="checkbox"
                    checked={consistentCharacter}
                    onChange={(e) => setConsistentCharacter(e.target.checked)}
                  />
                  Đồng nhất nhân vật (FLUX Kontext — lấy Cảnh 1 làm mẫu)
                </label>
              </div>
              <button
                className="btn btn-primary"
                disabled={busy || (narratorMode === 'upload' && !media?.has_narrator_audio)}
                onClick={handleRender}
              >
                {busy ? 'Đang tạo media & ghép ffmpeg...' : 'Dựng video MP4 (9:16)'}
              </button>
            </div>
            {narratorMode === 'upload' && !media?.has_narrator_audio && (
              <p className="muted" style={{ marginBottom: 0 }}>
                Hãy lưu giọng đọc ở Bước 2, hoặc đổi sang <strong>Đọc full bằng Nam/Nữ (Viettel AI)</strong>.
              </p>
            )}
          </div>
        </>
      )}

      {media?.has_output_mp4 && (
        <div className="card">
          <div className="item-header">
            <h3 style={{ margin: 0 }}>Bước 4: Xem trước & Tải video</h3>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <span className="badge">
                Chi phí ước tính: ${(storyboard?.estimated_cost_usd || 0).toFixed(3)} / $0.50
              </span>
              <a
                className="btn btn-primary btn-sm"
                href={`/api/videos/${encodeURIComponent(selectedId)}/output.mp4`}
                download
                style={{ textDecoration: 'none' }}
              >
                Tải MP4
              </a>
            </div>
          </div>

          <div className="grid-2" style={{ alignItems: 'start' }}>
            <video
              controls
              src={`/api/videos/${encodeURIComponent(selectedId)}/output.mp4?t=${videoBust}`}
              style={{ width: '100%', maxWidth: 320, borderRadius: 12, background: '#000' }}
            />
            {media.caption && (
              <div className="stats-box">
                <div><strong>Tiêu đề:</strong> {media.caption.title}</div>
                <div style={{ marginTop: 6 }}><strong>Caption:</strong> {media.caption.caption}</div>
                <div style={{ marginTop: 6 }}>
                  <strong>Hashtags:</strong> {(media.caption.hashtags || []).join(' ')}
                </div>
                <div style={{ marginTop: 8 }} className="muted">
                  <strong>Ghi chú công bố AI:</strong> {media.caption.ai_disclosure_note}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}
