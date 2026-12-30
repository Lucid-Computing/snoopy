import { type Dispatch, Fragment, type ReactNode, useEffect, useRef, useState } from "react";
import { AGREEMENT } from "../agreement";
import { detail, told, TYPE_WORDS, weight } from "../plan/describe";
import { nodeToJson } from "../plan/json";
import {
  connect,
  DEFAULT_INCLUDED,
  deleteNodes,
  disconnect,
  type LlmMode,
  llmMode,
  narrowing,
  renameInput,
  renameOutput,
  setLlmMode,
  updateNode,
} from "../plan/ops";
import { accepts, INPUT_RULES, inputType, outputPort, splitRef } from "../plan/ports";
import { promptPreview, unsentInputs } from "../plan/prompt";
import { isQuery, parseQuery, type Query, queryCode } from "../plan/query";
import { METADATA, pathMeaning, type ReleasedField, released } from "../plan/released";
import { CLASSIFICATION_PATHS, classifierLabels, fieldPath, reportSource } from "../plan/report";
import { describeNode } from "../plan/shape";
import { outputSpec } from "../plan/spec";
import {
  type Classifier,
  FIELD_TYPES,
  type FieldType,
  type FinalReport,
  type InputLogs,
  isReport,
  type Issue,
  MAX_CONTENT_CHARS,
  MAX_INCLUDED,
  MAX_RESULT_BYTES,
  METADATA_FIELDS,
  type MetadataField,
  type Output,
  PORT_TYPES,
  type Plan,
  type PlanNode,
  type PortType,
  RECORD_FIELDS,
  RECORD_KINDS,
  type RecordField,
  type RecordsReport,
  type RunLlm,
  type RunPython,
} from "../plan/types";
import { wouldCycle } from "../plan/validate";
import type { Action } from "../state/store";
import {
  Add,
  Check,
  CommitInput,
  Field,
  Fold,
  Group,
  LinesInput,
  ModelField,
  nameIssue,
  NumberInput,
  PythonEditor,
  Remove,
  Segmented,
  Select,
  TextArea,
  TextInput,
  useReadOnly,
  Value,
} from "./fields";
import { CombineForm, FilterDetails, FilterForm, type Op, PortPicker, type SetNode, Threshold } from "./FilterForms";
import { Glyph, Icon } from "./icons";
import { BLOCK_META, kindOf, SOURCE_OPTIONS } from "./nodeMeta";
import { SessionPicker } from "./SessionPicker";

interface Props {
  plan: Plan;
  selected: string | null;
  issues: Issue[];
  dispatch: Dispatch<Action>;
  /** Closes the settings, and gives the focus back to what they were about. */
  onClose: () => void;
  /** Opens a block's settings with the focus in them. */
  onOpen: (id: string) => void;
}

/**
 * The settings column. A block's: its name, the one decision it holds, what it reads and
 * hands on, and the rest under Details. What is wrong or unfinished stands at the foot, so
 * a message never moves the field being filled in.
 */
export default function Inspector({ plan, selected, issues, dispatch, onClose, onOpen }: Props) {
  const node = plan.nodes.find((n) => n.id === selected);
  if (!node) return <PlanPanel plan={plan} issues={issues} dispatch={dispatch} onClose={onClose} onOpen={onOpen} />;
  return <BlockPane key={node.id} plan={plan} node={node} issues={issues} dispatch={dispatch} onClose={onClose} onOpen={onOpen} />;
}

