# xero-invoice-doctor
**Live tool:** https://aamirtechs.github.io/xero-invoice-doctor/ (runs in your browser, no install)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/aamirtechs/xero-invoice-doctor/blob/main/LICENSE) [![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](https://github.com/aamirtechs/xero-invoice-doctor/issues)

A zero-dependency Python CLI that audits a Xero invoices CSV
export offline. It answers the question every bookkeeper asks
at month end: does the accounts receivable number match the
invoices behind it? Xero has its own lifecycle, and each stage
can rot in its own way: a DRAFT nobody authorised, a SUBMITTED
invoice waiting on an approval that never comes, an AUTHORISED
invoice with nothing due that was never marked PAID, a PAID
invoice still carrying an AmountDue, AmountPaid plus AmountDue
that no longer adds back to Total, and a VOIDED invoice still
carrying a balance. Xero reports chart the data as recorded.
This tool audits the export itself for the contradictions,
before they reach a close, a lender or a tax return.

It runs on your own machine, in CI, or inside an agency
script, with no account, no API key and no network. Invoice
data never leaves the file.

## Install

Requires Python 3.9 or newer. No dependencies beyond the
standard library.

```bash
pip install xero-invoice-doctor
```

Or run it straight from the source checkout:

```bash
python3 xero_invoice_doctor.py samples/sample.csv --as-of 2026-12-19
```

## Input

One row per invoice, or one row per line item grouped by
invoice number. Both shapes are detected from the columns
present. Required columns: an invoice number column
(`InvoiceNumber` and friends) and a total column (`Total`, or
a line amount). Optional columns the checks use when present:
`ContactName`, `InvoiceDate`, `DueDate`, `Status`,
`AmountDue`, `AmountPaid`, `CurrencyCode`, `Reference`,
`Type`, `SubTotal`, `TotalTax`, `FullyPaidOnDate`,
`Description`, `ItemCode`, `Quantity`, `UnitAmount`,
`LineAmount`, `TaxAmount`, `AccountCode`, `TrackingName1`
(or `TrackingOption1`) and `DiscountRate`.

Header matching is case-insensitive and punctuation-proof,
and CamelCase API headers are split, so `InvoiceNumber`,
`invoice_number` and `INVOICE NUMBER` are the same column.
The common spellings are accepted: `Contact`, `Balance Due`,
`Qty`, `Unit Price` and similar.

Amounts may carry a currency symbol, thousands separators
and parentheses for negatives (`$1,234.56`, `(150.00)`). A
comma decimal such as `1234,56` is rejected as ambiguous
rather than guessed. Money math uses `Decimal`, never floats.

Dates accept ISO dates, the Xero API form
`/Date(1796083200000+1300)/`, and the common export
spellings. Slash dates are read day first, matching how Xero
writes them in NZ, AU and UK organisations, with a
month-first fallback for values that cannot be day first.
Export ISO dates to remove the ambiguity entirely.

Statuses are the Xero lifecycle: `DRAFT`, `SUBMITTED`
(awaiting approval), `AUTHORISED` (awaiting payment; the US
spelling `AUTHORIZED` and the UI labels are accepted too),
`PAID`, `VOIDED` and `DELETED`. A part-paid invoice stays
AUTHORISED in Xero, so `Partially Paid` maps there, and
`Overdue` is treated as an AUTHORISED invoice past its due
date, because in Xero overdue is a filter, not a status.

With line-item columns, rows sharing an invoice number are
one invoice while their invoice-level fields agree or are
blank on some rows, which covers exports that fill the total
only on the first line. A row whose contact, dates, total,
AmountDue, AmountPaid, status or currency conflicts with the
earlier rows starts a second invoice with the same number,
and that is flagged as a duplicate, because Xero invoice
numbers are unique per organisation. Without line-item
columns, every row is its own invoice and a repeated number
is a duplicate. A trailing totals row is skipped. Rows typed
`ACCPAY` are bills owed to suppliers, not receivables, and
are excluded and counted in the summary.

## Usage

