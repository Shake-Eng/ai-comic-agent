import json
import os
import re

from dotenv import load_dotenv
from openai import OpenAI

from demo_guard import ensure_paid_calls_allowed


# 读取项目根目录中的 .env 文件
load_dotenv()


def 获取配置():
    """
    从 .env 文件读取中转站配置。
    """

    api_key = os.getenv("AI_API_KEY")
    base_url = os.getenv("AI_BASE_URL")
    model_name = os.getenv("AI_MODEL")

    missing_items = []

    if not api_key:
        missing_items.append("AI_API_KEY")

    if not base_url:
        missing_items.append("AI_BASE_URL")

    if not model_name:
        missing_items.append("AI_MODEL")

    if missing_items:
        missing_text = "、".join(missing_items)
        raise RuntimeError(
            f".env 文件缺少以下配置：{missing_text}"
        )

    return api_key, base_url, model_name


def 创建客户端():
    """
    根据 .env 配置创建中转站客户端。
    """

    api_key, base_url, _ = 获取配置()

    return OpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=120.0,
    )


def 提取_json文本(model_text):
    """
    从模型回复中提取 JSON。
    即使模型返回了 Markdown 代码框，也尽量自动处理。
    """

    if not model_text:
        raise RuntimeError("模型没有返回任何内容。")

    cleaned_text = str(model_text).strip()

    # 删除可能存在的 Markdown 代码框
    cleaned_text = re.sub(
        r"^```(?:json)?\s*",
        "",
        cleaned_text,
        flags=re.IGNORECASE,
    )

    cleaned_text = re.sub(
        r"\s*```$",
        "",
        cleaned_text,
    )

    # 截取第一个左花括号到最后一个右花括号
    json_start = cleaned_text.find("{")
    json_end = cleaned_text.rfind("}")

    if json_start == -1 or json_end == -1:
        raise RuntimeError(
            "模型返回的内容中没有找到有效 JSON。"
        )

    json_text = cleaned_text[json_start:json_end + 1]

    try:
        return json.loads(json_text)

    except json.JSONDecodeError as error:
        raise RuntimeError(
            "模型返回了内容，但 JSON 格式不正确。\n"
            f"错误位置：第 {error.lineno} 行，"
            f"第 {error.colno} 列。\n\n"
            f"模型原始回复：\n{model_text}"
        ) from error


def 整理人物列表(value):
    """
    将镜头中的人物字段统一整理为列表。
    """

    if isinstance(value, list):
        return [
            str(item).strip()
            for item in value
            if str(item).strip()
        ]

    if isinstance(value, str):
        text = value.strip()

        if not text or text == "无":
            return []

        return [
            item.strip()
            for item in re.split(r"[、，,；;]+", text)
            if item.strip()
        ]

    return []


def 整理时长(value):
    """
    将镜头时长整理为整数秒。
    """

    try:
        duration = int(float(value))
    except (TypeError, ValueError):
        duration = 4

    return max(1, min(duration, 10))


