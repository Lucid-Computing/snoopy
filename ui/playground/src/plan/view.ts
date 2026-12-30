/**
 * How the plan is drawn: the region that stands for the box, the first view of the diagram,
 * the path of a connection around the blocks, and what a chosen block is connected to.
 * Pure geometry from the layout; nothing here is part of the plan.
 */
import { NODE_H, NODE_W } from "./layout";
import { splitRef } from "./ports";
import { isReport, type Layout, type Plan } from "./types";
import { upstream } from "./validate";

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}
export interface Point {
  x: number;
  y: number;
}
export interface View {
  x: number;
  y: number;
  zoom: number;
}
export interface Size {
  w: number;
  h: number;
}

/** Room between the blocks and the edge of the region, and between two rows of blocks and a line. */
const PAD = 40;
export const GAP = 20;
/** The region's name stands beside the block on its edge, never under it. */
const NAME_W = 140;
/** What the words "Leaves the box" take under the region. */
const NAME_H = 36;

const rectOf = (p: Point): Rect => ({ x: p.x, y: p.y, w: NODE_W, h: NODE_H });

/**
 * The region "Inside the box": behind every block the box runs. The Log Source stands on its
 * top edge (its records come from outside) and the Report on its bottom edge (its fields
 * leave). Null for a plan with no block.
 */
export function boxRegion(plan: Plan, layout: Layout): (Rect & { leaves: boolean }) | null {
  const at = (keep: (n: Plan["nodes"][number]) => boolean) =>
    plan.nodes.filter((n) => keep(n) && layout[n.id]).map((n) => rectOf(layout[n.id]));
  const all = at(() => true);
  if (!all.length) return null;
  const ends = at((n) => n.type === "input_logs" || isReport(n));
  const sources = at((n) => n.type === "input_logs");
  const reports = at(isReport);
  const inside = at((n) => n.type !== "input_logs" && !isReport(n));
  const left = Math.min(...all.map((r) => r.x - PAD), ...ends.map((r) => r.x - NAME_W));
  const right = Math.max(...all.map((r) => r.x + r.w + PAD), ...ends.map((r) => r.x + r.w + NAME_W));
  const mid = (r: Rect) => r.y + r.h / 2;
  let top = Math.min(...sources.map(mid), ...inside.map((r) => r.y - PAD));
  let bottom = Math.max(...reports.map(mid), ...inside.map((r) => r.y + r.h + PAD));
  // A plan with only one of its two ends still has an inside to put blocks in.
  if (!Number.isFinite(top)) top = bottom - NODE_H - PAD;
  if (!Number.isFinite(bottom)) bottom = top + NODE_H + PAD;
  return { x: left, y: top, w: right - left, h: Math.max(bottom - top, NODE_H), leaves: reports.length > 0 };
}

/** Everything drawn: the blocks and the region with its two names. */
export function drawing(plan: Plan, layout: Layout): Rect | null {
  const region = boxRegion(plan, layout);
  if (!region) return null;
  const blocks = plan.nodes.filter((n) => layout[n.id]).map((n) => rectOf(layout[n.id]));
  const top = Math.min(region.y, ...blocks.map((r) => r.y));
  const bottom = Math.max(region.y + region.h + (region.leaves ? NAME_H : 0), ...blocks.map((r) => r.y + r.h));
  return { x: region.x, y: top, w: region.w, h: bottom - top };
}

export const MIN_FIRST_ZOOM = 0.8;
export const MARGIN = 28;

/**
 * The view a plan opens with: the whole drawing at its real size when it fits, smaller down
 * to 0.8 when it does not, never less, so a title can always be read. It starts at the top, on
 * the first block, where the drawing shown while the plan loads has its first one.
 */
export function firstView(box: Rect, first: Point | null, size: Size): View {
  const fit = Math.min((size.w - 2 * MARGIN) / box.w, (size.h - 2 * MARGIN) / box.h);
  const zoom = Math.min(1, Math.max(MIN_FIRST_ZOOM, fit));
  const wide = box.w * zoom > size.w;
  const centre = wide && first ? first.x + NODE_W / 2 : box.x + box.w / 2;
  return {
    x: Math.round(size.w / 2 - centre * zoom),
    y: Math.round(MARGIN - box.y * zoom),
    zoom,
  };
}

