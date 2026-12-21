import csv
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import xero_invoice_doctor as doc

HEADER = ["InvoiceNumber", "ContactName", "InvoiceDate",
          "DueDate", "Status", "Total", "AmountDue",
          "AmountPaid", "CurrencyCode", "Reference",
          "Description", "Quantity", "UnitAmount",
          "LineAmount", "TaxAmount", "AccountCode",
          "TrackingName1"]
SAMPLES = os.path.join(os.path.dirname(__file__), "..", "samples")
AS_OF = date(2026, 12, 19)


def base_row(**over):
    row = {h: "" for h in HEADER}
    row.update({
        "InvoiceNumber": "INV-1001", "ContactName": "Acme Ltd",
        "InvoiceDate": "2026-12-01", "DueDate": "2026-12-31",
        "Status": "AUTHORISED", "Total": "115.00",
        "AmountDue": "115.00", "AmountPaid": "0.00",
        "CurrencyCode": "NZD", "Reference": "PO-1",
        "Description": "Consulting", "Quantity": "1",
        "UnitAmount": "100.00", "LineAmount": "100.00",
        "TaxAmount": "15.00", "AccountCode": "200",
        "TrackingName1": "Sales",
    })
    row.update(over)
    return row


def write_csv(rows, header=HEADER):
    fd, path = tempfile.mkstemp(suffix=".csv")
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for r in rows:
            if isinstance(r, dict):
                writer.writerow([r.get(h, "") for h in header])
            else:
                writer.writerow(r)
    return path


def audit_rows(rows, header=HEADER, **opts):
    path = write_csv(rows, header)
    try:
        loaded, _, col_for = doc.load_rows(path)
    finally:
        os.unlink(path)
    full = {"as_of": AS_OF}
    for field in doc.FIELD_HEADERS:
        full["has_" + field + "_column"] = field in col_for
    full.update(opts)
    findings = doc.audit(loaded, full)
    return loaded, findings, full


def codes(findings):
    return [f.code for f in findings]


def run_main(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = doc.main(argv)
    return code, out.getvalue(), err.getvalue()


class TestLoadingAndParsing(unittest.TestCase):
    def test_clean_single_invoice_no_findings(self):
        _, findings, _ = audit_rows([base_row()])
        self.assertEqual(findings, [])

    def test_missing_invoice_number_column(self):
        header = [h for h in HEADER if h != "InvoiceNumber"]
        path = write_csv([base_row()], header=header)
        try:
            with self.assertRaises(doc.UsageError):
                doc.load_rows(path)
        finally:
            os.unlink(path)

    def test_missing_total_and_line_amount_columns(self):
        header = [h for h in HEADER
                  if h not in ("Total", "LineAmount")]
        path = write_csv([base_row()], header=header)
        try:
            with self.assertRaises(doc.UsageError):
                doc.load_rows(path)
        finally:
            os.unlink(path)

    def test_missing_file(self):
        with self.assertRaises(doc.UsageError):
            doc.load_rows("/nonexistent/invoices.csv")

    def test_empty_file(self):
        fd, path = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
        try:
            with self.assertRaises(doc.UsageError):
                doc.load_rows(path)
        finally:
            os.unlink(path)

    def test_header_only_file_is_clean(self):
        loaded, findings, opts = audit_rows([])
        self.assertEqual(loaded, [])
        self.assertEqual(findings, [])
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["health_score"], 100)
        self.assertEqual(summary["invoices"], 0)

    def test_camel_case_headers_match(self):
        # The bundled header is already Xero API CamelCase.
        loaded, findings, _ = audit_rows([base_row()])
        self.assertEqual(findings, [])
        self.assertEqual(loaded[0]["invoice_no"], "INV-1001")
        self.assertEqual(loaded[0]["amount_due"], "115.00")

    def test_snake_case_header_aliases(self):
        header = ["invoice_number", "contact_name",
                  "invoice_date", "due_date", "status", "total",
                  "amount_due", "amount_paid", "currency_code",
                  "reference", "description", "quantity",
                  "unit_amount", "line_amount", "tax_amount",
                  "account_code", "tracking_name_1"]
        row = ["INV-1", "Acme Ltd", "2026-12-01", "2026-12-31",
               "AUTHORISED", "115.00", "115.00", "0.00", "NZD",
               "PO-1", "Consulting", "1", "100.00", "100.00",
               "15.00", "200", "Sales"]
        _, findings, _ = audit_rows([row], header=header)
        self.assertEqual(findings, [])

    def test_spaced_header_aliases(self):
        header = ["Invoice Number", "Contact", "Date",
                  "Due Date", "Status", "Total", "Balance Due",
                  "Amount Paid", "Currency", "Ref",
                  "Description", "Qty", "Unit Price",
                  "Line Amount", "Tax Amount", "Account Code"]
        row = ["INV-1", "Acme Ltd", "2026-12-01", "2026-12-31",
               "AUTHORISED", "115.00", "115.00", "0.00", "NZD",
               "PO-1", "Consulting", "1", "100.00", "100.00",
               "15.00", "200"]
        _, findings, _ = audit_rows([row], header=header)
        self.assertEqual(findings, [])

    def test_normalize_header_splits_camel_case(self):
        self.assertEqual(doc.normalize_header("InvoiceNumber"),
                         "invoice number")
        self.assertEqual(doc.normalize_header("AmountDue"),
                         "amount due")
        self.assertEqual(doc.normalize_header("TrackingName1"),
                         "tracking name 1")
        self.assertEqual(doc.normalize_header("CurrencyCode"),
                         "currency code")

    def test_totals_row_is_skipped(self):
        loaded, findings, _ = audit_rows(
            [base_row(), ["Total"] + [""] * 16])
        self.assertEqual(len(loaded), 1)
        self.assertEqual(findings, [])

    def test_blank_rows_are_skipped(self):
        loaded, findings, _ = audit_rows(
            [base_row(), [""] * len(HEADER)])
        self.assertEqual(len(loaded), 1)
        self.assertEqual(findings, [])

    def test_bad_row_extra_cells(self):
        path = write_csv([base_row()])
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("INV-2,Acme Ltd,extra,cell,row,that,is,"
                     "far,too,long,for,the,header,row,yes,"
                     "really,it,is,long\n")
        try:
            loaded, _, col_for = doc.load_rows(path)
        finally:
            os.unlink(path)
        opts = {"as_of": AS_OF}
        for field in doc.FIELD_HEADERS:
            opts["has_" + field + "_column"] = field in col_for
        findings = doc.audit(loaded, opts)
        self.assertIn("bad_row", codes(findings))

    def test_money_with_symbol_and_thousands(self):
        value, err = doc.parse_money("$1,234.56")
        self.assertIsNone(err)
        self.assertEqual(value, Decimal("1234.56"))

    def test_money_parentheses_negative(self):
        value, err = doc.parse_money("(150.00)")
        self.assertIsNone(err)
        self.assertEqual(value, Decimal("-150.00"))

    def test_money_trailing_minus(self):
        value, _ = doc.parse_money("150.00-")
        self.assertEqual(value, Decimal("-150.00"))

    def test_money_comma_decimal_rejected(self):
        value, err = doc.parse_money("1234,56")
        self.assertIsNone(value)
        self.assertEqual(err, "bad_separator")

    def test_money_letters_rejected(self):
        value, err = doc.parse_money("abc")
        self.assertIsNone(value)
        self.assertEqual(err, "not_a_number")

    def test_money_blank_is_none(self):
        self.assertEqual(doc.parse_money("  "), (None, None))

    def test_date_formats(self):
        self.assertEqual(doc.parse_date("2026-12-01"),
                         date(2026, 12, 1))
        self.assertEqual(doc.parse_date("01/12/2026"),
                         date(2026, 12, 1))
        self.assertEqual(doc.parse_date("1 Dec 2026"),
                         date(2026, 12, 1))
        self.assertEqual(doc.parse_date("01-Dec-2026"),
                         date(2026, 12, 1))
        self.assertEqual(doc.parse_date("Dec 1, 2026"),
                         date(2026, 12, 1))
        self.assertEqual(doc.parse_date("2026/12/01"),
                         date(2026, 12, 1))

    def test_slash_dates_are_day_first(self):
        # Xero writes day first in NZ, AU and UK orgs.
        self.assertEqual(doc.parse_date("05/12/2026"),
                         date(2026, 12, 5))

    def test_slash_date_month_first_fallback(self):
        self.assertEqual(doc.parse_date("12/25/2026"),
                         date(2026, 12, 25))

    def test_xero_api_date_format(self):
        # 2026-12-01 00:00 UTC in milliseconds.
        self.assertEqual(
            doc.parse_date("/Date(1796083200000+1300)/"),
            date(2026, 12, 1))
        self.assertEqual(doc.parse_date("/Date(1796083200000)/"),
                         date(2026, 12, 1))

    def test_date_with_time_is_trimmed(self):
        self.assertEqual(doc.parse_date("2026-12-01T10:30:00"),
                         date(2026, 12, 1))
        self.assertEqual(
            doc.parse_date("2026-12-01 10:30:00+13:00"),
            date(2026, 12, 1))

    def test_invalid_date_is_none(self):
        self.assertIsNone(doc.parse_date("not a date"))
        self.assertIsNone(doc.parse_date(""))
        self.assertIsNone(doc.parse_date("2026-13-01"))


