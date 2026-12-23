PRAGMA foreign_keys = ON;

CREATE TABLE departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    code TEXT NOT NULL UNIQUE,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE CHECK (name IN ('EMPLOYEE', 'LEAD', 'ADMIN'))
);

CREATE TABLE user_role_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    role_id INTEGER NOT NULL REFERENCES roles(id),
    department_id INTEGER REFERENCES departments(id),
    approval_scope TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_code TEXT UNIQUE,
    name TEXT NOT NULL,
    contact_email TEXT,
    contact_phone TEXT,
    address TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT,
    unit_of_measure TEXT NOT NULL,
    default_unit_price NUMERIC(12, 2) CHECK (default_unit_price IS NULL OR default_unit_price >= 0),
    currency TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_number TEXT NOT NULL UNIQUE,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    created_by_user_id INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL CHECK (status IN (
        'DRAFT',
        'PENDING_FIRST_APPROVAL',
        'PENDING_PACKAGING_APPROVAL',
        'READY_FOR_FULFILMENT',
        'PACKING',
        'PACKED',
        'SHIPPED',
        'REJECTED',
        'CANCELLED'
    )),
    customer_reference TEXT,
    requested_delivery_date TEXT,
    notes TEXT,
    currency TEXT,
    subtotal NUMERIC(12, 2),
    total_amount NUMERIC(12, 2),
    version INTEGER NOT NULL DEFAULT 1,
    submitted_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    product_id INTEGER REFERENCES products(id),
    product_code_snapshot TEXT NOT NULL,
    product_name_snapshot TEXT NOT NULL,
    description_snapshot TEXT,
    quantity NUMERIC(12, 3) NOT NULL CHECK (quantity > 0),
    unit_of_measure_snapshot TEXT NOT NULL,
    unit_price_snapshot NUMERIC(12, 2) CHECK (unit_price_snapshot IS NULL OR unit_price_snapshot >= 0),
    line_total NUMERIC(12, 2) CHECK (line_total IS NULL OR line_total >= 0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE approval_stages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    stage_code TEXT NOT NULL,
    department_id INTEGER NOT NULL REFERENCES departments(id),
    status TEXT NOT NULL CHECK (status IN (
        'PENDING', 'APPROVED', 'REJECTED', 'NOT_REQUIRED', 'CANCELLED'
    )),
    sequence_number INTEGER NOT NULL,
    order_version INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_at TEXT
);

CREATE TABLE approval_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    approval_stage_id INTEGER NOT NULL REFERENCES approval_stages(id),
    approver_user_id INTEGER NOT NULL REFERENCES users(id),
    assignment_status TEXT NOT NULL CHECK (assignment_status IN (
        'ACTIVE', 'SUPERSEDED', 'CANCELLED'
    )),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE approval_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    approval_stage_id INTEGER NOT NULL REFERENCES approval_stages(id),
    approver_user_id INTEGER NOT NULL REFERENCES users(id),
    order_version INTEGER NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    revoked_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE approval_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    approval_stage_id INTEGER NOT NULL REFERENCES approval_stages(id),
    actor_user_id INTEGER REFERENCES users(id),
    action TEXT NOT NULL CHECK (action IN ('APPROVED', 'REJECTED')),
    reason TEXT,
    channel TEXT NOT NULL CHECK (channel IN ('EMAIL_LINK', 'PORTAL')),
    decided_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    order_version INTEGER NOT NULL,
    token_id INTEGER REFERENCES approval_tokens(id),
    UNIQUE (approval_stage_id)
);

CREATE TABLE email_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_key TEXT NOT NULL UNIQUE,
    recipient_email TEXT NOT NULL,
    template_name TEXT NOT NULL,
    subject TEXT NOT NULL,
    related_order_id INTEGER REFERENCES orders(id),
    related_approval_stage_id INTEGER REFERENCES approval_stages(id),
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN (
        'QUEUED', 'SENDING', 'SENT', 'FAILED', 'CANCELLED'
    )),
    attempt_count INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_error TEXT,
    provider_message_id TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sent_at TEXT
);

CREATE TABLE email_delivery_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    outbox_id INTEGER NOT NULL REFERENCES email_outbox(id),
    attempted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status TEXT NOT NULL,
    provider_message_id TEXT,
    error_summary TEXT
);

CREATE TABLE audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_user_id INTEGER REFERENCES users(id),
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    before_json TEXT,
    after_json TEXT,
    channel TEXT NOT NULL,
    request_id TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ip_address TEXT
);

CREATE INDEX idx_orders_status ON orders(status);
CREATE INDEX idx_orders_customer ON orders(customer_id);
CREATE INDEX idx_approval_stages_order_status ON approval_stages(order_id, status);
CREATE INDEX idx_approval_tokens_stage ON approval_tokens(approval_stage_id);
CREATE INDEX idx_email_outbox_status_next ON email_outbox(status, next_attempt_at);
CREATE INDEX idx_audit_logs_entity ON audit_logs(entity_type, entity_id);