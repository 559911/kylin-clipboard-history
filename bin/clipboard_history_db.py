#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""剪贴板历史数据库自检、快照与自愈共用模块（daemon / picker / doctor 共用）。

设计要点：
  * 每次写入/删除/置顶后生成在线快照 `history.db.snap`，保留上一代
    `history.db.snap.prev`（SQLite backup API，独立文件，权限 0600）。
  * 生成快照前先检查源库 `PRAGMA quick_check`，快照写入临时文件并再次校验，
    通过后才轮转替换，避免把损坏内容覆盖到原本健康的快照上。
  * 打开/启动/运行中遇到 `database disk image is malformed` 等损坏错误时：
      1. 将损坏库（含 -wal）隔离为 `history.db.corrupt-<时间戳>`（最多保留 2 份）；
      2. 依次校验 `.snap`、`.snap.prev`，用第一个通过完整性检查且包含
         history 表的快照原子替换恢复，并执行表结构迁移；
      3. 两份快照均不可用时新建空库（隔离损坏文件，不直接删除）。
  * 事件写入 `repair.log`（0600，超过 256KB 轮转为 `.old`）。
  * 使用 `history.db.guard.lock`（flock）串行化快照与恢复操作，支持多进程并发。
"""

import contextlib
import fcntl
import glob
import os
import sqlite3
import time
import urllib.parse

DB_NAME = "history.db"
SNAP_NAME = DB_NAME + ".snap"
SNAP_PREV_NAME = DB_NAME + ".snap.prev"
GUARD_LOCK_NAME = DB_NAME + ".guard.lock"
REPAIR_LOG_NAME = "repair.log"
REPAIR_LOG_MAX = 256 * 1024
MAX_CORRUPT_BACKUPS = 2

REQUIRED_COLUMNS = ("kind", "payload", "mime", "html", "pinned")
COLUMN_DEFS = (
    ("kind", "TEXT NOT NULL DEFAULT 'text'"),
    ("payload", "TEXT"),
    ("mime", "TEXT"),
    ("html", "TEXT"),
    ("pinned", "INTEGER NOT NULL DEFAULT 0"),
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    hash       TEXT NOT NULL UNIQUE,
    content    TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    used_at    INTEGER NOT NULL,
    use_count  INTEGER NOT NULL DEFAULT 1,
    pinned     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_history_used_at ON history(used_at DESC, id DESC);
"""


def base_dir(base=None):
    if base:
        return os.path.realpath(base)
    return os.path.join(os.path.expanduser("~"), ".local", "share", "clipboard-history")


def db_path(base=None):
    return os.path.join(base_dir(base), DB_NAME)


def snapshot_path(base=None):
    return os.path.join(base_dir(base), SNAP_NAME)


def prev_snapshot_path(base=None):
    return os.path.join(base_dir(base), SNAP_PREV_NAME)


def repair_log_path(base=None):
    return os.path.join(base_dir(base), REPAIR_LOG_NAME)


def _secure_dir(path):
    try:
        os.makedirs(path, mode=0o700, exist_ok=True)
        os.chmod(path, 0o700)
    except OSError:
        pass


def _chmod(path, mode=0o600):
    try:
        if path and os.path.exists(path):
            os.chmod(path, mode)
    except OSError:
        pass


def _fsync_file(path):
    try:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def _file_size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def is_corrupt_error(exc):
    """判断 SQLite 异常是否属于数据库文件损坏类错误（锁/权限类不算）。"""
    s = str(exc).lower()
    for key in ("malformed", "not a database", "disk image", "corrupt",
                "file is encrypted", "database schema is malformed"):
        if key in s:
            return True
    return False


