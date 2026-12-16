import { useEffect, useState, type CSSProperties } from "react";
import { AuthDialog, type AuthMode } from "./AuthDialog";
import { AppNav } from "./AppNav";
import { Brand } from "./NoteManagement";
import { StudyIcon } from "./StudyIcon";
import { ButtonLabel } from "./Loading";
import pdfLogo from "./assets/logos/pdf.svg";
import wordLogo from "./assets/logos/word.svg";
import powerpointLogo from "./assets/logos/powerpoint.svg";
import gmailLogo from "./assets/logos/gmail.svg";
import googleLogo from "./assets/logos/google.svg";
import geminiLogo from "./assets/logos/gemini.svg";
import ollamaLogo from "./assets/logos/ollama.svg";
import classroomLogo from "./assets/logos/classroom.svg";

interface LandingProps {
  signedIn: boolean;
  ready: boolean;
  error: string;
  signingOut: boolean;
  signOut: () => void;
}

/** Cards that float around the hero headline. Decorative: the same facts are in the sections below. */
function HeroCards() {
  return (
    <div className="float" aria-hidden="true">
      <div className="float__note">
        <p>Gấp sách lại, viết những gì bạn nhớ rồi mở sách ra đối chiếu.</p>
        <span className="tile float__check"><StudyIcon name="shield" /></span>
      </div>
      <div className="float__reminder">
        <b>Sắp đến hạn</b>
        <div className="float__row">
          <span>Nộp tiểu luận chương 4</span>
          <small>Thư của giảng viên</small>
          <em><StudyIcon name="calendar" />Thứ Sáu · 23:59</em>
        </div>
        <span className="tile float__clock">
          <svg viewBox="0 0 24 24" className="icon"><circle cx="12" cy="13.5" r="7" /><path d="M12 9.5v4l2.5 1.5M9.5 3h5M12 3v3.5" /></svg>
        </span>
      </div>
      <div className="float__docs">
        <b>Tài liệu của bạn</b>
        <div className="float__doc"><i className="is-pdf">PDF</i><span>Phương pháp ôn tập</span><u><s style={{ inlineSize: "100%" }} /></u><em>Sẵn sàng</em></div>
        <div className="float__doc"><i className="is-docx">DOC</i><span>Kế hoạch tuần</span><u><s style={{ inlineSize: "68%" }} /></u><em>68%</em></div>
      </div>
      <div className="float__formats">
        <b>PDF · Word · PowerPoint · Gmail</b>
        <div className="float__tiles">
          <span className="tile"><img src={pdfLogo} alt="" /></span>
          <span className="tile"><img src={wordLogo} alt="" /></span>
          <span className="tile"><img src={powerpointLogo} alt="" /></span>
        </div>
      </div>
    </div>
  );
}

function Showcase() {
  return (
    <div className="showcase" role="img"
      aria-label="NoteStudy trả lời câu hỏi về tệp Phương pháp ôn tập.pdf, dẫn nguồn tới trang 3 và nhắc hạn nộp bài từ hộp thư">
      <div className="mock-window" aria-hidden="true">
        <div className="mock-bar"><span className="brand-mark"><StudyIcon name="logo" /></span><b>Tâm lý học nhập môn</b>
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
            <p className="mock-q">Làm sao để tự nhớ lại kiến thức khi ôn bài?</p>
            <div className="mock-a">
              <strong>Tự trả lời trước, đối chiếu sau</strong>
              <p>Gấp tài liệu lại và viết ra những gì bạn nhớ. <span className="mock-cite">[1]</span></p>
              <p>Mở tài liệu để kiểm tra xem bạn bỏ sót hoặc nhớ sai ý nào. <span className="mock-cite">[2]</span></p>
              <p>Lặp lại sau một ngày, rồi sau một tuần. <span className="mock-cite">[3]</span></p>
            </div>
            <div className="mock-input">Hỏi tiếp về tài liệu…<span className="mock-model">Gemini</span></div>
          </div>
        </div>
      </div>
      <div className="mock-card" aria-hidden="true">
        <div className="mock-card__head"><b>Nguồn [1]</b><span className="chip">Trang 3</span></div>
        <p className="mock-card__file"><StudyIcon name="library" />Phương pháp ôn tập.pdf</p>
        <p className="mock-card__quote">“Trước khi mở lại sách, hãy viết ra những gì bạn còn nhớ.”</p>
      </div>
      <span className="tile showcase__check" aria-hidden="true"><StudyIcon name="shield" /></span>
      <span className="tile showcase__date" aria-hidden="true"><small>Thứ</small>Sáu</span>
    </div>
  );
}

