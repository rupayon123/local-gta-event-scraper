# Local GTA Event Scraper

Browse upcoming events from public calendars across Toronto, Durham, York, Peel, and Halton. Search by keyword and filter by date, region, event type, price, published accessibility information, and seasonal events. Each listing links to its organizer or calendar for registration and current details.

The collector checks the sources in [config/sources.json](config/sources.json) and keeps a rolling 90-day window. It records when each source last succeeded and carries forward upcoming listings from temporarily unavailable sources. The directory reflects what participating calendars publish and some calendars expose a shorter time window. Price and accessibility filters depend on information available from the source.

## Run locally

Requires Python 3.12 and Node.js 22. Install the Python packages and serve the site over HTTP.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/refresh.py
python -m http.server 8000 --directory site
```

Browse [the local site](http://localhost:8000/). Verify the collector and Worker code with these checks in a separate terminal.

```sh
. .venv/bin/activate
python -m compileall -q scripts
python -m unittest discover -s tests
node --check site/app.js
node --test
npx --yes wrangler@4.177.0 deploy --dry-run
```

## Daily refresh

GitHub Actions runs at 10:23 UTC daily, on relevant changes to `main`, and on manual dispatch via **Actions → Refresh GTA events → Run workflow**. Allow the workflow to commit the two generated JSON files to the default branch. These snapshots contain public event data. Keep subscriber data in D1 and secrets in Cloudflare's secret store.

A successful run advances the snapshot timestamp and commits the refreshed data. When every source fails, the run stops before publication, preserving the prior data. GitHub may delay schedules and disables scheduled workflows in public repositories after 60 days of inactivity. [Schedule documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)

## Free hosting

### Cloudflare Workers

Connect the repository in **Workers & Pages → Create application → Import a repository**. Use `main` as the production branch and the repository root as the root directory. Leave the build command empty and set the deploy command to `npx --yes wrangler@4.177.0 deploy`. The checked-in Wrangler config serves `site/` as static assets and routes subscription requests to the Worker. Deploys from refreshed snapshots should appear in **Workers & Pages → Builds**. Verify the first generated snapshot deployed by opening the published site and checking its update timestamp against the successful GitHub run. [Workers Git integration](https://developers.cloudflare.com/workers/ci-cd/builds/git-integration/github-integration/)

### GitHub Pages

For a static deployment, select **GitHub Actions** under **Settings → Pages → Build and deployment**. Set the repository Actions variable `PUBLISH_GITHUB_PAGES` to `true` and manually run **Refresh GTA events** once. It deploys the generated site in the same workflow run. Email signup is available on a configured Worker deployment. [GitHub Pages workflow documentation](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)

## Optional email alerts

Email remains disabled on new deployments until the Worker, D1, and mail provider are configured. Once enabled, subscribers enter their address and confirm a link to save the active filters. A daily digest only includes newly discovered, upcoming events matching those filters. Date presets are evaluated in Toronto time when the digest runs. Readers can unsubscribe from any digest, and confirming again replaces the filters for the same address.

1. [Verify a sending domain in Resend](https://resend.com/docs/dashboard/domains/introduction) and create a sending-only API key for that domain. The email service's free allowance is 100 messages per day and 3,000 per month. This app limits itself to 65 active subscribers and 25 confirmation sends per UTC day. [Resend pricing](https://resend.com/pricing)
2. Create a [Cloudflare D1 database](https://developers.cloudflare.com/d1/get-started/) named `local-gta-event-subscriptions`. Add the database ID to `wrangler.toml` and configure the production origin and sender details.

   ```toml
   [[d1_databases]]
   binding = "SUBSCRIPTIONS"
   database_name = "local-gta-event-subscriptions"
   database_id = "<database ID from Cloudflare>"
   migrations_dir = "migrations"

   [vars]
   SITE_URL = "https://local-gta-event-scraper.<subdomain>.workers.dev"
   MAIL_FROM = "Local GTA Event Scraper <alerts@events.example.com>"
   MAIL_CONTACT = "<sender contact details>"
   ```

3. Apply the SQL migration, deploy the Worker, and add the API key and a randomly generated secret through Wrangler or the Cloudflare dashboard. Keep the subscription secret stable so previously issued unsubscribe links remain usable.

   ```sh
   npx --yes wrangler@4.177.0 d1 migrations apply local-gta-event-subscriptions --remote
   npx --yes wrangler@4.177.0 deploy
   npx --yes wrangler@4.177.0 secret put RESEND_API_KEY
   openssl rand -hex 32 | npx --yes wrangler@4.177.0 secret put SUBSCRIPTION_SECRET
   ```

4. Verify `GET /api/subscriptions` returns `{"enabled":true}` on the configured Worker. Use an inbox you control to confirm, receive a matching digest, and unsubscribe. The Worker schedules its digest at 14:43 UTC, after the event refresh.
