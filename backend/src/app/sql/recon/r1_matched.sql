-- Exact matches between invoices and bank payments
SELECT r.invoice_id, s.payment_id, r.amount, s.amount_paid, v.name AS vendor_name, s.payer_name
FROM invoices AS r
JOIN vendors AS v ON v.vendor_id = r.vendor_id
JOIN payments AS s ON s.invoice_ref = r.invoice_id
ORDER BY r.invoice_id, s.payment_id;
