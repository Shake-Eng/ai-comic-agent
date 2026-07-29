# 阶段9：GitHub 与在线部署

## GitHub Desktop

1. 解压本公开包。
2. 在 GitHub Desktop 中选择 **File → Add local repository**。
3. 选择解压后的 `ai_comic_agent_public` 文件夹；若提示尚未创建 Git 仓库，选择创建仓库。
4. 提交前检查 Changes，确认没有 `.env`、`secrets.toml`、`数据`、`素材`、`输出` 或私人截图。
5. Commit summary 填写 `Initial public release`，提交后点击 **Publish repository**。
6. 仓库名建议：`ai-comic-agent`；公开发布时取消勾选 **Keep this code private**。

## Streamlit Community Cloud

第一轮只部署只读演示：

- Repository：刚发布的 GitHub 仓库
- Branch：`main`
- Main file path：`app.py`
- Python：3.12
- Secrets：只填写 `DEMO_MODE = "true"`，不要填写模型密钥

这样可以先验证依赖和页面是否正常，同时不会产生模型费用。确认安全控制、认证和预算限制后，再决定是否向线上应用配置真实密钥。
