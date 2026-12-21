# Silverline ServiceFlow — Jira Implementation Flow & Team Assignment Guide

| Item | Details |
|---|---|
| Project | Silverline ServiceFlow: Integrated Repair, Field Service and Parts Accountability Management System |
| Module | CS304.3 — Advanced Database Management Systems |
| Project management | Jira Kanban |
| Team size | Six members |
| Frontend | Next.js, React, TypeScript, Tailwind CSS, shadcn/ui |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy 2.x |
| Database | PostgreSQL 17 |
| Database environment | Docker Compose |
| Migrations | Alembic |
| Application roles | Owner / Manager, Technician, Front Desk Staff |
| Document purpose | Task-by-task implementation order, exact Jira issue summaries, ownership, dependencies and parallel work |
| Scheduling | No calendar dates or week numbers are prescribed. Add dates in Jira after the team agrees on the actual schedule. |

---

## 1. How to use this guide

This document is the team's shared implementation playbook. Create the Jira Epics first, then create the Tasks/Stories under the correct Epic using the exact issue summaries below. Jira will generate its own issue keys; the reference IDs such as `M1-01` are stable labels from this guide and should be included in the Jira summary or description.

Each issue has:

- **Owner:** the one person accountable for completing it.
- **Description:** what must be implemented and why.
- **Depends on:** work that must be completed, or at least have an agreed interface/schema, before implementation can safely finish.
- **Can run alongside:** work that can proceed in parallel without creating conflicting changes.
- **Done when:** evidence required before the issue moves to Done.

Supporting members can contribute, review or provide API contracts. Keep one accountable assignee per Jira issue. Create sub-tasks only when they help divide implementation work inside one story.

## 2. Confirmed scope — important for every member

Silverline ServiceFlow is an **internal staff-only service management system**. It records and tracks customer service work performed by Silverline staff. Customers do not log in, self-register, use a customer portal or submit requests directly through the application.

Front Desk Staff records customer/contact details internally when receiving a service request. The `customer` table remains necessary to connect a person's contact details with devices and previous service jobs. This is internal record keeping, not a customer account or customer-registration feature.

The only three application roles are:

1. **Owner / Manager** — reviews and manages service work, assigns technicians, approves parts, manages staff access and views reports.
2. **Technician** — handles assigned mobile repairs or DTV/4G field work, records diagnosis/progress, requests parts and records consumption/returns.
3. **Front Desk Staff** — records service intake, customer contact/device details, looks up requests/jobs and records payments where authorized.

Mobile-repair and field-service technicians share the Technician role. Skills and job assignments distinguish their work. There is no separate Parts Controller role.

Out of scope: customer login/registration, customer self-service app, replacing the complete retail POS/accounting/payroll system, payment-gateway integration, supplier integration, GPS tracking, route optimization, AI fault diagnosis and automatic technician assignment.

## 3. Team members and ownership

| Member | Role | Owns |
|---|---|---|
| **M1 — Team Lead** | Team Lead, Database and Integration Lead | Repository standards, Docker PostgreSQL, schema baseline, migrations, advanced PostgreSQL features, integration and delivery coordination |
| **M2** | Frontend Developer | Next.js application, shared UI, three role dashboards, forms, tables, reports and frontend/API integration |
| **M3** | Backend and Security Developer | FastAPI foundation, authentication, authorization, common API conventions, staff-user APIs and reporting API foundation |
| **M4** | Service Management Developer | Internal customer/contact and device capture, service requests, job cards, diagnosis, status history, completion and service search |
| **M5** | Technician and Scheduling Developer | Technician profiles, skills, availability, assignments, appointments, visit outcomes, payment and warranty records |
| **M6** | Inventory and Parts Accountability Developer | Parts catalogue, stock locations/balances, requests, approvals, issue, consumption, returns, reconciliation and stock reports |

### Shared ownership rules

- M1 coordinates the shared database baseline. Every backend developer must understand and follow it.
- M2 owns shared frontend conventions. Domain developers must provide M2 with agreed field requirements and API contracts.
- M3 owns the common authentication and authorization mechanism. M4, M5 and M6 must use it in their own endpoints.
- M4, M5 and M6 own their module logic and module-level tests.
- Every developer tests their own changes and participates in integrated testing.
- M1 coordinates integration, but module owners fix defects in their own code.

---

## 4. Jira project setup

### 4.1 Create these Epics

Create the following Epics before adding the task backlog.

| Epic reference | Exact Jira Epic name | Primary owner | Supporting members |
|---|---|---|---|
| EP-01 | Project Foundation and Engineering Standards | M1 | M2, M3 |
| EP-02 | Staff Authentication and Authorization | M3 | M1, M2 |
| EP-03 | Frontend Application and Role-Based Interfaces | M2 | M3, M4, M5, M6 |
| EP-04 | Internal Service Intake and Job Management | M4 | M2, M3, M1 |
| EP-05 | Technician Management and Field Scheduling | M5 | M2, M3, M1 |
| EP-06 | Parts and Inventory Accountability | M6 | M1, M2, M3, M5 |
| EP-07 | Payments, Warranty and Service History | M5 | M2, M3, M4 |
| EP-08 | Advanced PostgreSQL Features and Data Integrity | M1 | M3, M4, M5, M6 |
| EP-09 | Reporting, Integration, Testing and Delivery | M1 (coordination) | All members |

### 4.2 Recommended Kanban workflow

Use these statuses (or map them to the closest statuses available in your Jira project):

`Backlog → To Do → In Progress → Code Review → Testing → Done`

- **Backlog:** captured but not yet ready.
- **To Do:** description, owner, acceptance criteria and dependencies are clear.
- **In Progress:** implementation has started.
- **Code Review:** pull request is open and linked to the Jira issue.
- **Testing:** review passed and the change is being checked in the integrated environment.
- **Done:** acceptance criteria pass, code is merged and test evidence is linked.

### 4.3 Jira issue naming convention

Use the exact summaries shown in this guide. Recommended format:

`[REFERENCE] Exact task title`

Example: `[M1-03] Configure PostgreSQL with Docker Compose`.

Create a **Task** for infrastructure/documentation work, a **Story** for a demonstrable feature, a **Sub-task** for a small implementation step within a parent issue and a **Bug** for a defect. Do not create duplicate tickets for the same work.

### 4.4 Required fields for every Jira issue

Each issue must have:

- Exact summary/title from this guide.
- Correct Epic.
- One accountable assignee.
- Description and scope.
- Testable acceptance criteria.
- Priority and component.
- Dependency links (`blocks`, `is blocked by` or `relates to`).
- Pull request link and test evidence before Done.

Suggested components: `frontend`, `backend`, `database`, `authentication`, `service-management`, `technician-scheduling`, `inventory`, `payments-warranty`, `reporting`, `testing`, `documentation`, `infrastructure`.

Suggested labels: `api-contract`, `db-migration`, `transaction-critical`, `security`, `integration`, `adbms-evidence`, `stakeholder-confirmation`.

---

# 5. Implementation flow at a glance

Follow the numbered stages in order. Work inside a stage can run in parallel where the table says it can. Do not skip the shared schema/API/security agreements.

```mermaid
flowchart TD
    A[Stage 1: Repository and engineering standards] --> B[Stage 2: Docker PostgreSQL and schema baseline]
    B --> C[Stage 3: Next.js and FastAPI foundations]
    C --> D[Stage 4: SQLAlchemy, Alembic and API conventions]
    D --> E[Stage 5: Staff authentication and RBAC]
    E --> F[Stage 6: Internal service intake and job cards]
    E --> G[Stage 7: Technician profiles, skills and availability]
    F --> H[Stage 8: Job assignment and appointment scheduling]
    G --> H
    H --> I[Stage 9: Diagnosis and job progress integration]
    I --> J[Stage 10: Parts catalogue, locations and request/approval]
    J --> K[Stage 11: Issue, consumption, return and reconciliation]
    F --> L[Stage 12: Payment, warranty and service history]
    K --> M[Stage 13: Job completion and closure checks]
    L --> M
    M --> N[Stage 14: Views, reporting and dashboards]
    N --> O[Stage 15: End-to-end, security, concurrency and recovery testing]
    O --> P[Stage 16: Final documentation and demonstration]
```

## 5.1 Parallel work lanes

| Lane | Members | What they do |
|---|---|---|
| Shared foundation | M1 | Repository, standards, Docker database, schema and migration coordination |
| Frontend foundation | M2 | Next.js setup and reusable UI shell; use mock data until APIs are ready |
| Backend foundation | M3 | FastAPI setup, database connection, authentication and common API conventions |
| Service requirements/module | M4 | Confirm service intake, customer/device capture, job and status rules; implement service APIs after schema/API baseline |
| Technician requirements/module | M5 | Confirm technician skills, availability, assignments and appointment rules; implement technician APIs after schema/API baseline |
| Inventory requirements/module | M6 | Confirm parts request, approval, issue, return, stock and reconciliation rules; implement inventory APIs after schema/API baseline |

