import { useLayoutEffect, useRef, useState } from "react";
import { documentLocationUnit } from "./api";
import type { StudyResult } from "./api";
import { MathText } from "./MathText";

// One colour per branch, dark enough for white text on its filled node; the leaves use a light tint of it.
const colors = ["#0d7480", "#3b5bdb", "#7048b8", "#c2255c", "#c2410c", "#5c7c1e", "#9a6b00", "#495057"];

type Line = { d: string; color: string; width: number };

export function Mindmap({ result }: { result: StudyResult }) {
  const { branches } = result;
  const [shown, setShown] = useState<boolean[]>(() => branches.map(() => true));
  const [lines, setLines] = useState<Line[]>([]);
  const map = useRef<HTMLDivElement>(null);
  const nodes = useRef(new Map<string, HTMLElement>());
  const node = (id: string) => (element: HTMLElement | null) => {
    if (element) nodes.current.set(id, element); else nodes.current.delete(id);
  };

  // The lines join the real boxes of the nodes, so they follow the text however it wraps.
  useLayoutEffect(() => {
    const area = map.current;
    if (!area) return;
    const draw = () => {
      const origin = area.getBoundingClientRect();
      const edge = (id: string, side: "left" | "right") => {
        const box = nodes.current.get(id)?.getBoundingClientRect();
        return box ? { x: (side === "right" ? box.right : box.left) - origin.left, y: box.top + box.height / 2 - origin.top } : null;
      };
      const next: Line[] = [];
      const join = (from: string, to: string, color: string, width: number) => {
        const a = edge(from, "right"), b = edge(to, "left");
        if (!a || !b) return;
        const bend = (b.x - a.x) / 2;
        next.push({ d: `M${a.x} ${a.y}C${a.x + bend} ${a.y} ${b.x - bend} ${b.y} ${b.x} ${b.y}`, color, width });
      };
      branches.forEach((branch, index) => {
        const color = colors[index % colors.length];
        join("root", "b" + index, color, 3);
        if (shown[index]) branch.points.forEach((_, point) => join("b" + index, `p${index}.${point}`, color, 2));
      });
      setLines(next);
    };
    draw();
    const watcher = new ResizeObserver(draw);
    watcher.observe(area);
    return () => watcher.disconnect();
  }, [branches, shown]);

  const allShown = shown.every(Boolean);
  return <div className="mm">
    <div className="mm-tools">
      <p className="doc-meta">Bấm vào một nhánh để ẩn hoặc hiện các ý chi tiết của nó.</p>
      <button type="button" className="btn btn-secondary" onClick={() => setShown(branches.map(() => !allShown))}>
        {allShown ? "Ẩn chi tiết để tự kiểm tra" : "Hiện tất cả chi tiết"}
      </button>
    </div>
    <div className="mm-scroll">
      <div className="mm-canvas" ref={map}>
        <svg className="mm-lines" aria-hidden="true">
          {lines.map((line, index) => <path key={index} d={line.d} stroke={line.color} strokeWidth={line.width} fill="none" strokeLinecap="round" />)}
        </svg>
        <div className="mm-root" ref={node("root")}>{result.title || "Nội dung tài liệu"}</div>
        <ul className="mm-branches">
          {branches.map((branch, index) => {
            const open = shown[index];
            const color = colors[index % colors.length];
            return <li key={index} className="mm-branch" style={{ "--mm": color } as React.CSSProperties}>
              <button type="button" className="mm-branch-node" ref={node("b" + index)} aria-expanded={open}
                onClick={() => setShown(shown.map((value, at) => at === index ? !value : value))}>
                <span className="mm-number" aria-hidden="true">{index + 1}</span>
                <span className="mm-label"><MathText text={branch.label} /></span>
                <small title={branch.source.filename}><span className="mm-file">{branch.source.filename}</span><span>, {documentLocationUnit(branch.source.filename)} {branch.source.page_number}{branch.source.page_end && branch.source.page_end > branch.source.page_number ? "–" + branch.source.page_end : ""}</span></small>
              </button>
              {open && <ul className="mm-leaves">
                {branch.points.map((point, at) => <li key={at} className="mm-leaf" ref={node(`p${index}.${at}`)}><MathText text={point} /></li>)}
              </ul>}
            </li>;
          })}
        </ul>
      </div>
    </div>
  </div>;
}
