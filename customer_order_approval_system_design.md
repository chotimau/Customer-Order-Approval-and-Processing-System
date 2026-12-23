# Customer Order Approval and Processing System
## Project Design Specification

**Document status:** Working baseline — ready for implementation planning  
**Version:** 1.0  
**Prepared for:** Internship project at Archroma  
**Implementation language:** Python  
**Primary objective:** Allow designated department leads to review and approve or reject customer orders from a mobile-friendly email workflow, while maintaining a reliable internal application and complete decision history.

---

## 1. Executive summary

This project is a mock implementation of a customer order approval and processing workflow. It is based on the process described to the intern by the supervisor, but some operational details still need confirmation.

A customer does not use the application directly. A customer communicates an order through the company's normal channels, such as email or telephone. An employee then enters the customer's requested products and quantities into the application.

The application creates an order request and routes it to the first designated approver (management or the appropriate lead; exact role and routing are to be confirmed). The approver receives an email containing the order details and can approve or reject it using a phone. The approver may also make the decision from the internal web application.

If approved, the request moves to the Packaging stage. The relevant Packaging lead receives a notification and performs the next approval. If that stage is approved, the order proceeds to packing and shipping/fulfilment. Rejections stop the normal forward flow and are recorded with the responsible stage and reason.

The most important feature is **mobile-first email approval**: a lead should be able to make a decision without signing into the internal application or accessing the existing AS/400 system merely to approve an order.

The internship demonstration will use dummy customers, products, employees, orders and approver addresses. The same core workflow and safeguards should be used in the demonstration and retained for a possible future production deployment. Production use would still require company review, approved infrastructure, real identity controls, operational procedures and any required AS/400 integration.

---

## 2. Goals and non-goals

### 2.1 Goals

1. Let an employee create an order on behalf of a customer.
2. Capture one or more products, quantities, units and relevant order information.
3. Calculate and validate order totals on the server.
4. Route the order through configured approval stages.
5. Allow a lead to approve or reject from a phone using an email link and a clear confirmation page.
6. Also allow authorized leads to make the same decision from the internal web application.
7. Prevent a lead from approving a stage belonging to another department or approval scope.
8. Automatically notify the next responsible department after approval.
9. Record every important action and decision.
10. Prevent duplicate decisions, stale links, unauthorized actions and duplicate downstream notifications.
11. Provide administrators with tools to manage demo users, departments, products, configuration and audit information.
12. Keep the application modular so that the email provider, database and potential legacy-system integration can be changed without rewriting the workflow.

### 2.2 Non-goals for the initial implementation

- A public customer e-commerce portal or customer self-service cart.
- Replacing AS/400.
- Direct integration with AS/400 before the company confirms an approved integration method.
- Real customer, pricing, order or employee data in the internship demonstration.
- Accounting, invoicing, payment collection or financial reconciliation.
- Warehouse scanning, live inventory management or production planning.
- A native Android/iOS application.
- Automatically dispatching real orders to customers or logistics providers.
- Assuming the exact business checks performed by Management or Packaging before the supervisor confirms them.

---

## 3. Confirmed understanding and open business questions

This section is deliberately explicit about what is known and what is not. Unknown details must remain configurable or marked as pending confirmation rather than being invented.

### 3.1 Current working understanding

| Topic | Current understanding |
|---|---|
| Customer interaction | Customer communicates the order through existing channels, such as email or phone. The customer does not enter the order in this application. |
| Order entry | An internal employee enters the customer and item details. |
| First approval | Management or a designated lead reviews the request first. Exact title, routing and checks are to be confirmed. |
| Second approval | Packaging is the next approval stage. The responsible Packaging lead reviews it. |
| Decision channels | A lead can approve/reject through a mobile-friendly email flow or the internal web application. |
| Department permissions | A lead must only decide on the approval stage and department/scope assigned to them. |
| After approvals | An approved request proceeds to packing and shipping/fulfilment. Exact operational statuses and responsible roles are to be confirmed. |
| Existing system | The current process is said to run on AS/400. |
| Demonstration | The application will use dummy data and send test approval emails to an inbox controlled by the intern, subject to the company's email and device policies. |
| Production possibility | The supervisor may consider the project for future use if the logic and implementation are sound. |

### 3.2 Items to confirm with the supervisor

| Open question | Current design treatment |
|---|---|
| What exact information does the first approver verify? | Store order details and allow a decision; do not hard-code unconfirmed business checks. |
| What exactly does Packaging verify? | Provide a configurable review/approval stage; detailed fields and rules remain TBD. |
| Is the first approver formally Management, a department lead, or both depending on order type? | Configure an approval stage with assigned eligible lead(s). |
| Can more than one lead receive an approval email? | Support configured approver assignment; define whether any one, all, or a specific lead must approve after confirmation. |
| Is rejection reason mandatory? | Make the setting configurable; recommended default: required for rejection. |
| Can an order be edited after an approval? | Default: no silent edits after submission. Any permitted amendment should create a version and invalidate prior pending approval links. |
| Can the order be cancelled after one or more approvals? | Provide a controlled cancellation action only for authorized roles; confirm policy. |
| What does “packed” and “shipped” mean in the company's process? | Include placeholder fulfilment statuses, not an assumed integration. |
| Does the system need to read/write AS/400? | No integration in the initial demo. Confirm supported interfaces, ownership and permissions before any future integration. |
| Which corporate email platform is used and approved for application sending? | Unknown. Use a replaceable email adapter; do not assume Gmail or Microsoft 365. |
| Which fields, units, currencies, taxes, prices and product identifiers are required? | Use demo catalogue fields; confirm production fields with supervisor. |
| What is the required retention policy for order and audit records? | TBD; do not invent a production retention period. |
| Which hosting environment, domain, HTTPS certificate and backup policy are approved? | Local/demo first; production deployment requires IT approval. |

---

## 4. Users, roles and permissions

The initial role model should stay small and understandable. A user's role and assigned department/scope must both be checked.

### 4.1 Roles

#### Employee
- Logs into the internal application.
- Creates an order on behalf of a customer.
- Adds and removes order items while the order is still a draft.
- Submits an order for approval.
- Views orders they are permitted to see, including status and decision history.
- Receives notifications when an order is approved, rejected or requires correction.
- Cannot approve an order merely because they created it.
- Cannot change submitted order values unless an authorized amendment workflow is provided.

