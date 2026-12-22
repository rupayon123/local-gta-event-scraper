import { emailAlertsEnabled, handleSubscriptionRequest, sendDailyDigests } from "./subscriptions.js";

const torontoSchedule = new Intl.DateTimeFormat("en-CA", {
  timeZone: "America/Toronto",
  weekday: "short",
  day: "numeric",
});

export function digestSnapshotFile(scheduledTime, cadence) {
  if (cadence === "daily") return "digest-events.json";
  if (cadence === "weekly") return "digest-events-weekly.json";
  if (cadence === "monthly") return "digest-events-monthly.json";
  const parts = torontoSchedule.formatToParts(scheduledTime);
  const firstOfMonth = parts.some(({ type, value }) => type === "day" && value === "1");
  const monday = parts.some(({ type, value }) => type === "weekday" && value === "Mon");
  return firstOfMonth ? "digest-events-monthly.json"
    : monday ? "digest-events-weekly.json"
    : "digest-events.json";
}

async function fetchDigest(env, filename, scheduledTime) {
  const path = `data/${filename}`;
  let response;
  if (env.PUBLIC_SITE_URL) {
    const site = new URL(env.PUBLIC_SITE_URL);
    if (site.protocol !== "https:" || site.username || site.password) {
      throw new Error("PUBLIC_SITE_URL must be an HTTPS site.");
    }
    if (!site.pathname.endsWith("/")) site.pathname += "/";
    response = await fetch(new URL(path, site), { redirect: "manual" });
  } else {
    response = await env.ASSETS.fetch(`https://assets.local/${path}`);
  }
  if (!response.ok) throw new Error("The event digest snapshot is missing.");
  const snapshot = await response.json();
  const age = scheduledTime - Date.parse(snapshot?.updatedAt);
  if (!Array.isArray(snapshot?.events) || !Number.isFinite(age) || age > 36 * 60 * 60 * 1000) {
    throw new Error("The event digest snapshot is stale.");
  }
  return snapshot;
}

export default {
  async fetch(request, env, ctx) {
    const response = await handleSubscriptionRequest(request, env, ctx);
    return response ?? env.ASSETS.fetch(request);
  },

  async scheduled(controller, env) {
    if (!emailAlertsEnabled(env)) return;
    await sendDailyDigests(env, async ({opportunitiesOnly, longestCadence}) => {
      const full = digestSnapshotFile(controller.scheduledTime, longestCadence);
      if (opportunitiesOnly) {
        try {
          return await fetchDigest(env, full.replace("digest-events", "digest-opportunities"), controller.scheduledTime);
        } catch {
          // A preceding Pages release may only have the full feed. Reapply all filters as usual.
        }
      }
      return fetchDigest(env, full, controller.scheduledTime);
    });
  },
};
