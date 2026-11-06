# Ryujinx shader translator (vendored subset)

Three projects from Ryujinx 1.3.2, with the local corrections noted below: `Ryujinx.Graphics.Shader`, `Ryujinx.Common` and `Spv.Generator`.
The shader translation tool in `dm/gfx/tools/dmsh_xlate` references them to translate the original Switch shaders to SPIR-V.
License: MIT, see `LICENSE.txt`. Upstream: <https://github.com/Ryubing>.

Ryujinx 1.3.2 的三个项目，包含下述本地修正：`Ryujinx.Graphics.Shader`、`Ryujinx.Common`、`Spv.Generator`。
`dm/gfx/tools/dmsh_xlate` 的着色器翻译工具引用它们，把 Switch 原版着色器翻译成 SPIR-V。许可证 MIT，见 `LICENSE.txt`。

## Local corrections

`Translation/ResourceManager.cs` publishes the merged resource metadata to both
the resource dictionary and `ShaderProperties`, preserving the existing binding,
first-accurate-type preference and usage-flag union. This is an independent local
correctness fix, not an imported upstream change. The MIT license is unchanged.
See [the literal-only regression](../../tests/resource_manager_merge/) and
[the technical note](../../games/splatoon3/notes/TEXTURE_METADATA_MERGE.md).

本地修正让资源字典和着色器声明使用同一份合并后的元数据，保留既有绑定、
首个准确类型优先及标志累积策略。这不是从上游导入的补丁；MIT 许可证不变。

LOD instructions also retain their known texture shape against guessed query types.
A later sample can still supply its full type, including Shadow; LOD shape does
not change the existing definition of fully accurate type information.

LOD 指令提供的纹理形状也会保留，不被查询的默认类型覆盖；后续采样仍可补充
Shadow 等完整类型信息。LOD 形状信息不改变既有的完整类型可信度判断。
