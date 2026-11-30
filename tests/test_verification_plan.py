from copy import deepcopy

import pytest

from baypass.commute_profile.service import parse
from baypass.garage_calendar.service import snapshot, reconcile_snapshots
from baypass.settings import case_records, source_records
from baypass.verification_plan.contracts import (
    PlanCandidate, SnapshotMismatch, VerificationRegistry,
)
from baypass.verification_plan.policy import FLOOR, PENALTY_RULES, penalties_for, rank_next
from baypass.verification_plan.service import (
    DEFAULT_QUOTA, PlanSession, run_plan, validate_quota, verify_offer,
)

PUBLISHED = '2026-11-20T08:00:00+08:00'


def make_event(gid, group, *, closures=None, clearance=220, base=400, night_fee=2,
               district='北苑', open_=1140, close=480, meters=150, title=None):
    return {
        'id': gid, 'revision': 1, 'published_at': PUBLISHED,
        'effective_from': PUBLISHED, 'effective_to': None, 'status': 'live',
        'title': title or f'{gid} 北苑 月租 夜间 停车库',
        'index_text': '北苑 月租 夜间 停车', 'group': group,
        'facts': {'district': district, 'open': open_, 'close': close,
                  'closures': closures or [], 'clearance': clearance,
                  'base': base, 'night_fee': night_fee, 'meters': meters},
    }


@pytest.fixture
def correlated_ledger():
    # 三家同组库共享 Fri 封场；B 组库不封场且各项合格
    return [
        make_event('A1', '同组运营', closures=['Fri']),
        make_event('A2', '同组运营', closures=['Fri'], meters=160),
        make_event('A3', '同组运营', closures=['Fri'], meters=170),
        make_event('B1', '稳妥运营', meters=200),
    ]


REQUEST_PAYLOAD = {
    'text': '北苑 月租 夜间', 'as_of': '2026-11-29T11:00:00+08:00', 'top_k': 3,
    'criteria': {'district': '北苑', 'arrival': 1290, 'leave': 450,
                 'nights': ['Mon', 'Fri'], 'clearance': 185, 'budget': 900},
}


def plan_inputs(ledger, payload=None):
    request = parse(payload or REQUEST_PAYLOAD)
    view = snapshot(ledger, request.as_of)
    return request, view


def test_quota_is_hard_and_rejections_also_consume_slots(correlated_ledger):
    request, view = plan_inputs(correlated_ledger)
    plan = run_plan(request, view, quota=2, policy='naive')
    assert plan.used == 2
    assert plan.remaining == 0
    assert plan.quota == plan.used + plan.remaining
    # A1、A2 均因封场落选，落选同样占满两个名额
    assert [step.key for step in plan.steps] == ['A1', 'A2']
    assert all(not step.outcome.allowed for step in plan.steps)
    assert plan.admitted == ()
    assert plan.stop_reason == '名额用尽'


def test_only_access_and_price_qualified_garages_are_admitted():
    request = parse(case_records()[0]['request'])
    view = snapshot(source_records(), request.as_of)
    plan = run_plan(request, view, quota=len(view.rows))
    for step in plan.steps:
        assert step.outcome.allowed == (not step.outcome.reasons)
    assert set(plan.admitted) <= {step.key for step in plan.steps}
    # 与既有全量裁决口径一致：放行集合相同
    from baypass.overnight_access.service import assess
    from baypass.access_recall.service import retrieve
    eligibility = assess(request, view, retrieve(request, view))
    assert set(plan.admitted) == {d.key for d in eligibility.admitted}


def test_adaptive_policy_deprioritizes_group_closures(correlated_ledger):
    request, view = plan_inputs(correlated_ledger)
    naive = run_plan(request, view, quota=3, policy='naive')
    adaptive = run_plan(request, view, quota=3, policy='adaptive')
    # 起步顺序一致：没有拒因前不预先分散
    assert naive.steps[0].key == adaptive.steps[0].key == 'A1'
    # 朴素策略按召回顺序连吃三家同组封场库，三个名额全部落空
    assert [s.key for s in naive.steps] == ['A1', 'A2', 'A3']
    assert naive.admitted == ()
    # 自适应策略在 A1 封场后跳过同组同封场日的 A2/A3，把名额让给不封场的 B1
    second = adaptive.steps[1]
    assert second.key == 'B1'
    assert second.active_penalties == ()   # B1 不同组、不封场，不受罚
    # 被跳过的 A2 本应受到同组封场降权
    offers = {row.key: row for row in view.rows}
    a2 = PlanCandidate(key='A2', relevance=0.9, evidence={}, group='同组运营',
                       facts=offers['A2'].business_row())
    observed = [{'key': 'A1', 'group': '同组运营', 'reasons': ('指定日期封场',),
                 'facts': offers['A1'].business_row()}]
    factor, triggers = penalties_for(a2, observed, request.commute_window)
    assert factor == PENALTY_RULES['指定日期封场']
    assert triggers[0]['overlap_days'] == ['Fri']
    assert tuple(adaptive.admitted) == ('B1',)
    # 自适应用更少的核验次数拿到合格库
    assert len(adaptive.admitted) > len(naive.admitted)


