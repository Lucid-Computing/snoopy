/**
 * Which sessions the agreement reads: the ones ticked, and none to begin with. A run can send
 * only so much, so the picker shows each session's size and the total against that limit, and
 * takes no tick that would pass it. The list comes from the agreement UI by metadata only;
 * without a server (the standalone playground) the ids are typed one per line. Ticking has
 * three layers: all, the sessions of the page shown (50 a page), and one session
 * (plan/sessionPick.ts).
 */
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { AGREEMENT } from "../agreement";
import { count, sessionCells } from "../plan/describe";
import { allTicked, fits, pageCount, pageOf, sizeText, type Ticked, toggleMany, toggleOne, total } from "../plan/sessionPick";
import { keptSessions, refreshSessions, type SessionList, type SessionRow } from "../sessions";
import { Field, Group, LinesInput, Segmented, useReadOnly, Value } from "./fields";
import { Icon } from "./icons";
import { SOURCE_OPTIONS, sourceLabel } from "./nodeMeta";

/** Rows shown before "Show all": the settings under the list stay within reach. */
const SHORT = 10;

export function SessionPicker({
  source,
  value,
  onChange,
}: {
  source: string;
  value: string[];
  onChange: (sessions: string[]) => void;
}) {
  const ro = useReadOnly();
  // Every log source's sessions, so a session ticked in one source stays among the chosen
  // ones (with its title) after the pane moves to another source. The lists fetched last time
  // show at once; fresh ones are fetched behind them and replace them only if they differ.
  const [lists, setLists] = useState<Record<string, SessionList> | null>(() => {
    const known = SOURCE_OPTIONS.map((o) => [o.id, keptSessions(o.id)] as const);
    return known.every(([, list]) => list) ? (Object.fromEntries(known) as Record<string, SessionList>) : null;
  });
  const [q, setQ] = useState("");
  // How many sessions the last Select all or Select this page left out for their size.
  const [left, setLeft] = useState(0);
  const [page, setPage] = useState(0);
  const [show, setShow] = useState<"all" | "chosen">("all");
  const [long, setLong] = useState(false);
  useEffect(() => {
    let live = true;
    if (!AGREEMENT) return;
    Promise.all(SOURCE_OPTIONS.map(async (o) => [o.id, await refreshSessions(o.id)] as const)).then((pairs) => {
      if (!live) return;
      setLists((shown) =>
        shown && pairs.length === Object.keys(shown).length && pairs.every(([id, list]) => shown[id] === list)
          ? shown
          : Object.fromEntries(pairs),
      );
    });
    return () => {
      live = false;
    };
  }, []);
  const where = useMemo(() => {
    const m = new Map<string, SessionRow & { source: string }>();
    for (const [id, list] of Object.entries(lists ?? {})) for (const r of list.sessions) if (!m.has(r.id) || id === source) m.set(r.id, { ...r, source: id });
    return m;
  }, [lists, source]);
  // The most a run can send, in bytes, as the server says; null when it sets no limit.
  const limit = Object.values(lists ?? {}).reduce<number | null>((n, list) => list.limit ?? n, null);
  useEffect(() => setLeft(0), [source]);
  useEffect(() => setPage(0), [source, q, show]);
  useEffect(() => setLong(false), [source]);

  if (!AGREEMENT)
    return (
      <Field label="Sessions" hint={ro ? undefined : "One session id per line."}>
        <LinesInput value={value} onChange={onChange} />
      </Field>
    );

  const rows = lists ? (lists[source]?.sessions ?? []) : null;
  const chosen = new Set(value);
  const size = (id: string) => where.get(id)?.bytes ?? 0;
  const most = limit === null ? "" : `${Math.round(limit / (1 << 20))} MB`;
  const sum = lists ? `${count(value.length, "session")}, ${sizeText(total(value, size))}` : count(value.length, "session");
  const lost = lists ? value.filter((id) => !where.has(id)) : [];

  if (ro) {
    if (!value.length)
      return (
        <Group label="Sessions">
          <Value>None. A run sends the sessions named here.</Value>
        </Group>
      );
    const shown = long ? value : value.slice(0, SHORT);
    return (
      <Group label="Sessions">
        <p className="val">{sum}</p>
        <Table noun={lists ? nounOf(value.map((id) => where.get(id))) : null}>
          {!lists ? (
            <Waiting rows={shown.length} />
          ) : (
            shown.map((id) => {
              const r = where.get(id);
              return (
                <li key={id} className="sess-row">
                  {r ? <Cells row={r} source={r.source !== source ? sourceLabel(r.source) : undefined} /> : <Lost id={id} />}
                </li>
              );
            })
          )}
        </Table>
        {!long && value.length > SHORT && <More n={value.length} onClick={() => setLong(true)} />}
      </Group>
    );
  }

  const ids = (rows ?? []).map((r) => r.id);
  const needle = q.trim().toLowerCase();
  const listed: (SessionRow & { source?: string })[] =
    show === "chosen" ? value.flatMap((id) => (where.has(id) ? [where.get(id)!] : [])) : (rows ?? []);
  const found = listed.filter((r) => !needle || `${r.title} ${r.who} ${r.id}`.toLowerCase().includes(needle));
  const pages = pageCount(found.length);
  const at = Math.min(page, pages - 1);
  const onPage = pageOf(found, at);
  const pageIds = onPage.map((r) => r.id);
  const visible = long ? onPage : onPage.slice(0, SHORT);
  const take = (next: Ticked) => {
    setLeft(next.left);
    onChange(next.value);
  };
  const picked = SOURCE_OPTIONS.some((o) => o.id === source);
  return (
    <Group label="Sessions" className="sess">
      <p className="sess-sum">
        {value.length && rows && !value.some((id) => !ids.includes(id))
          ? `${value.length} of ${rows.length} selected, ${sizeText(total(value, size))}`
          : `${value.length} selected${value.length && lists ? `, ${sizeText(total(value, size))}` : ""}`}
        {limit !== null && value.length > 0 && ` of ${most}`}
      </p>
      {/* Unticks every session, in every log source: Select all cannot when some did not fit. */}
      {value.length > 0 && (
        <button type="button" className="quiet sess-clear" onClick={() => take({ value: [], left: 0 })}>
          Clear selection
        </button>
      )}
      <Segmented
        label="Sessions listed"
        value={show}
        options={[
          { value: "all", label: rows ? `All ${rows.length}` : "All" },
          { value: "chosen", label: `Selected ${value.length}` },
        ]}
        onChange={setShow}
      />
      {(rows === null || rows.length > 8) && (
        <span className="searchbox">
          <Icon name="search" />
          <input value={q} placeholder="Search sessions" aria-label="Search sessions" onChange={(e) => setQ(e.target.value)} />
        </span>
      )}
      <Table
        noun={nounOf(onPage)}
        first={
          show === "all" && rows && rows.length > 0 ? (
            <label className="sess-all">
              <input type="checkbox" checked={allTicked(value, ids)} onChange={() => take(toggleMany(value, ids, size, limit))} />
              <span>Select all</span>
            </label>
          ) : undefined
        }
      >
        {show === "all" && pages > 1 && (
          <li>
            <label className="sess-row">
              <input type="checkbox" checked={allTicked(value, pageIds)} onChange={() => take(toggleMany(value, pageIds, size, limit))} />
              <span className="sess-page">Select this page, {onPage.length} sessions</span>
            </label>
          </li>
        )}
        {rows === null && <Waiting rows={8} />}
        {rows !== null &&
          visible.map((r) => {
            const full = !chosen.has(r.id) && !fits(value, r.id, size, limit);
            return (
              <li key={r.id}>
                <label className={`sess-row${full ? " is-full" : ""}`}>
                  <input type="checkbox" checked={chosen.has(r.id)} disabled={full} onChange={() => take(toggleOne(value, r.id, size, limit))} />
                  <Cells row={r} source={r.source && r.source !== source ? sourceLabel(r.source) : undefined} />
                  {full && <span className="sess-why">over the {most} a run can send</span>}
                </label>
              </li>
            );
          })}
        {show === "chosen" &&
          at === pages - 1 &&
          lost.map((id) => (
            <li key={id}>
              <label className="sess-row">
                <input type="checkbox" checked onChange={() => take({ value: value.filter((x) => x !== id), left: 0 })} />
                <Lost id={id} />
              </label>
            </li>
          ))}
        {rows !== null && !visible.length && !(show === "chosen" && lost.length) && (
          <li className="sess-none">
            {needle
              ? `No session matches "${q.trim()}".`
              : show === "chosen"
                ? "None. A run sends the sessions ticked here."
                : picked
                  ? "No session here."
                  : "Pick a log source first."}
          </li>
        )}
      </Table>
      {!long && onPage.length > SHORT && <More n={onPage.length} onClick={() => setLong(true)} />}
      {pages > 1 && (
        <p className="sess-pager">
          <button type="button" className="quiet" disabled={at === 0} onClick={() => setPage(at - 1)}>
            Newer sessions
          </button>
          <span>
            Page {at + 1} of {pages}
          </span>
          <button type="button" className="quiet" disabled={at >= pages - 1} onClick={() => setPage(at + 1)}>
            Older sessions
          </button>
        </p>
      )}
      {left > 0 && (
        <span className="f-hint is-bad" role="status">
          {left} not ticked: over the {most} a run can send.
        </span>
      )}
      {lost.length > 0 && show === "all" && (
        <span className="f-hint is-bad">
          {lost.length === 1 ? "1 selected session is" : `${lost.length} selected sessions are`} not in any log source here.
        </span>
      )}
    </Group>
  );
}