#### Lead
- Logs into the internal application when using the portal approval route.
- Receives email approval requests for assigned approval stages.
- Can approve or reject only the stage(s) and department/scope assigned to them.
- Can view the order information needed for their stage.
- Can provide a rejection reason.
- Cannot approve another department's stage unless explicitly assigned that additional scope.
- Cannot bypass an earlier required approval.
- Cannot decide an order that is already decided, expired, cancelled or at a different stage.

A lead may be a Management approver or a Packaging lead. These should be represented as explicit approval assignments/scopes rather than relying on a generic “lead can approve everything” permission.

#### Admin
- Manages employee and lead accounts, departments, approval assignments and demo catalogue data.
- Enables/disables accounts.
- Configures notification recipients and application settings within their authority.
- Views order records, email delivery logs and audit history.
- May correct administrative configuration but should not silently alter business decisions.
- Should not automatically have permission to approve an order. Administrative access and business approval authority are separate permissions.

### 4.2 Permission matrix

| Action | Employee | Lead | Admin |
|---|---:|---:|---:|
| Create a draft order | Yes | If also granted employee permission | Optional |
| Submit an order | Yes | If also granted employee permission | Optional |
| View own/submitted orders | Yes | Within assigned scope | Yes |
| Approve first stage | No | Only if assigned to first stage | No by default |
| Approve Packaging stage | No | Only if assigned to Packaging stage | No by default |
| Reject assigned stage | No | Only if assigned to that stage | No by default |
| Edit submitted order | No by default | No by default | Controlled administrative correction only |
| Manage users and assignments | No | No | Yes |
| Manage demo catalogue | No | No | Yes |
| View audit and email logs | Limited to relevant order history | Relevant assigned orders | Yes |
| Change application configuration | No | No | Yes, within deployment policy |

**Authorization rule:** Never trust a department ID, role, user ID or approval stage supplied by the browser or email URL. Resolve the logged-in user or token's authorized approver assignment on the server for every operation.

---

## 5. End-to-end business workflow

### 5.1 High-level flow

```text
Customer communicates order through existing channels
                    |
                    v
Internal employee enters customer and requested items
                    |
                    v
             Save / Submit order
                    |
                    v
        First approval stage is created
                    |
                    v
     Email sent to assigned first approver(s)
             /                 \
            v                   v
   Approve from email     Approve from portal
            \                   /
             \                 /
              v               v
             Decision recorded transactionally
                    |
          +---------+---------+
          |                   |
        Reject              Approve
          |                   |
          v                   v
   Mark rejected       Send to Packaging stage
   Notify employee            |
                              v
                 Email Packaging lead(s)
                              |
                    +---------+---------+
                    |                   |
                  Reject              Approve
                    |                   |
                    v                   v
              Mark rejected       Proceed to fulfilment
                                  / packing / shipping
```

The diagram describes the currently understood sequence. The exact first approver assignment, Packaging checks, fulfilment roles and status names are subject to supervisor confirmation.

### 5.2 Detailed order creation

1. Employee signs in.
2. Employee chooses an existing customer or enters the permitted customer details.
3. Employee selects products from the internal catalogue.
4. Employee enters quantity and unit for each line.
5. Employee enters any required notes, requested date or customer reference.
6. Server validates all submitted values and recalculates line totals and order totals.
7. Employee can save a draft or submit the order.
8. On submission, the system assigns a unique human-readable order number and records the submitting employee.
9. The system creates the first approval-stage record and queues an email notification to the assigned approver(s).
10. If no eligible active approver exists, submission must fail safely with a clear message. The order must not silently become approved or disappear.

### 5.3 First approval

1. The assigned lead receives an email with the order number, customer, items, quantities, totals (where applicable), employee, submission date and relevant notes.
2. The email contains a clear **Review order** link. Direct state mutation from a GET link is prohibited.
3. The lead opens the link on a phone.
4. A responsive confirmation page shows the order and the proposed action.
5. The lead chooses Approve or Reject. A rejection reason is required by the recommended default, unless the supervisor specifies otherwise.
6. The lead confirms the decision.
7. The server validates the token, approver assignment, stage, order status, token expiry and current order version.
8. The decision is applied once, in a database transaction.
9. On approval, the Packaging approval stage is created and its assigned lead(s) are notified.
10. On rejection, the order is marked rejected at the first stage and the employee is notified with the reason.

### 5.4 Packaging approval

The Packaging stage follows the same secure approval pattern:
- The Packaging lead sees the order and any confirmed Packaging-specific information.
- Only a lead assigned to the Packaging stage can decide it.
- Approval advances the order to the next confirmed fulfilment stage.
- Rejection records the reason and stops the normal forward workflow.
- The employee and relevant prior-stage users can be notified according to configured policy.

The actual Packaging checks and whether the stage represents a formal approval, validation or hand-off must be confirmed.

### 5.5 Fulfilment

After all required approvals:
- The order enters a fulfilment-ready state.
- Authorized staff can update packing/shipping progress if those actions are included in the confirmed scope.
- Suggested placeholder statuses are `READY_FOR_FULFILMENT`, `PACKING`, `PACKED`, and `SHIPPED`.
- These statuses must not imply that the application is connected to a warehouse, courier or AS/400 system.
- A shipping reference or dispatch date may be stored if the supervisor confirms those fields are needed.

### 5.6 Rejection and resubmission

- A rejection is terminal for that submitted order version unless the business confirms a revision workflow.
- Store the stage, actor, timestamp and reason.
- Notify the employee who entered/submitted the order.
- Recommended approach for a corrected order: create a new order revision or a new linked order, preserving the rejected record and its audit history. Do not overwrite the old decision.
- Whether the employee can copy a rejected order into a new draft should be configurable.

---

## 6. Order state model

Use explicit state transitions rather than scattered status updates in route handlers.

### 6.1 Suggested overall statuses

| Status | Meaning |
|---|---|
| `DRAFT` | Employee is preparing the order; it has not entered approval. |
| `PENDING_FIRST_APPROVAL` | Waiting for the first assigned approver. |
| `PENDING_PACKAGING_APPROVAL` | First stage approved; waiting for Packaging approval. |
| `READY_FOR_FULFILMENT` | All required approvals completed. |
| `PACKING` | Packing work has started, if tracked in this application. |
| `PACKED` | Packing is marked complete, if tracked. |
| `SHIPPED` | Shipment is recorded, if tracked. |
| `REJECTED` | A required approval stage rejected the order. |
| `CANCELLED` | An authorized cancellation occurred under the confirmed policy. |

