# Silverline ServiceFlow – High-Level System Architecture

## 1. Overview

Silverline ServiceFlow is a centralized web-based application for managing in-store mobile-phone repairs and off-site DTV/4G field services. The system supports customer and device management, service requests, job cards, technician assignments, appointments, parts accountability, warranty records, service payments, reporting, and audit history.

The proposed architecture separates the presentation layer, application layer, data-access layer, database layer, and development infrastructure. The system has three main user roles: Owner / Manager, Technician, and Front Desk Staff. Mobile repair and field-service technicians use the same Technician role, with their assigned work and permissions determining the functions available to them. The frontend communicates with the backend through REST APIs over HTTPS. The backend is the only application component that accesses PostgreSQL; the browser must never connect directly to the database.

## 2. Technology Stack

| Layer | Technology | Responsibility |
|---|---|---|
| Presentation | Next.js, React, TypeScript | Web interfaces, forms, dashboards, tables, and reports |
| UI styling | Tailwind CSS, shadcn/ui | Responsive layouts and reusable UI components |
| API communication | REST, JSON, HTTPS | Communication between frontend and backend |
| Application backend | Python, FastAPI | API endpoints, authentication, validation, and business logic |
| Data access | SQLAlchemy, Alembic, SQL | Database access, ORM mapping, and schema migrations |
| Database | PostgreSQL | Relational storage, integrity, transactions, and advanced database features |
| Containerization | Docker, Docker Compose | Consistent database environment and service orchestration |
| Version control | Git, GitHub | Source control, collaboration, and code reviews |
| Testing | pytest, Postman, SQL test scripts | Backend, API, and database testing |

**Development environment decision:** Initially, PostgreSQL will run in Docker. Next.js and FastAPI may run locally on developers' computers. The complete application can be containerized later if needed.

## 3. High-Level System Architecture

The following diagram shows the main system users, application layers, database capabilities, and supporting infrastructure.

```mermaid
flowchart TB

    subgraph USERS["1. System Users"]
        OWNER["Owner / Manager"]
        TECH["Technician"]
        FRONT["Front Desk Staff"]
    end

    subgraph FRONTEND["2. Presentation Layer - Next.js"]
        WEB["Next.js Web Application"]
        AUTH_UI["Login & Authentication UI"]
        MANAGER_DASH["Manager Dashboard"]
        TECH_DASH["Technician Dashboard"]
        FRONT_DASH["Front Desk Dashboard"]
        SERVICE_UI["Service & Job Management"]
        TECH_UI["Technician & Appointment Management"]
        INVENTORY_UI["Parts & Inventory Management"]
        REPORT_UI["Reports & Analytics"]
    end

    subgraph BACKEND["3. Application Layer - Python FastAPI"]
        API["REST API - /api/v1"]
        AUTH["Authentication & Role-Based Access Control"]
        VALIDATION["Validation & Business Rules"]

        subgraph SERVICES["Business Logic Services"]
            CUSTOMER_S["Customer & Device Service"]
            JOB_S["Service Request & Job Service"]
            TECH_S["Technician & Scheduling Service"]
            PART_S["Parts Accountability Service"]
            PAYMENT_S["Payment & Warranty Service"]
            REPORT_S["Reporting & Dashboard Service"]
        end

        REPO["Repository / Data Access Layer"]
    end

    subgraph DATABASE["4. Data Layer - PostgreSQL"]
        DB[("PostgreSQL Database")]
        TABLES["Relational Tables & Relationships"]
        CONSTRAINTS["Constraints & Referential Integrity"]
        PROCEDURES["Stored Procedures & Functions"]
        TRIGGERS["Triggers & Audit History"]
        VIEWS["Views & Materialized Views"]
        INDEXES["Indexes & Query Optimization"]
        TX["ACID Transactions & Concurrency Control"]
    end

    subgraph INFRA["5. Supporting Infrastructure"]
        DOCKER["Docker Container - PostgreSQL"]
        VOLUME["Persistent Database Volume"]
        GIT["GitHub - Source Control"]
        TEST["Testing - pytest / Postman / SQL Tests"]
    end

    OWNER --> WEB
    TECH --> WEB
    FRONT --> WEB

    WEB --> AUTH_UI
    WEB --> MANAGER_DASH
    WEB --> TECH_DASH
    WEB --> FRONT_DASH
    WEB --> SERVICE_UI
    WEB --> TECH_UI
    WEB --> INVENTORY_UI
    WEB --> REPORT_UI

    AUTH_UI -->|"HTTPS / REST / JSON"| API
    MANAGER_DASH --> API
    TECH_DASH --> API
    FRONT_DASH --> API
    SERVICE_UI --> API
    TECH_UI --> API
    INVENTORY_UI --> API
    REPORT_UI --> API

    API --> AUTH
    API --> VALIDATION
    VALIDATION --> SERVICES

    SERVICES --> CUSTOMER_S
    SERVICES --> JOB_S
    SERVICES --> TECH_S
    SERVICES --> PART_S
    SERVICES --> PAYMENT_S
    SERVICES --> REPORT_S

    SERVICES --> REPO
    REPO -->|"SQLAlchemy / SQL"| DB

    DB --- TABLES
    DB --- CONSTRAINTS
    DB --- PROCEDURES
    DB --- TRIGGERS
    DB --- VIEWS
    DB --- INDEXES
    DB --- TX

    DOCKER -. "hosts" .-> DB
    DB --> VOLUME

    GIT -. "manages source code" .-> WEB
    GIT -. "manages source code" .-> API
    TEST -. "validates" .-> API
    TEST -. "validates" .-> DB
```

