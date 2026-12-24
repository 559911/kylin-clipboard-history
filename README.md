# 银河麒麟剪贴板历史（UKUI Wayland）

面向 **银河麒麟桌面操作系统 V10 SP1（UKUI Wayland 会话 + XWayland）** 的剪贴板历史面板：
按 `Win + V` 即按即现，支持文字（含富文本原格式）、图片和文件历史，点击条目可直接自动粘贴到当前输入框，并修复麒麟 Wayland 下 X11 应用（截图工具、WPS 等）复制图片/文件到剪贴板的同步问题。

> 已在银河麒麟 V10 SP1（aarch64，UKUI Wayland/XWayland，GTK 3.24）实机验证；同系 UKUI Wayland 桌面可参考使用。

## 功能特性

- **Win + V 常驻面板**：后台常驻预热界面，轻量 C 客户端通过 Unix socket 唤醒，使用系统默认 GTK 后端与缩放，遵循系统窗口过渡动画，呼出与收起轻快。
- **剪贴板历史**：自动记录文本（富文本会同时保存 `text/html` 原格式）、图片（PNG/JPEG/WebP/BMP/GIF 等）和文件（`text/uri-list`），SQLite 本地存储，最多保留 500 条并自动淘汰最旧记录。
- **富文本与文件多格式写回**：复制富文本历史时同时提供 `text/html` 与纯文本目标，粘贴到 WPS、浏览器、富文本编辑器等可保留加粗/颜色/链接等原格式；复制文件历史时同时提供 `text/uri-list`、`x-special/gnome-copied-files` 与纯文本本地路径，既能粘贴到文件管理器，也能在文本输入框中得到路径。多目标由随附的 `clipboard-history-clip-owner` 通过 Wayland `wlr-data-control` 协议提供，合成器不支持时自动回退 `wl-copy` 单类型。
- **置顶记录**：选中条目后按 `Ctrl + P` 或点击头部“置顶”按钮可置顶/取消置顶；置顶条目显示“已置顶”、始终排在最前，并在 500 条自动淘汰时最后才被清理。
- **多屏居中**：多显示器时面板在鼠标指针所在显示器的工作区内居中（避开任务栏），单屏位置与原先一致；取不到显示器信息时回退系统默认居中。
- **即点即粘贴**：在面板中点击文字/图片/文件，或选中后按 `Enter`，内容写入剪贴板后面板自动隐藏、焦点归还原窗口，并直接注入 `Ctrl+V`（常驻面板内等待焦点并用 libXtst XTest 发送，不再派生额外进程；不可用时回退 `xdotool`）。
- **快捷粘贴与类型筛选**：`Ctrl + 1`～`Ctrl + 9` 直接粘贴当前列表第 1～9 条；头部“全部 / 文本 / 图片 / 文件”按钮或 `Ctrl + Tab`（`Ctrl + Shift + Tab` 反向）按类型筛选，可与搜索组合。
- **删除撤销**：删除单条后在列表底部显示 15 秒撤销条，点击“撤销”或按 `Ctrl + Z` 可恢复原记录（保留富文本、置顶状态、使用次数及图片文件）；再次删除或隐藏面板时结束上一条撤销并清理未恢复图片。清除全部仍不可撤销。
- **大文件保护**：单个文件大于 20MB 时只复制到剪贴板并弹出通知提示手动粘贴，避免卡顿。
- **搜索与快捷键**：打开即聚焦搜索框，类型筛选与关键词搜索下推到 SQLite，完整匹配超过列表 4000 字符预览的长文本与文件路径（不再只能搜到前 4000 字符）；支持 `type:text` / `type:image` / `type:files` 与 `pin:1` / `pin:0` 搜索前缀，并记住上次使用的类型筛选。支持键盘选择、分页滚动、置顶、删除单条、清除全部。
- **主题自适应**：自动跟随 UKUI 深浅主题、主题色与系统字体；图片缩略图由后台记录时预生成，面板优先读磁盘缓存，缺失时由后台线程生成后再回填，不阻塞首屏。
- **X11 ↔ Wayland 剪贴板双向镜像**：修复麒麟 Wayland 下 `kylin-screenshot` 等 X11 程序截图复制到剪贴板后 Wayland 应用读不到图片、以及 WPS 等 X11 应用读不到 Wayland 图片的问题，并做哈希去重防回环。
- **自动集成**：安装脚本自动部署自启动项、D-Bus 服务，并尝试注册 `Win+V` 系统快捷键。
- **数据库自检与快照自愈**：每次写入后生成 SQLite 在线快照 `history.db.snap` 并保留上一代 `history.db.snap.prev`（生成前先校验源库，异常时保留旧快照不覆盖）。运行中或启动时遇到 `database disk image is malformed` 等损坏错误，自动把损坏库隔离为 `history.db.corrupt-<时间戳>`（最多保留最近 2 份），依次校验并从最新可用快照恢复（两份都不可用时新建空库，不直接删除损坏文件），同时补齐旧版表结构字段；删除/置顶/清空等面板写操作与后台记录写入均接入自愈重试。
- **诊断与自愈工具**：`clipboard-history-doctor` 查看数据库完整性、表结构、记录数、快照校验与时间、已隔离损坏库、修复日志、依赖与文件完整性、权限，以及后台记录服务、同步服务与常驻面板的运行状态；同时检查自动粘贴依赖（`libXtst` / `xdotool` / `autopaste`）、数据分区剩余空间（低于 100MB 告警）、快照记录数是否落后于数据库、`images` / `thumbs` 目录权限、缩略图缓存数量/大小/上限（超出 32MB 告警）、残留文件与最近 1 小时写入失败记录；`repair` 一键自检修复数据库、刷新快照、清理超期残留文件并淘汰超限缩略图缓存，`ensure` 修复后还可自动拉起缺失服务；支持 `--json` 供脚本使用。
- **残留清理与写入失败可观测**：daemon 启动与 `doctor repair` / `ensure` 会清理超过 1 小时且数据库不再引用的孤儿图片、孤儿缩略图，以及异常退出遗留的 `.clip-*`、`*.tmp.*` 临时文件（撤销暂留图片等 1 小时内文件不受影响）；后台记录写入失败（锁超时、磁盘满、权限异常等）会写入 `repair.log`（`write-fail`），并在 `doctor` 中提示最近 1 小时失败次数与原因，不再静默丢失历史。
- **探测子进程精简**：后台记录优先复用 `wl-paste --watch` 已送入 `stdin` 的内容——PNG/JPEG 通过魔数与尺寸头直接识别（0 个探测子进程），文件 URI 列表、图片、富文本尽量校验后复用 stdin，仅缺格式时按类型补读（富文本通常只有 1 次补读）；纯文本仍需 1 次 `wl-paste --list-types` 判断是否富文本/文件/图片。列表类型超时缩短为 2 秒、文本读取 4 秒、图片读取 6 秒，连续复制时延迟与瞬时子进程峰值更低。
- **缩略图缓存总量上限**：缩略图磁盘缓存默认上限 32MB（`clipboard_history_db.py` 中 `THUMB_CACHE_MAX`），daemon/picker 生成新缩略图后立即检查，超出时按最久未访问淘汰旧缩略图（面板读取缓存时刷新访问时间）；`doctor repair` / `ensure` 与 daemon 启动也会约束，缩略图被淘汰后下次展示按需重新生成，不影响历史记录与图片原图。
- **本地隐私**：数据目录权限 `0700`，数据库、快照、修复日志、历史图片、缩略图、锁文件与同步日志权限 `0600`，仅当前用户可访问。

