import base64
import mimetypes
import os
import re
import shutil
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

from demo_guard import ensure_paid_calls_allowed


# 读取项目根目录中的 .env 文件
load_dotenv()


# =========================
# 基础配置与目录
# =========================


def 读取图片配置():
    """
    读取图片模型配置。

    支持：
    1. dashscope：阿里云百炼
    2. openai_compatible：兼容 OpenAI Images API 的图片中转站
    """

    provider = os.getenv(
        "IMAGE_PROVIDER",
        "dashscope",
    ).strip().lower()

    model_name = os.getenv(
        "IMAGE_MODEL",
        "z-image-turbo",
    ).strip()

    reference_model = os.getenv(
        "REFERENCE_IMAGE_MODEL",
        "wan2.6-image",
    ).strip()

    character_model = os.getenv(
        "CHARACTER_IMAGE_MODEL",
        model_name,
    ).strip()

    if provider == "dashscope":
        api_key = os.getenv(
            "DASHSCOPE_API_KEY",
            "",
        ).strip()

        base_url = os.getenv(
            "DASHSCOPE_BASE_URL",
            "https://dashscope.aliyuncs.com/api/v1",
        ).strip().rstrip("/")

        if not api_key:
            raise RuntimeError(
                "没有读取到 DASHSCOPE_API_KEY。\n"
                "请检查项目根目录中的 .env 文件。"
            )

        return {
            "provider": provider,
            "api_key": api_key,
            "base_url": base_url,
            "model_name": model_name,
            "reference_model": reference_model,
            "character_model": character_model,
        }

    if provider == "openai_compatible":
        api_key = os.getenv(
            "IMAGE_API_KEY",
            "",
        ).strip()

        base_url = os.getenv(
            "IMAGE_BASE_URL",
            "",
        ).strip().rstrip("/")

        if not api_key:
            raise RuntimeError(
                "没有读取到 IMAGE_API_KEY。\n"
                "请检查 .env 文件中的图片中转站配置。"
            )

        if not base_url:
            raise RuntimeError(
                "没有读取到 IMAGE_BASE_URL。\n"
                "请检查 .env 文件中的图片中转站配置。"
            )

        return {
            "provider": provider,
            "api_key": api_key,
            "base_url": base_url,
            "model_name": model_name,
            "reference_model": reference_model,
            "character_model": character_model,
        }

    raise RuntimeError(
        "IMAGE_PROVIDER 配置无效。\n"
        "当前只支持：dashscope 或 openai_compatible"
    )


def 获取项目目录():
    return Path(__file__).resolve().parent


def 获取分镜图片目录():
    output_dir = 获取项目目录() / "输出" / "分镜图片"
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def 获取角色参考图目录():
    output_dir = 获取项目目录() / "输出" / "角色参考图"
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def 清理文件名(text):
    cleaned = re.sub(
        r'[\\/:*?"<>|]+',
        "_",
        str(text or "").strip(),
    )
    return cleaned[:50] or "未命名角色"


# =========================
# 图片保存与编码
# =========================


def 下载图片到本地(image_url, output_file):
    """
    从临时图片 URL 下载到本地。
    """

    try:
        response = requests.get(
            image_url,
            timeout=180,
        )
        response.raise_for_status()

    except requests.RequestException as error:
        raise RuntimeError(
            f"图片已经生成，但下载失败：{error}\n"
            f"临时图片地址：{image_url}"
        ) from error

    output_file.write_bytes(response.content)


def 图片转DataURL(image_path):
    """
    将本地图片转成 data:image/...;base64,... 格式，
    便于通过 HTTP 接口传给参考生图模型。
    """

    path = Path(image_path)

    if not path.exists():
        raise RuntimeError(
            f"参考图片不存在：{path}"
        )

    mime_type, _ = mimetypes.guess_type(path.name)

    if not mime_type or not mime_type.startswith("image/"):
        mime_type = "image/png"

    encoded = base64.b64encode(
        path.read_bytes()
    ).decode("utf-8")

    return f"data:{mime_type};base64,{encoded}"


def 保存上传参考图(file_bytes, original_name, character_name):
    """
    将网页上传的角色参考图保存到本地。
    """

    if not file_bytes:
        raise RuntimeError("上传的图片内容为空。")

    suffix = Path(original_name or "").suffix.lower()

    if suffix not in {
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".bmp",
    }:
        suffix = ".png"

    output_file = 获取角色参考图目录() / (
        f"{清理文件名(character_name)}_上传参考图_{int(time.time())}{suffix}"
    )

    output_file.write_bytes(file_bytes)

    return {
        "saved_path": str(output_file),
        "provider": "local_upload",
        "model_name": "用户上传",
        "reference_count": 0,
    }


