import json
import os

import streamlit as st

from publish_agent import 渲染发布准备面板
from demo_guard import demo_mode_enabled

from portfolio_agent import 渲染求职作品面板

from workflow_agent import 渲染流程导演面板

from ai_service import 生成AI分镜, 重新生成单个分镜
from image_service import (
    生成单张分镜图,
    生成角色参考图,
    保存上传参考图,
    复制为角色参考图,
)
from tts_service import 默认音色选项, 清理配音文本, 生成单镜头配音
from video_service import 生成本地漫剧视频, 合成有声漫剧视频
from quality_service import 读取质检配置, 质检单张分镜图
from project_service import (
    保存当前项目,
    加载当前项目,
    删除当前项目存档,
    获取项目存档路径,
)


# =========================
# 网页设置
# =========================

st.set_page_config(
    page_title="AI漫剧创作助手",
    page_icon="🎬",
    layout="centered",
)


if demo_mode_enabled():
    st.info(
        "当前为公开演示模式：可浏览界面和工程流程，"
        "所有可能产生模型费用的按钮均已安全阻止。"
    )


# =========================
# 辅助函数
# =========================


def 分镜转文字(result):
    """
    把AI分镜转换成方便阅读和下载的文本。
    """

    lines = [
        f"作品名称：{result['title']}",
        f"剧情简介：{result['summary']}",
        "",
        "角色设定",
        "====================",
    ]

    for character in result["characters"]:
        lines.extend(
            [
                f"角色名称：{character['name']}",
                f"身份：{character['identity']}",
                f"外貌：{character['appearance']}",
                f"服装：{character['clothing']}",
                f"性格：{character['personality']}",
                "",
            ]
        )

    lines.extend(
        [
            "分镜脚本",
            "====================",
            "",
        ]
    )

    for shot in result["shots"]:
        character_names = shot["characters"]

        if isinstance(character_names, list):
            character_text = "、".join(character_names)
        else:
            character_text = str(character_names)

        lines.extend(
            [
                f"镜头 {shot['shot_number']}｜{shot['story_function']}",
                f"时长：{shot['duration_seconds']}秒",
                f"场景：{shot['scene']}",
                f"人物：{character_text or '无'}",
                f"景别：{shot['shot_size']}",
                f"运镜：{shot['camera_movement']}",
                f"动作：{shot['action']}",
                f"情绪：{shot['emotion']}",
                f"画面描述：{shot['visual_description']}",
                f"台词或旁白：{shot['dialogue']}",
                f"绘图提示词：{shot['image_prompt']}",
                "",
            ]
        )

    return "\n".join(lines)


def 获取缺失图片镜头(result):
    """
    返回当前还没有本地图片的镜头编号。
    """

    missing_shots = []
    image_paths = st.session_state["generated_images"]

    for shot in result["shots"]:
        shot_number = int(shot["shot_number"])
        image_path = image_paths.get(shot_number, "")

        if not image_path or not os.path.exists(image_path):
            missing_shots.append(shot_number)

    return missing_shots


def 获取镜头参考图列表(shot):
    """
    根据当前镜头中的人物名称，寻找已经准备好的角色参考图。
    最多返回4张，与万相参考图模型的输入上限保持一致。
    """

    reference_paths = []
    reference_labels = []

    character_references = st.session_state[
        "character_reference_images"
    ]

    character_names = shot.get("characters", [])

    if isinstance(character_names, str):
        character_names = [character_names]

    for character_name in character_names:
        name = str(character_name).strip()

        if not name:
            continue

        reference_path = character_references.get(
            name,
            "",
        )

        if reference_path and os.path.exists(reference_path):
            reference_paths.append(reference_path)
            reference_labels.append(name)

        if len(reference_paths) >= 4:
            break

    return reference_paths, reference_labels


def 获取角色首个出场镜头(character_name, result):
    """
    返回角色第一次出场且已生成图片的镜头编号和路径。
    """

    for shot in result.get("shots", []):
        names = shot.get("characters", [])

        if isinstance(names, str):
            names = [names]

        if character_name not in names:
            continue

        shot_number = int(shot["shot_number"])
        image_path = st.session_state[
            "generated_images"
        ].get(shot_number, "")

        if image_path and os.path.exists(image_path):
            return shot_number, image_path

    return None, ""


def 获取镜头角色设定(shot, result):
    """
    根据镜头人物名单，返回对应的完整角色设定。
    """

    character_names = shot.get("characters", [])

    if isinstance(character_names, str):
        character_names = [character_names]

    character_map = {
        str(character.get("name", "")).strip(): character
        for character in result.get("characters", [])
        if isinstance(character, dict)
    }

    matched_characters = []

    for character_name in character_names:
        name = str(character_name).strip()
        character = character_map.get(name)

        if character:
            matched_characters.append(character)

    return matched_characters


def 清除镜头质检(shot_number):
    """
    当镜头文字或图片变化时，删除该镜头旧质检结果。
    """

    st.session_state["image_quality_results"].pop(
        int(shot_number),
        None,
    )


def 清除全部质检():
    """
    角色参考图或整套项目变化后，清除全部旧质检结果。
    """

    st.session_state["image_quality_results"] = {}


def 清除旧有声视频():
    """
    当配音或无声视频变化时，让旧有声视频失效。
    """

    st.session_state["generated_voiced_video_path"] = ""
    st.session_state["generated_voiced_video_meta"] = {}


def 清除旧视频():
    """
    当分镜或图片变化时，让无声视频和有声视频失效。
    """

    st.session_state["generated_video_path"] = ""
    st.session_state["generated_video_meta"] = {}
    清除旧有声视频()


def 清除镜头配音(shot_number):
    """
    当前镜头文案变化后，删除旧配音记录。
    """

    st.session_state["generated_audios"].pop(
        int(shot_number),
        None,
    )
    st.session_state["generated_audio_meta"].pop(
        int(shot_number),
        None,
    )
    清除旧有声视频()


def 获取可配音镜头(result):
    """
    返回存在台词或旁白的镜头。
    """

    voiceable_shots = []

    for shot in result.get("shots", []):
        if 清理配音文本(shot.get("dialogue", "")):
            voiceable_shots.append(int(shot["shot_number"]))

    return voiceable_shots


