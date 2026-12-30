import { useReactFlow } from "@xyflow/react";
import type { Dispatch } from "react";
import { freeSpot, NODE_H, NODE_W } from "../plan/layout";
import { addCombine, addNode, cannotAdd } from "../plan/ops";
import { addQuery } from "../plan/query";
import type { Plan } from "../plan/types";
import type { Action, State } from "../state/store";
import { useReadOnly } from "./fields";
import { Glyph } from "./icons";
import { BLOCK_META, type BlockKind } from "./nodeMeta";

/** dataTransfer type for a block kind dragged from the row onto the diagram. */
export const BLOCK_DRAG = "application/x-aiab-block";

/**
 * The kinds on the row, in the order a plan usually runs them. "classifier" is the Auditor
 * LLM entry: it adds the block in label mode, and the block's settings switch it to a free
 * prompt (a run_llm node).
 */
export const MAIN: BlockKind[] = ["input_logs", "query", "classifier", "and", "or", "final_report"];

/**
 * Kinds a person may still add but the row does not show first. Empty: Filter, Code and the
 * Records report left the row (a plan that holds one still loads and edits as before).
 */
export const DEPRECATED: BlockKind[] = [];

/** Every kind a person adds by hand: the diagram accepts a drop of any of these. */
export const OFFERED: BlockKind[] = [...MAIN, ...DEPRECATED];

/** Add a block of `type` centred on `at` (flow coordinates), moved down until it keeps clear of every other block. */
export function placeBlock(
  plan: Plan,
  layout: State["layout"],
  dispatch: Dispatch<Action>,
  type: BlockKind,
  at: { x: number; y: number },
) {
  const { plan: next, id } =
    type === "query"
      ? addQuery(plan)
      : type === "and" || type === "or"
        ? addCombine(plan, type)
        : addNode(plan, type);
  const p = freeSpot({ x: at.x - NODE_W / 2, y: at.y - NODE_H / 2 }, Object.values(layout));
  dispatch({ type: "setPlan", plan: next, layout: { ...layout, [id]: p }, select: id });
}

/** The row of blocks over the diagram: one button per kind. Click adds one near the centre; drag places it. */
export default function NewBlock({
  plan,
  layout,
  dispatch,
}: {
  plan: Plan;
  layout: State["layout"];
  dispatch: Dispatch<Action>;
}) {
  const flow = useReactFlow();
  if (useReadOnly()) return null;

  const addAtCentre = (type: BlockKind, el: HTMLElement) => {
    const r = el.closest(".canvas")?.getBoundingClientRect();
    const c = r ? flow.screenToFlowPosition({ x: r.left + r.width / 2, y: r.top + r.height / 2 }) : { x: 0, y: 0 };
    placeBlock(plan, layout, dispatch, type, c);
  };

  const item = (t: BlockKind) => {
    const blocked = cannotAdd(plan, t);
    return (
      <button
        key={t}
        className="newblock-item"
        title={blocked ?? undefined}
        aria-label={`Add ${BLOCK_META[t].label}`}
        aria-disabled={blocked !== null}
        draggable={blocked === null}
        onDragStart={(e) => {
          e.dataTransfer.setData(BLOCK_DRAG, t);
          e.dataTransfer.effectAllowed = "copy";
        }}
        onClick={(e) => blocked === null && addAtCentre(t, e.currentTarget)}
      >
        <Glyph kind={t} />
        {BLOCK_META[t].label}
      </button>
    );
  };

  return (
    <div className="newblock" role="toolbar" aria-label="Add a block">
      <span className="newblock-name" aria-hidden="true">
        Add a block
      </span>
      {OFFERED.map(item)}
    </div>
  );
}
