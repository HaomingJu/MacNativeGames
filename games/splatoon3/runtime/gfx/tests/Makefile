GAME ?= 0100C2500FC20000
GAME_H = ../../host/gen/$(GAME)/game_profile.h
CFLAGS = -O1 -g -Wall -Wno-unused-function -I../nvn/include -I$(dir $(GAME_H))
GFX = $(filter-out ../nvn/hle_nvn.c ../nvn/nvn_mtl.m,$(sort $(wildcard ../nvn/*.c ../nvn/*.m ../nvn/*.S ../tex/*.c ../tex/*.m)))
FW = -framework Metal -framework MetalFX -framework Foundation -framework QuartzCore -framework ImageIO -framework CoreGraphics -framework UniformTypeIdentifiers

.PHONY: check
check: build/t_conditional_pending build/t_cpu_3d_initial build/t_image_attachment_store build/t_clear_layers build/t_tex_cube_array build/t_render_cond build/t_store_action build/t_texture_lifecycle build/t_perspective_clip_synthetic build/t_hdr_color_synthetic
	MTL_DEBUG_LAYER=1 ./build/t_conditional_pending
	MTL_DEBUG_LAYER=1 ./build/t_cpu_3d_initial
	MTL_DEBUG_LAYER=1 ./build/t_image_attachment_store
	MTL_DEBUG_LAYER=1 ./build/t_clear_layers
	MTL_DEBUG_LAYER=1 ./build/t_tex_cube_array
	./build/t_render_cond
	MTL_DEBUG_LAYER=1 ./build/t_store_action
	@for mode in alt snapshot snapshot_norace legal late async reregister; do \
	    MTL_DEBUG_LAYER=1 ./build/t_texture_lifecycle $$mode || exit $$?; \
	done
	MTL_DEBUG_LAYER=1 ./build/t_perspective_clip_synthetic
	MTL_DEBUG_LAYER=1 ./build/t_hdr_color_synthetic

# Standalone synthetic Metal test: no production renderer or game-profile dependency.
build/t_perspective_clip_synthetic: t_perspective_clip_synthetic.m
	@mkdir -p build
	clang -O1 -g -Wall -fobjc-arc -o $@ $< -framework Metal -framework Foundation

$(GAME_H):
	$(MAKE) -C ../../host game_profile GAME=$(GAME)

build/t_tex_cube_array: t_tex_cube_array.m t_host_stubs.c ../nvn/nvn_mtl.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c $(GFX) $(wildcard ../nvn/*.h ../nvn/*.inc ../nvn/include/*.h ../tex/*.h) $(GAME_H)
	@mkdir -p build
	clang $(CFLAGS) -fobjc-arc -o $@ t_tex_cube_array.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c t_host_stubs.c $(GFX) $(FW)

build/t_render_cond: t_render_cond.m t_host_stubs.c ../nvn/nvn_mtl.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c $(GFX) $(wildcard ../nvn/*.h ../nvn/*.inc ../nvn/include/*.h ../tex/*.h) $(GAME_H)
	@mkdir -p build
	clang $(CFLAGS) -fobjc-arc -o $@ t_render_cond.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c t_host_stubs.c $(GFX) $(FW)

build/t_store_action: t_store_action.m t_host_stubs.c ../nvn/nvn_mtl.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c $(GFX) $(wildcard ../nvn/*.h ../nvn/*.inc ../nvn/include/*.h ../tex/*.h) $(GAME_H)
	@mkdir -p build
	clang $(CFLAGS) -fobjc-arc -o $@ t_store_action.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c t_host_stubs.c $(GFX) $(FW)

build/t_store_action_asan: t_store_action.m t_host_stubs.c ../nvn/nvn_mtl.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c $(GFX) $(wildcard ../nvn/*.h ../nvn/*.inc ../nvn/include/*.h ../tex/*.h) $(GAME_H)
	@mkdir -p build
	# hle_nvn scans a packed Mach-O registration section; ASan global redzones would break that scan before the test starts. The included nvn_mtl.m remains instrumented.
	clang $(CFLAGS) -fno-sanitize=address -c ../nvn/hle_nvn.c -o build/t_store_hle_noasan.o
	clang $(CFLAGS) -fsanitize=address -fno-omit-frame-pointer -fobjc-arc -o $@ t_store_action.m build/t_store_hle_noasan.o ../../host/crash.c ../../host/hle_bigstack.c t_host_stubs.c $(GFX) $(FW)

build/t_texture_lifecycle: t_texture_lifecycle.m t_host_stubs.c ../nvn/nvn_mtl.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c $(GFX) $(wildcard ../nvn/*.h ../nvn/*.inc ../nvn/include/*.h ../tex/*.h) $(GAME_H)
	@mkdir -p build
	clang $(CFLAGS) -fobjc-arc -o $@ t_texture_lifecycle.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c t_host_stubs.c $(GFX) $(FW)

build/t_hdr_color_synthetic: t_hdr_color_synthetic.m t_host_stubs.c ../nvn/nvn_mtl.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c $(GFX) $(wildcard ../nvn/*.h ../nvn/*.inc ../nvn/include/*.h ../tex/*.h) $(GAME_H)
	@mkdir -p build
	clang $(CFLAGS) -fobjc-arc -o $@ t_hdr_color_synthetic.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c t_host_stubs.c $(GFX) $(FW)

build/t_clear_layers: t_clear_layers.m t_host_stubs.c ../nvn/nvn_mtl.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c $(GFX) $(wildcard ../nvn/*.h ../nvn/*.inc ../nvn/include/*.h ../tex/*.h) $(GAME_H)
	@mkdir -p build
	clang $(CFLAGS) -fobjc-arc -o $@ t_clear_layers.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c t_host_stubs.c $(GFX) $(FW)

build/t_image_attachment_store: t_image_attachment_store.m t_host_stubs.c ../nvn/nvn_mtl.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c $(GFX) $(wildcard ../nvn/*.h ../nvn/*.inc ../nvn/include/*.h ../tex/*.h) $(GAME_H)
	@mkdir -p build
	clang $(CFLAGS) -fobjc-arc -o $@ t_image_attachment_store.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c t_host_stubs.c $(GFX) $(FW)

build/t_cpu_3d_initial: t_cpu_3d_initial.m t_host_stubs.c ../nvn/nvn_mtl.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c $(GFX) $(wildcard ../nvn/*.h ../nvn/*.inc ../nvn/include/*.h ../tex/*.h) $(GAME_H)
	@mkdir -p build
	clang $(CFLAGS) -fobjc-arc -o $@ t_cpu_3d_initial.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c t_host_stubs.c $(GFX) $(FW)

build/t_conditional_pending: t_conditional_pending.m t_host_stubs.c ../nvn/nvn_mtl.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c $(GFX) $(wildcard ../nvn/*.h ../nvn/*.inc ../nvn/include/*.h ../tex/*.h) $(GAME_H)
	@mkdir -p build
	clang $(CFLAGS) -fobjc-arc -o $@ t_conditional_pending.m ../nvn/hle_nvn.c ../../host/crash.c ../../host/hle_bigstack.c t_host_stubs.c $(GFX) $(FW)
