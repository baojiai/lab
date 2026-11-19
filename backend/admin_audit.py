"""Concise process milestones for the administrator's workbench."""
import json


def process_logs(con):
    rows=con.execute(
        "SELECT a.*,u.name AS actor_name FROM audit a LEFT JOIN users u ON u.code="
        "COALESCE((SELECT code FROM user_code_aliases WHERE old_code=a.actor),a.actor) "
        "WHERE a.action IN ('提交复核','复核确认并锁定','退回修改','拒绝身份不一致视频') ORDER BY a.id DESC LIMIT 500")
    result=[]
    from backend.numbering import record_number
    for row in rows:
        item=dict(row)
        try:detail=json.loads(item['detail'] or '{}')
        except (ValueError,TypeError):detail={}
        conclusion=detail.get('conclusion') if isinstance(detail,dict) else None
        if item['action']=='拒绝身份不一致视频':
            result.append({key:item[key] for key in ('id','at','actor','actor_name','action','target')}|
                          {'actor_role':'检验人员','conclusion':'身份不一致','record_no':None,'record_links':[],
                           'summary':f'{item["actor"]} 上传的视频人员编号不一致，已拒绝'})
            continue
        actor_role='检验人员' if item['action']=='提交复核' else '复核人员'
        name=item['actor_name'] or item['actor']
        if item['action']=='提交复核':message='提交复核'
        elif item['action']=='退回修改':message='退回修改'
        elif conclusion=='校验有效':message='完成复核，复核通过'
        elif conclusion in ('天平异常','过程无效'):message='完成复核，结论：'+conclusion
        else:message='完成复核'
        number=record_number(con,item['target'])
        result.append({key:item[key] for key in ('id','at','actor','actor_name','action','target')}|
                      {'actor_role':actor_role,'conclusion':conclusion,'record_no':number,'record_links':[{'id':item['target'],'number':number}],
                       'summary':f'{actor_role}{name} {item["actor"]} {message}，记录 {number}'})
    return result