function BlockPane({ plan, node, issues, dispatch, onClose, onOpen }: Omit<Props, "selected"> & { node: PlanNode }) {
  const ro = useReadOnly();
  const set: SetNode = (next) => dispatch({ type: "update", f: (p) => updateNode(p, node.id, () => next) });
  const op: Op = (r, select) =>
    r.ok ? dispatch({ type: "setPlan", plan: r.plan, select }) : dispatch({ type: "toast", text: r.message, kind: "error" });
  const query = parseQuery(node);
  const mode = llmMode(node);
  const kind = kindOf(node);
  const meta = BLOCK_META[kind];
  const own = issues.filter((i) => i.nodeId === node.id);
  const wrong = (key: string) => own.some((i) => i.severity === "error" && i.path?.includes(key));

  return (
    <div className={`insp insp--${node.type}`}>
      <Head
        tile={<Glyph kind={kind} />}
        title={
          ro ? (
            <h2 className="insp-title">{node.title || node.id}</h2>
          ) : (
            <input
              className="insp-title"
              aria-label="Title of the block"
              value={node.title ?? ""}
              placeholder={meta.label}
              title={node.title}
              onChange={(e) => set({ ...node, title: e.target.value || undefined })}
            />
          )
        }
        kind={node.title === meta.label ? detail(node) : meta.label}
        onClose={onClose}
      />
      <div className="insp-body">
        <p className="insp-blurb">{meta.blurb}</p>

        {node.type === "input_logs" && <InputLogsForm node={node} set={set} />}
        {node.type === "filter_logs" && <FilterForm plan={plan} node={node} set={set} />}
        {node.type === "combine_logs" && <CombineForm node={node} set={set} />}
        {node.type === "run_python" && query && <QueryForm node={node} query={query} set={set} />}
        {node.type === "run_python" && !query && <RunPythonForm plan={plan} node={node} set={set} op={op} />}
        {node.type === "classifier" && (
          <Field label="Question" hint="The box puts it inside its own prompt, with the labels and the examples.">
            <TextArea
              rows={4}
              value={node.config.instructions}
              onChange={(instructions) => set({ ...node, config: { ...node.config, instructions } })}
            />
          </Field>
        )}
        {node.type === "run_llm" && <PromptsForm node={node} set={set} />}
        {mode && (
          <Group label="Answer">
            <Segmented<LlmMode>
              label="Answer"
              value={mode}
              options={[
                { value: "label", label: "A label and a score" },
                { value: "free", label: "Free prompt" },
              ]}
              onChange={(to) => {
                // Coming back to a mode brings back what the block held in it.
                lastInMode.set(`${node.id} ${mode}`, node);
                op(setLlmMode(plan, node.id, to, lastInMode.get(`${node.id} ${to}`)));
              }}
            />
            <span className="f-hint">
              {mode === "label"
                ? "The box accepts only one of these labels and a score as the answer, never free text. A Report can count them."
                : "A Report cannot count these answers; it can release the fields of one object."}
            </span>
          </Group>
        )}
        {node.type === "classifier" && (
          <ClassifierForm node={node} set={set} fromItems={inputType(plan, node, "items") === "Items"} wrong={wrong("labels")} />
        )}
        {node.type === "run_llm" && <OutputEditor plan={plan} node={node} op={op} set={set} />}
        {node.type === "final_report" && <ReportForm plan={plan} node={node} set={set} />}
        {node.type === "records_report" && <RecordsReportForm plan={plan} node={node} set={set} />}

        {node.type !== "input_logs" && (
          <dl className="io">
            <Reads plan={plan} node={node} op={op} onOpen={onOpen} />
            {!isReport(node) && (
              <>
                <dt>Produces</dt>
                <dd>{sentence(outputSpec(node).kind)}</dd>
              </>
            )}
          </dl>
        )}

        <Fold label="Details" className="insp-details">
          {node.type === "filter_logs" && <FilterDetails plan={plan} node={node} set={set} />}
          {node.type === "classifier" && <ClassifierDetails node={node} set={set} />}
          {node.type === "run_llm" && (
            <ModelField
              id={node.config.model.id}
              model={node.config.model}
              onChange={(id) => set({ ...node, config: { ...node.config, model: { ...node.config.model, id } } })}
            />
          )}
          {node.type === "final_report" && <ReportDetails node={node} set={set} />}
          {node.type === "records_report" && <RecordsReportDetails node={node} set={set} />}
          <div className="docs">
            <PromptFold plan={plan} node={node} />
            {query && node.type === "run_python" && (
              <Fold label="Python the box runs">
                <p className="f-hint">The builder writes this text from the settings above, and the box runs it as it stands.</p>
                <pre className="doc">{node.config.code}</pre>
              </Fold>
            )}
            {!isReport(node) && <Shape node={node} />}
            <Fold label="In the plan file">
              <p className="f-hint">This block as plan.json holds it, the file both parties sign and the box reads.</p>
              <pre className="doc">{nodeToJson(node)}</pre>
            </Fold>
          </div>
        </Fold>
      </div>
      {(!ro || own.length > 0) && (
        <div className="insp-foot">
          <ul className="insp-issues" aria-live="polite">
            {own.map((i, k) => (
              <li key={k} className={weight(i) === "wrong" ? "is-bad" : undefined}>
                {told(i, plan).text}
              </li>
            ))}
          </ul>
          {!ro && (
            <button type="button" className="quiet is-danger" onClick={() => dispatch({ type: "update", f: (p) => deleteNodes(p, [node.id]) })}>
              Delete block
            </button>
          )}
        </div>
      )}
    </div>
  );
}

const sentence = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function Head({ tile, title, kind, onClose }: { tile?: ReactNode; title: ReactNode; kind?: string; onClose: () => void }) {
  return (
    <header className="insp-head">
      {/* Where the settings cover the diagram (styles.css), the way out is back to it. */}
      <button type="button" className="icon-btn insp-back" aria-label="Back to the diagram" onClick={onClose}>
        <Icon name="back" />
      </button>
      {tile && <span className="tile">{tile}</span>}
      <div className="insp-name">
        {title}
        {kind && <p className="insp-kind">{kind}</p>}
      </div>
      <button type="button" className="icon-btn insp-close" aria-label="Close the settings" title="Close" onClick={onClose}>
        <Icon name="close" />
      </button>
    </header>
  );
}

/** An Auditor LLM block as it last stood in each mode, while the page is open ("<id> <mode>"). */
const lastInMode = new Map<string, PlanNode>();

/**
 * What the box sends the auditor LLM for a block that asks it: the two messages, as the
 * box builds them from the block's settings (plan/prompt.ts, held to the box's own code by
 * fixtures/prompts.json).
 */
function PromptFold({ plan, node }: { plan: Plan; node: PlanNode }) {
  const v = promptPreview(plan, node);
  if (!v) return null;
  const unsent = node.type === "run_llm" ? unsentInputs(node) : [];
  return (
    <Fold label="What the auditor LLM is sent">
      <p className="f-hint">
        The box builds these two messages from the settings above. <span className="fill">Marked words</span> stand for a
        text it fills in at run time.
      </p>
      {unsent.length > 0 && (
        <p className="f-hint is-bad">
          Not sent: {unsent.join(", ")}. The box sends an input only where the user prompt names it, as{" "}
          <span className="mono">{`{{${unsent[0]}}}`}</span>.
        </p>
      )}
      <p className="f-label">System message</p>
      <pre className="doc">{v.system}</pre>
      <p className="f-label">User message</p>
      <pre className="doc">
        {v.user.split(/⟨([^⟩]*)⟩/).map((part, k) =>
          k % 2 ? (
            <span key={k} className="fill">
              {part}
            </span>
          ) : (
            part
          ),
        )}
      </pre>
      <p className="f-hint">{v.calls}</p>
      <p className="f-hint">
        The box accepts only this answer: <span className="mono">{v.answer}</span>
      </p>
    </Fold>
  );
}

