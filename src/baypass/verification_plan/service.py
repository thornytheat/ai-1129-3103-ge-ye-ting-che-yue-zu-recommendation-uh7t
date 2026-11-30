from collections import OrderedDict

from ..access_recall.matching import signal
from ..access_recall.service import retrieve
from ..garage_calendar.service import reconcile_snapshots
from ..overnight_access.rules import screen
from .contracts import PlanCandidate, SelectionStep, VerificationOutcome, VerificationPlan, VerificationRegistry
from .policy import rank_next

POLICIES = ('adaptive', 'naive')
DEFAULT_QUOTA = 8
MIN_QUOTA = 1
MAX_QUOTA = 30


def validate_quota(quota):
    if type(quota) is not int or not MIN_QUOTA <= quota <= MAX_QUOTA:
        raise ValueError(f'核验名额应为 {MIN_QUOTA} 至 {MAX_QUOTA} 的整数')
    return quota


def verify_offer(offer, request, stamp):
    """对单个车库执行通行与报价硬约束核验，双合格才放行。"""
    facts = offer.business_row()
    # 与召回阶段同源的业务信号，保证核验口径一致
    _, context = signal(facts, request.commute_window, [facts])
    reasons = tuple(screen(facts, request.commute_window, context))
    return VerificationOutcome(key=offer.key, stamp=stamp, allowed=not reasons,
                               reasons=reasons, evidence=context)


def run_plan(request, view, quota=DEFAULT_QUOTA, policy='adaptive', registry=None):
    """在固定台账快照上按名额顺序核验，过程随拒因自适应。

    - 落选同样消耗一个名额；名额、已用、剩余在回执中守恒。
    - 只有通行与报价都合格的车库进入 admitted。
    - registry 中跨 stamp 的缓存直接报错，杜绝两版依据混用。
    """
    validate_quota(quota)
    if policy not in POLICIES:
        raise ValueError(f'未知核验策略，可选 {POLICIES}')
    stamp = view.stamp
    if registry is not None:
        registry.require_version(stamp)

    recall = retrieve(request, view)
    offers = OrderedDict((row.key, row) for row in view.rows)
    pending = [PlanCandidate(key=hit.key, relevance=hit.relevance, evidence=hit.evidence,
                             group=offers[hit.key].group, facts=offers[hit.key].business_row())
               for hit in recall.results]   # 召回相关性顺序作为起步顺序
    observed = []
    steps = []
    admitted = []
    stop_reason = '名额用尽'

    while pending and len(steps) < quota and len(admitted) < request.top_k:
        candidate, adjustment, priority, triggers = rank_next(pending, observed,
                                                               request.commute_window, policy)
        pending.remove(candidate)
        offer = offers[candidate.key]

        cached = registry.get(candidate.key, stamp) if registry is not None else None
        outcome = cached if cached is not None else verify_offer(offer, request, stamp)
        if registry is not None and cached is None:
            registry.put(outcome)

        steps.append(SelectionStep(order=len(steps) + 1, key=candidate.key,
                                   base_relevance=candidate.relevance, adjustment=adjustment,
                                   priority=priority, active_penalties=triggers, outcome=outcome))
        observed.append({'key': candidate.key, 'group': offer.group,
                         'reasons': outcome.reasons, 'facts': offer.business_row()})
        if outcome.allowed:
            admitted.append(candidate.key)

    if not pending:
        stop_reason = '召回候选已核完'
    elif len(admitted) >= request.top_k:
        stop_reason = '入选数已达查询截位'
    elif len(steps) >= quota:
        stop_reason = '名额用尽'

    return VerificationPlan(snapshot_stamp=stamp, policy=policy, quota=quota,
                            need=request.top_k, steps=tuple(steps),
                            admitted=tuple(admitted), stop_reason=stop_reason)


def plan_receipt(plan):
    return plan.as_receipt()


class PlanSession:
    """跨请求复用核验结果的会话；台账换版时按差异失效并拒绝混用。

    上游台账更新后，受影响标识的核验结论失效。重算出单前先调用 rebase，
    同版仅丢弃受影响项，跨版整体清空；若未 rebase 就拿旧缓存跑新快照，
    run_plan 会经 registry 抛出 SnapshotMismatch。
    """

    def __init__(self, view):
        self.view = view
        self.registry = VerificationRegistry(stamp=view.stamp)

    def rebase(self, new_view):
        diff = reconcile_snapshots(self.view, new_view)
        affected = set(diff['added']) | set(diff['removed']) | set(diff['updated'])
        self.registry.rebase(new_view.stamp, affected_keys=affected)
        self.view = new_view
        return {'stamp': new_view.stamp, 'invalidated': sorted(affected),
                'retained': sorted(set(self.registry.outcomes))}

    def run(self, request, quota=DEFAULT_QUOTA, policy='adaptive'):
        return run_plan(request, self.view, quota=quota, policy=policy, registry=self.registry)
