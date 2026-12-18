# Newsdesk P2: news and re-post ideas

**Status:** in progress. Steps 1–4 are done, and the feed polling (8 feeds) is deployed. Steps 5 and 12 are built and waiting on Josh's review of the 18 Dec dry run. Step 8 (the news in the digest) is done, and step 9 deployed it on 18 Dec: the 3-day watch starts on Monday 21 Dec. The backend part of step 10 is done, and the search API's redeploy is waiting.
**Decisions:** `DECISIONS.md`, especially round 2 (23 Nov 2026) and 14 Dec 2026
**Builds on:** [newsdesk-p1.md](newsdesk-p1.md). **Later phases:** [newsdesk-roadmap.md](newsdesk-roadmap.md)

## Goal

The digest gains re-post ideas, the priority topics, a summary of the economics news and links to the latest headline and notable data releases. The news is polled on every collect run, so history builds up before the summariser needs it. The search app's catalogue updates itself twice a week, and every part of the repo can embed text through OpenRouter.

## Done when

- The 07:30 digest has carried the new sections on 3 consecutive working days, and Josh has judged the stories and re-post ideas worth reading on each.
- The source-empty alarm is deployed and has been tripped once.
- The catalogue update has run on schedule at least once and committed its results.
- `uv run pytest` passes in `newsdesk/` and `backend/`.
- `newsdesk/README.md` covers the news side, the keys it needs and what it costs.

## Steps

Each step ends on its completion criterion. The order is steps 2–5 and 12, then 8 and 9, which put the news in the digest, then 6, 7 and 13, which add the re-post ideas. Josh moved the news first on 18 Dec, so colleagues can trial it (`DECISIONS.md`). Steps 10 and 11 don't depend on them, so another agent can take them in a separate worktree.

- [x] **1. [Josh] Do the setup.** Done 14 Dec.
  1. Attach the Bedrock policy: `aws iam put-user-policy --user-name <your IAM user> --policy-name newsdesk-bedrock --policy-document file://newsdesk/local/newsdesk-bedrock-policy.json`. It lets your user call Claude Opus 5.5 in London, check model access, and enable the model on its first call.
  2. If the account has never used an Anthropic model on Bedrock, submit the one-time use-case form: Bedrock console, eu-west-2, Model catalog, Claude Opus 5.5.
  3. Add the two keys the Newsdesk needs to SSM, as `SecureString` parameters in eu-west-2. Claude needs no key, because the function's own AWS permissions cover Bedrock.
     - `/newsdesk/openrouter-api-key`, for embeddings
     - `/newsdesk/pinecone-api-key`: a read-only key if the Pinecone console offers one, or else the existing key

     An OpenAI fallback key (`/newsdesk/openai-api-key`) is optional. Leave it out unless OpenRouter lets us down.
  4. An agent then sends one short request to Claude through Bedrock and checks the reply.

  *Done when* that request returns and the two parameters exist.

- [x] **2. Poll the news feeds.** Done 14 Dec for 8 feeds. The Guardian's two were dropped (`DECISIONS.md`, 14 Dec).
  - List the feeds in code, each with its news source's name, and document them in `newsdesk/NEWS_SOURCES.md`.
  - On every collect run, fetch each feed with browser-like headers, sending `If-None-Match` or `If-Modified-Since` where the feed supports them.
  - Store each news item: news source, link, headline, standfirst, publish time and when it was first seen. Store nothing else from the article.
  - Treat the same link appearing in two feeds, such as BBC Business and BBC Economy, as one news item, and record both feeds.
  - Ignore items more than 7 days old. The Economist's feed returns about 300 items going back months, and the Bank of England's goes back to September.
  - A failing feed is recorded and skipped; it never fails the run.
  - Archive each response gzipped under `raw/feeds/<source>/YYYY/MM/DD/HHMM.xml.gz`, as is done for the homepage.
  - Save one trimmed response per feed as a test fixture.

  *Done when* tests cover every feed's fixture, a link appearing in two feeds, the 7-day cut-off and a failing feed, and `uv run newsdesk collect --local` stores items from all 10 feeds.

