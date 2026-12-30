/** Automatic placement for plans that arrive without positions (code edits, imports). */
import { Graph, layout as dagreLayout } from "@dagrejs/dagre";
import { splitRef } from "./ports";
import { topoOrder } from "./validate";
import type { Layout, Plan, PlanNode } from "./types";

/** Every block has the same size (styles.css .pn): ports sit on the edges, not in rows. */
export const NODE_W = 280;
export const NODE_H = 64;
/** Between two blocks of a row, and between two rows. */
const APART = 40;

/** Whether a block at `a` would touch, or nearly touch, one at `b`. */
const tooClose = (a: { x: number; y: number }, b: { x: number; y: number }) =>
  Math.abs(a.x - b.x) < NODE_W + APART / 2 && Math.abs(a.y - b.y) < NODE_H + APART / 2;

/**
 * The free place nearest to `at`: there, or beside or under the blocks in the way, so a new
 * block lands in sight of where it was asked for and touches none.
 */
export function freeSpot(at: { x: number; y: number }, taken: { x: number; y: number }[]): { x: number; y: number } {
  const free = (p: { x: number; y: number }) => !taken.some((q) => tooClose(p, q));
  if (free(at)) return { ...at };
  // Beside, over or under a block, a gap away: one of these is the nearest free place.
  const xs = [at.x, ...taken.flatMap((q) => [q.x + NODE_W + APART, q.x - NODE_W - APART])];
  const ys = [at.y, ...taken.flatMap((q) => [q.y, q.y + NODE_H + APART, q.y - NODE_H - APART])];
  let best: { x: number; y: number } | null = null;
  let least = Infinity;
  for (const x of xs)
    for (const y of ys) {
      const far = Math.hypot(x - at.x, y - at.y);
      if (far < least && free({ x, y })) [best, least] = [{ x, y }, far];
    }
  return best!; // under the lowest block is always free
}

export function nodeHeight(_n: PlanNode): number {
  return NODE_H;
}

/**
 * Top-to-bottom layered layout of the whole plan. A block stands one row under the last block
 * it reads, so blocks that read the same thing share a row.
 */
export function autoLayout(plan: Plan): Layout {
  const g = new Graph();
  g.setGraph({ rankdir: "TB", nodesep: APART, ranksep: APART, marginx: 20, marginy: 20 });
  g.setDefaultEdgeLabel(() => ({}));
  for (const n of plan.nodes) g.setNode(n.id, { width: NODE_W, height: nodeHeight(n) });
  const byId = new Map(plan.nodes.map((n) => [n.id, n]));
  const row = new Map<string, number>();
  for (const id of topoOrder(plan)) {
    const above = Object.values(byId.get(id)!.inputs).map((r) => row.get(splitRef(r)[0]) ?? -1);
    row.set(id, Math.max(-1, ...above) + 1);
  }
  for (const n of plan.nodes)
    for (const r of Object.values(n.inputs)) {
      const src = splitRef(r)[0];
      if (g.hasNode(src)) g.setEdge(src, n.id, { minlen: row.get(n.id)! - row.get(src)! });
    }
  dagreLayout(g);
  return Object.fromEntries(
    plan.nodes.map((n) => {
      const p = g.node(n.id);
      return [n.id, { x: p.x - NODE_W / 2, y: p.y - nodeHeight(n) / 2 }];
    }),
  );
}

/**
 * Keep known positions; place nodes that have none. A new node goes where the automatic
 * layout would put it, shifted so it does not land on an existing box.
 */
export function completeLayout(plan: Plan, layout: Layout): Layout {
  const missing = plan.nodes.filter((n) => !layout[n.id]);
  const kept: Layout = {};
  for (const n of plan.nodes) if (layout[n.id]) kept[n.id] = layout[n.id];
  if (!missing.length) return kept;
  if (missing.length === plan.nodes.length) return autoLayout(plan);
  const auto = autoLayout(plan);
  const placed = Object.values(kept);
  for (const n of missing) {
    const p = freeSpot(auto[n.id], placed);
    kept[n.id] = p;
    placed.push(p);
  }
  return kept;
}
