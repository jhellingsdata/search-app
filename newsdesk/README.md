# Newsdesk

The Newsdesk watches the Economics Observatory homepage and emails a daily digest about it. Every 2 hours it takes a snapshot of the homepage's 16 cards and records which ECO articles have arrived. At 07:30 on weekdays it sends a digest: three status lights for how fresh the homepage is, a map of the cards, the news and ONS data releases since the last digest, and the ECO articles published in the last 7 days. Re-post ideas come later in phase 2.

Read [`GLOSSARY.md`](../GLOSSARY.md) for the terms used here, [`DECISIONS.md`](../DECISIONS.md) for what's been decided, and [`docs/plans/newsdesk-p1.md`](../docs/plans/newsdesk-p1.md) for progress.

## How it works

One AWS Lambda function in eu-west-2 runs on two schedules, in UK time:

| Run | When | What it does |
|---|---|---|
| collect | every 2 hours, 06:00–22:00 | snapshots the homepage, looks the articles up in WordPress, records arrivals, and polls the news sources |
| digest | 07:30 on weekdays, except bank holidays | runs a collect, groups the news since the last digest into stories with Claude, then emails the digest |

All state is in one SQLite file, `newsdesk.db`, in a private S3 bucket. Each run downloads it, updates it and writes it back only if nobody else changed it in the meantime, so the function never runs twice at once ([ADR 0001](../docs/adr/0001-newsdesk-serverless-on-aws-with-sqlite-in-s3.md)). Every fetched homepage is kept, gzipped, under `raw/homepage/YYYY/MM/DD/HHMM.html.gz`, so history can be re-read if the parser improves.

The news sources are listed in `src/newsdesk/news.py`, and [`NEWS_SOURCES.md`](NEWS_SOURCES.md) explains how each one is fetched, its quirks, and how to avoid being blocked. Each collect fetches their RSS feeds (different sites in parallel, the same site a second apart), and keeps the headline, standfirst, link and publish time of each news item from the last 7 days, nothing more. A link carried by two news sources counts as one news item. A source that fails is recorded and skipped, so it never fails the run. Every fetched feed is archived under `raw/feeds/<source>/YYYY/MM/DD/HHMM.xml.gz`.

The ONS data releases come from its release calendar API, which needs no key: only the releases published since the last digest, leaving out time series releases and cancelled ones. Each release links to its bulletin, which its release page names. For a headline release, listed in `src/newsdesk/headline_releases.yaml`, the Newsdesk also reads the main points of each of its bulletins, since bulletins have no API. That's how the stories and the Data section get the official figures. Requests to `www.ons.gov.uk` go a second apart. A request that fails is logged and skipped: the release then links to its calendar page.

Four alarms email whoever is subscribed to the alerts topic:

| Alarm | Means | First thing to check |
|---|---|---|
| Function errors | a run failed | the function's logs in CloudWatch |
| Missed collect | no successful collect for 9 hours | the logs; whether the ECO site is blocking requests from AWS |
| Flagged snapshot | a snapshot didn't look like the homepage (not 16 cards, or an unknown card) | the raw page in S3: the site's markup has probably changed |
| Empty news source | a news source has given nothing for 24 hours: every poll failed or found no recent items | the digest's health line names it; the `news_polls` table has each poll's outcome |

A flagged snapshot is saved, but arrivals are only worked out between unflagged ones.

The digest's news comes from Claude Opus 5.5 on Bedrock in London, called with the function's own role, so there's no key to keep. A digest run sends it the news items first seen since the last digest and the ONS data releases published since then, and it groups them into stories. That takes a minute or two and costs about $0.18, or about $4 a month. If it fails, the digest still goes out, saying the news couldn't be summarised, and the function's logs have the error. Each digest run logs its news: the number of stories and news items, the tokens and the cost.

## Set up and test