- [x] **3. Deploy the feed polling.** Deployed 14 Dec. Ship step 2 straight away, so news history builds up while the summariser is written.
  - Add the source-empty alarm. A news source counts as empty when every poll in the last 24 hours failed or found no items from the last 7 days; "not modified" counts as healthy. Quiet sources such as the Bank of England don't trigger it. The run publishes how many sources are empty, and the alarm fires at 1 or more. It holds its state between collects, so a broken feed sends one email rather than one every 2 hours.
  - Add each source's state to the digest's health line.
  - Check the run still finishes well inside its timeout with 10 extra fetches.

  *Done when* the deployed collect runs store news items in S3, and the new alarm has been tripped once.

- [x] **4. Draft the priority topics.** Done 14 Dec. Josh reviewed the three drafted topics and added two more (`DECISIONS.md`, 14 Dec).
  - Write `newsdesk/src/newsdesk/priority_topics.yaml` with the topics in `DECISIONS.md` round 1, and the two added on 14 Dec.
  - Give each a name, a one-line description and a few example phrasings that a matching headline might use.

  *Done when* Josh has approved the file.

- [ ] **5. Group the news into stories.**
  - Read the `claude-api` skill before writing any Claude code.
  - Call Claude Opus 5.5 through Bedrock in eu-west-2 (see *Reference*), with structured output.
  - The input is the news items since the previous digest, so Monday's digest covers the weekend.
  - The output is about 5 ranked stories, each with:
    - a headline and a summary of 2–3 sentences
    - the news items it draws on
    - whether it has an economic angle
    - the priority topic it matches, if any
  - Stories with no economic angle are dropped, unless they match a priority topic.
  - The prompt carries a short style brief, written fresh in the spirit of `writing_guide.md`: answer first, concrete wording, British English. It doesn't copy the guide.
  - Tests use a stand-in Claude client. They check which news items are sent and how the reply is validated and stored.
  - `uv run newsdesk stories --deployed` (or `--local`) writes the stories to `newsdesk/local/stories-<date>-<time>.html`, with the tokens used and the cost. `--deployed` reads a copy of the deployed database, so dry runs see the real news history; the copy is never written back.

  *Done when* Josh has read the dry-run stories for at least 3 different days of real news and approved them.

- [ ] **6. Match stories to ECO articles (test first).**
  - Embed each story's summary (step 10's embedding client), and fetch the 10 closest ECO articles from Pinecone with their metadata.
  - Apply the mild boost for ECO articles from the last 2 years. Propose the formula to Josh before building it.
  - Apply the exclusions in `DECISIONS.md` round 2. Leave out any article that:
    - is on the homepage now
    - arrived on the homepage in the last 30 days
    - has the main category "News". A Pinecone metadata filter can do this; 110 articles have it.
  - An article recommended in the previous 5 working days can be recommended again only as a marked repeat (see the same round).

  *Done when* tests cover each exclusion, the repeat rule and the boost, and a dry run lists each story's candidates.

- [ ] **7. Pick the re-post ideas.**
  - A second Claude call picks 0–2 candidates per story and writes a one-line reason for each.
  - Each idea shows its article's publish date. Articles over 2 years old get a "check the figures still hold" note.
  - Record every idea in the database, for the repeat rule now and take-up in P4.

  *Done when* Josh has approved the ideas in dry runs on 3 days of real news.

