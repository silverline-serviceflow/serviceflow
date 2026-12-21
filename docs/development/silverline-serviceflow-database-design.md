# Silverline ServiceFlow — Database Design Documentation

| Document item | Details |
|---|---|
| Project | Silverline ServiceFlow: Integrated Repair, Field Service and Parts Accountability Management System |
| Module | CS304.3 – Advanced Database Management Systems |
| Document | Database Design Documentation |
| Database platform | PostgreSQL 17 |
| Application backend | Python + FastAPI |
| ORM / migrations | SQLAlchemy 2.x + Alembic |
| Development database environment | Docker / Docker Compose |
| Design version | 1.0 – Proposed baseline |
| Prepared date | 21 December 2026 |
| Status | For team review and stakeholder validation |

> **Design status:** This document turns the agreed logical ER model into a relational database design. It is a proposed implementation baseline, not evidence that the business rules have already been confirmed by Silverline. Items marked **Confirm with stakeholder** must be checked with the owner or relevant staff before the schema is frozen.

---

## 1. Introduction

### 1.1 Purpose

This document describes the proposed database design for Silverline ServiceFlow. It defines the database entities, attributes, data types, primary keys, foreign keys, relationship cardinalities, integrity constraints, indexes, transaction requirements, security controls and planned advanced PostgreSQL features.

The database is intended to provide a centralized, consistent and auditable source of information for Silverline's in-store mobile-phone repairs and off-site DTV/4G installation and repair services.

### 1.2 Project scope supported by the database

The database supports:

- Customer, device and technician records.
- Service request registration and tracking.
- Job cards, diagnosis, assignments and status history.
- Customer-site appointments.
- Parts requests, approvals, issues, consumption, returns and reconciliation.
- Shop stock and technician-custody stock locations.
- Warranty and service history.
- Service payment records.
- User accounts, three application roles and audit history.
- Operational reporting and database-level integrity controls.

The database is **not** intended to replace Silverline's complete retail POS, accounting or payroll database. Supplier-platform integration, payment-gateway integration, live GPS tracking, automated fault diagnosis and AI-based assignment are outside the current project scope.

### 1.3 Database objectives

1. Maintain normalized and consistent records for service operations.
2. Enforce relationships using primary keys, foreign keys and constraints.
3. Maintain an auditable history of job status changes and stock movements.
4. Ensure parts issue, consumption, return and stock updates are processed atomically.
5. Prevent invalid or concurrent operations from creating inconsistent stock balances.
6. Provide useful indexes, views and reports for operational queries.
7. Demonstrate advanced database concepts required by the ADBMS module.

---

## 2. Database architecture and responsibility

The browser must not connect directly to PostgreSQL. Next.js communicates with the FastAPI backend through REST APIs. FastAPI authenticates and authorizes users, validates business operations, and accesses PostgreSQL using SQLAlchemy and controlled SQL/functions.

```mermaid
flowchart TB
    U[Manager / Technician / Front Desk Staff]
    FE[Next.js + TypeScript]
    API[Python FastAPI]
    S[Service and Repository Layers]
    DB[(PostgreSQL 17)]
    U --> FE
    FE <-->|HTTPS / REST / JSON| API
    API --> S
    S <-->|SQLAlchemy / SQL / Transactions| DB
```

### 2.1 Technology decisions

| Concern | Selected technology | Database-related responsibility |
|---|---|---|
| Database | PostgreSQL 17 | Relational storage, constraints, transactions, procedures, triggers, views and indexes |
| Backend | Python + FastAPI | Application validation, authorization and transaction orchestration |
| ORM | SQLAlchemy 2.x | Mapping database tables to Python models and executing normal data operations |
| Migrations | Alembic | Versioning and applying schema changes consistently |
| Frontend | Next.js + React + TypeScript | User interface; no direct database access |
| Local database environment | Docker Compose | Reproducible PostgreSQL development environment |
| Version control | Git + GitHub | Shared schema, migration and source-code history |

### 2.2 Database access rule

Only the backend service and authorized database administration tools may connect to PostgreSQL. Browser-side code must never contain database credentials or connect directly to the database.

---

## 3. User roles and database representation

The application has three standard roles:

| Role code | Display name | General responsibility |
|---|---|---|
| `MANAGER` | Owner / Manager | Overall control, technician assignment, parts approval, user administration and management reports |
| `TECHNICIAN` | Technician | Assigned repair and field work, diagnosis, job updates, parts requests, consumption and returns |
| `FRONT_DESK` | Front Desk Staff | Customer and device registration, service request registration, coordination and service payment recording where authorized |

The roles are stored in `ROLE`. `USER_ROLE` connects users to roles. `TECHNICIAN` stores additional employment information for a user who has a technician profile.

**Role model decision:** `USER_ROLE` permits more than one role to be assigned to a user. If Silverline decides that each user must have exactly one role, the application should enforce that rule or the schema can later be simplified by moving `role_id` into `USER`. The current design keeps the more flexible many-to-many structure.

**Technician types:** Mobile repair technicians and DTV/4G field technicians share the `TECHNICIAN` role. Their service capabilities are represented through `SKILL` and `TECHNICIAN_SKILL`, not separate security roles.

---

## 4. Entity overview

The proposed logical model contains **29 tables**.

| No. | Table | Area | Purpose |
|---:|---|---|---|
| 1 | `customer` | Customer | Customer identity and contact details |
| 2 | `device` | Customer | Devices registered to customers |
| 3 | `service_request` | Service | Original customer service request |
| 4 | `service_job` | Service | Operational job card created from a request |
| 5 | `job_status_history` | Service | Timestamped job status transitions |
| 6 | `diagnosis` | Service | Technician findings and work performed |
| 7 | `technician` | Workforce | Technician employment profile |
| 8 | `technician_assignment` | Workforce | Technician-to-job assignments |
| 9 | `technician_availability` | Workforce | Regular working availability windows |
| 10 | `skill` | Workforce | Reusable skill catalogue |
| 11 | `technician_skill` | Workforce | Technician-to-skill junction table |
| 12 | `appointment` | Scheduling | Customer-site or service appointment records |
| 13 | `part` | Inventory | Part catalogue |
| 14 | `stock_location` | Inventory | Shop and technician-custody locations |
| 15 | `stock_balance` | Inventory | Current quantity for each part at each location |
| 16 | `part_request` | Parts accountability | Header for a technician's request for parts |
| 17 | `part_request_item` | Parts accountability | Individual parts and quantities requested |
| 18 | `part_issue` | Parts accountability | Header for approved parts issued to a technician |
| 19 | `part_issue_item` | Parts accountability | Individual issued part lines and quantities |
| 20 | `part_consumption` | Parts accountability | Quantities consumed during a job |
| 21 | `part_return` | Parts accountability | Header for unused or damaged parts returned |
| 22 | `part_return_item` | Parts accountability | Individual returned part lines and conditions |
| 23 | `stock_movement` | Inventory | Immutable-style ledger of inventory movements |
| 24 | `warranty` | Service history | Warranty coverage records |
| 25 | `payment` | Finance | Service-job payment records |
| 26 | `app_user` | Security | Application user accounts |
| 27 | `role` | Security | Application role catalogue |
| 28 | `user_role` | Security | User-to-role junction table |
| 29 | `audit_log` | Security / Audit | Record of important system actions |

> The logical ER diagram may use `USER` as the entity name. In PostgreSQL implementation, this document uses **`app_user`** to avoid confusion with SQL's `USER` keyword and built-in session identity functions. The logical entity is unchanged.

---

## 5. Naming conventions and common data types

### 5.1 Naming conventions

- Use `snake_case` for table and column names.
- Use singular table names, for example `customer`, `service_job` and `part_issue`.
- Primary keys use `<entity>_id`, for example `customer_id`.
- Foreign keys use the referenced entity's primary-key name.
- Boolean columns start with `is_` where practical.
- Timestamps use the `_at` suffix.
- Use explicit constraint and index names, for example `fk_device_customer` and `idx_service_job_status`.

### 5.2 Common data types

| Data type | Intended use |
|---|---|
| `UUID` | Primary and foreign keys |
| `VARCHAR(n)` | Bounded labels, names, codes, telephone values and statuses |
| `TEXT` | Notes, descriptions and free-text findings |
| `DATE` | Calendar dates such as warranty dates and joining dates |
| `TIME` | Regular daily availability times |
| `TIMESTAMPTZ` | Event timestamps stored with time-zone awareness |
| `BOOLEAN` | True/false flags |
| `SMALLINT` | Day-of-week values |
| `NUMERIC(12,2)` | Money values such as estimated cost, final cost and payments |
| `NUMERIC(12,3)` | Part quantities where fractional units may be required |
| `JSONB` | Structured before/after values in audit records |
| `INET` | IP address in audit records |

**Important:** Use `NUMERIC`, not `REAL` or `DOUBLE PRECISION`, for money and inventory quantities where exact decimal arithmetic is required. The quantity scale can be changed if Silverline confirms that every part is counted only as whole units.

### 5.3 Common column defaults

- UUID primary keys should normally use `DEFAULT gen_random_uuid()`.
- Creation timestamps should normally use `DEFAULT CURRENT_TIMESTAMP`.
- Boolean flags should have explicit defaults where the business meaning is clear.
- `updated_at` should be maintained by application code or a shared database trigger.

---

## 6. Relational schema and data dictionary

In the tables below, **PK** means primary key, **FK** means foreign key, **UK** means unique key, and **NN** means `NOT NULL`. Unless stated otherwise, UUID primary keys are generated by PostgreSQL using `gen_random_uuid()`.

### 6.1 `customer`