## 环境要求

- 银河麒麟桌面操作系统 V10 SP1，UKUI 会话（Wayland + XWayland，`DISPLAY` 与 `WAYLAND_DISPLAY` 均可用）
- 系统依赖（`install.sh` 会检查并在缺失时提示安装）：
  - `python3`、`python3-gi`、`gir1.2-gtk-3.0`、`gir1.2-gdkpixbuf-2.0`、`gir1.2-pango-1.0`
  - `libx11-6`、`xdotool`、`libnotify-bin`、`wl-clipboard`
  - `libwayland-client0`（Wayland 会话自带；用于富文本/文件多格式写回，缺失时自动回退 `wl-copy` 单类型）
  - `libxtst6`（可选，推荐：用于直接注入 `Ctrl+V` 免去 `xdotool` 进程开销；缺失时自动回退 `xdotool`）
  - `dconf`（自动注册快捷键，通常系统自带）
  - `gcc`（可选：用于编译 `Win+V` 轻量触发程序；缺失时自动退回等价的 Python 入口）

## 安装

```bash
# 把 <你的GitHub用户名> 换成实际仓库地址后执行（也可直接下载 Release 中的 tar.gz 解压）
git clone https://github.com/<你的GitHub用户名>/kylin-clipboard-history.git
cd kylin-clipboard-history
./install.sh
```

