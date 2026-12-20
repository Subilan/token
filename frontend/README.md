# Token 用量前端

```bash
npm install
npm run dev      # 本地预览；usage-client.sqlite3 变化时自动重载
npm test
npm run build    # 输出纯静态站点到 dist/
```

开发模式下，Vite 从仓库根目录的 `usage-client.sqlite3` 实时读取数据，文件变化时自动重载。
生产构建会在构建阶段读取同一份数据库，把用量记录直接固化进静态 JS 产物；`dist/` 中不包含
`.sqlite3` 或 WASM，运行时也不需要后端或额外请求数据文件。价格目录维护在
`./src/data/pricing.ts`，参考花费每次查询时动态计算。