### 6.2 Allowed transitions

```text
DRAFT
  -> PENDING_FIRST_APPROVAL
  -> CANCELLED (only if policy permits)

PENDING_FIRST_APPROVAL
  -> PENDING_PACKAGING_APPROVAL (first stage approved)
  -> REJECTED
  -> CANCELLED (only if policy permits)

PENDING_PACKAGING_APPROVAL
  -> READY_FOR_FULFILMENT (Packaging approved)
  -> REJECTED
  -> CANCELLED (only if policy permits)

READY_FOR_FULFILMENT
  -> PACKING (if fulfilment tracking is enabled)
  -> SHIPPED (only if the workflow allows skipping intermediate statuses)

PACKING
  -> PACKED

PACKED
  -> SHIPPED
```

Invalid transitions must return a clear message and must not change the database. For example, a Packaging lead cannot approve an order that is still pending first approval.

### 6.3 Separate stage decisions from overall order status

The order's current status is not a substitute for decision history. Store each approval stage separately, for example:

- Stage: `FIRST_APPROVAL`
- Stage: `PACKAGING_APPROVAL`
- Assigned department/scope
- Assigned approver(s)
- Status: `PENDING`, `APPROVED`, `REJECTED`, `CANCELLED`, or `NOT_REQUIRED`
- Decision actor, channel, timestamp and reason

This supports reporting and explains exactly which stage accepted or rejected an order.

### 6.4 Multiple approvers

The company must confirm whether a stage is:
- **Any-one approval:** any one assigned lead may decide; first valid decision wins.
- **All approvals:** every assigned lead must approve.
- **Specific approver:** one named lead is responsible.

Do not implement “send to all and first click wins” unless the supervisor confirms that policy. The data model should be able to represent explicit approver assignments.

---

## 7. Mobile email approval design

### 7.1 Email content

Use a simple, readable, responsive HTML email with a plain-text alternative. Email clients vary, so use conservative HTML and inline CSS.

Suggested subject:

```text
[Approval required] Customer order ORD-2026-0001
```

Suggested email content:

```text
Customer Order Approval

Order: ORD-2026-0001
Customer: Example Customer
Entered by: Demo Employee
Submitted: 22 Dec 2026

Items:
- Product A — 200 kg
- Product B — 50 units

Order total: [currency and amount, if applicable]
Notes: [order notes]

Please review this order and record your decision.

[Review order]

This link expires at [expiry time].
If you were not expecting this request, contact the relevant administrator.
```

The email should avoid exposing unnecessary confidential customer or commercial information. The exact fields included in email should be confirmed with the company.

### 7.2 Mobile confirmation page

The email link opens a mobile-friendly page showing:
- Order number and current stage.
- Customer and order summary.
- Product lines, quantities and units.
- Any information required for the decision.
- Approver identity/scope and intended action.
- Approve and Reject controls.
- Rejection reason field, if rejecting.
- A final confirmation button.

The page must be usable on common phone screen sizes and should not require a horizontal table scroll.

### 7.3 Email scanner protection

Email security systems may automatically open links. Therefore:

- `GET /approval/<token>` only displays the confirmation/review page.
- GET must never approve, reject, consume the token or otherwise mutate business state.
- A deliberate form submission sends a `POST`.
- The POST performs the decision after all checks pass.
- Do not use an image beacon, query-string action or simple one-click GET endpoint to change order state.

### 7.4 Token security

Approval links are bearer credentials: anyone who obtains the link may be able to use it. The application must treat them as secrets.

Recommended token design:
- Generate a cryptographically random token using Python's `secrets` module.
- Store only a SHA-256 hash of the raw token in the database.
- Put only the raw token in the emailed URL.
- Associate the token with one order, one approval stage, one intended approver assignment and one order version.
- Store `created_at`, `expires_at`, `used_at` and revocation/invalidity state.
- Use a configurable expiry period.
- Invalidate outstanding tokens when the order stage changes, the order is cancelled, the approver assignment changes, or the order version changes.
- Compare token hashes safely and never log raw tokens.
- Use HTTPS for any non-local deployment.
- Rate-limit invalid token attempts.
- Do not include customer secrets or unnecessary personal data in the URL.

For production, company identity policy may require SSO, a second verification factor, or an authenticated portal for higher-risk orders. Email-link approval must not be assumed acceptable for all order values or circumstances.

### 7.5 Approval from the internal portal

Portal approval and email approval must call the same service-layer decision function. They must not implement separate business rules.

For portal decisions:
- Require login.
- Check the lead's active status and assigned approval scope.
- Check CSRF protection.
- Check the order's current stage and status.
- Record the decision channel as `PORTAL`.

For email decisions:
- Validate the token and its approver/stage binding.
- Require explicit POST confirmation.
- Record the decision channel as `EMAIL_LINK`.

---

## 8. Concurrency, idempotency and reliability

These are core requirements, not optional polish.

### 8.1 Duplicate or simultaneous approvals

Two leads may open the same email, or one lead may click twice. The application must ensure that only a valid first decision is applied.

Recommended controls:
- A database transaction around the decision.
- Lock the relevant approval-stage/order row where supported (`SELECT ... FOR UPDATE` on PostgreSQL).
- A conditional update that succeeds only while the stage is pending and the order version matches.
- A unique constraint preventing duplicate decisions for the same approval stage/decision instance where appropriate.
- Mark the token used in the same transaction as the decision.
- If a second request arrives, show the existing decision and do not overwrite it.

SQLite is suitable for local development but does not provide the same row-locking behavior as PostgreSQL. Tests should cover the logical duplicate-prevention behavior on SQLite, and production concurrency tests should run against PostgreSQL.

### 8.2 Transactional email outbox

Do not update the order and then send email as an untracked side effect.

Recommended pattern:
1. In one database transaction, save the order/decision change and create an email-outbox record for the next notification.
2. A background worker reads queued outbox records.
3. The worker attempts delivery.
4. It records success or failure and the attempt time.
5. Failed transient sends are retried with bounded exponential backoff.
6. Permanent failures remain visible to an administrator.
7. A notification is not silently lost just because the email provider was temporarily unavailable.

