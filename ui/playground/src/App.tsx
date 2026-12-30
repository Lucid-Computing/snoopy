import { ReactFlowProvider } from "@xyflow/react";
import { useCallback, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from "react";
import { AGREEMENT, loadAgreement, pageMessage, READONLY, saveAgreement, savedAgo, type ServerIssue, type SignChecks } from "./agreement";
import Canvas from "./components/Canvas";
import CodePane from "./components/CodePane";
import { ReadOnly, Select } from "./components/fields";
import { Icon } from "./components/icons";
import Inspector from "./components/Inspector";
import Menu, { Confirm, type Question } from "./components/Menu";
import { causes, stateOf } from "./plan/describe";
import { badBindings, lintPlan } from "./plan/lint";
import { completeLayout } from "./plan/layout";
import { SAMPLE_SOURCES, samplePlan } from "./plan/samples";
import type { Issue } from "./plan/types";
import { exportJson, planToJson, jsonToPlan } from "./plan/json";
import { drawing, drawnHeight } from "./plan/view";
import { type Action, initialState, persist, readsOnly, reducer } from "./state/store";

/** What the server holds for the agreement being edited (agreement mode only). */
interface Server {
  digest: string;
  /** The JSON of the plan as last loaded or saved: the baseline for "unsaved changes". */
  savedCode: string;
  editable: boolean;
  loading: boolean;
  saving: boolean;
  error: string | null;
  /** The box loader's reasons for refusing the last save; cleared by the next edit. */
  refused: Issue[];
  /** The server's sign checks for the saved version; null until the plan has loaded. */
  checks: SignChecks | null;
  /** When the plan was last saved, by this browser's clock; null if unknown. */
  savedAt: number | null;
  /** Why the last save failed and the plan it was for; null after a save that worked. */
  failed: { code: string; message: string; retry: boolean } | null;
}

/** A change is saved this long after the last edit, so a sentence is not a save per letter. */
const AUTOSAVE_MS = 1000;
/** How long to wait before trying a save again that may work later. */
const RETRY_MS = 10_000;

const fromServer = (issues: ServerIssue[]): Issue[] =>
  issues.map((i) => ({ severity: "error", message: i.message, nodeId: i.node ?? undefined, path: i.path }));

/** Inside the plan page's frame: that page shows the save note and holds the leave guard (plan.js). */
const EMBEDDED = typeof window !== "undefined" && window.parent !== window;

/** A field where the browser's own undo applies: text inputs, text areas and code editors. */
function isTextField(el: Element | null): boolean {
  if (!el) return false;
  if (el.closest("[contenteditable]:not([contenteditable=false])")) return true;
  if (el instanceof HTMLTextAreaElement) return true;
  return (
    el instanceof HTMLInputElement &&
    !["checkbox", "radio", "button", "submit", "reset", "file", "range", "color"].includes(el.type)
  );
}

// Undo grouping: every focus change starts a new typing session, and the edits one event
// sends (React Flow deletes a block's connections and then the block) share a tick.
let focusSeq = 0;
let tick = 0;
let tickOpen = false;
function editGroup(): string {
  if (isTextField(document.activeElement)) return `field${focusSeq}`;
  if (!tickOpen) {
    tick += 1;
    tickOpen = true;
    queueMicrotask(() => (tickOpen = false));
  }
  return `tick${tick}`;
}

/** "last saved ... ago", counting up on its own so the diagram is not drawn again each second. */
function SaveNote({ text, savedAt, bad, tell }: {
  /** Shown instead of the time: loading, saving, or why the plan is not saved. */
  text: string | null;
  savedAt: number | null;
  bad: boolean;
  /** Hands the note to the plan page around the builder, which then shows it. */
  tell: ((note: string) => void) | null;
}) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (text !== null) return;
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [text, savedAt]);
  const words = text ?? savedAgo(savedAt, now);
  const note = words.charAt(0).toUpperCase() + words.slice(1);
  useEffect(() => tell?.(note), [note, tell]);
  return tell ? null : <span className={`bar-note bar-save${bad ? " is-bad" : ""}`}>{note}</span>;
}