const features = [
  {
    id: "features", tag: "Hỏi đáp", icon: "explain", noteIcon: "shield",
    title: "Đối chiếu câu trả lời với tài liệu gốc",
    body: "Bạn có thể hỏi về một tệp hoặc cả sổ tay. Mở trích dẫn để xem từng ý dựa trên trang PDF, mục trong Word hay slide PowerPoint nào.",
    note: "Nếu không tìm thấy thông tin phù hợp, NoteStudy sẽ báo cho bạn biết.",
    art: <Showcase />,
  },
  {
    id: "review", tag: "Ôn tập", icon: "cards", noteIcon: "explain",
    title: "Tạo quiz, flashcard và sơ đồ tư duy",
    body: "Chọn tệp để tạo bộ câu hỏi, thẻ ghi nhớ hoặc sơ đồ tư duy (mindmap). Bạn có thể xem lại các bộ đã tạo.",
    note: "Khi ôn bài, hãy mở trang nguồn trên câu hỏi hoặc thẻ để kiểm tra đáp án.",
    art: (
      <div className="feature__panel">
        <div className="frag frag--source">
          <span className="frag__label">Bài 4 · Trí nhớ.pptx · Slide 12</span>
          <p>Trí nhớ ngắn hạn giữ khoảng <mark>7 ± 2 mục</mark> trong vài chục giây nếu không được lặp lại.</p>
        </div>
        <div className="frag frag--quiz">
          <span className="frag__label">Câu 2 / 5</span>
          <strong>Trí nhớ ngắn hạn giữ được khoảng bao nhiêu mục?</strong>
          <span className="frag__opt">A · 3 ± 1 mục</span>
          <span className="frag__opt is-right">B · 7 ± 2 mục</span>
          <span className="frag__opt">C · 15 mục</span>
        </div>
      </div>
    ),
  },
  {
    id: "gmail", tag: "Gmail", icon: "mail", noteIcon: "calendar",
    title: "Theo dõi hạn nộp bài từ Gmail",
    body: "Kết nối tài khoản Gmail và chọn người gửi, chẳng hạn như LMS, giảng viên hoặc nhà trường. NoteStudy sắp xếp hạn nộp theo ngày và nhắc bạn ngay trong sổ tay.",
    note: "Bạn cần duyệt bản nháp trước khi NoteStudy gửi thư.",
    art: (
      <div className="feature__panel">
        <div className="frag frag--due">
          <span className="frag__label">Sắp đến hạn</span>
          <span className="is-urgent"><b>Nộp bài tập 3</b><em>Ngày mai</em></span>
          <span className="is-soon"><b>Thi giữa kỳ Giải tích</b><em>Còn 3 ngày</em></span>
          <span><b>Báo cáo nhóm</b><em>Còn 9 ngày</em></span>
        </div>
      </div>
    ),
  },
] as const;

const links = [
  ...features.map(({ id, tag }) => [id, tag]),
  ["formats", "Định dạng"],
  ["faq", "FAQ"],
];

function SectionNav() {
  const [active, setActive] = useState("");
  useEffect(() => {
    const sections = document.querySelectorAll(".landing main > section");
    let observer: IntersectionObserver;
    function observe() {
      observer?.disconnect();
      const inset = Math.floor(window.innerHeight / 2) - 1;
      observer = new IntersectionObserver(entries => {
        for (const entry of entries) {
          if (entry.isIntersecting) setActive(entry.target.id);
        }
      }, { rootMargin: `-${inset}px 0px` });
      sections.forEach(section => observer.observe(section));
    }
    observe();
    window.addEventListener("resize", observe);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", observe);
    };
  }, []);

  return (
    <nav className="site-nav__links" aria-label="Điều hướng chính">
      {links.map(([id, label]) => (
        <a key={id} href={"#" + id} aria-current={active === id ? "location" : undefined}>{label}</a>
      ))}
    </nav>
  );
}

