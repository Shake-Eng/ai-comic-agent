"""AI漫剧求职作品包装 Agent（阶段7·第一版）。

读取本地项目状态和代码结构，生成不含密钥的求职作品材料。
只使用 Python 标准库，不会调用任何模型。
"""

from __future__ import annotations

import ast
import json
import os
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from workflow_agent import STATE_ALIASES, WorkflowReport, 读取项目状态


PROJECT_ROOT = Path(__file__).resolve().parent
PORTFOLIO_DIR = PROJECT_ROOT / "求职作品"
PORTFOLIO_ZIP = PORTFOLIO_DIR / "AI漫剧求职作品材料.zip"
SKIP_DIRS = {".venv", "venv", "__pycache__", ".git", "输出", "素材", "数据", "求职作品"}


def _first_value(state: Mapping[str, Any], aliases: tuple[str, ...], default: Any = None) -> Any:
    for key in aliases:
        try:
            if key in state and state.get(key) is not None:
                return state.get(key)
        except Exception:
            continue
    return default


def _safe_env_keys() -> list[str]:
    path = PROJECT_ROOT / ".env"
    if not path.exists():
        return []
    keys: list[str] = []
    try:
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            match = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
            if match:
                keys.append(match.group(1))
    except OSError:
        return []
    return sorted(set(keys))


def _python_files() -> list[Path]:
    files: list[Path] = []
    for path in PROJECT_ROOT.rglob("*.py"):
        if any(part in SKIP_DIRS for part in path.relative_to(PROJECT_ROOT).parts):
            continue
        files.append(path)
    return sorted(files)


def _analyze_python_file(path: Path) -> dict[str, Any]:
    rel = str(path.relative_to(PROJECT_ROOT))
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
    except (OSError, UnicodeDecodeError, SyntaxError) as error:
        return {"file": rel, "error": str(error), "functions": [], "classes": [], "imports": []}
    functions = [node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    classes = [node.name for node in tree.body if isinstance(node, ast.ClassDef)]
    imports: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)
    return {
        "file": rel,
        "lines": len(source.splitlines()),
        "functions": functions,
        "classes": classes,
        "imports": sorted(set(imports)),
    }


def _project_stats(state: Mapping[str, Any], report: WorkflowReport) -> dict[str, Any]:
    result = _first_value(state, STATE_ALIASES["result"], {})
    result = result if isinstance(result, Mapping) else {}
    shots = result.get("shots", []) if isinstance(result.get("shots", []), list) else []
    characters = result.get("characters", []) if isinstance(result.get("characters", []), list) else []
    quality_stage = next((s for s in report.stages if s.key == "quality"), None)
    return {
        "title": report.title,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "shot_count": len(shots),
        "character_count": len(characters),
        "progress_percent": report.progress_percent,
        "completed_stages": f"{report.completed_stage_count}/{report.total_stage_count}",
        "quality_pass_score": report.pass_score,
        "model_failed_shots": report.model_failed_shots,
        "manual_approved_shots": report.manual_approved_shots,
        "quality_detail": quality_stage.detail if quality_stage else "",
        "env_keys": _safe_env_keys(),
        "code_files": [_analyze_python_file(path) for path in _python_files()],
    }


def _architecture_mermaid() -> str:
    return """flowchart TD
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
"""


def _readme(stats: Mapping[str, Any]) -> str:
    env_text = "、".join(f"`{key}`" for key in stats["env_keys"]) or "以项目 `.env` 为准"
    return f"""# AI漫剧创作智能体

> 输入原创故事，自动完成结构化分镜、角色记忆、漫画画面、视觉质检、配音、视频合成与流程决策。

## 当前作品

- 项目名称：{stats['title']}
- 分镜数量：{stats['shot_count']}
- 角色数量：{stats['character_count']}
- 制作进度：{stats['progress_percent']}%（{stats['completed_stages']}）
- 视觉质检：{stats['quality_detail']}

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
{_architecture_mermaid()}```

## 本地运行

```powershell
D:
cd "<PROJECT_DIR>"
.\\.venv\\Scripts\\python.exe -m streamlit run app.py
```

## 配置

项目从 `.env` 读取密钥和模型配置。当前检测到的配置字段名称：{env_text}。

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
"""


