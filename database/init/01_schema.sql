CREATE TABLE payments (
	payment_id VARCHAR(20) NOT NULL, 
	invoice_ref VARCHAR(50) NOT NULL, 
	payer_name VARCHAR(100) NOT NULL, 
	amount_paid NUMERIC(12, 2) NOT NULL, 
	paid_on DATE NOT NULL, 
	source_file VARCHAR(255), 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	CONSTRAINT pk_payments PRIMARY KEY (payment_id), 
	CONSTRAINT ck_payments_payment_amount_non_negative CHECK (amount_paid >= 0)
);

CREATE TABLE quarantine_records (
	quarantine_id INTEGER NOT NULL, 
	source_type VARCHAR(20) NOT NULL, 
	batch_id VARCHAR(64) NOT NULL, 
	raw_payload TEXT NOT NULL, 
	errors TEXT NOT NULL, 
	status VARCHAR(20) DEFAULT 'pending' NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	CONSTRAINT pk_quarantine_records PRIMARY KEY (quarantine_id), 
	CONSTRAINT ck_quarantine_records_quarantine_source_allowed CHECK (source_type IN ('invoice', 'payment')), 
	CONSTRAINT ck_quarantine_records_quarantine_status_allowed CHECK (status IN ('pending', 'reprocessed', 'discarded'))
);

CREATE TABLE users (
	user_id INTEGER NOT NULL, 
	username VARCHAR(50) NOT NULL, 
	email VARCHAR(255) NOT NULL, 
	full_name VARCHAR(120) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	role VARCHAR(20) DEFAULT 'viewer' NOT NULL, 
	is_active BOOLEAN DEFAULT '1' NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	CONSTRAINT pk_users PRIMARY KEY (user_id), 
	CONSTRAINT ck_users_user_role_allowed CHECK (role IN ('viewer', 'clerk', 'admin')), 
	CONSTRAINT uq_users_username UNIQUE (username), 
	CONSTRAINT uq_users_email UNIQUE (email)
);

CREATE TABLE vendors (
	vendor_id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	CONSTRAINT pk_vendors PRIMARY KEY (vendor_id), 
	CONSTRAINT uq_vendors_name UNIQUE (name)
);

CREATE TABLE audit_logs (
	log_id INTEGER NOT NULL, 
	user_id INTEGER, 
	action VARCHAR(50) NOT NULL, 
	entity_type VARCHAR(50) NOT NULL, 
	entity_id VARCHAR(50) NOT NULL, 
	summary TEXT NOT NULL, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	CONSTRAINT pk_audit_logs PRIMARY KEY (log_id), 
	CONSTRAINT fk_audit_logs_user_id FOREIGN KEY(user_id) REFERENCES users (user_id)
);

CREATE TABLE invoices (
	invoice_id VARCHAR(20) NOT NULL, 
	vendor_id INTEGER NOT NULL, 
	amount NUMERIC(12, 2) NOT NULL, 
	due_date DATE NOT NULL, 
	status VARCHAR(20) DEFAULT 'open' NOT NULL, 
	notes TEXT, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	CONSTRAINT pk_invoices PRIMARY KEY (invoice_id), 
	CONSTRAINT ck_invoices_invoice_amount_non_negative CHECK (amount >= 0), 
	CONSTRAINT ck_invoices_invoice_status_allowed CHECK (status IN ('open', 'matched', 'exception')), 
	CONSTRAINT fk_invoices_vendor_id FOREIGN KEY(vendor_id) REFERENCES vendors (vendor_id)
);

CREATE TABLE reconciliation_runs (
	run_id INTEGER NOT NULL, 
	triggered_by INTEGER, 
	started_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	finished_at DATETIME, 
	status VARCHAR(20) DEFAULT 'running' NOT NULL, 
	total_invoices INTEGER DEFAULT '0' NOT NULL, 
	total_payments INTEGER DEFAULT '0' NOT NULL, 
	matched_count INTEGER DEFAULT '0' NOT NULL, 
	exception_count INTEGER DEFAULT '0' NOT NULL, 
	CONSTRAINT pk_reconciliation_runs PRIMARY KEY (run_id), 
	CONSTRAINT ck_reconciliation_runs_run_status_allowed CHECK (status IN ('running', 'completed', 'failed')), 
	CONSTRAINT fk_reconciliation_runs_triggered_by FOREIGN KEY(triggered_by) REFERENCES users (user_id)
);

