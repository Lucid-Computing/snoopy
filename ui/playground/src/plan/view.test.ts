import { describe, expect, it } from "vitest";
import { autoLayout, freeSpot, NODE_H, NODE_W } from "./layout";
import { addNode, connect, starterPlan } from "./ops";
import { samplePlan } from "./samples";
import type { Layout, Plan } from "./types";
import { lintPlan } from "./lint";
import { boxRegion, drawing, drawnHeight, firstView, lineage, MARGIN, MIN_FIRST_ZOOM, nameSpot, pathOf, type Point, portsSwapped, type Rect, reveal, route, wheelRoom } from "./view";

const rect = (p: Point): Rect => ({ x: p.x, y: p.y, w: NODE_W, h: NODE_H });
/** Whether a line of horizontal and vertical steps passes through a block. */
const crosses = (corners: Point[], r: Rect) =>
  corners.slice(1).some((b, i) => {
    const a = corners[i];
    return Math.max(a.x, b.x) > r.x && Math.min(a.x, b.x) < r.x + r.w && Math.max(a.y, b.y) > r.y && Math.min(a.y, b.y) < r.y + r.h;
  });

describe("the region that stands for the box", () => {
  const plan = samplePlan("two-classifiers");
  const layout = autoLayout(plan);
  const region = boxRegion(plan, layout)!;
  it("has the Log Source on its top edge and the Report on its bottom edge", () => {
    const logs = layout[plan.nodes.find((n) => n.type === "input_logs")!.id];
    const report = layout[plan.nodes.find((n) => n.type === "final_report")!.id];
    expect(region.y).toBe(logs.y + NODE_H / 2);
    expect(region.y + region.h).toBe(report.y + NODE_H / 2);
    expect(region.leaves).toBe(true);
  });
  it("holds every other block whole", () => {
    for (const n of plan.nodes) {
      if (n.type === "input_logs" || n.type === "final_report") continue;
      const p = layout[n.id];
      expect(p.x).toBeGreaterThan(region.x);
      expect(p.x + NODE_W).toBeLessThan(region.x + region.w);
      expect(p.y).toBeGreaterThan(region.y);
      expect(p.y + NODE_H).toBeLessThan(region.y + region.h);
    }
  });
  it("does not say that something leaves a plan with no report", () => {
    const none: Plan = { ...plan, nodes: plan.nodes.filter((n) => n.type !== "final_report") };
    expect(boxRegion(none, layout)?.leaves ?? false).toBe(false);
  });
});

describe("the names of the region", () => {
  const region: Rect = { x: 0, y: 0, w: 1000, h: 600 };
  const logs = rect({ x: 360, y: -32 });
  it("stand at its corner when that is in sight", () => {
    expect(nameSpot(region, 14, -200, [logs])).toEqual({ x: 20, narrow: false });
  });
  it("follow the left of the view when the corner is out of sight", () => {
    expect(nameSpot(region, 14, 150, [logs])).toEqual({ x: 150, narrow: false });
  });
  it("take two lines beside a block that leaves no room for one", () => {
    expect(nameSpot(region, 14, 288, [logs])).toEqual({ x: 288, narrow: true });
  });
  it("go past a block that would cover them, and never leave the region", () => {
    const at = nameSpot(region, 14, 400, [logs]);
    expect(at.x).toBeGreaterThan(360 + NODE_W);
    expect(nameSpot(region, 14, 5000, [logs]).x).toBeLessThan(region.w);
  });
});

describe("the view", () => {
  const plan = samplePlan("multi-step");
  const layout = autoLayout(plan);
  const box = drawing(plan, layout)!;
  it("opens at the real size when the plan fits, and never under 0.8", () => {
    expect(firstView(box, null, { w: 2400, h: 4000 }).zoom).toBe(1);
    expect(firstView(box, null, { w: 300, h: 300 }).zoom).toBe(MIN_FIRST_ZOOM);
  });
  it("starts on the first row, whatever the height of the window", () => {
    for (const h of [500, 900, 3000]) {
      const v = firstView(box, null, { w: 1200, h });
      expect(Math.abs(box.y * v.zoom + v.y - MARGIN)).toBeLessThanOrEqual(1);
    }
  });
  it("shows the whole drawing in a frame of the height it asks for, and asks for no more", () => {
    for (const w of [390, 900, 1280]) {
      const h = drawnHeight(box, w);
      const v = firstView(box, null, { w, h });
      const foot = h - ((box.y + box.h) * v.zoom + v.y);
      expect(v.zoom).toBeCloseTo(firstView(box, null, { w, h: 4000 }).zoom);
      expect(Math.abs(foot - MARGIN)).toBeLessThanOrEqual(2);
    }
  });
  it("does not move for a block already in sight, and never changes the zoom", () => {
    const view = { x: 0, y: 0, zoom: 0.9 };
    expect(reveal(view, { x: 100, y: 100 }, { w: 880, h: 700 })).toBe(view);
    const moved = reveal(view, { x: 900, y: 100 }, { w: 880, h: 700 });
    expect(moved.zoom).toBe(0.9);
    expect(moved.y).toBe(0);
    expect(900 * 0.9 + moved.x + NODE_W * 0.9).toBeLessThanOrEqual(880);
  });
  it("gives the wheel back to the page at the end of the drawing", () => {
    expect(wheelRoom(28, 400, 800, 100)).toBe(0); // all of it is in sight
    expect(wheelRoom(28, 400, 800, -100)).toBe(0);
    expect(wheelRoom(28, 1000, 800, 100)).toBe(100);
    expect(wheelRoom(-200, 1000, 800, 100)).toBe(28); // what is left, then its margin
  });
});

