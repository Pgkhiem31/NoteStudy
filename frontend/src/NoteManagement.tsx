import { noteHref } from "./AppNav";
import { useEffect, useRef, useState } from "react";
import { createNote, deleteNote, listNotes, renameNote } from "./api";
import type { Note } from "./api";
import { filterNotes } from "./noteSearch";
import { StudyIcon } from "./StudyIcon";
import { ButtonLabel, LoadingStatus } from "./Loading";

const noteDate = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });

interface DialogProps {
  title: string;
  description?: string;
  initialName?: string;
  submitLabel: string;
  danger?: boolean;
  onClose: () => void;
  onSubmit: (name: string) => Promise<void>;
}

export function ActionDialog({ title, description, initialName, submitLabel, danger, onClose, onSubmit }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const [name, setName] = useState(initialName ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { ref.current?.showModal(); }, []);

  return (
    <dialog ref={ref} className="note-dialog" aria-labelledby="noteDialogTitle" onCancel={(event) => {
      event.preventDefault();
      if (!busy) onClose();
    }}>
      <form onSubmit={async (event) => {
        event.preventDefault();
        if (busy || (initialName !== undefined && !name.trim())) return;
        setBusy(true);
        setError("");
        try { await onSubmit(name.trim()); onClose(); }
        catch (failure) { setError(failure instanceof Error ? failure.message : "Không lưu được thay đổi."); }
        finally { setBusy(false); }
      }}>
        <h2 id="noteDialogTitle">{title}</h2>
        {description && <p className="dialog-description">{description}</p>}
        {initialName !== undefined && (
          <label className="note-name-field">
            Tên NoteStudy
            <input className="input-field" required maxLength={120} placeholder="Ví dụ: Giải tích" value={name}
              onChange={(event) => setName(event.currentTarget.value)} disabled={busy} />
          </label>
        )}
        {error && <p className="status-bar error" role="alert">{error}</p>}
        <div className="dialog-actions">
          <button type="button" className="btn btn-secondary" onClick={onClose} disabled={busy}>Hủy</button>
          <button className={"btn" + (danger ? " btn-danger" : "")}
            disabled={busy || (initialName !== undefined && !name.trim())}>
            <ButtonLabel pending={busy ? "Đang xử lý" : undefined}>{submitLabel}</ButtonLabel>
          </button>
        </div>
      </form>
    </dialog>
  );
}

export function Brand() {
  return <a href="#" className="brand" aria-label="Trang quản lý NoteStudy"><span className="brand-mark"><StudyIcon name="logo" /></span>NoteStudy</a>;
}

