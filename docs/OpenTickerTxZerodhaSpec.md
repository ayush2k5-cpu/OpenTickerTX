# Zerodha linking

Show live Zerodha holdings in Portfolio, using the user's own Kite Connect app. Extends the portfolio and funds specs.

## Rules
- Each user brings their own API key and secret. No shared key.
- Read only. The only Kite calls are the login token exchange, `GET /portfolio/holdings`, `GET /mf/holdings` and logout. No orders, positions or price stream.
- Holdings are never saved: not in the database, not in a file, not in a log. Kite's terms bar permanent copies.
- Key, secret and token are never printed, logged, sent to the browser (the key is part of the login address) or committed.
- Tests use made-up replies and never use the network.

## Local file
`zerodha.json` in the app's data folder: API key, API secret, access token and the time it was obtained. Readable by the user only where the system allows it.

## Login
1. The user creates a Kite Connect app and sets its redirect address to `http://127.0.0.1:<port>/api/zerodha/callback`.
2. The user enters key and secret in Settings.
3. "Connect Zerodha" opens `https://kite.zerodha.com/connect/login?v=3&api_key=...` with a random one-time value in `redirect_params`.
4. The callback checks that value, then posts `api_key`, `request_token` and `checksum` (SHA-256 of key, token and secret) to `https://api.kite.trade/session/token` with header `X-Kite-Version: 3`, and redirects to Portfolio without the token in the address.
5. The access token ends at 6 AM India time the next day. After that the page asks to connect again.

The callback's address must not reach the access log.

Not verified: whether Kite accepts a `127.0.0.1` redirect address. If it does not, the user pastes the returned `request_token` into Settings.

## Portfolio while linked
- Live holdings are held in memory for at most 5 minutes.
- They replace the saved account named "Zerodha" (any case) on screen only, for shares and funds. Saved lines are untouched and return after disconnect.
- The account is marked "Zerodha (live)". Its lines cannot be edited, deleted or adjusted.
- Shares: quantity and average price from Kite, matched by ISIN, priced with the app's stored closes. A share the app does not store uses Kite's last price.
- Quantity is `quantity + t1_quantity + collateral_quantity`. This is our reading of the field names and must be checked against the owner's account.
- Funds: the ISIN is Kite's `tradingsymbol`. Use Kite's `last_price` and `last_price_date`, because storing a NAV would record what is held. No day change.
- When Kite cannot be read, show the saved lines and say so.
- Nothing else uses live holdings: news, upcoming events and saved data are unaffected.

## Disconnect
Disconnect calls Kite's logout and removes the token. "Remove key" deletes `zerodha.json`. "Delete all" in Portfolio does not touch it.
