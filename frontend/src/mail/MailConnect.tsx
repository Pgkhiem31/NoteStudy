import { StudyIcon } from "../StudyIcon";

export const MAIL_STATE = "notestudy:mail-state";
export const MAIL_RETURN = "notestudy:mail-return";

export function startConnect(clientId: string, scope: string) {
  const state = crypto.randomUUID();
  sessionStorage.setItem(MAIL_STATE, state);
  const params = new URLSearchParams({
    client_id: clientId, redirect_uri: window.location.origin, response_type: "code", scope,
    access_type: "offline", prompt: "consent select_account", state,
  });
  window.location.assign("https://accounts.google.com/o/oauth2/v2/auth?" + params);
}

const steps = [
  { icon: "mail", title: "Chọn Gmail", body: "Gmail cá nhân hay Gmail của trường đều được, miễn là nơi bạn nhận thông báo học tập." },
  { icon: "filter", title: "Chọn người gửi", body: "NoteStudy chỉ đọc thư từ LMS, giáo viên và trường. Danh sách này bạn sửa lúc nào cũng được." },
  { icon: "calendar", title: "Nhận hạn nộp", body: "AI tóm tắt từng thư, gom hạn nộp và lịch thi, rồi trả lời khi bạn hỏi về thư." },
] as const;

/** First visit: what the mailbox does, what it may read, and the button to choose a Gmail. */
export function MailConnect({ clientId, scope }: { clientId: string | null; scope: string }) {
  return <section className="mail-connect glass-panel" aria-labelledby="mailConnectTitle">
    <div className="mail-connect__intro">
      <span className="mail-eyebrow"><StudyIcon name="spark" />Hộp thư học tập</span>
      <h1 id="mailConnectTitle">Không bỏ lỡ hạn nộp nào trong hộp thư của bạn</h1>
      <p>NoteStudy đọc thông báo LMS, thư giáo viên và thư của trường, rồi xếp mọi hạn nộp và lịch thi thành một danh sách.</p>
      {clientId
        ? <button type="button" className="btn btn-lg" onClick={() => startConnect(clientId, scope)}><StudyIcon name="mail" />Kết nối Gmail</button>
        : <p className="status-bar error" role="alert">Máy chủ chưa cấu hình kết nối Google. Quản trị viên cần đặt GOOGLE_CLIENT_ID và GOOGLE_CLIENT_SECRET.</p>}
      <p className="mail-privacy"><StudyIcon name="shield" />NoteStudy chỉ đọc thư học tập và không xóa thư nào. Thư chỉ được gửi khi bạn đã duyệt bản nháp, không bao giờ tự gửi. Ngắt kết nối là toàn bộ dữ liệu đã lưu bị xóa.</p>
    </div>
    <ol className="mail-steps">
      {steps.map((step, index) => <li key={step.title}>
        <span className="mail-step__icon"><StudyIcon name={step.icon} /></span>
        <div><strong><span className="mail-step__no">{index + 1}</span>{step.title}</strong><p>{step.body}</p></div>
      </li>)}
    </ol>
  </section>;
}