class TestStatuses(unittest.TestCase):
    def test_canonical_statuses(self):
        self.assertEqual(doc.canonical_status("DRAFT"), "draft")
        self.assertEqual(doc.canonical_status("SUBMITTED"),
                         "submitted")
        self.assertEqual(doc.canonical_status("AUTHORISED"),
                         "authorised")
        self.assertEqual(doc.canonical_status("PAID"), "paid")
        self.assertEqual(doc.canonical_status("VOIDED"),
                         "voided")
        self.assertEqual(doc.canonical_status("DELETED"),
                         "deleted")

    def test_status_ui_labels_and_us_spelling(self):
        self.assertEqual(
            doc.canonical_status("Awaiting Approval"),
            "submitted")
        self.assertEqual(
            doc.canonical_status("Awaiting Payment"),
            "authorised")
        self.assertEqual(doc.canonical_status("AUTHORIZED"),
                         "authorised")
        self.assertEqual(doc.canonical_status("Overdue"),
                         "authorised")

    def test_partially_paid_stays_authorised(self):
        self.assertEqual(
            doc.canonical_status("Partially Paid"),
            "authorised")

    def test_unknown_and_blank_status(self):
        self.assertIsNone(doc.canonical_status("Banana"))
        self.assertIsNone(doc.canonical_status(""))

    def test_paid_invoice_clean(self):
        _, findings, _ = audit_rows([base_row(
            Status="PAID", AmountDue="0.00",
            AmountPaid="115.00")])
        self.assertEqual(findings, [])

    def test_voided_total_is_not_flagged(self):
        # Xero keeps the total on a voided invoice; only a
        # surviving AmountDue is wrong.
        _, findings, _ = audit_rows([base_row(
            Status="VOIDED", AmountDue="0.00")])
        self.assertEqual(findings, [])

    def test_deleted_invoice_clean(self):
        _, findings, _ = audit_rows([base_row(
            Status="DELETED", AmountDue="0.00")])
        self.assertEqual(findings, [])

    def test_draft_recent_clean(self):
        _, findings, _ = audit_rows([base_row(
            Status="DRAFT", InvoiceDate="2026-12-15")])
        self.assertEqual(findings, [])

    def test_submitted_recent_clean(self):
        _, findings, _ = audit_rows([base_row(
            Status="SUBMITTED", InvoiceDate="2026-12-15")])
        self.assertEqual(findings, [])

    def test_missing_status_warns(self):
        _, findings, _ = audit_rows([base_row(Status="")])
        self.assertIn("missing_status", codes(findings))

    def test_unknown_status_warns(self):
        _, findings, _ = audit_rows([base_row(Status="Banana")])
        self.assertIn("unknown_status", codes(findings))

    def test_no_status_column_switches_checks_off(self):
        header = [h for h in HEADER if h != "Status"]
        _, findings, _ = audit_rows([base_row()], header=header)
        self.assertEqual(findings, [])