@contextlib.contextmanager
def _guard_lock(base=None):
    """跨进程串行化快照生成与恢复；操作均很短，阻塞等待即可。"""
    base = base_dir(base)
    _secure_dir(base)
    path = os.path.join(base, GUARD_LOCK_NAME)
    fd = -1
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        _chmod(path, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError:
            pass
        yield
    finally:
        if fd >= 0:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                os.close(fd)
            except OSError:
                pass


def log_event(base=None, event="", detail=""):
    """记录自检/恢复事件到 repair.log；detail 中的换行与超长内容会先清理。"""
    try:
        base = base_dir(base)
        _secure_dir(base)
        path = os.path.join(base, REPAIR_LOG_NAME)
        if os.path.isfile(path) and _file_size(path) > REPAIR_LOG_MAX:
            old = path + ".old"
            try:
                os.replace(path, old)
                _chmod(old, 0o600)
            except OSError:
                pass
        text = ("%s %s" % (str(event), str(detail))).replace("\r", " ").replace("\n", " ")
        if len(text) > 500:
            text = text[:500] + "…"
        line = "%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            _chmod(path, 0o600)
            os.write(fd, line.encode("utf-8", "replace"))
        finally:
            os.close(fd)
    except OSError:
        pass


def read_log_tail(base=None, max_lines=8, max_bytes=8192):
    path = repair_log_path(base)
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if size > max_bytes:
                f.seek(-max_bytes, os.SEEK_END)
            raw = f.read()
        lines = [ln for ln in raw.decode("utf-8", "replace").splitlines() if ln.strip()]
        return lines[-max_lines:] if max_lines else lines
    except OSError:
        return []


def _uri(path, readonly_immutable=False):
    q = urllib.parse.quote(os.path.abspath(path), safe="/")
    if readonly_immutable:
        return "file:%s?mode=ro&immutable=1" % q
    return "file:%s?mode=ro" % q


def check_db(path=None, mode="quick", immutable=False):
    """检查 SQLite 文件完整性，返回 (True|False|None, 说明)。

    True 表示通过；False 表示已确认损坏/空文件；None 表示暂时无法判断
    （如文件被占用、权限不足）。mode="integrity" 为完整检查（自检/修复用），
    默认 quick_check 更快（启动/写入路径用）。
    """
    if not path or not os.path.exists(path):
        return None, "数据库不存在"
    try:
        if os.path.isdir(path):
            return False, "路径是目录"
        if os.path.getsize(path) == 0:
            return False, "文件为空"
    except OSError as exc:
        return None, str(exc)
    con = None
    try:
        if immutable:
            con = sqlite3.connect(_uri(path, True), uri=True, timeout=1.0)
        else:
            con = sqlite3.connect(path, timeout=2.0)
            con.execute("PRAGMA busy_timeout=3000")
        pragma = "PRAGMA integrity_check(1)" if mode == "integrity" else "PRAGMA quick_check(1)"
        row = con.execute(pragma).fetchone()
        if row is None:
            return False, "完整性检查无返回"
        msg = str(row[0])
        if msg.lower() == "ok":
            return True, "ok"
        return False, msg[:200]
    except sqlite3.DatabaseError as exc:
        if is_corrupt_error(exc):
            return False, str(exc)[:200]
        return None, str(exc)[:200]
    except Exception as exc:
        return None, str(exc)[:200]
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass


def schema_columns(path, immutable=False):
    """返回 history 表列名集合；失败返回空集合。"""
    if not path or not os.path.exists(path):
        return set()
    con = None
    try:
        if immutable:
            con = sqlite3.connect(_uri(path, True), uri=True, timeout=1.0)
        else:
            con = sqlite3.connect(_uri(path), uri=True, timeout=1.5)
            con.execute("PRAGMA busy_timeout=2000")
        return {r[1] for r in con.execute("PRAGMA table_info(history)")}
    except Exception:
        return set()
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass


def _has_history_table(path, immutable=False):
    return "content" in schema_columns(path, immutable=immutable)


def _open_init(db):
    con = sqlite3.connect(db, timeout=5.0)
    con.execute("PRAGMA busy_timeout=3000")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    return con


def ensure_schema(con):
    """创建缺失的表/索引并补齐旧库缺少的列，返回本次新增的列名列表。"""
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(history)")}
    added = []
    for col, decl in COLUMN_DEFS:
        if col not in cols:
            con.execute("ALTER TABLE history ADD COLUMN %s %s" % (col, decl))
            added.append(col)
    con.commit()
    return added


def count_rows(path=None, immutable=False):
    """返回 {总数, text, image, files, rich}；读取失败返回 None。"""
    if not path or not os.path.exists(path):
        return None
    con = None
    try:
        if immutable:
            con = sqlite3.connect(_uri(path, True), uri=True, timeout=1.0)
        else:
            con = sqlite3.connect(_uri(path), uri=True, timeout=1.5)
            con.execute("PRAGMA busy_timeout=2000")
        total = con.execute("SELECT COUNT(*) FROM history").fetchone()[0]
        kinds = dict(con.execute("SELECT COALESCE(kind, 'text'), COUNT(*) FROM history GROUP BY 1").fetchall())
        cols = {r[1] for r in con.execute("PRAGMA table_info(history)")}
        rich = 0
        if "html" in cols:
            rich = con.execute(
                "SELECT COUNT(*) FROM history WHERE html IS NOT NULL AND length(html) > 0"
            ).fetchone()[0]
        return {
            "total": int(total),
            "text": int(kinds.get("text", 0)),
            "image": int(kinds.get("image", 0)),
            "files": int(kinds.get("files", 0)),
            "rich": int(rich),
        }
    except Exception:
        return None
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass


def _write_fresh_db_unlocked(base):
    """在持有 guard 锁的前提下新建空数据库并完成 WAL/表结构初始化。"""
    base = base_dir(base)
    db = db_path(base)
    tmp = db + ".new.%d" % os.getpid()
    for p in (tmp, tmp + "-wal", tmp + "-shm", tmp + "-journal"):
        try:
            if os.path.exists(p):
                os.remove(p)
        except OSError:
            pass
    con = None
    try:
        con = sqlite3.connect(tmp, timeout=5.0)
        con.execute("PRAGMA journal_mode=DELETE")
        ensure_schema(con)
        con.close()
        con = None
        _chmod(tmp, 0o600)
        _fsync_file(tmp)
        for suf in ("-wal", "-shm"):
            try:
                if os.path.exists(db + suf):
                    os.remove(db + suf)
            except OSError:
                pass
        os.replace(tmp, db)
        con = _open_init(db)
        ensure_schema(con)
        con.close()
        con = None
        _chmod(db, 0o600)
        _fsync_file(db)
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass


def _copy_file(src, dst):
    with open(src, "rb") as fi:
        with open(dst, "wb") as fo:
            while True:
                chunk = fi.read(1024 * 1024)
                if not chunk:
                    break
                fo.write(chunk)
            fo.flush()
            try:
                os.fsync(fo.fileno())
            except OSError:
                pass
    _chmod(dst, 0o600)


def _restore_snapshot_unlocked(base, source):
    """在持有 guard 锁的前提下用已校验快照替换主库（调用方负责隔离旧库）。"""
    db = db_path(base)
    tmp = db + ".restore.%d" % os.getpid()
    try:
        _copy_file(source, tmp)
        ok, msg = check_db(tmp, mode="quick", immutable=True)
        if ok is not True or not _has_history_table(tmp, immutable=True):
            raise RuntimeError("快照副本校验失败：%s" % msg)
        for suf in ("-wal", "-shm"):
            try:
                if os.path.exists(db + suf):
                    os.remove(db + suf)
            except OSError:
                pass
        os.replace(tmp, db)
        con = _open_init(db)
        try:
            ensure_schema(con)
        finally:
            con.close()
        _chmod(db, 0o600)
        _chmod(db + "-wal", 0o600)
        _fsync_file(db)
        return True
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass


def _prune_corrupt_backups(base):
    """仅保留最近 MAX_CORRUPT_BACKUPS 份损坏库隔离文件。"""
    db = db_path(base)
    prefix = db + ".corrupt-"
    items = []
    for p in glob.glob(prefix + "*"):
        if p.endswith("-wal") or p.endswith("-shm"):
            continue
        if os.path.isfile(p):
            try:
                items.append((os.path.getmtime(p), p))
            except OSError:
                pass
    items.sort(reverse=True)
    for _mt, old in items[MAX_CORRUPT_BACKUPS:]:
        for p in (old, old + "-wal", old + "-shm"):
            try:
                if os.path.isfile(p):
                    os.remove(p)
            except OSError:
                pass


def _quarantine_unlocked(base):
    """把损坏的主库与 -wal 移到带时间戳的隔离文件，返回隔离路径（无文件返回空串）。"""
    db = db_path(base)
    q = ""
    if os.path.exists(db):
        stamp = time.strftime("%Y%m%d-%H%M%S")
        q = "%s.corrupt-%s" % (db, stamp)
        n = 1
        while os.path.exists(q):
            q = "%s.corrupt-%s-%d" % (db, stamp, n)
            n += 1
        try:
            os.replace(db, q)
            _chmod(q, 0o600)
        except OSError:
            q = ""
        if q and os.path.exists(db + "-wal"):
            try:
                os.replace(db + "-wal", q + "-wal")
                _chmod(q + "-wal", 0o600)
            except OSError:
                pass
    for suf in ("-wal", "-shm", "-journal"):
        try:
            if os.path.exists(db + suf):
                os.remove(db + suf)
        except OSError:
            pass
    _prune_corrupt_backups(base)
    return q


def _valid_snapshot(base, source):
    if not os.path.isfile(source):
        return False, "快照不存在"
    ok, msg = check_db(source, mode="quick", immutable=True)
    if ok is not True:
        return False, "完整性检查未通过：%s" % msg
    if not _has_history_table(source, immutable=True):
        return False, "缺少 history 表"
    return True, "ok"


def _recover_unlocked(base, reason=""):
    base = base_dir(base)
    db = db_path(base)
    q = _quarantine_unlocked(base)
    for label, source in (("snap", snapshot_path(base)),
                          ("snap.prev", prev_snapshot_path(base))):
        valid, msg = _valid_snapshot(base, source)
        if not valid:
            if os.path.exists(source):
                log_event(base, "snapshot-invalid", "%s 不可用：%s" % (label, msg))
            continue
        try:
            _restore_snapshot_unlocked(base, source)
        except Exception as exc:
            log_event(base, "restore-fail", "%s 恢复失败：%s" % (label, exc))
            continue
        rows = count_rows(db)
        total = rows["total"] if rows else 0
        text = "从快照 %s 恢复成功（%d 条历史）" % (label, total)
        log_event(base, "recovered", "%s；原因：%s" % (text, reason or "完整性检查失败"))
        return {
            "status": "recovered",
            "source": label,
            "quarantine": os.path.basename(q) if q else "",
            "rows": total,
            "changed": True,
            "message": text,
        }
    _write_fresh_db_unlocked(base)
    text = "无可用快照，已隔离损坏数据库并新建空库"
    log_event(base, "recovered-fresh", "%s；原因：%s" % (text, reason or "完整性检查失败"))
    return {
        "status": "fresh",
        "source": "",
        "quarantine": os.path.basename(q) if q else "",
        "rows": 0,
        "changed": True,
        "message": text,
    }


def recover_db(base=None, reason="auto"):
    """隔离损坏库并从最近可用快照恢复；无可用快照时新建空库。"""
    base = base_dir(base)
    _secure_dir(base)
    with _guard_lock(base):
        return _recover_unlocked(base, reason=reason)


def snapshot_db(base=None):
    """生成/刷新在线快照，保留上一代；源库异常时保留旧快照不覆盖。"""
    base = base_dir(base)
    _secure_dir(base)
    db = db_path(base)
    snap = snapshot_path(base)
    prev = prev_snapshot_path(base)
    with _guard_lock(base):
        if not os.path.isfile(db):
            return False
        ok, msg = check_db(db, mode="quick")
        if ok is not True:
            log_event(base, "snapshot-skip", "源库检查未通过（%s），保留已有快照" % msg)
            return False
        tmp = snap + ".tmp.%d" % os.getpid()
        src = None
        dst = None
        try:
            for p in (tmp, tmp + "-journal", tmp + "-wal", tmp + "-shm"):
                try:
                    if os.path.exists(p):
                        os.remove(p)
                except OSError:
                    pass
            src = sqlite3.connect(db, timeout=3.0)
            src.execute("PRAGMA busy_timeout=3000")
            dst = sqlite3.connect(tmp, timeout=3.0)
            src.backup(dst)
            # 快照本身不保留 WAL 模式，输出为独立单文件
            dst.execute("PRAGMA journal_mode=DELETE")
            dst.commit()
            dst.close()
            dst = None
            src.close()
            src = None
            _chmod(tmp, 0o600)
            _fsync_file(tmp)
            ok2, msg2 = check_db(tmp, mode="quick")
            if ok2 is not True or not _has_history_table(tmp):
                raise RuntimeError("快照校验未通过：%s" % msg2)
            if os.path.exists(snap):
                try:
                    os.replace(snap, prev)
                    _chmod(prev, 0o600)
                except OSError:
                    pass
            os.replace(tmp, snap)
            _chmod(snap, 0o600)
            _fsync_file(snap)
            return True
        except Exception as exc:
            log_event(base, "snapshot-fail", str(exc)[:200])
            return False
        finally:
            for con in (dst, src):
                if con is not None:
                    try:
                        con.close()
                    except Exception:
                        pass
            for p in (tmp, tmp + "-journal", tmp + "-wal", tmp + "-shm"):
                try:
                    if os.path.exists(p):
                        os.remove(p)
                except OSError:
                    pass


SNAP_FAST_MAX = 4 * 1024 * 1024  # 小于该大小的库每次写入后都刷新快照
SNAP_INTERVAL = 30.0             # 大库两次快照的最小间隔（秒）


def maybe_snapshot(base=None, force=False, interval=SNAP_INTERVAL, fast_max=SNAP_FAST_MAX):
    """写入后刷新快照：小库每次刷新，大库至少间隔 interval 秒（避免整库复制拖慢写入）。"""
    base = base_dir(base)
    db = db_path(base)
    snap = snapshot_path(base)
    if not os.path.isfile(db):
        return False
    try:
        size = os.path.getsize(db)
    except OSError:
        size = 0
    if not force and size > fast_max and os.path.isfile(snap):
        try:
            age = time.time() - os.path.getmtime(snap)
        except OSError:
            age = 1e9
        if age < interval:
            return False
    return snapshot_db(base)


def reset_snapshots_after_clear(base=None):
    """清空全部历史后删除旧快照、上一代快照与已隔离的损坏库，再为空库生成新快照。

    避免“清除全部”后旧记录仍残留在快照或被隔离的损坏库文件中。
    """
    base = base_dir(base)
    _secure_dir(base)
    db = db_path(base)
    removed = 0
    with _guard_lock(base):
        for pat in (db + ".snap*", db + ".corrupt-*"):
            for p in glob.glob(pat):
                if os.path.isfile(p) or os.path.islink(p):
                    try:
                        os.remove(p)
                        removed += 1
                    except OSError:
                        pass
    if os.path.isfile(db):
        snapshot_db(base)
    log_event(base, "cleared", "已清空历史并删除旧快照/隔离文件 %d 个" % removed)
    return removed


def _restore_from_snapshot_when_missing(base):
    """主库缺失时优先尝试快照恢复，返回 (状态, 说明) 或 None 表示无快照可用。"""
    for label, source in (("snap", snapshot_path(base)),
                          ("snap.prev", prev_snapshot_path(base))):
        valid, msg = _valid_snapshot(base, source)
        if not valid:
            if os.path.exists(source):
                log_event(base, "snapshot-invalid", "%s 不可用：%s" % (label, msg))
            continue
        try:
            _restore_snapshot_unlocked(base, source)
        except Exception as exc:
            log_event(base, "restore-fail", "%s 恢复失败：%s" % (label, exc))
            continue
        rows = count_rows(db_path(base))
        total = rows["total"] if rows else 0
        log_event(base, "restored", "主库缺失，已从快照 %s 恢复（%d 条历史）" % (label, total))
        return {
            "status": "restored",
            "source": label,
            "rows": total,
            "changed": True,
            "message": "主库缺失，已从快照 %s 恢复" % label,
        }
    return None


def ensure_db_healthy(base=None, create_snapshot=True, mode="quick"):
    """自检并修复数据库：缺失时恢复快照/建新库，损坏时隔离恢复，旧库自动迁移。"""
    base = base_dir(base)
    _secure_dir(base)
    db = db_path(base)
    if not os.path.exists(db):
        with _guard_lock(base):
            res = _restore_from_snapshot_when_missing(base)
            if res is None:
                _write_fresh_db_unlocked(base)
                log_event(base, "created", "数据库不存在，已新建空数据库")
                res = {"status": "created", "source": "", "rows": 0, "changed": True,
                       "message": "已新建空数据库"}
        if create_snapshot:
            snapshot_db(base)
        return res

    ok, msg = check_db(db, mode=mode)
    if ok is False:
        res = recover_db(base, reason="完整性检查失败：%s" % msg)
        if create_snapshot:
            snapshot_db(base)
        return res
    if ok is None:
        return {"status": "busy", "source": "", "rows": None, "changed": False,
                "message": "数据库暂时无法检查：%s" % msg}

    # 健康库：完成表结构迁移（旧版本缺 html/kind 等字段）；guard 锁避免并发迁移冲突
    added = []
    corrupt_exc = None
    try:
        with _guard_lock(base):
            con = None
            try:
                con = _open_init(db)
                added = ensure_schema(con)
            finally:
                if con is not None:
                    try:
                        con.close()
                    except Exception:
                        pass
    except sqlite3.DatabaseError as exc:
        if is_corrupt_error(exc):
            corrupt_exc = exc
        else:
            return {"status": "error", "source": "", "rows": None, "changed": False,
                    "message": str(exc)[:200]}
    except Exception as exc:
        return {"status": "error", "source": "", "rows": None, "changed": False,
                "message": str(exc)[:200]}
    if corrupt_exc is not None:
        res = recover_db(base, reason="表结构检查时发现损坏：%s" % corrupt_exc)
        if create_snapshot:
            snapshot_db(base)
        return res
    _chmod(db, 0o600)
    _chmod(db + "-wal", 0o600)
    _chmod(db + "-shm", 0o600)
    if added:
        log_event(base, "migrated", "已补齐数据库字段：%s" % ", ".join(added))
    if create_snapshot:
        snapshot_db(base)
    return {
        "status": "migrated" if added else "ok",
        "source": "",
        "rows": None,
        "changed": bool(added),
        "added": added,
        "message": ("已补齐数据库字段：%s" % ", ".join(added)) if added else "数据库自检通过",
    }


def inspect_db(base=None, mode="integrity"):
    """收集数据库诊断信息（供 doctor 输出）。"""
    base = base_dir(base)
    path = db_path(base)
    info = {"path": path, "exists": os.path.exists(path), "size": 0, "mode": "",
            "ok": None, "message": "数据库不存在", "schema_ok": False,
            "missing_columns": list(REQUIRED_COLUMNS), "counts": None,
            "wal_sizes": {}}
    if not info["exists"]:
        return info
    info["size"] = _file_size(path)
    try:
        info["mode"] = oct(os.stat(path).st_mode & 0o777)
    except OSError:
        info["mode"] = ""
    for suf in ("-wal", "-shm"):
        p = path + suf
        if os.path.exists(p):
            info["wal_sizes"][suf] = _file_size(p)
    ok, msg = check_db(path, mode=mode)
    info["ok"] = ok
    info["message"] = msg
    cols = schema_columns(path)
    missing = [c for c in REQUIRED_COLUMNS if c not in cols]
    info["missing_columns"] = missing
    info["schema_ok"] = "content" in cols and not missing
    if ok is True:
        info["counts"] = count_rows(path)
    return info


def inspect_snapshot(base=None, which="snap", mode="quick"):
    base = base_dir(base)
    path = snapshot_path(base) if which == "snap" else prev_snapshot_path(base)
    info = {"name": which, "path": path, "exists": os.path.exists(path), "size": 0,
            "mtime": "", "mtime_ts": 0, "mode": "", "ok": None, "message": "快照不存在",
            "rows": None}
    if not info["exists"]:
        return info
    info["size"] = _file_size(path)
    try:
        st = os.stat(path)
        info["mtime_ts"] = st.st_mtime
        info["mtime"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime))
        info["mode"] = oct(st.st_mode & 0o777)
    except OSError:
        pass
    ok, msg = check_db(path, mode=mode, immutable=True)
    info["ok"] = ok
    info["message"] = msg
    if ok is True:
        rows = count_rows(path, immutable=True)
        info["rows"] = rows["total"] if rows else None
    return info


