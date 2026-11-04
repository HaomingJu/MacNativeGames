// Finite, exactly representable synthetic HDR colors only; no game shaders/data.
// GPU execution uses the existing fixture's classic Metal queue. pso_col4 is
// checked as a descriptor conversion, NOT as Metal 4 GPU execution.
#include "../nvn/nvn_mtl.m"
void *front_metal_layer(void) { return NULL; }
module_t *module_of(const void *p) { (void)p; return NULL; }
module_t *g_mod; int g_nmod;
void svc_thread_dump(void) {}
uint64_t now_ns(void) { return bp_now(); }

static int checks, failed;
static const char *context;
#define CHECK(c, label) do { checks++; if (!(c)) { failed++; fprintf(stderr, "FAIL %s: %s\n", context, label); } } while (0)
enum { CLEAR, REPLACE, SRC_ALPHA, DST_ALPHA, RED_ONLY, INDEPENDENT_ALPHA };
static const char *names[] = { "clear", "replace", "source-alpha", "destination-alpha", "red-mask", "independent-alpha" };
enum { W = 8, H = 8, ROW = 256 };

static MTLRenderPipelineDescriptor *reference(id<MTLFunction> vs, id<MTLFunction> fs, MTLPixelFormat fmt, int mode) {
    MTLRenderPipelineDescriptor *d = [MTLRenderPipelineDescriptor new];
    d.vertexFunction = vs; d.fragmentFunction = fs;
    MTLRenderPipelineColorAttachmentDescriptor *c = d.colorAttachments[0];
    c.pixelFormat = fmt; c.writeMask = mode == RED_ONLY ? MTLColorWriteMaskRed : MTLColorWriteMaskAll;
    c.blendingEnabled = mode == SRC_ALPHA || mode == DST_ALPHA || mode == INDEPENDENT_ALPHA;
    c.sourceRGBBlendFactor = mode == SRC_ALPHA ? MTLBlendFactorSourceAlpha : mode == DST_ALPHA ? MTLBlendFactorDestinationAlpha : MTLBlendFactorOne;
    c.destinationRGBBlendFactor = mode == SRC_ALPHA ? MTLBlendFactorOneMinusSourceAlpha : MTLBlendFactorZero;
    c.sourceAlphaBlendFactor = mode == INDEPENDENT_ALPHA ? MTLBlendFactorZero : MTLBlendFactorOne;
    c.destinationAlphaBlendFactor = mode == INDEPENDENT_ALPHA ? MTLBlendFactorOne : MTLBlendFactorZero;
    c.rgbBlendOperation = c.alphaBlendOperation = MTLBlendOperationAdd;
    return d;
}

static MTLRenderPipelineDescriptor *production(NvShader *vs, NvShader *fs, MTLPixelFormat fmt, int mode) {
    pso_key k = {0}; k.cfmt[0] = (uint32_t)fmt; k.chmask = mode == RED_ONLY ? 1 : 15; k.samples = 1;
    k.blend_en = mode == SRC_ALPHA || mode == DST_ALPHA || mode == INDEPENDENT_ALPHA;
    k.blend[0] = (blend_st){ .src_rgb = mode == SRC_ALPHA ? NVN_BLEND_FUNC_SRC_ALPHA : mode == DST_ALPHA ? NVN_BLEND_FUNC_DST_ALPHA : NVN_BLEND_FUNC_ONE,
        .dst_rgb = mode == SRC_ALPHA ? NVN_BLEND_FUNC_ONE_MINUS_SRC_ALPHA : NVN_BLEND_FUNC_ZERO,
        .src_a = mode == INDEPENDENT_ALPHA ? NVN_BLEND_FUNC_ZERO : NVN_BLEND_FUNC_ONE,
        .dst_a = mode == INDEPENDENT_ALPHA ? NVN_BLEND_FUNC_ONE : NVN_BLEND_FUNC_ZERO,
        .eq_rgb = NVN_BLEND_EQUATION_ADD, .eq_a = NVN_BLEND_EQUATION_ADD };
    return pso_desc(&k, vs, fs, nil, 0);
}

