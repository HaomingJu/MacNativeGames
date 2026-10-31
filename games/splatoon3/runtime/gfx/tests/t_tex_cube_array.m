// Exercise the production texture view adapter with synthetic GPU data only.
#include "../nvn/nvn_mtl.m"
void *front_metal_layer(void) { return NULL; }
module_t *module_of(const void *p) { (void)p; return NULL; }
module_t *g_mod; int g_nmod;
void svc_thread_dump(void) {}
uint64_t now_ns(void) { return bp_now(); }

static int checks, failed;
#define CHECK(c, label) do { checks++; if (!(c)) { failed++; fprintf(stderr, "FAIL: %s\n", label); } } while (0)
enum { W = 8, LEVELS = 3, FACES = 12, TID = 5 };
static uint8_t texel(NSUInteger lv, NSUInteger face, int channel) {
    return (uint8_t)(32 * lv + 4 * face + channel + 1);
}
static int sample(id<MTLComputePipelineState> pipe, id<MTLTexture> t, NSUInteger lv,
                  const float dir[3], NSUInteger source_lv, NSUInteger source_face) {
    uint32_t level = (uint32_t)lv;
    id<MTLBuffer> output = [g_dev newBufferWithLength:16 options:MTLResourceStorageModeShared];
    id<MTLCommandBuffer> cb = [g_q commandBuffer];
    id<MTLComputeCommandEncoder> enc = [cb computeCommandEncoder];
    [enc setComputePipelineState:pipe]; [enc setTexture:t atIndex:0];
    [enc setBytes:&level length:sizeof level atIndex:0];
    [enc setBytes:dir length:3 * sizeof(float) atIndex:1];
    [enc setBuffer:output offset:0 atIndex:2];
    [enc dispatchThreadgroups:MTLSizeMake(1, 1, 1) threadsPerThreadgroup:MTLSizeMake(1, 1, 1)];
    [enc endEncoding]; [cb commit]; [cb waitUntilCompleted];
    CHECK(cb.status == MTLCommandBufferStatusCompleted && !cb.error, "GPU sampled the fitted cube-array view");
    const float *v = output.contents; const int swizzle[4] = {2, 1, 0, 3};
    for (int c = 0; c < 4; c++)
        if (fabsf(v[c] - texel(source_lv, source_face, swizzle[c]) / 255.0f) > 1e-4f) return 0;
    return 1;
}
int main(void) { @autoreleasepool {
    mtl_init(); NSError *error = nil;
    NSString *source = @"#include <metal_stdlib>\nusing namespace metal;\n"
        "kernel void sample_cube(texturecube_array<float> t [[texture(0)]], constant uint& mip [[buffer(0)]], constant packed_float3& dir [[buffer(1)]], device float4* out [[buffer(2)]]) { constexpr sampler s(coord::normalized,filter::nearest,mip_filter::nearest); out[0]=t.sample(s,float3(dir),0,level(mip)); }\n";
    id<MTLLibrary> library = [g_dev newLibraryWithSource:source options:nil error:&error];
    id<MTLComputePipelineState> pipe = library ? [g_dev newComputePipelineStateWithFunction:[library newFunctionWithName:@"sample_cube"] error:&error] : nil;
    if (!pipe) { fprintf(stderr, "Metal shader setup failed: %s\n", error.localizedDescription.UTF8String); return 2; }
    MTLTextureDescriptor *d = [MTLTextureDescriptor new];
    d.textureType = MTLTextureType2DArray; d.width = d.height = W;
    d.arrayLength = FACES; d.mipmapLevelCount = LEVELS;
    d.pixelFormat = MTLPixelFormatRGBA8Unorm; d.storageMode = MTLStorageModeShared; d.usage = MTLTextureUsageShaderRead;
    id<MTLTexture> root = [g_dev newTextureWithDescriptor:d];
    if (!root) return 2;
    for (NSUInteger lv = 0; lv < LEVELS; lv++) for (NSUInteger face = 0; face < FACES; face++) {
        NSUInteger w = W >> lv; uint8_t pixels[W * W * 4];
        for (NSUInteger i = 0; i < w * w; i++) for (int c = 0; c < 4; c++) pixels[4*i+c] = texel(lv, face, c);
        [root replaceRegion:MTLRegionMake2D(0, 0, w, w) mipmapLevel:lv slice:face withBytes:pixels bytesPerRow:4*w bytesPerImage:4*w*w];
    }
    MTLTextureSwizzleChannels sw = MTLTextureSwizzleChannelsMake(MTLTextureSwizzleBlue, MTLTextureSwizzleGreen, MTLTextureSwizzleRed, MTLTextureSwizzleAlpha);
    id<MTLTexture> cube = [root newTextureViewWithPixelFormat:root.pixelFormat textureType:MTLTextureTypeCube levels:NSMakeRange(1, 2) slices:NSMakeRange(6, 6) swizzle:sw];
    CHECK(cube != nil, "cube descriptor exists");
    if (!cube) return 1;
    os_unfair_lock_lock(&g_rmu);
    g_treg = calloc(TID + 1, sizeof *g_treg); g_ntreg = TID + 1;
    uint64_t rid = 0, rid2 = 0;
    id<MTLTexture> fit = tex_fit(TID, cube, MTLTextureTypeCubeArray, &rid);
    id<MTLTexture> again = tex_fit(TID, cube, MTLTextureTypeCubeArray, &rid2);
    os_unfair_lock_unlock(&g_rmu);
    CHECK(fit && fit.textureType == MTLTextureTypeCubeArray, "cube descriptor obtains a cube-array view");
    if (!fit) return 1;
    CHECK(fit.parentTexture == root, "fitted view comes from root texture");
    CHECK(fit.parentRelativeLevel == 1 && fit.mipmapLevelCount == 2, "mip range is preserved");
    CHECK(fit.parentRelativeSlice == 6 && fit.arrayLength == 1, "face range is preserved as one cube");
    CHECK(fit.swizzle.red == MTLTextureSwizzleBlue && fit.swizzle.blue == MTLTextureSwizzleRed, "swizzle is preserved");
    CHECK(rid != 0 && rid == fit.gpuResourceID._impl && again == fit && rid2 == rid, "view and resource id are cached");
    const float pos_x[3] = {1,0,0}, neg_z[3] = {0,0,-1};
    CHECK(sample(pipe, fit, 0, pos_x, 1, 6), "first face and first mip sample correct data");
    CHECK(sample(pipe, fit, 1, neg_z, 2, 11), "last face and second mip sample correct data");
    id<MTLTexture> other = [root newTextureViewWithPixelFormat:root.pixelFormat textureType:MTLTextureTypeCube levels:NSMakeRange(1, 2) slices:NSMakeRange(0, 6) swizzle:sw];
    os_unfair_lock_lock(&g_rmu);
    id<MTLTexture> other_fit = tex_fit(TID, other, MTLTextureTypeCubeArray, &rid2);
    os_unfair_lock_unlock(&g_rmu);
    CHECK(other_fit && other_fit != fit && other_fit.parentRelativeSlice == 0, "changing the descriptor invalidates the cached view");
    if (other_fit) CHECK(sample(pipe, other_fit, 0, pos_x, 1, 0), "replacement view samples its own first face");
    // A stand-alone Metal cube has no 2D-array backing suitable for the view.
    MTLTextureDescriptor *standalone_desc = [MTLTextureDescriptor textureCubeDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm size:4 mipmapped:NO];
    standalone_desc.usage = MTLTextureUsageShaderRead;
    id<MTLTexture> standalone = [g_dev newTextureWithDescriptor:standalone_desc];
    CHECK(standalone != nil, "stand-alone cube exists");
    os_unfair_lock_lock(&g_rmu);
    id<MTLTexture> invalid = tex_fit(TID, standalone, MTLTextureTypeCubeArray, &rid);
    os_unfair_lock_unlock(&g_rmu);
    CHECK(invalid == nil, "stand-alone cube is rejected without an invalid Metal view request");
    printf("cube to cube-array views: %d checks, %d failed\n", checks, failed);
    return failed != 0;
} }
