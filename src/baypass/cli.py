import argparse
from dataclasses import dataclass
import json
import sys

from .flow import replay,run_search,sample_case
from .settings import TITLE,case_records,read_json,source_records
from .commute_profile.contracts import RequestError
from .commute_profile.service import parse
from .garage_calendar.service import snapshot
from .verification_plan.service import run_plan

STAGES=('request','snapshot','recall','eligibility','ranking','audit')


@dataclass(frozen=True)
class Operation:
    name: str
    help: str
    flags: tuple

    def declare(self,subs):
        sub=subs.add_parser(self.name,help=self.help)
        for name,settings in self.flags:
            sub.add_argument(name,**settings)


LEDGER=('--ledger',{'help':'覆盖台账文件'})
STAGE=('--stage',{'choices':STAGES,'default':'audit'})
OPERATIONS=(Operation('cases','查看内置单据',()),
            Operation('search','查询示例单据',(('case',{'nargs':'?','default':'primary'}),LEDGER,STAGE)),
            Operation('plan','按核验名额自适应编排',(('case',{'nargs':'?','default':'primary'}),LEDGER,
                ('--quota',{'type':int,'default':8,'help':'本单核验名额（1–30），落选也占名额'}),
                ('--policy',{'choices':('adaptive','naive'),'default':'adaptive'}))),
            Operation('inspect','核对请求文件',(('request',{}),LEDGER,STAGE)),
            Operation('evaluate','复盘推荐排序',(LEDGER,('--cutoff',{'type':int,'default':5}))))


def execute(options):
    if options.op=='cases':
        return [{k:v for k,v in doc.items() if k!='judgments'} for doc in case_records()]
    catalog=source_records(options.ledger)
    if options.op=='evaluate':
        return replay(case_records(),catalog,options.cutoff)
    if options.op=='plan':
        payload=sample_case(options.case)['request']
        request=parse(payload)
        view=snapshot(catalog,request.as_of)
        return run_plan(request,view,quota=options.quota,policy=options.policy).as_receipt()
    payload=sample_case(options.case)['request'] if options.op=='search' else read_json(options.request)
    return run_search(payload,catalog).stage(options.stage)


def main(argv=None):
    parser=argparse.ArgumentParser(prog='baypass',description=TITLE)
    commands=parser.add_subparsers(dest='op',required=True)
    for tool in OPERATIONS:
        tool.declare(commands)
    try:
        data=execute(parser.parse_args(argv))
    except RequestError as error:
        data=dict(code='REQUEST_INVALID',fields=error.errors)
    except (ValueError,OSError,KeyError) as error:
        data=dict(code='OPERATION_FAILED',reason=str(error))
    error=isinstance(data,dict) and 'code' in data
    stream=sys.stderr if error else sys.stdout
    json.dump(data,stream,ensure_ascii=False,indent=None if error else 2,allow_nan=False)
    print(file=stream)
    return int(error)*2


if __name__=='__main__':
    raise SystemExit(main())
