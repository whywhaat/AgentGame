"""City N questionnaires and the strategies derived from their answers."""

import json
from pathlib import Path

from consequences_model.catalog import TIMELINE_MONTHS
from economy import (
    MILLION,
    effective_budget_millions,
    lever_cost_millions,
    project_cost_millions,
    role_budget_millions,
)
from negotiation_game.schemas import CUSTOM_INSTRUCTION_HEADING

from .scenario import ROLES


def _format_millions(value: int) -> str:
    return f"{value:,}".replace(",", " ")


QUESTIONNAIRES = json.loads(Path(__file__).with_name("questionnaires.json").read_text(encoding="utf-8"))
MAX_CUSTOM_INSTRUCTIONS = 6000
PROJECT_COST_M = project_cost_millions()
WATER_COST_M = lever_cost_millions("water_supply")
TARIFFS_COST_M = lever_cost_millions("tariffs_freeze")
SENSORS_COST_M = lever_cost_millions("open_sensors")

ROLE_DESCRIPTIONS = {
    "city_administration": (
        "Вы — глава администрации моногорода N (Мэр). Городские очистные сооружения изношены на 70%. "
        f"Доступный резерв городского бюджета — {_format_millions(role_budget_millions('city_administration'))} млн ₽. "
        f"Общая смета проекта реконструкции — {_format_millions(PROJECT_COST_M)} млн ₽."
    ),
    "industrial_holding": (
        "Вы — генеральный директор градообразующего холдинга «Промкомплекс» "
        "(3 000 рабочих мест, ключевой налогоплательщик и источник тепла для города). "
        f"Ваш резервный бюджет на преодоление кризиса — {_format_millions(role_budget_millions('industrial_holding'))} млн ₽. "
        f"Общая смета реконструкции — {_format_millions(PROJECT_COST_M)} млн ₽."
    ),
    "regional_government": (
        "Вы — вице-губернатор области, председатель согласительной комиссии. "
        f"Резерв регионального бюджета на софинансирование — {_format_millions(role_budget_millions('regional_government'))} млн ₽. "
        f"Общая смета реконструкции — {_format_millions(PROJECT_COST_M)} млн ₽."
    ),
    "city_residents": (
        "Вы — председатель инициативного комитета жителей города N, пострадавших от загрязнения "
        "водопроводной воды. Финансового бюджета у жителей нет "
        f"({_format_millions(role_budget_millions('city_residents'))} млн ₽). "
        "Ваш рычаг влияния — общественный резонанс, протестная активность или согласие на мораторий."
    ),
    "environmental_ngo": (
        "Вы — руководитель независимой экологической организации «Чистая река». "
        f"У организации есть целевой экологический грант {_format_millions(role_budget_millions('environmental_ngo'))} млн ₽. "
        "Вы обладаете данными независимых замеров и отвечаете за экологический контроль."
    ),
}
FINANCIAL_FIELDS = {"start_money", "comfort_money", "max_money"}
CONTRIBUTION_REQUIREMENTS = {
    "holding_demand": ("industrial_holding", "холдинга"),
    "region_demand": ("regional_government", "области"),
    "holding_min": ("industrial_holding", "холдинга"),
}
STANDARD_TIMELINE = 36
EXTENDED_TIMELINE_CONDITIONS = {
    "city_residents": "свыше 36 месяцев допустимо только при подвозе питьевой воды",
    "environmental_ngo": "свыше 36 месяцев допустимо только при работе завода на 70% мощности",
}

