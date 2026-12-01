from __future__ import annotations

from pathlib import Path

import typer

from openeternal.cli.utils import DB_OPTION, open_session_scope
from openeternal.infrastructure.db.evidence_store import EvidenceStore
from openeternal.infrastructure.db.identity_store import IdentityStore
from openeternal.infrastructure.paths import get_data_dir
from openeternal.utils.audit import audited_command

identity_app = typer.Typer(
    add_completion=False,
    help="Manage self identity, aliases, and WeChat sender resolution.",
)


@identity_app.command("set-self")
@audited_command("identity", "set-self")
def set_self_identity(
    platform: str = typer.Option(..., "--platform"),
    platform_user_id: str = typer.Option(..., "--platform-user-id"),
    display_name: str = typer.Option("Me", "--display-name"),
    db: str | None = DB_OPTION,
) -> None:
    """设置当前用户在指定平台的身份。"""
    with open_session_scope(db) as session:
        _, person, identity = IdentityStore(session).set_self_identity(
            platform=platform,
            platform_user_id=platform_user_id,
            display_name=display_name,
        )
        typer.echo(
            f"ok platform={identity.platform} platform_user_id={identity.platform_user_id} "
            f"person_id={person.id}"
        )


@identity_app.command("import-aliases")
@audited_command("identity", "import-aliases")
def import_aliases(
    path: Path | None = typer.Option(None, "--path"),
    db: str | None = DB_OPTION,
) -> None:
    """从 JSON 文件导入人员别名映射。"""
    aliases_path = path or (get_data_dir() / "people_aliases.json")
    if not aliases_path.exists():
        raise typer.BadParameter(f"aliases file not found: {aliases_path}")

    with open_session_scope(db) as session:
        persons_created, aliases_upserted = IdentityStore(session).import_aliases(path=aliases_path)
        msg = (
            f"ok path={aliases_path} persons_created={persons_created} "
            f"aliases_upserted={aliases_upserted}"
        )
        typer.echo(msg)


@identity_app.command("resolve-wechat-senders")
@audited_command("identity", "resolve-wechat-senders")
def resolve_wechat_senders(
    dry_run: bool = typer.Option(False, "--dry-run"),
    offset: int = typer.Option(0, "--offset", min=0),
    limit: int | None = typer.Option(None, "--limit", min=1),
    db: str | None = DB_OPTION,
) -> None:
    """解析微信发送者并绑定到 person 身份。"""
    with open_session_scope(db) as session:
        evidence_store = EvidenceStore(session)
        identity_store = IdentityStore(session)

        rows_seen = 0
        rows_skipped = 0
        people_bound = 0
        persons_created = 0
        identities_created = 0
        aliases_created = 0
        aliases_skipped_collision = 0

        for candidate in evidence_store.iter_wechat_sender_candidates(offset=offset, limit=limit):
            rows_seen += 1
            if candidate.skip_reason is not None:
                rows_skipped += 1
                continue

            assert candidate.platform is not None
            assert candidate.platform_user_id is not None

            resolution = identity_store.resolve_wechat_sender(
                platform=candidate.platform,
                platform_user_id=candidate.platform_user_id,
                account_name=candidate.account_name,
                is_self=candidate.is_self,
                dry_run=dry_run,
            )
            persons_created += int(resolution.person_created)
            identities_created += int(resolution.identity_created)
            aliases_created += int(resolution.alias_created)
            aliases_skipped_collision += int(resolution.alias_skipped_collision)

            should_bind_person = resolution.person_id not in candidate.people
            if dry_run:
                people_bound += int(should_bind_person)
                continue

            committed_by_people_update = False
            if should_bind_person:
                update_result = evidence_store.update_people(
                    evidence_id=candidate.evidence_id,
                    person_key=resolution.person_id,
                )
                if update_result is None:
                    session.rollback()
                    rows_skipped += 1
                    continue
                if update_result.changed:
                    people_bound += 1
                    committed_by_people_update = True

            if not committed_by_people_update:
                session.commit()

        lines = [
            f"dry_run={int(dry_run)}",
            f"offset={offset}",
            f"limit={limit if limit is not None else 'all'}",
            f"rows_seen={rows_seen}",
            f"rows_skipped={rows_skipped}",
            f"people_bound={people_bound}",
            f"persons_created={persons_created}",
            f"identities_created={identities_created}",
            f"aliases_created={aliases_created}",
            f"aliases_skipped_collision={aliases_skipped_collision}",
        ]
        typer.echo("\n".join(lines))