Stores customer identity and contact information.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `customer_id` | UUID | No | PK | Unique customer identifier |
| `customer_code` | VARCHAR(20) | No | UK | Human-readable customer reference |
| `full_name` | VARCHAR(150) | No | NN | Customer's name |
| `phone_primary` | VARCHAR(20) | No | NN | Main contact number; kept as text to preserve leading zero and country code |
| `phone_secondary` | VARCHAR(20) | Yes | — | Optional alternate contact number |
| `email` | VARCHAR(254) | Yes | — | Optional email address |
| `address_line` | VARCHAR(255) | Yes | — | Customer address |
| `city` | VARCHAR(100) | Yes | — | Customer city or town |
| `created_at` | TIMESTAMPTZ | No | Default current timestamp | Record creation time |
| `updated_at` | TIMESTAMPTZ | No | Default current timestamp | Last update time |

**Relationships:** One customer can own many devices and submit many service requests.

### 6.2 `device`

Stores a customer's mobile phone or other device that is relevant to a service job.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `device_id` | UUID | No | PK | Unique device identifier |
| `customer_id` | UUID | No | FK → `customer.customer_id` | Device owner |
| `device_type` | VARCHAR(50) | No | NN | Device category, such as mobile phone or router |
| `brand` | VARCHAR(80) | Yes | — | Device brand |
| `model` | VARCHAR(100) | Yes | — | Device model |
| `serial_imei` | VARCHAR(100) | Yes | UK when supplied | Serial number or IMEI; multiple NULL values are allowed |
| `notes` | TEXT | Yes | — | Additional device notes |
| `created_at` | TIMESTAMPTZ | No | Default current timestamp | Record creation time |

**Relationships:** Each device belongs to one customer. A device can be referenced by multiple service requests over time.

**Integrity note:** The backend must verify that a device selected for a service request belongs to the same customer selected for that request. A composite foreign key can be added if strict database enforcement is required.

### 6.3 `service_request`

Captures the original request from a customer before or while operational jobs are created.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `request_id` | UUID | No | PK | Unique request identifier |
| `request_number` | VARCHAR(30) | No | UK | Human-readable request number |
| `customer_id` | UUID | No | FK → `customer.customer_id` | Customer who submitted the request |
| `device_id` | UUID | Yes | FK → `device.device_id` | Related device, where applicable |
| `created_by_user_id` | UUID | No | FK → `app_user.user_id` | User who registered the request |
| `service_category` | VARCHAR(40) | No | CHECK | Category, e.g. mobile repair, DTV installation or 4G repair |
| `request_channel` | VARCHAR(20) | No | CHECK | How the request was received, e.g. walk-in or phone |
| `reported_issue` | TEXT | No | NN | Customer's reported issue or requested service |
| `service_address` | TEXT | Yes | — | Customer-site address for field service |
| `requested_at` | TIMESTAMPTZ | No | Default current timestamp | Request registration time |
| `request_status` | VARCHAR(25) | No | CHECK | Current request status |

**Relationships:** A customer can submit many requests. A request can generate one or more service jobs. A request may optionally be associated with a device.

### 6.4 `service_job`

Represents the operational job card. It links service work to the original request.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `job_id` | UUID | No | PK | Unique service-job identifier |
| `job_number` | VARCHAR(30) | No | UK | Human-readable job-card number |
| `request_id` | UUID | No | FK → `service_request.request_id` | Source service request |
| `created_by_user_id` | UUID | No | FK → `app_user.user_id` | User who created the job card |
| `job_type` | VARCHAR(40) | No | CHECK | Specific type of work |
| `service_mode` | VARCHAR(20) | No | CHECK | `IN_STORE` or `ON_SITE` |
| `priority` | VARCHAR(15) | No | CHECK | Job priority |
| `current_status` | VARCHAR(30) | No | CHECK | Current lifecycle status |
| `estimated_cost` | NUMERIC(12,2) | Yes | CHECK >= 0 | Estimate given for the job |
| `final_cost` | NUMERIC(12,2) | Yes | CHECK >= 0 | Final service charge |
| `received_at` | TIMESTAMPTZ | No | Default current timestamp | Time job was received or created |
| `target_completion_at` | TIMESTAMPTZ | Yes | CHECK when supplied | Target completion timestamp |
| `completed_at` | TIMESTAMPTZ | Yes | — | Actual completion timestamp |
| `notes` | TEXT | Yes | — | Additional job notes |

**Relationships:** Each job belongs to one request. A job can have many assignments, appointments, diagnoses, parts requests, stock movements, payments and status-history records.

### 6.5 `job_status_history`

Stores each job status transition. It must not be replaced by merely overwriting `service_job.current_status`.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `history_id` | UUID | No | PK | Unique history record |
| `job_id` | UUID | No | FK → `service_job.job_id` | Related job |
| `changed_by_user_id` | UUID | No | FK → `app_user.user_id` | User who changed the status |
| `previous_status` | VARCHAR(30) | Yes | — | Previous status; NULL for initial status |
| `new_status` | VARCHAR(30) | No | NN | New status |
| `change_note` | TEXT | Yes | — | Reason or note for the transition |
| `changed_at` | TIMESTAMPTZ | No | Default current timestamp | Time of transition |

### 6.6 `diagnosis`

Records technician findings, recommendations and work performed.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `diagnosis_id` | UUID | No | PK | Unique diagnosis record |
| `job_id` | UUID | No | FK → `service_job.job_id` | Related job |
| `technician_id` | UUID | No | FK → `technician.technician_id` | Technician who performed diagnosis |
| `findings` | TEXT | No | NN | Findings from inspection or diagnosis |
| `recommended_action` | TEXT | Yes | — | Recommended repair or service action |
| `work_performed` | TEXT | Yes | — | Work completed during this activity |
| `notes` | TEXT | Yes | — | Additional notes |
| `diagnosed_at` | TIMESTAMPTZ | No | Default current timestamp | Diagnosis time |

A job may have multiple diagnosis records if reassessment or additional work is required.

### 6.7 `technician`

Stores technician-specific information for an application user.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `technician_id` | UUID | No | PK | Unique technician identifier |
| `user_id` | UUID | No | FK → `app_user.user_id`, UK | User account linked to the technician |
| `employee_code` | VARCHAR(20) | No | UK | Technician employee reference |
| `employment_status` | VARCHAR(20) | No | CHECK | Employment status |
| `joined_at` | DATE | Yes | — | Joining date |

The unique `user_id` ensures that one application user has at most one technician profile.

### 6.8 `technician_assignment`

Implements the many-to-many relationship between technicians and service jobs, while retaining assignment history.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `assignment_id` | UUID | No | PK | Unique assignment identifier |
| `job_id` | UUID | No | FK → `service_job.job_id` | Job being assigned |
| `technician_id` | UUID | No | FK → `technician.technician_id` | Assigned technician |
| `assigned_by_user_id` | UUID | No | FK → `app_user.user_id` | Manager or authorized user making assignment |
| `assignment_role` | VARCHAR(20) | No | CHECK | `PRIMARY` or `ASSISTANT` |
| `assignment_status` | VARCHAR(20) | No | CHECK | Assignment state |
| `assigned_at` | TIMESTAMPTZ | No | Default current timestamp | Assignment time |
| `unassigned_at` | TIMESTAMPTZ | Yes | CHECK when supplied | Time assignment ended |

A partial unique index should prevent the same technician from having duplicate active assignments to the same job. Historical inactive assignments remain available.

### 6.9 `technician_availability`

Stores recurring availability windows for scheduling. It is not a live GPS or attendance system.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `availability_id` | UUID | No | PK | Unique availability record |
| `technician_id` | UUID | No | FK → `technician.technician_id` | Technician |
| `day_of_week` | SMALLINT | No | CHECK 0–6 | Day of week; define 0 as Monday in application documentation |
| `start_time` | TIME | No | CHECK | Availability start time |
| `end_time` | TIME | No | CHECK start < end | Availability end time |
| `effective_from` | DATE | No | NN | First date this availability applies |
| `effective_to` | DATE | Yes | CHECK when supplied | Last date this availability applies |

Overlapping availability windows for the same technician should be prevented through application validation or an appropriate PostgreSQL exclusion constraint.

### 6.10 `skill`

Master catalogue of technician capabilities.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `skill_id` | UUID | No | PK | Unique skill identifier |
| `skill_name` | VARCHAR(100) | No | UK | Skill name, e.g. Mobile Repair or DTV Installation |
| `description` | TEXT | Yes | — | Skill details |

### 6.11 `technician_skill`

Junction table implementing the many-to-many relationship between technicians and skills.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `technician_id` | UUID | No | PK part; FK → `technician.technician_id` | Technician |
| `skill_id` | UUID | No | PK part; FK → `skill.skill_id` | Skill |
| `proficiency_level` | VARCHAR(20) | No | CHECK | Skill proficiency |

Composite primary key: (`technician_id`, `skill_id`).

### 6.12 `appointment`

Records scheduled customer-site visits or other service appointments.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `appointment_id` | UUID | No | PK | Unique appointment identifier |
| `job_id` | UUID | No | FK → `service_job.job_id` | Related job |
| `technician_id` | UUID | No | FK → `technician.technician_id` | Technician expected to attend |
| `scheduled_by_user_id` | UUID | No | FK → `app_user.user_id` | User scheduling the appointment |
| `scheduled_start` | TIMESTAMPTZ | No | NN | Scheduled start |
| `scheduled_end` | TIMESTAMPTZ | No | CHECK > start | Scheduled end |
| `actual_start` | TIMESTAMPTZ | Yes | — | Actual start |
| `actual_end` | TIMESTAMPTZ | Yes | CHECK when supplied | Actual end |
| `visit_status` | VARCHAR(20) | No | CHECK | Appointment state |
| `customer_confirmation_status` | VARCHAR(20) | No | CHECK | Customer confirmation state |
| `outcome_notes` | TEXT | Yes | — | Visit outcome or reason for cancellation |