class TestMoneyAndLifecycle(unittest.TestCase):
    def test_paid_with_amount_due(self):
        _, findings, _ = audit_rows([base_row(
            Status="PAID", AmountDue="50.00",
            AmountPaid="65.00")])
        self.assertEqual(codes(findings),
                         ["paid_with_amount_due"])

    def test_authorised_zero_amount_due(self):
        _, findings, _ = audit_rows([base_row(
            AmountDue="0.00", AmountPaid="115.00")])
        self.assertEqual(codes(findings),
                         ["authorised_zero_amount_due"])

    def test_submitted_zero_amount_due(self):
        _, findings, _ = audit_rows([base_row(
            Status="SUBMITTED", InvoiceDate="2026-12-15",
            AmountDue="0.00", AmountPaid="115.00")])
        self.assertIn("submitted_zero_amount_due",
                      codes(findings))

    def test_voided_with_amount_due(self):
        _, findings, _ = audit_rows([base_row(Status="VOIDED")])
        self.assertEqual(codes(findings),
                         ["voided_with_amount_due"])

    def test_deleted_with_amount_due(self):
        _, findings, _ = audit_rows([base_row(Status="DELETED")])
        self.assertEqual(codes(findings),
                         ["deleted_with_amount_due"])

    def test_paid_due_mismatch(self):
        _, findings, _ = audit_rows([base_row(
            AmountDue="100.00", AmountPaid="10.00")])
        self.assertEqual(codes(findings), ["paid_due_mismatch"])

    def test_paid_due_within_tolerance_passes(self):
        _, findings, _ = audit_rows([base_row(
            AmountDue="114.99", AmountPaid="0.00")])
        self.assertEqual(findings, [])

    def test_paid_due_past_tolerance_fails(self):
        _, findings, _ = audit_rows([base_row(
            AmountDue="114.98", AmountPaid="0.00")])
        self.assertEqual(codes(findings), ["paid_due_mismatch"])

    def test_part_paid_authorised_clean(self):
        _, findings, _ = audit_rows([base_row(
            AmountDue="57.50", AmountPaid="57.50")])
        self.assertEqual(findings, [])

    def test_negative_total(self):
        _, findings, _ = audit_rows([base_row(
            Total="-115.00", AmountDue="-115.00",
            LineAmount="-100.00", UnitAmount="-100.00",
            TaxAmount="-15.00")])
        self.assertIn("negative_total", codes(findings))
        self.assertIn("negative_amount_due", codes(findings))

    def test_zero_total_warns(self):
        _, findings, _ = audit_rows([base_row(
            Total="0.00", AmountDue="0.00", LineAmount="0.00",
            UnitAmount="0.00", TaxAmount="0.00")])
        self.assertIn("zero_total", codes(findings))

    def test_zero_total_voided_quiet(self):
        _, findings, _ = audit_rows([base_row(
            Status="VOIDED", Total="0.00", AmountDue="0.00",
            LineAmount="0.00", UnitAmount="0.00",
            TaxAmount="0.00")])
        self.assertEqual(findings, [])

    def test_amount_due_exceeds_total(self):
        _, findings, _ = audit_rows([base_row(
            AmountDue="200.00", AmountPaid="-85.00")])
        self.assertIn("amount_due_exceeds_total",
                      codes(findings))

    def test_amount_paid_exceeds_total(self):
        _, findings, _ = audit_rows([base_row(
            Status="PAID", AmountDue="0.00",
            AmountPaid="200.00")])
        self.assertIn("amount_paid_exceeds_total",
                      codes(findings))

    def test_negative_amount_paid(self):
        _, findings, _ = audit_rows([base_row(
            AmountDue="130.00", AmountPaid="-15.00")])
        self.assertIn("negative_amount_paid", codes(findings))

    def test_missing_total(self):
        _, findings, _ = audit_rows([base_row(Total="")])
        self.assertIn("missing_total", codes(findings))

    def test_invalid_total(self):
        _, findings, _ = audit_rows([base_row(Total="lots")])
        self.assertIn("invalid_total", codes(findings))

    def test_invalid_amount_due(self):
        _, findings, _ = audit_rows([base_row(
            AmountDue="soon")])
        self.assertIn("invalid_amount_due", codes(findings))

    def test_invalid_amount_paid(self):
        _, findings, _ = audit_rows([base_row(
            AmountPaid="some")])
        self.assertIn("invalid_amount_paid", codes(findings))

    def test_missing_amount_due_warns(self):
        _, findings, _ = audit_rows([base_row(AmountDue="")])
        self.assertIn("missing_amount_due", codes(findings))

    def test_payment_before_authorised_draft(self):
        _, findings, _ = audit_rows([base_row(
            Status="DRAFT", InvoiceDate="2026-12-15",
            AmountDue="65.00", AmountPaid="50.00")])
        self.assertIn("payment_before_authorised",
                      codes(findings))

    def test_payment_before_authorised_submitted(self):
        _, findings, _ = audit_rows([base_row(
            Status="SUBMITTED", InvoiceDate="2026-12-15",
            AmountDue="65.00", AmountPaid="50.00")])
        self.assertIn("payment_before_authorised",
                      codes(findings))

    def test_voided_with_amount_paid(self):
        _, findings, _ = audit_rows([base_row(
            Status="VOIDED", AmountDue="0.00",
            AmountPaid="115.00")])
        self.assertEqual(codes(findings),
                         ["voided_with_amount_paid"])