static void descriptors(MTLRenderPipelineDescriptor *prod, MTLRenderPipelineDescriptor *ref) {
    MTLRenderPipelineColorAttachmentDescriptor *c = prod.colorAttachments[0], *r = ref.colorAttachments[0];
    CHECK(c.pixelFormat == r.pixelFormat && c.writeMask == r.writeMask && c.blendingEnabled == r.blendingEnabled, "production format/mask/blend enable match reference");
    if (r.blendingEnabled) {
        CHECK(c.sourceRGBBlendFactor == r.sourceRGBBlendFactor && c.destinationRGBBlendFactor == r.destinationRGBBlendFactor && c.rgbBlendOperation == r.rgbBlendOperation, "production RGB factors/operation match reference");
        CHECK(c.sourceAlphaBlendFactor == r.sourceAlphaBlendFactor && c.destinationAlphaBlendFactor == r.destinationAlphaBlendFactor && c.alphaBlendOperation == r.alphaBlendOperation, "production alpha factors/operation match reference");
    }
    MTL4RenderPipelineColorAttachmentDescriptor *a = [MTL4RenderPipelineColorAttachmentDescriptor new];
    pso_col4(a, c);
    CHECK(a.pixelFormat == r.pixelFormat && a.writeMask == r.writeMask && a.blendingState == (r.blendingEnabled ? MTL4BlendStateEnabled : MTL4BlendStateDisabled), "Metal 4 format/mask/blend conversion");
    CHECK(a.sourceRGBBlendFactor == c.sourceRGBBlendFactor && a.destinationRGBBlendFactor == c.destinationRGBBlendFactor && a.rgbBlendOperation == c.rgbBlendOperation &&
          a.sourceAlphaBlendFactor == c.sourceAlphaBlendFactor && a.destinationAlphaBlendFactor == c.destinationAlphaBlendFactor && a.alphaBlendOperation == c.alphaBlendOperation, "Metal 4 independent RGB/alpha conversion");
}

static float ufloat(unsigned bits, unsigned mantissa) {
    unsigned exp = bits >> mantissa, frac = bits & ((1u << mantissa) - 1);
    if (exp == 31) return frac ? NAN : INFINITY;
    return exp ? ldexpf(1.f + (float)frac / (1u << mantissa), (int)exp - 15) : ldexpf((float)frac, 1 - 15 - (int)mantissa);
}

static id<MTLTexture> texture(MTLPixelFormat fmt) {
    MTLTextureDescriptor *d = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:fmt width:W height:H mipmapped:NO];
    d.storageMode = MTLStorageModePrivate; d.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
    return [g_dev newTextureWithDescriptor:d];
}
static void copy_out(id<MTLCommandBuffer> cb, id<MTLTexture> tex, id<MTLBuffer> out) {
    id<MTLBlitCommandEncoder> b = [cb blitCommandEncoder];
    CHECK(b != nil, "readback encoder created"); if (!b) return;
    [b copyFromTexture:tex sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0, 0, 0) sourceSize:MTLSizeMake(W, H, 1)
        toBuffer:out destinationOffset:0 destinationBytesPerRow:ROW destinationBytesPerImage:ROW * H];
    [b endEncoding];
}
static void expected(float v[4], MTLPixelFormat fmt, int mode) {
    const float src[4] = {2, 4, 8, .25}, dst[4] = {.5, 1, 2, .75};
    memcpy(v, mode == CLEAR ? dst : src, sizeof src);
    if (mode == SRC_ALPHA) { v[0] = .875; v[1] = 1.75; v[2] = 3.5; }
    if (mode == DST_ALPHA && fmt == MTLPixelFormatRGBA16Float) { v[0] = 1.5; v[1] = 3; v[2] = 6; }
    if (mode == RED_ONLY) { v[1] = 1; v[2] = 2; v[3] = .75; }
    if (mode == INDEPENDENT_ALPHA) v[3] = .75;
    if (fmt == MTLPixelFormatRG11B10Float) v[3] = 1;
}
static void values(id<MTLBuffer> out, MTLPixelFormat fmt, const float want[4], const char *label) {
    int finite = 1, exact = 1;
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        const uint8_t *p = (const uint8_t *)out.contents + y * ROW;
        float v[4];
        if (fmt == MTLPixelFormatRG11B10Float) {
            uint32_t bits; memcpy(&bits, p + 4 * x, 4);
            v[0] = ufloat(bits & 0x7ff, 6); v[1] = ufloat((bits >> 11) & 0x7ff, 6); v[2] = ufloat(bits >> 22, 5); v[3] = 1;
        } else if (fmt == MTLPixelFormatRGBA16Float) {
            _Float16 half[4]; memcpy(half, p + 8 * x, 8);
            for (int i = 0; i < 4; i++) v[i] = half[i];
        } else memcpy(v, p + 16 * x, sizeof v);
        for (int i = 0; i < 4; i++) { finite &= isfinite(v[i]); exact &= v[i] == want[i]; }
    }
    CHECK(finite, "all readback channels finite"); CHECK(exact, label);
}

