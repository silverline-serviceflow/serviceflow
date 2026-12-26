# GitHub Repository & Collaboration Workflow (`M1-01`)

This document defines how all six team members collaborate on **Silverline ServiceFlow**.

## Branch Strategy

| Branch | Purpose | Direct Push Allowed? |
| --- | --- | --- |
| `main` | Stable, reviewed foundation and milestone releases | No (PR + review required) |
| `develop` | Active integration branch where completed feature PRs merge | No (PR + review required) |
| `feat/<ref>-short-description` | Feature/story branch (e.g., `feat/M4-01-customer-intake`) | Yes (branch owner) |
| `fix/<ref>-short-description` | Bug fix branch (e.g., `fix/M6-05-issue-locking`) | Yes (branch owner) |
| `docs/<ref>-short-description` | Documentation-only changes (e.g., `docs/M1-02-standards`) | Yes (branch owner) |

## Repository Setup Checklist (GitHub Settings — `M1`)

- [x] Monorepo folders exist: `frontend/`, `backend/`, `database/`, `docs/`
- [x] Pull request template added: `.github/pull_request_template.md`
- [ ] All 6 team members added as collaborators with appropriate access
- [ ] `develop` branch created from `main` and pushed to `origin`
- [ ] Branch protection rule enabled on `main`:
  - Require a pull request before merging (at least 1 approving review)
  - Dismiss stale reviews when new commits are pushed
  - Require status checks / CI once configured
  - Block force pushes and branch deletions
- [ ] Recommended: protect `develop` similarly so integration stays clean
- [ ] Test pull request opened, reviewed, and merged into `develop`

## Standard Contribution Flow

1. Pull the latest integration branch:
   ```powershell
   git checkout develop
   git pull origin develop
   ```
2. Create a branch linked to your Jira reference ID:
   ```powershell
   git checkout -b feat/M1-03-docker-postgresql
   ```
3. Make small, focused commits referencing the task ID:
   ```powershell
   git commit -m "[M1-03] Configure PostgreSQL 17 with Docker Compose"
   ```
4. Push the branch and open a Pull Request targeting `develop` (or `main` for release merges) using `.github/pull_request_template.md`.
5. Link the PR in Jira, move the issue to `Code Review`, address review comments, and merge only after approval and passing checks.
6. After merge, move the Jira issue to `Testing` and verify in the integrated environment before moving to `Done`.

## Team Ownership Reminder

| Member | Role |
| --- | --- |
| M1 | Team Lead, Database & Integration Lead |
| M2 | Frontend Developer (Next.js / UI) |
| M3 | Backend & Security Developer (FastAPI / Auth / RBAC) |
| M4 | Service Management Developer |
| M5 | Technician & Scheduling Developer |
| M6 | Inventory & Parts Accountability Developer |