def 检查并整理结果(result, expected_shot_count=None):
    """
    检查模型返回的数据，并补充缺失字段。
    """

    if not isinstance(result, dict):
        raise RuntimeError("AI 返回的数据不是字典结构。")

    characters = result.get("characters", [])
    shots = result.get("shots", [])

    if not isinstance(characters, list):
        characters = []

    if not isinstance(shots, list) or not shots:
        raise RuntimeError("AI 没有生成有效分镜。")

    cleaned_characters = []

    for character in characters:
        if not isinstance(character, dict):
            continue

        cleaned_characters.append(
            {
                "name": str(
                    character.get("name", "未命名角色")
                ).strip() or "未命名角色",
                "identity": str(
                    character.get("identity", "未说明")
                ).strip() or "未说明",
                "appearance": str(
                    character.get("appearance", "未说明")
                ).strip() or "未说明",
                "clothing": str(
                    character.get("clothing", "未说明")
                ).strip() or "未说明",
                "personality": str(
                    character.get("personality", "未说明")
                ).strip() or "未说明",
            }
        )

    cleaned_shots = []

    for index, shot in enumerate(shots, start=1):
        if not isinstance(shot, dict):
            continue

        cleaned_shots.append(
            {
                "shot_number": index,
                "story_function": str(
                    shot.get("story_function", "剧情发展")
                ).strip() or "剧情发展",
                "duration_seconds": 整理时长(
                    shot.get("duration_seconds", 4)
                ),
                "scene": str(
                    shot.get("scene", "未说明")
                ).strip() or "未说明",
                "characters": 整理人物列表(
                    shot.get("characters", [])
                ),
                "shot_size": str(
                    shot.get("shot_size", "中景")
                ).strip() or "中景",
                "camera_movement": str(
                    shot.get("camera_movement", "固定镜头")
                ).strip() or "固定镜头",
                "action": str(
                    shot.get("action", "未说明")
                ).strip() or "未说明",
                "emotion": str(
                    shot.get("emotion", "平静")
                ).strip() or "平静",
                "visual_description": str(
                    shot.get("visual_description", "未说明")
                ).strip() or "未说明",
                "dialogue": str(
                    shot.get("dialogue", "无")
                ).strip() or "无",
                "image_prompt": str(
                    shot.get("image_prompt", "未生成")
                ).strip() or "未生成",
            }
        )

    if not cleaned_shots:
        raise RuntimeError("整理后没有可用分镜。")

    if expected_shot_count is not None:
        if len(cleaned_shots) < expected_shot_count:
            raise RuntimeError(
                f"AI 只返回了 {len(cleaned_shots)} 个分镜，"
                f"少于要求的 {expected_shot_count} 个。"
                "请重新生成一次。"
            )

        cleaned_shots = cleaned_shots[:expected_shot_count]

        for index, shot in enumerate(cleaned_shots, start=1):
            shot["shot_number"] = index

    return {
        "title": str(
            result.get("title", "未命名作品")
        ).strip() or "未命名作品",
        "summary": str(
            result.get("summary", "暂无剧情简介")
        ).strip() or "暂无剧情简介",
        "characters": cleaned_characters,
        "shots": cleaned_shots,
    }


def 生成AI分镜(story, shot_count, visual_style):
    """
    调用中转站模型，把故事转换成结构化分镜。
    """

    ensure_paid_calls_allowed("生成 AI 分镜")

    _, _, model_name = 获取配置()
    client = 创建客户端()

    prompt = f"""
你是一名专业的短篇漫画编剧和影视分镜导演。

请把用户输入的原创故事转换成结构化漫画分镜。

【原创故事】
{story}

【分镜数量】
必须生成 {shot_count} 个镜头。

【画面风格】
{visual_style}

要求：
1. 必须理解剧情，不能只是机械拆分原文。
2. 保持人物外貌、服装、场景、时间和道具连续。
3. 镜头之间要形成开场、发展、冲突、高潮和结尾。
4. 不要增加没有必要的新人物。
5. 每个镜头都要有明确剧情作用。
6. 画面描述要具体，能够用于后续图片生成。
7. image_prompt 必须包含画面风格、角色外貌、服装、
   场景、动作、景别、构图和光线。
8. shots 数组必须正好包含 {shot_count} 个镜头。
9. shot_number 从 1 开始连续编号。
10. 每个镜头建议持续 3 至 5 秒。
11. 所有字段都必须填写。
12. 只返回合法 JSON，不要返回 Markdown 代码框，
    不要解释结果。

严格按照下面的 JSON 结构返回：

{{
  "title": "根据故事生成的作品名称",
  "summary": "不超过80字的剧情简介",
  "characters": [
    {{
      "name": "角色名称",
      "identity": "角色身份",
      "appearance": "固定外貌特征",
      "clothing": "固定服装和配饰",
      "personality": "性格和当前状态"
    }}
  ],
  "shots": [
    {{
      "shot_number": 1,
      "story_function": "开场或发展或冲突或高潮或结尾",
      "duration_seconds": 4,
      "scene": "地点、时间、天气和环境",
      "characters": ["出现在本镜头中的角色名称"],
      "shot_size": "远景或全景或中景或近景或特写",
      "camera_movement": "镜头运动方式",
      "action": "人物和物体的具体动作",
      "emotion": "人物情绪和画面氛围",
      "visual_description": "详细中文画面描述",
      "dialogue": "角色台词或旁白，没有则写无",
      "image_prompt": "用于生成漫画图片的中文提示词"
    }}
  ]
}}
"""

    try:
        response = client.chat.completions.create(
            model=model_name,
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
        )

    except Exception as error:
        raise RuntimeError(
            f"调用中转站失败：{error}"
        ) from error

    model_text = response.choices[0].message.content
    result = 提取_json文本(model_text)

    return 检查并整理结果(
        result,
        expected_shot_count=shot_count,
    )


