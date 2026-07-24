# wecom-archive

企业微信"会话内容存档"拉取服务：FastAPI + SQLModel + SQLite，通过 `ctypes` 调用官方 C SDK（`sdk/C_sdk/libWeWorkFinanceSdk_C.so`）拉取、解密并落库会话记录。

## 平台限制

`libWeWorkFinanceSdk_C.so` 是腾讯官方发布的 **Linux x86_64** 动态库，没有 macOS/arm64 版本。
本项目在 Mac 上可以正常安装依赖、启动服务、访问 `/health` 和 `/messages` 等不涉及SDK的接口，
但调用 `/sync`（真正拉取企业微信数据）**必须部署到 Linux x86_64 服务器/容器上运行**，
在 Mac 本地调用会因 `ctypes.CDLL` 加载 `.so` 失败而报错。

## 目录结构

```
app/
  config.py      配置（corpid/secret/密钥路径等，通过环境变量或 .env 注入）
  models.py      SQLModel 表：ArchivedMessage、SyncState
  db.py          SQLite engine / session
  wecom_sdk.py   C SDK 的 ctypes 封装
  archive.py     拉取→逐条RSA解密→SDK解密→落库的核心逻辑
  routers/
    messages.py  API 路由
    ui.py        Jinja2 网页界面路由
  main.py        FastAPI 入口
templates/       Jinja2 模板（会话列表、聊天记录）
sdk/C_sdk/       官方C SDK（头文件 + .so + demo）
keys/            RSA私钥存放处（.pem，已加入 .gitignore，不会被提交）
static/media/    下载的图片/语音/视频/文件，挂载在 /static （已加入 .gitignore）
```

## 配置

复制 `.env.example` 为 `.env`，填入企业微信后台的 corpid 和"会话内容存档"Secret：

```bash
cp .env.example .env
```

把之前生成的 RSA 私钥放到 `keys/wecom_chat_archive_private.pem`（或在 `.env` 里用
`WECOM_PRIVATE_KEY_PATH` 覆盖路径）。

## 运行（需在 Linux x86_64 上）

### 直接运行

```bash
uv sync
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Docker

`keys/`、`static/`、sqlite数据库都通过挂载提供，不会打进镜像里；`.env`（corpid/secret）通过
`env_file` 注入，同样不会被打进镜像。

```bash
touch wecom_archive.db   # 首次运行前先建空文件，避免 Docker 把它当成目录挂载
docker compose up -d --build
```

镜像本身只包含代码和官方SDK（`sdk/C_sdk`，非密钥内容，可以安全打进镜像）。因为 SDK 的
`.so` 只有 Linux x86_64 版本，**构建和运行都必须在 Linux x86_64 机器上**，Mac 上 `docker build`
需要 `--platform linux/amd64` 走QEMU模拟，仅用于验证不建议正式部署。

基础镜像用的是 `python:3.13-slim`（Debian，glibc）。曾经试过 `python:3.13-alpine`
（体积更小），但 SDK 的 `.so` 是glibc编译的，Alpine是musl libc，就算装了 `gcompat`
兼容层，`ctypes.CDLL` 加载时仍会报 `Error relocating ...: __strdup: symbol not found`
（缺glibc专属符号），实测不可用，所以改回 slim。

### 推送到阿里云镜像仓库

```bash
docker tag wecom-archive:latest registry.cn-hangzhou.aliyuncs.com/allen2fuc/wecom-archive:latest
docker login registry.cn-hangzhou.aliyuncs.com   # 需要你自己在服务器上输入账号密码登录
docker push registry.cn-hangzhou.aliyuncs.com/allen2fuc/wecom-archive:latest
```

## API（统一 `/api` 前缀）

- `POST /api/sync` — 触发一次增量拉取（从上次的 seq 游标继续，直到追上最新）
- `GET /api/messages?limit=&offset=&roomid=&from_user=` — 分页查询已存档消息
- `GET /api/messages/{seq}` — 查询单条消息
- `GET /api/status` — 查看当前同步游标（last_seq）
- `GET /health` — 健康检查

## 网页界面

- `GET /ui` — 会话列表（群聊/私聊，按最后消息时间排序）
- `GET /ui/chat/{key}` — 聊天记录详情（文本/图片/语音/视频/文件/撤回等按类型渲染）
