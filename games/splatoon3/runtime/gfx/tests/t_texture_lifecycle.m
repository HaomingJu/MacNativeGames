// Synthetic regression tests for descriptor invalidation and Metal view lifetime.
// Each named case runs in a fresh process because the NVN backend owns global caches.
#include "../nvn/nvn_mtl.m"
void *front_metal_layer(void) {
    return NULL;
}
module_t *module_of(const void *p) {
    (void)p;
    return NULL;
}
module_t *g_mod;
int g_nmod;
void svc_thread_dump(void) {}
uint64_t now_ns(void) {
    return bp_now();
}
static int checks, failed;
#define CHECK(x, msg)                                                                                                            \
    do {                                                                                                                         \
        checks++;                                                                                                                \
        if (!(x)) {                                                                                                              \
            failed++;                                                                                                            \
            fprintf(stderr, "FAIL %s\n", msg);                                                                                   \
        }                                                                                                                        \
    } while (0)
enum { TID = 5 };
static uint8_t *storage;
static pool_t p;
static tex_t t;
static id<MTLTexture> setup(int array) {
    mtl_init();
    size_t bytes = (size_t)getpagesize();
    if (posix_memalign((void **)&storage, bytes, bytes))
        abort();
    memset(storage, 0, bytes);
    p.magic = MAGIC('P', 'O', 'O', 'L');
    p.mem = storage;
    p.size = bytes;
    mtl_pool_add(storage, bytes);
    t.magic = MAGIC('T', 'E', 'X', 0);
    t.serial = 987654321;
    t.pool = &p;
    t.mem = storage;
    t.L.size = bytes;
    t.d.width = t.d.height = 8;
    t.d.depth = array ? 2 : 1;
    t.d.levels = 1;
    t.d.samples = 1;
    t.d.target = array ? NVN_TEXTURE_TARGET_2D_ARRAY : NVN_TEXTURE_TARGET_2D;
    t.d.format = NVN_FORMAT_RGBA8;
    MTLTextureDescriptor *d = [MTLTextureDescriptor new];
    d.textureType = array ? MTLTextureType2DArray : MTLTextureType2D;
    d.arrayLength = array ? 2 : 1;
    d.width = d.height = 8;
    d.pixelFormat = MTLPixelFormatRGBA8Unorm;
    d.storageMode = MTLStorageModePrivate;
    d.usage = MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget;
    id<MTLTexture> root = [g_dev newTextureWithDescriptor:d];
    CHECK(root != nil, "root texture allocated");
    res_add(root);
    mtl_tex_init(&t);
    tex_put(t.serial, root);
    mtl_reg_tex(TID, &t, NULL);
    os_unfair_lock_lock(&g_rmu);
    id<MTLTexture> registered = tex_by_id(TID);
    os_unfair_lock_unlock(&g_rmu);
    CHECK(registered == root && g_treg[TID].view, "production registration resolves the root texture");
    return root;
}
static void make_alt(id<MTLTexture> root) {
    uint64_t rid = 0;
    os_unfair_lock_lock(&g_rmu);
    id<MTLTexture> alt = tex_fit(TID, root, MTLTextureType2D, &rid);
    os_unfair_lock_unlock(&g_rmu);
    CHECK(alt != nil && alt.parentTexture == root, "real fitted view references root");
    CHECK(g_treg[TID].alt != NULL && rid != 0, "descriptor caches fitted view");
}
static void finish(void) {
    fprintf(stderr, "checks=%d failures=%d\n", checks, failed);
}
static void alt_test(void) {
    __weak id<MTLTexture> weak_root = nil;
    @autoreleasepool {
        id<MTLTexture> root = setup(1);
        weak_root = root;
        make_alt(root);
        CHECK(!g_treg[TID].gone, "registered descriptor initially live");
        mtl_pool_del(storage);
        mtl_alias_drop_pool(&p);
        CHECK(g_treg[TID].gone, "pool drop marks descriptor gone");
        CHECK(g_treg[TID].view == NULL, "pool drop clears primary view");
        CHECK(g_treg[TID].alt == NULL, "pool drop clears fitted alternate view");
        CHECK(g_treg[TID].alt_of == NULL && g_treg[TID].alt_rid == 0, "pool drop clears fitted-view identity");
        // Retire the synthetic texture's serial without disturbing the descriptor.
        // The empty submission advances the real completion fence for deferred refs.
        serial_del(t.serial);
        res_remove(root);
        res_commit();
        root = nil;
        mtl_sub_begin();
        uint64_t fence = mtl_sub_commit();
        CHECK(mtl_wait(fence, 30000000000ull), "deferred-release fence completed");
        defer_drain();
    }
    CHECK(weak_root == nil, "last alternate view does not retain the retired root after deferred drain");
    finish();
}
static void snapshot_test(void) {
    id<MTLTexture> root = setup(0);
    uint64_t actual = root.gpuResourceID._impl;
    mtl_pool_del(storage); // force the exact interleaving between version bump and descriptor invalidation
    __unsafe_unretained id<MTLBuffer> b1 = nil;
    os_unfair_lock_lock(&g_rmu);
    pool_gpu(0, MTLTextureType2D, NVN_DPF_FLOAT, 0, &b1);
    os_unfair_lock_unlock(&g_rmu);
    uint64_t oldentry = ((uint64_t *)((uint8_t *)b1.contents + DMSH_POOL_HEAD))[TID];
    CHECK(oldentry == actual, "intermediate snapshot contains current view");
    mtl_alias_drop_pool(&p);
    CHECK(g_treg[TID].gone, "descriptor invalidated after snapshot");
    __unsafe_unretained id<MTLBuffer> b2 = nil;
    os_unfair_lock_lock(&g_rmu);
    pool_gpu(0, MTLTextureType2D, NVN_DPF_FLOAT, 0, &b2);
    os_unfair_lock_unlock(&g_rmu);
    uint64_t entry = ((uint64_t *)((uint8_t *)b2.contents + DMSH_POOL_HEAD))[TID];
    uint64_t dummy = g_dummy_tex_rid[MTLTextureType2D % DMY_NT][NVN_DPF_FLOAT & 3];
    CHECK(entry == dummy, "gone texture maps to dummy after pool invalidation");
    res_remove(root);
    root = nil;
    finish();
}
static void snapshot_norace_test(void) {
    id<MTLTexture> root = setup(0);
    mtl_pool_del(storage);
    mtl_alias_drop_pool(&p);
    __unsafe_unretained id<MTLBuffer> b = nil;
    os_unfair_lock_lock(&g_rmu);
    pool_gpu(0, MTLTextureType2D, NVN_DPF_FLOAT, 0, &b);
    os_unfair_lock_unlock(&g_rmu);
    uint64_t entry = ((uint64_t *)((uint8_t *)b.contents + DMSH_POOL_HEAD))[TID],
             dummy = g_dummy_tex_rid[MTLTextureType2D % DMY_NT][NVN_DPF_FLOAT & 3];
    CHECK(g_treg[TID].gone && entry == dummy, "already-gone descriptor becomes dummy in newly built pool");
    mtl_alias_drop_pool(&p);
    CHECK(g_treg[TID].gone, "repeated pool drop remains gone");
    res_remove(root);
    root = nil;
    finish();
}
static void async_test(void) {
    __weak id<MTLTexture> weak_alt = nil;
    @autoreleasepool {
        id<MTLTexture> root = setup(1);
        make_alt(root);
        id<MTLTexture> alt = (__bridge id<MTLTexture>)g_treg[TID].alt;
        weak_alt = alt;
        NSError *err = nil;
        NSString *src = @"#include <metal_stdlib>\nusing namespace metal;\nkernel void f(texture2d<float> t [[texture(0)]], "
                        @"device float4 *o [[buffer(0)]]) { o[0]=t.read(uint2(0,0)); }";
        id<MTLLibrary> lib = [g_dev newLibraryWithSource:src options:nil error:&err];
        id<MTLComputePipelineState> ps = [g_dev newComputePipelineStateWithFunction:[lib newFunctionWithName:@"f"] error:&err];
        CHECK(ps != nil, "compute pipeline built");
        if (!ps)
            return;
        id<MTLBuffer> out = [g_dev newBufferWithLength:16 options:MTLResourceStorageModeShared];
        res_add(out);
        MTL4ArgumentTableDescriptor *ad = [MTL4ArgumentTableDescriptor new];
        ad.maxTextureBindCount = 1;
        ad.maxBufferBindCount = 1;
        id<MTL4ArgumentTable> at = [g_dev newArgumentTableWithDescriptor:ad error:&err];
        CHECK(at != nil, "compute table created");
        if (!at)
            return;
        id<MTLSharedEvent> ev = [g_dev newSharedEvent];
        CHECK(ev != nil, "blocking shared event created");
        if (!ev)
            return;
        mtl_sub_begin();
        MTL4RenderPassDescriptor *pd = [MTL4RenderPassDescriptor new];
        pd.colorAttachments[0].texture = root;
        pd.colorAttachments[0].slice = 0;
        pd.colorAttachments[0].loadAction = MTLLoadActionClear;
        pd.colorAttachments[0].clearColor = MTLClearColorMake(.25, .5, .75, 1);
        pd.colorAttachments[0].storeAction = MTLStoreActionStore;
        enc_r_end(enc_r_begin(pd));
        id<MTL4ComputeCommandEncoder> ce = (id<MTL4ComputeCommandEncoder>)enc_c_begin(NULL);
        [ce setArgumentTable:at];
        [at setTexture:alt.gpuResourceID atIndex:0];
        [at setAddress:out.gpuAddress atIndex:0];
        enc_c_pso(ce, ps);
        enc_c_dispatch(ce, MTLSizeMake(1, 1, 1), MTLSizeMake(1, 1, 1));
        enc_c_end(ce);
        [g_q4 waitForEvent:ev value:1];
        uint64_t fence = mtl_sub_commit();
        CHECK(g_done < fence, "queued GPU work remains blocked");
        // Stress deferred host retention while GPU work is blocked. This does not
        // claim that a guest may legally finalize storage used by an in-flight draw.
        mtl_pool_del(storage);
        mtl_alias_drop_pool(&p);
        alt = nil;
        CHECK(weak_alt != nil, "cached view remains alive while GPU submission is blocked");
        ev.signaledValue = 1;
        CHECK(mtl_wait(fence, 30000000000ull), "blocked GPU submission completed");
        CHECK(!mtl_last_commit_error(), "GPU completed without error");
        float *f = out.contents;
        CHECK(fabsf(f[0] - .25f) < .01f && fabsf(f[1] - .5f) < .01f && fabsf(f[2] - .75f) < .01f,
              "GPU reads expected texture data after invalidation");
        mtl_sub_begin();
        uint64_t next = mtl_sub_commit();
        CHECK(mtl_wait(next, 30000000000ull), "next fence completed");
        defer_drain();
        res_remove(root);
        res_remove(out);
        res_commit();
        root = nil;
        out = nil;
    }
    CHECK(weak_alt == nil, "retired alternate view released after its deferred fence");
    finish();
}
static void late_test(void) {
    __weak id<MTLTexture> weak_alt = nil;
    @autoreleasepool {
        id<MTLTexture> old = setup(1);
        make_alt(old);
        mtl_tex_release(&t);
        CHECK(g_treg[TID].retired, "descriptor retired while metadata remains");
        CHECK(!g_treg[TID].view && !g_treg[TID].alt, "finalize drops cached views before later replay");
        mtl_sub_begin();
        os_unfair_lock_lock(&g_rmu);
        id<MTLTexture> late = tex_by_id(TID);
        uint64_t rid = 0;
        id<MTLTexture> alt = late ? tex_fit(TID, late, MTLTextureType2D, &rid) : nil;
        os_unfair_lock_unlock(&g_rmu);
        CHECK(late && alt && rid, "retired descriptor can resolve and build a view during replay");
        CHECK(g_treg[TID].transient_sub == g_sub_serial && g_ntreg_transient > 0, "replayed retired view tracked by submission");
        weak_alt = alt;
        alt = nil;
        late = nil;
        uint64_t fence = mtl_sub_commit();
        CHECK(!g_treg[TID].view && !g_treg[TID].alt, "submission commit retires transient views");
        CHECK(weak_alt != nil, "transient view retained before explicit wait and deferred drain");
        CHECK(mtl_wait(fence, 30000000000ull), "retired-view submission completed");
        defer_drain();
        mtl_pool_del(storage);
        mtl_alias_drop_pool(&p);
        CHECK(g_treg[TID].gone, "valid backing pool can finalize afterwards");
        res_remove(old);
        res_commit();
        old = nil;
    }
    CHECK(weak_alt == nil, "transient alternate view released after completion");
    finish();
}
static void reregister_test(void) {
    id<MTLTexture> old = setup(0);
    mtl_pool_del(storage);
    mtl_alias_drop_pool(&p);
    __unsafe_unretained id<MTLBuffer> before = nil;
    os_unfair_lock_lock(&g_rmu);
    pool_gpu(0, MTLTextureType2D, NVN_DPF_FLOAT, 0, &before);
    os_unfair_lock_unlock(&g_rmu);
    uint64_t oldentry = ((uint64_t *)((uint8_t *)before.contents + DMSH_POOL_HEAD))[TID],
             dummy = g_dummy_tex_rid[MTLTextureType2D % DMY_NT][NVN_DPF_FLOAT & 3];
    CHECK(oldentry == dummy, "gone descriptor reads as dummy before pool recreation");
    uint64_t oldserial = t.serial;
    mtl_pool_add(storage, (size_t)getpagesize());
    t.serial++;
    MTLTextureDescriptor *d = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm
                                                                                 width:8
                                                                                height:8
                                                                             mipmapped:NO];
    d.usage = MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget;
    d.storageMode = MTLStorageModePrivate;
    id<MTLTexture> replacement = [g_dev newTextureWithDescriptor:d];
    CHECK(replacement != nil, "replacement texture created");
    res_add(replacement);
    mtl_tex_init(&t);
    tex_put(t.serial, replacement);
    mtl_reg_tex(TID, &t, NULL);
    os_unfair_lock_lock(&g_rmu);
    id<MTLTexture> resolved = tex_by_id(TID);
    __unsafe_unretained id<MTLBuffer> after = nil;
    pool_gpu(0, MTLTextureType2D, NVN_DPF_FLOAT, 0, &after);
    os_unfair_lock_unlock(&g_rmu);
    uint64_t entry = ((uint64_t *)((uint8_t *)after.contents + DMSH_POOL_HEAD))[TID];
    CHECK(!g_treg[TID].gone && resolved == replacement, "re-register resolves replacement texture");
    CHECK(entry == replacement.gpuResourceID._impl && entry != dummy, "new snapshot contains replacement resource");
    serial_del(oldserial);
    res_remove(old);
    res_remove(replacement);
    res_commit();
    finish();
}
static void legal_test(void) {
    id<MTLTexture> root = setup(1);
    make_alt(root);
    mtl_tex_release(&t);
    CHECK(g_treg[TID].retired, "texture finalize marks descriptor retired");
    CHECK(g_treg[TID].alt == NULL && g_treg[TID].view == NULL, "texture finalize clears all views");
    mtl_pool_del(storage);
    mtl_alias_drop_pool(&p);
    CHECK(g_treg[TID].gone, "then pool drop marks gone");
    CHECK(g_treg[TID].alt == NULL, "ordinary retire-before-pool path leaves no alternate");
    res_remove(root);
    root = nil;
    finish();
}
int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 2)
            return 2;
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device || getenv("DM_TEST_NO_METAL4") || ![device supportsFamily:MTLGPUFamilyMetal4]) {
            fprintf(stderr, "SKIP: Metal 4 unavailable\n");
            return 0;
        }
        mtl_init();
        if (!strcmp(argv[1], "alt"))
            alt_test();
        else if (!strcmp(argv[1], "snapshot"))
            snapshot_test();
        else if (!strcmp(argv[1], "legal"))
            legal_test();
        else if (!strcmp(argv[1], "async"))
            async_test();
        else if (!strcmp(argv[1], "late"))
            late_test();
        else if (!strcmp(argv[1], "reregister"))
            reregister_test();
        else if (!strcmp(argv[1], "snapshot_norace"))
            snapshot_norace_test();
        else
            return 2;
        return failed != 0;
    }
}
