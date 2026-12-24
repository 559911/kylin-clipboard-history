#!/usr/bin/env bash
# 银河麒麟 V10（UKUI Wayland/XWayland）剪贴板历史面板 —— 卸载脚本
set -euo pipefail

HOME_DIR="${HOME:?HOME 未设置}"
PREFIX="${PREFIX:-$HOME_DIR/.local}"
BIN_DIR="${BIN_DIR:-$PREFIX/bin}"
APPS_DIR="$HOME_DIR/.local/share/applications"
AUTOSTART_DIR="$HOME_DIR/.config/autostart"
DBUS_DIR="$HOME_DIR/.local/share/dbus-1/services"
DATA_DIR="$HOME_DIR/.local/share/clipboard-history"
PYTHON="${PYTHON:-/usr/bin/python3}"
[ -x "$PYTHON" ] || PYTHON="$(command -v python3 || true)"
PURGE=0

usage() {
  cat <<'USAGE'
用法: ./uninstall.sh [选项]
  --purge   同时删除剪贴板历史数据（~/.local/share/clipboard-history，含文字/图片/文件历史）
  -h, --help
USAGE
}

for arg in "$@"; do
  case "$arg" in
    --purge) PURGE=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数: $arg" >&2; usage; exit 2 ;;
  esac
done

log() { printf '\033[1;32m==>\033[0m %s\n' "$*"; }

# 停止常驻面板与后台服务（优先复用已安装的重启工具，含 wl-paste 监听子进程清理）
if [ -x "$BIN_DIR/clipboard-history-reload" ]; then
  "$BIN_DIR/clipboard-history-reload" --stop >/dev/null 2>&1 || true
elif [ -n "$PYTHON" ] && [ -x "$PYTHON" ]; then
  "$PYTHON" - "$HOME_DIR" <<'PY' || true
import os, sys, socket, time, signal
home = sys.argv[1]
sock = os.path.join(home, ".local/share/clipboard-history/picker.sock")
try:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(0.5)
    s.connect(sock)
    s.sendall(b"quit\n")
    s.close()
    time.sleep(0.15)
except Exception:
    pass
try:
    import gi
    gi.require_version("Gio", "2.0")
    gi.require_version("GLib", "2.0")
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    for name in ("com.kylin.ClipboardHistory", "com.kylin.X11WaylandClipboardSync"):
        try:
            res = bus.call_sync(
                "org.freedesktop.DBus", "/org/freedesktop/DBus",
                "org.freedesktop.DBus", "GetConnectionUnixProcessID",
                GLib.Variant("(s)", (name,)), None, Gio.DBusCallFlags.NONE, 800, None)
            pid = res.unpack()[0]
            if pid and pid > 1:
                os.kill(pid, signal.SIGTERM)
        except Exception:
            pass
except Exception:
    pass
time.sleep(0.2)
PY
fi

log "移除程序与集成文件"
rm -f -- \
  "$BIN_DIR/clipboard-history-picker" \
  "$BIN_DIR/clipboard-history-daemon" \
  "$BIN_DIR/clipboard-history-autopaste" \
  "$BIN_DIR/clipboard-history-clip-owner" \
  "$BIN_DIR/clipboard_history_db.py" \
  "$BIN_DIR/clipboard-history-doctor" \
  "$BIN_DIR/clipboard-history-toggle" \
  "$BIN_DIR/clipboard-history-toggle.c" \
  "$BIN_DIR/clipboard-history-reload" \
  "$BIN_DIR/x11-wayland-clipboard-sync" \
  "$APPS_DIR/clipboard-history.desktop" \
  "$AUTOSTART_DIR/clipboard-history-daemon.desktop" \
  "$AUTOSTART_DIR/clipboard-history-picker-resident.desktop" \
  "$AUTOSTART_DIR/x11-wayland-clipboard-sync.desktop" \
  "$DBUS_DIR/com.kylin.ClipboardHistory.service" \
  "$DBUS_DIR/com.kylin.X11WaylandClipboardSync.service" \
  "$DBUS_DIR/com.kylin.ClipboardHistoryReload.service"

# 移除本安装注册的 Win+V 自定义快捷键（只删 action 指向本应用桌面文件的条目）
if command -v dconf >/dev/null 2>&1; then
  base="/org/ukui/desktop/keybindings"
  action="$APPS_DIR/clipboard-history.desktop"
  entries="$(dconf list "$base/" 2>/dev/null || true)"
  for entry in $entries; do
    [ -n "$entry" ] || continue
    e="${entry%/}"
    act="$(dconf read "$base/$e/action" 2>/dev/null | sed -e "s/^'//" -e "s/'$//")" || true
    if [ "$act" = "$action" ]; then
      dconf reset -f "$base/$e" 2>/dev/null || true
      log "已移除快捷键绑定 $e"
    fi
  done
fi

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi

if [ "$PURGE" = "1" ]; then
  log "删除剪贴板历史数据目录 $DATA_DIR"
  "$PYTHON" - "$HOME_DIR" <<'PY'
import os, shutil, sys
home = os.path.realpath(sys.argv[1])
share = os.path.join(home, ".local", "share")
target = os.path.realpath(os.path.join(share, "clipboard-history"))
if target == os.path.join(share, "clipboard-history") and os.path.isdir(target):
    shutil.rmtree(target)
    print("已删除:", target)
else:
    print("未删除（路径校验未通过）:", target)
PY
else
  echo "已保留历史数据：$DATA_DIR（如需一并删除，请重新运行：./uninstall.sh --purge）"
fi

cat <<'INFO'

卸载完成。若快捷键仍显示在控制面板中，注销重新登录后即会消失。
INFO
