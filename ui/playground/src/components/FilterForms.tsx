/**
 * The settings of the Filter and AND / OR blocks. A Filter is in Rules mode (rows of field,
 * operator and value, all or any of them, kept or dropped) or LLM mode (one yes/no question).
 * Rules mode counts what it keeps from the sample logs; real records are filtered in the box.
 */
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { AGREEMENT } from "../agreement";
import { count } from "../plan/describe";
import { FIELD_LABELS, newRule, OP_LABELS, ruleIssue, ruleText, ruleUnfinished, sampleCount, withOp } from "../plan/filter";
import { sourceRecords } from "../plan/mockLogs";
import { connect, DEFAULT_MODEL, disconnect } from "../plan/ops";
import { accepts, outputPort } from "../plan/ports";
import {
  type CombineLogs,
  FIELD_OPS,
  type FilterLlm,
  type FilterLogs,
  type FilterRules,
  type Plan,
  type PlanNode,
  RECORD_KINDS,
  RULE_FIELDS,
  type Rule,
  type RuleField,
} from "../plan/types";
import { wouldCycle } from "../plan/validate";
import { Add, Check, Field, Group, LinesInput, ModelField, NumberInput, Remove, Segmented, Select, TextArea, useReadOnly, Value } from "./fields";
import { Icon } from "./icons";

export type Op = (r: { ok: true; plan: Plan } | { ok: false; message: string }, select?: string) => void;
export type SetNode = (n: PlanNode) => void;

/** A session of a log source, by metadata only (the agreement UI's /logs/sessions.json). */
interface SessionRow {
  id: string;
  title: string;
  who: string;
}

const loaded = new Map<string, Promise<SessionRow[]>>();

/** The sessions of a log source: from the agreement UI, or from the sample logs standalone. */
function loadSessions(source: string): Promise<SessionRow[]> {
  if (!AGREEMENT) {
    const seen = new Map<string, SessionRow>();
    for (const r of sourceRecords(source))
      if (!seen.has(r.session_id)) seen.set(r.session_id, { id: r.session_id, title: r.session_id, who: r.agent_id });
    return Promise.resolve([...seen.values()]);
  }
  if (!loaded.has(source))
    loaded.set(
      source,
      fetch(`/logs/sessions.json?logs=${encodeURIComponent(source)}`, { credentials: "same-origin" })
        .then((r) => (r.ok ? r.json() : null))
        .then((body) => (body && body.source === source ? (body.sessions as SessionRow[]) : []))
        .catch(() => [])
        .then((rows) => {
          ready.set(source, rows);
          return rows;
        }),
    );
  return loaded.get(source)!;
}

/** The lists already fetched, so a pane that opens again shows its list at once. */
const ready = new Map<string, SessionRow[]>();

function useSessions(source: string | undefined): SessionRow[] | null {
  const [rows, setRows] = useState<SessionRow[] | null>(() => (source && ready.get(source)) || null);
  useEffect(() => {
    let live = true;
    setRows((source && ready.get(source)) || null);
    if (source) loadSessions(source).then((r) => live && setRows(r));
    return () => {
      live = false;
    };
  }, [source]);
  return rows;
}

const RULES_DEFAULT: FilterRules = { mode: "rules", match: "all", exclude: false, rules: [] };
const LLM_DEFAULT: FilterLlm = {
  mode: "llm",
  llm: {
    model: { ...DEFAULT_MODEL },
    question: "",
    judge: "record",
    yes_examples: [],
    no_examples: [],
    threshold: 0.7,
    unsure: "drop",
  },
};