def test_penalty_chain_is_explicit_and_deterministic(correlated_ledger):
    request, view = plan_inputs(correlated_ledger)
    offers = {row.key: row for row in view.rows}
    pool = [PlanCandidate(key=row.key, relevance=1.0 - i * 0.01, evidence={},
                          group=row.group, facts=row.business_row())
            for i, row in enumerate(view.rows)]
    observed = [{'key': 'A1', 'group': '同组运营',
                 'reasons': ('指定日期封场',), 'facts': offers['A1'].business_row()}]
    a2 = next(c for c in pool if c.key == 'A2')
    b1 = next(c for c in pool if c.key == 'B1')
    factor_a2, triggers_a2 = penalties_for(a2, observed, request.commute_window)
    factor_b1, triggers_b1 = penalties_for(b1, observed, request.commute_window)
    assert factor_a2 == PENALTY_RULES['指定日期封场']
    assert triggers_a2[0]['overlap_days'] == ['Fri']
    assert factor_b1 == 1.0 and triggers_b1 == ()
    chosen, adjustment, _, _ = rank_next(pool, observed, request.commute_window, 'adaptive')
    assert chosen.key == 'B1'
    assert adjustment == 1.0
    # 重放顺序不影响结果
    again, *_ = rank_next(list(reversed(pool)), observed, request.commute_window, 'adaptive')
    assert again.key == 'B1'


def test_naive_policy_keeps_recall_order_without_penalties():
    request = parse(case_records()[0]['request'])
    view = snapshot(source_records(), request.as_of)
    plan = run_plan(request, view, quota=3, policy='naive')
    assert [s.key for s in plan.steps] == ['G-04', 'G-02', 'G-06']
    assert all(s.adjustment == 1.0 and s.active_penalties == () for s in plan.steps)


def test_quota_validation():
    with pytest.raises(ValueError):
        validate_quota(0)
    with pytest.raises(ValueError):
        validate_quota(31)
    with pytest.raises(ValueError):
        validate_quota(1.5)
    assert validate_quota(DEFAULT_QUOTA) == DEFAULT_QUOTA


def test_registry_blocks_mixing_two_snapshot_versions(correlated_ledger):
    request, view = plan_inputs(correlated_ledger)
    registry = VerificationRegistry(stamp=view.stamp)
    run_plan(request, view, quota=2, policy='naive', registry=registry)
    assert set(registry.outcomes) == {'A1', 'A2'}

    # 台账更新：A2 解除封场，产生新版本快照
    updated = deepcopy(correlated_ledger)
    for row in updated:
        if row['id'] == 'A2':
            row['facts']['closures'] = []
            row['revision'] = 2
            row['published_at'] = '2026-11-29T10:00:00+08:00'
    new_view = snapshot(updated, request.as_of)
    assert new_view.stamp != view.stamp

    # 旧缓存直接用于新版必须报错，不能静默沿用
    with pytest.raises(SnapshotMismatch):
        run_plan(request, new_view, quota=2, registry=registry)

    # 重算前按差异隔离受影响结果：A2 失效，未变的可保留同版结论仅在同版内
    diff = reconcile_snapshots(view, new_view)
    assert 'A2' in diff['updated']
    registry.rebase(new_view.stamp)
    assert registry.outcomes == {}
    rerun = run_plan(request, new_view, quota=4, registry=registry)
    assert rerun.snapshot_stamp == new_view.stamp
    assert all(o.stamp == new_view.stamp for o in registry.outcomes.values())
    # 解除封场后 A2 双合格，可入选
    assert 'A2' in rerun.admitted


