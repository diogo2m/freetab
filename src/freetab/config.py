"""Carregamento e validação do arquivo YAML de configuração."""

from __future__ import annotations

from pathlib import Path

import yaml

from freetab.models import Config


def load_config(path: str | Path) -> Config:
    """Lê e valida um arquivo YAML de configuração."""
    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Arquivo de configuração não encontrado: {config_path}")

    with config_path.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    return Config.model_validate(raw)
