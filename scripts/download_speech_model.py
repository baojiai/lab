"""在有网的准备机下载固定版本语音模型，部署至隔离内网时复制模型目录。"""
import argparse
from pathlib import Path
from huggingface_hub import snapshot_download

root=Path(__file__).resolve().parent.parent
parser=argparse.ArgumentParser(description='准备本地离线语音模型（约500MB）')
parser.add_argument('--target',type=Path,default=root/'models'/'faster-whisper-small')
args=parser.parse_args()
snapshot_download(
    'Systran/faster-whisper-small',
    revision='536b0662742c02347bc0e980a01041f333bce120',
    local_dir=str(args.target),
    allow_patterns=['config.json','model.bin','tokenizer.json','vocabulary.txt'],
)
print(f'语音模型已准备：{args.target.resolve()}')
