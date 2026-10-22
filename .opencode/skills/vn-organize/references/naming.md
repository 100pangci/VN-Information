# 自定义命名

## 配置及优先级

`../naming.json` 保存活动预设和多套模板。每套包含 `name`、`folder`、`archive`；没有强制要求的命名形状。

1. 用户本次明确给出的格式最高优先级。
2. 本次选定的预设高于 `active_template`。
3. 未指定时使用活动预设，不把默认值当硬性约定。

临时设置不持久化；用户说“保存这个模板”“设成默认”时才更新配置。可以为预设单独增加 `title_source` / `date_source` 来覆盖全局值；Agent 在解析字段时使用这些设置。渲染脚本只接受已解析字段，不做版本选择。

`title_source`：`original` / `release` / `zh-Hans` / `zh-Hant`。中文模式只能使用已核实中文标题，不自行翻译；缺失时询问是否回退原名。

`date_source`：`base_release` / `chinese_release`。分别指实际基础游戏 release 或实际中文完整发行 release；补丁日期始终是独立的 `patch_date`。不允许因某套格式省略 `{patch_date}` 就悄悄换掉 `{date}` 的含义。

以下都合法，变量可省略、重排和重复，文本也可自定义：

```text
[{developer}]{title}
[{developer}]{title}[{vid}]
[{date}][{developer}]{title} - {language}
【{group}】{title}[{vid}][{language}]
{title}（{developer}）[Windows完整版]
```

只允许八个受支持变量，不支持 Python 表达式、属性访问、索引、转换和格式说明符。要用字面花括号写 `{{` / `}}`；未知变量报错，不能悄悄保留或编造字段。

## 八个 GUI 变量

| 变量 | 内容与证据 |
| --- | --- |
| `{developer}` | 选定基础 release 中 `producers.developer=true` 的开发商，名称 `original || name`；多个经核实开发商用 ` & `，沿用已有库别名优先。不是汉化组/所有发行商的合集。 |
| `{date}` | 按明确的 `date_source` 选中 release 的 `released`，不是文件 mtime、下载日期，也不默认取全平台最早发行。 |
| `{title}` | 按 `title_source` 选原标题、发行标题或已核实的中文标题。日语原名按 GUI `titles[ja].title → alttitle → title`。 |
| `{vid}` | 完整 VNDB ID，例如 `v19073`，不额外加第二个 `v`；数字输入正规化为 `v数字`。 |
| `{platform}` | 实际持有版本的平台，使用 GUI 映射（如 `Windows`）；多平台只有确实包含时才用 `_` 连接。不得用 VN 全部发行平台代替本地版本。 |
| `{group}` | 经核实的本地汉化/中文发行主体；官中可用“官方中文”，需有官方完整中文发行证据。来源文件名只算声明。 |
| `{patch_date}` | 实际安装/保存的汉化补丁版本日期，有证据才填。不把游戏发售日当补丁日期。 |
| `{language}` | 实际资源语言：`CHS` / `CHT` / `JA` / `EN` 等；简繁均含可用 `CHS_CHT`。MTL 单独标注在报告，不能假装普通汉化。 |

模板不含某字段时无需为命名强行获取它，但识别作品和区分冲突所需的证据仍不能省。

### 日期精度

- `2016-07-29 → 20160729`
- `2016-07 → 20160700`
- `2016 → 20160000`
- `null` / 空 / `TBA` / 非法日期 → 缺失，不编造为 `0101` 或今天。

六位来源日期如 `030926` 只能作检索线索，不能无证据推断世纪并当最终发售日。

### 空字段与字符

- `unknown` 默认 `NO DATA`，普通缺失变量用它。`patch_date` 缺失默认空字符串。
- `omit_empty_brackets=true` 时，渲染后移除空的 `[]`（也包括只含空白的方括号）；设置 `false` 保留，匹配 GUI 自定义模板的行为。其他分隔符不会自动删除。
- `sanitize=true` 使用 GUI 全角替换：`:→： ?→？ /→／ \\→＼ *→＊ "→” <→《 >→》 |→｜`。替换变量值，不改变用户的固定文本；模板自身写入非法路径字符时报错。
- 不自动改大小写、不统一波浪号或 Unicode、不砍掉副标题；近似字符只用于冲突提醒。
- 名字只能是一个 basename，不接受 `/`、NUL、控制字符、`.` / `..`；启用兼容模式时还拒绝 Windows 保留名、结尾空格/点等。过长时报错，不悄悄截断。
- 整目录移动不修改内部文件名；原包保留 `.7z`、`.rar`、`.zip` 等扩展名，分卷保留完整 `.part1.rar`、`.7z.001` 等后缀，不能重复添加。

GUI 的 `languageLabel()` 默认回退 CHS、`developerName()` 取首个开发商、`nonDeveloperGroupName()` 取另一个 producer，以及自定义模板省略补丁日期时的隐式日期切换，都是 UI 行为，**不是事实依据**。本 skill 不复制这些容易误判的默认逻辑。

## 渲染示例

Agent 将确认后的字段写入本地 JSON，例如 `reports/example-fields.json`（示意，不代表实测数据）：

```json
{
  "developer": "ゆずソフト",
  "date": "20160729",
  "title": "千恋＊万花",
  "vid": "v19073",
  "platform": "Windows",
  "group": "落樱汉化组",
  "patch_date": "20171111",
  "language": "CHS"
}
```

在项目根运行：

```bash
python3 .opencode/skills/vn-organize/scripts/render_name.py \
  --data reports/example-fields.json --kind folder

python3 .opencode/skills/vn-organize/scripts/render_name.py \
  --data reports/example-fields.json --preset 'GUI 完整格式' --kind archive --suffix .7z

python3 .opencode/skills/vn-organize/scripts/render_name.py \
  --data reports/example-fields.json --template '【{group}】{title}[{vid}]'
```

模板可包含不在模板字段中的版本文字，例如 `{title}[FHD]`；需用户确认该版本真实存在，不因固定后缀方便就瞎填。要将版本作为新的变量，先明确扩展协议与脚本，而不是使用未支持的 `{version}`。