def 复制为角色参考图(source_path, character_name):
    """
    将一张已经生成的分镜图复制为角色参考图。
    """

    source = Path(source_path)

    if not source.exists():
        raise RuntimeError(
            f"找不到需要复制的图片：{source}"
        )

    suffix = source.suffix.lower() or ".png"
    output_file = 获取角色参考图目录() / (
        f"{清理文件名(character_name)}_来自分镜_{int(time.time())}{suffix}"
    )

    shutil.copy2(source, output_file)

    return {
        "saved_path": str(output_file),
        "provider": "local_copy",
        "model_name": "已有分镜图片",
        "reference_count": 0,
    }


# =========================
# 返回结果解析
# =========================


def 从百炼返回中寻找图片地址(response_data):
    """
    兼容百炼不同图像模型的常见返回结构。
    """

    try:
        content_items = (
            response_data["output"]["choices"][0]
            ["message"]["content"]
        )
    except (KeyError, IndexError, TypeError):
        content_items = []

    for item in content_items:
        if not isinstance(item, dict):
            continue

        image_value = item.get("image")
        if isinstance(image_value, str) and image_value:
            return image_value

        image_url = item.get("url")
        if isinstance(image_url, str) and image_url:
            return image_url

    output = response_data.get("output", {})

    if isinstance(output, dict):
        results = output.get("results", [])

        if isinstance(results, list):
            for item in results:
                if not isinstance(item, dict):
                    continue

                for key in ("url", "image", "image_url"):
                    value = item.get(key)
                    if isinstance(value, str) and value:
                        return value

    return ""


def 调用百炼同步图像接口(
    model_name,
    content,
    parameters,
):
    """
    调用百炼多模态图像同步接口并返回临时图片 URL。
    """

    config = 读取图片配置()

    api_url = (
        f"{config['base_url']}/services/aigc/"
        "multimodal-generation/generation"
    )

    request_body = {
        "model": model_name,
        "input": {
            "messages": [
                {
                    "role": "user",
                    "content": content,
                }
            ]
        },
        "parameters": parameters,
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
            timeout=240,
        )

    except requests.RequestException as error:
        raise RuntimeError(
            f"无法连接阿里云百炼：{error}"
        ) from error

    if response.status_code != 200:
        raise RuntimeError(
            "阿里云百炼图片生成失败。\n"
            f"HTTP状态码：{response.status_code}\n"
            f"服务器返回：{response.text}"
        )

    try:
        response_data = response.json()
    except ValueError as error:
        raise RuntimeError(
            "阿里云百炼返回的不是有效JSON。\n"
            f"原始返回：{response.text}"
        ) from error

    image_url = 从百炼返回中寻找图片地址(
        response_data
    )

    if not image_url:
        raise RuntimeError(
            "百炼调用成功，但没有找到图片地址。\n"
            f"返回内容：{response_data}"
        )

    return image_url


# =========================
# 文生图
# =========================


def 调用百炼文生图(
    prompt,
    output_file,
    model_name=None,
):
    """
    使用百炼文生图模型生成图片。
    """

    config = 读取图片配置()
    selected_model = (
        model_name
        or config["model_name"]
    )

    image_url = 调用百炼同步图像接口(
        model_name=selected_model,
        content=[
            {
                "text": prompt,
            }
        ],
        parameters={
            "size": "1024*1024",
            "prompt_extend": False,
            "seed": int(time.time() * 1000) % 1000000,
        },
    )

    下载图片到本地(
        image_url=image_url,
        output_file=output_file,
    )

    return {
        "saved_path": str(output_file),
        "provider": "dashscope",
        "model_name": selected_model,
        "image_url": image_url,
        "reference_count": 0,
    }


