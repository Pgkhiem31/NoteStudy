import { useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import type { Provider } from "./api";
import geminiLogo from "./assets/logos/gemini.svg";
import ollamaLogo from "./assets/logos/ollama.svg";

// Ollama first: it runs on this computer and is the one to try first.
const models: { value: Provider; name: string; note: string; logo: string }[] = [
  { value: "ollama", name: "Ollama", note: "Chạy trên máy này, không gửi tài liệu ra ngoài", logo: ollamaLogo },
  { value: "gemini", name: "Gemini", note: "Mô hình của Google, cần kết nối Internet", logo: geminiLogo },
];

/** Which model answers: a button showing the current one that drops down the list (a listbox, keyboard included).
 *  up: the list opens above the button, for the composer at the bottom of the page. */
export function ModelPicker({ value, onChange, disabled, up = false }: {
  value: Provider; onChange: (provider: Provider) => void; disabled?: boolean; up?: boolean;
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const current = models.find((model) => model.value === value) ?? models[0];

  useEffect(() => { if (disabled) setOpen(false); }, [disabled]);
  useEffect(() => {
    if (!open) return;
    list.current?.focus();
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  function show() {
    setActive(Math.max(0, models.findIndex((model) => model.value === value)));
    setOpen(true);
  }

  function choose(index: number) {
    onChange(models[index].value);
    setOpen(false);
    button.current?.focus();
  }

  function listKey(event: KeyboardEvent<HTMLUListElement>) {
    const last = models.length - 1;
    const moves: Record<string, number> = { ArrowDown: active === last ? 0 : active + 1,
      ArrowUp: active === 0 ? last : active - 1, Home: 0, End: last };
    if (event.key in moves) {
      event.preventDefault();
      setActive(moves[event.key]);
    } else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      choose(active);
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();  // closes only this list, not the panel around it
      setOpen(false);
      button.current?.focus();
    } else if (event.key === "Tab") {
      setOpen(false);
    }
  }

  return <div className="model-picker" ref={root}>
    <button ref={button} type="button" className="model-trigger" disabled={disabled} aria-haspopup="listbox"
      aria-expanded={open} aria-controls={open ? id : undefined} aria-label={"Mô hình: " + current.name}
      onClick={() => open ? setOpen(false) : show()}
      onKeyDown={(event) => { if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); show(); } }}>
      <img src={current.logo} alt="" />
      <span>{current.name}</span>
      <svg className="model-chevron" aria-hidden="true" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6" /></svg>
    </button>
    {open && <ul ref={list} id={id} className={"model-menu" + (up ? " up" : "")} role="listbox" tabIndex={-1}
      aria-label="Chọn mô hình" aria-activedescendant={`${id}-${active}`} onKeyDown={listKey}>
      {models.map((model, index) => <li key={model.value} id={`${id}-${index}`} role="option"
        aria-selected={model.value === value} className={"model-item" + (index === active ? " is-active" : "")}
        onPointerMove={() => setActive(index)} onClick={() => choose(index)}>
        <img src={model.logo} alt="" />
        <span className="model-item-text"><strong>{model.name}</strong><small>{model.note}</small></span>
        <svg className="model-check" aria-hidden="true" viewBox="0 0 24 24"><path d="m5 12 5 5 9-10" /></svg>
      </li>)}
    </ul>}
  </div>;
}
