"""Initial Keel AP schema rendered from the SQLAlchemy models.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-07
"""
from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

DDL = [
    '\nCREATE TABLE audit_logs (\n\tid UUID NOT NULL, \n\tactor_type VARCHAR(24) NOT NULL, \n\tactor_id VARCHAR(128) NOT NULL, \n\taction VARCHAR(64) NOT NULL, \n\tentity_type VARCHAR(40) NOT NULL, \n\tentity_id VARCHAR(64) NOT NULL, \n\tbefore_state JSONB, \n\tafter_state JSONB, \n\treason TEXT, \n\ttrace_id VARCHAR(64), \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id)\n)\n\n',
    'CREATE INDEX ix_audit_logs_action ON audit_logs (action)',
    'CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at)',
    'CREATE INDEX ix_audit_logs_entity_type ON audit_logs (entity_type)',
    'CREATE INDEX ix_audit_logs_entity_id ON audit_logs (entity_id)',
    '\nCREATE TABLE policy_documents (\n\tid UUID NOT NULL, \n\tcode VARCHAR(40) NOT NULL, \n\ttitle VARCHAR(255) NOT NULL, \n\tcategory VARCHAR(50) NOT NULL, \n\tcontent TEXT NOT NULL, \n\tis_active BOOLEAN NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id)\n)\n\n',
    'CREATE UNIQUE INDEX ix_policy_documents_code ON policy_documents (code)',
    '\nCREATE TABLE ap_settings (\n\tid INTEGER NOT NULL, \n\tllm_provider VARCHAR(40) NOT NULL, \n\tllm_model VARCHAR(128) NOT NULL, \n\tllm_base_url VARCHAR(255) NOT NULL, \n\tembedding_provider VARCHAR(40) NOT NULL, \n\tembedding_model VARCHAR(128) NOT NULL, \n\tauto_approve_limit NUMERIC(14, 2) NOT NULL, \n\tmanager_approve_limit NUMERIC(14, 2) NOT NULL, \n\tprice_variance_pct_tolerance NUMERIC(6, 2) NOT NULL, \n\tamount_variance_abs_tolerance NUMERIC(14, 2) NOT NULL, \n\tnear_dup_days_window INTEGER NOT NULL, \n\tmin_ocr_confidence NUMERIC(5, 2) NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id)\n)\n\n',
    '\nCREATE TABLE users (\n\tid UUID NOT NULL, \n\temail VARCHAR(255) NOT NULL, \n\tfull_name VARCHAR(255) NOT NULL, \n\trole VARCHAR(50) NOT NULL, \n\tapproval_limit_usd NUMERIC(14, 2) NOT NULL, \n\thashed_password VARCHAR(255) NOT NULL, \n\tis_active BOOLEAN NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id)\n)\n\n',
    'CREATE UNIQUE INDEX ix_users_email ON users (email)',
    '\nCREATE TABLE vendors (\n\tid UUID NOT NULL, \n\tvendor_code VARCHAR(40) NOT NULL, \n\tname VARCHAR(255) NOT NULL, \n\tlegal_name VARCHAR(255), \n\taliases JSONB NOT NULL, \n\ttax_id VARCHAR(64), \n\temail_domain VARCHAR(255), \n\tcontact_email VARCHAR(255), \n\taddress TEXT, \n\tbank_name VARCHAR(255), \n\tbank_account_last4 VARCHAR(8), \n\tbank_routing_hash VARCHAR(128), \n\tpayment_terms_days INTEGER NOT NULL, \n\tdefault_currency VARCHAR(8) NOT NULL, \n\tdefault_gl_code VARCHAR(32), \n\tstatus VARCHAR(32) NOT NULL, \n\trisk_tier VARCHAR(24) NOT NULL, \n\tw9_verified BOOLEAN NOT NULL, \n\tnotes TEXT, \n\tprofile_embedding VECTOR(768), \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id)\n)\n\n',
    'CREATE UNIQUE INDEX ix_vendors_vendor_code ON vendors (vendor_code)',
    'CREATE INDEX ix_vendors_name ON vendors (name)',
    'CREATE INDEX ix_vendors_tax_id ON vendors (tax_id)',
    '\nCREATE TABLE payment_batches (\n\tid UUID NOT NULL, \n\tbatch_number VARCHAR(64) NOT NULL, \n\tstatus VARCHAR(32) NOT NULL, \n\tcurrency VARCHAR(8) NOT NULL, \n\ttotal_amount NUMERIC(14, 2) NOT NULL, \n\tinvoice_count INTEGER NOT NULL, \n\tpayment_method VARCHAR(32) NOT NULL, \n\tscheduled_date DATE NOT NULL, \n\texternal_payment_ref VARCHAR(128), \n\tnotes TEXT, \n\tcreated_by_id UUID, \n\tcreated_by_label VARCHAR(128) NOT NULL, \n\tconfirmed_by_id UUID, \n\tconfirmed_by_label VARCHAR(128), \n\tconfirmed_at TIMESTAMP WITH TIME ZONE, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(created_by_id) REFERENCES users (id), \n\tFOREIGN KEY(confirmed_by_id) REFERENCES users (id)\n)\n\n',
    'CREATE UNIQUE INDEX ix_payment_batches_batch_number ON payment_batches (batch_number)',
    'CREATE INDEX ix_payment_batches_status ON payment_batches (status)',
    '\nCREATE TABLE policy_chunks (\n\tid UUID NOT NULL, \n\tdocument_id UUID NOT NULL, \n\tchunk_index INTEGER NOT NULL, \n\tchunk_text TEXT NOT NULL, \n\tembedding VECTOR(768), \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(document_id) REFERENCES policy_documents (id) ON DELETE CASCADE\n)\n\n',
    'CREATE INDEX ix_policy_chunks_document_id ON policy_chunks (document_id)',
    '\nCREATE TABLE purchase_orders (\n\tid UUID NOT NULL, \n\tpo_number VARCHAR(64) NOT NULL, \n\tvendor_id UUID NOT NULL, \n\tstatus VARCHAR(32) NOT NULL, \n\tcurrency VARCHAR(8) NOT NULL, \n\tsubtotal NUMERIC(14, 2) NOT NULL, \n\ttax_amount NUMERIC(14, 2) NOT NULL, \n\ttotal_amount NUMERIC(14, 2) NOT NULL, \n\tcost_center VARCHAR(64), \n\tdepartment VARCHAR(64), \n\trequester_name VARCHAR(128), \n\tordered_at DATE NOT NULL, \n\texpected_delivery_at DATE, \n\tnotes TEXT, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(vendor_id) REFERENCES vendors (id)\n)\n\n',
    'CREATE UNIQUE INDEX ix_purchase_orders_po_number ON purchase_orders (po_number)',
    'CREATE INDEX ix_purchase_orders_vendor_id ON purchase_orders (vendor_id)',
    '\nCREATE TABLE invoices (\n\tid UUID NOT NULL, \n\tfile_name VARCHAR(255) NOT NULL, \n\tfile_path VARCHAR(512) NOT NULL, \n\tfile_sha256 VARCHAR(64) NOT NULL, \n\tmime_type VARCHAR(128) NOT NULL, \n\tstatus VARCHAR(40) NOT NULL, \n\tvendor_id UUID, \n\tmatched_po_id UUID, \n\textracted_vendor_name VARCHAR(255), \n\textracted_po_number VARCHAR(64), \n\tinvoice_number VARCHAR(128), \n\tnormalized_invoice_number VARCHAR(128), \n\tinvoice_date DATE, \n\tdue_date DATE, \n\tcurrency VARCHAR(8) NOT NULL, \n\tsubtotal NUMERIC(14, 2), \n\ttax_amount NUMERIC(14, 2), \n\tshipping_amount NUMERIC(14, 2), \n\tdiscount_amount NUMERIC(14, 2), \n\ttotal_amount NUMERIC(14, 2), \n\tocr_text TEXT, \n\tocr_engine VARCHAR(64), \n\tocr_confidence FLOAT, \n\textraction_confidence FLOAT, \n\textracted_payload JSONB NOT NULL, \n\tvendor_verification JSONB NOT NULL, \n\tvalidation_results JSONB NOT NULL, \n\tmatch_results JSONB NOT NULL, \n\tduplicate_check JSONB NOT NULL, \n\tai_investigation_memo JSONB NOT NULL, \n\trisk_score INTEGER NOT NULL, \n\texception_codes JSONB NOT NULL, \n\tassigned_approver_role VARCHAR(50), \n\trequires_human_review BOOLEAN NOT NULL, \n\tcontent_embedding VECTOR(768), \n\tuploaded_by_id UUID, \n\tapproved_at TIMESTAMP WITH TIME ZONE, \n\tpaid_at TIMESTAMP WITH TIME ZONE, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(vendor_id) REFERENCES vendors (id), \n\tFOREIGN KEY(matched_po_id) REFERENCES purchase_orders (id), \n\tFOREIGN KEY(uploaded_by_id) REFERENCES users (id)\n)\n\n',
    'CREATE INDEX ix_invoices_normalized_invoice_number ON invoices (normalized_invoice_number)',
    'CREATE INDEX ix_invoices_status ON invoices (status)',
    'CREATE INDEX ix_invoices_invoice_number ON invoices (invoice_number)',
    'CREATE INDEX ix_invoices_file_sha256 ON invoices (file_sha256)',
    'CREATE INDEX ix_invoices_vendor_id ON invoices (vendor_id)',
    'CREATE INDEX ix_invoices_matched_po_id ON invoices (matched_po_id)',
    '\nCREATE TABLE po_line_items (\n\tid UUID NOT NULL, \n\tpo_id UUID NOT NULL, \n\tline_number INTEGER NOT NULL, \n\tsku VARCHAR(64), \n\tdescription TEXT NOT NULL, \n\tquantity_ordered NUMERIC(14, 4) NOT NULL, \n\tunit_price NUMERIC(14, 4) NOT NULL, \n\tline_total NUMERIC(14, 2) NOT NULL, \n\tgl_code VARCHAR(32), \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(po_id) REFERENCES purchase_orders (id) ON DELETE CASCADE\n)\n\n',
    'CREATE INDEX ix_po_line_items_po_id ON po_line_items (po_id)',
    '\nCREATE TABLE agent_traces (\n\tid UUID NOT NULL, \n\tinvoice_id UUID NOT NULL, \n\trun_id VARCHAR(64) NOT NULL, \n\tstep_order INTEGER NOT NULL, \n\tnode_name VARCHAR(64) NOT NULL, \n\tstatus VARCHAR(32) NOT NULL, \n\tsummary TEXT NOT NULL, \n\ttool_calls JSONB NOT NULL, \n\trag_citations JSONB NOT NULL, \n\toutput_snapshot JSONB NOT NULL, \n\tduration_ms INTEGER NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(invoice_id) REFERENCES invoices (id) ON DELETE CASCADE\n)\n\n',
    'CREATE INDEX ix_agent_traces_invoice_id ON agent_traces (invoice_id)',
    'CREATE INDEX ix_agent_traces_run_id ON agent_traces (run_id)',
    '\nCREATE TABLE invoice_line_items (\n\tid UUID NOT NULL, \n\tinvoice_id UUID NOT NULL, \n\tline_number INTEGER NOT NULL, \n\tsku VARCHAR(64), \n\tdescription TEXT NOT NULL, \n\tquantity NUMERIC(14, 4), \n\tunit_price NUMERIC(14, 4), \n\tline_total NUMERIC(14, 2), \n\tmatched_po_line_id UUID, \n\tgl_code VARCHAR(32), \n\tvariance_amount NUMERIC(14, 2), \n\tvariance_pct FLOAT, \n\tmatch_status VARCHAR(32) NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(invoice_id) REFERENCES invoices (id) ON DELETE CASCADE, \n\tFOREIGN KEY(matched_po_line_id) REFERENCES po_line_items (id)\n)\n\n',
    'CREATE INDEX ix_invoice_line_items_invoice_id ON invoice_line_items (invoice_id)',
    '\nCREATE TABLE approval_decisions (\n\tid UUID NOT NULL, \n\tinvoice_id UUID NOT NULL, \n\tdecision VARCHAR(40) NOT NULL, \n\tdecided_by_user_id UUID, \n\tdecided_by_label VARCHAR(128) NOT NULL, \n\tis_automated BOOLEAN NOT NULL, \n\trules_triggered JSONB NOT NULL, \n\trationale TEXT NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(invoice_id) REFERENCES invoices (id) ON DELETE CASCADE, \n\tFOREIGN KEY(decided_by_user_id) REFERENCES users (id)\n)\n\n',
    'CREATE INDEX ix_approval_decisions_invoice_id ON approval_decisions (invoice_id)',
    '\nCREATE TABLE payment_items (\n\tid UUID NOT NULL, \n\tbatch_id UUID NOT NULL, \n\tinvoice_id UUID NOT NULL, \n\tvendor_id UUID NOT NULL, \n\tamount NUMERIC(14, 2) NOT NULL, \n\tstatus VARCHAR(32) NOT NULL, \n\tremittance_note TEXT, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(batch_id) REFERENCES payment_batches (id) ON DELETE CASCADE, \n\tUNIQUE (invoice_id), \n\tFOREIGN KEY(invoice_id) REFERENCES invoices (id), \n\tFOREIGN KEY(vendor_id) REFERENCES vendors (id)\n)\n\n',
    'CREATE INDEX ix_payment_items_batch_id ON payment_items (batch_id)',
    '\nCREATE TABLE goods_receipts (\n\tid UUID NOT NULL, \n\tgrn_number VARCHAR(64) NOT NULL, \n\tpo_id UUID NOT NULL, \n\tpo_line_id UUID NOT NULL, \n\tquantity_received NUMERIC(14, 4) NOT NULL, \n\treceived_by VARCHAR(128) NOT NULL, \n\treceived_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tnotes TEXT, \n\tPRIMARY KEY (id), \n\tFOREIGN KEY(po_id) REFERENCES purchase_orders (id) ON DELETE CASCADE, \n\tFOREIGN KEY(po_line_id) REFERENCES po_line_items (id) ON DELETE CASCADE\n)\n\n',
    'CREATE INDEX ix_goods_receipts_po_id ON goods_receipts (po_id)',
    'CREATE INDEX ix_goods_receipts_grn_number ON goods_receipts (grn_number)',
    'CREATE INDEX ix_goods_receipts_po_line_id ON goods_receipts (po_line_id)',
]


def upgrade() -> None:
    # This guard runs in online and offline SQL modes and prevents accidental
    # initialization over any existing application or shared database tables.
    op.execute("""DO $$ BEGIN
        IF EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_schema = current_schema()
              AND table_name <> 'alembic_version'
        ) THEN
            RAISE EXCEPTION 'Refusing to initialize a non-empty schema. Back up, verify it, then explicitly stamp the reviewed baseline.';
        END IF;
    END $$;""")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError(
        "The initial schema migration is a protected baseline and cannot be downgraded. "
        "Use a reviewed forward migration for schema changes."
    )
