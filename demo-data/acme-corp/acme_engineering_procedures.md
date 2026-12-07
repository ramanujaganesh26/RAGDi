# Acme Engineering Release & Incident Procedures

## CI/CD & Production Deployment
- Every pull request requires 2 peer approvals, automated unit/integration tests (>= 85% coverage), and zero high-severity vulnerability alerts.
- Production deployments follow canary rollouts (5% -> 25% -> 100%) monitored by Prometheus error budgets.
- Database schema migrations must be backward-compatible before application rollout.

## On-Call Rotation
Primary on-call response SLA is 15 minutes for Sev-1 outages and 60 minutes for Sev-2 degradations.
