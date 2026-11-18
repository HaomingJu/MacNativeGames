// Literal synthetic 3D first-use regression, adapted from nxnative 6a16b7d3 (#1050), MIT.
#include "../nvn/nvn_mtl.m"
void *front_metal_layer(void){return NULL;}
module_t *module_of(const void *p){(void)p;return NULL;}
module_t *g_mod;int g_nmod;
void svc_thread_dump(void){}
uint64_t now_ns(void){return bp_now();}
static int checks,failed;
#define CHECK(label,c) do{checks++;if(!(c)){failed++;fprintf(stderr,"FAIL: %s\n",label);}}while(0)
static void finish(void){CHECK("submission completes",mtl_wait(mtl_sub_commit(),5000000000ull));CHECK("GPU has no error",!mtl_last_commit_error());}
// Each slice z of a 4x4x4 RGBA8 3D texture holds the colour {z*40+1, z*40+2, z*40+3, 255}
static void run3d(uint64_t serial, uint32_t tex_flags, int want) {
    void *mem=NULL; if(posix_memalign(&mem,getpagesize(),65536))abort(); memset(mem,0,65536);
    pool_t pool={.magic=MAGIC('P','O','O','L'),.mem=mem,.size=65536,.flags=NVN_MEMORY_POOL_FLAGS_CPU_CACHED|NVN_MEMORY_POOL_FLAGS_GPU_CACHED};
    mtl_pool_add(mem,65536);
    tex_t t={.magic=MAGIC('T','E','X',0),.serial=serial,.pool=&pool,.mem=mem};
    t.d=(nvn_texdesc){.target=NVN_TEXTURE_TARGET_3D,.format=NVN_FORMAT_RGBA8,.width=4,.height=4,.depth=4,.levels=1,.samples=1,.flags=tex_flags};
    nvn_tex_layout(&t.d,&t.L);
    uint8_t linear[4*4*4*4];for(int z=0;z<4;z++)for(int i=0;i<16;i++){uint8_t *p=linear+(z*16+i)*4;p[0]=z*40+1;p[1]=z*40+2;p[2]=z*40+3;p[3]=255;}
    CHECK("3D fixture swizzle succeeds",!nvn_swizzle(&t.d,0,0,linear,16,mem));
    CHECK(want?"an uncompressed 3D texture with no IMAGE flag is taken from its storage":"a 3D image keeps its GPU content",tex_cpu_content(&t)==want);
    mtl_tex_init(&t);mtl_sub_begin();id<MTLTexture> image=tex_mtl(&t);
    CHECK("3D texture resolves",image!=nil);finish();
    if(want&&image){
        NSError *error=nil;static id<MTLComputePipelineState> ps;static id<MTLCommandQueue> queue;
        if(!ps){id<MTLLibrary> lib=[g_dev newLibraryWithSource:@"#include <metal_stdlib>\nusing namespace metal;kernel void read_slices(texture3d<float,access::read> t[[texture(0)]],device float4 *o[[buffer(0)]],uint z[[thread_position_in_grid]]){o[z]=t.read(uint3(1,2,z));}" options:nil error:&error];
            ps=[g_dev newComputePipelineStateWithFunction:[lib newFunctionWithName:@"read_slices"] error:&error];queue=[g_dev newCommandQueue];}
        CHECK("3D probe compiles",ps!=nil);
        if(ps){id<MTLBuffer> result=[g_dev newBufferWithLength:64 options:MTLResourceStorageModeShared];
            id<MTLCommandBuffer> cb=[queue commandBuffer];id<MTLComputeCommandEncoder> ce=[cb computeCommandEncoder];
            [ce setComputePipelineState:ps];[ce setTexture:image atIndex:0];[ce setBuffer:result offset:0 atIndex:0];[ce dispatchThreadgroups:MTLSizeMake(4,1,1) threadsPerThreadgroup:MTLSizeMake(1,1,1)];[ce endEncoding];[cb commit];[cb waitUntilCompleted];
            float *out=result.contents;int ok=cb.status==MTLCommandBufferStatusCompleted;
            for(int z=0;z<4;z++)for(int c=0;c<3;c++)ok&=fabsf(out[z*4+c]*255.f-(float)(z*40+1+c))<.5f;
            CHECK("every slice of the 3D texture holds the CPU's texels at first use",ok);}
    }
    mtl_tex_release(&t);mtl_pool_del(mem);mtl_drain();free(mem);
}
int main(void){@autoreleasepool{mtl_init();run3d(9760,0,1);run3d(9761,NVN_TEXTURE_FLAGS_IMAGE,0);run3d(9762,NVN_TEXTURE_FLAGS_COMPRESSIBLE,0);printf("CPU_3D_INITIAL %d checks, %d failed\n",checks,failed);return failed!=0;}}

