"""Defaults of the quota calculator `brake`: its three visible settings under `quota_brake.*`.

- `legacy_share_5h`: highest level of the shortest reported limit, in percent, up to which
  legacy still starts (0–100, default 50).
- `legacy_share_day`: share of the longest reported limit, in percent, that legacy may use per
  24 hours from the start of the legacy window (0–100, decimal, default 2).
- `legacy_week_limit`: level of the longest reported limit, in percent, from which legacy stops
  (0–100, default 80).

The keys come into the registry through the extension point, only if this calculator is chosen
(`ai.quota = brake`); their explanations are in the catalog as `config.<key>`.
"""

from vbkb import domain

NAME = "brake"
ADDON = "quota_brake"

LEGACY_SHARE_5H = f"{ADDON}.legacy_share_5h"
LEGACY_SHARE_DAY = f"{ADDON}.legacy_share_day"
LEGACY_WEEK_LIMIT = f"{ADDON}.legacy_week_limit"

SETTINGS: tuple[domain.AddonSettings, ...] = (
    domain.AddonSettings(key=LEGACY_SHARE_5H, type="figure", default=50, smallest=0, largest=100),
    domain.AddonSettings(
        key=LEGACY_SHARE_DAY, type="decimal", default=2.0, smallest=0.0, largest=100.0
    ),
    domain.AddonSettings(key=LEGACY_WEEK_LIMIT, type="figure", default=80, smallest=0, largest=100),
)