**Important:** M4, M5 and M6 can analyse business rules and prepare API contracts while M1/M2/M3 establish the technical foundation. They should not independently invent table structures or create conflicting Alembic migrations.

---

# 6. Stage-by-stage Jira task implementation

## Stage 1 — Create the shared development foundation

**Goal:** All six members can access the repository and follow the same collaboration rules.

### 1.1 `[M1-01] Create the GitHub repository and collaboration workflow`
- **Epic:** EP-01
- **Owner:** M1
- **Description:** Create the central monorepo for `frontend/`, `backend/`, `database/`, `docs/` and infrastructure files. Add all team members and define how code is branched, reviewed and merged.
- **Implementation steps:** Create the repository; add six members; create `main` and `develop`; add a pull-request template; protect `main`; require review; add a starter README.
- **Depends on:** None.
- **Can run alongside:** M4-01, M5-01 and M6-01 analysis tasks may begin as stakeholder/workflow clarification, but code work should wait for the repository.
- **Done when:** All members have access; the folder structure exists; direct pushes to `main` are prevented; a test pull request can be opened, reviewed and merged into `develop`.

### 1.2 `[M1-02] Establish coding, naming and review standards`
- **Epic:** EP-01
- **Owner:** M1
- **Description:** Agree on conventions for Python, TypeScript, APIs, PostgreSQL, Git branches and code review so work from different members integrates cleanly.
- **Implementation steps:** Define Python formatting/type hints; TypeScript/component naming; API versioning and payload conventions; database naming; testing expectations; pull-request checklist; publish standards in `docs/`.
- **Depends on:** M1-01.
- **Can run alongside:** M2-01 and M3-01 may start once basic repository/folder conventions are available; M4/M5/M6 can continue requirements analysis.
- **Done when:** The standard is committed, reviewed by all members and used in new pull requests.

### 1.3 `[M1-03] Configure PostgreSQL with Docker Compose`
- **Epic:** EP-01
- **Owner:** M1
- **Description:** Create a reproducible PostgreSQL 17 development database in Docker Compose. Use environment variables for credentials and a named volume for persistent data.
- **Implementation steps:** Add the PostgreSQL service; configure database/user/password from environment; add `.env.example`; add a named volume and health check; document start/stop/log commands; test local connectivity.
- **Depends on:** M1-01.
- **Can run alongside:** M2-01, M3-01 and business-rule clarification by M4/M5/M6.
- **Done when:** `docker compose up -d` starts a healthy database; a local client can connect; ordinary `docker compose down` preserves the named volume; no real secrets are committed.

### 1.4 `[M1-04] Finalize the shared relational schema baseline`
- **Epic:** EP-01
- **Owner:** M1
- **Supporting:** M3, M4, M5, M6
- **Description:** Turn the approved ER diagram and database design documentation into the shared schema contract. Confirm names, data types, nullability, keys, relationships and business-rule decisions before model and migration work is split across developers.
- **Implementation steps:** Review tables with every backend/domain owner; resolve PostgreSQL reserved-word naming (for example, use `app_user` rather than `user`); confirm UUID/timestamp conventions; review nullable references and quantity precision; confirm the three roles; record unresolved decisions; publish the approved relational schema.
- **Depends on:** M1-02 and stakeholder review of the ER/database design.
- **Can run alongside:** M2-01 and M3-01; M4/M5/M6 should contribute schema feedback and confirm their workflow rules.
- **Done when:** M3–M6 approve the schema; every table has defined PK/FK/required constraints; three roles are documented; open questions are recorded rather than guessed.

**Stage 1 exit checkpoint:** The team has one repository, one agreed coding standard and one approved ER-to-relational-schema baseline. Do not let each module developer create a separate database design.

---

## Stage 2 — Initialize the frontend, backend and database tooling

**Goal:** The project runs locally and the backend can connect to the Docker PostgreSQL database.

### 2.1 `[M2-01] Initialize the Next.js frontend application`
- **Epic:** EP-03 | **Owner:** M2
- **Description:** Create the staff-facing Next.js App Router application with React and TypeScript. Configure Tailwind CSS, the agreed shadcn/ui components, linting, aliases and frontend environment variables.
- **Implementation steps:** Create Next.js project; configure TypeScript/App Router; configure Tailwind and UI components; create routes/components/features/services/hooks/types folders; configure API base URL; document local run commands.
- **Depends on:** M1-01 and M1-02.
- **Can run alongside:** M3-01, M1-03 and M1-04.
- **Done when:** Frontend runs locally; TypeScript/lint checks pass; shared placeholder page renders; API base URL is configurable; no database credentials exist in frontend code.

### 2.2 `[M3-01] Initialize the FastAPI backend project`
- **Epic:** EP-02 | **Owner:** M3
- **Description:** Create the Python/FastAPI backend with a maintainable structure for routers, schemas, models, services, repositories and core configuration.
- **Implementation steps:** Create Python project/dependency setup; add FastAPI entry point; create `/api/v1` router structure; configure environment-based settings; add logging and exception handling; add health endpoint; document local run/test commands.
- **Depends on:** M1-01 and M1-02.
- **Can run alongside:** M2-01, M1-03 and M1-04.
- **Done when:** FastAPI runs; health endpoint succeeds; OpenAPI docs load in development; settings come from environment variables; project structure follows conventions.

### 2.3 `[M3-02] Configure shared database connection and SQLAlchemy integration`
- **Epic:** EP-02 | **Owner:** M3
- **Description:** Connect FastAPI to Docker PostgreSQL using SQLAlchemy 2.x and provide a reusable request-scoped database session dependency.
- **Implementation steps:** Configure engine/session factory; load connection URL from environment; create reusable session dependency; test connection; handle session closure and rollback; document setup.
- **Depends on:** M1-03 and M3-01.
- **Can run alongside:** M2-02 and domain workflow analysis; coordinate with M1 on migration setup.
- **Done when:** FastAPI connects to PostgreSQL; a test verifies connectivity; sessions close correctly; failed transactions roll back; secrets remain outside Git.

### 2.4 `[M1-05] Establish database migration and seeding conventions`
- **Epic:** EP-01 | **Owner:** M1
- **Supporting:** M3
- **Description:** Configure Alembic and define how schema changes are created, reviewed, ordered and applied. Create the initial baseline migration and repeatable seed data for the standard roles.
- **Implementation steps:** Configure Alembic location; agree migration ownership/merge sequence; create the baseline migration after schema approval; add idempotent role seed data; document upgrade/downgrade/reset commands.
- **Depends on:** M1-03, M1-04, M3-01 and M3-02.
- **Can run alongside:** M2-02; M4/M5/M6 can prepare model/API implementation against the approved schema but must coordinate migrations.
- **Done when:** A clean database can be created using migrations; migrations apply successfully; Manager, Technician and Front Desk roles can be seeded repeatably; no undocumented manual schema changes are required.

### 2.5 `[M3-06] Define shared API response, pagination and error conventions`
- **Epic:** EP-02 | **Owner:** M3
- **Description:** Publish consistent rules for success responses, validation/business errors, pagination, sorting, filtering and versioning so all frontend and domain work uses the same API contract.
- **Implementation steps:** Define response examples; define error structure and HTTP status use; define pagination/filter parameters; define `/api/v1` conventions; publish examples and shared helpers where useful.
- **Depends on:** M3-01.
- **Can run alongside:** M2-02, M1-05 and module workflow design by M4/M5/M6.
- **Done when:** The conventions document and examples are committed; M4/M5/M6 agree to use them; internal exception details are not exposed to clients.

**Stage 2 exit checkpoint:** Next.js and FastAPI start locally, PostgreSQL runs in Docker, FastAPI connects to it, and migration/API conventions are agreed.

---

## Stage 3 — Build staff authentication and the shared application shell

**Goal:** Only the three internal roles can access the system, and every user enters through a consistent staff interface.

### 3.1 `[M3-03] Implement staff account authentication`
- **Epic:** EP-02 | **Owner:** M3
- **Description:** Implement secure login for internal staff accounts only. Use password hashing and the agreed JWT/session strategy. Do not create customer login or public signup.
- **Implementation steps:** Password hashing; login endpoint; signed access tokens; expiry/configuration; current-user endpoint; logout/invalidation approach; safe error responses.
- **Depends on:** M3-01, M3-02, M1-04 and M1-05.
- **Can run alongside:** M2-02 can build layout; M4/M5/M6 can continue module design.
- **Done when:** Active staff can log in; invalid credentials produce safe errors; password hashes are stored; tokens expire; inactive accounts are rejected; no customer authentication routes exist.

