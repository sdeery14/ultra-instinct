# ProjectBudget response fixtures

Synthetic responses for the ProjectBudget adapter's tests: `backlog.json` for `GET /api/v1/backlog` and `forecast.json` for `GET /api/v1/forecast`.

They were written by hand from the shapes ProjectBudget's API declares (`BacklogOut` and `ForecastOut` in its `api/schemas.py`, and its ADR-006 for the forecast's meaning). They were not captured from a running ProjectBudget, and nothing in them is a real purchase, price or budget. Every name begins with "Example" and every identifier is a made-up constant.

The adapter has not been run against a real ProjectBudget. If its interface changes, these files have to be brought into line by hand.
