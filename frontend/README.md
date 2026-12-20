# Token 用量前端

```bash
npm install
npm run dev      # 本地预览；usage-client.sqlite3 变化时自动刷新
npm test
npm run build    # 输出纯静态站点到 dist/
```

运行时由浏览器通过 SQLite WASM 读取 `usage-client.sqlite3`，不依赖后端。价格目录维护在
`./src/data/pricing.ts`，参考花费每次查询时动态计算。