### 3.2 `[M3-04] Implement role-based authorization for the three roles`
- **Epic:** EP-02 | **Owner:** M3
- **Description:** Implement shared permission dependencies for Owner/Manager, Technician and Front Desk Staff. Define which operations each role may perform and ensure checks run in FastAPI, not only in the UI.
- **Implementation steps:** Load three roles; implement current-user/role dependencies; define permissions with M2/M4/M5/M6; protect manager-only approvals/assignments; protect technician work/parts actions; protect front-desk intake/payment actions; test allowed and denied operations.
- **Depends on:** M3-03 and approved permission matrix.
- **Can run alongside:** M2-03 can build login UI against the agreed API contract; M4/M5/M6 can implement unprotected schema/model work but must not mark protected endpoints complete before using RBAC.
- **Done when:** All three roles are represented; unauthorized API calls are rejected without changing data; every domain module can reuse the shared mechanism; permission tests pass.

### 3.3 `[M3-05] Implement user and role administration APIs`
- **Epic:** EP-02 | **Owner:** M3
- **Description:** Provide Manager-authorized endpoints to create, view, activate/deactivate and assign roles to internal staff accounts.
- **Implementation steps:** Staff create/list/detail endpoints; activate/deactivate; role assignment; unique identifier validation; authorization tests.
- **Depends on:** M3-03, M3-04, M1-04 and M1-05.
- **Can run alongside:** M2-03 and M2-04 UI work; M5-01 technician profile depends on this user-account foundation.
- **Done when:** Manager can manage staff accounts; only the three configured roles can be assigned; duplicates are rejected; inactive users cannot access protected routes; no customer user accounts are created.

### 3.4 `[M2-02] Build the shared application layout and navigation`
- **Epic:** EP-03 | **Owner:** M2
- **Description:** Build the shared authenticated layout for the three staff roles with navigation, page header, user menu, responsive behaviour and reusable UI elements.
- **Implementation steps:** Sidebar/top navigation; page shell; reusable controls/forms/tables/dialogs/status indicators; loading/empty/error/success states; user menu/logout control; responsive styling.
- **Depends on:** M2-01.
- **Can run alongside:** M3-03/M3-04 backend authentication; M2 can use a temporary development identity until real integration.
- **Done when:** Shared layout is reused across protected pages; navigation works at supported sizes; common components and UI states are available.

### 3.5 `[M2-03] Implement the staff login interface and session handling`
- **Epic:** EP-03 | **Owner:** M2
- **Description:** Build the staff login form and connect it to FastAPI. Handle valid/invalid credentials, protected routes, logout and expired sessions using the token/session approach agreed with M3.
- **Implementation steps:** Login form; API call; success/error handling; secure session/token handling decision; protected route handling; logout and expiry experience.
- **Depends on:** M2-01, M3-03 and M3-04. Agree token handling with M3 before final implementation.
- **Can run alongside:** M3-05 and M2-04.
- **Done when:** Staff can log in; invalid credentials show a safe message; protected pages require authentication; logout clears the session; no customer login is displayed.

**Stage 3 integration checkpoint — `[INT-01] Integrate staff authentication across the application`**
- **Epic:** EP-09 | **Primary owner:** M3 | **Supporting:** M2, M1
- **Description:** Connect Next.js login/session handling to FastAPI and verify protected pages and endpoints use the same identity and role model.
- **Depends on:** M2-03, M3-03 and M3-04.
- **Done when:** Manager, Technician and Front Desk can log in to role-appropriate pages; direct API calls without valid authentication are rejected; permissions are tested; no customer authentication exists.

**Stage 3 exit checkpoint:** Staff authentication works end to end and all three roles are enforced by the backend.

---

## Stage 4 — Implement internal service intake and job cards

**Goal:** Front Desk can record a service request, and an authorized Manager can turn it into a trackable job.

### 4.1 `[M4-01] Implement internal customer/contact record management`
- **Epic:** EP-04 | **Owner:** M4
- **Description:** Implement staff-only customer contact records used to identify customers and connect their service history. This is not a customer self-registration feature or customer account system.
- **Implementation steps:** Customer model/repository/schemas; lookup by agreed identifiers; create/update contact details during intake; duplicate handling; detail/history endpoint; validation tests.
- **Depends on:** M1-04, M1-05, M3-02, M3-04 and M3-06.
- **Can run alongside:** M4-02; M2-05 can prepare wireframes/mock screens.
- **Done when:** Authorized staff can search existing contacts and record contact details during intake; duplicate handling follows the agreed rule; records have no login credentials; a customer can link to multiple service requests.

### 4.2 `[M4-02] Implement device information management`
- **Epic:** EP-04 | **Owner:** M4
- **Description:** Implement optional device capture and lookup for service types that involve a customer device. Field installation/repair jobs may not require a device record.
- **Implementation steps:** Device model/schemas; customer relationship; device type/brand/model/serial/IMEI fields; search; uniqueness validation; tests for multiple devices and optional device cases.
- **Depends on:** M4-01, M1-04 and M1-05.
- **Can run alongside:** M4-03 design and M2-05 screen design; final request/device integration follows the API contract.
- **Done when:** Staff can record/find devices; customers may have multiple devices; services that do not require a device can omit it; references are valid.

### 4.3 `[M4-03] Implement service request intake API`
- **Epic:** EP-04 | **Owner:** M4
- **Description:** Implement internal service request creation by authorized staff. Capture service category, request channel, reported issue, customer/contact link and relevant device or service-location details. This is not a public customer-submission endpoint.
- **Implementation steps:** Request schema/validation; create endpoint; unique request number; link customer and optional device; record creating staff user/time; list/detail/status endpoints.
- **Depends on:** M4-01, M4-02, M3-04, M3-06, M1-04 and M1-05.
- **Can run alongside:** M2-05 and M2-06 can be built with agreed mock request data; M5/M6 can continue their module groundwork.
- **Done when:** Authorized staff can submit a valid request; unique request number is returned; customer/contact and optional device are linked; creator/time are recorded; invalid input/references are rejected.

### 4.4 `[M4-04] Implement service request review and job-card creation`
- **Epic:** EP-04 | **Owner:** M4
- **Description:** Implement the transition from an internal request to an operational job card. Capture job type, service mode, priority, estimate, target completion information and creator according to confirmed business rules.
- **Implementation steps:** Confirm one-request-to-job cardinality; create job from request; generate unique job number; capture required job fields; link creating user; implement request/job retrieval.
- **Depends on:** M4-03 and approved job workflow decisions.
- **Can run alongside:** M5-01/M5-02 technician profile and skills groundwork; M2-06 UI can be built with mock data.
- **Done when:** Authorized user can create a job from a valid request; job number is unique; source request is traceable; required fields are validated; no POS workflow is added.

### 4.5 `[M4-05] Implement diagnosis and work-performed records`
- **Epic:** EP-04 | **Owner:** M4
- **Supporting:** M5
- **Description:** Allow assigned technicians to record diagnosis findings, recommended actions, work performed and notes against a job. This records human technician findings and does not implement AI diagnosis.
- **Implementation steps:** Diagnosis model/schema; create/list endpoint; validate job/technician/permissions; timestamps and notes; support multiple records if confirmed; tests.
- **Depends on:** M4-04, M5-01/M5-04, M3-04, M1-04 and M1-05.
- **Can run alongside:** M5-04 once assignment data is ready; frontend details can be designed using mock data.
- **Done when:** Authorized assigned technician can record findings; every record links to the correct job and technician; unauthorized attribution is rejected; records are retrievable.

### 4.6 `[M4-06] Implement job status transition and status-history workflow`
- **Epic:** EP-04 | **Owner:** M4
- **Supporting:** M1, M5
- **Description:** Implement the agreed list of job statuses and allowed transitions. Every accepted transition must record previous/new status, actor, timestamp and optional note.
- **Implementation steps:** Confirm status list/transition matrix with Silverline and M5; implement update service/endpoint; validate role and transition; persist history; coordinate database trigger/history enforcement with M1; add valid/invalid transition tests.
- **Depends on:** M4-04, M3-04, M1-07 and confirmed workflow rules.
- **Can run alongside:** M5-06 assigned-work API once the status contract is agreed; M2-06 status timeline UI.
- **Done when:** Only allowed transitions succeed; each change creates a history record; actor/time are saved; invalid transitions do not partially update a job.

