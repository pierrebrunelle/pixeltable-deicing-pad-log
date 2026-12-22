"""Pure-Python UDFs for the de-icing pad log."""

from __future__ import annotations

import pixeltable as pxt

TIGHT_MARGIN_MIN = 5.0


@pxt.udf
def holdover_status(margin_min: float | None) -> str:
    """Classify how much holdover time was left at takeoff."""
    if margin_min is None:
        return 'no-takeoff'
    if margin_min < 0:
        return 'expired'
    return 'tight' if margin_min < TIGHT_MARGIN_MIN else 'ok'
