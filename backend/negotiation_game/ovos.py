"""Процедурная проверка ОВОС и качественный санитарный статус перед голосованием.

Не раскрывает точных цифр смертности и миграции: они рассчитываются только в финальном отчёте.
"""

from __future__ import annotations

from typing import Any

from .rules import project_funding

RISK_LABELS = {
    "low": "Низкий",
    "elevated": "Повышенный",
    "critical": "Критический",
}


def assess_procedural_ovos(state: dict[str, Any], total_cost: float) -> dict[str, Any]:
    """Проверяет процедурные критерии открытости ОВОС и качественный риск для здоровья."""
    levers = state.get("levers") or {}
    open_sensors = bool(levers.get("open_sensors"))
    public_oversight = bool(levers.get("public_oversight"))
    pdk_plan = bool(levers.get("pdk_plan"))
    technology = str(levers.get("technology") or "basic")
    water_supply = bool(levers.get("water_supply"))
    plant_mode = str(levers.get("plant_mode") or "100%")
    timeline = int(levers.get("timeline") or 36)

    collected, deficit = project_funding(state, total_cost)
    coverage = (collected / total_cost) if total_cost > 0 else 1.0

    criteria = [
        {
            "id": "open_sensors",
            "label": "Открытые эко-датчики 24/7",
            "passed": open_sensors,
            "detail": (
                "независимый онлайн-мониторинг включён"
                if open_sensors
                else "нет независимого онлайн-мониторинга (риск жалоб в Росприроднадзор)"
            ),
        },
        {
            "id": "public_oversight",
            "label": "Общественный экоконтроль (приёмка ОВОС)",
            "passed": public_oversight,
            "detail": (
                "НКО и жители участвуют в приёмке этапов и получают сырые замеры"
                if public_oversight
                else "нет допуска общества к приёмке работ и сырым протоколам"
            ),
        },
        {
            "id": "timeline_ok",
            "label": "Срок реконструкции ≤ 36 мес.",
            "passed": timeline <= 36,
            "detail": (
                f"зафиксирован срок {timeline} мес."
                if timeline <= 36
                else f"срок затянут до {timeline} мес. (повышенный риск претензий надзора)"
            ),
        },
        {
            "id": "pdk_plan",
            "label": "План поэтапного снижения выбросов (ПДК)",
            "passed": pdk_plan,
            "detail": (
                "зафиксированы контрольные точки на 6 и 12 мес."
                if pdk_plan
                else "промежуточные контрольные точки ПДК на период стройки не закреплены"
            ),
        },
        {
            "id": "technology_ndt",
            "label": "Технология очистки НДТ",
            "passed": technology == "ndt",
            "detail": (
                "выбраны наилучшие доступные технологии (НДТ)"
                if technology == "ndt"
                else "базовый ремонт (остаётся фоновый риск и вероятность повторной аварии)"
            ),
        },
    ]

    warnings: list[str] = []
    if not open_sensors and not public_oversight:
        warnings.append(
            "Критический риск оспаривания ОВОС: отсутствуют и открытые датчики 24/7, и общественный контроль приёмки "
            "(вероятны жалобы в Росприроднадзор и прокуратуру)."
        )
    else:
        if not open_sensors:
            warnings.append(
                "Нет открытых эко-датчиков 24/7: данные о сбросах непрозрачны для жителей и надзора."
            )
        if not public_oversight:
            warnings.append(
                "Не закреплён общественный экоконтроль (приёмка ОВОС): сохраняется риск судебного оспаривания заключения."
            )
    if timeline > 36:
        if timeline >= 48 and technology != "ndt":
            warnings.append(
                f"Срок реконструкции {timeline} мес. при базовом ремонте резко повышает риск оспаривания ОВОС и предписаний надзора."
            )
        else:
            warnings.append(
                f"Срок реконструкции {timeline} мес. превышает базовый ориентир 36 мес. — возможны предписания о затягивании мер."
            )
    if pdk_plan and (coverage < 0.90 or (plant_mode == "100%" and technology != "ndt")):
        warnings.append(
            "Риск срыва контрольных точек ПДК (6 и 12 мес.) из-за недофинансирования или работы на 100% мощности без НДТ."
        )
    if not water_supply:
        warnings.append(
            "Санитарный риск: не гарантирован подвоз чистой питьевой воды на период реконструкции."
        )
    elif technology != "ndt":
        warnings.append(
            "Технологический риск: базовый ремонт оставляет фоновое загрязнение после ввода очистных."
        )

    if (
        (not open_sensors and not public_oversight)
        or (not open_sensors and timeline > 36)
        or (timeline >= 48 and technology != "ndt")
    ):
        ovos_risk = "critical"
    elif open_sensors and public_oversight and timeline <= 36 and (pdk_plan or technology == "ndt"):
        ovos_risk = "low"
    else:
        ovos_risk = "elevated"

    if not water_supply or (timeline > 42 and plant_mode != "70%" and not pdk_plan):
        health_risk = "critical"
    elif water_supply and technology == "ndt" and timeline <= 36 and (plant_mode == "70%" or pdk_plan):
        health_risk = "low"
    else:
        health_risk = "elevated"

    return {
        "ovos_risk": ovos_risk,
        "ovos_risk_label": RISK_LABELS[ovos_risk],
        "health_risk": health_risk,
        "health_risk_label": RISK_LABELS[health_risk],
        "criteria": criteria,
        "warnings": warnings,
        "deficit_rub": deficit,
    }


def render_procedural_ovos(state: dict[str, Any], total_cost: float) -> str:
    """Форматирует компактную сводку процедурной проверки ОВОС для промпта перед голосованием."""
    status = assess_procedural_ovos(state, total_cost)
    lines = [
        "ПРОЦЕДУРНАЯ ПРОВЕРКА ОВОС И САНИТАРНЫЙ СТАТУС (без финальных расчётных цифр):",
        f"- Риск оспаривания ОВОС и надзорных претензий: {status['ovos_risk_label']}.",
        f"- Санитарный риск для здоровья жителей: {status['health_risk_label']}.",
    ]
    for item in status["criteria"]:
        mark = "OK" if item["passed"] else "РИСК"
        lines.append(f"  [{mark}] {item['label']}: {item['detail']}.")
    if status["warnings"]:
        lines.append("Замечания процедуры общественных обсуждений:")
        for warning in status["warnings"]:
            lines.append(f"- {warning}")
    return "\n".join(lines)
