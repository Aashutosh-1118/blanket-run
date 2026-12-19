import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api.js";

const ICON = { blanket: "🛏️", jacket: "🧥", sweater: "🧶", shawl: "🧣" };
const ITEMS = Object.keys(ICON);
const plural = (n, item) => `${n} ${item}${n === 1 ? "" : "s"}`;
const sum = (arr, f) => arr.reduce((s, x) => s + f(x), 0);
const ORDER = { available: 0, claimed: 1, delivered: 2 };

/* A button that shows a spinner and locks itself while its action runs. */
function Btn({ onClick, children, variant = "primary", small, disabled, busyText }) {
  const [busy, setBusy] = useState(false);
  async function handle(e) {
    if (busy || disabled) return;
    setBusy(true);
    try {
      await onClick(e);
    } finally {
      setBusy(false);
    }
  }
  return (
    <button
      type="button"
      className={`btn ${variant}${small ? " small" : ""}`}
      disabled={disabled || busy}
      onClick={handle}
    >
      {busy && <span className="spin" />}
      {busy && busyText ? busyText : children}
    </button>
  );
}

export default function App() {
  const [data, setData] = useState({ bundles: [], needs: [] });
  const [loaded, setLoaded] = useState(false);
  const [volunteer, setVolunteer] = useState(localStorage.getItem("volunteer") || "");
  const [picked, setPicked] = useState(null);
  const [toast, setToast] = useState(null);
  const timer = useRef();
  const nameRef = useRef();
  const me = volunteer.trim();

  const show = useCallback((text, bad = false) => {
    setToast({ text, bad, id: Date.now() });
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setToast(null), bad ? 5000 : 2800);
  }, []);

  const refresh = useCallback(async () => {
    try {
      setData(await api.state());
      setLoaded(true);
    } catch (e) {
      show("Cannot reach the server. Is the API running?", true);
    }
  }, [show]);

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 4000); // so two volunteers see each other's claims
    return () => clearInterval(t);
  }, [refresh]);

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && setPicked(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  async function run(fn, okText) {
    let ok = true;
    try {
      const out = await fn();
      show(typeof okText === "function" ? okText(out) : okText);
    } catch (e) {
      show(e.message, true);
      ok = false;
    }
    setPicked(null);
    await refresh();
    return ok;
  }

  function startClaim(bundle) {
    if (!me) {
      show("Enter your name at the top first, so everyone can see who claimed what.", true);
      nameRef.current?.focus();
      return;
    }
    setPicked(bundle);
  }

  const { bundles, needs } = data;
  const waiting = sum(bundles.filter((b) => b.status === "available"), (b) => b.qty);
  const onTheWay = sum(bundles.filter((b) => b.status === "claimed"), (b) => b.qty);
  const delivered = sum(bundles.filter((b) => b.status === "delivered"), (b) => b.qty);
  const gap = sum(needs, (n) => n.remaining);

  const points = {};
  bundles.forEach((b) => (points[b.collection_point] ||= []).push(b));
  Object.values(points).forEach((list) => list.sort((a, b) => ORDER[a.status] - ORDER[b.status]));

  const empty = loaded && !bundles.length && !needs.length;

  return (
    <>
      <header className="hero">
        <div className="hero-inner">
          <div>
            <div className="brand">❄️ Blanket Run</div>
            <h1>Get every warm layer to the people who need it tonight.</h1>
            <p>
              Volunteers claim donated bundles, match them to a shelter, and deliver. Nobody double-books a bundle,
              and shelters can change their request any time.
            </p>
          </div>
          <label className="who">
            <span>Volunteering as</span>
            <input
              ref={nameRef}
              value={volunteer}
              onChange={(e) => {
                setVolunteer(e.target.value);
                localStorage.setItem("volunteer", e.target.value);
              }}
              placeholder="Your name"
              maxLength={40}
            />
          </label>
        </div>
      </header>

      <main className="page">
        <div className="stats">
          <Stat label="Waiting at collection points" value={waiting} tone="blue" />
          <Stat label="On the way" value={onTheWay} tone="amber" />
          <Stat label="Delivered" value={delivered} tone="green" />
          <Stat label="Shelters still need" value={gap} tone="red" />
        </div>

        {empty && (
          <div className="empty">
            <div className="empty-icon">🧣</div>
            <h2>No stock or requests yet</h2>
            <p>Add your own below, or load a small sample to see how it works.</p>
            <Btn onClick={() => run(api.seed, "Sample data loaded")} busyText="Loading...">
              Load sample data
            </Btn>
          </div>
        )}

        <div className="cols">
          <section>
            <h2>Collection points</h2>
            <PasteMessage
              onAdd={(msg) =>
                run(
                  () => api.ingest(msg),
                  (r) =>
                    `Added ${r.created.map((b) => plural(b.qty, b.item)).join(" and ")} (read by ${
                      r.engine === "bedrock" ? "Amazon Bedrock" : "local rules"
                    })`
                )
              }
            />
            {Object.entries(points).map(([point, list]) => (
              <div className="group" key={point}>
                <div className="group-title">📍 {point}</div>
                {list.map((b) => (
                  <div key={b.id + b.status} className={`card flash ${b.status}`}>
                    <div className="icon">{ICON[b.item]}</div>
                    <div className="grow">
                      <strong>{plural(b.qty, b.item)}</strong>
                      <StatusLine b={b} needs={needs} />
                      {b.note && <small className="muted">🕔 {b.note}</small>}
                    </div>
                    {b.status === "available" && (
                      <Btn small onClick={() => startClaim(b)}>
                        Claim
                      </Btn>
                    )}
                    {b.status === "claimed" && b.claimed_by === me && (
                      <div className="row">
                        <Btn small onClick={() => run(() => api.deliver(b.id, me), "Marked as delivered")} busyText="Saving">
                          Delivered
                        </Btn>
                        <Btn small variant="ghost" onClick={() => run(() => api.release(b.id, me), "Released back to stock")} busyText="Releasing">
                          Release
                        </Btn>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            ))}
            <AddBundle onAdd={(b) => run(() => api.addBundle(b), "Stock added")} />
          </section>

          <section>
            <h2>Shelter requests</h2>
            {needs.map((n) => (
              <NeedCard key={n.id} n={n} onSave={(v) => run(() => api.updateNeed(n.id, v), "Request updated")} />
            ))}
            <AddNeed onAdd={(n) => run(() => api.addNeed(n), "Request added")} />
          </section>
        </div>
      </main>

      {picked && (
        <div className="overlay" onClick={() => setPicked(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3>
              {ICON[picked.item]} Send {plural(picked.qty, picked.item)} to which shelter?
            </h3>
            <p className="muted">From {picked.collection_point}. Only shelters that asked for {picked.item}s are listed.</p>
            {needs.filter((n) => n.item === picked.item).map((n) => {
              const ok = n.remaining >= picked.qty;
              return (
                <div key={n.id} className="card">
                  <div className="grow">
                    <strong>{n.shelter}</strong>
                    <small className="muted">
                      {ok ? `Needs ${plural(n.remaining, n.item)} more` : `Needs only ${plural(n.remaining, n.item)} more, too few for this bundle`}
                    </small>
                  </div>
                  <Btn small disabled={!ok} onClick={() => run(() => api.claim(picked.id, n.id, me), "Claimed. Head over!")} busyText="Claiming">
                    Deliver here
                  </Btn>
                </div>
              );
            })}
            {!needs.some((n) => n.item === picked.item) && (
              <p className="muted">No shelter has asked for {picked.item}s yet. Add a request on the right first.</p>
            )}
            <Btn variant="ghost" onClick={() => setPicked(null)}>
              Cancel
            </Btn>
          </div>
        </div>
      )}

      {toast && (
        <div key={toast.id} className={`toast ${toast.bad ? "bad" : "ok"}`} onClick={() => setToast(null)}>
          {toast.bad ? "⚠️ " : "✅ "}
          {toast.text}
        </div>
      )}
    </>
  );
}

function Stat({ label, value, tone }) {
  return (
    <div className={`stat ${tone}`}>
      <div className="num">{value}</div>
      <div>{label}</div>
    </div>
  );
}

function StatusLine({ b, needs }) {
  if (b.status === "available") return <span className="chip blue">Available</span>;
  const shelter = needs.find((n) => n.id === b.need_id)?.shelter;
  if (b.status === "claimed")
    return (
      <span className="chip amber">
        {b.claimed_by} is taking this{shelter ? ` to ${shelter}` : ""}
      </span>
    );
  return <span className="chip green">Delivered{shelter ? ` to ${shelter}` : ""}</span>;
}

function NeedCard({ n, onSave }) {
  const [edit, setEdit] = useState(false);
  const [v, setV] = useState(n.requested);
  useEffect(() => setV(n.requested), [n.requested]);
  const pct = Math.round((n.reserved / n.requested) * 100);
  const covered = n.remaining === 0;
  return (
    <div className="card need flash" key={n.id}>
      <div className="icon">{ICON[n.item]}</div>
      <div className="grow">
        <div className="need-head">
          <strong>{n.shelter}</strong>
          {covered ? <span className="chip green">Covered</span> : pct < 34 ? <span className="chip red">Urgent</span> : <span className="chip amber">In progress</span>}
        </div>
        <small className="muted">
          {covered ? `All ${plural(n.requested, n.item)} covered` : `Needs ${plural(n.remaining, n.item)} more`} · {n.reserved} of {n.requested} lined up
        </small>
        <div className="bar">
          <div className={`fill ${covered ? "green" : ""}`} style={{ width: `${pct}%` }} />
        </div>
        {edit && (
          <div className="row edit">
            <button className="step" onClick={() => setV(Math.max(1, v - 1))}>−</button>
            <input type="number" min="1" value={v} onChange={(e) => setV(Number(e.target.value))} />
            <button className="step" onClick={() => setV(v + 1)}>+</button>
            <Btn small onClick={async () => { await onSave(v); setEdit(false); }} busyText="Saving">
              Save
            </Btn>
          </div>
        )}
      </div>
      {!edit && (
        <Btn small variant="ghost" onClick={() => setEdit(true)}>
          Change request
        </Btn>
      )}
    </div>
  );
}

function PasteMessage({ onAdd }) {
  const [msg, setMsg] = useState("");
  return (
    <div className="paste">
      <div className="add-title">Got a WhatsApp donation message? Paste it here</div>
      <textarea
        value={msg}
        onChange={(e) => setMsg(e.target.value)}
        rows={2}
        placeholder="5 kambal aur 2 jacket hain, Arera Colony, shaam 5 baje ke baad"
      />
      <Btn
        small
        disabled={!msg.trim()}
        busyText="Reading..."
        onClick={async () => {
          if (await onAdd(msg)) setMsg("");
        }}
      >
        Add from message
      </Btn>
    </div>
  );
}

function ItemPicker({ value, onChange }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)}>
      {ITEMS.map((i) => (
        <option key={i} value={i}>
          {ICON[i]} {i}
        </option>
      ))}
    </select>
  );
}

function AddBundle({ onAdd }) {
  const [point, setPoint] = useState("");
  const [item, setItem] = useState("blanket");
  const [qty, setQty] = useState(1);
  return (
    <form
      className="add"
      onSubmit={(e) => {
        e.preventDefault();
        onAdd({ collection_point: point, item, qty });
        setPoint("");
      }}
    >
      <div className="add-title">Add stock</div>
      <input value={point} onChange={(e) => setPoint(e.target.value)} placeholder="Where is it? e.g. Arera Colony Hall" />
      <ItemPicker value={item} onChange={setItem} />
      <input type="number" min="1" value={qty} onChange={(e) => setQty(Number(e.target.value))} className="narrow" />
      <button className="btn primary small">Add</button>
    </form>
  );
}

function AddNeed({ onAdd }) {
  const [shelter, setShelter] = useState("");
  const [item, setItem] = useState("blanket");
  const [requested, setRequested] = useState(1);
  return (
    <form
      className="add"
      onSubmit={(e) => {
        e.preventDefault();
        onAdd({ shelter, item, requested });
        setShelter("");
      }}
    >
      <div className="add-title">Add a shelter request</div>
      <input value={shelter} onChange={(e) => setShelter(e.target.value)} placeholder="Shelter name" />
      <ItemPicker value={item} onChange={setItem} />
      <input type="number" min="1" value={requested} onChange={(e) => setRequested(Number(e.target.value))} className="narrow" />
      <button className="btn primary small">Add</button>
    </form>
  );
}
