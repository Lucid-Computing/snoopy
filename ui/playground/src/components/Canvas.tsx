import {
  applyNodeChanges,
  type Connection,
  ConnectionLineType,
  type EdgeChange,
  type NodeChange,
  type OnConnectStartParams,
  ReactFlow,
  useReactFlow,
  useViewport,
  ViewportPortal,
} from "@xyflow/react";
import {
  type Dispatch,
  type DragEvent,
  type KeyboardEvent,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { refusal } from "../plan/describe";
import { type FlowNode, planToFlow } from "../plan/graph";
import { autoLayout, NODE_H, NODE_W } from "../plan/layout";
import { cannotAdd, connect, deleteNodes, disconnect, starterPlan } from "../plan/ops";
import { accepts, outputPort } from "../plan/ports";
import type { Issue, Layout } from "../plan/types";
import { wouldCycle } from "../plan/validate";
import { boxRegion, drawing, firstView, lineage, nameSpot, type Rect, reveal, type Size, type View, wheelRoom } from "../plan/view";
import type { Action, State } from "../state/store";
import { useReadOnly } from "./fields";
import { Icon } from "./icons";
import NewBlock, { BLOCK_DRAG, OFFERED, placeBlock } from "./NewBlock";
import { BLOCK_META, type BlockKind, kindOf } from "./nodeMeta";
import PlanEdge, { Blocks } from "./PlanEdge";
import PlanNodeView from "./PlanNodeView";

const nodeTypes = {
  input_logs: PlanNodeView,
  filter_logs: PlanNodeView,
  combine_logs: PlanNodeView,
  classifier: PlanNodeView,
  run_python: PlanNodeView,
  run_llm: PlanNodeView,
  final_report: PlanNodeView,
  records_report: PlanNodeView,
};
const edgeTypes = { default: PlanEdge };

/** The diagram's own moves; none when the reader asked for less motion (React Flow does not ask). */
const moves = (ms = 180) => ({
  duration: typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : ms,
  interpolate: "linear" as const,
});

const sameView = (a: View, b: View) => Math.abs(a.x - b.x) < 1 && Math.abs(a.y - b.y) < 1 && Math.abs(a.zoom - b.zoom) < 0.001;

interface Props {
  state: State;
  dispatch: Dispatch<Action>;
  issues: Issue[];
  bad: Set<string>;
  /** Whether the settings column is open beside the diagram. */
  paneOpen: boolean;
  /** Opens a block's settings from the keyboard, with the focus in them. */
  onOpen: (id: string) => void;
}

/** The box and its two names, which stay in sight when the diagram is wider than its window. */
function BoxRegion({ region, blocks }: { region: Rect & { leaves: boolean }; blocks: Rect[] }) {
  const { x, zoom } = useViewport();
  const sight = (24 - x) / zoom;
  const name = (words: string, top: number, className = "") => {
    const at = nameSpot(region, top, sight, blocks);
    return (
      <span className={`${className}${at.narrow ? " is-narrow" : ""}`} style={{ left: at.x }}>
        {words}
      </span>
    );
  };
  return (
    <div className="box-region" style={{ transform: `translate(${region.x}px, ${region.y}px)`, width: region.w, height: region.h }}>
      {name("Inside the\u00a0box", region.y + 14)}
      {region.leaves && name("Leaves the\u00a0box", region.y + region.h + 12, "box-leaves")}
    </div>
  );
}

export default function Canvas({ state, dispatch, issues, bad, paneOpen, onOpen }: Props) {
  const { plan, layout, selected } = state;
  const ro = useReadOnly();
  const flow = useReactFlow();
  const root = useRef<HTMLDivElement>(null);

  // ---- blocks ----
  const [from, setFrom] = useState<OnConnectStartParams | null>(null);
  const path = useMemo(() => (selected ? lineage(plan, selected) : null), [plan, selected]);
  // While a connection is drawn, the blocks that cannot take it step back.
  const refuses = useMemo(() => {
    if (!from?.nodeId) return null;
    const start = plan.nodes.find((n) => n.id === from.nodeId);
    if (!start) return null;
    return new Set(
      plan.nodes
        .filter((n) => {
          if (n.id === start.id) return false;
          const [src, tgt] = from.handleType === "source" ? [start, n] : [n, start];
          const out = outputPort(src);
          return !out || !accepts(tgt.type, out.type) || wouldCycle(plan, src.id, tgt.id);
        })
        .map((n) => n.id),
    );
  }, [from, plan]);
  const derived = useMemo(() => planToFlow(plan, layout, issues, bad), [plan, layout, issues, bad]);

  // React Flow keeps measured sizes on its node objects. Rebuild from the IR when it
  // changes, but carry those internals over so nodes do not vanish until re-measured.
  const [nodes, setNodes] = useState<FlowNode[]>(derived.nodes);
  useEffect(() => {
    setNodes((prev) => {
      const old = new Map(prev.map((n) => [n.id, n]));
      return derived.nodes.map((n) => {
        const p = old.get(n.id);
        const look = refuses ? (refuses.has(n.id) ? "refuses" : undefined) : path && !path.blocks.has(n.id) ? "aside" : undefined;
        const data = { ...n.data, look } as FlowNode["data"];
        const base = p ? { ...p, type: n.type, position: p.dragging ? p.position : n.position } : n;
        const label = BLOCK_META[kindOf(n.data.node)].label;
        return { ...base, data, selected: n.id === selected, ariaLabel: `${label}: ${n.data.node.title || n.id}` };
      });
    });
  }, [derived.nodes, selected, path, refuses]);

  /** Where the blocks are now, also while one is dragged: the region and the lines follow. */
  const live = useMemo<Layout>(() => Object.fromEntries(nodes.map((n) => [n.id, n.position])), [nodes]);
  const blocks = useMemo(
    () => new Map<string, Rect>(nodes.map((n) => [n.id, { x: n.position.x, y: n.position.y, w: NODE_W, h: NODE_H }])),
    [nodes],
  );
  const region = useMemo(() => boxRegion(plan, live), [plan, live]);

  // ---- connections ----
  const [selectedEdge, setSelectedEdge] = useState<string | null>(null);
  const edges = useMemo(
    () =>
      derived.edges.map((e) => ({
        ...e,
        type: "default",
        selected: !ro && e.id === selectedEdge,
        data: {
          ...e.data!,
          onRemove: () => dispatch({ type: "update", f: (p) => disconnect(p, e.target, e.targetHandle!) }),
        },
        className: [e.data?.invalid && "is-invalid", path && (path.edges.has(e.id) ? "is-path" : "is-aside")].filter(Boolean).join(" "),
      })),
    [derived.edges, selectedEdge, path, ro, dispatch],
  );

  // ---- the view ----
  // The zoom is the reader's: choosing a block never changes it. The diagram is fitted when a
  // plan loads or is put in order, and again when the window changes before anyone moved it.
  const moved = useRef(false);
  const home = useRef<{ from: View; to: View } | null>(null);
  const size = useCallback((): Size => ({ w: root.current?.clientWidth ?? 0, h: root.current?.clientHeight ?? 0 }), []);
  const now = useRef({ plan, layout });
  now.current = { plan, layout };
  const opening = useCallback((): View | null => {
    const { plan: p, layout: l } = now.current;
    const box = drawing(p, l);
    const first = p.nodes.find((n) => n.type === "input_logs") ?? p.nodes[0];
    const s = size();
    return box && s.w ? firstView(box, l[first.id] ?? null, s) : null;
  }, [size]);
  const fit = useCallback(
    (ms: number) => {
      const v = opening();
      if (!v) return;
      moved.current = false;
      home.current = null;
      void flow.setViewport(v, ms ? moves(ms) : undefined);
    },
    [flow, opening],
  );
  const [start, setStart] = useState<View | null>(null);
  useLayoutEffect(() => setStart(opening() ?? { x: 0, y: 0, zoom: 1 }), [opening]);
  const fitted = useRef(state.fitSeq);
  useEffect(() => {
    if (fitted.current === state.fitSeq) return;
    fitted.current = state.fitSeq;
    fit(180);
  }, [state.fitSeq, fit]);
  useEffect(() => {
    const frame = root.current?.closest(".work");
    if (!frame) return;
    let last = `${frame.clientWidth} ${frame.clientHeight}`;
    const seen = new ResizeObserver(() => {
      const next = `${frame.clientWidth} ${frame.clientHeight}`;
      if (next === last) return;
      last = next;
      if (!moved.current && !home.current) fit(0);
    });
    seen.observe(frame);
    return () => seen.disconnect();
  }, [fit]);
  // The settings take the right of the canvas. A block they would cover is brought into
  // sight; when they close, the diagram goes back, unless it was moved in between.
  useEffect(() => {
    const at = flow.getViewport();
    if (paneOpen) {
      const p = selected && now.current.layout[selected];
      if (!p) return;
      const to = reveal(at, p, size());
      if (to === at) return;
      home.current = { from: home.current && sameView(at, home.current.to) ? home.current.from : at, to };
      void flow.setViewport(to, moves());
    } else if (home.current) {
      if (sameView(at, home.current.to)) void flow.setViewport(home.current.from, moves());
      home.current = null;
    }
  }, [paneOpen, selected, flow, size]);

  // The wheel moves a diagram that does not fit, then the page around it: the builder sits in
  // a page people scroll. With Ctrl or Cmd, or a pinch, it zooms (React Flow).
  const area = useRef<Rect | null>(null);
  area.current = useMemo(() => drawing(plan, live), [plan, live]);
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      const box = area.current;
      if (!box || e.ctrlKey || e.metaKey) return;
      const v = flow.getViewport();
      const s = { w: el.clientWidth, h: el.clientHeight };
      const step = e.deltaMode === 1 ? 20 : 1;
      const dx = wheelRoom(box.x * v.zoom + v.x, box.w * v.zoom, s.w, (e.shiftKey && !e.deltaX ? e.deltaY : e.deltaX) * step);
      const dy = wheelRoom(box.y * v.zoom + v.y, box.h * v.zoom, s.h, (e.shiftKey ? 0 : e.deltaY) * step);
      if (!dx && !dy) return;
      e.preventDefault();
      moved.current = true;
      void flow.setViewport({ x: v.x - dx, y: v.y - dy, zoom: v.zoom });
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [flow]);

  // ---- edits ----
  // Selection is ours, and it happens on a click only (onNodeClick): pressing a block to
  // drag it must not open its settings. React Flow's own select changes are dropped.
  const onNodesChange = useCallback(
    (changes: NodeChange<FlowNode>[]) => {
      const kept = changes.filter((c) => c.type !== "select" && !(ro && c.type === "remove"));
      setNodes((ns) => applyNodeChanges(kept, ns));
      const removed = kept.filter((c) => c.type === "remove").map((c) => c.id);
      if (removed.length) dispatch({ type: "update", f: (p) => deleteNodes(p, removed) });
      const to: State["layout"] = {};
      for (const c of kept) if (c.type === "position" && c.position && c.dragging === false) to[c.id] = c.position;
      if (Object.keys(to).length) dispatch({ type: "moveNodes", layout: to });
    },
    [dispatch, ro],
  );
  const onEdgesChange = useCallback(
    (changes: EdgeChange[]) => {
      if (ro) return;
      for (const c of changes) if (c.type === "select") setSelectedEdge((was) => (c.selected ? c.id : was === c.id ? null : was));
      const removed = changes.filter((c) => c.type === "remove");
      if (!removed.length) return;
      const gone = removed.map((c) => derived.edges.find((x) => x.id === c.id)).filter((e) => e?.targetHandle) as {
        target: string;
        targetHandle: string;
      }[];
      dispatch({ type: "update", f: (p) => gone.reduce((q, e) => disconnect(q, e.target, e.targetHandle), p) });
    },
    [dispatch, derived.edges, ro],
  );
  const onConnect = useCallback(
    (c: Connection) => {
      const r = connect(plan, c);
      if (!r.ok) dispatch({ type: "toast", text: refusal(r.message, plan, c.source, c.target), kind: "error" });
      else {
        dispatch({ type: "setPlan", plan: r.plan });
        const title = (id: string) => plan.nodes.find((n) => n.id === id)?.title || id;
        if (r.note) dispatch({ type: "toast", text: `"${title(c.target)}" now reads "${title(c.source)}" on that input.` });
      }
    },
    [dispatch, plan],
  );
  const onDrop = useCallback(
    (e: DragEvent) => {
      const t = e.dataTransfer.getData(BLOCK_DRAG) as BlockKind;
      if (ro || !OFFERED.includes(t)) return;
      e.preventDefault();
      if (cannotAdd(plan, t)) return;
      placeBlock(plan, layout, dispatch, t, flow.screenToFlowPosition({ x: e.clientX, y: e.clientY }));
    },
    [plan, layout, dispatch, flow, ro],
  );
  // Enter or Space on a block opens its settings; Escape leaves them.
  const onKeyDown = (e: KeyboardEvent) => {
    const id = (e.target as Element).classList.contains("react-flow__node") && (e.target as HTMLElement).dataset.id;
    if (!id) return;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onOpen(id);
    } else if (!ro && (e.key === "Delete" || e.key === "Backspace")) {
      // The block with the focus, not the one whose settings are open (React Flow's choice).
      e.preventDefault();
      e.stopPropagation();
      dispatch({ type: "update", f: (p) => deleteNodes(p, [id]) });
    } else if (e.key === "Escape") dispatch({ type: "select", id: null });
  };
  const zoom = (by: number) => {
    const v = flow.getViewport();
    const s = size();
    const z = Math.min(1.6, Math.max(0.3, Math.round((v.zoom + by) * 10) / 10));
    moved.current = true;
    const k = z / v.zoom;
    void flow.setViewport({ x: s.w / 2 - (s.w / 2 - v.x) * k, y: s.h / 2 - (s.h / 2 - v.y) * k, zoom: z }, moves(120));
  };

  return (
    <div
      className="canvas"
      onDragOver={(e) => {
        if (!ro && e.dataTransfer.types.includes(BLOCK_DRAG)) {
          e.preventDefault();
          e.dataTransfer.dropEffect = "copy";
        }
      }}
      onDrop={onDrop}
      onKeyDownCapture={onKeyDown}
    >
      <NewBlock plan={plan} layout={layout} dispatch={dispatch} />
      <div className={`flow${ro ? " flow--read" : ""}`} ref={root}>
        {start && (
          <Blocks.Provider value={blocks}>
            <ReactFlow
              aria-label="The plan as a diagram"
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              edgeTypes={edgeTypes}
              defaultViewport={start}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              onConnectStart={(_, p) => setFrom(p)}
              onConnectEnd={() => setFrom(null)}
              connectionLineType={ConnectionLineType.SmoothStep}
              isValidConnection={(c) => c.source !== c.target}
              onNodeClick={(_, n) => dispatch({ type: "select", id: n.id })}
              onPaneClick={() => dispatch({ type: "select", id: null })}
              onMoveStart={(e) => {
                if (e) moved.current = true;
              }}
              selectNodesOnDrag={false}
              nodesDraggable={!ro}
              nodesConnectable={!ro}
              edgesFocusable={!ro}
              elementsSelectable={!ro}
              deleteKeyCode={ro ? null : ["Backspace", "Delete"]}
              multiSelectionKeyCode={null}
              selectionKeyCode={null}
              zoomOnScroll={false}
              zoomOnDoubleClick={false}
              preventScrolling={false}
              minZoom={0.3}
              maxZoom={1.6}
              ariaLabelConfig={{
                "node.a11yDescription.default": ro
                  ? "Press Enter to read the settings of this block."
                  : "Press Enter to open the settings of this block, Delete to delete it.",
                "edge.a11yDescription.default": "Press Enter to choose this connection, then Delete to remove it.",
              }}
              proOptions={{ hideAttribution: true }}
            >
              {region && (
                <ViewportPortal>
                  <BoxRegion region={region} blocks={[...blocks.values()]} />
                </ViewportPortal>
              )}
            </ReactFlow>
          </Blocks.Provider>
        )}
        {!plan.nodes.length && !ro && (
          <div className="blank">
            <p className="blank-lead">No blocks yet</p>
            <p>A plan starts with the logs it reads, asks the auditor LLM about them, and names what the box releases.</p>
            <button
              type="button"
              className="btn btn--ghost"
              onClick={() => {
                const next = starterPlan(plan);
                dispatch({ type: "setPlan", plan: next, layout: autoLayout(next), select: null });
                dispatch({ type: "relayout", layout: autoLayout(next) });
              }}
            >
              Add Log Source, Auditor LLM and Report
            </button>
          </div>
        )}
        <div className="views" role="group" aria-label="View of the diagram">
          <button type="button" className="icon-btn" aria-label="Zoom out" title="Zoom out" onClick={() => zoom(-0.1)}>
            <Icon name="minus" />
          </button>
          <button type="button" className="icon-btn" aria-label="Zoom in" title="Zoom in" onClick={() => zoom(0.1)}>
            <Icon name="plus" />
          </button>
          <button type="button" className="icon-btn" aria-label="Show the whole plan" title="Show the whole plan" onClick={() => fit(180)}>
            <Icon name="fit" />
          </button>
          {!ro && (
            <button
              type="button"
              className="icon-btn"
              aria-label="Put the blocks in rows"
              title="Put the blocks in rows"
              onClick={() => dispatch({ type: "relayout", layout: autoLayout(plan) })}
            >
              <Icon name="tidy" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
