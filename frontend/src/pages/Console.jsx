import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../lib/api';
import { useAuth } from '../lib/auth';
import { ErrorBanner, RiskBadge, Loading } from '../components/UI';

const stages = [
  ['Image quality', 'Resolution + sharpness'],
  ['OCR + MRZ', 'Identity field extraction'],
  ['Validation', 'Rules + checksums'],
  ['Tampering', 'Integrity indicators'],
  ['Face match', 'Reference comparison'],
  ['Risk score', 'Decision support output'],
];

export default function Console() {
  const { user } = useAuth();
  const [file, setFile] = useState(null);
  const [face, setFace] = useState(null);
  const [docUrl, setDocUrl] = useState('');
  const [faceUrl, setFaceUrl] = useState('');
  const [stats, setStats] = useState(null);
  const [recent, setRecent] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState(null);
  const [pipeline, setPipeline] = useState(false);
  const [pipelineStage, setPipelineStage] = useState(0);
  const [sampleDoc, setSampleDoc] = useState('');
  const [sampleFace, setSampleFace] = useState('');
  const [camera, setCamera] = useState(null);

  const docInput = useRef(null);
  const faceInput = useRef(null);

  const load = async () => {
    try {
      setError('');
      const [a, b] = await Promise.all([
        api.stats(),
        api.screenings({ page: 1, page_size: 5 }),
      ]);
      setStats(a);
      setRecent(b);
    } catch (e) {
      setError(e.message);
    }
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => () => {
    if (docUrl?.startsWith('blob:')) URL.revokeObjectURL(docUrl);
    if (faceUrl?.startsWith('blob:')) URL.revokeObjectURL(faceUrl);
  }, [docUrl, faceUrl]);

  const setLocalFile = (f, setter, setUrl, sampleSetter) => {
    if (!f) return;
    setter(f);
    setUrl(prev => {
      if (prev?.startsWith('blob:')) URL.revokeObjectURL(prev);
      return URL.createObjectURL(f);
    });
    sampleSetter('');
  };

  const fetchSample = async (url, name, setter, setUrl) => {
    const response = await fetch(url, { credentials: 'include' });
    if (!response.ok) throw new Error('Sample assets could not be loaded.');
    const blob = await response.blob();
    const f = new File([blob], name, { type: blob.type || 'image/png' });
    setter(f);
    setUrl(url);
    return f;
  };

  const choose = async kind => {
    setError('');
    try {
      if (kind === 'genuine' || kind === 'altered') {
        const name = kind === 'genuine' ? 'demo_genuine.png' : 'demo_altered.png';
        await fetchSample(api.sample(name), name, setFile, setDocUrl);
        setSampleDoc(kind);
      } else {
        const name = kind === 'match' ? 'face-genuine.png' : 'face-altered.png';
        await fetchSample(api.sample(name), name, setFace, setFaceUrl);
        setSampleFace(kind);
      }
    } catch (e) {
      setError(e.message);
    }
  };

  const openCamera = mode => {
    setError('');
    setCamera({ mode });
  };

  const handleCameraCapture = (captured, mode) => {
    if (mode === 'document') {
      setLocalFile(captured, setFile, setDocUrl, setSampleDoc);
    } else {
      setLocalFile(captured, setFace, setFaceUrl, setSampleFace);
    }
    setCamera(null);
  };

  useEffect(() => {
    if (!busy) return;
    setPipelineStage(1);
    const timers = [2, 3, 4, 5].map((stage, i) => setTimeout(() => setPipelineStage(stage), 700 * (i + 1)));
    return () => timers.forEach(clearTimeout);
  }, [busy]);

  const run = async () => {
    if (!file) {
      setError('Upload a document image, capture one with the camera, or choose a document sample first.');
      return;
    }
    setBusy(true);
    setPipeline(true);
    setPipelineStage(0);
    setError('');
    try {
      let result;
      // The deterministic demo endpoint is used only when a document sample
      // was explicitly selected. A camera/uploaded document always uses the
      // real backend pipeline.
      if (sampleDoc) {
        const faceKind = sampleFace === 'mismatch' ? 'altered' : 'genuine';
        result = await api.demo(file, face, sampleDoc, face ? faceKind : 'none');
      } else {
        result = await api.screen(file, face);
      }
      setSelected(await api.screening(result.id));
      setPipelineStage(6);
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const resetScreening = () => {
    setFile(null);
    setFace(null);
    setDocUrl('');
    setFaceUrl('');
    setSampleDoc('');
    setSampleFace('');
    setSelected(null);
    setPipeline(false);
    setPipelineStage(0);
    setError('');
  };

  return (
    <main className="wrap console-page">
      <div className="console-heading">
        <div>
          <div className="eyebrow">New screening</div>
          <h1 className="page-title">Screen a document</h1>
          <p className="lede">Upload a passport / ID image or capture it directly from a camera. Add a reference face for comparison, then inspect every stage of the evidence chain.</p>
        </div>
        <div className="console-actions">
          <button className="btn small" onClick={load}>↻ Refresh</button>
          <Link className="btn small" to="/audit">View audit trail</Link>
          {(file || face || selected) && <button className="btn small ghost" onClick={resetScreening}>New case</button>}
        </div>
      </div>

      <ErrorBanner error={error} />

      <section className="stats" aria-label="Screening statistics">
        <Stat label="Total screened" value={stats?.total} href="/audit" link="View all records →" />
        <Stat label="High / critical risk" value={stats?.high_or_critical} href="/audit" link="View high risk →" risk />
        {user?.role !== 'officer' && <Stat label="Flagged for supervisor" value={stats?.flagged} href="/supervisor" link="Open supervisor queue →" />}
        {user?.role === 'officer' ? <Stat label="Risk signals" value="5" link="Fixed weighting · evidence first" /> : <Stat label="Cleared low risk" value={stats?.low} href="/audit" link="View cleared →" clear />}
      </section>

      <div className="console-layout">
        <section className="panel intake-panel">
          <div className="panel-header">
            <div>
              <div className="eyebrow">01 · Evidence intake</div>
              <h2 className="panel-title">Identity document & reference face</h2>
              <p className="panel-subtitle">Choose an image, drag one into a drop zone, or use the camera for a live capture.</p>
            </div>
            <span className="tag tag-p2">SUPPORTED: JPG · PNG · WEBP</span>
          </div>

          <div className="intake-grid">
            <EvidenceInput
              title="Identity document"
              subtitle="Passport / ID biodata page"
              url={docUrl}
              file={file}
              inputRef={docInput}
              face={false}
              onChange={f => setLocalFile(f, setFile, setDocUrl, setSampleDoc)}
              onCamera={() => openCamera('document')}
              onClear={() => {
                setFile(null); setDocUrl(''); setSampleDoc('');
              }}
            />
            <EvidenceInput
              title="Reference face"
              subtitle="Live or reference portrait"
              url={faceUrl}
              file={face}
              inputRef={faceInput}
              face
              onChange={f => setLocalFile(f, setFace, setFaceUrl, setSampleFace)}
              onCamera={() => openCamera('face')}
              onClear={() => {
                setFace(null); setFaceUrl(''); setSampleFace('');
              }}
            />
          </div>

          <div className="capture-tools">
            <div className="capture-tool-copy">
              <strong>Real capture workflow</strong>
              <span>Camera capture stays in the browser until you choose to run the screening.</span>
            </div>
            <div className="capture-tool-actions">
              <button className="btn small" onClick={() => openCamera('document')}>▣ Scan document</button>
              <button className="btn small" onClick={() => openCamera('face')}>◯ Capture face</button>
            </div>
          </div>

          <div className="sample-area">
            <div className="sample-area-header">
              <div>
                <div className="field-label">Quick samples</div>
                <span>Use the synthetic specimens for a deterministic demo.</span>
              </div>
              <span className="tag tag-p1">SPECIMEN / NOT A TRAVEL DOCUMENT</span>
            </div>
            <div className="sample-groups">
              <div className="sample-group">
                <span className="sample-group-title">Document</span>
                <div className="sample-row">
                  <SampleButton active={sampleDoc === 'genuine'} icon="✓" good title="Genuine specimen" sub="Valid checks" onClick={() => choose('genuine')} />
                  <SampleButton active={sampleDoc === 'altered'} icon="!" title="Altered specimen" sub="Integrity issue" onClick={() => choose('altered')} />
                </div>
              </div>
              <div className="sample-group">
                <span className="sample-group-title">Reference face</span>
                <div className="sample-row">
                  <SampleButton active={sampleFace === 'match'} icon="✓" good title="Matching portrait" sub="Same individual" onClick={() => choose('match')} />
                  <SampleButton active={sampleFace === 'mismatch'} icon="≠" title="Different portrait" sub="Mismatch demo" onClick={() => choose('mismatch')} />
                </div>
              </div>
            </div>
          </div>

          <div className="intake-footer">
            <div className="security-note"><b>Demo safety:</b> bundled samples are synthetic and visibly marked. They are intended to exercise OCR, MRZ, validation and tamper checks without reproducing real passport security features.</div>
            <button className="btn primary run-button" disabled={busy || !file} onClick={run}>
              {busy ? 'Running verification pipeline…' : 'Run screening →'}
            </button>
          </div>
        </section>

        <aside className="screening-sidebar">
          <section className="panel pipeline-panel">
            <div className="panel-header">
              <div>
                <div className="eyebrow">02 · Screening flow</div>
                <h2 className="panel-title">Verification pipeline</h2>
              </div>
              <span className={`status-badge ${pipeline ? 'verified' : 'pending'}`}>{pipeline ? 'Running / complete' : 'Ready'}</span>
            </div>
            <div className="pipeline-list">
              {stages.map(([name, detail], index) => (
                <div className={`pipeline-step ${pipeline && pipelineStage >= index + 1 ? 'active complete' : pipeline && pipelineStage === index ? 'active current' : ''}`} key={name}>
                  <div className="pipeline-number">{index + 1}</div>
                  <div className="pipeline-copy"><strong>{name}</strong><span>{detail}</span></div>
                  <span className="pipeline-state">{pipelineStage >= index + 1 ? '✓' : pipelineStage === index ? '…' : '—'}</span>
                </div>
              ))}
            </div>
          </section>

          <section className="panel recent-panel">
            <div className="panel-header">
              <div>
                <div className="eyebrow">03 · Recent records</div>
                <h2 className="panel-title">Latest screenings</h2>
              </div>
              <Link className="btn small ghost" to="/audit">View all →</Link>
            </div>
            {recent ? <RecordTable items={recent.items} onSelect={async r => {
              try { setError(''); setSelected(await api.screening(r.id)); setPipeline(true); setPipelineStage(6); }
              catch (e) { setError(e.message); }
            }} /> : <Loading text="Loading recent records…" />}
          </section>
        </aside>
      </div>

      {selected ? <Evidence screening={selected} /> : (
        <section className="panel results-empty-panel">
          <div className="empty-state large">
            <div className="empty-icon">▣</div>
            <div className="empty-title">No screening result selected</div>
            <div className="empty-copy">Run a document through the pipeline to see extracted fields, validation checks, tamper indicators, face similarity and the explainable risk score here.</div>
          </div>
        </section>
      )}

      {camera && <CameraModal mode={camera.mode} onClose={() => setCamera(null)} onCapture={handleCameraCapture} />}
    </main>
  );
}

function Stat({ label, value, href, link, risk, clear }) {
  return <div className={`stat ${risk ? 'risk' : ''} ${clear ? 'clear' : ''}`}>
    <div className="stat-top"><span className="stat-dot" /></div>
    <div className="num">{value ?? '—'}</div>
    <div className="lbl">{label}</div>
    {href ? <Link className="stat-link" to={href}>{link}</Link> : <span className="stat-link muted">{link}</span>}
  </div>;
}

function EvidenceInput({ title, subtitle, url, file, inputRef, face, onChange, onCamera, onClear }) {
  const handleDrop = e => {
    e.preventDefault();
    const dropped = e.dataTransfer.files?.[0];
    if (dropped) onChange(dropped);
  };
  return (
    <div className="evidence-input-card">
      <div className="evidence-input-heading">
        <div><span className="field-label">{face ? '02 · Reference face' : '01 · Identity document'}</span><strong>{title}</strong><small>{subtitle}</small></div>
        {file && <button className="icon-button" onClick={onClear} title="Remove image">×</button>}
      </div>
      <label className={`uploader ${url ? 'has-file' : ''}`} onDragOver={e => e.preventDefault()} onDrop={handleDrop}>
        <input ref={inputRef} type="file" accept="image/jpeg,image/png,image/webp" capture={face ? 'user' : 'environment'} onChange={e => onChange(e.target.files?.[0])} />
        {url ? <div className="thumb-wrap"><img src={url} alt={face ? 'Reference face preview' : 'Identity document preview'} /><div className="scanline" /></div> : <div className="upload-placeholder"><div className="upload-icon">{face ? '◯' : '↑'}</div><strong>Drop image here or click to browse</strong><span>{face ? 'JPG · PNG · WEBP' : 'Passport / ID page · JPG · PNG · WEBP'}</span></div>}
      </label>
      <div className="input-actions">
        <button className="btn small" type="button" onClick={() => inputRef.current?.click()}>{url ? 'Replace image' : 'Choose image'}</button>
        <button className="btn small" type="button" onClick={onCamera}>{face ? 'Use camera' : 'Scan with camera'}</button>
      </div>
    </div>
  );
}

function SampleButton({ icon, good, title, sub, active, onClick }) {
  return <button type="button" className={`sample-option ${active ? 'selected' : ''}`} aria-pressed={active} onClick={onClick}>
    <span className={`sample-option-icon ${good ? 'sample-icon-good' : 'sample-icon-alert'}`}>{icon}</span>
    <span className="sample-option-copy"><b>{title}</b><small>{sub}</small></span>
    <span className="sample-option-state">{active ? 'Selected' : 'Select'}</span>
  </button>;
}

function RecordTable({ items, onSelect }) {
  return <div className="table-scroll"><table className="clean recent-table"><thead><tr><th>Case</th><th>Risk</th><th>Score</th><th>Time</th></tr></thead><tbody>
    {items?.length ? items.map(r => <tr key={r.id} onClick={() => onSelect(r)}><td><strong>{r.screening_code}</strong><small>{r.officer_badge_id} · {r.document_filename}</small></td><td><RiskBadge level={r.risk.level} /></td><td className="score-cell">{r.risk.score}/100</td><td>{new Date(r.created_at).toLocaleString()}</td></tr>) : <tr><td colSpan="4"><div className="queue-empty">No screenings yet.</div></td></tr>}
  </tbody></table></div>;
}

function CameraModal({ mode, onClose, onCapture }) {
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let mounted = true;
    const start = async () => {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: mode === 'document' ? { ideal: 'environment' } : 'user', width: { ideal: 1920 }, height: { ideal: 1080 } },
          audio: false,
        });
        if (!mounted) {
          stream.getTracks().forEach(t => t.stop());
          return;
        }
        streamRef.current = stream;
        if (videoRef.current) videoRef.current.srcObject = stream;
        setReady(true);
      } catch (e) {
        setError('Camera access was blocked or is unavailable. Allow camera permission in the browser and try again.');
      }
    };
    start();
    return () => {
      mounted = false;
      streamRef.current?.getTracks().forEach(t => t.stop());
    };
  }, [mode]);

  const capture = async () => {
    if (!videoRef.current || !ready) return;
    setBusy(true);
    try {
      const video = videoRef.current;
      const canvas = document.createElement('canvas');
      const sourceWidth = video.videoWidth || 1280;
      const sourceHeight = video.videoHeight || 720;
      const crop = mode === 'document'
        ? { x: sourceWidth * 0.08, y: sourceHeight * 0.16, w: sourceWidth * 0.84, h: sourceHeight * 0.68 }
        : { x: 0, y: 0, w: sourceWidth, h: sourceHeight };
      canvas.width = Math.round(crop.w);
      canvas.height = Math.round(crop.h);
      const ctx = canvas.getContext('2d');
      if (mode === 'face') ctx.translate(canvas.width, 0), ctx.scale(-1, 1);
      ctx.drawImage(video, crop.x, crop.y, crop.w, crop.h, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.92));
      if (!blob) throw new Error('Could not capture an image from the camera.');
      const file = new File([blob], mode === 'document' ? `camera-document-${Date.now()}.jpg` : `camera-face-${Date.now()}.jpg`, { type: 'image/jpeg' });
      onCapture(file, mode);
    } catch (e) {
      setError(e.message || 'Capture failed.');
    } finally {
      setBusy(false);
    }
  };

  return <div className="camera-backdrop" role="dialog" aria-modal="true">
    <section className="camera-modal">
      <div className="camera-header"><div><div className="eyebrow">Camera capture</div><h2>{mode === 'document' ? 'Scan identity document' : 'Capture reference face'}</h2><p>{mode === 'document' ? 'Fit the complete document inside the guide. Keep it flat, sharp and evenly lit.' : 'Position the face inside the frame with the camera at eye level.'}</p></div><button className="icon-button large" onClick={onClose}>×</button></div>
      <div className={`camera-view ${mode === 'document' ? 'document-mode' : 'face-mode'}`}>
        <video ref={videoRef} autoPlay playsInline muted />
        <div className="camera-overlay"><div className="camera-guide" /><span className="camera-instruction">{mode === 'document' ? 'Align all four document edges' : 'Center face and look at camera'}</span></div>
        {!ready && !error && <div className="camera-loading">Starting camera…</div>}
        {error && <div className="camera-error">{error}</div>}
      </div>
      <div className="camera-footer"><span className="camera-tip">Images are captured locally in your browser. They are only sent to the backend when you run screening.</span><div><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={!ready || busy} onClick={capture}>{busy ? 'Capturing…' : mode === 'document' ? 'Capture & use document' : 'Capture & use face'}</button></div></div>
    </section>
  </div>;
}

