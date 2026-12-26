# Shared Relational Schema Baseline (`M1-04`)

> **Status:** Approved baseline aligned with [Silverline ServiceFlow — Database Design Documentation (v1.0)](../development/silverline-serviceflow-database-design.md) — approval confirmed by the project lead on 2026-12-27. See [migration 0001](../../backend/alembic/versions/README.md).
> **Engine:** PostgreSQL 17 · **Database:** `silverline_serviceflow` · **Schema:** `public` · **Migrations:** Alembic (coordinated by `M1`)

This document is the concise shared contract for `M1`–`M6` before writing SQLAlchemy models (`backend/app/models/`) and Alembic baseline migrations (`M1-05`). For full column-by-column descriptions, ER diagrams, normalization, views, and security rules, see [silverline-serviceflow-database-design.md](../development/silverline-serviceflow-database-design.md).

---

## 1. Global Conventions

- **Naming:** `snake_case`, singular table names. Use `app_user` instead of reserved word `user`.
- **Primary keys:** `UUID DEFAULT gen_random_uuid()` named `<entity>_id` (e.g., `customer_id`, `job_id`, `part_id`, `user_id`). Composite PKs on `technician_skill`, `stock_balance`, and `user_role`.
- **Foreign keys:** Match the referenced primary key name (e.g., `customer_id`, `job_id`, `request_id`). Default delete behavior: `RESTRICT` / `NO ACTION` for business history.
- **Data types:** `TIMESTAMPTZ` (UTC, `_at` suffix), `DATE`, `TIME`, `NUMERIC(12,2)` for money, `NUMERIC(12,3)` for quantities, `JSONB` / `INET` in `audit_log`. Never use `FLOAT`/`REAL` for money or stock.
- **Constraints:** `pk_`, `fk_`, `uq_`, `ck_`, `idx_`. Prefer `VARCHAR` + `CHECK` constraints during early refinement rather than PostgreSQL `ENUM` types.
- **Standard roles (exactly three):** `MANAGER` (Owner / Manager), `TECHNICIAN` (mobile repair & DTV/4G field via skills), `FRONT_DESK` (Front Desk Staff).
- **Internal-only scope:** `customer` stores internal staff-recorded contact details only (no login/password columns).

---

## 2. Complete 29-Table Baseline

### Security & Access (`M3`)
| # | Table | PK | Key FKs / Constraints |
|---:|---|---|---|
| 26 | `app_user` | `user_id` | `email` (CI unique), `username` (CI unique), `password_hash`, `is_active DEFAULT TRUE`, `created_at`, `last_login_at` |
| 27 | `role` | `role_id` | `role_name` UNIQUE (`MANAGER`, `TECHNICIAN`, `FRONT_DESK`), `description` |
| 28 | `user_role` | `(user_id, role_id)` | FK `app_user.user_id`, FK `role.role_id`, `assigned_at` |
| 29 | `audit_log` | `audit_log_id` | `actor_user_id` nullable FK `app_user`, `action_type`, `entity_type`, polymorphic `entity_id`, `old_values JSONB`, `new_values JSONB`, `ip_address INET`, `created_at` |

### Customer, Service Intake & Jobs (`M4`)
| # | Table | PK | Key FKs / Constraints |
|---:|---|---|---|
| 1 | `customer` | `customer_id` | `customer_code` UK, `full_name`, `phone_primary`, `phone_secondary`, `email`, `address_line`, `city`, `created_at`, `updated_at` |
| 2 | `device` | `device_id` | FK `customer_id`, `device_type`, `brand`, `model`, `serial_imei` UK when non-null, `notes`, `created_at` |
| 3 | `service_request` | `request_id` | `request_number` UK, FK `customer_id`, nullable FK `device_id`, FK `created_by_user_id`, `service_category`, `request_channel`, `reported_issue`, `service_address`, `requested_at`, `request_status` |
| 4 | `service_job` | `job_id` | `job_number` UK, FK `request_id` (1:M from request), FK `created_by_user_id`, `job_type`, `service_mode`, `priority`, `current_status`, `estimated_cost >= 0`, `final_cost >= 0`, `received_at`, `target_completion_at`, `completed_at`, `notes` |
| 5 | `job_status_history` | `history_id` | FK `job_id`, FK `changed_by_user_id`, `previous_status` nullable, `new_status`, `change_note`, `changed_at` |
| 6 | `diagnosis` | `diagnosis_id` | FK `job_id`, FK `technician_id`, `findings`, `recommended_action`, `work_performed`, `notes`, `diagnosed_at` |