### 4.7 `[M4-07] Implement service completion and handover recording`
- **Epic:** EP-04 | **Owner:** M4
- **Supporting:** M5, M6
- **Description:** Implement the controlled completion/handover workflow, including outcome details and the required closure checks. Whether payment and full parts reconciliation must be completed before closure must be confirmed with Silverline.
- **Implementation steps:** Confirm completion/handover rules; implement outcome fields/endpoint; check required diagnosis/work details; coordinate outstanding parts conditions with M6; coordinate payment/warranty requirements with M5; test closure rules.
- **Depends on:** M4-05, M4-06, M6-08, M5-07 and confirmed business rules.
- **Can run alongside:** M5-07/M5-08 and M6-08 can be implemented separately; final closure integration waits for all required checks.
- **Done when:** Authorized user can complete/close a job only when mandatory conditions pass; completion time/actor/outcome are traceable; completed jobs remain searchable.

### 4.8 `[M4-08] Implement service request/job search and history endpoints`
- **Epic:** EP-04 | **Owner:** M4
- **Description:** Provide paginated and permission-controlled search for requests/jobs using agreed identifiers and filters, plus customer/device-linked history.
- **Implementation steps:** Request/job lists; filters by status/type/date/technician; customer/device service history endpoint; indexes with M1; tests for filters and authorization.
- **Depends on:** M4-01 through M4-06, M1-06 and M3-06.
- **Can run alongside:** M5/M6 reports and M2 list/filter interfaces.
- **Done when:** Authorized staff can find records; pagination/filter results are correct; history shows linked previous services; unauthorized record access is denied.

**Integration checkpoint — `[INT-02] Integrate the internal service intake workflow`**
- **Epic:** EP-09 | **Primary owner:** M4 | **Supporting:** M2, M3, M1
- **Description:** Verify the Front Desk service intake from Next.js through FastAPI into PostgreSQL, including customer/contact and relevant device details.
- **Depends on:** M2-05, M2-06, M4-01, M4-02 and M4-03.
- **Done when:** Front Desk can complete intake; records persist correctly; request number is returned; invalid data does not create partial records.

**Stage 4 exit checkpoint:** A service request can be recorded internally, converted to a job card and searched by authorized staff.

---

## Stage 5 — Implement technician management, assignments and scheduling

**Goal:** Manager can maintain technician profiles, assign jobs and schedule field visits; technicians can see their own assigned work.

### 5.1 `[M5-01] Implement technician profile management`
- **Epic:** EP-05 | **Owner:** M5
- **Description:** Create the technician-specific profile linked to an internal staff user. Login credentials and role membership remain in the shared `app_user`/role module.
- **Implementation steps:** Technician model/schema/repository; link to staff user; employee-code uniqueness; profile create/update/list/detail; employment status; tests.
- **Depends on:** M1-04, M1-05 and M3-05.
- **Can run alongside:** M4-03/M4-04 and M6-01 once shared schema/API foundation is ready.
- **Done when:** Manager can maintain profiles; each profile links to a valid staff account; duplicate profiles are prevented; employment status is usable by assignment logic.

### 5.2 `[M5-02] Implement technician skills management`
- **Epic:** EP-05 | **Owner:** M5
- **Description:** Maintain the skill catalogue and technician-skill relationships so mobile repair and DTV/4G work can be assigned by capability without creating more user roles.
- **Implementation steps:** Skill catalogue endpoints; technician-skill association; proficiency level; Manager authorization; duplicate/invalid association tests.
- **Depends on:** M5-01 and M3-04.
- **Can run alongside:** M5-03 and M4-04.
- **Done when:** A technician can have multiple skills; skills can be shared by technicians; authorized users maintain skills; assignment logic can query them.

### 5.3 `[M5-03] Implement technician availability management`
- **Epic:** EP-05 | **Owner:** M5
- **Description:** Record normal working availability windows and effective dates for scheduling. This is schedule information, not live presence or GPS tracking.
- **Implementation steps:** Create/update/list APIs; validate day and time ranges; effective dates; handle overlapping windows; tests.
- **Depends on:** M5-01 and M1-06.
- **Can run alongside:** M5-02 and M4 job lifecycle work.
- **Done when:** Availability is recorded and retrievable for a time window; invalid dates/times are rejected; data supports conflict checks.

### 5.4 `[M5-04] Implement job assignment workflow`
- **Epic:** EP-05 | **Owner:** M5
- **Description:** Allow Manager to assign one or more suitable technicians to a service job. Preserve who assigned, when, assignment role and assignment status. Confirm whether multiple technicians per job are required before finalizing constraints.
- **Implementation steps:** Assignment create/list/update; validate job and active technician; consider skills and availability; record actor/time; retain cancellation/replacement history.
- **Depends on:** M5-01, M5-02, M5-03, M4-04 and M3-04.
- **Can run alongside:** M2-07 screen development with mock data; M4-05/M4-06 once contracts are available.
- **Done when:** Only authorized Manager can assign; invalid/inactive references are rejected; assignment history is retained; confirmed multi-technician rule is supported.

### 5.5 `[M5-05] Implement field-service appointment scheduling`
- **Epic:** EP-05 | **Owner:** M5
- **Description:** Record customer-site visits for field-service jobs with technician, time window, status and scheduling user. Check availability and overlapping appointments. Do not implement automatic routes or GPS.
- **Implementation steps:** Appointment create/update/list; validate start/end; check availability and overlaps; record scheduler; retain reschedule/cancellation trace.
- **Depends on:** M5-03, M5-04, M4-04, M1-06 and M3-04.
- **Can run alongside:** M4 diagnosis/status implementation and M2-07 UI work.
- **Done when:** Manager can schedule a valid visit; end is after start; conflicts follow the agreed rule; job/technician links are valid; rescheduling/cancellation is traceable.

### 5.6 `[M5-06] Implement technician assigned-work and visit-outcome APIs`
- **Epic:** EP-05 | **Owner:** M5
- **Description:** Give technicians a work list limited to their authorized assignments and allow them to record visit outcomes/actual times where the business process requires it.
- **Implementation steps:** Assigned-job list; appointment details; visit start/end or outcome; notes/actual times; connect progress changes to M4 status lifecycle; authorization/data-scope tests.
- **Depends on:** M5-04, M5-05, M4-06 and M3-04.
- **Can run alongside:** M5-07/M5-08; M2-07 can use mock assignments.
- **Done when:** Technician sees authorized assigned work only; visit outcomes persist; cross-technician data access is restricted; status updates use M4's shared transition rules.

**Integration checkpoint — `[INT-03] Integrate job assignment and technician work tracking`**
- **Epic:** EP-09 | **Primary owner:** M5 | **Supporting:** M2, M3, M4
- **Description:** Verify Manager assignment, Technician assigned-work visibility and technician progress updates across the frontend, API and database.
- **Depends on:** M4-04, M4-06, M5-04, M5-06, M2-06 and M2-07.
- **Done when:** Assignment is persisted; the assigned technician sees the job; unauthorized technicians cannot access restricted work; progress appears in status history.

**Stage 5 exit checkpoint:** A Manager can assign a job and schedule field work; a Technician can view authorized assignments and record progress.

---

## Stage 6 — Implement parts and inventory accountability

**Goal:** Trace every part from shop stock to technician custody, consumption, return or approved adjustment. This is a critical transactional workflow.

### 6.1 `[M6-01] Implement parts catalogue management`
- **Epic:** EP-06 | **Owner:** M6
- **Description:** Create the service-parts catalogue with unique SKU, name, description, unit, reorder level and active status. This is not the complete retail/POS product catalogue.
- **Implementation steps:** Part model/schema/repository; create/update/list/detail; unique SKU validation; search and active filtering; confirm unit precision.
- **Depends on:** M1-04, M1-05, M3-02 and M3-04.
- **Can run alongside:** M4 service API work and M5 technician profiles.
- **Done when:** Manager can maintain parts; SKU is unique; inactive parts are excluded from new requests/issues under the agreed rules; details are retrievable.

### 6.2 `[M6-02] Implement stock locations and stock balance management`
- **Epic:** EP-06 | **Owner:** M6 | **Supporting:** M1
- **Description:** Represent shop stock and technician-custody locations. Maintain one current balance for each part/location combination, updated together with the corresponding movement record.
- **Implementation steps:** Location types and APIs; create shop location; associate technician locations; stock balance lookup; opening stock/adjustment process; coordinate ledger/balance approach with M1.
- **Depends on:** M6-01, M1-04, M1-05 and M3-04.
- **Can run alongside:** M6-03 design; M2-08 wireframes/mock screens.
- **Done when:** Part balances are separated by location; technician custody is visible; opening balance/adjustment has actor and reason; balances can be reconciled; no untraceable edit screen exists.

### 6.3 `[M6-03] Implement parts request creation with multiple request items`
- **Epic:** EP-06 | **Owner:** M6
- **Description:** Allow a Technician to request one or more parts against an assigned service job. Use a request header and separate request-item lines.
- **Implementation steps:** Request header endpoint; request item validation; link job and technician; verify technician's job assignment; validate positive quantities; list/detail/status APIs.
- **Depends on:** M6-01, M4-04, M5-04, M3-04, M1-04 and M1-05.
- **Can run alongside:** M6-02 and M2-08 UI design using mock data.
- **Done when:** Assigned technician can request multiple part lines for a valid job; references and quantities are validated; request status/time are retained.

