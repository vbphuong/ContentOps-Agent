export default function LandingPage() {
  const studioUrl = process.env.NEXT_PUBLIC_STUDIO_URL || 'http://localhost:5173';

  return (
    <main className="wrap">
      <header className="nav">
        <div className="logo">ContentOps-Agent</div>
        <a className="btn btn-primary" href={studioUrl}>
          Mở Studio
        </a>
      </header>

      <section className="hero">
        <span className="eyebrow">Human-in-the-loop Content Ops</span>
        <h1>Giữ trọn giọng kể riêng của bạn, chặn đứng văn mẫu AI.</h1>
        <p>
          Nền tảng quản lý tri thức, Style Profile và quy trình dựng video ngắn
          đa kênh. Bạn giữ ý tưởng gốc; agent lo nhịp kể, kiểm tra lặp khuôn và
          dựng video.
        </p>
        <div className="actions">
          <a className="btn btn-primary" href={studioUrl}>
            Chỉnh sửa Style Profile
          </a>
          <a className="btn btn-secondary" href="#pipeline">
            Xem quy trình
          </a>
        </div>
      </section>

      <section className="grid">
        <article className="card">
          <h3>Style Profile có phiên bản</h3>
          <p>
            Trích xuất từ bài viết và transcript thật của bạn. Tách bạch lớp quy
            tắc chung và giọng riêng từng kênh.
          </p>
        </article>
        <article className="card">
          <h3>Hook Library & Format Pool</h3>
          <p>
            Quản lý kho câu mở đầu 1–3 giây và 8–12 cấu trúc kể chuyện để tránh
            trùng lặp giữa các video.
          </p>
        </article>
        <article className="card">
          <h3>Truy xuất ngữ nghĩa pgvector</h3>
          <p>
            Tìm đúng đoạn mẫu trong corpus cùng kênh bằng embedding vector trực
            tiếp trên PostgreSQL.
          </p>
        </article>
      </section>

      <section id="pipeline" className="flow">
        <h2>Luồng vận hành chính</h2>
        <div className="steps">
          <span className="step">1. Nạp corpus</span>
          <span className="step">2. Duyệt Style Profile</span>
          <span className="step">3. Chọn ý tưởng</span>
          <span className="step">4. Nhập insight gốc</span>
          <span className="step">5. Viết & chống lặp khuôn</span>
          <span className="step">6. Dựng video & đo lường</span>
        </div>
      </section>
    </main>
  );
}