### Workforce & Scheduling (`M5`)
| # | Table | PK | Key FKs / Constraints |
|---:|---|---|---|
| 7 | `technician` | `technician_id` | FK `user_id` UK, `employee_code` UK, `employment_status`, `joined_at` |
| 8 | `technician_assignment` | `assignment_id` | FK `job_id`, FK `technician_id`, FK `assigned_by_user_id`, `assignment_role` (`PRIMARY`/`ASSISTANT`), `assignment_status`, `assigned_at`, `unassigned_at`; partial UK on active `(job_id, technician_id)` |
| 9 | `technician_availability` | `availability_id` | FK `technician_id`, `day_of_week` (0–6, 0=Mon), `start_time < end_time`, `effective_from`, `effective_to` |
| 10 | `skill` | `skill_id` | `skill_name` UK, `description` |
| 11 | `technician_skill` | `(technician_id, skill_id)` | FK `technician_id`, FK `skill_id`, `proficiency_level` |
| 12 | `appointment` | `appointment_id` | FK `job_id`, FK `technician_id`, FK `scheduled_by_user_id`, `scheduled_start < scheduled_end`, `actual_start`, `actual_end`, `visit_status`, `customer_confirmation_status`, `outcome_notes` |

### Parts & Inventory Accountability (`M6`)
| # | Table | PK | Key FKs / Constraints |
|---:|---|---|---|
| 13 | `part` | `part_id` | `sku` UK, `part_name`, `description`, `unit_of_measure`, `reorder_level >= 0`, `is_active DEFAULT TRUE`, `created_at` |
| 14 | `stock_location` | `stock_location_id` | nullable FK `technician_id`, `location_name`, `location_type` (`SHOP`, `TECHNICIAN_CUSTODY`), `is_active`; partial UK: 1 active custody location per technician |
| 15 | `stock_balance` | `(part_id, stock_location_id)` | FK `part_id`, FK `stock_location_id`, `quantity_on_hand >= 0 DEFAULT 0`, `updated_at` |
| 16 | `part_request` | `part_request_id` | FK `job_id`, FK `requested_by_technician_id`, nullable FK `reviewed_by_user_id`, `request_status`, `requested_at`, `reviewed_at`, `review_note` |
| 17 | `part_request_item` | `request_item_id` | FK `part_request_id`, FK `part_id`, `requested_quantity > 0`, `0 <= approved_quantity <= requested_quantity`, `item_status`, `notes`; UK `(part_request_id, part_id)` |
| 18 | `part_issue` | `part_issue_id` | FK `part_request_id`, FK `issued_to_technician_id`, FK `source_location_id`, FK `destination_location_id`, FK `issued_by_user_id`, `issued_at`, `notes` |
| 19 | `part_issue_item` | `issue_item_id` | FK `part_issue_id`, FK `request_item_id`, `issued_quantity > 0`; UK `(part_issue_id, request_item_id)` |
| 20 | `part_consumption` | `consumption_id` | FK `issue_item_id`, FK `consumed_by_technician_id`, FK `recorded_by_user_id`, `consumed_quantity > 0`, `consumed_at`, `notes` |
| 21 | `part_return` | `part_return_id` | FK `part_issue_id`, FK `returned_by_technician_id`, FK `received_by_user_id`, `returned_at`, `notes` |
| 22 | `part_return_item` | `return_item_id` | FK `part_return_id`, FK `issue_item_id`, `returned_quantity > 0`, `item_condition` (`GOOD`, `DAMAGED`, `DEFECTIVE`), `notes` |
| 23 | `stock_movement` | `movement_id` | FK `part_id`, nullable `from_location_id`/`to_location_id`/`related_job_id`/`issue_item_id`/`consumption_id`/`return_item_id`, FK `performed_by_user_id`, `movement_type`, `quantity > 0`, `reference_note`, `created_at` (append-only) |

### Service History & Finance (`M5`)
| # | Table | PK | Key FKs / Constraints |
|---:|---|---|---|
| 24 | `warranty` | `warranty_id` | nullable FK `device_id`, nullable FK `service_job_id` (`CHECK` at least one NOT NULL), `warranty_type`, `warranty_start <= warranty_end`, `terms`, `warranty_status`, `created_at` |
| 25 | `payment` | `payment_id` | FK `job_id`, FK `received_by_user_id`, `amount > 0`, `payment_method`, `payment_status`, `transaction_reference`, `paid_at`, `created_at` |

---

## 3. Core Domain Values (Keep Identical in DB, API & UI)

