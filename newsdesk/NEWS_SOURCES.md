# News sources

The Newsdesk reads 8 RSS feeds from 4 publishers. It keeps only each news item's headline, standfirst, link and publish time, and polls each feed at most 9 times a day. This file explains how each source is fetched, its quirks, and how to stay polite enough not to be blocked.

The list the code polls is `NEWS_SOURCES` in [`src/newsdesk/news.py`](src/newsdesk/news.py). A test checks that every feed listed there appears in this file, so update both together.

## How every source is fetched

- **Feeds only.** The Newsdesk fetches RSS feeds, never article pages. Many articles are paywalled, and the headline and standfirst are all the digest needs.
- **How often.** It fetches once per collect run: every 2 hours from 06:00 to 22:00 UK time, so 9 requests per feed per day. Ordinary feed readers poll every 15–60 minutes.
- **Spacing.** It fetches different sites in parallel, but feeds on the same site one at a time, at least 1 second apart. The FT's `robots.txt` asks for this (`Crawl-Delay: 1`), and the Newsdesk does the same everywhere.
- **Headers.** It sends a browser's `User-Agent` and `Accept-Language: en-GB` (`DECISIONS.md`, round 3), with an `Accept` header asking for RSS.
- **Asking only for changes.** Where a feed sends an `ETag` or `Last-Modified` header, the next poll sends `If-None-Match` or `If-Modified-Since`, and an unchanged feed answers `304 Not Modified` with no body. The FT and The Economist support this; the BBC and the Bank of England don't.
- **Timeouts and retries.** Each request times out after 15 seconds. There are no retries within a run: a failed feed is tried again at the next collect, 2 hours later.
- **Parsing.** The Newsdesk parses the raw bytes, so the feed's own encoding declaration applies. It strips tracking parameters from links (see `canonical_link`), so the same item matches across feeds. It ignores items more than 7 days old.
- **What the feeds carry.** Each item has a headline, standfirst, link and publish time, and nothing else. No feed gives author names or says which items are opinion pieces (checked 14 Dec), so Claude tells opinion pieces apart by their wording.
- **Where requests come from.** Deployed, they come from AWS Lambda in eu-west-2, on AWS's shared IP ranges. Local runs come from whoever runs `uv run newsdesk collect --local`.
- **When a source fails.** The run records the outcome in `news_polls` and carries on. A source that gives nothing for 24 hours triggers the empty news source alarm, and the digest's health line names it.

## Staying unblocked

- **Don't poll more often** than once per collect run, and don't add loops or retries that fetch the same feed again within a run.
- **Keep the spacing.** `SAME_SITE_SPACING` in `news.py` is 1 second; don't lower it.
- **Keep asking only for changes.** Store the `ETag` and `Last-Modified` values and send them back, which `news_feeds` does.
- **Test offline.** Use the fixtures in `tests/fixtures/feed_*.xml`. Every `collect --local` hits every feed once, so run it sparingly.
- **If a source refuses** with 403 or 429, or starts sending something other than its feed:
  - Leave it failing and tell Josh. Don't try other headers, user agents or IP addresses to get round the refusal: a refusal is the publisher's decision.
  - Look for an official route instead, such as a publisher API or a different feed the publisher offers. Check that its terms allow what the Newsdesk does with news items: keeping them, and passing them to Claude. The Guardian's API terms, for example, require deleting content within 24 hours.
  - Asking the publisher, or dropping the source, are also options.
  - The Growth Lab's proxies are for Josh to decide on, case by case (`DECISIONS.md`, round 3).

## AI crawlers and these sources

The FT's and The Economist's `robots.txt` files block named AI crawlers (`ClaudeBot`, `anthropic-ai`, `GPTBot` and others) from their whole sites. Their rules for other clients allow the feeds. The Newsdesk isn't a crawler: it's a feed reader, reading the feeds publishers offer to readers, and it trains no model. The Economist's file also sets a content signal of `ai-train=no`. The Newsdesk does pass the headlines and standfirsts to Claude, to group and summarise them for the team's internal digest. This was flagged to Josh on 14 Dec 2026. If that use ever needs narrowing, a source can be polled for the health line but left out of what Claude sees.

## The sources

Checked on 14 Dec 2026. The item counts and sizes are from that day's fetch.

### BBC (`feeds.bbci.co.uk`)

