import { ReactFlowProvider } from "@xyflow/react";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { addNode } from "../plan/ops";
import { samplePlan } from "../plan/samples";
import type { Plan } from "../plan/types";

// agreement.ts reads window.location when it loads: this is the read-only view of an agreement.
vi.stubGlobal("window", { location: { search: "?agreement=demo&readonly=1" } });
const { default: Inspector } = await import("./Inspector");
const { default: NewBlock } = await import("./NewBlock");
const { default: App, Loading } = await import("../App");
const { ReadOnly } = await import("./fields");
const { initialState, readsOnly } = await import("../state/store");

/** Every sample, and one plan with each kind of block a sample may lack. */
const plans: [string, Plan][] = ["deployed", "simple", "two-classifiers", "multi-step"].map((k) => [k, samplePlan(k)]);
let every: Plan = { ...samplePlan("simple"), nodes: [] };
for (const type of ["input_logs", "filter_logs", "combine_logs", "classifier", "run_python", "run_llm", "records_report"] as const)
  every = addNode(every, type).plan;
plans.push(["one of each kind", every]);

const pane = (plan: Plan, selected: string | null, ro: boolean) =>
  renderToStaticMarkup(
    createElement(ReadOnly.Provider, { value: ro }, createElement(Inspector, { plan, selected, issues: [], dispatch: () => {}, onClose: () => {}, onOpen: () => {} })),
  );
/** Anything a person could change a value with. */
const FIELD = /<(input|textarea|select)\b|contenteditable|role="(radio|checkbox|listbox|combobox|switch)"|aria-haspopup="listbox"/;

describe("a plan that is only read (D2)", () => {
  it.each(plans)("%s: no block's settings have a field, nor a way to delete", (_, plan) => {
    for (const n of plan.nodes) {
      const html = pane(plan, n.id, true);
      expect(html, n.id).not.toMatch(FIELD);
      expect(html, n.id).not.toMatch(/Delete block|>Add |aria-label="Remove/);
      // The same check finds the fields of the plan being edited.
      expect(pane(plan, n.id, false), n.id).toMatch(FIELD);
    }
  });
  it("the plan's own settings have no field either", () => {
    expect(pane(plans[0][1], null, true)).not.toMatch(FIELD);
  });
  it("says nothing about how to fill a field in, and answers a tick in words", () => {
    for (const [, plan] of plans) for (const n of plan.nodes) expect(pane(plan, n.id, true), n.id).not.toContain("One per line");
    const report = (include: boolean): Plan => ({
      ...every,
      nodes: every.nodes.map((n) =>
        n.type === "records_report"
          ? { ...n, config: { ...n.config, include_records: include, records: include ? { fields: ["kind"], max_records: 6, max_content_chars: 160 } : undefined } }
          : n,
      ),
    });
    const id = every.nodes.find((n) => n.type === "records_report")!.id;
    expect(pane(report(true), id, true)).toContain(">Included<");
    expect(pane(report(false), id, true)).toContain(">Not included<");
  });
  it("offers no block to add", () => {
    const html = renderToStaticMarkup(
      createElement(ReadOnly.Provider, { value: true }, createElement(ReactFlowProvider, null, createElement(NewBlock, { plan: every, layout: {}, dispatch: () => {} }))),
    );
    expect(html).toBe("");
  });
  it("takes no action that changes the plan or what stands on the screen as the plan", () => {
    const plan = samplePlan("simple");
    expect(readsOnly({ type: "select", id: "logs" })).toBe(true);
    expect(readsOnly({ type: "toggleCode" })).toBe(true);
    expect(readsOnly({ type: "loadPlan", plan })).toBe(true);
    for (const a of [
      { type: "setPlan", plan },
      { type: "update", f: (p: Plan) => p },
      { type: "moveNodes", layout: {} },
      { type: "applyCode", text: "{}" },
      { type: "editCode", text: "{}" },
      { type: "undo" },
      { type: "redo" },
    ] as const)
      expect(readsOnly(a), a.type).toBe(false);
  });
});

describe("while an agreement loads (D1)", () => {
  it("draws three empty blocks, no other plan and no state", () => {
    const html = renderToStaticMarkup(createElement(App));
    expect(html).toContain('aria-label="Loading the plan"');
    for (const n of initialState().plan.nodes) if (n.title) expect(html).not.toContain(n.title);
    expect(html).not.toMatch(/react-flow|bar-status|to finish|to check|error/);
  });
  it("has one drawing for it", () => {
    expect(renderToStaticMarkup(createElement(Loading, {})).match(/<i>/g)).toHaveLength(3);
  });
});

describe("the plan's own settings", () => {
  it("do not offer the id of an agreement's plan, which the server keeps (D8)", () => {
    const html = pane(samplePlan("simple"), null, false);
    expect(html).toContain("Description");
    expect(html).not.toMatch(/>Id</);
  });
});