The application must check that the technician is assigned to the job and is not already committed to an overlapping appointment. For stronger database enforcement, introduce an assignment reference or a time-range exclusion constraint after the scheduling requirements are confirmed.

### 6.13 `part`

Master catalogue of parts and materials used for service work.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `part_id` | UUID | No | PK | Unique part identifier |
| `sku` | VARCHAR(40) | No | UK | Stock keeping code |
| `part_name` | VARCHAR(150) | No | NN | Part name |
| `description` | TEXT | Yes | — | Part details |
| `unit_of_measure` | VARCHAR(20) | No | NN | Unit, e.g. EACH, METER or PACK |
| `reorder_level` | NUMERIC(12,3) | No | CHECK >= 0 | Threshold for replenishment reporting |
| `is_active` | BOOLEAN | No | Default TRUE | Whether the part is available for new operations |
| `created_at` | TIMESTAMPTZ | No | Default current timestamp | Creation time |

### 6.14 `stock_location`

Represents the shop stock location or a controlled location representing parts in a technician's custody.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `stock_location_id` | UUID | No | PK | Unique location identifier |
| `technician_id` | UUID | Yes | FK → `technician.technician_id` | Set for technician-custody locations |
| `location_name` | VARCHAR(100) | No | NN | Display name |
| `location_type` | VARCHAR(25) | No | CHECK | `SHOP` or `TECHNICIAN_CUSTODY` (additional types only if required) |
| `is_active` | BOOLEAN | No | Default TRUE | Whether the location is active |

Rule: a `TECHNICIAN_CUSTODY` location must have a `technician_id`; a `SHOP` location must not have one. Use a partial unique index to allow at most one active custody location per technician.

### 6.15 `stock_balance`

Stores the current quantity of each part at each stock location. It is an operational balance table, not the historical ledger.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `part_id` | UUID | No | PK part; FK → `part.part_id` | Part being held |
| `stock_location_id` | UUID | No | PK part; FK → `stock_location.stock_location_id` | Location holding the part |
| `quantity_on_hand` | NUMERIC(12,3) | No | CHECK >= 0; default 0 | Current quantity at this location |
| `updated_at` | TIMESTAMPTZ | No | Default current timestamp | Last balance update |

Composite primary key: (`part_id`, `stock_location_id`). Balance changes must occur in the same database transaction as the corresponding `stock_movement` entry.

### 6.16 `part_request`

Header record for a technician's request for parts against a particular service job.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `part_request_id` | UUID | No | PK | Unique request identifier |
| `job_id` | UUID | No | FK → `service_job.job_id` | Job requiring parts |
| `requested_by_technician_id` | UUID | No | FK → `technician.technician_id` | Technician requesting parts |
| `reviewed_by_user_id` | UUID | Yes | FK → `app_user.user_id` | Manager or authorized reviewer |
| `request_status` | VARCHAR(20) | No | CHECK | Request approval state |
| `requested_at` | TIMESTAMPTZ | No | Default current timestamp | Request time |
| `reviewed_at` | TIMESTAMPTZ | Yes | — | Review time |
| `review_note` | TEXT | Yes | — | Approval/rejection explanation |

### 6.17 `part_request_item`

Stores each part and quantity included in a part request.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `request_item_id` | UUID | No | PK | Unique request-line identifier |
| `part_request_id` | UUID | No | FK → `part_request.part_request_id` | Parent request |
| `part_id` | UUID | No | FK → `part.part_id` | Requested part |
| `requested_quantity` | NUMERIC(12,3) | No | CHECK > 0 | Quantity requested |
| `approved_quantity` | NUMERIC(12,3) | No | CHECK 0 <= approved <= requested; default 0 | Quantity approved |
| `item_status` | VARCHAR(20) | No | CHECK | Line-level approval state |
| `notes` | TEXT | Yes | — | Item-specific note |

Recommended unique constraint: (`part_request_id`, `part_id`) if the same part should appear only once per request.

### 6.18 `part_issue`

Header record for parts physically issued from one location to a technician-custody location.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `part_issue_id` | UUID | No | PK | Unique issue identifier |
| `part_request_id` | UUID | No | FK → `part_request.part_request_id` | Approved request being fulfilled |
| `issued_to_technician_id` | UUID | No | FK → `technician.technician_id` | Technician receiving parts |
| `source_location_id` | UUID | No | FK → `stock_location.stock_location_id` | Location from which stock is issued |
| `destination_location_id` | UUID | No | FK → `stock_location.stock_location_id` | Technician-custody destination |
| `issued_by_user_id` | UUID | No | FK → `app_user.user_id` | Authorized user issuing the parts |
| `issued_at` | TIMESTAMPTZ | No | Default current timestamp | Issue time |
| `notes` | TEXT | Yes | — | Additional issue note |

A part request can be fulfilled through multiple issue records, for example where only some approved stock is available initially.

### 6.19 `part_issue_item`

Stores individual part lines issued under an issue header.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `issue_item_id` | UUID | No | PK | Unique issue-line identifier |
| `part_issue_id` | UUID | No | FK → `part_issue.part_issue_id` | Parent issue |
| `request_item_id` | UUID | No | FK → `part_request_item.request_item_id` | Approved request line being fulfilled |
| `issued_quantity` | NUMERIC(12,3) | No | CHECK > 0 | Quantity issued |

Recommended unique constraint: (`part_issue_id`, `request_item_id`). The transaction must verify cumulative issued quantity does not exceed the approved quantity for the request item.

### 6.20 `part_consumption`

Records the quantity of an issued part consumed during the job.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `consumption_id` | UUID | No | PK | Unique consumption record |
| `issue_item_id` | UUID | No | FK → `part_issue_item.issue_item_id` | Issue line being consumed |
| `consumed_by_technician_id` | UUID | No | FK → `technician.technician_id` | Technician responsible for consumption |
| `recorded_by_user_id` | UUID | No | FK → `app_user.user_id` | User recording the consumption |
| `consumed_quantity` | NUMERIC(12,3) | No | CHECK > 0 | Quantity consumed |
| `consumed_at` | TIMESTAMPTZ | No | Default current timestamp | Consumption time |
| `notes` | TEXT | Yes | — | Additional note |

### 6.21 `part_return`

Header record for unused or damaged parts returned by a technician.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `part_return_id` | UUID | No | PK | Unique return identifier |
| `part_issue_id` | UUID | No | FK → `part_issue.part_issue_id` | Original issue being reconciled |
| `returned_by_technician_id` | UUID | No | FK → `technician.technician_id` | Technician returning parts |
| `received_by_user_id` | UUID | No | FK → `app_user.user_id` | User receiving the return |
| `returned_at` | TIMESTAMPTZ | No | Default current timestamp | Return time |
| `notes` | TEXT | Yes | — | Return note |

### 6.22 `part_return_item`

Stores the part, quantity and condition for each returned line.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `return_item_id` | UUID | No | PK | Unique return-line identifier |
| `part_return_id` | UUID | No | FK → `part_return.part_return_id` | Parent return |
| `issue_item_id` | UUID | No | FK → `part_issue_item.issue_item_id` | Original issued line |
| `returned_quantity` | NUMERIC(12,3) | No | CHECK > 0 | Quantity returned |
| `item_condition` | VARCHAR(20) | No | CHECK | `GOOD`, `DAMAGED` or `DEFECTIVE` |
| `notes` | TEXT | Yes | — | Condition details |

Good-condition returns can move back to shop stock. Damaged or defective returns should move to a designated quarantine/damaged location or be handled through a controlled stock adjustment. The exact physical process must be confirmed.

### 6.23 `stock_movement`

This is the inventory movement ledger. Each issue, consumption, return, receipt, transfer or adjustment must have a corresponding movement record. Movement rows should be treated as append-only; corrections should be made through compensating movements rather than editing historical quantities.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `movement_id` | UUID | No | PK | Unique movement identifier |
| `part_id` | UUID | No | FK → `part.part_id` | Part moved |
| `from_location_id` | UUID | Yes | FK → `stock_location.stock_location_id` | Source location; NULL for external receipt |
| `to_location_id` | UUID | Yes | FK → `stock_location.stock_location_id` | Destination; NULL for consumption or outbound adjustment |
| `related_job_id` | UUID | Yes | FK → `service_job.job_id` | Related service job, where applicable |
| `issue_item_id` | UUID | Yes | FK → `part_issue_item.issue_item_id` | Related issue line, where applicable |
| `consumption_id` | UUID | Yes | FK → `part_consumption.consumption_id` | Related consumption, where applicable |
| `return_item_id` | UUID | Yes | FK → `part_return_item.return_item_id` | Related return line, where applicable |
| `performed_by_user_id` | UUID | No | FK → `app_user.user_id` | User responsible for recording the movement |
| `movement_type` | VARCHAR(20) | No | CHECK | Movement classification |
| `quantity` | NUMERIC(12,3) | No | CHECK > 0 | Positive movement quantity; direction is represented by source/destination and type |
| `reference_note` | TEXT | Yes | — | Explanation or external reference |
| `created_at` | TIMESTAMPTZ | No | Default current timestamp | Movement time |

**Ledger rule:** `stock_movement` records events; `stock_balance` stores current totals. The two must be updated together in the same transaction. A movement should not be inserted independently from its related issue, consumption or return operation.

### 6.24 `warranty`

