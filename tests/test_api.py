from fastapi.testclient import TestClient

from baypass.api import app
from baypass.settings import case_records

client=TestClient(app)


def test_openapi_document_exposes_business_domains():
    routes=client.get('/openapi.json').json()['paths']
    assert {'/api/v1/commute_profile', '/api/v1/garage_calendar', '/api/v1/access_recall', '/api/v1/overnight_access', '/api/v1/monthly_value', '/api/v1/parking_reconcile'}<=routes.keys()
    assert client.get('/docs').status_code==200


def test_case_and_post_serve_same_receipt():
    sample=client.get('/api/v1/cases/primary/result')
    actual=client.post('/api/v1/search',json=case_records()[0]['request'])
    assert sample.status_code==actual.status_code==200
    assert sample.json()==actual.json()
    assert sample.json()['results']


def test_typed_error_is_http_422():
    payload=case_records()[0]['request'].copy(); payload['criteria']={}
    response=client.post('/api/v1/search',json=payload)
    assert response.status_code==422
    assert response.json()['code']=='REQUEST_INVALID'
    assert set(response.json()['fields'])=={'arrival', 'budget', 'clearance', 'district', 'leave', 'nights'}


def test_unknown_case_returns_404():
    response=client.get('/api/v1/cases/unknown/result')
    assert response.status_code==404


def test_evaluate_keeps_empty_truth_count():
    response=client.get('/api/v1/evaluate?cutoff=2')
    assert response.status_code==200
    assert response.json()['cases']==3
    assert response.json()['empty_truth']==1


def test_verification_plan_endpoint_enforces_quota_and_version_stamp():
    payload=case_records()[0]['request']
    response=client.post('/api/v1/verification_plan?quota=3',json=payload)
    assert response.status_code==200
    data=response.json()
    assert data['quota']==3 and data['used']==3 and data['remaining']==0
    assert data['quota']==data['used']+data['remaining']
    assert len(data['snapshot_stamp'])==64
    # 落选同样占名额，只有双合格车库进入 admitted
    assert all(step['outcome']['allowed']==(not step['outcome']['reasons']) for step in data['steps'])
    assert set(data['admitted'])=={step['id'] for step in data['steps'] if step['outcome']['allowed']}


def test_verification_plan_rejects_out_of_range_quota():
    payload=case_records()[0]['request']
    assert client.post('/api/v1/verification_plan?quota=0',json=payload).status_code==422
    assert client.post('/api/v1/verification_plan?quota=31',json=payload).status_code==422


def test_verification_plan_naive_and_adaptive_share_first_pick():
    payload=case_records()[0]['request']
    naive=client.post('/api/v1/verification_plan?quota=2&policy=naive',json=payload).json()
    adaptive=client.post('/api/v1/verification_plan?quota=2&policy=adaptive',json=payload).json()
    assert naive['steps'][0]['id']==adaptive['steps'][0]['id']
