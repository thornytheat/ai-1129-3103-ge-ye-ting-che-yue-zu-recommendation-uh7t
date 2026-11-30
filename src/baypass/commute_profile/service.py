from .contracts import RequestError, ParkingApplication
from .parsing import MAX_TEXT, instant, fragments, tokenize, typed


FIELD_RULES = {'district': ('text', '通勤片区'),
 'arrival': ('int', '入场分钟'),
 'leave': ('int', '出场分钟'),
 'nights': ('tags', '使用周几'),
 'clearance': ('int', '车高厘米'),
 'budget': ('int', '月预算元')}
BUSINESS_LIMITS = {'arrival': (0, 1439), 'leave': (0, 1439), 'clearance': (101, 450), 'budget': (1, 100000)}


def parse(payload):
    if not isinstance(payload,dict):
        raise RequestError({'request':'请求应为对象'})
    problems={}
    text=payload.get('text','')
    top_k=payload.get('top_k',8)
    commute_window=payload.get('criteria')
    if not isinstance(text,str) or len(text)>MAX_TEXT:
        problems['text']=f'查询文本不得超过 {MAX_TEXT} 字符'
    if type(top_k) is not int or not 1<=top_k<=30:
        problems['top_k']='应为 1 至 30 的整数'
    try:
        moment=instant(payload.get('as_of'))
    except ValueError as error:
        problems['as_of']=str(error)
    if not isinstance(commute_window,dict):
        raise RequestError({**problems,'criteria':'业务条件应为对象'})
    values={}
    for key,(kind,label) in FIELD_RULES.items():
        if key not in commute_window:
            problems[key]=f'缺少{label}'
            continue
        try:
            values[key]=typed(commute_window[key],kind)
        except ValueError as error:
            problems[key]=f'{label}{error}'
    for key,(lower,upper) in BUSINESS_LIMITS.items():
        if key in values and not lower<=values[key]<=upper:
            problems[key]=f'{FIELD_RULES[key][1]}应在 {lower} 到 {upper} 之间'
    for extra in sorted(commute_window.keys()-FIELD_RULES.keys()):
        problems[extra]='未知业务条件'
    if problems:
        raise RequestError(problems)
    verify_business_fields(values)
    return ParkingApplication(text,moment,values,tokenize(text),top_k)


def describe_request(request):
    return {'text':request.text,'as_of':request.as_of.isoformat(),'top_k':request.top_k,
            'criteria':request.commute_window,'terms':[{'term':span.term,'offset':[span.start,span.end],
             'excerpt':span.excerpt(request.text)} for span in request.terms]}


def verify_business_fields(business):
    invalid={}
    if business['arrival']==business['leave'] or not business['nights']:
        invalid['nights']='须填写使用日期和不同的出入时间'
    if invalid:
        raise RequestError(invalid)