- [x] **8. Add the news to the digest.** Done 18 Dec, before steps 6 and 7 (`DECISIONS.md`, 18 Dec). Josh approved the dry-run digest, asking for more space between sections and a list of the sections at the top.
  - Sections, in the order `DECISIONS.md` gives, with the re-post ideas left for step 13:
    1. status
    2. homepage map
    3. news in brief: Priority topics, Economics news, then New data
    4. priority topics
    5. economics news
    6. data releases: those out since the last digest (step 12)
    7. New on ECO
    8. health line

    The data releases due in the next 7 days come in P3.
  - A digest run groups the news into stories with Claude before building the digest. If that fails, the digest still goes out and says so.
  - The email's cards are tables, as Outlook ignores the stories page's flexbox. Each story lists its 5 newest news items, then how many more.
  - The fonts follow `DECISIONS.md` (14 Dec): Roboto from Google Fonts, and Circular Std only where it's installed.
  - `uv run newsdesk digest --deployed --dry-run` builds the digest from a copy of the deployed database, without sending it.

  *Done when* Josh has approved a dry-run digest built from live data.

- [ ] **9. Deploy the news in the digest.** Deployed 18 Dec at 11:09 UTC; the 3-day watch starts with Monday's digest.
  - Give the function's role permission to call `anthropic.claude-opus-5-5` in eu-west-2.
  - Raise the timeout from 120 to 600 seconds. On 18 Dec the stories took 80–90 seconds, and the client allows two tries of 240 seconds each.
  - Log each digest's token use and cost.
  - Deploy with `./package.sh && sam deploy`: Josh, or an agent when Josh asks. Then watch the first digest's run in the logs.

  *Done when* the deployed digest has carried the news on 3 consecutive working days, and Josh has judged it worth reading on each.

- [ ] **10. Embed through OpenRouter.** The backend part was done 14 Dec. Still to do: the Newsdesk's client (with step 6), and the search API's environment and redeploy (Josh). Josh's decision of 14 Dec: OpenRouter by default, OpenAI kept as a fallback.
  - One way to embed for the Newsdesk, and one for `backend/` (the search API and `update_articles.py`). Each uses OpenRouter (`openai/text-embedding-3-small`) when an OpenRouter key is set, and OpenAI otherwise.
  - The vectors must match the Pinecone index. On 14 Dec they matched exactly (see *Reference*).
  - Tests cover choosing the provider.
  - The search API needs `OPENROUTER_API_KEY` in its Elastic Beanstalk environment and a redeploy, which Josh does.
  - Before that redeploy, check that the API image still builds: the move to Python 3.13 in October hasn't been tested.

  *Done when* the deployed search API answers queries through OpenRouter, and `update_articles.py --dry-run` works with either key.

- [ ] **11. Automate the catalogue update.** As set out in `DECISIONS.md` round 3:
  - Add a minimum-age option to `update_articles.py`, so it skips posts published less than 24 hours earlier.
  - Add a GitHub Actions workflow on cron `0 6 * * 1,4` (UTC), running `check`, the update, a commit to `main`, then `--upload-s3`.
  - Authenticate to AWS through GitHub's OIDC, with a role that can only write the S3 path `--upload-s3` uses. Keep the OpenRouter and Pinecone keys in GitHub secrets.
  - The Elastic Beanstalk restart stays manual.

  *Done when* a scheduled run has updated the catalogue and committed the result, and a failing `check` has been seen to stop the run.

- [ ] **12. Add the ONS data releases.** Added 16 Dec (`DECISIONS.md`). It builds on step 5 and must be done before step 8.
  - On each digest, read the ONS release calendar API for the data releases published since the last digest. Leave out time series releases and cancelled ones.
  - Mark the headline releases by series name, the part of the title before the last colon, ignoring case and punctuation. The ONS varies the name slightly, e.g. "UK Labour Market" and "UK Labour market", or "Retail sales, Great Britain" and "Retail Sales; Great Britain". Keep the list in a YAML file in the package, naming the bulletin to link where a release has several.
  - Take each release's bulletin link from its release page's JSON, preferring the release's own bulletin over older related articles, which some pages list first. For each headline release, also read the main points of all its bulletins from their HTML (bulletins have no JSON), or the overview where a bulletin has no main points, as the labour market overview does.
  - Send the data releases to Claude in the stories call: headline releases with their main points, the others with their title and calendar summary. Claude:
    - lists the data releases each story draws on
    - writes one line of figures for each headline release
    - picks up to 3 notable releases, sparingly, with a line on why each matters
  - The code keeps every headline release and the first 3 notable releases, and drops ids that weren't sent.
  - Store the data releases shown and the stories' links to them.
  - The stories page lists each story's bulletins first among its sources, and adds a Data section of the releases out since the last digest.
  - Fetch politely, as for the feeds. A failing ONS request is recorded and skipped, and never fails the run; the release then links to its calendar page.
  - Save trimmed fixtures: a calendar response, the CPI and labour market release pages, and their bulletins.

  *Done when* tests cover matching headline releases (with the name variants), choosing the bulletin, reading the main points, the cap on notable releases and a failing ONS request, and Josh has approved a dry run that includes a headline release.

