# Newsdesk P2: news and re-post ideas

**Status:** in progress. Steps 1–4 are done, and the feed polling (8 feeds) is deployed. Step 5 is next. The backend part of step 10 is done, and the search API's redeploy is waiting.
**Decisions:** `DECISIONS.md`, especially round 2 (23 Nov 2026) and 14 Dec 2026
**Builds on:** [newsdesk-p1.md](newsdesk-p1.md). **Later phases:** [newsdesk-roadmap.md](newsdesk-roadmap.md)

## Goal

The digest gains re-post ideas, Growth Lab priorities and a summary of the economics news. The news is polled on every collect run, so history builds up before the summariser needs it. The search app's catalogue updates itself twice a week, and every part of the repo can embed text through OpenRouter.

## Done when

- The 07:30 digest has carried the new sections on 3 consecutive working days, and Josh has judged the stories and re-post ideas worth reading on each.
- The source-empty alarm is deployed and has been tripped once.
- The catalogue update has run on schedule at least once and committed its results.
- `uv run pytest` passes in `newsdesk/` and `backend/`.
- `newsdesk/README.md` covers the news side, the keys it needs and what it costs.

## Steps

Each step ends on its completion criterion. Steps 2–9 run in order. Steps 10 and 11 don't depend on them, so another agent can take them in a separate worktree.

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

- [ ] **8. Add the new sections to the digest.**
  - Sections, in the order `DECISIONS.md` gives:
    1. status
    2. re-post ideas
    3. homepage map
    4. Growth Lab priorities
    5. economics news
    6. New on ECO
    7. health line

    Key dates come in P3.
  - The subject line adds the number of ideas, e.g. "ECO digest Tue 5 Jan: homepage stale (3 days), 5 re-post ideas".
  - When the Pinecone index is behind WordPress, the digest says so.

  *Done when* Josh has approved a dry-run digest built from live data.

- [ ] **9. Deploy the new digest.**
  - Give the function's role permission to call `anthropic.claude-opus-5-5` in eu-west-2 and to read the three keys.
  - Raise the timeout to suit two Claude calls; measure first, then allow plenty of headroom.
  - Log each digest's token use and cost.

  *Done when* every point under **Done when** that concerns the digest holds.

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