def list_corrupt_backups(base=None):
    base = base_dir(base)
    db = db_path(base)
    prefix = db + ".corrupt-"
    out = []
    for p in sorted(glob.glob(prefix + "*")):
        if p.endswith("-wal") or p.endswith("-shm"):
            continue
        if os.path.isfile(p):
            try:
                st = os.stat(p)
                out.append({
                    "path": p,
                    "name": os.path.basename(p),
                    "size": st.st_size,
                    "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)),
                })
            except OSError:
                pass
    out.sort(key=lambda x: x["name"], reverse=True)
    return out


STALE_FILE_SEC = 3600  # 残留临时文件/孤立图片至少超过该时长才视为可清理，避免与正在进行的复制/撤销竞争


def _referenced_image_names(base):
    """返回数据库引用的图片与缩略图文件名集合；读取失败返回 (None, None) 以保守跳过删除。"""
    con = None
    try:
        con = sqlite3.connect(_uri(db_path(base)), uri=True, timeout=2.0)
        rows = con.execute(
            "SELECT payload FROM history WHERE kind='image' AND payload IS NOT NULL"
        ).fetchall()
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass
    img_keep = set()
    thumb_keep = set()
    for (payload,) in rows:
        if not payload:
            continue
        name = os.path.basename(payload)
        if not name:
            continue
        img_keep.add(name)
        thumb_keep.add(os.path.splitext(name)[0] + ".png")
    return img_keep, thumb_keep


