"""复查旧取点附近的稳定窗口；保留原值和旧时间，不改写历史复核记录。"""
import copy
from backend.store import connect,get_record,save,audit,DATA,now
from backend.domain import StableCollector,grams
from backend.acceptance import auto_accept_readings

def review_stability(ident):
    from backend.vision import frame_at,crop,read_display
    try:
        with connect() as con:r=get_record(con,ident)
        before=copy.deepcopy(r['readings']);updated=copy.deepcopy(before);verified=0
        for index,row in enumerate(updated):
            collector=StableCollector();found=None
            start=max(0,row['timestamp']-2);end=min(r['duration']-.1,row['timestamp']+10)
            for n in range(int((end-start)*2)+1):
                t=start+n*.5
                frame=frame_at(DATA/'videos'/r['video'],t);patch=crop(frame,r['roi'])
                result=read_display(patch);parsed=result['parsed']
                # 只复查当前记录值对应的同一次称量，不用其他读数代替原值。
                matches=bool(parsed and grams(parsed[0],parsed[1])==grams(row['value'],row['unit']))
                found=collector.feed(t,parsed if matches else None,result['confidence'],True,instrument_stable=result['indicator']['status']=='absent')
                if found:break
            if found:
                verified+=1
                row.setdefault('previous_evidence_timestamp',row['timestamp'])
                row['timestamp']=found['timestamp']
                row['stability_evidence']={'mode':'circle_absent','status':'verified','window_start':round(found['timestamp']-2,3),'window_end':found['timestamp'],'window_seconds':2,'indicator':'absent','checked_at':now()}
                if row['timestamp']!=before[index]['timestamp']:row['confirmed']=False
            else:
                row['confirmed']=False
                row['stability_evidence']={'mode':'circle_absent','status':'not_verified','message':'附近10秒内未找到圆圈消失且同一示值连续稳定2秒的窗口，请重新定位证据'}
            with connect() as con:
                con.execute('BEGIN IMMEDIATE');current=get_record(con,ident)
                current['stability_review'].update(progress=round((index+1)/max(len(updated),1)*100),message=f'正在复查稳定圆圈 {index+1}/{len(updated)}')
                save(con,current)
        with connect() as con:
            con.execute('BEGIN IMMEDIATE');r=get_record(con,ident)
            r.setdefault('stability_history',[]).append({'at':now(),'readings':before})
            r.update(readings=updated,stability_policy='circle_absent_v1')
            for row in updated:
                c=next((x for x in r['candidates'] if x['id']==row['candidate_id']),None)
                if c:
                    c.setdefault('previous_evidence_timestamp',c['timestamp']);c.update(timestamp=row['timestamp'],stability_evidence=row['stability_evidence'])
            r['stability_review'].update(status='completed',progress=100,message=f'稳定复查完成：{verified}/{len(updated)}项通过',verified=verified,total=len(updated))
            auto_accept_readings(r)
            save(con,r);audit(con,None,'按圆圈消失规则复查稳定取点',ident,{'verified':verified,'total':len(updated),'before':before,'after':updated})
    except Exception as e:
        with connect() as con:
            con.execute('BEGIN IMMEDIATE');r=get_record(con,ident)
            r.setdefault('stability_review',{}).update(status='failed',message='稳定复查失败：'+str(e));save(con,r)
