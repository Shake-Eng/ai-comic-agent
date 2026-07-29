import os
import re
import subprocess
import tempfile
import time
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont


# Pillow 新旧版本兼容
try:
    LANCZOS = Image.Resampling.LANCZOS
except AttributeError:  # pragma: no cover
    LANCZOS = Image.LANCZOS


画面尺寸表 = {
    "竖屏 9:16": (720, 1280),
    "方形 1:1": (720, 720),
    "横屏 16:9": (1280, 720),
}


def 获取视频输出目录():
    """
    获取本地视频输出目录。
    """

    project_dir = Path(__file__).resolve().parent
    output_dir = project_dir / "输出" / "成片"
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def 清理文件名(text):
    """
    清理 Windows 文件名中不允许出现的字符。
    """

    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", str(text)).strip()
    return cleaned[:40] or "AI漫剧"


def 寻找中文字体(bold=False):
    """
    优先寻找 Windows 常见中文字体。
    """

    if bold:
        candidates = [
            r"C:\Windows\Fonts\msyhbd.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
            r"C:\Windows\Fonts\simsun.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        ]
    else:
        candidates = [
            r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
            r"C:\Windows\Fonts\simsun.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        ]

    for font_path in candidates:
        if os.path.exists(font_path):
            return font_path

    return ""


def 加载字体(size, bold=False):
    """
    加载中文字体；找不到时退回 Pillow 默认字体。
    """

    font_path = 寻找中文字体(bold=bold)

    if font_path:
        try:
            return ImageFont.truetype(font_path, size=size)
        except OSError:
            pass

    return ImageFont.load_default()


def 按比例铺满(image, target_width, target_height):
    """
    等比缩放并裁剪，使图片铺满指定区域。
    """

    source_width, source_height = image.size
    scale = max(
        target_width / source_width,
        target_height / source_height,
    )

    resized_width = max(1, round(source_width * scale))
    resized_height = max(1, round(source_height * scale))

    resized = image.resize(
        (resized_width, resized_height),
        LANCZOS,
    )

    left = max(0, (resized_width - target_width) // 2)
    top = max(0, (resized_height - target_height) // 2)

    return resized.crop(
        (
            left,
            top,
            left + target_width,
            top + target_height,
        )
    )


def 按比例完整放入(image, max_width, max_height):
    """
    等比缩放，保证完整图片都显示在指定区域内。
    """

    source_width, source_height = image.size
    scale = min(
        max_width / source_width,
        max_height / source_height,
    )

    resized_width = max(1, round(source_width * scale))
    resized_height = max(1, round(source_height * scale))

    return image.resize(
        (resized_width, resized_height),
        LANCZOS,
    )


def 创建基础画布(image_path, width, height, reserve_subtitle=True):
    """
    把任意比例的分镜图片放入视频画布。

    背景使用同一张图片的模糊版本，前景保留完整构图。
    """

    image = Image.open(image_path).convert("RGB")

    background = 按比例铺满(
        image,
        width,
        height,
    )
    background = background.filter(
        ImageFilter.GaussianBlur(radius=max(18, width // 35))
    )

    # 压暗模糊背景，让前景更突出
    dark_layer = Image.new(
        "RGB",
        (width, height),
        (0, 0, 0),
    )
    canvas = Image.blend(
        background,
        dark_layer,
        0.35,
    )

    if reserve_subtitle:
        max_foreground_height = int(height * 0.78)
    else:
        max_foreground_height = int(height * 0.90)

    max_foreground_width = int(width * 0.94)

    foreground = 按比例完整放入(
        image,
        max_foreground_width,
        max_foreground_height,
    )

    foreground_width, foreground_height = foreground.size
    left = (width - foreground_width) // 2
    top = (height - foreground_height) // 2

    # 简单阴影
    shadow_margin = max(8, width // 90)
    shadow = Image.new(
        "RGBA",
        (foreground_width + shadow_margin * 2,
         foreground_height + shadow_margin * 2),
        (0, 0, 0, 0),
    )
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle(
        (
            shadow_margin,
            shadow_margin,
            foreground_width + shadow_margin,
            foreground_height + shadow_margin,
        ),
        radius=max(8, width // 90),
        fill=(0, 0, 0, 150),
    )
    shadow = shadow.filter(
        ImageFilter.GaussianBlur(radius=max(6, width // 120))
    )

    canvas_rgba = canvas.convert("RGBA")
    canvas_rgba.alpha_composite(
        shadow,
        (
            left - shadow_margin,
            top - shadow_margin + max(5, height // 160),
        ),
    )
    canvas_rgba.paste(
        foreground.convert("RGBA"),
        (left, top),
    )

    return canvas_rgba.convert("RGB")


def 计算文本宽度(draw, text, font):
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0]


def 自动换行(text, font, max_width, max_lines=3):
    """
    适用于中文和英文混排的逐字符换行。
    """

    cleaned_text = str(text).strip()

    if not cleaned_text or cleaned_text == "无":
        return []

    temporary = Image.new("RGB", (10, 10))
    draw = ImageDraw.Draw(temporary)

    lines = []
    current_line = ""

    for character in cleaned_text:
        test_line = current_line + character

        if 计算文本宽度(
            draw,
            test_line,
            font,
        ) <= max_width:
            current_line = test_line
        else:
            if current_line:
                lines.append(current_line)
            current_line = character

            if len(lines) >= max_lines:
                break

    if current_line and len(lines) < max_lines:
        lines.append(current_line)

    # 超出最大行数时，在最后一行加省略号
    reconstructed = "".join(lines)
    if len(reconstructed) < len(cleaned_text) and lines:
        last_line = lines[-1]

        while last_line:
            candidate = last_line + "……"
            if 计算文本宽度(
                draw,
                candidate,
                font,
            ) <= max_width:
                lines[-1] = candidate
                break
            last_line = last_line[:-1]

    return lines


def 创建字幕图层(width, height, text):
    """
    创建透明字幕图层，后续叠加到每一帧。
    """

    overlay = Image.new(
        "RGBA",
        (width, height),
        (0, 0, 0, 0),
    )

    cleaned_text = str(text).strip()

    if not cleaned_text or cleaned_text == "无":
        return overlay

    # 去掉模型常见的“旁白：”前缀，画面更简洁
    cleaned_text = re.sub(
        r"^(旁白|台词)\s*[：:]\s*",
        "",
        cleaned_text,
    )

    font_size = max(25, round(width * 0.044))
    font = 加载字体(font_size, bold=True)

    horizontal_margin = max(38, round(width * 0.065))
    max_text_width = width - horizontal_margin * 2

    lines = 自动换行(
        cleaned_text,
        font,
        max_text_width,
        max_lines=3,
    )

    if not lines:
        return overlay

    draw = ImageDraw.Draw(overlay)
    sample_bbox = draw.textbbox(
        (0, 0),
        "中文Aa",
        font=font,
    )
    line_height = (
        sample_bbox[3] - sample_bbox[1]
        + max(10, font_size // 3)
    )

    vertical_padding = max(18, font_size // 2)
    box_height = (
        line_height * len(lines)
        + vertical_padding * 2
    )

    bottom_margin = max(32, round(height * 0.035))
    box_top = height - bottom_margin - box_height
    box_bottom = height - bottom_margin

    draw.rounded_rectangle(
        (
            horizontal_margin - 18,
            box_top,
            width - horizontal_margin + 18,
            box_bottom,
        ),
        radius=max(16, font_size // 2),
        fill=(0, 0, 0, 175),
    )

    current_y = box_top + vertical_padding

    for line in lines:
        line_width = 计算文本宽度(
            draw,
            line,
            font,
        )
        x = (width - line_width) // 2

        draw.text(
            (x, current_y),
            line,
            font=font,
            fill=(255, 255, 255, 255),
            stroke_width=max(1, font_size // 18),
            stroke_fill=(0, 0, 0, 210),
        )

        current_y += line_height

    return overlay


def 应用镜头运动(base_image, progress, motion_mode):
    """
    为静态图片增加轻微推进、拉远或横移效果。
    """

    width, height = base_image.size
    progress = max(0.0, min(float(progress), 1.0))

    if motion_mode == 0:
        # 缓慢推进
        zoom = 1.0 + 0.085 * progress
        crop_x_ratio = 0.50
        crop_y_ratio = 0.50

    elif motion_mode == 1:
        # 左向右横移
        zoom = 1.06
        crop_x_ratio = 0.12 + 0.76 * progress
        crop_y_ratio = 0.50

    elif motion_mode == 2:
        # 右向左横移
        zoom = 1.06
        crop_x_ratio = 0.88 - 0.76 * progress
        crop_y_ratio = 0.50

    else:
        # 缓慢拉远
        zoom = 1.085 - 0.065 * progress
        crop_x_ratio = 0.50
        crop_y_ratio = 0.50

    resized_width = max(width, round(width * zoom))
    resized_height = max(height, round(height * zoom))

    resized = base_image.resize(
        (resized_width, resized_height),
        LANCZOS,
    )

    max_left = max(0, resized_width - width)
    max_top = max(0, resized_height - height)

    left = round(max_left * crop_x_ratio)
    top = round(max_top * crop_y_ratio)

    return resized.crop(
        (
            left,
            top,
            left + width,
            top + height,
        )
    )


def 应用柔和转场(frame, frame_index, total_frames, fade_frames):
    """
    在单镜头开头和结尾轻微压暗，形成柔和过渡。
    """

    if fade_frames <= 0:
        return frame

    darkness = 0.0

    if frame_index < fade_frames:
        ratio = frame_index / max(1, fade_frames)
        darkness = max(darkness, 0.30 * (1.0 - ratio))

    frames_from_end = total_frames - 1 - frame_index

    if frames_from_end < fade_frames:
        ratio = frames_from_end / max(1, fade_frames)
        darkness = max(darkness, 0.30 * (1.0 - ratio))

    if darkness <= 0:
        return frame

    black = Image.new(
        "RGB",
        frame.size,
        (0, 0, 0),
    )

    return Image.blend(
        frame,
        black,
        darkness,
    )


def 生成本地漫剧视频(
    result,
    image_paths,
    aspect_ratio="竖屏 9:16",
    fps=20,
    show_subtitles=True,
    progress_callback=None,
):
    """
    使用已生成的分镜图片，在本地合成无声 MP4。

    功能：
    - 自动适配竖屏、方形或横屏画布
    - 模糊背景填充
    - 轻微推进、横移和拉远
    - 自动烧录中文台词或旁白字幕
    - 完全本地处理，不调用任何图片或视频模型
    """

    if not isinstance(result, dict):
        raise RuntimeError("分镜数据格式不正确。")

    shots = result.get("shots", [])

    if not isinstance(shots, list) or not shots:
        raise RuntimeError("当前没有可用于合成视频的分镜。")

    if aspect_ratio not in 画面尺寸表:
        raise RuntimeError(
            f"不支持的画面比例：{aspect_ratio}"
        )

    width, height = 画面尺寸表[aspect_ratio]
    fps = max(12, min(int(fps), 30))

    normalized_paths = {}

    for key, value in image_paths.items():
        try:
            shot_number = int(key)
        except (TypeError, ValueError):
            continue

        normalized_paths[shot_number] = str(value)

    missing_shots = []

    for shot in shots:
        shot_number = int(shot.get("shot_number", 0))
        image_path = normalized_paths.get(shot_number, "")

        if not image_path or not os.path.exists(image_path):
            missing_shots.append(shot_number)

    if missing_shots:
        missing_text = "、".join(
            str(number) for number in missing_shots
        )
        raise RuntimeError(
            f"以下镜头还没有生成图片：{missing_text}。\n"
            "请先生成全部分镜图片，再合成视频。"
        )

    output_dir = 获取视频输出目录()
    title = 清理文件名(result.get("title", "AI漫剧"))
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    output_file = output_dir / f"{title}_{timestamp}.mp4"

    writer = None
    total_duration = 0.0

    try:
        writer = imageio_ffmpeg.write_frames(
            str(output_file),
            (width, height),
            pix_fmt_in="rgb24",
            pix_fmt_out="yuv420p",
            fps=fps,
            quality=7,
            codec="libx264",
            macro_block_size=16,
            ffmpeg_log_level="warning",
        )
        writer.send(None)

        total_shots = len(shots)

        for shot_index, shot in enumerate(shots):
            shot_number = int(shot.get("shot_number", shot_index + 1))
            image_path = normalized_paths[shot_number]

            try:
                duration = float(
                    shot.get("duration_seconds", 4)
                )
            except (TypeError, ValueError):
                duration = 4.0

            duration = max(2.0, min(duration, 8.0))
            total_duration += duration

            frame_count = max(2, round(duration * fps))
            fade_frames = max(1, round(0.20 * fps))

            subtitle_text = ""
            if show_subtitles:
                subtitle_text = str(
                    shot.get("dialogue", "")
                ).strip()

            base_image = 创建基础画布(
                image_path=image_path,
                width=width,
                height=height,
                reserve_subtitle=(
                    show_subtitles
                    and subtitle_text
                    and subtitle_text != "无"
                ),
            )

            subtitle_overlay = 创建字幕图层(
                width=width,
                height=height,
                text=subtitle_text,
            )

            motion_mode = shot_index % 4

            for frame_index in range(frame_count):
                progress = frame_index / max(1, frame_count - 1)

                frame = 应用镜头运动(
                    base_image=base_image,
                    progress=progress,
                    motion_mode=motion_mode,
                )

                frame = 应用柔和转场(
                    frame=frame,
                    frame_index=frame_index,
                    total_frames=frame_count,
                    fade_frames=fade_frames,
                )

                if show_subtitles and subtitle_overlay.getbbox():
                    frame_rgba = frame.convert("RGBA")
                    frame_rgba.alpha_composite(subtitle_overlay)
                    frame = frame_rgba.convert("RGB")

                frame_array = np.asarray(
                    frame,
                    dtype=np.uint8,
                )

                writer.send(
                    np.ascontiguousarray(frame_array)
                )

            if progress_callback:
                progress_callback(
                    shot_index + 1,
                    total_shots,
                    shot_number,
                )

        writer.close()
        writer = None

    except Exception as error:
        if writer is not None:
            try:
                writer.close()
            except Exception:
                pass

        if output_file.exists():
            try:
                output_file.unlink()
            except OSError:
                pass

        raise RuntimeError(
            f"本地视频合成失败：{error}"
        ) from error

    return {
        "saved_path": str(output_file),
        "duration_seconds": round(total_duration, 2),
        "shot_count": len(shots),
        "fps": fps,
        "width": width,
        "height": height,
        "aspect_ratio": aspect_ratio,
        "has_audio": False,
    }



def 创建本地静音WAV(output_file, duration_seconds, sample_rate=24000):
    """
    为没有台词的镜头创建对应时长的静音WAV。
    """

    duration_seconds = max(0.1, float(duration_seconds))
    frame_count = int(duration_seconds * sample_rate)
    silence = b"\x00\x00" * frame_count

    with wave.open(str(output_file), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(silence)


def 合成有声漫剧视频(
    silent_video_path,
    result,
    audio_paths,
    volume=1.0,
):
    """
    将逐镜头配音按分镜时长排列，并与无声视频合成为有声MP4。

    处理规则：
    - 有台词且已生成配音：使用对应音频
    - 没有台词：自动补静音
    - 音频短于镜头：自动补静音
    - 音频长于镜头：裁剪到当前镜头时长
    """

    silent_video_path = str(silent_video_path)

    if not silent_video_path or not os.path.exists(silent_video_path):
        raise RuntimeError(
            "没有找到可用的无声视频。\n"
            "请先完成‘本地合成无声短视频’。"
        )

    if not isinstance(result, dict):
        raise RuntimeError("分镜数据格式不正确。")

    shots = result.get("shots", [])

    if not isinstance(shots, list) or not shots:
        raise RuntimeError("当前没有可用于合成配音的分镜。")

    normalized_audio_paths = {}

    for key, value in audio_paths.items():
        try:
            shot_number = int(key)
        except (TypeError, ValueError):
            continue

        if value:
            normalized_audio_paths[shot_number] = str(value)

    output_dir = 获取视频输出目录()
    title = 清理文件名(result.get("title", "AI漫剧"))
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    output_file = output_dir / f"{title}_{timestamp}_有声.mp4"

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    volume = max(0.0, min(float(volume), 2.0))

    with tempfile.TemporaryDirectory(
        prefix="ai_comic_audio_"
    ) as temporary_dir:
        temporary_dir_path = Path(temporary_dir)
        input_audio_files = []
        durations = []

        for shot_index, shot in enumerate(shots, start=1):
            shot_number = int(
                shot.get("shot_number", shot_index)
            )

            try:
                duration = float(
                    shot.get("duration_seconds", 4)
                )
            except (TypeError, ValueError):
                duration = 4.0

            duration = max(2.0, min(duration, 8.0))
            durations.append(duration)

            audio_path = normalized_audio_paths.get(
                shot_number,
                "",
            )

            if audio_path and os.path.exists(audio_path):
                input_audio_files.append(audio_path)
            else:
                silent_audio_file = (
                    temporary_dir_path
                    / f"镜头{shot_number:02d}_静音.wav"
                )
                创建本地静音WAV(
                    output_file=silent_audio_file,
                    duration_seconds=duration,
                )
                input_audio_files.append(
                    str(silent_audio_file)
                )

        command = [
            ffmpeg_exe,
            "-y",
            "-i",
            silent_video_path,
        ]

        for audio_file in input_audio_files:
            command.extend(
                [
                    "-i",
                    audio_file,
                ]
            )

        filter_parts = []
        audio_labels = []

        for index, duration in enumerate(
            durations,
            start=1,
        ):
            label = f"a{index}"
            audio_labels.append(f"[{label}]")

            filter_parts.append(
                f"[{index}:a]"
                "aresample=24000,"
                "aformat=sample_fmts=fltp:"
                "sample_rates=24000:"
                "channel_layouts=mono,"
                f"volume={volume:.3f},"
                "apad,"
                f"atrim=0:{duration:.3f},"
                "asetpts=PTS-STARTPTS"
                f"[{label}]"
            )

        filter_parts.append(
            "".join(audio_labels)
            + f"concat=n={len(audio_labels)}:v=0:a=1[aout]"
        )

        filter_complex = ";".join(filter_parts)

        command.extend(
            [
                "-filter_complex",
                filter_complex,
                "-map",
                "0:v:0",
                "-map",
                "[aout]",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                "-shortest",
                str(output_file),
            ]
        )

        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        if completed.returncode != 0:
            if output_file.exists():
                try:
                    output_file.unlink()
                except OSError:
                    pass

            raise RuntimeError(
                "FFmpeg合成配音失败。\n"
                f"详细信息：{completed.stderr[-3000:]}"
            )

    return {
        "saved_path": str(output_file),
        "duration_seconds": round(sum(durations), 2),
        "shot_count": len(shots),
        "has_audio": True,
        "volume": volume,
    }