const nounOf = (rows: (SessionRow | undefined)[]): string | null => {
  const nouns = new Set(rows.map((r) => r && sessionCells(r).noun).filter(Boolean));
  return nouns.size === 1 ? [...nouns][0]! : nouns.size ? "count" : null;
};

function Table({ noun, first, children }: { noun: string | null; first?: ReactNode; children: ReactNode }) {
  const ro = useReadOnly();
  return (
    <div className={`sess-table${ro ? " sess-table--read" : ""}`}>
      <div className="sess-head">
        {first ?? <span className="sess-all">Session</span>}
        <span>Started (UTC)</span>
        <span className="num sess-n">{noun ? noun.charAt(0).toUpperCase() + noun.slice(1) : ""}</span>
        <span className="num">Size</span>
      </div>
      <ul>{children}</ul>
    </div>
  );
}

function Cells({ row, source }: { row: SessionRow; source?: string }) {
  const c = sessionCells(row);
  return (
    <>
      <span className="sess-name" title={`${row.title}${row.records != null ? `, ${count(row.records, "record")}` : ""}`}>
        {c.name}
        {source && <span className="qq">, {source}</span>}
      </span>
      <span className="sess-when">{c.when}</span>
      <span className="num sess-n">{c.n}</span>
      <span className="num">{sizeText(row.bytes ?? 0)}</span>
    </>
  );
}

const Lost = ({ id }: { id: string }) => (
  <span className="sess-lost">
    <span className="mono">{id}</span> not in any log source here
  </span>
);

const More = ({ n, onClick }: { n: number; onClick: () => void }) => (
  <button type="button" className="quiet" onClick={onClick}>
    Show all {n}
  </button>
);

const Waiting = ({ rows }: { rows: number }) => (
  <>
    {Array.from({ length: rows }, (_, k) => (
      <li key={k} className="sess-row" aria-hidden="true">
        <i className="skel" style={{ width: `${45 + ((k * 17) % 40)}%` }} />
        <i className="skel" />
        <i className="skel sess-n" />
        <i className="skel" />
      </li>
    ))}
    <li className="sr" role="status">
      Loading the sessions
    </li>
  </>
);