## 4. Responsibilities of Each Layer

### 4.1 Presentation Layer – Next.js

The presentation layer provides role-specific web interfaces for the owner/manager, technicians, and front-desk staff.

Main responsibilities:

- Display separate Manager, Technician, and Front Desk dashboards.
- Register and maintain customer and device information.
- Create service requests and manage job cards.
- Display technician assignments and appointments.
- Allow technicians to submit parts requests and view their approval and issue status; allow managers to review requests and manage inventory operations.
- Display payment, warranty, and service-history information.
- Provide search, filtering, and management reports.
- Perform user-friendly input validation before sending requests to the backend.

The frontend must not contain the only implementation of critical business rules. The backend and database must validate important operations independently.

### 4.2 Communication Layer – REST APIs

Next.js communicates with FastAPI through versioned REST endpoints, for example `/api/v1/customers` and `/api/v1/parts-requests`.

Main responsibilities:

- Exchange data using JSON.
- Use HTTPS in deployed environments.
- Include authentication credentials with protected requests.
- Return consistent HTTP status codes and error responses.
- Keep API contracts documented so frontend and backend developers can work in parallel.

### 4.3 Application Layer – Python FastAPI

FastAPI handles application processing and enforces business rules.

Main responsibilities:

- Authenticate users and authorize actions according to roles and permissions.
- Validate incoming requests using Pydantic schemas.
- Coordinate customer, device, service-job, technician, inventory, payment, and warranty workflows.
- Enforce application-level rules, such as assignment and appointment validation.
- Execute multi-step operations using database transactions.
- Generate data for dashboards and reports.
- Record relevant actions for audit purposes.

Recommended internal organization:

```text
API Router
    ↓
Request / Response Schema Validation
    ↓
Service Layer (Business Rules)
    ↓
Repository / Data Access Layer
    ↓
PostgreSQL
```

### 4.4 Data Layer – PostgreSQL

PostgreSQL is the central relational database. It stores the system's master data, operational transactions, inventory records, payments, and audit history.

Advanced database capabilities planned for the project:

- Primary keys, foreign keys, unique constraints, and check constraints.
- Database functions and stored procedures for controlled operations where appropriate.
- Triggers for selected automatic audit and history records.
- ACID transactions for multi-step operations, especially stock issue, consumption, and returns.
- Concurrency control and row locking to protect shared stock and prevent conflicting operations.
- Views and materialized views for operational summaries and reports.
- Indexes and `EXPLAIN ANALYZE` for query-performance evaluation.
- Backup and restoration procedures.

### 4.5 Supporting Infrastructure

**Docker:** PostgreSQL runs in a Docker container so developers can use a consistent database version and configuration. A named Docker volume persists database data when the container is stopped or recreated.

