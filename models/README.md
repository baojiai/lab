# YOLO 显示区域定位权重

`balance_display.onnx` 是系统当前使用的 YOLOv5 显示数字区域定位模型，已随源码提交。正常 `git clone` 或 `git pull` 会取得完整文件，无需 Git LFS。后端启动时会自动发现该模型。

该模型负责定位，示值读取由 OCR 完成。源训练包 `yolov5_results.rar` 和语音模型 `faster-whisper-small` 仍通过完整开发交接包提供，未纳入 Git。

文件 SHA-256 见 `balance_display.sha256`，可在 PowerShell 中检查：

```powershell
Get-FileHash .\models\balance_display.onnx -Algorithm SHA256
```
