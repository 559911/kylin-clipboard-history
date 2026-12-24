#!/usr/bin/env bash
# 银河麒麟 V10（UKUI Wayland/XWayland）剪贴板历史面板 —— 安装脚本
set -euo pipefail

HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
HOME_DIR="${HOME:?HOME 未设置}"
PREFIX="${PREFIX:-$HOME_DIR/.local}"
BIN_DIR="${BIN_DIR:-$PREFIX/bin}"
APPS_DIR="$HOME_DIR/.local/share/applications"
AUTOSTART_DIR="$HOME_DIR/.config/autostart"
DBUS_DIR="$HOME_DIR/.local/share/dbus-1/services"
DATA_DIR="$HOME_DIR/.local/share/clipboard-history"
PYTHON="${PYTHON:-/usr/bin/python3}"

START=1
SKIP_HOTKEY=0
AUTO_APT=1

usage() {
  cat <<'USAGE'
用法: ./install.sh [选项]
  --no-start       只安装/更新文件，不立即启动后台服务（注销重登后自动生效）
  --skip-hotkey    不自动注册 Win+V 快捷键（可稍后在控制面板手动绑定）
  --no-auto-apt    缺少依赖时不询问自动 apt 安装，只打印安装命令
  -h, --help       显示本帮助
USAGE
}

for arg in "$@"; do
  case "$arg" in
    --no-start) START=0 ;;
    --skip-hotkey) SKIP_HOTKEY=1 ;;
    --no-auto-apt) AUTO_APT=0 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数: $arg" >&2; usage; exit 2 ;;
  esac
done

log()  { printf '\033[1;32m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[警告]\033[0m %s\n' "$*" >&2; }

if [ ! -x "$PYTHON" ]; then
  if command -v python3 >/dev/null 2>&1; then
    PYTHON="$(command -v python3)"
  else
    echo "错误：找不到 python3" >&2
    exit 1
  fi
fi

# ---------------------------------------------------------------- 依赖检查
MISSING_PKGS=()

if ! "$PYTHON" -S -c '
import sys, ctypes, sqlite3
sys.path.insert(0, "/usr/lib/python3/dist-packages")
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib, Pango
ctypes.CDLL("libX11.so.6")
' >/dev/null 2>&1; then
  MISSING_PKGS+=(python3-gi gir1.2-gtk-3.0 gir1.2-gdkpixbuf-2.0 gir1.2-pango-1.0 libx11-6)
fi

command -v xdotool >/dev/null 2>&1 || MISSING_PKGS+=(xdotool)
command -v notify-send >/dev/null 2>&1 || MISSING_PKGS+=(libnotify-bin)

WL_COPY_FOUND=""
WL_PASTE_FOUND=""
for c in wl-copy wl-paste; do
  if command -v "$c" >/dev/null 2>&1 || [ -x "$HOME_DIR/.local/bin/$c" ]; then
    if [ "$c" = "wl-copy" ]; then WL_COPY_FOUND=1; else WL_PASTE_FOUND=1; fi
  fi
done
if [ -z "$WL_COPY_FOUND" ] || [ -z "$WL_PASTE_FOUND" ]; then
  MISSING_PKGS+=(wl-clipboard)
fi

if [ "${#MISSING_PKGS[@]}" -gt 0 ]; then
  warn "缺少以下依赖包：${MISSING_PKGS[*]}"
  echo "可安装命令：sudo apt-get update && sudo apt-get install -y ${MISSING_PKGS[*]}"
  if [ "$AUTO_APT" = "1" ] && [ -t 0 ] && [ -t 1 ]; then
    read -r -p "是否现在尝试使用 sudo apt-get 自动安装？[Y/n] " ans
    case "${ans:-Y}" in
      y|Y|yes|YES)
        if ! sudo apt-get install -y "${MISSING_PKGS[@]}"; then
          echo "自动安装失败，请手动执行上面的安装命令后重试。" >&2
          exit 1
        fi
        ;;
      *) echo "请安装缺失依赖后重新运行 ./install.sh" >&2; exit 1 ;;
    esac
  else
    echo "请安装缺失依赖后重新运行 ./install.sh" >&2
    exit 1
  fi
fi

if [ ! -x "$PYTHON" ]; then
  echo "错误：Python 不可用：$PYTHON" >&2
  exit 1
