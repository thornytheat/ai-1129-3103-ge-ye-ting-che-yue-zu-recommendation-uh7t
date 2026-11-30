import json

from baypass.cli import main


def test_cli_json_success(capsys):
    assert main(['search','primary'])==0
    result=json.loads(capsys.readouterr().out)
    assert result['results']
    assert 'G-02' in result['audit']['selection_order']


def test_cli_unknown_case_is_an_error(capsys):
    assert main(['search','absent'])==2
    captured=capsys.readouterr()
    assert json.loads(captured.err)['code']=='OPERATION_FAILED'
    assert captured.out==''


def test_cli_evaluate(capsys):
    assert main(['evaluate','--cutoff','3'])==0
    result=json.loads(capsys.readouterr().out)
    assert result['cutoff']==3
    assert result['judged']==2


def test_cli_plan_respects_quota_and_conservation(capsys):
    assert main(['plan','primary','--quota','3'])==0
    result=json.loads(capsys.readouterr().out)
    assert result['policy']=='adaptive'
    assert result['quota']==3 and result['used']==3 and result['remaining']==0
    assert len(result['steps'])==3
    assert result['snapshot_stamp']


def test_cli_plan_naive_policy(capsys):
    assert main(['plan','primary','--quota','2','--policy','naive'])==0
    result=json.loads(capsys.readouterr().out)
    assert result['policy']=='naive'
    assert all(step['adjustment']==1.0 for step in result['steps'])


def test_cli_custom_request_does_not_mutate_samples(capsys,tmp_path):
    import baypass.settings as settings
    payload=settings.case_records()[0]['request']; payload['top_k']=1
    path=tmp_path/'request.json'
    path.write_text(json.dumps(payload,ensure_ascii=False),encoding='utf-8')
    assert main(['inspect',str(path)])==0
    result=json.loads(capsys.readouterr().out)
    assert len(result['results'])==1
    assert settings.case_records()[0]['request']['top_k']>1
