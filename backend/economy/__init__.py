"""Единый источник правды для экономики игры: смета, пресеты бюджетов и динамические эффекты рычагов."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Any

MILLION = 1_000_000
CONFIG_PATH = Path(__file__).with_name("config.json")

LEVER_OWNERS = {
    "guilt": "regional_government",
    "plant_mode": "industrial_holding",
    "timeline": "industrial_holding",
    "tariffs_freeze": "city_administration",
    "tax_relief": "regional_government",
    "open_sensors": "environmental_ngo",
    "protest_moratorium": "city_residents",
    "water_supply": "city_administration",
}

ROLE_SHORT_LABELS = {
    "city_administration": "Администрация",
    "industrial_holding": "Промкомплекс",
    "regional_government": "Регион",
    "city_residents": "Жители",
    "environmental_ngo": "Эко-НКО",
}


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


def lever_effects_for_value(lever_id: str, value: Any) -> dict[str, int]:
    """Возвращает словарь изменений бюджета {role_id: delta_millions} для значения рычага."""
    spec = load_economy_config()["lever_effects"].get(lever_id, {})
    if "when_true" in spec:
        if value is True:
            return {role_id: int(delta) for role_id, delta in spec["when_true"].items()}
        return {}
    if "by_value" in spec:
        effects = spec["by_value"].get(str(value), {})
        return {role_id: int(delta) for role_id, delta in effects.items()}
    if "interpolation" in spec and isinstance(value, int) and not isinstance(value, bool):
        cfg = spec["interpolation"]
        baseline = int(cfg["baseline"])
        if value == baseline:
            return {}
        if value < baseline:
            span = max(1, baseline - int(cfg["min_months"]))
            delta = round((baseline - value) / span * int(cfg["min_delta"]))
        else:
            span = max(1, int(cfg["max_months"]) - baseline)
            delta = round((value - baseline) / span * int(cfg["max_delta"]))
        return {cfg["role_id"]: int(delta)} if delta else {}
    return {}


def lever_cost_millions(lever_id: str) -> int:
    """Прямой расход (в млн ₽) для владельца при активации рычага (для совместимости со схемами API)."""
    spec = load_economy_config()["lever_effects"].get(lever_id, {})
    owner_id = LEVER_OWNERS.get(lever_id)
    if not owner_id:
        return 0
    if "when_true" in spec:
        delta = int(spec["when_true"].get(owner_id, 0))
        return max(0, -delta)
    if "by_value" in spec:
        worst = min((int(effects.get(owner_id, 0)) for effects in spec["by_value"].values()), default=0)
        return max(0, -worst)
    return 0


def lever_cost_rub(lever_id: str) -> float:
    """Прямой расход (в рублях) для владельца при активации рычага."""
    return float(lever_cost_millions(lever_id) * MILLION)


def role_budget_breakdown(
    role_id: str,
    base_budget_rub: float,
    levers: dict[str, Any],
) -> dict[str, Any]:
    """Считает динамический доступный бюджет роли с учётом всех активных рычагов протокола."""
    modifiers: list[dict[str, Any]] = []
    net_delta = 0.0
    external_bonus = 0.0
    direct_spend = 0.0

    for lever_id, value in levers.items():
        effects = lever_effects_for_value(lever_id, value)
        delta_m = effects.get(role_id, 0)
        if not delta_m:
            continue
        delta_rub = float(delta_m * MILLION)
        owner_id = LEVER_OWNERS.get(lever_id)
        is_external = owner_id is not None and owner_id != role_id
        net_delta += delta_rub
        if delta_rub > 0 and is_external:
            external_bonus += delta_rub
        if delta_rub < 0:
            direct_spend += -delta_rub
        modifiers.append(
            {
                "lever_id": lever_id,
                "owner_role_id": owner_id,
                "delta_rub": delta_rub,
                "delta_millions": delta_m,
                "is_external": is_external,
            }
        )

    raw_effective = float(base_budget_rub) + net_delta
    return {
        "base_budget": float(base_budget_rub),
        "delta": net_delta,
        "direct_spend": direct_spend,
        "spent_on_levers": max(0.0, -net_delta),
        "external_bonus": external_bonus,
        "raw_effective": raw_effective,
        "effective_budget": max(0.0, raw_effective),
        "modifiers": modifiers,
    }


def effective_budget_millions(
    role_id: str,
    base_budget_millions: int,
    levers: dict[str, Any],
) -> int:
    """Доступный бюджет роли в млн ₽ с учётом выбранных условий."""
    breakdown = role_budget_breakdown(role_id, float(base_budget_millions * MILLION), levers)
    return int(round(breakdown["effective_budget"] / MILLION))


def spent_on_role_levers_rub(role_id: str, values: dict[str, Any]) -> int:
    """Прямые расходы (списания) роли по её собственным условиям в рублях."""
    total = 0
    for lever_id, val in values.items():
        if LEVER_OWNERS.get(lever_id) != role_id:
            continue
        delta_m = lever_effects_for_value(lever_id, val).get(role_id, 0)
        if delta_m < 0:
            total += (-delta_m) * MILLION
    return total


def lever_effect_summary(lever_id: str) -> str:
    """Короткое человекочитаемое описание денежного эффекта рычага для подсказок."""
    effects_text = {
        "water_supply": "при включении: Администрация −50 млн руб.",
        "tariffs_freeze": "при включении: Администрация −40 млн руб.",
        "open_sensors": "при включении: Эко-НКО −30 млн руб.",
        "tax_relief": "при включении: Регион −40 млн руб., Промкомплекс +80 млн руб.",
        "plant_mode": "при 70%: Промкомплекс −60 млн руб.",
        "timeline": "24 мес.: Промкомплекс −50 млн руб.; 36 мес.: 0; 48 мес.: +40 млн руб.",
    }
    return effects_text.get(lever_id, "")