安装脚本会：

1. 把程序安装到 `~/.local/bin/`；
2. 写入自启动项（`~/.config/autostart/`）、D-Bus 服务（`~/.local/share/dbus-1/services/`）与应用入口（`~/.local/share/applications/`）；
3. 自动注册 `Win+V` 自定义快捷键（若已被占用则跳过并提示，不覆盖原快捷键）；
4. 立即启动后台服务与常驻面板（可用 `./install.sh --no-start` 只安装不启动）。

> 首次安装建议**注销并重新登录**，确保自启动、D-Bus 服务和快捷键全部生效。

安装选项：

| 选项 | 说明 |
| --- | --- |
| `--no-start` | 只安装/更新文件，不立即启动后台服务 |
| `--skip-hotkey` | 不自动注册 `Win+V`，之后可在“控制面板 → 快捷键”手动添加快捷键，命令填 `~/.local/bin/clipboard-history-toggle` |
| `--no-auto-apt` | 缺少依赖时不询问自动 `apt-get` 安装，只打印安装命令 |

如果喜欢手动设置快捷键：打开 **控制面板 → 快捷键 → 自定义快捷键**，名称填“剪贴板历史”，命令填 `~/.local/bin/clipboard-history-toggle`，按键设为 `Win + V`。

## 使用

| 操作 | 功能 |
| --- | --- |
| `Win + V` | 打开/关闭剪贴板历史面板（再按一次关闭） |
| 直接输入 | 在搜索框实时搜索历史（完整文本与文件路径，输入 `type:image`、`type:files`、`type:text` 或 `pin:1`、`pin:0` 可按类型/置顶筛选） |
| `↑` / `↓`、`PageUp` / `PageDown`、滚轮 | 选择历史条目 |
| `Enter` 或鼠标单击条目 | 复制并自动粘贴到原输入框 |
| `Ctrl + Enter` | 仅复制到剪贴板，不自动粘贴 |
| `Ctrl + 1` ～ `Ctrl + 9` | 直接复制并粘贴当前列表（含搜索/筛选结果）第 1～9 条 |
| `Ctrl + Tab` / `Ctrl + Shift + Tab` | 切换类型筛选：全部 → 文本 → 图片 → 文件（循环） |
| 点击头部“全部 / 文本 / 图片 / 文件” | 按类型筛选，可与搜索框关键词组合 |
| `Ctrl + P` 或点击头部“置顶” | 置顶 / 取消置顶当前选中的历史条目 |
| `Ctrl + Delete` | 删除当前选中的历史条目 |
| `Ctrl + Z` 或点击底部“撤销” | 撤销刚才的单条删除（撤销条保留 15 秒，恢复完整记录与图片文件） |
| `Esc` | 搜索框有内容时先清空搜索；否则关闭面板 |
| 点击“清除全部” | 确认后清空全部历史（含文字、图片、文件记录、缓存缩略图、旧快照与已隔离的损坏库文件） |

