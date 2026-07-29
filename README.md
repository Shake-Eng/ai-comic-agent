# AI漫剧创作智能体

[![Python CI](https://github.com/Shake-Eng/ai-comic-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Shake-Eng/ai-comic-agent/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Shake-Eng/ai-comic-agent)](https://github.com/Shake-Eng/ai-comic-agent/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.14-blue)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-Live%20Demo-red)](https://ai-comic-agent-demo.streamlit.app)
## 在线演示

[🚀 打开 Streamlit 在线演示](https://ai-comic-agent-demo.streamlit.app)

> 公开版本默认启用安全演示模式，不包含真实 API Key，
> 所有可能产生模型费用的操作均已禁用。

## 项目状态

- ✅ GitHub Actions：Python 3.12 / 3.14 检查通过
- ✅ Streamlit Community Cloud：部署完成
- ✅ Release：v1.0.0
- ✅ 敏感信息扫描：通过

## 当前作品

- 项目名称：末班车的十年回信
- 分镜数量：6
- 角色数量：2
- 制作进度：100%（7/7）
- 视觉质检：已质检 6/6；模型不合格 1 个；人工验收 1 个；有效通过 6/6；合格线 75 分。

## 核心能力

1. **结构化内容生成**：把故事转换为可编辑的角色档案和镜头 JSON。
2. **角色一致性**：每个镜头自动引用角色参考图，降低变脸与换装。
3. **多模态生成**：组合文本模型、图片模型、TTS 与本地视频合成。
4. **视觉质量闭环**：自动检查剧情匹配、角色一致、构图、技术质量及文字水印。
5. **Human-in-the-loop**：保留模型原始结论，允许人工复核放行；图片变化后验收自动失效。
6. **流程导演 Agent**：读取项目存档，识别下一任务、阻塞点和负责 Agent。
7. **项目持久化**：刷新页面或重启后，从 `数据/当前项目.json` 恢复任务状态。

## 系统工作流

```mermaid
flowchart TD
    U[用户输入原创故事] --> W[编剧 Agent]
    W --> S[分镜导演 Agent]
    S --> C[角色记忆 Agent]
    C --> I[视觉生成 Agent]
    I --> Q[质量检查 Agent]
    Q -->|未通过| H{人工复核 / 重画}
    H -->|重画| I
    H -->|人工验收| A[音频 Agent]
    Q -->|通过| A
    A --> V[剪辑 Agent]
    V --> O[最终 MP4]
    P[(当前项目.json)] <--> D[流程导演 Agent]
    D --> W
    D --> C
    D --> I
    D --> Q
    D --> A
    D --> V
```

## 公开演示安全模式

公开仓库默认 `DEMO_MODE=true`。页面和工作流可正常浏览，但文本、图片、质检与配音等可能产生费用的模型调用会在服务层被阻止。仅在自己的本地环境配置个人密钥后，才将其改为 `false`。

## 本地运行

```powershell
D:
cd "<PROJECT_DIR>"
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## 配置

项目从 `.env` 读取密钥和模型配置。当前检测到的配置字段名称：`AI_API_KEY`、`AI_BASE_URL`、`AI_MODEL`、`CHARACTER_IMAGE_MODEL`、`DASHSCOPE_API_KEY`、`DASHSCOPE_BASE_URL`、`IMAGE_MODEL`、`IMAGE_PROVIDER`、`REFERENCE_IMAGE_MODEL`、`REFERENCE_IMAGE_SIZE`、`TTS_MODEL`、`TTS_PROVIDER`、`TTS_VOICE`、`VISION_QA_MODEL`、`VISION_QA_PASS_SCORE`。

> 仓库中只提交 `.env.example`，不要提交真实 `.env`、密钥、生成素材或个人数据。

## 工程亮点

- 使用 Python + Streamlit 构建完整交互式 AI 应用。
- 对模型输出进行 JSON 结构化、字段校验与异常处理。
- 将图片、音频、视频等长耗时任务拆成可恢复步骤。
- 通过本地文件存档实现状态恢复和流程追踪。
- 使用视觉模型评分与人工验收构成可审核的质量门禁。
- 使用 FFmpeg/MoviePy 类本地剪辑能力合成最终视频。

## 已知限制与后续计划

- 当前绘图模型在部分镜头上的质量不稳定；本项目已通过模型解耦和人工验收保留替换空间。
- 下一步将更换或增加图片模型，对比生成质量、成本、速度和角色一致性。
- 后续补充 Docker 部署、在线演示、自动化测试和多模型评测数据。

## 材料索引

- `SYSTEM_ARCHITECTURE.md`：系统架构与模块说明
- `architecture.mmd`：可渲染的 Mermaid 架构图
- `TEST_REPORT.md`：当前作品测试与质检结果
- `RESUME_PROJECT_DESCRIPTION.md`：简历项目描述与口述版
- `INTERVIEW_QA.md`：项目面试问答
- `SOURCE_CODE_INVENTORY.md`：自动扫描的代码结构
- `PROJECT_MANIFEST.json`：机器可读项目摘要
- `STAGE9_GITHUB_AND_DEPLOY.md`：GitHub Desktop 与 Streamlit 部署步骤

## Public Repository

本仓库是经过脱敏的工程版本，不包含真实 `.env`、项目存档、生成素材或视频。配置方法见 `.env.example`，部署方法见 `DEPLOYMENT.md`。

```powershell
python scripts/preflight_check.py
python -m streamlit run app.py
```

> 模型能力与供应商通过配置解耦。当前绘图模型的局限已记录在测试材料中，后续可替换模型并进行 A/B 评测。
