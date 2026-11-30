from typing import Annotated,Literal
from functools import partial

from fastapi import APIRouter,Body,FastAPI,HTTPException,Query
from fastapi.responses import JSONResponse

from .flow import run_search,replay
from .settings import TITLE, ROLE, FORM, SCENARIO, case_records, source_records
from .commute_profile.contracts import RequestError
from .commute_profile.service import FIELD_RULES,describe_request,parse

app=FastAPI(title=TITLE,description=SCENARIO,redoc_url=None)
search_router=APIRouter(prefix='/api/v1',tags=[FORM])
review_router=APIRouter(prefix='/api/v1',tags=['复核与离线评估'])
Stage=Literal['request','snapshot','recall','eligibility','ranking','audit']


@app.exception_handler(RequestError)
def invalid_form(request,error):
    return JSONResponse({'code':'REQUEST_INVALID','fields':error.errors},status_code=422)


@app.get('/healthz',tags=['服务状态'])
def health_check():
    return dict(status='ok',service=TITLE,records_loaded=len(source_records()))


@search_router.get('/schema')
def schema():
    forms=[dict(name=key,type=trait,label=title) for key,(trait,title) in FIELD_RULES.items()]
    return dict(form=FORM,title=TITLE,fields=forms)


@review_router.get('/cases')
def stored_forms():
    return [{key:value for key,value in sample.items() if key!='judgments'} for sample in case_records()]


def run_stage(phase,external:Annotated[dict,Body(description=FORM)]):
    if phase=='request':
        return describe_request(parse(external))
    return run_search(external,source_records()).stage(phase)


for slug,step in (('commute_profile', 'request'), ('garage_calendar', 'snapshot'), ('access_recall', 'recall'), ('overnight_access', 'eligibility'), ('monthly_value', 'ranking'), ('parking_reconcile', 'audit'), ('search', 'audit')):
    action=partial(run_stage,step)
    search_router.add_api_route('/'+slug,action,methods=['POST'],name=slug,operation_id=slug)


@review_router.get('/cases/{key}/result')
def stored_result(key:str,stage:Stage='audit'):
    selected=next((sample for sample in case_records() if sample['key']==key),None)
    if selected is None:
        raise HTTPException(404,'单据编号不存在')
    return run_stage(stage,selected['request'])


@review_router.get('/evaluate')
def benchmark(cutoff:Annotated[int,Query(ge=1,le=30)]=5):
    feed=source_records()
    return replay(case_records(),feed,cutoff)


app.include_router(search_router)
app.include_router(review_router)