def 调用兼容OpenAI文生图(
    prompt,
    output_file,
    model_name=None,
):
    """
    使用兼容 OpenAI Images API 的图片中转站文生图。
    """

    config = 读取图片配置()
    selected_model = (
        model_name
        or config["model_name"]
    )

    api_url = (
        f"{config['base_url']}/images/generations"
    )

    request_body = {
        "model": selected_model,
        "prompt": prompt,
        "size": "1024x1024",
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
            timeout=240,
        )

    except requests.RequestException as error:
        raise RuntimeError(
            f"无法连接图片中转站：{error}"
        ) from error

    if response.status_code != 200:
        raise RuntimeError(
            "图片中转站生成失败。\n"
            f"HTTP状态码：{response.status_code}\n"
            f"服务器返回：{response.text}"
        )

    try:
        response_data = response.json()
    except ValueError as error:
        raise RuntimeError(
            "图片中转站返回的不是有效JSON。\n"
            f"原始返回：{response.text}"
        ) from error

    data_list = response_data.get("data", [])

    if not data_list:
        raise RuntimeError(
            "图片中转站没有返回图片数据。\n"
            f"返回内容：{response_data}"
        )

    first_item = data_list[0]
    image_url = first_item.get("url")

    if image_url:
        下载图片到本地(
            image_url=image_url,
            output_file=output_file,
        )

        return {
            "saved_path": str(output_file),
            "provider": "openai_compatible",
            "model_name": selected_model,
            "image_url": image_url,
            "reference_count": 0,
        }

    b64_data = first_item.get("b64_json")

    if b64_data:
        try:
            output_file.write_bytes(
                base64.b64decode(b64_data)
            )
        except Exception as error:
            raise RuntimeError(
                "图片中转站返回了Base64图片，"
                "但无法解码。"
            ) from error

        return {
            "saved_path": str(output_file),
            "provider": "openai_compatible",
            "model_name": selected_model,
            "image_url": "",
            "reference_count": 0,
        }

    raise RuntimeError(
        "图片中转站既没有返回URL，"
        "也没有返回b64_json。"
    )


# =========================
# 角色参考图与一致性生图
# =========================


def 生成角色参考图(character, visual_style):
    """
    根据结构化角色设定生成一张固定角色参考图。
    """

    ensure_paid_calls_allowed("生成角色参考图")

    if not isinstance(character, dict):
        raise RuntimeError("角色设定格式不正确。")

    character_name = str(
        character.get("name", "未命名角色")
    ).strip() or "未命名角色"

    prompt = (
        f"{visual_style}风格的角色设定参考图，"
        f"角色姓名：{character_name}。"
        f"身份：{character.get('identity', '未说明')}。"
        f"固定外貌：{character.get('appearance', '未说明')}。"
        f"固定服装与配饰：{character.get('clothing', '未说明')}。"
        "单人，全身正面站姿，身体比例自然，双手自然下垂，"
        "表情中性，发型、五官、服装、鞋子和配饰全部清楚可见，"
        "纯净浅灰背景，均匀柔光，角色设定稿，"
        "不要场景道具，不要文字，不要字幕，不要水印，不要Logo，"
        "不要多人，不要重复人物，不要拼图，不要分镜格。"
    )

    output_file = 获取角色参考图目录() / (
        f"{清理文件名(character_name)}_AI参考图_{int(time.time())}.png"
    )

    config = 读取图片配置()

    if config["provider"] == "dashscope":
        return 调用百炼文生图(
            prompt=prompt,
            output_file=output_file,
            model_name=config["character_model"],
        )

    return 调用兼容OpenAI文生图(
        prompt=prompt,
        output_file=output_file,
        model_name=config["character_model"],
    )


def 调用百炼参考生图(
    prompt,
    output_file,
    reference_images,
    reference_labels=None,
):
    """
    使用万相参考图模型保持角色一致性。
    """

    config = 读取图片配置()
    selected_model = config["reference_model"]

    valid_images = []

    for image_path in reference_images or []:
        path = Path(image_path)
        if path.exists():
            valid_images.append(str(path))

    if not valid_images:
        return 调用百炼文生图(
            prompt=prompt,
            output_file=output_file,
        )

    # wan2.6-image 最多支持4张参考图，避免超出接口限制
    valid_images = valid_images[:4]
    reference_labels = list(reference_labels or [])[:4]

    mapping_lines = []

    for index, image_path in enumerate(
        valid_images,
        start=1,
    ):
        label = (
            reference_labels[index - 1]
            if index - 1 < len(reference_labels)
            else f"角色{index}"
        )
        mapping_lines.append(
            f"参考图{index}对应角色“{label}”"
        )

    mapping_text = "；".join(mapping_lines)

    enhanced_prompt = (
        f"{mapping_text}。"
        "请将参考图中的人物作为同一角色使用，"
        "严格保持其脸型、五官、发型、发色、年龄、"
        "体型、服装、鞋子和配饰一致。"
        "只允许根据剧情改变姿势、表情、景别、构图和场景。"
        f"本镜头要求：{prompt}。"
        "画面中不要出现文字、字幕、水印、Logo，"
        "不要无故增加人物，不要改变角色身份。"
    )

    content = [
        {
            "image": 图片转DataURL(image_path),
        }
        for image_path in valid_images
    ]

    content.append(
        {
            "text": enhanced_prompt,
        }
    )

    image_url = 调用百炼同步图像接口(
        model_name=selected_model,
        content=content,
        parameters={
            "size": os.getenv(
                "REFERENCE_IMAGE_SIZE",
                "1K",
            ).strip() or "1K",
            "n": 1,
            "watermark": False,
            "prompt_extend": False,
            "negative_prompt": (
                "人物变脸，发型变化，服装变化，"
                "年龄变化，多余人物，多余手指，"
                "畸形手部，文字，字幕，水印，Logo"
            ),
        },
    )

    下载图片到本地(
        image_url=image_url,
        output_file=output_file,
    )

    return {
        "saved_path": str(output_file),
        "provider": "dashscope",
        "model_name": selected_model,
        "image_url": image_url,
        "reference_count": len(valid_images),
        "reference_labels": reference_labels,
    }