**GitHub:** Stores source code, tracks changes, supports feature branches, and manages pull requests and code reviews.

**Testing tools:** pytest is used for Python backend tests; Postman can be used for API testing; SQL scripts are used to test constraints, transactions, triggers, and other database behavior.

## 5. Example Request Flow – Parts Request and Approval

The following sequence illustrates how a technician submits a parts request and how a user with the Owner / Manager role reviews and approves it. Parts control is a responsibility handled through manager permissions, not a separate system user role.

```mermaid
sequenceDiagram
    actor T as Technician
    participant N as Next.js Frontend
    participant F as FastAPI Backend
    participant S as Parts Service
    participant D as PostgreSQL

    T->>N: Submit parts request for a service job
    N->>F: POST /api/v1/parts-requests
    F->>F: Verify authentication and permissions
    F->>S: Validate request data and business rules
    S->>D: Insert request and request items
    D-->>S: Request saved
    S-->>F: Request created
    F-->>N: HTTP 201 Created
    N-->>T: Display request confirmation

    actor M as Owner / Manager
    M->>N: Approve parts request
    N->>F: PATCH approval endpoint
    F->>F: Verify manager permission
    F->>S: Process approval
    S->>D: Execute approval transaction
    D-->>S: Approval committed
    S-->>F: Approval successful
    F-->>N: HTTP 200 OK
    N-->>M: Display approval status
```

For the actual stock issue, the backend must execute a transaction that validates the approved quantity, updates the relevant stock balances, and records the stock movement and issue details together. If any required operation fails, the transaction must roll back.

## 6. Development Deployment Architecture

The initial development setup keeps Next.js and FastAPI running locally while PostgreSQL runs in Docker.

```mermaid
flowchart LR
    BROWSER["Developer's Web Browser"]

    subgraph HOST["Developer Computer"]
        NEXT["Next.js\nlocalhost:3000"]
        FAST["FastAPI\nlocalhost:8000"]

        subgraph DOCKER["Docker Container"]
            PG[("PostgreSQL 17\nPort 5432")]
        end

        VOL[("Persistent Docker Volume")]
    end

    BROWSER --> NEXT
    NEXT -->|"REST API"| FAST
    FAST -->|"Database connection"| PG
    PG --- VOL
```

The Docker Compose configuration should define the PostgreSQL image, database name, user, password supplied through environment variables, exposed port, and persistent volume. Actual credentials must not be committed to GitHub. Commit an `.env.example` file containing placeholder values instead.

## 7. Key Architectural Principles

1. **Separation of concerns:** Each layer has a clearly defined responsibility.
2. **Centralized business logic:** Business workflows are coordinated by FastAPI, with critical integrity rules also enforced in PostgreSQL where appropriate.
3. **Role-based access control:** Users can access only the features and operations permitted by their assigned roles.
4. **Data integrity:** Constraints, foreign keys, and transactions protect the consistency of related records.
5. **Traceability:** Parts movements, job status changes, and important user actions are recorded for accountability.
6. **Concurrency safety:** Shared stock and scheduling operations are protected against conflicting simultaneous updates.
7. **Maintainability:** The frontend, backend, and database schema can be developed and tested in clearly separated areas.

## 8. Architecture Scope and Notes

- The system is a web application for internal Silverline service operations.
- The three main user roles are Owner / Manager, Technician, and Front Desk Staff.
- Mobile repair and field-service technicians share the Technician role; their skills, assignments, and permissions determine their work.
- Parts approval and inventory administration are manager responsibilities, not a separate Parts Controller role.
- The browser communicates with FastAPI; it does not connect directly to PostgreSQL.
- PostgreSQL is the system's primary relational database.
- Docker is initially used to run PostgreSQL, not necessarily every application component.
- The architecture does not include live GPS tracking, route optimization, external payment-gateway integration, or a customer mobile application, as these are outside the proposal's stated scope.
- Final implementation details should be confirmed against the approved requirements, database design, and stakeholder feedback.

## 9. Figure Caption

**Figure 1: High-Level System Architecture of Silverline ServiceFlow**
