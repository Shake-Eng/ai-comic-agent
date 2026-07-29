import base64
import io
import json
import mimetypes
import os
import re
from pathlib import Path

import requests
from dotenv import load_dotenv
from PIL import Image

from demo_guard import ensure_paid_calls_allowed


load_dotenv()


def 读取质检配置():
    """读取阿里云百炼视觉质检模型配置。"""

    api_key = os.getenv("DASHSCOPE_API_KEY", "").strip()
    base_url = os.getenv(
        "DASHSCOPE_BASE_URL",
        "https://dashscope.aliyuncs.com/api/v1",
    ).strip().rstrip("/")
    model_name = os.getenv(
        "VISION_QA_MODEL",
        "qwen3.7-flash",
    ).strip()

    try:
        pass_score = int(
            os.getenv("VISION_QA_PASS_SCORE", "75").strip()
        )
    except ValueError:
        pass_score = 75

    pass_score = max(1, min(pass_score, 100))

    if not api_key:
        raise RuntimeError(
            "没有读取到 DASHSCOPE_API_KEY。\n"
            "视觉质检继续使用你现有的阿里云百炼密钥。"
        )

    return {
        "api_key": api_key,
        "base_url": base_url,
        "model_name": model_name,
        "pass_score": pass_score,
    }


def 图片转压缩DataURL(image_path, max_side=1024):
    """
    将本地图片压缩后转成 Data URL。
    质检不需要原始超高分辨率，压缩可降低视觉 Token 消耗。
    """

    path = Path(image_path)

    if not path.exists():
        raise RuntimeError(f"质检图片不存在：{path}")

    try:
        image = Image.open(path).convert("RGB")
    except Exception as error:
        raise RuntimeError(
            f"无法读取质检图片：{path}"
        ) from error

    image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)

    buffer = io.BytesIO()
    image.save(
        buffer,
        format="JPEG",
        quality=86,
        optimize=True,
    )

    encoded = base64.b64encode(
        buffer.getvalue()
    ).decode("utf-8")

    return f"data:image/jpeg;base64,{encoded}"


def 提取JSON(model_text):
    """从视觉模型回复中提取 JSON。"""

    if not model_text:
        raise RuntimeError("视觉质检模型没有返回内容。")

    text = str(model_text).strip()
    text = re.sub(
        r"^```(?:json)?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\s*```$", "", text)

    start = text.find("{")
    end = text.rfind("}")

    if start == -1 or end == -1 or end <= start:
        raise RuntimeError(
            "视觉质检模型没有返回可识别的 JSON。\n"
            f"模型原始回复：\n{text}"
        )

    json_text = text[start:end + 1]

    try:
        return json.loads(json_text)
    except json.JSONDecodeError as error:
        raise RuntimeError(
            "视觉质检模型返回的 JSON 格式不正确。\n"
            f"错误位置：第 {error.lineno} 行，第 {error.colno} 列。\n"
            f"模型原始回复：\n{text}"
        ) from error


def 限制分数(value, default=0):
    """将模型返回的分数限制到 0 至 100。"""

    try:
        score = int(round(float(value)))
    except (TypeError, ValueError):
        score = default

    return max(0, min(score, 100))


def 整理字符串列表(value):
    """把模型返回的字符串或列表统一成字符串列表。"""

    if isinstance(value, list):
        return [
            str(item).strip()
            for item in value
            if str(item).strip()
        ]

    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        return [
            item.strip()
            for item in re.split(r"[\n；;]+", text)
            if item.strip()
        ]

    return []


