const BASE = import.meta.env.VITE_API_URL || "http://localhost:3000";

async function call(method, path, body) {
  const res = await fetch(BASE + path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

export const api = {
  state: () => call("GET", "/state"),
  seed: () => call("POST", "/seed"),
  ingest: (message, collection_point) => call("POST", "/ingest", { message, collection_point }),
  addBundle: (b) => call("POST", "/bundles", b),
  addNeed: (n) => call("POST", "/needs", n),
  updateNeed: (id, requested) => call("PATCH", `/needs/${id}`, { requested }),
  claim: (id, need_id, volunteer) => call("POST", `/bundles/${id}/claim`, { need_id, volunteer }),
  release: (id, volunteer) => call("POST", `/bundles/${id}/release`, { volunteer }),
  deliver: (id, volunteer) => call("POST", `/bundles/${id}/deliver`, { volunteer }),
};
