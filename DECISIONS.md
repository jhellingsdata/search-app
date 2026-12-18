# Decisions

One line per decision, newest first. Hard-to-reverse decisions also get an ADR in [`docs/adr/`](docs/adr/), linked from their line. Domain terms are defined in [`GLOSSARY.md`](GLOSSARY.md).

## 2026-12-18: The In brief list

- **In brief in three groups:** Priority topics first, then Economics news, then New data, which gives the day's headline figures. The stories in detail follow the same groups, and the numbers run in that order rather than Claude's. This keeps the separate news sections of round 4's digest layout.
  - *Why:* some economics stories have no clear link to the Growth Lab's research, so the stories matching a priority topic are called out on their own.
  - *The cost:* a big economics story can sit below a minor priority one. On 18 Dec, the day's biggest economics stories came 4th and 5th, after three priority stories.
  - *Options compared* on the 16 Dec stories. The page is kept locally, as it holds digest contents: `newsdesk/local/stories-2026-12-16-1303-brief-options.html`.
    1. one list in Claude's order, with tags: the layout before
    2. split into the two groups
    3. one list, plus the headline figures. This kept Claude's order, but it would have merged round 4's two news sections.
    4. split, plus the headline figures: chosen

    Each option's whole page sits beside it, linked from it.
- **"Priority topics", not "Growth Lab priorities":** the digest section and the In brief group are called *Priority topics*. It's shorter, and the digest is shared with ECO. This renames section 4 of round 4's digest layout.
- **Interest rates join the debt topic:** the priority topic is now *Debt, interest rates and government bond markets*, tagged *Debt and rates*. It covers the Bank of England's Bank Rate decisions, its Monetary Policy Committee's votes and speeches, and what markets expect rates to do next.
  - *Why:* Josh asked for Bank Rate decisions as a priority topic. On 18 Dec the Bank's decision came 5th, after three priority stories.
  - *One topic, not two:* a Bank Rate decision and the gilt yields it moves are one subject, and each story matches only one topic.
  - *Prices example reworded:* its example about the Bank of England now leaves the Bank out, so rate decisions go to the debt and rates topic.
  - *Other central banks stay out:* their decisions, such as the ECB's rise on 17 Dec, stay in the economics news unless Josh says otherwise.
- **News before re-post ideas:** the digest carries the news before the re-post ideas are built. That means the news in brief, the priority topics, the economics news and the data releases. Colleagues can trial the news summaries and give feedback first. P2's steps 8 and 9 now come before steps 6 and 7, and the re-post ideas follow in step 13.
- **Where the news sits:** after the homepage map, the digest gives the news in brief, then Priority topics, Economics news and Data releases, then New on ECO.
- **Contents at the top:** the digest is long now, so it opens with its sections listed, each with how many stories, data releases or articles it holds, e.g. "Priority topics (4)". Each name links to its section, in the mail apps that support such links.
- **Space between sections:** more space above each section and between story cards. Space and a hairline separate the digest's three parts: the homepage, the news, and New on ECO.
- **News items in the email:** each story lists its 5 newest news items, then says how many more there are; the stories page lists them all. On 18 Dec one story drew on 21.
- **If the news fails, the digest still goes out:** it says the news couldn't be summarised, and the function's logs have the error.
- **Headline figures:** each headline release's line of figures goes under New data, named by a short tag such as *Consumer prices* or *Retail sales*, and links to its bulletin. The tags sit with the list of headline releases, as priority topics have theirs. A headline release without figures is left out of New data, but still appears in the Data section.

## 2026-12-16: ONS data releases, and the stories layout

- **Stories layout:** more space between stories, and between each summary and its news items. News items are set in italic, so they stand apart from the summary. Each story's tags sit in the top right corner of its card.
- **In brief layout:** each story's tags sit in a column of their own, before its gist, with a rule between stories. Josh chose this of four layouts tried. The list is a table, so the digest email can reuse it.
- **Data releases in the digest:** the digest gains a Data section in place of key dates, after the economics news. It comes in two parts:
  - *Out since the last digest:* every headline release, plus any notable releases. P2 builds this part.
  - *Due in the next 7 days:* P3's key dates, picked by the same rules. P3 follows P2 and starts with this part.
