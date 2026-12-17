"""Arquivamento de guias em arquivos Markdown organizados por data e categoria."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from freetab.models import ActionPlan, ArchiveItem, DefaultsConfig


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", text.strip().lower()).strip("-")
    return slug or "geral"


def _resolve_target_path(
    item: ArchiveItem,
    defaults: DefaultsConfig,
    now: datetime,
) -> Path:
    archive_dir = Path(defaults.archive_dir).expanduser()
    if item.target_file:
        return archive_dir / item.target_file

    filename = defaults.archive_file_pattern.format(
        date=now.strftime("%Y-%m-%d"),
        category=_slugify(item.category),
    )
    return archive_dir / filename


def backup_archive_targets(
    plan: ActionPlan,
    defaults: DefaultsConfig,
    now: datetime | None = None,
) -> dict[str, str | None]:
    """Salva o conteúdo atual dos arquivos que serão modificados (None se não existir)."""
    if not plan.archives:
        return {}
    timestamp = now or datetime.now()
    backups: dict[str, str | None] = {}
    for item in plan.archives:
        target = _resolve_target_path(item, defaults, timestamp)
        key = str(target)
        if key not in backups:
            backups[key] = target.read_text(encoding="utf-8") if target.exists() else None
    return backups


def restore_archive_backups(backups: dict[str, str | None]) -> list[str]:
    """Restaura os arquivos Markdown para o estado anterior ao apply."""
    restored: list[str] = []
    for path_str, content in backups.items():
        path = Path(path_str)
        if content is None:
            if path.exists():
                path.unlink()
                restored.append(path_str)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            restored.append(path_str)
    return restored


def archive_plan(
    plan: ActionPlan,
    defaults: DefaultsConfig,
    now: datetime | None = None,
) -> list[Path]:
    """Escreve os itens arquivados do ActionPlan em arquivos Markdown.

    Retorna a lista de caminhos criados ou atualizados.
    """
    if not plan.archives:
        return []

    timestamp = now or datetime.now()
    by_file: dict[Path, dict[str, list[ArchiveItem]]] = defaultdict(lambda: defaultdict(list))

    for item in plan.archives:
        target = _resolve_target_path(item, defaults, timestamp)
        by_file[target][item.category].append(item)

    written_files: list[Path] = []
    header_time = timestamp.strftime("%Y-%m-%d %H:%M")

    for file_path, categories in by_file.items():
        file_path.parent.mkdir(parents=True, exist_ok=True)
        is_new = not file_path.exists() or file_path.stat().st_size == 0

        lines: list[str] = []
        if is_new:
            lines.append(f"# Guias Arquivadas ({file_path.stem})")
            lines.append("")

        lines.append(f"## Sessão {header_time}")
        lines.append("")

        for category, items in categories.items():
            lines.append(f"### {category}")
            for item in items:
                title = (item.tab.title or item.tab.url).replace("[", "\\[").replace("]", "\\]")
                lines.append(f"- [{title}]({item.tab.url})")
            lines.append("")

        with file_path.open("a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

        written_files.append(file_path)

    return written_files
