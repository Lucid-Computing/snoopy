/**
 * What the builder says about a plan in its own words: the line on a block, the state of the
 * whole plan, and the checks' messages with block titles in place of ids. The checks
 * themselves keep their text (lint.ts, ops.ts, filter.ts): only what is shown changes here.
 */
import type { SessionRow } from "../sessions";
import { OP_LABELS } from "./filter";
import { parseQuery, type Query } from "./query";
import type { FilterLogs, Issue, Plan, PlanNode, PortType, Rule } from "./types";

export const count = (n: number, word: string, many = `${word}s`) => `${n.toLocaleString("en-GB")} ${n === 1 ? word : many}`;

// ---- a block ------------------------------------------------------------------------------

const KIND_WORDS: Record<string, string> = {
  request: "requests",
  response: "responses",
  tool_call: "tool calls",
  tool_result: "tool results",
};

const list = (words: string[]) =>
  words.length < 2 ? (words[0] ?? "") : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;

/** One rule as the object of "keeps" or "drops": `tool calls`, `text with "token"`. */
function ruleObject(rule: Rule): string {
  switch (rule.field) {
    case "content":
      return rule.op === "contains"
        ? `text with "${rule.value}"`
        : rule.op === "regex"
          ? `text matching /${rule.value}/`
          : `text that ${rule.op === "equals" ? "is" : OP_LABELS[rule.op]} "${rule.value}"`;
    case "kind":
      return list(rule.value.map((k) => KIND_WORDS[k] ?? k));
    case "agent":
    case "session": {
      const n = count(rule.value.length, rule.field);
      return rule.op === "not_in" ? `all but ${n}` : n;
    }
    case "time":
      return `records ${rule.op === "between" ? "in a time window" : `${rule.op} a time`}`;
    case "length":
      return `records of ${OP_LABELS[rule.op]} ${count(rule.value, "character")}`;
  }
}

function filterDetail(n: FilterLogs): string {
  const c = n.config;
  if (c.mode === "llm") return c.llm.question.trim() ? `asks: ${c.llm.question.trim()}` : "no question yet";
  if (!c.rules.length) return "no rules yet";
  const more = c.rules.length > 1 ? `, ${c.rules.length - 1} more ${c.rules.length === 2 ? "rule" : "rules"}` : "";
  return `${c.exclude ? "drops" : "keeps"} ${ruleObject(c.rules[0])}${more}`;
}

const queryDetail = (q: Query) => (q.per === "record" ? "one record per question" : `${count(q.window, "record")} per question`);

/** The setting worth seeing without opening the block, in a few words. It follows the block's kind on the card. */
export function detail(n: PlanNode): string {
  switch (n.type) {
    case "input_logs": {
      const sessions = n.config.filter.sessions?.length;
      return sessions ? count(sessions, "session") : "no session named";
    }
    case "filter_logs":
      return filterDetail(n);
    case "combine_logs":
      return n.config.op === "and" ? "records in both A and B" : "records in A or B";
    case "classifier":
      return n.config.threshold !== undefined ? `abstains below ${n.config.threshold}` : count(n.config.labels.length, "label");
    case "run_python": {
      const q = parseQuery(n);
      return q ? queryDetail(q) : `${count(n.config.code.trimEnd().split("\n").length, "line")} of Python`;
    }
    case "run_llm":
      return n.config.output.type === "Items" ? "free prompt, per item" : "free prompt, one call";
    case "final_report":
      return n.config.fields.length ? count(n.config.fields.length, "field") : "no fields yet";
    case "records_report": {
      const c = n.config;
      const facts = count(c.metadata.length, "field");
      return c.records ? `up to ${count(c.records.max_records, "record")}, ${facts}` : facts;  // the records first: the end may be cut
    }
  }
}

/** What a block hands on, as a person says it. */
export const TYPE_WORDS: Record<PortType, string> = {
  LogRecords: "records",
  Items: "items",
  Classifications: "answers",
  Value: "one object",
};

// ---- the checks ---------------------------------------------------------------------------

const escaped = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const first = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export interface Told {
  /** The title of the block the message is about, when it is about one. */
  block: string | null;
  /** The message without the block's id, as a sentence. */
  text: string;
}

/**
 * A check's message for a person. Messages start with the block's id ("report: ...",
 * "report.result: ..."), which nobody chose and the diagram does not show.
 */
export function told(issue: Issue, plan: Plan): Told {
  const node = issue.nodeId ? plan.nodes.find((n) => n.id === issue.nodeId) : undefined;
  let text = issue.message;
  let block: string | null = null;
  if (node) {
    block = node.title || node.id;
    const m = new RegExp(`^${escaped(node.id)}(?:\\.([a-z0-9_]+))?:\\s*`).exec(text);
    // "report.flagged: ..." is about one field of the report, "report.result: ..." about its one input.
    const field = m?.[1] && !(m[1] in node.inputs) ? `${m[1]}: ` : "";
    if (m) text = field + text.slice(m[0].length);
    if (field) return { block, text: words(text) };
  }
  return { block, text: first(words(text)) };
}