class TestDatesAndAging(unittest.TestCase):
    def test_due_before_invoice_date(self):
        _, findings, _ = audit_rows([base_row(
            DueDate="2026-11-01")])
        self.assertIn("due_before_invoice_date",
                      codes(findings))

    def test_due_same_day_as_invoice_ok(self):
        _, findings, _ = audit_rows([base_row(
            InvoiceDate="2026-12-19", DueDate="2026-12-19")])
        self.assertEqual(findings, [])

    def test_invalid_invoice_date(self):
        _, findings, _ = audit_rows([base_row(
            InvoiceDate="whenever")])
        self.assertIn("invalid_invoice_date", codes(findings))

    def test_invalid_due_date(self):
        _, findings, _ = audit_rows([base_row(
            DueDate="whenever")])
        self.assertIn("invalid_due_date", codes(findings))

    def test_missing_invoice_date_warns(self):
        _, findings, _ = audit_rows([base_row(InvoiceDate="")])
        self.assertIn("missing_invoice_date", codes(findings))

    def test_missing_due_date_authorised_is_error(self):
        _, findings, _ = audit_rows([base_row(DueDate="")])
        match = [f for f in findings
                 if f.code == "missing_due_date"]
        self.assertEqual(len(match), 1)
        self.assertEqual(match[0].severity, "error")

    def test_missing_due_date_submitted_is_warning(self):
        _, findings, _ = audit_rows([base_row(
            Status="SUBMITTED", InvoiceDate="2026-12-15",
            DueDate="")])
        match = [f for f in findings
                 if f.code == "missing_due_date"]
        self.assertEqual(len(match), 1)
        self.assertEqual(match[0].severity, "warning")

    def test_missing_due_date_draft_quiet(self):
        _, findings, _ = audit_rows([base_row(
            Status="DRAFT", InvoiceDate="2026-12-15",
            DueDate="")])
        self.assertEqual(findings, [])

    def test_future_dated_invoice_warns(self):
        _, findings, _ = audit_rows([base_row(
            InvoiceDate="2026-12-25", DueDate="2027-01-24")])
        self.assertEqual(codes(findings),
                         ["future_dated_invoice"])

    def test_future_dated_voided_quiet(self):
        _, findings, _ = audit_rows([base_row(
            Status="VOIDED", AmountDue="0.00",
            InvoiceDate="2026-12-25", DueDate="2027-01-24")])
        self.assertEqual(findings, [])

    def test_overdue_authorised_bucket_1_30(self):
        _, findings, _ = audit_rows([base_row(
            InvoiceDate="2026-11-04", DueDate="2026-12-04")])
        self.assertEqual(codes(findings), ["overdue_invoice"])
        self.assertIn("1-30", findings[0].message)

    def test_overdue_bucket_boundaries(self):
        self.assertEqual(doc.aging_bucket(1), "1-30")
        self.assertEqual(doc.aging_bucket(30), "1-30")
        self.assertEqual(doc.aging_bucket(31), "31-60")
        self.assertEqual(doc.aging_bucket(60), "31-60")
        self.assertEqual(doc.aging_bucket(61), "61-90")
        self.assertEqual(doc.aging_bucket(90), "61-90")
        self.assertEqual(doc.aging_bucket(91), "90+")

    def test_due_today_is_not_overdue(self):
        _, findings, _ = audit_rows([base_row(
            DueDate="2026-12-19")])
        self.assertEqual(findings, [])

    def test_draft_past_due_is_not_overdue(self):
        _, findings, _ = audit_rows([base_row(
            Status="DRAFT", InvoiceDate="2026-12-10",
            DueDate="2026-12-15")])
        self.assertNotIn("overdue_invoice", codes(findings))

    def test_submitted_past_due_is_not_overdue(self):
        _, findings, _ = audit_rows([base_row(
            Status="SUBMITTED", InvoiceDate="2026-12-10",
            DueDate="2026-12-15")])
        self.assertNotIn("overdue_invoice", codes(findings))

    def test_paid_past_due_is_not_overdue(self):
        _, findings, _ = audit_rows([base_row(
            Status="PAID", AmountDue="0.00",
            AmountPaid="115.00", DueDate="2026-12-10")])
        self.assertEqual(findings, [])

    def test_stale_draft(self):
        _, findings, _ = audit_rows([base_row(
            Status="DRAFT", InvoiceDate="2026-10-01",
            DueDate="2026-10-31")])
        self.assertEqual(codes(findings), ["stale_draft"])

    def test_stale_submitted(self):
        _, findings, _ = audit_rows([base_row(
            Status="SUBMITTED", InvoiceDate="2026-10-01",
            DueDate="2026-10-31")])
        self.assertEqual(codes(findings), ["stale_submitted"])

    def test_stale_exactly_at_threshold_passes(self):
        # 2026-11-19 to 2026-12-19 is exactly 30 days.
        _, findings, _ = audit_rows([base_row(
            Status="DRAFT", InvoiceDate="2026-11-19",
            DueDate="2026-12-19")])
        self.assertEqual(findings, [])

    def test_stale_days_flag_moves_threshold(self):
        _, findings, _ = audit_rows(
            [base_row(Status="DRAFT",
                      InvoiceDate="2026-12-10",
                      DueDate="2027-01-09")],
            stale_days=7)
        self.assertEqual(codes(findings), ["stale_draft"])

    def test_authorised_old_is_overdue_not_stale(self):
        _, findings, _ = audit_rows([base_row(
            InvoiceDate="2026-08-01", DueDate="2026-08-31")])
        self.assertEqual(codes(findings), ["overdue_invoice"])
        self.assertIn("90+", findings[0].message)


class TestIdentityAndGrouping(unittest.TestCase):
    def test_missing_contact(self):
        _, findings, _ = audit_rows([base_row(ContactName="")])
        self.assertEqual(codes(findings), ["missing_contact"])

    def test_missing_invoice_number(self):
        _, findings, _ = audit_rows([base_row(InvoiceNumber="")])
        match = [f for f in findings
                 if f.code == "missing_invoice_number"]
        self.assertEqual(len(match), 1)
        self.assertEqual(match[0].severity, "error")

    def test_missing_invoice_number_draft_is_warning(self):
        _, findings, _ = audit_rows([base_row(
            InvoiceNumber="", Status="DRAFT",
            InvoiceDate="2026-12-15")])
        match = [f for f in findings
                 if f.code == "missing_invoice_number"]
        self.assertEqual(len(match), 1)
        self.assertEqual(match[0].severity, "warning")

    def test_duplicate_invoice_number(self):
        rows = [base_row(),
                base_row(Description="Hosting",
                         InvoiceDate="2026-12-05",
                         DueDate="2027-01-04", Total="230.00",
                         AmountDue="230.00", UnitAmount="200.00",
                         LineAmount="200.00", TaxAmount="30.00")]
        _, findings, _ = audit_rows(rows)
        self.assertIn("duplicate_invoice_number",
                      codes(findings))
        self.assertIn("duplicate_invoice_conflict",
                      codes(findings))

    def test_line_rows_group_into_one_invoice(self):
        rows = [base_row(),
                base_row(Description="Hosting",
                         UnitAmount="50.00", LineAmount="50.00",
                         TaxAmount="7.50", Total="172.50",
                         AmountDue="172.50")]
        # First row total disagrees, so instead build both
        # rows with the shared invoice-level total.
        rows = [base_row(Total="172.50", AmountDue="172.50"),
                base_row(Description="Hosting",
                         UnitAmount="50.00", LineAmount="50.00",
                         TaxAmount="7.50", Total="172.50",
                         AmountDue="172.50")]
        loaded, findings, opts = audit_rows(rows)
        self.assertEqual(findings, [])
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["invoices"], 1)
        self.assertEqual(summary["rows"], 2)

    def test_line_rows_blank_total_on_second_line(self):
        rows = [base_row(Total="172.50", AmountDue="172.50"),
                base_row(Description="Hosting", Total="",
                         AmountDue="", AmountPaid="",
                         UnitAmount="50.00", LineAmount="50.00",
                         TaxAmount="7.50")]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(findings, [])

    def test_duplicate_without_line_columns(self):
        header = [h for h in HEADER if h not in (
            "Description", "Quantity", "UnitAmount",
            "LineAmount", "TaxAmount", "AccountCode",
            "TrackingName1")]
        _, findings, _ = audit_rows(
            [base_row(), base_row()], header=header)
        self.assertIn("duplicate_invoice_number",
                      codes(findings))

    def test_accpay_bills_are_excluded(self):
        header = HEADER + ["Type"]
        rows = [dict(base_row(), Type="ACCREC"),
                dict(base_row(InvoiceNumber="BILL-1",
                              ContactName="Supplier Ltd"),
                     Type="ACCPAY")]
        loaded, findings, opts = audit_rows(rows, header=header)
        self.assertEqual(findings, [])
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["excluded_bill_rows"], 1)
        self.assertEqual(summary["invoices"], 1)

    def test_unknown_invoice_type_warns(self):
        header = HEADER + ["Type"]
        rows = [dict(base_row(), Type="ACCMYSTERY")]
        _, findings, _ = audit_rows(rows, header=header)
        self.assertIn("unknown_invoice_type", codes(findings))


