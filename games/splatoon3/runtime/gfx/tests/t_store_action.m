// Verify store decisions and actual Metal preservation on synthetic textures.
// DontCare is deliberately not tested for destruction: Metal leaves it undefined.
#include "../nvn/nvn_mtl.m"
void *front_metal_layer(void) { return NULL; }
module_t *module_of(const void *p) { (void)p; return NULL; }
module_t *g_mod; int g_nmod;
void svc_thread_dump(void) {}
uint64_t now_ns(void) { return bp_now(); }

static int checks, failed;
#define CHECK(c, label) do { checks++; if (!(c)) { failed++; fprintf(stderr, "FAIL: %s\n", label); } } while (0)

static void decisions(void) {
    for (int depth = 0; depth <= 2; depth++) {
        sd_att a = { .depth = depth, .load = 1, .wrote = 0 };
        CHECK(sd_store_action(&a, 0) == MTLStoreActionStore, "unwritten loaded attachment must store");
        a.state = 1;
        CHECK(sd_store_action(&a, 0) == MTLStoreActionStore, "later reader requires a store");
        a.wrote = 1;
        CHECK(sd_store_action(&a, 0) == MTLStoreActionStore, "written attachment with reader must store");
        a.state = 2;
        CHECK(sd_store_action(&a, 0) == MTLStoreActionDontCare, "proven overwrite retains existing optimization");
        a.state = 1;
        CHECK(sd_store_action(&a, 1) == MTLStoreActionDontCare, "separate configured cross-frame decision remains independent");
    }
}

static void image_store_decisions(void) {
    sd_att a = {.load=1, .img=1, .state=1};
    CHECK(sd_store_action(&a, 0) == MTLStoreActionDontCare, "image-only loaded color tile cannot overwrite shader writes");
    a.rast=1;
    CHECK(sd_store_action(&a, 0) == MTLStoreActionStore, "raster plus image keeps its tile store");
    a.rast=0; a.depth=1;
    CHECK(sd_store_action(&a, 0) == MTLStoreActionStore, "depth stays conservative with possible image aliases");
    a.depth=2;
    CHECK(sd_store_action(&a, 0) == MTLStoreActionStore, "stencil stays conservative with possible image aliases");
    a.depth=0; a.load=0;
    CHECK(sd_store_action(&a, 0) == MTLStoreActionStore, "a non-loaded tile does not take the image-only rule");
    a.load=1; a.img=0;
    CHECK(sd_store_action(&a, 0) == MTLStoreActionStore, "ordinary unwritten loaded color still stores");
}
// Exercise production initialization and lookahead with all eight color slots
// plus both planes of a combined depth-stencil attachment. No GPU work uses
// this descriptor; each logical color slot has its own synthetic tex_t.
static void ten_attachments(id<MTLDevice> dev) {
    MTLTextureDescriptor *cd = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:8 height:8 mipmapped:NO];
    cd.usage = MTLTextureUsageRenderTarget; cd.storageMode = MTLStorageModePrivate;
    MTLTextureDescriptor *dd = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatDepth32Float_Stencil8 width:8 height:8 mipmapped:NO];
    dd.usage = MTLTextureUsageRenderTarget; dd.storageMode = MTLStorageModePrivate;
    id<MTLTexture> color = [dev newTextureWithDescriptor:cd], depth = [dev newTextureWithDescriptor:dd];
    CHECK(color && depth, "textures for ten-attachment test created"); if (!color || !depth) return;
    MTL4RenderPassDescriptor *pd = [MTL4RenderPassDescriptor new];
    tex_t colors[SD_MAX_COLORS] = {0}, ds = {0};
    memset(&R, 0, sizeof R); R.rt.n = SD_MAX_COLORS;
    for (int i = 0; i < SD_MAX_COLORS; i++) {
        colors[i].serial = (uint64_t)(i + 1); R.rt.color[i] = &colors[i];
        pd.colorAttachments[i].texture = color; pd.colorAttachments[i].loadAction = MTLLoadActionLoad;
    }
    ds.serial = 20; R.rt.depth = &ds;
    pd.depthAttachment.texture = depth; pd.depthAttachment.loadAction = MTLLoadActionLoad;
    pd.stencilAttachment.texture = depth; pd.stencilAttachment.loadAction = MTLLoadActionLoad;
    g_pass.dfmt = 0x12345678u;
    sd_begin(pd);
    CHECK(g_nsd == SD_MAX_ATTACHMENTS, "all ten attachments initialized");
    CHECK(g_pass.dfmt == 0x12345678u, "initialization preserves neighboring pass state");
    for (int i = 0; i < SD_MAX_COLORS; i++)
        CHECK(g_sd[i].depth == 0 && g_sd[i].idx == i && g_sd[i].ser == (uint64_t)(i + 1), "color attachment bookkeeping retained");
    CHECK(g_sd[8].depth == 1 && g_sd[9].depth == 2 && g_sd[8].ser == ds.serial && g_sd[9].ser == ds.serial,
          "depth and stencil are tracked independently");
    // The draw bookkeeping used to write the tenth entry over g_pass. It is
    // diagnostics-only now, but must remain safe when enabled.
    int prior_udc = g_udc_ab; g_udc_ab = 1;
    S.ds.st = 1; S.ds.zpass_f = NVN_STENCIL_OP_REPLACE; S.st_wmask[0] = 0xff;
    udc_note_draw(NULL, 0);
    CHECK(g_sd[9].wrote && g_sd[9].wwhy == 5, "stencil write is recorded in the tenth entry");
    CHECK(g_pass.dfmt == 0x12345678u, "draw bookkeeping preserves neighboring pass state");
    g_udc_ab = prior_udc; S.ds.st = 0; S.ds.zpass_f = NVN_STENCIL_OP_KEEP; S.st_wmask[0] = 0;
    // An available but empty lookahead must fill all ten decisions as needed.
    uint8_t token = 0, state[SD_MAX_ATTACHMENTS]; const uint8_t *ops[] = { &token };
    memset(g_sdx_hk, 0, sizeof g_sdx_hk); memset(state, 0, sizeof state);
    g_sdx_ok = 1; g_exec_seq = 1; g_exec_cur = &token; g_sdx_op = ops;
    CHECK(sdx_decide(state) == 1, "ten-attachment lookahead completed");
    for (int i = 0; i < SD_MAX_ATTACHMENTS; i++)
        CHECK(state[i] == (5 << 2), "undecided attachment remains needed");
    CHECK(g_pass.dfmt == 0x12345678u, "lookahead preserves neighboring pass state");
    g_sdx_ok = 0; g_exec_seq = 0; g_exec_cur = NULL; g_sdx_op = NULL; g_nsd = 0;
    memset(&R, 0, sizeof R);
}