- [ ] **13. Add the re-post ideas to the digest.** Split out of step 8 on 18 Dec. It follows step 7.
  - Add the re-post ideas as section 2, after the status.
  - The subject line adds the number of ideas, e.g. "ECO digest Tue 5 Jan: homepage stale (3 days), 5 re-post ideas".
  - When the Pinecone index is behind WordPress, the digest says so.
  - Give the function's role permission to read the OpenRouter and Pinecone keys in SSM.
  - Measure a digest run with both Claude calls, and check it still fits the timeout with room to spare.
  - Deploy.

  *Done when* every point under **Done when** that concerns the digest holds.

## Reference

### News sources

[`newsdesk/NEWS_SOURCES.md`](../../newsdesk/NEWS_SOURCES.md) lists each feed and explains how it's fetched, its quirks and how to avoid being blocked.

### Claude on Bedrock (checked 14 Dec 2026)

- Since September 2026 Claude Opus 5.5 runs in London (eu-west-2) on the `bedrock-runtime` endpoint, under the model ID `anthropic.claude-opus-5-5`. Calling it there keeps the news text in the UK, and needs no cross-region inference profile.
- The `bedrock-mantle` endpoint serves Opus 5.5 only in us-east-1 and ap-southeast-4, so the Newsdesk doesn't use it.
- An account's first call to an Anthropic model needs the one-time use-case form, plus `aws-marketplace:Subscribe` for whoever makes that first call. Later callers, including the Lambda function, need only `bedrock:InvokeModel`.
- Josh's IAM user got its Bedrock permissions on 14 Dec, from the policy in step 1. The account's use-case form was already submitted, and the first call worked. The Lambda function's role still needs `bedrock:InvokeModel`, which step 5 adds to `template.yaml`.

### Embeddings

- OpenRouter serves OpenAI's `text-embedding-3-small` as `openai/text-embedding-3-small`. The OpenAI Python SDK reaches it with `base_url="https://openrouter.ai/api/v1"`.
- On 14 Dec two test texts embedded both ways gave 1,536 dimensions and a cosine similarity of 1.000000, with differences of at most 1.2e-4. That's ordinary noise, so OpenRouter's vectors match the Pinecone index.
- Pinecone's `eco-articles` index (1,536 dimensions) holds this metadata for each article: `title`, `url`, `date`, `main_category`, `secondary_categories`, `charts` and `teaser`.

### Open questions, to settle at their step

- The recency boost's formula (step 6).
- Whether Pinecone's plan offers read-only keys (step 1).

### ONS data releases (checked 16 Dec 2026)

- **Release calendar:** `https://api.beta.ons.gov.uk/v1/search/releases`, with no key. `release-type=type-published` (or `type-upcoming`), `fromDate` and `toDate` (dates only), `limit` and `sort=release_date_asc` work. Each release has a `uri` such as `/releases/consumerpriceinflationuknovember2026`, a title, a summary and a `release_date` in UTC.
- **Release page JSON:** `https://www.ons.gov.uk<uri>/data` lists the release's bulletins (or articles) under `related_documents`, and gives `next_release`. CPI has one bulletin; the labour market release has four, among them "Labour market overview, UK".
- **Bulletins:** the `/data` JSON that bulletin pages used to have now returns 404. The HTML has a "1. Main points" section with the headline figures.
- **Timing:** the ONS publishes market-sensitive releases (CPI, PPI, the labour market, GDP, retail sales, the public finances, the balance of payments) at 07:00 UK time, and the rest at 09:30. So the 07:30 digest can link that morning's headline release, even when the news feeds haven't covered it yet.
- **Volume:** 285 releases from 1 Sep to 16 Dec 2026, about four a working day, more than half of them outside the headline list. Most headline releases also have a separate "time series" release, which is left out.
- **Reuse:** ONS content is under the Open Government Licence. `www.ons.gov.uk` has no `robots.txt`.

