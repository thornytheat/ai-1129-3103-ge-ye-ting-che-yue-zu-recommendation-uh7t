"""自适应核验策略：根据已核出的拒因决定下一家查谁。

召回最靠前的车库可能同属一个运营组、在同一批封场名单里一起关闭，因此
出现“指定日期封场”后，对同组且同样覆盖该日期的候选施加强降权；其余拒因
（限高、报价、片区、时段）则按候选自身的可观测先验做相似性降权。未观察到
拒因前不预先分散，严格按召回相关性顺序起步。
"""
from math import isfinite

# 拒因 -> 调整权重（乘性，越低越靠后）
PENALTY_RULES = {
    '指定日期封场': 0.25,
    '入口限高': 0.35,
    '全月价格超预算': 0.45,
    '片区不符': 0.40,
    '入离场时段不全': 0.50,
    '使用星期无法识别': 0.50,
}
FLOOR = 0.05
BUDGET_CENTS_NOTE = 'monthly_cents'


def _closure_overlap(candidate_facts, blocked_days):
    return sorted(blocked_days & set(candidate_facts.get('closures', ())))


def penalties_for(candidate, observed, request):
    """根据已核拒因集合，计算对单个候选的降权链。

    observed 为已完成核验的结果列表，每项含 group/reasons/facts。同一类拒因
    只施加一次，避免重复惩罚把系数压到零。
    """
    facts = candidate.business_row()
    triggers = []
    factor = 1.0
    seen_reasons = set()
    blocked_groups = {}   # group -> set(days)
    for event in observed:
        if '指定日期封场' in event['reasons']:
            blocked_groups.setdefault(event['group'], set()).update(event['facts'].get('closures', ()))

    for event in observed:
        for reason in event['reasons']:
            if reason in seen_reasons or reason not in PENALTY_RULES:
                continue
            weight = PENALTY_RULES[reason]
            trigger = None
            if reason == '指定日期封场':
                overlap = _closure_overlap(facts, blocked_groups.get(event['group'], set()))
                if candidate.group != event['group'] or not overlap:
                    continue
                trigger = {'reason': reason, 'same_group': event['group'], 'overlap_days': overlap}
            elif reason == '入口限高':
                if facts['clearance'] >= request['clearance']:
                    continue
                trigger = {'reason': reason, 'clearance_cm': facts['clearance'],
                           'required_cm': request['clearance']}
            elif reason == '全月价格超预算':
                monthly = candidate.evidence.get(BUDGET_CENTS_NOTE)
                if monthly is None or monthly <= 100 * request['budget']:
                    continue
                trigger = {'reason': reason, 'monthly_cents': monthly,
                           'budget_cents': 100 * request['budget']}
            elif reason == '片区不符':
                if facts['district'].casefold() == request['district'].casefold():
                    continue
                trigger = {'reason': reason, 'district': facts['district']}
            else:  # 时段类：同开闭场安排更可能复现拒因
                if (facts['open'], facts['close']) != (event['facts']['open'], event['facts']['close']):
                    continue
                trigger = {'reason': reason, 'open': facts['open'], 'close': facts['close']}
            seen_reasons.add(reason)
            factor *= weight
            triggers.append(trigger)
    return max(FLOOR, factor), tuple(triggers)


def rank_next(pool, observed, request, policy):
    """返回下一家应核验的候选及其调整依据。"""
    if policy == 'naive':
        chosen = pool[0]
        return chosen, 1.0, chosen.relevance, ()
    scored = []
    for candidate in pool:
        adjustment, triggers = penalties_for(candidate, observed, request)
        priority = candidate.relevance * adjustment
        if not isfinite(priority):
            raise ValueError('核验优先级非有限值')
        scored.append((priority, candidate.key, adjustment, triggers, candidate))
    # 优先级降序；同分时回到召回相关性，再同分时按标识，保证确定性
    scored.sort(key=lambda item: (-item[0], -item[4].relevance, item[1]))
    _, _, adjustment, triggers, candidate = scored[0]
    return candidate, adjustment, candidate.relevance * adjustment, triggers