def 获取缺失配音镜头(result, selected_voice=None):
    """
    返回尚未生成配音，或音色与当前选择不一致的镜头。
    """

    missing_shots = []
    audio_paths = st.session_state["generated_audios"]
    audio_meta = st.session_state["generated_audio_meta"]

    for shot_number in 获取可配音镜头(result):
        audio_path = audio_paths.get(shot_number, "")
        meta = audio_meta.get(shot_number, {})

        voice_mismatch = (
            selected_voice
            and meta.get("voice") != selected_voice
        )

        if (
            not audio_path
            or not os.path.exists(audio_path)
            or voice_mismatch
        ):
            missing_shots.append(shot_number)

    return missing_shots


def 保存当前项目状态():
    """把当前页面中的项目数据自动保存到本地JSON。"""

    if st.session_state.get("ai_result"):
        保存当前项目(st.session_state)



def 保存并重新运行():
    """先保存项目，再让Streamlit重新运行页面。"""

    保存当前项目状态()
    st.rerun()


# =========================
# 初始化页面记忆
# =========================

if "ai_result" not in st.session_state:
    st.session_state["ai_result"] = None

if "generated_images" not in st.session_state:
    st.session_state["generated_images"] = {}

if "generated_image_meta" not in st.session_state:
    st.session_state["generated_image_meta"] = {}

if "image_quality_results" not in st.session_state:
    st.session_state["image_quality_results"] = {}

if "character_reference_images" not in st.session_state:
    st.session_state["character_reference_images"] = {}

if "character_reference_meta" not in st.session_state:
    st.session_state["character_reference_meta"] = {}


if "generated_video_path" not in st.session_state:
    st.session_state["generated_video_path"] = ""

if "generated_video_meta" not in st.session_state:
    st.session_state["generated_video_meta"] = {}

if "generated_audios" not in st.session_state:
    st.session_state["generated_audios"] = {}

if "generated_audio_meta" not in st.session_state:
    st.session_state["generated_audio_meta"] = {}

if "generated_voiced_video_path" not in st.session_state:
    st.session_state["generated_voiced_video_path"] = ""

if "generated_voiced_video_meta" not in st.session_state:
    st.session_state["generated_voiced_video_meta"] = {}

if "current_story" not in st.session_state:
    st.session_state["current_story"] = ""

if "current_style" not in st.session_state:
    st.session_state["current_style"] = ""


# 每次浏览器刷新都会创建新的Streamlit会话。
# 因此在新会话开始时，从磁盘自动恢复上一次项目。
if "project_state_loaded" not in st.session_state:
    saved_project = 加载当前项目()

    if saved_project:
        for state_key, state_value in saved_project.items():
            if state_value is not None:
                st.session_state[state_key] = state_value

    st.session_state["project_state_loaded"] = True


# =========================
# 页面标题
# =========================

st.title("🎬 AI漫剧创作助手")

st.caption(
    "输入原创故事，让AI生成角色、分镜、图片、配音和完整短视频"
)

st.divider()


# =========================
# 本地项目存档
# =========================

with st.sidebar:
    st.subheader("项目存档")

    project_save_path = 获取项目存档路径()

    if st.session_state.get("ai_result"):
        st.success("已启用自动保存")
        st.caption(f"存档位置：{project_save_path}")
        st.caption(
            "刷新网页或重新启动程序后，系统会自动恢复分镜、"
            "角色参考图、图片、配音、质检结果和视频记录。"
        )
    else:
        st.info("当前还没有可保存的项目。")

    clear_project_confirm = st.checkbox(
        "我确认要清空当前项目记录",
        key="clear_project_confirm",
    )

    if st.button(
        "清空当前项目",
        use_container_width=True,
        disabled=not clear_project_confirm,
    ):
        删除当前项目存档()

        for state_key in [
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
        ]:
            st.session_state.pop(state_key, None)

        st.session_state["project_state_loaded"] = True
        st.rerun()


# =========================
# 用户输入
# =========================

story = st.text_area(
    label="请输入一段原创故事",
    height=240,
    value=st.session_state.get("current_story", ""),
    placeholder=(
        "例如：\n"
        "雨夜，一名即将毕业的大学生独自在车站等车。"
        "他在长椅下面发现一封泛黄的信，"
        "收信人竟然是十年后的自己……"
    ),
)

saved_shot_count = len(
    (st.session_state.get("ai_result") or {}).get("shots", [])
) or 6

shot_count = st.slider(
    label="选择分镜数量",
    min_value=4,
    max_value=12,
    value=max(4, min(saved_shot_count, 12)),
    step=1,
)

visual_style_options = [
    "二维漫画",
    "国风漫画",
    "日系动画",
    "写实电影",
    "悬疑暗黑漫画",
    "复古美式漫画",
]

saved_visual_style = st.session_state.get(
    "current_style",
    "",
)

visual_style_index = (
    visual_style_options.index(saved_visual_style)
    if saved_visual_style in visual_style_options
    else 0
)

visual_style = st.selectbox(
    label="选择画面风格",
    options=visual_style_options,
    index=visual_style_index,
)

generate_button = st.button(
    label="使用AI生成分镜",
    type="primary",
    use_container_width=True,
)


# =========================
# 调用AI生成整套分镜
# =========================

if generate_button:

    cleaned_story = story.strip()

    if not cleaned_story:
        st.warning("请先输入一段原创故事。")

    else:
        try:
            with st.spinner(
                "AI正在分析剧情并设计分镜，请稍候……"
            ):
                result = 生成AI分镜(
                    story=cleaned_story,
                    shot_count=shot_count,
                    visual_style=visual_style,
                )

            st.session_state["ai_result"] = result
            st.session_state["generated_images"] = {}
            st.session_state["generated_image_meta"] = {}
            st.session_state["image_quality_results"] = {}
            st.session_state["character_reference_images"] = {}
            st.session_state["character_reference_meta"] = {}
            st.session_state["generated_audios"] = {}
            st.session_state["generated_audio_meta"] = {}
            st.session_state["current_story"] = cleaned_story
            st.session_state["current_style"] = visual_style
            清除旧视频()

            st.success(
                f"AI已生成 {len(result['shots'])} 个分镜。"
            )

        except Exception as error:
            st.error("AI分镜生成失败。")
            st.code(
                str(error),
                language="text",
            )