static void run(id<MTLCommandQueue> q, MTLRenderPipelineDescriptor *d, id<MTLRenderPipelineState> sample, MTLPixelFormat fmt, int mode) {
    NSError *error = nil;
    id<MTLRenderPipelineState> ps = [g_dev newRenderPipelineStateWithDescriptor:d error:&error];
    CHECK(ps != nil && error == nil, "pipeline compiled without error"); if (!ps) return;
    id<MTLTexture> t = texture(fmt), sampled = texture(MTLPixelFormatRGBA32Float);
    id<MTLBuffer> raw = [g_dev newBufferWithLength:ROW * H options:MTLResourceStorageModeShared];
    id<MTLBuffer> out = [g_dev newBufferWithLength:ROW * H options:MTLResourceStorageModeShared];
    CHECK(t && sampled && raw && out && raw.contents && out.contents, "textures/shared readbacks allocated"); if (!t || !sampled || !raw || !out) return;
    memset(raw.contents, 0xcd, ROW * H); memset(out.contents, 0xcd, ROW * H);
    id<MTLCommandBuffer> cb = [q commandBuffer]; CHECK(cb != nil, "command buffer created"); if (!cb) return;
    MTLRenderPassDescriptor *rp = [MTLRenderPassDescriptor renderPassDescriptor];
    rp.colorAttachments[0].texture = t; rp.colorAttachments[0].loadAction = MTLLoadActionClear;
    rp.colorAttachments[0].clearColor = MTLClearColorMake(.5, 1, 2, .75); rp.colorAttachments[0].storeAction = MTLStoreActionStore;
    id<MTLRenderCommandEncoder> e = [cb renderCommandEncoderWithDescriptor:rp];
    CHECK(e != nil, "clear/draw encoder created"); if (!e) return;
    if (mode != CLEAR) { [e setRenderPipelineState:ps]; [e drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3]; }
    [e endEncoding]; copy_out(cb, t, raw);
    rp = [MTLRenderPassDescriptor renderPassDescriptor]; rp.colorAttachments[0].texture = sampled;
    rp.colorAttachments[0].loadAction = MTLLoadActionClear; rp.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 0);
    rp.colorAttachments[0].storeAction = MTLStoreActionStore;
    e = [cb renderCommandEncoderWithDescriptor:rp]; CHECK(e != nil, "subsequent sample encoder created"); if (!e) return;
    [e setRenderPipelineState:sample]; [e setFragmentTexture:t atIndex:0];
    [e drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3]; [e endEncoding]; copy_out(cb, sampled, out);
    [cb commit]; [cb waitUntilCompleted];
    CHECK(cb.status == MTLCommandBufferStatusCompleted && cb.error == nil, "GPU completed without error");
    if (cb.status != MTLCommandBufferStatusCompleted || cb.error) return;
    float want[4]; expected(want, fmt, mode);
    values(raw, fmt, want, "native readback exactly matches HDR reference");
    values(out, MTLPixelFormatRGBA32Float, want, "native sampling exactly matches RGBA (missing alpha = 1)");
}

