"""Seed fictional Acme Corporation organization, demo accounts, documents, and evaluation datasets.

Only executes when ENABLE_DEMO_SEED=true or --force is passed explicitly.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from sqlalchemy import select

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))

from ragdi.core.config import get_settings  # noqa: E402
from ragdi.core.database import get_async_session_factory, set_tenant_context_async, sync_db_session  # noqa: E402
from ragdi.ingestion.pipelines.ingest import process_document_version  # noqa: E402
from ragdi.ingestion.validation import validate_upload_bytes  # noqa: E402
from ragdi.models.auth import Membership, Organization, RoleEnum, User  # noqa: E402
from ragdi.models.governance import EvaluationDataset  # noqa: E402
from ragdi.models.knowledge import Document, DocumentStatusEnum, DocumentVersion, IngestionJob, KnowledgeBase  # noqa: E402
from ragdi.security.passwords import hash_password  # noqa: E402
from ragdi.storage.object_store import build_storage_key, get_object_store  # noqa: E402


async def seed_all(*, force: bool = False) -> None:
    settings = get_settings()
    if not settings.enable_demo_seed and not force:
        print("ENABLE_DEMO_SEED is false. Pass --force or set ENABLE_DEMO_SEED=true to seed demo data.")
        return

    demo_dir = ROOT / "demo-data" / "acme-corp"
    eval_dir = ROOT / "evaluations" / "datasets"

    factory = get_async_session_factory()
    async with factory() as session:
        org = await session.scalar(select(Organization).where(Organization.slug == "acme-corp-demo"))
        if org is None:
            org = Organization(name="Acme Corporation (Demo)", slug="acme-corp-demo")
            session.add(org)
            await session.flush()

        await set_tenant_context_async(session, org.id)

        admin_email = "admin@acme-demo.com"
        admin = await session.scalar(select(User).where(User.email == admin_email))
        if admin is None:
            admin = User(
                email=admin_email,
                full_name="RAM",
                password_hash=hash_password("AcmeDemoAdmin!2026"),
                is_email_verified=True,
            )
            session.add(admin)
            await session.flush()
            session.add(Membership(user_id=admin.id, organization_id=org.id, role=RoleEnum.OWNER))

        kb = await session.scalar(
            select(KnowledgeBase).where(
                KnowledgeBase.organization_id == org.id,
                KnowledgeBase.name == "Acme Corporate Knowledge",
            )
        )
        if kb is None:
            kb = KnowledgeBase(
                organization_id=org.id,
                name="Acme Corporate Knowledge",
                description="Fictional Acme Corporation policies, financials, contracts, and engineering specs.",
                is_default=True,
                created_by_user_id=admin.id,
            )
            session.add(kb)
            await session.flush()

        store = get_object_store()
        versions_to_ingest: list[tuple[str, str, str]] = []
        for file_path in sorted(demo_dir.iterdir()):
            if not file_path.is_file():
                continue
            raw_bytes = file_path.read_bytes()
            validated = validate_upload_bytes(
                filename=file_path.name, content_type=None, data=raw_bytes
            )
            existing_doc = await session.scalar(
                select(Document).where(
                    Document.organization_id == org.id,
                    Document.knowledge_base_id == kb.id,
                    Document.filename == validated.sanitized_filename,
                )
            )
            if existing_doc is not None:
                continue

            doc = Document(
                organization_id=org.id,
                knowledge_base_id=kb.id,
                title=validated.sanitized_filename,
                filename=validated.sanitized_filename,
                mime_type=validated.mime_type,
                file_extension=validated.extension,
                file_size_bytes=validated.size_bytes,
                content_sha256=validated.sha256,
                status=DocumentStatusEnum.QUEUED,
                tags=["acme-demo", "fictional"],
                uploaded_by_user_id=admin.id,
            )
            session.add(doc)
            await session.flush()

            key = build_storage_key(
                organization_id=org.id,
                document_id=doc.id,
                version_number=1,
                extension=validated.extension,
            )
            store.put_bytes(key, raw_bytes, validated.mime_type)

            ver = DocumentVersion(
                organization_id=org.id,
                document_id=doc.id,
                version_number=1,
                storage_key=key,
                content_sha256=validated.sha256,
                file_size_bytes=validated.size_bytes,
                status=DocumentStatusEnum.QUEUED,
            )
            session.add(ver)
            await session.flush()

            job = IngestionJob(
                organization_id=org.id,
                document_id=doc.id,
                document_version_id=ver.id,
                status=DocumentStatusEnum.QUEUED,
            )
            session.add(job)
            await session.flush()
            versions_to_ingest.append((str(org.id), str(ver.id), str(job.id)))

        for fname in ("acme_dev_eval.json", "acme_heldout_eval.json"):
            fpath = eval_dir / fname
            if not fpath.exists():
                continue
            data = json.loads(fpath.read_text(encoding="utf-8"))
            existing_ds = await session.scalar(
                select(EvaluationDataset).where(
                    EvaluationDataset.organization_id == org.id,
                    EvaluationDataset.name == data["name"],
                )
            )
            if existing_ds is None:
                session.add(
                    EvaluationDataset(
                        organization_id=org.id,
                        name=data["name"],
                        split=data["split"],
                        description="Fictional Acme Corporation RAG benchmark dataset.",
                        question_count=len(data["items"]),
                        provenance=data["provenance"],
                        items_json=data["items"],
                    )
                )

        await session.commit()

    # Ingest queued demo documents synchronously
    import uuid

    for org_id_s, ver_id_s, job_id_s in versions_to_ingest:
        try:
            with sync_db_session() as sync_sess:
                process_document_version(
                    sync_sess,
                    organization_id=uuid.UUID(org_id_s),
                    document_version_id=uuid.UUID(ver_id_s),
                    job_id=uuid.UUID(job_id_s),
                )
        except Exception as exc:
            print(f"Warning: ingestion failed for version {ver_id_s}: {exc}")

    print(f"Seeded Acme Corporation demo org, {len(versions_to_ingest)} documents, and evaluation datasets.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    asyncio.run(seed_all(force=args.force))