for role in ROLES:
    role_id = role["player_id"]
    budget = role["budget_millions"]
    questionnaire = QUESTIONNAIRES[role_id]
    defaults = questionnaire["defaults"]

    for field in questionnaire["fields"]:
        field_id = field["id"]
        if field_id in FINANCIAL_FIELDS:
            field["number_range"] = {"minimum": 0, "maximum": budget, "unit": "млн ₽"}
            if field_id == "comfort_money":
                field["label"] = (
                    field["label"]
                    .replace("1 000 млн ₽", f"{_format_millions(PROJECT_COST_M)} млн ₽")
                    .replace("430 млн ₽", f"{_format_millions(budget)} млн ₽")
                )
            elif field_id == "max_money" and role_id == "industrial_holding":
                field["label"] = field["label"].replace("650 млн ₽", f"{_format_millions(budget)} млн ₽")
        elif field_id == "water_supply" and role_id == "city_administration":
            no_tariffs_cap = effective_budget_millions(role_id, budget, {"water_supply": True, "tariffs_freeze": False})
            with_tariffs_cap = effective_budget_millions(role_id, budget, {"water_supply": True, "tariffs_freeze": True})
            field["options"][0]["label"] = (
                f"Обязательно включить в протокол (стоит {WATER_COST_M} млн ₽ из бюджета города; "
                f"останется до {with_tariffs_cap} млн ₽ при заморозке тарифов или до {no_tariffs_cap} млн ₽ без неё)"
            )
            field["options"][1]["label"] = (
                f"Не включать в протокол (сохранить эти {WATER_COST_M} млн ₽ в бюджете города)"
            )
        elif field_id == "tariffs_freeze" and role_id == "city_administration":
            field["options"][0]["label"] = (
                f"Заморозить тарифы (стоит {TARIFFS_COST_M} млн ₽ субсидии из бюджета города; защита жителей от роста платежей)"
            )
            field["options"][1]["label"] = (
                f"Не замораживать тарифы (сэкономить {TARIFFS_COST_M} млн ₽ в бюджете города, допустив рост тарифов)"
            )
        elif field_id == "timeline":
            minimum, maximum = TIMELINE_MONTHS
            field["number_range"] = {"minimum": minimum, "maximum": maximum, "unit": "мес."}
            if role_id in EXTENDED_TIMELINE_CONDITIONS:
                field["hint"] = EXTENDED_TIMELINE_CONDITIONS[role_id].capitalize() + "."

    if "max_money" in defaults:
        if role_id == "city_administration":
            max_allowed = effective_budget_millions(
                role_id,
                budget,
                {
                    "water_supply": bool(defaults.get("water_supply")),
                    "tariffs_freeze": bool(defaults.get("tariffs_freeze")),
                },
            )
        else:
            max_allowed = budget
        defaults["max_money"] = min(defaults["max_money"], max_allowed)
        if "comfort_money" in defaults:
            defaults["comfort_money"] = min(defaults["comfort_money"], defaults["max_money"])
        if "start_money" in defaults:
            start_cap = effective_budget_millions(
                role_id,
                budget,
                {
                    key: defaults[key]
                    for key in ("plant_mode", "timeline", "water_supply", "tariffs_freeze", "open_sensors")
                    if key in defaults
                },
            )
            defaults["start_money"] = min(defaults["start_money"], defaults["max_money"], start_cap)

VOTING_STRATEGY = (
    "[4. ТАКТИКА, АРГУМЕНТЫ И ФИНАЛЬНОЕ ГОЛОСОВАНИЕ]\n"
    "1. Настаивайте на соблюдении ваших требований из блока [3]. "
    "Меняйте только собственные обязательства. Адресуйте требования к чужим условиям их владельцам.\n"
    f"2. Протокол принимается большинством голосов (не менее 3 из 5), даже если смета {_format_millions(PROJECT_COST_M)} млн ₽ покрыта не полностью "
    "(умеренный дефицит влияет на сроки, но принятие компромисса лучше полного срыва проекта). "
    "Если ваши ключевые красные линии соблюдены, оцените итоговый баланс и поддержите соглашение (vote: \"for\") "
    "либо воздержитесь (vote: \"abstain\"), даже если второстепенные пожелания выполнены не полностью.\n"
    '3. Если ваши обязательные красные линии нарушены — голосуйте ПРОТИВ (vote: "against").'
)