static void preserve_color(id<MTLDevice> dev, id<MTLCommandQueue> q) {
    const NSUInteger w = 64, h = 16, row = 256;
    MTLTextureDescriptor *d = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:w height:h mipmapped:NO];
    d.storageMode = MTLStorageModePrivate; d.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
    id<MTLTexture> tex = [dev newTextureWithDescriptor:d];
    id<MTLBuffer> out = [dev newBufferWithLength:row * h options:MTLResourceStorageModeShared];
    CHECK(tex && out, "color texture and readback buffer created"); if (!tex || !out) return;
    id<MTLCommandBuffer> cb = [q commandBuffer];
    for (int i = 0; i < 2; i++) {
        MTLRenderPassDescriptor *rp = [MTLRenderPassDescriptor renderPassDescriptor];
        rp.colorAttachments[0].texture = tex;
        rp.colorAttachments[0].loadAction = i ? MTLLoadActionLoad : MTLLoadActionClear;
        rp.colorAttachments[0].clearColor = MTLClearColorMake(.2, .4, .6, .8);
        sd_att a = { .depth = 0, .load = 1, .wrote = 0, .state = 1 };
        rp.colorAttachments[0].storeAction = i ? sd_store_action(&a, 0) : MTLStoreActionStore;
        [[cb renderCommandEncoderWithDescriptor:rp] endEncoding];
    }
    id<MTLBlitCommandEncoder> b = [cb blitCommandEncoder];
    [b copyFromTexture:tex sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0, 0, 0) sourceSize:MTLSizeMake(w, h, 1)
              toBuffer:out destinationOffset:0 destinationBytesPerRow:row destinationBytesPerImage:row * h];
    [b endEncoding]; [cb commit]; [cb waitUntilCompleted];
    CHECK(cb.status == MTLCommandBufferStatusCompleted, "color commands completed");
    const uint8_t *p = out.contents; int same = 1;
    for (NSUInteger y = 0; y < h; y++) for (NSUInteger x = 0; x < w; x++) {
        const uint8_t *v = p + y * row + x * 4;
        if (v[0] != 51 || v[1] != 102 || v[2] != 153 || v[3] != 204) same = 0;
    }
    CHECK(same, "loaded color survives an unwritten pass");
}

