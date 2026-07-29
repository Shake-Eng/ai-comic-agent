# 源代码清单

## `ai_service.py`

- `获取配置`
- `创建客户端`
- `提取_json文本`
- `整理人物列表`
- `整理时长`
- `检查并整理结果`
- `生成AI分镜`
- `重新生成单个分镜`

## `app.py`

- `分镜转文字`
- `获取缺失图片镜头`
- `获取镜头参考图列表`
- `获取角色首个出场镜头`
- `获取镜头角色设定`
- `清除镜头质检`
- `清除全部质检`
- `清除旧有声视频`
- `清除旧视频`
- `清除镜头配音`
- `获取可配音镜头`
- `获取缺失配音镜头`
- `保存当前项目状态`
- `保存并重新运行`

## `demo_guard.py`

- `demo_mode_enabled`
- `ensure_paid_calls_allowed`

## `image_service.py`

- `读取图片配置`
- `获取项目目录`
- `获取分镜图片目录`
- `获取角色参考图目录`
- `清理文件名`
- `下载图片到本地`
- `图片转DataURL`
- `保存上传参考图`
- `复制为角色参考图`
- `从百炼返回中寻找图片地址`
- `调用百炼同步图像接口`
- `调用百炼文生图`
- `调用兼容OpenAI文生图`
- `生成角色参考图`
- `调用百炼参考生图`
- `调用兼容OpenAI参考生图`
- `生成单张分镜图`

## `portfolio_agent.py`

- `_first_value`
- `_safe_env_keys`
- `_python_files`
- `_analyze_python_file`
- `_project_stats`
- `_architecture_mermaid`
- `_readme`
- `_architecture_doc`
- `_test_report`
- `_resume_doc`
- `_interview_doc`
- `_source_inventory`
- `generate_portfolio_materials`
- `render_portfolio_panel`

## `project_service.py`

- `获取项目根目录`
- `获取项目存档路径`
- `_转换为可保存数据`
- `_恢复整数键字典`
- `_仅保留存在的文件记录`
- `构建项目存档`
- `保存当前项目`
- `加载当前项目`
- `删除当前项目存档`

## `publish_agent.py`

- `_relative`
- `_is_skipped`
- `_candidate_source_files`
- `_line_number`
- `_safe_preview`
- `_is_placeholder`
- `scan_text`
- `scan_tree`
- `_sanitize_text`
- `_env_keys`
- `_env_example`
- `_top_level_imports`
- `_local_module_names`
- `_package_version`
- `build_requirements`
- `_gitignore`
- `_dockerignore`
- `_dockerfile`
- `_compose`
- `_streamlit_config`
- `_ci_workflow`
- `_preflight_script`
- `_deployment_doc`
- `_github_doc`
- `_security_doc`
- `_public_readme`
- `_license_note`
- `_write_text`
- `_copy_source_files`
- `_compile_public_python`
- `_zip_public_repo`
- `_run_preflight`
- `generate_public_release`
- `analyze_release_readiness`
- `_issue_rows`
- `render_publish_panel`

## `quality_service.py`

- `读取质检配置`
- `图片转压缩DataURL`
- `提取JSON`
- `限制分数`
- `整理字符串列表`
- `整理质检结果`
- `构建角色说明`
- `质检单张分镜图`

## `tts_service.py`

- `读取语音配置`
- `获取语音输出目录`
- `清理配音文本`
- `从任意结构寻找音频地址`
- `从任意结构寻找Base64音频`
- `根据地址推断后缀`
- `生成单镜头配音`

## `video_service.py`

- `获取视频输出目录`
- `清理文件名`
- `寻找中文字体`
- `加载字体`
- `按比例铺满`
- `按比例完整放入`
- `创建基础画布`
- `计算文本宽度`
- `自动换行`
- `创建字幕图层`
- `应用镜头运动`
- `应用柔和转场`
- `生成本地漫剧视频`
- `创建本地静音WAV`
- `合成有声漫剧视频`

## `workflow_agent.py`

- `_as_plain_mapping`
- `_first_value`
- `_load_archive`
- `merge_project_state`
- `_path_exists`
- `_normalize_indexed_mapping`
- `_valid_file_mapping`
- `_valid_reference_mapping`
- `_shot_number`
- `_shot_dialogue`
- `_quality_score`
- `_quality_passed`
- `_read_pass_score`
- `_stage_status`
- `_find_quality_mapping`
- `_image_fingerprint`
- `_load_manual_approvals`
- `_manual_approval_valid`
- `save_manual_approvals`
- `revoke_manual_approvals`
- `analyze_workflow`
- `save_decision_log`
- `_status_icon`
- `render_workflow_director_panel`