/** What one value a block hands on holds, field by field. */
function Shape({ node }: { node: PlanNode }) {
  const spec = outputSpec(node);
  const type = outputPort(node)?.type;
  const one = { LogRecords: "record", Items: "item", Classifications: "answer", Value: "object" }[type ?? "Value"];
  return (
    <Fold label={`What ${one === "object" ? "the" : "one"} ${one} holds`}>
      {spec.fields.length ? (
        <dl className="shape">
          {spec.fields.map((f) => (
            <Fragment key={f.name}>
              <dt className="mono">{f.name}</dt>
              <dd>{f.type}</dd>
            </Fragment>
          ))}
        </dl>
      ) : (
        <p className="f-hint">No fields declared yet.</p>
      )}
      {node.type === "classifier" && (
        <p className="f-hint">A report can read count and max_score over all items, and count, proportion and any per label.</p>
      )}
    </Fold>
  );
}

// ---- what a block reads -------------------------------------------------------------------

function Reads({ plan, node, op, onOpen }: { plan: Plan; node: PlanNode; op: Op; onOpen: (id: string) => void }) {
  const ro = useReadOnly();
  const rule = INPUT_RULES[node.type];
  const title = (id: string) => plan.nodes.find((n) => n.id === id)?.title || id;
  // Code and free-prompt Auditor LLM blocks may read several blocks, each under the name their
  // code or prompt uses. A Query block reads one.
  const single = isQuery(node);
  const named = rule.kind === "dynamic" && !single;
  const names = rule.kind === "fixed" ? rule.ports : Object.keys(node.inputs);
  if (ro)
    return (
      <>
        <dt>Reads</dt>
        <dd>
          {names.map((name) => {
            const from = node.inputs[name] && splitRef(node.inputs[name])[0];
            const type = inputType(plan, node, name);
            return (
              <span key={name} className="reads">
                {from ? (
                  <button type="button" className="quiet" onClick={() => onOpen(from)}>
                    {title(from)}
                  </button>
                ) : (
                  "Not connected"
                )}
                {names.length > 1 || named ? <span className="qq"> as {node.type === "combine_logs" ? name.toUpperCase() : name}</span> : null}
                {type && names.length < 2 && TYPE_WORDS[type] !== name && <span className="qq">, {TYPE_WORDS[type]}</span>}
              </span>
            );
          })}
          {!names.length && "Not connected"}
        </dd>
      </>
    );
  if (rule.kind === "fixed")
    return (
      <>
        {rule.ports.map((port) => (
          <Fragment key={port}>
            <dt>{rule.ports.length > 1 ? `Reads as ${port.toUpperCase()}` : "Reads"}</dt>
            <dd>
              <PortPicker plan={plan} node={node} port={port} label={rule.ports.length > 1 ? `Reads as ${port.toUpperCase()}` : "Reads"} op={op} />
            </dd>
          </Fragment>
        ))}
      </>
    );
  // Blocks this one could read without a cycle or a type mismatch, named by their titles.
  const candidates = plan.nodes
    .map((s) => ({ s, out: outputPort(s) }))
    .filter(({ s, out }) => out && s.id !== node.id && accepts(node.type, out.type) && !wouldCycle(plan, s.id, node.id));
  return (
    <>
      <dt>Reads</dt>
      <dd>
        {names.map((name) => (
          <div key={name} className={named ? "reads-as" : undefined}>
            <Select
              label="Reads"
              value={node.inputs[name] ?? ""}
              onChange={(e) => {
                const v = e.target.value;
                if (!v) return op({ ok: true, plan: disconnect(plan, node.id, name) });
                op(connect(plan, { source: v.split(".")[0], target: node.id, targetHandle: name }));
              }}
            >
              <option value="">Not connected</option>
              {node.inputs[name] && !candidates.some(({ s, out }) => `${s.id}.${out!.name}` === node.inputs[name]) && (
                <option value={node.inputs[name]}>{title(node.inputs[name].split(".")[0])}</option>
              )}
              {candidates.map(({ s, out }) => (
                <option key={s.id} value={`${s.id}.${out!.name}`}>
                  {title(s.id)}
                </option>
              ))}
            </Select>
            {named && (
              <>
                <span className="unit">as</span>
                <CommitInput
                  className="mono"
                  label={`Name of the input that reads ${title(splitRef(node.inputs[name])[0])}`}
                  value={name}
                  check={nameIssue}
                  onCommit={(v) => op(renameInput(plan, node.id, name, v))}
                />
              </>
            )}
          </div>
        ))}
        {candidates.length > 0 && (!single || names.length === 0) && (
          <Select
            label={names.length ? "Add an input" : "Reads"}
            value=""
            onChange={(e) =>
              e.target.value && op(connect(plan, { source: e.target.value, target: node.id, targetHandle: "__new__" }))
            }
          >
            <option value="">{names.length ? "Add an input" : "Not connected"}</option>
            {candidates.map(({ s }) => (
              <option key={s.id} value={s.id}>
                {title(s.id)}
              </option>
            ))}
          </Select>
        )}
        {!candidates.length && !names.length && "No block here can feed it yet"}
      </dd>
    </>
  );
}