export function Evidence({ screening: s }) {
  const checks = s.validation?.items || [];
  return <section className="panel evidence-workspace">
    <div className="evidence-header"><div><div className="eyebrow">04 · Evidence record</div><h2 className="section-title">Complete screening evidence</h2><p className="evidence-meta">Machine evidence is grouped by pipeline stage so an officer can see exactly why a case received its score.</p></div><div className="evidence-header-actions"><RiskBadge level={s.risk.level} /><span className="tag tag-p2">READ-ONLY MACHINE EVIDENCE</span></div></div>
    <div className="evidence-summary">
      <Summary label="Screening" value={s.screening_code} />
      <Summary label="Risk score" value={`${s.risk.level} · ${s.risk.score}/100`} tone={s.risk.level} />
      <Summary label="Face similarity" value={s.face_similarity == null ? '—' : `${s.face_similarity}%`} />
      <Summary label="Officer" value={s.officer_badge_id || '—'} />
    </div>
    <div className="evidence-grid">
      <EvidenceCard title="Identity document"><img loading="lazy" decoding="async" alt="Screened identity document" className="evidence-image" src={api.image(s.id, 'document')} /></EvidenceCard>
      <EvidenceCard title="Reference face">{s.has_face ? <img loading="lazy" decoding="async" alt="Reference face" className="evidence-image" src={api.image(s.id, 'face')} /> : <div className="queue-empty">No face supplied for this screening.</div>}</EvidenceCard>
    </div>
    <div className="evidence-grid">
      <EvidenceCard title="OCR / MRZ extraction"><KV data={s.mrz} /></EvidenceCard>
      <EvidenceCard title="Document validation"><div className="checks">{checks.map((c, i) => <span key={i} className={`check ${c.ok ? 'ok' : 'fail'}`}>{c.ok ? '✓' : '×'} {c.k}</span>)}</div><div className="metric-line"><span>Validation score</span><b>{s.validation?.score ?? '—'}%</b></div></EvidenceCard>
    </div>
    <div className="evidence-grid">
      <EvidenceCard title="Tampering analysis"><div className="metric-line"><span>Tamper score</span><b>{s.tamper_score ?? '—'}%</b></div>{s.tamper_regions?.length ? <div className="flag-list">{s.tamper_regions.map((r, i) => <div className="flag" key={i}><span>Region {i + 1}</span><b>{r.intensity ?? '—'}%</b></div>)}</div> : <div className="positive-note">No localized suspicious regions were returned.</div>}</EvidenceCard>
      <EvidenceCard title="Metadata + face verification"><div className="metric-line"><span>Metadata score</span><b>{s.metadata_score ?? '—'}</b></div><p className="evidence-note">{s.metadata_note || 'No metadata note available.'}</p><div className="metric-line"><span>Face similarity</span><b>{s.face_similarity == null ? 'Not supplied' : `${s.face_similarity}%`}</b></div></EvidenceCard>
    </div>
    <details className="evidence-section" open><summary>Explainable risk decision</summary><div className="evidence-section-body"><div className="risk-explain"><div className={`risk-score-large risk-${(s.risk.level || '').toLowerCase()}`}>{s.risk.score}<small>/100</small></div><div><h3>{s.risk.level} risk</h3><p>{s.risk.override_reason || 'The final score is the weighted combination of the screening signals shown above.'}</p><div className="weight-inline"><span>Weighted score</span><b>{s.risk.weighted_score ?? '—'}</b></div></div></div></div></details>
    <div className="evidence-actionbar"><span className="muted">Created {s.created_at ? new Date(s.created_at).toLocaleString() : '—'} · Case {s.screening_code}</span><Link className="btn small" to="/audit">Open audit history →</Link></div>
  </section>;
}

function Summary({ label, value, tone }) { return <div className="evidence-summary-item"><span className="evidence-summary-label">{label}</span><strong className={`evidence-summary-value ${tone ? `risk-${tone.toLowerCase()}` : ''}`}>{value}</strong></div>; }
function EvidenceCard({ title, children }) { return <article className="evidence-card"><h3>{title}</h3>{children}</article>; }
function KV({ data }) { if (!data) return <div className="queue-empty">No extracted fields available.</div>; return <div className="kv-grid">{Object.entries(data).map(([k, v]) => <div className="kv-row" key={k}><span>{k.replaceAll('_', ' ')}</span><b>{typeof v === 'object' ? JSON.stringify(v) : String(v ?? '—')}</b></div>)}</div>; }
