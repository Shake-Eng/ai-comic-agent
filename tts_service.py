import base64
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv

from demo_guard import ensure_paid_calls_allowed


# 读取项目根目录中的 .env 文件
load_dotenv()


默认音色选项 = {
    "Cherry｜清晰自然女声": "Cherry",
    "Aiden｜年轻男声": "Aiden",
    "Ryan｜戏剧张力男声": "Ryan",
    "Eldric Sage｜沉稳男声": "Eldric Sage",
    "Mia｜温柔女声": "Mia",
    "Katerina｜成熟女声": "Katerina",
}


def 读取语音配置():
    """
    读取语音合成配置。

    当前支持阿里云百炼非实时语音合成。
    后续更换平台时，只需要扩展这个文件，不影响分镜和图片模块。
    """

    provider = os.getenv(
        "TTS_PROVIDER",
        "dashscope",
    ).strip().lower()

    model_name = os.getenv(
        "TTS_MODEL",
        "qwen3-tts-flash",
    ).strip()

    default_voice = os.getenv(
        "TTS_VOICE",
        "Eldric Sage",
    ).strip()

    if provider != "dashscope":
        raise RuntimeError(
            "当前 TTS_PROVIDER 只支持 dashscope。\n"
            "以后更换语音平台时，可以单独修改 tts_service.py。"
        )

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
        "default_voice": default_voice,
    }


def 获取语音输出目录():
    """
    获取配音文件保存目录。
    """

    project_dir = Path(__file__).resolve().parent
    output_dir = project_dir / "输出" / "配音"
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def 清理配音文本(text):
    """
    清理模型返回的常见“旁白：”“台词：”前缀。
    """

    cleaned = str(text or "").strip()

    cleaned = re.sub(
        r"^(旁白|台词)\s*[：:]\s*",
        "",
        cleaned,
    ).strip()

    if cleaned in {"", "无", "暂无", "没有"}:
        return ""

    return cleaned


def 从任意结构寻找音频地址(value):
    """
    兼容不同版本返回结构，递归寻找音频URL。
    """

    if isinstance(value, str):
        lowered = value.lower()
        if value.startswith(("http://", "https://")) and (
            any(
                extension in lowered
                for extension in (
                    ".wav",
                    ".mp3",
                    ".m4a",
                    ".aac",
                    ".ogg",
                )
            )
            or "audio" in lowered
        ):
            return value
        return ""

    if isinstance(value, dict):
        preferred_paths = [
            ("output", "audio", "url"),
            ("output", "url"),
            ("audio", "url"),
            ("url",),
        ]

        for path in preferred_paths:
            current = value
            valid = True

            for key in path:
                if not isinstance(current, dict) or key not in current:
                    valid = False
                    break
                current = current[key]

            if valid and isinstance(current, str) and current.startswith(
                ("http://", "https://")
            ):
                return current

        for item in value.values():
            found = 从任意结构寻找音频地址(item)
            if found:
                return found

    if isinstance(value, list):
        for item in value:
            found = 从任意结构寻找音频地址(item)
            if found:
                return found

    return ""


def 从任意结构寻找Base64音频(value):
    """
    兼容少数接口直接返回Base64音频的情况。
    """

    if isinstance(value, dict):
        for key in (
            "audio_data",
            "audio_base64",
            "b64_audio",
            "b64_json",
        ):
            data = value.get(key)
            if isinstance(data, str) and data.strip():
                return data.strip()

        for item in value.values():
            found = 从任意结构寻找Base64音频(item)
            if found:
                return found

    if isinstance(value, list):
        for item in value:
            found = 从任意结构寻找Base64音频(item)
            if found:
                return found

    return ""


def 根据地址推断后缀(audio_url):
    """
    根据URL推断音频文件后缀，无法识别时使用.wav。
    """

    try:
        suffix = Path(urlparse(audio_url).path).suffix.lower()
    except Exception:
        suffix = ""

    if suffix in {".wav", ".mp3", ".m4a", ".aac", ".ogg"}:
        return suffix

    return ".wav"


def 生成单镜头配音(
    text,
    shot_number,
    voice=None,
):
    """
    将一个镜头的台词或旁白合成为本地音频文件。
    """

    ensure_paid_calls_allowed("生成镜头配音")

    cleaned_text = 清理配音文本(text)

    if not cleaned_text:
        raise RuntimeError(
            f"镜头 {shot_number} 没有可用于配音的台词或旁白。"
        )

    config = 读取语音配置()
    selected_voice = str(
        voice or config["default_voice"]
    ).strip()

    if not selected_voice:
        selected_voice = "Cherry"

    api_url = (
        f"{config['base_url']}/services/aigc/"
        "multimodal-generation/generation"
    )

    request_body = {
        "model": config["model_name"],
        "input": {
            "text": cleaned_text,
            "voice": selected_voice,
            "language_type": "Chinese",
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
            timeout=180,
        )
    except requests.RequestException as error:
        raise RuntimeError(
            f"无法连接阿里云百炼语音服务：{error}"
        ) from error

    if response.status_code != 200:
        raise RuntimeError(
            "语音合成失败。\n"
            f"HTTP状态码：{response.status_code}\n"
            f"服务器返回：{response.text}"
        )

    try:
        response_data = response.json()
    except ValueError as error:
        raise RuntimeError(
            "语音服务返回的不是有效JSON。\n"
            f"原始返回：{response.text}"
        ) from error

    output_dir = 获取语音输出目录()
    timestamp = int(time.time())

    audio_url = 从任意结构寻找音频地址(response_data)

    if audio_url:
        suffix = 根据地址推断后缀(audio_url)
        output_file = output_dir / (
            f"镜头{int(shot_number):02d}_{timestamp}{suffix}"
        )

        try:
            audio_response = requests.get(
                audio_url,
                timeout=180,
            )
            audio_response.raise_for_status()
        except requests.RequestException as error:
            raise RuntimeError(
                "语音已经生成，但下载失败。\n"
                f"详细信息：{error}\n"
                f"临时地址：{audio_url}"
            ) from error

        output_file.write_bytes(audio_response.content)

    else:
        b64_audio = 从任意结构寻找Base64音频(response_data)

        if not b64_audio:
            raise RuntimeError(
                "语音接口调用成功，但没有找到音频URL或Base64数据。\n"
                f"返回内容：{response_data}"
            )

        if b64_audio.startswith("data:") and "," in b64_audio:
            b64_audio = b64_audio.split(",", 1)[1]

        output_file = output_dir / (
            f"镜头{int(shot_number):02d}_{timestamp}.wav"
        )

        try:
            output_file.write_bytes(
                base64.b64decode(b64_audio)
            )
        except Exception as error:
            raise RuntimeError(
                "语音接口返回了Base64数据，但解码失败。"
            ) from error

    return {
        "saved_path": str(output_file),
        "provider": config["provider"],
        "model_name": config["model_name"],
        "voice": selected_voice,
        "text": cleaned_text,
        "audio_url": audio_url,
    }