Stores warranty coverage for a device and/or a service job.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `warranty_id` | UUID | No | PK | Unique warranty identifier |
| `device_id` | UUID | Yes | FK → `device.device_id` | Covered device, where applicable |
| `service_job_id` | UUID | Yes | FK → `service_job.job_id` | Related repair/service job, where applicable |
| `warranty_type` | VARCHAR(30) | No | CHECK | Warranty classification |
| `warranty_start` | DATE | No | NN | Coverage start date |
| `warranty_end` | DATE | No | CHECK >= start | Coverage end date |
| `terms` | TEXT | Yes | — | Warranty terms and limitations |
| `warranty_status` | VARCHAR(20) | No | CHECK | Current warranty status |
| `created_at` | TIMESTAMPTZ | No | Default current timestamp | Creation time |

At least one of `device_id` or `service_job_id` must be populated. Confirm whether both can be populated for the same warranty record.

### 6.25 `payment`

Stores payments associated with service jobs. Multiple records support deposits and partial payments.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `payment_id` | UUID | No | PK | Unique payment identifier |
| `job_id` | UUID | No | FK → `service_job.job_id` | Job being paid for |
| `received_by_user_id` | UUID | No | FK → `app_user.user_id` | User recording/receiving payment |
| `amount` | NUMERIC(12,2) | No | CHECK > 0 | Payment amount |
| `payment_method` | VARCHAR(20) | No | CHECK | Cash, card, bank transfer or other agreed method |
| `payment_status` | VARCHAR(20) | No | CHECK | Payment state |
| `transaction_reference` | VARCHAR(100) | Yes | — | Reference for a non-cash transaction, if available |
| `paid_at` | TIMESTAMPTZ | Yes | — | Time payment was completed |
| `created_at` | TIMESTAMPTZ | No | Default current timestamp | Record creation time |

The sum of successful payments can be used to calculate the amount paid against a job. Do not assume that a job is fully paid merely because a payment row exists.

### 6.26 `app_user`

Stores user authentication and account information. Passwords must be stored as secure password hashes, never as plain text.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `user_id` | UUID | No | PK | Unique application user identifier |
| `full_name` | VARCHAR(150) | No | NN | User's full name |
| `email` | VARCHAR(254) | No | UK | Login/contact email |
| `username` | VARCHAR(60) | No | UK | Login username |
| `password_hash` | TEXT | No | NN | Password hash produced by a suitable password-hashing algorithm |
| `phone` | VARCHAR(20) | Yes | — | Contact number |
| `is_active` | BOOLEAN | No | Default TRUE | Whether the account can authenticate |
| `created_at` | TIMESTAMPTZ | No | Default current timestamp | Account creation time |
| `last_login_at` | TIMESTAMPTZ | Yes | — | Most recent successful login |

Use normalized lowercase values or case-insensitive unique indexes for email and username to avoid case-only duplicates.

### 6.27 `role`

Stores the standard application roles.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `role_id` | UUID | No | PK | Unique role identifier |
| `role_name` | VARCHAR(30) | No | UK | `MANAGER`, `TECHNICIAN` or `FRONT_DESK` |
| `description` | TEXT | Yes | — | Role explanation |

### 6.28 `user_role`

Junction table connecting users and roles.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `user_id` | UUID | No | PK part; FK → `app_user.user_id` | User receiving the role |
| `role_id` | UUID | No | PK part; FK → `role.role_id` | Assigned role |
| `assigned_at` | TIMESTAMPTZ | No | Default current timestamp | Role assignment time |

Composite primary key: (`user_id`, `role_id`).

### 6.29 `audit_log`

Captures important application actions for accountability and investigation.

| Column | Data type | Null? | Key / rule | Description |
|---|---|---:|---|---|
| `audit_log_id` | UUID | No | PK | Unique audit record |
| `actor_user_id` | UUID | Yes | FK → `app_user.user_id` | User who performed the action; NULL may represent a system action |
| `action_type` | VARCHAR(50) | No | NN | Action such as CREATE, UPDATE, APPROVE or REJECT |
| `entity_type` | VARCHAR(80) | No | NN | Name of affected entity/table |
| `entity_id` | UUID | Yes | Polymorphic reference; no normal FK | Identifier of affected record |
| `old_values` | JSONB | Yes | — | Relevant values before change |
| `new_values` | JSONB | Yes | — | Relevant values after change |
| `ip_address` | INET | Yes | — | Request IP address, where available |
| `created_at` | TIMESTAMPTZ | No | Default current timestamp | Audit event time |

`entity_id` is intentionally polymorphic because one audit table can describe changes to multiple table types. The application must validate the entity reference. Audit rows should be append-only for normal application users.

---

## 7. Relationship and cardinality specification

The following relationships define the core relational structure.

| Parent | Child | Cardinality | Explanation |
|---|---|---|---|
| Customer | Device | 1:M | One customer may own several devices; each device has one customer |
| Customer | Service Request | 1:M | One customer may submit many requests |
| Device | Service Request | 1:M, optional on request | A request may relate to a device; a device may appear on many requests over time |
| User | Service Request | 1:M | One user can register many requests |
| Service Request | Service Job | 1:M | A request may generate one or more operational jobs |
| User | Service Job | 1:M | One user can create many jobs |
| Service Job | Job Status History | 1:M | A job has a chronological history of status changes |
| Service Job | Diagnosis | 1:M | A job may have multiple diagnosis records |
| Technician | Diagnosis | 1:M | A technician may diagnose many jobs |
| User | Technician | 1:0..1 | A user may have one technician profile |
| Service Job | Technician Assignment | 1:M | A job may have multiple technician assignments |
| Technician | Technician Assignment | 1:M | A technician may be assigned to many jobs over time |
| Technician | Technician Availability | 1:M | A technician may have multiple availability windows |
| Technician | Technician Skill | 1:M | A technician may possess many skills |
| Skill | Technician Skill | 1:M | A skill may belong to many technicians |
| Service Job | Appointment | 1:M | A job may have one or more scheduled visits |
| Technician | Appointment | 1:M | A technician may attend many appointments over time |
| Technician | Stock Location | 1:0..M | A technician may have a controlled custody location; implementation should normally allow one active location |
| Service Job | Part Request | 1:M | A job may require multiple requests for parts |
| Technician | Part Request | 1:M | A technician may submit many requests |
| Part Request | Part Request Item | 1:M | A request contains one or more part lines |
| Part | Part Request Item | 1:M | A part may be requested in many requests |
| Part Request | Part Issue | 1:M | An approved request may be fulfilled in multiple issues |
| Part Issue | Part Issue Item | 1:M | An issue contains one or more issued part lines |
| Part Request Item | Part Issue Item | 1:M | A request line may be fulfilled by multiple issues |
| Part Issue Item | Part Consumption | 1:M | An issued line may be consumed in multiple records |
| Part Issue | Part Return | 1:M | An issue may be reconciled through multiple returns |
| Part Return | Part Return Item | 1:M | A return contains one or more returned part lines |
| Part Issue Item | Part Return Item | 1:M | An issued line may be returned in multiple records |
| Part | Stock Balance | 1:M | A part has a balance at each location |
| Stock Location | Stock Balance | 1:M | A location holds balances for multiple parts |
| Part | Stock Movement | 1:M | A part has many movement records |
| Service Job | Stock Movement | 1:M, optional on movement | A movement may relate to a service job |
| Device | Warranty | 1:M, optional | A device may have multiple warranty records |
| Service Job | Warranty | 1:M, optional | A job may have service-work warranty records |
| Service Job | Payment | 1:M | A job may have multiple partial/full payment records |
| User | User Role | 1:M | A user may have one or more assigned roles |
| Role | User Role | 1:M | A role may be assigned to many users |
| User | Audit Log | 1:M, optional actor | A user may generate many audit records |

### 7.1 Mermaid relationship view

```mermaid
erDiagram
    CUSTOMER ||--o{ DEVICE : owns
    CUSTOMER ||--o{ SERVICE_REQUEST : submits
    DEVICE o|--o{ SERVICE_REQUEST : relates_to
    APP_USER ||--o{ SERVICE_REQUEST : registers
    SERVICE_REQUEST ||--o{ SERVICE_JOB : generates
    APP_USER ||--o{ SERVICE_JOB : creates
    SERVICE_JOB ||--o{ JOB_STATUS_HISTORY : has
    APP_USER ||--o{ JOB_STATUS_HISTORY : changes
    SERVICE_JOB ||--o{ DIAGNOSIS : has
    TECHNICIAN ||--o{ DIAGNOSIS : performs
    APP_USER ||--o| TECHNICIAN : has_profile
    SERVICE_JOB ||--o{ TECHNICIAN_ASSIGNMENT : receives
    TECHNICIAN ||--o{ TECHNICIAN_ASSIGNMENT : assigned_to
    TECHNICIAN ||--o{ TECHNICIAN_AVAILABILITY : has
    TECHNICIAN ||--o{ TECHNICIAN_SKILL : possesses
    SKILL ||--o{ TECHNICIAN_SKILL : identifies
    SERVICE_JOB ||--o{ APPOINTMENT : schedules
    TECHNICIAN ||--o{ APPOINTMENT : attends
    SERVICE_JOB ||--o{ PART_REQUEST : requires
    TECHNICIAN ||--o{ PART_REQUEST : requests
    PART_REQUEST ||--|{ PART_REQUEST_ITEM : contains
    PART ||--o{ PART_REQUEST_ITEM : requested_part
    PART_REQUEST ||--o{ PART_ISSUE : fulfilled_by
    PART_ISSUE ||--|{ PART_ISSUE_ITEM : contains
    PART_REQUEST_ITEM ||--o{ PART_ISSUE_ITEM : fulfilled_line
    PART_ISSUE_ITEM ||--o{ PART_CONSUMPTION : consumed_through
    PART_ISSUE ||--o{ PART_RETURN : reconciled_by
    PART_RETURN ||--|{ PART_RETURN_ITEM : contains
    PART_ISSUE_ITEM ||--o{ PART_RETURN_ITEM : returned_from
    PART ||--o{ STOCK_BALANCE : has
    STOCK_LOCATION ||--o{ STOCK_BALANCE : stores
    PART ||--o{ STOCK_MOVEMENT : moves
    SERVICE_JOB ||--o{ PAYMENT : receives
    APP_USER ||--o{ USER_ROLE : has
    ROLE ||--o{ USER_ROLE : assigned_to
    APP_USER o|--o{ AUDIT_LOG : generates
```

