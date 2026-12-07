# Acme Corporation Information Security Policy

## Access Control and Authentication
- Multi-Factor Authentication (MFA) is mandatory on all corporate identity accounts, VPNs, and cloud consoles.
- Passwords must be at least 14 characters long and stored using Argon2id or hardware-backed FIDO2 keys.
- Production SSH access requires short-lived certificates; static SSH keys are prohibited.

## Data Classification
1. **Public**: Marketing brochures and published documentation.
2. **Internal**: Employee handbook, office directories, internal procedures.
3. **Confidential**: Customer contracts, financial statements, security incident logs.
4. **Restricted**: Encryption keys, authentication secrets, regulated PII.

## Incident Response
Suspected security incidents must be reported to security@acme-demo.invalid within 1 hour of detection.
