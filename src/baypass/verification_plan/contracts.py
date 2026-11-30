from dataclasses import dataclass,field
from typing import Any


class SnapshotMismatch(ValueError):
    """核验缓存与当前台账快照版本不一致时抛出，禁止混用两版依据。"""


@dataclass(frozen=True, slots=True)
class PlanCandidate:
    """召回候选加上快照里的运营组与业务事实，供自适应策略使用。"""
    key: str
    relevance: float
    evidence: dict[str,Any]
    group: str
    facts: dict[str,Any]

    def business_row(self):
        return self.facts


@dataclass(frozen=True, slots=True)
class VerificationOutcome:
    """一次实地核验的裁决；只有通行与报价都合格 allowed 才为真。"""
    key: str
    stamp: str
    allowed: bool
    reasons: tuple[str,...]
    evidence: dict[str,Any]

    def as_receipt(self):
        return {'id':self.key,'snapshot_stamp':self.stamp,'allowed':self.allowed,
                'reasons':list(self.reasons),'evidence':self.evidence}


@dataclass(frozen=True, slots=True)
class SelectionStep:
    """每一步选择谁、当时的调整系数和依据，保证过程可复盘。"""
    order: int
    key: str
    base_relevance: float
    adjustment: float
    priority: float
    active_penalties: tuple[dict[str,Any],...]
    outcome: VerificationOutcome

    def as_receipt(self):
        return {'order':self.order,'id':self.key,'base_relevance':round(self.base_relevance,6),
                'adjustment':round(self.adjustment,6),'priority':round(self.priority,6),
                'active_penalties':list(self.active_penalties),'outcome':self.outcome.as_receipt()}


@dataclass(frozen=True, slots=True)
class VerificationPlan:
    snapshot_stamp: str
    policy: str
    quota: int
    need: int
    steps: tuple[SelectionStep,...]
    admitted: tuple[str,...]
    stop_reason: str

    @property
    def used(self):
        return len(self.steps)

    @property
    def remaining(self):
        return self.quota-self.used

    def as_receipt(self):
        return {'snapshot_stamp':self.snapshot_stamp,'policy':self.policy,'quota':self.quota,
                'need':self.need,'used':self.used,'remaining':self.remaining,
                'stop_reason':self.stop_reason,'admitted':list(self.admitted),
                'steps':[step.as_receipt() for step in self.steps]}


@dataclass(slots=True)
class VerificationRegistry:
    """按快照版本隔离的核验结果缓存；换版后受影响的结果失效。"""
    stamp: str
    outcomes: dict[str,VerificationOutcome]=field(default_factory=dict)

    def require_version(self, stamp):
        if stamp != self.stamp:
            raise SnapshotMismatch('核验依据已更新：缓存版本与当前台账快照不一致，禁止混用两版依据')

    def get(self, key, stamp):
        self.require_version(stamp)
        return self.outcomes.get(key)

    def put(self, outcome):
        self.require_version(outcome.stamp)
        self.outcomes[outcome.key]=outcome

    def invalidate(self, keys):
        for key in keys:
            self.outcomes.pop(key,None)

    def rebase(self, stamp, affected_keys=()):
        """台账更新后切换版本：受影响标识的核验结果丢弃，其余若同版可保留。"""
        if stamp == self.stamp:
            self.invalidate(affected_keys)
            return
        self.outcomes.clear()
        self.stamp=stamp