说明：自动粘贴优先通过 libXtst XTest 直接注入 `Ctrl+V`（不可用或存在按下的修饰键时回退 `xdotool --clearmodifiers`），对 X11/XWayland 应用（如 WorkBuddy、WPS、Obsidian 等）生效；原生 Wayland 应用如不响应注入，内容仍已复制到剪贴板，可手动粘贴。

富文本与文件粘贴说明：列表右侧会标注“富文本”的条目表示保存了 `text/html` 原格式，点击复制后同时写入 `text/html` 与纯文本，目标应用请求富文本时按原格式粘贴、纯文本输入框则取纯文本；文件条目复制后，文件管理器可识别文件列表（含 GNOME/GTK 的 `x-special/gnome-copied-files`），文本输入框可粘贴纯文本本地路径。

## 卸载

```bash
./uninstall.sh
# 同时删除历史数据（文字/图片/文件记录，不可恢复）：
./uninstall.sh --purge
```

卸载脚本会停止后台服务，移除已安装的程序、自启动项、D-Bus 服务、桌面入口以及它注册的 `Win+V` 快捷键，不触碰其它应用或你的其它快捷键。

## 工作原理与项目结构

```
kylin-clipboard-history/
├── install.sh / uninstall.sh      # 安装与卸载
├── bin/
│   ├── clipboard-history-daemon   # 后台监听 `wl-paste --watch`，写入 SQLite 历史
│   ├── clipboard-history-picker   # GTK3 面板（常驻预热、搜索、主题、自动粘贴调度）
│   ├── clipboard-history-toggle.c # Win+V 轻量触发程序源码
│   ├── clipboard-history-autopaste# 面板隐藏后等待焦点回到原窗口并发送 Ctrl+V
│   ├── clipboard-history-clip-owner# 多格式 Wayland 剪贴板持有者（富文本/文件多目标写回）
│   ├── clipboard-history-doctor   # 诊断与自愈工具（status / repair / ensure）
│   ├── clipboard_history_db.py    # 数据库自检、快照、隔离恢复共用模块
│   └── x11-wayland-clipboard-sync # X11 ↔ Wayland 剪贴板双向镜像（图片/文件）
├── desktop/                       # autostart 与桌面入口模板
├── dbus/                          # D-Bus 按需激活服务模板
└── tools/clipboard-history-reload # 重启后台服务、同步服务与常驻面板（--stop / --start）
```