def test_registry_rebase_invalidation_keeps_version_consistency(correlated_ledger):
    request, view = plan_inputs(correlated_ledger)
    registry = VerificationRegistry(stamp=view.stamp)
    run_plan(request, view, quota=3, registry=registry)
    # 同版重放：受影响标识的缓存被精准失效，重算后仍是同一版本
    registry.rebase(view.stamp, affected_keys=('A1',))
    assert 'A1' not in registry.outcomes
    assert 'A2' in registry.outcomes
    plan = run_plan(request, view, quota=3, registry=registry)
    assert all(step.outcome.stamp == view.stamp for step in plan.steps)


def test_adaptive_reacts_to_clearance_and_price_rejections():
    # 限高拒因后，自身限高不足的候选降权；报价拒因后超预算候选降权
    ledger = [
        make_event('H1', '限高组', clearance=190),
        make_event('H2', '限高组', clearance=195),   # 同样不满足 218
        make_event('T1', '高顶组', clearance=240),
    ]
    payload = deepcopy(REQUEST_PAYLOAD)
    payload['criteria']['clearance'] = 218
    request, view = plan_inputs(ledger, payload)
    offers = {row.key: row for row in view.rows}
    pool = [PlanCandidate(key=row.key, relevance=0.9, evidence={},
                          group=row.group, facts=row.business_row()) for row in view.rows]
    observed = [{'key': 'H1', 'group': '限高组', 'reasons': ('入口限高',),
                 'facts': offers['H1'].business_row()}]
    chosen, adjustment, _, triggers = rank_next(pool, observed, request.commute_window, 'adaptive')
    assert chosen.key == 'T1'
    # T1 自身满足限高，不被降权；被降权的是同样限高不足的 H2
    assert adjustment == 1.0 and triggers == ()
    h2 = next(c for c in pool if c.key == 'H2')
    factor, triggers_h2 = penalties_for(h2, observed, request.commute_window)
    assert factor == PENALTY_RULES['入口限高']
    assert triggers_h2[0]['reason'] == '入口限高'
    assert FLOOR < factor < 1.0


def test_plan_is_deterministic_across_replays(correlated_ledger):
    request, view = plan_inputs(correlated_ledger)
    first = run_plan(request, view, quota=4).as_receipt()
    second = run_plan(request, view, quota=4).as_receipt()
    assert first == second


def test_verify_offer_matches_hard_rules():
    request = parse(case_records()[2]['request'])  # 预算不足单
    view = snapshot(source_records(), request.as_of)
    offer = next(row for row in view.rows if row.key == 'G-02')
    outcome = verify_offer(offer, request, view.stamp)
    assert not outcome.allowed
    assert '全月价格超预算' in outcome.reasons
    assert outcome.stamp == view.stamp


def test_session_reuses_outcomes_then_invalidates_on_ledger_update(correlated_ledger):
    request, view = plan_inputs(correlated_ledger)
    session = PlanSession(view)
    session.run(request, quota=2, policy='naive')
    cached_after_first = set(session.registry.outcomes)
    assert cached_after_first == {'A1', 'A2'}

    # 同版再次出单：命中缓存，不产生新的核验裁决对象，但仍是同一版本依据
    second = session.run(request, quota=2, policy='naive')
    assert all(step.outcome.stamp == view.stamp for step in second.steps)
    assert set(session.registry.outcomes) == cached_after_first

    # 台账更新（A2 解除封场）后未 rebase 直接用新快照跑旧缓存：拒绝混用两版
    updated = deepcopy(correlated_ledger)
    for row in updated:
        if row['id'] == 'A2':
            row['facts']['closures'] = []
            row['revision'] = 2
            row['published_at'] = '2026-11-29T10:00:00+08:00'
    new_view = snapshot(updated, request.as_of)
    with pytest.raises(SnapshotMismatch):
        run_plan(request, new_view, quota=2, policy='naive', registry=session.registry)
    assert session.view.stamp == view.stamp  # 会话仍锚定旧版，未被污染

    # 同版 rebase：仅受影响标识失效，未变结果可保留
    same_stamp_report = session.rebase(view)
    assert same_stamp_report['invalidated'] == []
    assert set(same_stamp_report['retained']) == {'A1', 'A2'}

    # 跨版 rebase：旧版核验结果不能挂到新快照，整体清空后按新版重算
    report = session.rebase(new_view)
    assert report['stamp'] == new_view.stamp
    assert report['retained'] == []
    assert session.registry.outcomes == {}
    rerun = session.run(request, quota=4, policy='naive')
    assert all(o.stamp == new_view.stamp for o in session.registry.outcomes.values())
    assert 'A2' in rerun.admitted