/** Render with `key={node.id}`: the other mode's settings are kept while this pane is open. */
export function FilterForm({ plan, node, set }: { plan: Plan; node: FilterLogs; set: SetNode }) {
  const c = node.config;
  const ro = useReadOnly();
  const stash = useRef<Partial<Record<"rules" | "llm", FilterRules | FilterLlm>>>({});
  const mode = (m: "rules" | "llm") => {
    if (m === c.mode) return;
    stash.current[c.mode] = c;
    set({ ...node, config: stash.current[m] ?? (m === "rules" ? RULES_DEFAULT : LLM_DEFAULT) });
  };
  return (
    <>
      {!ro && (
        <Segmented
          label="How it chooses records"
          value={c.mode}
          options={[
            { value: "rules", label: "By rules" },
            { value: "llm", label: "By asking the LLM" },
          ]}
          onChange={mode}
        />
      )}
      {c.mode === "rules" ? <RulesForm plan={plan} node={node} config={c} set={set} /> : <LlmForm node={node} config={c} set={set} />}
    </>
  );
}

function RulesForm({ plan, node, config: c, set }: { plan: Plan; node: FilterLogs; config: FilterRules; set: SetNode }) {
  const ro = useReadOnly();
  const put = (patch: Partial<FilterRules>) => set({ ...node, config: { ...c, ...patch } });
  const putRule = (k: number, rule: Rule) => put({ rules: c.rules.map((r, j) => (j === k ? rule : r)) });
  const source = plan.nodes.find((n) => n.type === "input_logs");
  const sessions = useSessions(source?.type === "input_logs" ? source.config.source : undefined);
  const lead = `${c.exclude ? "Drops" : "Keeps"} records where ${c.rules.length < 2 ? "" : c.match === "all" ? "all of these are true" : "any of these is true"}`.trim();
  if (ro)
    return (
      <Group label={lead}>
        {c.rules.length ? (
          <ul className="lines">
            {c.rules.map((r, k) => (
              <li key={k} className="line line--text">
                {ruleText(r)}
                {r.field === "content" && r.case_sensitive && <span className="qq">, case sensitive</span>}
              </li>
            ))}
          </ul>
        ) : (
          <Value>no rules yet</Value>
        )}
      </Group>
    );
  return (
    <>
      <div className="pair">
        <Group label="Records that match">
          <Segmented
            label="Records that match"
            value={c.exclude ? "drop" : "keep"}
            options={[
              { value: "keep", label: "Keep" },
              { value: "drop", label: "Drop" },
            ]}
            onChange={(v) => put({ exclude: v === "drop" })}
          />
        </Group>
        <Group label="Match">
          <Segmented
            label="Match"
            value={c.match}
            options={[
              { value: "all", label: "All rules" },
              { value: "any", label: "Any rule" },
            ]}
            onChange={(match) => put({ match })}
          />
        </Group>
      </div>
      <Group label="Rules">
        {c.rules.length > 0 && (
          <ol className="lines">
            {c.rules.map((rule, k) => (
              <RuleRow
                key={k}
                n={k + 1}
                rule={rule}
                sessions={sessions}
                onChange={(r) => putRule(k, r)}
                onRemove={() => put({ rules: c.rules.filter((_, j) => j !== k) })}
              />
            ))}
          </ol>
        )}
        <Add onClick={() => put({ rules: [...c.rules, newRule("content")] })}>Add rule</Add>
      </Group>
      {!AGREEMENT && <SampleCount plan={plan} node={node} />}
    </>
  );
}

function RuleRow({
  n,
  rule,
  sessions,
  onChange,
  onRemove,
}: {
  n: number;
  rule: Rule;
  sessions: SessionRow[] | null;
  onChange: (r: Rule) => void;
  onRemove: () => void;
}) {
  const why = ruleIssue(rule);
  const shown = why && !ruleUnfinished(why) ? why : null;
  const whyId = useId();
  const ops = FIELD_OPS[rule.field] as readonly string[];
  return (
    <li className="filter-rule">
      <Select label={`Rule ${n} field`} value={rule.field} onChange={(e) => onChange(newRule(e.target.value as RuleField))}>
        {RULE_FIELDS.map((f) => (
          <option key={f} value={f}>
            {FIELD_LABELS[f]}
          </option>
        ))}
      </Select>
      {ops.length > 1 ? (
        <Select label={`Rule ${n} operator`} value={rule.op} onChange={(e) => onChange(withOp(rule, e.target.value))}>
          {ops.map((o) => (
            <option key={o} value={o}>
              {OP_LABELS[o]}
            </option>
          ))}
        </Select>
      ) : (
        <span className="filter-op">{OP_LABELS[rule.op]}</span>
      )}
      <Remove name={`rule ${n}`} onClick={onRemove} />
      <div className="filter-value" aria-describedby={shown ? whyId : undefined}>
        <RuleValue n={n} rule={rule} sessions={sessions} onChange={onChange} invalid={Boolean(shown)} />
        {shown && (
          <p className="f-hint is-bad" id={whyId} role="alert">
            {shown}
          </p>
        )}
      </div>
    </li>
  );
}

