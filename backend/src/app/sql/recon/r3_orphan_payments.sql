-- Orphan bank payments whose invoice_ref matches no invoice_id exactly
SELECT s.payment_id, s.invoice_ref, s.amount_paid, s.payer_name
FROM payments AS s
WHERE NOT EXISTS (
    SELECT 1 FROM invoices AS r WHERE r.invoice_id = s.invoice_ref
)
ORDER BY s.payment_id;
