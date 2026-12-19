import React, { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";

const ITEMS = ["blanket", "jacket", "sweater", "shawl"];

export default function App() {
  const [data, setData] = useState({ bundles: [], needs: [] });
  const [volunteer, setVolunteer] = useState(localStorage.getItem("volunteer") || "");
  const [picked, setPicked] = useState(null); // bundle being matched to a shelter
  const [msg, setMsg] = useState(null);

  const refresh = useCallback(async () => {
    try {
      setData(await api.state());
    } catch (e) {
      setMsg({ bad: true, text: e.message });
    }
  }, []);

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 4000); // so two volunteers see each other's claims
    return () => clearInterval(t);
  }, [refresh]);

  async function act(fn, okText) {
    try {
      await fn();
      setMsg({ bad: false, text: okText });
    } catch (e) {
      setMsg({ bad: true, text: e.message });
    }
    setPicked(null);
    refresh();
  }

  function needVolunteer() {
    if (volunteer.trim()) return true;
    setMsg({ bad: true, text: "Enter your name first so claims can be tracked." });
    return false;
  }

  const empty = !data.bundles.length && !data.needs.length;
  const matches = picked ? data.needs.filter((n) => n.item === picked.item && n.remaining >= picked.qty) : [];

  return (
    <div className="page">
      <header>
        <h1>Blanket Run</h1>
        <p>Turn donated warm clothes into deliveries. Claim a bundle, match it to a shelter, deliver it.</p>
        <label className="who">
          Your name
          <input
            value={volunteer}
            onChange={(e) => {
              setVolunteer(e.target.value);
              localStorage.setItem("volunteer", e.target.value);
            }}
            placeholder="e.g. Asha"
          />
        </label>
      </header>

      {msg && (
        <div className={msg.bad ? "banner bad" : "banner ok"} onClick={() => setMsg(null)}>
          {msg.text}
        </div>
      )}

      {empty && (
        <div className="empty">
          Nothing here yet. <button onClick={() => act(api.seed, "Sample data loaded")}>Load sample data</button>
        </div>
      )}

      <div className="cols">
        <section>
          <h2>Collection points</h2>
          {data.bundles.map((b) => (
            <div key={b.id} className={`card ${b.status}`}>
              <div>
                <strong>
                  {b.qty} {b.item}s
                </strong>
                <small>{b.collection_point}</small>
                {b.status !== "available" && (
                  <small>
                    {b.status} by {b.claimed_by}
                  </small>
                )}
              </div>
              {b.status === "available" && (
                <button onClick={() => needVolunteer() && setPicked(b)}>Claim</button>
              )}
              {b.status === "claimed" && b.claimed_by === volunteer.trim() && (
                <div className="row">
                  <button onClick={() => act(() => api.deliver(b.id, volunteer), "Marked delivered")}>
                    Delivered
                  </button>
                  <button className="ghost" onClick={() => act(() => api.release(b.id, volunteer), "Released")}>
                    Release
                  </button>
                </div>
              )}
            </div>
          ))}
          <AddBundle onAdd={(b) => act(() => api.addBundle(b), "Bundle added")} />
        </section>

        <section>
          <h2>{picked ? `Send ${picked.qty} ${picked.item}s to...` : "Shelter needs"}</h2>
          {(picked ? matches : data.needs).map((n) => (
            <div key={n.id} className="card">
              <div>
                <strong>{n.shelter}</strong>
                <small>
                  needs {n.remaining} more {n.item}s ({n.reserved} of {n.requested} covered)
                </small>
                <progress max={n.requested} value={n.reserved} />
              </div>
              {picked ? (
                <button onClick={() => act(() => api.claim(picked.id, n.id, volunteer), "Claimed")}>
                  Deliver here
                </button>
              ) : (
                <EditNeed need={n} onSave={(v) => act(() => api.updateNeed(n.id, v), "Request updated")} />
              )}
            </div>
          ))}
          {picked && !matches.length && <p className="hint">No shelter needs {picked.qty} or more {picked.item}s right now.</p>}
          {picked && (
            <button className="ghost" onClick={() => setPicked(null)}>
              Cancel
            </button>
          )}
          {!picked && <AddNeed onAdd={(n) => act(() => api.addNeed(n), "Need added")} />}
        </section>
      </div>
    </div>
  );
}

function EditNeed({ need, onSave }) {
  const [v, setV] = useState(need.requested);
  useEffect(() => setV(need.requested), [need.requested]);
  return (
    <div className="row">
      <input type="number" min="1" value={v} onChange={(e) => setV(Number(e.target.value))} className="narrow" />
      <button className="ghost" onClick={() => onSave(v)}>
        Update
      </button>
    </div>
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
      <input value={point} onChange={(e) => setPoint(e.target.value)} placeholder="Collection point" />
      <select value={item} onChange={(e) => setItem(e.target.value)}>
        {ITEMS.map((i) => (
          <option key={i}>{i}</option>
        ))}
      </select>
      <input type="number" min="1" value={qty} onChange={(e) => setQty(Number(e.target.value))} className="narrow" />
      <button>Add stock</button>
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
      <input value={shelter} onChange={(e) => setShelter(e.target.value)} placeholder="Shelter" />
      <select value={item} onChange={(e) => setItem(e.target.value)}>
        {ITEMS.map((i) => (
          <option key={i}>{i}</option>
        ))}
      </select>
      <input type="number" min="1" value={requested} onChange={(e) => setRequested(Number(e.target.value))} className="narrow" />
      <button>Add request</button>
    </form>
  );
}
