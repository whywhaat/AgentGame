"""Проверка прав участников и атомарная подготовка хода.

prepare_player_turn возвращает новое состояние и действие, не изменяя входное.
"""

import copy
import math

from economy import role_budget_breakdown

from .schemas import PlayerTurn


def is_owner(owner: str, speaker: str) -> bool:
    if not owner or not speaker:
        return False
    o = owner.lower().strip()
    s = speaker.lower().strip()
    if o in s or s in o:
        return True
    role_groups = [
        {"администр", "мэр", "мэрия", "город"},
        {"пром", "холдинг", "завод", "комбинат", "предприяти"},
        {"регион", "област", "губернатор", "правительств"},
        {"жител", "горожан", "активист", "населени"},
        {"эко", "нко", "эколог"},
    ]
    for group in role_groups:
        o_match = any(w in o for w in group)
        s_match = any(w in s for w in group)
        if o_match and s_match:
            return True
    return False


def contribution_limit(player: dict) -> float | None:
    cap = player.get("contribution_cap")
    if cap is None:
        return None
    base = float(player.get("max_budget", 0.0))
    effective = player.get("effective_budget")
    if effective is None:
        effective = max(0.0, base - float(player.get("spent_on_levers", 0.0)))
    external_bonus = max(0.0, float(player.get("external_bonus", 0.0)))
    effective_cap = effective if cap >= base - 1e-6 else cap + external_bonus
    return max(0.0, min(effective_cap, effective))


def sync_player_budgets(
    state: dict,
    total_cost: float,
    *,
    speaker: str | None = None,
    old_breakdowns: dict[str, dict] | None = None,
) -> list[dict]:
    """Пересчитывает динамические бюджеты всех игроков от state['levers'] и откатывает превышения у других ролей."""
    id_by_name = {name: role_id for role_id, name in state.get("player_ids", {}).items()}
    levers = state.get("levers", {})
    lever_overrides = state.get("lever_effect_overrides")
    adjustments: list[dict] = []

    for name, p_state in state.get("players", {}).items():
        role_id = id_by_name.get(name, name)
        base_budget = float(p_state.get("max_budget") or 0.0)
        bd = role_budget_breakdown(role_id, base_budget, levers, lever_overrides=lever_overrides)
        if old_breakdowns and name in old_breakdowns:
            old_delta = float(old_breakdowns[name]["delta"])
            if bd["raw_effective"] < -1e-6 and bd["delta"] < old_delta - 1e-6:
                if speaker is not None and name != speaker:
                    raise ValueError(f"У стороны {name} недостаточно бюджета для выбранного условия")
                raise ValueError(f"Недостаточно бюджета {name} для выбранного условия")

        p_state["spent_on_levers"] = bd["spent_on_levers"]
        p_state["budget_delta"] = bd["delta"]
        p_state["external_bonus"] = bd["external_bonus"]
        p_state["effective_budget"] = bd["effective_budget"]
        p_state["budget_modifiers"] = bd["modifiers"]

        if speaker is not None and name != speaker and p_state.get("contribution") is not None:
            limit = contribution_limit(p_state)
            ceiling = bd["effective_budget"] if limit is None else limit
            old_contrib = float(p_state["contribution"])
            if old_contrib > ceiling + 1e-6:
                new_contrib = float(ceiling)
                p_state["contribution"] = new_contrib
                p_state["share"] = round(new_contrib / total_cost * 100, 2) if total_cost else 0.0
                adjustments.append(
                    {
                        "kind": "PLEDGE_ADJUSTED",
                        "player": name,
                        "old_contribution": old_contrib,
                        "new_contribution": new_contrib,
                        "share": p_state["share"],
                    }
                )
    return adjustments


def questionnaire_game(state: dict) -> bool:
    return any("contribution_cap" in player for player in state["players"].values())


def project_funding(state: dict, cost: float) -> tuple[float, float]:
    pledges = [player["contribution"] or 0.0 for player in state["players"].values()]
    if questionnaire_game(state):
        collected = sum(round(amount * 100) for amount in pledges)
        deficit = max(0, round(cost * 100) - collected)
        return collected / 100, deficit / 100
    collected = sum(pledges)
    return collected, max(0.0, cost - collected)