You need [uv](https://docs.astral.sh/uv/). From `newsdesk/`:

```bash
uv sync          # Python 3.13 and all dependencies, in newsdesk/.venv
uv run pytest    # offline tests: no network, no AWS
```

If uv warns that `VIRTUAL_ENV` points at another project, run `unset VIRTUAL_ENV` first.

The tests use saved copies of real pages and API responses in `tests/fixtures/`, plus edited variants of the homepage. Each file's first line says what was changed. When the site's markup changes, save a fresh copy of the homepage there and update the parser and its tests together.

## Run it locally

```bash
uv run newsdesk collect --local             # snapshot the live homepage into newsdesk/local/newsdesk.db
uv run newsdesk digest --deployed --dry-run # the digest from a copy of the deployed database: newsdesk/local/digest-<date>.html and .txt
uv run newsdesk stories --deployed          # group the news into stories with Claude: newsdesk/local/stories-<date>-<time>.html
```

`newsdesk/local/` is gitignored and never touches S3. Only the deployed function writes to the database in S3 and sends the digest, so `collect` needs `--local` and `digest` needs `--dry-run`. `digest --local --dry-run` runs a collect on the local database first.

`digest` and `stories` read either the local database (`--local`) or a copy of the deployed one (`--deployed`), which they download from S3 and never write back. Both send the news items first seen since the last digest, and the ONS data releases published since then, to Claude Opus 5.5 on Bedrock in London. `stories` writes a page for reviewing the stories, listing every news item behind each. Requests are signed with your own AWS credentials, so your IAM user needs the `newsdesk-bedrock` policy. Each run costs about $0.18 and takes a minute or two.

For either, `--since 2026-12-14T07:30` sets a different start, in UK time. Use it for a run after 07:30 on a weekday: by then the last digest is that morning's, so the default covers only a few hours of news. To see what the morning's digest would have carried, give the previous digest's time.

## Deploy

The AWS side uses SAM ([`template.yaml`](template.yaml), settings in [`samconfig.toml`](samconfig.toml)). The repo is public, so email addresses live in SSM Parameter Store, never in these files.

Whoever deploys needs, besides rights on the services the stack creates (Lambda, S3, IAM, EventBridge Scheduler, SES, SNS, CloudWatch):

- CloudFormation rights on the `newsdesk` and `aws-sam-cli-managed-default` stacks, and `cloudformation:CreateChangeSet` on SAM's transform, `arn:aws:cloudformation:*:aws:transform/Serverless-2016-10-31`
- `ssm:PutParameter`, `ssm:GetParameter` and `ssm:GetParameters` on `/newsdesk/*`

The first time, create three `String` parameters in eu-west-2:

| Parameter | Holds |
|---|---|
| `/newsdesk/alert-email` | the address that receives alarm emails |
| `/newsdesk/digest-recipients` | the digest's recipients, comma-separated |
| `/newsdesk/reply-to` | where replies to the digest go |

```bash
aws ssm put-parameter --name /newsdesk/alert-email --type String --value <address>
```

Then, every time, from `newsdesk/`:

```bash
./package.sh          # builds build/newsdesk.zip for Lambda's arm64 Python 3.13, without Docker
sam validate --lint
sam deploy
```

After the first deploy:

1. Confirm the subscription email that SNS sends to the alert address.
2. Add the stack's DNS outputs (3 DKIM CNAMEs, and an MX and an SPF record on `mail.newsdesk`) in Cloudflare, as DNS only.
3. SES starts in sandbox mode, so verify each recipient's address in the SES console before it can receive the digest.

## Operate

**Run it by hand.** The stack's `FunctionName` output names the function:

```bash
aws lambda invoke --function-name <function> --cli-binary-format raw-in-base64-out \
  --payload '{"run": "collect"}' out.json && cat out.json
```

Use `{"run": "digest"}` to send a digest straight away.

**Look at the history.** Download `newsdesk.db` from the bucket and open it with `sqlite3`. Never upload a copy back: the function is the only writer.

**The Magazine card bug.** The Magazine card currently hides the article at position 5 instead of pushing it down, so the Newsdesk numbers positions as WordPress does and skips that one. It also treats an article coming out from behind the Magazine card as already on the homepage, not as an arrival. When ECO's developers fix the bug, set `MAGAZINE_HIDES_A_POSITION = False` in `src/newsdesk/homepage.py`, update the tests and redeploy.

## Code

| Module | Does |
|---|---|
| `homepage.py` | parses the homepage HTML into a snapshot of 16 numbered cards, and flags odd ones |
| `wordpress.py` | the ECO article index from the WordPress REST API, cached and refreshed daily |
| `workdays.py` | working days and the England and Wales bank holidays from GOV.UK |
| `arrivals.py` | compares snapshots to find arrivals: new articles and re-posts |
| `status.py` | homepage, chart and lead-article staleness, and new articles in the last 7 days |
| `store.py`, `storage.py` | the SQLite database, and its sync with S3; the raw page archive |
| `collect.py` | one collect run |
| `ons.py`, `headline_releases.yaml` | the ONS data releases since the last digest: which are headline releases (each with a short tag), the bulletin each links to, and their main points |
| `stories.py`, `priority_topics.yaml` | groups the news into stories with Claude, and picks the notable data releases, checking its reply against what was sent and the priority topics |
| `digest.py`, `templates/` | builds and renders the digest email |
| `mail.py` | sends it with SES |
| `handler.py` | the Lambda entry point: a collect, or a digest run with its news |
| `cli.py` | the `newsdesk` command for local runs |
