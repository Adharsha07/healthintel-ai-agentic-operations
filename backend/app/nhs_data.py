"""Opt-in normalization for public, aggregate NHS England CSV tables.

This module never downloads data. Callers must select and download a public
aggregate CSV themselves, then provide its local path. Patient-level input is
rejected by checking for common direct identifier columns before reading rows.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal


DatasetKind = Literal["beds", "workforce"]

OUTPUT_FIELDS = [
    "dataset_kind",
    "dataset_name",
    "release_date",
    "retrieved_at_utc",
    "source_file",
    "source_sha256",
    "period_date",
    "provider_code",
    "provider_name",
    "staff_group",
    "metric_type",
    "metric_label",
    "metric_context",
    "value",
    "unit",
    "dimensions_json",
]

_IDENTIFIER_ALIASES = {
    "period_date": {
        "date",
        "reportingdate",
        "reportingmonth",
        "reportingperiod",
        "reportdate",
        "snapshotdate",
        "perioddate",
        "dateofreport",
        "dateofmonth",
        "monthending",
        "monthenddate",
        "month",
        "period",
        "financialmonth",
        "monthofreport",
        "monthyear",
        "periodmonth",
        "yearmonth",
    },
    "provider_code": {
        "providercode",
        "trustcode",
        "organisationcode",
        "organizationcode",
        "orgcode",
        "nhstrustcode",
        "nhsorganisationcode",
        "nhsorganizationcode",
        "providerorganisationcode",
        "providerorganizationcode",
        "providerid",
        "trustid",
        "odsprovider code".replace(" ", ""),
        "ods code".replace(" ", ""),
    },
    "provider_name": {
        "providername",
        "trustname",
        "organisationname",
        "organizationname",
        "orgname",
        "nhstrustname",
        "providerorganisationname",
        "providerorganizationname",
        "provider",
        "trust",
    },
    "staff_group": {
        "staffgroup",
        "staffgroupname",
        "staffcategory",
        "staffcategoryname",
        "stafftype",
        "workforcegroup",
        "workforcecategory",
    },
}

_DIRECT_IDENTIFIER_HEADERS = {
    "nhsnumber",
    "patientnhsnumber",
    "patientid",
    "patientidentifier",
    "patientname",
    "firstname",
    "lastname",
    "dateofbirth",
    "dob",
    "medicalrecordnumber",
    "mrn",
    "emailaddress",
    "patientemail",
    "personid",
    "personidentifier",
    "individualid",
    "individualidentifier",
    "admissionid",
    "encounterid",
    "visitid",
    "caseid",
    "recordid",
    "localpatientid",
    "nhsnumberid",
}

_BED_METRIC_RULES = (
    ("occupied_beds", ("occupied", "occupiedbed", "occupiedbeds"), "beds"),
    ("available_beds", ("available", "availablebed", "availablebeds"), "beds"),
    ("staffed_beds", ("staffed", "staffedbed", "staffedbeds"), "beds"),
    ("bed_capacity", ("capacity", "capacitybed", "bedsopen"), "beds"),
)
_WORKFORCE_METRIC_RULES = (
    ("fte", ("fte", "fulltimeequivalent", "wholetimeequivalent"), "FTE"),
    ("headcount", ("headcount", "numberofstaff", "staffcount", "totalstaff", "employees"), "people"),
)

_MONTH_NAMES = (
    "%B %Y",
    "%b %Y",
    "%B-%Y",
    "%b-%Y",
    "%B%Y",
    "%b%Y",
)
_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%m/%d/%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y/%m/%d",
    "%Y%m%d",
)


class NHSDataError(ValueError):
    """Raised when a supplied NHS CSV cannot be safely normalized."""


@dataclass
class ImportResult:
    rows: list[dict[str, str]]
    source_path: str
    source_file: str
    source_sha256: str
    dataset_kind: DatasetKind
    dataset_name: str
    release_date: str
    retrieved_at_utc: str
    source_rows: int
    normalized_rows: int
    skipped_rows: int
    recognized_measure_columns: list[str]
    unrecognized_columns: list[str]
    warnings: list[str]

    def summary(self) -> dict[str, object]:
        """Return JSON-serializable run metadata without embedding source data."""
        result = asdict(self)
        result.pop("rows", None)
        result.pop("source_path", None)
        return result


def normalize_header(value: str) -> str:
    """Normalize a CSV header for robust matching across NHS table variants."""
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def _identify_columns(headers: list[str]) -> dict[str, str | None]:
    normalized = {header: normalize_header(header) for header in headers}
    found: dict[str, str | None] = {}
    for canonical, aliases in _IDENTIFIER_ALIASES.items():
        exact = next(
            (
                header
                for header in headers
                if normalized[header] in aliases
            ),
            None,
        )
        found[canonical] = exact or next(
            (
                header
                for header in headers
                if any(
                    len(alias) >= 6 and alias in normalized[header]
                    for alias in aliases
                )
            ),
            None,
        )
    return found


def _check_for_direct_identifiers(headers: list[str]) -> None:
    matched = [
        header
        for header in headers
        if normalize_header(header) in _DIRECT_IDENTIFIER_HEADERS
        or _looks_like_direct_identifier(header)
    ]
    if matched:
        raise NHSDataError(
            "Input appears to contain patient-level identifiers and was not read: "
            + ", ".join(matched)
        )


def _looks_like_direct_identifier(header: str) -> bool:
    normalized = normalize_header(header)
    sensitive_prefixes = ("patient", "person", "individual")
    identity_signals = (
        "id",
        "identifier",
        "name",
        "nhsnumber",
        "dateofbirth",
        "dob",
        "medicalrecord",
    )
    has_sensitive_subject = any(prefix in normalized for prefix in sensitive_prefixes)
    has_identity_signal = any(signal in normalized for signal in identity_signals)
    return has_sensitive_subject and has_identity_signal


def _parse_period(value: str) -> str | None:
    text = value.strip()
    if not text:
        return None
    if re.fullmatch(r"\d{4}-\d{2}", text):
        return text
    if re.fullmatch(r"\d{4}", text):
        return text
    if re.fullmatch(r"\d{6}", text):
        try:
            return datetime.strptime(text, "%Y%m").strftime("%Y-%m")
        except ValueError:
            return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    for fmt in _MONTH_NAMES:
        try:
            parsed = datetime.strptime(text, fmt)
            return parsed.strftime("%Y-%m")
        except ValueError:
            continue
    # Common month-end values sometimes include a time component.
    for sep in ("T", " "):
        if sep in text:
            parsed = _parse_period(text.split(sep, 1)[0])
            if parsed:
                return parsed
    return None


def _metric_type(header: str, kind: DatasetKind) -> tuple[str, str] | None:
    normalized = normalize_header(header)
    if kind == "beds" and "occupancy" in normalized and (
        "%" in header
        or any(signal in normalized for signal in ("percent", "percentage", "rate", "pct"))
    ):
        return "bed_occupancy_rate", "%"
    if kind == "workforce" and re.search(r"(?:^|[^A-Za-z])HC(?:$|[^A-Za-z])", header, re.IGNORECASE):
        return "headcount", "people"
    rules = _BED_METRIC_RULES if kind == "beds" else _WORKFORCE_METRIC_RULES
    for metric, signals, unit in rules:
        if any(signal in normalized for signal in signals):
            return metric, unit
    return None


def _number(value: str) -> float | None:
    text = value.strip().replace(",", "")
    if not text or text.casefold() in {"na", "n/a", "not available", "-", "—", ".."}:
        return None
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    text = text.replace("%", "")
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _metric_context(header: str) -> str:
    """Preserve common bed/workforce qualifiers encoded in wide headings."""
    normalized = normalize_header(header)
    contexts: list[str] = []
    for signal, label in (
        ("paediatric", "paediatric"),
        ("pediatric", "paediatric"),
        ("adult", "adult"),
        ("criticalcare", "critical care"),
        ("generalandacute", "general and acute"),
        ("core", "core"),
        ("escalation", "escalation"),
        ("overnight", "overnight"),
        ("medical", "medical"),
        ("nursing", "nursing"),
        ("midwifery", "midwifery"),
    ):
        if signal in normalized and label not in contexts:
            contexts.append(label)
    return "; ".join(contexts)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_nhs_csv(
    input_path: str | Path,
    *,
    dataset_kind: DatasetKind,
    dataset_name: str | None = None,
    release_date: str = "unknown",
    retrieved_at_utc: str | None = None,
    encoding: str = "utf-8-sig",
) -> ImportResult:
    """Normalize an NHS aggregate beds/workforce CSV into a long table.

    The output contains one row for each non-empty recognized measure cell.
    Original metric labels and common qualifiers remain available for audit.
    Unknown columns are reported in the result instead of silently treated as
    measures. The caller remains responsible for confirming the exact source
    definitions and re-use terms before publishing derived data.
    """
    if dataset_kind not in {"beds", "workforce"}:
        raise NHSDataError("dataset_kind must be 'beds' or 'workforce'")
    path = Path(input_path)
    if not path.is_file():
        raise NHSDataError(f"Input CSV does not exist: {path}")

    name = dataset_name or ("nhs_uec_daily_sitrep" if dataset_kind == "beds" else "nhs_hchs_workforce")
    retrieved = retrieved_at_utc or datetime.now(timezone.utc).isoformat(timespec="seconds")
    source_hash = _sha256(path)
    try:
        stream = path.open("r", encoding=encoding, newline="")
    except (OSError, UnicodeError) as exc:
        raise NHSDataError(f"Could not open input CSV: {exc}") from exc

    with stream:
        sample = stream.read(4096)
        stream.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        reader = csv.DictReader(stream, dialect=dialect)
        headers = [header for header in (reader.fieldnames or []) if header is not None]
        if not headers:
            raise NHSDataError("Input CSV has no header row")
        normalized_headers: dict[str, str] = {}
        duplicates: list[str] = []
        for header in headers:
            normalized_header = normalize_header(header)
            if normalized_header in normalized_headers:
                duplicates.append(header)
            normalized_headers[normalized_header] = header
        if duplicates:
            raise NHSDataError(
                "Input has duplicate column names after normalization: "
                + ", ".join(duplicates)
            )
        _check_for_direct_identifiers(headers)
        columns = _identify_columns(headers)
        period_column = columns["period_date"]
        if not period_column:
            raise NHSDataError(
                "Could not identify a reporting date/month column. Recognized aliases: "
                + ", ".join(sorted(_IDENTIFIER_ALIASES["period_date"]))
            )

        measure_columns: list[tuple[str, str, str]] = []
        for header in headers:
            measure = _metric_type(header, dataset_kind)
            if measure:
                metric, unit = measure
                measure_columns.append((header, metric, unit))
        if not measure_columns:
            hint = "beds: occupied/available/staffed/capacity" if dataset_kind == "beds" else "workforce: FTE/headcount"
            raise NHSDataError(f"No recognized {dataset_kind} measure columns found ({hint})")

        structural_columns = {value for value in columns.values() if value}
        structural_columns.add(period_column)
        if columns["staff_group"]:
            structural_columns.add(columns["staff_group"])
        measure_names = {header for header, _, _ in measure_columns}
        excluded = structural_columns | measure_names
        unrecognized = [header for header in headers if header not in excluded]
        rows: list[dict[str, str]] = []
        warnings: list[str] = []
        source_rows = 0
        skipped_rows = 0

        for line_number, source_row in enumerate(reader, start=2):
            source_rows += 1
            if None in source_row:
                skipped_rows += 1
                warnings.append(
                    f"Row {line_number}: extra delimited values found beyond the header columns"
                )
                continue
            period = _parse_period(source_row.get(period_column, "") or "")
            if not period:
                skipped_rows += 1
                warnings.append(f"Row {line_number}: reporting period is empty or unrecognized")
                continue

            provider_code = (source_row.get(columns["provider_code"], "") or "").strip() if columns["provider_code"] else ""
            provider_name = (source_row.get(columns["provider_name"], "") or "").strip() if columns["provider_name"] else ""
            staff_group = (source_row.get(columns["staff_group"], "") or "").strip() if columns["staff_group"] else ""

            dimensions: dict[str, str] = {}
            for header in unrecognized:
                value = (source_row.get(header, "") or "").strip()
                if value:
                    dimensions[header] = value

            row_had_metric = False
            for header, metric, unit in measure_columns:
                raw_value = source_row.get(header, "") or ""
                numeric_value = _number(raw_value)
                if numeric_value is None:
                    if raw_value.strip():
                        warnings.append(
                            f"Row {line_number}, column {header!r}: non-numeric measure {raw_value!r} ignored"
                        )
                    continue
                row_had_metric = True
                rows.append(
                    {
                        "dataset_kind": dataset_kind,
                        "dataset_name": name,
                        "release_date": release_date,
                        "retrieved_at_utc": retrieved,
                        "source_file": path.name,
                        "source_sha256": source_hash,
                        "period_date": period,
                        "provider_code": provider_code,
                        "provider_name": provider_name,
                        "staff_group": staff_group,
                        "metric_type": metric,
                        "metric_label": header,
                        "metric_context": _metric_context(header),
                        "value": str(numeric_value),
                        "unit": unit,
                        "dimensions_json": json.dumps(dimensions, ensure_ascii=False, sort_keys=True),
                    }
                )
            if not row_had_metric:
                skipped_rows += 1
                warnings.append(f"Row {line_number}: no numeric values found in recognized measure columns")

    if not columns["provider_code"] and not columns["provider_name"]:
        warnings.append("No provider code/name column was found; output rows have blank provider identifiers")
    if dataset_kind == "workforce" and not columns["staff_group"]:
        warnings.append("No staff-group column was found; output rows have blank staff_group values")
    if unrecognized:
        warnings.append("Unrecognized columns were retained as row dimensions: " + ", ".join(unrecognized))
    if not rows:
        raise NHSDataError("No rows with valid periods and numeric measures were found")

    return ImportResult(
        rows=rows,
        source_path=str(path.resolve()),
        source_file=path.name,
        source_sha256=source_hash,
        dataset_kind=dataset_kind,
        dataset_name=name,
        release_date=release_date,
        retrieved_at_utc=retrieved,
        source_rows=source_rows,
        normalized_rows=len(rows),
        skipped_rows=skipped_rows,
        recognized_measure_columns=[header for header, _, _ in measure_columns],
        unrecognized_columns=unrecognized,
        warnings=warnings,
    )


def write_normalized_csv(result: ImportResult, output_path: str | Path) -> Path:
    """Write standardized rows to a caller-selected CSV path."""
    path = Path(output_path)
    if path.resolve() == Path(result.source_path).resolve():
        raise NHSDataError("Output path must not overwrite the source CSV")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=OUTPUT_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(result.rows)
    return path
