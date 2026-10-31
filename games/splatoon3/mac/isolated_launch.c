// Launch policy under test, not a complete macOS app or release launcher.
#include "isolated_launch.h"
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <spawn.h>
#include <stdio.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

#define NS "org.macnativegames.splatoon3.experimental-v1"
#define MARKER "MacNativeGames Splatoon 3 experimental save v1\n"

static int directory(int parent, const char *name, int create) {
    if (create && mkdirat(parent, name, 0700) && errno != EEXIST) return -1;
    int fd = openat(parent, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    struct stat st;
    if (fd < 0) return -1;
    if (fstat(fd, &st) || !S_ISDIR(st.st_mode) || st.st_uid != getuid()) {
        close(fd); return -1;
    }
    return fd;
}

static int marker(int dir, int created) {
    char got[sizeof MARKER + 1] = {0}; struct stat st;
    int flags = created ? O_WRONLY | O_CREAT | O_EXCL : O_RDONLY;
    int fd = openat(dir, ".identity", flags | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) return -1;
    int ok = !fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_uid == getuid() && st.st_nlink == 1;
    if (ok && created) ok = write(fd, MARKER, sizeof MARKER - 1) == (ssize_t)(sizeof MARKER - 1) && !fsync(fd);
    if (ok && !created) ok = read(fd, got, sizeof got) == (ssize_t)(sizeof MARKER - 1) && !memcmp(got, MARKER, sizeof MARKER - 1);
    if (close(fd)) ok = 0;
    return ok ? 0 : -1;
}

static int path(char *out, size_t n, const char *a, const char *b) {
    int z = snprintf(out, n, "%s/%s", a, b);
    return z >= 0 && (size_t)z < n ? 0 : -1;
}

static int env_item(char *out, size_t n, const char *key, const char *value) {
    int z = snprintf(out, n, "%s=%s", key, value);
    return z >= 0 && (size_t)z < n ? 0 : -1;
}

int s3_isolated_launch(const char *base, const char *resources) {
    if (!base || base[0] != '/' || !resources || resources[0] != '/') return 1;
    int b = -1, d = -1, lock = -1, savefd = -1, tempfd = -1, result = 1;
    char root[PATH_MAX], save[PATH_MAX], temp[PATH_MAX], dm[PATH_MAX], rom[PATH_MAX],
         msl[PATH_MAX], font[PATH_MAX], map[PATH_MAX], host[PATH_MAX];
    // base must already exist. Neither the base nor a colliding namespace is replaced.
    b = open(base, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (b < 0) goto out;
    int created = !mkdirat(b, NS, 0700);
    if (!created && errno != EEXIST) goto out;
    d = directory(b, NS, 0);
    if (d < 0 || marker(d, created)) goto out;
    lock = openat(d, ".launch-lock", O_RDWR | O_CREAT | O_NOFOLLOW | O_CLOEXEC, 0600);
    struct stat st;
    if (lock < 0 || fstat(lock, &st) || !S_ISREG(st.st_mode) || st.st_uid != getuid() || st.st_nlink != 1 || flock(lock, LOCK_EX | LOCK_NB)) goto out;
    // The lock fd is deliberately inherited by dmhost. A killed launcher must
    // not release the lock while the host still owns the save's .work tree.
    int inherited_lock = fcntl(lock, F_DUPFD, 3);
    if (inherited_lock < 0) goto out;
    close(lock); lock = inherited_lock;
    savefd = directory(d, "save", 1); tempfd = directory(d, "temp", 1);
    if (savefd < 0 || tempfd < 0) goto out;
    if (path(root, sizeof root, base, NS) || path(save, sizeof save, root, "save") ||
        path(temp, sizeof temp, root, "temp") || path(dm, sizeof dm, resources, "dm") ||
        path(rom, sizeof rom, resources, "romfs.img") || path(msl, sizeof msl, resources, "msl") ||
        path(font, sizeof font, dm, "font") || path(map, sizeof map, dm, "shader_map.tsv") ||
        path(host, sizeof host, resources, "../MacOS/dmhost")) goto out;
    // A short allowlist, not environ: DM_SAVE_SYNC, saved preferences, env
    // files, and diagnostic/injection settings cannot choose a save or cloud.
    char e_root[PATH_MAX + 32], e_save[PATH_MAX + 32], e_temp[PATH_MAX + 32],
         e_rom[PATH_MAX + 32], e_msl[PATH_MAX + 32], e_font[PATH_MAX + 32],
         e_map[PATH_MAX + 32], e_tmpdir[PATH_MAX + 32];
    if (env_item(e_root, sizeof e_root, "DM_ROOT", root) || env_item(e_save, sizeof e_save, "DM_SAVE", save) ||
        env_item(e_temp, sizeof e_temp, "DM_TEMP", temp) || env_item(e_rom, sizeof e_rom, "DM_ROMFS", rom) ||
        env_item(e_msl, sizeof e_msl, "DM_MSL_DIR", msl) || env_item(e_font, sizeof e_font, "DM_FONT_DIR", font) ||
        env_item(e_map, sizeof e_map, "DM_NVN_SHMAP", map) || env_item(e_tmpdir, sizeof e_tmpdir, "TMPDIR", temp)) goto out;
    char *env[] = {"PATH=/usr/bin:/bin", e_root, e_save, e_temp, e_rom, e_msl, e_font, e_map, e_tmpdir,
                   "DM_WINDOW=1", "DM_AUDIO=1", NULL};
    char *args[] = {host, dm, NULL}; pid_t pid; int status;
    posix_spawn_file_actions_t actions;
    if (posix_spawn_file_actions_init(&actions)) goto out;
    // _np is available on deployment targets older than macOS 26.
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
    int err = posix_spawn_file_actions_addchdir_np(&actions, root);
#pragma clang diagnostic pop
    if (!err) err = posix_spawn(&pid, host, &actions, NULL, args, env);
    posix_spawn_file_actions_destroy(&actions);
    if (err) goto out;
    while (waitpid(pid, &status, 0) < 0) if (errno != EINTR) goto out;
    result = !WIFEXITED(status) || WEXITSTATUS(status) != 0;
out:
    if (tempfd >= 0) close(tempfd);
    if (savefd >= 0) close(savefd);
    if (lock >= 0) close(lock);
    if (d >= 0) close(d);
    if (b >= 0) close(b);
    return result;
}
