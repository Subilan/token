# unified-token-usage

把本机 coding harness 的本地会话与用量记录规范化到 `usage-client.sqlite3`。
客户端同步模块 `src.client` 是当前主入口；原先面向服务端账单导出的平台适配器
保留在 `src.server`，仅用于兼容历史数据，已标记为 deprecated。

## 客户端同步

在仓库根目录执行：

```bash
cd unified-token-usage
python3 -m src sync
```

不需要传任何数据路径。默认行为：

- 扫描 `~` 下各 harness 的约定目录。
- 将结果原子写入仓库根目录的 `usage-client.sqlite3`。
- 同一 harness 每轮按完整快照替换，删除已不存在的旧聚合行。
- `adapter_version` 以 `server-backfill:` 开头的一次性外部归因记录会被保留；
  如果本地实时日志后来覆盖了同一 `(harness, date, model_id)`，则以实时记录为准。
- 对未安装或尚无约定目录的 harness 输出 `missing`，不影响其它 harness。

可选参数仅用于本地覆盖或测试：

```bash
python3 -m src sync --store /path/to/usage-client.sqlite3
python3 -m src sync --home /path/to/test-home
python3 -m src sync --source pi=/path/to/pi/sessions
```

`--source HARNESS=PATH` 可以重复传入，也可以为同一 harness 提供多个路径。
未指定时始终优先使用下表的内置约定位置。

## 默认位置与适配器

每个 harness 对应 `src/client/adapters/` 下的一个适配器对象，适配器自行声明约定位置和解析规则。

| Harness (`harness`) | 显示名 | 默认约定位置 | 解析来源 |
|---|---|---|---|
| `codex` | Codex | `~/.codex/sessions`、`~/.codex/archived_sessions` | `token_usage_record`；旧会话从 `token_count` 的累计差值恢复 |
| `claude-code` | Claude Code | `~/.claude/projects` | `assistant` 消息的 `message.usage` |
| `pi` | Pi | `~/.pi/agent/sessions` | assistant 消息的 `message.usage` |
| `oh-my-pi` | oh my pi | `~/.omp/agent/sessions` | assistant 消息的 `message.usage` |
| `opencode` | OpenCode | `~/.local/share/opencode/opencode.db` | `message` 表中 assistant 消息的 `tokens` |

## 客户端数据结构

客户端不保留 `platform` 或 `provider`，只以 `harness` 区分客户端类型。
`usage-client.sqlite3` 的 `user_version` 为 `1`：

```sql
CREATE TABLE usage_records (
    harness TEXT NOT NULL,
    date TEXT NOT NULL,
    model_id TEXT NOT NULL,
    input_tokens INTEGER NOT NULL CHECK (input_tokens >= 0),
    output_tokens INTEGER NOT NULL CHECK (output_tokens >= 0),
    cached_tokens INTEGER NOT NULL CHECK (cached_tokens >= 0),
    adapter_version TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (harness, date, model_id),
    CHECK (cached_tokens <= input_tokens)
) WITHOUT ROWID;

CREATE TABLE sync_log (
    harness TEXT NOT NULL,
    adapter_version TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    source_path TEXT NOT NULL,
    synced_at TEXT NOT NULL,
    record_count INTEGER NOT NULL CHECK (record_count >= 0),
    PRIMARY KEY (harness, adapter_version, content_sha256)
) WITHOUT ROWID;
```

前端只需要读取 `usage_records` 的 `harness`、`date`、`model_id` 和三个 token 字段，
不依赖 `adapter_version`、`updated_at` 或 `sync_log`。

## 规范化与去重规则

- 日期统一按 UTC+8 自然日聚合，格式为 `YYYY-MM-DD`。
- `input_tokens` 是包含缓存命中和缓存写入的总输入，`cached_tokens` 是其缓存命中子集。
- `output_tokens` 是总输出；推理 token 若属于输出组成，不重复累加。
- `model_id` 统一为 `vendor/model` 或显式的 `unknown`。目前为两个无法从常见前缀推断的
  harness 模型保留了明确别名：`qianfan-code-latest` → `qianfan/qianfan-code-latest`，
  `big-pickle` → `opencode/big-pickle`。
- Codex 按 `response_id` 去重；Claude Code 按 `message.id` 去重
  （同一响应的多个内容块会重复写入）；Pi 和 oh my pi 按会话条目 `id` 去重；
  OpenCode 直接使用 `message` 主键行。
- Claude Code 的输入映射为
  `input_tokens + cache_creation_input_tokens + cache_read_input_tokens`，
  缓存取 `cache_read_input_tokens`。
- Pi 与 oh my pi 的输入映射为 `input + cacheRead + cacheWrite`，缓存取 `cacheRead`；
  已验证 `totalTokens` 等于这四项加 `output`。
- OpenCode 的输入映射为 `input + cache.read + cache.write`。其存储口径把
  `reasoning` 作为与 `output` 相加的独立输出桶，因此 `output_tokens` 写入
  `output + reasoning`，避免丢失推理 token；缓存取 `cache.read`。
- 零 token 的响应、错误快照和 Claude 的 `<synthetic>` 记录不产生聚合行。

## 敏感信息边界

客户端同步只访问上表中的会话目录、会话 JSONL 和 `opencode.db` 的 `message` 表：

- 不读取 `auth.json`、凭据文件、配置文件、环境变量、shell 历史或账户表。
- OpenCode 数据库以 SQLite `mode=ro` 和 `query_only` 打开。
- 适配器只提取时间、用量、模型名和去重标识；对话正文、工具输出、推理正文、
  provider 原始载荷、`credentialId` 等字段不会写入数据库或日志。
- 对会话 JSONL 中尚未写完的末尾行采用容错跳过，避免与正在运行的 harness 竞争。

## 测试

```bash
cd unified-token-usage
python3 -m unittest discover -s tests -v
```

测试同时覆盖新的客户端同步模块与保留的服务端逻辑。

## 已弃用的服务端模块

`src.server` 保留原有 schema v3、平台/provider 维度、版本化适配器和
`ingest`/`export` 逻辑，仅用于历史服务端导出兼容。其 CLI 会打印弃用警告：

```bash
python3 -m src.server --help
```

新功能和后续维护集中在 `src.client`；服务端模块不再接收新能力。