/** The checks' own words for the parts of a plan, as the builder names them. */
const words = (s: string) =>
  s
    .replace(/\bLog Source node\b/g, "Log Source")
    .replace(/\bthis node\b/g, "this block")
    .replace(/\bproducing a Value\b/g, "producing one object")
    .replace(/\bset privacy\.allow_free_text to\b/, "tick Allow text fields to")
    .replace(/\bLogRecords or Items input\b/, "input of records or items")
    .replace(/\bone LogRecords input\b/, "one input of records")
    .replace(/^Output Value\b|\boutput Value\b/g, "the object")
    .replace(/\breceives (\w+), but this block accepts (\w+(?: or \w+)*)/, (_, got: string, wants: string) => `receives ${plain(got)}, but this block reads ${wants.split(" or ").map(plain).join(" or ")}`);
const plain = (type: string) => TYPE_WORDS[type as PortType] ?? type;

/** Why a connection was refused, with the two blocks' titles. */
export function refusal(message: string, plan: Plan, source: string, target: string): string {
  const title = (id: string) => `"${plan.nodes.find((n) => n.id === id)?.title || id}"`;
  const m = new RegExp(`^${escaped(target)} cannot take (\\w+) from ${escaped(source)}(.*)$`, "s").exec(message);
  if (m) return `${title(target)} cannot read ${TYPE_WORDS[m[1] as PortType] ?? m[1]} from ${title(source)}${m[2]}.`;
  if (/would create a cycle$/.test(message)) return `Connecting ${title(source)} to ${title(target)} would create a cycle.`;
  return message;
}

/**
 * The issues without those that only follow from another: a report connected to a block it
 * cannot read has no field that resolves, which is one mistake and not one per field. The
 * mistake itself always stays, so a plan with an error still counts as one.
 */
export function causes(issues: Issue[]): Issue[] {
  const has = (i: Issue, key: string) => Boolean(i.path?.includes(key));
  const unread = new Set(issues.filter((i) => i.severity === "error" && !i.kind && has(i, "inputs")).map((i) => i.nodeId));
  return issues.filter((i) => !(i.nodeId && unread.has(i.nodeId) && has(i, "fields") && (has(i, "from") || has(i, "name"))));
}

/** Wrong, unfinished, or worth a look: only the first is a mistake. */
export type Weight = "wrong" | "todo" | "check";
export const weight = (i: Issue): Weight => (i.kind === "incomplete" ? "todo" : i.severity === "error" ? "wrong" : "check");

/** The state of the plan as a sentence, or null when nothing is left to do: "1 error, 2 things to finish". */
export function stateOf(issues: Issue[]): { text: string; wrong: boolean } | null {
  const n = { wrong: 0, todo: 0, check: 0 };
  for (const i of issues) n[weight(i)]++;
  const parts = [
    n.wrong && count(n.wrong, "error"),
    n.todo && count(n.todo, "thing to finish", "things to finish"),
    n.check && count(n.check, "thing to check", "things to check"),
  ].filter(Boolean) as string[];
  return parts.length ? { text: parts.join(", "), wrong: n.wrong > 0 } : null;
}

// ---- the session picker ---------------------------------------------------------------------

export interface SessionCells {
  name: string;
  when: string;
  /** "14", or null when the source gives no count. */
  n: string | null;
  /** "calls", "messages": what the count counts. */
  noun: string | null;
}

const STAMP = /^([A-Z][a-z]{2}) (\d{2}), (\d{2}):(\d{2}) (AM|PM)$/;

/** The server's "Dec 27, 03:42 PM" as the pages write it: "27 Dec, 15:42". Another text stays as it is. */
export function when(stamp: string): string {
  const m = STAMP.exec(stamp);
  if (!m) return stamp;
  const h = (Number(m[3]) % 12) + (m[5] === "PM" ? 12 : 0);
  return `${Number(m[2])} ${m[1]}, ${String(h).padStart(2, "0")}:${m[4]}`;
}

/** A session's title ("bob · Dec 27, 03:42 PM · 14 calls") as the columns of the picker. */
export function sessionCells(s: Pick<SessionRow, "title" | "started">): SessionCells {
  const parts = s.title.split(" · ");
  let n: string | null = null;
  let noun: string | null = null;
  const m = /^(\d+) (call|message|post|record)s?$/.exec(parts[parts.length - 1]);
  if (m && parts.length > 1) {
    n = Number(m[1]).toLocaleString("en-GB");
    noun = `${m[2]}s`;
    parts.pop();
  } else if (parts.length > 2 && /^([\d.,]+ [KMG]?B|size not listed)$/.test(parts[parts.length - 1])) parts.pop(); // the size has its own column
  const name = parts.filter((p) => p !== s.started).join(", ");
  return { name: name || s.title, when: when(s.started), n, noun };
}
