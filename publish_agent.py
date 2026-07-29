"""AI漫剧 GitHub 发布准备 Agent（阶段8·第一版）。

功能：
- 扫描源代码与配置，识别可能泄露的密钥和个人路径；
- 生成不包含 .env、数据、素材和输出文件的公开仓库副本；
- 自动生成 .env.example、requirements.txt、.gitignore、Docker 与 CI 文件；
- 对公开副本执行语法检查和二次密钥扫描；
- 打包为可上传 GitHub 的 ZIP。

本模块只使用 Python 标准库，不会调用任何模型，也不会上传文件。
"""

from __future__ import annotations

import ast
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

from workflow_agent import WorkflowReport


PROJECT_ROOT = Path(__file__).resolve().parent
RELEASE_ROOT = PROJECT_ROOT / "发布包"
PUBLIC_REPO_DIR = RELEASE_ROOT / "ai_comic_agent_public"
PUBLIC_ZIP = RELEASE_ROOT / "ai_comic_agent_public.zip"
RELEASE_REPORT = RELEASE_ROOT / "发布检查报告.json"

SKIP_DIRS = {
    ".venv",
    "venv",
    "__pycache__",
    ".git",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "输出",
    "素材",
    "数据",
    "求职作品",
    "发布包",
    "文档",
    "runtime_data",
    "runtime_output",
}
SKIP_FILE_PREFIXES = (
    "install_",
    "安装",
    "屏幕截图",
    "企业微信截图",
)
SKIP_FILE_SUFFIXES = (
    ".pyc",
    ".pyo",
    ".zip",
    ".7z",
    ".rar",
    ".mp4",
    ".mov",
    ".avi",
    ".wav",
    ".mp3",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".pdf",
    ".docx",
    ".pptx",
    ".xlsx",
)
ALLOWED_SOURCE_SUFFIXES = {
    ".py",
    ".md",
    ".txt",
    ".toml",
    ".yaml",
    ".yml",
    ".json",
    ".ini",
    ".cfg",
}

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("OpenAI/百炼风格密钥", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("GitHub Token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("GitHub Fine-grained Token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack Token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("私钥", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
)
SENSITIVE_ASSIGNMENT = re.compile(
    r"(?im)^(?P<prefix>\s*[A-Za-z_][A-Za-z0-9_]*(?:API[_-]?KEY|TOKEN|SECRET|PASSWORD|ACCESS[_-]?KEY)[A-Za-z0-9_]*\s*=\s*)"
    r"(?P<quote>['\"])(?P<value>[^'\"\r\n]{8,})(?P=quote)"
)
WINDOWS_USER_PATH = re.compile(r"(?i)C:\\Users\\[^\\\r\n\"']+")
PROJECT_PATH_PATTERN = re.compile(r"(?i)[A-Z]:\\[^\r\n\"']*?ai_comic_agent")

MODULE_TO_PACKAGE = {
    "PIL": "Pillow",
    "cv2": "opencv-python-headless",
    "dotenv": "python-dotenv",
    "yaml": "PyYAML",
    "sklearn": "scikit-learn",
    "imageio_ffmpeg": "imageio-ffmpeg",
    "edge_tts": "edge-tts",
    "soundfile": "soundfile",
}
STDLIB_MODULES = set(getattr(sys, "stdlib_module_names", set())) | {
    "__future__",
    "typing_extensions",
}
KNOWN_SAFE_DEFAULTS = {
    "DASHSCOPE_BASE_URL": "https://dashscope.aliyuncs.com/api/v1",
    "IMAGE_PROVIDER": "dashscope",
    "TTS_PROVIDER": "dashscope",
    "VISION_QA_PASS_SCORE": "75",
    "DEMO_MODE": "false",
}


@dataclass
class ScanIssue:
    file: str
    line: int
    category: str
    preview: str
    severity: str = "high"


@dataclass
class ReleaseReport:
    generated_at: str
    ready: bool
    source_files: int
    copied_python_files: int
    requirements: list[str]
    env_keys: list[str]
    source_issues: list[ScanIssue] = field(default_factory=list)
    public_issues: list[ScanIssue] = field(default_factory=list)
    compile_errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    public_repo_dir: str = ""
    zip_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _relative(path: Path, root: Path = PROJECT_ROOT) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def _is_skipped(path: Path) -> bool:
    try:
        parts = path.relative_to(PROJECT_ROOT).parts
    except ValueError:
        return True
    if any(part in SKIP_DIRS for part in parts[:-1]):
        return True
    name = path.name
    lower_name = name.lower()
    if name == ".env" or lower_name.endswith(".env"):
        return True
    if name.startswith(SKIP_FILE_PREFIXES):
        return True
    if lower_name.endswith(SKIP_FILE_SUFFIXES):
        return True
    if name.endswith("~") or name.startswith(".~"):
        return True
    return False


def _candidate_source_files() -> list[Path]:
    files: list[Path] = []
    for path in PROJECT_ROOT.rglob("*"):
        if not path.is_file() or _is_skipped(path):
            continue
        if path.suffix.lower() in ALLOWED_SOURCE_SUFFIXES or path.name in {
            "Dockerfile",
            ".gitignore",
            ".dockerignore",
        }:
            files.append(path)
    return sorted(files)


def _line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _safe_preview(value: str) -> str:
    compact = value.replace("\r", " ").replace("\n", " ").strip()
    if len(compact) <= 18:
        return "***"
    return compact[:5] + "…" + compact[-4:]


def _is_placeholder(value: str) -> bool:
    normalized = value.strip().lower()
    placeholder_words = (
        "your_",
        "replace",
        "example",
        "placeholder",
        "redacted",
        "dummy",
        "test-key",
        "changeme",
        "你的",
        "请填写",
        "环境变量",
    )
    return not normalized or any(word in normalized for word in placeholder_words)


def scan_text(text: str, file_label: str) -> list[ScanIssue]:
    issues: list[ScanIssue] = []
    for category, pattern in SECRET_PATTERNS:
        for match in pattern.finditer(text):
            issues.append(
                ScanIssue(
                    file=file_label,
                    line=_line_number(text, match.start()),
                    category=category,
                    preview=_safe_preview(match.group(0)),
                )
            )
    for match in SENSITIVE_ASSIGNMENT.finditer(text):
        value = match.group("value")
        if _is_placeholder(value) or "os.getenv" in match.group(0) or "environ" in match.group(0):
            continue
        issues.append(
            ScanIssue(
                file=file_label,
                line=_line_number(text, match.start()),
                category="疑似硬编码敏感配置",
                preview=_safe_preview(value),
                severity="medium",
            )
        )
    return issues


def scan_tree(root: Path) -> list[ScanIssue]:
    issues: list[ScanIssue] = []
    if not root.exists():
        return issues
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in {".git", "__pycache__"} for part in path.relative_to(root).parts):
            continue
        if path.suffix.lower() not in ALLOWED_SOURCE_SUFFIXES and path.name not in {
            "Dockerfile",
            ".gitignore",
            ".dockerignore",
        }:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        issues.extend(scan_text(text, path.relative_to(root).as_posix()))
    return issues


def _sanitize_text(text: str) -> str:
    sanitized = text
    for _, pattern in SECRET_PATTERNS:
        sanitized = pattern.sub("REDACTED_SECRET", sanitized)

    def replace_assignment(match: re.Match[str]) -> str:
        value = match.group("value")
        if _is_placeholder(value):
            return match.group(0)
        return f"{match.group('prefix')}{match.group('quote')}REDACTED_SECRET{match.group('quote')}"

    sanitized = SENSITIVE_ASSIGNMENT.sub(replace_assignment, sanitized)
    sanitized = WINDOWS_USER_PATH.sub("%USERPROFILE%", sanitized)
    sanitized = PROJECT_PATH_PATTERN.sub("<PROJECT_DIR>", sanitized)
    return sanitized


def _env_keys() -> list[str]:
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return []
    keys: list[str] = []
    try:
        lines = env_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []
    for line in lines:
        match = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
        if match:
            keys.append(match.group(1))
    return sorted(set(keys))


def _env_example(keys: Iterable[str]) -> str:
    keys = sorted(set(keys))
    if not keys:
        keys = [
            "AI_API_KEY",
            "AI_BASE_URL",
            "AI_MODEL",
            "DASHSCOPE_API_KEY",
            "DASHSCOPE_BASE_URL",
            "IMAGE_PROVIDER",
            "IMAGE_MODEL",
            "REFERENCE_IMAGE_MODEL",
            "CHARACTER_IMAGE_MODEL",
            "TTS_PROVIDER",
            "TTS_MODEL",
            "TTS_VOICE",
            "VISION_QA_MODEL",
            "VISION_QA_PASS_SCORE",
        ]
    secret_words = ("KEY", "TOKEN", "SECRET", "PASSWORD")
    lines = [
        "# 复制本文件为 .env 后填写。不要把真实 .env 提交到 GitHub。",
        "# Never commit real credentials.",
        "",
    ]
    for key in keys:
        value = "" if any(word in key.upper() for word in secret_words) else KNOWN_SAFE_DEFAULTS.get(key, "")
        lines.append(f"{key}={value}")
    if "DEMO_MODE" not in keys:
        lines.extend(["", "# true 时应避免在公开演示中触发付费任务", "DEMO_MODE=false"])
    return "\n".join(lines).rstrip() + "\n"


def _top_level_imports(path: Path) -> set[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, SyntaxError):
        return set()
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module.split(".", 1)[0])
    return modules