export default function App() {
  const [state, rawDispatch] = useReducer(reducer, undefined, initialState);
  // A plan that is only read answers to looking around and to nothing else (readsOnly).
  const readOnly = useRef(READONLY);
  const dispatch = useCallback((a: Action) => {
    if (!readOnly.current || readsOnly(a)) rawDispatch({ ...a, group: editGroup() });
  }, []);
  useEffect(() => {
    const onFocus = () => (focusSeq += 1);
    document.addEventListener("focusin", onFocus);
    return () => document.removeEventListener("focusin", onFocus);
  }, []);
  // The plan panel (title, description, what is left to do) opens from the state and the menu.
  const [planOpen, setPlanOpen] = useState(false);
  const [question, setQuestion] = useState<Question | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const { plan, codeOpen, selected } = state;
  const [server, setServer] = useState<Server>({
    digest: "",
    savedCode: "",
    editable: false,
    loading: Boolean(AGREEMENT),
    saving: false,
    error: null,
    refused: [],
    checks: null,
    savedAt: null,
    failed: null,
  });

  const ro = READONLY || (Boolean(AGREEMENT) && !server.loading && !server.editable);
  readOnly.current = ro;

  useEffect(() => {
    const t = setTimeout(() => persist(state), 250);
    return () => clearTimeout(t);
  }, [state]);

  // Agreement mode: the plan comes from the server, once, when the page opens.
  useEffect(() => {
    if (!AGREEMENT) return;
    let cancelled = false;
    loadAgreement(AGREEMENT)
      .then((s) => {
        if (cancelled) return;
        dispatch({ type: "loadPlan", plan: s.plan, sample: "deployed" });
        setServer((x) => ({
          ...x,
          digest: s.digest,
          savedCode: planToJson(s.plan),
          editable: s.editable && !READONLY,
          loading: false,
          refused: fromServer(s.issues),
          checks: s.checks,
          savedAt: s.savedAt,
        }));
      })
      .catch((e: Error) => {
        if (cancelled) return;
        setServer((x) => ({ ...x, loading: false, error: e.message }));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const lint = useMemo(() => lintPlan(plan, { agreement: Boolean(AGREEMENT) }), [plan]);
  const issues = useMemo(() => causes([...server.refused, ...lint]), [server.refused, lint]);
  const bad = useMemo(() => badBindings(plan), [plan]);
  const nErr = issues.filter((i) => i.severity === "error").length;
  const left = stateOf(issues);

  // A new edit retires the server's objections to the previous attempt.
  const currentCode = planToJson(plan);
  useEffect(() => {
    if (server.refused.length) setServer((x) => ({ ...x, refused: [] }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentCode]);

  const dirty = Boolean(AGREEMENT) && !server.loading && !server.error && currentCode !== server.savedCode;
  useEffect(() => {
    if (selected) setPlanOpen(false);
  }, [selected]);

  const [toast, setToast] = useState(state.toast);
  useEffect(() => {
    if (!state.toast) return;
    setToast(state.toast);
    const t = setTimeout(() => setToast(null), 4500);
    return () => clearTimeout(t);
  }, [state.toast]);

  const save = async () => {
    if (!AGREEMENT || server.saving) return;
    setServer((x) => ({ ...x, saving: true }));
    const r = await saveAgreement(AGREEMENT, plan, server.digest);
    if (r.ok) {
      setServer((x) => ({
        ...x,
        saving: false,
        digest: r.digest,
        savedCode: currentCode,
        refused: [],
        checks: r.checks,
        savedAt: Date.now(),
        failed: null,
      }));
    } else {
      setServer((x) => ({
        ...x,
        saving: false,
        refused: fromServer(r.issues),
        failed: { code: currentCode, message: r.message, retry: Boolean(r.retry) },
      }));
      // Once per reason: the note keeps showing it while the builder tries again.
      if (r.message !== server.failed?.message) dispatch({ type: "toast", kind: "error", text: r.message });
    }
  };

  // Each change is saved by itself, one save at a time, once the plan has no errors. Leaving
  // with unsaved changes asks first (the plan page does that when the builder sits in its frame).
  const canSave = Boolean(AGREEMENT) && server.editable && dirty && nErr === 0 && !server.saving;
  const saveRef = useRef<() => Promise<void>>(save);
  saveRef.current = save;
  const canSaveRef = useRef(canSave);
  canSaveRef.current = canSave;
  const { failed } = server;
  useEffect(() => {
    if (!canSave) return;
    const again = failed?.code === currentCode;
    if (again && !failed.retry) return; // the server refused this very plan
    const t = setTimeout(() => void saveRef.current(), again ? RETRY_MS : AUTOSAVE_MS);
    return () => clearTimeout(t);
  }, [canSave, currentCode, failed]);
  useEffect(() => {
    if (!AGREEMENT || !EMBEDDED) return;
    const onMessage = (e: MessageEvent) => {
      if (e.origin !== window.location.origin || e.source !== window.parent) return;
      if (e.data?.type === "aiab-plan-save" && canSaveRef.current) void saveRef.current();
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);
  useEffect(() => {
    if (!dirty || !server.editable || EMBEDDED) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, server.editable]);

  // Ctrl/Cmd+Z undoes a plan edit, Ctrl/Cmd+Shift+Z or Ctrl+Y redoes it. In a text field or
  // code editor the keys stay with the field's own undo.
  const canUndo = state.past.length > 0;
  const canRedo = state.future.length > 0;
  useEffect(() => {
    if (ro) return;
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || isTextField(e.target as Element)) return;
      const key = e.key.toLowerCase();
      const undo = key === "z" && !e.shiftKey;
      const redo = (key === "z" && e.shiftKey) || (key === "y" && e.ctrlKey && !e.shiftKey);
      if (!undo && !redo) return;
      e.preventDefault();
      rawDispatch({ type: undo ? "undo" : "redo" });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [ro]);

  const modified = (key: string) => planToJson(plan) !== planToJson(samplePlan(key));
  const loadSample = (key: string, title: string, label: string) => {
    const yes = () => dispatch({ type: "loadPlan", plan: samplePlan(key), sample: key });
    if (!modified(state.sample)) return yes();
    setQuestion({ title, text: "Your changes to this plan are lost. Export the plan first to keep them.", label, yes });
  };

  const download = () => {
    const blob = new Blob([exportJson(plan, state.layout)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${plan.plan_id}.plan.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const importFile = async (file: File) => {
    const r = jsonToPlan(await file.text(), { allowLayout: true });
    if (!r.ok) {
      dispatch({
        type: "toast",
        kind: "error",
        text: `Import failed: ${r.issues[0].line ? `line ${r.issues[0].line}: ` : ""}${r.issues[0].message}`,
      });
      return;
    }
    // In agreement mode the plan keeps the agreement's name, whatever the file says.
    const imported = AGREEMENT ? { ...r.plan, plan_id: AGREEMENT } : r.plan;
    if (AGREEMENT) {
      // An import is saved at once like any edit, so it is an undo step, always of its own.
      const layout = completeLayout(imported, r.layout ?? {});
      rawDispatch({ type: "setPlan", plan: imported, layout, select: null });
      dispatch({ type: "relayout", layout });
    } else dispatch({ type: "loadPlan", plan: imported, layout: r.layout });
    dispatch({ type: "toast", text: `Imported ${file.name}${r.layout ? "" : " (laid out automatically)"}` });
  };

  // The settings stand at the right of the diagram, or of the plan file.
  const pane = Boolean(selected) || planOpen;
  const unfinished = issues.some((i) => i.kind === "incomplete") && !left?.wrong;
  const saveNote = !AGREEMENT
    ? null
    : server.loading
      ? "Loading"
      : server.error
        ? server.error
        : ro
          ? "Read only"
          : server.saving
            ? "Saving"
            : dirty
              ? nErr
                ? unfinished
                  ? "Not saved: finish the plan first"
                  : "Not saved: fix the errors first"
                : (failed?.message ?? "Saving")
              : null; // saved: SaveNote says when
  const noteBad = Boolean(server.error) || (dirty && (nErr > 0 || Boolean(failed)));
  // In the plan page a plan that is only read takes the height of its diagram, not a whole window.
  const bar = useRef<HTMLElement>(null);
  const [height, setHeight] = useState<number | null>(null);
  const measured = EMBEDDED && READONLY && !server.loading && !server.error;
  useLayoutEffect(() => {
    if (!measured) return;
    const measure = () => {
      const box = drawing(plan, state.layout);
      if (box) setHeight((bar.current?.offsetHeight ?? 0) + drawnHeight(box, document.documentElement.clientWidth));
    };
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [measured, plan, state.layout]);
  const tellPage = useCallback(
    (note: string) =>
      window.parent.postMessage(pageMessage({ dirty, canSave, note, bad: noteBad }, server, height), window.location.origin),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [dirty, canSave, noteBad, server.digest, server.checks, height],
  );

  // Enter on a block opens its settings with the focus in them; Escape goes back to the block.
  const side = useRef<HTMLElement>(null);
  const [focusPane, setFocusPane] = useState(0);
  useEffect(() => {
    if (focusPane) side.current?.focus();
  }, [focusPane]);
  const open = useCallback(
    (id: string) => {
      dispatch({ type: "select", id });
      setFocusPane((n) => n + 1);
    },
    [dispatch],
  );
  const closePane = () => {
    const id = selected;
    dispatch({ type: "select", id: null });
    setPlanOpen(false);
    // Back to the block, or to what opened the plan's own settings.
    const from = id ? `.react-flow__node[data-id="${CSS.escape(id)}"]` : ".bar-status, .bar .pop > .icon-btn";
    document.querySelector<HTMLElement>(from)?.focus({ preventScroll: true });
  };
  const showPlan = () => {
    dispatch({ type: "select", id: null });
    setPlanOpen(true);
  };
  const show = (file: boolean) => file !== codeOpen && dispatch({ type: "toggleCode" });
  const loaded = !server.loading && !server.error;

  return (
    <ReactFlowProvider>
      <ReadOnly.Provider value={ro}>
        <div className="app">
          <header className="bar" ref={bar}>
            <div className="bar-left">
              {!AGREEMENT && (
                <>
                  <Select
                    className="bar-select"
                    label="Sample plan"
                    value={state.sample}
                    onChange={(e) => loadSample(e.target.value, "Replace this plan with the sample?", "Replace the plan")}
                  >
                    {SAMPLE_SOURCES.map((s) => (
                      <option key={s.key} value={s.key}>
                        {s.label.replace(/^\d+ · /, "")}
                      </option>
                    ))}
                  </Select>
                  <span className="bar-note">Nothing here runs or is sent anywhere</span>
                </>
              )}
              {AGREEMENT && ro && loaded && <span className="bar-note">Read only</span>}
              {loaded && left && (
                <button type="button" className={`bar-status${left.wrong ? " is-bad" : ""}`} aria-expanded={planOpen} onClick={showPlan}>
                  {left.text}
                </button>
              )}
              {AGREEMENT && (EMBEDDED || (!ro && loaded)) && (
                <SaveNote text={saveNote} savedAt={server.savedAt} bad={noteBad && !unfinished} tell={EMBEDDED ? tellPage : null} />
              )}
            </div>
            {loaded && (
              <div className="bar-right">
                {!ro && (
                  <span className="bar-history">
                    <button type="button" className="icon-btn" title="Undo" aria-label="Undo" disabled={!canUndo} onClick={() => rawDispatch({ type: "undo" })}>
                      <Icon name="undo" />
                    </button>
                    <button type="button" className="icon-btn" title="Redo" aria-label="Redo" disabled={!canRedo} onClick={() => rawDispatch({ type: "redo" })}>
                      <Icon name="redo" />
                    </button>
                  </span>
                )}
                <span className="bar-tabs" role="group" aria-label="Show the plan as">
                  <button type="button" className={`bar-tab${codeOpen ? "" : " is-on"}`} aria-pressed={!codeOpen} onClick={() => show(false)}>
                    Diagram
                  </button>
                  <button type="button" className={`bar-tab bar-toggle${codeOpen ? " is-on" : ""}`} aria-pressed={codeOpen} onClick={() => show(true)}>
                    Plan file
                  </button>
                </span>
                {!ro && (
                  <Menu
                    label="More for this plan"
                    items={[
                      { label: "Title and description", onClick: showPlan },
                      { label: "Import plan", onClick: () => fileInput.current?.click() },
                      { label: "Export plan", onClick: download },
                      ...(AGREEMENT
                        ? []
                        : [{ label: "Reset to sample", onClick: () => loadSample(state.sample, "Reset to the sample?", "Reset to sample") }]),
                    ]}
                  />
                )}
              </div>
            )}
            {!ro && (
              <input
                ref={fileInput}
                type="file"
                accept=".json,application/json"
                hidden
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) importFile(f);
                  e.target.value = "";
                }}
              />
            )}
          </header>

          <main className={`work${pane && loaded ? " work--pane" : ""}`}>
            {server.loading ? (
              <Loading strip={!ro} />
            ) : server.error ? (
              <div className="failed" role="alert">
                <h2>The plan did not load</h2>
                <p>{server.error}</p>
                <button type="button" className="btn btn--ghost" onClick={() => window.location.reload()}>
                  Try again
                </button>
              </div>
            ) : (
              <>
                <section className="stage">
                  {/* The diagram stays under the plan file, so it is found where it was left. */}
                  <div className="stage-in" {...(codeOpen ? { inert: "" } : {})}>
                    <Canvas state={state} dispatch={dispatch} issues={issues} bad={bad} paneOpen={pane} onOpen={open} />
                  </div>
                  {codeOpen && <CodePane plan={plan} code={currentCode} selected={selected} dispatch={dispatch} onExport={download} />}
                </section>
                {pane && (
                  <aside
                    className="side nokey" // Delete pressed in here is not for the diagram (React Flow)
                    ref={side}
                    tabIndex={-1}
                    aria-label={selected ? "Settings of the block" : "Settings of the plan"}
                    onKeyDown={(e) => {
                      if (e.key === "Escape" && !e.defaultPrevented) closePane();
                    }}
                  >
                    <Inspector plan={plan} selected={selected} issues={issues} dispatch={dispatch} onClose={closePane} onOpen={open} />
                  </aside>
                )}
              </>
            )}
          </main>

          {question && <Confirm question={question} onClose={() => setQuestion(null)} />}
          <div className="toasts" role="status">
            {toast && (
              <button type="button" key={toast.seq} className="toast" title="Dismiss" onClick={() => setToast(null)}>
                {toast.kind === "error" && <Icon name="alert" className="is-bad" />}
                <span>{toast.text}</span>
              </button>
            )}
          </div>
        </div>
      </ReadOnly.Provider>
    </ReactFlowProvider>
  );
}

/** Three blocks and two lines, where the diagram will draw its first ones: no plan stands in for the plan. */
export function Loading({ strip = false }: { /** Leaves room for the row of blocks over the diagram. */ strip?: boolean }) {
  return (
    <div className={`loading${strip ? " loading--strip" : ""}`} role="status" aria-label="Loading the plan">
      <i />
      <i />
      <i />
    </div>
  );
}