// ---- the plan ----------------------------------------------------------------------------

function PlanPanel({ plan, issues, dispatch, onClose, onOpen }: Omit<Props, "selected">) {
  const ro = useReadOnly();
  const setMeta = (patch: Partial<Plan>) => dispatch({ type: "update", f: (p) => ({ ...p, ...patch }) });
  return (
    <div className="insp">
      <Head title={<h2 className="insp-title">The plan</h2>} onClose={onClose} />
      <div className="insp-body">
        {issues.length > 0 && (
          <Group label="To finish or correct">
            <ul className="todo">
              {issues.map((i, k) => {
                const t = told(i, plan);
                const text = (
                  <span className={weight(i) === "wrong" ? "is-bad" : undefined}>
                    {t.block && <strong>{t.block}</strong>}
                    {t.text}
                  </span>
                );
                return (
                  <li key={k}>
                    {i.nodeId ? (
                      <button type="button" className="todo-row" onClick={() => onOpen(i.nodeId!)}>
                        {text}
                        <Icon name="right" />
                      </button>
                    ) : (
                      <div className="todo-row">{text}</div>
                    )}
                  </li>
                );
              })}
            </ul>
          </Group>
        )}
        <Field label="Title">
          <TextInput value={plan.title} onChange={(title) => setMeta({ title })} />
        </Field>
        <Field label="Description">
          <TextArea value={plan.description ?? ""} onChange={(v) => setMeta({ description: v || undefined })} />
        </Field>
        {/* An agreement's plan keeps the agreement's name as its id: the server refuses another. */}
        {!AGREEMENT && !ro && (
          <Field label="Id">
            <CommitInput className="mono" value={plan.plan_id} check={nameIssue} onCommit={(plan_id) => setMeta({ plan_id })} />
          </Field>
        )}
      </div>
    </div>
  );
}

// ---- Log Source ---------------------------------------------------------------------------

function InputLogsForm({ node, set }: { node: InputLogs; set: SetNode }) {
  const ro = useReadOnly();
  const c = node.config;
  const cfg = (patch: Partial<InputLogs["config"]>) => set({ ...node, config: { ...c, ...patch } });
  const narrowed = narrowing(node);
  return (
    <>
      <Group label="Log source">
        <Select label="Log source" value={c.source} onChange={(e) => cfg({ source: e.target.value })}>
          {!SOURCE_OPTIONS.some((o) => o.id === c.source) && <option value={c.source}>{c.source} (not a log source)</option>}
          {SOURCE_OPTIONS.map((o) => (
            <option key={o.id} value={o.id}>
              {o.label}
            </option>
          ))}
        </Select>
      </Group>
      <SessionPicker
        source={c.source}
        value={c.filter.sessions ?? []}
        onChange={(sessions) => {
          const { sessions: _drop, ...rest } = c.filter;
          cfg({ filter: sessions.length ? { ...rest, sessions } : rest });
        }}
      />
      {narrowed.length > 0 && (
        <p className="f-hint">
          An earlier version of this agreement also narrows by {narrowed.join(", ")}.{" "}
          {!ro && (
            <button
              type="button"
              className="quiet"
              onClick={() =>
                cfg({
                  input_scope: { agents: [] },
                  filter: { kinds: [...RECORD_KINDS], keywords: [], ...(c.filter.sessions ? { sessions: c.filter.sessions } : {}) },
                })
              }
            >
              Stop narrowing
            </button>
          )}
        </p>
      )}
    </>
  );
}

// ---- Query --------------------------------------------------------------------------------

/** One question per session or per record, and how many records a question may hold. */
function Cutting({
  per,
  window,
  onPer,
  onWindow,
}: {
  per: "session" | "record";
  window: number;
  onPer: (v: "session" | "record") => void;
  onWindow: (v: number) => void;
}) {
  return (
    <>
      <Group label="One question for each">
        <Segmented
          label="One question for each"
          value={per}
          options={[
            { value: "session", label: "Session" },
            { value: "record", label: "Record" },
          ]}
          onChange={onPer}
        />
      </Group>
      {per === "session" && (
        <Field label="Records per question" hint="A session with more records is cut into several items.">
          <NumberInput value={window} min={1} onChange={onWindow} />
        </Field>
      )}
      <p className="f-hint">A text too long for the model is asked in pieces and still counts as one item.</p>
    </>
  );
}

/** A Query block: its two settings rewrite the block's code. */
function QueryForm({ node, query, set }: { node: RunPython; query: Query; set: SetNode }) {
  const put = (patch: Partial<Query>) => set({ ...node, config: { ...node.config, code: queryCode({ ...query, ...patch }) } });
  return <Cutting per={query.per} window={query.window} onPer={(per) => put({ per })} onWindow={(window) => put({ window })} />;
}

// ---- Auditor LLM --------------------------------------------------------------------------

