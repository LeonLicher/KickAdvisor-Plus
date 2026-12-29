import { getStore } from "@netlify/blobs";
import { dispatchReport } from "../lib/dispatch.mjs";

// Netlify uses UTC. Only one of these two slots falls at 22:07 in Berlin.
export const config = { schedule: "7 20,21 * * *" };

export async function scheduleReport(now, env, openStore, dispatch) {
  if (env.REPORT_SCHEDULER !== "netlify") return;
  const local = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Berlin", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).format(now);
  if (local < "22:07" || local >= "23:00") return;

  const { REPORT_REPOSITORY: repo, REPORT_GITHUB_TOKEN: token } = env;
  if (!token || !/^[\w-]+\/[\w.-]+$/.test(repo)) throw new Error("Missing GitHub configuration");

  // Berlin and UTC share the same date at this hour. Reserve before dispatch
  // because GitHub may accept a request even when its response times out.
  const day = now.toISOString().slice(0, 10);
  const reservation = await openStore().setJSON(day, { time: now.toISOString() }, { onlyIfNew: true });
  if (!reservation.modified) return;
  const result = await dispatchReport(repo, token, dispatch);
  if (!result.ok) throw new Error("GitHub rejected the daily report request (" + result.status + ")");
}

export default async () => {
  await scheduleReport(new Date(), process.env,
    () => getStore({ name: "daily-reports", consistency: "strong" }), fetch);
};
