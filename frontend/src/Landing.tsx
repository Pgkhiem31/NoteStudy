import { useState } from "react";
import { AuthDialog, type AuthMode } from "./AuthDialog";
import { Brand, NoteManagement } from "./NoteManagement";
import { StudyIcon } from "./StudyIcon";

interface LandingProps {
  signedIn: boolean;
  ready: boolean;
  local: boolean;
  error: string;
  signOut: () => void;
}

function ProductPreview() {
  return (
    <figure className="landing-preview glass-panel" data-ui aria-label="Ví dụ hỏi đáp có trích dẫn trong NoteStudy">
      <div className="preview-toolbar"><StudyIcon name="library" /><span>Phương pháp ôn tập</span><small>Ví dụ</small></div>
      <div className="preview-content">
        <aside className="preview-files" aria-label="Tài liệu trong ví dụ">
          <span>Tài liệu</span>
          <div><b>PDF</b><span>Phương pháp ôn tập.pdf</span></div>
          <div><b>DOCX</b><span>Kế hoạch tuần.docx</span></div>
        </aside>
        <div className="preview-conversation">
          <p className="user-msg">Bắt đầu ôn bằng cách tự nhớ lại như thế nào?</p>
          <div className="preview-answer assistant-msg">
            <strong>Tự trả lời trước, đối chiếu sau</strong>
            <p>Đóng tài liệu và viết lại những gì bạn nhớ. Sau đó mở tài liệu để kiểm tra và bổ sung phần còn thiếu.</p>
            <small className="citation-tag">Phương pháp ôn tập.pdf, trang 3</small>
          </div>
        </div>
      </div>
    </figure>
  );
}

export function Landing({ signedIn, ready, local, error, signOut }: LandingProps) {
  const [dialog, setDialog] = useState<AuthMode>();
  const canOpenNotes = signedIn || local;

  return (
    <div className="landing">
      <header className="landing-header landing-frame">
        <Brand />
        <nav aria-label="Điều hướng chính">
          <a className="back-to-notes landing-features-link" href="#features">Tính năng</a>
          {signedIn ? <button className="btn btn-secondary" onClick={signOut}>Đăng xuất</button>
            : !local && <button className="btn btn-secondary" onClick={() => setDialog("sign-in")} disabled={!ready}>Đăng nhập</button>}
        </nav>
      </header>
      <main className="landing-frame">
        <section className="landing-hero" aria-labelledby="landingTitle">
          <div className="landing-intro">
            <h1 id="landingTitle">Học từ tài liệu.<br />Hỏi để hiểu.</h1>
            <p>Đặt câu hỏi cho PDF, Word và PowerPoint. Đọc câu trả lời cùng đoạn nguồn để tự kiểm chứng.</p>
            {canOpenNotes ? <a className="btn landing-action" href="#notes-panel">Mở sổ tay</a>
              : <button className="btn landing-action" onClick={() => setDialog("sign-up")} disabled={!ready}>Bắt đầu học</button>}
            {error && <p className="landing-auth-status" role="alert">{error}</p>}
          </div>
          <ProductPreview />
        </section>
        {canOpenNotes && <NoteManagement />}
        <section id="features" className="landing-features glass-panel" aria-labelledby="featuresTitle">
          <h2 id="featuresTitle">Cách bạn học với NoteStudy</h2>
          <dl>
            <div><dt>Gom tài liệu theo môn</dt><dd>Tải PDF, DOCX và PPTX vào cùng một NoteStudy.</dd></div>
            <div><dt>Hỏi đúng phạm vi</dt><dd>Chọn một tệp hoặc tìm trong toàn bộ tài liệu của NoteStudy.</dd></div>
            <div><dt>Quay lại nguồn</dt><dd>Mở đoạn trích theo trang PDF, mục Word hoặc số slide.</dd></div>
          </dl>
        </section>
      </main>
      <footer className="landing-footer landing-frame"><Brand /></footer>
      {dialog && !canOpenNotes && <AuthDialog initialMode={dialog} close={() => setDialog(undefined)} />}
    </div>
  );
}