## Progress notes

- 2026-12-14: plan written. Claude Opus 5.5 is confirmed in London on `bedrock-runtime`, and OpenRouter's embeddings are confirmed identical to OpenAI's. The Bedrock policy for Josh's user is at `newsdesk/local/newsdesk-bedrock-policy.json` (gitignored). Next: step 1.
- 2026-12-14 (later):
  - **Step 2 done, for 8 feeds.** Each collect polls the feeds in parallel and stores the news items from the last 7 days in `news_items`, with the news sources that carried them in `news_item_sources`. It records each poll's outcome in `news_polls` and archives each feed. A live local run stored 144 items in about half a second, and 18 of them came from more than one source. `newsdesk/README.md` describes it.
  - **Step 3 built:** the source-empty alarm in `template.yaml`, the `EmptyNewsSources` metric, and the news part of the health line. 149 tests pass.
  - **Blocked:** writing the API keys to SSM (step 1.3) was blocked by Claude Code's auto-mode safety check. Josh has the command to run it himself.

  Next: Josh decides about the Guardian, attaches the Bedrock policy and approves the step 3 deploy.
- 2026-12-14 (evening):
  - **Step 4 drafted:** `newsdesk/src/newsdesk/priority_topics.yaml`, for Josh to review.
  - **Step 10, the backend part:**
    - `ArticleEmbeddingProcessor` uses OpenRouter when `OPENROUTER_API_KEY` is set, and OpenAI otherwise.
    - The tracking file still records `text-embedding-3-small`, so nothing gets re-embedded.
    - Tests cover choosing the provider.
    - `inspect_pipeline.py search` through OpenRouter returned sensible matches from the live index. Two of them were "News" posts, so step 6's exclusion is needed.
    - The deployed search API is unchanged until its Elastic Beanstalk environment gets `OPENROUTER_API_KEY`.
- 2026-12-14 (night):
  - **`newsdesk/NEWS_SOURCES.md` written**, at Josh's request. It covers how each source is fetched, its quirks, the AI-crawler rules in the FT's and The Economist's `robots.txt` files, and how to avoid being blocked. A test keeps it in step with `NEWS_SOURCES`.
  - **Polite fetching:** feeds on the same site are now fetched one at a time, 1 second apart, because the FT's `robots.txt` asks for a crawl delay of 1 second.
  - **Keys:** step 1.3 now needs only the OpenRouter and Pinecone keys.
- 2026-12-14 (night, later): **step 3 deployed.**
  - A collect on Lambda polled all 8 sources from AWS and stored 144 news items with no failures, in 4 seconds including the spacing. It archived the feeds under `raw/feeds/` (about 75 KB per run) and reported `EmptyNewsSources` 0.
  - The empty news source alarm was tripped once with a test datapoint at 13:27 UTC, and it emailed. It should clear at the 14:00 collect.

  Next: step 5 (stories), once step 1 is done and Josh has reviewed the priority topics.
- 2026-12-14 (evening): **step 1 done.**
  - Josh attached the `newsdesk-bedrock` policy and put `/newsdesk/openrouter-api-key` and `/newsdesk/pinecone-api-key` in SSM. Checked without reading the values out: both are `SecureString` parameters of the expected shape.
  - A one-line request to Claude Opus 5.5 through `bedrock-runtime` in eu-west-2 replied "ready".

  - **The Guardian dropped.** Josh first chose its Open Platform API, but its terms require deleting content within 24 hours. After reading them, Josh dropped the Guardian instead (`DECISIONS.md`).

  Next: step 5, once Josh has reviewed the priority topics. Separately, the search API still needs `OPENROUTER_API_KEY` (step 10).
