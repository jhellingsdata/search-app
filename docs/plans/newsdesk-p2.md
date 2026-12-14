# Newsdesk P2: news and re-post ideas

**Status:** not started. Step 1 (setup) is next, and steps 10–11 can start at any time.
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

- [ ] **1. [Josh] Do the setup.**
  1. Attach the Bedrock policy: `aws iam put-user-policy --user-name <your IAM user> --policy-name newsdesk-bedrock --policy-document file://newsdesk/local/newsdesk-bedrock-policy.json`. It lets your user call Claude Opus 5.5 in London, check model access, and enable the model on its first call.
  2. If the account has never used an Anthropic model on Bedrock, submit the one-time use-case form: Bedrock console, eu-west-2, Model catalog, Claude Opus 5.5.
  3. Add the keys to SSM as `SecureString` parameters in eu-west-2:
     - `/newsdesk/openrouter-api-key`
     - `/newsdesk/openai-api-key`, the fallback
     - `/newsdesk/pinecone-api-key`: a read-only key if Pinecone's plan offers one, or else the existing key
  4. An agent then sends one short request to Claude through Bedrock and checks the reply.

  *Done when* that request returns and the three parameters exist.

- [ ] **2. Poll the news feeds.**
  - List the 10 feeds (see *Reference*) in code, each with its news source's name.
  - On every collect run, fetch each feed with browser-like headers, sending `If-None-Match` or `If-Modified-Since` where the feed supports them.
  - Store each news item: news source, link, headline, standfirst, publish time and when it was first seen. Store nothing else from the article.
  - Treat the same link appearing in two feeds, such as BBC Business and BBC Economy, as one news item, and record both feeds.
  - On a feed's first fetch, ignore items more than 7 days old. The Economist's feed returns about 300 items, mostly old.
  - A failing feed is recorded and skipped; it never fails the run.
  - Archive each response gzipped under `raw/feeds/<source>/YYYY/MM/DD/HHMM.xml.gz`, as is done for the homepage.
  - Save one trimmed response per feed as a test fixture.

  *Done when* tests cover every feed's fixture, a link appearing in two feeds, the 7-day cut-off and a failing feed, and `uv run newsdesk collect --local` stores items from all 10 feeds.

- [ ] **3. Deploy the feed polling.** Ship step 2 straight away, so news history builds up while the summariser is written.
  - Add the source-empty alarm: the run publishes how many news sources have produced no new item in 24 hours, and the alarm fires at 1 or more.
  - Add each source's state to the digest's health line.
  - Check the run still finishes well inside its timeout with 10 extra fetches.

  *Done when* the deployed collect runs store news items in S3, and the new alarm has been tripped once.

- [ ] **4. Draft the priority topics.**
  - Write `newsdesk/priority_topics.yaml` with the three topics in `DECISIONS.md` round 1.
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
  - `uv run newsdesk stories --local --dry-run` writes the stories to `newsdesk/local/stories-<date>.html`, with the tokens used and the cost.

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

- [ ] **10. Embed through OpenRouter.** Josh's decision of 14 Dec: OpenRouter by default, OpenAI kept as a fallback.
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

### News feeds (each checked on 23 Nov 2026)

| News source | Feed |
|---|---|
| BBC Business | `https://feeds.bbci.co.uk/news/business/rss.xml` |
| BBC Economy | `https://feeds.bbci.co.uk/news/business/economy/rss.xml` |
| BBC Politics | `https://feeds.bbci.co.uk/news/politics/rss.xml` |
| FT UK economy | `https://www.ft.com/uk-economy?format=rss` |
| FT UK politics | `https://www.ft.com/uk-politics?format=rss` |
| FT global economy | `https://www.ft.com/global-economy?format=rss` |
| Guardian Economics | `https://www.theguardian.com/business/economics/rss` |
| Guardian Politics | `https://www.theguardian.com/politics/rss` |
| The Economist, Britain | `https://www.economist.com/britain/rss.xml` |
| Bank of England news | `https://www.bankofengland.co.uk/rss/news` |

### Claude on Bedrock (checked 14 Dec 2026)

- Since September 2026 Claude Opus 5.5 runs in London (eu-west-2) on the `bedrock-runtime` endpoint, under the model ID `anthropic.claude-opus-5-5`. Calling it there keeps the news text in the UK, and needs no cross-region inference profile.
- The `bedrock-mantle` endpoint serves Opus 5.5 only in us-east-1 and ap-southeast-4, so the Newsdesk doesn't use it.
- An account's first call to an Anthropic model needs the one-time use-case form, plus `aws-marketplace:Subscribe` for whoever makes that first call. Later callers, including the Lambda function, need only `bedrock:InvokeModel`.
- On 14 Dec Josh's IAM user had no Bedrock permissions. The policy in step 1 adds them.

### Embeddings

- OpenRouter serves OpenAI's `text-embedding-3-small` as `openai/text-embedding-3-small`. The OpenAI Python SDK reaches it with `base_url="https://openrouter.ai/api/v1"`.
- On 14 Dec two test texts embedded both ways gave 1,536 dimensions and a cosine similarity of 1.000000, with differences of at most 1.2e-4. That's ordinary noise, so OpenRouter's vectors match the Pinecone index.
- Pinecone's `eco-articles` index (1,536 dimensions) holds this metadata for each article: `title`, `url`, `date`, `main_category`, `secondary_categories`, `charts` and `teaser`.

### Open questions, to settle at their step

- The recency boost's formula (step 6).
- Whether Pinecone's plan offers read-only keys (step 1).

## Progress notes

- 2026-12-14: plan written. Claude Opus 5.5 is confirmed in London on `bedrock-runtime`, and OpenRouter's embeddings are confirmed identical to OpenAI's. The Bedrock policy for Josh's user is at `newsdesk/local/newsdesk-bedrock-policy.json` (gitignored). Next: step 1.
