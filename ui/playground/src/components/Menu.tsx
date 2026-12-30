import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { Icon } from "./icons";

export interface MenuItem {
  label: string;
  onClick: () => void;
}

/** The menu at the end of the bar: what a person does to the whole plan, now and then. */
export default function Menu({ label, items }: { label: string; items: MenuItem[] }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", away);
    box.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  const onKeyDown = (e: KeyboardEvent) => {
    if (!open) return;
    if (e.key === "Escape") {
      setOpen(false);
      button.current?.focus();
    }
    if (e.key === "Tab") setOpen(false);
    const all = [...(box.current?.querySelectorAll<HTMLElement>("[role=menuitem]") ?? [])];
    const at = all.indexOf(document.activeElement as HTMLElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    all[Math.min(Math.max(to, 0), all.length - 1)]?.focus();
  };
  return (
    <div className="pop" ref={box} onKeyDown={onKeyDown}>
      <button
        ref={button}
        type="button"
        className={`icon-btn${open ? " is-open" : ""}`}
        aria-label={label}
        title={label}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((x) => !x)}
      >
        <Icon name="more" />
      </button>
      {open && (
        <div className="pop-list" role="menu" aria-label={label}>
          {items.map((i) => (
            <button
              key={i.label}
              type="button"
              role="menuitem"
              tabIndex={-1}
              onClick={() => {
                setOpen(false);
                button.current?.focus();
                i.onClick();
              }}
            >
              {i.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export interface Question {
  title: string;
  text: ReactNode;
  label: string;
  yes: () => void;
}

/** One question before the plan on the screen is replaced. */
export function Confirm({ question, onClose }: { question: Question; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (!ref.current?.open) ref.current?.showModal();
  }, []);
  return (
    <dialog ref={ref} className="ask" aria-labelledby="ask-title" onClose={onClose} onClick={(e) => e.target === ref.current && onClose()}>
      <div className="ask-in">
        <h2 id="ask-title">{question.title}</h2>
        <p>{question.text}</p>
        <div className="btn-row">
          {/* First in the dialog, so it opens with the focus on the way out. */}
          <button type="button" className="btn btn--ghost" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn--danger"
            onClick={() => {
              question.yes();
              onClose();
            }}
          >
            {question.label}
          </button>
        </div>
      </div>
    </dialog>
  );
}
