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
    decisions();
    id<MTLDevice> dev = MTLCreateSystemDefaultDevice();
    CHECK(dev != nil, "Metal device available");
    id<MTLCommandQueue> q = [dev newCommandQueue];
    CHECK(q != nil, "Metal queue available");
    if (dev && q) { preserve_color(dev, q); preserve_depth_stencil(dev, q); }
    printf("attachment store decisions and preservation: %d checks, %d failed\n", checks, failed);
    return failed != 0;
} }
