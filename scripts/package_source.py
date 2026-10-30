"""准备可公开发布的源码快照；不打包客户素材、业务数据或本机凭据。"""
from pathlib import Path
import argparse
import shutil
import zipfile

root=Path(__file__).resolve().parent.parent
parser=argparse.ArgumentParser(description='准备GitHub发布源码')
parser.add_argument('--destination',type=Path,default=root/'tmp'/'github-publish-lab')
args=parser.parse_args();target=args.destination.resolve()
if not target.is_relative_to(root/'tmp'):raise ValueError('发布暂存目录须位于项目tmp目录中')
target.mkdir(parents=True,exist_ok=True)
selected=['.gitignore','.gitattributes','README.md','requirements.txt','requirements-lock.txt','requirements-speech.txt','setup.ps1','start.ps1']
paths=[root/x for x in selected]
for folder in ('backend','frontend','docs','scripts','tests'):
    for p in (root/folder).rglob('*'):
        if not p.is_file() or '__pycache__' in p.parts:continue
        if p.name.endswith('_live.py') or p.name=='retry_ocr.py':continue
        paths.append(p)
for p in paths:
    dest=target/p.relative_to(root);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest)
zip_path=root/'tmp'/'lab-source.zip'
with zipfile.ZipFile(zip_path,'w',zipfile.ZIP_DEFLATED) as out:
    for p in paths:out.write(p,p.relative_to(root).as_posix())
print(f'已整理{len(paths)}个文件：{target}')
print(f'源码压缩包：{zip_path}（{zip_path.stat().st_size}字节）')
