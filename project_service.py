import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping


PROJECT_STATE_KEYS = [
    "ai_result",
    "generated_images",
    "generated_image_meta",
    "image_quality_results",
    "character_reference_images",
    "character_reference_meta",
    "generated_video_path",
    "generated_video_meta",
    "generated_audios",
    "generated_audio_meta",
    "generated_voiced_video_path",
    "generated_voiced_video_meta",
    "current_story",
    "current_style",
]

INTEGER_KEY_DICTS = {
    "generated_images",
    "generated_image_meta",
    "image_quality_results",
    "generated_audios",
    "generated_audio_meta",
}



def 获取项目根目录() -> Path:
    """返回当前项目根目录。"""

    return Path(__file__).resolve().parent



def 获取项目存档路径() -> Path:
    """返回当前项目自动存档文件路径。"""

    data_dir = 获取项目根目录() / "数据"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "当前项目.json"



def _转换为可保存数据(value: Any) -> Any:
    """递归转换少量JSON不认识的对象。"""

    if isinstance(value, Path):
        return str(value)

    if isinstance(value, Mapping):
        return {
            str(key): _转换为可保存数据(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple, set)):
        return [_转换为可保存数据(item) for item in value]

    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    return str(value)



def _恢复整数键字典(value: Any) -> dict[int, Any]:
    """把JSON中的字符串镜头编号恢复为整数。"""

    if not isinstance(value, dict):
        return {}

    restored: dict[int, Any] = {}

    for key, item in value.items():
        try:
            restored[int(key)] = item
        except (TypeError, ValueError):
            continue

    return restored



def _仅保留存在的文件记录(path_map: Any) -> dict[Any, str]:
    """移除已经不存在的本地文件路径。"""

    if not isinstance(path_map, dict):
        return {}

    cleaned: dict[Any, str] = {}

    for key, path_value in path_map.items():
        path_text = str(path_value or "").strip()

        if path_text and os.path.exists(path_text):
            cleaned[key] = path_text

    return cleaned



def 构建项目存档(session_state: Mapping[str, Any]) -> dict[str, Any]:
    """从Streamlit状态中提取需要长期保存的项目数据。"""

    project_data = {
        key: _转换为可保存数据(session_state.get(key))
        for key in PROJECT_STATE_KEYS
    }

    return {
        "version": 1,
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "project": project_data,
    }



def 保存当前项目(session_state: Mapping[str, Any]) -> Path:
    """
    将当前项目状态写入磁盘。

    先写临时文件再替换正式文件，避免程序中途退出时损坏存档。
    """

    save_path = 获取项目存档路径()
    temp_path = save_path.with_suffix(".json.tmp")
    payload = 构建项目存档(session_state)

    temp_path.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    temp_path.replace(save_path)
    return save_path



def 加载当前项目() -> dict[str, Any] | None:
    """从磁盘读取项目状态，并修复JSON键类型和失效文件路径。"""

    save_path = 获取项目存档路径()

    if not save_path.exists():
        return None

    try:
        payload = json.loads(
            save_path.read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError):
        return None

    project = payload.get("project")

    if not isinstance(project, dict):
        return None

    restored: dict[str, Any] = {}

    for key in PROJECT_STATE_KEYS:
        value = project.get(key)

        if key in INTEGER_KEY_DICTS:
            value = _恢复整数键字典(value)

        restored[key] = value

    # 只恢复仍存在的本地文件，避免页面显示不存在的旧路径。
    restored["generated_images"] = _仅保留存在的文件记录(
        restored.get("generated_images")
    )
    restored["generated_audios"] = _仅保留存在的文件记录(
        restored.get("generated_audios")
    )
    restored["character_reference_images"] = _仅保留存在的文件记录(
        restored.get("character_reference_images")
    )

    video_path = str(restored.get("generated_video_path") or "")
    restored["generated_video_path"] = (
        video_path if video_path and os.path.exists(video_path) else ""
    )

    voiced_video_path = str(
        restored.get("generated_voiced_video_path") or ""
    )
    restored["generated_voiced_video_path"] = (
        voiced_video_path
        if voiced_video_path and os.path.exists(voiced_video_path)
        else ""
    )

    # 清理没有对应文件的元数据。
    restored["generated_image_meta"] = {
        key: value
        for key, value in (
            restored.get("generated_image_meta") or {}
        ).items()
        if key in restored["generated_images"]
    }
    restored["generated_audio_meta"] = {
        key: value
        for key, value in (
            restored.get("generated_audio_meta") or {}
        ).items()
        if key in restored["generated_audios"]
    }
    restored["character_reference_meta"] = {
        key: value
        for key, value in (
            restored.get("character_reference_meta") or {}
        ).items()
        if key in restored["character_reference_images"]
    }

    if not restored["generated_video_path"]:
        restored["generated_video_meta"] = {}

    if not restored["generated_voiced_video_path"]:
        restored["generated_voiced_video_meta"] = {}

    return restored



def 删除当前项目存档() -> None:
    """删除当前项目自动存档，不删除已经生成的图片、音频和视频。"""

    save_path = 获取项目存档路径()

    try:
        save_path.unlink(missing_ok=True)
    except OSError as error:
        raise RuntimeError(
            f"无法删除项目存档：{error}"
        ) from error
