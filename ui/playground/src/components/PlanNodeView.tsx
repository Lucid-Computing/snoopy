import { Handle, type NodeProps, Position, useUpdateNodeInternals } from "@xyflow/react";
import { memo, useEffect } from "react";
import { detail, told, TYPE_WORDS } from "../plan/describe";
import { type FlowNode, NEW_INPUT } from "../plan/graph";
import { accepts, INPUT_RULES } from "../plan/ports";
import { isQuery } from "../plan/query";
import type { PortType } from "../plan/types";
import { useReadOnly } from "./fields";
import { Glyph } from "./icons";
import { BLOCK_META, kindOf } from "./nodeMeta";

const says = (type: PortType | "Report" | null) => (type && type !== "Report" ? TYPE_WORDS[type] : "nothing known");

/**
 * One block per node: its glyph, its title and one line that starts with its kind. The plan
 * flows top to bottom: inputs are ports on the top edge, the output is a port on the bottom
 * edge. Fixed size (layout.ts).
 */
function PlanNodeView({ id, data, selected }: NodeProps<FlowNode>) {
  const ro = useReadOnly();
  const n = data.node;
  const kind = kindOf(n);
  const meta = BLOCK_META[kind];
  const rule = INPUT_RULES[n.type];
  const { inputs, output } = data.io;
  // A fresh block is unfinished (nothing connected yet); only a real mistake is an error.
  const wrong = data.issues.find((i) => i.severity === "error" && i.kind !== "incomplete");
  const todo = data.issues.find((i) => i.kind === "incomplete");
  const plan = { nodes: [n] } as Parameters<typeof told>[1];
  const line = wrong
    ? told(wrong, plan).text
    : todo
      ? `Not finished: ${told(todo, plan).text.replace(/^./, (c) => c.toLowerCase())}`
      : `${meta.label}, ${detail(n)}`;

  const ports = [
    ...(data.swapped ? [...inputs].reverse() : inputs).map((i) => {
      const bad = i.type !== null && !accepts(n.type, i.type);
      const name = n.type === "combine_logs" ? i.name.toUpperCase() : i.name;
      return {
        id: i.name,
        bad,
        title: i.ref
          ? bad
            ? `${meta.label} does not read ${says(i.type)}`
            : `${name}: reads ${says(i.type)}`
          : `${name}: not connected`,
      };
    }),
    // Code and LLM blocks may read several blocks, so they keep a spare port to drop a new
    // connection on. A Query block reads one: once connected it shows one port.
    ...(!ro && rule.kind === "dynamic" && !(isQuery(n) && inputs.length > 0)
      ? [{ id: NEW_INPUT, bad: false, title: "Drop a connection here to add an input" }]
      : []),
  ];
  // React Flow caches handle positions per node; re-measure when the ports or their order change.
  const updateInternals = useUpdateNodeInternals();
  const handleKey = `${ports.map((p) => p.id).join(",")}|${output?.name ?? ""}`;
  useEffect(() => updateInternals(id), [id, handleKey, updateInternals]);

  // The spare port stands at the end, so a block's one connection still comes in at its middle.
  const wired = ports.filter((h) => h.id !== NEW_INPUT).length;
  const at = (k: number) => (ports[k].id === NEW_INPUT && wired ? "90%" : `${((k + 1) / ((wired || 1) + 1)) * 100}%`);
  return (
    <div
      className={`pn${selected ? " is-selected" : ""}${wrong ? " has-error" : todo ? " is-unfinished" : ""}${data.look ? ` is-${data.look}` : ""}`}
      title={`${n.title || n.id}\n${line}`}
    >
      {rule.kind !== "none" &&
        ports.map((h, k) => (
          <Handle
            key={h.id}
            type="target"
            position={Position.Top}
            id={h.id}
            title={h.title}
            isConnectable={!ro}
            className={`pn-handle${h.id === NEW_INPUT ? " pn-handle--new" : ""}${h.bad ? " is-bad" : ""}`}
            style={{ left: at(k) }}
          />
        ))}
      {/* AND and OR read two inputs: which is which shows when the block is looked at. */}
      {n.type === "combine_logs" &&
        ports.map((h, k) => (
          <span key={h.id} className="pn-port" aria-hidden="true" style={{ left: at(k) }}>
            {h.id.toUpperCase()}
          </span>
        ))}
      <span className="tile">
        <Glyph kind={kind} />
      </span>
      <span className="pn-text">
        <span className="pn-title">{n.title || n.id}</span>
        <span className={`pn-line${wrong ? " is-bad" : ""}`}>{line}</span>
      </span>
      {output && output.type !== "Report" && (
        <Handle
          type="source"
          position={Position.Bottom}
          id={output.name}
          isConnectable={!ro}
          className="pn-handle"
          title={`Hands on ${says(output.type)}`}
        />
      )}
    </div>
  );
}

export default memo(PlanNodeView);