### 8.3 Idempotent notifications

- Give each logical notification a stable idempotency key, such as event type + order ID + stage/version + recipient.
- Prevent the same approval-stage event from creating duplicate active tokens unintentionally.
- Track each email attempt and provider response/message ID where available.
- A retry must not create a second business decision.
- If a notification is resent, clearly revoke or supersede the prior token according to policy.

### 8.4 Reminders and expiry

Potential features:
- Reminder to an approver when a stage has remained pending for a configured period.
- Expiry of stale approval tokens.
- Admin-visible queue of failed or delayed emails.
- Manual resend by an authorized user.

Reminder cadence, token lifetime and escalation rules remain configurable/TBD until the supervisor confirms them.

---

## 9. Data model

Use SQLAlchemy models and Alembic migrations. Use database constraints as well as application validation.

### 9.1 Core tables

#### `departments`
- `id`
- `name`
- `code` (unique)
- `is_active`
- `created_at`

Examples for demo data: `MANAGEMENT`, `PACKAGING`, `OPERATIONS`. Actual department names/codes must be confirmed.

#### `users`
- `id`
- `full_name`
- `email` (unique)
- `password_hash` (nullable only if a future identity arrangement requires it; ordinary portal users should authenticate)
- `is_active`
- `created_at`
- `updated_at`

Do not store plain-text passwords.

#### `roles` and `user_role_assignments`
A user may have one or more roles. A separate assignment table is preferable to a single hard-coded role column if the user can have multiple responsibilities.

`roles`:
- `id`
- `name` (`EMPLOYEE`, `LEAD`, `ADMIN`)

`user_role_assignments`:
- `id`
- `user_id`
- `role_id`
- `department_id` (nullable where not applicable)
- `approval_scope` (nullable; e.g. first approval or Packaging approval)
- `is_active`
- `created_at`

The application must enforce department/scope restrictions in the service layer.

#### `customers`
- `id`
- `customer_code` (optional unique demo/business identifier)
- `name`
- `contact_email` (optional)
- `contact_phone` (optional)
- `address` (optional)
- `is_active`
- `created_at`
- `updated_at`

Only store fields the company confirms are needed. Use fictional customer records in the demo.

#### `products`
- `id`
- `product_code` (unique)
- `name`
- `description`
- `unit_of_measure` (e.g. kg, litre, drum, box; confirm actual units)
- `default_unit_price` (nullable if pricing is not part of the request workflow)
- `currency` (nullable/configured)
- `is_active`
- `created_at`
- `updated_at`

Do not assume the demo price represents a real Archroma price.

#### `orders`
- `id`
- `order_number` (unique human-readable identifier)
- `customer_id`
- `created_by_user_id`
- `status`
- `customer_reference` (optional)
- `requested_delivery_date` (optional)
- `notes` (optional)
- `currency` (if totals are used)
- `subtotal` / `total_amount` (only if applicable and calculated server-side)
- `version` (integer for optimistic concurrency)
- `submitted_at`
- `created_at`
- `updated_at`

#### `order_items`
- `id`
- `order_id`
- `product_id` (nullable only if custom/free-text items are explicitly allowed)
- `product_code_snapshot`
- `product_name_snapshot`
- `description_snapshot`
- `quantity`
- `unit_of_measure_snapshot`
- `unit_price_snapshot` (nullable if pricing is not part of this process)
- `line_total` (nullable if pricing is not used)
- `created_at`

Store product name/code/unit snapshots so historical orders remain understandable if the catalogue later changes. Quantities and money must use `Decimal`/database numeric types, not binary floating point.

#### `approval_stages`
- `id`
- `order_id`
- `stage_code` (`FIRST_APPROVAL`, `PACKAGING_APPROVAL`, later configurable)
- `department_id`
- `status` (`PENDING`, `APPROVED`, `REJECTED`, `NOT_REQUIRED`, `CANCELLED`)
- `sequence_number`
- `order_version`
- `created_at`
- `decided_at`

#### `approval_assignments`
- `id`
- `approval_stage_id`
- `approver_user_id`
- `assignment_status` (`ACTIVE`, `SUPERSEDED`, `CANCELLED`)
- `created_at`

This records who was eligible to act on a stage. The precise any-one/all/specific-approver policy remains TBD.

#### `approval_decisions`
- `id`
- `approval_stage_id`
- `actor_user_id` (nullable only for a formally supported external/system identity)
- `action` (`APPROVED`, `REJECTED`)
- `reason` (nullable for approval; recommended required for rejection)
- `channel` (`EMAIL_LINK`, `PORTAL`)
- `decided_at`
- `order_version`
- `token_id` (nullable for portal decisions)

#### `approval_tokens`
- `id`
- `token_hash` (unique)
- `approval_stage_id`
- `approver_user_id`
- `order_version`
- `expires_at`
- `used_at` (nullable)
- `revoked_at` (nullable)
- `created_at`

Never store the raw token.

#### `email_outbox`
- `id`
- `event_key` (unique idempotency key)
- `recipient_email`
- `template_name`
- `subject`
- `related_order_id` (nullable)
- `related_approval_stage_id` (nullable)
- `payload_json`
- `status` (`QUEUED`, `SENDING`, `SENT`, `FAILED`, `CANCELLED`)
- `attempt_count`
- `next_attempt_at`
- `last_error` (sanitized; do not include credentials or raw tokens)
- `provider_message_id` (nullable)
- `created_at`
- `sent_at` (nullable)

#### `email_delivery_attempts`
- `id`
- `outbox_id`
- `attempted_at`
- `status`
- `provider_message_id` (nullable)
- `error_summary` (sanitized)

#### `audit_logs`
- `id`
- `actor_user_id` (nullable for system events)
- `action`
- `entity_type`
- `entity_id`
- `before_json` (nullable)
- `after_json` (nullable)
- `channel`
- `request_id` / correlation identifier (optional)
- `created_at`
- `ip_address` (only if approved and handled under company privacy policy; otherwise omit or hash)

Audit entries should be append-only from the application. Do not provide ordinary users with an edit/delete function for audit history.

### 9.2 Key relationships

