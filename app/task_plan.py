"""Shared schedule rules; interval and daily local-clock triggers."""
import time
from datetime import datetime, timedelta

def validate(plan):
    if not isinstance(plan,dict) or plan.get('mode') not in ('interval','daily','manual','both'):
        raise ValueError('计划类型无效')
    if type(plan.get('interval',1800)) is not int or not 60<=plan.get('interval',1800)<=31536000:
        raise ValueError('计划间隔须为1分钟至365天')
    times=plan.get('times',[])
    if not isinstance(times,list) or len(times)>48 or any(not isinstance(t,str) or len(t)!=5 or t[2]!=':' or not t[:2].isdigit() or not t[3:].isdigit() or int(t[:2])>23 or int(t[3:])>59 for t in times):
        raise ValueError('定时须为 HH:MM，最多48项')
    if plan['mode'] in ('daily','both') and not times:raise ValueError('请至少设置一个执行时间')
    return dict(mode=plan['mode'],interval=plan.get('interval',1800),times=sorted(set(times)))

def config_validate(cfg):
    if 'task_plan' in cfg:validate(cfg['task_plan'])
    rules=cfg.get('task_plans',{})
    if not isinstance(rules,dict) or len(rules)>100:raise ValueError('计划规则列表无效')
    for name,p in rules.items():
        if not isinstance(name,str) or not name.strip() or len(name)>80:raise ValueError('规则名称无效')
        validate(p)
    for task in cfg.get('tasks',[])+cfg.get('dns_tasks',[]):
        if isinstance(task,dict):resolve(task,cfg)

def resolve(task,cfg):
    ref=task.get('plan_source','legacy')
    if ref=='legacy':return None
    if ref=='global':return validate(cfg['task_plan']) if 'task_plan' in cfg else None
    if ref=='custom':return validate(task.get('plan'))
    if isinstance(ref,str) and ref.startswith('rule:') and ref[5:] in cfg.get('task_plans',{}):return validate(cfg['task_plans'][ref[5:]])
    raise ValueError('计划规则不存在')

def next_delay(plan,wall=None):
    wall=time.time() if wall is None else wall
    if plan['mode']=='manual':return float('inf')
    options=[]
    if plan['mode'] in ('interval','both'):options.append(plan['interval'])
    if plan['mode'] in ('daily','both'):
        now=datetime.fromtimestamp(wall)
        for value in plan['times']:
            h,m=map(int,value.split(':'))
            target=now.replace(hour=h,minute=m,second=0,microsecond=0)
            if target<=now:target+=timedelta(days=1)
            options.append(max(1,target.timestamp()-wall))
    return min(options)
