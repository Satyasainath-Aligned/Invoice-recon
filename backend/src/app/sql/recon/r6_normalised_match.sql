-- Messy references that match once spaces, dashes, underscores, and case are normalised
SELECT s.payment_id,
       s.invoice_ref,
       r.invoice_id,
       r.amount,
       s.amount_paid,
       v.name AS vendor_name,
       s.payer_name
FROM payments AS s
JOIN invoices AS r
  ON REPLACE(REPLACE(REPLACE(UPPER(TRIM(s.invoice_ref)), ' ', ''), '-', ''), '_', '')
   = REPLACE(REPLACE(REPLACE(UPPER(TRIM(r.invoice_id)), ' ', ''), '-', ''), '_', '')
JOIN vendors AS v ON v.vendor_id = r.vendor_id
WHERE s.invoice_ref <> r.invoice_id
ORDER BY s.payment_id;