def 整理质检结果(result, pass_score, model_name):
    """校验并补齐质检结果字段。"""

    if not isinstance(result, dict):
        raise RuntimeError("视觉质检结果不是字典结构。")

    total_score = 限制分数(
        result.get("total_score", 0)
    )

    dimensions = result.get("dimensions", {})
    if not isinstance(dimensions, dict):
        dimensions = {}

    cleaned_dimensions = {
        "story_match": 限制分数(
            dimensions.get("story_match", 0)
        ),
        "character_consistency": 限制分数(
            dimensions.get("character_consistency", 0)
        ),
        "composition_style": 限制分数(
            dimensions.get("composition_style", 0)
        ),
        "technical_quality": 限制分数(
            dimensions.get("technical_quality", 0)
        ),
        "text_watermark": 限制分数(
            dimensions.get("text_watermark", 0)
        ),
    }

    recommendation = str(
        result.get("recommendation", "")
    ).strip()

    if total_score >= pass_score:
        passed = True
        if recommendation not in {"保留", "可以保留"}:
            recommendation = "保留"
    elif total_score >= max(60, pass_score - 15):
        passed = False
        if not recommendation:
            recommendation = "建议重画"
    else:
        passed = False
        if not recommendation:
            recommendation = "必须重画"

    improvement_prompt = str(
        result.get("improvement_prompt", "")
    ).strip()

    if not improvement_prompt:
        improvement_prompt = (
            "保持原剧情、角色身份和画面风格不变，"
            "修复质检指出的问题，提高人物一致性、构图完整性和画面清晰度，"
            "禁止出现乱码、字幕、水印和多余文字。"
        )

    return {
        "total_score": total_score,
        "passed": passed,
        "pass_score": pass_score,
        "recommendation": recommendation,
        "dimensions": cleaned_dimensions,
        "strengths": 整理字符串列表(
            result.get("strengths", [])
        ),
        "problems": 整理字符串列表(
            result.get("problems", [])
        ),
        "character_findings": 整理字符串列表(
            result.get("character_findings", [])
        ),
        "improvement_prompt": improvement_prompt,
        "summary": str(
            result.get("summary", "暂无总结")
        ).strip() or "暂无总结",
        "model_name": model_name,
        "provider": "dashscope_vision",
    }


def 构建角色说明(characters):
    """把角色结构转换成质检提示词中的文字说明。"""

    if not characters:
        return "当前镜头没有可用的角色设定。"

    lines = []

    for character in characters:
        if not isinstance(character, dict):
            continue

        lines.append(
            "角色：{name}\n身份：{identity}\n外貌：{appearance}\n"
            "服装：{clothing}\n性格与状态：{personality}".format(
                name=character.get("name", "未命名角色"),
                identity=character.get("identity", "未说明"),
                appearance=character.get("appearance", "未说明"),
                clothing=character.get("clothing", "未说明"),
                personality=character.get("personality", "未说明"),
            )
        )

    return "\n\n".join(lines) or "当前镜头没有可用的角色设定。"


