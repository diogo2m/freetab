"""Testes do arquivador Markdown."""

from datetime import datetime

from freetab.archiver import archive_plan, backup_archive_targets, restore_archive_backups
from freetab.models import ActionPlan, ArchiveItem, DefaultsConfig, Tab


def test_archive_plan_writes_markdown(tmp_path):
    defaults = DefaultsConfig(archive_dir=str(tmp_path), archive_file_pattern="{date}.md")
    plan = ActionPlan(
        archives=[
            ArchiveItem(
                tab=Tab(id=1, windowId=1, title="Artigo [Legal]", url="https://medium.com/1"),
                category="Leitura",
                rule_name="Leitura",
            ),
            ArchiveItem(
                tab=Tab(id=2, windowId=1, title="Outro", url="https://dev.to/2"),
                category="Leitura",
                rule_name="Leitura",
            ),
        ]
    )

    files = archive_plan(plan, defaults, now=datetime(2026, 12, 17, 14, 30))
    assert len(files) == 1
    assert files[0].name == "2026-12-17.md"

    content = files[0].read_text(encoding="utf-8")
    assert "# Guias Arquivadas (2026-12-17)" in content
    assert "## Sessão 2026-12-17 14:30" in content
    assert "### Leitura" in content
    assert "- [Artigo \\[Legal\\]](https://medium.com/1)" in content
    assert "- [Outro](https://dev.to/2)" in content


def test_backup_and_restore_archive_targets(tmp_path):
    defaults = DefaultsConfig(archive_dir=str(tmp_path), archive_file_pattern="{date}.md")
    now = datetime(2026, 12, 17, 15, 0)
    plan = ActionPlan(
        archives=[
            ArchiveItem(
                tab=Tab(id=1, windowId=1, title="Artigo", url="https://medium.com/1"),
                category="Leitura",
                rule_name="Leitura",
            )
        ]
    )

    # Caso 1: arquivo não existia antes -> restore remove o arquivo criado
    backups = backup_archive_targets(plan, defaults, now=now)
    files = archive_plan(plan, defaults, now=now)
    assert files[0].exists()

    restore_archive_backups(backups)
    assert not files[0].exists()

    # Caso 2: arquivo já existia -> restore volta ao conteúdo original
    files[0].write_text("# Conteúdo anterior\n", encoding="utf-8")
    backups2 = backup_archive_targets(plan, defaults, now=now)
    archive_plan(plan, defaults, now=now)
    assert "Artigo" in files[0].read_text(encoding="utf-8")

    restore_archive_backups(backups2)
    assert files[0].read_text(encoding="utf-8") == "# Conteúdo anterior\n"