function ClassifierForm({
  node,
  set,
  fromItems,
  wrong,
}: {
  node: Classifier;
  set: SetNode;
  /** The input is already Items (a Query block or another Items output): group_by and window are unused. */
  fromItems: boolean;
  wrong: boolean;
}) {
  const ro = useReadOnly();
  const c = node.config;
  const [open, setOpen] = useState<number | null>(null);
  const cfg = (patch: Partial<Classifier["config"]>) => set({ ...node, config: { ...c, ...patch } });
  return (
    <>
      <Group label="Labels">
        <ul className={`lines${wrong ? " is-invalid" : ""}`}>
          {c.labels.map((l, k) => {
            const put = (patch: Partial<typeof l>) => cfg({ labels: c.labels.map((x, j) => (j === k ? { ...x, ...patch } : x)) });
            return (
              <Line
                key={k}
                name={l.name}
                note={l.flag ? "looked for" : undefined}
                text={l.description || "No description yet"}
                open={open === k}
                onToggle={() => setOpen(open === k ? null : k)}
              >
                <Field label="Name">
                  <CommitInput className="mono" value={l.name} check={nameIssue} onCommit={(name) => put({ name })} />
                </Field>
                <Field label="Description" hint="Part of the prompt, like the name.">
                  <TextArea rows={2} value={l.description} onChange={(description) => put({ description })} />
                </Field>
                <div className="line-foot">
                  <Check checked={l.flag} onChange={(flag) => put({ flag })}>
                    The audit looks for this label
                  </Check>
                  <Remove
                    name={l.name}
                    onClick={() => {
                      setOpen(null);
                      cfg({ labels: c.labels.filter((_, j) => j !== k) });
                    }}
                  />
                </div>
              </Line>
            );
          })}
        </ul>
        <Add
          onClick={() => {
            const names = new Set(c.labels.map((l) => l.name));
            let k = c.labels.length + 1;
            while (names.has(`label_${k}`)) k++;
            setOpen(c.labels.length);
            cfg({ labels: [...c.labels, { name: `label_${k}`, description: "", flag: false }] });
          }}
        >
          Add label
        </Add>
        {!ro && (
          <span className="f-hint">
            The examples are named after the labels looked for, and when a long text is asked in pieces such an answer wins. A
            Report reads labels by name, not by this mark.
          </span>
        )}
      </Group>
      <Threshold
        value={c.threshold}
        onChange={(threshold) => cfg({ threshold })}
        label="Abstain when the score is below"
        none="None: every answer keeps its label"
        hint={c.threshold !== undefined ? "Below it the item is labelled abstain." : undefined}
      />
      {!fromItems && (
        <Cutting per={c.group_by} window={c.window} onPer={(group_by) => cfg({ group_by })} onWindow={(window) => cfg({ window })} />
      )}
    </>
  );
}

function ClassifierDetails({ node, set }: { node: Classifier; set: SetNode }) {
  const ro = useReadOnly();
  const c = node.config;
  const cfg = (patch: Partial<Classifier["config"]>) => set({ ...node, config: { ...c, ...patch } });
  return (
    <>
      <Field label="Examples that should get a label looked for" hint={`${ro ? "" : "One per line. "}The box adds them to the prompt, after the labels.`}>
        <LinesInput value={c.positive_examples} onChange={(positive_examples) => cfg({ positive_examples })} />
      </Field>
      <Field label="Examples that should not" hint={ro ? undefined : "One per line."}>
        <LinesInput value={c.negative_examples} onChange={(negative_examples) => cfg({ negative_examples })} />
      </Field>
      <ModelField id={c.model.id} model={c.model} onChange={(id) => cfg({ model: { ...c.model, id } })} />
    </>
  );
}

function PromptsForm({ node, set }: { node: RunLlm; set: SetNode }) {
  const ro = useReadOnly();
  const c = node.config;
  const cfg = (patch: Partial<RunLlm["config"]>) => set({ ...node, config: { ...c, ...patch } });
  const names = Object.keys(node.inputs);
  return (
    <>
      <Field label="User prompt" hint="The box sends an input only where this prompt names it.">
        <TextArea mono rows={5} value={c.user_prompt} onChange={(user_prompt) => cfg({ user_prompt })} />
      </Field>
      {!ro && names.length > 0 && (
        <p className="inserts">
          {names.map((k) => (
            <button key={k} type="button" className="quiet" onClick={() => cfg({ user_prompt: `${c.user_prompt}{{${k}}}` })}>
              Insert <span className="mono">{`{{${k}}}`}</span>
            </button>
          ))}
        </p>
      )}
      <Field label="System prompt" hint="The box puts this inside its own system prompt.">
        <TextArea rows={2} value={c.system_prompt} onChange={(system_prompt) => cfg({ system_prompt })} />
      </Field>
    </>
  );
}

// ---- Code, and what a free prompt answers ---------------------------------------------------

const OUTPUT_WORDS: Record<PortType, string> = {
  LogRecords: "Records",
  Items: "Items, one answer for each",
  Classifications: "Answers",
  Value: "One object",
};

