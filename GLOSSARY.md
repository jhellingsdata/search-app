# Economics Observatory search and Newsdesk

Semantic search over the Economics Observatory (ECO) back catalogue, and the Newsdesk: a daily system that watches the ECO homepage and the news, and recommends ECO articles to re-post.

## Articles

**ECO article**:
An explainer published on the Economics Observatory site, usually titled as a question.
_Avoid_: post, piece, answer

**Back catalogue**:
Every published ECO article: what search and recommendations draw from.
_Avoid_: archive, corpus

**Publish date**:
The date an ECO article was first published. It stays the same when the article is re-posted.

## Homepage

**Homepage**:
The front page of economicsobservatory.com: 16 cards in a fixed layout.

**Card**:
One of the 16 boxes that make up the homepage, identified by its number (1–16).
_Avoid_: slot, tile, block

**Fixed card**:
A card that always holds the same kind of content: the Data Hub card, the homepage chart card or the Magazine card.

**Homepage chart**:
The chart shown in the homepage chart card. Editors set the card's link: the Data Hub by default, or the ECO article the chart relates to.
_Avoid_: featured chart, pinned chart

**Promo card**:
The optional card below the Data Hub card, linking to a page of the team's choice: usually the Playfair Prize, the student data journalism prize. While it is shown, one fewer ECO article fits on the homepage.

**Article card**:
A card showing an ECO article. There are 13, or 12 while the promo card is shown.

**Position**:
An ECO article's place in the order of article cards, from 1 (the lead article) down. Editors set it through each article's homepage position in WordPress. Until a site bug is fixed, the Magazine card hides whichever article is at position 5, so the article cards show positions 1–4 and 6 onwards.
_Avoid_: rank, slot

**Lead article**:
The ECO article at position 1, shown in the first, largest card.

**Snapshot**:
The homepage as seen at one moment.
_Avoid_: scrape, capture

**Flagged snapshot**:
A snapshot that doesn't look the way the homepage should, such as one without 16 cards: possibly a sign that the site's markup has changed. It's kept, but arrivals are only detected between snapshots that aren't flagged.

**Arrival**:
An ECO article appearing in an article card when it wasn't on the homepage in the previous snapshot. An article moving between cards is not an arrival, and nor is one coming out from behind the Magazine card (see Position).

**New article**:
An arrival whose publish date is within the previous 7 days.

**Re-post**:
Any arrival that isn't a new article: an older ECO article brought back onto the homepage, at any position.
_Avoid_: repost, resurface, republish

**Working day**:
Monday to Friday, excluding bank holidays in England and Wales. Staleness is counted in working days, so Friday to Monday is one.

**Homepage staleness**:
Working days since the last arrival.

**Chart staleness**:
Working days since the homepage chart last changed, counted in whole working days: 0 on the day it changes, then at least 1. A chart changed at 13:00 on Monday is 1 working day old until 13:00 on Wednesday.

**Fresh, update due, stale**:
The three readings of homepage staleness and chart staleness, best to worst.
_Avoid_: green, amber, red (the colours that show them)

## News

**News source**:
An outlet section whose headlines the Newsdesk reads, such as BBC Business or the FT's UK economy section.

**News item**:
One headline, with its standfirst, from a news source.
_Avoid_: news article, story

**Story**:
A news event, covered by one or more news items, possibly from several news sources.
_Avoid_: topic, theme, cluster

**Priority topic**:
A research area of the LSE Growth Lab. Stories that match one are always included in the digest and highlighted.
_Avoid_: key topic, focus area

**Gist**:
A story and why it matters, in one line. The digest lists the gists before the detail.
_Avoid_: one-liner, short summary, TL;DR

**Opinion piece**:
A news item that argues a view, such as a column or editorial, rather than reporting an event.
_Avoid_: op-ed, comment piece

**Economic angle**:
What a story has when it bears on the economy: growth, jobs, prices, incomes, business, trade, the public finances or economic policy. Stories without one are left out of the digest unless they match a priority topic.
_Avoid_: economic relevance, econ story

## Data releases

**Data release**:
A set of official statistics published on a date announced in advance in the ONS release calendar, such as the monthly consumer price inflation figures. One release can hold several datasets.
_Avoid_: dataset, data drop

**Bulletin**:
The ONS's written account of a data release, opening with its main points and figures. A few releases come with an article instead. The digest links to it.
_Avoid_: report, release page (the calendar entry)

**Headline release**:
One of the data releases the digest always covers: consumer and producer price inflation, monthly and quarterly GDP, the labour market, the public finances and retail sales.
_Avoid_: key release, main release, priority dataset

**Headline figures**:
A headline release's main numbers in one line, such as "CPI inflation held at 3.6% in November; core CPI 2.8%". The digest gives them under *New data*.
_Avoid_: key stats, data line

**Notable release**:
Any other data release worth an editor's attention: regional or local data, a new or long-awaited dataset, or one bearing on a priority topic.
_Avoid_: interesting data, other release

## Digest

**Newsdesk**:
The automated system that tracks the homepage, reads the news and sends the digest.
_Avoid_: news recommender, morning automation

**Digest**:
The daily email: homepage staleness, a summary of the economics news, recommendations, new data releases and key dates.
_Avoid_: briefing, newsletter, morning email

**Recommendation**:
An ECO article suggested for re-posting, tied to the story that makes it timely.
_Avoid_: suggestion, match

**Take-up**:
A recommendation whose ECO article arrives on the homepage within 5 working days of being recommended.

**Key date**:
A scheduled event the digest flags in advance: a headline or notable release, or a central bank's monetary policy decision.
