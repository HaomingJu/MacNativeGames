// Literal GPU-ordered timestamp report, followed by a condition in a later submission.
#include "../nvn/nvn_mtl.m"
void *front_metal_layer(void){return NULL;}
module_t *module_of(const void *p){(void)p;return NULL;}
module_t *g_mod;int g_nmod;void svc_thread_dump(void){}
uint64_t now_ns(void){return bp_now();}
static int checks,failed;
#define CHECK(c,label) do{checks++;if(!(c)){failed++;fprintf(stderr,"FAIL: %s\n",label);}}while(0)
int main(void){@autoreleasepool{
 setenv("DM_NVN_ENC_THREAD","0",1);mtl_init();
 CHECK(!g_classic,"fixture runs on the Metal 4 queue");if(g_classic)return 77;
 uint64_t counters[4]={1,0,0,0};uint64_t addr=(uint64_t)(uintptr_t)counters;
 id<MTLSharedEvent> gate=[g_dev newSharedEvent];[g_q4 waitForEvent:gate value:1];
 mtl_set_frame(1);mtl_sub_begin();rc_note(addr,1);mtl_sub_counter(addr,0x10);uint64_t f=mtl_sub_commit();
 CHECK(g_done<f,"literal timestamp report is deliberately still pending");
 mtl_set_frame(2);mtl_sub_begin();CHECK(g_rc_npend==0,"current-submission report list is fresh");
 uint64_t value=9;CHECK(rc_value(addr,&value)&&value==0,"a later submission sees the earlier timestamp's GPU-ordered zero");
 struct{op_hdr h;p_render_cond c;op_hdr end;} code={{OP_RENDER_COND,sizeof(op_hdr)+sizeof(p_render_cond)},{1,0,addr},{OP_END,sizeof(op_hdr)}};
 mtl_exec((const uint8_t*)&code);CHECK(g_rc_skip,"not-equal condition skips a repeated clear after the earlier timestamp");
 gate.signaledValue=1;CHECK(mtl_wait(f,5000000000ull),"earlier report completes");CHECK(!mtl_last_commit_error(),"report has no GPU error");CHECK(counters[0]==0,"completed timestamp publishes zero");
 counters[0]=1;value=9;CHECK(rc_value(addr,&value)&&value==1,"a CPU reset after completion is visible");
 rc_note(addr,1);value=9;CHECK(rc_value(addr,&value)&&value==0,"a current-submission timestamp still forwards zero");
 CHECK(mtl_wait(mtl_sub_commit(),5000000000ull),"final empty submission completes");
 rc_ts_gc();CHECK(g_rc_ts.n==0,"completed timestamp metadata is retired");
 printf("CONDITIONAL_PENDING %d checks, %d failed\n",checks,failed);return failed!=0;
}}
