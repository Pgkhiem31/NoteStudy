import { useState } from "react";
import { AuthDialog, type AuthMode } from "./AuthDialog";
import { Brand, NoteManagement } from "./NoteManagement";
import { StudyIcon } from "./StudyIcon";
import { ButtonLabel } from "./Loading";
import { MailEntry } from "./mail/MailEntry";

/* taste-skill deal: kind software · hero collage · nav-centre links · close-word · footer-dark · rhythm space
   · buttons solid · palette cool-white-slate · type Mona Sans + Geist Mono · radius round */

interface LandingProps {
  signedIn: boolean;
  ready: boolean;
  error: string;
  signingOut: boolean;
  signOut: () => void;
}

function HeroArt() {
  return (
    <div className="hero-art" role="img"
      aria-label="NoteStudy trả lời câu hỏi về tệp Phương pháp ôn tập.pdf, dẫn nguồn tới trang 3 và nhắc hạn nộp bài từ hộp thư">
      <div className="mock-window" aria-hidden="true">
        <div className="mock-bar"><span className="mock-dots"><i /><i /><i /></span><span>Tâm lý học nhập môn</span>
          <span className="mock-tabs"><b>Hỏi đáp</b><span>Ôn tập</span><span>Hộp thư</span></span></div>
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
      <div className="mock-due" aria-hidden="true">
        <span className="mock-due__icon"><StudyIcon name="calendar" /></span>
        <div><b>Nộp tiểu luận chương 4</b><span>Thư của giảng viên · Thứ Sáu, 23:59</span></div>
        <em>Còn 2 ngày</em>
      </div>
    </div>
  );
}

const features = [
  {
    icon: "explain",
    tag: "Hỏi đáp",
    title: "Hỏi tài liệu, nhận câu trả lời có nguồn",
    body: "Hỏi trong một tệp hoặc cả sổ. Mỗi ý dẫn tới trang PDF, mục Word hoặc số slide đã dùng.",
    art: (
      <div className="frag frag--source">
        <span className="frag__label">Bài 4 · Trí nhớ.pptx · Slide 12</span>
        <p>Trí nhớ ngắn hạn giữ khoảng <mark>7 ± 2 mục</mark> trong vài chục giây nếu không được lặp lại.</p>
      </div>
    ),
  },
  {
    icon: "cards",
    tag: "Ôn tập",
    title: "Quiz, flashcard và mindmap từ chính tài liệu",
    body: "Chọn tệp, bấm tạo. Mỗi câu hỏi và mỗi thẻ ghi trang nguồn, lịch sử được lưu lại.",
    art: (
      <div className="frag frag--quiz">
        <span className="frag__label">Câu 2 / 5</span>
        <strong>Trí nhớ ngắn hạn giữ được khoảng bao nhiêu mục?</strong>
        <span className="frag__opt">A · 3 ± 1 mục</span>
        <span className="frag__opt is-right">B · 7 ± 2 mục</span>
        <span className="frag__opt">C · 15 mục</span>
      </div>
    ),
  },
  {
    icon: "mail",
    tag: "Hộp thư",
    title: "Hạn nộp từ Gmail, xếp sẵn theo ngày",
    body: "Kết nối Gmail bạn chọn. NoteStudy đọc thư LMS, giáo viên và trường, rồi nhắc việc sắp đến hạn.",
    art: (
      <div className="frag frag--due">
        <span className="frag__label">Sắp đến hạn</span>
        <span className="is-urgent"><b>Nộp bài tập 3</b><em>Ngày mai</em></span>
        <span className="is-soon"><b>Thi giữa kỳ Giải tích</b><em>Còn 3 ngày</em></span>
        <span><b>Báo cáo nhóm</b><em>Còn 9 ngày</em></span>
      </div>
    ),
  },
] as const;

