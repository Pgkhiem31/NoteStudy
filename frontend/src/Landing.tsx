import { useState, type CSSProperties } from "react";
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

/* Layout and components follow a ChronoTask-style landing page: framed dotted hero with floating cards,
   pill section labels, a lit product frame, bento features, tile grid, rounded Q&A cards. */

interface LandingProps {
  signedIn: boolean;
  ready: boolean;
  error: string;
  signingOut: boolean;
  signOut: () => void;
}

function Pill({ children }: { children: string }) {
  return <span className="pill">{children}</span>;
}

function SectionTitle({ id, first, second }: { id: string; first: string; second?: string }) {
  return <h2 id={id} className="section__title">{first}{second && <><br /><span>{second}</span></>}</h2>;
}

/** Cards that float around the hero headline. Decorative: the same facts are in the sections below. */
function HeroCards() {
  return (
    <div className="float" aria-hidden="true">
      <div className="float__note">
        <p>Mẹo ôn bài: gấp sách lại, viết ra những gì còn nhớ, rồi mới mở ra đối chiếu.</p>
        <span className="tile float__check"><StudyIcon name="shield" /></span>
      </div>
      <div className="float__reminder">
        <b>Hạn sắp tới</b>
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
            <p className="mock-q">Ôn bài bằng cách tự nhớ lại thì bắt đầu thế nào?</p>
            <div className="mock-a">
              <strong>Tự trả lời trước, đối chiếu sau</strong>
              <p>Gấp tài liệu lại và viết ra những gì bạn còn nhớ về bài. <span className="mock-cite">[1]</span></p>
              <p>Mở tài liệu ra xem mình thiếu hoặc nhớ sai chỗ nào. <span className="mock-cite">[2]</span></p>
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

const principles = [
  { icon: "explain", text: "Câu trả lời nào cũng chỉ rõ trang, mục hoặc slide, để bạn tự mở ra đối chiếu." },
  { icon: "shield", text: "Tài liệu không nhắc tới thì NoteStudy nói thẳng là không thấy, không đoán bừa." },
  { icon: "calendar", text: "Thư nhắc hạn nộp từ Gmail cũng nằm ngay trong sổ tay, bạn không phải lục lại hộp thư." },
] as const;

const features = [
  {
    icon: "explain",
    tag: "Hỏi đáp",
    title: "Hỏi gì cũng có nguồn kèm theo",
    body: "Hỏi trong một tệp hay cả sổ đều được. Mỗi ý trả lời đi kèm trang PDF, mục Word hoặc slide mà nó lấy từ đó.",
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
    title: "Tạo quiz, flashcard và mindmap từ tài liệu",
    body: "Chọn tệp rồi bấm tạo. Câu hỏi nào, thẻ nào cũng ghi trang nguồn, và bạn xem lại được các bộ đã tạo.",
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
    body: "Kết nối Gmail bạn muốn dùng. NoteStudy đọc thư từ LMS, giáo viên và trường, rồi nhắc bạn việc nào sắp tới hạn.",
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
  ["PDF, DOCX, PPTX", "mỗi tệp tối đa 25 MB"],
  ["Gemini hoặc Ollama", "đổi mô hình cho từng câu hỏi"],
  ["Gmail do bạn chọn", "ngắt kết nối là thư đã lưu bị xóa hết"],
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
  ["NoteStudy đọc được những loại tệp nào?", "PDF, Word (.docx) và PowerPoint (.pptx), mỗi tệp tối đa 25 MB."],
  ["Câu trả lời lấy từ đâu?", "Chỉ từ những đoạn NoteStudy tìm thấy trong tệp bạn đã tải lên. Mỗi ý kèm trang, mục hoặc slide để bạn kiểm tra."],
  ["Nếu tài liệu không nói gì về điều tôi hỏi?", "NoteStudy sẽ báo là không tìm thấy trong tài liệu, chứ không tự đoán."],
  ["Hộp thư học tập đọc những thư nào?", "Chỉ thư của những người gửi bạn đã chọn, như LMS, giảng viên hay phòng đào tạo. NoteStudy không xóa thư nào, và chỉ gửi thư khi bạn đã duyệt bản nháp. Ngắt kết nối là toàn bộ thư đã lưu bị xóa."],
  ["Tôi đăng nhập bằng gì?", "Bằng tài khoản Google, hoặc email và mật khẩu."],
  ["Xóa một NoteStudy thì mất những gì?", "Tài liệu, chỉ mục tìm kiếm và lịch sử hỏi đáp của sổ đó sẽ bị xóa."],
];

export function Landing({ signedIn, ready, error, signingOut, signOut }: LandingProps) {
  const [dialog, setDialog] = useState<AuthMode>();

  const mainAction = (className: string) => signedIn
    ? <a className={className} href="#notes">Mở sổ tay</a>
    : <button className={className} onClick={() => setDialog("sign-up")} disabled={!ready}>
      <ButtonLabel pending={!ready ? "Đang khởi tạo phiên" : undefined}>Bắt đầu học</ButtonLabel>
    </button>;

  return (
    <div className="landing" id="top">
      <a className="skip-link" href="#main">Bỏ qua tới nội dung</a>
      <header className="site-nav">
        <div className="wrap site-nav__bar">
          <Brand />
          {signedIn ? <AppNav route={{ page: "home" }} /> : <nav className="site-nav__links" aria-label="Điều hướng chính">
            <a href="#features">Tính năng</a>
            <a href="#formats">Định dạng</a>
            <a href="#faq">Câu hỏi</a>
          </nav>}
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
            <h1 id="landingTitle">Hỏi bài từ tài liệu của bạn<br /><span>và biết nó nằm ở trang nào</span></h1>
            <p className="hero__lead">Tải PDF, Word hay PowerPoint của môn học lên rồi cứ hỏi.
              Câu trả lời nào cũng ghi rõ trang, mục hoặc slide, nên bạn mở ra kiểm tra lại được ngay.</p>
            <div className="btn-row">
              {mainAction("btn btn-lg")}
              <a className="btn btn-lg btn-secondary" href="#features">Xem tính năng</a>
            </div>
            <p className="hero__proof">Có cả ôn tập và hộp thư học tập. Bạn chọn Gemini hay Ollama để trả lời.</p>
            {error && <p className="landing-auth-status" role="alert">{error}</p>}
          </div>
        </section>

        <section id="features" className="section" aria-labelledby="featuresTitle">
          <div className="wrap">
            <div className="section__head">
              <Pill>Tính năng</Pill>
              <SectionTitle id="featuresTitle" first="Hỏi bài, ôn bài" second="và không lỡ hạn nộp" />
            </div>
            <ul className="principles">
              {principles.map(({ icon, text }) => <li key={text}><StudyIcon name={icon} /><p>{text}</p></li>)}
            </ul>
            <Showcase />
            <div className="bento">
              {features.map((feature) => (
                <article className={"feature feature--" + feature.icon} key={feature.title}>
                  <div className="feature__panel">{feature.art}</div>
                  <span className="feature__tag"><StudyIcon name={feature.icon} />{feature.tag}</span>
                  <h3>{feature.title}</h3>
                  <p>{feature.body}</p>
                </article>
              ))}
              <article className="feature feature--facts">
                <h3>Bạn tự chọn cách dùng</h3>
                <ul className="fact-row">
                  {facts.map(([fact, note]) => <li key={fact}><strong>{fact}</strong><span>{note}</span></li>)}
                </ul>
              </article>
            </div>
          </div>
        </section>

        <section id="formats" className="section" aria-labelledby="formatsTitle">
          <div className="wrap">
            <div className="section__head">
              <Pill>Định dạng</Pill>
              <SectionTitle id="formatsTitle" first="Làm việc với những gì có sẵn" second="tệp học tập, Gmail, tài khoản Google" />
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
            <div className="section__head">
              <Pill>Câu hỏi</Pill>
              <SectionTitle id="faqTitle" first="Câu hỏi thường gặp" second="trước khi tải tài liệu đầu tiên lên" />
            </div>
            <dl className="faq">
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
            <h2>Mở một sổ cho môn<br /><span>bạn đang học</span></h2>
            {mainAction("btn btn-lg")}
          </div>
          <p className="closing__word" aria-hidden="true">NoteStudy</p>
          <div className="closing__legal">
            <span>© 2026 NoteStudy</span>
            <nav aria-label="Liên kết cuối trang">
  <a href="#features">Tính năng</a>
  <a href="#faq">Câu hỏi</a>

  <a href="/privacy" target="_blank" rel="noopener noreferrer">
    Chính sách bảo mật
  </a>

  <a href="/terms" target="_blank" rel="noopener noreferrer">
    Điều khoản sử dụng
  </a>

  <a href="#top">Về đầu trang</a>
</nav>
          </div>
        </div>
      </footer>
      {dialog && !signedIn && <AuthDialog initialMode={dialog} close={() => setDialog(undefined)} />}
    </div>
  );
}
