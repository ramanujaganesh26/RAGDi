"""Initialize local .env from .env.example with cryptographically random secrets."""
from __future__ import annotations

import secrets
from pathlib import Path

from cryptography.fernet import Fernet


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    example_path = root / ".env.example"
    env_path = root / ".env"

    if env_path.exists():
        print(f"{env_path} already exists; skipping secret regeneration.")
        return

    content = example_path.read_text(encoding="utf-8")
    replacements = {
        "change-me-use-at-least-32-random-bytes-in-production": secrets.token_urlsafe(48),
        "change-me-csrf-secret-32-bytes": secrets.token_urlsafe(32),
        "change-me-fernet-key-generated-by-init-script": Fernet.generate_key().decode("ascii"),
        "change-me-admin-password": secrets.token_urlsafe(24),
        "change-me-app-password": secrets.token_urlsafe(24),
        "change-me-minio-secret-key": secrets.token_urlsafe(24),
    }
    for placeholder, value in replacements.items():
        content = content.replace(placeholder, value)

    env_path.write_text(content, encoding="utf-8")
    print(f"Created {env_path} with generated local secrets.")


if __name__ == "__main__":
    main()