```text
departments 1 --- * user_role_assignments
users       1 --- * user_role_assignments
customers   1 --- * orders
users       1 --- * orders                  (created_by)
orders      1 --- * order_items
products    1 --- * order_items             (optional product link)
orders      1 --- * approval_stages
approval_stages 1 --- * approval_assignments
users       1 --- * approval_assignments
approval_stages 1 --- * approval_decisions
users       1 --- * approval_decisions
approval_stages 1 --- * approval_tokens
users       1 --- * approval_tokens
email_outbox 1 --- * email_delivery_attempts
orders      1 --- * audit_logs               (via entity reference)
```

### 9.3 Important database rules

- Unique order number.
- Unique product code.
- Unique user email.
- Quantity must be greater than zero.
- If pricing is used, price and line totals must be non-negative and calculated on the server.
- An order must have at least one item before submission.
- A decision must reference a real approval stage.
- Only one effective final decision may be applied to a stage.
- Tokens must be unique, expiring and single-use.
- Do not delete historical orders or decisions as a routine correction method.
- Use foreign keys and appropriate indexes on order number, status, customer, stage, approver, token hash and outbox status.

---

## 10. Application architecture

Use a modular monolith: one deployable Flask application with clear internal boundaries. This is easier for a small team or intern to understand and maintain than microservices, while still allowing components to be replaced.

### 10.1 Logical architecture

```text
Employees / Leads / Admins
       | browser (HTTPS)
       v
+-----------------------------------+
| Flask presentation layer          |
| Routes, forms, authentication      |
| Portal pages and email action page |
+----------------+------------------+
                 |
                 v
+-----------------------------------+
| Application / service layer       |
| OrderService                      |
| ApprovalWorkflowService           |
| AuthorizationService              |
| TokenService                      |
| NotificationService               |
| AuditService                      |
+----------------+------------------+
                 |
          +------+------+
          |             |
          v             v
+----------------+  +----------------------+
| SQLAlchemy     |  | Email provider       |
| repositories / |  | adapter              |
| database       |  | SMTP / approved API  |
+-------+--------+  +----------------------+
        |
        v
+-------------------------------+
| SQLite (local demo)           |
| PostgreSQL (production target)|
+-------------------------------+

Separate worker process:
- Reads email_outbox
- Sends queued messages
- Records attempts
- Retries transient failures
- Handles reminders/token expiry
```

### 10.2 Layer responsibilities

**Routes / controllers**
- Receive HTTP requests.
- Check authentication and CSRF where applicable.
- Parse and validate form input.
- Call a service.
- Return a page or redirect.
- Must not contain workflow transition logic or direct database mutation for approval decisions.

**Services**
- Implement business rules.
- Check permissions and state transitions.
- Use database transactions.
- Write audit events.
- Create outbox events.
- Are reusable from both portal and email approval routes.

**Models**
- Represent database tables and relationships.
- Define constraints and simple domain helpers.
- Avoid embedding complex multi-table workflow operations in model methods.

**Repositories / data access**
- Encapsulate common queries where this improves clarity.
- Keep query logic out of templates and email code.

**Email adapter**
- Exposes a small interface such as `send_message(to, subject, html_body, text_body)`.
- Hides provider-specific SMTP/API details.
- Uses environment configuration and approved credentials.
- Can be replaced without changing approval workflow services.

**Worker**
- Runs separately from the web server.
- Processes outbox jobs, retries sends and handles scheduled reminders.
- Must not start one scheduler independently in every Gunicorn worker, which could cause duplicate jobs.

### 10.3 Deployment view

**Internship demo**
- Application runs on the allocated PC or another approved local environment.
- Database can be SQLite.
- Email is sent through an approved test account/provider to a controlled test inbox.
- If the phone must open the approval page, the PC/server must be reachable from the phone through an approved network path. A `localhost` URL on the PC will not work on the phone.
- Do not expose the application to the public internet or use an unapproved tunnelling service to bypass company network policy.

**Possible production deployment**
- HTTPS reverse proxy such as Nginx or an approved company gateway.
- Flask served by Gunicorn or the company's approved application server.
- PostgreSQL or another company-approved database.
- Separate worker process.
- Centralized logs, monitoring, backups and secrets management.
- Corporate email provider and identity platform approved by IT.
- AS/400 integration only after an interface, security model and system owner are identified.

---

## 11. Recommended technology stack

| Concern | Recommendation | Reason / note |
|---|---|---|
| Language | Python 3.12+ (or company-supported version) | Main implementation language; confirm installed runtime on the allocated PC. |
| Web framework | Flask 3.x | Straightforward server-rendered business application; suitable for forms, dashboards and approval pages. |
| Templates | Jinja2 | Included with Flask; can render both pages and email templates. |
| Frontend | HTML, CSS, Bootstrap 5, minimal JavaScript | Fast to build, responsive and maintainable. |
| Database for demo | SQLite | Easy local setup and repeatable demo. |
| Production database target | PostgreSQL | Strong transactional and concurrency support; subject to company standards. |
| ORM | SQLAlchemy 2.x | Models and transaction handling. |
| Migrations | Alembic / Flask-Migrate | Version-controlled schema changes. |
| Authentication | Flask-Login or company SSO integration later | Portal session management; production identity choice requires IT approval. |
| Password hashing | Werkzeug password hashing or another maintained password-hashing library | Never store plain-text passwords. |
| Forms / CSRF | Flask-WTF or equivalent CSRF protection | Protect state-changing portal forms. |
| Approval tokens | Python `secrets` + SHA-256 token hash in DB | Random, expiring, single-use links with server-side state. |
| Email | Provider adapter; SMTP or approved provider API | Actual corporate provider is unknown. |
| Background work | DB-backed outbox worker initially | Avoid introducing Redis/Celery before they are needed. |
| Scheduling | A single APScheduler process or OS scheduler, if needed | Run separately from multiple web workers. |
| Testing | pytest | Unit, integration and workflow tests. |
| Browser testing | Playwright (optional) | Useful for mobile viewport and end-to-end testing. |
| Configuration | python-dotenv locally; managed secrets in production | Keep credentials outside source code. |
| Production WSGI | Gunicorn behind approved HTTPS reverse proxy | Only when deploying beyond local demo. |
| Logging | Python `logging` with structured fields where practical | Trace order IDs and failures without logging secrets. |

### 11.1 Email provider decision

The company work-email platform is not yet known. Do not hard-code Gmail.

For the demonstration:
- Use only an account and sending method permitted by the company.
- If using a personal/test Gmail account, use the provider's supported authentication method and only send to controlled test recipients.
- Do not put an account password or app password in source code.
- Do not assume that an app password is permitted by company policy.
- Keep the sender implementation behind the email adapter.

