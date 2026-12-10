import { Component } from "react";
import type { ReactNode } from "react";

/** A page that fails to draw shows a way back instead of a blank screen. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: unknown) {
    console.error("page_render_failed", error);
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return <main className="crash-page" role="alert">
      <h1>Trang này gặp lỗi khi hiển thị</h1>
      <p>Dữ liệu của bạn không bị mất. Hãy tải lại trang; nếu vẫn lỗi, máy chủ NoteStudy có thể cần khởi động lại.</p>
      <button type="button" className="btn" onClick={() => window.location.reload()}>Tải lại trang</button>
    </main>;
  }
}