---

## 8. Domain values and status definitions

Use `VARCHAR` columns with named `CHECK` constraints for the initial implementation. This is easier to evolve than PostgreSQL enum types during early requirements refinement. If a catalogue becomes user-maintainable, convert it to a lookup table.

The values below are recommended initial values. The team must keep the same spelling and casing in FastAPI schemas, database constraints, frontend types and test data.

| Column | Recommended values |
|---|---|
| `service_request.service_category` | `MOBILE_REPAIR`, `DTV_INSTALLATION`, `DTV_REPAIR`, `FOUR_G_INSTALLATION`, `FOUR_G_REPAIR`, `OTHER` |
| `service_request.request_channel` | `WALK_IN`, `PHONE`, `OTHER` |
| `service_request.request_status` | `NEW`, `UNDER_REVIEW`, `CONVERTED`, `CANCELLED`, `REJECTED` |
| `service_job.job_type` | `MOBILE_REPAIR`, `DTV_INSTALLATION`, `DTV_REPAIR`, `FOUR_G_INSTALLATION`, `FOUR_G_REPAIR`, `OTHER` |
| `service_job.service_mode` | `IN_STORE`, `ON_SITE` |
| `service_job.priority` | `LOW`, `NORMAL`, `HIGH`, `URGENT` |
| `service_job.current_status` | `CREATED`, `AWAITING_CUSTOMER_APPROVAL`, `APPROVED`, `ASSIGNED`, `IN_PROGRESS`, `ON_HOLD`, `COMPLETED`, `CANCELLED`, `CLOSED` |
| `technician.employment_status` | `ACTIVE`, `INACTIVE`, `ON_LEAVE` |
| `technician_assignment.assignment_role` | `PRIMARY`, `ASSISTANT` |
| `technician_assignment.assignment_status` | `ACTIVE`, `COMPLETED`, `CANCELLED` |
| `technician_skill.proficiency_level` | `BEGINNER`, `INTERMEDIATE`, `ADVANCED`, `EXPERT` |
| `appointment.visit_status` | `SCHEDULED`, `CONFIRMED`, `IN_PROGRESS`, `COMPLETED`, `CANCELLED`, `MISSED` |
| `appointment.customer_confirmation_status` | `PENDING`, `CONFIRMED`, `DECLINED`, `NOT_REQUIRED` |
| `stock_location.location_type` | `SHOP`, `TECHNICIAN_CUSTODY` (add `DAMAGED_HOLD` only if confirmed) |
| `part_request.request_status` | `PENDING`, `APPROVED`, `PARTIALLY_APPROVED`, `REJECTED`, `CANCELLED` |
| `part_request_item.item_status` | `PENDING`, `APPROVED`, `PARTIALLY_APPROVED`, `REJECTED` |
| `part_return_item.item_condition` | `GOOD`, `DAMAGED`, `DEFECTIVE` |
| `stock_movement.movement_type` | `RECEIPT`, `ISSUE`, `CONSUMPTION`, `RETURN`, `TRANSFER`, `DAMAGE`, `ADJUSTMENT` |
| `warranty.warranty_type` | `DEVICE`, `REPAIR`, `SERVICE` |
| `warranty.warranty_status` | `ACTIVE`, `EXPIRED`, `VOID`, `CLAIMED` |
| `payment.payment_method` | `CASH`, `CARD`, `BANK_TRANSFER`, `OTHER` |
| `payment.payment_status` | `PENDING`, `COMPLETED`, `FAILED`, `REFUNDED`, `VOID` |
| `role.role_name` | `MANAGER`, `TECHNICIAN`, `FRONT_DESK` |

### 8.1 Job status transition control

A `CHECK` constraint can restrict the allowed status values, but it cannot conveniently enforce the allowed transition path from one status to another. The FastAPI service and/or a PostgreSQL trigger/function must validate transitions.

Example transition expectations:

- `CREATED` → `AWAITING_CUSTOMER_APPROVAL` or `APPROVED`.
- `AWAITING_CUSTOMER_APPROVAL` → `APPROVED` or `CANCELLED`.
- `APPROVED` → `ASSIGNED` or `CANCELLED`.
- `ASSIGNED` → `IN_PROGRESS` or `CANCELLED`.
- `IN_PROGRESS` → `ON_HOLD` or `COMPLETED`.
- `ON_HOLD` → `IN_PROGRESS` or `CANCELLED`.
- `COMPLETED` → `CLOSED`.

This is a proposed workflow. Confirm whether jobs can be reopened and whether additional transitions are required.

---

## 9. Primary keys, foreign keys and delete/update policies

### 9.1 Primary keys

- Use a UUID primary key for all main entities.
- Use a composite primary key for `technician_skill`, `stock_balance` and `user_role`.
- Human-readable reference numbers such as `customer_code`, `request_number`, `job_number`, `employee_code` and `sku` are separate unique business identifiers; they should not replace UUID primary keys.

### 9.2 Foreign-key policy

| Relationship category | Recommended delete behavior | Reason |
|---|---|---|
| Master to operational transactions | `RESTRICT` / default `NO ACTION` | Preserve service and financial history |
| Customer to device/service history | `RESTRICT` | Do not accidentally delete historical records |
| Service job to status history | `RESTRICT` for normal application use | Preserve audit trail; prefer soft cancellation |
| Technician/user to assignments and movements | `RESTRICT` | Preserve accountability |
| User to `user_role` | `CASCADE` may be used for account cleanup, but account deletion should normally be prohibited after use | Junction row should not outlive user |
| Technician/skill to `technician_skill` | `CASCADE` may be used for a junction cleanup only if master deletion is permitted | Remove dependent junction rows |
| Part/location to stock balance | `RESTRICT` | Prevent deleting a part/location with stock or history |

For business records, prefer inactive flags or status changes over physical deletion. Deleting a customer, job, part, technician or user that appears in a transaction history should normally be blocked.

### 9.3 Update policy

Primary keys should be immutable. Business identifiers can be corrected only through controlled administrative operations with audit logging. Foreign keys should normally use `ON UPDATE NO ACTION` because UUID primary keys are not expected to change.

---

## 10. Integrity constraints and business rules

Constraints are divided into three categories:

- **Database constraint:** Enforceable directly using `NOT NULL`, `UNIQUE`, `CHECK`, primary keys or foreign keys.
- **Transactional database rule:** Requires a function/trigger or a transaction with row locking because it depends on multiple rows.
- **Application rule:** Requires user permissions, workflow context or business information that should be validated in FastAPI. Critical rules should be repeated at the database boundary where practical.

| ID | Rule | Recommended enforcement |
|---|---|---|
| BR-001 | Customer code must be unique | `UNIQUE` |
| BR-002 | Device must belong to an existing customer | FK |
| BR-003 | A selected device must belong to the customer on the request | FastAPI validation; optionally composite FK |
| BR-004 | Request category and status must be supported values | `CHECK` |
| BR-005 | Job estimate and final cost cannot be negative | `CHECK` |
| BR-006 | Job target completion cannot precede received time | `CHECK` |
| BR-007 | Every job status change must create a history row | Controlled transaction or trigger |
| BR-008 | A technician assignment must reference an existing job and technician | FKs |
| BR-009 | The same technician cannot have duplicate active assignments to the same job | Partial unique index |
| BR-010 | Appointment end must be later than appointment start | `CHECK` |
| BR-011 | A technician must not have overlapping confirmed appointments | Transactional validation and/or exclusion constraint |
| BR-012 | Technician-custody stock location must identify its technician | `CHECK` |
| BR-013 | Stock balance cannot become negative | `CHECK` plus row locking |
| BR-014 | Requested quantity must be greater than zero | `CHECK` |
| BR-015 | Approved quantity must be between zero and requested quantity | `CHECK` |
| BR-016 | Issued quantity must be positive and must not exceed outstanding approved quantity | `CHECK` plus transactional validation |
| BR-017 | Consumed quantity must be positive | `CHECK` |
| BR-018 | Returned quantity must be positive | `CHECK` |
| BR-019 | Total consumed plus total returned cannot exceed total issued for an issue line | Transactional validation with row lock |
| BR-020 | An issue must be linked to an approved part request | Transactional validation |
| BR-021 | An issue's technician must match the requesting technician | Transactional validation or composite FK design |
| BR-022 | Movement quantity must be positive | `CHECK` |
| BR-023 | Every issue, consumption and return stock change must have a matching movement record | Controlled database transaction; source-reference uniqueness |
| BR-024 | Stock balance and stock movement ledger must be updated atomically | Transaction / stored procedure |
| BR-025 | Warranty must relate to a device, a job, or both | `CHECK (device_id IS NOT NULL OR service_job_id IS NOT NULL)` |
| BR-026 | Warranty end date cannot precede start date | `CHECK` |
| BR-027 | Payment amount must be greater than zero | `CHECK` |
| BR-028 | Completed payment must have a completion timestamp | `CHECK` |
| BR-029 | Only authorized users may approve part requests | FastAPI RBAC and optionally DB role/function permissions |
| BR-030 | A technician cannot approve their own request | Service validation and transaction check |
| BR-031 | Passwords must never be stored in plain text | Backend security design |
| BR-032 | Audit history should not be editable by ordinary application users | Database privileges and application controls |