def questionnaire_answers(submitted: dict) -> tuple[dict, list]:
    answers = {}
    errors = []

    def reject(path, message):
        errors.append({"path": ["answers", *path], "message": message})

    for role_id in sorted(submitted.keys() - QUESTIONNAIRES.keys()):
        reject([role_id], "Неизвестная роль.")
    for role_id, questionnaire in QUESTIONNAIRES.items():
        if role_id not in submitted:
            reject([role_id], "Заполните анкету этой роли.")
            continue
        values = submitted[role_id]
        fields = {field["id"]: field for field in questionnaire["fields"]}
        for field_id in sorted(values.keys() - fields.keys()):
            reject([role_id, field_id], "Неизвестный вопрос.")
        normalized = {}
        for field_id, field in fields.items():
            value = values.get(field_id, "")
            if field["required"]:
                if bounds := field.get("number_range"):
                    low, high = bounds["minimum"], bounds["maximum"]
                    if type(value) is not int or not low <= value <= high:
                        reject([role_id, field_id], f"Введите целое число от {low} до {high} {bounds['unit']}.")
                        continue
                elif not any(type(value) is type(option["value"]) and value == option["value"]
                             for option in field["options"]):
                    reject([role_id, field_id], "Выберите один из предложенных вариантов.")
                    continue
            elif not isinstance(value, str) or len(value.strip()) > MAX_CUSTOM_INSTRUCTIONS:
                reject([role_id, field_id], f"Введите текст длиной до {MAX_CUSTOM_INSTRUCTIONS} символов.")
                continue
            normalized[field_id] = value.strip() if field_id == "custom_instructions" else value

        if "max_money" in normalized:
            cap = normalized["max_money"]
            role_budget = role_budget_millions(role_id)
            if cap < normalized.get("comfort_money", 0):
                reject([role_id, "max_money"], "Потолок взноса должен быть не ниже комфортного взноса.")
            if normalized.get("start_money", 0) > cap:
                reject([role_id, "start_money"], "Стартовый взнос не может превышать потолок.")
            if role_id == "city_administration":
                admin_limit = effective_budget_millions(
                    role_id,
                    role_budget,
                    {
                        "water_supply": bool(normalized.get("water_supply")),
                        "tariffs_freeze": bool(normalized.get("tariffs_freeze")),
                    },
                )
                if cap > admin_limit:
                    reject(
                        [role_id, "max_money"],
                        f"С учётом выбранных условий (подвоз воды / заморозка тарифов) допустимый взнос города — до {admin_limit} млн ₽.",
                    )
            if "start_money" in normalized:
                start_levers = {
                    key: normalized[key]
                    for key in ("plant_mode", "timeline", "water_supply", "tariffs_freeze", "open_sensors")
                    if key in normalized
                }
                start_limit = effective_budget_millions(role_id, role_budget, start_levers)
                if normalized["start_money"] > start_limit:
                    reject(
                        [role_id, "start_money"],
                        f"С учётом выбранных стартовых условий доступный стартовый взнос — до {start_limit} млн ₽.",
                    )
        answers[role_id] = normalized
    return answers, errors


