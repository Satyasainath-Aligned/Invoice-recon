-- Invoices with no exact payment reference match
SELECT r.invoice_id, r.amount, r.due_date, v.name AS vendor_name
FROM invoices AS r
JOIN vendors AS v ON v.vendor_id = r.vendor_id
LEFT JOIN payments AS s ON s.invoice_ref = r.invoice_id
WHERE s.payment_id IS NULL
ORDER BY r.invoice_id;
