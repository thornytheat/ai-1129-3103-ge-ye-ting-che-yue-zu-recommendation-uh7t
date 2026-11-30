def utility(garage, request, context):
    savings = 1-context['monthly_cents']/max(1,100*request['budget'])
    walk = 1/(1+garage['meters']/300)
    return .48*savings+.52*walk, {'walking_meters':garage['meters'],'monthly_cents':context['monthly_cents']}


def postprocess(ranked, request):
    scenarios=[]
    for stall in ranked:
        ev=stall.evidence
        marginal=ev['monthly_cents']/max(1,4*len(request['nights']))
        scenarios.append({'carpark':stall.key,'nightly_equivalent_cents':round(marginal),
                          'walking_minutes_at_70m':(ev['walking_meters']+69)//70})
    best=min(ranked,key=lambda monthly_quote:(monthly_quote.evidence['monthly_cents'],monthly_quote.key),default=None)
    nearest=min(ranked,key=lambda monthly_quote:(monthly_quote.evidence['walking_meters'],monthly_quote.key),default=None)
    return {'cost_and_walk_tradeoff':scenarios,'minimum_monthly':best.key if best else None,
            'shortest_walk':nearest.key if nearest else None,'night_count':len(request['nights'])}
