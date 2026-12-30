/**
 * The form controls of the settings pane. Each has two faces: a control, and, in a plan that
 * is only read (ReadOnly), its value as text. A read-only view is built from these, so it has
 * no field to disable.
 */
import { python } from "@codemirror/lang-python";
import { EditorView } from "@codemirror/view";
import CodeMirror from "@uiw/react-codemirror";
import {
  Children,
  createContext,
  Fragment,
  isValidElement,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { MODELS } from "../plan/ops";
import { Icon } from "./icons";

/** Whether the plan is only read here: values as text, nothing to change. */
export const ReadOnly = createContext(false);
export const useReadOnly = () => useContext(ReadOnly);

/** A value as text, in the place of its control. */
export function Value({ children, mono }: { children: ReactNode; mono?: boolean }) {
  return <p className={`val${mono ? " mono" : ""}`}>{children === "" ? "none" : children}</p>;
}

/** A setting: its name, its control, and one line on what is not obvious. `error` takes the hint's place. */
export function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: ReactNode;
  error?: string | null;
  /** One native control: the name is its label. Buttons go in a Group. */
  children: ReactNode;
}) {
  const ro = useReadOnly();
  const Tag = ro ? "div" : "label";
  return (
    <Tag className="f">
      <span className="f-label">{label}</span>
      {children}
      {error ? <span className="f-hint is-bad">{error}</span> : hint && <span className="f-hint">{hint}</span>}
    </Tag>
  );
}

/** A setting whose control is not one native field: a dropdown, a choice, a list. */
export function Group({ label, hint, children, className }: { label: string; hint?: ReactNode; children: ReactNode; className?: string }) {
  const id = useId();
  return (
    <div className={`f${className ? ` ${className}` : ""}`} role="group" aria-labelledby={id}>
      <span className="f-label" id={id}>
        {label}
      </span>
      {children}
      {hint && <span className="f-hint">{hint}</span>}
    </div>
  );
}

export function TextInput({
  value,
  onChange,
  label,
  placeholder,
  invalid,
}: {
  value: string;
  onChange: (v: string) => void;
  label?: string;
  placeholder?: string;
  invalid?: boolean;
}) {
  if (useReadOnly()) return <Value>{value}</Value>;
  return (
    <input
      className={invalid ? "is-invalid" : undefined}
      aria-label={label}
      aria-invalid={invalid || undefined}
      value={value}
      placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

/** A text of several lines, as tall as what is written in it. */
export function TextArea({
  value,
  onChange,
  rows = 3,
  mono,
  placeholder,
  invalid,
}: {
  value: string;
  onChange: (v: string) => void;
  rows?: number;
  mono?: boolean;
  placeholder?: string;
  invalid?: boolean;
}) {
  const ro = useReadOnly();
  const ref = useRef<HTMLTextAreaElement>(null);
  // Browsers without field-sizing (styles.css) get the height from here.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || CSS.supports("field-sizing", "content")) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight + 2}px`;
  }, [value]);
  if (ro) return <p className={`val val--text${mono ? " mono" : ""}`}>{value.trim() || "none"}</p>;
  return (
    <textarea
      ref={ref}
      rows={rows}
      className={[mono && "mono", invalid && "is-invalid"].filter(Boolean).join(" ") || undefined}
      value={value}
      placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

/** A text input that commits on blur or Enter (for ids and names, where each keystroke would rename). */
export function CommitInput({
  value,
  onCommit,
  className,
  label,
  check,
}: {
  value: string;
  onCommit: (v: string) => void;
  className?: string;
  label?: string;
  /** Why the text cannot be taken, shown under the field; it is not committed. */
  check?: (v: string) => string | null;
}) {
  const ro = useReadOnly();
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  if (ro) return <Value mono={className?.includes("mono")}>{value}</Value>;
  const text = draft.trim();
  const why = text !== value ? (check?.(text) ?? null) : null;
  const commit = () => {
    if (why) return;
    if (draft !== value) onCommit(text);
  };
  return (
    <>
      <input
        className={`${className ?? ""}${why ? " is-invalid" : ""}`.trim() || undefined}
        aria-label={label}
        aria-invalid={why ? true : undefined}
        value={draft}
        spellCheck={false}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") commit();
          if (e.key === "Escape" && draft !== value) {
            e.stopPropagation(); // it takes back the text; the settings stay open
            setDraft(value);
          }
        }}
      />
      {why && (
        <span className="f-hint is-bad" role="alert">
          {why}
        </span>
      )}
    </>
  );
}