const facts = [
  ["PDF, DOCX, PPTX", "mỗi tệp tối đa 25 MB"],
  ["Gemini hoặc Ollama", "Chọn mô hình cho từng câu hỏi"],
  ["Tài khoản Gmail bạn chọn", "Khi ngắt kết nối, NoteStudy xóa toàn bộ thư đã lưu trong ứng dụng."],
];

/* Logos are the services' own marks (SVG files in assets/logos); glow is the brand colour shown on hover. */
const formats = [
  { logo: pdfLogo, name: "PDF", glow: "#e2574c" },
  { logo: wordLogo, name: "Word", glow: "#185abd" },
  { logo: powerpointLogo, name: "PowerPoint", glow: "#d35230" },
  { logo: gmailLogo, name: "Gmail", glow: "#ea4335" },
  { logo: googleLogo, name: "Tài khoản Google", glow: "#4285f4" },
  { logo: geminiLogo, name: "Gemini", glow: "#7b61ff" },
  { logo: ollamaLogo, name: "Ollama", glow: "#7d7d7d" },
  { logo: classroomLogo, name: "Google Classroom", glow: "#0f9d58" },
] as const;

const questions = [
  ["Tôi có thể tải lên những loại tệp nào?", "PDF, Word (.docx) và PowerPoint (.pptx). Mỗi tệp tối đa 25 MB."],
  ["NoteStudy dựa vào đâu để trả lời?", "NoteStudy chỉ dùng các đoạn tìm được trong tệp bạn tải lên làm nguồn. Bạn có thể đối chiếu từng ý với trang, mục hoặc slide được trích dẫn."],
  ["Nếu tài liệu không có thông tin tôi cần thì sao?", "Khi không tìm thấy thông tin phù hợp, NoteStudy được thiết kế để báo cho bạn biết thay vì suy đoán."],
  ["NoteStudy đọc và gửi thư Gmail khi nào?", "NoteStudy chỉ đọc thư từ người gửi bạn chọn, như hệ thống quản lý học tập (LMS), giảng viên hoặc phòng đào tạo. Ứng dụng chỉ gửi thư sau khi bạn duyệt bản nháp. Khi bạn ngắt kết nối, NoteStudy xóa toàn bộ bản lưu trong ứng dụng. Thư gốc trong Gmail vẫn được giữ nguyên."],
  ["Tôi có thể đăng nhập bằng cách nào?", "Bạn có thể dùng tài khoản Google hoặc đăng nhập bằng email và mật khẩu."],
  ["Khi tôi xóa một sổ tay, dữ liệu nào sẽ mất?", "NoteStudy sẽ xóa tài liệu, chỉ mục tìm kiếm và lịch sử hỏi đáp của sổ đó."],
];

