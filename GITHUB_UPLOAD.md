# GitHub 上传步骤

## 上传前

1. 打开 `发布检查报告.json`，确认 `ready` 为 `true`。
2. 确认公开文件夹中不存在 `.env`、生成视频、个人素材和项目存档。
3. 在 GitHub 新建一个**空仓库**，不要预先添加 README 或 .gitignore。

## PowerShell 命令

在公开仓库文件夹中运行：

```powershell
git init
git branch -M main
git add .
git status
git commit -m "Initial public release of AI comic agent"
git remote add origin https://github.com/<你的用户名>/<仓库名>.git
git push -u origin main
```

`git status` 是最后一道人工检查。看到 `.env`、`数据`、`素材`、`输出` 或私人截图时，立即停止上传。

## 后续提交

```powershell
git add .
git status
git commit -m "Describe your change"
git push
```

不要把模型密钥粘贴到 Issue、README、提交记录或截图中。已经提交过的密钥必须立即在平台控制台作废并重新创建。
