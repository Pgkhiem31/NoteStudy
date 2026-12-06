import { useState } from "react";
import { AuthDialog, type AuthMode } from "./AuthDialog";
import { Brand, NoteManagement } from "./NoteManagement";
import { StudyIcon } from "./StudyIcon";
import { ButtonLabel } from "./Loading";

/* taste-skill deal: kind software · hero collage · nav-centre links · close-word · footer-dark · rhythm space
   · buttons solid · palette cool-white-slate · type Mona Sans + Geist Mono · radius round */

interface LandingProps {
  signedIn: boolean;
  ready: boolean;
  local: boolean;
  error: string;
  signingOut: boolean;
  signOut: () => void;
}

function HeroArt() {
  return (
    <div className="hero-art" role="img"
      aria-label="NoteStudy trả lời câu hỏi về tệp Phương pháp ôn tập.pdf và dẫn nguồn tới trang 3">
      <div className="mock-window" aria-hidden="true">
        <div className="mock-bar"><span className="mock-dots"><i /><i /><i /></span><span>NoteStudy · Tâm lý học nhập môn</span></div>
        <div className="mock-body">
          <div className="mock-side">
            <span className="mock-label">Tài liệu</span>
            <span className="mock-file is-on"><b>PDF</b>Phương pháp ôn tập.pdf</span>
            <span className="mock-file"><b>DOCX</b>Kế hoạch tuần.docx</span>
            <span className="mock-file"><b>PPTX</b>Bài 4 · Trí nhớ.pptx</span>
            <span className="mock-file"><b>PDF</b>Đề cương học phần.pdf</span>
          </div>
          <div className="mock-chat">
            <p className="mock-q">Bắt đầu ôn bằng cách tự nhớ lại như thế nào?</p>
            <div className="mock-a">
              <strong>Tự trả lời trước, đối chiếu sau</strong>
              <p>Đóng tài liệu và viết lại những gì bạn nhớ về bài. <span className="mock-cite">[1]</span></p>
              <p>Mở lại tài liệu để kiểm tra và bổ sung phần còn thiếu. <span className="mock-cite">[2]</span></p>
              <p>Lặp lại sau một ngày, rồi sau một tuần. <span className="mock-cite">[3]</span></p>
            </div>
            <div className="mock-input">Hỏi tiếp về tài liệu…<span className="mock-model">Gemini</span></div>
          </div>
        </div>
      </div>
      <div className="mock-card" aria-hidden="true">
        <div className="mock-card__head"><b>Nguồn [1]</b><span className="chip">Trang 3</span></div>
        <p className="mock-card__file"><StudyIcon name="library" />Phương pháp ôn tập.pdf</p>
        <p className="mock-card__quote">“Trước khi mở lại sách, hãy viết ra mọi điều bạn còn nhớ.”</p>
      </div>
    </div>
  );
}

const features = [
  {
    title: "Gom tài liệu theo môn",
    body: "Mỗi NoteStudy giữ PDF, Word và PowerPoint của một môn, mỗi tệp đến 25 MB.",
    art: (
      <div className="frag frag--files">
        <span><b>PDF</b>Giáo trình chương 1–3.pdf<em>Sẵn sàng</em></span>
        <span><b>DOCX</b>Ghi chép buổi 5.docx<em>Sẵn sàng</em></span>
        <span><b>PPTX</b>Slide ôn thi giữa kỳ.pptx<em className="is-work">Đang đọc</em></span>
      </div>
    ),
  },
  {
    title: "Hỏi trong một tệp hoặc cả sổ",
    body: "Chọn một tài liệu để thu hẹp câu trả lời, hoặc tìm trong mọi tệp của NoteStudy.",
    art: (
      <div className="frag frag--scope">
        <span className="frag__label">Phạm vi tìm</span>
        <span className="is-on">Tất cả tài liệu · 4 tệp</span>
        <span>Phương pháp ôn tập.pdf</span>
        <span>Bài 4 · Trí nhớ.pptx</span>
      </div>
    ),
  },
  {
    title: "Mở lại đoạn nguồn",
    body: "Mỗi ý trong câu trả lời dẫn tới trang PDF, mục Word hoặc số slide đã dùng.",
    art: (
      <div className="frag frag--source">
        <span className="frag__label">Bài 4 · Trí nhớ.pptx · Slide 12</span>
        <p>Trí nhớ ngắn hạn giữ khoảng <mark>7 ± 2 mục</mark> trong vài chục giây nếu không được lặp lại.</p>
      </div>
    ),
  },
  {
    title: "Chọn Gemini hoặc Ollama",
    body: "Dùng Gemini của Google, hoặc một mô hình mở chạy bằng Ollama trên máy chủ NoteStudy.",
    art: (
      <div className="frag frag--model">
        <span className="frag__label">Mô hình trả lời</span>
        <span className="is-on"><i />Gemini</span>
        <span><i />Ollama · trên máy</span>
      </div>
    ),
  },
];