- **Headline releases:** the round 2 list, which the digest always covers:
  - consumer and producer price inflation
  - monthly GDP, and both quarterly GDP releases (the first estimate and the quarterly national accounts)
  - the labour market
  - the public sector finances
  - retail sales
- **Notable releases:** Claude picks up to 3 other data releases per digest, and may pick none. It looks for:
  - regional or local data, such as life expectancy for local areas (10 Dec 2026)
  - new or long-awaited datasets, such as the first Linked Employer-Employee Data release (23 Nov 2026)
  - releases bearing on a priority topic

  The ONS publishes several releases most working days, so the cap keeps the section short.
- **Links go to the bulletin:** each data release links to its bulletin, not its release calendar page. The labour market release has four bulletins; the digest links "Labour market overview, UK".
- **Stories cite data releases:** the data releases go to Claude with the news items. A story drawing on a release lists its bulletin first among its sources, and uses the release's main points for its figures.

## 2026-12-14: Newsdesk P1 deploy

- **Digest recipients:** from P1, the digest goes to Josh and one other address (in SSM, like every address), not to Josh alone. The full team rollout stays in P4.
- **Embeddings through OpenRouter:** everything that embeds text (the search API, the update pipeline and the Newsdesk) uses OpenRouter's `openai/text-embedding-3-small` when an OpenRouter key is set, and OpenAI directly otherwise. OpenRouter's credit is larger and topped up more readily. Its vectors matched OpenAI's exactly in a check on 14 Dec, so the Pinecone index stays valid.
- **Claude in London:** the Newsdesk calls Claude Opus 5.5 on Bedrock's `bedrock-runtime` endpoint in eu-west-2, where it has run since September 2026. News text stays in the UK, and no cross-region inference profile is needed. This settles the round 3 question about the region.
- **The Guardian dropped:** the Newsdesk doesn't poll the Guardian. Its feeds have refused the Newsdesk's requests (HTTP 403) since 14 Dec. Josh read the terms of its Open Platform API: a non-commercial, academic tool for limited internal use could fit them. But they require deleting content within 24 hours, which clashes with keeping news history, and the other sources already cover UK economics and politics. This changes the round 2 source list.
- **Priority topics, five not three:** Josh added two to the round 1 list:
  - debt and government bond markets
  - official statistics and data quality: official data and its problems in general (the Labour Force Survey, delayed releases such as regional productivity), not only how prices are measured. Stories about how prices are measured stay with the prices topic.

  The list lives in `newsdesk/src/newsdesk/priority_topics.yaml`.
- **Opinion pieces:** a story made only of opinion pieces is kept only if it matches a priority topic. Opinion pieces can still be among the news items behind a news story. No feed gives author names (checked 14 Dec), so showing them would mean fetching article pages, which the Newsdesk doesn't do.
- **Devolution includes local government:** councils' own powers and funding, such as taxing empty shops, count as English devolution.
- **Stories in brief, then in detail:** each story gets a one-line gist as well as its summary. The stories page, and later the digest, lists the gists first, then each story's summary and news items. Each news item shows its publisher, a short date and its headline, newest first, so it's clear when a later news item has overtaken an earlier one.
- **Short topic tags:** each priority topic has a tag of a word or two (Prices, Devolution, Devolved nations, Debt, Official data), shown at the top right of each story.
- **Abbreviations:** headlines and gists use widely known abbreviations, such as BoE, ONS, OBR, IMF, GDP and PM.
- **Fonts:** text uses Circular Std where it's installed, then Roboto loaded from Google Fonts, not Helvetica or Arial. Circular Std is licensed, so it can't be loaded from the web. Titles stay in Spectral, now loaded from Google Fonts too. This updates the 24 Nov digest style; the digest email follows in step 8.
- **Status labels:** each light is named in words, and the colours stay. Homepage and chart staleness read *Fresh*, *Update due* or *Stale*; new articles read *On track*, *Low* or *None*. The subject line uses the same words, e.g. "homepage update due (1 day)".

