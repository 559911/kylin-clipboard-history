# 银河麒麟剪贴板历史 v1.0.3

## 修复

- **修复：最新复制的文字、图片或文件未排在“全部”及各分类视图（文本 / 图片 / 文件）第一位，排序与分类混乱**。
  - 原因：部分应用复制图片时剪贴板负载并非 `image/png`（或为仅声明 `application/octet-stream` 的二进制、缺少首字节 `0x89` 的 PNG），后台将其误判为合法文本（含 NUL 与二进制控制字符）写入文本历史并排到最前；部分文件复制只提供 `file://` URI 纯文本，被记入文本而不是文件历史；个别乱码 URI 也被写入文件历史。
  - 修复：
    - 文本记录前校验负载，含 NUL、DEL 或非文本控制字符的二进制数据一律不记入文本历史；
    - 按内容魔数识别未声明 `image/*` 的图片（PNG / JPEG / GIF / WebP），并对只丢首字节 `0x89` 且 PNG chunk CRC 校验通过的负载补回后按图片保存；
    - 纯 `file://` URI 列表文本自动归类为文件历史；`text/uri-list` 严格校验 UTF-8 与 URI 格式，拒绝乱码文件记录；
    - 所有视图统一按 `置顶优先, used_at DESC, id DESC` 排序，最新复制条目在各视图均排第一；
    - 一次性清理历史库：删除 12 条二进制垃圾文本记录，17 条 `file://` URI 文本重分类为文件（其中 2 条合并至已有文件记录），删除 1 条乱码文件记录。

## 升级

```bash
# 解压后进入目录执行安装（会备份并重启后台服务、同步服务与常驻面板）
tar -xzf kylin-clipboard-history-1.0.3.tar.gz
cd kylin-clipboard-history-1.0.3
./install.sh
```

已安装旧版也可以只替换 `~/.local/bin/clipboard-history-daemon` 后执行 `~/.local/bin/clipboard-history-reload`。

## 文件

- `kylin-clipboard-history-1.0.3.tar.gz` — 完整源码/脚本包
- `kylin-clipboard-history-1.0.3.tar.gz.sha256` — 校验和
- `RELEASE_NOTES-v1.0.3.md` — 本说明

完整说明见仓库 README.md 与 CHANGELOG.md。