def _local_module_names(source_files: Iterable[Path]) -> set[str]:
    names = {path.stem for path in source_files if path.suffix.lower() == ".py"}
    names.update(path.name for path in PROJECT_ROOT.iterdir() if path.is_dir())
    return names


def _package_version(package: str) -> str | None:
    candidates = [package, package.replace("-", "_"), package.lower()]
    for candidate in candidates:
        try:
            return importlib.metadata.version(candidate)
        except importlib.metadata.PackageNotFoundError:
            continue
    return None


def build_requirements(source_files: Iterable[Path]) -> list[str]:
    source_files = list(source_files)
    local_modules = _local_module_names(source_files)
    modules: set[str] = set()
    for path in source_files:
        if path.suffix.lower() == ".py":
            modules.update(_top_level_imports(path))
    packages: set[str] = set()
    for module in modules:
        if module in STDLIB_MODULES or module in local_modules or module.startswith("_"):
            continue
        package = MODULE_TO_PACKAGE.get(module, module)
        packages.add(package)
    # Streamlit 是应用入口；dotenv 常通过间接导入使用，确保公开包包含。
    packages.update({"streamlit", "python-dotenv"})
    requirements: list[str] = []
    for package in sorted(packages, key=str.lower):
        version = _package_version(package)
        requirements.append(f"{package}=={version}" if version else package)
    return requirements


