"""Identity management API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from web.server.deps import ReadOnlyCtx, ServiceCtx, ok
from web.server.routers.db import require_admin

router = APIRouter(prefix="/api/identity", tags=["identity"])


# -- Request models -----------------------------------------------------------


class SetSelfIdentityRequest(BaseModel):
    platform: str = Field(..., min_length=1, description="Platform name (e.g. wechat)")
    platform_user_id: str = Field(..., min_length=1, description="Platform user identifier")
    display_name: str = Field(default="Me", description="Display name for the user")


class ResolveWechatRequest(BaseModel):
    dry_run: bool = Field(default=False, description="If true, simulate without writing")
    offset: int = Field(default=0, ge=0, description="Skip first N candidates")
    limit: int | None = Field(default=None, ge=1, description="Max candidates to process")


# -- Routes -------------------------------------------------------------------


@router.post("/set-self", dependencies=[Depends(require_admin)])
def set_self_identity(
    ctx: ServiceCtx,
    req: SetSelfIdentityRequest,
) -> dict[str, Any]:
    """Set the current user's identity on a platform."""
    identity_store = ctx.identity_store
    user, person, identity = identity_store.set_self_identity(
        platform=req.platform,
        platform_user_id=req.platform_user_id,
        display_name=req.display_name,
    )
    return ok(
        platform=identity.platform,
        platform_user_id=identity.platform_user_id,
        person_id=person.id,
    )


@router.get("/persons")
def list_persons(
    ctx: ReadOnlyCtx,
) -> dict[str, Any]:
    """List all persons with their aliases, platform identities, and counts."""
    identity_store = ctx.identity_store
    alias_map = identity_store.list_alias_map()
    display_names = identity_store.list_person_display_names()

    # Pre-compute claim and evidence counts per person entity_key
    # Count claims per entity_key (person: prefix only)
    from sqlalchemy import func, select

    from openeternal.infrastructure.db.models import ClaimORM, EvidenceORM

    claim_count_rows = ctx.session.execute(
        select(ClaimORM.entity_key, func.count(ClaimORM.id))
        .where(ClaimORM.entity_key.like("person:%"))
        .where(ClaimORM.state == "active")
        .group_by(ClaimORM.entity_key)
    ).all()
    claim_count_map = {str(row[0]): int(row[1]) for row in claim_count_rows}

    evidence_count_rows = ctx.session.execute(
        select(
            func.json_extract(EvidenceORM.metadata_json, '$.people').label('people_json'),
            func.count(EvidenceORM.id),
        )
        .where(EvidenceORM.is_deleted == 0)
        .where(EvidenceORM.metadata_json.like('%\"people\"%'))
        .group_by('people_json')
    ).all()

    # Build evidence count map: person_key -> count
    import json as _json
    evidence_count_map: dict[str, int] = {}
    for people_raw, cnt in evidence_count_rows:
        try:
            people_list = _json.loads(people_raw) if people_raw else []
            if isinstance(people_list, list):
                for pk in people_list:
                    if isinstance(pk, str) and pk.startswith("person:"):
                        evidence_count_map[pk] = evidence_count_map.get(pk, 0) + int(cnt)
        except (ValueError, TypeError):
            continue

    persons: list[dict[str, Any]] = []
    for person_id, display_name in display_names.items():
        persons.append({
            "person_id": person_id,
            "display_name": display_name,
            "aliases": alias_map.get(person_id, []),
            "claim_count": claim_count_map.get(person_id, 0),
            "evidence_count": evidence_count_map.get(person_id, 0),
        })

    return ok(
        count=len(persons),
        persons=persons,
    )


@router.post("/resolve-wechat", dependencies=[Depends(require_admin)])
def resolve_wechat_senders(
    ctx: ServiceCtx,
    req: ResolveWechatRequest,
) -> dict[str, Any]:
    """Resolve WeChat evidence senders to person identities."""
    evidence_store = ctx.evidence_store
    identity_store = ctx.identity_store

    rows_seen = 0
    rows_skipped = 0
    people_bound = 0
    persons_created = 0
    identities_created = 0
    aliases_created = 0
    aliases_skipped_collision = 0

    for candidate in evidence_store.iter_wechat_sender_candidates(
        offset=req.offset, limit=req.limit,
    ):
        rows_seen += 1
        if candidate.skip_reason is not None:
            rows_skipped += 1
            continue

        if candidate.platform is None:
            raise HTTPException(status_code=400, detail="Platform is required")
        if candidate.platform_user_id is None:
            raise HTTPException(status_code=400, detail="Platform user ID is required")

        resolution = identity_store.resolve_wechat_sender(
            platform=candidate.platform,
            platform_user_id=candidate.platform_user_id,
            account_name=candidate.account_name,
            is_self=candidate.is_self,
            dry_run=req.dry_run,
        )
        persons_created += int(resolution.person_created)
        identities_created += int(resolution.identity_created)
        aliases_created += int(resolution.alias_created)
        aliases_skipped_collision += int(resolution.alias_skipped_collision)

        should_bind_person = resolution.person_id not in candidate.people
        if req.dry_run:
            people_bound += int(should_bind_person)
            continue

        if should_bind_person:
            update_result = evidence_store.update_people(
                evidence_id=candidate.evidence_id,
                person_key=resolution.person_id,
            )
            if update_result is None:
                rows_skipped += 1
                continue
            if update_result.changed:
                people_bound += 1

        ctx.session.flush()

    return ok(
        dry_run=req.dry_run,
        offset=req.offset,
        limit=req.limit,
        rows_seen=rows_seen,
        rows_skipped=rows_skipped,
        people_bound=people_bound,
        persons_created=persons_created,
        identities_created=identities_created,
        aliases_created=aliases_created,
        aliases_skipped_collision=aliases_skipped_collision,
    )
