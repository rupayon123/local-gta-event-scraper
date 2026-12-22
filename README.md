# Local GTA Event Scraper

The welcome page opens a separate explorer for upcoming GTA outreach, exhibit and partnership leads. Filter by region, opportunity type, date, admission, accessibility details, and season. Follow the organizer’s exhibitor, vendor, sponsorship, or event link to check fit and capacity. Switch to **All events** to browse the wider public calendar.

The collector checks [public calendars](config/sources.json) daily and looks for matching titles such as cultural festivals, seasonal markets and technology expos. Most feeds use a rolling 90-day window. Selected venue calendars look further ahead. [Dated organizer listings](config/opportunities.json) add longer-range opportunities with individually reviewed event links and participation details. An organizer link is a route to inquire or apply. Eligibility and open space vary. Curated listings age out after their dates, while scheduled scans continue discovering new listings from connected sources.

The calendar serves Toronto, Durham, York, Peel, and Halton. It retains upcoming listings during temporary source outages and reports the source’s last successful refresh. Price and accessibility filters depend on organizer information.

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

The [public event directory](https://rupayon123.github.io/local-gta-event-scraper/) is hosted by GitHub Pages. To reproduce the static deployment, select **GitHub Actions** under **Settings → Pages → Build and deployment**. Set the repository Actions variable `PUBLISH_GITHUB_PAGES` to `true` and manually run **Refresh GTA events** once. It deploys the generated site in the same workflow run. GitHub Pages can use a separately configured Cloudflare Worker for email signup. [GitHub Pages workflow documentation](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)

## Optional email alerts

Email remains disabled until the Worker, D1, and a mail provider are configured. Subscribers enter their address and confirm a link to save the active view, filters, and minimum lead time. Daily digests contain newly discovered matching events, including organizer links and published contacts where available. Lead time is counted from the Toronto calendar date when the digest runs. To change alerts, set the new filters, enter the same address, and confirm again. Readers can also unsubscribe from any digest.

1. For a generic project identity without an owned domain, verify a dedicated project mailbox as an individual sender in Brevo and create a Brevo API key. The app uses **Local GTA Event Scraper** as the display name. Brevo can rewrite the From address to a provider-managed sending domain and may require transactional sending to be activated on new accounts. Its free plan includes 300 sends per day. For an owned, verified sending domain, Resend remains an option. This app limits itself to 65 active subscribers and 25 confirmations per UTC day. [Verify a Brevo sender](https://help.brevo.com/hc/en-us/articles/208836149-Create-a-new-sender-From-name-and-From-email) · [Brevo sender rewriting](https://help.brevo.com/hc/en-us/articles/14925263522578-Comply-with-Gmail-Yahoo-and-Microsoft-s-requirements-for-email-senders) · [Brevo free plan](https://help.brevo.com/hc/en-us/articles/208589409-About-Brevo-s-pricing-plans) · [Resend sender domains](https://resend.com/docs/dashboard/domains/introduction)
2. Create a [Cloudflare D1 database](https://developers.cloudflare.com/d1/get-started/) named `local-gta-event-subscriptions`. Add the database ID to `wrangler.toml` and configure the production origin and sender details.

   ```toml
   [[d1_databases]]
   binding = "SUBSCRIPTIONS"
   database_name = "local-gta-event-subscriptions"
   database_id = "<database ID from Cloudflare>"
   migrations_dir = "migrations"

   [vars]
   SITE_URL = "https://local-gta-event-scraper.<subdomain>.workers.dev"
   PUBLIC_SITE_URL = "https://rupayon123.github.io/local-gta-event-scraper/"
   MAIL_PROVIDER = "brevo"
   MAIL_FROM = "<verified generic project email address>"
   MAIL_CONTACT = "<public project contact details>"
   ```

3. For GitHub Pages, set the `subscriptions-endpoint` meta tag in `site/explore.html` to the Worker’s full HTTPS URL ending in `/api/subscriptions`. `SITE_URL` is the Worker origin for confirmation and unsubscribe. `PUBLIC_SITE_URL` allows browser requests from the public site’s origin and preserves its repository path in email links. When serving both the site and alerts from one Worker, omit `PUBLIC_SITE_URL` and keep the relative `/api/subscriptions` meta value.

4. Apply the SQL migration, deploy the Worker, and add the API key and a randomly generated secret through Wrangler or the Cloudflare dashboard. Keep the subscription secret stable so previously issued unsubscribe links remain usable.

   ```sh
   npx --yes wrangler@4.177.0 d1 migrations apply local-gta-event-subscriptions --remote
   npx --yes wrangler@4.177.0 deploy
   npx --yes wrangler@4.177.0 secret put BREVO_API_KEY
   openssl rand -hex 32 | npx --yes wrangler@4.177.0 secret put SUBSCRIPTION_SECRET
   ```

   For Resend, use `MAIL_PROVIDER = "resend"`, set `MAIL_FROM` to the verified sender, and store `RESEND_API_KEY` instead.

5. Verify `GET /api/subscriptions` returns `{"enabled":true}` on the configured Worker. Use an inbox you control to confirm, receive a matching digest, and unsubscribe. The Worker schedules its digest at 14:43 UTC, after the event refresh.
