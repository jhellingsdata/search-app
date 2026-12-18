# Newsdesk P1: homepage tracker and homepage-only digest

**Status:** in progress. Deployed on 14 Dec 2026. Steps 1–10 are done, and step 11 (watching 3 working days of scheduled runs) is under way.
**Decisions:** `DECISIONS.md` (rounds 1–4, 23 Nov 2026) and [ADR 0001](../adr/0001-newsdesk-serverless-on-aws-with-sqlite-in-s3.md)
**Later phases:** [newsdesk-roadmap.md](newsdesk-roadmap.md)

## Goal

A Lambda function snapshots the ECO homepage every 2 hours and records arrivals. Each weekday at 07:30 it emails Josh a digest of the homepage only: status lights, a homepage map and New on ECO. History starts building from the first deploy, and P2 adds the news on top.

## Done when

- The collect run has run on schedule for 3 consecutive working days with no unexplained alarm.
- Josh has received the 07:30 digest on each of those days, and its status lights agree with a manual check of the homepage.
- `uv run pytest` passes in `newsdesk/`.
- `newsdesk/README.md` explains how to set up, test, deploy and operate the Newsdesk, following `writing_guide.md`.

## Steps

Each step ends on its completion criterion. Steps 1–8 run entirely locally; steps 9–11 involve AWS and Josh.

