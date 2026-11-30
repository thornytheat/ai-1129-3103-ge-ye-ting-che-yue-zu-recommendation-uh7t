from copy import deepcopy
from datetime import timedelta

from baypass.flow import run_search,sample_run
from baypass.settings import case_records,source_records
from baypass.garage_calendar.service import reconcile_snapshots


def test_future_change_eventually_visible():
    base=sample_run('primary'); source=source_records()
    later={**case_records()[0]['request'],'as_of':(base.request.as_of+timedelta(hours=6)).isoformat()}
    current=run_search(later,source)
    diff=reconcile_snapshots(base.view,current.view)
    assert 'G-01' in diff['updated']
    assert diff['new_stamp']!=diff['old_stamp']


def test_different_criteria_produce_distinct_run_id():
    before=sample_run('primary').receipt(); after=sample_run('secondary').receipt()
    assert before['audit']['parking_quote_id']!=after['audit']['parking_quote_id']


def test_no_malformed_row_leaks_to_candidates():
    flow=sample_run('primary')
    hidden={ev.key for ev in flow.view.isolated}
    assert {'G-01-CONFLICT', 'G-01-REVIEW'}<=hidden
    assert hidden.isdisjoint(flow.receipt()['audit']['selection_order'])
