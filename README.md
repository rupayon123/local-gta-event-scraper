# Local GTA & Ontario Event Hunter

[Explore events](https://local-gta-event-scraper.pages.dev/explore) · [Open the calendar](https://local-gta-event-scraper.pages.dev/explore?mode=calendar)

## Screenshots

**Homepage**

[![Event Hunter homepage with its illustrated welcome panel, event explorer and agent skill links](docs/screenshots/event-home-desktop.webp)](https://local-gta-event-scraper.pages.dev/)

<details>
<summary>Browse results, the calendar and mobile event details</summary>

**Event results on desktop**

[![Desktop event results with attendance estimates, organizer participation details, and save actions](docs/screenshots/event-attendance-desktop.png)](https://local-gta-event-scraper.pages.dev/explore)

**Month calendar**

[![Month calendar with day counts and multi-day event spans](docs/screenshots/event-calendar.jpg)](docs/screenshots/event-calendar.jpg)

**Mobile event details**

<a href="docs/screenshots/event-attendance-mobile.png"><img src="docs/screenshots/event-attendance-mobile.png" width="300" alt="Mobile event card with a source-linked attendance estimate and organizer contact options"></a>

</details>

[Browse by region](https://local-gta-event-scraper.pages.dev/events) includes the five Greater Toronto regions, Hamilton, London, Guelph, Kitchener, Waterloo, Kingston, Ottawa, Huron, Muskoka, Niagara, Simcoe and Sudbury. Choose GTA only to keep a local search. New regional sources use a one-year window where the publisher provides dates that far ahead.

Each publication builds static HTML for regional calendars, interests and individual opportunities. It includes a public sitemap and a 404 page for expired listings. Only specific in-person events with published location details have Event structured data. Saved lists stay local. After verifying the hosted files, the release workflow notifies IndexNow of changed, new and removed public URLs. Set the repository variable `INDEXNOW_ENABLED` to `false` to disable notifications. Submission does not guarantee search placement.

The welcome page opens a separate explorer for upcoming GTA outreach, exhibit and partnership leads. Filter by region, date, admission, access details, minimum notice, and discovery channel. Interests cover audiences and themes, from first responders to winter holidays. Opportunity types describe ways to participate, such as sponsoring or exhibiting. Choices within either group match any selection, and the groups narrow one another. Follow the organizer’s exhibitor, vendor, sponsorship, or event link to check fit and capacity. Open **Calendar** to browse upcoming events on scrollable month grids.

Saved events can be sorted, manually reordered and exported locally to Excel, Word, CSV, iCalendar, JSON or text. Use the PDF option to open the print dialog. Choose Save as PDF there.

The collector checks [public calendars and organizer announcement feeds](config/sources.json) daily and looks for matching titles such as cultural festivals, seasonal markets and technology expos. Most feeds use a rolling 90-day window. Selected venue calendars look further ahead. [Dated organizer listings](config/opportunities.json) add longer-range opportunities with individually reviewed event links and participation details. An organizer link is a route to inquire or apply. Eligibility and open space vary. Curated listings age out after their dates, while scheduled scans continue discovering new listings from connected sources.

Social discovery checks Luma calendars and selected public Bluesky organizer feeds. A Bluesky listing needs a dated, local event page. The [Togather](https://togather.foundation/) Toronto API, currently in staging, adds public CC0 listings linking to Meetup, Facebook, Eventbrite and event organizers. City of Toronto submissions can include organizer Instagram and Facebook profiles as contacts. The social filter requires a discovery platform. A profile alone does not qualify. The service does not monitor private posts, private groups or logged-in feeds.

[Microsoft 365 Copilot](https://local-gta-event-scraper.pages.dev/how-to#ai-agent) users can download the current opportunities as a single Excel table and copy an editable outreach prompt. Saved → Copy for Copilot includes only the selected events in their chosen order. Larger selections download as an Excel table with a separate prompt. The site never uploads these files to Microsoft or sends drafts. Use a work account and follow your organization’s data sharing rules.

[Download the AI agent skill](https://local-gta-event-scraper.pages.dev/downloads/local-gta-events.zip) for read-only searches by audience, interest, participation option, source, region or planning time. Its command-line script needs Python 3.9 or newer. Use `--region Kitchener` for the city, `--region Waterloo` for the region or `--near Kitchener --radius-km 60` for approximate straight-line distances between municipalities. Add `--brief` to rank candidates and prepare unsent first-contact drafts. Scheduling depends on the agent. A local calendar reminder can prompt someone to run the next briefing.

The Pages build packages the skill and computes its version from the contents. The installed search checks for updates while fetching the current public feed. Use `python3 scripts/update_skill.py --check` and, after review, `python3 scripts/update_skill.py --apply` inside the skill directory. Existing installations from before the updater require a fresh download. Keep private business information and outreach history outside the skill directory.

Event cards distinguish forecasts, registrations and RSVPs from limits, venue seats, previous turnout and library program averages. Aggregate counts come from public event feeds. Reviewed editions in `config/attendance.json` must match the exact event title, URL and local start day. Library statistics in `config/library-attendance.json` use the 2025 [Ontario public library statistics](https://data.ontario.ca/en/dataset/ontario-public-library-statistics), with attendance and session counts stored in that order. No figure means that a verified count is unavailable.

[Campus events](https://local-gta-event-scraper.pages.dev/explore?mode=calendar&campus=all) come from university, college and student union calendars or reviewed institutional listings. Choose one school or all campuses. Frosh & orientation includes welcome activities when dates are published. Post-secondary students also covers off-campus events aimed at students. A campus listing does not imply public admission or open sponsorship.

The calendar covers Toronto, Durham, York, Peel and Halton, plus nearby campuses in Waterloo Region, Hamilton and Guelph. Use GTA only to keep the original five regions. Exclude campuses removes institutional calendars but keeps other events aimed at students. It retains upcoming listings during temporary source outages and reports the source’s last successful refresh. Price and accessibility filters depend on organizer information.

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

GitHub Actions runs at 10:23 UTC daily, with recovery runs at 12:37, 13:41 and 20:41 UTC to recheck only calendars missing a successful Toronto-day result. The full refresh also runs on relevant changes to `main`, and on manual dispatch via **Actions → Refresh GTA events → Run workflow**. Allow the workflow to commit the generated JSON files to the default branch. These snapshots contain public event data. Keep subscriber data in D1 and secrets in Cloudflare's secret store.

All four runs use standard hosted Linux runners. The first recovery runs on Arm. The full collection also retries any missed publishers before publishing. Each deployment verifies all registered source IDs, the Toronto date of each success and an exact match between the generated snapshot and the data served publicly. A missed publisher remains visible in the public snapshot and fails the final verification, leaving the independent recovery schedules enabled. The run summary shows how many calendars are current, and the last success for each missed calendar. Recovery preserves the previous publication time if no additional calendars succeed. To recheck only missing sources on demand, select **Check only calendars still missing a successful refresh today** in the workflow form. A repair commit can also end its message with `[retry-missed]` to perform this same recovery pass. Use a full run for ordinary registry or parser changes.

Eleven public publisher calendars are read by a separate Cloudflare service near Toronto. The fixed routes cover Conservation Halton, Credit Valley at Terra Cotta, Halton Region, Conestoga College, Guelph CSA, Fanshawe Student Union, Ottawa’s Cohere Centre, Barrie, Innisfil, THEMUSEUM Kitchener and Explore Huntsville. The service has no mail or subscriber binding. It rejects redirects, sends only calendar fields and caches verified responses for 15 minutes by Toronto day. Hosted runs check dates, pages and counts, then try the original publisher directly on failure. The fallback calendars include In The Hills, myGTA, Conservation Halton's monthly listings, Halton's official sitemap and the CSA's GryphLife group feeds. Unconfirmed listings retain their last successful date. TCCSA centres share a paginated calendar and allow 45 seconds per request.

The regional reader only needs deployment at initial setup or when its code changes. Run `npx --yes wrangler@4.177.0 deploy` inside `hosting/regional` before binding the Pages service. The public deployment uses the service binding in `hosting/pages/wrangler.toml`. A normal local collector run still reads publisher feeds directly. Set `GTA_REGIONAL_READER=1` for hosted routing. Use `python scripts/check_publication.py --public --require-all` after publication to check the live site.

A successful run advances the snapshot timestamp and commits the refreshed data. When every source fails, the run stops before publication, preserving the prior data. GitHub may delay schedules and disables scheduled workflows in public repositories after 60 days of inactivity. [Schedule documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)

## Free hosting

### Public Pages site

The [public event directory](https://local-gta-event-scraper.pages.dev/) uses Direct Upload. The scheduled workflow publishes the generated site with the account-scoped Pages deployment token. Enable `PUBLISH_CLOUDFLARE_PAGES=true` and set the `CLOUDFLARE_ACCOUNT_ID` repository variable plus the `CLOUDFLARE_PAGES_TOKEN` encrypted secret when installing the project elsewhere. The Pages service binding routes `/api/subscriptions` to the private email Worker. [Cloudflare Pages CI documentation](https://developers.cloudflare.com/pages/how-to/use-direct-upload-with-continuous-integration/)

## Email alerts

The hosted site sends from a verified project inbox through AgentMail. The owner address is used for account verification only. On the Alerts page, subscribers choose their filters and email frequency, then confirm a link sent to their address. They can choose daily, weekly on Mondays, or monthly on the first day of the month. Digests contain newly discovered matching events, including organizer links and published contacts where available. Lead time is counted from the Toronto calendar date when the digest runs. To change alerts, set the new filters, enter the same address, and confirm again. Readers can also unsubscribe from any digest.

The hosted site caps active subscriptions at 65. The Alerts page reports remaining spots without exposing any addresses. Pending links reserve no spot. Existing subscribers can edit filters when the list is full. New visitors can use Saved or the AI guide without joining the list. It reserves up to 25 confirmation attempts and 10 sample emails per UTC day. Previewing uses no quota. Send test email requires a confirmed address and allows one sample per address each clock hour. The browser supplies up to four public event IDs. The Worker validates the matches against the latest published data before sending.

### Deploy your own copy

1. Verify a project inbox on [AgentMail](https://docs.agentmail.to/knowledge-base/agent-sign-up-limits) and issue a send-only key scoped to it. The [free plan](https://docs.agentmail.to/knowledge-base/rate-limits) allows 100 messages per day. Temporary new-recipient limits apply. If you use a different sender, update the report links on the public pages too.
2. Create a [Cloudflare D1 database](https://developers.cloudflare.com/d1/get-started/) named `local-gta-event-subscriptions`. Add the database ID to `wrangler.toml` and configure the production origin and sender details.

   ```toml
   [[d1_databases]]
   binding = "SUBSCRIPTIONS"
   database_name = "local-gta-event-subscriptions"
   database_id = "<database ID from Cloudflare>"
   migrations_dir = "migrations"

   [vars]
   SITE_URL = "https://local-gta-event-scraper.pages.dev/"
   PUBLIC_SITE_URL = "https://local-gta-event-scraper.pages.dev/"
   MAIL_PROVIDER = "agentmail"
   MAIL_FROM = "<verified generic project email address>"
   MAIL_CONTACT = "<public project contact details>"
   ```

3. The public site keeps a same-origin `/api/subscriptions` endpoint. Its private service binding forwards subscription requests to the Worker. Both `SITE_URL` and `PUBLIC_SITE_URL` should be the public Pages origin so all email links use the site’s public address.

4. Apply the SQL migration, deploy the Worker, and add the API key and a randomly generated secret through Wrangler or the Cloudflare dashboard. Keep the subscription secret stable so previously issued unsubscribe links remain usable.

   ```sh
   npx --yes wrangler@4.177.0 d1 migrations apply local-gta-event-subscriptions --remote
   npx --yes wrangler@4.177.0 deploy
   npx --yes wrangler@4.177.0 secret put AGENTMAIL_API_KEY
   openssl rand -hex 32 | npx --yes wrangler@4.177.0 secret put SUBSCRIPTION_SECRET
   ```

   For Brevo, use `MAIL_PROVIDER = "brevo"` with a verified sender and `BREVO_API_KEY`. For Resend, use `MAIL_PROVIDER = "resend"`, set `MAIL_FROM` to the verified sender, and store `RESEND_API_KEY` instead.

5. Verify `GET /api/subscriptions` returns `enabled: true` and the live aggregate `capacity` (limit, remaining and full) on the configured Worker. Use an inbox you control to confirm, receive a matching digest, and unsubscribe. The Worker starts at 14:43 UTC. Three additional hourly invocations finish batches or retry incomplete sends, using the same delivery keys. Each invocation sends up to 24 AgentMail digests. Keep the public fetch compatibility flag enabled so the Worker can read the Pages snapshots. Subscriber details stay in D1 and never enter public event data.


## Public contacts

On every refresh the collector reads explicit organizer, contact and venue fields in public calendar records. It skips attendee lists and automated calendar mailboxes. The directory in `config/contacts.json` adds published event-specific contacts, source-specific offices and exact branch contacts. Each entry carries its public evidence link. A library, visitor desk, calendar publisher or venue is identified by role, and may be able to redirect inquiries. A contact route does not establish that the organizer is soliciting proposals.

Use `python scripts/refresh.py --contacts-only` for a directory change against the current snapshot. This preserves the original feed timestamps and event IDs. Ordinary scheduled updates also apply the directory after deduplication. The directory is editorial and should be corrected if public contact details change. Public event data and exports contain no subscriber addresses.

## Link checks

The daily check starts with opportunity listings and application URLs. Then it rotates through contact pages, public announcements and the remaining event websites, giving priority to the least recently checked pages. The total request budget is 2,400 distinct URLs per day with time, concurrency and per-site limits. The collector observes robots instructions, spaces requests apart and backs off on a refusal or rate limit. It only uses public web links, validates redirects and never signs in. The separate link history stores URL hashes, check dates and results.

Confirmed 404 and 410 responses and missing-page headings require a second check. A distinct public event announcement can replace the broken listing. Without another route, the listing is withheld until a later successful check. An invalid application link switches to an inquiry instead. Saved lists receive the verified URL changes when reloaded. Timeouts and automation blocks are inconclusive. A site may change or withdraw its page between checks.

### Delivery priorities

Mission Control's owner-only Email list manages reserved spots, priority order and paused delivery. A reservation never triggers a message. It counts toward the 65 places until released or converted to priority by an ordinary, confirmed signup. Paused addresses keep their filters without using a spot. Unsubscribing removes the address's delivery policy.

Apply both D1 migrations before deploying the alerts Worker. The separate service in `hosting/delivery` needs the same `SUBSCRIPTIONS` binding and an independent high-entropy `LIST_BRIDGE_SECRET` also set on the Mission Control server. Configure its HTTPS endpoint there as `LIST_BRIDGE_URL`. The service can manage delivery state but has no sender credentials. Keep it separate from Pages, public intake and static assets. Never include secrets or address lists in this repository.
