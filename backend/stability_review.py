"""复查旧取点附近的稳定窗口；保留原值和旧时间，不改写历史复核记录。"""
import copy
import cv2
from backend.store import connect,get_record,save,audit,DATA,now
from backend.domain import StableCollector,grams,stability_mode,stable_indicator_status
from backend.acceptance import auto_accept_readings
from backend.range_video import supported as supports_range_video

def review_stability(ident):
    from backend.vision import frame_at,crop,read_display,detect
    try:
        with connect() as con:r=get_record(con,ident)
        mode=stability_mode(r['balance']);stable_status=stable_indicator_status(mode)
        sartorius=supports_range_video(r['balance'])
        before=copy.deepcopy(r['readings']);updated=copy.deepcopy(before);verified=0
        eligible = [row for row in updated if row.get('stability_evidence', {}).get('status') != 'manual_frame']
        for index,row in enumerate(eligible):
            original_time = row['timestamp']
            collector=StableCollector();found=None
            start=max(0,row['timestamp']-2);end=min(r['duration']-.1,row['timestamp']+10)
            for n in range(int((end-start)*2)+1):
                t=start+n*.5
                frame=frame_at(DATA/'videos'/r['video'],t)
                roi=(row.get('original') or {}).get('roi') if row.get('confirmation_source')=='manual_roi' else None
                roi=roi or r.get('roi') or detect(frame)
                if roi is None:
                    collector.feed(t,None)
                    continue
                patch=crop(frame,roi)
                result=read_display(patch,mode,sartorius=sartorius,maximum=r['balance'].get('maximum'));parsed=result['parsed']
                gray=cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY)
                readable=float(gray.mean())>25 and float(gray.std())>8
                # 只复查当前记录值对应的同一次称量，不用其他读数代替原值。
                matches=bool(parsed and grams(parsed[0],parsed[1])==grams(row['value'],row['unit']))
                found=collector.feed(t,parsed if matches else None,result['confidence'],readable,instrument_stable=result['indicator']['status']==stable_status)
                if found:break
            if found:
                verified+=1
                row.setdefault('previous_evidence_timestamp',row['timestamp'])
                row['timestamp']=found['timestamp']
                row['stability_evidence']={'mode':mode,'status':'verified','window_start':round(found['timestamp']-2,3),'window_end':found['timestamp'],'window_seconds':2,'indicator':stable_status,'checked_at':now()}
                if row['timestamp']!=original_time:row['confirmed']=False
            else:
                row['confirmed']=False
                row['stability_evidence']={'mode':mode,'status':'not_verified','message':'附近10秒内未找到同一示值连续稳定2秒的窗口，请通过框选识别与补录核对'}
            with connect() as con:
                con.execute('BEGIN IMMEDIATE');current=get_record(con,ident)
                current['stability_review'].update(progress=round((index+1)/max(len(eligible),1)*100),message=f'正在复查稳定窗口 {index+1}/{len(eligible)}')
                save(con,current)
        with connect() as con:
            con.execute('BEGIN IMMEDIATE');r=get_record(con,ident)
            r.setdefault('stability_history',[]).append({'at':now(),'readings':before})
            r.update(readings=updated,stability_policy=mode+'_v1')
            for row in updated:
                c=next((x for x in r['candidates'] if x['id']==row['candidate_id']),None)
                if c and row.get('stability_evidence', {}).get('status') != 'manual_frame':
                    c.setdefault('previous_evidence_timestamp',c['timestamp']);c.update(timestamp=row['timestamp'],stability_evidence=row['stability_evidence'])
            r['stability_review'].update(status='completed',progress=100,message=f'稳定复查完成：{verified}/{len(eligible)}项通过',verified=verified,total=len(eligible))
            auto_accept_readings(r)
            save(con,r);audit(con,None,'复查稳定取点',ident,{'mode':mode,'verified':verified,'total':len(updated),'before':before,'after':updated})
    except Exception as e:
        with connect() as con:
            con.execute('BEGIN IMMEDIATE');r=get_record(con,ident)
            r.setdefault('stability_review',{}).update(status='failed',message='稳定复查失败：'+str(e));save(con,r)
