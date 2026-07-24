# 企业微信会话内容存档工具（wecom-archive）

把企业微信的"会话内容存档"数据自动拉取下来、解密、存进数据库，并提供一个网页界面查看和搜索聊天记录（支持文字、图片、语音、视频、文件），满足企业合规监管、客服质检等需求。

这份文档假设你**没有**运维/后端开发经验，会尽量把每一步"为什么要这样做"也讲清楚。如果你对Docker、Linux比较熟悉，可以跳过解释直接看命令。

整体思路：

1. 在企业微信管理后台**开通会话内容存档**，拿到必要的凭证
2. 把代码下载下来，**数据库和密钥留在本地**，**图片/文件视情况存本地或挂载到云存储**
3. 部署到一台 **x86_64 的 Linux 机器**上（本地直接跑 或 用 Docker Compose 跑，两种都支持）
4. 配置**定时任务**每隔1~3分钟自动拉取新消息
5. 配置**定期清理**，让本地数据库只保留最近 N 天的记录，避免无限膨胀

---

## 一、开通企业微信会话内容存档

这一步是企业微信官方的前置要求，跟这个项目代码无关，必须先做完才能往下走。

### 0. 前提条件

- 你的企业微信必须是**认证企业**（个人企业微信没有此功能）
- 登录 [企业微信管理后台](https://work.weixin.qq.com/wework_admin)，找到"会话内容存档"功能，**购买服务版或企业版**接口许可（官方按人头/按年收费）

### 1. 设置可信IP地址

进入"会话内容存档"设置页，找到"可信IP地址"，填入**你将要部署这个项目的服务器的公网出口IP**（在服务器上执行 `curl ifconfig.me` 可以查到）。

> 注意是公网IP，不是`192.168.x.x`这种内网IP。这一步没配对，后面拉取数据时会收到"IP不合法"的错误。

### 2. 生成密钥对（公钥/私钥）

企业微信会用你提供的**公钥**加密聊天数据，你需要对应的**私钥**才能解密，这对密钥要你自己生成（不是企业微信提供）：

```bash
mkdir -p keys
openssl genrsa -out keys/wecom_chat_archive_private.pem 2048
openssl rsa -in keys/wecom_chat_archive_private.pem -pubout -out keys/wecom_chat_archive_public.pem
```

- `keys/wecom_chat_archive_public.pem` —— 打开这个文件，把全部内容（包括头尾的`-----BEGIN/END PUBLIC KEY-----`）复制粘贴到管理后台"设置消息加密公钥"处
- `keys/wecom_chat_archive_private.pem` —— **只留在本地，不要外传、不要传到GitHub**。私钥一旦丢失，已存档的历史聊天记录将永久无法解密，腾讯那边也没有备份可以找回

### 3. 获取 Secret

管理后台"会话内容存档"页面上点"查看Secret"（一般需要发送到企业微信客户端本人查看），拿到后妥善保管，不要贴到聊天工具、代码仓库等任何地方——这个凭证能读取公司全部聊天内容。

### 4. 获取企业ID（corpid）

管理后台 → "我的企业" → "企业信息"，里面有"企业ID"，格式类似`wwd08c8xxxxx5ab44d`，整个企业微信唯一，跟具体某个应用无关。

### 5. 下载官方SDK

在"会话内容存档"页面点"查看API"，找到官方SDK下载入口，下载后解压，找到 `C_sdk` 这个文件夹（里面有 `libWeWorkFinanceSdk_C.so`、`WeWorkFinanceSdk_C.h` 等文件），留着下一步用。

到这里，你应该已经拿到了：corpid、Secret、私钥文件、公钥已上传、可信IP已设置、官方SDK的`C_sdk`文件夹。

---

## 二、下载代码，配置密钥与存储

### 1. 下载代码

```bash
git clone <这个仓库的地址> wecom-archive
cd wecom-archive
```

### 2. 放入官方SDK

把上一步下载的 `C_sdk` 文件夹整个复制到项目里，最终结构：

```
wecom-archive/
  sdk/
    C_sdk/
      libWeWorkFinanceSdk_C.so
      WeWorkFinanceSdk_C.h
      ...
```

### 3. 放入密钥

把第一部分生成的 `keys/` 目录（含私钥公钥）放到项目根目录下（如果你就是在这个项目目录里执行的`openssl`命令，已经在正确位置了）。`keys/`已加入`.gitignore`，不会被误提交。

### 4. 填写 `.env`

```bash
cp .env.example .env
```

编辑 `.env`：

```
WECOM_CORPID=你的企业ID
WECOM_SECRET=你的会话内容存档Secret
```

### 5. 存储规划：数据库/密钥留本地，图片文件按需选择本地或云存储

这个项目有两类需要持久化的数据，重要程度和体积差别很大：

| 数据 | 存放位置 | 说明 |
|---|---|---|
| 数据库文件（`wecom_archive.db`） | **固定放本地磁盘** | 存的是消息文本、发送人、时间等结构化数据，体积相对小，且需要频繁读写，不适合放网络存储 |
| 密钥（`keys/`） | **固定放本地磁盘** | 敏感文件，不应该放到任何共享/云存储上 |
| 图片/语音/视频/文件（`static/media/`） | **本地磁盘，或云存储（对象存储）** | 体积会持续增长，图片视频尤其占空间，如果服务器本地磁盘不够大，可以把这部分挂载到云端对象存储 |

#### 方案A：图片文件也存本地磁盘（默认，最简单）

不用做任何额外操作，`static/media/` 就是本地磁盘上的一个普通目录，媒体文件直接写在这里。适合本地磁盘空间充足的情况。

#### 方案B：图片文件挂载到云端对象存储（本地磁盘不够用时）

思路是：用 [FUSE](https://en.wikipedia.org/wiki/Filesystem_in_Userspace) 类工具把云端的对象存储（阿里云OSS、腾讯云COS、UCloud US3、AWS S3等，只要兼容S3协议基本都行）挂载成服务器本地的一个目录，程序完全无感知，该往`static/media/`写文件的逻辑不用改一行代码。

以 UCloud US3（`us3fs`工具）为例，其他厂商思路一致，换成对应的客户端（阿里云OSS用`ossfs`，通用S3可以用`s3fs-fuse`或`rclone`）：

**1. 安装对象存储的FUSE客户端**（以us3fs为例，从对应云厂商文档下载安装包）

**2. 挂载测试**

```bash
mkdir -p /opt/wecom_archive/media
us3fs --passwd=/etc/us3fs/us3fs.yaml --uid=0 --gid=0 --prefix=你的路径前缀/ 你的bucket名 /opt/wecom_archive/media
```

几个容易踩坑的地方：
- bucket名和路径前缀是**两个独立参数**，不要写成 `bucket/前缀` 拼在一起传给挂载命令，会报域名解析错误
- 路径前缀（`--prefix`）要以 `/` 结尾
- 不要传`-o debug`这种"内核级"挂载参数，容易报"Unknown parameter"，工具自己的调试日志用`--level=debug`控制就够了
- 如果这台机器本身是LXC容器（比如跑在Proxmox虚拟化平台里），容器默认没有`/dev/fuse`设备，需要在宿主机层面（不是容器里）给这个容器开启FUSE权限，然后**完整重启**容器（不是容器内部reboot）才会生效

**3. 挂载成功后，设置成开机自动挂载**（systemd服务，避免服务器重启后忘了重新挂载）：

```bash
cat > /etc/systemd/system/us3fs-wecom-archive.service << 'EOF'
[Unit]
Description=US3FS mount for wecom-archive media
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStartPre=/bin/mkdir -p /opt/wecom_archive/media
ExecStart=/bin/us3fs -f --passwd=/etc/us3fs/us3fs.yaml --uid=0 --gid=0 --prefix=你的路径前缀/ 你的bucket名 /opt/wecom_archive/media
ExecStop=/bin/fusermount -u /opt/wecom_archive/media
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now us3fs-wecom-archive.service
```

**4. 把这个已挂载好的目录，接到项目的媒体存储路径上**

- **本地部署**：把配置里的 `WECOM_MEDIA_DIR` 指向这个挂载点，或者直接把`/opt/wecom_archive/media`软链接到项目的`static/media`
- **Docker部署**：在`docker-compose.yml`里把`static/media`的volume映射改成指向这个挂载点，比如：
  ```yaml
  volumes:
    - /opt/wecom_archive/media:/app/static/media
  ```

这样一来，图片/视频这些大文件实际存在云端，本地磁盘只放数据库和一些小文件，不用担心磁盘被撑爆。

> 往这个挂载目录写文件时，**用`rsync`而不是`cp`**批量拷贝已有文件——`cp`在新版本系统上默认会用一种叫`copy_file_range`的"快速拷贝"方式，很多对象存储的FUSE挂载不支持这个操作，会导致文件写入到一半就报错、留下残缺文件。程序本身用Python的`open().write()`正常读写，不会有这个问题。

---

## 三、部署到 x86_64 机器

腾讯官方提供的核心解密库（`.so`文件）**只有 Linux x86_64 版本**，不支持Mac（Intel/Apple Silicon都不行）、不支持ARM架构服务器、不支持Windows。你需要一台Linux x86_64的机器（云服务商随便一台最便宜的即可），下面两种部署方式选一种。

### 方式一：本地直接运行（不用Docker）

需要先装好 [uv](https://docs.astral.sh/uv/)（Python包管理工具）：

```bash
uv sync
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 方式二：Docker Compose 部署（推荐）

先确认装了 [Docker](https://docs.docker.com/engine/install/)（新版自带`docker compose`命令）。

建一个空数据库文件（避免Docker把不存在的文件路径误当成目录去创建）：

```bash
touch wecom_archive.db
```

构建镜像：

```bash
docker build -t wecom-archive:latest .
```

把 `docker-compose.yml` 里的镜像名改成 `wecom-archive:latest`（或推送到你自己的镜像仓库后引用那个地址），然后：

```bash
docker compose up -d
```

### 验证是否部署成功

```bash
curl http://127.0.0.1:8000/wecom-archive/health
```

返回 `{"status":"ok"}` 说明服务启动成功。再手动触发一次同步验证数据能不能真正拉下来：

```bash
curl -X POST http://127.0.0.1:8000/wecom-archive/api/sync
```

返回类似 `{"pulled":10,"last_seq":10}` 说明成功拉到10条消息。如果报错，看文末"常见问题"。

---

## 四、设置定时任务：每隔1~3分钟自动拉取

手动触发只是验证用的，实际使用需要让它**定期自动**拉取新消息。用Linux自带的`crontab`：

```bash
crontab -e
```

第一次用crontab可能会让你选编辑器，选`nano`比较容易上手，选`vim`也可以。在文件末尾加：

```cron
*/2 * * * * curl -s -X POST http://127.0.0.1:8000/wecom-archive/api/sync >> /var/log/wecom-archive-sync.log 2>&1
```

`*/2 * * * *` 表示每2分钟执行一次，你可以按需调整成每1分钟（`*/1`）到每3分钟（`*/3`）之间，太频繁意义不大（企业微信那边数据也不是实时产生的），太久了消息延迟会比较明显。

保存退出（vim是`Esc`然后输入`:wq`回车），`crontab -l`可以确认写进去了。

---

## 五、设置定期清理：本地只保留最近 N 天数据

聊天记录会持续增长，时间长了数据库和媒体文件会越来越大。这个项目提供了按天数清理的接口，配合`crontab`定期自动执行，只在本地保留最近N天的数据（更早的连数据库记录带媒体文件一起删掉）：

```cron
0 3 */2 * * curl -s -X POST "http://127.0.0.1:8000/wecom-archive/api/cleanup?days=7" >> /var/log/wecom-archive-cleanup.log 2>&1
```

把上面这行也加到 `crontab -e` 打开的文件里（跟上一步的同步任务放一起）。

- `0 3 */2 * *` 表示**每2天的凌晨3点**执行一次（几天执行一次不需要很精确，避免每天都在深夜跑清理占用资源即可，可以按需改成`*/1`每天一次或`*/3`每3天一次）
- `days=7` 表示只保留最近**7天**的数据，改成`days=30`就是保留30天，按你的合规要求/磁盘空间调整

> ⚠️ 这是真删除操作（数据库记录 + 对应的媒体文件一起删），删掉之后从企业微信官方那边也无法再重新拉取回来（企业微信侧的历史消息保留期限本身也有限）。设置多少天之前一定要想清楚你的数据保留要求（比如合规监管一般会要求至少保留几个月到几年，不要设置得太短）。

---

## 网页界面使用

浏览器访问 `http://<服务器IP>:8000/wecom-archive/ui`：

- 首页是会话列表（区分群聊/私聊），按最新消息时间排序
- 点进某个会话能看到完整聊天记录，图片/语音/视频直接播放查看
- 右上角"搜索"入口可以按关键字（文字消息/文件名/链接标题）、时间范围检索

> ⚠️ 这个界面能看到公司真实的聊天记录，**不要直接把端口暴露公网**。生产环境建议在前面加Nginx/Traefik反向代理，给`/ui`这类看数据的页面加账号密码保护；但`/api/sync`、`/api/cleanup`这两个接口是给crontab自动调用的，不要加认证，否则定时任务会一直收到401失败。

---

## 常见问题排查

**Q: 报错"IP不合法"(错误码10009)**
可信IP没配对，确认填的是服务器的公网出口IP，不是内网IP。

**Q: 报错"密钥版本不匹配"之类(错误码10007)**
上传到管理后台的公钥和本地私钥不是同一对，或者后台公钥被重新生成过，重新走一遍生成密钥对的步骤。

**Q: 部分图片/语音下载失败，其他消息正常**
正常现象。媒体文件的下载令牌有时效性，很久之前该下载但失败了、现在才重试的话令牌可能已过期，消息本身的文字/发送人等信息依然正常保存，只是这一份文件拿不到了。

**Q: Mac上跑不起来 / `ctypes.CDLL` 报错**
腾讯的核心解密库只有Linux x86_64版本，Mac必须部署到Linux服务器才能拉取数据（Mac本地可以跑网页界面看已有数据）。

**Q: 想用体积更小的基础镜像（比如Alpine）**
实测不行。SDK的`.so`文件是glibc编译的，Alpine是musl libc，装了兼容层也会因为缺glibc专属符号而崩溃，只能用Debian/Ubuntu这类glibc系统。

**Q: 挂载到云存储后，`cp`拷贝文件报"Operation not supported"**
换成`rsync`拷贝，原因见上文"方案B"最后的提示。

---

## 进阶内容（面向想深入定制的用户）

### 目录结构

```
app/
  config.py      配置读取（corpid/secret/密钥路径等，通过环境变量或.env注入）
  models.py      数据库表结构：ArchivedMessage（消息）、SyncState（同步游标）
  db.py          数据库连接、建表、schema迁移
  wecom_sdk.py   对官方C SDK的Python封装（ctypes）
  chat_view.py   会话分组、分页查询、消息渲染、搜索查询的核心逻辑
  archive.py     "拉取→解密→落库"的核心流程
  retention.py   按天数清理旧消息和对应媒体文件
  routers/
    messages.py  JSON API 路由
    ui.py        网页界面路由
  main.py        FastAPI 应用入口
templates/       网页模板（Jinja2）
static/css/      网页样式文件
static/media/    下载下来的图片/语音/视频/文件（运行时生成，见"存储规划"一节）
sdk/C_sdk/       官方C SDK（需自行下载放入，见第二部分）
keys/            RSA密钥对（需自行生成放入，见第一部分）
```

### 配置项完整列表（`app/config.py`，均可用 `WECOM_` 前缀的环境变量覆盖）

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `corpid` | 必填 | 企业微信企业ID |
| `secret` | 必填 | 会话内容存档的Secret |
| `private_key_path` | `keys/wecom_chat_archive_private.pem` | RSA私钥路径 |
| `so_path` | `sdk/C_sdk/libWeWorkFinanceSdk_C.so` | C SDK动态库路径 |
| `database_url` | `sqlite:///wecom_archive.db` | 数据库文件路径 |
| `media_dir` | `static/media` | 媒体文件存放目录（可指向云存储挂载点） |
| `root_path` | `/wecom-archive` | 所有路由的统一路径前缀 |
| `pull_limit` | `1000` | 单次拉取消息条数上限 |
| `timeout_sec` | `10` | SDK调用超时时间（秒） |

### Docker 挂载一览

| 挂载 | 作用 | 为什么不能打进镜像 |
|---|---|---|
| `./wecom_archive.db:/app/wecom_archive.db` | 数据库文件 | 持久化数据，容器重建不能丢 |
| `./keys:/app/keys:ro` | RSA密钥对 | 敏感密钥，不能进版本控制或镜像 |
| `./static/media:/app/static/media`（或云存储挂载点） | 媒体文件 | 持久化数据，会持续增长 |

**只挂载 `static/media` 这一个子目录**，不要挂载整个`static/`——`static/css/`是代码，打包在镜像里；挂载整个`static/`会把镜像里的样式文件盖掉，导致网页样式丢失（404）。

### 推送镜像到你自己的镜像仓库

`Makefile`里预置了推送命令（需要改成你自己的仓库地址）：

```bash
make docker-build
docker login <你的镜像仓库地址>
make docker-push
```

### API 一览（统一 `{root_path}/api` 前缀，默认根路径 `/wecom-archive`）

- `POST /api/sync` — 触发一次增量拉取
- `POST /api/cleanup?days=N` — 删除N天前的消息及对应媒体文件
- `GET /api/messages?limit=&offset=&roomid=&from_user=` — 分页查询已存档消息
- `GET /api/messages/{seq}` — 查询单条消息
- `GET /api/status` — 查看当前同步游标
- `GET /health` — 健康检查

### 网页界面一览（统一 `{root_path}` 前缀）

- `GET /ui` — 会话列表
- `GET /ui/chat/{key}` — 聊天记录详情
- `GET /ui/search?q=&start=&end=&page=` — 按关键字/时间范围搜索