function OutputEditor({ plan, node, op, set }: { plan: Plan; node: RunPython | RunLlm; op: Op; set: SetNode }) {
  const out = node.config.output;
  const put = (o: Output) => set({ ...node, config: { ...node.config, output: o } } as PlanNode);
  const fields = Object.entries(out.fields);
  const free = node.type === "run_llm";
  const types = free ? PORT_TYPES.filter((t) => t === "Items" || t === "Value" || t === out.type) : PORT_TYPES;
  return (
    <>
      <Group
        label={free ? "One call for each item, or one in all" : "Returns"}
        hint={
          !free
            ? undefined
            : out.type === "Items"
              ? "The answer's text takes the place of the item's text."
              : out.type === "Value"
                ? "One call over all the inputs, answering with the fields below."
                : "The box refuses this: a free prompt returns items or one object."
        }
      >
        <Select label="Returns" value={out.type} onChange={(e) => put({ ...out, type: e.target.value as Output["type"] })}>
          {types.map((t) => (
            <option key={t} value={t}>
              {free ? OUTPUT_WORDS[t] : OUTPUT_WORDS[t].split(",")[0]}
            </option>
          ))}
        </Select>
      </Group>
      {out.type === "Value" && (
        <Group label="Fields of the object">
          {fields.map(([name, t]) => (
            <div key={name} className="field-row">
              <CommitInput
                className="mono"
                label={`Name of the field ${name}`}
                value={name}
                check={(v) => nameIssue(v) ?? (v in out.fields ? "Another field has this name." : null)}
                onCommit={(v) => put({ ...out, fields: Object.fromEntries(fields.map(([k, x]) => [k === name ? v : k, x])) })}
              />
              <Select label={`Type of ${name}`} value={t} onChange={(e) => put({ ...out, fields: { ...out.fields, [name]: e.target.value as FieldType } })}>
                {FIELD_TYPES.map((f) => (
                  <option key={f}>{f}</option>
                ))}
              </Select>
              <Remove name={name} onClick={() => put({ ...out, fields: Object.fromEntries(fields.filter(([k]) => k !== name)) })} />
            </div>
          ))}
          <Add
            onClick={() => {
              let k = fields.length + 1;
              while (`field_${k}` in out.fields) k++;
              put({ ...out, fields: { ...out.fields, [`field_${k}`]: "number" } });
            }}
          >
            Add field
          </Add>
        </Group>
      )}
      <Field label="Name of the output" hint="What the next block's connection calls it.">
        <CommitInput className="mono" value={out.name} check={nameIssue} onCommit={(v) => op(renameOutput(plan, node.id, v))} />
      </Field>
    </>
  );
}

function RunPythonForm({ plan, node, set, op }: { plan: Plan; node: RunPython; set: SetNode; op: Op }) {
  const args = describeNode(plan, node).inputs;
  return (
    <>
      <div className="f">
        <span className="f-label">Python</span>
        <PythonEditor value={node.config.code} onChange={(code) => set({ ...node, config: { ...node.config, code } })} />
        <span className="f-hint">
          The box runs this text as it stands. It may import only re, math, collections, itertools, statistics and json.
        </span>
      </div>
      <Group label={args.length ? "It is called with" : "It is called with nothing yet"}>
        {args.length > 0 && (
          <dl className="shape">
            {args.map((a) => (
              <Fragment key={a.name}>
                <dt className="mono">{a.name}</dt>
                <dd>
                  {a.type ? sentence(TYPE_WORDS[a.type]) : "Not connected"}
                  {a.shape && <span className="mono qq">{a.shape}</span>}
                </dd>
              </Fragment>
            ))}
          </dl>
        )}
      </Group>
      <OutputEditor plan={plan} node={node} op={op} set={set} />
    </>
  );
}

// ---- the reports: a receipt of what leaves the box -------------------------------------------

/**
 * One line of a receipt: the name in mono, what it is in words, a value at the right. With
 * children it opens in place to be edited; a read-only line does not open.
 */
function Line({
  name,
  note,
  text,
  value,
  problem,
  open = false,
  onToggle,
  children,
}: {
  name: string;
  note?: string;
  text: string;
  value?: ReactNode;
  problem?: boolean;
  open?: boolean;
  onToggle?: () => void;
  children?: ReactNode;
}) {
  const ro = useReadOnly();
  const form = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (open) form.current?.scrollIntoView({ block: "nearest" });
  }, [open]);
  const face = (
    <>
      <span className="line-top">
        <span className="mono">{name}</span>
        {note && <span className="line-note">{note}</span>}
        {value !== undefined && <span className="line-value mono">{value}</span>}
      </span>
      {/* Open, the fields under it say the same. */}
      {(!open || problem) && <span className={`line-text${problem ? " is-bad" : ""}`}>{text}</span>}
    </>
  );
  if (ro || !children) return <li className="line">{face}</li>;
  return (
    <li className={`line line--edit${open ? " is-open" : ""}`}>
      <button type="button" className="line-btn" aria-expanded={open} onClick={onToggle}>
        {face}
        <Icon name="right" className="line-chev" />
      </button>
      {open && (
        <div className="line-form" ref={form}>
          {children}
        </div>
      )}
    </li>
  );
}

/** A value as the receipt shows it: a list or an object is read in the example under it. */
const example = (f: ReleasedField) =>
  f.problem ? undefined : f.example !== null && typeof f.example === "object" ? <span className="qq">below</span> : JSON.stringify(f.example);

/** The end of a receipt: what a reader needs to read it right, and the whole result as JSON. */
function ReceiptEnd({ plan }: { plan: Plan }) {
  const r = released(plan);
  if (!r?.fields.length) return null;
  return (
    <div className="receipt-end">
      {r.notes.map((n) => (
        <p key={n} className="f-hint">
          {n}
        </p>
      ))}
      <Fold label="The result in the signed report, with example values">
        <pre className="doc">{JSON.stringify(r.example, null, 2)}</pre>
      </Fold>
    </div>
  );
}

function Receipt({ children }: { children: ReactNode }) {
  return (
    <div className="receipt" role="group" aria-label="What leaves the box">
      <p className="receipt-head">
        <span className="f-label">What leaves the box</span>
        <span>Example</span>
      </p>
      {children}
    </div>
  );
}

/** What the report's single input exposes, as paths a field can read. */
function reportPaths(plan: Plan, node: FinalReport): { path: string; type: FieldType }[] {
  const src = reportSource(plan, node);
  const out = src && outputPort(src);
  if (!src || !out) return [];
  if ((src.type === "run_python" || src.type === "run_llm") && out.type === "Value")
    return Object.entries(src.config.output.fields).map(([path, type]) => ({ path, type }));
  if (out.type !== "Classifications") return [];
  const labels = classifierLabels(src) ?? [];
  return CLASSIFICATION_PATHS.flatMap((p) =>
    p.path.includes("<label>")
      ? labels.map((l) => ({ path: p.path.replace("<label>", l), type: p.type as FieldType }))
      : [{ path: p.path, type: p.type as FieldType }],
  );
}