class TestInvoiceNumberGaps(unittest.TestCase):
    def audit_numbers(self, *numbers):
        _, findings, _ = audit_rows(
            [base_row(InvoiceNumber=n) for n in numbers])
        return findings

    def test_gap_warns_once_and_names_missing_number(self):
        findings = self.audit_numbers("INV-1001", "INV-1002",
                                      "INV-1004")
        self.assertEqual(codes(findings), ["invoice_number_gap"])
        self.assertEqual(findings[0].severity, "warning")
        self.assertIn("INV-1003", findings[0].message)

    def test_consecutive_numbers_in_any_order_are_clean(self):
        findings = self.audit_numbers("INV-11", "INV-9", "INV-10")
        self.assertEqual(findings, [])

    def test_prefixes_do_not_fill_each_others_gaps(self):
        findings = self.audit_numbers(
            "INV-101", "WEB-101", "WEB-102",
            "INV-103", "INV-104", "WEB-104")
        self.assertEqual(codes(findings), ["invoice_number_gap"] * 2)
        matches = [("INV-102" in f.message, "WEB-103" in f.message)
                   for f in findings]
        self.assertCountEqual(matches, [(True, False), (False, True)])

    def test_fewer_than_three_invoices_per_prefix_are_skipped(self):
        findings = self.audit_numbers(
            "INV-1001", "INV-1004", "WEB-1001", "WEB-1005")
        self.assertEqual(findings, [])

    def test_repeated_rows_do_not_reach_three_invoices(self):
        findings = self.audit_numbers("INV-1001", "INV-1001",
                                      "INV-1004")
        self.assertNotIn("invoice_number_gap", codes(findings))

    def test_zero_and_leading_zeroes(self):
        findings = self.audit_numbers("INV-0000", "INV-0002",
                                      "INV-0003")
        self.assertEqual(codes(findings), ["invoice_number_gap"])
        self.assertIn("INV-0001", findings[0].message)

    def test_multiple_gaps_share_one_warning_per_prefix(self):
        findings = self.audit_numbers("INV-007", "inv-003",
                                      "INV-001", "INV-005")
        self.assertEqual(codes(findings), ["invoice_number_gap"])
        for example in ("INV-002", "INV-004", "INV-006"):
            self.assertIn(example, findings[0].message.upper())

    def test_large_jump_caps_examples(self):
        findings = self.audit_numbers("INV-10000", "INV-10001",
                                      "INV-90000")
        self.assertEqual(codes(findings), ["invoice_number_gap"])
        message = findings[0].message
        self.assertIn("INV-10002", message)
        self.assertNotIn("INV-10007", message)
        self.assertLess(len(message), 500)


class TestLinesAndTax(unittest.TestCase):
    def test_line_total_mismatch(self):
        _, findings, _ = audit_rows([base_row(
            LineAmount="90.00", UnitAmount="90.00")])
        self.assertEqual(codes(findings),
                         ["line_total_mismatch"])

    def test_line_amount_mismatch(self):
        _, findings, _ = audit_rows([base_row(
            Quantity="2", LineAmount="150.00",
            Total="172.50", AmountDue="172.50",
            TaxAmount="22.50")])
        self.assertEqual(codes(findings),
                         ["line_amount_mismatch"])

    def test_tax_exceeds_total(self):
        _, findings, _ = audit_rows([base_row(
            TaxAmount="150.00")])
        self.assertIn("tax_exceeds_total", codes(findings))

    def test_tax_equal_to_total_ok(self):
        _, findings, _ = audit_rows([base_row(
            LineAmount="0.00", UnitAmount="0.00",
            TaxAmount="115.00")])
        self.assertNotIn("tax_exceeds_total", codes(findings))

    def test_subtotal_plus_tax_mismatch(self):
        header = HEADER + ["SubTotal", "TotalTax"]
        rows = [dict(base_row(), SubTotal="100.00",
                     TotalTax="20.00")]
        _, findings, _ = audit_rows(rows, header=header)
        self.assertIn("subtotal_tax_mismatch", codes(findings))

    def test_subtotal_plus_tax_ok(self):
        header = HEADER + ["SubTotal", "TotalTax"]
        rows = [dict(base_row(), SubTotal="100.00",
                     TotalTax="15.00")]
        _, findings, _ = audit_rows(rows, header=header)
        self.assertEqual(findings, [])

    def test_total_tax_preferred_for_line_sum(self):
        # Per-line TaxAmount blank, invoice TotalTax present.
        header = HEADER + ["TotalTax"]
        rows = [dict(base_row(TaxAmount=""), TotalTax="15.00")]
        _, findings, _ = audit_rows(rows, header=header)
        self.assertEqual(findings, [])

    def test_discount_rate_applies_to_line(self):
        header = HEADER + ["DiscountRate"]
        rows = [dict(base_row(
            Quantity="2", LineAmount="180.00",
            Total="207.00", AmountDue="207.00",
            TaxAmount="27.00"), DiscountRate="10")]
        _, findings, _ = audit_rows(rows, header=header)
        self.assertEqual(findings, [])

    def test_discount_out_of_range(self):
        header = HEADER + ["DiscountRate"]
        rows = [dict(base_row(), DiscountRate="150")]
        _, findings, _ = audit_rows(rows, header=header)
        self.assertIn("discount_out_of_range", codes(findings))

    def test_invalid_quantity(self):
        _, findings, _ = audit_rows([base_row(Quantity="two")])
        self.assertIn("invalid_quantity", codes(findings))

    def test_invalid_unit_amount(self):
        _, findings, _ = audit_rows([base_row(
            UnitAmount="cheap")])
        self.assertIn("invalid_unit_amount", codes(findings))

    def test_invalid_line_amount(self):
        _, findings, _ = audit_rows([base_row(
            LineAmount="some")])
        self.assertIn("invalid_line_amount", codes(findings))

    def test_invalid_tax_amount(self):
        _, findings, _ = audit_rows([base_row(
            TaxAmount="gst")])
        self.assertIn("invalid_tax_amount", codes(findings))

    def test_negative_quantity_warns(self):
        _, findings, _ = audit_rows([base_row(
            Quantity="-1", LineAmount="-100.00",
            Total="-85.00", AmountDue="-85.00",
            TaxAmount="15.00")])
        self.assertIn("negative_quantity", codes(findings))

    def test_zero_quantity_warns(self):
        _, findings, _ = audit_rows([base_row(
            Quantity="0", LineAmount="0.00", Total="0.00",
            AmountDue="0.00", TaxAmount="0.00",
            Status="VOIDED")])
        # Voided lines are not audited.
        self.assertNotIn("zero_quantity", codes(findings))
        _, findings, _ = audit_rows([base_row(
            Quantity="0", LineAmount="100.00")])
        self.assertIn("zero_quantity", codes(findings))

    def test_negative_unit_amount_warns(self):
        _, findings, _ = audit_rows([base_row(
            UnitAmount="-100.00", LineAmount="-100.00",
            Total="-85.00", AmountDue="-85.00")])
        self.assertIn("negative_unit_amount", codes(findings))

    def test_missing_description_warns(self):
        _, findings, _ = audit_rows([base_row(Description="")])
        self.assertEqual(codes(findings),
                         ["missing_description"])

    def test_missing_account_code_warns(self):
        _, findings, _ = audit_rows([base_row(AccountCode="")])
        self.assertEqual(codes(findings),
                         ["missing_account_code"])

    def test_missing_account_code_draft_quiet(self):
        _, findings, _ = audit_rows([base_row(
            Status="DRAFT", InvoiceDate="2026-12-15",
            AccountCode="")])
        self.assertEqual(findings, [])

    def test_duplicate_line_item_warns(self):
        rows = [base_row(Total="230.00", AmountDue="230.00"),
                base_row(Total="230.00", AmountDue="230.00")]
        _, findings, _ = audit_rows(rows)
        self.assertEqual(codes(findings),
                         ["duplicate_line_item"])

    def test_incomplete_line_warns(self):
        _, findings, _ = audit_rows([base_row(
            Quantity="", UnitAmount="", LineAmount="")])
        self.assertIn("incomplete_line", codes(findings))

    def test_line_priced_from_quantity_and_unit(self):
        _, findings, _ = audit_rows([base_row(LineAmount="")])
        self.assertEqual(findings, [])


