"""Motor heurístico para classificar guias em grupos, arquivamentos ou ignoradas."""

from __future__ import annotations

import fnmatch
import re
from collections import Counter
from datetime import datetime, timezone

from freetab.models import (
    ActionPlan,
    ArchiveItem,
    BrowserSnapshot,
    Config,
    GroupAction,
    MatchCriteria,
    Rule,
    SkippedTab,
    Tab,
)

INTERNAL_SCHEMES = (
    "chrome://",
    "chrome-extension://",
    "edge://",
    "brave://",
    "about:",
    "moz-extension://",
)


def _is_internal_url(url: str) -> bool:
    lower = url.lower().strip()
    return not lower or any(lower.startswith(scheme) for scheme in INTERNAL_SCHEMES)


def _matches_domain(domain: str, patterns: list[str]) -> bool:
    if not domain:
        return False
    for pattern in patterns:
        pat = pattern.lower().strip()
        if fnmatch.fnmatch(domain, pat):
            return True
    return False


def _matches_criteria(
    tab: Tab,
    criteria: MatchCriteria,
    domain_counts: Counter[str],
) -> bool:
    if criteria.pinned is not None and tab.pinned != criteria.pinned:
        return False

    if criteria.already_grouped is not None:
        is_grouped = tab.group_id != -1
        if is_grouped != criteria.already_grouped:
            return False

    if criteria.min_tabs_in_domain is not None:
        if domain_counts[tab.domain] < criteria.min_tabs_in_domain:
            return False

    if criteria.domains and not _matches_domain(tab.domain, criteria.domains):
        return False

    url_lower = tab.url.lower()
    title_lower = tab.title.lower()

    if criteria.url_contains and not any(s.lower() in url_lower for s in criteria.url_contains):
        return False

    if criteria.title_contains and not any(
        s.lower() in title_lower for s in criteria.title_contains
    ):
        return False

    if criteria.url_regex and not any(
        re.search(pat, tab.url, re.IGNORECASE) for pat in criteria.url_regex
    ):
        return False

    if criteria.title_regex and not any(
        re.search(pat, tab.title, re.IGNORECASE) for pat in criteria.title_regex
    ):
        return False

    return True


def build_action_plan(snapshot: BrowserSnapshot, config: Config) -> ActionPlan:
    """Avalia o snapshot de guias contra a configuração YAML e retorna um ActionPlan."""
    defaults = config.defaults
    groups_map: dict[tuple[int, str], GroupAction] = {}
    archives: list[ArchiveItem] = []
    skipped: list[SkippedTab] = []

    eligible_tabs: list[Tab] = []
    seen_urls: set[str] = set()

    for tab in snapshot.tabs:
        if _is_internal_url(tab.url):
            skipped.append(SkippedTab(tab=tab, reason="página interna do navegador"))
            continue

        if tab.pinned and defaults.skip_pinned:
            # Permite que regras explícitas com pinned=True ainda capturem, se existirem
            has_pinned_rule = any(r.match.pinned is True for r in config.rules)
            if not has_pinned_rule:
                skipped.append(SkippedTab(tab=tab, reason="guia fixada (pinned)"))
                continue

        if tab.active and defaults.skip_active:
            skipped.append(SkippedTab(tab=tab, reason="guia ativa"))
            continue

        if defaults.deduplicate and tab.url in seen_urls:
            if tab.audible and defaults.skip_audible:
                skipped.append(SkippedTab(tab=tab, reason="duplicada, mas reproduzindo áudio"))
            else:
                archives.append(
                    ArchiveItem(
                        tab=tab,
                        category="Duplicadas",
                        rule_name="deduplicate",
                        close_tab=True,
                    )
                )
            continue

        seen_urls.add(tab.url)
        eligible_tabs.append(tab)

    domain_counts = Counter(tab.domain for tab in eligible_tabs if tab.domain)
    unmatched: list[Tab] = []

    for tab in eligible_tabs:
        matched_rule: Rule | None = None
        for rule in config.rules:
            if tab.pinned and defaults.skip_pinned and rule.match.pinned is not True:
                continue
            if _matches_criteria(tab, rule.match, domain_counts):
                matched_rule = rule
                break

        if matched_rule is None:
            if tab.pinned and defaults.skip_pinned:
                skipped.append(SkippedTab(tab=tab, reason="guia fixada (pinned)"))
            else:
                unmatched.append(tab)
            continue

        if matched_rule.action == "ignore":
            skipped.append(SkippedTab(tab=tab, reason=f"regra '{matched_rule.name}' (ignore)"))
        elif matched_rule.action == "group":
            group_name = matched_rule.group_name or matched_rule.name
            key = (tab.window_id, group_name)
            if key not in groups_map:
                groups_map[key] = GroupAction(
                    window_id=tab.window_id,
                    group_name=group_name,
                    color=matched_rule.color,
                    collapsed=matched_rule.collapsed,
                    rule_name=matched_rule.name,
                    tabs=[],
                )
            groups_map[key].tabs.append(tab)
        elif matched_rule.action == "archive":
            if tab.audible and defaults.skip_audible:
                skipped.append(
                    SkippedTab(
                        tab=tab,
                        reason=f"reproduzindo áudio (protegida da regra '{matched_rule.name}')",
                    )
                )
                continue
            archives.append(
                ArchiveItem(
                    tab=tab,
                    category=matched_rule.category or matched_rule.name,
                    rule_name=matched_rule.name,
                    close_tab=matched_rule.close_tabs,
                    target_file=matched_rule.file,
                )
            )

    # Fallback para guias que não casaram com nenhuma regra
    fallback = config.fallback
    unmatched_domain_counts = Counter(tab.domain for tab in unmatched if tab.domain)
    for tab in unmatched:
        if (
            fallback.action == "group_by_domain"
            and tab.domain
            and unmatched_domain_counts[tab.domain] >= fallback.min_tabs_per_domain
        ):
            key = (tab.window_id, tab.domain)
            if key not in groups_map:
                groups_map[key] = GroupAction(
                    window_id=tab.window_id,
                    group_name=tab.domain,
                    color=fallback.color,
                    collapsed=fallback.collapsed,
                    rule_name="fallback:group_by_domain",
                    tabs=[],
                )
            groups_map[key].tabs.append(tab)
        else:
            skipped.append(SkippedTab(tab=tab, reason="sem regra correspondente"))

    return ActionPlan(
        groups=list(groups_map.values()),
        archives=archives,
        skipped=skipped,
        generated_at=datetime.now(timezone.utc),
    )
