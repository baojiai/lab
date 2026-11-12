"""Check local runtime with all socket connections blocked; no business writes."""
import argparse
from pathlib import Path
import hashlib
import importlib.metadata
import json
import socket
import subprocess
import sys

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))

def main():
    parser=argparse.ArgumentParser(description='断网推理、字体、模型和离线安装包自检')
    parser.add_argument('--verify-wheels',action='store_true')
    parser.add_argument('--manifest',action='store_true')
    args=parser.parse_args()
    def blocked(*a,**kw):raise RuntimeError('离线自检禁止网络连接')
    socket.socket.connect=blocked;socket.socket.connect_ex=blocked;socket.create_connection=blocked
    versions={}
    for line in (ROOT/'requirements-lock.txt').read_text(encoding='utf-8').splitlines():
        name,expected=line.split('==');actual=importlib.metadata.version(name)
        if actual!=expected:raise ValueError(f'依赖版本不符：{name} {actual}，要求 {expected}')
        versions[name]=actual
    import numpy as np
    from backend.vision import ocr,detector_session
    from backend.speech import MODEL_PATH,available
    from backend.reports import font
    ocr(np.full((160,640,3),255,dtype=np.uint8))
    session=detector_session()
    if session is None:raise ValueError('缺少 models/balance_display.onnx')
    output=session.run(None,{session.get_inputs()[0].name:np.zeros((1,3,640,640),dtype=np.float32)})[0]
    if output.ndim!=3 or output.shape[-1]<6:raise ValueError('定位模型输出不兼容')
    if not available():raise ValueError('缺少本地语音模型')
    from faster_whisper import WhisperModel
    WhisperModel(str(MODEL_PATH),device='cpu',compute_type='int8',local_files_only=True)
    font()
    if args.verify_wheels:
        subprocess.run([sys.executable,'-m','pip','install','--dry-run','--ignore-installed','--no-index','--find-links',str(ROOT/'wheelhouse'),'-r',str(ROOT/'requirements-lock.txt')],check=True,stdout=subprocess.DEVNULL)
    if args.manifest:
        paths=list((ROOT/'wheelhouse').glob('*.whl'))+[ROOT/'models/balance_display.onnx']+[MODEL_PATH/name for name in ('config.json','model.bin','tokenizer.json','vocabulary.txt')]
        def checksum(path):
            value=hashlib.sha256()
            with path.open('rb') as stream:
                for chunk in iter(lambda:stream.read(1024*1024),b''):value.update(chunk)
            return value.hexdigest()
        manifest={'python':sys.version,'versions':versions,'files':{str(p.relative_to(ROOT)):checksum(p) for p in paths}}
        (ROOT/'models/deployment-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print('PASS: pinned dependencies, OCR, YOLO inference, local speech model and Chinese PDF font; socket connections blocked')
    if args.verify_wheels:print('PASS: complete wheelhouse resolves without network')

if __name__=='__main__':main()
