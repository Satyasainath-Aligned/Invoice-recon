-- Duplicate payment references (self join), optionally linked to an existing invoice_id
SELECT a.invoice_ref,
       r.invoice_id AS matched_invoice_id,
       a.payment_id AS first_id,
       b.payment_id AS second_id
FROM payments AS a
JOIN payments AS b
  ON a.invoice_ref = b.invoice_ref
 AND a.payment_id < b.payment_id
LEFT JOIN invoices AS r ON r.invoice_id = a.invoice_ref
ORDER BY a.invoice_ref, a.payment_id, b.payment_id;