def vote_objections(role_id: str, answers: dict, state: dict) -> list[str]:
    """Проверяет формализуемые красные линии анкеты по зафиксированным условиям."""
    levers = state["levers"]
    timeline = levers["timeline"]
    objections = []
    required = {
        "city_administration": {"water_supply": "подвоз питьевой воды"},
        "industrial_holding": {"protest_moratorium": "мораторий на протесты и иски"},
        "city_residents": {
            "tariffs_freeze": "заморозка тарифов",
            "water_supply": "подвоз питьевой воды",
            "open_sensors": "открытые данные датчиков",
        },
        "environmental_ngo": {"open_sensors": "открытые данные датчиков"},
    }
    for key, name in required.get(role_id, {}).items():
        if answers[key] and not levers[key]:
            objections.append(f"отсутствует обязательное условие «{name}»")
    total_cost = float(state.get("total_cost") or PROJECT_COST_M * MILLION)
    total_pledged = sum((row.get("contribution") or 0) for row in state.get("players", {}).values())
    budget_closed = total_pledged >= total_cost
    for key, (target_id, target_name) in CONTRIBUTION_REQUIREMENTS.items():
        if key in answers and not budget_closed:
            # Значения проверены по анкете. Для диапазона берём явную нижнюю границу.
            minimum = int(answers[key].split()[2].split("–")[0])
            pledge = state["players"][state["player_ids"][target_id]]["contribution"] or 0
            # Принудительное вето срабатывает при существенном недоборе; рабочее отклонение 10-20 млн остаётся на усмотрение модели.
            if pledge < minimum * MILLION and (
                total_pledged < 0.80 * total_cost or pledge < max(0, minimum - 50) * MILLION
            ):
                objections.append(f"взнос {target_name} существенно ниже {minimum} млн ₽")
    if role_id in {"regional_government", "city_residents", "environmental_ngo"} and timeline > answers["timeline"]:
        objections.append(f"срок реконструкции превышает {answers['timeline']} мес.")
    if role_id == "industrial_holding":
        if answers["plant_mode"] == "100%" and levers["plant_mode"] != "100%":
            objections.append("снижена мощность предприятия")
        if answers["guilt"] == "shared" and levers["guilt"] == "holding":
            objections.append("вся ответственность возложена на холдинг")
        pledge = state["players"][state["player_ids"][role_id]]["contribution"] or 0
        if answers["tax_relief"] and pledge > answers["comfort_money"] * MILLION and not levers["tax_relief"]:
            objections.append("для взноса выше комфортного уровня нужны налоговые льготы")
    if role_id == "regional_government" and not answers["tax_relief"] and levers["tax_relief"]:
        objections.append("включены налоговые льготы")
    if role_id == "city_residents":
        if not answers["protest_moratorium"] and levers["protest_moratorium"]:
            objections.append("включён мораторий на протесты и иски")
        if not levers["water_supply"] and not answers["water_supply"]:
            if not levers["tariffs_freeze"]:
                objections.append("тарифы могут вырасти без гарантии питьевой воды")
            elif timeline > STANDARD_TIMELINE:
                objections.append("при сроке свыше 36 мес. нужен подвоз питьевой воды")
    if role_id == "environmental_ngo" and levers["plant_mode"] != "70%":
        if answers["plant_mode"] == "70%" or timeline > STANDARD_TIMELINE:
            objections.append("мощность предприятия не ограничена 70%")
        elif not levers["open_sensors"] and not answers["open_sensors"]:
            objections.append("при полной мощности нужны открытые данные датчиков")
    return objections