| News source | Feed |
|---|---|
| BBC Business | `https://feeds.bbci.co.uk/news/business/rss.xml` |
| BBC Economy | `https://feeds.bbci.co.uk/news/business/economy/rss.xml` |
| BBC Politics | `https://feeds.bbci.co.uk/news/politics/rss.xml` |

- **Size:** RSS 2.0, with 54, 24 and 60 items (18–46 KB).
- **Validators:** none, so every poll downloads the whole feed.
- **Links:** they carry `?at_medium=RSS&at_campaign=rss`, which is stripped. The `guid` ends in `#0`.
- **Overlap:** Business and Economy share items; on 14 Dec they shared 2 of Economy's 24.
- **Pace:** the Economy feed moves slowly. Its items went back a month, to 12 Nov.
- **`robots.txt`** doesn't restrict the feeds.

### Financial Times (`www.ft.com`)

| News source | Feed |
|---|---|
| FT UK economy | `https://www.ft.com/uk-economy?format=rss` |
| FT UK politics | `https://www.ft.com/uk-politics?format=rss` |
| FT global economy | `https://www.ft.com/global-economy?format=rss` |

- **Size:** each section's page as RSS 2.0, with its 25 most recent items (about 12 KB). Titles come in `CDATA`.
- **Validators:** weak ETags, so an unchanged section answers 304.
- **Links:** some carry a syndication marker such as `?syn-25a6b1a6=1`, which is stripped. The `guid` is the article's UUID.
- **Overlap:** the sections overlap. On 14 Dec the same high-street piece was in UK economy and UK politics.
- **Paywall:** the articles are paywalled, so the standfirst is all there is to read.
- **`robots.txt`** allows the feeds for general clients, with `Crawl-Delay: 1`. It blocks named AI crawlers (see above).

### The Economist (`www.economist.com`)

| News source | Feed |
|---|---|
| The Economist, Britain | `https://www.economist.com/britain/rss.xml` |

- **Size:** RSS 2.0, with 300 items going back to April (about 150 KB). The 7-day cut-off leaves about 10.
- **Encoding:** it's served as `text/xml` with no charset. Decoding it by the HTTP header would garble curly quotes, which is why the Newsdesk parses the bytes.
- **Validators:** a weak ETag and `Last-Modified`.
- **Dates:** several items often share one publish time, because a week's pieces go up together.
- **Standfirsts:** these are short rubrics, such as "Charities fill what gaps they can", so the headline carries most of the meaning.
- **`robots.txt`** has `Allow: /` for general clients and `ai-train=no`. It blocks named AI crawlers (see above).

### Bank of England (`www.bankofengland.co.uk`)

| News source | Feed |
|---|---|
| Bank of England news | `https://www.bankofengland.co.uk/rss/news` |

- **Size:** RSS 2.0, with 50 items going back to September (about 26 KB).
- **Validators:** none.
- **Format:** dates end in `Z`. The `guid` is a GUID in braces, and the feed uses an Atom namespace (`a10`).
- **Pace:** it's quiet, with a few items a week, including Prudential Regulation Authority news as well as monetary policy. On 14 Dec only 2 items were under 7 days old. A source counts as empty only when nothing from the last 7 days is in its feed. So a very quiet week, such as Christmas, could trip the empty news source alarm here even though nothing is broken.
- **`robots.txt`** doesn't restrict the feed.

## Sources not polled

| Source | Why |
|---|---|
| Guardian Economics (`https://www.theguardian.com/business/economics/rss`) and Guardian Politics (`https://www.theguardian.com/politics/rss`) | They worked on 23 Nov. Since 14 Dec they answer the Newsdesk's requests with HTTP 403, though `robots.txt` doesn't restrict them. Dropped on 14 Dec rather than read through the Guardian's Open Platform API: its terms require deleting content within 24 hours, and the other sources cover the same ground (`DECISIONS.md`). |
| The Times | No public feed, and paywalled. |
| Telegraph business | About one story a day, framed like the front page (checked 23 Nov). |
| Bloomberg | Mostly global markets. |
| Think tanks | Commentary rather than news; a possible research input later. |

## Adding a source

1. Prefer an official feed or API, and check the site's `robots.txt` and terms for the paths you'll fetch.
2. Fetch it once by hand and note its format, size, validators, link quirks, date format and how far back it goes.
3. Save a trimmed copy as `tests/fixtures/feed_<slug>_<date>.xml`, with a comment saying what was trimmed. Add it to the tests in `tests/test_news.py`.
4. Add it to `NEWS_SOURCES` and to this file.
5. Check the first deployed polls in `news_polls`.
