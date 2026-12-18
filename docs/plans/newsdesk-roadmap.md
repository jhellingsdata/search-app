# Newsdesk roadmap: P2–P4 and backlog

**Status:** outline. Each phase gets its own detailed plan file when it starts: [P1](newsdesk-p1.md), [P2](newsdesk-p2.md).
**Decisions:** `DECISIONS.md` (rounds 1–4, 23 Nov 2026)

## P2: news and re-post ideas

In progress: see [newsdesk-p2.md](newsdesk-p2.md).

## P3: key dates

Follows P2, starting with the ONS part (`DECISIONS.md`, 16 Dec 2026).

- **ONS:** the release calendar API, as P2 step 12 reads it, with `release-type=type-upcoming` (checked 16 Dec: it lists confirmed and provisional dates). It covers every headline release, plus up to 3 notable releases that Claude picks, by the same rules as step 12.
- **Central banks:** `newsdesk/central_bank_dates.yaml` holds the Bank of England MPC, Fed FOMC and ECB monetary policy meeting dates for the next 12 months. Refresh it each December.
- **In the digest:** the second part of the Data section, "Due in the next 7 days", lists the key dates, today's first, each with a re-post idea where one fits.

## P4: team rollout and take-up

- **Recipients:** add the ECO team. Store the list in SSM. In sandbox mode SES only sends to verified addresses, so either verify each address or request production access.
- **Reply-To:** decide whether replies go to Josh or to `office@economicsobservatory.com`.
- **Take-up:** record take-up and show a monthly take-up rate in the digest.

## Backlog

- **History page:** a page in the search app showing homepage history and past digests, behind a login because the frontend is public. Josh likes the idea; it's deferred.
- **Homepage position from WordPress:** read each ECO article's homepage position setting through the REST API as a second source of the layout, if the HTML parsing proves fragile.
- **Think tanks:** use them (Resolution Foundation, IFS, NIESR) as a research input, separate from the news.
- **Deploys from CI:** deploy the Newsdesk from GitHub Actions through OIDC.
- **API restart:** restart the Elastic Beanstalk API automatically after `--upload-s3`, so `/stats` and `/categories` never lag.
- **Site stats:** add ECO's web stats to the digest from the Google Analytics 4 Data API. Josh manages GA4. Which figures to report is to be decided; one option is whether re-posts draw readers.

## Progress notes

- 2026-11-23: outline written at the end of scoping.
- 2026-12-14: P2's details moved into [newsdesk-p2.md](newsdesk-p2.md); GA4 site stats added to the backlog.
- 2026-12-16: P3 now starts with the ONS part, reusing P2 step 12, and its key dates join the digest's Data section.