def prepare_player_turn(answer: PlayerTurn, speaker: str, state: dict,
                         levers_config: list[dict], total_cost: float,
                         voting: bool = False) -> tuple[dict, dict]:
    """Проверяет ход на копии. Исходное состояние не меняется даже при ошибке."""
    names_by_id = state["player_ids"]
    if speaker not in names_by_id.values():
        raise ValueError("Неизвестный игрок")
    if answer.addressed_to is not None and answer.addressed_to not in names_by_id:
        raise ValueError("addressed_to должен содержать известный player_id")
    target = names_by_id.get(answer.addressed_to)
    if voting:
        if answer.vote is None:
            raise ValueError("На голосовании требуется for, against или abstain")
        if (answer.own_contribution_millions is not None or answer.own_levers
                or answer.demands or answer.responses or answer.withdrawn_demands
                or answer.addressed_to is not None):
            raise ValueError("На голосовании разрешены только speech и vote")
        return copy.deepcopy(state), {
            "type": "VOTE", "vote": {"for": "ЗА", "against": "ПРОТИВ",
                                      "abstain": "ВОЗДЕРЖАЛСЯ"}[answer.vote],
            "comment": answer.speech, "message": answer.speech, "status": "ok",
        }
    if answer.vote is not None:
        raise ValueError("Вне голосования vote должен быть null")

    candidate = copy.deepcopy(state)
    applied = []
    conditions = {lev["id"]: lev for lev in levers_config}
    id_by_name = {name: role_id for role_id, name in candidate.get("player_ids", {}).items()}
    lever_overrides = candidate.get("lever_effect_overrides")
    old_breakdowns = {
        name: role_budget_breakdown(
            id_by_name.get(name, name),
            float(p_state.get("max_budget") or 0.0),
            candidate.get("levers", {}),
            lever_overrides=lever_overrides,
        )
        for name, p_state in candidate.get("players", {}).items()
    }

    def money(value, target_player):
        rubles = value * 1_000_000.0
        if not math.isfinite(rubles) or rubles < 0:
            raise ValueError("Некорректная сумма взноса")
        p_state = candidate["players"][target_player]
        budget = p_state.get("effective_budget")
        if budget is None:
            budget = p_state.get("max_budget")
        if target_player == speaker:
            limit = contribution_limit(p_state)
            ceiling = float(budget) if limit is None else (
                limit if budget is None else min(float(budget), limit)
            )
            if ceiling is not None and rubles > ceiling + 1e-6:
                raise ValueError(f"Взнос {target_player} превышает допустимый потолок {ceiling / 1_000_000:g} млн ₽.")
        elif budget is not None and rubles > float(budget) + 1e-6:
            raise ValueError(
                f"Требуемый взнос {target_player} превышает доступный бюджет {float(budget) / 1_000_000:g} млн ₽."
            )
        return rubles

    def condition_value(lever_id, value, owner):
        lev = conditions.get(lever_id)
        if lev is None:
            raise ValueError(f"Неизвестное условие {lever_id}")
        if not is_owner(lev["owner"], owner):
            raise ValueError(f"Условие {lever_id} не принадлежит {owner}")
        expected = {"bool": bool, "int": int, "str": str}.get(lev["type"])
        if expected is None or type(value) is not expected:
            raise ValueError(f"Неверный тип значения условия {lever_id}")
        if "allowed" in lev and value not in lev["allowed"]:
            raise ValueError(f"Недопустимое значение условия {lever_id}")
        if expected is int and not lev.get("min_value", value) <= value <= lev.get("max_value", value):
            raise ValueError(f"Значение {lever_id} вне допустимого диапазона")
        return lev

    for lever_id, value in answer.own_levers.items():
        lev = condition_value(lever_id, value, speaker)
        candidate["levers"][lever_id] = value
        applied.append({"kind": "LEVER", "lever_id": lever_id,
                        "title": lev["title"], "value": value})

    adjustments = sync_player_budgets(
        candidate,
        total_cost,
        speaker=speaker,
        old_breakdowns=old_breakdowns,
    )
    applied.extend(adjustments)

    if answer.own_contribution_millions is not None:
        value = money(answer.own_contribution_millions, speaker)
        candidate["players"][speaker].update(
            contribution=value, share=round(value / total_cost * 100, 2) if total_cost else 0.0)
        applied.append({"kind": "PLEDGE", "player": speaker, "contribution": value,
                        "share": candidate["players"][speaker]["share"]})

    player = candidate["players"][speaker]
    limit = contribution_limit(player)
    if limit is not None and (player["contribution"] or 0) > limit + 1e-6:
        raise ValueError(f"Взнос {speaker} превышает допустимый потолок {limit / 1_000_000:g} млн ₽.")

    existing = {d["id"]: d for d in candidate["demands"]}
    response_ids = [r.demand_id for r in answer.responses]
    if len(response_ids) != len(set(response_ids)):
        raise ValueError("Нельзя дважды ответить на одно требование в одном ходе")
    if len(answer.withdrawn_demands) != len(set(answer.withdrawn_demands)):
        raise ValueError("Повторяющийся ID отзываемого требования")
    counters = {r.demand_id for r in answer.responses if r.decision == "counter"}
    counter_links = {d.counter_to for d in answer.demands if d.counter_to is not None}
    if counters != counter_links:
        raise ValueError("Каждый counter требует нового demands с соответствующим counter_to")

    for response in answer.responses:
        demand = existing.get(response.demand_id)
        if demand is None or demand.get("withdrawn"):
            raise ValueError(f"Требование {response.demand_id} не существует или отозвано")
        if demand["target"] != speaker:
            raise ValueError("Ответить на требование может только его адресат")
        if response.decision == "accept":
            if demand["demand_type"] == "pledge":
                if answer.own_contribution_millions is None or not math.isclose(
                        candidate["players"][speaker]["contribution"], demand["value"], abs_tol=1e-6):
                    raise ValueError("accept требует явно указать согласованный собственный взнос")
            elif (demand["lever_id"] not in answer.own_levers
                  or answer.own_levers[demand["lever_id"]] != demand["value"]):
                raise ValueError("accept требует явно указать согласованное собственное условие")
        demand["response"] = response.decision
        applied.append({"kind": "DEMAND_RESPONSE", "demand_id": response.demand_id,
                        "decision": response.decision})
    for demand_id in answer.withdrawn_demands:
        demand = existing.get(demand_id)
        if demand is None or demand["from"] != speaker or demand.get("withdrawn"):
            raise ValueError("Отозвать можно только существующее собственное требование")
        demand.update(withdrawn=True, status="withdrawn")
        applied.append({"kind": "DEMAND_WITHDRAWN", "demand_id": demand_id})

    prior_demands = list(candidate["demands"])
    for demand in answer.demands:
        if demand.target not in names_by_id:
            raise ValueError(f"Неизвестный player_id {demand.target}")
        recipient = names_by_id[demand.target]
        if recipient == speaker:
            raise ValueError("Нельзя адресовать требование самому себе")
        if demand.counter_to is not None and recipient != existing[demand.counter_to]["from"]:
            raise ValueError("Встречное предложение адресуется автору исходного требования")
        if demand.demand_type == "pledge":
            value = money(demand.value, recipient)
            title = "Взнос"
        else:
            lev = condition_value(demand.lever_id, demand.value, recipient)
            value, title = demand.value, lev["title"]
        for old in prior_demands:
            if (old.get("status") == "pending" and not old.get("withdrawn")
                    and old.get("from") == speaker and old.get("target") == recipient
                    and old.get("demand_type") == demand.demand_type
                    and old.get("lever_id") == demand.lever_id):
                old.update(withdrawn=True, status="withdrawn", superseded=True)
        # counter_to ссылается на проверенный выше ответ адресата.
        seq = candidate.get("next_demand_id", 1)
        demand_id = f"d{seq}"
        candidate["next_demand_id"] = seq + 1
        record = {"id": demand_id, "from": speaker, "target": recipient,
                  "target_id": demand.target, "demand_type": demand.demand_type,
                  "lever_id": demand.lever_id, "value": value, "text": demand.text,
                  "title": title, "counter_to": demand.counter_to, "status": "pending"}
        candidate["demands"].append(record)
        applied.append({"kind": "DEMAND", **copy.deepcopy(record)})

    # Статус согласования следует фактическим обязательствам, а не одной реплике.
    for demand in candidate["demands"]:
        if demand.get("withdrawn"):
            continue
        if demand["demand_type"] == "pledge":
            contribution = candidate["players"][demand["target"]]["contribution"]
            met = contribution is not None and contribution >= demand["value"]
        else:
            actual = candidate["levers"][demand["lever_id"]]
            met = actual <= demand["value"] if type(actual) is int else actual == demand["value"]
        demand["status"] = "agreed" if met else "pending"
    return candidate, {"type": "ACTION", "message": answer.speech,
                       "target": target, "applied": applied, "status": "ok"}

