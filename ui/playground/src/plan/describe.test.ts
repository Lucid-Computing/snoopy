import { describe, expect, it } from "vitest";
import { causes, count, detail, refusal, sessionCells, stateOf, told, when } from "./describe";
import { lintPlan } from "./lint";
import { addNode, connect, DEFAULT_INCLUDED, setLlmMode } from "./ops";
import { samplePlan } from "./samples";
import type { Issue } from "./types";

const issue = (over: Partial<Issue>): Issue => ({ severity: "error", message: "x", ...over });

describe("the state of a plan, as a sentence", () => {
  it("says nothing when nothing is left to do", () => expect(stateOf([])).toBeNull());
  it("tells unfinished from wrong (D10)", () => {
    expect(stateOf([issue({ kind: "incomplete" }), issue({ kind: "incomplete" })])).toEqual({ text: "2 things to finish", wrong: false });
    expect(stateOf([issue({}), issue({ kind: "incomplete" }), issue({ severity: "warning" })])).toEqual({
      text: "1 error, 1 thing to finish, 1 thing to check",
      wrong: true,
    });
  });
});

describe("one mistake", () => {
  const plan = samplePlan("simple");
  const asks = plan.nodes.find((n) => n.type === "classifier")!;
  const report = plan.nodes.find((n) => n.type === "final_report")!;
  it("is counted once when a report reads a block it cannot read, not once per field", () => {
    const free = setLlmMode(plan, asks.id, "free");
    expect(free.ok).toBe(true);
    const all = lintPlan((free as { plan: typeof plan }).plan).filter((i) => i.severity === "error" && i.nodeId === report.id);
    const kept = causes(all);
    expect(all.length).toBeGreaterThan(1);
    expect(kept).toHaveLength(1);
    expect(kept[0].message).toContain("receives");
  });
  it("in a field alone stays, and so does the only error of a plan", () => {
    const field = issue({ nodeId: report.id, path: ["nodes", 2, "config", "fields", 0, "name"] });
    expect(causes([field])).toEqual([field]);
    const input = issue({ nodeId: report.id, path: ["nodes", 2, "inputs", "result"] });
    expect(causes([input, field, issue({ nodeId: asks.id })])).toEqual([input, issue({ nodeId: asks.id })]);
  });
});

describe("a check's message", () => {
  const plan = samplePlan("simple");
  const report = plan.nodes.find((n) => n.type === "final_report")!;
  it("names the block by its title, never by its id", () => {
    const t = told(issue({ nodeId: report.id, message: `${report.id}: connect this node` }), plan);
    expect(t).toEqual({ block: report.title ?? report.id, text: "Connect this block" });
  });
  it("keeps the name of the field it is about", () => {
    const t = told(issue({ nodeId: report.id, message: `${report.id}.flagged: unknown label "x"` }), plan);
    expect(t.text).toBe('flagged: unknown label "x"');
  });
  it("says what a connection carries in words", () => {
    const input = Object.keys(report.inputs)[0];
    const t = told(issue({ nodeId: report.id, message: `${report.id}.${input}: receives Items, but this node accepts Classifications or Value` }), plan);
    expect(t.text).toBe("Receives items, but this block reads answers or one object");
  });
  it("calls a Value what the settings call it", () => {
    expect(told(issue({ nodeId: report.id, message: `${report.id}: a free prompt producing a Value must declare its fields` }), plan).text).toBe(
      "A free prompt producing one object must declare its fields",
    );
  });
  it("names the setting to tick, not the key of the plan file", () => {
    const text = told(issue({ nodeId: report.id, message: `${report.id}.why: string fields can carry free text; set privacy.allow_free_text to release them` }), plan).text;
    expect(text).toBe("why: string fields can carry free text; tick Allow text fields to release them");
  });
  it("explains a refused connection with the two titles", () => {
    const logs = plan.nodes.find((n) => n.type === "input_logs")!;
    const r = connect(plan, { source: logs.id, target: report.id });
    expect(r.ok).toBe(false);
    const text = refusal((r as { message: string }).message, plan, logs.id, report.id);
    expect(text).toContain(`"${report.title}" cannot read records from "${logs.title}"`);
  });
});

describe("words and numbers", () => {
  it("counts with the right word", () => {
    expect(count(1, "session")).toBe("1 session");
    expect(count(1200, "session")).toBe("1,200 sessions");
  });
  it("gives every block of the samples one line", () => {
    for (const key of ["deployed", "simple", "two-classifiers", "multi-step"])
      for (const n of samplePlan(key).nodes) expect(detail(n), `${key} ${n.id}`).toMatch(/\S/);
  });
  it("says first that a Records report releases records: the end of a line may be cut", () => {
    const { plan, id } = addNode({ ...samplePlan("simple"), nodes: [] }, "records_report");
    const n = plan.nodes.find((x) => x.id === id)!;
    if (n.type !== "records_report") throw new Error("not a Records report");
    expect(detail(n)).toMatch(/^\d+ fields?$/);
    const with6 = { ...n, config: { ...n.config, include_records: true, records: { ...DEFAULT_INCLUDED, max_records: 6 } } };
    expect(detail(with6)).toMatch(/^up to 6 records, \d+ fields?$/);
  });
  it("writes the server's stamps as the pages do", () => {
    expect(when("Dec 27, 03:42 PM")).toBe("27 Dec, 15:42");
    expect(when("Jan 05, 12:07 AM")).toBe("5 Jan, 00:07");
    expect(when("not recorded")).toBe("not recorded");
  });
  it("splits a session's title into columns, and keeps a title it does not know", () => {
    expect(sessionCells({ title: "bob · Dec 27, 03:42 PM · 14 calls", started: "Dec 27, 03:42 PM" })).toEqual({
      name: "bob",
      when: "27 Dec, 15:42",
      n: "14",
      noun: "calls",
    });
    expect(sessionCells({ title: "weekly export", started: "" }).name).toBe("weekly export");
  });
});
