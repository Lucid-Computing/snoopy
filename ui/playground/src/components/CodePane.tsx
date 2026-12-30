import { type Dispatch, type MouseEvent, useEffect, useMemo, useRef } from "react";
import { linesOf } from "../plan/json";
import type { Plan } from "../plan/types";
import type { Action } from "../state/store";
import { useReadOnly } from "./fields";

/** A line of the file as its marks and its words: the marks step back, the words are what is signed. */
function Marks({ line }: { line: string }) {
  const m = /^(\s*)("(?:[^"\\]|\\.)*": )?(.*)$/.exec(line);
  if (!m) return <>{line}</>;
  return (
    <>
      {m[1]}
      {m[2] && <span className="q">{m[2]}</span>}
      {m[3]}
    </>
  );
}

/**
 * The plan file, read only: plan.json as it is saved, the file both parties sign and the box
 * reads. The box runs no other description of the plan; a Code or Query block's Python is
 * the `code` text of its block here. The chosen block's lines are lit, and a click on a
 * block's lines chooses it.
 */
export default function CodePane({
  plan,
  code,
  selected,
  dispatch,
  onExport,
}: {
  plan: Plan;
  /** The text of the plan file. */
  code: string;
  selected: string | null;
  dispatch: Dispatch<Action>;
  onExport: () => void;
}) {
  const ro = useReadOnly();
  const blocks = useMemo(
    () => plan.nodes.map((n, i) => ({ id: n.id, lines: linesOf(code, ["nodes", i]) })),
    [plan, code],
  );
  const lit = blocks.find((b) => b.id === selected)?.lines;
  const file = useRef<HTMLPreElement>(null);
  const from = lit?.from;
  useEffect(() => {
    if (from === undefined) return;
    const el = file.current;
    const line = el?.children[from - 1] as HTMLElement | undefined;
    if (!el || !line) return;
    // Seen from its first line; a block already in sight does not move.
    const top = line.offsetTop - el.offsetTop;
    if (top < el.scrollTop || top > el.scrollTop + el.clientHeight - 80) el.scrollTop = top - 60;
  }, [from]);
  const choose = (e: MouseEvent) => {
    if (window.getSelection()?.toString()) return; // text is being selected, not a block
    const line = (e.target as Element).closest(".ln");
    if (!line || !file.current) return;
    const at = [...file.current.children].indexOf(line) + 1;
    const hit = blocks.find((b) => b.lines && at >= b.lines.from && at <= b.lines.to);
    if (hit) dispatch({ type: "select", id: hit.id });
  };
  return (
    <section className="code" aria-label="The plan file">
      <header className="code-head">
        <h2>plan.json</h2>
        <p>The file both parties sign and the box reads. Line breaks are added here for reading.</p>
        {ro && (
          <button type="button" className="quiet" onClick={onExport}>
            Export plan
          </button>
        )}
      </header>
      <pre className="code-file" ref={file} tabIndex={0} aria-label="plan.json" onClick={choose}>
        {code
          .trimEnd()
          .split("\n")
          .map((l, k) => (
            <span key={k} className={`ln${lit && k + 1 >= lit.from && k + 1 <= lit.to ? " is-lit" : ""}`}>
              <Marks line={l} />
              {"\n"}
            </span>
          ))}
      </pre>
    </section>
  );
}