def _is_temp_name(name):
    return name.startswith(".clip-") or ".tmp." in name


def scan_stale_files(base=None, min_age=STALE_FILE_SEC):
    """扫描数据目录中的残留文件：未引用图片/缩略图与超期临时文件。

    只统计修改时间早于 min_age 秒的文件（默认 1 小时），避免把刚创建、
    正在写入或撤销期间暂留的文件误判为残留。数据库无法读取时跳过图片判定。
    """
    base = base_dir(base)
    now = time.time()

    def _old_enough(path):
        try:
            return now - os.path.getmtime(path) > min_age
        except OSError:
            return False

    def _files_in(path):
        out = []
        try:
            names = os.listdir(path)
        except OSError:
            return out
        for name in names:
            p = os.path.join(path, name)
            try:
                if os.path.isfile(p) or os.path.islink(p):
                    out.append((name, p))
            except OSError:
                pass
        return out

    out = {
        "orphan_images": 0, "orphan_thumbs": 0, "stale_temps": 0,
        "images": [], "thumbs": [], "temps": [],
        "unreadable": False,
    }
    try:
        img_keep, thumb_keep = _referenced_image_names(base)
    except Exception:
        img_keep = thumb_keep = None
        out["unreadable"] = True
    if img_keep is not None:
        for name, p in _files_in(os.path.join(base, "images")):
            if not _is_temp_name(name) and name not in img_keep and _old_enough(p):
                out["orphan_images"] += 1
                out["images"].append(p)
    if thumb_keep is not None:
        for name, p in _files_in(os.path.join(base, "thumbs")):
            if not _is_temp_name(name) and name not in thumb_keep and _old_enough(p):
                out["orphan_thumbs"] += 1
                out["thumbs"].append(p)
    for sub in ("", "images", "thumbs"):
        d = os.path.join(base, sub) if sub else base
        for name, p in _files_in(d):
            if _is_temp_name(name) and _old_enough(p):
                out["stale_temps"] += 1
                out["temps"].append(p)
    return out


