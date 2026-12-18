"""Единый источник правды для экономики игры: смета, пресеты бюджетов и цены рычагов."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Any

MILLION = 1_000_000
CONFIG_PATH = Path(__file__).with_name("config.json")


@lru_cache(maxsize=1)
def load_economy_config() -> dict[str, Any]:
    """Загружает конфигурацию экономики из config.json."""
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def default_preset_id() -> str:
    """Возвращает идентификатор базового пресета экономики."""
    return str(load_economy_config()["default_preset"])


def list_presets() -> dict[str, dict[str, Any]]:
    """Возвращает все доступные экономические пресеты."""
    return dict(load_economy_config()["presets"])


def get_preset(preset_id: str | None = None) -> dict[str, Any]:
    """Возвращает настройки указанного пресета (или базового по умолчанию)."""
    config = load_economy_config()
    key = preset_id or config["default_preset"]
    if key not in config["presets"]:
        raise KeyError(f"Неизвестный пресет экономики: {key!r}")
    return config["presets"][key]


def project_cost_millions(preset_id: str | None = None) -> int:
    """Смета проекта реконструкции в млн ₽."""
    return int(get_preset(preset_id)["project_cost_millions"])


def project_cost_rub(preset_id: str | None = None) -> float:
    """Смета проекта реконструкции в рублях."""
    return float(project_cost_millions(preset_id) * MILLION)


def all_budgets_millions(preset_id: str | None = None) -> dict[str, int]:
    """Стартовые бюджеты всех ролей в млн ₽ для пресета."""
    return {role_id: int(value) for role_id, value in get_preset(preset_id)["budgets_millions"].items()}


def role_budget_millions(role_id: str, preset_id: str | None = None) -> int:
    """Стартовый бюджет конкретной роли в млн ₽."""
    budgets = get_preset(preset_id)["budgets_millions"]
    if role_id not in budgets:
        raise KeyError(f"Неизвестная роль в конфиге экономики: {role_id!r}")
    return int(budgets[role_id])


def role_targets(role_id: str, preset_id: str | None = None) -> dict[str, Any]:
    """Рекомендуемые переговорные ориентиры роли для промптов и контекста."""
    return dict(get_preset(preset_id).get("targets_millions", {}).get(role_id, {}))


def lever_cost_millions(lever_id: str) -> int:
    """Базовая стоимость рычага в млн ₽."""
    costs = load_economy_config()["lever_costs_millions"]
    return int(costs.get(lever_id, 0))


def lever_cost_rub(lever_id: str) -> float:
    """Базовая стоимость рычага в рублях."""
    return float(lever_cost_millions(lever_id) * MILLION)


def admin_cap_with_water_millions(preset_id: str | None = None, budget_millions: int | None = None) -> int:
    """Максимальный взнос Администрации в смету при включённом подвозе воды."""
    budget = role_budget_millions("city_administration", preset_id) if budget_millions is None else int(budget_millions)
    return max(0, budget - lever_cost_millions("water_supply"))
