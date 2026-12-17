"""Modelos de dados para configuração, snapshot do browser e plano de ações."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, model_validator

TabColor = Literal[
    "grey",
    "blue",
    "red",
    "yellow",
    "green",
    "pink",
    "purple",
    "cyan",
    "orange",
]


class Tab(BaseModel):
    """Representa uma guia aberta no navegador."""

    id: int
    window_id: int = Field(alias="windowId", default=1)
    title: str = ""
    url: str = ""
    pinned: bool = False
    active: bool = False
    audible: bool = False
    group_id: int = Field(alias="groupId", default=-1)

    model_config = {"populate_by_name": True}

    @property
    def domain(self) -> str:
        parsed = urlparse(self.url)
        return (parsed.hostname or "").lower()


class BrowserSnapshot(BaseModel):
    """Estado atual das guias coletado pela extensão."""

    tabs: list[Tab] = Field(default_factory=list)
    captured_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class MatchCriteria(BaseModel):
    """Critérios de matching de uma regra (AND entre campos, OR dentro de listas)."""

    domains: list[str] = Field(default_factory=list)
    url_regex: list[str] = Field(default_factory=list)
    title_regex: list[str] = Field(default_factory=list)
    url_contains: list[str] = Field(default_factory=list)
    title_contains: list[str] = Field(default_factory=list)
    min_tabs_in_domain: int | None = None
    pinned: bool | None = None
    already_grouped: bool | None = None


class Rule(BaseModel):
    """Uma regra heurística avaliada em ordem de prioridade."""

    name: str
    match: MatchCriteria
    action: Literal["group", "archive", "ignore"]

    # Campos para action == "group"
    group_name: str | None = None
    color: TabColor = "grey"
    collapsed: bool = False

    # Campos para action == "archive"
    category: str | None = None
    close_tabs: bool = True
    file: str | None = None

    @model_validator(mode="after")
    def validate_action_fields(self) -> Rule:
        if self.action == "group" and not self.group_name:
            self.group_name = self.name
        if self.action == "archive" and not self.category:
            self.category = self.name
        return self


class DefaultsConfig(BaseModel):
    archive_dir: str = "./archives"
    archive_file_pattern: str = "{date}.md"
    skip_pinned: bool = True
    skip_active: bool = False
    skip_audible: bool = True
    deduplicate: bool = True


class FallbackConfig(BaseModel):
    action: Literal["ignore", "group_by_domain"] = "ignore"
    min_tabs_per_domain: int = 3
    color: TabColor = "grey"
    collapsed: bool = True


class Config(BaseModel):
    defaults: DefaultsConfig = Field(default_factory=DefaultsConfig)
    rules: list[Rule] = Field(default_factory=list)
    fallback: FallbackConfig = Field(default_factory=FallbackConfig)


class GroupAction(BaseModel):
    """Ação de agrupar guias em um Tab Group dentro de uma janela específica."""

    window_id: int
    group_name: str
    color: TabColor = "grey"
    collapsed: bool = False
    rule_name: str
    tabs: list[Tab] = Field(default_factory=list)


class ArchiveItem(BaseModel):
    """Uma guia marcada para arquivamento em Markdown."""

    tab: Tab
    category: str
    rule_name: str
    close_tab: bool = True
    target_file: str | None = None


class SkippedTab(BaseModel):
    """Guia que não sofrerá alteração e o motivo."""

    tab: Tab
    reason: str


class ActionPlan(BaseModel):
    """Plano completo gerado pelo motor heurístico (usado no preview e no apply)."""

    groups: list[GroupAction] = Field(default_factory=list)
    archives: list[ArchiveItem] = Field(default_factory=list)
    skipped: list[SkippedTab] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def to_extension_commands(self) -> dict:
        """Converte o plano em comandos enxutos para a extensão do navegador."""
        return {
            "groups": [
                {
                    "windowId": g.window_id,
                    "title": g.group_name,
                    "color": g.color,
                    "collapsed": g.collapsed,
                    "tabIds": [t.id for t in g.tabs],
                }
                for g in self.groups
                if g.tabs
            ],
            "closeTabIds": [a.tab.id for a in self.archives if a.close_tab],
        }