- 2026-12-14 (evening, later):
  - **Step 4 done.** Josh reviewed the priority topics and added two: debt and government bond markets, and official statistics and data quality (`DECISIONS.md`). The file moved into the package, as `newsdesk/src/newsdesk/priority_topics.yaml`, so it ships with the Lambda function.
  - **Step 10, the search API.** Josh added `OPENROUTER_API_KEY` to `Search-app-env`, which is Green. But the environment still runs `search-app-v1.4-20240220`, an image from February 2024 that ignores the key, so live searches still embed through OpenAI until a new image is deployed.
    - Docker isn't on Josh's Mac, so instead `requirements.txt` was installed into a fresh Python 3.13 environment. `app/` was then run on its own, as the image has it, with only the OpenRouter and Pinecone keys and the S3 settings.
    - That found a startup crash in the code from October: the tracking file's `data/` folder doesn't exist in the image. Fixed, with a test.
    - After the fix, the API loaded 1,111 articles from S3 and answered a search through OpenRouter.
  - **Step 5 built**, test first: `stories.py`, the brief to Claude in `templates/stories_brief.txt`, three tables for stories, and `newsdesk stories`. The code (not Claude) keeps the top 5 economics stories plus every story matching a priority topic, drops news item ids that weren't sent, and fails without storing anything on a refusal or a cut-off reply. The Lambda package still builds (25 MB).
  - **First dry run** on the deployed database: 47 news items gave 8 stories in 34 seconds. It used 6,228 input and 2,675 output tokens, about $0.09 at the estimated price. Afterwards the brief gained British date style ("17 December" rather than "December 17").

  - **Josh's review of the first run:** the page looks great and the links are useful, but it's too long. Josh's answers: keep opinion pieces when they match a priority topic, and councils' powers count as devolution (`DECISIONS.md`).
  - **Changes from that review**, test first:
    - Each story gets a one-line gist, and the page opens with them as an "In brief" list, then the detail.
    - Summaries are capped at 50 words.
    - Each news item shows only its publisher and headline, so "FT: …" rather than "FT global economy, FT UK economy · Mon 14 Dec 15:46: …".
    - A story made only of opinion pieces is kept only if it matches a priority topic.
    - The devolution topic now names councils' powers and funding.
  - **Second run** (16:54): 8 stories again, about $0.09. The FT column on green targets dropped out, and a story on US chip controls took its place.
  - **No feed gives author names**, so opinion pieces can't show their authors without fetching article pages (`NEWS_SOURCES.md`).

  - **Josh's second review:** fonts should be ECO's or LSE's, not Helvetica. Topic tags should be short, and sit at the top right of each card. News items need their dates back, as a short date. Headlines can use widely known abbreviations. All four are done, test first (`DECISIONS.md`); the third run (17:17, about $0.11) shows them.
  - **Claude through Josh's Anthropic API key?** Josh asked about using it alongside Bedrock, and has added `ANTHROPIC_API_KEY` to `Search-app-env`. That environment holds all its keys as plain-text environment variables. Recommended to Josh:
    - keep Bedrock as the deployed Newsdesk's only route;
    - remove the Anthropic key from `Search-app-env`, since the search API doesn't call Claude;
    - move the search API's keys to Parameter Store, which Elastic Beanstalk can load as environment variables at startup.

  - **End of day:**
    - Josh removed `ANTHROPIC_API_KEY` from `Search-app-env`, and will move its other keys to Parameter Store on 15 Dec.
    - All four alarms are OK; the empty news source alarm cleared at 14:27 UTC after its test.
    - The 16:00 collect wrote the database.

  Next:
  - Step 5: Josh reads the stories on two more days of news (the criterion is three): `uv run newsdesk stories --deployed` each day after the 07:30 digest.
  - Step 10: Josh moves the search API's keys to Parameter Store, as environment secrets, then builds and deploys its image from this branch.
  - Then step 6 (matching), test first, starting with the recency boost formula for Josh to approve.