### 10.1 Important multi-row quantity rule

For each `part_issue_item`:

```text
outstanding_quantity = issued_quantity
                     - total_consumed_quantity
                     - total_returned_quantity
```

The outstanding quantity must never become negative.

For a request line:

```text
remaining_approved_quantity = approved_quantity
                             - total_issued_quantity
```

The total quantity issued across all issue records for the request line must not exceed its approved quantity.

These rules cannot be safely implemented as ordinary `CHECK` constraints because they depend on aggregate values in other rows. Use a transaction that locks the relevant request/issue line, checks the totals, writes the event and movement, updates balances, and commits.

---

## 11. Inventory ledger and parts-accountability design

Parts accountability is a central feature of Silverline ServiceFlow. The model separates requests, approvals, issues, consumption, returns, balances and the movement ledger.

### 11.1 Lifecycle

```mermaid
flowchart TD
    A[Technician creates Part Request] --> B[Manager reviews request]
    B -->|Rejected| C[Request rejected]
    B -->|Approved / Partially approved| D[Approved request items]
    D --> E[Shop issues approved quantity]
    E --> F[Technician custody stock increases]
    F --> G{Part used?}
    G -->|Yes| H[Record consumption]
    G -->|No / unused| I[Record return]
    H --> J[Technician custody stock decreases]
    I --> K[Shop or damaged-hold stock increases]
    J --> L[Reconcile outstanding quantity]
    K --> L
```

### 11.2 Stock location model

- A `SHOP` location represents stock physically held by Silverline.
- A `TECHNICIAN_CUSTODY` location represents parts currently held by a named technician.
- A `DAMAGED_HOLD` location may be introduced if Silverline wants damaged/defective returns held separately pending inspection or disposal.

Each stock balance is identified by (`part_id`, `stock_location_id`).

### 11.3 Movement direction

| Operation | From location | To location | Effect |
|---|---|---|---|
| Receipt | External / NULL | Shop | Increases shop stock |
| Issue | Shop | Technician custody | Decreases shop stock and increases technician custody |
| Consumption | Technician custody | NULL / consumed out of stock | Decreases technician custody |
| Good return | Technician custody | Shop | Decreases custody and increases shop stock |
| Damaged return | Technician custody | Damaged-hold location | Decreases custody and increases damaged-hold stock |
| Transfer | Source location | Destination location | Decreases source and increases destination |
| Adjustment increase | NULL / external | Target location | Increases target location |
| Adjustment decrease | Source location | NULL / external | Decreases source location |

The exact handling of damaged or defective parts must be confirmed. Never silently return damaged items to usable shop stock.

### 11.4 Ledger and balance rule

`stock_movement` is the historical ledger. `stock_balance` is the current operational balance. The balance is a controlled aggregate updated within the same transaction as the ledger event. A periodic reconciliation query should compare balances against the movement history.

---

## 12. Indexing strategy

Primary keys and unique constraints automatically create indexes in PostgreSQL. Additional indexes should target actual filters, joins, sorting and reporting queries. Avoid adding indexes to every column because indexes consume storage and slow down writes.

| Table | Recommended index | Reason |
|---|---|---|
| `customer` | `phone_primary` | Search customer by phone |
| `customer` | `lower(full_name)` where required | Case-insensitive name search; consider trigram only if needed |
| `device` | `(customer_id)` | List customer devices |
| `device` | `serial_imei` unique | Find device by serial/IMEI |
| `service_request` | `(customer_id, requested_at DESC)` | Customer request history |
| `service_request` | `(request_status, requested_at DESC)` | Pending request list |
| `service_job` | `(current_status, received_at DESC)` | Job dashboard and filters |
| `service_job` | `(request_id)` | Find jobs generated from a request |
| `service_job` | `(target_completion_at)` where not completed/cancelled | Overdue job list |
| `job_status_history` | `(job_id, changed_at DESC)` | Job timeline |
| `diagnosis` | `(job_id, diagnosed_at DESC)` | Job diagnosis history |
| `technician_assignment` | `(technician_id, assignment_status)` | Technician workload |
| `technician_assignment` | Partial unique `(job_id, technician_id) WHERE assignment_status = 'ACTIVE'` | Prevent duplicate active assignment |
| `technician_availability` | `(technician_id, day_of_week, effective_from)` | Availability lookups |
| `appointment` | `(technician_id, scheduled_start, scheduled_end)` | Schedule conflict checks |
| `appointment` | `(job_id, scheduled_start)` | Job appointment history |
| `part_request` | `(request_status, requested_at DESC)` | Manager approval queue |
| `part_request` | `(job_id)` | Parts requests for a job |
| `part_issue` | `(part_request_id, issued_at)` | Issue history by request |
| `part_issue_item` | `(request_item_id)` | Sum quantities issued by request line |
| `part_consumption` | `(issue_item_id, consumed_at)` | Consumption reconciliation |
| `part_return_item` | `(issue_item_id)` | Return reconciliation |
| `stock_movement` | `(part_id, created_at DESC)` | Part movement history |
| `stock_movement` | `(related_job_id, created_at DESC)` | Job-specific stock history |
| `stock_movement` | `(from_location_id, created_at DESC)` | Outgoing location movements |
| `stock_movement` | `(to_location_id, created_at DESC)` | Incoming location movements |
| `payment` | `(job_id, payment_status, paid_at)` | Job payment summary |
| `audit_log` | `(entity_type, entity_id, created_at DESC)` | Entity audit history |
| `audit_log` | `(actor_user_id, created_at DESC)` | User activity history |

### 12.1 Partial and expression indexes

Examples:

```sql
-- Do not allow duplicate active assignments for a technician/job pair.
CREATE UNIQUE INDEX uq_active_job_technician
    ON technician_assignment (job_id, technician_id)
    WHERE assignment_status = 'ACTIVE';

-- One active custody location per technician.
CREATE UNIQUE INDEX uq_active_technician_custody_location
    ON stock_location (technician_id)
    WHERE location_type = 'TECHNICIAN_CUSTODY'
      AND is_active = TRUE;

-- Case-insensitive unique user email and username.
CREATE UNIQUE INDEX uq_app_user_email_ci
    ON app_user (lower(email));

CREATE UNIQUE INDEX uq_app_user_username_ci
    ON app_user (lower(username));
```

If `email` and `username` already have ordinary unique constraints, review whether to replace those constraints with case-insensitive indexes rather than keeping redundant indexes.

### 12.2 Query optimization

Use `EXPLAIN (ANALYZE, BUFFERS)` on representative queries. Review actual row counts, join choices, scan types and execution time. Add or adjust indexes based on measured query patterns rather than assumptions.

---

## 13. Advanced PostgreSQL features and ADBMS requirements

The system should demonstrate database features through real operational needs, not as unrelated examples.

| ADBMS concept | Proposed use in Silverline ServiceFlow | Evidence / demonstration |
|---|---|---|
| Relational modelling and normalization | Separate customers, devices, jobs, requests, inventory events, payments and roles | ER diagram, relational schema and normalization explanation |
| Primary and foreign keys | Uniquely identify records and maintain valid relationships | DDL and FK test cases |
| CHECK / UNIQUE constraints | Validate positive quantities, valid statuses, dates and unique codes | Constraint definitions and rejected invalid inserts |
| Stored procedures / functions | Controlled issue, consumption, return and reconciliation operations | Function definitions and successful/failed transaction tests |
| Triggers | Create job status history or audit selected changes; update `updated_at` if database-managed | Trigger definitions and test evidence |
| ACID transactions | Atomically update stock movement and stock balance | Rollback test showing no partial stock update |
| Concurrency control | Prevent simultaneous issues from overspending available stock | Concurrent transaction test |
| Indexing | Optimize job searches, technician schedules and parts movement history | Index definitions and query plans |
| Views | Open jobs, technician workload, stock balance and payment summaries | View definitions and sample query outputs |
| Materialized views | Precomputed management summaries if report volume justifies them | Refresh strategy and measured query comparison |
| Database security | Restricted database roles and least-privilege access | Role/grant scripts and access tests |
| Backup and recovery | Back up PostgreSQL and demonstrate restoration | Backup file and restore test evidence |

### 13.1 Stored functions / procedures

Recommended database operations:

1. `approve_part_request(...)` – records approval or partial approval after checking the reviewer.
2. `issue_parts(...)` – validates approved quantities, decreases source stock, increases custody stock and writes movement rows.
3. `record_part_consumption(...)` – checks outstanding custody quantity, records consumption, decreases custody balance and writes a movement.
4. `record_part_return(...)` – checks outstanding quantity, records return condition, changes location balances and writes a movement.
5. `reconcile_part_issue(...)` – calculates issued, consumed, returned and outstanding quantities for an issue.
6. `change_job_status(...)` – validates a status transition, updates the job and inserts a status-history row atomically.

The team should agree which rules are enforced in stored routines and which are orchestrated through FastAPI. Critical stock integrity checks must not rely only on browser validation.

### 13.2 Trigger recommendations

Use triggers selectively:

- Create a `job_status_history` row when `current_status` changes, if all status changes are guaranteed to pass through the database trigger.
- Update `updated_at` fields where the database is responsible for maintaining them.
- Add audit records for selected high-value actions where the actor context is safely available.

Avoid duplicating the same audit/status event in both application code and a trigger. Decide on one authoritative mechanism for each event to prevent duplicate history rows.