def 重新生成单个分镜(
    story,
    visual_style,
    full_result,
    shot_index,
    modification_request="",
):
    """
    只重新生成一个指定镜头。

    shot_index 从 0 开始：
    0 代表镜头 1，1 代表镜头 2，以此类推。
    """

    ensure_paid_calls_allowed("重新生成单个分镜")

    shots = full_result.get("shots", [])

    if not 0 <= shot_index < len(shots):
        raise ValueError("需要重新生成的镜头编号无效。")

    current_shot = shots[shot_index]

    previous_shot = (
        shots[shot_index - 1]
        if shot_index > 0
        else None
    )

    next_shot = (
        shots[shot_index + 1]
        if shot_index < len(shots) - 1
        else None
    )

    cleaned_request = modification_request.strip()

    if not cleaned_request:
        cleaned_request = (
            "保持原剧情不变，提高镜头表现力和画面细节。"
        )

    context_data = {
        "作品名称": full_result.get("title", ""),
        "剧情简介": full_result.get("summary", ""),
        "角色设定": full_result.get("characters", []),
        "上一个镜头": previous_shot,
        "当前镜头": current_shot,
        "下一个镜头": next_shot,
    }

    context_json = json.dumps(
        context_data,
        ensure_ascii=False,
        indent=2,
    )

    shot_number = shot_index + 1

    prompt = f"""
你是一名专业的漫画分镜导演。

请只重新设计第 {shot_number} 个镜头。
不要修改其他镜头，也不要改变故事核心剧情。

【原创故事】
{story}

【画面风格】
{visual_style}

【角色与前后镜头信息】
{context_json}

【用户修改要求】
{cleaned_request}

要求：
1. 保持人物外貌、服装和道具一致。
2. 保持场景、时间和剧情连续。
3. 自然承接上一个镜头。
4. 自然连接下一个镜头。
5. 不要增加没有必要的新人物。
6. image_prompt 必须包含角色外貌、服装、场景、
   动作、景别、构图、光线和画面风格。
7. 所有字段都必须填写。
8. 只返回合法 JSON，不要返回 Markdown 代码框，
   不要解释结果。

严格按照下面的 JSON 结构返回：

{{
  "shot_number": {shot_number},
  "story_function": "这个镜头的剧情作用",
  "duration_seconds": 4,
  "scene": "地点、时间、天气和环境",
  "characters": ["本镜头中的人物名称"],
  "shot_size": "景别",
  "camera_movement": "运镜方式",
  "action": "人物和物体的具体动作",
  "emotion": "人物情绪和画面氛围",
  "visual_description": "详细中文画面描述",
  "dialogue": "台词或旁白，没有则写无",
  "image_prompt": "用于生成漫画图片的中文提示词"
}}
"""

    _, _, model_name = 获取配置()
    client = 创建客户端()

    try:
        response = client.chat.completions.create(
            model=model_name,
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
        )

    except Exception as error:
        raise RuntimeError(
            f"重新生成镜头时调用中转站失败：{error}"
        ) from error

    model_text = response.choices[0].message.content
    result = 提取_json文本(model_text)

    # 兼容模型偶尔返回 {"shot": {...}}
    if (
        isinstance(result, dict)
        and isinstance(result.get("shot"), dict)
    ):
        result = result["shot"]

    # 兼容模型偶尔返回 {"shots": [{...}]}
    if (
        isinstance(result, dict)
        and isinstance(result.get("shots"), list)
        and result["shots"]
    ):
        result = result["shots"][0]

    if not isinstance(result, dict):
        raise RuntimeError(
            "AI 返回的单镜头数据格式不正确。"
        )

    temporary_result = {
        "title": full_result.get(
            "title",
            "未命名作品",
        ),
        "summary": full_result.get(
            "summary",
            "暂无剧情简介",
        ),
        "characters": full_result.get(
            "characters",
            [],
        ),
        "shots": [result],
    }

    cleaned_result = 检查并整理结果(
        temporary_result,
        expected_shot_count=1,
    )

    regenerated_shot = cleaned_result["shots"][0]
    regenerated_shot["shot_number"] = shot_number

    return regenerated_shot
