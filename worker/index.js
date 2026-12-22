import { emailAlertsEnabled, handleSubscriptionRequest, sendDailyDigests } from "./subscriptions.js";

export default {
  async fetch(request, env) {
    const response = await handleSubscriptionRequest(request, env);
    return response ?? env.ASSETS.fetch(request);
  },

  async scheduled(controller, env) {
    if (!emailAlertsEnabled(env)) return;
    let response;
    if (env.PUBLIC_SITE_URL) {
      const site = new URL(env.PUBLIC_SITE_URL);
      if (site.protocol !== "https:" || site.username || site.password) {
        throw new Error("PUBLIC_SITE_URL must be an HTTPS site.");
      }
      if (!site.pathname.endsWith("/")) site.pathname += "/";
      response = await fetch(new URL("data/digest-events.json", site), { redirect: "error" });
    } else {
      response = await env.ASSETS.fetch("https://assets.local/data/digest-events.json");
    }
    if (!response.ok) throw new Error("The event digest snapshot is missing.");
    const snapshot = await response.json();
    const age = controller.scheduledTime - Date.parse(snapshot.updatedAt);
    if (!Number.isFinite(age) || age > 36 * 60 * 60 * 1000) {
      throw new Error("The event digest snapshot is stale.");
    }
    await sendDailyDigests(env, snapshot);
  },
};
