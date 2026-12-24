/* Win+V 轻量触发客户端：
 * 常驻面板（picker.sock）已就绪时直接写入 "toggle\n" 并退出（毫秒级）；
 * 否则回退到 Python 面板脚本执行冷启动。
 */
#define _GNU_SOURCE
#include <errno.h>
#include <limits.h>
#include <pwd.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

static const char *get_home(void) {
    const char *home = getenv("HOME");
    if (home && *home)
        return home;
    struct passwd *pw = getpwuid(getuid());
    if (pw && pw->pw_dir && *pw->pw_dir)
        return pw->pw_dir;
    return NULL;
}

static int send_toggle(const char *home) {
    char path[sizeof(((struct sockaddr_un *)0)->sun_path)];
    int n = snprintf(path, sizeof(path),
                     "%s/.local/share/clipboard-history/picker.sock", home);
    if (n <= 0 || n >= (int)sizeof(path))
        return 0;
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0)
        return 0;
    struct sockaddr_un addr;
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    strncpy(addr.sun_path, path, sizeof(addr.sun_path) - 1);
    if (connect(fd, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        close(fd);
        return 0;
    }
    const char msg[] = "toggle\n";
    size_t off = 0;
    int ok = 1;
    while (off < sizeof(msg) - 1) {
        ssize_t w = write(fd, msg + off, sizeof(msg) - 1 - off);
        if (w <= 0) {
            if (w < 0 && errno == EINTR)
                continue;
            ok = 0;
            break;
        }
        off += (size_t)w;
    }
    close(fd);
    return ok;
}

static int launch_picker(const char *home) {
    char script[PATH_MAX];
    char exe[PATH_MAX];
    ssize_t len = readlink("/proc/self/exe", exe, sizeof(exe) - 1);
    if (len > 0) {
        exe[len] = '\0';
        char *slash = strrchr(exe, '/');
        if (slash) {
            *slash = '\0';
            int n = snprintf(script, sizeof(script), "%s/clipboard-history-picker", exe);
            if (n > 0 && n < (int)sizeof(script) && access(script, X_OK) == 0)
                goto run;
        }
    }
    if (home) {
        int n = snprintf(script, sizeof(script),
                         "%s/.local/bin/clipboard-history-picker", home);
        if (n > 0 && n < (int)sizeof(script) && access(script, X_OK) == 0)
            goto run;
    }
    return 0;

run:
    if (access("/usr/bin/python3", X_OK) == 0) {
        execl("/usr/bin/python3", "python3", "-S", script, (char *)NULL);
    } else {
        execlp("python3", "python3", "-S", script, (char *)NULL);
    }
    return 0;
}

int main(void) {
    const char *home = get_home();
    if (!home)
        return 1;
    if (send_toggle(home))
        return 0;
    launch_picker(home);
    return 1;
}
