"""Unit tests for IdentityStore

覆盖 list_person_display_names、upsert_person_alias_if_safe、set_self_identity、
get_self_platform_user_ids 和 resolve_wechat_sender 的 dedicated 测试。
"""

from __future__ import annotations

from openeternal.infrastructure.db.connection import open_session
from openeternal.infrastructure.db.identity_store import IdentityStore
from openeternal.infrastructure.db.models import PersonAliasORM, PersonORM
from openeternal.utils.time import utc_now_iso

# ---------------------------------------------------------------------------
# list_person_display_names
# ---------------------------------------------------------------------------


def test_list_person_display_names_empty(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    session = open_session(str(db_path))
    try:
        store = IdentityStore(session)
        assert store.list_person_display_names() == {}
    finally:
        session.close()


def test_list_person_display_names_returns_all(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    session = open_session(str(db_path))
    try:
        now = utc_now_iso()
        session.add(PersonORM(id="person:alice", display_name="Alice", created_at=now))
        session.add(PersonORM(id="person:bob", display_name="Bob", created_at=now))
        session.commit()

        store = IdentityStore(session)
        result = store.list_person_display_names()
        assert result == {"person:alice": "Alice", "person:bob": "Bob"}
    finally:
        session.close()


# ---------------------------------------------------------------------------
# upsert_person_alias_if_safe
# ---------------------------------------------------------------------------


def test_upsert_person_alias_if_safe_new_alias(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    session = open_session(str(db_path))
    try:
        session.add(PersonORM(id="person:alice", display_name="Alice", created_at=utc_now_iso()))
        session.commit()

        store = IdentityStore(session)
        added, collision = store.upsert_person_alias_if_safe(
            person_id="person:alice", alias="Alice W"
        )
        assert added is True
        assert collision is False

        # upsert_person_alias_if_safe does session.add but not commit
        session.commit()

        # Verify persisted
        rows = session.query(PersonAliasORM).all()
        assert len(rows) == 1
        assert rows[0].alias == "Alice W"
        assert rows[0].person_id == "person:alice"
    finally:
        session.close()


def test_upsert_person_alias_if_safe_dry_run(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    session = open_session(str(db_path))
    try:
        session.add(PersonORM(id="person:alice", display_name="Alice", created_at=utc_now_iso()))
        session.commit()

        store = IdentityStore(session)
        added, collision = store.upsert_person_alias_if_safe(
            person_id="person:alice", alias="Alice W", dry_run=True
        )
        assert added is True
        assert collision is False

        # Verify NOT persisted
        rows = session.query(PersonAliasORM).all()
        assert len(rows) == 0
    finally:
        session.close()


def test_upsert_person_alias_if_safe_collision(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    session = open_session(str(db_path))
    try:
        now = utc_now_iso()
        session.add(PersonORM(id="person:alice", display_name="Alice", created_at=now))
        session.add(PersonORM(id="person:bob", display_name="Bob", created_at=now))
        session.commit()
        session.add(PersonAliasORM(person_id="person:bob", alias="Shared Name"))
        session.commit()

        store = IdentityStore(session)
        added, collision = store.upsert_person_alias_if_safe(
            person_id="person:alice", alias="Shared Name"
        )
        assert added is False
        assert collision is True
    finally:
        session.close()


def test_upsert_person_alias_if_safe_duplicate_same_person(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    session = open_session(str(db_path))
    try:
        session.add(PersonORM(id="person:alice", display_name="Alice", created_at=utc_now_iso()))
        session.commit()
        session.add(PersonAliasORM(person_id="person:alice", alias="Alice W"))
        session.commit()

        store = IdentityStore(session)
        added, collision = store.upsert_person_alias_if_safe(
            person_id="person:alice", alias="Alice W"
        )
        assert added is False
        assert collision is False
    finally:
        session.close()


def test_upsert_person_alias_if_safe_empty_alias(tmp_path) -> None:
    db_path = tmp_path / "identity.db"
    session = open_session(str(db_path))
    try:
        store = IdentityStore(session)
        added, collision = store.upsert_person_alias_if_safe(person_id="person:alice", alias="  ")
        assert added is False
        assert collision is False
    finally:
        session.close()


# ---------------------------------------------------------------------------
# set_self_identity
# ---------------------------------------------------------------------------


def test_set_self_identity_creates_person_and_identity(tmp_path) -> None:
    """set_self_identity creates person, user, and platform_identity records."""

    db_path = tmp_path / "identity.db"
    session = open_session(str(db_path))
    try:
        store = IdentityStore(session)
        user, person, identity = store.set_self_identity(
            platform="wechat",
            platform_user_id="wxid_me",
            display_name="My Name",
        )

        assert person.display_name == "My Name"
        assert identity.platform == "wechat"
        assert identity.platform_user_id == "wxid_me"
        assert identity.is_self is True

        self_ids = store.get_self_platform_user_ids("wechat")
        assert self_ids == {"wxid_me"}
    finally:
        session.close()


# ---------------------------------------------------------------------------
# get_self_platform_user_ids
# ---------------------------------------------------------------------------


def test_get_self_platform_user_ids_empty(tmp_path) -> None:
    """get_self_platform_user_ids returns empty set when no self identity exists."""
    db_path = tmp_path / "identity.db"
    session = open_session(str(db_path))
    try:
        store = IdentityStore(session)
        assert store.get_self_platform_user_ids("wechat") == set()
    finally:
        session.close()


# ---------------------------------------------------------------------------
# resolve_wechat_sender
# ---------------------------------------------------------------------------


def test_resolve_wechat_sender_creates_person_and_alias(tmp_path) -> None:
    """resolve_wechat_sender creates person, identity, and alias for non-self sender."""
    db_path = tmp_path / "identity.db"
    session = open_session(str(db_path))
    try:
        store = IdentityStore(session)
        result = store.resolve_wechat_sender(
            platform="wechat",
            platform_user_id="wxid_alice",
            account_name="Alice",
            is_self=False,
            dry_run=False,
        )
        session.commit()

        assert result.person_created is True
        assert result.identity_created is True
        assert result.alias_created is True
        assert result.person_id == "person:wechat:wxid_alice"

        alias_map = store.list_alias_map()
        assert alias_map == {"person:wechat:wxid_alice": ["Alice"]}
    finally:
        session.close()