### 6.4 `[M6-04] Implement Manager parts request approval and rejection`
- **Epic:** EP-06 | **Owner:** M6
- **Description:** Allow Manager to approve, partially approve or reject requested quantities according to agreed business rules. Record reviewer, review time and review note.
- **Implementation steps:** Review endpoint; Manager-only authorization; ensure approved quantity does not exceed requested quantity; item-level decision support; reviewer/time/note; prevent repeated conflicting decisions.
- **Depends on:** M6-03, M3-04 and M1-06.
- **Can run alongside:** M2-08 approval-screen work with mock data; M1-07 audit planning.
- **Done when:** Only Manager can approve/reject; approved quantity is valid; reviewer/time are recorded; issue cannot exceed approved quantity; request status reflects item decisions.

### 6.5 `[M6-05] Implement parts issue from shop stock to technician custody`
- **Epic:** EP-06 | **Owner:** M6 | **Supporting:** M1
- **Description:** Issue approved parts from shop stock to technician custody against a job. Validate remaining approved quantity and available stock. Update source/destination balances and write movement records atomically.
- **Implementation steps:** Issue header/items; validate approvals and quantities; lock/check source balance; update both locations in one transaction; write movement rows; record issuer/receiver/time; implement rollback/error handling.
- **Depends on:** M6-02, M6-04, M5-01, M4-04, M1-08 and M3-04.
- **Can run alongside:** M2-08 issue UI after API contract; M1 prepares procedure/transaction testing.
- **Done when:** Only approved quantities can be issued; insufficient stock is rejected; source/destination balances change atomically; every line produces a movement record; multi-line failure leaves no partial inconsistent state.

### 6.6 `[M6-06] Implement parts consumption recording`
- **Epic:** EP-06 | **Owner:** M6 | **Supporting:** M1
- **Description:** Allow Technician to record issued parts consumed on the related job. Reduce technician custody and record a movement. Consumption cannot exceed remaining issued custody.
- **Implementation steps:** Consumption endpoint; validate issue/job/technician link; calculate outstanding amount; lock/update custody atomically; create consumption and movement records; add boundary and concurrency tests.
- **Depends on:** M6-05, M1-08 and M3-04.
- **Can run alongside:** M6-07 design, M1-10 concurrency-test preparation and M2-08 consumption UI using mock data. M1-10 is a verification task for the completed transactional operations, not a prerequisite for writing the consumption feature.
- **Done when:** Consumption is linked to an issue line/job; quantity is positive and within outstanding custody; custody decreases correctly; movement exists; concurrent over-consumption is prevented.

### 6.7 `[M6-07] Implement unused and damaged parts returns`
- **Epic:** EP-06 | **Owner:** M6 | **Supporting:** M1
- **Description:** Allow Technician to return unused or damaged parts to an authorized location. Record condition and receiver. Damaged parts must not automatically be counted as usable stock.
- **Implementation steps:** Return header/item endpoints; validate against outstanding custody; record condition; update custody and destination balance according to policy; write movements; record receiver/time; test over-return and damage handling.
- **Depends on:** M6-05, M1-08 and M3-04.
- **Can run alongside:** M1-10 concurrency-test preparation and M2-08 return UI. M1-10 verifies the finished issue/consumption/return operations; it should not block their initial implementation.
- **Done when:** Return references original issue; quantity cannot exceed outstanding; condition and receiver are recorded; balance/movement/custody update atomically; damaged stock follows policy.

### 6.8 `[M6-08] Implement outstanding custody and parts reconciliation`
- **Epic:** EP-06 | **Owner:** M6 | **Supporting:** M1, M4
- **Description:** Calculate remaining parts held by each technician for each issue line: issued minus consumed minus returned. Keep unresolved custody visible and define approved handling for lost/damaged/adjusted parts.
- **Implementation steps:** Outstanding quantity query; technician custody report; identify discrepancies; confirm adjustment rules; coordinate job closure gate with M4; add reconciliation tests.
- **Depends on:** M6-05, M6-06, M6-07 and the confirmed reconciliation/job-closure rules from M4.
- **Can run alongside:** M1-09 reporting-view development, M6-09 movement reporting and M2-08 custody UI. The calculation of outstanding custody must not wait for a reporting view; the view can consume the completed calculation or underlying ledger.
- **Done when:** Outstanding quantities are derived from transaction records; no negative quantity is possible; unresolved balances remain visible; adjustments are authorized and auditable; job closure follows the confirmed rule.

### 6.9 `[M6-09] Implement stock movement history and inventory reports`
- **Epic:** EP-06 | **Owner:** M6 | **Supporting:** M1, M2, M3
- **Description:** Provide a chronological ledger and searchable reports for receipts/opening balances, issues, consumption, returns and approved adjustments.
- **Implementation steps:** Movement list/detail; filters by part/location/technician/job/type/date; stock-by-location report; technician custody report; low-stock report if required; coordinate indexes/views with M1.
- **Depends on:** M6-02 through M6-08, M1-06 and M1-09.
- **Can run alongside:** M2-10 report UI and M3-07 reporting API after the report contract is agreed.
- **Done when:** Every movement is traceable; reports reconcile to balances; authorized staff can filter history; ordinary CRUD cannot edit historical movement records.

**Integration checkpoint — `[INT-04] Integrate end-to-end parts accountability`**
- **Epic:** EP-09 | **Primary owner:** M6 | **Supporting:** M1, M2, M3, M4, M5
- **Description:** Demonstrate the full parts lifecycle from Technician request through Manager decision, issue, consumption, return and reconciliation.
- **Depends on:** M6-03 through M6-09, M1-08 and M1-10.
- **Done when:** The request is linked to a job/technician; approval is enforced; issue updates balances atomically; consumption and return update custody; movement history reconciles; concurrent operations cannot create negative stock or over-consumption.

**Stage 6 exit checkpoint:** The team can demonstrate an auditable parts lifecycle and prove stock/custody integrity with database tests.

---

## Stage 7 — Implement payments, warranty and service history

**Goal:** Record service-related financial and warranty information without expanding into a full accounting/POS system.

### 7.1 `[M5-07] Implement service payment recording`
- **Epic:** EP-07 | **Owner:** M5 | **Supporting:** M2, M3, M4
- **Description:** Record payments received for service jobs, including amount, method, status, time and recording staff user. Confirm partial payments/refunds/status rules with Silverline. This is not payment-gateway integration or full accounting.
- **Implementation steps:** Confirm methods/statuses; payment create/list/detail endpoints; link to job and staff user; validate positive amounts; support multiple records if approved; tests.
- **Depends on:** M4-04, M3-04, M1-04 and M1-05; stakeholder confirmation.
- **Can run alongside:** M5-08 and M4-07 design; M2-09 screen work with mock data.
- **Done when:** Authorized staff can record payments; details and actor/time are retained; payment links to valid job; reports can retrieve payment data; no gateway/full accounting features are added.

### 7.2 `[M5-08] Implement warranty record management`
- **Epic:** EP-07 | **Owner:** M5 | **Supporting:** M2, M3, M4
- **Description:** Record warranty coverage linked to a device, service job or both according to Silverline policy. Store warranty type, dates, terms and status.
- **Implementation steps:** Confirm warranty rules; create/update/list APIs; validate date ranges; link to valid device/job; support lookup in service history; tests.
- **Depends on:** M4-01, M4-02, M4-04, M1-04, M1-05 and M3-04; stakeholder confirmation.
- **Can run alongside:** M5-07 and M4-08 history work.
- **Done when:** Authorized staff can record/retrieve warranties; references are valid; dates are valid; coverage appears in service history.

**Integration checkpoint — `[INT-05] Integrate payment, warranty and job closure`**
- **Epic:** EP-09 | **Primary owner:** M5 | **Supporting:** M2, M3, M4, M6
- **Description:** Verify payments and warranty data are linked to the correct job/device and that job closure follows confirmed service and parts-reconciliation conditions.
- **Depends on:** M4-07, M5-07, M5-08 and M6-08.
- **Done when:** Payment is linked to the job and recording user; warranty is linked correctly; data appears in service history; closure applies the approved rules.

---

## Stage 8 — Implement advanced PostgreSQL features and reporting foundations

**Goal:** Demonstrate ADBMS concepts as real parts of the system, not isolated database exercises.

