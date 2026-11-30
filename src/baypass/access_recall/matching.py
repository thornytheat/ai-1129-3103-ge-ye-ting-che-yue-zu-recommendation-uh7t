from ..commute_profile.service import tokenize, fragments
from collections import Counter
from decimal import Decimal
from decimal import ROUND_HALF_UP
from math import log1p


def lexical(request, records):
    if not request.terms:
        return {}
    required=Counter(span.term for span in request.terms)
    query_phrase=fragments(request.text.strip())[0]
    scores={}
    for record in records:
        title=Counter(token.term for token in tokenize(record.title))
        body=Counter(token.term for token in tokenize(record.index_text))
        matched=required.keys() & (title.keys()|body.keys())
        if not matched:
            continue
        exact=bool(query_phrase and query_phrase in fragments(record.index_text)[0])
        cover=sum(min(required[t],title[t]+body[t]) for t in sorted(matched))/sum(required.values())
        specificity=sum(1/(1+log1p(body[t])) for t in sorted(matched) if title[t])/len(required)
        scores[record.key]=cover+.35*specificity+.25*exact
    return scores


def overnight(start,end):
    if not (0<=start<1440 and 0<=end<1440) or start == end:
        return None
    return start,end+(1440 if end<start else 0)


def compatible(window, access):
    if not window or not access:
        return False
    return any(access[0]+day<=window[0] and window[1]<=access[1]+day for day in (-1440,0,1440))


def cents(garage, nights):
    blocks = 4*len(set(nights))
    return int(((Decimal(str(garage['base'])) + blocks*Decimal(str(garage['night_fee'])))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))


def signal(garage, request, world):
    requested = overnight(request['arrival'],request['leave'])
    schedule = overnight(garage['open'],garage['close'])
    coverage = compatible(requested,schedule)
    district = garage['district'].casefold()==request['district'].casefold()
    return (2*district+coverage)/(1+garage['meters']/600), {
        'same_district':district,'covered':coverage,'monthly_cents':cents(garage,request['nights']),
        'window':schedule,'closures':sorted(set(request['nights']) & set(garage['closures'])),
    }