For production:
- Ask IT whether the approved provider is Google Workspace/Gmail, Microsoft 365/Graph, SMTP relay or another service.
- Use company-managed credentials, OAuth/service identity or relay configuration as directed by IT.
- Confirm sender identity, domain authentication, quotas, logging and data-handling requirements.

### 11.2 Why not add FastAPI, Celery and Redis immediately?

They are valid technologies, but the project does not require a distributed system to meet its current requirements. Flask, SQLAlchemy, a database-backed outbox and one worker process provide a simpler design with clear reliability guarantees. More infrastructure can be introduced if company scale or platform standards require it.

---

## 12. Proposed folder structure

```text
customer_order_system/
│
├── app/
│   ├── __init__.py              # create_app() application factory
│   ├── config.py                # development/test/production configuration
│   ├── extensions.py            # db, login manager, csrf, migration extensions
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   ├── user.py
│   │   ├── role.py
│   │   ├── department.py
│   │   ├── customer.py
│   │   ├── product.py
│   │   ├── order.py
│   │   ├── order_item.py
│   │   ├── approval.py           # stages, assignments and decisions
│   │   ├── approval_token.py
│   │   ├── email_outbox.py
│   │   └── audit_log.py
│   │
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── auth.py               # login/logout
│   │   ├── dashboard.py
│   │   ├── orders.py             # create, edit draft, submit, list, detail
│   │   ├── approvals.py          # portal approval routes
│   │   ├── email_actions.py      # public token GET + explicit POST
│   │   ├── fulfilment.py         # packing/shipping status, if confirmed
│   │   └── admin.py              # users, roles, products, customers, settings
│   │
│   ├── services/
│   │   ├── order_service.py      # order creation, validation, totals, submission
│   │   ├── workflow_service.py   # allowed state transitions
│   │   ├── approval_service.py   # shared transactional approve/reject logic
|   |   ├── authentication_service.py   #helper module holding the login-side database/crypto logic
│   │   ├── authorization_service.py
│   │   ├── token_service.py      # token creation, hash, verify, expiry/revoke
│   │   ├── notification_service.py
│   │   ├── email_service.py      # provider-independent email interface
│   │   ├── audit_service.py
│   │   └── fulfilment_service.py # only if fulfilment tracking is confirmed
│   │
│   ├── email_providers/
│   │   ├── __init__.py
│   │   ├── base.py               # provider interface
│   │   ├── smtp_provider.py
│   │   └── gmail_or_company_provider.py  # implement only after provider decision
│   │
│   ├── workers/
│   │   ├── __init__.py
│   │   ├── outbox_worker.py      # send queued emails and record attempts
│   │   └── scheduled_tasks.py    # reminders and expiry maintenance
│   │
│   ├── templates/
│   │   ├── base.html
│   │   ├── auth/
│   │   │   └── login.html
│   │   ├── dashboard/
│   │   │   └── index.html
│   │   ├── orders/
│   │   │   ├── list.html
│   │   │   ├── create.html
│   │   │   ├── detail.html
│   │   │   └── edit_draft.html
│   │   ├── approvals/
│   │   │   ├── inbox.html
│   │   │   └── confirm.html
│   │   ├── fulfilment/
│   │   │   └── detail.html
│   │   ├── admin/
│   │   │   ├── users.html
│   │   │   ├── departments.html
│   │   │   ├── products.html
│   │   │   ├── customers.html
│   │   │   ├── email_logs.html
│   │   │   └── audit_logs.html
│   │   └── emails/
│   │       ├── approval_request.html
│   │       ├── approval_request.txt
│   │       ├── decision_notice.html
│   │       └── reminder.html
│   │
│   └── static/
│       ├── css/
│       │   └── app.css
│       ├── js/
│       │   └── order_items.js
│       └── vendor/
│           └── bootstrap/        # local Bootstrap assets if permitted
│
├── migrations/                   # Alembic/Flask-Migrate revisions
├── tests/
│   ├── conftest.py
│   ├── test_auth_and_roles.py
│   ├── test_order_creation.py
│   ├── test_order_validation.py
│   ├── test_workflow_transitions.py
│   ├── test_department_permissions.py
│   ├── test_email_approval.py
│   ├── test_token_security.py
│   ├── test_concurrency_and_idempotency.py
│   ├── test_outbox.py
│   └── test_end_to_end_flow.py
│
├── scripts/
│   ├── seed_demo_data.py         # fictional customers, products and users
│   └── create_admin.py
│
├── instance/                     # local SQLite DB; excluded from Git
├── docs/
│   ├── architecture.md
│   ├── workflow.md
│   ├── database.md
│   ├── security.md
│   └── demo-guide.md
│
├── .env.example
├── .gitignore
├── requirements.txt
├── run.py
├── run_worker.py
└── README.md
```

The structure is a target layout, not a requirement to create every file on day one. Add modules when their responsibilities are implemented. Do not create empty abstractions solely to make the folder tree look large.

---

## 13. Main application screens

### 13.1 Login
- Email/username and password for demo users.
- Clear invalid-login message.
- Logout.
- Session expiry and secure cookie settings for non-local deployment.

### 13.2 Employee dashboard
- Create new order.
- Orders created by the employee.
- Current status and approval stage.
- Recent rejection reasons and notifications.
- Search/filter by order number, customer and status.

### 13.3 Create order
- Select customer.
- Add product rows.
- Enter quantity and unit.
- Optional customer reference, notes and requested date.
- Show line items and calculated totals if pricing is part of the confirmed process.
- Save draft / Submit for approval.
- Validate on both client and server; server validation is authoritative.

### 13.4 Order detail
- Customer and order information.
- Items and quantities.
- Current overall status.
- Approval stage timeline.
- Decision actor, time, channel and reason.
- Email notification history where the viewer is authorized.

### 13.5 Lead dashboard
- Pending approvals assigned to the lead.
- Filter by stage, department, date and status.
- Review order details.
- Approve/reject from portal.
- Show a clear reason if the lead is not authorized or the order has already been decided.

### 13.6 Email approval page
- Minimal mobile-friendly page.
- Order details and stage.
- Explicit Approve / Reject selection.
- Rejection reason field.
- Confirm action.
- Result page showing whether the decision was recorded, or why it could not be applied.