### 8.1 `[M1-06] Implement database integrity constraints and indexes`
- **Epic:** EP-08 | **Owner:** M1 | **Supporting:** M3, M4, M5, M6
- **Description:** Add database-enforced referential and business integrity constraints, plus indexes for real search/report patterns.
- **Implementation steps:** PK/FK/unique/not-null rules; checks for positive/non-negative values and valid dates; indexes for job number/status/customer/device/technician schedule/stock movement; review nullable relationships and delete rules; document rationale.
- **Depends on:** M1-04 and M1-05; coordinate table details with M4/M5/M6.
- **Can run alongside:** Domain CRUD/API development after the schema is stable. Add indexes when query patterns are known.
- **Done when:** Invalid references/values fail at PostgreSQL; unique identifiers cannot duplicate; constraints/indexes are in migrations; integrity tests prove expected failures.

### 8.2 `[M1-07] Implement job status history and audit logging`
- **Epic:** EP-08 | **Owner:** M1 | **Supporting:** M4, M5, M6
- **Description:** Make job status transitions and agreed sensitive actions traceable. Keep job status history distinct from the broader audit log. Do not store passwords, tokens or secrets in audit payloads.
- **Implementation steps:** Confirm events; implement transition history operation/trigger; define audit event names; record actor and timestamps; store appropriate before/after JSONB values; define access/retention rules.
- **Depends on:** M1-04, M1-05 and M4-06. Parts/payment audit items depend on M6/M5 operations.
- **Can run alongside:** M4-06, M6-04/M6-05 and M5-07 as each module's event contract is agreed.
- **Done when:** Accepted status transitions create history; actor/time are stored; critical operations create audit events; ordinary UI cannot edit audit history; secrets are excluded.

### 8.3 `[M1-08] Implement controlled database functions or procedures for critical operations`
- **Epic:** EP-08 | **Owner:** M1 | **Supporting:** M6, M3
- **Description:** Implement selected PostgreSQL functions/procedures where database-side atomic enforcement is valuable, especially a parts issue or reconciliation operation. Coordinate with M6 to avoid duplicate/conflicting business logic.
- **Implementation steps:** Select operation with M6; define parameters/results/failures; implement transaction-safe SQL; call through FastAPI service; document responsibilities between API and database; write positive/negative SQL tests.
- **Depends on:** M1-04, M1-05 and M6 workflow design.
- **Can run alongside:** M6-01 through M6-04 design/catalogue work. Actual procedure testing requires the selected operation.
- **Done when:** Selected operation is atomic; invalid quantity/state is rejected; failures roll back; API translates errors safely; SQL test evidence is available.

### 8.4 `[M1-09] Implement reporting views and materialized views`
- **Epic:** EP-08 | **Owner:** M1 | **Supporting:** M2, M3, M4, M5, M6
- **Description:** Create reusable SQL views for current operational reports and materialized views only where refreshable stored summaries are justified.
- **Implementation steps:** Agree reports; create open/overdue job view; technician workload view; parts balances-by-location view; service/payment summary; define materialized-view refresh strategy if needed.
- **Depends on:** Relevant M4/M5/M6 data structures and confirmed report requirements.
- **Can run alongside:** Core modules; define report outputs early, implement views after fields and sample data are available.
- **Done when:** Views have documented purpose and tests; totals reconcile to source records; refresh strategy exists for materialized views; M3 can expose permitted reports.

### 8.5 `[M1-10] Test transaction isolation, locking and concurrent stock operations`
- **Epic:** EP-08 | **Owner:** M1 | **Supporting:** M6
- **Description:** Prove concurrent issues/consumption/returns cannot cause negative stock or exceed outstanding custody. Select suitable locking/isolation and retry/rejection behaviour.
- **Implementation steps:** Identify race conditions; design reproducible concurrent test; implement locking strategy with M6; test two simultaneous issues; test simultaneous consumption/return; document guarantees and outcomes.
- **Depends on:** M6-05, M6-06, M6-07 and M1-06.
- **Can run alongside:** M6 implementation can proceed; full concurrency test waits for transactional operations.
- **Done when:** Concurrent tests prove stock cannot go negative or be over-consumed/returned; conflicting operations are serialized/rejected/retried by the agreed strategy; evidence is documented.

### 8.6 `[M1-11] Configure and test database backup and restoration`
- **Epic:** EP-08 | **Owner:** M1 | **Supporting:** M3
- **Description:** Document a practical PostgreSQL backup procedure and prove that the backup can be restored to a separate test environment.
- **Implementation steps:** Choose backup approach; document backup/restore commands; create test backup; restore into clean environment; verify selected records and relationships; document handling/limitations.
- **Depends on:** M1-03 and working integrated database.
- **Can run alongside:** Later integration and report development.
- **Done when:** Backup is created; restore succeeds in a clean environment; selected records/relationships match; another member can repeat the procedure.

---

## Stage 9 — Build reporting APIs and user interfaces

**Goal:** Expose accurate role-appropriate operational information to the Manager, Technician and Front Desk.

### 9.1 `[M3-07] Implement dashboard and reporting API foundation`
- **Epic:** EP-02 | **Owner:** M3 | **Supporting:** M1, M2, M4, M5, M6
- **Description:** Provide role-appropriate dashboard/report APIs using approved database views or source queries. Agree metrics and filters with M1 and M2.
- **Implementation steps:** Define metrics; Manager endpoint; Technician endpoint for assigned work/custody; Front Desk endpoint for intake/request tracking; date/pagination filters; role visibility.
- **Depends on:** M3-04, M1-09 and sufficient data from M4/M5/M6.
- **Can run alongside:** M2-04 and M2-10 UI work using mock data.
- **Done when:** Each role receives permitted metrics only; metrics trace to source records/views; date ranges and empty data are handled; tests match known sample data.

### 9.2 `[M2-04] Build role-based dashboards`
- **Epic:** EP-03 | **Owner:** M2 | **Supporting:** M3, M4, M5, M6
- **Description:** Build three dashboard experiences: Manager (pending/overdue jobs, allocation, approvals, service summaries), Technician (assigned jobs, appointments, outstanding custody) and Front Desk (service intake shortcuts and request/job lookup).
- **Implementation steps:** Create dashboard pages/cards; role-aware navigation; connect APIs when ready; create loading/empty/error states; use mock data before endpoints are complete.
- **Depends on:** M2-02; real data depends on M3-07 and relevant module APIs.
- **Can run alongside:** Almost all backend domain implementation using mock data.
- **Done when:** Each role sees correct dashboard; data comes through documented APIs; actions/navigation respect roles; values are traceable to API fields.

### 9.3 `[M2-10] Build reports and search/filter interfaces`
- **Epic:** EP-03 | **Owner:** M2 | **Supporting:** M1, M3, M4, M5, M6
- **Description:** Build report pages and reusable filters for open/pending/overdue jobs, technician workload, parts movement/outstanding custody and service income/payment summaries.
- **Implementation steps:** Build report views; date/status/technician filters; pagination; empty/error states; connect to reporting endpoints.
- **Depends on:** M1-09, M3-07 and relevant service/inventory/payment modules.
- **Can run alongside:** M1-09 and M3-07 once report contract is agreed; use mock results for layout.
- **Done when:** Report pages use documented endpoints; filters return correct records; role visibility is applied; values reconcile with test data.

**Stage 9 exit checkpoint:** The Manager can review job status, technician workload, parts custody and service income; technicians/front desk see only relevant dashboard information.

---

## Stage 10 — Complete frontend feature screens and connect all APIs

The following M2 stories may be developed earlier with mock data. Their final acceptance requires real API integration and role checks.

### 10.1 `[M2-05] Build internal customer and device information screens`
- **Epic:** EP-03 | **Owner:** M2 | **Description:** Build staff-only customer search/detail and customer/device information capture as part of service intake. Do not build customer signup or a customer portal.
- **Depends on:** M2-02 and M4-01/M4-02 API contracts.
- **Can run alongside:** M4-01/M4-02 backend work using mock data.
- **Done when:** Authenticated staff can find existing customer/device information and capture details during internal intake; customers have no login/account.

### 10.2 `[M2-06] Build service request and job management screens`
- **Epic:** EP-03 | **Owner:** M2 | **Description:** Build service intake, request list/detail, job card list/detail, diagnosis/notes and chronological status timeline. Show actions appropriate to each role.
- **Depends on:** M2-02, M4 API contracts and M5 technician views where relevant.
- **Can run alongside:** M4-03 through M4-06 using mock data until endpoints are ready.
- **Done when:** Staff can submit/view service requests and jobs; timeline is chronological; validation errors are clear; backend remains the authority for permissions.

### 10.3 `[M2-07] Build technician assignment and appointment screens`
- **Epic:** EP-03 | **Owner:** M2 | **Description:** Build Manager screens for technician lookup, skills/availability, job assignment and appointments, plus Technician assigned-work screens.
- **Depends on:** M2-02 and M5 API contracts.
- **Can run alongside:** M5-01 through M5-05 with mock data.
- **Done when:** Manager can submit assignments/appointments; conflicts are displayed; Technician sees authorized assigned jobs; no GPS/automatic route feature is implied.

