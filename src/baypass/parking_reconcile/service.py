from collections import Counter
from dataclasses import asdict
from hashlib import blake2b
from json import dumps
from .contracts import AccessFunnel
from .metrics import aggregate,judgments,measure


def decision_keys(eligible):
    candidates=Counter(x.key for x in eligible.admitted)+Counter(x.key for x in eligible.rejected)
    if any(value!=1 for value in candidates.values()):
        raise ValueError('存在重复复核记录')
    return candidates


def trace(order,view,fusion,review,final):
    tally=AccessFunnel(len(view.rows),len(fusion.results),len(review.admitted),len(final.ordered),len(view.isolated))
    tally.verify()
    if decision_keys(review)!=Counter(entry.key for entry in fusion.results):
        raise ValueError('裁决与召回不一致')
    picked=tuple(entry.key for entry in final.ordered)
    ordering=Counter(picked)+Counter(entry.key for entry in final.alternatives)
    if ordering!=Counter(entry.key for entry in review.admitted):
        raise ValueError('排名与放行集不一致')
    violations=Counter(monthly_quote.reasons[0] for monthly_quote in review.rejected)
    data=dict(source=view.stamp,when=order.as_of.isoformat(),query=order.text,commute_window=order.commute_window,accepted=picked,limit=order.top_k)
    serial=blake2b(dumps(data,ensure_ascii=False,sort_keys=True).encode(),digest_size=8).hexdigest()
    return dict({'parking_quote_id':serial},status=tally.status,counts=asdict(tally),first_causes=dict(violations),
                not_recalled=tally.available-tally.recalled,not_shown=len(final.alternatives),selection_order=list(picked),snapshot_stamp=view.stamp)


def evaluate_results(searches,fixtures,limit):
    labels=[judgments(entry['label'],entry['judgments']) for entry in fixtures]
    receipts=(searches[fixture['key']] for fixture in fixtures)
    def evaluate(receipt,gold):
        shown=list(map(lambda entry:entry['id'],receipt['results']))
        return measure(shown,receipt['baseline'],gold,limit)
    return aggregate([evaluate(run,gold) for run,gold in zip(receipts,labels)])