describe("connections", () => {
  it("go around the blocks they do not join (D6)", () => {
    const between = rect({ x: 0, y: 104 });
    const from = { x: 140, y: 64 };
    const to = { x: 140, y: 208 };
    const corners = route(from, to, [between]);
    expect(corners[0]).toEqual(from);
    expect(corners[corners.length - 1]).toEqual(to);
    expect(crosses(corners, between)).toBe(false);
    expect(crosses([from, to], between)).toBe(true);
  });
  it("cross no block in any sample as it is laid out", () => {
    for (const key of ["deployed", "simple", "two-classifiers", "multi-step"]) {
      const plan = samplePlan(key);
      const layout = autoLayout(plan);
      for (const n of plan.nodes)
        for (const [k, ref] of Object.values(n.inputs).entries()) {
          const source = ref.split(".")[0];
          const count = Object.keys(n.inputs).length;
          const from = { x: layout[source].x + NODE_W / 2, y: layout[source].y + NODE_H };
          const to = { x: layout[n.id].x + (NODE_W * (k + 1)) / (count + 1), y: layout[n.id].y };
          const others = plan.nodes.filter((x) => x.id !== n.id && x.id !== source).map((x) => rect(layout[x.id]));
          const corners = route(from, to, others);
          for (const r of others) expect(crosses(corners, r), `${key}: ${source} to ${n.id}`).toBe(false);
        }
    }
  });
  it("draw a path from the first corner to the last", () => {
    expect(pathOf([{ x: 0, y: 0 }, { x: 0, y: 40 }])).toMatch(/^M\s?0[ ,]0.*40$/);
  });
  it("draw A right of B when A's block is right of B's, so the two lines do not cross", () => {
    const layout: Layout = { left: { x: 0, y: 0 }, right: { x: 400, y: 0 } };
    expect(portsSwapped({ a: "left.records", b: "right.records" }, layout)).toBe(false);
    expect(portsSwapped({ a: "right.records", b: "left.records" }, layout)).toBe(true);
    expect(portsSwapped({ a: "right.records" }, layout)).toBe(false);
  });
  it("know the path of a block, from the logs to the report", () => {
    const plan = samplePlan("two-classifiers");
    const path = lineage(plan, "physics");
    expect(path.blocks).toEqual(new Set(["logs", "physics", "combine", "report"]));
    expect([...path.edges].some((e) => e.startsWith("combine."))).toBe(true);
    expect(path.edges.has("biology.items")).toBe(false);
  });
});

describe("where blocks land", () => {
  const clear = (a: Point, b: Point) => Math.abs(a.x - b.x) >= NODE_W + 20 || Math.abs(a.y - b.y) >= NODE_H + 20;
  it("puts blocks that read the same thing in one row", () => {
    const l = autoLayout(samplePlan("two-classifiers"));
    expect(l.physics.y).toBe(l.biology.y);
    expect(l.physics.y - l.logs.y).toBe(NODE_H + 40);
  });
  it("keeps a new block clear of every other, and near where it was asked for (D9)", () => {
    const taken = [0, 104, 208, 312].map((y) => ({ x: 0, y }));
    expect(freeSpot({ x: 900, y: 0 }, taken)).toEqual({ x: 900, y: 0 });
    const p = freeSpot({ x: 0, y: 150 }, taken);
    for (const q of taken) expect(clear(p, q)).toBe(true);
    expect(Math.hypot(p.x, p.y - 150)).toBeLessThanOrEqual(NODE_W + 40);
  });
});

describe("an empty plan", () => {
  const empty: Plan = { ...samplePlan("simple"), nodes: [] };
  it("is unfinished, not wrong (D10), and still stops a save", () => {
    const issues = lintPlan(empty);
    expect(issues.length).toBeGreaterThan(0);
    for (const i of issues) expect(i).toMatchObject({ severity: "error", kind: "incomplete" });
  });
  it("starts with a Log Source, an Auditor LLM and a Report, connected", () => {
    const plan = starterPlan(empty);
    expect(plan.nodes.map((n) => n.type)).toEqual(["input_logs", "classifier", "final_report"]);
    const [logs, asks, report] = plan.nodes;
    expect(Object.values(asks.inputs)[0]).toMatch(new RegExp(`^${logs.id}\\.`));
    expect(Object.values(report.inputs)[0]).toMatch(new RegExp(`^${asks.id}\\.`));
  });
  it("takes a block by hand too", () => {
    const { plan, id } = addNode(empty, "input_logs");
    const next = addNode(plan, "classifier");
    expect(connect(next.plan, { source: id, target: next.id }).ok).toBe(true);
  });
});