/** The names of labels, fields and outputs: what the box's schema takes. */
export const NAME_RE = /^[a-z][a-z0-9_]*$/;
export const nameIssue = (v: string) =>
  NAME_RE.test(v) ? null : "Use small letters, digits and _, starting with a letter.";

/** A number typed as text, so a decimal point is a point in every locale. Arrow keys step it. */
export function NumberInput({
  value,
  onChange,
  min,
  max,
  step = 1,
  label,
}: {
  value: number;
  onChange: (v: number) => void;
  min?: number;
  max?: number;
  step?: number;
  /** The name a screen reader gives the box, when no visible label names it. */
  label?: string;
}) {
  const ro = useReadOnly();
  const [draft, setDraft] = useState(String(value));
  useEffect(() => setDraft((d) => (parse(d) === value ? d : String(value))), [value]);
  if (ro) return <Value>{value.toLocaleString("en-GB")}</Value>;
  const ok = (v: number | null): v is number =>
    v !== null && (min === undefined || v >= min) && (max === undefined || v <= max) && (step < 1 || Number.isInteger(v));
  const put = (v: number | null) => ok(v) && v !== value && onChange(v);
  return (
    <input
      className={`num-in${ok(parse(draft)) ? "" : " is-invalid"}`}
      inputMode={step < 1 ? "decimal" : "numeric"}
      aria-label={label}
      aria-invalid={ok(parse(draft)) ? undefined : true}
      title={range(min, max)}
      value={draft}
      onChange={(e) => {
        setDraft(e.target.value);
        put(parse(e.target.value));
      }}
      onBlur={() => setDraft(String(value))}
      onKeyDown={(e) => {
        if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
        e.preventDefault();
        const next = Number((value + (e.key === "ArrowUp" ? step : -step)).toFixed(4));
        if (!ok(next)) return;
        setDraft(String(next));
        put(next);
      }}
    />
  );
}
const parse = (text: string): number | null => {
  const t = text.trim().replace(",", ".");
  return /^-?\d+(\.\d+)?$/.test(t) ? Number(t) : null;
};
const range = (min?: number, max?: number) =>
  min !== undefined && max !== undefined ? `${min} to ${max}` : min !== undefined ? `${min} or more` : undefined;

