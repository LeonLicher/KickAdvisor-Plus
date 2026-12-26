import { createHmac, timingSafeEqual } from "node:crypto";
import { getStore } from "@netlify/blobs";

const response = (status) => new Response(null, {
  status, headers: { "Cache-Control": "no-store" },
});

// Keep a bounded ledger. A conditional write reserves the link before dispatch,
// even if two browsers open it at the same time.
async function reserve(store, id, expires, now) {
  const previous = await store.getWithMetadata("recent", { type: "json" });
  const recent = (previous?.data ?? []).filter(entry => entry.expires > now);
  if (recent.some(entry => entry.id === id)) return 409;
  // Stop a JS-capable mail scanner from following each newly generated email forever.
  if (recent.filter(entry => entry.used > now - 3600).length >= 3) return 429;
  recent.push({ id, expires, used: now });
  const condition = previous ? { onlyIfMatch: previous.etag } : { onlyIfNew: true };
  const result = await store.setJSON("recent", recent, condition);
  return result.modified ? 0 : 409;
}

export async function refresh(request, env, openStore, dispatch) {
  if (request.method !== "POST") return response(405);
  const { REPORT_TRIGGER_KEY: key, REPORT_REPOSITORY: repo, REPORT_GITHUB_TOKEN: token } = env;
  if (!token || !key || key.length < 32 || !/^[\w-]+\/[\w.-]+$/.test(repo)) return response(503);
  const match = /^(\d{10})\.([0-9a-f]{32})\.([0-9a-f]{64})$/.exec(await request.text());
  if (!match) return response(403);
  const [, expires, id, signature] = match;
  const expected = createHmac("sha256", key).update(expires + "." + id).digest();
  if (!timingSafeEqual(expected, Buffer.from(signature, "hex"))) return response(403);
  const now = Math.floor(Date.now() / 1000);
  if (Number(expires) <= now) return response(410);

  try {
    const error = await reserve(openStore(), id, Number(expires), now);
    if (error) return response(error);
    const url = "https://api.github.com/repos/" + repo + "/actions/workflows/actions.yml/dispatches";
    const result = await dispatch(url, {
      method: "POST",
      redirect: "error",
      headers: {
        Authorization: "Bearer " + token,
        Accept: "application/vnd.github+json",
        "User-Agent": "KickAdvisor-Plus",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: "main", inputs: { budgets_only: false } }),
      signal: AbortSignal.timeout(10000),
    });
    return response(result.ok ? 202 : 502);
  } catch {
    // Keep the reservation on timeout. GitHub may already have accepted the run.
    return response(503);
  }
}

export default request => refresh(request, process.env,
  () => getStore({ name: "report-links", consistency: "strong" }), fetch);