### 13.3 Transaction example: issue parts

A parts issue must behave as one atomic unit:

1. Begin transaction.
2. Lock the relevant approved request item and stock-balance row(s) using `SELECT ... FOR UPDATE`.
3. Verify the request is approved and the user is authorized.
4. Verify the issue quantity is positive and does not exceed the approved quantity still available to issue.
5. Verify sufficient source stock exists.
6. Insert `part_issue` and `part_issue_item` records.
7. Decrease source `stock_balance`.
8. Increase destination technician-custody `stock_balance`.
9. Insert the matching `stock_movement` record.
10. Commit. If any validation or statement fails, roll back all steps.

### 13.4 Concurrency control

Two managers or authorized users might attempt to issue the same available stock at nearly the same time. The backend/database operation must lock and validate the stock-balance row inside the transaction. A normal read followed by an unprotected update is not sufficient.

Use an appropriate isolation level and row-level locking. Demonstrate the selected approach with two concurrent sessions attempting to issue more stock than is available. Exactly one operation should succeed when the combined quantity exceeds the available balance.

---

## 14. Views and reporting design

Recommended initial views:

| View | Purpose | Main source tables |
|---|---|---|
| `vw_open_service_jobs` | Jobs that are not completed, cancelled or closed | `service_job`, `service_request`, `customer` |
| `vw_technician_workload` | Active assignments grouped by technician | `technician`, `technician_assignment`, `service_job`, `app_user` |
| `vw_stock_by_location` | Current part balances by location | `stock_balance`, `part`, `stock_location`, `technician` |
| `vw_part_issue_reconciliation` | Issued, consumed, returned and outstanding quantities | `part_issue_item`, `part_consumption`, `part_return_item`, `part_request_item` |
| `vw_job_payment_summary` | Job total, successful payments and outstanding amount | `service_job`, `payment` |
| `vw_overdue_jobs` | Jobs past target completion and not yet completed | `service_job`, `customer`, `service_request` |

Materialized views should be introduced only if a report is expensive enough to justify precomputed results. Define how and when each materialized view is refreshed and explain that data may be slightly stale between refreshes.

### 14.1 Example: technician workload view

```sql
CREATE OR REPLACE VIEW vw_technician_workload AS
SELECT
    t.technician_id,
    u.full_name AS technician_name,
    COUNT(DISTINCT ta.job_id) FILTER (
        WHERE ta.assignment_status = 'ACTIVE'
    ) AS active_job_count
FROM technician AS t
JOIN app_user AS u
  ON u.user_id = t.user_id
LEFT JOIN technician_assignment AS ta
  ON ta.technician_id = t.technician_id
GROUP BY t.technician_id, u.full_name;
```

### 14.2 Example: job payment summary

```sql
CREATE OR REPLACE VIEW vw_job_payment_summary AS
SELECT
    sj.job_id,
    sj.job_number,
    COALESCE(sj.final_cost, sj.estimated_cost, 0) AS job_charge,
    COALESCE(SUM(p.amount) FILTER (
        WHERE p.payment_status = 'COMPLETED'
    ), 0) AS amount_paid,
    GREATEST(
        COALESCE(sj.final_cost, sj.estimated_cost, 0)
        - COALESCE(SUM(p.amount) FILTER (
            WHERE p.payment_status = 'COMPLETED'
        ), 0),
        0
    ) AS amount_outstanding
FROM service_job AS sj
LEFT JOIN payment AS p
  ON p.job_id = sj.job_id
GROUP BY sj.job_id, sj.job_number, sj.final_cost, sj.estimated_cost;
```

The payment view is a summary, not a replacement for payment records. Refund and overpayment policies must be confirmed before using the outstanding amount as a formal accounting balance.

---

## 15. Security design

### 15.1 Application authorization

FastAPI must verify the authenticated user and role before performing an operation. Hiding a button in Next.js is not a security boundary.

| Operation | Manager | Technician | Front Desk |
|---|---:|---:|---:|
| View management dashboard | Yes | No / own work only | No / limited |
| Register customers and devices | Yes | Limited if required | Yes |
| Register service requests | Yes | No | Yes |
| Create and assign jobs | Yes | No | Only if explicitly authorized |
| View assigned jobs | Yes | Yes | As required for coordination |
| Record diagnosis/work performed | View | Yes, assigned jobs | No |
| Change job status | Yes | Allowed transitions on assigned jobs | Limited transitions only |
| Request parts | Yes | Yes | No |
| Approve/reject parts requests | Yes | No | No |
| Issue parts | Yes / authorized store operator | No in the initial workflow | Only if authorized by stakeholder |
| Record consumption and returns | View | Yes, own issued parts | No |
| Record service payments | Yes | No | Yes |
| View management reports | Yes | Own workload only | Limited operational reports |
| Manage users and roles | Yes | No | No |

This table is a proposed baseline. Confirm who physically issues and receives stock, and whether the front desk is allowed to record those actions.

### 15.2 Database access roles

Use separate PostgreSQL login roles where practical:

- `serviceflow_app`: used by FastAPI for normal application operations; grant only required access.
- `serviceflow_migrator`: used by controlled deployment/migration process to alter schema.
- `serviceflow_readonly`: optional account for read-only reporting or demonstrations.
- PostgreSQL administrator: reserved for database administration, not normal application runtime.

Do not run the application using the PostgreSQL superuser.

### 15.3 Password and secret handling

- Store only password hashes using a suitable password-hashing algorithm such as Argon2id or bcrypt with appropriate parameters.
- Never store plaintext passwords or log passwords.
- Keep database credentials and JWT secrets in environment variables or a secrets manager.
- Commit `.env.example`, never the actual `.env` file.
- Use HTTPS in deployed environments.
- Avoid returning sensitive fields such as `password_hash` from API responses.

### 15.4 Audit controls

Audit sensitive actions such as login success/failure where required, role changes, job status transitions, parts approvals, issues, consumption, returns, payment changes and stock adjustments. Limit audit data to relevant fields and avoid storing unnecessary personal or secret information.

---

## 16. Normalization overview

The relational schema is designed to follow the principles of normalization, with the target of Third Normal Form (3NF) for core transactional tables.

### 16.1 First Normal Form (1NF)

- Each column contains an atomic value.
- Repeating part lists are not stored in one text field; they use `part_request_item`, `part_issue_item` and `part_return_item`.
- Multiple user roles are represented in `user_role` rather than storing comma-separated roles in `app_user`.
- Technician skills are represented by `technician_skill` rather than a list in one technician column.

### 16.2 Second Normal Form (2NF)

- Tables with composite primary keys contain attributes that depend on the complete key.
- `technician_skill` stores `proficiency_level`, which depends on both technician and skill.
- `stock_balance` stores `quantity_on_hand`, which depends on both part and stock location.
- `user_role` has no non-key attribute that depends on only part of the composite key.

### 16.3 Third Normal Form (3NF)

- Customer details are stored in `customer`, not repeated in every service job.
- Device details are stored in `device`, not copied into request and payment records.
- Technician employment details are stored in `technician` and user identity in `app_user`.
- Role descriptions are stored in `role`, with assignments represented in `user_role`.
- Part catalogue information is stored in `part`; event-specific quantities are stored in transaction-line tables.

### 16.4 Controlled derived data

`stock_balance` is a deliberately maintained aggregate derived from stock movements. It is retained for efficient operational checks, but it must be updated transactionally and reconciled against the movement ledger. It is therefore a controlled denormalized/derived structure, not an independent source of truth.

---

## 17. Backup, recovery and retention

### 17.1 Backup approach

For the project demonstration:

- Create a logical backup using `pg_dump`.
- Store backup files outside the running database container.
- Use a named Docker volume for persistent development data.
- Document backup date, database name and application version.
- Do not treat a Docker volume as a backup; it can still be lost with the host or volume deletion.

Example logical backup:

```bash
pg_dump -Fc -h localhost -p 5432 -U <db_user> -d silverline_db -f silverline_backup.dump
```

Example restore into a test database:

```bash
createdb -h localhost -p 5432 -U <db_user> silverline_restore_test
pg_restore -h localhost -p 5432 -U <db_user> -d silverline_restore_test silverline_backup.dump
```

Use placeholders for credentials and never put real passwords directly in shell history or source control.

### 17.2 Recovery test

A recovery demonstration should:

1. Create representative test data.
2. Produce a backup.
3. Create a separate empty test database.
4. Restore the backup.
5. Verify table counts and selected records.
6. Run integrity checks and a representative application query.
7. Record the result in the test evidence.

### 17.3 Data retention

Define a retention policy with Silverline. Avoid deleting historical jobs, payments, stock movements or audit events merely to clean up the interface. Use inactive flags, cancellation statuses or archival policies where appropriate.

---

## 18. Migration and implementation approach

Use Alembic to version all schema changes. Do not allow each developer to manually change a shared database without recording the migration.

### 18.1 Recommended migration sequence

1. Create the database and common extensions/settings if required.
2. Create `app_user`, `role` and `user_role`.
3. Create `customer`, `device` and `service_request`.
4. Create `service_job`, `job_status_history` and `diagnosis`.
5. Create `technician`, `skill`, `technician_skill`, assignments, availability and appointments.
6. Create `part`, `stock_location` and `stock_balance`.
7. Create part request, issue, consumption and return tables.
8. Create `stock_movement` and its indexes/functions.
9. Create warranty, payment and audit tables.
10. Add views, triggers, functions, grants and seed data.

Alembic migration dependencies must reflect actual foreign-key dependencies. The sequence above is a planning order, not a substitute for checking each migration's dependency graph.

### 18.2 Initial role seed data