function ReportForm({ plan, node, set }: { plan: Plan; node: FinalReport; set: SetNode }) {
  const ro = useReadOnly();
  const c = node.config;
  const [open, setOpen] = useState<number | null>(null);
  const cfg = (patch: Partial<FinalReport["config"]>) => set({ ...node, config: { ...c, ...patch } });
  const paths = reportPaths(plan, node);
  const src = reportSource(plan, node);
  const typeOf = (p: string) => paths.find((x) => x.path === p)?.type;
  const lines = released(plan)?.fields ?? [];
  const text = c.fields.some((f) => f.type === "string") || c.privacy.allow_free_text;
  return (
    <>
      <Receipt>
        <ul className="lines">
          {c.fields.map((f, k) => {
            const line = lines[k] as ReleasedField | undefined;
            const put = (patch: Partial<typeof f>) => cfg({ fields: c.fields.map((x, j) => (j === k ? { ...x, ...patch } : x)) });
            return (
              <Line
                key={k}
                name={f.name}
                note={f.type}
                text={line ? sentence(line.problem ?? line.meaning) : fieldPath(f)}
                problem={Boolean(line?.problem)}
                value={line && example(line)}
                open={open === k}
                onToggle={() => setOpen(open === k ? null : k)}
              >
                <Group label="What it says">
                  <Select
                    label="What it says"
                    value={fieldPath(f)}
                    onChange={(e) => {
                      const path = e.target.value;
                      put({ from: path === f.name ? undefined : path, type: typeOf(path) ?? f.type });
                    }}
                  >
                    {!paths.some((p) => p.path === fieldPath(f)) && <option value={fieldPath(f)}>{fieldPath(f)} (not in what it reads)</option>}
                    {paths.map((p) => (
                      <option key={p.path} value={p.path}>
                        {sentence(pathMeaning(src, p.path))}
                      </option>
                    ))}
                  </Select>
                </Group>
                <div className="pair pair--act">
                  <Field label="Name">
                    <CommitInput
                      className="mono"
                      value={f.name}
                      check={(v) => nameIssue(v) ?? (c.fields.some((x) => x.name === v) ? "Another field has this name." : null)}
                      onCommit={(name) => put({ name })}
                    />
                  </Field>
                  <Group label="Type">
                    <Select label="Type" value={f.type} onChange={(e) => put({ type: e.target.value as FieldType })}>
                      {FIELD_TYPES.map((t) => (
                        <option key={t}>{t}</option>
                      ))}
                    </Select>
                  </Group>
                  <Remove
                    name={f.name}
                    onClick={() => {
                      setOpen(null);
                      cfg({ fields: c.fields.filter((_, j) => j !== k) });
                    }}
                  />
                </div>
              </Line>
            );
          })}
          {!c.fields.length && (
            <li className="line line--none">
              {paths.length || ro ? "Nothing yet: the report has no fields." : "Nothing yet: connect the block whose result it releases."}
            </li>
          )}
        </ul>
        <Add
          disabled={!paths.length}
          onClick={() => {
            const used = new Set(c.fields.map(fieldPath));
            const p = paths.find((x) => !used.has(x.path)) ?? paths[0];
            const base = p.path.replace(/\./g, "_");
            const names = new Set(c.fields.map((f) => f.name));
            let name = base;
            for (let k = 2; names.has(name); k++) name = `${base}_${k}`;
            cfg({ fields: [...c.fields, { name, type: p.type, ...(name === p.path ? {} : { from: p.path }) }] });
          }}
        >
          Add field
        </Add>
        <ReceiptEnd plan={plan} />
      </Receipt>
      <Field
        label="Hide counts below"
        hint="A whole number above 0 and below this is released as 0: with 5, a label seen on 3 items shows 0. Yes/no values, shares and scores are released as they are. With 1 nothing is changed."
      >
        <NumberInput value={c.privacy.min_count} min={1} onChange={(min_count) => cfg({ privacy: { ...c.privacy, min_count } })} />
      </Field>
      {text && <FreeText node={node} set={set} />}
    </>
  );
}

/** Whether a text can leave: in sight when one does or may, under Details otherwise. */
function FreeText({ node, set }: { node: FinalReport; set: SetNode }) {
  const p = node.config.privacy;
  return (
    <Group
      label="Text fields"
      hint="A text field can carry what the auditor LLM wrote or, from a Code block, text from the logs: up to 1024 characters each."
    >
      <Check
        checked={p.allow_free_text}
        on="Allowed"
        off="Not allowed"
        onChange={(allow_free_text) => set({ ...node, config: { ...node.config, privacy: { ...p, allow_free_text } } })}
      >
        Allow text fields
      </Check>
    </Group>
  );
}

function ReportDetails({ node, set }: { node: FinalReport; set: SetNode }) {
  const c = node.config;
  const p = c.privacy;
  const text = c.fields.some((f) => f.type === "string") || p.allow_free_text;
  return (
    <>
      {!text && <FreeText node={node} set={set} />}
      <Field label="Largest result, in bytes" hint="A result larger than this fails the run and nothing is released. Up to 4096.">
        <NumberInput
          value={p.max_result_bytes}
          min={1}
          max={4096}
          onChange={(max_result_bytes) => set({ ...node, config: { ...c, privacy: { ...p, max_result_bytes } } })}
        />
      </Field>
    </>
  );
}

