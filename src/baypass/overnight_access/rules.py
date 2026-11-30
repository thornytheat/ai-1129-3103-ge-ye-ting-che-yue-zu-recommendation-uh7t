def screen(garage, request, context):
    checks = [(context['same_district'],'片区不符'),(context['covered'],'入离场时段不全'),
              (not context['closures'],'指定日期封场'),(request['clearance']<=garage['clearance'],'入口限高'),
              (context['monthly_cents']<=100*request['budget'],'全月价格超预算')]
    if set(request['nights'])-set(('Mon','Tue','Wed','Thu','Fri','Sat','Sun')):
        return ['使用星期无法识别']
    return [reason for allowed,reason in checks if not allowed]


def collection_requirements(garage, commute_window, context):
    return {'remaining_headroom_cm':garage['clearance']-commute_window['clearance'],
            'monthly_shortfall_cents':max(0,context['monthly_cents']-commute_window['budget']*100),
            'blocked_overnight_days':context['closures'],'listed_access':context['window']}