int main(void) { @autoreleasepool {
    context = "setup";
    // Do not initialize the renderer, caches, archives, or game-profile outputs.
    g_dev = MTLCreateSystemDefaultDevice(); CHECK(g_dev != nil, "Metal device available"); if (!g_dev) return 1;
    id<MTLCommandQueue> q = [g_dev newCommandQueue]; CHECK(q != nil, "classic Metal queue available"); if (!q) return 1;
    NSString *source = @"#include <metal_stdlib>\nusing namespace metal;\n"
        "vertex float4 full(uint i [[vertex_id]]) { float2 p[3]={float2(-1,-1),float2(3,-1),float2(-1,3)}; return float4(p[i],0,1); }\n"
        "fragment float4 hdr() { return float4(2,4,8,.25); }\n"
        "fragment float4 sample_hdr(float4 p [[position]], texture2d<float> t [[texture(0)]]) { constexpr sampler s(coord::normalized,filter::nearest,address::clamp_to_edge); return t.sample(s,p.xy/float2(8,8)); }\n";
    NSError *error = nil; id<MTLLibrary> lib = [g_dev newLibraryWithSource:source options:nil error:&error];
    CHECK(lib != nil && error == nil, "manually authored MSL compiled"); if (!lib) return 1;
    NvShader *vs = [NvShader new], *fs = [NvShader new]; vs->fn = [lib newFunctionWithName:@"full"]; fs->fn = [lib newFunctionWithName:@"hdr"];
    fs->rf.color_known = 1; fs->rf.color_mask = 1;
    id<MTLFunction> sf = [lib newFunctionWithName:@"sample_hdr"];
    CHECK(vs->fn && fs->fn && sf, "synthetic functions created"); if (!vs->fn || !fs->fn || !sf) return 1;
    id<MTLRenderPipelineState> sample = [g_dev newRenderPipelineStateWithDescriptor:reference(vs->fn, sf, MTLPixelFormatRGBA32Float, REPLACE) error:&error];
    CHECK(sample != nil && error == nil, "native sample pipeline compiled"); if (!sample) return 1;
    const MTLPixelFormat formats[] = {MTLPixelFormatRG11B10Float, MTLPixelFormatRGBA16Float};
    uint32_t mapped = 0;
    CHECK(nvn_fmt_to_mtl(NVN_FORMAT_R11G11B10F, &mapped, NULL) == 1 && mapped == MTLPixelFormatRG11B10Float, "production packed HDR format is native unsigned float");
    for (int f = 0; f < 2; f++) for (int mode = CLEAR; mode <= INDEPENDENT_ALPHA; mode++) {
        if (!f && mode == INDEPENDENT_ALPHA) continue;
        char label[96]; snprintf(label, sizeof label, "%s/%s", f ? "RGBA16Float" : "RG11B10Float", names[mode]); context = label;
        MTLRenderPipelineDescriptor *prod = production(vs, fs, formats[f], mode), *ref = reference(vs->fn, fs->fn, formats[f], mode);
        descriptors(prod, ref);
        char lane[128]; snprintf(lane, sizeof lane, "%s/production", label); context = lane; run(q, prod, sample, formats[f], mode);
        snprintf(lane, sizeof lane, "%s/reference", label); run(q, ref, sample, formats[f], mode);
    }
    printf("HDR synthetic: %d checks, %d failed; GPU backend=classic Metal; Metal 4 descriptor conversion checked, GPU execution UNVERIFIED\n", checks, failed);
    return failed != 0;
} }