const facts = [
  ["PDF · DOCX · PPTX", "mỗi tệp đến 25 MB"],
  ["Gemini hoặc Ollama", "chọn mô hình cho từng câu hỏi"],
  ["Chỉ đọc Gmail", "không gửi, không xóa thư"],
];

const questions = [
  ["NoteStudy đọc được những loại tệp nào?", "PDF, Word (.docx) và PowerPoint (.pptx), mỗi tệp đến 25 MB."],
  ["Câu trả lời lấy từ đâu?", "Từ các đoạn NoteStudy tìm thấy trong tệp bạn đã tải lên. Mỗi ý kèm trang, mục hoặc slide làm nguồn."],
  ["Nếu tài liệu không nói tới điều tôi hỏi?", "NoteStudy báo là không tìm thấy thông tin trong tài liệu, thay vì tự đoán."],
  ["Hộp thư học tập đọc những thư nào?", "Chỉ thư từ những người gửi bạn chọn, như LMS, giảng viên và phòng đào tạo. NoteStudy chỉ có quyền đọc và xóa sạch dữ liệu khi bạn ngắt kết nối."],
  ["Tôi đăng nhập bằng gì?", "Bằng tài khoản Google, hoặc bằng email và mật khẩu."],
  ["Xóa một NoteStudy thì mất những gì?", "Tài liệu, chỉ mục tìm kiếm và lịch sử hỏi đáp của NoteStudy đó."],
];

export function Landing({ signedIn, ready, error, signingOut, signOut }: LandingProps) {
  const [dialog, setDialog] = useState<AuthMode>();

  const mainAction = (className: string) => signedIn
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
              : <button className="btn btn-quiet" onClick={() => setDialog("sign-in")} disabled={!ready}>Đăng nhập</button>}
            {mainAction("btn site-nav__main")}
          </div>
        </div>
      </header>

      <main id="main">
        <section className="hero" aria-labelledby="landingTitle">
          <div className="wrap hero__grid">
            <div className="hero__text">
              <span className="hero__eyebrow"><StudyIcon name="spark" />Hỏi đáp · Ôn tập · Hộp thư học tập</span>
              <h1 id="landingTitle">Hỏi đáp tài liệu học tập, có <em>trích dẫn nguồn</em></h1>
              <p className="hero__lead">Tải PDF, Word và PowerPoint của môn học lên NoteStudy rồi đặt câu hỏi.
                Mỗi câu trả lời ghi rõ trang, mục hoặc slide để bạn mở lại và tự kiểm chứng.</p>
              <div className="btn-row">
                {mainAction("btn btn-lg btn-light")}
                <a className="btn btn-lg btn-ghost" href="#features">Xem tính năng</a>
              </div>
              <p className="hero__proof">Mỗi tệp đến 25 MB. Trả lời bằng Gemini hoặc Ollama.</p>
              {error && <p className="landing-auth-status" role="alert">{error}</p>}
            </div>
            <HeroArt />
          </div>
        </section>

        {signedIn && <div className="wrap section section--notes"><MailEntry /><NoteManagement /></div>}

        <section id="features" className="section" aria-labelledby="featuresTitle">
          <div className="wrap">
            <h2 id="featuresTitle" className="section__title">Ba cách học trong một sổ. <span>Hỏi, ôn lại, không lỡ hạn.</span></h2>
            <div className="feature-grid">
              {features.map((feature) => (
                <article className="feature" key={feature.title}>
                  <span className="feature__tag"><StudyIcon name={feature.icon} />{feature.tag}</span>
                  <h3>{feature.title}</h3>
                  <p>{feature.body}</p>
                  <div className="feature__panel">{feature.art}</div>
                </article>
              ))}
            </div>
            <ul className="fact-row">
              {facts.map(([fact, note]) => <li key={fact}><strong>{fact}</strong><span>{note}</span></li>)}
            </ul>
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
      {dialog && !signedIn && <AuthDialog initialMode={dialog} close={() => setDialog(undefined)} />}
    </div>
  );
}
