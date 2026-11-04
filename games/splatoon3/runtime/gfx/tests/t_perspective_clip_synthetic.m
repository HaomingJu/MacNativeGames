// Finite synthetic clip coordinates only; not a game shader or a rendering fix.
// Negative vertex clip w is not itself evidence of zero fragment varying w.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <math.h>
#include <stdio.h>

static int checks, failed;
#define CHECK(c, label) do { checks++; if (!(c)) { failed++; fprintf(stderr, "FAIL: %s\n", label); } } while (0)

static NSString *const source = @
"#include <metal_stdlib>\n"
"using namespace metal;\n"
"struct VSOut { float4 position [[position]]; float4 varying [[user(locn0), center_perspective]]; };\n"
"vertex VSOut clip_vs(uint id [[vertex_id]], constant float4 *vertices [[buffer(0)]]) {\n"
"    VSOut o; o.position = vertices[id]; o.varying = vertices[id]; return o;\n"
"}\n"
"fragment float4 clip_fs(VSOut in [[stage_in]]) {\n"
"    float3 values = float3(in.varying.w, in.position.w, in.varying.w * in.position.w);\n"
"    return float4(values, all(isfinite(values)) ? 1.0f : 2.0f);\n"
"}\n";

typedef struct {
    const char *name;
    float vertices[3][4];
    int expect_coverage;
} Fixture;

static const Fixture fixtures[] = {
    // Projected XY: (-.75,-.75), (.75,-.75), (0,.75); Z/W = .5.
    { "positive_unequal", {{-.75f, -.75f, .5f, 1}, {1.5f, -1.5f, 1, 2}, {0, 3, 2, 4}}, 1 },
    // Two front vertices span Y/W=.25; the behind vertex projects to .75.
    // Homogeneous clipping leaves a nonempty region below Y/W=.25.
    // No input w is zero; sign changes occur along edges, not in supplied data.
    { "mixed_sign_clipped", {{-.75f, .25f, .5f, 1}, {1.5f, .5f, 1, 2}, {0, -.75f, -.5f, -1}}, 1 },
    { "all_behind", {{.75f, .75f, -.5f, -1}, {-1.5f, 1.5f, -1, -2}, {0, -3, -2, -4}}, 0 },
};