```bash
# Audit an invoices export (exit 1 if any error is found)
python3 xero_invoice_doctor.py invoices.csv

# Pin the date overdue and stale checks are measured against
python3 xero_invoice_doctor.py invoices.csv --as-of 2026-12-19

# CI gate: fail on warnings too
python3 xero_invoice_doctor.py invoices.csv --strict

# Flag drafts older than 14 days, expect NZD only
python3 xero_invoice_doctor.py invoices.csv --stale-days 14 --currency NZD

# Machine-readable findings for a fixing spreadsheet
python3 xero_invoice_doctor.py invoices.csv --format csv --out findings.csv
python3 xero_invoice_doctor.py invoices.csv --json
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `csv_file` | required | Xero invoices CSV path |
| `--format text\|json\|csv` | `text` | Report format; csv is one finding per row |
| `--json` | off | Shortcut for `--format json` |
| `--check` | off | CI gate: exit 1 when any error is found |
| `--strict` | off | Exit 1 on warnings as well as errors |
| `--fail-on error\|warning\|never` | `error` | Fail level; `--strict` and `--check` override it |
| `--as-of YYYY-MM-DD` | today | Date overdue, stale and future checks are measured against |
| `--tolerance AMOUNT` | `0.01` | Allowed rounding gap for money checks; exactly at the tolerance passes |
| `--stale-days DAYS` | `30` | Flag DRAFT and SUBMITTED invoices older than this many days |
| `--concentration-threshold PERCENT` | `50` | Flag one contact owing more than this percent of the open balance |
| `--reference-threshold PERCENT` | `50` | Flag the file when more than this percent of invoices have no reference |
| `--currency CODE` | none | Expected currency; invoices in another currency are errors |
| `--verbose` | off | Show every finding, not just examples |
| `--max-examples N` | `3` | Example findings per check code in text mode |
| `--out FILE` | stdout | Write the report to a file |

Exit codes: 0 clean at the fail level, 1 findings at or
above the fail level, 2 file or usage error (missing file,
a missing invoice number or total column, or a bad flag
value, so the file is not a Xero invoices export).

## Example

Real output from the bundled messy sample
(`samples/sample.csv`, 24 rows grouping into 22 invoices,
measured as of 2026-12-19; first 40 lines):

```text
xero-invoice-doctor 1.0.0
Rows: 24  Invoices: 22
Health score: 30/100
Errors: 13  Warnings: 12
As of: 2026-12-19
By status: authorised 18, paid 1, voided 1, draft 1, submitted 1

Primary currency: NZD
Total invoiced (authorised and paid): 10005.00  Open balance: 9430.00  Overdue: 2 invoice(s), 4255.00 (45.1 percent of open)
Pipeline not yet receivable: draft 632.50, submitted 460.00
Aging of open balance (NZD):
  current      12 invoice(s)  5175.00
  1-30         0 invoice(s)  0.00
  31-60        1 invoice(s)  230.00
  61-90        1 invoice(s)  4025.00
  90+          0 invoice(s)  0.00
  no due date  0 invoice(s)  0.00
Top contacts by open balance:
  Acme Ltd  5290.00  (56.1 percent)
  Theta Ltd  805.00  (8.5 percent)
  Beta Ltd  690.00  (7.3 percent)
  Nu Ltd  287.50  (3.0 percent)
  Omicron Ltd  287.50  (3.0 percent)
Missing reference: 11 of 21 invoices (52.4 percent)

Per month (NZD):
  2026-09 invoices 1 invoiced 4025.00 open 4025.00
  2026-11 invoices 1 invoiced 517.50 open 0.00
  2026-12 invoices 16 invoiced 5462.50 open 5405.00

By tracking option (NZD):
  Sales invoices 18 invoiced 10005.00 open 9430.00 overdue 4255.00

Top fixes:
  overdue_invoice x2
  line_total_mismatch x2
  authorised_zero_amount_due x2
  contact_concentration x1
  paid_with_amount_due x1

Findings:
[ERROR] authorised_zero_amount_due x2
  row 7 invoice INV-3004: Status is AUTHORISED but AmountDue is zero
