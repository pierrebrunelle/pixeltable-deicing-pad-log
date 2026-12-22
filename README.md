<!-- pixeltable-example-app: 20261222-deicing-pad-log -->
# airport de-icing pad treatments pipeline built with Pixeltable

![airport de-icing pad treatments pipeline built with Pixeltable](.github/social-preview.png)

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/pierrebrunelle/pixeltable-deicing-pad-log?quickstart=1)
[![Built with Pixeltable](https://img.shields.io/badge/built%20with-Pixeltable-5b4bff)](https://pixeltable.com)
[![PyPI - pixeltable](https://img.shields.io/pypi/v/pixeltable?label=pixeltable)](https://pypi.org/project/pixeltable/)
[![GitHub stars](https://img.shields.io/github/stars/pixeltable/pixeltable?style=social)](https://github.com/pixeltable/pixeltable)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

A scheduled pipeline that moves an airport de-icing log out of SQLite. Each tick reads the rows behind a watermark and inserts them as plain dicts; the primary key and if_exists='ignore' make re-runs harmless. Computed columns turn wall-clock strings and UTC offsets into timestamps, pad minutes, holdover expiry and local hours, including the repeated 01:00 hour of a US clock change. A view lists aircraft that took off after their holdover time expired.

[Pixeltable](https://pixeltable.com) is open-source, Python-native **multimodal AI data infrastructure**: tables, incremental computed columns, UDFs, indexes and serving in one library, running locally or on Pixeltable Cloud.

> ⭐ **Like this example?** Star [pixeltable/pixeltable](https://github.com/pixeltable/pixeltable) on GitHub. It helps other developers find it.

## What this example shows

- **Incremental computed columns** powered by plain Python UDFs (`@pxt.udf`)
- **B-tree indexes** declared on the model (`__indexes__`) back the lookup queries
- **Importable UDF module**: UDFs live in `udfs.py`; tables and queries live in `app.py` (Pixeltable resolves UDFs by module path)
- **`pixeltable.toml`** declares a local database and a **Pixeltable Cloud** database, so the same code deploys with `pxt db update`



## What's inside

| File | What it is |
|------|------------|
| `.devcontainer/devcontainer.json` | GitHub Codespaces / Dev Container config: Python 3.12, installs `requirements.txt` |
| `.github/social-preview.png` | Social preview image (1280x640) |
| `CITATION.cff` | Citation metadata (authors, license, release date, keywords) |
| `app.py` | Tables declared as Python classes and `@pxt.query` functions |
| `legacy.py` | Writes the legacy SQLite log that the pipeline migrates: three airports, including the repeated 01:00 hour |
| `pipeline.py` | Move the legacy de-icing log into Pixeltable, one scheduled tick at a time |
| `pixeltable.toml` | Project config: the local database plus a Pixeltable Cloud database (sizing, deploy excludes) |
| `udfs.py` | Pixeltable UDFs (`@pxt.udf`) in their own importable module, imported by `app.py` |
| `requirements.txt` / `pyproject.toml` | Dependencies (`pixeltable>=0.7.27`) |

**Tables**

| Table | Stored columns | Computed columns |
|-------|---------|------------------|
| `treatments` | `treatment_id`, `airport`, `tz`, `aircraft`, `fluid`, `liters`, `holdover_min`, `utc_offset`, `started_local`, `ended_local`, `takeoff_local` | `started_at`, `ended_at`, `takeoff_at`, `holdover_expires_at`, `status`, `local_day`, `local_weekday` |
| `holdover_alerts` | - | - |
| `pipeline_runs` | `run_id`, `tick_at`, `scanned`, `inserted`, `skipped`, `watermark` | `recorded_at` |

## Run in your browser (GitHub Codespaces)

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/pierrebrunelle/pixeltable-deicing-pad-log?quickstart=1)

1. Click **Open in GitHub Codespaces** above (or [this link](https://codespaces.new/pierrebrunelle/pixeltable-deicing-pad-log?quickstart=1)). The dev container installs Python 3.12 and `pixeltable>=0.7.27` from `requirements.txt`.
2. In the codespace terminal, create the tables, seed them and run the app:

   ```bash
   pxt schema update app.py deicing
   python pipeline.py seed                      # write the sample legacy SQLite log
   python pipeline.py loop --start 2026-11-01T07:00:00Z --ticks 4
   python pipeline.py tick --at 2026-11-02T00:00:00Z   # what cron runs
   python pipeline.py verify                    # row counts and liters against SQLite
   python pipeline.py report
   ```


## Quickstart

Requires Python 3.11+ and `pixeltable>=0.7.27`.

```bash
git clone https://github.com/pierrebrunelle/pixeltable-deicing-pad-log.git
cd pixeltable-deicing-pad-log
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Create the tables in a local catalog directory named `deicing`
pxt schema update app.py deicing

python pipeline.py seed                      # write the sample legacy SQLite log
python pipeline.py loop --start 2026-11-01T07:00:00Z --ticks 4
python pipeline.py tick --at 2026-11-02T00:00:00Z   # what cron runs
python pipeline.py verify                    # row counts and liters against SQLite
python pipeline.py report
```

## Deploy to Pixeltable Cloud

The same `app.py` runs on [Pixeltable Cloud](https://pixeltable.com). Sign in (or get a free trial database with `pxt new`), point the second database entry in `pixeltable.toml` at your own database, then deploy:

```bash
pxt login                       # or: export PIXELTABLE_API_KEY=<your-api-key>
# edit pixeltable.toml: name = 'pxt://<your-org>:<your-db>'
pxt db update pxt://<your-org>:<your-db>                 # build the image and upload the project
pxt schema update app.py pxt://<your-org>:<your-db>       # create the tables at the database root (no per-app folder)
```

Keep keys in environment variables or `pxt secret set`, never in code.

## Code walkthrough

**1. Business logic is plain Python, in `udfs.py`.** A `@pxt.udf` function can be used as a column expression. Pixeltable records UDFs by module path (`udfs.holdover_status`), so they live in their own importable module rather than inline in the app: the daemon, serving workers and Pixeltable Cloud import it again by that path.

```python
# udfs.py
@pxt.udf
def holdover_status(margin_min: float | None) -> str:
    """Classify how much holdover time was left at takeoff."""
    if margin_min is None:
        return 'no-takeoff'
    if margin_min < 0:
        return 'expired'
    return 'tight' if margin_min < TIGHT_MARGIN_MIN else 'ok'
```

**2. Tables are Python classes (`app.py`).** Annotated attributes are stored columns; attributes assigned an expression are **computed columns** (`started_at`, `ended_at`, `takeoff_at`, `holdover_expires_at`, `status`, `local_day`, `local_weekday`), evaluated incrementally on every insert or update and recomputed when their inputs change. Indexes live next to the columns.

```python
# app.py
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
```

**3. Queries are functions (`app.py`).** `@pxt.query` wraps a Pixeltable query so it can be called from Python or exposed as a route:

```python
# app.py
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
```

## Learn more

- 🌐 Website: https://pixeltable.com
- 📚 Docs: https://docs.pixeltable.com
- 💻 Source: https://github.com/pixeltable/pixeltable (⭐ star it if Pixeltable is useful to you)
- 📦 PyPI: https://pypi.org/project/pixeltable/
- 🧩 More example apps: https://pierrebrunelle.github.io/awesome-pixeltable-apps/

**[More Pixeltable example apps →](https://pierrebrunelle.github.io/awesome-pixeltable-apps/)**

---

<sub>Built as part of a daily series of Pixeltable example apps · Pixeltable 0.7.27 · Python, incremental computed columns · Licensed under Apache-2.0.</sub>