def 调用兼容OpenAI参考生图(
    prompt,
    output_file,
    reference_images,
    reference_labels=None,
):
    """
    尝试调用兼容 OpenAI Images Edits 的中转站。

    不同中转站的图片编辑接口差异较大；
    如果该平台不兼容，会返回清晰错误，用户仍可切回文生图。
    """

    config = 读取图片配置()
    selected_model = config["reference_model"]

    valid_images = [
        str(Path(path))
        for path in reference_images or []
        if Path(path).exists()
    ]

    if not valid_images:
        return 调用兼容OpenAI文生图(
            prompt=prompt,
            output_file=output_file,
        )

    # 大多数兼容接口至少支持一张 image 字段
    first_image = valid_images[0]

    api_url = f"{config['base_url']}/images/edits"
    headers = {
        "Authorization": f"Bearer {config['api_key']}",
    }

    files = {
        "image": (
            Path(first_image).name,
            open(first_image, "rb"),
            mimetypes.guess_type(first_image)[0]
            or "image/png",
        )
    }

    data = {
        "model": selected_model,
        "prompt": prompt,
        "size": "1024x1024",
    }

    try:
        response = requests.post(
            api_url,
            headers=headers,
            data=data,
            files=files,
            timeout=240,
        )
    except requests.RequestException as error:
        raise RuntimeError(
            f"无法连接图片中转站编辑接口：{error}"
        ) from error
    finally:
        files["image"][1].close()

    if response.status_code != 200:
        raise RuntimeError(
            "当前图片中转站不支持或未兼容参考图编辑接口。\n"
            f"HTTP状态码：{response.status_code}\n"
            f"服务器返回：{response.text}\n"
            "可以将 IMAGE_PROVIDER 改回 dashscope，"
            "或继续使用无参考图文生图。"
        )

    try:
        response_data = response.json()
    except ValueError as error:
        raise RuntimeError(
            "图片中转站返回的不是有效JSON。"
        ) from error

    data_list = response_data.get("data", [])

    if not data_list:
        raise RuntimeError(
            "图片中转站编辑接口没有返回图片数据。"
        )

    first_item = data_list[0]
    image_url = first_item.get("url")

    if image_url:
        下载图片到本地(
            image_url=image_url,
            output_file=output_file,
        )
    elif first_item.get("b64_json"):
        output_file.write_bytes(
            base64.b64decode(first_item["b64_json"])
        )
    else:
        raise RuntimeError(
            "图片中转站编辑接口没有返回URL或Base64图片。"
        )

    return {
        "saved_path": str(output_file),
        "provider": "openai_compatible",
        "model_name": selected_model,
        "image_url": image_url or "",
        "reference_count": 1,
        "reference_labels": list(reference_labels or [])[:1],
    }


# =========================
# 对外统一入口
# =========================


def 生成单张分镜图(
    prompt,
    shot_number,
    reference_images=None,
    reference_labels=None,
):
    """
    生成一个分镜镜头图片。

    - 未传参考图：使用便宜文生图模型。
    - 传入参考图：使用一致性参考生图模型。
    """

    ensure_paid_calls_allowed("生成分镜图片")

    cleaned_prompt = str(prompt or "").strip()

    if not cleaned_prompt:
        raise RuntimeError(
            "当前镜头没有可用的绘图提示词。"
        )

    output_file = 获取分镜图片目录() / (
        f"镜头{int(shot_number):02d}_{int(time.time())}.png"
    )

    config = 读取图片配置()

    valid_references = [
        path
        for path in reference_images or []
        if path and Path(path).exists()
    ]

    if valid_references:
        if config["provider"] == "dashscope":
            return 调用百炼参考生图(
                prompt=cleaned_prompt,
                output_file=output_file,
                reference_images=valid_references,
                reference_labels=reference_labels,
            )

        return 调用兼容OpenAI参考生图(
            prompt=cleaned_prompt,
            output_file=output_file,
            reference_images=valid_references,
            reference_labels=reference_labels,
        )

    if config["provider"] == "dashscope":
        return 调用百炼文生图(
            prompt=cleaned_prompt,
            output_file=output_file,
        )

    return 调用兼容OpenAI文生图(
        prompt=cleaned_prompt,
        output_file=output_file,
    )
