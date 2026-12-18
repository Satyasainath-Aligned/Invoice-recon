-- Exact reference matches whose paid amount differs beyond tolerance
SELECT r.invoice_id,
       s.payment_id,
       r.amount,
       s.amount_paid,
       ROUND(CAST(s.amount_paid - r.amount AS NUMERIC), 2) AS difference
FROM invoices AS r
JOIN payments AS s ON s.invoice_ref = r.invoice_id
WHERE ABS(s.amount_paid - r.amount) > :tolerance
ORDER BY r.invoice_id, s.payment_id;