CREATE TABLE exceptions (
	exception_id INTEGER NOT NULL, 
	run_id INTEGER, 
	category VARCHAR(30) NOT NULL, 
	severity VARCHAR(20) DEFAULT 'medium' NOT NULL, 
	status VARCHAR(20) DEFAULT 'open' NOT NULL, 
	invoice_id VARCHAR(20), 
	payment_id VARCHAR(20), 
	detail TEXT NOT NULL, 
	resolution_note TEXT, 
	assigned_to INTEGER, 
	resolved_by INTEGER, 
	resolved_at DATETIME, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	CONSTRAINT pk_exceptions PRIMARY KEY (exception_id), 
	CONSTRAINT ck_exceptions_exception_category_allowed CHECK (category IN ('missing_payment', 'unknown_reference', 'reference_format', 'value_mismatch', 'duplicate', 'name_mismatch')), 
	CONSTRAINT ck_exceptions_exception_severity_allowed CHECK (severity IN ('low', 'medium', 'high')), 
	CONSTRAINT ck_exceptions_exception_status_allowed CHECK (status IN ('open', 'under_review', 'resolved', 'dismissed')), 
	CONSTRAINT fk_exceptions_run_id FOREIGN KEY(run_id) REFERENCES reconciliation_runs (run_id), 
	CONSTRAINT fk_exceptions_invoice_id FOREIGN KEY(invoice_id) REFERENCES invoices (invoice_id), 
	CONSTRAINT fk_exceptions_payment_id FOREIGN KEY(payment_id) REFERENCES payments (payment_id), 
	CONSTRAINT fk_exceptions_assigned_to FOREIGN KEY(assigned_to) REFERENCES users (user_id), 
	CONSTRAINT fk_exceptions_resolved_by FOREIGN KEY(resolved_by) REFERENCES users (user_id)
);

CREATE TABLE reconciliation_matches (
	match_id INTEGER NOT NULL, 
	run_id INTEGER, 
	invoice_id VARCHAR(20) NOT NULL, 
	payment_id VARCHAR(20) NOT NULL, 
	match_type VARCHAR(20) NOT NULL, 
	matched_amount NUMERIC(12, 2) NOT NULL, 
	confidence NUMERIC(5, 4) DEFAULT '1.0' NOT NULL, 
	created_by INTEGER, 
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	CONSTRAINT pk_reconciliation_matches PRIMARY KEY (match_id), 
	CONSTRAINT ck_reconciliation_matches_match_type_allowed CHECK (match_type IN ('exact', 'normalised', 'manual', 'partial')), 
	CONSTRAINT fk_reconciliation_matches_run_id FOREIGN KEY(run_id) REFERENCES reconciliation_runs (run_id), 
	CONSTRAINT fk_reconciliation_matches_invoice_id FOREIGN KEY(invoice_id) REFERENCES invoices (invoice_id), 
	CONSTRAINT fk_reconciliation_matches_payment_id FOREIGN KEY(payment_id) REFERENCES payments (payment_id), 
	CONSTRAINT fk_reconciliation_matches_created_by FOREIGN KEY(created_by) REFERENCES users (user_id)
);

CREATE INDEX ix_payments_invoice_ref ON payments (invoice_ref);

CREATE INDEX ix_audit_logs_entity ON audit_logs (entity_type, entity_id);

CREATE INDEX ix_invoices_status_due_date ON invoices (status, due_date);

CREATE INDEX ix_exceptions_status_category ON exceptions (status, category);

CREATE INDEX ix_reconciliation_matches_payment_id ON reconciliation_matches (payment_id);

CREATE INDEX ix_reconciliation_matches_invoice_id ON reconciliation_matches (invoice_id);