export function Landing({ signedIn, ready, error, signingOut, signOut }: LandingProps) {
  const [dialog, setDialog] = useState<AuthMode>();

  const mainAction = (className: string) => signedIn
    ? <a className={className} href="#notes">Mở sổ tay</a>
    : <button className={className} onClick={() => setDialog("sign-up")} disabled={!ready}>
      <ButtonLabel pending={!ready ? "Đang tải" : undefined}>Tạo tài khoản</ButtonLabel>
    </button>;

  return (
    <div className="landing" id="top">
      <a className="skip-link" href="#main">Đến nội dung chính</a>
      <header className="site-nav">
        <div className="wrap site-nav__bar">
          <Brand />
          {signedIn ? <AppNav route={{ page: "home" }} /> : <SectionNav />}
          <div className="site-nav__actions">
            {signedIn ? <button className="btn btn-quiet" onClick={signOut} disabled={signingOut}>
                <ButtonLabel pending={signingOut ? "Đang đăng xuất" : undefined}>Đăng xuất</ButtonLabel>
              </button>
              : <button className="btn btn-quiet" onClick={() => setDialog("sign-in")} disabled={!ready}>Đăng nhập</button>}
            {mainAction("btn btn-secondary site-nav__main")}
          </div>
        </div>
      </header>

      <main id="main">
        <section className="hero" aria-labelledby="landingTitle">
          <HeroCards />
          <div className="hero__text">
            <span className="tile hero__logo" aria-hidden="true"><StudyIcon name="logo" /></span>
            <h1 id="landingTitle">Hỏi ngay trên tài liệu<br /><span>Xem lại trang nguồn</span></h1>
            <p className="hero__lead">Tải lên tệp PDF, Word hoặc PowerPoint của môn học và đặt câu hỏi. Bạn có thể mở trang, mục hoặc slide được trích dẫn để kiểm tra câu trả lời.</p>
            <div className="btn-row">
              {mainAction("btn btn-lg")}
              <a className="btn btn-lg btn-secondary" href="#features">Xem ví dụ hỏi đáp</a>
            </div>
            <p className="hero__proof">Chọn Gemini hoặc Ollama để hỏi đáp. Bạn cũng có thể ôn bài và theo dõi thư học tập.</p>
            {error && <p className="landing-auth-status" role="alert">{error}</p>}
          </div>
        </section>

        {features.map(({ id, tag, icon, title, body, note, noteIcon, art }) => (
          <section key={id} id={id} className="section" aria-labelledby={id + "Title"}>
            <div className="wrap split">
              <div className="section__head">
                <span className="feature__tag"><StudyIcon name={icon} />{tag}</span>
                <h2 className="section__title" id={id + "Title"}>{title}</h2>
                <p>{body}</p>
                <p className="feature__note"><StudyIcon name={noteIcon} />{note}</p>
              </div>
              {art}
            </div>
          </section>
        ))}

        <section id="formats" className="section" aria-labelledby="formatsTitle">
          <div className="wrap split">
            <div className="section__head">
              <span className="pill">Định dạng</span>
              <h2 id="formatsTitle" className="section__title">Tệp học tập và dịch vụ hỗ trợ</h2>
              <ul className="fact-row">
                {facts.map(([fact, note]) => <li key={fact}><strong>{fact}</strong><span>{note}</span></li>)}
              </ul>
            </div>
            <div className="hub">
              <span className="tile hub__logo" aria-hidden="true"><StudyIcon name="logo" /></span>
              <ul className="hub__grid" aria-label="Định dạng và dịch vụ được hỗ trợ">
                {formats.map((item) => (
                  <li key={item.name} className="tile hub__tile" style={{ "--glow": item.glow } as CSSProperties}>
                    <img src={item.logo} alt="" /><span>{item.name}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>

        <section id="faq" className="section" aria-labelledby="faqTitle">
          <div className="wrap">
            <div className="split">
              <div>
                <h2 className="section__title" id="faqTitle">Câu hỏi thường gặp</h2>
                <div className="faq">
                  {questions.map(([question, answer]) => (
                    <details key={question}>
                      <summary>{question}</summary>
                      <p>{answer}</p>
                    </details>
                  ))}
                </div>
              </div>
              <div className="closing__cta">
                <h2>Tạo sổ tay cho môn<br /><span>bạn đang học</span></h2>
                {mainAction("btn btn-lg")}
              </div>
            </div>
            <p className="closing__word" aria-hidden="true">NoteStudy</p>
            <footer className="closing__legal">
              <span>© 2026 NoteStudy</span>
              <nav aria-label="Liên kết cuối trang">
                <a href="#features">Tính năng</a>
                <a href="#faq">Câu hỏi thường gặp</a>
                <a href="/privacy" target="_blank" rel="noopener noreferrer">Chính sách bảo mật</a>
                <a href="/terms" target="_blank" rel="noopener noreferrer">Điều khoản sử dụng</a>
                <a href="#top">Về đầu trang</a>
              </nav>
            </footer>
          </div>
        </section>
      </main>
      {dialog && !signedIn && <AuthDialog initialMode={dialog} close={() => setDialog(undefined)} />}
    </div>
  );
}