- 2026-12-16:
  - **Deployed runs healthy.** 17 runs since 14 Dec 18:00, with no errors and all four alarms OK. The 15 and 16 Dec digests went out at 07:30. `Search-app-env` is unchanged since 14 Dec and still runs the February 2024 image.
  - **No stories run on 15 Dec**, so step 5 still has one approved day.
  - **Dry runs need `--since`.** By default `newsdesk stories` starts from the last digest. Run after 07:30, that's this morning's, which leaves only a few hours of news. To see what a digest would carry, pass the previous digest's time, e.g. `--since 2026-12-15T07:30`. The deployed digest isn't affected, because it makes its stories before it records itself.
  - **Day 2 run** (10:52, `--since 2026-12-15T07:30`): 62 news items gave 11 stories in 59 seconds, using 7,955 input and 4,787 output tokens, about $0.14. Six were economics stories and five matched only a priority topic, three of them Devolved nations.
  - **Josh's review of day 2:** "looks great". The priority stories were right: CPI first on the day of the new ONS figures, then pay. Josh asked for:
    - more separation between each summary and its news items. Of three layouts tried, Josh chose more space plus italic news items, now in the stories template.
    - links to the ONS bulletins behind stories, a section on new data releases, and one on the week's coming releases. Josh's decisions are in `DECISIONS.md` (16 Dec), and step 12 is new.
  - **ONS checked** (see *Reference*): the release calendar API, release page JSON and bulletin HTML give all that step 12 needs.
  - **Collect timing:** a collect stamps its news items with its run's start time, so the 07:30 digest includes the items its own collect finds. That's how today's 07:01 and 07:11 CPI reports made it in. The FT's 07:39 report on pay (15 Dec) missed that day's digest.

  - **Step 12 built**, test first at the three seams Josh agreed (`data_releases`, `make_stories`, `render_stories`). It adds 25 tests: 13 for reading ONS, on responses saved on 15 and 16 Dec, and 12 for the stories. Two existing tests were updated for the new reply shape, and all 202 pass. The stories page now lists each story's bulletins first among its sources, and ends with a Data releases section.
    - A live read of 15 Dec 07:30 to 16 Dec 13:00 took about 12 seconds for 10 releases. Two release pages list an older related article before the release's own bulletin, hence the preference for the release's own.
    - **Dry run** (13:03, `--since 2026-12-15T07:30`): 70 news items and 10 data releases gave 9 stories in 80 seconds, with 11,104 input and 5,515 output tokens, about $0.17. The inflation story cites the CPI and PPI bulletins and gives core CPI from the main points. Claude picked 3 notable releases: trade by nation and region, private rent affordability, and business dynamism and productivity.
  - **In brief layout:** of four layouts tried on the 13:03 page, Josh chose tags in a column of their own, with rows ruled. Each card's tags moved up into its top right corner (`DECISIONS.md`). 203 tests pass.
  - **In brief options, for Josh to decide:** the 13:03 stories re-rendered with the brief split into priority topics and economics news, with the day's headline figures added, and with both (`newsdesk/local/stories-2026-12-16-1303-brief-options.html`). Splitting means the cards follow the same order and numbering. The figures need a short name for each headline release, as priority topics have tags.
  - **For step 9:** the whole stories step took 80 seconds, against the function's 120-second timeout, and step 7 adds a second Claude call.

  Next:
  - Step 12: Josh reviews the 13:03 page. If approved, tick step 12.
  - Step 5: day 3's run on 17 Dec, with `--since 2026-12-16T07:30`, for Josh to review.
  - Step 10: as before.