## 2026-11-24: Newsdesk P1 digest review

- **New-articles light:** green at 3 or more new articles in 7 days, amber at 1–2, red at none. To adjust after deploying if needed.
- **Bank holidays:** no digest on a bank holiday in England and Wales; the next digest covers the gap. Bank holidays come from GOV.UK's bank holidays API (`https://www.gov.uk/bank-holidays.json`).
- **Positions follow WordPress:** a site bug makes the Magazine card hide the article at position 5 rather than pushing it down. Until ECO's developers fix it, the Newsdesk numbers positions as editors set them, so the article cards skip position 5.
- **Chart staleness counts whole working days:** 0 on the working day the chart changes; after that, whole working days since the change, but at least 1. A chart changed at 13:00 on Monday reads 1 until 13:00 on Wednesday, then 2. Homepage staleness still counts working days by date: an article posted at any time yesterday reads 1 day in the morning digest.
- **Articles coming out of hiding:** while the Magazine card bug lasts, an article that appears beside the Magazine card just as its neighbour on the other side disappears has come out from behind it. It isn't an arrival and gets no badge, and its time on the homepage is estimated from its WordPress dates. A deliberate re-post placed exactly there at that moment would be missed; that's accepted as rare.
- **Asking ECO's developers:** fix the Magazine card bug. Exposing each article's homepage position in the REST API (ideally with when an editor last set it) would help more than tying it to the modified date.
- **Digest style:** the digest uses ECO's fonts (Circular Std, with Spectral for titles) and colours from the ECOvisualisations guidelines, not a generic palette.

## 2026-11-23: Newsdesk P1 build

- **Test seams:** the test-first parts of P1 are tested through three functions: `parse_homepage` (HTML to snapshot), `detect_arrivals` (two snapshots to arrivals) and `homepage_status` (history to the status figures). Tests feed them saved fixtures, with no network or database.

## 2026-11-23: Newsdesk scoping (round 4, final)

- **Digest layout:** the subject line carries the day's status, e.g. "ECO digest Tue 24 Nov: homepage red (3 days), 5 re-post ideas". The sections run in this order:
  1. status (three traffic lights)
  2. re-post ideas
  3. homepage map
  4. Growth Lab priorities
  5. economics news
  6. key dates
  7. New on ECO
  8. health line