const RECORD_FIELD_LABEL: Record<RecordField, string> = {
  id: "Record id",
  session_id: "Session id",
  agent_id: "Agent id",
  kind: "Kind",
  ts: "Time",
  content: "Text",
};

/** The Records report: each fact is a line to tick, then whether the records leave too. */
function RecordsReportForm({ plan, node, set }: { plan: Plan; node: RecordsReport; set: SetNode }) {
  const ro = useReadOnly();
  const c = node.config;
  const cfg = (patch: Partial<RecordsReport["config"]>) => set({ ...node, config: { ...c, ...patch } });
  const toggleFact = (f: MetadataField, on: boolean) => {
    const next = new Set(c.metadata);
    if (on) next.add(f);
    else next.delete(f);
    // Agent ids go with the agent count, which shows when the list is cut.
    if (on && f === "agent_ids") next.add("agent_count");
    if (!on && f === "agent_count") next.delete("agent_ids");
    cfg({ metadata: METADATA_FIELDS.filter((x) => next.has(x)) });
  };
  const included = c.records;
  const putIncluded = (patch: Partial<NonNullable<RecordsReport["config"]["records"]>>) =>
    included && cfg({ records: { ...included, ...patch } });
  const toggleField = (f: RecordField, on: boolean) => {
    if (!included) return;
    const fields = RECORD_FIELDS.filter((x) => (x === f ? on : included.fields.includes(x)));
    if (fields.length) putIncluded({ fields });
  };
  const lines = released(plan)?.fields ?? [];
  return (
    <>
      <Receipt>
        <ul className="lines">
          {ro
            ? lines.map((f) => <Line key={f.name} name={f.name} note={f.type.startsWith("list of {") ? "list" : f.type} text={sentence(f.meaning)} value={example(f)} />)
            : METADATA_FIELDS.map((f) => {
                const m = METADATA[f];
                return (
                  <li key={f} className="line">
                    <label className={`line-pick${c.metadata.includes(f) ? "" : " is-out"}`}>
                      <input type="checkbox" checked={c.metadata.includes(f)} onChange={(e) => toggleFact(f, e.target.checked)} />
                      <span>
                        <span className="line-top">
                          <span className="mono">{f}</span>
                          <span className="line-note">{m.type}</span>
                          <span className="line-value mono">{example({ name: f, ...m })}</span>
                        </span>
                        <span className="line-text">{sentence(m.meaning)}</span>
                      </span>
                    </label>
                  </li>
                );
              })}
          {ro && !lines.length && <li className="line line--none">Nothing yet: the report has no fields.</li>}
        </ul>
        {(!ro || c.metadata.includes("agent_ids")) && <p className="f-hint">Agent ids name the people who sent the records.</p>}
        <ReceiptEnd plan={plan} />
      </Receipt>
      <Group
        label="The records themselves"
        hint={included ? `Up to ${included.max_records} records leave the box with the report. It says how many of how many.` : undefined}
      >
        <Check
          checked={c.include_records}
          on="Included"
          off="Not included"
          onChange={(on) =>
            on
              ? cfg({ include_records: true, records: { ...DEFAULT_INCLUDED, fields: [...DEFAULT_INCLUDED.fields] } })
              : cfg({ include_records: false, records: undefined })
          }
        >
          Include the records
        </Check>
      </Group>
      {included && (
        <>
          <Group label="What each record shows">
            {ro ? (
              <Value>{included.fields.map((f) => RECORD_FIELD_LABEL[f]).join(", ")}</Value>
            ) : (
              <div className="checks">
                {RECORD_FIELDS.map((f) => (
                  <Check key={f} checked={included.fields.includes(f)} onChange={(on) => toggleField(f, on)}>
                    {RECORD_FIELD_LABEL[f]}
                  </Check>
                ))}
              </div>
            )}
          </Group>
          <Field label="Most records" hint={`Up to ${MAX_INCLUDED}.`}>
            <NumberInput value={included.max_records} min={1} max={MAX_INCLUDED} onChange={(max_records) => putIncluded({ max_records })} />
          </Field>
          {included.fields.includes("content") && (
            <Field
              label="Characters of text per record"
              hint={`Up to ${MAX_CONTENT_CHARS.toLocaleString("en-GB")}. Longer text is cut; the record gives its full length.`}
            >
              <NumberInput
                value={included.max_content_chars}
                min={1}
                max={MAX_CONTENT_CHARS}
                onChange={(max_content_chars) => putIncluded({ max_content_chars })}
              />
            </Field>
          )}
        </>
      )}
      <Field
        label="Hide counts below"
        hint="A record, session, agent or per-kind count above 0 and below this is released as 0. The text size and, with the records included, their total are released as they are."
      >
        <NumberInput value={c.min_count} min={1} onChange={(min_count) => cfg({ min_count })} />
      </Field>
    </>
  );
}

function RecordsReportDetails({ node, set }: { node: RecordsReport; set: SetNode }) {
  const c = node.config;
  return (
    <Field label="Largest result, in bytes" hint={`Up to ${MAX_RESULT_BYTES}. Records stop before the report would pass it.`}>
      <NumberInput
        value={c.max_result_bytes}
        min={1}
        max={MAX_RESULT_BYTES}
        onChange={(max_result_bytes) => set({ ...node, config: { ...c, max_result_bytes } })}
      />
    </Field>
  );
}
