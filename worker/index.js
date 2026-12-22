import { handleSubscriptionRequest, sendDailyDigests } from "./subscriptions.js";

export default {
  async fetch(request, env) {
    const response = await handleSubscriptionRequest(request, env);
    return response ?? env.ASSETS.fetch(request);
  },

  async scheduled(controller, env) {
    if (!env.SUBSCRIPTIONS || !env.RESEND_API_KEY || !env.SUBSCRIPTION_SECRET || !env.MAIL_FROM || !env.SITE_URL) return;
    const response = await env.ASSETS.fetch("https://assets.local/data/digest-events.json");
    if (!response.ok) throw new Error("The event digest snapshot is missing.");
    const snapshot = await response.json();
    const age = controller.scheduledTime - Date.parse(snapshot.updatedAt);
    if (!Number.isFinite(age) || age > 36 * 60 * 60 * 1000) {
      throw new Error("The event digest snapshot is stale.");
    }
    await sendDailyDigests(env, snapshot);
  },
};
