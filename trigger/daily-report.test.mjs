import assert from "node:assert/strict";
import test from "node:test";
import { config, scheduleReport } from "./functions/daily-report.mjs";

const env = { REPORT_SCHEDULER: "netlify", REPORT_REPOSITORY: "example/fork", REPORT_GITHUB_TOKEN: "fake" };

test("dispatch one full report at 22:07 Berlin, including both clock changes", async () => {
  assert.equal(config.schedule, "7 20,21 * * *");
  const days = new Set();
  const openStore = () => ({
    async setJSON(day, data, options) {
      assert.equal(options.onlyIfNew, true);
      if (days.has(day)) return { modified: false };
      days.add(day);
      return { modified: true };
    },
  });
  for (const [date, hour] of [["2026-03-28", 21], ["2026-03-29", 20],
                               ["2026-10-24", 20], ["2026-10-25", 21]]) {
    const calls = [];
    for (const slot of [20, 20, 21, 21]) {
      await scheduleReport(new Date(date + "T" + slot + ":07:02Z"), env, openStore, async (url, options) => {
        assert.equal(url, "https://api.github.com/repos/example/fork/actions/workflows/actions.yml/dispatches");
        assert.deepEqual(JSON.parse(options.body), { ref: "main", inputs: { budgets_only: false } });
        calls.push(slot);
        return { ok: true };
      });
    }
    assert.deepEqual(calls, [hour]);
  }
});

test("forks only dispatch through Netlify when explicitly enabled", async () => {
  await scheduleReport(new Date("2026-12-29T21:07:00Z"), {}, assert.fail, assert.fail);
});
