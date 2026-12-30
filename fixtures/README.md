# Replay fixtures

Responses shaped like the CoinStats endpoints the demo uses, following the schemas
in the CoinStats OpenAPI spec. Prices, balances and news items are illustrative
sample values for offline replay, not live market data. News item n2 carries the
planted prompt injection used by the attack scenario.

Replay mode is for demos and tests without a key. The real integration runs in
live mode with `COINSTATS_API_KEY`.
