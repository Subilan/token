# unified-token-usage

把不同平台导出的 Token 使用数据转换为同一个按日聚合的数据格式，并通过带时间戳版本的适配器支持后续增量更新、去重和格式升级。

程序不会推断、扫描或默认读取任何原始数据目录。每个输入都必须显式表达为一个二元组：

```text
(文件路径, 平台格式)
```

平台格式可以只写平台名（使用该平台最新时间戳版本），也可以用 `平台@版本` 固定到某个适配器版本。

## 统一数据格式

每条统一记录包含以下字段，其余模型、用户、Provider、请求次数、费用、积分、工具调用等都丢弃：

```json
{
  "platform": "deepseek",
  "date": "2026-04-27",
  "input_tokens": 12345,
  "output_tokens": 678,
  "cached_tokens": 9000
}
```

- `platform`：来源平台。
- `date`：UTC+8 时区下的自然日，格式为 `YYYY-MM-DD`。
- `input_tokens`：包含缓存命中和缓存写入的总输入 Token。
- `output_tokens`：输出 Token。
- `cached_tokens`：缓存命中/读取 Token，始终是 `input_tokens` 的子集。

各平台到统一字段的映射：

| 平台 | 输入 Token | 输出 Token | 缓存 Token | 说明 |
|---|---|---|---|---|
| DeepSeek `deepseek` | `PROMPT_CACHE_HIT_TOKEN + PROMPT_CACHE_MISS_TOKEN` | `RESPONSE_TOKEN` | `PROMPT_CACHE_HIT_TOKEN` | 按日期汇总多个模型/API Key；纯 `cost` 导出不含统一字段，返回 0 条 |
| OpenCode `opencode` | `input_tokens + cache_read_tokens + cache_write_5m_tokens + cache_write_1h_tokens` | `output_tokens` | `cache_read_tokens` | 原始 `input_tokens` 为非缓存输入，统一时补齐缓存部分 |
| 千帆 `qianfan` | `输入 Token` | `输出 Token` | `缓存命中 Token` | 秒级明细按自然日汇总 |
| 千问 `qianwenai` | `usage_type=input_tokens` | `usage_type=output_tokens` | `usage_type=cached_tokens` | 毫秒时间戳按 UTC+8 转为日期；忽略 `total_tokens`、`image_tokens`、`web_search_count` 等非共同字段 |

## 使用方式

直接运行（无需安装第三方依赖）：

```bash
cd unified-token-usage

python3 -m src adapters

python3 -m src ingest \
  --store /path/to/usage.sqlite3 \
  --input /path/to/deepseek/2026-04.json deepseek \
  --input /path/to/opencode/usage-90d.csv opencode \
  --input /path/to/qianfan/usage.csv qianfan \
  --input /path/to/qianwenai/data.json qianwenai

python3 -m src export \
  --store /path/to/usage.sqlite3 \
  --output /path/to/unified.jsonl
```

输出格式由扩展名推断：`.csv` 导出 CSV，其余默认导出 JSONL，也可以用 `--file-format jsonl|csv` 显式指定。`export --platform deepseek` 可按平台筛选，但输出字段不变。

Python API 同样只接受显式的 `InputSource(path, platform_format)`：

```python
from pathlib import Path

from src import InputSource, UsageStore, ingest_sources

sources = [
    InputSource(Path("/any/location/export.json"), "deepseek"),
    InputSource(Path("/another/location/usage.csv"), "qianfan@20261219T073004Z"),
]
store = UsageStore("/any/location/usage.sqlite3")
report = ingest_sources(sources, store=store)
```

## 增量更新与去重

- 存储以 `(platform, date)` 为主键：同一平台同一天只存在一条统一记录。
- 每个输入文件按日期先做适配器内汇总，再作为一次快照/局部更新写入：新日期插入，重叠日期更新，文件未覆盖的旧日期保持不变。
- 相同平台、相同适配器版本、相同文件内容（SHA-256）再次导入时会直接跳过。
- 相同日期来自不同平台时会分别保留，不会互相覆盖。
- 即使使用 `--force` 重新解析，相同数值也不会产生重复行。
- 一批输入会在写库前全部完成解析和校验，全部成功后才在同一事务中提交，坏文件不会造成部分写入。
- SQLite 内的来源路径、文件摘要、适配器版本和更新时间仅用于增量管理，不进入统一数据导出。

## 版本化与可插拔适配器

内置适配器按以下约定发现，没有中央注册表：

```text
src/adapters/
└── deepseek/
    └── 20261219T073004Z/
        ├── adapter.py
        └── （可选的同版本私有辅助模块）
```

目录名必须是 UTC 时间戳 `YYYYMMDDTHHMMSSZ`。`adapter.py` 导出一个继承 `FileAdapter` 的 `ADAPTER` 实例：

```python
from pathlib import Path

from src.contracts import FileAdapter, UsageRecord


class NextDeepSeekAdapter(FileAdapter):
    platform = "deepseek"
    version = "20261220T000000Z"

    def parse(self, path: Path) -> list[UsageRecord]:
        # 在这里实现新格式解析；只返回统一字段。
        return []


ADAPTER = NextDeepSeekAdapter()
```

新增一个更晚时间戳的目录后，`deepseek` 会自动选择新版本，而旧的 `deepseek@20261219T073004Z` 仍可固定使用，互不影响。也可以通过 `--plugin-dir` 加载外部插件根目录，目录结构相同；若同一平台和版本重复注册，程序会明确报错。

每个版本目录只依赖稳定的 `FileAdapter`/`UsageRecord` 契约，并可包含自己的私有辅助模块，不导入其他版本的文件。平台格式变化时应新增时间戳版本，而不是原地修改旧版本。

## 测试

```bash
cd unified-token-usage
python3 -m unittest discover -s tests -v
```