- `role.role_name`: `MANAGER`, `TECHNICIAN`, `FRONT_DESK`
- `service_request.service_category` & `service_job.job_type`: `MOBILE_REPAIR`, `DTV_INSTALLATION`, `DTV_REPAIR`, `FOUR_G_INSTALLATION`, `FOUR_G_REPAIR`, `OTHER`
- `service_request.request_channel`: `WALK_IN`, `PHONE`, `OTHER`
- `service_request.request_status`: `NEW`, `UNDER_REVIEW`, `CONVERTED`, `CANCELLED`, `REJECTED`
- `service_job.service_mode`: `IN_STORE`, `ON_SITE`
- `service_job.priority`: `LOW`, `NORMAL`, `HIGH`, `URGENT`
- `service_job.current_status`: `CREATED`, `AWAITING_CUSTOMER_APPROVAL`, `APPROVED`, `ASSIGNED`, `IN_PROGRESS`, `ON_HOLD`, `COMPLETED`, `CANCELLED`, `CLOSED`
- `technician.employment_status`: `ACTIVE`, `INACTIVE`, `ON_LEAVE`
- `technician_assignment.assignment_role`: `PRIMARY`, `ASSISTANT`
- `technician_assignment.assignment_status`: `ACTIVE`, `COMPLETED`, `CANCELLED`
- `technician_skill.proficiency_level`: `BEGINNER`, `INTERMEDIATE`, `ADVANCED`, `EXPERT`
- `appointment.visit_status`: `SCHEDULED`, `CONFIRMED`, `IN_PROGRESS`, `COMPLETED`, `CANCELLED`, `MISSED`
- `appointment.customer_confirmation_status`: `PENDING`, `CONFIRMED`, `DECLINED`, `NOT_REQUIRED`
- `stock_location.location_type`: `SHOP`, `TECHNICIAN_CUSTODY` (add `DAMAGED_HOLD` if confirmed)
- `part_request.request_status`: `PENDING`, `APPROVED`, `PARTIALLY_APPROVED`, `REJECTED`, `CANCELLED`
- `part_request_item.item_status`: `PENDING`, `APPROVED`, `PARTIALLY_APPROVED`, `REJECTED`
- `part_return_item.item_condition`: `GOOD`, `DAMAGED`, `DEFECTIVE`
- `stock_movement.movement_type`: `RECEIPT`, `ISSUE`, `CONSUMPTION`, `RETURN`, `TRANSFER`, `DAMAGE`, `ADJUSTMENT`
- `warranty.warranty_type`: `DEVICE`, `REPAIR`, `SERVICE` · `warranty_status`: `ACTIVE`, `EXPIRED`, `VOID`, `CLAIMED`
- `payment.payment_method`: `CASH`, `CARD`, `BANK_TRANSFER`, `OTHER` · `payment_status`: `PENDING`, `COMPLETED`, `FAILED`, `REFUNDED`, `VOID`

---

## 4. Critical Partial / Case-Insensitive Indexes

- `uq_active_job_technician` on `technician_assignment (job_id, technician_id) WHERE assignment_status = 'ACTIVE'`
- `uq_active_technician_custody_location` on `stock_location (technician_id) WHERE location_type = 'TECHNICIAN_CUSTODY' AND is_active = TRUE`
- `uq_app_user_email_ci` on `app_user (lower(email))`
- `uq_app_user_username_ci` on `app_user (lower(username))`

*(Full index plan and `EXPLAIN (ANALYZE, BUFFERS)` notes: Section 12 of the database design doc.)*

---

## 5. Key Integrity & Transactional Rules (`BR-001`–`BR-032`)

- **Request/device consistency (`BR-003`):** Selected `device_id` must belong to `service_request.customer_id`.
- **Job status history (`BR-007`):** Every status change creates one `job_status_history` row (pick one authoritative mechanism: service transaction or DB trigger — avoid duplicates).
- **Atomic stock ledger (`BR-013`, `BR-016`, `BR-019`, `BR-023`, `BR-024`):** Lock rows (`SELECT ... FOR UPDATE`), verify `remaining_approved = approved - total_issued` and `outstanding = issued - consumed - returned >= 0`, update `stock_balance` and insert `stock_movement` in one transaction.
- **No self-approval (`BR-030`):** A technician cannot approve their own `part_request`.
- **Append-only history (`BR-032`):** `stock_movement` and `audit_log` are append-only for normal application users.

---

## 6. Open Stakeholder Decisions (`SD-001`–`SD-015`)

All 15 open decisions are tracked verbatim in **Section 20** of [silverline-serviceflow-database-design.md](../development/silverline-serviceflow-database-design.md) (`SD-001` nullable device through `SD-015` multiple shop branches). The approved baseline uses the documented defaults. Record individual decisions and dates here when supplied. Changes after revision 0001 require a new migration.

---

## 7. Sign-Off Record

- [x] **M1** — Team Lead / Database Baseline
- [x] **M3** — `app_user`, `role`, `user_role`, `audit_log`, RBAC (`MANAGER`, `TECHNICIAN`, `FRONT_DESK`)
- [x] **M4** — `customer`, `device`, `service_request`, `service_job`, `job_status_history`, `diagnosis`
- [x] **M5** — `technician`, `technician_assignment`, `technician_availability`, `skill`, `technician_skill`, `appointment`, `warranty`, `payment`
- [x] **M6** — `part`, `stock_location`, `stock_balance`, `part_request*`, `part_issue*`, `part_consumption`, `part_return*`, `stock_movement`
