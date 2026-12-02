# CloudDisk —— 基于容器化微服务与一致性哈希的云盘系统

课程设计配套工程。后端 FastAPI + SQLAlchemy，前端 Vue 3 + Vite，对象存储用三套 MinIO
（本地开发时用 `data/nodes/minio-*` 目录模拟），部署用 Docker Compose + Nginx，
监控用 Prometheus + Grafana。

## 目录

```
clouddisk/
├── backend/
│   ├── app/
│   │   ├── config.py          # 环境变量与默认值
│   │   ├── db.py              # SQLAlchemy 引擎/会话/建表
│   │   ├── models.py          # users/files/file_chunks/upload_sessions/shares
│   │   ├── security.py        # PBKDF2 口令、HMAC 签名令牌
│   │   ├── deps.py            # Bearer 认证依赖
│   │   ├── schemas.py         # Pydantic 入参
│   │   ├── main.py            # 应用装配、CORS、/healthz、/metrics
│   │   ├── routers/           # auth / files / share / admin
│   │   └── services/
│   │       ├── ring.py        # 一致性哈希环（150 虚拟节点）
│   │       ├── storage.py     # 本地目录模拟三节点对象存储
│   │       ├── chunks.py      # 5MB 切分、连续性校验、流式合并
│   │       ├── cache.py       # LRU 元数据缓存
│   │       ├── ratelimit.py   # 令牌桶限流
│   │       └── runtime.py     # 进程内单例
│   ├── tests/                 # pytest：ring/cache/chunks/api
│   ├── requirements.txt
│   ├── pytest.ini
│   └── Dockerfile
├── frontend/                  # Vue 3 + Vite 最小前端（登录、上传、列表、分享、回收站）
├── deploy/                    # docker-compose.yml、nginx.conf、.env.example
├── monitoring/                # prometheus.yml、Grafana 数据源
└── scripts/                   # locustfile.py、migrate_sim.py、bench_e1.py、bench_e4.py
```

## 本地运行（不需要 Docker）

```powershell
cd backend
python -m pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

另开一个终端：

```powershell
cd frontend
npm install
npm run dev
```

打开 http://localhost:5173，注册后即可上传。上传按 5MB 分片；同一用户再次上传相同 MD5
会直接秒传；中断后重新选择同一文件会从 `uploaded` 列表续传。

后端默认把数据放在 `backend/data/`（SQLite + `nodes/minio-1..3`），可用环境变量覆盖：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `CLOUDDISK_DATA` | `backend/data` | 数据根目录 |
| `CLOUDDISK_DB` | `sqlite:///.../clouddisk.db` | 数据库 URL，可换 MySQL |
| `CLOUDDISK_SECRET` | `dev-secret-change-me` | 令牌签名密钥 |
| `CLOUDDISK_CHUNK_SIZE` | `5242880` | 分片大小（字节） |
| `CLOUDDISK_NODES` | `minio-1,minio-2,minio-3` | 物理节点列表 |
| `CLOUDDISK_RATE_CAPACITY` | `120` | 令牌桶容量 |
| `CLOUDDISK_RATE_RATE` | `2` | 每秒补充令牌数 |

## Docker Compose

```bash
cd deploy
cp .env.example .env      # 然后修改 .env 中的密码与密钥
docker compose up -d --build
```

所有密码与密钥都从 `.env` 读取，仓库中没有可用的真实凭据；部署到任何可访问的网络前请务必修改。演示账号 `demo/demo123` 默认关闭，只有设置 `CLOUDDISK_SEED_DEMO=true` 才会在启动时创建。

入口 http://localhost:8080 ，Prometheus http://localhost:9090 ，Grafana http://localhost:3000
（admin/admin）。Compose 会启动 MySQL、三套 MinIO、后端（2 worker）、前端、Nginx、
Prometheus 与 Grafana。Nginx 的 `client_max_body_size` 为 8m，并对 `/api/` 关闭请求缓冲，
避免大分片触发 413。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/auth/register` | 注册 |
| POST | `/api/auth/login` | 登录，返回 Bearer 令牌 |
| GET | `/api/auth/me` | 当前用户与配额 |
| POST | `/api/files/init` | 初始化上传；命中 MD5 返回 `exists=true` |
| PUT | `/api/files/{id}/chunks/{idx}` | 上传一个分片（原始字节，`X-Chunk-MD5` 校验） |
| POST | `/api/files/{id}/complete` | 合并、校验整文件 MD5、转 ready |
| GET | `/api/files?status_filter=ready` | 文件列表（限流） |
| GET | `/api/files/{id}/download` | 下载 |
| DELETE | `/api/files/{id}` | 移入回收站 |
| POST | `/api/files/{id}/restore` | 从回收站还原 |
| POST | `/api/files/{id}/share` | 生成分享令牌 |
| GET | `/api/s/{token}` | 分享元数据（公开） |
| GET | `/api/s/{token}/download` | 分享下载（公开） |
| GET | `/api/admin/stats` | 文件数、缓存命中率、限流与环分布 |
| GET | `/healthz` / `/metrics` | 健康检查 / Prometheus 文本指标 |

## 算法要点

- **一致性哈希**：每个物理节点 150 个虚拟节点，MD5 前 32 位映射到 `[0, 2^32)`，`bisect`
  顺时针查找，单次定位 O(log V)。3 节点 V=450，扩容到 4 节点时理论迁移比例约 1/(N+1)。
- **分片与秒传**：`ceil(size/5MB)` 个分片，按 `file_id:idx` 定位节点；合并按 `idx` 升序，
  先校验 `0..total-1` 连续，再比对整文件 MD5。相同 MD5 直接复用对象，不重复上传。
- **LRU**：`OrderedDict` 实现哈希表 + 双向链表，get/put O(1)，容量 2000，统计命中率。
- **令牌桶**：容量 120、2 令牌/秒，超限返回 429 与 `Retry-After`。

## 测试

```powershell
cd backend
python -m pytest
```

覆盖：哈希环分布与扩缩容迁移、LRU 淘汰与命中率、令牌桶、分片切分/合并、完整上传下载、
秒传、断点续传、分享、回收站、分片 MD5 校验失败。

## 实验脚本

```powershell
python scripts/migrate_sim.py --chunks 100000
locust -f scripts/locustfile.py --host http://127.0.0.1:8000
```

`migrate_sim.py` 对比取模与一致性哈希在 3→4 节点时的迁移片数、比例、耗时与负载标准差；
具体数值随 `--vnodes`、Python 版本与机器变化，报告中的表格为示例口径，答辩前请以本机
实测结果替换。Locust 场景为 8:2 的列表读与健康检查，用于观察 P95 与 429 比例。

## 说明

- 本地开发用目录模拟 MinIO，生产 compose 才挂真实 MinIO；两者对象键布局一致。
- 前端未做虚拟滚动与断点续传的本地记录，刷新页面后重新选择文件即可续传（服务端保留
  `uploaded` 列表）。
- 课程报告位于上级目录 `云计算课程设计报告.docx`，第 8.5 节列出本工程的提交内容与行数。