### 13.7 Admin
- Manage users, role assignments and departments.
- Manage demo customers and products.
- Activate/deactivate users.
- View outbox/email failures.
- View audit logs.
- Configure safe demo settings.
- Do not expose raw tokens, passwords, provider credentials or sensitive configuration.

### 13.8 Fulfilment page
Only implement packing/shipping controls once the supervisor confirms which roles update them and what statuses are required.

---

## 14. Routes / endpoint outline

Illustrative Flask routes; exact URL naming can change.

| Method | Route | Purpose | Access |
|---|---|---|---|
| GET | `/login` | Login form | Public |
| POST | `/login` | Authenticate | Public + CSRF |
| POST | `/logout` | Logout | Authenticated |
| GET | `/dashboard` | Role-aware dashboard | Authenticated |
| GET | `/orders` | List permitted orders | Authenticated |
| GET | `/orders/new` | New order form | Employee |
| POST | `/orders` | Save draft | Employee |
| GET | `/orders/<id>` | Order detail | Authorized viewer |
| POST | `/orders/<id>/submit` | Submit draft | Employee/owner |
| POST | `/orders/<id>/cancel` | Cancel where policy permits | Authorized role |
| GET | `/approvals` | Portal approval queue | Lead |
| POST | `/orders/<id>/approvals/<stage_id>/decide` | Portal decision | Assigned lead + CSRF |
| GET | `/email-approval/<token>` | Show confirmation only | Token holder |
| POST | `/email-approval/<token>/confirm` | Apply email decision | Valid token + explicit confirmation |
| GET | `/admin/users` | User administration | Admin |
| POST | `/admin/users` | Create/update users | Admin |
| GET | `/admin/audit` | Audit viewer | Admin |
| GET | `/health` | Basic health check | Restricted as appropriate |

The token must not appear in application logs, analytics URLs or error messages. Do not implement state changes with GET.

---

## 15. Validation and business rules

### 15.1 Order entry validation
- Customer must exist and be active, unless a confirmed custom-customer workflow is implemented.
- At least one item is required.
- Every product must be active and selectable.
- Quantity must be numeric and greater than zero.
- Quantity precision must respect the product's unit rules once known.
- Text fields have reasonable length limits.
- Requested dates must follow the confirmed business rule.
- Totals are calculated server-side.
- Reject unexpected fields and invalid IDs.
- Do not trust product names, prices or totals sent by the browser.

### 15.2 Approval validation
- Order must be in the expected pending status.
- Approval stage must belong to the order.
- Current actor must be assigned to the stage and active.
- Actor must have the required role and department/scope.
- The stage must still be pending.
- Token must be valid, unexpired, unused and unrevoked for email approval.
- Token's order version must match the current order version.
- The decision must be one of the allowed actions.
- Rejection reason must follow configured policy.
- Apply decision, consume token, write audit event and queue notifications in one transaction.

### 15.3 Editing after submission
Recommended baseline: submitted order data is immutable while approvals are pending. If an authorized amendment is later required:
1. Record the amendment and its actor.
2. Increment the order version.
3. Re-evaluate whether previous approvals remain valid.
4. Revoke old pending tokens.
5. Reopen the required approval stages according to confirmed policy.
6. Preserve previous values and decisions in history.

Do not silently edit an order after a lead has approved it.

---

## 16. Security requirements

| Risk | Required control |
|---|---|
| Unauthorized portal access | Authentication and role/scope authorization on every protected route |
| Lead approving another department's order | Server-side stage and department assignment check |
| Email link opened by scanner | GET is read-only; POST required for decision |
| Forwarded/stolen approval link | Random high-entropy token, short configurable expiry, one-time use; production identity policy review |
| Reused token | Used/revoked/expiry checks and atomic decision transaction |
| Simultaneous approvals | Conditional update/row lock, unique decision constraints and version check |
| CSRF against portal | CSRF tokens on all state-changing authenticated forms |
| Password compromise | Maintained password hashing; no plaintext credentials |
| Secret leakage | Environment/secret manager; never commit `.env` |
| SQL injection | SQLAlchemy parameterized queries; never concatenate untrusted SQL |
| XSS | Jinja autoescaping; sanitize any intentionally rendered rich text |
| Invalid quantity/price | Server-side validation and calculation |
| Duplicate email or downstream event | Transactional outbox and idempotency key |
| Sensitive data in logs | Redact tokens, passwords, credentials and unnecessary customer information |
| Data loss | Company-approved backups and restore testing for production |
| Unapproved network exposure | IT-approved host, firewall, TLS and network access |
| Unsafe admin privileges | Separate administration from business approval permission; audit admin actions |

Additional production controls to review with IT:
- SSO/MFA and corporate identity integration.
- HTTPS and secure cookies.
- Database least-privilege accounts.
- Secret rotation.
- Dependency vulnerability scanning and patching.
- Centralized monitoring and alerting.
- Data retention and privacy requirements.
- Backup/restore and disaster recovery.
- Penetration/security testing.
- Formal approval of email-based authorization.

---

## 17. Testing strategy and acceptance criteria

### 17.1 Unit tests
- Order quantity and total calculations.
- Input validation.
- State transition rules.
- Role and department authorization.
- Token generation, hashing, expiry and revocation.
- Notification idempotency key generation.

### 17.2 Integration tests
- Create order and save items.
- Submit order and create first approval stage.
- Create outbox email event.
- Approve by portal.
- Approve by email token.
- Reject with reason.
- Move approved order to Packaging.
- Reject at Packaging.
- Complete the approval sequence.
- Ensure audit events are written.

### 17.3 Security and edge-case tests
- Employee cannot approve.
- Management lead cannot approve Packaging stage unless assigned.
- Packaging lead cannot approve the first stage unless assigned.
- Inactive lead cannot decide.
- Expired token cannot decide.
- Used token cannot decide twice.
- Revoked token cannot decide.
- GET request does not mutate state.
- Two simultaneous decisions cannot both succeed.
- Wrong order version is rejected.
- Rejected/cancelled order cannot be approved.
- Missing approver prevents submission safely.
- Email failure does not roll back a committed approval or lose the notification.
- Retried outbox message does not duplicate the business decision.
- Invalid or manipulated order totals are ignored and recalculated.

### 17.4 End-to-end demonstration acceptance

The demonstration is complete when the following can be shown:

1. Admin seeds or configures fictional customers, products and users.
2. Employee logs in and creates an order with multiple items and quantities.
3. Employee submits the order.
4. First approver receives an email in the controlled test inbox.
5. The email opens a readable approval page on a phone.
6. Approver confirms approval.
7. The database changes the order and first-stage status exactly once.
8. The Packaging stage is created and the Packaging approver receives the next email.
9. Packaging approves or rejects from email or portal.
10. The order reaches the appropriate next status.
11. The employee can see the order's current status and history.
12. Audit logs show who acted, at which stage, when and through which channel.
13. Duplicate, expired and unauthorized actions are safely rejected.
14. Email delivery failures are visible and retryable.
15. No real customer or production data is required.

---

## 18. Build plan

Build in increments and keep the application runnable at each milestone.

| Phase | Deliverable | Completion condition |
|---|---|---|
| 0. Confirm workflow | Supervisor questions and agreed assumptions | Unknown business rules are recorded as TBD, not guessed |
| 1. Project foundation | Flask app factory, configuration, database connection, migrations | App starts and test database initializes |
| 2. Roles and login | Employee, scoped Lead and Admin roles | Authorization tests pass |
| 3. Demo data and catalogue | Fictional customers, products, departments and users | Seed script creates repeatable data |
| 4. Order entry | Create draft, add items, validate and submit | Employee can create and submit an order |
| 5. Workflow engine | Explicit states, stages and transitions | Invalid transitions are rejected by tests |
| 6. Portal approvals | Lead queue and portal approve/reject | Only assigned leads can decide |
| 7. Email approval | Token service, confirmation page and email templates | Test email can be approved/rejected from phone |
| 8. Next department | Packaging stage and second email approval | First approval triggers correct next stage |
| 9. Reliability | Outbox worker, retries, idempotency, concurrency checks | Failure and duplicate tests pass |
| 10. Fulfilment and admin | Confirmed packing/shipping states, admin screens and logs | Role-appropriate pages and audit history work |
| 11. Hardening | Automated tests, security review, error handling and documentation | Demo acceptance checklist passes |
| 12. Demonstration | Seeded scenario and demo guide | Supervisor can follow the full process |

Avoid implementing AS/400 connectivity until the company has confirmed what access and interface are permitted.

---

## 19. Demo data and configuration

### 19.1 Example fictional users

| Name | Role | Scope |
|---|---|---|
| Demo Employee | Employee | Order entry |
| Demo Management Lead | Lead | First approval |
| Demo Packaging Lead | Lead | Packaging approval |
| Demo Administrator | Admin | Administration |

Use test-only email addresses/inboxes controlled by the project team. Do not use actual employee/customer addresses without permission.

### 19.2 Example fictional order

```text
Order: ORD-DEMO-0001
Customer: Example Wholesale Company
Entered by: Demo Employee

Items:
- Product A: 200 kg
- Product B: 50 drums
- Product C: 100 units

Status: PENDING_FIRST_APPROVAL
```

All names, products, quantities, prices and order references above are fictional.

### 19.3 Example `.env.example`

```dotenv
APP_ENV=development
SECRET_KEY=replace-with-a-long-random-development-secret
DATABASE_URL=sqlite:///instance/customer_orders.db
PUBLIC_BASE_URL=http://127.0.0.1:5000

MAIL_PROVIDER=console
MAIL_FROM_NAME=Customer Order Approval Demo
MAIL_FROM_ADDRESS=demo-sender@example.test

SMTP_HOST=
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=

APPROVAL_TOKEN_TTL_HOURS=48
TIMEZONE=Asia/Karachi
```

The values are examples only. Never commit a real `.env` file. For local testing, a console email provider can print a safe preview to the terminal. For phone testing, configure an approved reachable URL and email provider. Production must use HTTPS and company-managed secrets.

---

## 20. Documentation and handover deliverables

The repository should include:
- `README.md`: purpose, prerequisites, installation, configuration, run commands and test commands.
- `docs/architecture.md`: architecture and component responsibilities.
- `docs/workflow.md`: approved process, roles, stages and transition rules.
- `docs/database.md`: ERD, table definitions and key constraints.
- `docs/security.md`: authentication, authorization, token handling, audit and known limitations.
- `docs/demo-guide.md`: seeded demo accounts, scenario and step-by-step demonstration.
- `.env.example`: configuration template without real credentials.
- Database migrations: reproducible schema history.
- Seed script: repeatable dummy data.
- Automated tests: workflow and security behavior.

The handover should clearly state what is implemented, what is simulated, what remains unconfirmed and what would be required before production use.

---

## 21. Production-readiness boundary

The project should use sound engineering practices from the beginning, but the internship demonstration must not be represented as approved for production.

Before real deployment, Archroma IT and the relevant business owners would need to approve:
- The actual process and stage owners.
- Role assignments and identity verification.
- Whether email approval is permitted for the relevant order types and values.
- Corporate email integration and sender identity.
- Data classification, privacy, retention and audit requirements.
- Hosting, HTTPS, network access, monitoring and backups.
- Database operations and disaster recovery.
- AS/400 integration method, if required.
- Security testing and operational ownership.
- Support, incident handling and change management.

The application should be designed so these production controls can be added or integrated, but they must not be claimed as complete until the company has reviewed and verified them.

---

## 22. Final design principles

1. **One source of truth:** The database is authoritative for order status and decisions.
2. **One workflow service:** Portal and email approvals use the same business logic.
3. **Least privilege:** Employees create orders; leads decide only assigned stages; admins administer but do not automatically approve.
4. **No state-changing GET requests:** Email scanners must never accidentally approve or reject.
5. **Explicit state transitions:** Every stage has permitted next states.
6. **Audit every important action:** Preserve actor, stage, time, channel and reason.
7. **Reliable notifications:** Commit business state and outbox events together; retry email separately.
8. **No silent edits:** Changes to submitted orders must be controlled and auditable.
9. **Provider independence:** Email and future AS/400 integration belong behind replaceable adapters.
10. **Honest scope:** Dummy data is acceptable for the demo; fake business logic and untested security are not.
11. **Keep it understandable:** Prefer a modular monolith over unnecessary distributed infrastructure.
12. **Confirm before assuming:** Unverified company process details remain configurable/TBD.

**Working project name:** Customer Order Approval and Processing System.