def _gitignore() -> str:
    return """# Secrets
.env
.env.*
!.env.example
*.pem
*.key

# Python
__pycache__/
*.py[cod]
.venv/
venv/
.pytest_cache/
.mypy_cache/
.ruff_cache/

# Runtime data and generated media
数据/
素材/
输出/
文档/
求职作品/
发布包/
runtime_data/
runtime_output/
*.mp4
*.mov
*.avi
*.wav
*.mp3

# Editors and OS
.vscode/
.idea/
.DS_Store
Thumbs.db

# Local installers/backups
install_*.py
安装*.py
*.zip
*.7z
*.rar
"""


def _dockerignore() -> str:
    return """.git
.env
.venv
venv
__pycache__
数据
素材
输出
文档
求职作品
发布包
runtime_data
runtime_output
*.zip
*.mp4
*.wav
"""


def _dockerfile() -> str:
    return """FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \\
    PYTHONUNBUFFERED=1 \\
    PIP_NO_CACHE_DIR=1

RUN apt-get update \\
    && apt-get install -y --no-install-recommends ffmpeg \\
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --upgrade pip \\
    && python -m pip install -r requirements.txt

COPY . .
RUN mkdir -p /app/数据 /app/输出 /app/素材

EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=5)"

CMD ["python", "-m", "streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]
"""


def _compose() -> str:
    return """services:
  ai-comic-agent:
    build: .
    ports:
      - "8501:8501"
    env_file:
      - .env
    volumes:
      - ./runtime_data:/app/数据
      - ./runtime_output:/app/输出
    restart: unless-stopped
"""


def _streamlit_config() -> str:
    return """[server]
headless = true
address = "0.0.0.0"
port = 8501
maxUploadSize = 200

[browser]
gatherUsageStats = false
"""


def _ci_workflow() -> str:
    return """name: CI

on:
  push:
  pull_request:

jobs:
  syntax-and-security:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip
      - name: Install dependencies
        run: python -m pip install -r requirements.txt
      - name: Compile source
        run: python -m compileall -q .
      - name: Preflight check
        run: python scripts/preflight_check.py
"""


