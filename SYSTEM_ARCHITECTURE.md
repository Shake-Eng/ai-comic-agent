# 系统架构

## 分层

- **交互层**：`app.py`，负责 Streamlit 页面、状态展示和用户操作。
- **流程层**：`workflow_agent.py`，读取项目状态、识别阻塞点并决定下一任务。
- **能力层**：`ai_service.py`、`image_service.py`、`quality_service.py`、`tts_service.py`、`video_service.py`。
- **持久化层**：`project_service.py`，把分镜、文件路径、质检、配音和视频状态保存为 JSON。
- **工程化层**：`portfolio_agent.py`、`publish_agent.py`、Docker、CI 与发布前检查。
- **安全层**：`demo_guard.py`。公开仓库默认 `DEMO_MODE=true`，阻止产生费用的模型调用。

## 关键设计

1. 模型供应商通过环境变量解耦，便于替换图片、文本、视觉和语音模型。
2. 长耗时步骤拆成可恢复任务，避免一次失败导致整条流程重做。
3. 视觉质检保留原始评分，并支持人工复核；图片变化后旧验收自动失效。
4. 公开发布包不包含真实密钥、个人项目存档或生成素材。

完整 Mermaid 源码见 `architecture.mmd`。