- **数据目录**：`~/.local/share/clipboard-history/`（`history.db`、`history.db.snap`、`history.db.snap.prev`、`history.db.corrupt-*`、`repair.log`、`history.db.guard.lock`、`images/`、`thumbs/`、`x11-sync.log` 等；目录 `0700`，数据库、快照、修复日志、历史图片、缩略图、锁文件与 `x11-sync.log` 均为 `0600`，仅当前用户可读）。自动淘汰图片时同步删除原图与缩略图；缩略图缓存总量上限 32MB（超出按最久未访问淘汰）；启动与 `repair` / `ensure` 时清理数据库不再引用的超期孤儿图片与缩略图，以及 `.clip-*`、`*.tmp.*` 残留临时文件（1 小时内的文件保留，避免影响正在复制或撤销的内容）；`x11-sync.log` 超过 512KB 自动轮转为 `x11-sync.log.old`，`repair.log` 超过 256KB 轮转为 `repair.log.old`。
- **自动粘贴等待**：常驻面板隐藏后直接在进程内异步等待焦点回归（libX11 `XGetInputFocus`），并用 libXtst XTest 注入 `Ctrl+V`，不再派生 Python 或 `xdotool` 进程；`libXtst` 不可用或存在修饰键时回退 `xdotool`。非常驻模式仍由 `clipboard-history-autopaste` 处理（同样优先 XTest，且延迟导入 `subprocess`）。复制大图片时 `wl-copy` 直接读取文件、按内容大小放宽等待时间，避免整张图片读入 Python 后再经管道二次拷贝。
- **面板呼出加速**：常驻 `clipboard-history-picker --resident` 预先加载 GTK 界面并通过 `picker.sock` 接收开关指令；`clipboard-history-toggle` 优先走 Unix socket（毫秒级），不可用时回退冷启动面板。
- **沿用系统默认 GTK 配置**：面板不修改 GDK 后端、GDK 缩放或 `WM_CLASS`（不使用特效黑名单），全部跟随系统会话设置；本机 UKUI 会话默认 `GDK_BACKEND=x11`，配合 `Xft.dpi=192` 自动按 2x 渲染为 1240×972。卡片直接铺满窗口，没有外层透明边距/阴影框。`x11-wayland-clipboard-sync` 为直接操作 X11 `CLIPBOARD` 固定使用 X11 后端。
- **焦点与显隐**：不额外发送焦点/激活消息，隐藏面板后由窗口管理器按系统默认方式归还焦点；面板后台记录呼出前的 X11 焦点仅用于自动粘贴等待目标窗口回归。
- **多屏定位**：呼出时用 Gdk 读取鼠标指针所在显示器的工作区（逻辑坐标），将面板居中到该显示器；单屏下与原先工作区居中一致，取不到显示器/指针信息时回退 `Gtk.WindowPosition.CENTER`。
- **图片与内存优化**：后台记录图片时只解析图片文件头获取尺寸（PNG/JPEG/GIF/BMP/WebP），不再为显示 `[图片 W×H]` 完整解码大图，并顺手生成 132×48 缩略图缓存；面板打开时优先读缓存（读取时刷新访问时间），缺失缩略图由后台线程生成后回填占位控件。缩略图磁盘缓存总量上限 32MB，超出后按最久未访问淘汰。重建列表时复用行控件池（最多保留 64 行），减少反复创建/销毁控件的分配与卡顿；常驻面板隐藏 20 秒后释放列表行控件、条目文本、缩略图缓存与行控件池，并执行 `gc.collect()` 与 `malloc_trim(0)` 尽量把堆内存归还系统，下次呼出时重新加载。
- **富文本与文件多格式写回**：数据库新增 `html` 列（旧库自动 `ALTER TABLE` 迁移），后台记录剪贴板时若检测到 `text/html` 会显式读取纯文本正文并保存 HTML 原文（超过 512KB 仅保留纯文本），避免 `wl-paste --watch` 默认类型为 HTML 时把标签源码当正文；面板列表显示“富文本”标记。复制时面板把多个 `(MIME, 数据)` 编码为 `KCO1` 帧，通过管道交给 `clipboard-history-clip-owner`；该工具用纯 Python `ctypes` 调用 `libwayland-client.so.0`，在 Wayland 侧声明 `zwlr_data_control_manager_v1`（v2）数据源并多次 `offer` 目标类型、`set_selection` 后就绪（输出 `READY` 供面板确认），后台驻留响应每个 `send` 请求直到选区被取消（新复制替换）或进程被终止。富文本目标为 `text/plain;charset=utf-8` / `UTF8_STRING` / `text/plain` / `text/html`；文件目标为 `text/uri-list` / `x-special/gnome-copied-files`（`copy` 首行）/ `UTF8_STRING` / `text/plain;charset=utf-8` / `text/plain`（本地路径）。工具或协议不可用、等待就绪超时时自动回退原 `wl-copy` 路径（富文本退化为纯文本，文件退化为仅 `text/uri-list`）。
- **数据库自检、快照与自愈**：`clipboard_history_db.py` 为 daemon、picker、doctor 共用模块，用 `history.db.guard.lock`（`flock`）串行化快照与恢复。daemon 启动/写入、picker 启动以及删除/置顶/清空/撤销后通过 SQLite `backup` API 生成单文件快照：先 `PRAGMA quick_check` 检查源库，副本再校验一次通过后才原子替换 `history.db.snap`，旧快照轮转为 `history.db.snap.prev`；小库（≤4MB）每次写入后刷新，大库至少间隔 30 秒，避免整库复制拖慢写入。picker 的删除/置顶/清空/撤销写操作由后台线程合并刷新快照，避免大库复制阻塞界面；picker 读取/写入遇到损坏类 `DatabaseError` 时自动隔离损坏库、从快照恢复并重试一次；daemon 写入遇到损坏则恢复后重试，失败不崩溃，由监听循环继续记录。恢复前依次校验 `.snap` 与 `.snap.prev` 的完整性和 `history` 表，全部失败才新建空库；隔离文件保持最近 2 份供事后排查。每次隔离/恢复/迁移/跳过快照都会写入 `repair.log`；后台记录写入失败（如锁等待超时、磁盘满）也会以 `write-fail` 写入该日志供 `doctor` 提示；启动与 `repair` / `ensure` 还会清理超过 1 小时的孤儿图片、孤儿缩略图与残留临时文件（`cleanup` 事件），并将缩略图缓存约束在 32MB 上限内。
- **后台记录探测**：`clipboard-history-daemon --record` 读取 `wl-paste --watch` 送入的 stdin 后：PNG/JPEG 凭文件头直接按图片处理，不再调用 `wl-paste --list-types` 或重读；其他内容仅调用一次 `wl-paste --list-types` 判断类型，若 stdin 通过内容校验（图片魔数/尺寸头、URI 列表、非 HTML 纯文本或含闭合标签的 HTML 原文）则直接复用为对应数据，仅缺失的格式才按 MIME 再调用一次 `wl-paste --no-newline --type ...`；超时分别为 2s（类型列表）/4s（文本）/6s（图片）。
- **同步监听不空转**：`x11-wayland-clipboard-sync` 以非阻塞方式排空 `wl-paste --watch` 输出管道，避免监听管道持续可读导致 GLib 主循环空转；监听子进程退出（如合成器重启）时关闭旧管道、结束旧子进程并在 1 秒后自动重建监听。空闲时后台记录、同步与常驻面板三项服务 CPU 占用均接近 0%。