/** One entry per line. */
export function LinesInput({
  value,
  onChange,
  rows = 2,
}: {
  value: string[];
  onChange: (v: string[]) => void;
  rows?: number;
}) {
  const ro = useReadOnly();
  const [text, setText] = useState(value.join("\n"));
  useEffect(() => {
    if (
      text
        .split("\n")
        .filter((l) => l.trim())
        .join("\n") !== value.join("\n")
    )
      setText(value.join("\n"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);
  if (ro) return value.length ? <ul className="val val--list">{value.map((l) => <li key={l}>{l}</li>)}</ul> : <Value>none</Value>;
  return (
    <TextArea
      rows={rows}
      value={text}
      onChange={(v) => {
        setText(v);
        onChange(
          v
            .split("\n")
            .map((l) => l.trim())
            .filter(Boolean),
        );
      }}
    />
  );
}

/** One thing on or off, its words part of the target. Read only, it says which. */
export function Check({
  checked,
  onChange,
  children,
  on = children,
  off,
}: {
  checked: boolean;
  onChange: (on: boolean) => void;
  children: ReactNode;
  /** What a reader sees when it is on; by default the words of the box. */
  on?: ReactNode;
  /** What a reader sees when it is off; by default nothing. */
  off?: ReactNode;
}) {
  if (useReadOnly()) return checked ? <Value>{on}</Value> : off ? <Value>{off}</Value> : null;
  return (
    <label className="check">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>{children}</span>
    </label>
  );
}

// Ink on paper, like the plan file: the code is a text both parties read, not a colour chart.
const pythonExt = [python(), EditorView.lineWrapping];

export function PythonEditor({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  if (useReadOnly()) return <pre className="doc">{value}</pre>;
  return (
    <div className="cm-wrap">
      <CodeMirror
        value={value}
        onChange={onChange}
        extensions={pythonExt}
        basicSetup={{ foldGutter: false, highlightActiveLine: false, highlightActiveLineGutter: false, syntaxHighlighting: false }}
        minHeight="180px"
        maxHeight="420px"
      />
    </div>
  );
}

/**
 * A segmented control: two or three choices side by side, one on. A radio group to a
 * screen reader; the arrow keys move the choice, Tab leaves the group.
 */
export function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  if (useReadOnly()) return <Value>{options.find((o) => o.value === value)?.label ?? value}</Value>;
  const move = (k: number) => {
    const next = (k + options.length) % options.length;
    onChange(options[next].value);
    refs.current[next]?.focus();
  };
  return (
    <div className="seg" role="radiogroup" aria-label={label}>
      {options.map((o, k) => (
        <button
          key={o.value}
          ref={(el) => {
            refs.current[k] = el;
          }}
          type="button"
          role="radio"
          aria-checked={o.value === value}
          tabIndex={o.value === value ? 0 : -1}
          className={o.value === value ? "on" : undefined}
          onClick={() => o.value !== value && onChange(o.value)}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight" || e.key === "ArrowDown") {
              e.preventDefault();
              move(k + 1);
            } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
              e.preventDefault();
              move(k - 1);
            }
          }}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** The text of a node: strings and numbers joined, elements' children followed. */
function textOf(node: ReactNode): string {
  if (node === null || node === undefined || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textOf).join("");
  if (isValidElement(node)) return textOf((node.props as { children?: ReactNode }).children);
  return "";
}

/** The <option> children of a Select, through fragments and arrays, as value and label. */
function optionsOf(children: ReactNode, out: { value: string; label: string }[] = []) {
  Children.forEach(children, (child) => {
    if (!isValidElement(child)) return;
    const props = child.props as { value?: string | number; children?: ReactNode };
    if (child.type === Fragment) optionsOf(props.children, out);
    else if (child.type === "option") {
      const label = textOf(props.children);
      out.push({ value: props.value === undefined ? label : String(props.value), label });
    }
  });
  return out;
}

/**
 * The site's own dropdown, used like a native <select> (value, onChange with
 * `e.target.value`, <option> children), with the markup and the keys of ui/assets/select.js.
 * The list floats over what follows it, so opening it moves nothing.
 */
export function Select({
  value,
  onChange,
  className,
  label,
  invalid,
  children,
}: {
  value: string | number;
  onChange: (e: { target: { value: string } }) => void;
  className?: string;
  /** The name a screen reader gives the button. */
  label?: string;
  invalid?: boolean;
  children: ReactNode;
}) {
  const ro = useReadOnly();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const options = optionsOf(children);
  const current = options.find((o) => o.value === String(value));
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", away);
    const list = box.current?.querySelector<HTMLElement>(".sel-list");
    list?.scrollIntoView({ block: "nearest" });
    (list?.querySelector<HTMLElement>("button.on") ?? list?.querySelector<HTMLElement>("button"))?.focus();
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  if (ro) return <Value>{current?.label ?? ""}</Value>;
  const shut = () => {
    setOpen(false);
    button.current?.focus();
  };
  const onKeyDown = (e: ReactKeyboardEvent) => {
    if (!open) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        setOpen(true);
      }
      return;
    }
    if (e.key === "Escape") {
      e.stopPropagation();
      return shut();
    }
    if (e.key === "Tab") return setOpen(false);
    const all = [...(box.current?.querySelectorAll<HTMLElement>(".sel-list button") ?? [])];
    const at = all.indexOf(document.activeElement as HTMLElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    all[Math.min(Math.max(to, 0), all.length - 1)]?.focus();
  };
  return (
    <div className={`sel${open ? " is-open" : ""}${className ? ` ${className}` : ""}`} ref={box} onKeyDown={onKeyDown}>
      <button
        ref={button}
        type="button"
        className={`sel-btn${invalid ? " is-invalid" : ""}`}
        aria-label={label ? `${label}: ${current?.label ?? ""}` : undefined}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={(e) => {
          e.preventDefault();
          setOpen((x) => !x);
        }}
      >
        <span className="sel-value">{current?.label ?? ""}</span>
        <span className="sel-caret" aria-hidden="true" />
      </button>
      {open && (
        <ul className="sel-list" role="listbox">
          {options.map((o) => (
            <li key={o.value} role="option" aria-selected={o.value === String(value)}>
              <button
                type="button"
                className={o.value === String(value) ? "on" : ""}
                onClick={(e) => {
                  e.preventDefault();
                  shut();
                  if (o.value !== String(value)) onChange({ target: { value: o.value } });
                }}
              >
                {o.label}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** The one way to take something out of a list, named after what it takes. */
export function Remove({ name, onClick }: { name: string; onClick: () => void }) {
  if (useReadOnly()) return null;
  return (
    <button type="button" className="icon-btn is-danger" aria-label={`Remove ${name}`} title={`Remove ${name}`} onClick={onClick}>
      <Icon name="trash" />
    </button>
  );
}

/** Adds an entry to the list above it. */
export function Add({ children, onClick, disabled }: { children: ReactNode; onClick: () => void; disabled?: boolean }) {
  if (useReadOnly()) return null;
  return (
    <button type="button" className="add" disabled={disabled} onClick={onClick}>
      <Icon name="plus" />
      {children}
    </button>
  );
}

/** A fold: what most readers do not need, one line until it is opened. */
export function Fold({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <details className={`fold${className ? ` ${className}` : ""}`}>
      <summary>
        <Icon name="right" />
        {label}
      </summary>
      <div className="fold-body">{children}</div>
    </details>
  );
}

/**
 * The model a block asks: one of the box's (MODELS). A plan that names another model still
 * opens and shows it, marked, with the box's models to change to.
 */
export function ModelField({
  id,
  model,
  onChange,
}: {
  id: string;
  /** The model's other settings in the plan, shown as they are: the box reads them and nothing here changes them. */
  model?: { temperature: number; max_output_tokens: number };
  onChange: (id: string) => void;
}) {
  const other = !MODELS.includes(id);
  return (
    <Group label="Model">
      <Select label="Model" value={id} invalid={other} onChange={(e) => onChange(e.target.value)}>
        {other && <option value={id}>{`${id} (the box refuses it)`}</option>}
        {MODELS.map((m) => (
          <option key={m} value={m}>
            {m}
          </option>
        ))}
      </Select>
      {other && <span className="f-hint is-bad">The box refuses a plan that names this model.</span>}
      {model && (
        <span className={`f-hint${model.temperature !== 0 ? " is-bad" : ""}`}>
          Temperature {model.temperature}
          {model.temperature !== 0 && " (the box refuses any but 0)"}, an answer of at most{" "}
          {model.max_output_tokens.toLocaleString("en-GB")} tokens; a longer one fails the run.
        </span>
      )}
    </Group>
  );
}
