## Jira Reference

- **Jira Issue / Reference ID:** `[M1-XX]` (link Jira ticket URL here)
- **Epic:** `EP-0X`

## Summary

<!-- Briefly describe what changed and why. -->

## Type of Change

- [ ] Feature (`feat`)
- [ ] Bug fix (`fix`)
- [ ] Documentation (`docs`)
- [ ] Database / Alembic migration (`db-migration`)
- [ ] Infrastructure / Config (`chore`)

## Impact Checklist

- [ ] **API contract impact:** Documented or coordinated with frontend (`M2`) and backend owners
- [ ] **Database / migration impact:** Coordinated with `M1` (reviewed Alembic migration included; no manual schema edits)
- [ ] **Security / RBAC impact:** Authorization enforced server-side in FastAPI (roles: `MANAGER`, `TECHNICIAN`, `FRONT_DESK`)
- [ ] **Scope check:** No customer login/self-registration, retail POS, payroll, or full accounting added
- [ ] **Secrets check:** No `.env` files, passwords, tokens, or real customer data committed

## Verification / Test Evidence

- [ ] Frontend: `npm run lint`, `npx tsc --noEmit`, `npm run build`
- [ ] Backend: `ruff check .`, `ruff format --check .`, `pytest`
- [ ] Database (if applicable): Tested clean `alembic upgrade head` against Docker PostgreSQL 17

<!-- Paste command outputs or screenshots if applicable. -->

## Reviewer Notes

<!-- Highlight risks, open stakeholder questions, or follow-up Jira tasks. -->
