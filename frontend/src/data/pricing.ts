export interface ModelPrice {
  modelId: string;
  displayName: string;
  vendorLabel: string;
  /** 未命中缓存的输入 Token 单价，单位：人民币元 / 百万 Token。 */
  inputPerMillion: number;
  /** 缓存命中输入 Token 单价，单位：人民币元 / 百万 Token。 */
  cachedInputPerMillion: number;
  /** 输出 Token 单价，单位：人民币元 / 百万 Token。 */
  outputPerMillion: number;
  sourceName: string;
  sourceUrl: string;
  basis: string;
  note?: string;
}

export const PRICING_AS_OF = "2026-12-19";

const DEEPSEEK_PRICING_URL =
  "https://api-docs.deepseek.com/zh-cn/quick_start/pricing/";
const ZHIPU_PRICING_URL =
  "https://docs.bigmodel.cn/cn/guide/start/pricing";
const COMMAND_CODE_PRICING_URL = "https://commandcode.ai/pricing";
const OPENCODE_MODELS_URL = "https://opencode.ai/docs/console/models/";
const USD_CNY_REFERENCE_URL =
  "https://api.frankfurter.dev/v1/latest?from=USD&to=CNY";
const USD_TO_CNY_REFERENCE = 6.7038;

const DEEPSEEK_FLASH_PEAK = Object.freeze({
  vendorLabel: "DeepSeek",
  inputPerMillion: 2,
  cachedInputPerMillion: 0.04,
  outputPerMillion: 8,
  sourceName: "DeepSeek 官方 API 定价",
  sourceUrl: DEEPSEEK_PRICING_URL,
  basis: "高峰时段刊例价",
});

/**
 * 独立、手工维护的人民币价格目录。
 *
 * 运行时不请求价格接口，也不把费用写回 SQLite；每次查询都根据当前目录和
 * 用量行动态计算。DeepSeek 官网按空闲/高峰区分，由于数据库只有日粒度，
 * 这里统一选用更保守的高峰时段价格。
 */