- 2026-12-18:
  - **Deployed runs healthy.** The 17 and 18 Dec digests went out at 07:30, every collect ran on schedule, the function had no errors (longest run 11 seconds), and all four alarms are OK.
  - **In brief, option 4.** Josh chose the split with the headline figures, and renamed "Growth Lab priorities" to "Priority topics", as the digest is shared with ECO (`DECISIONS.md`, 18 Dec, with the options compared). Built test first: the stories page groups the stories in brief and in detail, numbers them in that order, and ends the In brief list with New data. Each headline release now has a short tag in `headline_releases.yaml`. 4 tests added and 1 rewritten; all 207 pass.
  - **Day 3 dry run** (10:09, `--since 2026-12-17T07:30`): 79 news items and 12 data releases gave 8 stories, 3 of them matching a priority topic, with 11,420 input and 6,088 output tokens, about $0.18. Retail sales was the headline release, with its figures under New data; Claude picked 3 notable releases. The run took 88 seconds, including the database copy and the ONS requests.
  - **For step 9:** the stories step is now 80–90 seconds against the function's 120-second timeout, before step 7 adds a second Claude call.

  - **Josh's review of the split:** the Bank of England's rate decision should be a priority topic, so interest rates joined the debt topic (*Debt and rates*). Josh also moved the news into the digest ahead of the re-post ideas, so colleagues can trial it first (`DECISIONS.md`, 18 Dec). Steps 8 and 9 now come before 6 and 7, and step 13 adds the re-post ideas later.
  - **Step 8 built**, test first at the existing seams (`build_digest` with `render_html` and `render_text`, and `handler.run`). It adds 14 tests, and all 221 pass:
    - A digest run makes the stories, then builds the digest with them. Any failure there is logged, and the digest goes out saying the news couldn't be summarised.
    - The email gains the news in brief, the two groups of stories as cards and the data releases, in its HTML and text versions.
    - Each card lists its story's 5 newest news items, then says how many more.
    - The email's fonts now follow the 14 Dec decision.
    - `ShownNews`, in `stories.py`, gives the stories page and the digest the same groups, numbers, tags and sources.
  - **Step 9 prepared:** `template.yaml` lets the function call Claude in London and raises its timeout to 600 seconds. The Claude client allows two tries of 240 seconds each. `sam validate --lint` passes, and `package.sh` builds a 25 MB package with Claude's SDK. Nothing is deployed.
  - **Dry-run digest** (`digest --deployed --dry-run --since 2026-12-17T07:30`): 79 news items gave 9 stories in about 80 seconds, for about $0.18. The rate decision now leads, tagged *Debt and rates*. The email is `newsdesk/local/digest-2026-12-18.html`.

  - **Josh approved the dry-run digest** ("looks good"), asking for more space between the homepage map and the news, and a list of what's in the digest at the top. The digest now opens with its sections and their counts, each linked, and space and a hairline separate the homepage, the news and New on ECO. 2 tests added; all 223 pass. Step 8 is done.

  - **Step 9 deployed**, at Josh's request, from commit `7547df7`. The change set held only the function's new code, its 600-second timeout and its permission to call Claude, besides copied metadata; the stack update finished at 11:09 UTC.
  - **Test digest** sent at Josh's request (invoked at 11:09 UTC, `{"run": "digest"}`): 11 news items since that morning's 07:30 digest gave 4 stories, using 5,095 input and 2,011 output tokens, about $0.07. The run took 45 seconds, used 224 MB of its 512 MB, and logged no errors or warnings. It went to both recipients, and it counts as the last digest, so Monday's covers the news since 11:10 on Friday.

  Next:
  - Step 9: watch the 07:30 digests on 21–23 Dec in the logs (stories, tokens, cost, duration), and get Josh's verdict on each.
  - Josh reviews the 18 Dec stories page (`newsdesk/local/stories-2026-12-18-1009.html`). Approval completes step 5 (its third day) and step 12 (a dry run with a headline release).
  - Then step 6 (matching), test first, starting with the recency boost formula for Josh to approve.
  - Step 10: Josh moves the search API's keys to Parameter Store and redeploys it.