### 10.4 `[M2-08] Build parts request, approval and custody screens`
- **Epic:** EP-03 | **Owner:** M2 | **Description:** Build catalogue/stock views, technician multi-line parts request, Manager approval, issue details, consumption, returns, custody and movement history screens.
- **Depends on:** M2-02, M6 API contracts and M3 authorization.
- **Can run alongside:** M6-01 through M6-09 using mock data.
- **Done when:** Request, approval, issue, consumption, return and outstanding quantities are distinguishable; UI cannot bypass server-side quantity checks; history is visible to authorized users.

### 10.5 `[M2-09] Build payment, warranty and service-history screens`
- **Epic:** EP-03 | **Owner:** M2 | **Description:** Build payment entry/history, status/balance, warranty details and customer/device-linked service history views. Do not represent this as an accounting system or online payment gateway.
- **Depends on:** M2-02, M5-07/M5-08 APIs and M4 history endpoints.
- **Can run alongside:** M5-07/M5-08 and M4-08 using mock data.
- **Done when:** Authorized staff can record/view payments; warranty coverage appears; history is linked correctly; no customer login or payment gateway appears.

---

## Stage 11 — Finalize job closure and end-to-end integration

### 11.1 `[INT-05] Integrate payment, warranty and job closure`
- **Epic:** EP-09 | **Primary owner:** M5 | **Supporting:** M2, M3, M4, M6
- **Description:** Verify payment and warranty records are connected to the correct job/device and closure obeys agreed service and parts-reconciliation conditions.
- **Depends on:** M4-07, M5-07, M5-08 and M6-08.
- **Done when:** Payment, warranty, history and job closure work together using the approved rules.

### 11.2 `[INT-06] Complete integrated role and workflow testing`
- **Epic:** EP-09 | **Primary owner:** M1 (coordination) | **Supporting:** All members
- **Description:** Run end-to-end test scenarios for each role and the main workflows. Each module owner fixes defects in their module; defects are recorded as Jira Bugs and retested.
- **Test scenarios:** Manager reviews requests/assigns jobs/approves parts/views reports; Front Desk records service intake/searches jobs/records authorized payments; Technician views assigned work/updates diagnosis and progress/requests parts/records consumption and returns; full job closure; unauthorized access and invalid quantity cases.
- **Depends on:** INT-01 through INT-05 and all core feature stories.
- **Done when:** Role scenarios, service intake-to-completion and parts request-to-reconciliation pass; payment/warranty scenarios pass against confirmed rules; critical/major defects are fixed or explicitly accepted/documented.

### 11.3 `[M1-12] Coordinate cross-module integration`
- **Epic:** EP-09 | **Owner:** M1 | **Supporting:** All members
- **Description:** Maintain the integration checklist and coordinate API contracts, migrations, authentication dependencies and end-to-end workflow verification. M1 coordinates; module owners repair their own defects.
- **Implementation steps:** Track integration status; review contract changes; coordinate migration order; ensure each feature has PR/test evidence; run integration sessions; create/link Bugs and blockers.
- **Depends on:** Core module stories, with integration performed incrementally throughout development.
- **Can run alongside:** All stages after foundations. This is an ongoing coordination issue, not a task to postpone until the end.
- **Done when:** Core workflows work across Next.js/FastAPI/PostgreSQL; no unresolved migration conflicts remain; defects have owners; evidence is linked in Jira.

### 11.4 `[INT-07] Prepare final deployment and technical handover`
- **Epic:** EP-09 | **Primary owner:** M1 | **Supporting:** M2, M3, M6
- **Description:** Prepare the agreed deployment/demo environment and ensure another member can install it using repository instructions. Include migrations, environment configuration, role seeds, synthetic test data and backup/restore instructions.
- **Depends on:** M1-03, M1-05, M1-11, M2-01, M3-01 and required integrated features.
- **Done when:** A clean environment can be built using documentation; frontend/backend/database connect; migrations and role seeds work; secrets are not committed; synthetic data is labelled; backup/restore guidance exists.

### 11.5 `[M1-13] Coordinate final technical documentation and demonstration`
- **Epic:** EP-09 | **Owner:** M1 | **Supporting:** All members
- **Description:** Gather verified technical documentation and evidence from module owners and prepare a reliable demonstration of business workflows and ADBMS features.
- **Implementation steps:** Collect final architecture/ER diagrams; API/setup docs; test evidence; prepare role test accounts and demo flow; label synthetic data; record limitations and open decisions.
- **Depends on:** Core implementation, testing and deployment tasks.
- **Done when:** A new developer can follow setup instructions; diagrams and API docs are available; demo covers key workflows and database features; all presented results have evidence.

---

# 7. Cross-member integration task register

Create these exact Jira issues under EP-09. They are formal checkpoints, not substitutes for the module stories.

| Exact Jira issue summary | Primary owner | Supporting members | Dependency |
|---|---|---|---|
| `[INT-01] Integrate staff authentication across the application` | M3 | M2, M1 | M2-03, M3-03, M3-04 |
| `[INT-02] Integrate the internal service intake workflow` | M4 | M2, M3, M1 | M2-05, M2-06, M4-01, M4-02, M4-03 |
| `[INT-03] Integrate job assignment and technician work tracking` | M5 | M2, M3, M4 | M4-04, M4-06, M5-04, M5-06, M2-06, M2-07 |
| `[INT-04] Integrate end-to-end parts accountability` | M6 | M1, M2, M3, M4, M5 | M6-03 to M6-09, M1-08, M1-10 |
| `[INT-05] Integrate payment, warranty and job closure` | M5 | M2, M3, M4, M6 | M4-07, M5-07, M5-08, M6-08 |
| `[INT-06] Complete integrated role and workflow testing` | M1 (coordination) | All | INT-01 through INT-05 |
| `[INT-07] Prepare final deployment and technical handover` | M1 | M2, M3, M6 | Deployment prerequisites and integrated features |

---

# 8. Which tasks can be implemented together?

Use this table to prevent unnecessary waiting while protecting important dependencies.

| Parallel group | Work that can happen at the same time | Conditions / coordination |
|---|---|---|
| **P1 — Foundation setup** | M1-01/M1-02; M2-01; M3-01; M4/M5/M6 stakeholder workflow analysis | M2/M3 start from the agreed repo structure. M4/M5/M6 clarify rules; do not create independent schema changes. |
| **P2 — Database and app foundations** | M1-03; M1-04 review; M2-01; M3-01 | M1-04 must be reviewed by all domain owners. |
| **P3 — Connect the backend** | M3-02; M1-05; M2-02; M3-06 | M3-02 requires Docker PostgreSQL and FastAPI. Migration baseline requires approved schema. |
| **P4 — Auth and role UI** | M3-03/M3-04; M2-02/M2-03; M4/M5/M6 module design | M2-03 final integration depends on M3 auth contracts. Domain endpoints must use RBAC before acceptance. |
| **P5 — Core service and technician groundwork** | M4-01/M4-02/M4-03; M5-01/M5-02/M5-03; M6-01/M6-02; M2-05/M2-06 mock UI | Must use approved schema/API conventions. Job assignment waits for M4-04. |
| **P6 — Assignment and job execution** | M4-05/M4-06; M5-04/M5-05/M5-06; M2-07 | M5-04 needs job-card API; diagnosis/status must use agreed technician/job relationships. |
| **P7 — Parts workflow** | M6-03/M6-04; M1-07/M1-08 preparation; M2-08 mock UI | Parts issue waits for approved request, stock locations and transactional rules. |
| **P8 — Parts transactions** | M6-05; M1-08; M1-10 test preparation; M2-08 integration | Issue must be atomic and linked to approved quantities. Consumption/return follow issue implementation. |
| **P9 — Completion and financial records** | M5-07/M5-08; M4-07 design; M6-08 reconciliation | Final job closure waits for confirmed payment/reconciliation requirements. |
| **P10 — Reporting and validation** | M1-09; M3-07; M2-04/M2-10; M6-09 | Views/APIs/screens can be designed in parallel; final reports require real data and reconciliation tests. |

**Do not run these in parallel without coordination:**

- Do not have multiple developers create unrelated Alembic migration heads from the same revision.
- Do not let M6 and M1 implement two competing stock-update paths.
- Do not let M4 and M5 define separate job status lists.
- Do not let M2 invent API field names independently from M3/M4/M5/M6.
- Do not treat UI hiding as authorization; FastAPI must enforce permissions.

---

# 9. First Jira batch to move into To Do / In Progress

Create the Epics first. Then add these initial issues. This is the recommended first active batch—not the entire backlog.

