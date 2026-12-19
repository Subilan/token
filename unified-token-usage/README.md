# unified-token-usage

把不同平台导出的 Token 使用数据转换为同一个按日聚合的数据格式，并通过带时间戳版本的适配器支持后续增量更新、去重和格式升级。

程序不会推断、扫描或默认读取任何原始数据目录。每个输入都必须显式表达为一个二元组：

```text
(文件路径, 平台格式)
```

平台格式可以只写平台名（使用该平台最新时间戳版本），也可以用 `平台@版本` 固定到某个适配器版本。

## 统一数据格式

每条统一记录包含以下字段，其余用户、请求次数、费用、积分、工具调用等都丢弃：

```json
{
  "platform": "deepseek",
  "provider": "deepseek",
  "date": "2026-04-27",
  "model_id": "deepseek/deepseek-v4-pro",
  "input_tokens": 12345,
  "output_tokens": 678,
  "cached_tokens": 9000
}
```

- `platform`：来源平台。
- `provider`：实际提供服务的渠道或平台标识，支持用 `/` 表示父子层级，例如 `qianwen`、`baidu-qianfan`、`commandcode/pareto`。
- `date`：UTC+8 时区下的自然日，格式为 `YYYY-MM-DD`。
- `model_id`：模型 ID，格式为 `厂商/模型名`，例如 `deepseek/deepseek-v4.1-flash`。无法确定模型且未指定 fallback 时为 `unknown`。
- `input_tokens`：包含缓存命中和缓存写入的总输入 Token。
- `output_tokens`：输出 Token。
- `cached_tokens`：缓存命中/读取 Token，始终是 `input_tokens` 的子集。

各平台到统一字段的映射：

| 平台 | Provider | 输入 Token | 输出 Token | 缓存 Token | 说明 |
|---|---|---|---|---|---|
| Command Code `commandcode` | `commandcode/<原始 provider>`（缺省 `commandcode`） | `tokensIn` | `tokensOut` | `cacheReadInputTokens` | 解析年度接口 `/internal/usage/year?year=YYYY` 的分日、分模型、分 Provider 汇总；`tokensIn` 已包含缓存读取与缓存写入，`cached_tokens` 只记录缓存读取 |
| DeepSeek `deepseek` | `deepseek` | `PROMPT_CACHE_HIT_TOKEN + PROMPT_CACHE_MISS_TOKEN` | `RESPONSE_TOKEN` | `PROMPT_CACHE_HIT_TOKEN` | 从 `series[].model` 识别模型，按日期和模型汇总；纯 `cost` 导出返回 0 条 |
| OpenCode `opencode` | 原始导出的 `provider` 列（缺省 `opencode`） | `input_tokens + cache_read_tokens + cache_write_5m_tokens + cache_write_1h_tokens` | `output_tokens` | `cache_read_tokens` | 从 `model` 识别模型，按日期、Provider 和模型汇总；原始 `input_tokens` 为非缓存输入 |
| 千帆 `qianfan` | `baidu-qianfan` | `输入 Token` | `输出 Token` | `缓存命中 Token` | 从 `模型/工具` 识别模型，按自然日和模型汇总 |
| 千问 `qianwenai` | `qianwen` | `usage_type=input_tokens` | `usage_type=output_tokens` | `usage_type=cached_tokens` | 原始明细不含模型；通过显式 `--models qianwenai <models.json>` 读取模型清单，清单仅对应唯一模型时采用，否则使用 fallback 或 `unknown` |

模型厂商根据模型名前缀推断，例如 `deepseek-*` → `deepseek/`、`glm-*` → `zhipu/`、`qwen-*` → `qwen/`。Router、平台或中转站名称不会被当作模型厂商。无法可靠缩写成 `厂商/模型名` 的条目不会猜测。

## 模型回退

`ingest` 支持用 `--fallback-model` 指定无法确定模型时的缺省模型 ID：

```bash
--fallback-model deepseek/deepseek-v4.1-flash
```

不传该参数时，缺省值为 `unknown`。fallback 也属于增量去重依据，修改模型清单或 fallback 后再次导入同一文件会更新已有记录。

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
  --input /path/to/qianwenai/data.json qianwenai \
  --models qianwenai /path/to/qianwenai/models.json \
  --fallback-model deepseek/deepseek-v4.1-flash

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
    InputSource(
        Path("/another/location/qianwenai/data.json"),
        "qianwenai",
        metadata_paths=(Path("/another/location/qianwenai/models.json"),),
    ),
]
store = UsageStore("/any/location/usage.sqlite3")
report = ingest_sources(
    sources,
    store=store,
    fallback_model="deepseek/deepseek-v4.1-flash",
)
```

## 增量更新与去重

- 存储以 `(platform, date, provider, model_id)` 为主键：同一平台、同一天可以为多个 Provider 或模型分别保留记录。
- 每个输入文件按日期、Provider 和模型先做适配器内汇总，再作为一次快照/局部更新写入：新键插入，重叠键更新，同一日期下已消失的 Provider/模型行会移除，文件未覆盖的旧日期保持不变。
- 相同平台、相同适配器版本、相同文件内容（SHA-256）再次导入时会直接跳过。
- 输入文件、显式模型元数据和 fallback 共同参与去重摘要；其中任一项变化都会触发重新导入。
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
        # 在这里实现新格式解析；model_id 使用 "厂商/模型名"，
        # 无法确定时保留 None，由 pipeline 应用 fallback。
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
