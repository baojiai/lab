"""本地只读验证客户视频语音，结果写到tmp，不创建正式校验记录。"""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from backend.speech import transcribe_file,extract_dates,subtitles
path=Path(sys.argv[1]);limit=float(sys.argv[2]) if len(sys.argv)>2 else None
rows=transcribe_file(path,lambda p:print('progress',p,flush=True),limit)
out={'video':path.name,'limit':limit,'segments':rows,'candidates':extract_dates(rows)}
Path('tmp').mkdir(exist_ok=True)
Path(f'tmp/speech-{path.stem}.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
Path(f'tmp/speech-{path.stem}.srt').write_text(subtitles(rows,'srt'),encoding='utf-8')
print(json.dumps(out,ensure_ascii=False,indent=2),flush=True)