def _architecture_doc(stats: Mapping[str, Any]) -> str:
    return f"""# 系统架构说明

## 1. 项目目标

构建一个从原创故事到有声漫画短片的可恢复、多 Agent 协作流水线。系统不仅生成内容，还记录状态、执行质量门禁，并允许人工介入。

## 2. Agent 分工

| Agent | 职责 |
|---|---|
| 编剧 Agent | 剧情分析、角色提取、结构化剧本 |
| 分镜导演 Agent | 镜头拆分、景别、动作、情绪和时长 |
| 角色记忆 Agent | 固定人物外貌、服装和参考图 |
| 视觉生成 Agent | 生成分镜图片并复用角色参考 |
| 质量检查 Agent | 多维评分、问题定位、修复提示词 |
| 音频 Agent | 台词清理、逐镜头 TTS |
| 剪辑 Agent | 字幕、配音、转场和 MP4 合成 |
| 流程导演 Agent | 读取状态、判断下一步、识别阻塞和保存决策 |
| 求职作品包装 Agent | 自动生成 README、架构图和测试材料 |

## 3. 状态与恢复

- 主状态文件：`数据/当前项目.json`
- 流程决策：`数据/流程导演记录/`
- 人工验收：`数据/人工验收记录.json`
- 人工验收绑定图片的路径、大小和修改时间指纹；图片变化后自动失效。

## 4. 架构图

```mermaid
{_architecture_mermaid()}```

## 5. 当前规模

- 分镜：{stats['shot_count']}
- 角色：{stats['character_count']}
- Python 模块：{len(stats['code_files'])}
- 完成阶段：{stats['completed_stages']}
"""


def _test_report(stats: Mapping[str, Any], report: WorkflowReport) -> str:
    rows = "\n".join(
        f"| {s.name} | {s.status} | {s.completed}/{s.total} | {s.detail} |" for s in report.stages
    )
    failed = "、".join(map(str, stats["model_failed_shots"])) or "无"
    manual = "、".join(map(str, stats["manual_approved_shots"])) or "无"
    return f"""# 测试与质量报告

生成时间：{stats['generated_at']}

## 流程验收

| 阶段 | 状态 | 完成度 | 结果 |
|---|---:|---:|---|
{rows}

## 视觉质量

- 合格线：{stats['quality_pass_score']} 分
- 模型原始不合格镜头：{failed}
- 人工复核放行镜头：{manual}
- 处理原则：人工验收不覆盖原始模型结果；图片变化后人工验收自动失效。

## 已验证场景

- 浏览器刷新后项目状态恢复
- Streamlit 重启后本地存档恢复
- 角色参考图、分镜图片、配音和视频路径有效性检查
- 视觉质检结果进入流程门禁
- 模型不稳定时可由人工复核接管
- 最终有声视频文件存在性验证

## 待补自动化测试

- 服务层单元测试与模型响应 Mock
- 无效 JSON、超时、限流和网络中断测试
- 图片模型 A/B 评测
- 不同角色数量与分镜数量的压力测试
- Docker 环境复现测试
"""


def _resume_doc(stats: Mapping[str, Any]) -> str:
    return f"""# 简历项目描述

## 项目名称

AI漫剧创作智能体｜Python、Streamlit、多模态 API、TTS、视频合成

## 简历三点版

- 独立开发端到端 AI 漫剧创作应用，将原创故事自动转换为结构化分镜、角色参考图、漫画画面、逐镜头配音及最终 MP4，当前作品包含 {stats['shot_count']} 个镜头、{stats['character_count']} 个角色。
- 设计视觉质量检查闭环，从剧情匹配、角色一致性、构图、技术质量和文字水印等维度评分，并通过修复提示词与 Human-in-the-loop 人工验收处理模型不稳定问题。
- 实现项目状态持久化和流程导演 Agent，自动识别任务进度、阻塞点与下一执行 Agent，支持浏览器刷新和服务重启后的任务恢复。

## 一句话版

开发了一个可恢复、可质检、可人工介入的多 Agent AI 漫剧生成系统，实现从故事输入到有声视频输出的完整闭环。

## 60 秒项目介绍

这个项目解决的是 AI 内容生成工具“只能单次生成、无法稳定完成长流程”的问题。我把漫剧制作拆成编剧、分镜、角色记忆、视觉生成、质量检查、音频和剪辑等 Agent，并用本地存档保存每一步状态。视觉模型会对每张图片进行多维评分；遇到绘图模型反复失败时，系统保留原始评分，同时允许人工复核放行，而且图片变化后验收会自动失效。最终系统可以从原创故事生成完整有声 MP4，并输出机器可读的流程决策和测试材料。
"""


