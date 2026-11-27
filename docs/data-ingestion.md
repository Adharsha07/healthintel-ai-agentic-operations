# Optional NHS aggregate CSV ingestion

HealthIntel continues to run from its synthetic fixture data by default. This importer adds an **opt-in local path** for public NHS England aggregate files selected from the sources in [dataset selection](dataset-selection.md). It does not download files or change the dashboard's synthetic baseline.

## Supported inputs

- `--dataset-kind beds`: wide NHS CSVs with a reporting date/month and one or more columns that explicitly identify occupied, available, staffed, or capacity bed counts.
- `--dataset-kind workforce`: wide NHS CSVs with a reporting month and one or more FTE or headcount columns. A staff-group column is preserved when present.

The importer normalizes each recognized measure cell into a long row while preserving provider code/name, original metric label, common qualifiers (adult, paediatric, core, escalation, critical care, etc.), additional source dimensions, release date, retrieval timestamp, source filename, and SHA-256 of the source file. Unknown columns are reported and retained as JSON dimensions; unrecognized measure names are never guessed into a metric. Rows with invalid periods or non-numeric measures are reported and skipped.

It rejects common direct patient identifier headers. This check does not make arbitrary files safe: use the public **aggregate** source tables described in the dataset research, inspect them before import, and never use patient-level or confidential data.

## Run the importer

Download a CSV manually from the official NHS England publication page, inspect the sheet/table definitions and reuse notice, then run from the repository root:

```sh
cd backend
python scripts/ingest_nhs.py \
  --dataset-kind beds \
  --input /path/to/nhs-beds.csv \
  --output /path/to/healthintel-data/nhs-beds-normalized.csv \
  --release-date 2026-11-27
```

For workforce data, use `--dataset-kind workforce`. `--dataset-name` can assign a source/release label. `--encoding cp1252` is available for older CSV exports. The command prints a JSON run summary with recognized columns, row counts, unknown fields, and warnings; normalized rows are written only to the requested output path.

The import is separate from the app runtime and does not write to its SQLite approval database. Downloaded source and normalized data should stay outside the repository and must not be committed to a public portfolio. The script has no network client and never fetches a URL.

## Canonical output fields

Each row includes `dataset_kind`, `dataset_name`, `release_date`, `retrieved_at_utc`, `source_file`, `source_sha256`, `period_date`, `provider_code`, `provider_name`, `staff_group`, `metric_type`, `metric_label`, `metric_context`, `value`, `unit`, and `dimensions_json`.

`period_date` is an ISO calendar date for daily reports, `YYYY-MM` for monthly workforce reports, or `YYYY` for year-only data. Values remain aggregate observations. Preserve and compare source definitions before combining periods: provider reorganizations, core/escalation definitions, adult/paediatric scope, measurement timing, and revisions can break comparability.

## Data limits

- Bed snapshots are not encounter-level admissions or discharge events.
- Monthly workforce FTE/headcount does not describe staff availability by shift, ward, or specialty.
- The importer is a schema-normalization utility, not a quality certification or a prediction model.
- Check units, scope, missing dates, duplicates, and licensing for each release before evaluation or redistribution.
- The public app continues to use clearly labelled synthetic data; this importer does not enable live hospital operations.
