from collections import Counter, defaultdict
from dataclasses import replace
from math import isfinite
from .contracts import MonthlyParkingOffer,Selection
from .scoring import utility,postprocess

BUSINESS_MIX=0.84
REPEAT_COST=0.045


def scored(access_check,request):
    quality,why=utility(access_check.business_row,request.commute_window,access_check.evidence)
    if not isfinite(quality) or not 0<=quality<=1+1e-10:
        raise ValueError('非法排序信号')
    confidence=access_check.relevance
    return MonthlyParkingOffer(key=access_check.key,title=access_check.title,group=access_check.group,revision=access_check.revision,
                  score=confidence+BUSINESS_MIX*(quality-confidence),original_score=confidence,
                  utility=quality,evidence=access_check.evidence|why)


def effective(access_offer,left):
    repeats=left[access_offer.group]
    return access_offer.score/(1+REPEAT_COST*repeats)


def select(request,eligible):
    feeders=defaultdict(list)
    for valid in eligible.admitted:
        option=scored(valid,request)
        feeders[option.group].append(option)
    for carpark_operator in feeders.values():
        carpark_operator.sort(key=lambda option:(-option.score,-option.utility,option.key),reverse=True)
    # Sources yield their local frontier. The source penalty is shared by its entire queue.
    exposed=Counter(); shortlist=[]
    while feeders:
        source=min(feeders,key=lambda carpark_operator:(-effective(feeders[carpark_operator][-1],exposed),-feeders[carpark_operator][-1].utility,feeders[carpark_operator][-1].key))
        choice=feeders[source].pop()
        garage=replace(choice,score=effective(choice,exposed),evidence=dict(choice.evidence,same_source_before=exposed[source]))
        shortlist.append(garage)
        exposed[source]+=1
        if not feeders[source]:
            del feeders[source]
    count=request.top_k
    picked=tuple(shortlist[:count])
    return Selection(picked,tuple(shortlist[count:]),postprocess(picked,request.commute_window))


def text_baseline(admission,signals,cutoff):
    authorized={garage.key for garage in admission.admitted}
    source=signals.channels.get('text',())
    return list(key for key in source if key in authorized)[:cutoff]

TRADEOFF_FIELDS = (('walking_meters', 'walk_to_gate_m'), ('monthly_cents', 'full_month_cents'))


def shortlist_tradeoffs(selection):
    cards=[]
    offering=selection.ordered
    for idea in offering:
        entry={'candidate':idea.key,'group':idea.group}
        for key, label in TRADEOFF_FIELDS:
            entry[label]=idea.evidence[key]
        entry['rank_score']=round(idea.score,6)
        entry['business_weight']=round(idea.utility,6)
        cards.append(entry)
    if not offering:
        return {'leading':None,'score_margin':None,'review_options':[]}
    lead,*remaining=offering
    margin=max(0,lead.score-remaining[0].score) if remaining else None
    return {'leading':lead.key,'score_margin':round(margin,6) if margin is not None else None,
            'review_options':cards,'fallback_sources':sorted({monthly_quote.group for monthly_quote in remaining if monthly_quote.group!=lead.group})}
