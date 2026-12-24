# 银河麒麟剪贴板历史 v1.0.1

## 修复

- **修复：列表滚动后点击历史条目，复制/粘贴出来的不是点击的那一条**（而是被滚动距离二次偏移后的其它记录）。
  - 根因：`GtkListBox` 的 `button-release-event` 回调里 `event.y` 已经是列表内容坐标（已包含垂直滚动偏移），旧代码又叠加了一次 `vadjustment.get_value()`，导致命中行整体向下偏移一个滚动距离。GTK3 实测：滚动 600px 后点击视口内 y=120 的行，事件坐标为 y=660（正是被点击的那一行），旧算法却按 `120+600+600=1320` 去命中。
  - 修复：`on_list_button` 直接使用 `self.listbox.get_row_at_y(int(event.y))`，并移除多余的 `_list_offset()` 方法。

## 升级

```bash
# 解压后进入目录执行安装（会备份并重启后台服务、同步服务与常驻面板）
tar -xzf kylin-clipboard-history-1.0.1.tar.gz
cd kylin-clipboard-history-1.0.1
./install.sh
```

已安装旧版也可以只替换 `~/.local/bin/clipboard-history-picker` 后执行 `~/.local/bin/clipboard-history-reload`。

## 文件

- `kylin-clipboard-history-1.0.1.tar.gz` — 完整源码/脚本包
- `kylin-clipboard-history-1.0.1.tar.gz.sha256` — 校验和
- `RELEASE_NOTES-v1.0.1.md` — 本说明

完整说明见仓库 README.md 与 CHANGELOG.md。