class TestCurrencyConcentrationReference(unittest.TestCase):
    def test_currency_mixing_warns_and_excludes(self):
        rows = [base_row(),
                base_row(InvoiceNumber="INV-2",
                         ContactName="Beta Ltd",
                         CurrencyCode="USD")]
        loaded, findings, opts = audit_rows(rows)
        self.assertIn("currency_mixing", codes(findings))
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["primary_currency"], "NZD")
        self.assertEqual(summary["total_open_balance"],
                         "115.00")

    def test_currency_flag_makes_mismatch_an_error(self):
        _, findings, _ = audit_rows(
            [base_row(CurrencyCode="USD")], currency="NZD")
        match = [f for f in findings
                 if f.code == "currency_mismatch"]
        self.assertEqual(len(match), 1)
        self.assertEqual(match[0].severity, "error")

    def test_missing_currency_warns(self):
        _, findings, _ = audit_rows([base_row(CurrencyCode="")])
        self.assertIn("missing_currency", codes(findings))

    def test_invalid_currency_warns(self):
        _, findings, _ = audit_rows([base_row(
            CurrencyCode="DOLLARS")])
        self.assertIn("invalid_currency", codes(findings))

    def test_contact_concentration(self):
        rows = [
            base_row(Total="1150.00", AmountDue="1150.00",
                     Quantity="10", LineAmount="1000.00",
                     TaxAmount="150.00"),
            base_row(InvoiceNumber="INV-2",
                     ContactName="Beta Ltd"),
            base_row(InvoiceNumber="INV-3",
                     ContactName="Gamma Ltd"),
        ]
        _, findings, _ = audit_rows(rows)
        self.assertIn("contact_concentration", codes(findings))

    def test_concentration_needs_three_contacts(self):
        rows = [base_row(Total="1150.00", AmountDue="1150.00",
                         Quantity="10", LineAmount="1000.00",
                         TaxAmount="150.00"),
                base_row(InvoiceNumber="INV-2",
                         ContactName="Beta Ltd")]
        _, findings, _ = audit_rows(rows)
        self.assertNotIn("contact_concentration",
                         codes(findings))

    def test_concentration_exactly_half_passes(self):
        rows = [
            base_row(Total="230.00", AmountDue="230.00",
                     Quantity="2", LineAmount="200.00",
                     TaxAmount="30.00"),
            base_row(InvoiceNumber="INV-2",
                     ContactName="Beta Ltd"),
            base_row(InvoiceNumber="INV-3",
                     ContactName="Gamma Ltd"),
        ]
        _, findings, _ = audit_rows(rows)
        self.assertNotIn("contact_concentration",
                         codes(findings))

    def test_missing_reference_share(self):
        rows = [base_row(InvoiceNumber="INV-%d" % i,
                         ContactName="Contact %d" % i,
                         Reference="")
                for i in range(1, 5)]
        _, findings, _ = audit_rows(rows)
        self.assertIn("missing_reference_share",
                      codes(findings))

    def test_reference_share_at_threshold_passes(self):
        rows = [base_row(InvoiceNumber="INV-1", Reference=""),
                base_row(InvoiceNumber="INV-2",
                         ContactName="Beta Ltd", Reference=""),
                base_row(InvoiceNumber="INV-3",
                         ContactName="Gamma Ltd"),
                base_row(InvoiceNumber="INV-4",
                         ContactName="Delta Ltd")]
        _, findings, _ = audit_rows(rows)
        self.assertNotIn("missing_reference_share",
                         codes(findings))

    def test_reference_share_needs_four_invoices(self):
        rows = [base_row(Reference="")]
        _, findings, _ = audit_rows(rows)
        self.assertNotIn("missing_reference_share",
                         codes(findings))

    def test_no_reference_column_switches_check_off(self):
        header = [h for h in HEADER if h != "Reference"]
        rows = [base_row(InvoiceNumber="INV-%d" % i,
                         ContactName="Contact %d" % i,
                         Reference="")
                for i in range(1, 5)]
        _, findings, _ = audit_rows(rows, header=header)
        self.assertNotIn("missing_reference_share",
                         codes(findings))


