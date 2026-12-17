"""Testes unitários do motor heurístico."""

from freetab.engine import build_action_plan
from freetab.models import BrowserSnapshot, Config, Tab


def _sample_config() -> Config:
    return Config.model_validate(
        {
            "defaults": {
                "skip_pinned": True,
                "skip_audible": True,
                "deduplicate": True,
            },
            "rules": [
                {
                    "name": "Dev",
                    "match": {"domains": ["github.com", "*.github.io"]},
                    "action": "group",
                    "group_name": "Dev",
                    "color": "blue",
                },
                {
                    "name": "Leitura",
                    "match": {"domains": ["medium.com", "dev.to"]},
                    "action": "archive",
                    "category": "Leitura",
                    "close_tabs": True,
                },
                {
                    "name": "Vídeos",
                    "match": {"domains": ["youtube.com", "*.youtube.com"]},
                    "action": "archive",
                    "category": "Vídeos",
                    "close_tabs": True,
                },
            ],
            "fallback": {
                "action": "group_by_domain",
                "min_tabs_per_domain": 2,
                "color": "grey",
            },
        }
    )


def test_group_archive_and_protections():
    cfg = _sample_config()
    snapshot = BrowserSnapshot(
        tabs=[
            Tab(id=1, windowId=1, title="Repo A", url="https://github.com/org/a"),
            Tab(id=2, windowId=1, title="Repo B", url="https://github.com/org/b"),
            Tab(id=3, windowId=1, title="Repo A dup", url="https://github.com/org/a"),
            Tab(id=4, windowId=1, title="Pinned Mail", url="https://mail.google.com", pinned=True),
            Tab(id=5, windowId=1, title="Artigo", url="https://medium.com/post-1"),
            Tab(id=6, windowId=1, title="Música", url="https://www.youtube.com/watch?v=123", audible=True),
            Tab(id=7, windowId=1, title="Settings", url="chrome://settings"),
        ]
    )

    plan = build_action_plan(snapshot, cfg)

    assert len(plan.groups) == 1
    assert plan.groups[0].group_name == "Dev"
    assert [t.id for t in plan.groups[0].tabs] == [1, 2]

    archived_ids = {a.tab.id: a.category for a in plan.archives}
    assert archived_ids == {3: "Duplicadas", 5: "Leitura"}

    skipped_ids = {s.tab.id for s in plan.skipped}
    assert skipped_ids == {4, 6, 7}


def test_fallback_group_by_domain():
    cfg = _sample_config()
    snapshot = BrowserSnapshot(
        tabs=[
            Tab(id=10, windowId=1, title="News 1", url="https://example.org/1"),
            Tab(id=11, windowId=1, title="News 2", url="https://example.org/2"),
            Tab(id=12, windowId=1, title="Isolada", url="https://other.net/x"),
        ]
    )

    plan = build_action_plan(snapshot, cfg)

    assert len(plan.groups) == 1
    assert plan.groups[0].group_name == "example.org"
    assert [t.id for t in plan.groups[0].tabs] == [10, 11]
    assert [s.tab.id for s in plan.skipped] == [12]