def cleanup_stale_files(base=None, min_age=STALE_FILE_SEC, log=True):
    """删除超期的未引用图片/缩略图与残留临时文件，返回删除数量统计。"""
    base = base_dir(base)
    info = scan_stale_files(base, min_age=min_age)
    removed = 0
    for p in info["images"] + info["thumbs"] + info["temps"]:
        try:
            os.remove(p)
            removed += 1
        except OSError:
            pass
    result = {
        "removed": removed,
        "orphan_images": len(info["images"]),
        "orphan_thumbs": len(info["thumbs"]),
        "stale_temps": len(info["temps"]),
        "unreadable": info["unreadable"],
    }
    if log and removed:
        log_event(base, "cleanup",
                  "清理超期残留文件 %d 个（未引用图片 %d、缩略图 %d、临时文件 %d）"
                  % (removed, result["orphan_images"], result["orphan_thumbs"],
                     result["stale_temps"]))
    return result


THUMB_CACHE_MAX = 32 * 1024 * 1024  # 缩略图磁盘缓存总量上限（字节），超出按最久未访问淘汰


def _thumb_cache_entries(base):
    """列出缩略图缓存文件与大小/时间，跳过临时文件与符号链接。"""
    d = os.path.join(base_dir(base), "thumbs")
    out = []
    try:
        names = os.listdir(d)
    except OSError:
        return out
    for name in names:
        if _is_temp_name(name):
            continue
        p = os.path.join(d, name)
        try:
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            st = os.stat(p)
            out.append((getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9)),
                        st.st_size, p))
        except OSError:
            pass
    return out


def thumb_cache_stats(base=None, max_bytes=None):
    """返回缩略图缓存文件数、总字节数与上限（供 doctor 诊断）。"""
    limit = THUMB_CACHE_MAX if max_bytes is None else max_bytes
    entries = _thumb_cache_entries(base)
    return {
        "files": len(entries),
        "bytes": sum(e[1] for e in entries),
        "limit": limit,
    }


def enforce_thumb_cache_limit(base=None, max_bytes=None):
    """缩略图缓存总量超过上限时，按最旧修改/访问时间淘汰直到不超过上限。

    返回 {"bytes", "files", "removed"}；缩略图可按需重新生成，淘汰不影响历史记录。
    """
    limit = THUMB_CACHE_MAX if max_bytes is None else max_bytes
    entries = _thumb_cache_entries(base)
    total = sum(e[1] for e in entries)
    if total <= limit:
        return {"bytes": total, "files": len(entries), "removed": 0}
    entries.sort(key=lambda e: (e[0], e[2]))
    removed = 0
    for _ts, size, path in entries:
        if total <= limit:
            break
        try:
            os.remove(path)
            total -= size
            removed += 1
        except OSError:
            pass
    return {"bytes": total, "files": len(entries) - removed, "removed": removed}