fi

# ---------------------------------------------------------------- 安装文件
log "安装到 $BIN_DIR"
mkdir -p "$BIN_DIR" "$APPS_DIR" "$AUTOSTART_DIR" "$DBUS_DIR" "$DATA_DIR"

install -m 0755 "$HERE/bin/clipboard-history-picker"          "$BIN_DIR/clipboard-history-picker"
install -m 0755 "$HERE/bin/clipboard-history-daemon"          "$BIN_DIR/clipboard-history-daemon"
install -m 0755 "$HERE/bin/clipboard-history-autopaste"       "$BIN_DIR/clipboard-history-autopaste"
install -m 0755 "$HERE/bin/clipboard-history-clip-owner"      "$BIN_DIR/clipboard-history-clip-owner"
install -m 0644 "$HERE/bin/clipboard_history_db.py"           "$BIN_DIR/clipboard_history_db.py"
install -m 0755 "$HERE/bin/clipboard-history-doctor"          "$BIN_DIR/clipboard-history-doctor"
install -m 0755 "$HERE/bin/x11-wayland-clipboard-sync"        "$BIN_DIR/x11-wayland-clipboard-sync"
install -m 0644 "$HERE/bin/clipboard-history-toggle.c"        "$BIN_DIR/clipboard-history-toggle.c"
install -m 0755 "$HERE/tools/clipboard-history-reload"        "$BIN_DIR/clipboard-history-reload"

# 编译 Win+V 轻量入口；失败则安装一个等价的 Python 入口包装脚本
COMPILED=0
if command -v gcc >/dev/null 2>&1 && \
   gcc -O2 -s "$HERE/bin/clipboard-history-toggle.c" -o "$BIN_DIR/clipboard-history-toggle" 2>/dev/null; then
  chmod 0755 "$BIN_DIR/clipboard-history-toggle"
  COMPILED=1
  log "已编译 Win+V 轻量触发程序"
else
  warn "未找到可用的 gcc，使用 Python 入口（功能相同，热启动略慢）"
  cat > "$BIN_DIR/clipboard-history-toggle" <<WRAPPER
#!/bin/sh
exec "$PYTHON" -S "$BIN_DIR/clipboard-history-picker" "\$@"
WRAPPER
  chmod 0755 "$BIN_DIR/clipboard-history-toggle"
fi

# 初始化数据库（若尚不存在）
"$PYTHON" -S "$BIN_DIR/clipboard-history-daemon" --init >/dev/null 2>&1 || true

# ---------------------------------------------------------------- 生成集成文件
render() {
  local src="$1" dst="$2"
  sed -e "s|@PYTHON@|$PYTHON|g" -e "s|@BIN_DIR@|$BIN_DIR|g" "$src" > "$dst"
}

render "$HERE/desktop/clipboard-history.desktop.in"                  "$APPS_DIR/clipboard-history.desktop"
render "$HERE/desktop/clipboard-history-daemon.desktop.in"           "$AUTOSTART_DIR/clipboard-history-daemon.desktop"
render "$HERE/desktop/clipboard-history-picker-resident.desktop.in"  "$AUTOSTART_DIR/clipboard-history-picker-resident.desktop"
render "$HERE/desktop/x11-wayland-clipboard-sync.desktop.in"         "$AUTOSTART_DIR/x11-wayland-clipboard-sync.desktop"
render "$HERE/dbus/com.kylin.ClipboardHistory.service.in"            "$DBUS_DIR/com.kylin.ClipboardHistory.service"
render "$HERE/dbus/com.kylin.X11WaylandClipboardSync.service.in"     "$DBUS_DIR/com.kylin.X11WaylandClipboardSync.service"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi

# ---------------------------------------------------------------- 注册 Win+V
register_hotkey() {
  local base="/org/ukui/desktop/keybindings"
  local action="$APPS_DIR/clipboard-history.desktop"
  if ! command -v dconf >/dev/null 2>&1; then
    warn "未找到 dconf，跳过 Win+V 自动绑定；请在 控制面板→快捷键 中手动添加：命令 $BIN_DIR/clipboard-history-toggle，按键 Win+V"
    return 0
  fi
  local entries entry e act bind bind_l max=-1 n conflict=0 found_self=0
  entries="$(dconf list "$base/" 2>/dev/null || true)"
  for entry in $entries; do
    [ -n "$entry" ] || continue
    e="${entry%/}"
    act="$(dconf read "$base/$e/action" 2>/dev/null | sed -e "s/^'//" -e "s/'$//")" || true
    if [ "$act" = "$action" ]; then
      found_self=1
    fi
    bind="$(dconf read "$base/$e/binding" 2>/dev/null | sed -e "s/^'//" -e "s/'$//")" || true
    bind_l="$(printf '%s' "$bind" | tr '[:upper:]' '[:lower:]')"
    case "$bind_l" in
      "<win>v"|"<super>v"|"<mod4>v"|"win+v"|"super+v")
        if [ "$act" != "$action" ]; then conflict=1; fi ;;
    esac
    case "$e" in
      custom*)
        n="${e#custom}"
        case "$n" in ''|*[!0-9]*) ;; *)
          if [ "$n" -gt "$max" ]; then max="$n"; fi ;;
        esac ;;
    esac
  done

  if [ "$found_self" = "1" ]; then
    log "Win+V 快捷键已绑定到剪贴板历史，无需重复注册"
    return 0
  fi
  if [ "$conflict" = "1" ]; then
    warn "Win+V 已被其他自定义快捷键占用，未自动覆盖；可在 控制面板→快捷键 中手动绑定到 $BIN_DIR/clipboard-history-toggle"
    return 0
  fi

  local idx=$((max + 1))
  local key="$base/custom$idx"
  dconf write "$key/action" "'$action'"
  dconf write "$key/binding" "'<Win>v'"
  dconf write "$key/name" "'剪贴板历史'"
  log "已注册 Win+V 快捷键（custom$idx），注销重新登录后生效"
}

if [ "$SKIP_HOTKEY" = "1" ]; then
  log "已跳过 Win+V 快捷键注册"
else
  register_hotkey || warn "Win+V 快捷键注册失败，可稍后在控制面板手动绑定到 $BIN_DIR/clipboard-history-toggle"
fi

# ---------------------------------------------------------------- 启停服务
stop_services() {
  if [ -x "$BIN_DIR/clipboard-history-reload" ]; then
    "$BIN_DIR/clipboard-history-reload" --stop >/dev/null 2>&1 || true
    return 0
  fi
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
time.sleep(0.25)
PY
}

start_services() {
  log "启动后台服务..."
  if [ -x "$BIN_DIR/clipboard-history-reload" ]; then
    if "$BIN_DIR/clipboard-history-reload" --start; then
      log "后台服务与常驻面板已就绪"
    else
      warn "部分服务可能尚未就绪（可注销重登后重新检查，或查看 $DATA_DIR/x11-sync.log）"
    fi
    return 0
  fi
  setsid "$PYTHON" -S "$BIN_DIR/clipboard-history-daemon"       >/dev/null 2>&1 </dev/null &
  setsid "$PYTHON" -S "$BIN_DIR/x11-wayland-clipboard-sync"     >/dev/null 2>&1 </dev/null &
  setsid "$PYTHON" -S "$BIN_DIR/clipboard-history-picker" --resident >/dev/null 2>&1 </dev/null &
  sleep 0.7
  if [ -S "$DATA_DIR/picker.sock" ]; then
    log "剪贴板历史面板常驻服务已就绪"
  else
    warn "面板可能尚未就绪（可注销重登后重新检查，或查看 $DATA_DIR/x11-sync.log）"
  fi
}

if [ "$START" = "1" ]; then
  if [ -n "${DISPLAY:-}" ] || [ -n "${WAYLAND_DISPLAY:-}" ]; then
    stop_services
    start_services
  else
    warn "当前没有图形会话（DISPLAY/WAYLAND_DISPLAY 未设置），跳过立即启动；注销重登后由自启动项加载"
  fi
fi

cat <<INFO

安装完成！
  - 快捷键：Win+V（若未自动绑定，可在 控制面板→快捷键 绑定命令：$BIN_DIR/clipboard-history-toggle）
  - 首次安装后建议注销并重新登录，让自启动、D-Bus 服务与快捷键全部生效
  - 历史数据：$DATA_DIR
  - 卸载：$HERE/uninstall.sh（加 --purge 同时删除历史数据）
INFO