- **P1 ends with a homepage-only digest:** status, homepage map and New on ECO. The SES and DNS setup moves into P1. It starts sending as soon as it's working, without waiting for a set amount of history.
- **Layout source:** the rendered homepage HTML is the record, because it shows what visitors see. Editors set each ECO article's homepage position in WordPress. Reading that setting through the REST API is on the backlog.
- **Writing:** anything people read (the digest's text and the prompts that produce it, READMEs, plans shared with the team) follows `writing_guide.md`.
- **The writing guide is private:** it's gitignored and stays on Josh's machine, because it names colleagues and refers to internal documents. `.worktreeinclude` lists it, so Claude Code copies it into the worktrees it creates. Prompts and other tracked files that need style rules state them in fresh wording, without copying the guide. Deploys can't expose it: Vercel serves only the built Next.js app in `frontend/`, the API image copies only `backend/app/`, and the Newsdesk package contains only its own code.
- **Missed-collect alert:** it fires after 9 hours without a successful collect, not 6. Collect runs pause for 8 hours overnight (22:00–06:00), so a 6-hour alert would go off every night.
- **Terms:** "position" means an ECO article's place in the order of article cards, matching the team's usage, and cards are identified by number. The earlier word "rank" is retired.

## 2026-11-23: Newsdesk scoping (round 3)

- **Claude access:** through Amazon Bedrock, using the Lambda's own AWS permissions. The `ANTHROPIC_API_KEY` in `.env` is billed to Josh personally, so deployed code must not use it. OpenRouter is the fallback if Bedrock access isn't granted. To check at P2 setup: model access for Claude Opus 5.5, and whether to call it in eu-west-2 or through an EU cross-region inference profile.
- **Catalogue update automated:** a GitHub Actions workflow runs on Mondays and Thursdays at 06:00 UK time.
  1. It runs `inspect_pipeline.py check`.
  2. If the check passes, it runs `update_articles.py`, which updates Pinecone, commits the dataset and frontend data to `main`, and runs `--upload-s3`. Posts published less than 24 hours earlier are skipped, to leave time for edits after publication.
  3. If the check fails, it stops and GitHub sends a failure email.

  The Elastic Beanstalk restart stays manual. Built alongside P2.
- **Alerts:** CloudWatch alarms send email through SNS when:
  - a run fails
  - there has been no successful collect for 6 hours
  - a snapshot doesn't come out as 16 cards, or has an unrecognised card (saved, but flagged as possible markup drift)
  - a news source has returned nothing for 24 hours

  The digest ends with a one-line health check.
- **Fetching:**
  - Make requests as close to a normal browser's as possible.
  - Use APIs and feeds wherever they exist: the WordPress REST API, RSS, the ONS API and GOV.UK's bank holidays JSON. Parse HTML only where there is no API, such as the homepage layout.
  - If requests get blocked, the Growth Lab research pipeline's proxies (Lambda, residential, mobile) are available on request. Their details never go in the repo. For the ECO homepage, a Cloudflare rule is also an option.
- **Testing:**
  - offline pytest, using saved real pages and feeds as fixtures, with stand-in OpenAI, Pinecone and Claude clients
  - layout parsing, arrival detection, staleness and exclusions are written test-first
  - a dry-run command writes the digest to a local HTML file instead of sending it
  - agents run the tests before calling any work done
- **Search app history page:** a good idea, deferred to the backlog.
- **Git:** commits carry no Claude co-author trailer or other Claude attribution.

## 2026-11-23: Newsdesk scoping (round 2)

- **Architecture:** one Lambda function on AWS, with its state in a SQLite file in S3 and raw responses archived next to it. See [ADR 0001](docs/adr/0001-newsdesk-serverless-on-aws-with-sqlite-in-s3.md).
- **Runs:** one Lambda function (Python 3.13) runs on two schedules, in UK time:
  - *collect* every 2 hours from 06:00 to 22:00, every day: takes a homepage snapshot and polls the news sources.
  - *digest* on weekdays at 07:30: runs a collect, then sends a digest covering the news since the previous one.

  Only one run happens at a time.
- **Infrastructure:**
  - an AWS SAM template in `newsdesk/`, region eu-west-2
  - the package is built with uv from Linux wheels, so Docker isn't needed
  - secrets are kept in SSM Parameter Store
  - deploys are run by Josh, or by an agent when he asks
- **Email:**
  - sent with Amazon SES from a domain identity on `newsdesk.economicsobservatory.com`: `digest@newsdesk.economicsobservatory.com`, with replies going to Josh
  - mail on the root domain, hosted by GoDaddy and including `office@`, is untouched
  - SES starts in sandbox mode, sending only to verified addresses
  - the AWS side is expected to cost under $1 a month
- **Homepage map:** the digest draws the 16 cards as an HTML table, with no images. Each article card shows its position, a short title and a colour for working days on the homepage, and arrivals since the last digest get a badge. Fixed cards are greyed out.
- **New on ECO:** the digest lists the ECO articles published in the last 7 days, each with its current card or "not on the homepage".
- **Recommendation exclusions:**
  - never recommend an article that is on the homepage now, that arrived on the homepage in the last 30 days, or that is in the "News" category (ECO's own announcements)
  - an article recommended in the previous 5 working days may be recommended again only if it is still highly relevant and hasn't arrived on the homepage since; it is then marked as a repeat
- **News sources:**
  - *Final list:* BBC (business, economy, politics); FT (UK economy, UK politics, global economy); Guardian (economics, politics; dropped on 14 Dec 2026); The Economist (Britain); Bank of England news.
  - *Ruled out:*
    - The Times: no public feed, and paywalled.
    - Telegraph business: checked on 23 Nov, it runs about one story a day with front-page-style framing.
    - Bloomberg: mostly global markets.
    - Think tanks: commentary rather than news; a possible later input.
- **How the digest is built:**
  1. Claude groups the news items since the last digest into stories, drops stories with no economic angle (keeping any that match a priority topic), ranks them, and writes the summaries.
  2. Each story's summary is embedded with OpenAI `text-embedding-3-small` and matched against Pinecone, giving about 10 candidate articles per story, then the recency boost and the exclusions are applied.
  3. Claude picks 0–2 articles per story and writes a one-line reason for each.

  Both Claude calls use Claude Opus 5.5 with structured output, costing about $5 a month.
- **Key dates (P3):**
  - *ONS:* the release calendar API, filtered to a set list (CPI, CPIH and PPI; monthly and quarterly GDP; the labour market; public sector finances; retail sales), plus any release matching a priority topic.
  - *Central banks:* Bank of England MPC, Fed FOMC and ECB meeting dates in a YAML file in the repo, updated each year.
  - *In the digest:* the next 7 days, each with a recommendation where one fits.
- **Catalogue lag:** the Newsdesk reads WordPress live for arrivals and New on ECO, and the digest says when the Pinecone index is behind. The catalogue update should be automated so it's never more than a few days behind (see round 3).
- **Feedback (P4):** automatic only. When a recommended article arrives on the homepage within 5 working days, it counts as taken up, and the digest reports a monthly take-up rate. The email has no rating links.

## 2026-11-23: Newsdesk scoping (round 1)

- **Agent docs:** `CLAUDE.md` (orientation and rules), `GLOSSARY.md` (domain terms only), this file, `docs/adr/` (hard-to-reverse decisions only) and `docs/plans/` (one file per piece of work, with checkbox steps that agents update). Work is tracked in the repo, not in GitHub Issues.
- **Code location:** `news-recommender/` is replaced by `newsdesk/`, a separate uv project on Python 3.13. It reads the Pinecone index and the WordPress REST API, and imports nothing from `backend/`. The August 2025 OneDrive prototype is not ported.
- **Hosting:** AWS (Lambda and EventBridge) in the existing account, chosen over GitHub Actions (free for a public repo, but public logs and loose cron timing) and Claude cloud routines.
- **Phasing:** P1 homepage tracker, deployed first so history builds up. P2 digest v1, sent only to Josh: homepage staleness, news summary, recommendations, priority-topic highlights. P3 key dates. P4 team rollout and a feedback loop.
- **Homepage tracking:** each snapshot records the full layout of all 16 cards (each card's number and content: the fixed cards, the promo card when shown, and each ECO article with its position), so the digest can draw a map of the homepage.
- **Arrivals:** new article and re-post are told apart by publish date. WordPress keeps the original publish date on re-posts (checked 23 Nov: the 2020 pandemics article is still dated 29 June 2020). See `GLOSSARY.md`.
- **Homepage staleness:** the target is at least one arrival per working day. Green at 0 working days without one, amber at 1, red at 2 or more. The digest also shows new articles in the last 7 days against the usual 3–5, and flags a lead article that has stayed 3 or more working days. To be refined once it's running.
- **Chart staleness:** amber at 2 working days, red from 3.
- **News sources (initial):** BBC (business, economy, politics), FT (UK, global economy), Guardian (economics, politics) and Bank of England news. Only the headline and standfirst are used; full articles are not scraped.
- **Matching:** recommendations are made per story, not per headline. About 5 stories, each with 0–2 recommendations, about 5 in total.
- **Recency:** rank by similarity with a mild boost for ECO articles from the last 2 years and no hard cut-off. Show each recommendation's publish date, and add a "check figures still hold" note to articles over 2 years old.
- **Priority topics:** kept in a YAML file in the repo. They affect the news side only (matching stories are always included and highlighted), not how ECO articles are ranked. Initial list: prices and price measurement; English devolution and Mayoral Strategic Authorities; regional growth in the devolved nations.
- **Digest delivery:** weekdays at 07:30 UK time, to Josh only until P4. Recipient addresses are kept in secrets, never in the repo. Josh controls the Cloudflare DNS for economicsobservatory.com.
