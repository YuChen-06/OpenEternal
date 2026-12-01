"""Identity Store - 身份与别名持久化层

Batch commit strategy: this store never calls session.commit() directly.
All writes are flushed (flush()) and the single commit is handled by
SessionScope.__exit__ in connection.py.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from openeternal.infrastructure.db.models import (
    PersonAliasORM,
    PersonORM,
    PlatformIdentityORM,
    UserORM,
)
from openeternal.utils.ids import uuid7_str
from openeternal.utils.time import utc_now_iso

DEFAULT_USER_ID = "user:default"
DEFAULT_SELF_PERSON_ID = "person:self"


@dataclass(frozen=True)
class WechatSenderResolution:
    person_id: str
    person_created: bool
    identity_created: bool
    alias_created: bool
    alias_skipped_collision: bool


class IdentityStore:
    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def _normalize_platform(platform: str) -> str:
        return platform.strip().lower()

    @staticmethod
    def _normalize_platform_user_id(platform_user_id: str) -> str:
        return platform_user_id.strip()

    @staticmethod
    def _stable_platform_person_id(*, platform: str, platform_user_id: str) -> str:
        return f"person:{platform}:{platform_user_id}"

    def _get_default_self_person(self) -> PersonORM:
        user = self._session.get(UserORM, DEFAULT_USER_ID)
        if user is None or not user.default_person_id:
            raise ValueError("default self person not configured")

        person = self._session.get(PersonORM, user.default_person_id)
        if person is None:
            raise ValueError(f"default self person missing: person_id={user.default_person_id}")
        return person

    def set_self_identity(
        self,
        *,
        platform: str,
        platform_user_id: str,
        display_name: str = "Me",
    ) -> tuple[UserORM, PersonORM, PlatformIdentityORM]:
        normalized_platform = self._normalize_platform(platform)
        normalized_user_id = self._normalize_platform_user_id(platform_user_id)
        if not normalized_platform:
            raise ValueError("platform is required")
        if not normalized_user_id:
            raise ValueError("platform_user_id is required")

        user = self._session.get(UserORM, DEFAULT_USER_ID)
        if user is None:
            user = UserORM(
                id=DEFAULT_USER_ID,
                default_person_id=DEFAULT_SELF_PERSON_ID,
                created_at=utc_now_iso(),
            )
            self._session.add(user)
        elif not user.default_person_id:
            user.default_person_id = DEFAULT_SELF_PERSON_ID

        person_id = user.default_person_id or DEFAULT_SELF_PERSON_ID
        person = self._session.get(PersonORM, person_id)
        if person is None:
            person = PersonORM(
                id=person_id,
                display_name=display_name.strip() or "Me",
                created_at=utc_now_iso(),
            )
            self._session.add(person)
        elif display_name.strip():
            person.display_name = display_name.strip()

        existing_self_identities = self._session.execute(
            select(PlatformIdentityORM).where(PlatformIdentityORM.platform == normalized_platform)
        ).scalars()
        for existing in existing_self_identities:
            existing.is_self = existing.platform_user_id == normalized_user_id

        identity = (
            self._session.execute(
                select(PlatformIdentityORM).where(
                    PlatformIdentityORM.platform == normalized_platform,
                    PlatformIdentityORM.platform_user_id == normalized_user_id,
                )
            )
            .scalars()
            .first()
        )
        if identity is None:
            identity = PlatformIdentityORM(
                id=f"platform_identity:{uuid7_str()}",
                person_id=person_id,
                platform=normalized_platform,
                platform_user_id=normalized_user_id,
                is_self=True,
                created_at=utc_now_iso(),
            )
            self._session.add(identity)
        else:
            identity.person_id = person_id
            identity.is_self = True

        self._session.flush()
        return user, person, identity

    def import_aliases(self, *, path: Path) -> tuple[int, int]:
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return 0, 0

        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("aliases file must be a JSON object")

        persons_created = 0
        aliases_upserted = 0

        for person_key, aliases in data.items():
            if not isinstance(person_key, str) or not person_key.strip():
                continue
            if not isinstance(aliases, list) or not all(
                isinstance(alias, str) for alias in aliases
            ):
                raise ValueError(
                    f"aliases for person_key must be list[str]: person_key={person_key}"
                )

            normalized_person_key = person_key.strip()
            person = self._session.get(PersonORM, normalized_person_key)
            if person is None:
                person = PersonORM(
                    id=normalized_person_key,
                    display_name=(aliases[0].strip() if aliases else normalized_person_key),
                    created_at=utc_now_iso(),
                )
                self._session.add(person)
                # ensure parent row is persisted before alias inserts when FK enforcement is ON
                self._session.flush()
                persons_created += 1

            for alias in aliases:
                normalized_alias = alias.strip()
                if not normalized_alias:
                    continue
                row = self._session.get(
                    PersonAliasORM,
                    {"person_id": normalized_person_key, "alias": normalized_alias},
                )
                if row is None:
                    self._session.add(
                        PersonAliasORM(person_id=normalized_person_key, alias=normalized_alias)
                    )
                aliases_upserted += 1

        self._session.flush()
        return persons_created, aliases_upserted

    def list_alias_map(self) -> dict[str, list[str]]:
        # Include all persons (even without aliases) for resolve_person_key
        all_persons: dict[str, list[str]] = {
            row.id: [] for row in self._session.execute(select(PersonORM)).scalars()
        }
        rows = self._session.execute(
            select(PersonAliasORM).order_by(
                PersonAliasORM.person_id.asc(),
                PersonAliasORM.alias.asc(),
            )
        ).scalars()
        for row in rows:
            all_persons.setdefault(row.person_id, []).append(row.alias)
        return all_persons

    def list_person_display_names(self) -> dict[str, str]:
        rows = self._session.execute(select(PersonORM).order_by(PersonORM.id.asc())).scalars()
        return {row.id: row.display_name for row in rows}

    def get_self_platform_user_ids(self, platform: str) -> set[str]:
        normalized_platform = self._normalize_platform(platform)
        rows = self._session.execute(
            select(PlatformIdentityORM.platform_user_id).where(
                PlatformIdentityORM.platform == normalized_platform,
                PlatformIdentityORM.is_self.is_(True),
            )
        )
        return {row[0] for row in rows}

    def upsert_person_alias_if_safe(
        self,
        *,
        person_id: str,
        alias: str,
        dry_run: bool = False,
    ) -> tuple[bool, bool]:
        normalized_alias = alias.strip()
        if not normalized_alias:
            return False, False

        existing_rows = (
            self._session.execute(
                select(PersonAliasORM).where(PersonAliasORM.alias == normalized_alias)
            )
            .scalars()
            .all()
        )

        for row in existing_rows:
            if row.person_id != person_id:
                return False, True

        if existing_rows:
            return False, False

        if not dry_run:
            self._session.add(PersonAliasORM(person_id=person_id, alias=normalized_alias))

        return True, False

    def resolve_wechat_sender(
        self,
        *,
        platform: str,
        platform_user_id: str,
        account_name: str | None,
        is_self: bool,
        dry_run: bool = False,
    ) -> WechatSenderResolution:
        normalized_platform = self._normalize_platform(platform)
        normalized_user_id = self._normalize_platform_user_id(platform_user_id)
        normalized_account_name = (account_name or "").strip()
        if not normalized_platform:
            raise ValueError("platform is required")
        if not normalized_user_id:
            raise ValueError("platform_user_id is required")

        existing_identity = (
            self._session.execute(
                select(PlatformIdentityORM).where(
                    PlatformIdentityORM.platform == normalized_platform,
                    PlatformIdentityORM.platform_user_id == normalized_user_id,
                )
            )
            .scalars()
            .first()
        )

        if is_self:
            person = self._get_default_self_person()
            identity_created = existing_identity is None
            if existing_identity is not None and not dry_run:
                existing_identity.person_id = person.id
                existing_identity.is_self = True
            elif not dry_run:
                self._session.add(
                    PlatformIdentityORM(
                        id=f"platform_identity:{uuid7_str()}",
                        person_id=person.id,
                        platform=normalized_platform,
                        platform_user_id=normalized_user_id,
                        is_self=True,
                        created_at=utc_now_iso(),
                    )
                )

            return WechatSenderResolution(
                person_id=person.id,
                person_created=False,
                identity_created=identity_created,
                alias_created=False,
                alias_skipped_collision=False,
            )

        person_created = False
        identity_created = False
        if existing_identity is not None:
            # Path A: identity already exists. Person may have been deleted;
            # in dry_run mode we flag person_created but do not write.
            person_id = existing_identity.person_id
            person = self._session.get(PersonORM, person_id)  # type: ignore[assignment]
            if person is None:
                person_created = True
                if not dry_run:
                    person = PersonORM(
                        id=person_id,
                        display_name=normalized_account_name or normalized_user_id,
                        created_at=utc_now_iso(),
                    )
                    self._session.add(person)
                    self._session.flush()
            if not dry_run:
                existing_identity.is_self = False
        else:
            person_id = self._stable_platform_person_id(
                platform=normalized_platform,
                platform_user_id=normalized_user_id,
            )
            person = self._session.get(PersonORM, person_id)  # type: ignore[assignment]
            if person is None:
                person_created = True
                if not dry_run:
                    person = PersonORM(
                        id=person_id,
                        display_name=normalized_account_name or normalized_user_id,
                        created_at=utc_now_iso(),
                    )
                    self._session.add(person)
                    self._session.flush()
            identity_created = True
            if not dry_run:
                self._session.add(
                    PlatformIdentityORM(
                        id=f"platform_identity:{uuid7_str()}",
                        person_id=person_id,
                        platform=normalized_platform,
                        platform_user_id=normalized_user_id,
                        is_self=False,
                        created_at=utc_now_iso(),
                    )
                )

        if (
            not dry_run
            and person is not None
            and normalized_account_name
            and person.display_name.strip() in {"", normalized_user_id}
            and person.display_name != normalized_account_name
        ):
            person.display_name = normalized_account_name

        alias_created, alias_skipped_collision = self.upsert_person_alias_if_safe(
            person_id=person_id,
            alias=normalized_account_name,
            dry_run=dry_run,
        )

        return WechatSenderResolution(
            person_id=person_id,
            person_created=person_created,
            identity_created=identity_created,
            alias_created=alias_created,
            alias_skipped_collision=alias_skipped_collision,
        )