/** The height at which the first view shows the whole drawing in a frame this wide, with its margins. */
export function drawnHeight(box: Rect, width: number): number {
  return Math.ceil(box.h * firstView(box, null, { w: width, h: Infinity }).zoom) + 2 * MARGIN;
}

/** The view moved just enough to show a block whole, at the same zoom; the same object when it is in sight. */
export function reveal(view: View, block: Point, size: Size, margin = 24): View {
  const w = NODE_W * view.zoom;
  const h = NODE_H * view.zoom;
  const x = block.x * view.zoom + view.x;
  const y = block.y * view.zoom + view.y;
  const move = (at: number, len: number, room: number) =>
    at < margin ? margin - at : at + len > room - margin ? Math.max(room - margin - len - at, margin - at) : 0;
  const dx = move(x, w, size.w);
  const dy = move(y, h, size.h);
  return dx || dy ? { x: view.x + dx, y: view.y + dy, zoom: view.zoom } : view;
}

/** How far the drawing can still be moved by a wheel step before its edge is in sight; 0 lets the page scroll. */
export function wheelRoom(start: number, length: number, room: number, delta: number): number {
  if (delta > 0) return Math.min(delta, Math.max(0, start + length + MARGIN - room));
  return Math.max(delta, Math.min(0, start - MARGIN));
}

/** How wide a name of the region is, on one line and on two, and how tall two lines are, with the room before a block. */
const NAME = { line: 96, two: 52, tall: 40, room: 12 };

/**
 * Where a name of the region stands, from the region's left edge: at its corner, or, when that
 * is out of sight, at the left of the view, on two lines when a block leaves no more room.
 * `top` is the name's own top and `sight` the first x in sight.
 */
export function nameSpot(region: Rect, top: number, sight: number, blocks: Rect[]): { x: number; narrow: boolean } {
  const beside = blocks.filter((r) => r.y < top + NAME.tall && r.y + r.h > top);
  let x = Math.min(Math.max(region.x + 20, sight), region.x + region.w - NAME.line);
  const under = beside.find((r) => x + NAME.two + NAME.room > r.x && x < r.x + r.w + NAME.room);
  if (under) x = under.x + under.w + NAME.room;
  const next = Math.min(Infinity, ...beside.filter((r) => r.x >= x).map((r) => r.x));
  return { x: x - region.x, narrow: next - x < NAME.line + NAME.room };
}

// ---- connections ------------------------------------------------------------------------

/** Whether a horizontal or vertical segment stays clear of every block. */
function clear(a: Point, b: Point, blocks: Rect[]): boolean {
  const [x1, x2] = a.x < b.x ? [a.x, b.x] : [b.x, a.x];
  const [y1, y2] = a.y < b.y ? [a.y, b.y] : [b.y, a.y];
  return !blocks.some((r) => x2 > r.x - 8 && x1 < r.x + r.w + 8 && y2 > r.y - 8 && y1 < r.y + r.h + 8);
}

/**
 * The corners of a connection from an output (bottom of a block) to an input (top of one):
 * down, across, down, with the crossing next to the block it reaches; if a block is in the way, through the
 * nearest free column. `blocks` are the other blocks, without the two the line joins.
 */
