# 欧陆风云 V

适配器把两份时间不同的观察交给模型。存档提供国家、财政和首都数值。游戏在前台时，截图显示当前面板、弹窗和暂停状态。发送按键或点击后，用新截图判断是否生效。存档中的数值要等下一次保存才会更新。

## 配置

在安装了本项目的 Python 环境中，用 PowerShell 检查单机存档。Windows 上的路径常见于“文档”，重定向到 OneDrive 时请改用实际目录。

```powershell
$saves = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Paradox Interactive\Europa Universalis V\save games'
eu5-mcp --save "$saves"
```

这是供 MCP 客户端启动的 stdio 服务，也可用 `python -m eu5_mcp --save "$saves"`。可以把 `--save` 指向一个完整的 `.eu5` 路径。目录模式按修改时间挑选当前目录最近的存档，包含手动档，忽略子目录和符号链接。多条战役共用目录时，优先指定文件，避免串档。默认选择存档中唯一的玩家国家。观察者存档或多名玩家记录需要 `--country`，例如 `--country FRA` 或 `--country 125`。这个参数只选择要读取的数据，不切换游戏里的国家。

**普通二进制存档需要另配本地解码器。** 从 [Rakaly CLI 发布页](https://github.com/rakaly/cli/releases) 取得与游戏补丁匹配的版本，按实际路径配置 MCP 客户端传给服务器进程的环境变量。以下示例启用前台输入，去掉 `--enable-input` 即可只观察。

```powershell
$env:EU5_RAKALY = 'D:\Tools\Rakaly\rakaly.exe'
eu5-mcp --save "$saves" --country FRA --enable-input
```

请把 `FRA` 换成实际游玩的国家代码，单人档一般可省略 `--country FRA`。只设置你信任的本机程序绝对路径。适配器用 [Rakaly 的标准输出模式](https://github.com/rakaly/cli#melting-save-files) 读取明文，无需修改存档，没有下载器。解码超时为 120 秒。[Rakaly 变更记录](https://github.com/rakaly/cli/blob/master/CHANGELOG.md) 将 EU5 1.4.7 支持列在 0.8.23。新游戏版本可能需要更新的解码器。

## 在 MCP 客户端验证

1. 载入自己的单机战役，暂停游戏并保存。调用 `observe()`，确认日期、国家和金库与保存时一致。若看到另一条战役，停止输入并指定正确存档。
2. 在默认按键布局下，检查截图中的游戏窗口、暂停状态、焦点和弹窗。主地图可操作且没有文本框聚焦时，用本帧的 `frame_id` 调用 `command(name="economy", frame_id=…)`。
3. 再次调用 `observe()`，看经济面板是否出现。若需要操作其中的按钮，依据新截图定位，调用 `click(x=…, y=…, frame_id=…, button="left")`。坐标是截图中的像素。每次输入后都重新观察，未看到预期结果就停下检查。
4. 若要核对数值变化，等下一次保存结束再读，检查 `modified_unix` 和 `date`。同日保存可能仅改变文件修改时间。切换暂停会使时间继续流逝或停止，不能当成“确保已暂停”来重复调用。

## 观察结果

下例是合成存档的部分输出。未知的数值字段省略，保存的零值保留。`income_less_expense` 由收入减支出计算，`monthly_gold` 保留存档值，两者可不同。

```json
{
  "game": "eu5",
  "source": "save",
  "live": false,
  "encoding": "text",
  "date": "1501.12.5",
  "version": "1.4.7",
  "country": {"id": "125", "tag": "XYZ", "capital": 902, "owned_location_count": 3},
  "economy": {"income": 13.9, "expense": 15.1, "monthly_gold": -3, "income_less_expense": -1.2},
  "currency": {"gold": 80.375, "prestige": -2.5, "stability": 0},
  "capital": {"control": 0.7, "development": 2.8}
}
```

适配器直接解析明文和 ZIP 中的明文 `gamestate`，其他受支持的二进制档交给 Rakaly。输入、解压内容或解码输出分别限 512 MiB。读取中检测到存档被改写、国家不明确、缺少已知数值字段时会报错。进程在内存中保留上一次的摘要，文件标识、修改时间、大小、路径或国家参数变化时重新解析。若外部工具原地替换数据又保留了全部文件属性，请重启 MCP 服务。存档解析只返回选定字段，不回传账号名、玩家名、存档标签或原文。截图仍可能显示个人信息。

## 默认操作

| 操作 | 默认按键 |
| --- | --- |
| `government`、`economy`、`production`、`society` | F1 至 F4 |
| `diplomacy`、`military`、`geopolitics`、`advances` | F5 至 F8 |
| `center_capital`、`find_location`、`map_modes` | Home、F、M |
| `map_terrain`、`map_materials`、`map_control` | Ctrl+Q、Ctrl+R、Ctrl+T |
| `map_population`、`map_cultures`、`map_religions`、`map_proximity` | Ctrl+D、Ctrl+F、Ctrl+G、Ctrl+Y |
| `back`、`toggle_pause` | Esc、空格 |

键位参考 [ShortcutPosters](https://www.shortcutposters.com/games/europa-universalis-5/) 和 [DefKey](https://defkey.com/europa-universalis-5-shortcuts)。自定义绑定、输入法、补丁和当前面板均会影响结果。部分键位表给 Ctrl+R 列出多种含义，须以本机的地图模式提示为准。

## 验证范围

代码按社区公开的 [EU5 存档结构](https://github.com/adnan-kutay-yuksel/eu5-save-mcp/blob/main/src/eu5/save.ts) 和 [经济字段说明](https://github.com/umutc4n/eu5-strategy-mcp) 编写，面向 1.4 系列字段。离线测试覆盖合成明文、压缩包、解码器调用模拟、国家选择、数值提取和损坏档拒绝。尚未用真实战役、真实 Rakaly 二进制或运行中的游戏验收。此版本通过本地存档与前台界面工作，不安装 Mod，不读取进程内存，不使用控制台。
