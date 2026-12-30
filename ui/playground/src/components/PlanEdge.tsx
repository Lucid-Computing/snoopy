import { BaseEdge, EdgeLabelRenderer, type EdgeProps } from "@xyflow/react";
import { createContext, memo, useContext } from "react";
import type { FlowEdge } from "../plan/graph";
import { middle, pathOf, type Rect, route } from "../plan/view";
import { Icon } from "./icons";

/** Where every block is now, by id: a connection goes around the ones it does not join. */
export const Blocks = createContext<Map<string, Rect>>(new Map());

/** React Flow ends a line at the edge of a port's target, 20 px across (styles.css); the dot is in its middle. */
const TO_DOT = 10;

/** A connection: down, across, down, with round corners. A chosen one shows how to remove it. */
function PlanEdge({ source, target, sourceX, sourceY, targetX, targetY, selected, data }: EdgeProps<FlowEdge>) {
  const blocks = useContext(Blocks);
  const others = [...blocks].filter(([id]) => id !== source && id !== target).map(([, r]) => r);
  const corners = route({ x: sourceX, y: sourceY - TO_DOT }, { x: targetX, y: targetY + TO_DOT }, others);
  const at = middle(corners);
  return (
    <>
      <BaseEdge path={pathOf(corners)} interactionWidth={20} />
      {selected && data?.onRemove && (
        <EdgeLabelRenderer>
          <button
            type="button"
            className="icon-btn edge-x nodrag nopan"
            style={{ transform: `translate(-50%, -50%) translate(${at.x}px, ${at.y}px)` }}
            aria-label="Remove this connection"
            title="Remove this connection"
            onClick={data.onRemove}
          >
            <Icon name="close" />
          </button>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

export default memo(PlanEdge);