function RuleValue({
  n,
  rule,
  sessions,
  onChange,
  invalid,
}: {
  n: number;
  rule: Rule;
  sessions: SessionRow[] | null;
  onChange: (r: Rule) => void;
  invalid: boolean;
}) {
  switch (rule.field) {
    case "content":
      return (
        <>
          <input
            className={[rule.op === "regex" && "mono", invalid && "is-invalid"].filter(Boolean).join(" ") || undefined}
            value={rule.value}
            placeholder={rule.op === "regex" ? "Pattern" : "Text"}
            aria-label={`Rule ${n} ${rule.op === "regex" ? "pattern" : "text"}`}
            aria-invalid={invalid || undefined}
            spellCheck={rule.op !== "regex"}
            onChange={(e) => onChange({ ...rule, value: e.target.value })}
          />
          <Check checked={rule.case_sensitive} onChange={(case_sensitive) => onChange({ ...rule, case_sensitive })}>
            Case sensitive
          </Check>
        </>
      );
    case "kind":
      return (
        <div className="checks" role="group" aria-label={`Rule ${n} record kinds`}>
          {RECORD_KINDS.map((k) => (
            <Check
              key={k}
              checked={rule.value.includes(k)}
              onChange={(on) => onChange({ ...rule, value: on ? [...rule.value, k] : rule.value.filter((x) => x !== k) })}
            >
              <span className="mono">{k}</span>
            </Check>
          ))}
        </div>
      );
    case "agent":
    case "session": {
      const options =
        rule.field === "agent"
          ? [...new Set((sessions ?? []).map((s) => s.who))].map((who) => ({ value: who, label: who }))
          : (sessions ?? []).map((s) => ({ value: s.id, label: s.title.replaceAll(" · ", ", ") }));
      return (
        <ChipPicker
          label={`Rule ${n} ${rule.field}s`}
          noun={rule.field}
          options={options}
          loading={sessions === null}
          value={rule.value}
          onChange={(value) => onChange({ ...rule, value })}
        />
      );
    }
    case "time":
      return Array.isArray(rule.value) ? (
        <>
          <TimeInput label={`Rule ${n} from`} value={rule.value[0] ?? ""} onChange={(v) => onChange({ ...rule, value: [v, (rule.value as string[])[1] ?? ""] })} />
          <TimeInput label={`Rule ${n} to`} value={rule.value[1] ?? ""} onChange={(v) => onChange({ ...rule, value: [(rule.value as string[])[0] ?? "", v] })} />
        </>
      ) : (
        <TimeInput label={`Rule ${n} time`} value={rule.value} onChange={(value) => onChange({ ...rule, value })} />
      );
    case "length":
      return (
        <Unit unit="characters">
          <NumberInput label={`Rule ${n} characters`} value={rule.value} min={0} step={1} onChange={(value) => onChange({ ...rule, value })} />
        </Unit>
      );
  }
}

/** A control with its unit beside it. */
export function Unit({ unit, children }: { unit: string; children: ReactNode }) {
  return (
    <span className="with-unit">
      {children}
      <span className="unit">{unit}</span>
    </span>
  );
}