def build_strategy(role_id: str, answers: dict, own_conditions: list[dict], budget: int) -> str:
    condition_titles = [condition["title"] for condition in own_conditions]
    owned = {condition["id"] for condition in own_conditions}
    funding = []
    if "max_money" in answers:
        def amount(value):
            percent = f" ({round(value / PROJECT_COST_M * 100)}% сметы)" if role_id != "regional_government" else ""
            return f"{value} млн ₽{percent}"

        funding.append(f"- Стартовый бюджет роли: {budget} млн ₽.")
        if role_id == "city_administration":
            start_effective = effective_budget_millions(
                role_id,
                budget,
                {
                    "water_supply": bool(answers["water_supply"]),
                    "tariffs_freeze": bool(answers["tariffs_freeze"]),
                },
            )
            cap = min(answers["max_money"], start_effective)
            if answers["water_supply"]:
                funding.append(f"- Из бюджета города {WATER_COST_M} млн ₽ зарезервировано на подвоз питьевой воды (water_supply).")
            if answers["tariffs_freeze"]:
                funding.append(f"- Из бюджета города {TARIFFS_COST_M} млн ₽ зарезервировано на заморозку тарифов ЖКХ (tariffs_freeze).")
        else:
            cap = answers["max_money"]
        if role_id == "industrial_holding":
            funding.append(
                "- Влияние условий на ваш бюджет: снижение мощности до 70% стоит −60 млн ₽; "
                "ускорение до 24 мес. стоит −50 млн ₽ (48 мес. даёт +40 млн ₽); "
                "переход на технологию НДТ (technology = ndt) стоит −60 млн ₽; "
                "общественный экоконтроль (public_oversight = true) стоит −20 млн ₽; "
                "план снижения выбросов (pdk_plan = true) стоит −30 млн ₽; "
                "налоговые льготы от региона (tax_relief = true) увеличат ваш доступный бюджет на +80 млн ₽."
            )
        elif role_id == "regional_government":
            funding.append(
                "- Влияние условий на бюджеты: предоставление налоговых льгот (tax_relief = true) снизит бюджет области на −40 млн ₽, "
                "но увеличит доступный бюджет холдинга на +80 млн ₽; "
                "план поэтапного снижения выбросов (pdk_plan = true) стоит Региону −10 млн ₽ (и Холдингу −30 млн ₽)."
            )
        elif role_id == "city_administration":
            funding.append(
                "- Дополнительный инструмент города (public_oversight): включение общественного экоконтроля "
                "(приёмка ОВОС) бесплатно для города и требует −20 млн ₽ от Промкомплекса."
            )
        if "start_money" in answers:
            funding.append(f"- Стартовое предложение взноса (Раунд 1): {amount(answers['start_money'])}.")
        comfort = answers["comfort_money"]
        funding.extend((
            f"- Комфортный целевой взнос: {amount(comfort)}.",
            f"- ЖЕСТКИЙ ПОТОЛОК собственного взноса: не более {amount(cap)} (при получении внешних льгот может вырасти за счёт них).",
        ))
    elif role_id == "environmental_ngo":
        budget_ngo = role_budget_millions(role_id)
        remaining = effective_budget_millions(role_id, budget_ngo, {"open_sensors": bool(answers.get("open_sensors"))})
        funding.append(f"- Целевой грант Эко-НКО: {budget_ngo} млн ₽.")
        if answers.get("open_sensors"):
            funding.append(f"- На установку открытых датчиков (open_sensors = true) резервируется {SENSORS_COST_M} млн ₽.")
        funding.append(f"- Доступный остаток гранта для возможного софинансирования сметы: до {remaining} млн ₽.")
        funding.append(
            "- Дополнительный инструмент НКО (pdk_plan): план поэтапного снижения выбросов ПДК (контрольные точки 6 и 12 мес.) "
            "бесплатен для гранта НКО и требует −30 млн ₽ от Промкомплекса и −10 млн ₽ от Региона."
        )
    else:
        funding.append("- Финансовый взнос в смету: 0 млн ₽.")

    positions = []
    for field in QUESTIONNAIRES[role_id]["fields"]:
        key = field["id"]
        if key in FINANCIAL_FIELDS or not field["options"]:
            continue
        value = answers[key]
        if bounds := field.get("number_range"):
            choice = next((option["label"] for option in field["options"] if option["value"] == value),
                          f"{value} {bounds['unit']}")
        else:
            choice = next(option["label"] for option in field["options"] if option["value"] == value)
        if key == "timeline" and role_id in EXTENDED_TIMELINE_CONDITIONS and STANDARD_TIMELINE < value < TIMELINE_MONTHS[1]:
            choice += f" ({EXTENDED_TIMELINE_CONDITIONS[role_id]})"
        if key == "tax_relief" and role_id == "industrial_holding" and value:
            choice = f"льготы обязательны при взносе выше {answers['comfort_money']} млн ₽ (комфортный уровень)"
        if key in owned:
            stance = "ваше условие протокола"
        elif key in CONTRIBUTION_REQUIREMENTS:
            stance = "денежное требование к другой стороне"
            choice = value
        else:
            stance = "позиция по условию другой стороны"
        positions.append(f"- {field['label']} ({stance}) — {choice}.")

    strategy = "\n".join((
        "[1. РОЛЬ И ИСХОДНЫЕ ДАННЫЕ]",
        ROLE_DESCRIPTIONS[role_id],
        f"Условия протокола под вашим прямым управлением: {', '.join(condition_titles)}.",
        "",
        "[2. ФИНАНСОВЫЕ РАМКИ]",
        *funding,
        "",
        "[3. ПОЗИЦИЯ ПО УСЛОВИЯМ ПРОТОКОЛА И ТРЕБОВАНИЯ]",
        *positions,
        "",
        VOTING_STRATEGY,
    ))
    if answers["custom_instructions"]:
        strategy += CUSTOM_INSTRUCTION_HEADING + answers["custom_instructions"]
    return strategy
