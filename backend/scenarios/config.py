"""Загрузка, валидация и доступ к карточкам сценариев из catalog.json."""

from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path
from typing import Any

from economy.config import all_budgets_millions, list_presets, project_cost_millions

CATALOG_PATH = Path(__file__).with_name("catalog.json")
KNOWN_ROLES = frozenset(
    {
        "city_administration",
        "industrial_holding",
        "regional_government",
        "city_residents",
        "environmental_ngo",
    }
)
ALLOWED_RULE_TYPES = frozenset({"remaining_multiplier", "condition_delta", "metric_share_delta"})
ALLOWED_OPS = frozenset({"==", "!=", "<", "<=", ">", ">="})


def _validate_clause(scenario_id: str, rule_id: str, clause: dict[str, Any]) -> None:
    if not isinstance(clause, dict) or not {"metric", "op", "value"} <= set(clause):
        raise ValueError(f"Сценарий {scenario_id!r}, правило {rule_id!r}: некорректное условие {clause!r}")
    if clause["op"] not in ALLOWED_OPS:
        raise ValueError(f"Сценарий {scenario_id!r}, правило {rule_id!r}: неизвестный оператор {clause['op']!r}")


def _validate_catalog(catalog: dict[str, Any]) -> None:
    scenarios = catalog.get("scenarios")
    if not isinstance(scenarios, dict) or not scenarios:
        raise ValueError("В catalog.json должен быть непустой словарь scenarios.")
    default_id = catalog.get("default_scenario")
    if default_id not in scenarios:
        raise ValueError(f"default_scenario {default_id!r} отсутствует в scenarios.")

    known_presets = set(list_presets().keys())
    for scenario_id, item in scenarios.items():
        preset_id = item.get("economy_preset_id")
        if preset_id not in known_presets:
            raise ValueError(f"Сценарий {scenario_id!r}: неизвестный economy_preset_id {preset_id!r}.")
        briefings = item.get("role_briefings", {})
        if set(briefings.keys()) != KNOWN_ROLES:
            raise ValueError(f"Сценарий {scenario_id!r}: role_briefings должен содержать ровно 5 ролей.")
        seen_rule_ids: set[str] = set()
        for rule in item.get("kpi_rules", []):
            rule_id = rule.get("id")
            if not rule_id or rule_id in seen_rule_ids:
                raise ValueError(f"Сценарий {scenario_id!r}: дублирующийся или пустой id правила {rule_id!r}.")
            seen_rule_ids.add(rule_id)
            if rule.get("role_id") not in KNOWN_ROLES:
                raise ValueError(f"Сценарий {scenario_id!r}, правило {rule_id!r}: неизвестная роль {rule.get('role_id')!r}.")
            rule_type = rule.get("type")
            if rule_type not in ALLOWED_RULE_TYPES:
                raise ValueError(f"Сценарий {scenario_id!r}, правило {rule_id!r}: неизвестный тип {rule_type!r}.")
            if rule_type == "condition_delta":
                for group in ("all", "any"):
                    for clause in rule.get(group, []):
                        _validate_clause(scenario_id, rule_id, clause)
                if not rule.get("all") and not rule.get("any"):
                    raise ValueError(f"Сценарий {scenario_id!r}, правило {rule_id!r}: требуется непустое условие all/any.")


@lru_cache(maxsize=1)
def load_scenarios_catalog() -> dict[str, Any]:
    """Загружает и валидирует catalog.json."""
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    _validate_catalog(catalog)
    return catalog


def default_scenario_id() -> str:
    """Идентификатор сценария по умолчанию."""
    return str(load_scenarios_catalog()["default_scenario"])


def scenario_order() -> list[str]:
    """Порядок карточек сценариев для отображения в интерфейсе."""
    catalog = load_scenarios_catalog()
    order = catalog.get("order")
    if isinstance(order, list) and order:
        return [str(item) for item in order if item in catalog["scenarios"]]
    return list(catalog["scenarios"].keys())


def list_scenarios() -> dict[str, dict[str, Any]]:
    """Возвращает копию словаря всех сценариев."""
    return deepcopy(load_scenarios_catalog()["scenarios"])


def get_scenario(scenario_id: str | None = None) -> dict[str, Any]:
    """Возвращает конфигурацию сценария (или базового при scenario_id=None)."""
    catalog = load_scenarios_catalog()
    key = scenario_id or catalog["default_scenario"]
    if key not in catalog["scenarios"]:
        raise KeyError(f"Неизвестный сценарий: {key!r}")
    return deepcopy(catalog["scenarios"][key])


def scenario_economy_preset(scenario_id: str | None = None) -> str:
    """ID экономического пресета для указанного сценария."""
    return str(get_scenario(scenario_id)["economy_preset_id"])


def scenario_lever_overrides(scenario_id: str | None = None) -> dict[str, Any]:
    """Переопределения стоимостей рычагов для указанного сценария."""
    return deepcopy(get_scenario(scenario_id).get("lever_effect_overrides") or {})


def scenario_consequences_overrides(scenario_id: str | None = None) -> dict[str, Any]:
    """Переопределения весов и порогов модели последствий для указанного сценария."""
    return deepcopy(get_scenario(scenario_id).get("consequences_overrides") or {})


def scenario_kpi_rules(scenario_id: str | None = None) -> list[dict[str, Any]]:
    """Декларативные правила сценарного влияния на KPI ролей."""
    return deepcopy(get_scenario(scenario_id).get("kpi_rules") or [])


def public_scenario_card(scenario_id: str | None = None) -> dict[str, Any]:
    """Публичная карточка сценария для UI (пролог, бюджеты, условия, брифинги ролей)."""
    item = get_scenario(scenario_id)
    preset_id = str(item["economy_preset_id"])
    budgets = all_budgets_millions(preset_id)
    return {
        "id": str(item["id"]),
        "title": str(item["title"]),
        "tagline": str(item["tagline"]),
        "difficulty": str(item["difficulty"]),
        "difficulty_label": str(item["difficulty_label"]),
        "prologue_ui": str(item["prologue_ui"]),
        "dilemma_ui": str(item["dilemma_ui"]),
        "economy_preset_id": preset_id,
        "project_cost_millions": project_cost_millions(preset_id),
        "budgets_millions": budgets,
        "total_reserves_millions": sum(budgets.values()),
        "aggravating_conditions_ui": list(item.get("aggravating_conditions_ui") or []),
        "role_briefings": deepcopy(item["role_briefings"]),
    }


def public_scenario_cards() -> list[dict[str, Any]]:
    """Возвращает упорядоченный список всех публичных карточек сценариев."""
    return [public_scenario_card(scenario_id) for scenario_id in scenario_order()]
