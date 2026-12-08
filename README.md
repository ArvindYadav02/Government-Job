# Government Job

Government Job monitors official recruitment sources for all 23 IITs and a starter set of Central Universities, State Universities, NITs and IIITs. Use the Institution type filter on All Vacancies to browse each group. A Python worker discovers advertisements and recruitment notices, preserves history in SQLite, and exports JSON to a static website. Browser settings, candidate profiles and application tracking are kept in local storage. Government Job is an independent project.

## Run on Windows

Install 64-bit Python 3.12 from [python.org](https://www.python.org/downloads/windows/) and Git from [Git for Windows](https://gitforwindows.org/). Enable the Python launcher during installation. In VS Code, select **File → Open Folder**, open this project, then open a PowerShell terminal. Select the workspace virtual environment through **Python: Select Interpreter** if using the VS Code Python extension.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scraper.main
.\.venv\Scripts\python.exe -m http.server 8000 --bind 127.0.0.1 --directory frontend
```

Open [the local dashboard](http://127.0.0.1:8000/). The repository includes a live scan snapshot. You can start the server immediately and run the scraper in another terminal. A local update leaves previous advertisements in place when a site fails. Re-running a source against the same state tests whether unchanged documents avoid generating new versions.

```powershell
.\.venv\Scripts\python.exe -m scraper.main --only hyderabad dhanbad
.\.venv\Scripts\python.exe -m pip install -r requirements-browser.txt
.\.venv\Scripts\python.exe scripts/browser_smoke.py --channel chrome
```

The browser smoke test uses installed Chrome and the current exported dataset. Use `--channel msedge` if Edge is installed instead. Use the same browser origin and port to retain saved jobs.

## Files and data

| Location | Purpose |
| --- | --- |
| `config/institutes.json` | Official source URLs, trusted domains and optional per-institute parsing options |
| `config/settings.json` | Crawl limits, timeout, concurrency, reminder window and alert categories |
| `scraper/` | Fetching, discovery, parsing, SQLite, export and notifications |
| `state/radar.sqlite` | Local source health, advertisements, posts, deadlines, versions and alert claims |
| `state/cache/` | Conditional request cache, disposable between runs |
| `frontend/data/` | Public JSON exports consumed by the website |
| `.github/workflows/radar.yml` | Hourly scanning and GitHub Pages deployment |
| `scripts/state.sh` | Durable SQLite snapshots for the hosted workflow |

Source health is tracked per URL. A successful source may contain historical advertisements or an explicit no-openings message. A partial scan shows manual verification, retains known records, and does not imply that all vacancies were found. The dashboard counts active listings with confirmed date-only deadlines. Deadlines are displayed in IST. Consult the source for the cutoff time and any differences between online and hard-copy deadlines.

See the [live source verification report](SOURCE_VERIFICATION.md) for the results behind the included snapshot.

PDF extraction uses labelled fields and post sections. Unknown information stays blank in JSON and shows as **Not specified** or **Verification required**. Complex tables, missing text layers, sources with unusual layouts, and notices without a matching advertisement number may require manual review. Matching notice references are linked to the original advertisement. A relevance score uses role, category and the saved profile. Eligibility matches are provisional and may require official review of cut-off dates, relaxations, experience and equivalence.

## Maintain recruitment sources

1. Verify that the listing and its document links come from an official institution site. Review the institution’s terms and robots policy before enabling or expanding monitoring.
2. Update the institute's `urls` and, where needed, explicit `domains`. Add a content CSS `selector` if the default discovery includes unrelated navigation. A URL list may cover staff, faculty and project openings separately.
3. Run `python -m scraper.main --only ID` and check **System Status** and the resulting listings. If a page is empty and has no explicit no-openings wording, inspect its HTML and maintain its selector or adapter.
4. For a confirmed client-rendered listing, install `requirements-browser.txt` and run `python -m playwright install chromium`. Add that existing URL to the institute's optional `render_urls` list and set the optional `render_ready_selectors` mapping for recruitment-results selectors. Run `python -m scraper.main --render` to opt into Chromium locally. Rendering is limited to configured domains and permitted GET requests. A blocked source remains blocked.
5. For scanned PDFs, install system Tesseract and its English trained data, set `TESSDATA_PREFIX` to the trained-data directory if required, and run `python -m scraper.main --ocr`. Prefer the ordinary scraper on low-memory machines. Chromium is enabled for configured JavaScript sources in the hosted workflow. To enable hosted OCR, install Tesseract and add `--ocr` to the workflow command.

## GitHub setup

These steps publish the site when you choose to perform them. A public repository works with GitHub Free Pages. The scheduled runner and Pages keep serving and scanning while your computer is switched off. [GitHub Pages custom workflows](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)

1. Create an empty repository named `IIT-Job-Radar`. Review staged files to confirm there are no credentials, private profiles or application records.
2. Run the following from the project folder. Replace `YOUR-ACCOUNT` with your GitHub username or organisation.
3. In **Settings → Pages**, choose **GitHub Actions** under **Build and deployment → Source**. Allow the default branch to deploy to the `github-pages` environment.
4. From **Actions → Scan and publish Government Job**, run the workflow on the default branch. Leave notifications off for the initial scan unless you intend to send alerts.
5. Confirm the scan job created a `radar-state` branch and the publish job reported a Pages URL. That branch contains the SQLite monitoring history and alert delivery identifiers, separate from the Pages artifact. Allow the workflow token to write to the state branch. It needs no personal access token.

```powershell
git init -b main
git add .
git status --short
git commit -m "Add Government Job"
git remote add origin https://github.com/YOUR-ACCOUNT/IIT-Job-Radar.git
git push -u origin main
```

The schedule runs hourly at minute 17 UTC, or minute 47 IST, on the default branch. GitHub can delay or drop scheduled runs during high load. Inactive public repositories can have scheduled workflows disabled after 60 days. Re-enable the workflow in the Actions tab when needed. [GitHub schedule events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) · [Managing disabled workflows](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)

## Optional Cloudflare address

The [Cloudflare address](https://government-job.recruitment-india.workers.dev/) serves the same dashboard. The Worker fetches vacancy and monitoring JSON from GitHub Pages, where GitHub Actions publishes the hourly scans. A bundled snapshot is available when the public data feed is unreachable. Run `npx wrangler@4.171.1 deploy` after signing in to Cloudflare to publish changes to the frontend or Worker.

## Telegram and optional email

1. Use Telegram’s verified `@BotFather` account and send `/newbot`. Store the returned token privately.
2. Open a chat with your new bot and send `/start`. To get the chat ID, call the bot’s `getUpdates` method privately and read `result[].message.chat.id`. A public channel can use its `@channelname` as the destination after the bot is given posting permission.
3. In **Settings → Secrets and variables → Actions**, add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. For optional SMTP over TLS, add the relevant `SMTP_*`, `EMAIL_FROM` and `EMAIL_TO` values in [.env.example](.env.example). The program reads only environment variables. A local `.env` file is a reference unless your shell loads it explicitly.
4. Set `notify_categories` to category names to restrict alerts. An empty list subscribes to all categories. Reminder notifications use the configured number of days and the daily summary uses the configured IST hour.
5. Use **Run workflow → Send configured alerts** to exercise recent matching recruitment events. Locally set the environment variables in the shell before running `python -m scraper.main --notify-only`. This sends real messages if channels and events are available. [Telegram Bot API](https://core.telegram.org/bots/api)

The hosted worker persists delivery claims before contacting Telegram or SMTP to prevent repeats after workflow retries. A process outage after claiming an event can leave it undelivered. The recorded statuses distinguish sent, claimed and uncertain delivery. Inspect the provider and the workflow log before attempting a manual resend. The notification time window is 30 hours so a delayed hourly job can catch recent changes.

## Troubleshooting

- **Website unavailable / Access restricted**. Inspect the source URL and source status. Network, TLS, access and robots errors are recorded without discarding data.
- **Manual verification required**. Confirm the listing structure and document format. Check for OCR needs, obsolete navigation, or a portal that needs a source-specific selector. Selectors should target public recruitment results.
- **No scheduled runs**. Confirm the workflow exists on the default branch and is enabled. Run it manually to distinguish scheduling delays from a configuration failure.
- **State push rejected**. Confirm Actions is allowed to write `radar-state`. Repository branch rules must allow the workflow token to update that branch.
- **Pages deployment rejected**. Check that Pages uses GitHub Actions, the default branch is eligible for the deployment environment, and the artifact contains `index.html`.
- **No alerts**. Check the event window, category filter, bot chat permissions and secrets. Avoid exposing tokens in logs or issue reports.

## License

The project code is MIT licensed. Linked recruitment documents remain at their official sources.