class TestFullyPaidDate(unittest.TestCase):
    HEADER2 = HEADER + ["FullyPaidOnDate"]

    def test_paid_with_paid_date_clean(self):
        rows = [dict(base_row(Status="PAID", AmountDue="0.00",
                              AmountPaid="115.00"),
                     FullyPaidOnDate="2026-12-10")]
        _, findings, _ = audit_rows(rows, header=self.HEADER2)
        self.assertEqual(findings, [])

    def test_paid_without_paid_date_warns(self):
        rows = [dict(base_row(Status="PAID", AmountDue="0.00",
                              AmountPaid="115.00"),
                     FullyPaidOnDate="")]
        _, findings, _ = audit_rows(rows, header=self.HEADER2)
        self.assertIn("paid_without_paid_date", codes(findings))

    def test_paid_date_but_not_paid_warns(self):
        rows = [dict(base_row(), FullyPaidOnDate="2026-12-10")]
        _, findings, _ = audit_rows(rows, header=self.HEADER2)
        self.assertIn("paid_date_but_not_paid", codes(findings))

    def test_invalid_paid_date(self):
        rows = [dict(base_row(), FullyPaidOnDate="soon")]
        _, findings, _ = audit_rows(rows, header=self.HEADER2)
        self.assertIn("invalid_paid_date", codes(findings))


class TestSummary(unittest.TestCase):
    def test_health_score_formula(self):
        rows = [base_row(ContactName=""),
                base_row(InvoiceNumber="INV-2",
                         ContactName="Beta Ltd",
                         InvoiceDate="2026-12-25",
                         DueDate="2027-01-24")]
        loaded, findings, opts = audit_rows(rows)
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["errors"], 1)
        self.assertEqual(summary["warnings"], 1)
        # 100 - (100 + 20) // 2 = 40
        self.assertEqual(summary["health_score"], 40)

    def test_open_balance_counts_authorised_only(self):
        rows = [base_row(),
                base_row(InvoiceNumber="INV-2",
                         ContactName="Beta Ltd",
                         Status="DRAFT",
                         InvoiceDate="2026-12-15"),
                base_row(InvoiceNumber="INV-3",
                         ContactName="Gamma Ltd",
                         Status="SUBMITTED",
                         InvoiceDate="2026-12-15"),
                base_row(InvoiceNumber="INV-4",
                         ContactName="Delta Ltd",
                         Status="PAID", AmountDue="0.00",
                         AmountPaid="115.00")]
        loaded, findings, opts = audit_rows(rows)
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["total_open_balance"],
                         "115.00")
        self.assertEqual(summary["total_invoiced"], "230.00")
        self.assertEqual(summary["draft_total"], "115.00")
        self.assertEqual(summary["submitted_total"], "115.00")
        self.assertEqual(summary["statuses"],
                         {"authorised": 1, "draft": 1,
                          "submitted": 1, "paid": 1})

    def test_aging_buckets_and_overdue_share(self):
        rows = [
            base_row(InvoiceDate="2026-11-04",
                     DueDate="2026-12-04"),
            base_row(InvoiceNumber="INV-2",
                     ContactName="Beta Ltd",
                     InvoiceDate="2026-09-01",
                     DueDate="2026-10-01",
                     Total="230.00", AmountDue="230.00",
                     Quantity="2", LineAmount="200.00",
                     TaxAmount="30.00"),
            base_row(InvoiceNumber="INV-3",
                     ContactName="Gamma Ltd"),
        ]
        loaded, findings, opts = audit_rows(rows)
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["aging"]["1-30"]["invoices"],
                         1)
        self.assertEqual(summary["aging"]["61-90"]["amount"],
                         "230.00")
        self.assertEqual(summary["aging"]["current"]["amount"],
                         "115.00")
        self.assertEqual(summary["overdue_invoices"], 2)
        self.assertEqual(summary["overdue_total"], "345.00")
        self.assertEqual(summary["overdue_share_percent"],
                         "75.0")

    def test_top_contacts_sorted_with_share(self):
        rows = [
            base_row(Total="230.00", AmountDue="230.00",
                     Quantity="2", LineAmount="200.00",
                     TaxAmount="30.00"),
            base_row(InvoiceNumber="INV-2",
                     ContactName="Beta Ltd"),
            base_row(InvoiceNumber="INV-3",
                     ContactName="Gamma Ltd"),
        ]
        loaded, findings, opts = audit_rows(rows)
        summary = doc.summarize(loaded, findings, opts)
        top = summary["top_contacts_open"]
        self.assertEqual(top[0]["contact"], "Acme Ltd")
        self.assertEqual(top[0]["share_percent"], "50.0")
        self.assertEqual(len(top), 3)

    def test_reference_coverage_in_summary(self):
        rows = [base_row(Reference=""),
                base_row(InvoiceNumber="INV-2",
                         ContactName="Beta Ltd")]
        loaded, findings, opts = audit_rows(rows)
        summary = doc.summarize(loaded, findings, opts)
        self.assertEqual(summary["reference_eligible"], 2)
        self.assertEqual(summary["reference_missing"], 1)
        self.assertEqual(
            summary["reference_missing_share_percent"], "50.0")

    def test_per_month_breakdown(self):
        rows = [base_row(),
                base_row(InvoiceNumber="INV-2",
                         ContactName="Beta Ltd",
                         Status="PAID", AmountDue="0.00",
                         AmountPaid="115.00",
                         InvoiceDate="2026-11-15",
                         DueDate="2026-12-15")]
        loaded, findings, opts = audit_rows(rows)
        summary = doc.summarize(loaded, findings, opts)
        months = {m["month"]: m for m in summary["per_month"]}
        self.assertEqual(months["2026-11"]["invoiced"],
                         "115.00")
        self.assertEqual(months["2026-11"]["open_balance"],
                         "0.00")
        self.assertEqual(months["2026-12"]["open_balance"],
                         "115.00")


