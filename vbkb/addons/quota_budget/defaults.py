"""Defaults of the quota calculator `budget`: its four visible settings under `quota_budget.*`.

- `day_usd`: what the AI sessions may cost per day in US dollars, the day running 24 hours from
  the start of the legacy window (decimal, default 2).
- `month_usd`: what they may cost per calendar month in US dollars (decimal, default 20).
- `legacy_share_day`: share of the daily budget, in percent, up to which legacy starts
  (0–100, default 50).
- `legacy_month_limit`: share of the monthly budget, in percent, from which legacy stops
  (0–100, default 80).

For both budgets -1 means no limit (`UNLIMITED`) and 0 spend nothing: the AI stands still. Other
negative values are invalid.

The keys come into the registry through the extension point, only if this calculator is chosen
(`ai.quota = budget`); their explanations are in the catalog as `config.<key>`.
"""

from vbkb import domain

NAME = "budget"
ADDON = "quota_budget"

DAY_USD = f"{ADDON}.day_usd"
MONTH_USD = f"{ADDON}.month_usd"
LEGACY_SHARE_DAY = f"{ADDON}.legacy_share_day"
LEGACY_MONTH_LIMIT = f"{ADDON}.legacy_month_limit"

# The value of a budget without limit
UNLIMITED = -1

SETTINGS: tuple[domain.AddonSettings, ...] = (
    domain.AddonSettings(
        key=DAY_USD, type="decimal", default=2.0, smallest=0.0, also_allowed=(UNLIMITED,)
    ),
    domain.AddonSettings(
        key=MONTH_USD, type="decimal", default=20.0, smallest=0.0, also_allowed=(UNLIMITED,)
    ),
    domain.AddonSettings(key=LEGACY_SHARE_DAY, type="figure", default=50, smallest=0, largest=100),
    domain.AddonSettings(
        key=LEGACY_MONTH_LIMIT, type="figure", default=80, smallest=0, largest=100
    ),
)
