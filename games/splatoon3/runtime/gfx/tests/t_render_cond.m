// Exercise conditional clear behavior in the production replay path with
// synthetic counter memory only. No game content or GPU submission is used.
#include "../nvn/nvn_mtl.m"
void *front_metal_layer(void) { return NULL; }
module_t *module_of(const void *p) { (void)p; return NULL; }
module_t *g_mod; int g_nmod;
void svc_thread_dump(void) {}
uint64_t now_ns(void) { return bp_now(); }

static int checks, failed;
#define CHECK(c, label) do { checks++; if (!(c)) { failed++; fprintf(stderr, "FAIL: %s\n", label); } } while (0)

typedef struct {
    op_hdr condition_header; p_render_cond condition;
    op_hdr clear_header; p_clear_ds clear;
    op_hdr end;
} test_stream;

typedef struct {
    op_hdr condition_header; p_render_cond condition;
    op_hdr draw_header; p_draw draw;
    op_hdr end;
} draw_stream;

static void case_clear(int mode, uint64_t left, uint64_t right, int pending,
                       int should_clear, const char *label) {
    // Counter fields are 16 bytes apart, as required by the production replay.
    uint64_t counters[4] = { left, 0, right, 0 };
    nvn_hm_clear(&g_rc_occ, NULL);
    g_rc_npend = 0; nvn_hm_clear(&g_rc_ts, NULL);
    if (pending) rc_note((uint64_t)(uintptr_t)counters, pending);
    R.clear_d = R.clear_s = 0;
    R.rt.depth = NULL;
    test_stream s = {
        .condition_header = { OP_RENDER_COND, sizeof(op_hdr) + sizeof(p_render_cond) },
        .condition = { mode, 0, (uint64_t)(uintptr_t)counters },
        .clear_header = { OP_CLEAR_DS, sizeof(op_hdr) + sizeof(p_clear_ds) },
        .clear = { .depth = 0.25f, .depth_mask = 1, .stencil = 7, .stencil_mask = 0xff },
        .end = { OP_END, sizeof(op_hdr) },
    };
    mtl_exec((const uint8_t *)&s);
    CHECK(R.clear_d == should_clear && R.clear_s == should_clear, label);
    if (should_clear) CHECK(R.cd == 0.25f && R.cs == 7, "allowed clear retains values");
}

static void case_draw(int mode, int should_dispatch, const char *label) {
    g_draw_binst = 0xdead;
    S.prog = NULL; // The allowed synthetic draw stops before GPU submission.
    draw_stream s = {
        .condition_header = { OP_RENDER_COND, sizeof(op_hdr) + sizeof(p_render_cond) },
        .condition = { mode, 0, 0 },
        .draw_header = { OP_DRAW, sizeof(op_hdr) + sizeof(p_draw) },
        .draw = { .count = 4, .instances = 1, .base_instance = 17 },
        .end = { OP_END, sizeof(op_hdr) },
    };
    mtl_exec((const uint8_t *)&s);
    CHECK(g_draw_binst == (should_dispatch ? 17u : 0xdeadu), label);
}

int main(void) { @autoreleasepool {
    // Other replay state is static zero-initialized; the stream has no GPU work.
    g_state_inited = 1;
    case_clear(0, 5, 5, 0, 1, "equal enables an equal condition");
    case_clear(0, 5, 7, 0, 0, "unequal suppresses an equal condition");
    case_clear(1, 5, 5, 0, 0, "equal suppresses a not-equal condition");
    case_clear(1, 5, 7, 0, 1, "unequal enables a not-equal condition");
    case_clear(2, 5, 7, 0, 1, "explicit enable allows clear");
    case_clear(3, 5, 7, 0, 0, "explicit disable suppresses clear");
    case_clear(0, 5, 0, 1, 1, "pending timestamp is treated as counter zero");
    case_clear(0, 5, 7, 2, 1, "unknown occlusion result conservatively allows clear");
    case_draw(3, 0, "disabled drawing is not dispatched");
    fprintf(stderr, "The next synthetic draw intentionally has no bound program.\n");
    case_draw(2, 1, "re-enabling dispatches the next draw");
    printf("conditional clear replay: %d checks, %d failed\n", checks, failed);
    return failed != 0;
} }
