/**
 * The icons of the builder: the strokes of the pages (ui/server/templates/_icons.html, 24 px
 * grid, drawn at 16 px) for acts, and one solid glyph per block kind. An act's button carries
 * its name in aria-label; a glyph stands beside the kind in words. Both are decoration.
 */
import type { BlockKind } from "./nodeMeta";

const PATHS = {
  right: ["m9 6 6 6-6 6"],
  back: ["M19 12H5", "m11 6-6 6 6 6"],
  search: ["M18 11a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z", "m20 20-3.9-3.9"],
  close: ["M6 6l12 12M18 6 6 18"],
  plus: ["M12 5v14M5 12h14"],
  minus: ["M5 12h14"],
  undo: ["M9 14 4 9l5-5", "M4 9h10a6 6 0 0 1 0 12h-3"],
  redo: ["m15 14 5-5-5-5", "M20 9H10a6 6 0 0 0 0 12h3"],
  trash: ["M4 7h16", "M9 7V4h6v3", "m6 7 1 13h10l1-13", "M10 11v5M14 11v5"],
  /** The whole diagram in the window. */
  fit: ["M4 9V4h5", "M15 4h5v5", "M20 15v5h-5", "M9 20H4v-5"],
  /** Blocks put back in rows. */
  tidy: ["M9 4h6v5H9z", "M3 15h6v5H3z", "M15 15h6v5h-6z", "M12 9v3M6 15v-3h12v3"],
  alert: ["M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z", "M12 7.5v5", "M12 16h.01"],
} as const;
export type IconName = keyof typeof PATHS | "more";

export function Icon({ name, className }: { name: IconName; className?: string }) {
  return (
    <svg className={`icon${className ? ` ${className}` : ""}`} viewBox="0 0 24 24" aria-hidden="true">
      {name === "more" ? (
        <path d="M5 12h.01M12 12h.01M19 12h.01" strokeWidth="3" />
      ) : (
        PATHS[name].map((d) => <path key={d} d={d} />)
      )}
    </svg>
  );
}

const TRIANGLE = "M12 4 21 20H3z";
const GLYPHS: Record<BlockKind, string> = {
  input_logs: "M4 4h16v16H4z",
  filter_logs: "M3 4h18l-7 9v7h-4v-7z",
  query: "M4 5h16v5H4zM4 14h16v5H4z",
  classifier: TRIANGLE,
  // One block in two modes, one glyph.
  run_llm: TRIANGLE,
  run_python: "M12 3l9 9-9 9-9-9z",
  and: "M4 20h5V9h6v11h5V4H4z",
  or: "M4 4h5v11h6V4h5v16H4z",
  combine_logs: "M4 4h5v11h6V4h5v16H4z",
  final_report: "M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0z",
  // A page with a folded corner: this report can hold records.
  records_report: "M5 3h9l5 5v13H5z",
};

export function Glyph({ kind }: { kind: BlockKind }) {
  return (
    <svg className="glyph" width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d={GLYPHS[kind]} />
    </svg>
  );
}