def _preflight_script() -> str:
    return r'''"""Public-repository preflight check. No model calls are made."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = ["app.py", ".env.example", ".gitignore", "requirements.txt", "README.md"]
PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]

errors: list[str] = []
for name in REQUIRED:
    if not (ROOT / name).exists():
        errors.append(f"missing: {name}")
if (ROOT / ".env").exists():
    errors.append("real .env must not exist in public repository")

for path in ROOT.rglob("*"):
    if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
        continue
    if path.suffix.lower() not in {".py", ".md", ".txt", ".toml", ".yml", ".yaml", ".json"}:
        continue
    text = path.read_text(encoding="utf-8", errors="ignore")
    for pattern in PATTERNS:
        if pattern.search(text):
            errors.append(f"possible secret: {path.relative_to(ROOT)}")
            break

for path in ROOT.rglob("*.py"):
    if ".git" in path.parts or "__pycache__" in path.parts:
        continue
    try:
        compile(path.read_text(encoding="utf-8"), str(path), "exec")
    except (OSError, SyntaxError, UnicodeDecodeError) as error:
        errors.append(f"python syntax error: {path.relative_to(ROOT)}: {error}")

if errors:
    print("PRE-FLIGHT FAILED")
    for error in errors:
        print("-", error)
    raise SystemExit(1)
print("PRE-FLIGHT PASSED")
'''


def _deployment_doc() -> str:
    return r"""# 部署说明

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
"""


def _github_doc() -> str:
    return r"""# GitHub 上传步骤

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
"""


def _security_doc() -> str:
    return """# Security Notes

- Real credentials belong only in local `.env` or the deployment platform's secret manager.
- Generated media, user stories, project archives and manual-review records are excluded from the public repository.
- Run `python scripts/preflight_check.py` before every release.
- If a credential is committed, revoke and rotate it immediately; deleting the visible line is not sufficient because Git history retains it.
- Public demos should use authentication, rate limits and spending limits.
"""


def _public_readme() -> str:
    portfolio_readme = PROJECT_ROOT / "求职作品" / "README.md"
    if portfolio_readme.exists():
        try:
            base = portfolio_readme.read_text(encoding="utf-8")
        except OSError:
            base = "# AI漫剧创作智能体\n"
    else:
        base = """# AI漫剧创作智能体

输入原创故事，完成结构化分镜、角色参考、画面生成、视觉质检、配音与视频合成。
"""
    base = _sanitize_text(base).rstrip()
    return base + """

## Public Repository

本仓库是经过脱敏的工程版本，不包含真实 `.env`、项目存档、生成素材或视频。配置方法见 `.env.example`，部署方法见 `DEPLOYMENT.md`。

```powershell
python scripts/preflight_check.py
python -m streamlit run app.py
```

> 模型能力与供应商通过配置解耦。当前绘图模型的局限已记录在测试材料中，后续可替换模型并进行 A/B 评测。
"""


def _license_note() -> str:
    return """# License not selected

在公开仓库正式发布前，请根据代码复用意愿选择许可证。未放置 `LICENSE` 时，默认不授予他人复制、修改或分发代码的权利。不要在不了解条款时自动选择许可证。
"""


def _write_text(relative_path: str, content: str) -> Path:
    target = PUBLIC_REPO_DIR / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")
    return target


def _copy_source_files(source_files: Iterable[Path]) -> tuple[int, int]:
    copied = 0
    python_files = 0
    for source in source_files:
        relative = source.relative_to(PROJECT_ROOT)
        # 这些文件由发布 Agent 重新生成，避免把旧配置或报告复制进去。
        if relative.as_posix() in {
            "README.md",
            "requirements.txt",
            ".gitignore",
            ".dockerignore",
            "Dockerfile",
            "docker-compose.yml",
            ".env.example",
        }:
            continue
        try:
            text = source.read_text(encoding="utf-8", errors="strict")
        except (OSError, UnicodeDecodeError):
            continue
        target = PUBLIC_REPO_DIR / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_sanitize_text(text), encoding="utf-8", newline="\n")
        copied += 1
        if source.suffix.lower() == ".py":
            python_files += 1
    return copied, python_files