static void preserve_depth_stencil(id<MTLDevice> dev, id<MTLCommandQueue> q) {
    const NSUInteger w = 64, h = 16, row = 256;
    MTLTextureDescriptor *d = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatDepth32Float_Stencil8 width:w height:h mipmapped:NO];
    d.storageMode = MTLStorageModePrivate; d.usage = MTLTextureUsageRenderTarget;
    id<MTLTexture> tex = [dev newTextureWithDescriptor:d];
    id<MTLBuffer> dep = [dev newBufferWithLength:row * h options:MTLResourceStorageModeShared];
    id<MTLBuffer> st = [dev newBufferWithLength:row * h options:MTLResourceStorageModeShared];
    CHECK(tex && dep && st, "depth-stencil texture and readback buffers created"); if (!tex || !dep || !st) return;
    id<MTLCommandBuffer> cb = [q commandBuffer];
    for (int i = 0; i < 2; i++) {
        MTLRenderPassDescriptor *rp = [MTLRenderPassDescriptor renderPassDescriptor];
        rp.depthAttachment.texture = tex; rp.stencilAttachment.texture = tex;
        rp.depthAttachment.loadAction = rp.stencilAttachment.loadAction = i ? MTLLoadActionLoad : MTLLoadActionClear;
        rp.depthAttachment.clearDepth = .375; rp.stencilAttachment.clearStencil = 0x5a;
        sd_att a = { .depth = 1, .load = 1, .wrote = 0, .state = 1 };
        rp.depthAttachment.storeAction = i ? sd_store_action(&a, 0) : MTLStoreActionStore;
        a.depth = 2;
        rp.stencilAttachment.storeAction = i ? sd_store_action(&a, 0) : MTLStoreActionStore;
        [[cb renderCommandEncoderWithDescriptor:rp] endEncoding];
    }
    id<MTLBlitCommandEncoder> b = [cb blitCommandEncoder];
    [b copyFromTexture:tex sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0, 0, 0) sourceSize:MTLSizeMake(w, h, 1)
              toBuffer:dep destinationOffset:0 destinationBytesPerRow:row destinationBytesPerImage:row * h options:MTLBlitOptionDepthFromDepthStencil];
    [b copyFromTexture:tex sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0, 0, 0) sourceSize:MTLSizeMake(w, h, 1)
              toBuffer:st destinationOffset:0 destinationBytesPerRow:row destinationBytesPerImage:row * h options:MTLBlitOptionStencilFromDepthStencil];
    [b endEncoding]; [cb commit]; [cb waitUntilCompleted];
    CHECK(cb.status == MTLCommandBufferStatusCompleted, "depth-stencil commands completed");
    const uint8_t *dp = dep.contents, *sp = st.contents; int depth_ok = 1, stencil_ok = 1;
    for (NSUInteger y = 0; y < h; y++) for (NSUInteger x = 0; x < w; x++) {
        float z; memcpy(&z, dp + y * row + x * 4, 4);
        if (z != .375f) depth_ok = 0;
        if (sp[y * row + x] != 0x5a) stencil_ok = 0;
    }
    CHECK(depth_ok, "loaded depth survives an unwritten pass");
    CHECK(stencil_ok, "loaded stencil survives an unwritten pass");
}

int main(void) { @autoreleasepool {
    decisions(); image_store_decisions();
    id<MTLDevice> dev = MTLCreateSystemDefaultDevice();
    CHECK(dev != nil, "Metal device available");
    id<MTLCommandQueue> q = [dev newCommandQueue];
    CHECK(q != nil, "Metal queue available");
    if (dev && q) { ten_attachments(dev); preserve_color(dev, q); preserve_depth_stencil(dev, q); }
    printf("attachment store decisions and preservation: %d checks, %d failed\n", checks, failed);
    return failed != 0;
} }
