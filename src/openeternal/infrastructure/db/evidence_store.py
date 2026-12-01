"""Evidence Store - Evidence 数据持久化层

Batch commit strategy: this store never calls session.commit() directly.
All writes are flushed (flush()) and the single commit is handled by
SessionScope.__exit__ in connection.py.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Literal, TypedDict, cast

from sqlalchemy import Select, func, literal_column, or_, select, text, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from openeternal.core.evidence.model import Evidence
from openeternal.infrastructure.db._sql_utils import (
    json_text_value_like_pattern as _json_text_value_like_pattern,
)
from openeternal.infrastructure.db.fts_utils import escape_fts5_match
from openeternal.infrastructure.db.fts_utils import sanitize_fts_query as _sanitize_fts_query
from openeternal.infrastructure.db.models import EvidenceORM, _parse_json_dict
from openeternal.utils.json import json_dumps
from openeternal.utils.time import utc_now_iso


class EvidencePayload(TypedDict):
    id: str
    content: str
    source: str
    captured_at: str
    ingested_at: str | None
    type: str
    metadata_json: str
    is_deleted: int
    deleted_at: str | None


@dataclass(frozen=True)
class PeopleUpdateResult:
    evidence_id: str
    changed: bool
    people: list[str]


@dataclass(frozen=True)
class EvidenceDeletionResult:
    evidence_id: str
    changed: bool
    is_deleted: bool
    deleted_at: str | None


@dataclass(frozen=True)
class UpsertPlanSummary:
    would_insert: int
    would_update: int
    unchanged: int


@dataclass(frozen=True)
class WechatSenderCandidate:
    evidence_id: str
    source: str
    platform: str | None
    platform_user_id: str | None
    account_name: str | None
    is_self: bool
    people: list[str]
    skip_reason: str | None = None


class EvidenceStore:
    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def _apply_common_filters(
        stmt: Select,
        *,
        source_type: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> Select:
        """Apply shared source_type/since/until filters to a SELECT statement."""
        if source_type:
            stmt = stmt.where(EvidenceORM.type == source_type)
        if since:
            stmt = stmt.where(EvidenceORM.captured_at >= since)
        if until:
            stmt = stmt.where(EvidenceORM.captured_at <= until + "T23:59:59")
        return stmt

    @staticmethod
    def _metadata_from_json(raw: str) -> dict[str, object]:
        return _parse_json_dict(raw)

    def _serialize_metadata(self, ev: Evidence) -> str:
        try:
            return json_dumps(ev.metadata_json, sort_keys=True)
        except TypeError as e:
            err = str(e).strip() or repr(e)
            raise TypeError(
                "Evidence.metadata_json is not JSON serializable: "
                f"id={ev.id} source={ev.source} error={err}"
            ) from e

    def _payload_for_evidence(self, ev: Evidence) -> EvidencePayload:
        return {
            "id": ev.id,
            "content": ev.content,
            "source": ev.source,
            "captured_at": ev.captured_at,
            "ingested_at": ev.ingested_at,
            "type": ev.type,
            "metadata_json": self._serialize_metadata(ev),
            "is_deleted": int(ev.is_deleted),
            "deleted_at": ev.deleted_at,
        }

    def _has_meaningful_changes(self, row: EvidenceORM, payload: EvidencePayload) -> bool:
        return any(
            [
                row.content != payload["content"],
                row.captured_at != payload["captured_at"],
                row.type != payload["type"],
                row.metadata_json != payload["metadata_json"],
                int(row.is_deleted) != payload["is_deleted"],
                row.deleted_at != payload["deleted_at"],
            ]
        )

    def upsert_many(self, items: Iterable[Evidence]) -> tuple[int, int]:
        inserted = 0
        updated = 0

        evidence_list = list(items)
        if not evidence_list:
            return 0, 0

        # Batch-fetch all existing sources in one query to avoid N+1
        all_sources = [ev.source for ev in evidence_list]
        existing_stmt = select(EvidenceORM.source).where(EvidenceORM.source.in_(all_sources))
        existing_sources: set[str] = {row[0] for row in self._session.execute(existing_stmt).all()}

        for ev in evidence_list:
            payload = self._payload_for_evidence(ev)

            stmt = sqlite_insert(EvidenceORM).values(**payload)
            excluded = stmt.excluded
            stmt = stmt.on_conflict_do_update(
                index_elements=[EvidenceORM.source],
                set_={
                    "content": ev.content,
                    "captured_at": ev.captured_at,
                    "ingested_at": ev.ingested_at,
                    "type": ev.type,
                    "metadata_json": payload["metadata_json"],
                    "is_deleted": int(ev.is_deleted),
                    "deleted_at": ev.deleted_at,
                },
                where=or_(
                    EvidenceORM.content.is_distinct_from(excluded.content),
                    EvidenceORM.captured_at.is_distinct_from(excluded.captured_at),
                    EvidenceORM.type.is_distinct_from(excluded.type),
                    EvidenceORM.metadata_json.is_distinct_from(excluded.metadata_json),
                    EvidenceORM.is_deleted.is_distinct_from(excluded.is_deleted),
                    EvidenceORM.deleted_at.is_distinct_from(excluded.deleted_at),
                ),
            )

            result = cast(CursorResult, self._session.execute(stmt))

            if ev.source in existing_sources:
                if result.rowcount > 0:
                    updated += 1
            else:
                inserted += 1

        self._session.flush()
        return inserted, updated

    def plan_upsert_many(
        self,
        items: Iterable[Evidence],
        *,
        batch_size: int = 500,
    ) -> UpsertPlanSummary:
        would_insert = 0
        would_update = 0
        unchanged = 0

        batch: list[tuple[Evidence, EvidencePayload]] = []

        def process_batch(
            entries: list[tuple[Evidence, EvidencePayload]],
        ) -> tuple[int, int, int]:
            if not entries:
                return 0, 0, 0

            sources = [payload["source"] for _, payload in entries]
            stmt = select(EvidenceORM).where(EvidenceORM.source.in_(sources))
            existing_rows = {row.source: row for row in self._session.execute(stmt).scalars().all()}

            batch_inserts = 0
            batch_updates = 0
            batch_unchanged = 0
            for _, payload in entries:
                existing = existing_rows.get(payload["source"])
                if existing is None:
                    batch_inserts += 1
                    continue

                if not self._has_meaningful_changes(existing, payload):
                    batch_unchanged += 1
                else:
                    batch_updates += 1

            return batch_inserts, batch_updates, batch_unchanged

        for ev in items:
            batch.append((ev, self._payload_for_evidence(ev)))
            if len(batch) >= batch_size:
                inserts, updates, noops = process_batch(batch)
                would_insert += inserts
                would_update += updates
                unchanged += noops
                batch = []

        if batch:
            inserts, updates, noops = process_batch(batch)
            would_insert += inserts
            would_update += updates
            unchanged += noops

        return UpsertPlanSummary(
            would_insert=would_insert,
            would_update=would_update,
            unchanged=unchanged,
        )

    def list_recent(self, *, limit: int = 50) -> list[EvidenceORM]:
        stmt = (
            select(EvidenceORM)
            .where(EvidenceORM.is_deleted == 0)
            .order_by(EvidenceORM.captured_at.desc())
            .limit(limit)
        )
        return list(self._session.execute(stmt).scalars().all())

    def list_recent_filtered(
        self,
        *,
        limit: int = 50,
        since: str | None = None,
        until: str | None = None,
    ) -> list[EvidenceORM]:
        stmt = select(EvidenceORM).where(EvidenceORM.is_deleted == 0)
        stmt = self._apply_common_filters(stmt, since=since, until=until)
        stmt = stmt.order_by(EvidenceORM.captured_at.desc()).limit(limit)
        return list(self._session.execute(stmt).scalars().all())

    def list_recent_for_extraction(
        self,
        *,
        limit: int = 50,
        source_type: str | None = None,
        min_content_length: int | None = None,
        self_only: bool = False,
        exclude_evidence_ids: set[str] | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> list[EvidenceORM]:
        stmt = select(EvidenceORM).where(EvidenceORM.is_deleted == 0)
        stmt = self._apply_common_filters(
            stmt,
            source_type=source_type,
            since=since,
            until=until,
        )

        if min_content_length is not None:
            stmt = stmt.where(func.length(EvidenceORM.content) >= min_content_length)
        if self_only:
            stmt = stmt.where(
                EvidenceORM.metadata_json.like('%"is_self": true%')
                | EvidenceORM.metadata_json.like('%"sender":%{"is_self": true%')
            )
        if exclude_evidence_ids:
            stmt = stmt.where(EvidenceORM.id.not_in(sorted(exclude_evidence_ids)))

        stmt = stmt.order_by(EvidenceORM.captured_at.desc()).limit(limit)
        return list(self._session.execute(stmt).scalars().all())

    @staticmethod
    def metadata_people_list(metadata: dict[str, object]) -> list[str]:
        raw_people = metadata.get("people")
        if raw_people is None:
            return []
        if isinstance(raw_people, list) and all(isinstance(item, str) for item in raw_people):
            return list(raw_people)
        return []

    @staticmethod
    def metadata_self_signal_sources(metadata: dict[str, object]) -> tuple[str, ...]:
        sources: list[str] = []
        if metadata.get("is_self") is True:
            sources.append("is_self")
        raw_sender = metadata.get("sender")
        if isinstance(raw_sender, dict) and raw_sender.get("is_self") is True:
            sources.append("sender.is_self")
        return tuple(sources)

    @classmethod
    def metadata_matches_person(
        cls,
        metadata: dict[str, object],
        *,
        person_key: str,
    ) -> bool:
        return person_key in cls.metadata_people_list(metadata)

    @classmethod
    def metadata_matches_self_only(
        cls,
        metadata: dict[str, object],
        *,
        allow_sender_signal: bool,
    ) -> bool:
        sources = cls.metadata_self_signal_sources(metadata)
        if "is_self" in sources:
            return True
        return allow_sender_signal and "sender.is_self" in sources

    def list_recent_for_extraction_target(
        self,
        *,
        limit: int | None = 50,
        source_type: str | None = None,
        min_content_length: int | None = None,
        exclude_evidence_ids: set[str] | None = None,
        person_key: str | None = None,
        self_signal_mode: Literal["none", "top_level_only", "top_level_or_sender"] = "none",
        self_only: bool = False,
        since: str | None = None,
        until: str | None = None,
    ) -> list[EvidenceORM]:
        stmt = select(EvidenceORM).where(EvidenceORM.is_deleted == 0)
        stmt = self._apply_common_filters(
            stmt,
            source_type=source_type,
            since=since,
            until=until,
        )

        if min_content_length is not None:
            stmt = stmt.where(func.length(EvidenceORM.content) >= min_content_length)
        if exclude_evidence_ids:
            stmt = stmt.where(EvidenceORM.id.not_in(sorted(exclude_evidence_ids)))
        if person_key:
            stmt = stmt.where(
                EvidenceORM.metadata_json.like(
                    _json_text_value_like_pattern(person_key),
                    escape="\\",
                )
            )

        stmt = stmt.order_by(EvidenceORM.captured_at.desc(), EvidenceORM.id.desc())

        selected: list[EvidenceORM] = []
        for row in self._session.execute(stmt).scalars().all():
            metadata = row.metadata_dict()
            if metadata.get("_parse_error") is True:
                continue
            if person_key and not self.metadata_matches_person(metadata, person_key=person_key):
                continue
            if self_signal_mode != "none" and not self.metadata_matches_self_only(
                metadata,
                allow_sender_signal=self_signal_mode == "top_level_or_sender",
            ):
                continue
            selected.append(row)
            if limit is not None and len(selected) >= limit:
                break

        return selected

    def iter_all(self, page_size: int = 1000) -> Iterable[EvidenceORM]:
        """Iterate all evidence in pages to avoid OOM on large tables."""
        offset = 0
        while True:
            rows = (
                self._session.execute(
                    select(EvidenceORM)
                    .order_by(EvidenceORM.captured_at.asc())
                    .offset(offset)
                    .limit(page_size)
                )
                .scalars()
                .all()
            )
            if not rows:
                break
            yield from rows
            offset += page_size

    def list_for_person(self, *, person_key: str) -> list[EvidenceORM]:
        stmt = (
            select(EvidenceORM)
            .where(
                EvidenceORM.metadata_json.like(
                    _json_text_value_like_pattern(person_key),
                    escape="\\",
                )
            )
            .order_by(EvidenceORM.captured_at.asc(), EvidenceORM.id.asc())
        )
        return list(self._session.execute(stmt).scalars().all())

    def get_by_id(self, evidence_id: str) -> EvidenceORM | None:
        stmt = select(EvidenceORM).where(EvidenceORM.id == evidence_id).limit(1)
        return self._session.execute(stmt).scalars().first()

    def get_by_ids(self, evidence_ids: list[str]) -> list[EvidenceORM]:
        """Batch fetch evidence records by IDs (single query, preserves order)."""
        if not evidence_ids:
            return []
        stmt = select(EvidenceORM).where(EvidenceORM.id.in_(evidence_ids))
        return list(self._session.execute(stmt).scalars().all())

    def get_by_source(self, source: str) -> EvidenceORM | None:
        stmt = select(EvidenceORM).where(EvidenceORM.source == source).limit(1)
        return self._session.execute(stmt).scalars().first()

    def get_context_window(
        self,
        evidence_id: str,
        window_size: int = 4,
    ) -> list[dict[str, str]]:
        """获取指定 evidence 前后的上下文消息 (sliding window)。

        通过匹配同一 conversation 的 source 前缀 + captured_at 排序来定位前后消息。
        返回最多 window_size 条上下文消息（前后各一半），每条含 sender/content 字段。
        """
        target = self.get_by_id(evidence_id)
        if not target or not target.source:
            return []

        # Extract conversation prefix: remove last segment (message ID)
        # WeChat source format: "wechat:{platform}:{chat_id}:{message_id}"
        parts = target.source.rsplit(":", 1)
        if len(parts) < 2:
            return []
        conv_prefix = parts[0]

        # Escape SQL LIKE metacharacters in prefix
        escaped_prefix = conv_prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

        # Fetch messages from same conversation, ordered by time
        # Split window: more messages before (includes the trigger context)
        before_count = max(1, (window_size + 1) // 2)
        after_count = max(1, window_size // 2)
        stmt = (
            select(EvidenceORM)
            .where(EvidenceORM.source.like(f"{escaped_prefix}:%", escape="\\"))
            .where(EvidenceORM.is_deleted == 0)
            .where(EvidenceORM.id != evidence_id)
            .order_by(EvidenceORM.captured_at.asc(), EvidenceORM.id.asc())
        )
        all_msgs = list(self._session.execute(stmt).scalars().all())

        # Find position by captured_at (target is excluded from results)
        target_idx = 0
        for i, msg in enumerate(all_msgs):
            if msg.captured_at and target.captured_at:
                if msg.captured_at <= target.captured_at:
                    target_idx = i + 1
                else:
                    break

        # Select window: before_count before, after_count after
        start = max(0, target_idx - before_count)
        end = min(len(all_msgs), target_idx + after_count)
        window_msgs = all_msgs[start:end]

        result: list[dict[str, str]] = []
        for msg in window_msgs:
            meta = msg.metadata_dict() if hasattr(msg, "metadata_dict") else {}
            sender = ""
            if isinstance(meta, dict):
                sender_info = meta.get("sender", {})
                if isinstance(sender_info, dict):
                    sender = sender_info.get("account_name", "")
                if not sender:
                    sender = meta.get("chat_name", "")
            result.append(
                {
                    "sender": sender or "?",
                    "content": (msg.content or "")[:200],  # truncate context messages
                }
            )

        return result

    def update_people(
        self,
        *,
        evidence_id: str,
        person_key: str,
        remove: bool = False,
        retry: int = 3,
    ) -> PeopleUpdateResult | None:
        """Update people list in Evidence.metadata_json with optimistic locking.

        Args:
            evidence_id: Evidence UUID
            person_key: Person key to add/remove (e.g., "person:mother")
            remove: If True, remove person_key; otherwise add
            retry: Number of retries on concurrent modification

        Returns:
            Update result if evidence exists, otherwise None

        Raises:
            ValueError: If evidence not found, parse error, or invalid people field
            RuntimeError: If concurrent modification persists after retries
        """
        for attempt in range(retry):
            row = self.get_by_id(evidence_id)
            if row is None:
                return None

            old_metadata_json = row.metadata_json

            # Work on a copy so retry paths do not inherit in-place mutations
            # from a previous optimistic-lock attempt.
            meta = dict(row.metadata_dict())
            if meta.get("_parse_error") is True:
                raise ValueError(
                    f"Evidence.metadata_json parse error: id={row.id} source={row.source}"
                )

            raw_people = meta.get("people")
            people: list[str]
            if raw_people is None:
                people = []
            elif isinstance(raw_people, list) and all(isinstance(x, str) for x in raw_people):
                people = list(raw_people)
            else:
                raise ValueError(
                    "Evidence.metadata_json.people must be list[str]: "
                    f"id={row.id} source={row.source}"
                )

            before = set(people)
            after = before - {person_key} if remove else before | {person_key}

            if after == before:
                return PeopleUpdateResult(
                    evidence_id=evidence_id,
                    changed=False,
                    people=sorted(before),
                )

            meta["people"] = sorted(after)
            new_metadata_json = json_dumps(meta, sort_keys=True)

            # Optimistic lock: only update if metadata_json unchanged.
            # Wrap in a savepoint so concurrent-modification rollback
            # does not discard unrelated pending changes on the session.
            savepoint = self._session.begin_nested()
            try:
                stmt = (
                    update(EvidenceORM)
                    .where(EvidenceORM.id == evidence_id)
                    .where(EvidenceORM.metadata_json == old_metadata_json)
                    .values(metadata_json=new_metadata_json)
                )
                result = cast(CursorResult, self._session.execute(stmt))

                if result.rowcount == 0:
                    savepoint.rollback()
                    if attempt < retry - 1:
                        continue
                    raise RuntimeError(
                        "Concurrent modification detected after "
                        f"{retry} retries: evidence_id={evidence_id}"
                    )

                savepoint.commit()
            except Exception:
                savepoint.rollback()
                raise

            self._session.flush()
            return PeopleUpdateResult(
                evidence_id=evidence_id,
                changed=True,
                people=sorted(after),
            )

        return None  # Unreachable in practice, but satisfies type checker

    def batch_set_deleted(
        self,
        *,
        evidence_ids: list[str],
        deleted: bool,
    ) -> int:
        """Batch soft-delete or restore evidence records. Returns count affected."""
        if not evidence_ids:
            return 0
        desired_deleted_at = utc_now_iso() if deleted else None
        stmt = (
            update(EvidenceORM)
            .where(EvidenceORM.id.in_(evidence_ids))
            .values(
                is_deleted=int(deleted),
                deleted_at=desired_deleted_at,
            )
        )
        result = cast(CursorResult, self._session.execute(stmt))
        self._session.flush()
        return result.rowcount

    def set_deleted(
        self,
        *,
        evidence_id: str,
        deleted: bool,
    ) -> EvidenceDeletionResult | None:
        row = self.get_by_id(evidence_id)
        if row is None:
            return None

        desired_deleted_at = utc_now_iso() if deleted else None
        currently_deleted = bool(row.is_deleted)
        currently_deleted_at = row.deleted_at

        if currently_deleted == deleted and currently_deleted_at == desired_deleted_at:
            return EvidenceDeletionResult(
                evidence_id=evidence_id,
                changed=False,
                is_deleted=currently_deleted,
                deleted_at=currently_deleted_at,
            )

        if currently_deleted == deleted and deleted:
            return EvidenceDeletionResult(
                evidence_id=evidence_id,
                changed=False,
                is_deleted=True,
                deleted_at=currently_deleted_at,
            )

        stmt = (
            update(EvidenceORM)
            .where(EvidenceORM.id == evidence_id)
            .values(
                is_deleted=deleted,
                deleted_at=desired_deleted_at,
            )
        )
        self._session.execute(stmt)
        self._session.flush()
        return EvidenceDeletionResult(
            evidence_id=evidence_id,
            changed=True,
            is_deleted=deleted,
            deleted_at=desired_deleted_at,
        )

    def iter_wechat_sender_candidates(
        self,
        *,
        offset: int = 0,
        limit: int | None = None,
    ) -> Iterable[WechatSenderCandidate]:
        sql = (
            "SELECT id, source, metadata_json "
            "FROM evidence "
            "WHERE is_deleted = 0 AND source LIKE :source_prefix "
            "ORDER BY captured_at ASC, id ASC "
            "LIMIT :limit OFFSET :offset"
        )
        query_limit = -1 if limit is None else limit
        params = {
            "source_prefix": "wechat:%",
            "limit": query_limit,
            "offset": offset,
        }

        for row in self._session.connection().exec_driver_sql(sql, params):
            evidence_id, source, metadata_json = row
            yield from _parse_wechat_sender_candidate(
                evidence_id,
                source,
                metadata_json,
                self._metadata_from_json,
            )

    def _apply_search_filters(
        self,
        stmt: Select,
        *,
        query: str,
        source_type: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> Select:
        """Apply shared search filters (is_deleted, content keyword, type, date range)."""
        # Escape LIKE metacharacters to prevent injection
        ilike_safe = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(
            EvidenceORM.is_deleted == 0,
            EvidenceORM.content.ilike(f"%{ilike_safe}%", escape="\\"),
        )
        if source_type:
            stmt = stmt.where(EvidenceORM.type == source_type)
        if since:
            stmt = stmt.where(EvidenceORM.captured_at >= since)
        if until:
            stmt = stmt.where(EvidenceORM.captured_at <= until)
        return stmt

    def search(
        self,
        *,
        query: str,
        source_type: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 10,
        offset: int = 0,
    ) -> list[EvidenceORM]:
        """Search evidence by content keyword with optional filters."""
        stmt = self._apply_search_filters(
            select(EvidenceORM),
            query=query,
            source_type=source_type,
            since=since,
            until=until,
        )
        stmt = stmt.order_by(EvidenceORM.captured_at.desc()).offset(offset).limit(limit)
        return list(self._session.execute(stmt).scalars().all())

    def count_search(
        self,
        *,
        query: str,
        source_type: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> int:
        """Count evidence matching the same filters as search()."""
        stmt = self._apply_search_filters(
            select(func.count()).select_from(EvidenceORM),
            query=query,
            source_type=source_type,
            since=since,
            until=until,
        )
        return int(self._session.execute(stmt).scalar_one())

    def list_evidence(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        cursor: str | None = None,
        source_type: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> list[EvidenceORM]:
        """List evidence with pagination and optional filters.

        Supports two pagination modes:
        - Offset-based (legacy): use offset parameter.
        - Keyset (cursor-based): use cursor = last seen evidence ID.
          Cursor pagination is preferred for performance on large tables.

        Args:
            limit: Maximum results per page.
            offset: Skip this many records (ignored when cursor is set).
            cursor: Last seen evidence ID for keyset pagination.
            source_type: Filter by evidence type.
            since: Only include evidence captured on or after this date (YYYY-MM-DD).
            until: Only include evidence captured on or before this date (YYYY-MM-DD).

        Returns:
            List of EvidenceORM records.
        """
        stmt = select(EvidenceORM).where(EvidenceORM.is_deleted == 0)
        stmt = self._apply_common_filters(
            stmt,
            source_type=source_type,
            since=since,
            until=until,
        )
        if cursor:
            stmt = stmt.where(EvidenceORM.id > cursor)
            stmt = stmt.order_by(EvidenceORM.id.asc()).limit(limit)
        else:
            stmt = stmt.order_by(EvidenceORM.captured_at.desc()).offset(offset).limit(limit)
        return list(self._session.execute(stmt).scalars().all())

    def count_evidence(
        self,
        *,
        source_type: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> int:
        """Count evidence matching the same filters as list_evidence()."""
        stmt = select(func.count(EvidenceORM.id)).where(EvidenceORM.is_deleted == 0)
        stmt = self._apply_common_filters(
            stmt,
            source_type=source_type,
            since=since,
            until=until,
        )
        return self._session.execute(stmt).scalar_one()

    def search_fts(
        self,
        *,
        query: str,
        source_type: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 10,
    ) -> list[EvidenceORM]:
        """FTS5 全文搜索 Evidence。

        Falls back to LIKE search if FTS5 table doesn't exist.
        """
        fts_query = _sanitize_fts_query(query.strip())
        if not fts_query:
            return []

        # Check if FTS table exists
        check = self._session.execute(
            text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='evidence_fts'")
        ).fetchone()
        if check is None:
            return self.search(
                query=query, source_type=source_type, since=since, until=until, limit=limit
            )

        # FTS5 MATCH query via subquery on rowid.
        # Escape all FTS5 special chars: \ " * + - ^ ( ) : AND OR NOT NEAR
        # Wrap in double quotes to treat the query as a literal phrase
        fts_match = escape_fts5_match(fts_query)
        stmt = select(EvidenceORM).where(
            EvidenceORM.is_deleted == 0,
            literal_column("rowid").in_(
                text("SELECT rowid FROM evidence_fts WHERE evidence_fts MATCH :q").bindparams(
                    q=fts_match
                )
            ),
        )
        if source_type:
            stmt = stmt.where(EvidenceORM.type == source_type)
        if since:
            stmt = stmt.where(EvidenceORM.captured_at >= since)
        if until:
            stmt = stmt.where(EvidenceORM.captured_at <= until)

        stmt = stmt.order_by(EvidenceORM.captured_at.desc()).limit(limit)
        return list(self._session.execute(stmt).scalars().all())


def _parse_wechat_sender_candidate(
    evidence_id: str,
    source: str,
    metadata_json: str,
    metadata_from_json: Callable[[str], dict],
) -> Iterable[WechatSenderCandidate]:
    """Parse a single wechat evidence row into a WechatSenderCandidate."""

    def _skip(reason: str) -> WechatSenderCandidate:
        return WechatSenderCandidate(
            evidence_id=evidence_id,
            source=source,
            platform=None,
            platform_user_id=None,
            account_name=None,
            is_self=False,
            people=[],
            skip_reason=reason,
        )

    metadata = metadata_from_json(metadata_json)
    if metadata.get("_parse_error") is True:
        yield _skip("metadata_parse_error")
        return

    raw_people = metadata.get("people")
    if raw_people is None:
        people: list[str] = []
    elif isinstance(raw_people, list) and all(isinstance(item, str) for item in raw_people):
        people = list(raw_people)
    else:
        yield _skip("invalid_people")
        return

    raw_sender = metadata.get("sender")
    if raw_sender is None:
        yield _skip("missing_sender")
        return
    if not isinstance(raw_sender, dict):
        yield _skip("invalid_sender")
        return

    platform = str(raw_sender.get("platform") or metadata.get("platform") or "wechat").strip()
    platform_user_id = str(raw_sender.get("platform_user_id") or "").strip()
    account_name = str(raw_sender.get("account_name") or "").strip() or None
    if not platform_user_id:
        yield WechatSenderCandidate(
            evidence_id=evidence_id,
            source=source,
            platform=platform.lower() or None,
            platform_user_id=None,
            account_name=account_name,
            is_self=bool(raw_sender.get("is_self", False)),
            people=people,
            skip_reason="missing_platform_user_id",
        )
        return

    yield WechatSenderCandidate(
        evidence_id=evidence_id,
        source=source,
        platform=platform.lower() or None,
        platform_user_id=platform_user_id,
        account_name=account_name,
        is_self=bool(raw_sender.get("is_self", False)),
        people=people,
    )
