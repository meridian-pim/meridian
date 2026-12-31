# 单项复核示例

使用本目录的 [清单](meridian.toml) 加载示例。本人选定本地待办日历，开启项目或标签读取，勾选允许的对象并给设备签发相应的读取权限。无需写权限。保留增量流原有的分页和确认流程。

下例在设备客户端运行。传入已核实账号、插件、设备、日历来源和有效权限的当前会话。此处的 `post` 由客户端封装，只能向已核实的 HTTPS 插件基址发送独立 Bearer PAT，禁止 Cookie、重定向、缓存以及记录敏感正文，非 200 直接报错。不要把令牌传给宿主插件进程。

```ts
type Kind = "projects" | "tags"
type Row = {
  base: { id: string, name: string, version: string }
  remote: string | null
  origin_op_id: string | null
}

// expected 来自本人此前核对的来源和同类目录行。调用者已核实队列绑定不变。
async function recheck(
  post: (route: string, body: object) => Promise<Row>,
  scope: string, kind: Kind, expected: Row,
) {
  const { id, name, version } = expected.base
  const now = await post("catalog/lookup", { scope, kind, id })
  if (now.base.id !== id || now.base.name !== name ||
      now.base.version !== version || now.remote !== expected.remote) {
    throw new Error("目录或来源绑定已变化，请重新核对")
  }
  // 通过后仅继续原有的预览和确认，不替换原操作基线。
}
```

`scope` 传自查返回的 `catalog_scope`。不要将 ID 转为数字。失败时保留本地队列，禁止按名称匹配、自动新建或退回缓存快照。写入仍需独立授权，待办关联还要验证待办的 `links.version`。详见[协议与错误处理](../../../docs/plugin-sdk-v2.md#按编号定点复核)。