const questions = [
  ["NoteStudy đọc được những loại tệp nào?", "PDF, Word (.docx) và PowerPoint (.pptx), mỗi tệp đến 25 MB."],
  ["Câu trả lời lấy từ đâu?", "Từ các đoạn NoteStudy tìm thấy trong tệp bạn đã tải lên. Mỗi ý kèm trang, mục hoặc slide làm nguồn."],
  ["Nếu tài liệu không nói tới điều tôi hỏi?", "NoteStudy báo là không tìm thấy thông tin trong tài liệu, thay vì tự đoán."],
  ["Tôi đăng nhập bằng gì?", "Bằng tài khoản Google, hoặc bằng email và mật khẩu."],
  ["Xóa một NoteStudy thì mất những gì?", "Tài liệu, chỉ mục tìm kiếm và lịch sử hỏi đáp của NoteStudy đó."],
];

export function Landing({ signedIn, ready, local, error, signingOut, signOut }: LandingProps) {
  const [dialog, setDialog] = useState<AuthMode>();
  const canOpenNotes = signedIn || local;

  const mainAction = (className: string) => canOpenNotes
    ? <a className={className} href="#notes-panel">Mở sổ tay</a>
    : <button className={className} onClick={() => setDialog("sign-up")} disabled={!ready}>
      <ButtonLabel pending={!ready ? "Đang khởi tạo phiên" : undefined}>Bắt đầu học</ButtonLabel>
    </button>;

  return (
    <div className="landing" id="top">
      <a className="skip-link" href="#main">Bỏ qua tới nội dung</a>
      <header className="site-nav">
        <div className="wrap site-nav__bar">
          <Brand />
          <nav className="site-nav__links" aria-label="Điều hướng chính">
            <a href="#features">Tính năng</a>
            <a href="#faq">Câu hỏi</a>
          </nav>
          <div className="site-nav__actions">
            {signedIn ? <button className="btn btn-quiet" onClick={signOut} disabled={signingOut}>
                <ButtonLabel pending={signingOut ? "Đang đăng xuất" : undefined}>Đăng xuất</ButtonLabel>
              </button>
              : !local && <button className="btn btn-quiet" onClick={() => setDialog("sign-in")} disabled={!ready}>Đăng nhập</button>}
            {mainAction("btn site-nav__main")}
          </div>
        </div>
      </header>

      <main id="main">
        <section className="hero" aria-labelledby="landingTitle">
          <div className="wrap hero__grid">
            <div className="hero__text">
              <h1 id="landingTitle">Hỏi đáp tài liệu học tập, có trích dẫn nguồn</h1>
              <p className="hero__lead">Tải PDF, Word và PowerPoint của môn học lên NoteStudy rồi đặt câu hỏi.
                Mỗi câu trả lời ghi rõ trang, mục hoặc slide để bạn mở lại và tự kiểm chứng.</p>
              <div className="btn-row">
                {mainAction("btn btn-lg")}
                <a className="btn btn-secondary btn-lg" href="#features">Xem tính năng</a>
              </div>
              <p className="hero__proof">Mỗi tệp đến 25 MB. Trả lời bằng Gemini hoặc Ollama.</p>
              {error && <p className="landing-auth-status" role="alert">{error}</p>}
            </div>
            <HeroArt />
          </div>
        </section>

        {canOpenNotes && <div className="wrap section section--notes"><NoteManagement /></div>}

        <section id="features" className="section" aria-labelledby="featuresTitle">
          <div className="wrap">
            <h2 id="featuresTitle" className="section__title">Một sổ cho mỗi môn học. <span>Hỏi, đọc nguồn, ôn lại.</span></h2>
            <div className="feature-grid">
              {features.map((feature) => (
                <article className="feature" key={feature.title}>
                  <h3>{feature.title}</h3>
                  <p>{feature.body}</p>
                  <div className="feature__panel">{feature.art}</div>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section id="faq" className="section" aria-labelledby="faqTitle">
          <div className="wrap faq">
            <div className="faq__head">
              <h2 id="faqTitle" className="section__title">Câu hỏi thường gặp</h2>
              <p>Những điều sinh viên hay hỏi trước khi tải tài liệu đầu tiên lên.</p>
            </div>
            <dl className="faq__list">
              {questions.map(([question, answer]) => (
                <div className="faq__item" key={question}><dt>{question}</dt><dd>{answer}</dd></div>
              ))}
            </dl>
          </div>
        </section>
      </main>

      <footer className="closing">
        <div className="wrap">
          <div className="closing__cta">
            <h2>Tạo NoteStudy cho môn bạn đang học</h2>
            {mainAction("btn btn-lg btn-light")}
          </div>
          <p className="closing__word" aria-hidden="true">NoteStudy</p>
          <div className="closing__legal">
            <span>© 2026 NoteStudy</span>
            <nav aria-label="Liên kết cuối trang"><a href="#features">Tính năng</a><a href="#faq">Câu hỏi</a><a href="#top">Về đầu trang</a></nav>
          </div>
        </div>
      </footer>
      {dialog && !canOpenNotes && <AuthDialog initialMode={dialog} close={() => setDialog(undefined)} />}
    </div>
  );
}
