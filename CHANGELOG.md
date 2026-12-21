# Changelog

## Unreleased

* Warn once per invoice prefix about gaps between numeric
  suffixes (`invoice_number_gap`). Require at least three
  distinct numbers and show up to five missing examples.
  The bundled sample now has 13 errors and 13 warnings,
  with health still 30/100 as of 2026-12-19. The clean and
  warnings-only reports are unchanged.

## 1.0.0 - 2026-12-19

Initial release.

* Offline audit of one Xero invoices CSV export, one row
  per invoice or one row per line item grouped by invoice
  number. Header matching is case-insensitive and
  punctuation-proof, splits CamelCase API headers such as
  InvoiceNumber and AmountDue, and accepts spellings such
  as Contact, Balance Due and Qty. A file missing an
  invoice number column or a total column is rejected with
  exit 2. A trailing totals row is skipped, and ACCPAY
  bill rows are excluded and counted.
* Money is Decimal throughout. Currency symbols, thousands
  separators and parentheses negatives are accepted; comma
  decimals are rejected as ambiguous. Dates accept ISO,
  the Xero API /Date(milliseconds+offset)/ form, and
  day-first slash dates with a month-first fallback.
* Statuses follow the Xero lifecycle: DRAFT, SUBMITTED,
  AUTHORISED (AUTHORIZED and the awaiting approval and
  awaiting payment labels included), PAID, VOIDED and
  DELETED. Partially Paid maps to AUTHORISED and Overdue
  is an AUTHORISED invoice past its due date.
* Errors: duplicate invoice number, duplicate number
  conflicting on contact, date, total, AmountDue or
  status, PAID with an AmountDue, AUTHORISED or SUBMITTED
  with zero AmountDue, AmountPaid plus AmountDue not
  matching Total, voided or deleted invoice with an
  AmountDue, line items plus tax not summing to the total,
  LineAmount not equal to quantity times UnitAmount less
  discount, SubTotal plus TotalTax not matching Total, tax
  larger than the total, due date before invoice date,
  AUTHORISED invoice with no due date, missing contact,
  invoice number or total, negative total, AmountDue or
  AmountPaid, AmountDue or AmountPaid past the total,
  currency differing from `--currency`, invalid amounts
  and dates, rows with more cells than the header.
* Warnings: overdue AUTHORISED invoice with aging bucket
  (1-30, 31-60, 61-90, 90+), stale DRAFT or SUBMITTED
  invoice past `--stale-days` (default 30), payment
  recorded before authorisation, one contact past the
  concentration threshold of the open balance, more than
  the reference threshold of invoices missing a reference,
  future-dated invoice, zero total, payment against a
  voided or deleted invoice, FullyPaidOnDate disagreeing
  with the status, duplicate line item, incomplete or
  unnamed lines, missing account code on posted lines,
  negative or zero quantity, negative UnitAmount, discount
  out of range, missing or unknown status, unknown invoice
  type, missing AmountDue, invoice date or currency,
  invalid currency code, currency mixing against the file
  currency.
* Report: rows and invoices, counts by status, health
  score (100 minus (100 times errors plus 20 times
  warnings) divided by invoices, floored at 0), as-of
  date, primary currency, total invoiced for AUTHORISED
  and PAID invoices, draft and submitted pipeline totals,
  total open balance, overdue count, amount and share of
  open, aging buckets, top five contacts by open balance
  with share, missing reference share, per month invoiced
  and open breakdown, top five fix codes, findings grouped
  by code with row, invoice number, message and fix hint.
* Flags: `--format text|json|csv`, `--json`, `--check`,
  `--strict`, `--fail-on error|warning|never`, `--as-of`,
  `--tolerance`, `--stale-days`,
  `--concentration-threshold`, `--reference-threshold`,
  `--currency`, `--verbose`, `--max-examples`, `--out`.
  Exit codes 0 clean at the fail level, 1 findings at or
  above it, 2 file or usage error.
* Samples, measured as of 2026-12-19:
  `samples/clean.csv` (6 rows, 5 invoices, health 100,
  exit 0), `samples/warnings-only.csv` (4 rows,
  4 invoices, 0 errors, 3 warnings, health 85, exit 0 by
  default and 1 with `--strict`), `samples/sample.csv`
  (24 rows, 22 invoices, 13 errors, 12 warnings, health
  30, exit 1).
* Judgment calls: only AUTHORISED AmountDue is receivable
  and only AUTHORISED and PAID totals are invoiced, with
  draft and submitted reported as pipeline; a voided
  invoice keeping its Total is normal in Xero and is not
  flagged; line rows group while invoice-level fields
  agree or are blank, and a conflicting row starts a
  duplicate instance; summary totals cover the primary
  currency; line tax prefers invoice-level TotalTax and
  otherwise sums per-line TaxAmount; slash dates read day
  first; overdue and stale are warnings; concentration
  needs at least three contacts owing and the reference
  share needs at least four invoices; absent optional
  columns switch their checks off.
* Zero dependencies, Python 3.9 or newer. 152 tests.
