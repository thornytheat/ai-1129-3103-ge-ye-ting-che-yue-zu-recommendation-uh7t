from collections import Counter
from .contracts import EntranceDecision, Eligibility
from .rules import screen,collection_requirements


def verdict(brief,record,hit):
    facts=record.business_row()
    annotated=dict(hit.evidence)
    why=screen(facts,brief,annotated)
    payload={'key':record.key,'title':record.title,'revision':record.revision,'group':record.group,
             'relevance':hit.relevance,'business_row':facts,'evidence':annotated}
    if why:
        annotated['review_requirements']=collection_requirements(facts,brief,annotated)
    return EntranceDecision(reasons=tuple(dict.fromkeys(why)),**payload)


def assess(ticket,view,candidates):
    source={event.key:event for event in view.rows}
    keys=[access_offer.key for access_offer in candidates.results]
    if len(set(keys))!=len(keys):
        raise ValueError('重复候选未能进入资格审查')
    external=set(keys)-source.keys()
    if external:
        raise ValueError('候选违反快照可见性')
    permitted=[]; omitted=[]
    for hit in candidates.results:
        access_check=verdict(ticket.commute_window,source[hit.key],hit)
        (permitted if not access_check.reasons else omitted).append(access_check)
    return Eligibility(tuple(permitted),tuple(omitted))


def rejection_summary(evidence):
    invalid=evidence.rejected
    principal=Counter(garage.reasons[0] for garage in invalid)
    all_flags=Counter(reason for garage in invalid for reason in garage.reasons)
    scalar={'candidate_count':evidence.considered,'passed_count':len(evidence.admitted),'rejected_count':len(invalid)}
    return dict(scalar,first_cause=dict(principal),all_causes=dict(all_flags),multi_cause=sum(len(garage.reasons)>1 for garage in invalid))


def compatible_ids(evidence):
    return tuple(value.key for value in evidence.admitted)

REVIEW_DIMENSIONS = {'报价与区域': ['片区不符', '全月价格超预算', '使用星期无法识别'], '通行条件': ['入离场时段不全', '指定日期封场', '入口限高']}


def review_matrix(batch):
    groups={}
    dimensions={reason:dimension for dimension,reasons in REVIEW_DIMENSIONS.items() for reason in reasons}
    for outcome in batch.rejected:
        if not outcome.reasons:
            continue
        for reason in outcome.reasons:
            category=dimensions.get(reason,'需人工复核')
            record=groups.setdefault(category,{'records':set(),'reasons':set(),'critical':[]})
            record['records'].add(outcome.key)
            record['reasons'].add(reason)
            if reason==outcome.reasons[0]:
                record['critical'].append(outcome.key)
    return [{'domain':name,'candidate_ids':sorted(evidence['records']),'reasons':sorted(evidence['reasons']),
             'primary_count':len(evidence['critical']),
             'related_count':len(evidence['records']),
             'needs_joint_review':len(evidence['reasons'])>1,
             'all_records_blocked':len(evidence['critical'])==len(evidence['records']),
             'first_blocked_ids':sorted(evidence['critical'])} for name,evidence in sorted(groups.items())]