def _interview_doc(stats: Mapping[str, Any]) -> str:
    return f"""# 项目面试问答

## 1. 为什么不直接写一条从头跑到尾的脚本？

图片、配音和视频任务耗时长且可能失败。一条脚本失败后往往需要全部重跑，成本高。因此系统把流程拆成独立阶段，并把状态保存到本地，使任务可以从断点继续。

## 2. 这是真正的 Agent，还是普通工作流？

早期版本是固定流水线；阶段6增加流程导演 Agent，由它读取当前状态、识别阻塞、选择下一负责 Agent，并保存决策记录。当前仍采用可控状态机，而不是让大模型自由执行所有操作，目的是降低成本和不可预测性。

## 3. 如何保证角色一致性？

系统为角色建立固定档案和参考图，生成每个镜头时注入相同的人物外貌、服装和参考图。视觉质检再检查角色是否偏离设定。

## 4. 为什么有人工验收？

视觉模型和图片模型都可能误判。人工验收是 Human-in-the-loop 安全阀：不篡改模型原始分数，只记录人工复核结论；图片重新生成后，旧验收因指纹变化自动失效。

## 5. 当前最大的技术问题是什么？

绘图模型在复杂肢体、多人互动和角色一致性方面仍不稳定。当前用质量门禁、重画提示词和人工复核控制风险，后续将进行多模型 A/B 测试。

## 6. 如何防止 API 密钥泄露？

密钥只放在本地 `.env`，代码和求职材料只记录环境变量名称，不读取或导出真实值。Git 仓库应忽略 `.env`。

## 7. 项目如何恢复状态？

系统将分镜、参考图、图片、质检、配音和视频路径保存到 `数据/当前项目.json`。启动页面时合并 Session State 与本地存档，文件路径还会再次验证是否真实存在。

## 8. 项目当前数据规模？

当前作品包含 {stats['shot_count']} 个镜头、{stats['character_count']} 个角色，完成度为 {stats['completed_stages']}。

## 9. 下一步如何提升？

增加图片模型适配器和 A/B 评测、服务层单元测试、任务重试策略、Docker 部署、在线演示以及更完整的成本/延迟监控。
"""


def _source_inventory(stats: Mapping[str, Any]) -> str:
    sections = ["# 源代码结构扫描", "", f"共扫描 {len(stats['code_files'])} 个 Python 文件。", ""]
    for item in stats["code_files"]:
        sections.append(f"## `{item['file']}`")
        if item.get("error"):
            sections.append(f"- 扫描错误：{item['error']}")
        else:
            sections.append(f"- 代码行数：{item.get('lines', 0)}")
            sections.append("- 类：" + ("、".join(f"`{x}`" for x in item.get("classes", [])) or "无"))
            sections.append("- 顶层函数：" + ("、".join(f"`{x}`" for x in item.get("functions", [])) or "无"))
            sections.append("- 依赖模块：" + ("、".join(f"`{x}`" for x in item.get("imports", [])) or "无"))
        sections.append("")
    return "\n".join(sections)


def generate_portfolio_materials(state: Mapping[str, Any], report: WorkflowReport) -> tuple[Path, list[Path]]:
    merged, _ = 读取项目状态(state)
    stats = _project_stats(merged, report)
    PORTFOLIO_DIR.mkdir(parents=True, exist_ok=True)
    documents = {
        "README.md": _readme(stats),
        "SYSTEM_ARCHITECTURE.md": _architecture_doc(stats),
        "architecture.mmd": _architecture_mermaid(),
        "TEST_REPORT.md": _test_report(stats, report),
        "RESUME_PROJECT_DESCRIPTION.md": _resume_doc(stats),
        "INTERVIEW_QA.md": _interview_doc(stats),
        "SOURCE_CODE_INVENTORY.md": _source_inventory(stats),
        "PROJECT_MANIFEST.json": json.dumps(stats, ensure_ascii=False, indent=2),
    }
    paths: list[Path] = []
    for name, content in documents.items():
        path = PORTFOLIO_DIR / name
        path.write_text(content, encoding="utf-8")
        paths.append(path)

    if PORTFOLIO_ZIP.exists():
        PORTFOLIO_ZIP.unlink()
    with zipfile.ZipFile(PORTFOLIO_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in paths:
            archive.write(path, arcname=path.name)
    return PORTFOLIO_ZIP, paths


def render_portfolio_panel(state: Mapping[str, Any], report: WorkflowReport) -> None:
    import streamlit as st

    st.header("💼 求职作品包装 Agent")
    st.caption("阶段7第一步：扫描当前项目，生成 README、架构图、测试报告、简历描述和面试材料；不会调用模型。")

    ready = report.completed_stage_count == report.total_stage_count
    if not ready:
        st.info("制作流程尚未达到 7/7。先在上方完成缺失步骤，或对已人工确认可用的模型不合格镜头执行人工验收。")
        return

    st.success("当前制作流程已闭环，可以生成求职作品材料。")
    if st.button("生成/更新求职作品材料", type="primary", use_container_width=True):
        try:
            zip_path, paths = generate_portfolio_materials(state, report)
        except (OSError, SyntaxError, ValueError) as error:
            st.error(f"生成失败：{error}")
        else:
            st.success(f"已生成 {len(paths)} 份材料：{zip_path.parent}")

    if PORTFOLIO_ZIP.exists():
        st.caption(f"本地材料目录：{PORTFOLIO_DIR}")
        st.download_button(
            "下载求职作品材料 ZIP",
            data=PORTFOLIO_ZIP.read_bytes(),
            file_name=PORTFOLIO_ZIP.name,
            mime="application/zip",
            use_container_width=True,
        )
        with st.expander("查看已生成文件"):
            for path in sorted(PORTFOLIO_DIR.iterdir()):
                if path.is_file():
                    st.write(f"- {path.name}")


渲染求职作品面板 = render_portfolio_panel
生成求职作品材料 = generate_portfolio_materials
