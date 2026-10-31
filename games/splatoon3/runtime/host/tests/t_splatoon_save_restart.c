// Synthetic process-restart test. It never reads game data or a real save.
// Compile from this directory with the same sources/includes as t_fs.
#include <sys/types.h>
#include <sys/wait.h>
#include "../hle_fs.c"

struct dm_flags g_flag;
uint64_t g_t0_ns;
uint64_t now_ns(void) { return clock_gettime_nsec_np(CLOCK_MONOTONIC); }
void dm_prof_add(int id, uint64_t ns, uint64_t b) { (void)id; (void)ns; (void)b; }
void dm_guest_write_prepare(void *a, size_t n) { (void)a; (void)n; }

static int write_text(const char *value) {
    uint64_t h;
    size_t len = strlen(value);
    if (h_fs_OpenFile(&h, "save:/progress", MODE_WRITE)) return 0;
    Result r = h_fs_SetFileSize(h, (int64_t)len);
    if (!r) r = h_fs_WriteFile(h, 0, value, len, NULL);
    h_fs_CloseFile(h);
    return r == RES_OK;
}

static int read_text(const char *expected) {
    uint64_t h;
    char b[128] = {0};
    size_t n = 0;
    if (h_fs_OpenFile(&h, "save:/progress", MODE_READ)) return 0;
    Result r = h_fs_ReadFile(&n, h, 0, b, sizeof b - 1);
    h_fs_CloseFile(h);
    return r == RES_OK && n == strlen(expected) && !memcmp(b, expected, n);
}

static int worker(const char *save, const char *step) {
    unsetenv("DM_SAVE_SYNC");
    unsetenv("DM_TEST_FS_FAILAT");
    unsetenv("DM_TEST_FS_FAIL");
    if (!strcmp(step, "failure")) setenv("DM_TEST_FS_FAIL", "write:1:28", 1);
    if (setenv("DM_SAVE", save, 1) || h_fs_MountSave("save", NULL)) return 1;
    const char *names[] = {"save"};
    if (!strcmp(step, "first")) {
        return h_fs_CreateFile("save:/progress", 0) || !write_text("checkpoint-one") ||
               h_fs_CommitList(names, 1) || !write_text("uncommitted");
    }
    if (!strcmp(step, "second")) {
        return !read_text("checkpoint-one") || !write_text("checkpoint-two") ||
               h_fs_CommitList(names, 1);
    }
    if (!strcmp(step, "failure")) {
        return !read_text("checkpoint-two") || write_text("bad") ||
               h_fs_CommitList(names, 1) == RES_OK;
    }
    if (!strcmp(step, "last")) return !read_text("checkpoint-two");
    return 1;
}

static int launch(const char *self, const char *save, const char *step) {
    pid_t pid = fork();
    if (pid < 0) return 0;
    if (!pid) {
        execl(self, self, save, step, (char *)NULL);
        _exit(127);
    }
    int status = 0;
    while (waitpid(pid, &status, 0) < 0) {
        if (errno != EINTR) return 0;
    }
    return WIFEXITED(status) && WEXITSTATUS(status) == 0;
}

int main(int argc, char **argv) {
    if (argc == 3) return worker(argv[1], argv[2]);
    if (argc != 1) return 2;
    const char *tmp = getenv("TMPDIR");
    char root[1024], save[1100];
    if (snprintf(root, sizeof root, "%s/splatoon-save-restart.XXXXXX", tmp ? tmp : "/private/tmp") >= (int)sizeof root ||
        !mkdtemp(root) || snprintf(save, sizeof save, "%s/save", root) >= (int)sizeof save || mkdir(save, 0700)) return 2;
    const char *steps[] = {"first", "second", "failure", "last"};
    int ok = 1;
    for (unsigned i = 0; i < sizeof steps / sizeof *steps; i++) {
        if (!launch(argv[0], save, steps[i])) {
            fprintf(stderr, "restart stage %s failed\n", steps[i]);
            ok = 0;
            break;
        }
    }
    if (rm_tree(root)) { perror("remove synthetic test data"); ok = 0; }
    if (ok) puts("save restart: 4 independent process stages passed");
    return ok ? 0 : 1;
}