```

Every finding then prints with its row, the invoice number,
what is wrong, and a fix hint. The sample exits 1.

The other bundled samples, also as of 2026-12-19:

* `samples/clean.csv`: 6 rows, 5 invoices, 0 errors,
  0 warnings, health 100/100, exit 0. Total invoiced
  1207.50, open balance 488.75, nothing overdue, and a
  draft plus submitted pipeline of 862.50 that is not yet
  receivable.
* `samples/warnings-only.csv`: 4 rows, 4 invoices,
  0 errors, 3 warnings (an invoice 15 days overdue, a
  future-dated invoice and a submitted invoice with no due
  date), health 85/100, exit 0 by default and exit 1 with
  `--strict`. Open balance 1150.00, of which 230.00
  (20.0 percent) is overdue.

## What it checks

Errors:

* `duplicate_invoice_number`: the same invoice number on
  two invoice instances, the classic merged-export or
  re-import double count.
* `duplicate_invoice_conflict`: a duplicate number that
  disagrees with the first copy on contact, invoice date,
  total, AmountDue or status, so the copies are not the
  same invoice.
* `paid_with_amount_due`: status PAID but AmountDue is
  still above zero.
* `authorised_zero_amount_due`: status AUTHORISED but
  AmountDue is zero, so a settled invoice still counts as
  awaiting payment.
* `submitted_zero_amount_due`: status SUBMITTED with
  nothing due, a settled invoice or a zero placeholder
  clogging the approval queue.
* `paid_due_mismatch`: AmountPaid plus AmountDue does not
  add back to Total.
* `voided_with_amount_due`, `deleted_with_amount_due`: a
  voided or deleted invoice still carrying an AmountDue.
* `line_total_mismatch`: line items plus tax do not sum to
  the invoice total beyond `--tolerance`. Xero LineAmount
  is tax-exclusive, so lines plus TotalTax (or the summed
  per-line TaxAmount) must equal Total.
* `line_amount_mismatch`: a LineAmount does not equal
  quantity times UnitAmount, less DiscountRate when that
  column exists.
* `subtotal_tax_mismatch`: SubTotal plus TotalTax does not
  equal Total, when both columns exist.
* `tax_exceeds_total`: the tax figure is larger than the
  whole invoice total.
* `due_before_invoice_date`: the due date is before the
  invoice date.
* `missing_due_date` on an AUTHORISED invoice: it can
  never show as overdue. On a SUBMITTED invoice the same
  code is a warning.
* `missing_contact`, `missing_invoice_number`,
  `missing_total`: fields an invoice cannot be booked,
  chased or deduplicated without. A missing number on a
  DRAFT is a warning, because some organisations only
  assign the number on authorisation.
* `negative_total`: a negative invoice total, which is a
  credit note wearing an invoice number.
* `negative_amount_due`, `negative_amount_paid`: an
  overpayment, unapplied credit or reversal recorded on
  the invoice itself.
* `amount_due_exceeds_total`, `amount_paid_exceeds_total`:
  more is owed, or was paid, than was invoiced.
* `currency_mismatch`: an invoice currency differs from
  `--currency` when given.
* `invalid_total`, `invalid_amount_due`,
  `invalid_amount_paid`, `invalid_subtotal`,
  `invalid_total_tax`, `invalid_line_amount`,
  `invalid_quantity`, `invalid_unit_amount`,
  `invalid_tax_amount`, `invalid_discount_rate`: amounts
  that are not plain numbers.
* `invalid_invoice_date`, `invalid_due_date`,
  `invalid_paid_date`: dates this tool cannot read.
* `bad_row`: more cells than the header, the sign of an
  unquoted comma shifting the columns.

Warnings:

* `overdue_invoice`: AUTHORISED AmountDue past its due
  date as of `--as-of`, with the aging bucket (1-30,
  31-60, 61-90, 90+) in the message. Draft and submitted
  invoices are never overdue; they are not receivables yet.
* `stale_draft`, `stale_submitted`: a draft or submitted
  invoice older than `--stale-days` (default 30; exactly
  at the threshold passes). A stale draft is revenue
  nobody billed.
* `payment_before_authorised`: AmountPaid above zero on a
  DRAFT or SUBMITTED invoice. Xero only takes payments on
  AUTHORISED invoices.
* `contact_concentration`: one contact owes more than
  `--concentration-threshold` percent of the open balance.
  Only checked when at least three contacts owe money, so
  a one-contact export is never flagged.
* `missing_reference_share`: more than
  `--reference-threshold` percent of invoices have no
  reference, the thing contacts quote when paying. Only
  checked with at least four invoices. The summary always
  prints the missing share when a reference column exists.
* `future_dated_invoice`: invoice date after `--as-of`.
* `zero_total`: an invoice total of zero that was never
  voided.
* `voided_with_amount_paid`, `deleted_with_amount_paid`: a
  payment sitting against a dead invoice.
* `paid_without_paid_date`, `paid_date_but_not_paid`: the
  FullyPaidOnDate and the status disagree, when that
  column exists.
* `duplicate_line_item`: an identical line repeated inside
  one invoice, which can be legitimate or a double billing.
* `incomplete_line`, `missing_description`,
  `missing_account_code`, `negative_quantity`,
  `zero_quantity`, `negative_unit_amount`,
  `discount_out_of_range`: line rows that cannot be priced
  or posted cleanly. A missing account code is only
  flagged on AUTHORISED and PAID invoices, where Xero
  posts the line.
* `missing_status`, `unknown_status`,
  `unknown_invoice_type`: values this tool does not know,
  which may be custom values.
* `missing_amount_due`, `missing_invoice_date`,
  `missing_currency`, `invalid_currency`: blank or
  malformed fields that hide money or drop the invoice
  from summaries.
* `currency_mixing`: an invoice in a currency other than
  the file currency. Its amounts are excluded from the
  summary totals rather than added across currencies.

The summary also prints rows and invoices, counts by
status, total invoiced (AUTHORISED and PAID only, because
draft and submitted invoices are not booked sales yet), the
draft and submitted pipeline totals, total open balance
(AUTHORISED AmountDue only), the overdue count, amount and
share of open, the aging buckets (current, 1-30, 31-60,
61-90, 90+, no due date), the top five contacts by open
balance with their share, the missing reference share, and
a per month breakdown of invoiced and open amounts.

When a tracking column is present, the CLI also groups
booked invoices by `TrackingOption1` (or `TrackingName1`
if the option column is absent). Each invoice counts once,
using the first nonblank value across its lines. Blank
options appear as `(untracked)` in text and `null` in
`summary.by_tracking` in JSON. The breakdown uses the same
primary currency, open balance and overdue rules as the totals.

## Health score

```text
health = max(0, 100 - (100 * errors + 20 * warnings) // invoices)
```

One error per invoice scores 0. A clean file scores 100.
The score is a triage number for comparing exports over
time, not a grade.

## Judgment calls

* Only AUTHORISED invoices are receivable. Open balance,
  overdue and aging count AUTHORISED AmountDue only; DRAFT
  and SUBMITTED totals are reported as pipeline, and total
  invoiced counts AUTHORISED and PAID. This matches how
  Xero books revenue on authorisation.
* A voided invoice keeping its Total is normal in Xero and
  is not flagged. A surviving AmountDue or AmountPaid on a
  voided or deleted invoice is.
* Line-item grouping trusts invoice-level fields: rows with
  the same number group together while contact, dates,
  status, total, AmountDue, AmountPaid, currency, type and
  reference agree or are blank on some rows. A conflicting
  row starts a second instance and is flagged as a
  duplicate. Two truly identical copies of a one-line
  invoice group together and surface as a
  `duplicate_line_item` warning, because the file cannot
  tell them apart from two identical lines.
* Summary totals cover the primary currency (the most
  common, or `--currency`). Duplicates are included,
  because the file claims them and the findings say so.
* Tax for the line sum check prefers the invoice-level
  TotalTax when the export carries it, and otherwise sums
  the per-line TaxAmount values, because Xero writes tax
  per line.
* Slash dates read day first, matching Xero in NZ, AU and
  UK organisations, with a month-first fallback. This is
  the opposite of the QuickBooks sibling tool, on purpose.
* Overdue and stale are warnings, not errors: late payment
  and a slow approval are business facts, not data
  defects. They become exit failures only under `--strict`
  or `--fail-on warning`.
* Optional columns that are absent entirely switch their
  checks off instead of flagging every invoice: no status
  column means no status checks, and likewise for contact,
  due date, currency, reference and the line-item columns.
* `--as-of` defaults to today, so the same file can gain
  overdue and stale warnings as time passes. Pin `--as-of`
  in CI and in saved reports so results stay reproducible.

## Development

```bash
python3 -m unittest discover -s tests
```

152 tests, zero dependencies. Samples live in `samples/`
and are covered by the test suite, so the numbers in this
README cannot drift silently.

## License

MIT. Copyright (c) 2026 Amir Hussain.