```sql
INSERT INTO role (role_id, role_name, description)
VALUES
    (gen_random_uuid(), 'MANAGER', 'Owner and manager access'),
    (gen_random_uuid(), 'TECHNICIAN', 'Mobile repair and field service technician access'),
    (gen_random_uuid(), 'FRONT_DESK', 'Front desk customer and service coordination access')
ON CONFLICT (role_name) DO NOTHING;
```

### 18.3 Suggested SQL constraint examples

```sql
-- Example: enforce non-negative balance.
ALTER TABLE stock_balance
ADD CONSTRAINT ck_stock_balance_nonnegative
CHECK (quantity_on_hand >= 0);

-- Example: prevent invalid appointment duration.
ALTER TABLE appointment
ADD CONSTRAINT ck_appointment_scheduled_duration
CHECK (scheduled_end > scheduled_start);

-- Example: enforce valid warranty period and at least one subject.
ALTER TABLE warranty
ADD CONSTRAINT ck_warranty_date_range
CHECK (warranty_end >= warranty_start);

ALTER TABLE warranty
ADD CONSTRAINT ck_warranty_has_subject
CHECK (device_id IS NOT NULL OR service_job_id IS NOT NULL);
```

These are example constraint statements. Check whether the corresponding constraints already exist in the migration before applying them.

---

## 19. Testing and validation plan

| Test category | Test scenario | Expected result |
|---|---|---|
| Primary key | Insert duplicate primary key | Database rejects insert |
| Foreign key | Create device with non-existent customer | Database rejects insert |
| Unique constraint | Insert duplicate customer code or SKU | Database rejects insert |
| Check constraint | Insert negative payment or stock balance | Database rejects insert |
| Status validation | Set unsupported job status | Database rejects update |
| Request validation | Select a device belonging to a different customer | Backend/database validation rejects request |
| Quantity validation | Request zero or negative part quantity | Database rejects insert |
| Approval validation | Issue parts against a rejected/unapproved request | Transaction is rejected |
| Approved quantity | Issue more than remaining approved quantity | Transaction is rejected and rolled back |
| Consumption validation | Consume more than outstanding issued quantity | Transaction is rejected and rolled back |
| Return validation | Return more than outstanding issued quantity | Transaction is rejected and rolled back |
| Atomicity | Force failure after stock movement insert but before balance update | All transaction changes roll back |
| Concurrency | Two sessions attempt to issue more than available stock | No negative balance; conflicting operation waits or fails safely |
| Audit | Change job status | Exactly one correct history/audit record is created |
| Appointment | Create overlapping appointment for same technician | Operation is rejected if conflict policy prohibits overlap |
| Backup/recovery | Restore a logical backup into a separate database | Restored data and integrity checks pass |
| Performance | Run common dashboard and history queries with `EXPLAIN ANALYZE` | Query plans and timings are recorded and reviewed |

### 19.1 Minimum acceptance criteria

The database design is ready for integration when:

- All 29 tables have approved definitions and documented ownership.
- Every primary key and foreign key is defined.
- Relationship cardinalities match the approved ER diagram.
- Required `NOT NULL`, `UNIQUE` and `CHECK` constraints are implemented.
- The three standard roles are seeded consistently.
- Core indexes are created and justified.
- Parts issue/consumption/return operations are transactional.
- Job status and stock movement history are traceable.
- A backup and restore test is demonstrated.
- All schema changes are versioned through Alembic migrations.

---

## 20. Open decisions to confirm with Silverline

These are business decisions, not matters that should be silently guessed by the development team.

| ID | Question | Why it matters | Proposed starting assumption |
|---|---|---|---|
| SD-001 | Can a customer have a service request without a device? | DTV/4G field work may not concern a customer-owned device registered in the shop | Yes; `device_id` is nullable |
| SD-002 | Can one request generate multiple jobs? | Determines request-to-job cardinality | Yes, one-to-many as shown in the ER model |
| SD-003 | Can multiple technicians work on one job? | Affects assignments and appointments | Yes; use `technician_assignment` |
| SD-004 | Who physically issues parts from shop stock? | Determines whether the issuer is always the manager or another authorized staff member | Manager/authorized user; confirm whether front desk can do it |
| SD-005 | Can a manager issue parts without a prior technician request? | Determines whether emergency issue/adjustment workflow is required | No in normal workflow; exceptions require an audited override |
| SD-006 | Can one part request be issued in multiple batches? | Affects partial fulfilment and reconciliation | Yes |
| SD-007 | Are parts counted only as whole units? | Determines whether fractional quantity scale is needed | Use `NUMERIC(12,3)` until confirmed |
| SD-008 | What happens to damaged or defective returned parts? | Determines whether a damaged-hold location and inspection workflow are required | Keep them out of usable shop stock |
| SD-009 | Can jobs be reopened after completion? | Affects status transitions and history | Not unless authorized; confirm process |
| SD-010 | Are deposits and partial payments supported? | Affects payment records and job completion rules | Yes, multiple payments per job |
| SD-011 | Are refunds supported? | Affects payment statuses and financial reporting | Record as a controlled payment/refund event; confirm final model |
| SD-012 | Does a warranty cover a device, a repair, or both? | Affects warranty data and claims | Support either device or service job; confirm if both can be linked |
| SD-013 | Must every user have exactly one role? | Affects `user_role` cardinality | Keep many-to-many role assignment for flexibility |
| SD-014 | Should the front desk be permitted to update job status or record returns? | Affects role-permission matrix | Only explicitly authorized transitions/actions |
| SD-015 | Are there multiple shop branches/stock rooms? | Affects stock-location and reporting design | Current proposal assumes one shop location, but model supports multiple locations |

Record decisions, approver and date in the project decision log before finalizing the schema.

---

## 21. Known implementation considerations

1. **Request/device/customer consistency:** A normal FK ensures a selected device exists, but not that it belongs to the request's customer. Add a composite FK or validate the relationship inside a controlled transaction.
2. **Cross-table quantity rules:** Aggregate quantities such as issued minus consumed minus returned cannot be protected by a simple row-level `CHECK`. Use row locks and transactional routines.
3. **Stock balance is derived:** The movement ledger is the traceable history; balances must be reconciled against it.
4. **Appointment conflicts:** A simple `CHECK` cannot detect overlap with other appointment rows. Use a transaction and, if suitable, a PostgreSQL exclusion constraint on a time range.
5. **Polymorphic audit references:** `audit_log.entity_id` cannot have a conventional FK to several different tables. Validate it in application logic and preserve audit rows.
6. **Role authorization:** `ROLE` identifies the user's role, but FastAPI must enforce operation-level permissions for every endpoint.
7. **Physical stock receipt:** The proposal focuses on service parts accountability. If stock purchasing and supplier receipts are required, confirm the scope and add a dedicated stock-receipt/supplier model rather than treating it as an undocumented adjustment.
8. **Data privacy:** Collect only customer and device information required for service operations and restrict access to it.

---

## 22. Team implementation responsibilities

| Responsibility | Suggested owner | Expected output |
|---|---|---|
| Approve logical and physical schema | Team lead + all members | Approved ERD and relational schema |
| PostgreSQL DDL and constraints | Database developer, reviewed by backend developers | Alembic migrations and SQL scripts |
| SQLAlchemy models | Backend developers by module | ORM models matching the schema |
| Stored functions and triggers | Database developer + parts/service developers | Versioned SQL routines and tests |
| API transaction logic | FastAPI developers | Service-layer operations using transactions |
| Role permissions | Team lead + authentication developer | RBAC policy and authorization tests |
| Database test cases | QA/database developer | Repeatable SQL and integration test suite |
| Migration review | Team lead or nominated reviewer | Reviewed pull requests; no untracked schema edits |

### 22.1 Collaboration rules

- The approved schema is the shared contract for all developers.
- Every schema change must be introduced through an Alembic migration and a pull request.
- Do not independently rename a shared column or table without team review.
- Keep API request/response schemas aligned with the database model.
- Use synthetic development data unless Silverline explicitly authorizes access to real operational records.
- Never commit production data, passwords, tokens or real database credentials to GitHub.

---

## 23. Final database design summary

Silverline ServiceFlow uses a PostgreSQL relational database with 29 logical tables organized around customer and device records, service requests and jobs, technician scheduling, parts accountability, stock movements, payments, warranties, user roles and auditing.

The design uses UUID primary keys, foreign keys, unique constraints, validation checks, transaction-controlled inventory updates, indexes for common queries, views for operational reporting and a controlled audit history. The parts-accountability workflow is the most critical database process: every approved issue, consumption and return must be traceable to a service job, technician, responsible user and stock movement.

The design is ready to proceed to physical schema implementation once the open business decisions in Section 20 have been reviewed and the team has approved the final constraints and status workflows.

---

## Appendix A — Suggested project database name

```text
Database name: silverline_serviceflow
Schema: public
```

## Appendix B — Suggested local Docker configuration values

The following values are examples for a local development environment only. Use a private `.env` file for actual credentials.

```env
POSTGRES_DB=silverline_serviceflow
POSTGRES_USER=serviceflow_app
POSTGRES_PASSWORD=change_this_local_password
POSTGRES_PORT=5432
```

Do not commit the real `.env` file. Commit only `.env.example` with placeholder values.

## Appendix C — References within the project

- Silverline ServiceFlow Project Proposal, especially Sections 5–12: proposed modules, workflows, ADBMS concepts, initial entities, relationships and development methodology.
- Approved Silverline ServiceFlow ER diagram: logical entities, attributes, primary keys, foreign keys and cardinalities.
- Approved High-Level System Architecture: Next.js frontend, Python FastAPI backend and PostgreSQL database architecture.