# =========================
# 显示AI结果
# =========================

result = st.session_state["ai_result"]

if result:

    st.subheader(result["title"])

    with st.container(border=True):
        st.write("**剧情简介**")
        st.write(result["summary"])

    st.subheader("角色设定与参考图")

    st.caption(
        "先为主要角色准备固定参考图。后续生成分镜图片时，"
        "系统会把对应角色参考图一起发送给一致性图片模型。"
    )

    if result["characters"]:
        for character_index, character in enumerate(
            result["characters"],
            start=1,
        ):
            character_name = character["name"]
            reference_path = st.session_state[
                "character_reference_images"
            ].get(character_name, "")
            reference_meta = st.session_state[
                "character_reference_meta"
            ].get(character_name, {})

            with st.container(border=True):
                st.markdown(f"### {character_name}")
                st.write(f"**身份：** {character['identity']}")
                st.write(f"**外貌：** {character['appearance']}")
                st.write(f"**服装：** {character['clothing']}")
                st.write(
                    f"**性格与状态：** {character['personality']}"
                )

                if reference_path and os.path.exists(reference_path):
                    st.image(
                        reference_path,
                        caption=f"{character_name} 当前角色参考图",
                        use_container_width=True,
                    )
                    st.caption(
                        f"参考图来源：{reference_meta.get('provider', '未知')} ｜ "
                        f"模型：{reference_meta.get('model_name', '未知')}"
                    )
                else:
                    st.info(
                        "当前角色还没有参考图。可以让AI生成，"
                        "也可以上传自己满意的人物图片。"
                    )

                generate_reference_button = st.button(
                    label=f"AI生成 {character_name} 角色参考图",
                    key=f"generate_character_reference_{character_index}",
                    use_container_width=True,
                )

                if generate_reference_button:
                    try:
                        with st.spinner(
                            f"正在生成 {character_name} 角色参考图……"
                        ):
                            generated_reference = 生成角色参考图(
                                character=character,
                                visual_style=st.session_state[
                                    "current_style"
                                ],
                            )

                        st.session_state[
                            "character_reference_images"
                        ][character_name] = generated_reference[
                            "saved_path"
                        ]
                        st.session_state[
                            "character_reference_meta"
                        ][character_name] = generated_reference

                        清除全部质检()
                        st.success(
                            f"{character_name} 的角色参考图已生成。"
                        )
                        保存并重新运行()

                    except Exception as error:
                        st.error("角色参考图生成失败。")
                        st.code(str(error), language="text")

                uploaded_reference = st.file_uploader(
                    label=f"上传 {character_name} 的参考图",
                    type=["png", "jpg", "jpeg", "webp", "bmp"],
                    key=f"upload_character_reference_{character_index}",
                )

                if uploaded_reference is not None:
                    save_upload_button = st.button(
                        label=f"保存上传图作为 {character_name} 参考图",
                        key=f"save_character_reference_{character_index}",
                        use_container_width=True,
                    )

                    if save_upload_button:
                        try:
                            upload_result = 保存上传参考图(
                                file_bytes=uploaded_reference.getvalue(),
                                original_name=uploaded_reference.name,
                                character_name=character_name,
                            )

                            st.session_state[
                                "character_reference_images"
                            ][character_name] = upload_result[
                                "saved_path"
                            ]
                            st.session_state[
                                "character_reference_meta"
                            ][character_name] = upload_result

                            清除全部质检()
                            st.success(
                                f"已保存 {character_name} 的上传参考图。"
                            )
                            保存并重新运行()

                        except Exception as error:
                            st.error("上传参考图保存失败。")
                            st.code(str(error), language="text")

                source_shot_number, source_shot_path = (
                    获取角色首个出场镜头(
                        character_name,
                        result,
                    )
                )

                if source_shot_path:
                    copy_shot_button = st.button(
                        label=(
                            f"使用镜头 {source_shot_number} 图片作为 "
                            f"{character_name} 参考图"
                        ),
                        key=f"copy_shot_reference_{character_index}",
                        use_container_width=True,
                    )

                    if copy_shot_button:
                        try:
                            copied_reference = 复制为角色参考图(
                                source_path=source_shot_path,
                                character_name=character_name,
                            )

                            st.session_state[
                                "character_reference_images"
                            ][character_name] = copied_reference[
                                "saved_path"
                            ]
                            st.session_state[
                                "character_reference_meta"
                            ][character_name] = copied_reference

                            清除全部质检()
                            st.success(
                                f"已将镜头 {source_shot_number} 图片设为参考图。"
                            )
                            保存并重新运行()

                        except Exception as error:
                            st.error("复制分镜图片失败。")
                            st.code(str(error), language="text")

                if reference_path and os.path.exists(reference_path):
                    clear_reference_button = st.button(
                        label=f"清除 {character_name} 当前参考图",
                        key=f"clear_character_reference_{character_index}",
                        use_container_width=True,
                    )

                    if clear_reference_button:
                        st.session_state[
                            "character_reference_images"
                        ].pop(character_name, None)
                        st.session_state[
                            "character_reference_meta"
                        ].pop(character_name, None)
                        清除全部质检()
                        st.success(
                            f"已清除 {character_name} 的参考图记录。"
                        )
                        保存并重新运行()
    else:
        st.info("AI没有单独返回角色设定。")

    available_reference_count = sum(
        1
        for reference_path in st.session_state[
            "character_reference_images"
        ].values()
        if reference_path and os.path.exists(reference_path)
    )

    use_character_references = st.checkbox(
        label="生成分镜图片时启用角色参考图一致性",
        value=True,
        disabled=available_reference_count == 0,
        key="use_character_references",
    )

    if available_reference_count:
        st.success(
            f"当前已准备 {available_reference_count} 个角色参考图。"
        )
        st.caption(
            "已有分镜图片不会自动变化。需要使用参考图重画时，"
            "可以单独点击重新生成，或在批量生成区域勾选重画全部镜头。"
        )

    # =========================
    # 单独重新生成某个分镜
    # =========================

    st.subheader("单镜头AI重做")

    st.caption(
        "选择一个镜头并填写修改要求，AI只会重新设计这个镜头。"
    )

    shot_indexes = list(range(len(result["shots"])))

    selected_shot_index = st.selectbox(
        label="选择需要重新生成的镜头",
        options=shot_indexes,
        format_func=lambda index: (
            f"镜头 {index + 1}｜"
            f"{result['shots'][index]['story_function']}"
        ),
    )

    modification_request = st.text_area(
        label="填写修改要求",
        height=110,
        placeholder=(
            "例如：加强雨夜的压迫感，改成主角第一视角，"
            "保持角色服装和后续剧情不变。"
        ),
    )

    regenerate_button = st.button(
        label=f"重新生成镜头 {selected_shot_index + 1}",
        use_container_width=True,
    )

    if regenerate_button:
        try:
            with st.spinner(
                f"AI正在重新设计镜头 "
                f"{selected_shot_index + 1}，请稍候……"
            ):
                regenerated_shot = 重新生成单个分镜(
                    story=st.session_state["current_story"],
                    visual_style=st.session_state["current_style"],
                    full_result=result,
                    shot_index=selected_shot_index,
                    modification_request=modification_request,
                )

            st.session_state["ai_result"]["shots"][
                selected_shot_index
            ] = regenerated_shot

            shot_number = selected_shot_index + 1

            # 镜头内容变化后，旧图和旧视频都作废
            st.session_state["generated_images"].pop(
                shot_number,
                None,
            )
            st.session_state["generated_image_meta"].pop(
                shot_number,
                None,
            )
            清除镜头质检(shot_number)
            清除镜头配音(shot_number)
            清除旧视频()

            st.success(
                f"镜头 {shot_number} 已重新生成，"
                "请在下方查看。"
            )

        except Exception as error:
            st.error("单镜头重新生成失败。")
            st.code(
                str(error),
                language="text",
            )

    st.divider()

    # =========================
    # 批量生成分镜图片
    # =========================

    st.subheader("批量生成分镜图片")

    missing_shots = 获取缺失图片镜头(result)

    regenerate_all_images = st.checkbox(
        label="重画全部镜头图片（包括已经生成的图片）",
        value=False,
        key="regenerate_all_images_with_reference",
        help="勾选后会重新调用图片模型并产生新的图片费用。",
    )

    if regenerate_all_images:
        target_shots = [
            int(shot["shot_number"])
            for shot in result["shots"]
        ]
        st.warning(
            "本次将重新生成全部镜头图片。旧文件仍保留在硬盘中，"
            "但网页会改用新图片。"
        )
    else:
        target_shots = missing_shots

        if missing_shots:
            missing_text = "、".join(
                str(number) for number in missing_shots
            )
            st.info(
                f"还缺少镜头 {missing_text} 的图片。"
            )
        else:
            st.success("全部分镜图片已经准备完成。")

    batch_generate_button = st.button(
        label=(
            "批量重画全部镜头图片"
            if regenerate_all_images
            else (
                "批量生成全部缺失图片"
                if target_shots
                else "全部图片已生成"
            )
        ),
        use_container_width=True,
        disabled=not target_shots,
    )

    if batch_generate_button:
        progress_bar = st.progress(0)
        status_text = st.empty()
        failed_items = []
        total_target = len(target_shots)

        shots_by_number = {
            int(shot["shot_number"]): shot
            for shot in result["shots"]
        }

        for current_index, shot_number in enumerate(
            target_shots,
            start=1,
        ):
            current_shot = shots_by_number[shot_number]
            status_text.write(
                f"正在生成镜头 {shot_number} 图片 "
                f"（{current_index}/{total_target}）……"
            )

            try:
                if use_character_references:
                    reference_paths, reference_labels = (
                        获取镜头参考图列表(current_shot)
                    )
                else:
                    reference_paths, reference_labels = [], []

                image_result = 生成单张分镜图(
                    prompt=current_shot["image_prompt"],
                    shot_number=shot_number,
                    reference_images=reference_paths,
                    reference_labels=reference_labels,
                )

                st.session_state["generated_images"][
                    shot_number
                ] = image_result["saved_path"]

                st.session_state["generated_image_meta"][
                    shot_number
                ] = image_result
                清除镜头质检(shot_number)

            except Exception as error:
                failed_items.append(
                    f"镜头 {shot_number}：{error}"
                )

            progress_bar.progress(
                current_index / total_target
            )

        清除旧视频()
        status_text.empty()

        if failed_items:
            st.error("部分图片生成失败。")
            st.code(
                "\n\n".join(failed_items),
                language="text",
            )
        else:
            st.success("本次批量图片生成已经完成。")

    st.divider()

    # =========================
    # 视觉质检智能体
    # =========================

    st.subheader("视觉质检智能体")

    st.caption(
        "视觉模型会检查剧情匹配、角色一致性、构图、肢体结构、"
        "乱码和水印，并给出可直接用于重画的修复提示词。"
    )

    try:
        default_quality_score = 读取质检配置()["pass_score"]
    except Exception:
        default_quality_score = 75

    quality_pass_score = st.slider(
        label="质检合格分数线",
        min_value=60,
        max_value=95,
        value=int(default_quality_score),
        step=5,
        key="quality_pass_score_slider",
    )

    quality_ready_shots = []

    for quality_shot in result["shots"]:
        quality_shot_number = int(quality_shot["shot_number"])
        quality_image_path = st.session_state[
            "generated_images"
        ].get(quality_shot_number, "")

        if quality_image_path and os.path.exists(quality_image_path):
            quality_ready_shots.append(quality_shot_number)

    quality_batch_button = st.button(
        label=(
            "批量质检全部已生成图片"
            if quality_ready_shots
            else "请先生成分镜图片"
        ),
        use_container_width=True,
        disabled=not quality_ready_shots,
    )

    if quality_batch_button:
        progress_bar = st.progress(0)
        status_text = st.empty()
        quality_errors = []
        quality_shots_by_number = {
            int(item["shot_number"]): item
            for item in result["shots"]
        }

        for quality_index, quality_shot_number in enumerate(
            quality_ready_shots,
            start=1,
        ):
            quality_shot = quality_shots_by_number[
                quality_shot_number
            ]
            quality_image_path = st.session_state[
                "generated_images"
            ][quality_shot_number]

            status_text.write(
                f"正在质检镜头 {quality_shot_number} "
                f"（{quality_index}/{len(quality_ready_shots)}）……"
            )

            try:
                if use_character_references:
                    quality_reference_paths, quality_reference_labels = (
                        获取镜头参考图列表(quality_shot)
                    )
                else:
                    quality_reference_paths, quality_reference_labels = [], []

                quality_result = 质检单张分镜图(
                    image_path=quality_image_path,
                    shot=quality_shot,
                    characters=获取镜头角色设定(
                        quality_shot,
                        result,
                    ),
                    visual_style=st.session_state["current_style"],
                    reference_images=quality_reference_paths,
                    reference_labels=quality_reference_labels,
                    pass_score=quality_pass_score,
                )

                st.session_state["image_quality_results"][
                    quality_shot_number
                ] = quality_result

            except Exception as error:
                quality_errors.append(
                    f"镜头 {quality_shot_number}：{error}"
                )

            progress_bar.progress(
                quality_index / len(quality_ready_shots)
            )

        status_text.empty()

        if quality_errors:
            st.error("部分镜头质检失败。")
            st.code(
                "\n\n".join(quality_errors),
                language="text",
            )
        else:
            st.success("全部已生成图片质检完成。")

    current_quality_results = st.session_state[
        "image_quality_results"
    ]

    available_quality_results = [
        current_quality_results[number]
        for number in quality_ready_shots
        if number in current_quality_results
    ]

    if available_quality_results:
        average_score = round(
            sum(item["total_score"] for item in available_quality_results)
            / len(available_quality_results),
            1,
        )
        passed_count = sum(
            1 for item in available_quality_results if item["passed"]
        )
        failed_numbers = [
            number
            for number in quality_ready_shots
            if number in current_quality_results
            and not current_quality_results[number]["passed"]
        ]

        summary_column_1, summary_column_2, summary_column_3 = st.columns(3)

        with summary_column_1:
            st.metric("已质检镜头", len(available_quality_results))

        with summary_column_2:
            st.metric("平均分", average_score)

        with summary_column_3:
            st.metric("合格数量", passed_count)

        if failed_numbers:
            failed_text = "、".join(str(number) for number in failed_numbers)
            st.warning(
                f"镜头 {failed_text} 低于当前合格线，"
                "可在对应图片下方查看问题并按建议重画。"
            )
        else:
            st.success("当前已质检镜头全部达到合格线。")

    st.divider()

    # =========================
    # 分镜结果及单张生图
    # =========================

    st.subheader("AI分镜结果")

    for shot in result["shots"]:

        shot_number = int(shot["shot_number"])
        current_image_path = st.session_state[
            "generated_images"
        ].get(
            shot_number,
            "",
        )
        current_image_meta = st.session_state[
            "generated_image_meta"
        ].get(
            shot_number,
            {},
        )

        character_names = shot["characters"]

        if isinstance(character_names, list):
            character_text = "、".join(character_names)
        else:
            character_text = str(character_names)

        with st.container(border=True):

            st.markdown(
                f"### 镜头 {shot_number}｜"
                f"{shot['story_function']}"
            )

            column_1, column_2 = st.columns(2)

            with column_1:
                st.write(
                    f"**建议时长：** "
                    f"{shot['duration_seconds']}秒"
                )
                st.write(f"**景别：** {shot['shot_size']}")

            with column_2:
                st.write(f"**人物：** {character_text or '无'}")
                st.write(
                    f"**运镜：** {shot['camera_movement']}"
                )

            st.write(f"**场景：** {shot['scene']}")
            st.write(f"**动作：** {shot['action']}")
            st.write(f"**情绪氛围：** {shot['emotion']}")
            st.write(
                f"**画面描述：** "
                f"{shot['visual_description']}"
            )
            st.write(
                f"**台词或旁白：** {shot['dialogue']}"
            )

            with st.expander("查看绘图提示词"):
                st.write(shot["image_prompt"])

            if (
                current_image_path
                and os.path.exists(current_image_path)
            ):
                button_label = (
                    f"重新生成镜头 {shot_number} 图片"
                )
            else:
                button_label = (
                    f"生成镜头 {shot_number} 图片"
                )

            if st.button(
                label=button_label,
                key=f"generate_image_{shot_number}",
                use_container_width=True,
            ):
                try:
                    with st.spinner(
                        f"正在为镜头 {shot_number} "
                        "生成图片，请稍候……"
                    ):
                        if use_character_references:
                            reference_paths, reference_labels = (
                                获取镜头参考图列表(shot)
                            )
                        else:
                            reference_paths, reference_labels = [], []

                        image_result = 生成单张分镜图(
                            prompt=shot["image_prompt"],
                            shot_number=shot_number,
                            reference_images=reference_paths,
                            reference_labels=reference_labels,
                        )

                    st.session_state["generated_images"][
                        shot_number
                    ] = image_result["saved_path"]

                    st.session_state["generated_image_meta"][
                        shot_number
                    ] = image_result
                    清除镜头质检(shot_number)

                    清除旧视频()

                    st.success(
                        f"镜头 {shot_number} 图片生成成功。"
                    )

                    current_image_path = image_result[
                        "saved_path"
                    ]
                    current_image_meta = image_result

                except Exception as error:
                    st.error(
                        f"镜头 {shot_number} 图片生成失败。"
                    )
                    st.code(
                        str(error),
                        language="text",
                    )

            if (
                current_image_path
                and os.path.exists(current_image_path)
            ):
                st.image(
                    current_image_path,
                    caption=f"镜头 {shot_number} 生成图片",
                    use_container_width=True,
                )

                provider_text = current_image_meta.get(
                    "provider",
                    "未知平台",
                )
                model_text = current_image_meta.get(
                    "model_name",
                    "未知模型",
                )

                reference_count = current_image_meta.get(
                    "reference_count",
                    0,
                )

                reference_text = (
                    f" ｜ 使用参考图：{reference_count}张"
                    if reference_count
                    else " ｜ 未使用角色参考图"
                )

                st.caption(
                    f"图片来源：{provider_text} ｜ "
                    f"模型：{model_text}{reference_text}"
                )

                try:
                    with open(
                        current_image_path,
                        "rb",
                    ) as image_file:
                        image_bytes = image_file.read()

                    st.download_button(
                        label=f"下载镜头 {shot_number} 图片",
                        data=image_bytes,
                        file_name=os.path.basename(
                            current_image_path
                        ),
                        mime="image/png",
                        key=f"download_image_{shot_number}",
                        use_container_width=True,
                    )

                except OSError:
                    st.warning(
                        "图片已显示，但本地读取下载失败。"
                    )

                quality_result = st.session_state[
                    "image_quality_results"
                ].get(shot_number)

                quality_button_column, repaint_button_column = st.columns(2)

                with quality_button_column:
                    run_quality_button = st.button(
                        label=f"AI质检镜头 {shot_number}",
                        key=f"quality_check_{shot_number}",
                        use_container_width=True,
                    )

                with repaint_button_column:
                    repaint_by_quality_button = st.button(
                        label=f"按质检建议重画镜头 {shot_number}",
                        key=f"repaint_by_quality_{shot_number}",
                        use_container_width=True,
                        disabled=not quality_result,
                    )

                if run_quality_button:
                    try:
                        with st.spinner(
                            f"视觉质检智能体正在检查镜头 {shot_number}……"
                        ):
                            if use_character_references:
                                quality_reference_paths, quality_reference_labels = (
                                    获取镜头参考图列表(shot)
                                )
                            else:
                                quality_reference_paths, quality_reference_labels = [], []

                            quality_result = 质检单张分镜图(
                                image_path=current_image_path,
                                shot=shot,
                                characters=获取镜头角色设定(
                                    shot,
                                    result,
                                ),
                                visual_style=st.session_state["current_style"],
                                reference_images=quality_reference_paths,
                                reference_labels=quality_reference_labels,
                                pass_score=quality_pass_score,
                            )

                        st.session_state["image_quality_results"][
                            shot_number
                        ] = quality_result
                        st.success(
                            f"镜头 {shot_number} 质检完成。"
                        )
                        保存并重新运行()

                    except Exception as error:
                        st.error(
                            f"镜头 {shot_number} 视觉质检失败。"
                        )
                        st.code(str(error), language="text")

                if repaint_by_quality_button and quality_result:
                    try:
                        optimized_prompt = (
                            f"{shot['image_prompt']}\n\n"
                            "【视觉质检修复要求】\n"
                            f"{quality_result['improvement_prompt']}\n"
                            "必须保持原剧情、角色身份、时间、地点和目标画风不变；"
                            "禁止乱码、字幕、水印、Logo、多余文字、重复肢体和畸形手部。"
                        )

                        with st.spinner(
                            f"正在根据质检建议重画镜头 {shot_number}……"
                        ):
                            if use_character_references:
                                repaint_reference_paths, repaint_reference_labels = (
                                    获取镜头参考图列表(shot)
                                )
                            else:
                                repaint_reference_paths, repaint_reference_labels = [], []

                            repainted_image_result = 生成单张分镜图(
                                prompt=optimized_prompt,
                                shot_number=shot_number,
                                reference_images=repaint_reference_paths,
                                reference_labels=repaint_reference_labels,
                            )

                        st.session_state["generated_images"][
                            shot_number
                        ] = repainted_image_result["saved_path"]
                        st.session_state["generated_image_meta"][
                            shot_number
                        ] = repainted_image_result
                        清除镜头质检(shot_number)
                        清除旧视频()

                        st.success(
                            f"镜头 {shot_number} 已按质检建议重画。"
                            "请再次点击AI质检确认效果。"
                        )
                        保存并重新运行()

                    except Exception as error:
                        st.error(
                            f"镜头 {shot_number} 按建议重画失败。"
                        )
                        st.code(str(error), language="text")

                quality_result = st.session_state[
                    "image_quality_results"
                ].get(shot_number)

                if quality_result:
                    st.markdown("#### AI视觉质检结果")

                    score_column, recommendation_column, model_column = st.columns(3)

                    with score_column:
                        st.metric(
                            "总分",
                            f"{quality_result['total_score']}/100",
                        )

                    with recommendation_column:
                        st.metric(
                            "处理建议",
                            quality_result["recommendation"],
                        )

                    with model_column:
                        st.metric(
                            "质检模型",
                            quality_result["model_name"],
                        )

                    st.progress(
                        quality_result["total_score"] / 100
                    )
                    st.write(
                        f"**质检总结：** {quality_result['summary']}"
                    )

                    dimension_names = [
                        ("剧情匹配", "story_match"),
                        ("角色一致", "character_consistency"),
                        ("构图风格", "composition_style"),
                        ("技术质量", "technical_quality"),
                        ("文字水印", "text_watermark"),
                    ]
                    dimension_columns = st.columns(5)

                    for dimension_column, (dimension_label, dimension_key) in zip(
                        dimension_columns,
                        dimension_names,
                    ):
                        with dimension_column:
                            st.metric(
                                dimension_label,
                                quality_result["dimensions"][dimension_key],
                            )

                    if quality_result["problems"]:
                        with st.expander("查看发现的问题", expanded=True):
                            for problem in quality_result["problems"]:
                                st.write(f"- {problem}")

                    if quality_result["character_findings"]:
                        with st.expander("查看角色一致性结论"):
                            for finding in quality_result["character_findings"]:
                                st.write(f"- {finding}")

                    if quality_result["strengths"]:
                        with st.expander("查看画面优点"):
                            for strength in quality_result["strengths"]:
                                st.write(f"- {strength}")

                    with st.expander("查看AI重画修复提示词"):
                        st.write(quality_result["improvement_prompt"])

    st.divider()

    # =========================
    # 本地合成无声视频
    # =========================

    st.subheader("本地合成无声短视频")

    st.caption(
        "这一步不会调用视频模型，不会产生额外模型费用。"
        "程序会让静态图片产生推进、横移和拉远效果，并自动加入字幕。"
    )

    video_column_1, video_column_2 = st.columns(2)

    with video_column_1:
        video_aspect_ratio = st.selectbox(
            label="视频画面比例",
            options=[
                "竖屏 9:16",
                "方形 1:1",
                "横屏 16:9",
            ],
            index=0,
        )

    with video_column_2:
        video_fps = st.selectbox(
            label="视频流畅度",
            options=[12, 20, 24],
            index=1,
            format_func=lambda value: f"{value} FPS",
        )

    show_subtitles = st.checkbox(
        label="在视频中加入台词或旁白字幕",
        value=True,
    )

    current_missing_shots = 获取缺失图片镜头(result)
    all_images_ready = not current_missing_shots

    if not all_images_ready:
        missing_text = "、".join(
            str(number)
            for number in current_missing_shots
        )
        st.warning(
            f"还不能合成视频。请先生成镜头 "
            f"{missing_text} 的图片。"
        )

    create_video_button = st.button(
        label="自动合成无声短视频",
        type="primary",
        use_container_width=True,
        disabled=not all_images_ready,
    )

    if create_video_button:
        video_progress = st.progress(0)
        video_status = st.empty()

        def 更新视频进度(done, total, shot_number):
            video_progress.progress(done / total)
            video_status.write(
                f"已处理镜头 {shot_number} "
                f"（{done}/{total}），正在继续合成……"
            )

        try:
            video_status.write(
                "正在启动本地视频编码，请稍候……"
            )

            video_result = 生成本地漫剧视频(
                result=result,
                image_paths=st.session_state[
                    "generated_images"
                ],
                aspect_ratio=video_aspect_ratio,
                fps=video_fps,
                show_subtitles=show_subtitles,
                progress_callback=更新视频进度,
            )

            st.session_state["generated_video_path"] = (
                video_result["saved_path"]
            )
            st.session_state["generated_video_meta"] = (
                video_result
            )

            video_progress.progress(1.0)
            video_status.empty()
            st.success("无声短视频合成成功。")

        except Exception as error:
            video_status.empty()
            st.error("本地视频合成失败。")
            st.code(
                str(error),
                language="text",
            )

    generated_video_path = st.session_state[
        "generated_video_path"
    ]
    generated_video_meta = st.session_state[
        "generated_video_meta"
    ]

    if (
        generated_video_path
        and os.path.exists(generated_video_path)
    ):
        st.video(generated_video_path)

        duration_text = generated_video_meta.get(
            "duration_seconds",
            "未知",
        )
        resolution_text = (
            f"{generated_video_meta.get('width', '')}×"
            f"{generated_video_meta.get('height', '')}"
        )
        fps_text = generated_video_meta.get(
            "fps",
            "未知",
        )

        st.caption(
            f"视频时长：{duration_text}秒 ｜ "
            f"分辨率：{resolution_text} ｜ "
            f"帧率：{fps_text} FPS ｜ 当前为无声视频"
        )

        try:
            with open(
                generated_video_path,
                "rb",
            ) as video_file:
                video_bytes = video_file.read()

            st.download_button(
                label="下载无声短视频",
                data=video_bytes,
                file_name=os.path.basename(
                    generated_video_path
                ),
                mime="video/mp4",
                use_container_width=True,
            )

        except OSError:
            st.warning("视频已经生成，但读取下载失败。")

    st.divider()

    # =========================
    # AI配音与有声视频
    # =========================

    st.subheader("AI旁白与有声短视频")

    st.caption(
        "使用阿里云百炼语音模型，把每个镜头的台词或旁白生成配音，"
        "再与刚才的无声视频合成为完整有声视频。"
    )

    voice_labels = list(默认音色选项.keys())

    selected_voice_label = st.selectbox(
        label="选择旁白音色",
        options=voice_labels,
        index=(
            voice_labels.index("Eldric Sage｜沉稳男声")
            if "Eldric Sage｜沉稳男声" in voice_labels
            else 0
        ),
    )

    selected_voice = 默认音色选项[
        selected_voice_label
    ]

    voiceable_shots = 获取可配音镜头(result)
    missing_audio_shots = 获取缺失配音镜头(
        result,
        selected_voice=selected_voice,
    )

    if not voiceable_shots:
        st.info(
            "当前所有镜头的台词或旁白都是“无”，"
            "暂时没有需要生成的配音。"
        )
    elif missing_audio_shots:
        missing_audio_text = "、".join(
            str(number)
            for number in missing_audio_shots
        )
        st.info(
            f"还需要生成镜头 {missing_audio_text} 的配音。"
        )
    else:
        st.success("当前音色的全部镜头配音已准备完成。")

    batch_audio_button = st.button(
        label=(
            "批量生成全部缺失配音"
            if missing_audio_shots
            else "全部配音已生成"
        ),
        use_container_width=True,
        disabled=not missing_audio_shots,
    )

    if batch_audio_button:
        audio_progress = st.progress(0)
        audio_status = st.empty()
        failed_audio_items = []
        total_audio_count = len(missing_audio_shots)

        shots_by_number = {
            int(shot["shot_number"]): shot
            for shot in result["shots"]
        }

        for current_index, shot_number in enumerate(
            missing_audio_shots,
            start=1,
        ):
            current_shot = shots_by_number[shot_number]
            audio_status.write(
                f"正在生成镜头 {shot_number} 配音 "
                f"（{current_index}/{total_audio_count}）……"
            )

            try:
                audio_result = 生成单镜头配音(
                    text=current_shot.get("dialogue", ""),
                    shot_number=shot_number,
                    voice=selected_voice,
                )

                st.session_state["generated_audios"][
                    shot_number
                ] = audio_result["saved_path"]

                st.session_state["generated_audio_meta"][
                    shot_number
                ] = audio_result

            except Exception as error:
                failed_audio_items.append(
                    f"镜头 {shot_number}：{error}"
                )

            audio_progress.progress(
                current_index / total_audio_count
            )

        清除旧有声视频()
        audio_status.empty()

        if failed_audio_items:
            st.error("部分配音生成失败。")
            st.code(
                "\n\n".join(failed_audio_items),
                language="text",
            )
        else:
            st.success("全部缺失配音已经生成完成。")

    if voiceable_shots:
        with st.expander("试听和单独重做镜头配音"):
            shots_by_number = {
                int(shot["shot_number"]): shot
                for shot in result["shots"]
            }

            for shot_number in voiceable_shots:
                current_shot = shots_by_number[shot_number]
                audio_path = st.session_state[
                    "generated_audios"
                ].get(shot_number, "")
                audio_meta = st.session_state[
                    "generated_audio_meta"
                ].get(shot_number, {})

                st.markdown(f"#### 镜头 {shot_number}")
                st.write(
                    清理配音文本(
                        current_shot.get("dialogue", "")
                    )
                )

                if audio_path and os.path.exists(audio_path):
                    st.audio(audio_path)
                    st.caption(
                        f"模型：{audio_meta.get('model_name', '未知')} ｜ "
                        f"音色：{audio_meta.get('voice', '未知')}"
                    )

                regenerate_audio_button = st.button(
                    label=(
                        f"重新生成镜头 {shot_number} 配音"
                        if audio_path and os.path.exists(audio_path)
                        else f"生成镜头 {shot_number} 配音"
                    ),
                    key=f"regenerate_audio_{shot_number}",
                    use_container_width=True,
                )

                if regenerate_audio_button:
                    try:
                        with st.spinner(
                            f"正在生成镜头 {shot_number} 配音……"
                        ):
                            audio_result = 生成单镜头配音(
                                text=current_shot.get(
                                    "dialogue",
                                    "",
                                ),
                                shot_number=shot_number,
                                voice=selected_voice,
                            )

                        st.session_state["generated_audios"][
                            shot_number
                        ] = audio_result["saved_path"]

                        st.session_state["generated_audio_meta"][
                            shot_number
                        ] = audio_result

                        清除旧有声视频()
                        st.success(
                            f"镜头 {shot_number} 配音生成成功。"
                        )

                    except Exception as error:
                        st.error(
                            f"镜头 {shot_number} 配音生成失败。"
                        )
                        st.code(
                            str(error),
                            language="text",
                        )

                st.divider()

    current_silent_video_path = st.session_state[
        "generated_video_path"
    ]

    current_missing_audio = 获取缺失配音镜头(
        result,
        selected_voice=selected_voice,
    )

    silent_video_ready = (
        current_silent_video_path
        and os.path.exists(current_silent_video_path)
    )

    all_audio_ready = (
        bool(voiceable_shots)
        and not current_missing_audio
    )

    if not silent_video_ready:
        st.warning(
            "请先在上方完成‘本地合成无声短视频’，"
            "再合成有声视频。"
        )

    audio_volume = st.slider(
        label="旁白音量",
        min_value=0.5,
        max_value=1.5,
        value=1.0,
        step=0.1,
    )

    create_voiced_video_button = st.button(
        label="合成完整有声短视频",
        type="primary",
        use_container_width=True,
        disabled=(
            not silent_video_ready
            or not all_audio_ready
        ),
    )

    if create_voiced_video_button:
        try:
            with st.spinner(
                "正在把逐镜头配音与视频合成，请稍候……"
            ):
                voiced_video_result = 合成有声漫剧视频(
                    silent_video_path=current_silent_video_path,
                    result=result,
                    audio_paths=st.session_state[
                        "generated_audios"
                    ],
                    volume=audio_volume,
                )

            st.session_state[
                "generated_voiced_video_path"
            ] = voiced_video_result["saved_path"]

            st.session_state[
                "generated_voiced_video_meta"
            ] = voiced_video_result

            st.success("完整有声短视频合成成功。")

        except Exception as error:
            st.error("有声视频合成失败。")
            st.code(
                str(error),
                language="text",
            )

    generated_voiced_video_path = st.session_state[
        "generated_voiced_video_path"
    ]
    generated_voiced_video_meta = st.session_state[
        "generated_voiced_video_meta"
    ]

    if (
        generated_voiced_video_path
        and os.path.exists(generated_voiced_video_path)
    ):
        st.video(generated_voiced_video_path)

        st.caption(
            f"有声视频时长："
            f"{generated_voiced_video_meta.get('duration_seconds', '未知')}秒 ｜ "
            f"镜头数量："
            f"{generated_voiced_video_meta.get('shot_count', '未知')} ｜ "
            "音频已按镜头顺序自动排列"
        )

        try:
            with open(
                generated_voiced_video_path,
                "rb",
            ) as video_file:
                voiced_video_bytes = video_file.read()

            st.download_button(
                label="下载完整有声短视频",
                data=voiced_video_bytes,
                file_name=os.path.basename(
                    generated_voiced_video_path
                ),
                mime="video/mp4",
                use_container_width=True,
            )

        except OSError:
            st.warning(
                "有声视频已经生成，但读取下载失败。"
            )

    st.divider()

    # =========================
    # 下载分镜文本和JSON
    # =========================

    text_content = 分镜转文字(result)

    json_content = json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
    )

    st.subheader("下载分镜数据")

    download_column_1, download_column_2 = st.columns(2)

    with download_column_1:
        st.download_button(
            label="下载分镜文档",
            data=text_content,
            file_name="AI分镜脚本.txt",
            mime="text/plain",
            use_container_width=True,
        )

    with download_column_2:
        st.download_button(
            label="下载JSON数据",
            data=json_content,
            file_name="AI分镜数据.json",
            mime="application/json",
            use_container_width=True,
        )


# 页面每次正常运行结束时都自动保存一次。
# 这样浏览器刷新、关闭后重新打开，或程序重启后都能恢复。
try:
    保存当前项目状态()
except Exception as save_error:
    st.sidebar.warning(
        f"项目自动保存失败：{save_error}"
    )


st.divider()

st.caption(
    "当前版本：项目自动存档，大语言模型生成分镜，图片模型生成画面，"
    "语音模型生成旁白，本地程序合成完整有声短视频。"
)

# ===== 流程导演 Agent：自动安装区域开始 =====
st.divider()
_workflow_report = 渲染流程导演面板(st.session_state)
st.divider()
渲染求职作品面板(st.session_state, _workflow_report)
st.divider()
渲染发布准备面板(st.session_state, _workflow_report)
# ===== 流程导演 Agent：自动安装区域结束 =====
