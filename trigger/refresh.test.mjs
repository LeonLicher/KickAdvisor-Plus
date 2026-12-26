import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import test from "node:test";
import { refresh } from "./functions/refresh.mjs";

const config = {
  REPORT_TRIGGER_KEY: "x".repeat(64),
  REPORT_REPOSITORY: "example/fork",
  REPORT_GITHUB_TOKEN: "fake",
};

function ticket(id = "a", expires = Math.floor(Date.now() / 1000) + 3600) {
  const payload = expires + "." + id.repeat(32);
  return payload + "." + createHmac("sha256", config.REPORT_TRIGGER_KEY).update(payload).digest("hex");
}

function fixture(dispatch = async () => new Response(null, { status: 204 })) {
  let state = null;
  const calls = [];
  const store = {
    async getWithMetadata() { return structuredClone(state); },
    async setJSON(key, data, condition) {
      if (state ? state.etag !== condition.onlyIfMatch : !condition.onlyIfNew) {
        return { modified: false };
      }
      state = { data, etag: String(data.length) };
      return { modified: true };
    },
  };
  async function post(body) {
    const request = new Request("https://example.org/", { method: "POST", body });
    const result = await refresh(request, config, () => store, (url, options) => {
      calls.push({ url, options });
      return dispatch();
    });
    return result.status;
  }
  return { calls, post };
}

test("a double click dispatches exactly one full report on main", async () => {
  const { calls, post } = fixture();
  const link = ticket();
  assert.deepEqual((await Promise.all([post(link), post(link)])).sort(), [202, 409]);
  assert.equal(await post(link), 409);
  assert.equal(calls.length, 1);
  const { url, options } = calls[0];
  assert.equal(url, "https://api.github.com/repos/example/fork/actions/workflows/actions.yml/dispatches");
  assert.equal(options.headers.Authorization, "Bearer fake");
  assert.equal(options.method, "POST");
  assert.deepEqual(JSON.parse(options.body), { ref: "main", inputs: { budgets_only: false } });
});

test("previews, invalid signatures and expired links do not dispatch", async () => {
  const { calls, post } = fixture();
  assert.equal((await refresh(new Request("https://example.org/"), config)).status, 405);
  assert.equal(await post("invalid"), 403);
  assert.equal(await post(ticket().replace("aaaa", "bbbb")), 403);
  assert.equal(await post(ticket("a", 1700000000)), 410);
  assert.equal(calls.length, 0);
});

test("limits the number of reports per hour even with unique tickets", async () => {
  const { calls, post } = fixture();
  for (const id of ["a", "b", "c"]) assert.equal(await post(ticket(id)), 202);
  assert.equal(await post(ticket("d")), 429);
  assert.equal(calls.length, 3);
});

test("never claims success or repeats an ambiguous dispatch", async () => {
  const { post } = fixture(async () => { throw new Error("timeout"); });
  const link = ticket();
  assert.equal(await post(link), 503);
  assert.equal(await post(link), 409);
  const denied = fixture(async () => new Response(null, { status: 403 }));
  assert.equal(await denied.post(link), 502);
});
