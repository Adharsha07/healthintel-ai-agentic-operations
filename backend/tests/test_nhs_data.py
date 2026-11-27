import csv
import json
from pathlib import Path

import pytest

from app.nhs_data import NHSDataError, normalize_nhs_csv, write_normalized_csv


def write_source(path: Path, headers: list[str], rows: list[list[str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(headers)
        writer.writerows(rows)
    return path


def test_normalizes_bed_metrics_preserving_provider_and_context(tmp_path):
    source = write_source(
        tmp_path / "nhs_beds.csv",
        [
            "Reporting date",
            "Provider Code",
            "Provider Name",
            "Adult General and Acute Beds Occupied",
            "Adult General and Acute Beds Available",
            "Adult escalation beds available",
            "Region",
        ],
        [["27/11/2026", "R0A", "Example Trust", "425", "500", "12", "North"]],
    )

    result = normalize_nhs_csv(
        source,
        dataset_kind="beds",
        release_date="2026-11-27",
        retrieved_at_utc="2026-11-27T12:00:00+00:00",
    )

    assert result.normalized_rows == 3
    assert {row["metric_type"] for row in result.rows} == {"occupied_beds", "available_beds"}
    occupied = next(row for row in result.rows if row["metric_type"] == "occupied_beds")
    escalation = next(row for row in result.rows if row["metric_label"].startswith("Adult escalation"))
    assert occupied["provider_code"] == "R0A"
    assert occupied["provider_name"] == "Example Trust"
    assert occupied["period_date"] == "2026-11-27"
    assert occupied["metric_context"] == "adult; general and acute"
    assert escalation["metric_context"] == "adult; escalation"
    assert occupied["value"] == "425.0"
    assert occupied["release_date"] == "2026-11-27"
    assert len(result.source_sha256) == 64
    assert "Region" in result.unrecognized_columns
    assert result.rows[0]["dimensions_json"] == '{"Region": "North"}'


def test_normalizes_workforce_month_fte_and_headcount(tmp_path):
    source = write_source(
        tmp_path / "nhs_workforce.csv",
        ["Month Ending", "Trust Code", "Trust Name", "Staff Group", "HC", "FTE", "Region", "HCHS note"],
        [["September 2026", "R0A", "Example Trust", "Nursing", "1200", "1085.5", "North", "synthetic"]],
    )

    result = normalize_nhs_csv(source, dataset_kind="workforce", dataset_name="hchs_monthly")

    assert result.normalized_rows == 2
    assert {row["metric_type"] for row in result.rows} == {"headcount", "fte"}
    assert {row["period_date"] for row in result.rows} == {"2026-09"}
    assert {row["staff_group"] for row in result.rows} == {"Nursing"}
    assert {row["provider_code"] for row in result.rows} == {"R0A"}
    assert json.loads(result.rows[0]["dimensions_json"]) == {
        "Region": "North",
        "HCHS note": "synthetic",
    }
    assert "HCHS note" in result.unrecognized_columns


def test_normalizes_common_monthly_headers_and_bed_occupancy_rate(tmp_path):
    source = tmp_path / "beds_semicolon.csv"
    source.write_text(
        "Reporting Month;Org Code;Org Name;Bed occupancy %\n"
        "202609;R0A;Example Trust;87.5\n",
        encoding="utf-8",
    )

    result = normalize_nhs_csv(source, dataset_kind="beds")

    assert result.rows[0]["period_date"] == "2026-09"
    assert result.rows[0]["provider_code"] == "R0A"
    assert result.rows[0]["provider_name"] == "Example Trust"
    assert result.rows[0]["metric_type"] == "bed_occupancy_rate"
    assert result.rows[0]["unit"] == "%"
    assert result.rows[0]["value"] == "87.5"


def test_rejects_patient_level_identifier_variants(tmp_path):
    source = write_source(
        tmp_path / "not_aggregate.csv",
        ["Date", "Local Patient Identifier", "Occupied beds"],
        [["2026-11-27", "private", "1"]],
    )

    with pytest.raises(NHSDataError, match="patient-level identifiers"):
        normalize_nhs_csv(source, dataset_kind="beds")


def test_writes_normalized_csv_and_summary_omits_raw_rows(tmp_path):
    source = write_source(
        tmp_path / "beds.csv",
        ["Date", "Trust Code", "Occupied beds"],
        [["2026-11-27", "R0A", "425"]],
    )
    result = normalize_nhs_csv(source, dataset_kind="beds")
    output = write_normalized_csv(result, tmp_path / "normalized" / "beds.csv")

    with output.open(encoding="utf-8", newline="") as stream:
        saved = list(csv.DictReader(stream))
    assert len(saved) == 1
    assert saved[0]["provider_code"] == "R0A"
    assert saved[0]["source_sha256"] == result.source_sha256
    assert "rows" not in result.summary()
    assert "source_path" not in result.summary()


def test_rejects_direct_patient_identifiers_before_reading_rows(tmp_path):
    source = write_source(
        tmp_path / "not_aggregate.csv",
        ["Date", "NHS Number", "Occupied beds"],
        [["2026-11-27", "9999999999", "1"]],
    )

    with pytest.raises(NHSDataError, match="patient-level identifiers"):
        normalize_nhs_csv(source, dataset_kind="beds")


def test_reports_invalid_period_and_non_numeric_measure(tmp_path):
    source = write_source(
        tmp_path / "with_gaps.csv",
        ["Date", "Provider Code", "Occupied beds", "Available beds", "Subregion"],
        [
            ["2026-11-27", "R0A", "425", "not available", "North"],
            ["not a date", "R0A", "420", "500", "North"],
        ],
    )

    result = normalize_nhs_csv(source, dataset_kind="beds")

    assert result.normalized_rows == 1
    assert result.skipped_rows == 1
    assert any("non-numeric measure" in warning for warning in result.warnings)
    assert any("period is empty or unrecognized" in warning for warning in result.warnings)
    assert any("Subregion" in warning for warning in result.warnings)


def test_errors_when_input_does_not_exist_or_contains_no_measures(tmp_path):
    with pytest.raises(NHSDataError, match="does not exist"):
        normalize_nhs_csv(tmp_path / "missing.csv", dataset_kind="beds")

    source = write_source(tmp_path / "unknown.csv", ["Date", "Provider"], [["2026-11-27", "Trust"]])
    with pytest.raises(NHSDataError, match="No recognized beds measure"):
        normalize_nhs_csv(source, dataset_kind="beds")


def test_writer_refuses_to_overwrite_source_file(tmp_path):
    source = write_source(
        tmp_path / "beds.csv",
        ["Date", "Provider Code", "Occupied beds"],
        [["2026-11-27", "R0A", "425"]],
    )
    result = normalize_nhs_csv(source, dataset_kind="beds")

    with pytest.raises(NHSDataError, match="must not overwrite"):
        write_normalized_csv(result, source)
