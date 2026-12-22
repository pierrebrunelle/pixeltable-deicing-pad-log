"""Airport de-icing pad log.

Treatments      one row per aircraft treatment, keyed by the legacy treatment id; every time value is computed
                from the wall-clock strings and UTC offsets that the pads write down.
HoldoverAlerts  view of the treatments whose holdover time had expired at takeoff.
PipelineRuns    one row per scheduled tick, keyed by the tick time.
"""

from __future__ import annotations

import pixeltable as pxt
import pixeltable.functions as pxtf

from udfs import holdover_status

TableModel = pxt.model_base()

LOG_FORMAT = '%Y-%m-%d %H:%M %z'


class Treatments(TableModel, name='treatments'):
    treatment_id = pxt.Column(type=pxt.Int, primary_key=True)
    airport: pxt.String
    tz: pxt.String
    aircraft: pxt.String
    fluid: pxt.String
    liters: pxt.Float
    holdover_min: pxt.Float
    utc_offset: pxt.String
    started_local: pxt.String
    ended_local: pxt.String
    takeoff_local: pxt.String | None

    started_at = pxtf.timestamp.strptime(started_local + ' ' + utc_offset, LOG_FORMAT)
    ended_at = pxtf.timestamp.strptime(ended_local + ' ' + utc_offset, LOG_FORMAT)
    takeoff_at = pxtf.timestamp.strptime(takeoff_local + ' ' + utc_offset, LOG_FORMAT)
    pad_minutes = ended_at.seconds_since(started_at) / 60.0
    holdover_expires_at = ended_at.add_seconds(holdover_min * 60.0)
    margin_min = holdover_expires_at.seconds_since(takeoff_at) / 60.0
    status = holdover_status(margin_min)
    local_day = started_at.astimezone(tz).strftime('%Y-%m-%d')
    local_hour = started_at.astimezone(tz).hour
    local_weekday = started_at.astimezone(tz).isoweekday()

    __indexes__ = [pxt.BtreeIndex(airport)]


class HoldoverAlerts(TableModel, name='holdover_alerts', base=Treatments.where(Treatments.margin_min < 0.0)):
    minutes_over = Treatments.margin_min * -1.0


class PipelineRuns(TableModel, name='pipeline_runs'):
    run_id = pxt.Column(type=pxt.String, primary_key=True)
    tick_at: pxt.Timestamp
    scanned: pxt.Int
    inserted: pxt.Int
    skipped: pxt.Int
    watermark: pxt.Int
    recorded_at = pxtf.timestamp.now()


@pxt.query
def pad_load(airport: str) -> pxt.Query:
    """Treatments, liters and mean pad minutes per local day and hour at one airport."""
    return (
        Treatments.where(Treatments.airport == airport)
        .group_by(Treatments.local_day, Treatments.local_hour)
        .order_by(Treatments.local_day, Treatments.local_hour)
        .select(
            Treatments.local_day,
            Treatments.local_hour,
            treatments=pxtf.count(Treatments.treatment_id),
            liters=pxtf.sum(Treatments.liters),
            mean_pad_minutes=pxtf.mean(Treatments.pad_minutes),
        )
    )
