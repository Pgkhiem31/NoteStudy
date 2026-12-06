import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Provider } from "@supabase/supabase-js";
import { authClient } from "./auth";
import { ButtonLabel } from "./Loading";

export type AuthMode = "sign-in" | "sign-up";

const socialProviders: { provider: Provider; label: string }[] = [{ provider: "google", label: "Google" }];

export function AuthDialog({ initialMode, close }: { initialMode: AuthMode; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [mode, setMode] = useState(initialMode);
  const [pending, setPending] = useState<"email" | Provider>();
  const busy = pending !== undefined;
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const auth = authClient()?.auth;
  const signingUp = mode === "sign-up";
  const returnUrl = new URL("/", window.location.origin).href;

  useEffect(() => { dialog.current?.showModal(); }, []);

  function dismiss() {
    dialog.current?.close();
    close();
  }

  async function emailSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!auth || busy) return;
    setPending("email");
    setError("");
    setNotice("");
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email")).trim();
    const password = String(form.get("password"));
    try {
      const result = signingUp
        ? await auth.signUp({ email, password, options: {
          emailRedirectTo: returnUrl, data: { full_name: String(form.get("name") || "").trim() },
        } })
        : await auth.signInWithPassword({ email, password });
      if (result.error) {
        const messages: Record<string, string> = {
          invalid_credentials: "Email hoặc mật khẩu không đúng.",
          email_not_confirmed: "Hãy xác nhận địa chỉ email trước khi đăng nhập.",
          weak_password: "Hãy chọn mật khẩu mạnh hơn.",
          over_email_send_rate_limit: "Bạn đã gửi quá nhiều yêu cầu. Hãy thử lại sau.",
        };
        setError(messages[result.error.code ?? ""] ?? "Không thể tiếp tục bằng email. Hãy kiểm tra thông tin rồi thử lại.");
      } else if (result.data.session) {
        dismiss();
      } else if (signingUp) {
        setNotice("Hãy kiểm tra hộp thư và mở liên kết xác nhận để kích hoạt tài khoản.");
      }
    } catch {
      setError("Không thể kết nối đến dịch vụ đăng nhập.");
    } finally {
      setPending(undefined);
    }
  }

  async function socialSignIn(provider: Provider) {
    if (!auth || busy) return;
    setPending(provider);
    setError("");
    try {
      const { error: failure } = await auth.signInWithOAuth({ provider, options: { redirectTo: returnUrl } });
      if (!failure) return;
      setError("Phương thức đăng nhập này hiện chưa hoạt động.");
    } catch {
      setError("Không thể kết nối đến dịch vụ đăng nhập.");
    }
    setPending(undefined);
  }

  return (
    <dialog ref={dialog} className="note-dialog landing-dialog" aria-labelledby="authTitle" onCancel={(event) => {
      event.preventDefault();
      if (!busy) dismiss();
    }}>
      <button type="button" className="btn btn-quiet landing-close" onClick={dismiss} disabled={busy} aria-label="Đóng">×</button>
      <h2 id="authTitle">{signingUp ? "Tạo tài khoản" : "Đăng nhập"}</h2>
      <div className="auth-options">
        {socialProviders.map(({ provider, label }) => (
          <button className="btn btn-secondary" key={provider} type="button" onClick={() => void socialSignIn(provider)} disabled={!auth || busy}>
            <ButtonLabel pending={pending === provider ? `Đang kết nối ${label}` : undefined}>Tiếp tục với {label}</ButtonLabel>
          </button>
        ))}
      </div>
      <p className="auth-divider">Hoặc dùng email</p>
      <form onSubmit={(event) => void emailSubmit(event)}>
        {signingUp && <label>Tên hiển thị<input className="input-field" name="name" autoComplete="name" maxLength={120} disabled={busy} /></label>}
        <label>Email<input className="input-field" name="email" type="email" autoComplete="email" required disabled={busy} /></label>
        <div>
          <label>Mật khẩu<input className="input-field" name="password" type="password" autoComplete={signingUp ? "new-password" : "current-password"}
            aria-describedby={signingUp ? "authPasswordHint" : undefined}
            required minLength={signingUp ? 6 : undefined} disabled={busy} /></label>
          {signingUp && <small id="authPasswordHint">Tối thiểu 6 ký tự.</small>}
        </div>
        {(!auth || error) && <p className="landing-auth-status" role="alert">{error || "Đăng nhập đang chờ cấu hình Supabase."}</p>}
        {notice && <p className="landing-auth-status" role="status">{notice}</p>}
        <button className="btn" disabled={!auth || busy}>
          <ButtonLabel pending={pending === "email" ? (signingUp ? "Đang đăng ký" : "Đang đăng nhập") : undefined}>
            {signingUp ? "Đăng ký bằng email" : "Đăng nhập bằng email"}
          </ButtonLabel>
        </button>
      </form>
      <button type="button" className="btn btn-quiet auth-switch" disabled={busy} onClick={() => {
        setMode(signingUp ? "sign-in" : "sign-up"); setError(""); setNotice("");
      }}>{signingUp ? "Đã có tài khoản? Đăng nhập" : "Chưa có tài khoản? Đăng ký"}</button>
    </dialog>
  );
}
