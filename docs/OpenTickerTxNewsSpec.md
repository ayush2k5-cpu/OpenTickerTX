# News and filings

Headlines about a company, on its stock page and for the stocks a user watches or holds.

## Rules
- Two labelled lists: "Filings" (NSE company announcements) and "News" (Google News RSS).
- Headline, publisher, date and link only. Never article text, summaries or images.
- Headlines about price targets or price predictions are hidden: the app never gives targets.
- No BSE. No news data in the repo or releases. Tests use made-up feeds and never use the network.

## Terms
- Google's feed says it is for rendering Google News results in a personal feed reader and that other use is prohibited. This app is a personal, local reader. The README says so.
- NSE's general Terms of Use bar systematic automated collection. Same position as the daily price file: personal, local use.

## Sources
- Filings: NSE announcements RSS, `https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml`. Checked 2026-12-08: 183 items covering about 7 hours. `title` is the company name, `description` ends with `|SUBJECT: <subject>`, `pubDate` is `08-Dec-2026 07:00:00` (India time). Most items have an empty `link` (mainly fund NAV notices); the rest link to a file on `nsearchives.nseindia.in` named `<SYMBOL>_...`.
  - Keep only items with a link. Match to a stock by the symbol at the start of the file name, else by company name. Unmatched items are dropped.
  - The headline is the subject text, else the start of the description. The publisher is "NSE".
- News: `https://news.google.com/rss/search` with `hl=en-IN`, `gl=IN`, `ceid=IN:en` and the query `"<company name>" when:30d`. Drop a trailing "Limited" or "Ltd." from the name. A stock with no stored company name gets no News list, with a line saying why.
- Hidden headlines contain, ignoring case: "price target", "target price", "share price target", "share price prediction" or "share price forecast".
- HTTPS only, no redirect to another host, at most 5 MB, with a timeout. Refuse a feed that declares a DTD. Only `https` links are kept.

## Storage and refresh
- Keep symbol, kind (`filing` or `news`), headline, publisher, link and published time. One row per symbol and link.
- Rows older than 30 days are removed.
- NSE feeds cover only a short period, so while the app runs both are read once an hour in the background, and also when a page asks and the last read is older than 1 hour. One file covers every company, so this reveals nothing about the user.
- Google News is fetched only when a page asks and the stored result for that stock is older than 1 hour.
- A failed fetch keeps what is stored.

## Upcoming events
- Source: `https://nsearchives.nseindia.com/content/RSS/Corporate_action.xml`. Checked 2026-12-08: `title` is `<company> - Ex-Date: 09-Dec-2026`, `description` holds `|PURPOSE:<text>`. The NSE data connector returned no future ex-dates, so it is not used.
- Match by company name; ignore case, spacing and "Limited" or "Ltd.". A stock with no stored name has no events.
- Keep symbol, kind (`dividend`, `bonus`, `split` or `other`, read from the purpose), ex-date and purpose. Store all matched stocks; drop rows whose ex-date has passed.
- These rows never enter price adjustment.
- Watchlist page shows those for watched and saved-held stocks, soonest first. The list says NSE announces these a few days ahead and the app only knows what it has seen.

## Pages
- Stock page: both lists, newest first, links open in a new tab.
- Watchlist page: one list across watched stocks and stocks in saved holdings, newest first, each line showing the symbol. Live broker holdings are not included, because nothing about them is saved. At most 20 stocks are fetched per opening, one at a time, oldest first.
- A line says news comes from NSE and Google News, and that the app does not write or check it.