def 质检单张分镜图(
    image_path,
    shot,
    characters,
    visual_style,
    reference_images=None,
    reference_labels=None,
    pass_score=None,
):
    """
    使用百炼视觉模型检查单张分镜图片。

    图片顺序：
    - 第1张：需要检查的分镜图
    - 后续图片：角色参考图
    """

    ensure_paid_calls_allowed("视觉质检")

    config = 读取质检配置()

    if pass_score is None:
        pass_score = config["pass_score"]

    pass_score = max(1, min(int(pass_score), 100))

    valid_references = []
    valid_labels = []

    for index, reference_path in enumerate(reference_images or []):
        path = Path(reference_path)
        if path.exists():
            valid_references.append(str(path))
            label = (
                str(reference_labels[index]).strip()
                if index < len(reference_labels or [])
                else f"参考角色{index + 1}"
            )
            valid_labels.append(label or f"参考角色{index + 1}")

        if len(valid_references) >= 3:
            break

    character_text = 构建角色说明(characters)

    reference_text = (
        "、".join(valid_labels)
        if valid_labels
        else "没有提供角色参考图，请根据文字角色设定检查。"
    )

    prompt = f"""
你是AI漫画项目的视觉质量检查智能体。请严格检查第1张图片，它是需要质检的分镜图。
如果后面还有图片，它们是角色参考图，顺序对应：{reference_text}。

【目标画面风格】
{visual_style}

【镜头信息】
镜头编号：{shot.get('shot_number', '')}
剧情作用：{shot.get('story_function', '')}
场景：{shot.get('scene', '')}
人物：{shot.get('characters', [])}
景别：{shot.get('shot_size', '')}
运镜：{shot.get('camera_movement', '')}
动作：{shot.get('action', '')}
情绪：{shot.get('emotion', '')}
画面描述：{shot.get('visual_description', '')}
原始绘图提示词：{shot.get('image_prompt', '')}

【角色设定】
{character_text}

【检查标准】
1. 剧情与镜头匹配度：场景、人物、动作、景别、情绪是否符合分镜。
2. 角色一致性：脸型、发型、年龄、服装、配饰和道具是否符合角色设定及参考图。
3. 构图与风格：主体是否清楚，构图是否合理，是否符合目标画风。
4. 技术质量：重点检查手指、手臂、腿脚、面部、物体结构、重复肢体、融合错误和严重变形。
5. 文字与水印：检查乱码、错误文字、字幕、水印、Logo和不需要的标牌文字。
6. 不要因为个人审美随意扣分，必须指出可观察到的具体问题。
7. 总分为0至100，{pass_score}分及以上才算通过。
8. improvement_prompt必须能直接附加到原绘图提示词后，用于下一次重画；只写需要改进的内容，不要改掉正确的剧情。
9. 只返回合法JSON，不要使用Markdown代码框，不要解释。

严格返回：
{{
  "total_score": 0,
  "recommendation": "保留或建议重画或必须重画",
  "dimensions": {{
    "story_match": 0,
    "character_consistency": 0,
    "composition_style": 0,
    "technical_quality": 0,
    "text_watermark": 0
  }},
  "strengths": ["优点1"],
  "problems": ["具体问题1"],
  "character_findings": ["角色一致性结论"],
  "summary": "一句话质检总结",
  "improvement_prompt": "用于重新生图的中文修复提示词"
}}
"""

    content = [
        {
            "image": 图片转压缩DataURL(image_path),
        }
    ]

    for reference_path in valid_references:
        content.append(
            {
                "image": 图片转压缩DataURL(
                    reference_path,
                    max_side=768,
                )
            }
        )

    content.append({"text": prompt})

    api_url = (
        f"{config['base_url']}/services/aigc/"
        "multimodal-generation/generation"
    )

    request_body = {
        "model": config["model_name"],
        "input": {
            "messages": [
                {
                    "role": "user",
                    "content": content,
                }
            ]
        },
    }

    headers = {
        "Authorization": f"Bearer {config['api_key']}",
        "Content-Type": "application/json",
    }

    try:
        response = requests.post(
            api_url,
            headers=headers,
            json=request_body,
            timeout=300,
        )
    except requests.RequestException as error:
        raise RuntimeError(
            f"无法连接百炼视觉质检模型：{error}"
        ) from error

    if response.status_code != 200:
        raise RuntimeError(
            "百炼视觉质检失败。\n"
            f"HTTP状态码：{response.status_code}\n"
            f"服务器返回：{response.text}"
        )

    try:
        response_data = response.json()
    except ValueError as error:
        raise RuntimeError(
            "百炼视觉质检返回的不是有效JSON。\n"
            f"原始返回：{response.text}"
        ) from error

    try:
        content_items = (
            response_data["output"]["choices"][0]
            ["message"]["content"]
        )
    except (KeyError, IndexError, TypeError) as error:
        raise RuntimeError(
            "百炼视觉质检返回结构不符合预期。\n"
            f"返回内容：{response_data}"
        ) from error

    model_text = ""

    if isinstance(content_items, list):
        for item in content_items:
            if isinstance(item, dict) and item.get("text"):
                model_text += str(item["text"])
            elif isinstance(item, str):
                model_text += item
    elif isinstance(content_items, str):
        model_text = content_items

    result = 提取JSON(model_text)

    cleaned_result = 整理质检结果(
        result=result,
        pass_score=pass_score,
        model_name=config["model_name"],
    )

    cleaned_result["reference_count"] = len(valid_references)
    cleaned_result["reference_labels"] = valid_labels
    cleaned_result["image_path"] = str(image_path)

    return cleaned_result
