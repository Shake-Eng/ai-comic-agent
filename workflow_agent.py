"""AI漫剧流程导演 Agent（阶段6·第二版）

新增 Human-in-the-loop（人工验收）能力：
- 保留视觉模型原始不合格记录；
- 人工复核后可对指定镜头放行；
- 人工验收绑定当前图片指纹，图片变化后自动失效；
- 不会自动调用任何付费模型。
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_ARCHIVE_PATH = PROJECT_ROOT / "数据" / "当前项目.json"
DECISION_LOG_DIR = PROJECT_ROOT / "数据" / "流程导演记录"
MANUAL_APPROVAL_PATH = PROJECT_ROOT / "数据" / "人工验收记录.json"


@dataclass
class StageStatus:
    key: str
    name: str
    agent: str
    status: str
    completed: int
    total: int
    detail: str
    next_action: str = ""
    blockers: list[str] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        if self.total <= 0:
            return 1.0 if self.status == "已完成" else 0.0
        return max(0.0, min(1.0, self.completed / self.total))


@dataclass
class WorkflowReport:
    generated_at: str
    title: str
    overall_status: str
    progress_percent: int
    current_agent: str
    decision: str
    stages: list[StageStatus]
    blockers: list[str]
    completed_stage_count: int
    total_stage_count: int
    source: str
    pass_score: int
    model_failed_shots: list[int]
    manual_approved_shots: list[int]
    manual_review_candidates: list[int]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for index, stage in enumerate(self.stages):
            data["stages"][index]["ratio"] = stage.ratio
        return data


STATE_ALIASES: dict[str, tuple[str, ...]] = {
    "story": ("story", "story_input", "original_story", "input_story", "故事", "故事原文"),
    "result": ("ai_result", "result", "storyboard_result", "generated_storyboard", "分镜结果"),
    "character_references": (
        "character_reference_images", "character_references", "role_reference_images", "角色参考图"
    ),
    "images": ("generated_images", "shot_images", "images", "分镜图片"),
    "quality": (
        "quality_results", "quality_reports", "visual_quality_results", "qa_results",
        "image_quality_results", "generated_quality_results", "质检结果"
    ),
    "audios": ("generated_audios", "shot_audios", "audios", "配音"),
    "silent_video": ("generated_video_path", "silent_video_path", "video_path", "无声视频"),
    "voiced_video": (
        "generated_voiced_video_path", "voiced_video_path", "final_video_path", "有声视频"
    ),
}


def _as_plain_mapping(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _first_value(state: Mapping[str, Any], aliases: Iterable[str], default: Any = None) -> Any:
    for key in aliases:
        try:
            if key in state:
                value = state.get(key)
                if value is not None:
                    return value
        except Exception:
            continue
    return default


def _load_archive(path: Path = DEFAULT_ARCHIVE_PATH) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    if not isinstance(loaded, dict):
        return {}
    for wrapper_key in ("state", "session_state", "project_state", "data"):
        wrapped = loaded.get(wrapper_key)
        if isinstance(wrapped, dict) and any(
            key in wrapped for aliases in STATE_ALIASES.values() for key in aliases
        ):
            merged = dict(loaded)
            merged.update(wrapped)
            return merged
    return loaded


def merge_project_state(state: Mapping[str, Any]) -> tuple[dict[str, Any], str]:
    """优先采用当前页面内存，字段缺失时用本地存档补齐。"""
    current = _as_plain_mapping(state)
    archive = _load_archive()
    if not archive:
        return current, "当前页面会话"
    merged = dict(archive)
    for key, value in current.items():
        if value not in (None, "", [], {}):
            merged[key] = value
    return (merged, "当前页面会话 + 本地存档") if current else (merged, "本地存档")


def _path_exists(value: Any) -> bool:
    if not value:
        return False
    try:
        return Path(str(value)).is_file()
    except (TypeError, ValueError, OSError):
        return False


def _normalize_indexed_mapping(value: Any) -> dict[int, Any]:
    if not isinstance(value, Mapping):
        return {}
    normalized: dict[int, Any] = {}
    for raw_key, item in value.items():
        try:
            normalized[int(raw_key)] = item
        except (TypeError, ValueError):
            continue
    return normalized


def _valid_file_mapping(value: Any) -> dict[int, str]:
    return {
        key: str(item)
        for key, item in _normalize_indexed_mapping(value).items()
        if _path_exists(item)
    }


def _valid_reference_mapping(value: Any) -> dict[str, str]:
    if not isinstance(value, Mapping):
        return {}
    result: dict[str, str] = {}
    for key, item in value.items():
        name = str(key).strip()
        if name and _path_exists(item):
            result[name] = str(item)
    return result


def _shot_number(shot: Mapping[str, Any], fallback: int) -> int:
    for key in ("shot_number", "shot_id", "number", "镜头编号"):
        try:
            return int(shot.get(key))
        except (TypeError, ValueError):
            continue
    return fallback


def _shot_dialogue(shot: Mapping[str, Any]) -> str:
    for key in ("dialogue", "narration", "voice_text", "台词或旁白", "台词", "旁白"):
        value = shot.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text and text.lower() not in {"无", "none", "null", "n/a", "无台词"}:
            return text
    return ""


def _quality_score(record: Any) -> float | None:
    if not isinstance(record, Mapping):
        return None
    for key in ("total_score", "overall_score", "score", "综合评分", "总分"):
        try:
            return float(record.get(key))
        except (TypeError, ValueError):
            continue
    return None


def _quality_passed(record: Any, pass_score: int) -> bool:
    if not isinstance(record, Mapping):
        return False
    for key in ("passed", "is_passed", "pass", "合格"):
        value = record.get(key)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "yes", "passed", "pass", "合格", "通过"}:
                return True
            if normalized in {"false", "no", "failed", "fail", "不合格", "未通过"}:
                return False
    for key in ("status", "result", "处理建议", "结论"):
        value = str(record.get(key, "")).strip().lower()
        if any(token in value for token in ("不合格", "未通过", "重画", "failed", "fail")):
            return False
        if any(token in value for token in ("合格", "通过", "passed", "pass")):
            return True
    score = _quality_score(record)
    return score is not None and score >= pass_score


def _read_pass_score(state: Mapping[str, Any]) -> int:
    for value in (
        state.get("quality_pass_score"), state.get("vision_qa_pass_score"),
        os.getenv("VISION_QA_PASS_SCORE"), 75,
    ):
        try:
            return max(0, min(100, int(value)))
        except (TypeError, ValueError):
            continue
    return 75


def _stage_status(completed: int, total: int, blocked: bool = False) -> str:
    if blocked:
        return "受阻"
    if total <= 0:
        return "已完成"
    if completed >= total:
        return "已完成"
    if completed > 0:
        return "进行中"
    return "待处理"


def _find_quality_mapping(state: Mapping[str, Any]) -> dict[int, Any]:
    direct = _first_value(state, STATE_ALIASES["quality"], {})
    normalized = _normalize_indexed_mapping(direct)
    if normalized:
        return normalized
    result = _first_value(state, STATE_ALIASES["result"], {})
    shots = result.get("shots", []) if isinstance(result, Mapping) else []
    embedded: dict[int, Any] = {}
    for index, shot in enumerate(shots, start=1):
        if not isinstance(shot, Mapping):
            continue
        for key in ("quality", "quality_result", "qa_result", "质检"):
            if isinstance(shot.get(key), Mapping):
                embedded[_shot_number(shot, index)] = shot.get(key)
                break
    return embedded


def _image_fingerprint(path_value: Any) -> str:
    if not _path_exists(path_value):
        return ""
    path = Path(str(path_value))
    try:
        stat = path.stat()
        raw = f"{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}"
    except OSError:
        return ""
    return hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()


def _load_manual_approvals() -> dict[int, dict[str, Any]]:
    if not MANUAL_APPROVAL_PATH.exists():
        return {}
    try:
        data = json.loads(MANUAL_APPROVAL_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    raw = data.get("approvals", {}) if isinstance(data, Mapping) else {}
    result: dict[int, dict[str, Any]] = {}
    if isinstance(raw, Mapping):
        for key, value in raw.items():
            try:
                number = int(key)
            except (TypeError, ValueError):
                continue
            if isinstance(value, Mapping):
                result[number] = dict(value)
    return result


def _manual_approval_valid(number: int, images: Mapping[int, str], approvals: Mapping[int, Any]) -> bool:
    record = approvals.get(number)
    if not isinstance(record, Mapping) or not record.get("approved"):
        return False
    current_fingerprint = _image_fingerprint(images.get(number))
    return bool(current_fingerprint and current_fingerprint == record.get("image_fingerprint"))


def save_manual_approvals(
    shot_numbers: Iterable[int], images: Mapping[int, str], quality: Mapping[int, Any], reason: str
) -> Path:
    MANUAL_APPROVAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    existing = _load_manual_approvals()
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    cleaned_reason = reason.strip() or "人工复核后接受当前画面；保留原始模型质检结论。"
    for number in shot_numbers:
        number = int(number)
        fingerprint = _image_fingerprint(images.get(number))
        if not fingerprint:
            continue
        existing[number] = {
            "approved": True,
            "approved_at": now,
            "reason": cleaned_reason,
            "image_path": images.get(number, ""),
            "image_fingerprint": fingerprint,
            "original_score": _quality_score(quality.get(number)),
            "original_model_passed": _quality_passed(quality.get(number), 100),
        }
    payload = {"version": 1, "updated_at": now, "approvals": {str(k): v for k, v in existing.items()}}
    MANUAL_APPROVAL_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return MANUAL_APPROVAL_PATH


def revoke_manual_approvals(shot_numbers: Iterable[int]) -> Path:
    existing = _load_manual_approvals()
    for number in shot_numbers:
        existing.pop(int(number), None)
    MANUAL_APPROVAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "updated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "approvals": {str(k): v for k, v in existing.items()},
    }
    MANUAL_APPROVAL_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return MANUAL_APPROVAL_PATH


def analyze_workflow(state: Mapping[str, Any]) -> WorkflowReport:
    merged, source = merge_project_state(state)
    story = str(_first_value(merged, STATE_ALIASES["story"], "") or "").strip()
    result = _first_value(merged, STATE_ALIASES["result"], {})
    result = result if isinstance(result, Mapping) else {}
    title = str(result.get("title") or result.get("作品名称") or "未命名项目")
    shots_raw = result.get("shots", [])
    shots = [shot for shot in shots_raw if isinstance(shot, Mapping)] if isinstance(shots_raw, list) else []
    shot_numbers = [_shot_number(shot, index) for index, shot in enumerate(shots, start=1)]
    shot_count = len(shot_numbers)
    characters_raw = result.get("characters", [])
    characters = [item for item in characters_raw if isinstance(item, Mapping)] if isinstance(characters_raw, list) else []
    character_names = [
        str(character.get("name") or character.get("角色名称") or f"角色{index}").strip()
        for index, character in enumerate(characters, start=1)
    ]
    character_names = [name for name in character_names if name]

    references = _valid_reference_mapping(_first_value(merged, STATE_ALIASES["character_references"], {}))
    images = _valid_file_mapping(_first_value(merged, STATE_ALIASES["images"], {}))
    audios = _valid_file_mapping(_first_value(merged, STATE_ALIASES["audios"], {}))
    quality = _find_quality_mapping(merged)
    pass_score = _read_pass_score(merged)
    approvals = _load_manual_approvals()
    silent_video = _first_value(merged, STATE_ALIASES["silent_video"], "")
    voiced_video = _first_value(merged, STATE_ALIASES["voiced_video"], "")

    stages: list[StageStatus] = []

    storyboard_complete = bool(result and shot_count > 0)
    storyboard_blocked = not storyboard_complete and not story
    stages.append(StageStatus(
        key="storyboard", name="剧本与分镜", agent="编剧 Agent / 分镜导演 Agent",
        status=_stage_status(int(storyboard_complete), 1, storyboard_blocked),
        completed=int(storyboard_complete), total=1,
        detail=f"已生成 {shot_count} 个镜头。" if storyboard_complete else "尚未生成结构化分镜。",
        next_action="输入原创故事并生成AI分镜。",
        blockers=[] if not storyboard_blocked else ["尚未找到故事原文。"],
    ))

    ref_completed = sum(1 for name in character_names if name in references)
    ref_total = len(character_names)
    missing_refs = [name for name in character_names if name not in references]
    stages.append(StageStatus(
        key="character_memory", name="角色记忆", agent="角色记忆 Agent",
        status=_stage_status(ref_completed, ref_total, not storyboard_complete),
        completed=ref_completed, total=ref_total,
        detail="当前故事没有需要固定形象的角色。" if storyboard_complete and ref_total == 0 else f"参考图 {ref_completed}/{ref_total}。",
        next_action="为缺失角色准备参考图：" + "、".join(missing_refs) if missing_refs else "角色参考图已就绪。",
        blockers=[] if storyboard_complete else ["需要先完成分镜。"],
    ))

    image_completed = sum(1 for number in shot_numbers if number in images)
    missing_images = [number for number in shot_numbers if number not in images]
    stages.append(StageStatus(
        key="images", name="分镜画面", agent="视觉生成 Agent",
        status=_stage_status(image_completed, shot_count, not storyboard_complete),
        completed=image_completed, total=shot_count,
        detail=f"有效本地图片 {image_completed}/{shot_count}。",
        next_action="生成缺失镜头图片：" + "、".join(map(str, missing_images)) if missing_images else "全部分镜图片已生成。",
        blockers=[] if storyboard_complete else ["需要先完成分镜。"],
    ))

    quality_records = {number: quality[number] for number in shot_numbers if number in quality}
    model_failed = [number for number, record in quality_records.items() if not _quality_passed(record, pass_score)]
    manual_approved = [number for number in model_failed if _manual_approval_valid(number, images, approvals)]
    manual_candidates = [number for number in model_failed if number not in manual_approved]
    effective_passed = [
        number for number, record in quality_records.items()
        if _quality_passed(record, pass_score) or number in manual_approved
    ]
    qa_blocked = image_completed < shot_count or shot_count == 0
    missing_quality = [number for number in shot_numbers if number not in quality_records]
    if not qa_blocked and len(effective_passed) >= shot_count:
        qa_status = "已完成"
    elif not qa_blocked and manual_candidates:
        qa_status = "需修复"
    else:
        qa_status = _stage_status(len(effective_passed), shot_count, qa_blocked)
    if manual_candidates:
        qa_next = "重画，或人工复核后放行镜头：" + "、".join(map(str, manual_candidates))
    elif missing_quality:
        qa_next = "质检尚未检查的镜头：" + "、".join(map(str, missing_quality))
    else:
        qa_next = "视觉质检门禁已通过。"
    stages.append(StageStatus(
        key="quality", name="视觉质检闭环", agent="质量检查 Agent / 人工验收",
        status=qa_status, completed=len(effective_passed), total=shot_count,
        detail=(
            f"已质检 {len(quality_records)}/{shot_count}；模型不合格 {len(model_failed)} 个；"
            f"人工验收 {len(manual_approved)} 个；有效通过 {len(effective_passed)}/{shot_count}；合格线 {pass_score} 分。"
        ),
        next_action=qa_next,
        blockers=[] if not qa_blocked else ["需要先生成全部分镜图片。"],
    ))

    voiceable_numbers = [
        _shot_number(shot, index) for index, shot in enumerate(shots, start=1) if _shot_dialogue(shot)
    ]
    audio_completed = sum(1 for number in voiceable_numbers if number in audios)
    audio_total = len(voiceable_numbers)
    missing_audios = [number for number in voiceable_numbers if number not in audios]
    stages.append(StageStatus(
        key="audio", name="逐镜头配音", agent="音频 Agent",
        status=_stage_status(audio_completed, audio_total, not storyboard_complete),
        completed=audio_completed, total=audio_total,
        detail="当前分镜没有台词或旁白，无需配音。" if storyboard_complete and audio_total == 0 else f"有效本地配音 {audio_completed}/{audio_total}。",
        next_action="生成缺失配音：" + "、".join(map(str, missing_audios)) if missing_audios else "需要配音的镜头均已完成。",
        blockers=[] if storyboard_complete else ["需要先完成分镜。"],
    ))

    silent_complete = _path_exists(silent_video)
    silent_blocked = image_completed < shot_count or shot_count == 0
    stages.append(StageStatus(
        key="silent_video", name="无声视频合成", agent="剪辑 Agent",
        status=_stage_status(int(silent_complete), 1, silent_blocked),
        completed=int(silent_complete), total=1,
        detail="无声视频文件有效。" if silent_complete else "尚未找到有效无声视频文件。",
        next_action="使用全部分镜图片合成无声视频。",
        blockers=[] if not silent_blocked else ["需要先生成全部分镜图片。"],
    ))

    voiced_complete = _path_exists(voiced_video)
    voiced_blocked = not silent_complete or audio_completed < audio_total
    stages.append(StageStatus(
        key="voiced_video", name="最终有声成片", agent="剪辑 Agent",
        status=_stage_status(int(voiced_complete), 1, voiced_blocked),
        completed=int(voiced_complete), total=1,
        detail="最终有声视频文件有效。" if voiced_complete else "尚未找到有效最终成片。",
        next_action="合成配音与无声视频并导出最终MP4。",
        blockers=([] if not voiced_blocked else (
            (["无声视频尚未完成。"] if not silent_complete else [])
            + (["仍有镜头缺少配音。"] if audio_completed < audio_total else [])
        )),
    ))

    completed_stage_count = sum(1 for stage in stages if stage.status == "已完成")
    progress_percent = round(sum(stage.ratio for stage in stages) / len(stages) * 100)
    decision_stage = next(
        (stage for stage in stages if stage.status in {"需修复", "进行中", "待处理"} and not stage.blockers), None
    )
    if decision_stage is None:
        decision_stage = next((stage for stage in stages if stage.status == "受阻"), None)

    if completed_stage_count == len(stages):
        overall_status = "制作流程已完成"
        current_agent = "求职作品包装 Agent"
        decision = "制作闭环已完成。进入阶段7：生成 README、架构图、测试报告、简历描述和面试材料。"
    elif decision_stage is not None:
        overall_status = "流程执行中"
        current_agent = decision_stage.agent
        decision = decision_stage.next_action
    else:
        overall_status = "等待项目数据"
        current_agent = "流程导演 Agent"
        decision = "未能识别下一步，请检查项目存档字段。"

    blockers = [f"{stage.name}：{item}" for stage in stages for item in stage.blockers]
    return WorkflowReport(
        generated_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        title=title, overall_status=overall_status, progress_percent=progress_percent,
        current_agent=current_agent, decision=decision, stages=stages, blockers=blockers,
        completed_stage_count=completed_stage_count, total_stage_count=len(stages), source=source,
        pass_score=pass_score, model_failed_shots=model_failed,
        manual_approved_shots=manual_approved, manual_review_candidates=manual_candidates,
    )


def save_decision_log(report: WorkflowReport) -> Path:
    DECISION_LOG_DIR.mkdir(parents=True, exist_ok=True)
    output_path = DECISION_LOG_DIR / f"流程决策_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    output_path.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path


def _status_icon(status: str) -> str:
    return {"已完成": "✅", "进行中": "🟡", "待处理": "⚪", "受阻": "⛔", "需修复": "🛠️"}.get(status, "•")


def render_workflow_director_panel(state: Mapping[str, Any]) -> WorkflowReport:
    import streamlit as st

    report = analyze_workflow(state)
    merged, _ = merge_project_state(state)
    images = _valid_file_mapping(_first_value(merged, STATE_ALIASES["images"], {}))
    quality = _find_quality_mapping(merged)

    st.header("🧭 流程导演 Agent")
    st.caption(
        "阶段6第二版：状态规划 + Human-in-the-loop 人工验收。"
        "人工放行会保留原始模型不合格记录，并且不会调用付费模型。"
    )

    with st.container(border=True):
        col1, col2, col3 = st.columns(3)
        col1.metric("总进度", f"{report.progress_percent}%")
        col2.metric("完成阶段", f"{report.completed_stage_count}/{report.total_stage_count}")
        col3.metric("当前接管", report.current_agent)
        st.progress(report.progress_percent / 100)
        st.markdown(f"**Agent 决策：** {report.decision}")
        st.caption(f"状态来源：{report.source}｜项目：{report.title}")

    rows = [{
        "状态": f"{_status_icon(stage.status)} {stage.status}", "阶段": stage.name,
        "负责Agent": stage.agent,
        "完成度": f"{stage.completed}/{stage.total}" if stage.total > 0 else "无需处理",
        "检查结果": stage.detail, "下一动作": stage.next_action,
    } for stage in report.stages]
    st.dataframe(rows, use_container_width=True, hide_index=True)

    if report.manual_review_candidates:
        with st.expander("人工验收：处理模型反复不合格的镜头", expanded=True):
            st.warning(
                "只在你已经亲自查看画面并确认可接受时使用。人工验收不会修改模型原始分数，"
                "图片一旦重新生成，原人工验收会自动失效。"
            )
            selected = st.multiselect(
                "选择需要人工验收放行的镜头",
                options=report.manual_review_candidates,
                default=report.manual_review_candidates,
                key="workflow_manual_approval_selection",
            )
            reason = st.text_input(
                "验收说明",
                value="当前绘图模型能力有限；已人工复核画面可用于本次项目，后续将替换绘图模型。",
                key="workflow_manual_approval_reason",
            )
            if st.button("确认人工验收并继续", type="primary", use_container_width=True):
                if not selected:
                    st.warning("请至少选择一个镜头。")
                else:
                    try:
                        saved = save_manual_approvals(selected, images, quality, reason)
                    except OSError as error:
                        st.error(f"保存失败：{error}")
                    else:
                        st.success(f"人工验收记录已保存：{saved}")
                        st.rerun()

    if report.manual_approved_shots:
        with st.expander("查看或撤销人工验收记录"):
            st.info("已人工验收镜头：" + "、".join(map(str, report.manual_approved_shots)))
            revoke = st.multiselect(
                "选择要撤销的镜头", options=report.manual_approved_shots,
                key="workflow_manual_revoke_selection",
            )
            if st.button("撤销所选人工验收", use_container_width=True):
                if revoke:
                    revoke_manual_approvals(revoke)
                    st.rerun()
                else:
                    st.warning("请先选择镜头。")

    if report.blockers:
        with st.expander("查看阻塞原因", expanded=True):
            for blocker in report.blockers:
                st.warning(blocker)

    b1, b2 = st.columns(2)
    with b1:
        if st.button("重新分析当前项目", use_container_width=True):
            st.rerun()
    with b2:
        if st.button("保存本次Agent决策记录", use_container_width=True):
            try:
                saved = save_decision_log(report)
            except OSError as error:
                st.error(f"保存失败：{error}")
            else:
                st.success(f"已保存：{saved}")

    if report.completed_stage_count == report.total_stage_count:
        st.success("七个制作阶段已闭环，可以进入下方的‘求职作品包装 Agent’。")

    with st.expander("查看机器可读状态 JSON"):
        st.json(report.to_dict())
    return report


分析项目流程 = analyze_workflow
保存流程决策记录 = save_decision_log
渲染流程导演面板 = render_workflow_director_panel
读取项目状态 = merge_project_state