export const PRICE_CATALOG: Readonly<Record<string, ModelPrice>> = Object.freeze({
  "deepseek/deepseek-flash": Object.freeze({
    ...DEEPSEEK_FLASH_PEAK,
    modelId: "deepseek/deepseek-flash",
    displayName: "DeepSeek Flash",
    note: "官方当前模型为 DeepSeek-V4.1-Flash-1214。",
  }),
  "deepseek/deepseek-v4-flash": Object.freeze({
    ...DEEPSEEK_FLASH_PEAK,
    modelId: "deepseek/deepseek-v4-flash",
    displayName: "DeepSeek V4 Flash",
    note: "官方说明旧模型名仍由 V4.1-Flash-1214 提供服务，并按 Flash 价格计费。",
  }),
  "deepseek/deepseek-v4.1-flash": Object.freeze({
    ...DEEPSEEK_FLASH_PEAK,
    modelId: "deepseek/deepseek-v4.1-flash",
    displayName: "DeepSeek V4.1 Flash",
    note: "V4.1 Flash 模型族按官方 DeepSeek Flash 高峰时段价格估算。",
  }),
  "deepseek/deepseek-v4.1-flash-1017": Object.freeze({
    ...DEEPSEEK_FLASH_PEAK,
    modelId: "deepseek/deepseek-v4.1-flash-1017",
    displayName: "DeepSeek V4.1 Flash 1017",
    note: "V4.1 Flash 快照按官方 DeepSeek Flash 高峰时段价格估算。",
  }),
  "deepseek/deepseek-v4-flash-vision-exp": Object.freeze({
    ...DEEPSEEK_FLASH_PEAK,
    modelId: "deepseek/deepseek-v4-flash-vision-exp",
    displayName: "DeepSeek V4 Flash Vision Exp",
    note: "官方说明该旧模型已下线，请求由 DeepSeek-V4.1-Flash-1214 提供服务，并按 Flash 价格计费。",
  }),
  "deepseek/deepseek-v4-pro": Object.freeze({
    modelId: "deepseek/deepseek-v4-pro",
    displayName: "DeepSeek V4 Pro",
    vendorLabel: "DeepSeek",
    inputPerMillion: 9,
    cachedInputPerMillion: 0.3,
    outputPerMillion: 27,
    sourceName: "DeepSeek 官方 API 定价",
    sourceUrl: DEEPSEEK_PRICING_URL,
    basis: "高峰时段刊例价",
  }),
  "zhipu/glm-5.3": Object.freeze({
    modelId: "zhipu/glm-5.3",
    displayName: "GLM-5.3",
    vendorLabel: "智谱",
    inputPerMillion: 8,
    cachedInputPerMillion: 2,
    outputPerMillion: 28,
    sourceName: "智谱官方 API 定价",
    sourceUrl: ZHIPU_PRICING_URL,
    basis: "官方人民币目录价",
    note: "缓存存储限时免费，未计入估算。",
  }),
  "opencode/big-pickle": Object.freeze({
    modelId: "opencode/big-pickle",
    displayName: "Big Pickle",
    vendorLabel: "OpenCode",
    inputPerMillion: 0,
    cachedInputPerMillion: 0,
    outputPerMillion: 0,
    sourceName: "OpenCode 模型目录",
    sourceUrl: OPENCODE_MODELS_URL,
    basis: "OpenCode 限时免费 stealth 模型",
    note: "Big Pickle 在 OpenCode 上免费提供；若免费期结束或转为付费，需要重新核价。",
  }),
  "openai/gpt-5.4": Object.freeze({
    modelId: "openai/gpt-5.4",
    displayName: "GPT-5.4",
    vendorLabel: "OpenAI",
    inputPerMillion: 2.5 * USD_TO_CNY_REFERENCE,
    cachedInputPerMillion: 0.25 * USD_TO_CNY_REFERENCE,
    outputPerMillion: 15 * USD_TO_CNY_REFERENCE,
    sourceName: "Command Code 模型目录价（美元换算）",
    sourceUrl: COMMAND_CODE_PRICING_URL,
    basis: "Command Code 公开目录价 × 2026-12-18 参考汇率 6.7038",
  }),
  "openai/gpt-5.6-sol": Object.freeze({
    modelId: "openai/gpt-5.6-sol",
    displayName: "GPT-5.6 Sol",
    vendorLabel: "OpenAI",
    inputPerMillion: 5 * USD_TO_CNY_REFERENCE,
    cachedInputPerMillion: 0.5 * USD_TO_CNY_REFERENCE,
    outputPerMillion: 30 * USD_TO_CNY_REFERENCE,
    sourceName: "Command Code 模型目录价（美元换算）",
    sourceUrl: COMMAND_CODE_PRICING_URL,
    basis: "Command Code 公开目录价 × 2026-12-18 参考汇率 6.7038",
  }),
  "openai/gpt-6-sol": Object.freeze({
    modelId: "openai/gpt-6-sol",
    displayName: "GPT-6 Sol",
    vendorLabel: "OpenAI",
    inputPerMillion: 2 * USD_TO_CNY_REFERENCE,
    cachedInputPerMillion: 0.2 * USD_TO_CNY_REFERENCE,
    outputPerMillion: 10 * USD_TO_CNY_REFERENCE,
    sourceName: "Command Code 模型目录价（美元换算）",
    sourceUrl: COMMAND_CODE_PRICING_URL,
    basis: "Command Code 公开目录价 × 2026-12-18 参考汇率 6.7038",
  }),
  "openai/gpt-6-luna": Object.freeze({
    modelId: "openai/gpt-6-luna",
    displayName: "GPT-6 Luna",
    vendorLabel: "OpenAI",
    inputPerMillion: 0.1 * USD_TO_CNY_REFERENCE,
    cachedInputPerMillion: 0.01 * USD_TO_CNY_REFERENCE,
    outputPerMillion: 0.5 * USD_TO_CNY_REFERENCE,
    sourceName: "Command Code 模型目录价（美元换算）",
    sourceUrl: COMMAND_CODE_PRICING_URL,
    basis: "不超过 272K 上下文的基础档目录价 × 2026-12-18 参考汇率 6.7038",
    note: "超过 272K 上下文时官方价格翻倍；日粒度数据无法拆分单次上下文长度，当前按基础档估算。",
  }),
});

export interface PriceSource {
  name: string;
  url: string;
}

export const PRICE_SOURCES: readonly PriceSource[] = Object.freeze([
  Object.freeze({ name: "DeepSeek 模型 & 价格", url: DEEPSEEK_PRICING_URL }),
  Object.freeze({ name: "智谱 API 定价", url: ZHIPU_PRICING_URL }),
  Object.freeze({ name: "OpenCode 模型与计费", url: OPENCODE_MODELS_URL }),
  Object.freeze({ name: "Command Code 模型定价", url: COMMAND_CODE_PRICING_URL }),
  Object.freeze({
    name: "Frankfurter USD/CNY 参考汇率",
    url: USD_CNY_REFERENCE_URL,
  }),
]);

export function getModelPrice(modelId: string): ModelPrice | undefined {
  return PRICE_CATALOG[modelId];
}