## 故障排查

- 查看 X11↔Wayland 同步日志：`~/.local/share/clipboard-history/x11-sync.log`
- 查看数据库、快照、依赖与服务诊断，或一键自检修复：
  ```bash
  ~/.local/bin/clipboard-history-doctor           # 诊断报告（也可只执行 ~/.local/bin/clipboard-history-doctor）
  ~/.local/bin/clipboard-history-doctor --json    # 输出 JSON，便于脚本读取
  ~/.local/bin/clipboard-history-doctor repair    # 自检并修复数据库：损坏则隔离并从快照恢复，同时刷新快照
  ~/.local/bin/clipboard-history-doctor ensure    # 修复数据库并确保后台/同步服务与常驻面板运行（--no-start 只自检不拉起）
  ```
  退出码 `0` 表示全部正常/修复成功，`1` 表示仍有问题，`2` 为参数错误。修复与隔离记录位于 `~/.local/share/clipboard-history/repair.log`，被隔离的损坏库为 `history.db.corrupt-<时间戳>`（最多保留 2 份）。`doctor status` 同时报告数据分区剩余空间、残留文件数量、缩略图缓存数量/大小/上限、快照是否落后、`images` / `thumbs` 权限、自动粘贴依赖（`libXtst` / `xdotool` / `autopaste`）以及最近 1 小时写入失败次数；`repair` / `ensure` 会顺带清理超过 1 小时的残留图片、临时文件并淘汰超限缩略图缓存。遇到磁盘空间不足、权限异常等错误时输出简洁错误信息并以退出码 `1` 结束（`--json` 同样返回错误 JSON），不再打印 traceback。
- 改完代码/更新版本后一键重启后台服务、同步服务与常驻面板（不注销）：
  ```bash
  ~/.local/bin/clipboard-history-reload
  # 支持分开执行：--stop 仅停止，--start 仅启动
  ```