class TestCli(unittest.TestCase):
    def sample(self, name):
        return os.path.join(SAMPLES, name)

    def test_clean_sample_exit_0(self):
        code, out, _ = run_main(
            [self.sample("clean.csv"), "--as-of", "2026-12-19"])
        self.assertEqual(code, 0)
        self.assertIn("Health score: 100/100", out)
        self.assertIn("No findings", out)

    def test_warnings_only_exit_0_and_strict_1(self):
        code, out, _ = run_main(
            [self.sample("warnings-only.csv"),
             "--as-of", "2026-12-19"])
        self.assertEqual(code, 0)
        self.assertIn("Errors: 0  Warnings: 3", out)
        code, _, _ = run_main(
            [self.sample("warnings-only.csv"),
             "--as-of", "2026-12-19", "--strict"])
        self.assertEqual(code, 1)

    def test_sample_exit_1(self):
        code, out, _ = run_main(
            [self.sample("sample.csv"), "--as-of", "2026-12-19"])
        self.assertEqual(code, 1)
        self.assertIn("Rows: 24  Invoices: 22", out)
        self.assertIn("Errors: 13  Warnings: 13", out)
        self.assertIn("Health score: 30/100", out)

    def test_check_flag_fails_on_errors(self):
        code, _, _ = run_main(
            [self.sample("sample.csv"), "--as-of", "2026-12-19",
             "--check"])
        self.assertEqual(code, 1)
        code, _, _ = run_main(
            [self.sample("warnings-only.csv"),
             "--as-of", "2026-12-19", "--check"])
        self.assertEqual(code, 0)

    def test_fail_on_never(self):
        code, _, _ = run_main(
            [self.sample("sample.csv"), "--as-of", "2026-12-19",
             "--fail-on", "never"])
        self.assertEqual(code, 0)

    def test_fail_on_warning(self):
        code, _, _ = run_main(
            [self.sample("warnings-only.csv"),
             "--as-of", "2026-12-19", "--fail-on", "warning"])
        self.assertEqual(code, 1)

    def test_missing_file_exit_2(self):
        code, _, err = run_main(["/nonexistent/invoices.csv"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err)

    def test_bad_as_of_exit_2(self):
        with self.assertRaises(SystemExit) as ctx:
            run_main([self.sample("clean.csv"),
                      "--as-of", "not-a-date"])
        self.assertEqual(ctx.exception.code, 2)

    def test_negative_tolerance_exit_2(self):
        with self.assertRaises(SystemExit) as ctx:
            run_main([self.sample("clean.csv"),
                      "--tolerance", "-1"])
        self.assertEqual(ctx.exception.code, 2)

    def test_json_output_shape(self):
        code, out, _ = run_main(
            [self.sample("sample.csv"), "--as-of", "2026-12-19",
             "--json"])
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertEqual(payload["tool"], "xero-invoice-doctor")
        self.assertEqual(payload["summary"]["invoices"], 22)
        self.assertEqual(len(payload["findings"]), 26)
        first = payload["findings"][0]
        self.assertEqual(
            sorted(first.keys()),
            ["code", "fix", "invoice", "message", "row",
             "severity"])

    def test_csv_format_output(self):
        code, out, _ = run_main(
            [self.sample("sample.csv"), "--as-of", "2026-12-19",
             "--format", "csv"])
        self.assertEqual(code, 1)
        lines = out.strip().splitlines()
        self.assertEqual(
            lines[0], "severity,code,row,invoice,message,fix")
        self.assertEqual(len(lines), 27)

    def test_max_examples_caps_text(self):
        code, out, _ = run_main(
            [self.sample("sample.csv"), "--as-of", "2026-12-19",
             "--max-examples", "1"])
        self.assertIn("... and 1 more", out)

    def test_verbose_shows_all(self):
        code, out, _ = run_main(
            [self.sample("sample.csv"), "--as-of", "2026-12-19",
             "--verbose"])
        self.assertNotIn("... and", out)

    def test_out_writes_file(self):
        fd, path = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        try:
            code, out, _ = run_main(
                [self.sample("clean.csv"),
                 "--as-of", "2026-12-19", "--out", path])
            self.assertEqual(code, 0)
            self.assertEqual(out, "")
            with open(path, encoding="utf-8") as fh:
                self.assertIn("xero-invoice-doctor", fh.read())
        finally:
            os.unlink(path)

    def test_version_flag(self):
        with self.assertRaises(SystemExit) as ctx:
            run_main(["--version"])
        self.assertEqual(ctx.exception.code, 0)

    def test_currency_flag_via_cli(self):
        code, out, _ = run_main(
            [self.sample("sample.csv"), "--as-of", "2026-12-19",
             "--currency", "NZD"])
        self.assertEqual(code, 1)
        self.assertIn("currency_mismatch", out)


class TestSamples(unittest.TestCase):
    def run_sample(self, name):
        path = os.path.join(SAMPLES, name)
        loaded, _, col_for = doc.load_rows(path)
        opts = {"as_of": AS_OF}
        for field in doc.FIELD_HEADERS:
            opts["has_" + field + "_column"] = field in col_for
        findings = doc.audit(loaded, opts)
        return loaded, findings, doc.summarize(
            loaded, findings, opts)

    def test_clean_sample_numbers(self):
        _, findings, summary = self.run_sample("clean.csv")
        self.assertEqual(findings, [])
        self.assertEqual(summary["rows"], 6)
        self.assertEqual(summary["invoices"], 5)
        self.assertEqual(summary["health_score"], 100)
        self.assertEqual(summary["total_invoiced"], "1207.50")
        self.assertEqual(summary["total_open_balance"],
                         "488.75")
        self.assertEqual(summary["overdue_total"], "0.00")

    def test_warnings_only_sample_numbers(self):
        _, findings, summary = self.run_sample(
            "warnings-only.csv")
        self.assertEqual(summary["errors"], 0)
        self.assertEqual(summary["warnings"], 3)
        self.assertEqual(summary["health_score"], 85)
        self.assertEqual(summary["total_open_balance"],
                         "1150.00")
        self.assertEqual(summary["overdue_total"], "230.00")
        self.assertEqual(
            sorted(codes(findings)),
            ["future_dated_invoice", "missing_due_date",
             "overdue_invoice"])

    def test_messy_sample_numbers(self):
        _, findings, summary = self.run_sample("sample.csv")
        self.assertEqual(summary["rows"], 24)
        self.assertEqual(summary["invoices"], 22)
        self.assertEqual(summary["errors"], 13)
        self.assertEqual(summary["warnings"], 13)
        self.assertEqual(codes(findings).count("invoice_number_gap"), 1)
        self.assertEqual(summary["health_score"], 30)
        self.assertEqual(summary["total_invoiced"], "10005.00")
        self.assertEqual(summary["total_open_balance"],
                         "9430.00")
        self.assertEqual(summary["overdue_invoices"], 2)
        self.assertEqual(summary["overdue_total"], "4255.00")
        self.assertEqual(summary["overdue_share_percent"],
                         "45.1")
        self.assertEqual(summary["reference_missing"], 11)
        self.assertEqual(summary["reference_eligible"], 21)


if __name__ == "__main__":
    unittest.main()
