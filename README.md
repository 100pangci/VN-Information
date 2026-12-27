# 视觉小说整理 Skill

<a name="project-top"></a>

<p align="center"><img src=".github/readme-banner.svg" width="100%" alt="Agent skill / Visual novels — A tidy visual novel library"></p>

<p align="center"><a href="#guide-1">配置自己的游戏库</a> &nbsp; · &nbsp; <a href="#guide-2">自定义命名</a> &nbsp; · &nbsp; <a href="#guide-4">批量预览与恢复</a></p>

项目级 OpenCode skill：`.opencode/skills/vn-organize/SKILL.md`。

用于识别视觉小说及实际发行版本、自定义命名、生成整理预览，再由用户确认具体操作。Python 3，辅助脚本无第三方依赖。

<a name="guide-1"></a>

## 配置自己的游戏库

本项目不内置任何个人 NAS 地址或库存。首次使用时告诉 Agent 游戏库和待整理区的路径；也可复制 `.opencode/skills/vn-organize/library.example.json` 为同目录的 `library.local.json`，在本地填写路径、排除目录及可选代理。

本地配置由 Agent 读取；命令行脚本仍需显式指定参数。配置里的 `~` 由 Agent 展开，相对数据路径以启动项目为基准。

在这个目录启动 OpenCode，使用：

> 使用 @vn-organize，检查待整理区前 5 个条目，先给我整理方案，不要移动文件。

<a name="guide-2"></a>

## 自定义命名

支持与 VNDB-GUI 一致的八个变量：

`{developer}`、`{date}`、`{title}`、`{vid}`、`{platform}`、`{group}`、`{patch_date}`、`{language}`。

可以直接说：

> 使用 @vn-organize，这次目录名用 `[{developer}][{date}]{title}[{vid}][{language}]`，先预览。

也可以编辑 `.opencode/skills/vn-organize/naming.json`，新增或切换模板。目录名和压缩包名可分别设置；模板不要求包含全部变量。临时指定格式不改默认配置，只有明确要求“保存模板”才持久化。

默认目录模板是 `[{developer}]{title}`，**只是可修改的默认值，不是硬性规则**。完整 GUI 格式作为压缩包模板和另一套预设提供。公开的 `naming.json` 是通用默认值，个人预设不要直接提交。

## 包含内容

- `SKILL.md`：识别、查询、模板选择、预览、确认、执行及复核流程。
- `references/`：NAS 目录约定、自定义命名细则和 VNDB 请求参数。
- `scripts/vndb_query.py`：无第三方依赖的只读 VNDB 查询工具。
- `scripts/bulk_vnid_preview.py`：只读扫描 Game 根目录一层并串行匹配 VNDB，输出补 ID 预览；不执行重命名。
- `scripts/recheck_vnid_candidates.py`：二次复核未决条目，先查询完整原名；删减版本线索后的结果只作为人工复核候选。
- `scripts/render_name.py`：根据 JSON 元数据和任意受支持模板预览名称。
- `tests/`：离线单元测试，不读取 NAS。

辅助脚本不会移动、解压、重命名或删除任何游戏文件。创建这个 skill 不等于执行游戏整理。

<a name="guide-4"></a>

## 批量预览与恢复

以下路径为示例，按自己的库替换。执行全量查询前先检查小批预览；需要代理时额外传入自己的 `--proxy` 地址。

```bash
python3 .opencode/skills/vn-organize/scripts/bulk_vnid_preview.py \
  --root "$HOME/Games/VisualNovels" --exclude-dir Inbox --exclude-dir Deferred \
  --limit 5 --output reports/preview.json --progress reports/progress.json

python3 .opencode/skills/vn-organize/scripts/recheck_vnid_candidates.py \
  --input reports/preview.json \
  --output reports/recheck.json --progress reports/recheck-progress.json
```

第一次预览必须在 `--limit N`（正整数）和 `--all` 之间选一个。默认排除 `Inbox`、`Deferred`，额外的 `--exclude-dir` 只接受根目录下一层的目录名。小批预览结束后，若已确认要查全库，改用 `--all` 并换一组新的输出和进度文件名。

两个脚本都会在写出结果 JSON 时一并生成同名 Markdown，例如 `reports/preview.md`。请给结果、检查点和 Markdown 分配独立路径，避免覆盖已有报告。复核脚本只处理 `ambiguous_exact`、`candidate_review`、`exact_but_incomplete` 和 `not_found`。遇到 `query_failed`，请先恢复产生该错误的那一步。

- 标题精确匹配忽略大小写、字符宽度和空白，但保留 `＋`、`!` 等标点，避免把续作/附加篇误认成本篇。
- 两个批量脚本每完成一项就保存检查点。连续 5 次查询错误会暂停，处理过程中按 Ctrl+C 会保存进度并返回 130。
- 中断或请求失败后，使用原命令加 `--resume`，先重试失败项，再处理剩余项。不重复已有成功项。
- `traversal_complete` 表示计划已遍历；只有已遍历且没有 `query_failed` 才会 `complete=true`、退出码为 0。它不表示所有作品都已识别或批准整理。
- `--resume` 只接受未完成的 `schema_version=2` 检查点，并核对根目录或输入文件路径与查询计划。计划变化、版本过旧或已完成时，请换一组文件名重新生成。
- 网络共享的挂载、权限和授权范围仍需由 Agent 在调用前确认；脚本不负责挂载 NAS。

## 上传 GitHub 前

`.gitignore` 默认排除 `reports/`（包括库存、API 响应、执行日志和检查点）、`*.local.json`、本机 `AGENTS.md`、`.env`、Python 缓存及编辑器配置。本地报告可以保留，无需删除。

只发布 README、`.gitignore` 和 `.opencode/skills/vn-organize/` 下的通用文档、示例、脚本与测试。不要上传整个工作目录压缩包；GitHub 网页上传也不会自动遵守 `.gitignore`。

提交前检查 `git status --short` 和 `git diff --cached`；`.gitignore` 不会保护已经被 Git 跟踪或通过 `git add -f` 强制添加的文件。若曾提交密钥，应先撤销密钥并清理历史，而不是只添加忽略规则。

## 测试

运行测试：

```bash
python3 -m unittest discover -s .opencode/skills/vn-organize/tests -v
```

如需在所有项目中使用，可将整个 `vn-organize` 目录复制到 `~/.config/opencode/skills/`；本项目只提供项目级安装，不修改全局配置。

---

<p align="center"><a href="https://github.com/100pangci">100pangci</a> &nbsp; · &nbsp; <a href="#project-top">↑ VN-Information</a></p>
