# VNDB Kana API 与 GUI 请求参数

参考源：

- `VNDB-GUI-Rs/src-tauri/src/vndb.rs`
- `VNDB-GUI-Rs/src/core/vndb.ts`
- `VNDB-GUI-Rs/src/core/filename.ts`
- 官方文档：<https://api.vndb.org/kana>（2026-10-11 已核对）

Base：`https://api.vndb.org/kana`。查询使用 POST，头部 `Content-Type: application/json` 与 `Accept: application/json`。公开 VN / release 查询不需要 Token，不改 VNDB 用户列表。

## 与 GUI 相同的请求

### 标题候选：POST /vn

```json
{
  "filters": ["search", "=", "千恋＊万花"],
  "fields": "id, title, alttitle, titles{lang, title, latin}",
  "results": 10,
  "page": 1
}
```

返回候选而不是自动选第一项。`more=true` 时可查下一页；GUI 本身只取第一页。

### ID 查作品：POST /vn

```json
{
  "filters": ["id", "=", "v19073"],
  "fields": "id, title, alttitle, titles{lang, title, latin}, image{url,dims,sexual,violence,votecount}"
}
```

`image` 这里只取元数据，不自动下载封面。查无 ID 通常是 `200 + results=[]`；HTTP 404 是路径/方法问题，不能误报“作品不存在”。

### 发行列表：POST /release

```json
{
  "filters": ["vn", "=", ["id", "=", "v19073"]],
  "fields": "id, title, alttitle, released, platforms, languages{lang}, producers{id, name, original, developer, publisher}, media{medium, qty}, extlinks{url, label}",
  "results": 100,
  "sort": "id",
  "page": 1
}
```

GUI 上限 5 页。脚本同样默认 5 页，但返回 `complete=false` 时意味着结果集不完整，不把截断当完整。可通过 `--max-pages` 明确增加；优先缩小查询需求。

使用 `--page 2` 等跳过前页时，即使到达最后一页也仍然 `complete=false`；`start_page` 标明起点，`more` 只说明后面是否还有页。Agent 合并已有前页后才能判断全集完整。

API 响应结构：`{"results": [...], "more": false}`；必须判断 `more`，不依赖返回数量猜是否结束。不加不必要的 `count=true`。

## 用于版本核实的可选扩展

`--extended` 对作品额外查询：`olang, aliases, released, titles{main,official}, developers{id,name,original}`。对标题搜索候选也追加这些字段以便先核对原语言和开发商。

对发行额外查询：`patch, official, notes, engine, resolution, languages{mtl,main,title}, vns{id,title,rtype}`。

- `patch=true` 是补丁，不等于完整游戏。
- `vns.rtype` 可为 `trial` / `partial` / `complete`；同一 release 可能对应多个 VN，合集不能简单当一个作品。
- `official` 是该 release 是否官方；汉化组不一定是 publisher，也不能按“非 developer 的第一个 producer”猜。
- `languages.mtl=true` 提示机器翻译，需要单独说明。
- VN 的 `developers` 是关联发行的合集，不一定对应手上的具体版本，优先已核实 release 的开发商。

## 脚本使用

在项目根运行，stdout 是 JSON，stderr 是错误。无第三方依赖，无自动文件写入：

```bash
python3 .opencode/skills/vn-organize/scripts/vndb_query.py search 'MUSICUS!'

python3 .opencode/skills/vn-organize/scripts/vndb_query.py vn v19073 --extended \
  --proxy http://127.0.0.1:8080

python3 .opencode/skills/vn-organize/scripts/vndb_query.py releases v19073 --extended \
  --proxy http://127.0.0.1:8080
```

这里 GUI 查询的网络 timeout 是 15 秒；脚本默认 20 秒，可 `--timeout` 指定。脚本支持已有 HTTP(S) 代理环境变量；上面的代理端口仅为示例，按本机配置替换，桌面代理不一定被命令行读取。`--proxy` 只支持 HTTP(S)，不能把 SOCKS URL 当作 urllib 可用代理，也不要修改全局环境配置。

查询串行执行，脚本同一进程内至少间隔 1.6 秒；跨多次启动仍需由 Agent 控制节奏并复用本地响应。官方有 200 请求/5 分钟及执行时间限额，单纯间隔不能保证不被限流。

429 / 500 / 502 / 503 / 504 做有限退避（遵守 `Retry-After`），仍失败就报告；400 停下检查字段，不能拿空结果顶替。响应 JSON 格式异常也报错。HTTP 错误可能返回纯文本，不只解析 `errors[0].msg`。

若代理不可用，报告网络错误，不改代理配置，不启动未授权的服务，不关闭 TLS 验证。VNDB 不收录/收录不足的条目可以保留为待确认，不能捏造 `vID`。