def _compile_public_python() -> list[str]:
    errors: list[str] = []
    for path in PUBLIC_REPO_DIR.rglob("*.py"):
        try:
            source = path.read_text(encoding="utf-8")
            compile(source, str(path), "exec")
        except (OSError, SyntaxError, UnicodeDecodeError) as error:
            errors.append(f"{path.relative_to(PUBLIC_REPO_DIR).as_posix()}: {error}")
    return errors


def _zip_public_repo() -> None:
    if PUBLIC_ZIP.exists():
        PUBLIC_ZIP.unlink()
    with zipfile.ZipFile(PUBLIC_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PUBLIC_REPO_DIR.rglob("*")):
            if path.is_file():
                archive.write(path, arcname=f"ai_comic_agent_public/{path.relative_to(PUBLIC_REPO_DIR).as_posix()}")


def _run_preflight() -> tuple[bool, str]:
    script = PUBLIC_REPO_DIR / "scripts" / "preflight_check.py"
    if not script.exists():
        return False, "preflight script missing"
    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=PUBLIC_REPO_DIR,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    output = (result.stdout + "\n" + result.stderr).strip()
    return result.returncode == 0, output


def generate_public_release() -> ReleaseReport:
    source_files = _candidate_source_files()
    source_issues: list[ScanIssue] = []
    for path in source_files:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        source_issues.extend(scan_text(text, _relative(path)))

    if PUBLIC_REPO_DIR.exists():
        shutil.rmtree(PUBLIC_REPO_DIR)
    PUBLIC_REPO_DIR.mkdir(parents=True, exist_ok=True)

    copied, python_count = _copy_source_files(source_files)
    env_keys = _env_keys()
    requirements = build_requirements(source_files)

    _write_text("README.md", _public_readme())
    _write_text(".env.example", _env_example(env_keys))
    _write_text(".gitignore", _gitignore())
    _write_text(".dockerignore", _dockerignore())
    _write_text("requirements.txt", "\n".join(requirements) + "\n")
    _write_text("Dockerfile", _dockerfile())
    _write_text("docker-compose.yml", _compose())
    _write_text(".streamlit/config.toml", _streamlit_config())
    _write_text(".github/workflows/ci.yml", _ci_workflow())
    _write_text("scripts/preflight_check.py", _preflight_script())
    _write_text("DEPLOYMENT.md", _deployment_doc())
    _write_text("GITHUB_UPLOAD.md", _github_doc())
    _write_text("SECURITY.md", _security_doc())
    _write_text("LICENSE_NOT_SELECTED.md", _license_note())
    _write_text("packages.txt", "ffmpeg\n")

    compile_errors = _compile_public_python()
    public_issues = scan_tree(PUBLIC_REPO_DIR)
    preflight_ok, preflight_output = _run_preflight()
    notes = [preflight_output] if preflight_output else []
    ready = not public_issues and not compile_errors and preflight_ok

    report = ReleaseReport(
        generated_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        ready=ready,
        source_files=copied,
        copied_python_files=python_count,
        requirements=requirements,
        env_keys=env_keys,
        source_issues=source_issues,
        public_issues=public_issues,
        compile_errors=compile_errors,
        notes=notes,
        public_repo_dir=str(PUBLIC_REPO_DIR),
        zip_path=str(PUBLIC_ZIP),
    )
    RELEASE_ROOT.mkdir(parents=True, exist_ok=True)
    RELEASE_REPORT.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    if ready:
        # 清除任何外部工具可能产生的缓存，公开包只保留源代码。
        for cache_dir in list(PUBLIC_REPO_DIR.rglob("__pycache__")):
            shutil.rmtree(cache_dir, ignore_errors=True)
        for bytecode in list(PUBLIC_REPO_DIR.rglob("*.py[co]")):
            try:
                bytecode.unlink()
            except OSError:
                pass
        _write_text("发布检查报告.json", json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
        _zip_public_repo()
    elif PUBLIC_ZIP.exists():
        PUBLIC_ZIP.unlink()
    return report


def analyze_release_readiness() -> ReleaseReport:
    source_files = _candidate_source_files()
    source_issues: list[ScanIssue] = []
    for path in source_files:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        source_issues.extend(scan_text(text, _relative(path)))
    public_issues = scan_tree(PUBLIC_REPO_DIR) if PUBLIC_REPO_DIR.exists() else []
    compile_errors = _compile_public_python() if PUBLIC_REPO_DIR.exists() else []
    ready = PUBLIC_ZIP.exists() and not public_issues and not compile_errors
    return ReleaseReport(
        generated_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        ready=ready,
        source_files=len(source_files),
        copied_python_files=sum(1 for path in source_files if path.suffix.lower() == ".py"),
        requirements=build_requirements(source_files),
        env_keys=_env_keys(),
        source_issues=source_issues,
        public_issues=public_issues,
        compile_errors=compile_errors,
        public_repo_dir=str(PUBLIC_REPO_DIR),
        zip_path=str(PUBLIC_ZIP),
    )


def _issue_rows(issues: Iterable[ScanIssue]) -> list[dict[str, Any]]:
    return [
        {
            "文件": issue.file,
            "行": issue.line,
            "类型": issue.category,
            "风险": issue.severity,
            "脱敏预览": issue.preview,
        }
        for issue in issues
    ]


def render_publish_panel(state: Mapping[str, Any], workflow_report: WorkflowReport) -> None:
    import streamlit as st

    st.header("🚀 GitHub 发布准备 Agent")
    st.caption(
        "阶段8·第一版：代码脱敏、依赖清单、Docker、CI 和公开仓库打包。"
        "只在本地生成文件，不会自动上传 GitHub，也不会调用付费模型。"
    )

    completed = workflow_report.completed_stage_count == workflow_report.total_stage_count
    if not completed:
        st.info("当前制作流程尚未达到 7/7。先完成或人工验收剩余镜头，再生成公开发布包。")
        return

    report = analyze_release_readiness()
    c1, c2, c3 = st.columns(3)
    c1.metric("源代码文件", report.source_files)
    c2.metric("Python 模块", report.copied_python_files)
    c3.metric("公开包状态", "可上传" if report.ready else "待生成/检查")

    if report.source_issues:
        st.warning(
            f"在原项目中检测到 {len(report.source_issues)} 个可能的敏感片段。"
            "生成公开包时会自动脱敏；原项目文件不会被修改。"
        )
        with st.expander("查看原项目风险摘要"):
            st.dataframe(_issue_rows(report.source_issues), use_container_width=True, hide_index=True)
    else:
        st.success("原项目代码未检测到高置信度密钥模式。真实 .env 仍会被强制排除。")

    if st.button("生成/更新 GitHub 公开发布包", type="primary", use_container_width=True):
        with st.spinner("正在复制代码、脱敏、生成部署文件并执行二次检查……"):
            try:
                generated = generate_public_release()
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                st.error(f"生成失败：{error}")
            else:
                if generated.ready:
                    st.success("公开发布包已生成，并通过语法检查与二次密钥扫描。")
                else:
                    st.error("公开包未通过检查，ZIP 未生成。请展开下方报告查看问题。")
                st.session_state["publish_agent_last_report"] = generated.to_dict()

    current = analyze_release_readiness()
    if current.public_issues or current.compile_errors:
        with st.expander("查看公开包阻塞问题", expanded=True):
            if current.public_issues:
                st.dataframe(_issue_rows(current.public_issues), use_container_width=True, hide_index=True)
            for error in current.compile_errors:
                st.code(error)

    if PUBLIC_ZIP.exists() and current.ready:
        st.success("状态：READY FOR GITHUB（仍需在 git status 中进行最后人工复核）")
        st.caption(f"公开仓库目录：{PUBLIC_REPO_DIR}")
        st.download_button(
            "下载 GitHub 公开仓库 ZIP",
            data=PUBLIC_ZIP.read_bytes(),
            file_name=PUBLIC_ZIP.name,
            mime="application/zip",
            use_container_width=True,
        )
        with st.expander("公开包内容与下一步"):
            st.write("- `GITHUB_UPLOAD.md`：GitHub 上传命令")
            st.write("- `DEPLOYMENT.md`：本地与 Docker 部署")
            st.write("- `SECURITY.md`：密钥与公开演示安全")
            st.write("- `.github/workflows/ci.yml`：自动语法与安全检查")
            st.write("- `发布检查报告.json`：机器可读发布结果")


# 中文别名，与现有项目命名风格一致。
渲染发布准备面板 = render_publish_panel
生成公开发布包 = generate_public_release