static void run_fixture(id<MTLDevice> dev, id<MTLCommandQueue> queue,
                        id<MTLRenderPipelineState> pipeline, const Fixture *f) {
    const NSUInteger width = 128, height = 128, row = width * 4 * sizeof(float);
    const float tolerance = 2e-4f;
    printf("fixture=%s vertices=", f->name);
    for (int i = 0; i < 3; i++) {
        printf("%s(%g,%g,%g,%g)", i ? "," : "", f->vertices[i][0],
               f->vertices[i][1], f->vertices[i][2], f->vertices[i][3]);
        for (int j = 0; j < 4; j++) CHECK(isfinite(f->vertices[i][j]), "finite fixture coordinates");
    }
    printf("\n");
    MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA32Float
                                                                                 width:width height:height mipmapped:NO];
    td.storageMode = MTLStorageModePrivate;
    td.usage = MTLTextureUsageRenderTarget;
    id<MTLTexture> texture = [dev newTextureWithDescriptor:td];
    id<MTLBuffer> out = [dev newBufferWithLength:row * height options:MTLResourceStorageModeShared];
    CHECK(texture && out, "RGBA32Float target and shared readback allocated");
    if (!texture || !out) return;
    id<MTLCommandBuffer> cb = [queue commandBuffer];
    CHECK(cb != nil, "command buffer created");
    if (!cb) return;
    MTLRenderPassDescriptor *rp = [MTLRenderPassDescriptor renderPassDescriptor];
    rp.colorAttachments[0].texture = texture;
    rp.colorAttachments[0].loadAction = MTLLoadActionClear;
    rp.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 0);
    rp.colorAttachments[0].storeAction = MTLStoreActionStore;
    id<MTLRenderCommandEncoder> enc = [cb renderCommandEncoderWithDescriptor:rp];
    CHECK(enc != nil, "render encoder created");
    if (!enc) return;
    [enc setRenderPipelineState:pipeline];
    [enc setCullMode:MTLCullModeNone];
    [enc setTriangleFillMode:MTLTriangleFillModeFill];
    [enc setDepthClipMode:MTLDepthClipModeClip];
    [enc setViewport:(MTLViewport){0, 0, width, height, 0, 1}];
    [enc setVertexBytes:f->vertices length:sizeof(f->vertices) atIndex:0];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
    [enc endEncoding];
    id<MTLBlitCommandEncoder> blit = [cb blitCommandEncoder];
    CHECK(blit != nil, "readback blit encoder created");
    if (!blit) return;
    [blit copyFromTexture:texture sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0, 0, 0)
              sourceSize:MTLSizeMake(width, height, 1) toBuffer:out destinationOffset:0
              destinationBytesPerRow:row destinationBytesPerImage:row * height];
    [blit endEncoding];
    [cb commit];
    [cb waitUntilCompleted];
    CHECK(cb.status == MTLCommandBufferStatusCompleted && cb.error == nil, "render and readback completed without GPU error");
    if (cb.status != MTLCommandBufferStatusCompleted || cb.error) {
        fprintf(stderr, "GPU command failed (status=%ld); readback not interpreted\n", (long)cb.status);
        return;
    }

    NSUInteger covered = 0, untouched = 0, finite = 0, zero = 0, negative = 0;
    NSUInteger nonfinite = 0, bad_marker = 0, bad_clear = 0, bad_reciprocal = 0, nonpositive = 0;
    float min_w = INFINITY, max_w = -INFINITY, max_error = 0;
    const float *pixels = out.contents;
    for (NSUInteger i = 0; i < width * height; i++) {
        const float *p = pixels + 4 * i;
        if (p[3] == 0) {
            untouched++;
            if (p[0] != 0 || p[1] != 0 || p[2] != 0) bad_clear++;
            continue; // Cleared zeros are never counted as zero fragment varyings.
        }
        covered++;
        int valid = isfinite(p[0]) && isfinite(p[1]) && isfinite(p[2]);
        if (p[3] != (valid ? 1.0f : 2.0f)) bad_marker++;
        if (p[0] == 0) zero++;
        if (p[0] < 0) negative++;
        if (!valid) { nonfinite++; continue; }
        finite++;
        min_w = fminf(min_w, p[0]); max_w = fmaxf(max_w, p[0]);
        float error = fmaxf(fabsf(p[2] - 1), fabsf(p[0] * p[1] - 1));
        max_error = fmaxf(max_error, error);
        if (error > tolerance) bad_reciprocal++;
        if (p[0] <= 0 || p[1] <= 0) nonpositive++;
    }
    printf("fixture=%s covered=%lu untouched=%lu finite=%lu nonfinite=%lu zero_varying_w=%lu negative_varying_w=%lu\n",
           f->name, (unsigned long)covered, (unsigned long)untouched, (unsigned long)finite,
           (unsigned long)nonfinite, (unsigned long)zero, (unsigned long)negative);
    if (finite) printf("  varying_w_range=[%.9g,%.9g] max_reciprocal_error=%.9g tolerance=%.9g\n", min_w, max_w, max_error, tolerance);
    else printf("  no finite covered samples; no varying-w value inferred\n");
    CHECK(bad_marker == 0 && bad_clear == 0, "finite coverage marker and untouched clear are consistent");
    if (!f->expect_coverage) {
        CHECK(covered == 0, "all-behind negative control emits no fragments");
        return;
    }
    CHECK(covered > 0, "fixture has covered samples (absence is not evidence of zero varying w)");
    CHECK(nonfinite == 0 && nonpositive == 0, "covered finite clipped samples have positive varying w and reciprocal w");
    CHECK(bad_reciprocal == 0, "covered perspective varying w times fragment position w is approximately one");
}

int main(void) { @autoreleasepool {
    id<MTLDevice> dev = MTLCreateSystemDefaultDevice();
    if (!dev) { fprintf(stderr, "LIMITATION: no Metal device; test not run\n"); return 1; }
    id<MTLCommandQueue> queue = [dev newCommandQueue];
    CHECK(queue != nil, "Metal queue available");
    if (!queue) return 1;
    NSError *error = nil;
    MTLCompileOptions *options = [MTLCompileOptions new];
    options.mathMode = MTLMathModeSafe;
    id<MTLLibrary> library = [dev newLibraryWithSource:source options:options error:&error];
    CHECK(library != nil && error == nil, "synthetic shader compiled");
    if (!library) { fprintf(stderr, "%s\n", error.localizedDescription.UTF8String); return 1; }
    MTLRenderPipelineDescriptor *pd = [MTLRenderPipelineDescriptor new];
    pd.vertexFunction = [library newFunctionWithName:@"clip_vs"];
    pd.fragmentFunction = [library newFunctionWithName:@"clip_fs"];
    pd.colorAttachments[0].pixelFormat = MTLPixelFormatRGBA32Float;
    pd.colorAttachments[0].blendingEnabled = NO;
    pd.colorAttachments[0].writeMask = MTLColorWriteMaskAll;
    pd.rasterSampleCount = 1;
    error = nil;
    id<MTLRenderPipelineState> pipeline = [dev newRenderPipelineStateWithDescriptor:pd error:&error];
    CHECK(pipeline != nil && error == nil, "single-sample nonblended pipeline created");
    if (!pipeline) { fprintf(stderr, "%s\n", error.localizedDescription.UTF8String); return 1; }
    for (NSUInteger i = 0; i < sizeof(fixtures) / sizeof(fixtures[0]); i++) run_fixture(dev, queue, pipeline, &fixtures[i]);
    printf("synthetic perspective clip: %d checks, %d failed\n", checks, failed);
    return failed != 0;
} }