/** A time in UTC, to the second, through the browser's own date and time box. */
function TimeInput({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <Unit unit="UTC">
      <input
        type="datetime-local"
        step={1}
        aria-label={`${label}, UTC`}
        value={value.replace(/Z$/, "")}
        onChange={(e) => {
          const v = e.target.value;
          onChange(v ? `${v.length === 16 ? `${v}:00` : v}Z` : "");
        }}
      />
    </Unit>
  );
}

/** Chosen values, each with a way out, and a list to add one more. */
function ChipPicker({
  label,
  noun,
  options,
  loading,
  value,
  onChange,
}: {
  label: string;
  noun: string;
  options: { value: string; label: string }[];
  loading: boolean;
  value: string[];
  onChange: (v: string[]) => void;
}) {
  const name = (v: string) => options.find((o) => o.value === v)?.label ?? v;
  const rest = options.filter((o) => !value.includes(o.value));
  return (
    <div className="chips" role="group" aria-label={label}>
      {value.map((v) => {
        const known = loading || options.some((o) => o.value === v);
        return (
          <span key={v} className={`chip-on${known ? "" : " is-bad"}`} title={known ? v : `${v}: not in this log source`}>
            <span className="chip-text">{name(v)}</span>
            <button type="button" aria-label={`Remove ${name(v)}`} onClick={() => onChange(value.filter((x) => x !== v))}>
              <Icon name="close" />
            </button>
          </span>
        );
      })}
      {(loading || rest.length > 0 || !value.length) && (
        <Select
          label={`Add ${noun}`}
          value=""
          onChange={(e) => e.target.value && onChange([...value, e.target.value])}
        >
          <option value="">{loading ? `Loading the ${noun}s` : rest.length ? `Add ${noun === "agent" ? "an" : "a"} ${noun}` : `No ${noun} in this log source`}</option>
          {rest.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </Select>
      )}
    </div>
  );
}

/**
 * What the rules keep of the sample logs. Synthetic, and said so: a plan of a real agreement
 * shows it only under Details, where nobody takes it for the logs the agreement names.
 */
export function SampleCount({ plan, node }: { plan: Plan; node: FilterLogs }) {
  const r = sampleCount(plan, node);
  if ("why" in r && r.why === "the rules are not finished") return null;
  return (
    <p className="f-hint" aria-live="polite">
      {"why" in r
        ? `Decided in the box: ${r.why}.`
        : `On the sample logs, which are synthetic, it keeps ${r.kept} of ${count(r.of, "record")} in ${count(r.sessions, "session")}. Real records are filtered in the box.`}
    </p>
  );
}

function LlmForm({ node, config: c, set }: { node: FilterLogs; config: FilterLlm; set: SetNode }) {
  const put = (patch: Partial<FilterLlm["llm"]>) => set({ ...node, config: { ...c, llm: { ...c.llm, ...patch } } });
  const l = c.llm;
  return (
    <>
      <Field label="Question" hint="Answered yes or no, in the box.">
        <TextArea value={l.question} placeholder="Does this record contain a credential?" onChange={(question) => put({ question })} />
      </Field>
      <Group label="Asked about each">
        <Segmented
          label="Asked about each"
          value={l.judge}
          options={[
            { value: "record", label: "Record" },
            { value: "session", label: "Session" },
          ]}
          onChange={(judge) => put({ judge })}
        />
      </Group>
    </>
  );
}

/** The settings of an LLM Filter that most plans leave as they are: they stand under Details. */
export function FilterDetails({ plan, node, set }: { plan: Plan; node: FilterLogs; set: SetNode }) {
  const c = node.config;
  const ro = useReadOnly();
  if (c.mode === "rules") return AGREEMENT && !ro ? <SampleCount plan={plan} node={node} /> : null;
  const put = (patch: Partial<FilterLlm["llm"]>) => set({ ...node, config: { ...c, llm: { ...c.llm, ...patch } } });
  const l = c.llm;
  return (
    <>
      <Threshold value={l.threshold} onChange={(threshold) => put({ threshold })} label="Unsure when the score is below" none="The answer is taken at any score" />
      {l.threshold !== undefined && (
        <Group label="When it is unsure">
          <Segmented
            label="When it is unsure"
            value={l.unsure}
            options={[
              { value: "drop", label: "Drop" },
              { value: "keep", label: "Keep" },
            ]}
            onChange={(unsure) => put({ unsure })}
          />
        </Group>
      )}
      <Field label="Examples of a yes" hint={ro ? undefined : "One per line."}>
        <LinesInput value={l.yes_examples} onChange={(yes_examples) => put({ yes_examples })} />
      </Field>
      <Field label="Examples of a no" hint={ro ? undefined : "One per line."}>
        <LinesInput value={l.no_examples} onChange={(no_examples) => put({ no_examples })} />
      </Field>
      <ModelField id={l.model.id} model={l.model} onChange={(id) => put({ model: { ...l.model, id } })} />
    </>
  );
}

/** A score from 0 to 1 below which an answer does not count, or none. */
export function Threshold({
  value,
  onChange,
  label,
  none,
  hint,
}: {
  value: number | undefined;
  onChange: (v: number | undefined) => void;
  label: string;
  /** What a reader sees when there is no threshold. */
  none: string;
  hint?: string;
}) {
  if (useReadOnly())
    return (
      <Group label="Confidence threshold" hint={value !== undefined ? hint : undefined}>
        <Value>{value !== undefined ? `${label} ${value}` : none}</Value>
      </Group>
    );
  return (
    <Group label="Confidence threshold" hint={hint}>
      <span className="with-check">
        <Check checked={value !== undefined} onChange={(on) => onChange(on ? 0.7 : undefined)}>
          {label}
        </Check>
        {value !== undefined && <NumberInput label={label} value={value} min={0} max={1} step={0.05} onChange={onChange} />}
      </span>
    </Group>
  );
}

const DEFAULT_TITLE = /^(AND|OR)( \d+)?$/;

export function CombineForm({ node, set }: { node: CombineLogs; set: SetNode }) {
  const toggle = (v: "and" | "or") => {
    const title = node.title && DEFAULT_TITLE.test(node.title) ? node.title.replace(/^(AND|OR)/, v.toUpperCase()) : node.title;
    set({ ...node, title, config: { op: v } });
  };
  if (useReadOnly()) return null; // the block's kind says which
  return (
    <Segmented
      label="Combine"
      value={node.config.op}
      options={[
        { value: "and", label: "AND, in both" },
        { value: "or", label: "OR, in either" },
      ]}
      onChange={toggle}
    />
  );
}

/**
 * Which block one fixed input reads, chosen from a list: the keyboard's way to wire it.
 * Only blocks whose output it accepts and that would not close a cycle are offered.
 */
export function PortPicker({ plan, node, port, label, op }: { plan: Plan; node: PlanNode; port: string; label: string; op: Op }) {
  const candidates = plan.nodes.filter((s) => {
    const out = outputPort(s);
    return out && s.id !== node.id && accepts(node.type, out.type) && !wouldCycle(plan, s.id, node.id);
  });
  const title = (id: string) => plan.nodes.find((n) => n.id === id)?.title || id;
  const current = node.inputs[port] ?? "";
  return (
    <Select
      label={label}
      value={current}
      onChange={(e) => {
        const v = e.target.value;
        if (!v) return op({ ok: true, plan: disconnect(plan, node.id, port) });
        op(connect(plan, { source: v.split(".")[0], target: node.id, targetHandle: port }));
      }}
    >
      <option value="">Not connected</option>
      {current && !candidates.some((s) => `${s.id}.${outputPort(s)!.name}` === current) && (
        <option value={current}>{title(current.split(".")[0])}</option>
      )}
      {candidates.map((s) => (
        <option key={s.id} value={`${s.id}.${outputPort(s)!.name}`}>
          {title(s.id)}
        </option>
      ))}
    </Select>
  );
}