export function route(from: Point, to: Point, blocks: Rect[]): Point[] {
  const down = to.y - from.y;
  if (Math.abs(from.x - to.x) < 1 && down > 0 && clear(from, to, blocks)) return [from, to];
  const via = (...ps: Point[]) => [from, ...ps, to];
  const free = (ps: Point[]) => ps.slice(1).every((p, i) => clear(ps[i], p, blocks));
  if (down > 0)
    for (const y of down < 2 * GAP ? [from.y + down / 2] : [to.y - GAP, from.y + GAP]) {
      const ps = via({ x: from.x, y }, { x: to.x, y });
      if (free(ps) || down < 2 * GAP) return ps;
    }
  const y1 = from.y + GAP;
  const y2 = to.y - GAP;
  const columns = [
    ...blocks.flatMap((r) => [r.x - GAP, r.x + r.w + GAP]),
    ...(down > 0 ? [] : [Math.min(from.x, to.x) - NODE_W / 2 - GAP, Math.max(from.x, to.x) + NODE_W / 2 + GAP]),
  ].sort((a, b) => Math.abs(a - from.x) + Math.abs(a - to.x) - Math.abs(b - from.x) - Math.abs(b - to.x));
  for (const x of columns) {
    const ps = via({ x: from.x, y: y1 }, { x, y: y1 }, { x, y: y2 }, { x: to.x, y: y2 });
    if (free(ps)) return ps;
  }
  return via({ x: from.x, y: y2 }, { x: to.x, y: y2 });
}

/** The corners as an SVG path, each corner rounded. */
export function pathOf(corners: Point[], radius = 8): string {
  const ps = corners.filter((p, i) => i === 0 || p.x !== corners[i - 1].x || p.y !== corners[i - 1].y);
  let d = `M${ps[0].x} ${ps[0].y}`;
  for (let i = 1; i < ps.length; i++) {
    const p = ps[i];
    const next = ps[i + 1];
    if (!next) {
      d += `L${p.x} ${p.y}`;
      break;
    }
    const prev = ps[i - 1];
    const len = (a: Point, b: Point) => Math.abs(a.x - b.x) + Math.abs(a.y - b.y);
    const r = Math.min(radius, len(prev, p) / 2, len(p, next) / 2);
    const toward = (q: Point) => ({ x: p.x + Math.sign(q.x - p.x) * r, y: p.y + Math.sign(q.y - p.y) * r });
    const a = toward(prev);
    const b = toward(next);
    d += `L${a.x} ${a.y}Q${p.x} ${p.y} ${b.x} ${b.y}`;
  }
  return d;
}

/** The middle of the longest stretch: where the button that removes a connection stands. */
export function middle(corners: Point[]): Point {
  let best = 0;
  let at = corners[0];
  corners.slice(1).forEach((p, i) => {
    const q = corners[i];
    const len = Math.abs(p.x - q.x) + Math.abs(p.y - q.y);
    if (len > best) {
      best = len;
      at = { x: (p.x + q.x) / 2, y: (p.y + q.y) / 2 };
    }
  });
  return at;
}

/** Whether an AND or OR is drawn with B on the left: its lines cross for nothing otherwise. The plan keeps its A and B. */
export function portsSwapped(inputs: Record<string, string>, layout: Layout): boolean {
  const x = (name: string) => (inputs[name] ? layout[splitRef(inputs[name])[0]]?.x : undefined);
  const a = x("a");
  const b = x("b");
  return a !== undefined && b !== undefined && b < a;
}

/**
 * What a block sees and what it feeds: every block above it and below it, itself included,
 * and the connections between them (as edge ids, "<block>.<input>").
 */
export function lineage(plan: Plan, id: string): { blocks: Set<string>; edges: Set<string> } {
  const ups = upstream(plan);
  const downs = new Map<string, string[]>();
  for (const [n, from] of ups) for (const u of from) downs.set(u, [...(downs.get(u) ?? []), n]);
  const reach = (next: Map<string, string[]>) => {
    const seen = new Set([id]);
    const todo = [id];
    while (todo.length) for (const n of next.get(todo.pop()!) ?? []) if (!seen.has(n)) seen.add(n), todo.push(n);
    return seen;
  };
  const above = reach(ups);
  const below = reach(downs);
  const edges = new Set<string>();
  for (const n of plan.nodes)
    for (const [name, ref] of Object.entries(n.inputs)) {
      const src = splitRef(ref)[0];
      if ((above.has(src) && above.has(n.id)) || (below.has(src) && below.has(n.id))) edges.add(`${n.id}.${name}`);
    }
  return { blocks: new Set([...above, ...below]), edges };
}