- [x] **1. Scaffold `newsdesk/`.**
  - Set up a uv project on Python 3.13 with a `src/newsdesk/` package.
  - Add a `newsdesk` command-line entry point and a `tests/` folder.
  - Runtime dependencies: `requests`, `beautifulsoup4` (use the `html.parser` backend, which is pure Python and keeps Lambda packaging simple), `boto3` and `jinja2`. Dev dependency: `pytest`.
  - Add `newsdesk/local/` to `.gitignore` (it's already there) for local database copies and dry-run output.

  *Done when* `uv run newsdesk --help` and `uv run pytest` both run.

- [x] **2. Capture fixtures.**
  - Save the live homepage HTML, trimmed to the `home__blocks-grid` element, as `tests/fixtures/homepage_<date>.html`.
  - From it, make edited variants:
    - the promo card shown, with 12 article cards
    - a different homepage chart
    - a reshuffle, where existing articles change position but none arrive
    - one new article arriving at position 1
    - one re-post arriving at position 4
  - Save a page of the WordPress `question` API response as a fixture too.

  *Done when* every variant is in `tests/fixtures/` with a one-line comment at its top saying what was changed.

- [x] **3. Parse the layout (test first).**
  - Turn the HTML into a snapshot of 16 cards. Each card has its number and kind (article, Data Hub, homepage chart, Magazine or promo), plus its URL and title.
  - Each article gets its position.
  - The chart card also records its chart ID and the ECO article it links to.
  - Any card that matches no known kind is a promo card, and its link is recorded.
  - A snapshot is flagged unless it has exactly 16 cards, one each of the three fixed cards, 12 or 13 article cards and at most one promo card.

  See *Homepage markup* below for the details.

  *Done when* the tests cover every fixture and flag a deliberately broken one.

- [x] **4. Look up articles in WordPress.**
  - Fetch the `question` index (all published ECO articles: id, link, `date_gmt`, `modified_gmt`, title) and cache it in the database.
  - Refresh it on the first collect of each day, and again whenever a snapshot contains an article URL the cache doesn't know.
  - Match articles by link, not by the API's `slug` field (see `backend/UPDATING.md`).

  *Done when* every article in the live snapshot resolves to a post ID and a publish date.

- [x] **5. Count working days.**
  - Fetch the England and Wales bank holidays from `https://www.gov.uk/bank-holidays.json` and cache them in the database. If the fetch fails, use the last cached copy.
  - Provide `working_days_between(a, b)`.

  *Done when* tests cover a normal week, a weekend (Friday to Monday is one working day), Christmas and the Easter weekend.

- [x] **6. Detect arrivals and measure staleness (test first).**
  - Compare each snapshot with the previous good one.
    - An ECO article that wasn't anywhere on the homepage before is an arrival.
    - It's a new article if it was published within the previous 7 days, and a re-post otherwise.
    - An article that only changes position is not an arrival.
  - Calculate:
    - homepage staleness, with the thresholds in `DECISIONS.md`
    - chart staleness
    - new articles in the last 7 days
    - how long the lead article has been at position 1
  - **Bootstrapping, before any arrival has been seen.** Estimate when the last arrival happened as the latest publish date or modified date among the ECO articles on the homepage. Estimate when the chart went up from its `user-charts` publish date. Label both as estimates until real history replaces them.

  *Done when* the tests cover each fixture transition, and the bootstrap figures for the live homepage match a manual check.

- [x] **7. Store state and archive raw pages.**
  - Keep all state in one SQLite file: snapshots, cards, articles, arrivals, bank holidays and sent digests.
  - Sync the file with S3 as ADR 0001 describes: download it, write it back with `IfMatch` set to the downloaded copy's ETag (`IfNoneMatch='*'` the first time), and fail loudly if that conditional write is rejected.
  - Archive every fetched homepage as gzip under `raw/homepage/YYYY/MM/DD/HHMM.html.gz`.
  - Add a local mode that keeps the database at `newsdesk/local/newsdesk.db` and uses no S3.

  *Done when* `uv run newsdesk collect --local` builds up snapshots across repeated runs, and a test shows that a rejected conditional write raises an error.

- [x] **8. Render the digest.**
  - Write the HTML email as a Jinja2 template with inline CSS and table layout, plus a plain-text version.
  - Sections, in the order `DECISIONS.md` gives:
    1. status: three traffic lights, plus a lead-article flag
    2. homepage map
    3. New on ECO: ECO articles published in the last 7 days, each with its card or "not on the homepage"
    4. health line
  - Subject format: "ECO digest Tue 24 Nov: homepage red (3 days)".
  - The homepage map follows the desktop layout. Work the layout out from a Playwright screenshot of the live homepage, not by guessing.
  - The wording follows `writing_guide.md`.
  - `uv run newsdesk digest --local --dry-run` writes the email to `newsdesk/local/digest-<date>.html` instead of sending it.

  *Done when* Josh has opened a dry-run digest built from live data and approved how it looks.

- [x] **9. Define the infrastructure.**
  - Write `newsdesk/template.yaml` (SAM, region eu-west-2) containing:
    - **S3:** a private bucket with versioning on, which gives the SQLite file free backups.
    - **Lambda:** one Python 3.13 arm64 function, with reserved concurrency 1 and a 120-second timeout.
    - **Schedules:** two EventBridge Scheduler schedules in `Europe/London` time:
      - collect: `cron(0 6-22/2 * * ? *)`
      - digest: `cron(30 7 ? * MON-FRI *)`
    - **Bank holidays:** the digest run exits early on a bank holiday, and the next digest covers the gap.
    - **SES:** an email identity for `newsdesk.economicsobservatory.com`, with Easy DKIM and MAIL FROM set to `mail.newsdesk.economicsobservatory.com`.
    - **Alerts:** an SNS topic with an email subscription, and CloudWatch alarms for:
      - any function error
      - no successful collect for 9 hours (the run publishes a custom metric; treat missing data as breaching)
      - one or more flagged snapshots
    - **Logs:** kept for 30 days.
  - Email addresses come in as deploy-time parameters (`--parameter-overrides`) or from SSM, and never appear in `template.yaml` or `samconfig.toml`.
  - Package the function with a script that runs `uv export` and then `uv pip install --target` with `--python-platform aarch64-manylinux2014 --python-version 3.13 --only-binary :all:`. That needs no Docker.

  *Done when* `sam validate --lint` passes and the package script builds a zip.

- [x] **10. [Josh] Do the one-off setup.** Items 3–7 done 14 Dec. An agent can generate an interactive walkthrough with the `wizard` skill.
  1. ~~Install the SAM CLI: `brew install aws-sam-cli`.~~ Done 23 Nov (SAM CLI 1.174.0, AWS CLI 2.42.1).
  2. ~~Set up AWS credentials.~~ Done 23 Nov. The default profile signs in to eu-west-2, in the same account as the search API's Elastic Beanstalk environment.
  3. Add the CloudFormation and SSM permissions the deploy needs (listed in the README's *Deploy* section). On 26 Nov Josh's IAM user had neither, so the wizard couldn't run.
  4. Create the three SSM parameters the stack reads, as plain `String` parameters in eu-west-2, so no address ever sits in the repo: `/newsdesk/alert-email` (alarm emails), `/newsdesk/digest-recipients` (comma-separated) and `/newsdesk/reply-to`. For example: `aws ssm put-parameter --name /newsdesk/alert-email --type String --value <address>`.
  5. From `newsdesk/`, run `./package.sh`, then `sam deploy` (`samconfig.toml` holds the stack name, region and other settings), and confirm the SNS subscription email.
  6. Add the DNS records from the stack outputs in Cloudflare, as DNS only (grey cloud): 3 DKIM CNAMEs, plus an MX and an SPF TXT record on `mail.newsdesk`.
  7. Verify his own address in SES, which is in sandbox mode.

  *Done when* the SES console shows the domain identity as verified.

- [ ] **11. Deploy and verify.**
  1. Invoke collect by hand (`aws lambda invoke --function-name <FunctionName output> --cli-binary-format raw-in-base64-out --payload '{"run": "collect"}' out.json`), and check the database and raw archive in S3.
  2. Invoke digest by hand (`{"run": "digest"}`), and check that the email arrives and renders correctly in Outlook and Gmail.
  3. Trip each alarm once, e.g. by pointing the function at an unreachable URL, and check that the email arrives.
  4. Watch 3 working days of scheduled runs.

  *Done when* every point under **Done when** at the top holds.

## Reference

### Homepage markup (checked 23 Nov 2026)

- **Cards** are elements in `.home__blocks-grid` carrying `home__blocks-item-N`. The Data Hub card's classes say `custom-count-2` instead, and some article cards sit inside `home__blocks-item-group` wrappers.
- **Card 1:** the lead article (`--style1`). Its category label reads "New Post", which is the site's label only; the Newsdesk classifies by publish date.
- **Card 2:** the Data Hub (`a.home__events`, linking to `/explore`).
- **Card 5:** the homepage chart (`--style5`, with `.home-pinned-chart` and `data-chart-id`). Each chart is a `user-charts` post (`/wp-json/wp/v2/user-charts/<id>`). On the morning of 23 Nov it was chart 35250, "UK GDP growth by sector", created on 12 Nov. At 13:12 GMT it changed to chart 35271, "UK employers are hiring less often than before the pandemic". Editors set the card's link by hand: `/explore` (the Data Hub) by default, or the ECO article the chart relates to. The Newsdesk records the link, and records an ECO article only when the link is one.
- **Card 7:** Magazine. A site bug, reported to ECO's developers on 24 Nov, makes it *hide* the article at position 5 instead of pushing it down, as the other non-article cards do. So the article cards show positions 1–4 and 6 onwards, and the hidden article reappears at card 8 when something is published or promoted above it. (On 24 Nov a new article at position 1 pushed the Suez article from position 4 into hiding, and brought post 35122 out of hiding at card 8.) The Newsdesk numbers positions as WordPress does; `MAGAZINE_HIDES_A_POSITION` in `homepage.py` switches this off once the bug is fixed. With the promo card shown, it's assumed the Magazine card hides the next position after card 6's article, which hasn't been checked. It uses the article card's template, but its label is a plain `<span>` reading "MAGAZINE" and it links to a magazine page, not a `question` post.
- **Article cards** have a `span.primary-category` label, except card 1, whose label is a plain "New Post". The Newsdesk relies on this to tell articles from hand-set cards like Magazine.
- **Every other card** on 23 Nov was an ECO article: 13 article cards, with the promo card off. When the promo card is on, it sits below the Data Hub card (card 3) and pushes the articles down, leaving 12. It usually links to the Playfair Prize (`https://www.playfairprize.com/`), titled "Playfair prize" with the description "Student data journalism", though the team can change both. Its markup hasn't been seen: it wasn't in about 100 Wayback snapshots. The test fixture guesses it looks like the Magazine card. Any card linking off the ECO site counts as the promo card, so the guess matters only if the promo links to an ECO page.
- **Desktop layout** (measured with Playwright at 1440 px wide on 23 Nov), in five bands from the top:
  1. card 1 (the lead) on the left two-thirds; cards 2 (Data Hub), 3 and 4 stacked on the right
  2. card 5 (the homepage chart), full width
  3. three columns: cards 6 and 7 on the left, card 8 tall in the middle, cards 9 and 10 on the right
  4. card 11, a full-width strip
  5. three columns: cards 12 and 13, card 14 tall, cards 15 and 16
- **Caching:** Cloudflare caches the page for about 10 minutes, which is fine at a 2-hour interval.
- **Requests:** send browser-like headers (`User-Agent`, `Accept`, `Accept-Language: en-GB`). If requests from AWS get blocked, ask Josh: the Growth Lab research pipeline's proxies, or a Cloudflare rule, can fix it.

### WordPress

- ECO articles are the `question` post type: `/wp-json/wp/v2/question?per_page=100&_fields=id,link,date_gmt,modified_gmt,title`, about 12 pages.
- Re-posts keep their original publish date. Changing an article's homepage position bumps its `modified_gmt`, which is why the bootstrap in step 6 can use it. Articles that shift because another one moved are not edited, so their `modified_gmt` stays the same (see the Magazine card bug under *Homepage markup*).
- Use `date_gmt` rather than `date`, which is in site local time.

### Open defaults

These are proposed values not yet confirmed by Josh. Confirm them at step 8. (Josh confirmed the new-articles light and the bank-holiday rule on 24 Nov; they're in `DECISIONS.md`.)
- **New articles in 7 days** counts the new articles that *arrived* in the last 7 days, each once. Until tracking is 7 days old, it adds those already on the homepage at the first snapshot, marked as an estimate.
- **"Within 7 days"** means within 7 × 24 hours, for both new-article arrivals and the count above.
- **Lead article:** before the lead has changed under tracking, its time at position 1 is estimated from its latest publish or modified date, like homepage staleness.

## Progress notes

- 2026-11-23: plan written at the end of scoping. Nothing built yet.
- 2026-11-23: Josh installed the SAM CLI and AWS CLI and set up credentials (step 10, items 1–2). The AWS skills are installed, and so is the `aws-mcp` server (`claude mcp list` shows it connected); its tools appear in sessions started after the install. `.worktreeinclude` copies `writing_guide.md` and `.env` into new worktrees.
- 2026-11-23: steps 1–7 done on branch `newsdesk-p1`, not yet committed. 80 offline tests pass. `uv run newsdesk collect --local` snapshots the live homepage, resolves all 13 articles in WordPress and prints the status. On 23 Nov that read: homepage red (7 working days since 12 Nov), chart green (changed today), no new articles in 7 days, and the lead flagged at 7 working days, all estimates. A manual check agreed: no `question` post was published after 08:00 or modified after 14:25 on 12 Nov, and the Wayback Machine has no November captures to check against. Josh agreed the test seams: `parse_homepage`, `detect_arrivals` and `homepage_status`. Added `tzdata` as a dependency, so UK dates work even if the Lambda image lacks zone data. Two raw archive files share a name if two runs fall in the same minute; only manual runs can do that. Next: step 8, then confirm the open defaults with Josh. Nothing blocked.
- 2026-11-23: step 8 built, not yet committed; waiting for Josh to approve the dry-run digest's look and settle the open defaults. `uv run newsdesk digest --local --dry-run` runs a collect, then writes `newsdesk/local/digest-<date>.html` and `.txt`. The map follows the desktop layout measured with Playwright. It shades article cards by working days on the homepage (0–4, 5–9, 10–19, 20+) with a blue ramp that passes the dataviz skill's checks, and marks arrivals since the last digest with NEW or RE-POST badges. Josh's notes from this session are in: editors set the chart card's link by hand (default `/explore`), and the promo card is card 3, usually linking to playfairprize.com. Any card linking off the ECO site now counts as the promo card. Sending without `--dry-run` isn't built: it comes with the SES setup. 92 tests pass.
- 2026-11-24: Josh reviewed the first digest. Done since, not yet committed:
  - Positions are numbered as in WordPress, because the Magazine card hides position 5; `MAGAZINE_HIDES_A_POSITION` switches this off when the site bug is fixed.
  - Josh confirmed the new-articles light and the bank-holiday rule. `is_digest_day` holds the rule, and the dry run reports when a real run would skip.
  - The digest now uses ECO turquoise shading, ECO status colours and ECO fonts. Circular Std comes from the ECOvisualisations repo through jsDelivr, pinned to a commit; Spectral comes from Google Fonts. Both fall back to Helvetica/Arial and Georgia.
  - Today's dry run shows the new article at position 1, and a false RE-POST at position 6: the article the Magazine card had hidden, brought into view.

  Next: Josh to choose how to handle articles leaving and re-entering hiding (rule proposed in conversation), confirm the three remaining open defaults, and approve the restyled digest; then tick step 8. 97 tests pass.
- 2026-11-24 (later): steps 8 and 9 done, not yet committed. Josh approved the restyled digest.
  - Chart staleness now counts whole working days, with a minimum of 1 after the change day.
  - Articles coming out from behind the Magazine card are no longer arrivals; their time on the homepage is estimated from WordPress dates.
  - Step 9: `template.yaml` passes `sam validate --lint`, and `package.sh` builds an 18 MB arm64 zip without Docker. `handler.py` runs collect or digest against S3, sends through SES and writes CloudWatch metrics as log lines. Addresses come from SSM (`/newsdesk/*`), so step 10 now starts by creating three parameters.
  - `newsdesk/README.md` written. 117 tests pass.
  - cfn-guard security checks haven't run: the tool isn't installed.

  Next: step 10 (Josh's one-off setup), then step 11.

- 2026-11-24 (evening): Josh confirmed homepage staleness keeps counting by date (`DECISIONS.md`). A step 10 wizard is at `newsdesk/local/setup-wizard.sh` (gitignored, so it's on Josh's machine only). It checks the account, sets the SSM parameters, builds and deploys, then waits on the SNS confirmation, the Cloudflare records, SES domain verification and recipient verification. Re-running it picks up where it left off.

  Next: Josh runs the wizard; then step 11.
- 2026-11-26: Josh couldn't run the step 10 wizard. A read-only check found nothing deployed yet (no stack, no SES identity; SES in sandbox; Lambda concurrency fine), and Josh's IAM user lacks CloudFormation and SSM permissions. A scoped policy is at `newsdesk/local/newsdesk-deploy-policy.json` (gitignored) and the requirement is in the README. Josh is doing step 10 by hand.

  Next: add the policy, then steps 10.4–10.7, then step 11. Steps 8–9 are still uncommitted.
- 2026-12-14: checked after a three-week pause.
  - Step 10 hadn't got past item 3. Nothing is deployed: there's no `newsdesk` stack and no SES identity (SES is still in sandbox), and `newsdesk.economicsobservatory.com` has no DNS records. Josh's IAM user still can't create the stack or the `/newsdesk/*` parameters.
  - The code still works: 117 tests pass, `sam validate --lint` passes, and a local collect read today's live homepage cleanly (16 cards, 13 articles; the chart has been 35271 since 23 Nov).
  - Steps 8–9 are still uncommitted, and `newsdesk-p1` hasn't been pushed.

  Next: commit and push the branch, add the deploy policy (10.3), then 10.4–10.7 and step 11.
- 2026-12-14 (later): Josh finished step 10 with the wizard, and the stack deployed at 11:08 UTC. Step 11 so far:
  - **11.1 done.** A collect run by hand built the database in S3 from scratch, taking 6 seconds and 114 MB. It held 16 cards with no flags, 1,138 cached articles and 75 bank holidays, and it archived the raw page. The ECO site didn't block requests from AWS.
  - **11.2, waiting on Josh.** A digest run by hand sent "ECO digest Mon 14 Dec: homepage green (0 days)" to both recipients, with no bounces. Its lights agree with WordPress:
    - homepage green: the lead article was published at 08:56 that morning
    - new articles green: 3 in 7 days
    - chart red: chart 35271 is unchanged since 23 Nov

    Josh still needs to check how it looks in Outlook and Gmail.
  - **11.3 done.** Every alarm went into alarm and sent its email through SNS:
    - missed collect: when the stack was created, clearing after the first collect
    - function errors: by invoking the function with an invalid run type
    - flagged snapshot: by sending a test datapoint straight to CloudWatch
  - The IAM policy simulator can't check permission to use SAM's transform: it denies even a policy allowing `"Resource": "*"`. Ignore its verdict there; the real deploy worked.

  Next: 11.4, watching the scheduled runs on 15–17 Dec, then open the PR.
- 2026-12-14 (evening): Josh found the digest in his inbox, not junk, and it looked right. The 12:00 collect ran on schedule. The status lights are now named in words (`DECISIONS.md`): *Fresh*, *Update due* or *Stale* for the homepage and chart, and *On track*, *Low* or *None* for new articles. 118 tests pass. The new labels aren't deployed yet.
- 2026-12-18: **11.4, waiting on Josh.** The scheduled runs on 15–18 Dec all ran: every collect on time, a digest sent at 07:30 each working day, no function errors (longest run 11 seconds) and no alarms. The new status labels are live, e.g. "ECO digest Fri 18 Dec: homepage update due (1 day)". Josh to confirm the 16–18 Dec digests arrived and their lights matched the homepage. Step 11 is then done, and P1 with it; P1's commits are on `newsdesk-p2`, which isn't merged to `main` yet.
