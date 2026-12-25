# 银河麒麟剪贴板历史 v1.0.2

## 修复

- **修复：在“文本 / 图片 / 文件”筛选视图之间切换后，列表没有回到顶部，而是停在中间或滑到末尾（首条序号不是 1）**。
  - 原因：重建列表时行控件从复用池 `pop()` 取出的是原先排在列表最底部的行，仍带着旧的底部坐标；重建后的第 1 条复用该控件后，`select_row` 与 `scroll_to_selected()` 依据过期坐标把滚动条拉到下方，旧滚动值又触发 `on_scroll` 继续补加载，最终停在半截或末尾。
  - 修复：重建列表后立即把滚动条归零，并在 GTK 布局分配完成后（idle）再归零一次，50ms 后做兜底校验；`scroll_to_selected()` 对第 0 行直接置顶，不再使用过期的行分配坐标；归零期间 `on_scroll` 不按旧位置补加载后续行。切换筛选或搜索后列表固定回到第一页，首条即为最新一条。

## 升级

```bash
# 解压后进入目录执行安装（会备份并重启后台服务、同步服务与常驻面板）
tar -xzf kylin-clipboard-history-1.0.2.tar.gz
cd kylin-clipboard-history-1.0.2
./install.sh
```

已安装旧版也可以只替换 `~/.local/bin/clipboard-history-picker` 后执行 `~/.local/bin/clipboard-history-reload`。

## 文件

- `kylin-clipboard-history-1.0.2.tar.gz` — 完整源码/脚本包
- `kylin-clipboard-history-1.0.2.tar.gz.sha256` — 校验和
- `RELEASE_NOTES-v1.0.2.md` — 本说明

完整说明见仓库 README.md 与 CHANGELOG.md。