export function NoteManagement() {
  const [notes, setNotes] = useState<Note[]>([]);
  const [query, setQuery] = useState("");
  const visibleNotes = filterNotes(notes, query);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [retryKey, setRetryKey] = useState(0);
  const [dialog, setDialog] = useState<{ kind: "new" } | { kind: "rename" | "delete"; note: Note } | null>(null);
  useEffect(() => {
    const request = new AbortController();
    setStatus("loading");
    void listNotes(request.signal).then((items) => {
      if (!request.signal.aborted) { setNotes(items); setStatus("ready"); }
    }).catch(() => {
      if (!request.signal.aborted) setStatus("error");
    });
    return () => request.abort();
  }, [retryKey]);

  return (
    <>
        <section id="notes-panel" className="note-catalog landing-notes glass-panel" aria-labelledby="notesTitle">
          <div className="note-catalog-heading">
            <div>
              <span className="notes-eyebrow"><StudyIcon name="library" />Sổ tài liệu theo môn</span>
              <h2 id="notesTitle">NoteStudy của bạn</h2>
              <p>Mỗi sổ chứa tài liệu của một môn, để bạn hỏi đáp có trích dẫn và tạo quiz, flashcard, mindmap.</p>
            </div>
            <label className="note-search">
              <StudyIcon name="search" />
              <input type="search" placeholder="Tìm sổ tay…" aria-label="Tìm sổ tay theo tên"
                value={query} onChange={event => setQuery(event.target.value)} />
            </label>
            <button type="button" className="btn" onClick={() => setDialog({ kind: "new" })}><StudyIcon name="plus" />Tạo NoteStudy</button>
          </div>
          {status === "loading" && <LoadingStatus className="note-list-state loading-center" label="Đang tải danh sách NoteStudy" />}
          {status === "error" && (
            <div className="note-list-state"><p role="alert">Không tải được danh sách NoteStudy.</p>
              <button type="button" className="btn btn-quiet" onClick={() => setRetryKey((value) => value + 1)}>Tải lại</button>
            </div>
          )}
          {status === "ready" && notes.length === 0 && (
            <div className="note-list-state"><h3>Chưa có NoteStudy</h3><p>Tạo một NoteStudy để thêm tài liệu và bắt đầu hỏi đáp.</p></div>
          )}
          {notes.length > 0 && visibleNotes.length === 0 && (
            <div className="note-list-state" role="status">
              <h3>Không tìm thấy sổ tay phù hợp</h3>
              <button type="button" className="btn btn-quiet" onClick={() => setQuery("")}>Xóa tìm kiếm</button>
            </div>
          )}
          {visibleNotes.length > 0 && (
            <ul className="note-list" aria-label="Danh sách NoteStudy">
              {visibleNotes.map((note) => (
                <li className="note-row" key={note.id}>
                  <span className="note-row-icon"><StudyIcon name="library" /></span>
                  <div className="note-row-info">
                    {note.deleting ? <h3>{note.name}</h3> : <h3><a href={noteHref(note.id)}>{note.name}</a></h3>}
                    <p>{note.deleting ? "Đang chờ xóa" : note.file_count + " tài liệu"}</p>
                    <div className="landing-note-dates">
                      <span>Tạo <time dateTime={note.created_at}>{noteDate.format(new Date(note.created_at))}</time></span>
                      <span>Cập nhật <time dateTime={note.updated_at ?? note.created_at}>
                        {noteDate.format(new Date(note.updated_at ?? note.created_at))}
                      </time></span>
                    </div>
                  </div>
                  <div className="note-actions">
                    {!note.deleting && <>
                      <a href={noteHref(note.id)} className="btn btn-secondary" aria-label={"Mở " + note.name}>Mở</a>
                      <button className="btn btn-quiet" onClick={() => setDialog({ kind: "rename", note })}
                        aria-label={"Đổi tên " + note.name}>Đổi tên</button>
                    </>}
                    <button className="btn btn-quiet danger-text" onClick={() => setDialog({ kind: "delete", note })}
                      aria-label={"Xóa " + note.name}>{note.deleting ? "Thử xóa lại" : "Xóa"}</button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      {dialog?.kind === "new" && (
        <ActionDialog title="Tạo NoteStudy" initialName="" submitLabel="Tạo" onClose={() => setDialog(null)}
          onSubmit={async (name) => { const note = await createNote(name); setQuery(""); setNotes((items) => [note, ...items]); }} />
      )}
      {dialog?.kind === "rename" && (
        <ActionDialog title="Đổi tên NoteStudy" initialName={dialog.note.name} submitLabel="Lưu tên" onClose={() => setDialog(null)}
          onSubmit={async (name) => {
            const updated = await renameNote(dialog.note.id, name);
            setNotes((items) => items.map((note) => note.id === updated.id ? updated : note));
          }} />
      )}
      {dialog?.kind === "delete" && (
        <ActionDialog title="Xóa NoteStudy?" description={"Tài liệu, chỉ mục và lịch sử của “" + dialog.note.name + "” sẽ bị xóa."}
          submitLabel="Xóa NoteStudy" danger onClose={() => setDialog(null)} onSubmit={async () => {
            try {
              await deleteNote(dialog.note.id);
              setNotes((items) => items.filter((note) => note.id !== dialog.note.id));
            } catch (error) {
              void listNotes().then(setNotes).catch(() => {});
              throw error;
            }
          }} />
      )}
    </>
  );
}