| Exact Jira issue summary | Assignee | Initial status | Notes |
|---|---|---|---|
| `[M1-01] Create the GitHub repository and collaboration workflow` | M1 | In Progress | First shared task |
| `[M1-02] Establish coding, naming and review standards` | M1 | To Do | Starts after repository is available |
| `[M1-03] Configure PostgreSQL with Docker Compose` | M1 | To Do | Can start after repository |
| `[M1-04] Finalize the shared relational schema baseline` | M1 | To Do | Review with M3–M6; use stakeholder confirmation |
| `[M2-01] Initialize the Next.js frontend application` | M2 | To Do | Can run alongside Docker/schema tasks |
| `[M3-01] Initialize the FastAPI backend project` | M3 | To Do | Can run alongside frontend setup |
| `[M4-01] Implement internal customer/contact record management` | M4 | Backlog / Analysis | First confirm duplicate/customer capture rules; implementation after schema/API setup |
| `[M5-01] Implement technician profile management` | M5 | Backlog / Analysis | Confirm staff account/profile relationship; implement after M3-05 |
| `[M6-01] Implement parts catalogue management` | M6 | Backlog / Analysis | Confirm part units and quantity precision; implement after schema/API setup |
| `[M4-03] Implement service request intake API` | M4 | Backlog | Depends on M4-01/M4-02 and backend/security foundation |

Do not move every future issue into In Progress. Keep later stories in Backlog until their dependencies and acceptance criteria are ready.

---

# 10. First complete vertical slice to demonstrate

The first end-to-end feature should prove that the architecture works before the team implements the more complicated parts ledger.

```mermaid
sequenceDiagram
    actor FD as Front Desk Staff
    participant UI as Next.js
    participant API as FastAPI
    participant DB as PostgreSQL
    actor M as Manager
    actor T as Technician

    FD->>UI: Enter customer/contact and service details
    UI->>API: Submit internal service request
    API->>DB: Save customer/contact, device if relevant, request
    DB-->>API: Request number and saved record
    API-->>UI: Success response
    UI-->>FD: Display created request
    M->>UI: Review request and create job card
    UI->>API: Create job from request
    API->>DB: Save job card
    DB-->>API: Job number
    M->>UI: Assign technician
    UI->>API: Create assignment
    API->>DB: Save assignment
    T->>UI: View assigned job and update progress
    UI->>API: Submit status update
    API->>DB: Update job and append status history
    DB-->>API: Updated status
    API-->>UI: Updated job details
```

Create or use these Jira issues for the first vertical slice:

1. `[M4-01] Implement internal customer/contact record management`
2. `[M4-02] Implement device information management`
3. `[M4-03] Implement service request intake API`
4. `[M4-04] Implement service request review and job-card creation`
5. `[M5-01] Implement technician profile management`
6. `[M5-04] Implement job assignment workflow`
7. `[M4-06] Implement job status transition and status-history workflow`
8. `[M2-05] Build internal customer and device information screens`
9. `[M2-06] Build service request and job management screens`
10. `[M2-07] Build technician assignment and appointment screens`
11. `[INT-02] Integrate the internal service intake workflow`
12. `[INT-03] Integrate job assignment and technician work tracking`

The API/security foundation (`M3-01`, `M3-02`, `M3-03`, `M3-04`, `M3-06`) and database foundation (`M1-03`, `M1-04`, `M1-05`) are prerequisites. Some UI work may use mock data while APIs are being completed.

**Acceptance demonstration:** Front Desk records a service request; Manager creates a job and assigns a technician; Technician views that assigned job and updates progress; the data and status history are visible in PostgreSQL.

---

# 11. Definition of Ready and Definition of Done

## Definition of Ready — before moving Backlog to To Do

- Business purpose and expected result are understood.
- Description and scope are written.
- Acceptance criteria are observable and testable.
- One accountable assignee is selected.
- Parent Epic, component and priority are set.
- Dependencies are linked in Jira.
- Related schema/API/UI contract is available, or this issue explicitly owns producing it.
- Unconfirmed business rules are recorded as clarification tasks.
- The work is small enough to complete and review as one coherent outcome.

## Definition of Done — before moving Testing to Done

- All acceptance criteria pass.
- Code follows shared project standards.
- Relevant unit/API/UI/database tests pass.
- Authorization and invalid-input behaviour are tested where applicable.
- Database changes are committed as reviewed Alembic migrations.
- API/documentation updates are included where needed.
- Pull request is reviewed and merged into the agreed integration branch.
- Feature is checked in the integrated environment.
- No unresolved critical defect remains.
- Jira issue contains PR link and test evidence.

A task is not Done simply because code has been written or pushed to a branch.

---

# 12. Team collaboration and integration rules

1. Use `main` for stable code and `develop` for integrated work. Feature branches should be linked to Jira issue references.
2. Every PR must reference its Jira issue and explain what changed, how it was tested and any migration/API impact.
3. M1 coordinates shared schema and migration order. No undocumented manual schema changes.
4. M3 owns shared authentication/RBAC. Every domain endpoint must enforce authorization server-side.
5. M2 may use mock data to build screens, but must use the agreed API contract and connect real endpoints before acceptance.
6. M4, M5 and M6 must agree on shared entities and statuses before implementing cross-module logic.
7. Stock balances and stock movement ledger updates must occur in the same database transaction.
8. Do not commit `.env` files, passwords, tokens or real customer information. Use synthetic test data unless Silverline has explicitly authorized otherwise.
9. Each module owner writes and maintains tests for their features.
10. M1 runs integration reviews, but the relevant module owner fixes their own bugs.

## 12.1 Daily Kanban routine

Each member should update Jira when work changes state. At the daily stand-up, each member reports:

1. Which issue did I complete or move forward?
2. Which issue am I working on next?
3. What dependency or blocker needs help?

During review, demonstrate the actual working feature and check acceptance criteria. Convert defects into Jira Bugs and assign them to the correct module owner.

---

# 13. Business decisions that must be confirmed with Silverline

Create clarification Tasks under the relevant Epic and link them to affected implementation issues. Do not let developers silently invent operational rules.

| Decision to confirm | Why it matters | Members to involve |
|---|---|---|
| How should staff identify an existing customer: phone number, name or another identifier? | Duplicate handling and customer history | M4, M1, Front Desk |
| Is a device required for every service category? | Field DTV/4G jobs may not have a customer-owned device record | M4, M1 |
| Can one service request create multiple job cards? | Request/job cardinality | M4, M1 |
| What are the exact job statuses and allowed transitions? | Shared lifecycle and status history | M4, M5, M1 |
| Can more than one technician be assigned to a job? | Assignment schema and workload | M5, M4 |
| Are appointments required only for field-service work? | Scheduling rules | M5, Manager |
| Who physically receives returned parts? | Return permissions and custody | M6, Manager |
| Can approved parts be issued in multiple batches? | Issue quantities and reconciliation | M6, M1 |
| How are lost or damaged parts authorized and recorded? | Adjustments and stock accountability | M6, Manager |
| Can part quantities be fractional or only whole units? | Numeric precision and validation | M6, Manager |
| Are partial payments or multiple payment records allowed? | Payment status and balance calculation | M5, Front Desk, Manager |
| Which payment methods/statuses are used? | Validation and reporting | M5, Front Desk, Manager |
| What warranty types and coverage periods are used? | Warranty fields and rules | M5, Manager |
| Must all parts be reconciled before closing a job? | Job closure gate | M4, M6, Manager |
| Which reports does the Manager need? | View definitions and dashboard requirements | M1, M2, M3, Manager |

---

# 14. Final responsibility and deliverable summary

| Member | Final deliverable |
|---|---|
| **M1 — Team Lead** | Shared engineering workflow, Docker PostgreSQL, approved database baseline, migrations, constraints, triggers/functions, views/indexes, concurrency and recovery evidence, integration and technical handover |
| **M2 — Frontend** | Staff-only Next.js application with Manager, Technician and Front Desk screens; service, scheduling, parts, payment, warranty and reporting interfaces integrated with FastAPI |
| **M3 — Backend/Security** | FastAPI foundation, PostgreSQL connectivity, staff authentication, three-role RBAC, user management, API conventions and dashboard/report endpoints |
| **M4 — Service Management** | Internal customer/contact and optional device capture, service request intake, job cards, diagnosis, job status history, completion and service search/history |
| **M5 — Technician/Scheduling** | Technician profiles, skills, availability, job assignment, field appointments, assigned-work/visit outcomes, payment and warranty records |
| **M6 — Inventory/Parts** | Parts catalogue, stock locations/balances, requests, approvals, transactional issue, consumption, returns, movement ledger, reconciliation and inventory reports |

**Final team principle:** Work in parallel where dependencies allow, but deliver one integrated product. Keep one shared schema, one API contract per capability, one accountable Jira owner per issue, reviewed pull requests and test evidence for every completed feature.