- 确认常驻面板是否在运行：`ls -l ~/.local/share/clipboard-history/picker.sock`
- 系统缺少 `wl-copy` / `wl-paste`：执行 `sudo apt-get install -y wl-clipboard`（或把可执行文件放到 `~/.local/bin/`）。
- 如果 `Win+V` 没有反应：确认“控制面板 → 快捷键”里“剪贴板历史”绑定的是 `~/.local/bin/clipboard-history-toggle`；也可在终端直接执行它测试，或执行 `~/.local/bin/clipboard-history-reload` 重启常驻面板后再试。

可选环境变量（一般不需要设置）：

| 变量 | 默认 | 作用 |
| --- | --- | --- |
| `CLIPBOARD_HISTORY_XDOTOOL` | 自动查找 | 指定 `xdotool` 路径 |
| `CLIPBOARD_HISTORY_WL_COPY` / `CLIPBOARD_HISTORY_WL_PASTE` | 自动查找 | 指定 `wl-copy` / `wl-paste` 路径 |
| `CLIPBOARD_HISTORY_CLIP_OWNER` | 同目录脚本 | 指定多格式剪贴板持有者 `clipboard-history-clip-owner` 路径 |
| `CLIPBOARD_HISTORY_PYTHON` | `/usr/bin/python3` | 指定 Python 解释器 |
| `CLIPBOARD_HISTORY_THEME` | 自动 | 设为 `dark` 或 `light` 强制面板主题 |

## 已知限制

- 自动粘贴经 libXtst XTest 向 X11/XWayland 窗口注入按键，缺失 `libXtst` 或存在按下的修饰键时回退 `xdotool`；纯 Wayland 原生应用无法注入时仅完成复制。
- “大文件不自动粘贴”阈值固定为单文件 20MB（`FILE_AUTOPASTE_MAX`，可在 `bin/clipboard-history-picker` 顶部修改）。
- 历史记录保存在本地 SQLite，不做加密；清除全部或 `--purge` 后不可恢复。
- 仅针对 UKUI Wayland + XWayland 环境开发与验证，不适用于纯 X11 或其它桌面环境（快捷键、自启动等集成按 UKUI 实现）。
- 多显示器定位基于 Gdk 显示器与鼠标位置，已在单屏 2x HiDPI 实机验证坐标换算，多屏分支通过模拟显示器几何单测（开发环境暂无外接屏实机验证）；如遇多屏位置异常可反馈显示器排列与缩放。
- 富文本/文件多格式写回依赖合成器支持 `zwlr_data_control_manager_v1`（本机 UKUI Wayland 已验证可在 Wayland 侧同时提供多个目标；不支持时自动退回 `wl-copy` 单类型）。目标应用是否按富文本原格式粘贴取决于其是否请求 `text/html`；纯文本输入框只取纯文本，文件是否可作为文件粘贴取决于目标应用对 `text/uri-list` / `x-special/gnome-copied-files` 的支持。HTML 原文与纯文本分别限制为 512KB / 256KB，超限时仅保留纯文本或跳过记录。
- 多格式剪贴板在选区被新的复制替换后由合成器通知持有者退出；历史面板或后台服务重启不会打断当前剪贴板内容（与 `wl-copy` 行为一致）。
- 数据库快照与恢复用于应对 SQLite 文件损坏（如异常断电、磁盘错误），并非备份版本历史：仅保留当前与上一代快照，若损坏发生在最后一次写入前，恢复后的记录可能回退到快照时刻；两份快照同时损坏时会新建空库（损坏文件仍隔离保留在数据目录，可手动用 SQLite 工具尝试抢救）。面板“清除全部”会同时刷新快照并删除旧快照与已隔离的损坏库文件；`uninstall.sh --purge` 会删除整个数据目录。未清空时隔离的损坏库与快照包含明文历史内容，权限均为 `0600`；如需单独彻底清理损坏文件，可在停止服务后手动删除 `history.db.corrupt-*`。

## 开源协议

[MIT](LICENSE)
