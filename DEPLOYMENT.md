# 部署说明

## 1. 本地直接运行

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# 打开 .env 填写自己的密钥
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## 2. Docker 运行（推荐用于演示）

先复制配置：

```powershell
Copy-Item .env.example .env
```

填写 `.env` 后运行：

```powershell
docker compose up --build
```

浏览器访问：`http://localhost:8501`

运行数据会保存到本机的 `runtime_data` 与 `runtime_output`，容器重建后不会丢失。

## 3. 上线前检查

```powershell
python scripts/preflight_check.py
```

必须看到 `PRE-FLIGHT PASSED`。上线环境需要：

- Python 3.12；
- FFmpeg；
- 可持久化的 `数据` 与 `输出` 目录；
- 通过平台 Secret/Environment Variables 注入密钥，不能上传真实 `.env`；
- 对公开演示设置预算、限流和清空数据机制。

## 4. 当前部署边界

图片、视觉质检和 TTS 会产生第三方模型调用费用。公开演示前应先增加登录、调用次数限制或 Demo 模式。若部署平台文件系统是临时的，应连接对象存储或挂载持久卷。


## 5. 推荐的首次在线部署

首次部署只设置：

```toml
DEMO_MODE = "true"
```

不要配置任何真实模型密钥。先确认页面、依赖和 FFmpeg 安装正常。公开演示在没有登录、限流和预算控制前，不应开放付费模型调用。
