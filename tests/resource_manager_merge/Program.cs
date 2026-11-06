// Runs the actual vendored ResourceManager with self-authored resource registrations.
// No shader decoding, file input, GPU execution, or copied merge implementation.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Ryujinx.Graphics.Shader;
using Ryujinx.Graphics.Shader.IntermediateRepresentation;
using Ryujinx.Graphics.Shader.Translation;

namespace ResourceManagerMergeRegression;

sealed class LiteralAccessor : IGpuAccessor
{
    public int TextureAllocations, ImageAllocations, Registrations;
    private int nextBinding = 100;

    public SetBindingPair CreateTextureBinding(int count, bool buffer)
    {
        TextureAllocations++;
        return new(2, nextBinding++);
    }

    public SetBindingPair CreateImageBinding(int count, bool buffer)
    {
        ImageAllocations++;
        return new(2, nextBinding++);
    }

    public int CreateExtraSet() => -1;
    public void RegisterTexture(int handle, int slot) => Registrations++;
    public ReadOnlySpan<ulong> GetCode(ulong address, int minimumSize) => throw Unexpected();
    public uint ConstantBuffer1Read(int offset) => throw Unexpected();
    public SetBindingPair CreateConstantBufferBinding(int index) => throw Unexpected();
    public SetBindingPair CreateStorageBufferBinding(int index) => throw Unexpected();
    public int QuerySamplerArrayLengthFromPool() => throw Unexpected();
    public int QueryTextureArrayLengthFromBuffer(int slot) => throw Unexpected();
    public int QueryTextureArrayLengthFromPool() => throw Unexpected();
    public SamplerType QuerySamplerType(int handle, int cbufSlot = -1) => throw Unexpected();
    public void Log(string message) => throw Unexpected();
    private static InvalidOperationException Unexpected() => new("Unexpected resource/code query in literal-only fixture");
}

static class Program
{
    private const TextureUsageFlags Scale = TextureUsageFlags.NeedsScaleValue;
    private const TextureUsageFlags Unscaled = Scale | TextureUsageFlags.ResScaleUnsupported;
    private const TextureUsageFlags Written = Unscaled | TextureUsageFlags.ImageStore;
    private const TextureUsageFlags Coherent = Scale | TextureUsageFlags.ImageCoherent;
    private const int Slot = 2;
    private const int Handle = 8;
    private static int checks;
    private static readonly List<object> results = new();
    private static readonly List<string> failures = new();

    private readonly record struct Step(
        Instruction Instruction, SamplerType Type, TextureFlags Flags,
        SamplerType ExpectedType, TextureUsageFlags ExpectedUsage);

    private static Step Sample(SamplerType type, SamplerType expected, TextureUsageFlags usage,
                               TextureFlags flags = TextureFlags.None) =>
        new(Instruction.TextureSample, type, flags, expected, usage);

    private static Step LodQuery(SamplerType type, SamplerType expected, TextureUsageFlags usage) =>
        new(Instruction.Lod, type, TextureFlags.None, expected, usage);

    private static Step Query(SamplerType type, SamplerType expected, TextureUsageFlags usage) =>
        new(Instruction.TextureQuerySize, type, TextureFlags.None, expected, usage);

    private static Step Image(Instruction instruction, SamplerType type, SamplerType expected,
                              TextureUsageFlags usage, TextureFlags flags = TextureFlags.None) =>
        new(instruction, type, flags, expected, usage);

    private static void Check(bool condition, string label)
    {
        checks++;
        if (!condition)
            failures.Add(label);
    }

    private static void DefinitionMatches(
        string label, TextureDefinition definition, TextureDescriptor descriptor,
        SetBindingPair binding, SamplerType expectedType, TextureUsageFlags expectedUsage,
        TextureFormat format, int handle, int arrayLength)
    {
        Check(definition.Type == expectedType, label + ": declaration type");
        Check(descriptor.Type == expectedType, label + ": descriptor type");
        Check(definition.Flags == expectedUsage, label + ": declaration usage union");
        Check(descriptor.Flags == expectedUsage, label + ": descriptor usage union");
        Check(definition.Set == binding.SetIndex && definition.Binding == binding.Binding,
              label + ": declaration binding");
        Check(descriptor.Set == binding.SetIndex && descriptor.Binding == binding.Binding,
              label + ": descriptor binding");
        Check(definition.Format == format && descriptor.Format == format, label + ": format");
        Check(definition.ArrayLength == arrayLength && descriptor.ArrayLength == arrayLength,
              label + ": array length");
        Check(!definition.Separate && !descriptor.Separate, label + ": combined resource");
        Check(descriptor.CbufSlot == Slot && descriptor.HandleIndex == handle, label + ": identity");
    }

    private static void Scalar(string name, bool image, params Step[] steps)
    {
        int before = failures.Count;
        var accessor = new LiteralAccessor();
        var manager = new ResourceManager(ShaderStage.Fragment, accessor);
        TextureFormat format = image ? TextureFormat.R32Uint : TextureFormat.Unknown;
        SetBindingPair firstBinding = default;
        for (int i = 0; i < steps.Length; i++)
        {
            Step step = steps[i];
            string label = name + "/registration-" + (i + 1);
            SetBindingPair binding = manager.GetTextureOrImageBinding(
                step.Instruction, step.Type, format, step.Flags, Slot, Handle);
            if (i == 0)
                firstBinding = binding;
            Check(binding == firstBinding, label + ": original binding retained");
            var definitions = image ? manager.Properties.Images : manager.Properties.Textures;
            TextureDescriptor[] descriptors = image ? manager.GetImageDescriptors() : manager.GetTextureDescriptors();
            Check(definitions.Count == 1 && descriptors.Length == 1, label + ": single resource");
            Check((image ? manager.Properties.Textures.Count : manager.Properties.Images.Count) == 0,
                  label + ": other resource namespace untouched");
            bool found = definitions.TryGetValue(binding, out TextureDefinition definition);
            Check(found, label + ": definition key");
            if (found && descriptors.Length == 1)
                DefinitionMatches(label, definition, descriptors[0], binding, step.ExpectedType,
                                  step.ExpectedUsage, format, Handle, 1);
            Check(accessor.TextureAllocations == (image ? 0 : 1) && accessor.ImageAllocations == (image ? 1 : 0),
                  label + ": exactly one binding allocation");
            Check(accessor.Registrations == i + 1, label + ": every operation registered");
        }
        results.Add(new { name, failures = failures.Count - before });
    }

    private static void SeparateResources(string name, int arrayLength, int secondHandle)
    {
        int before = failures.Count;
        var accessor = new LiteralAccessor();
        var manager = new ResourceManager(ShaderStage.Fragment, accessor);
        SetBindingPair first = manager.GetTextureOrImageBinding(Instruction.TextureSample,
            SamplerType.Texture3D, TextureFormat.Unknown, TextureFlags.None, Slot, Handle, arrayLength);
        SetBindingPair second = manager.GetTextureOrImageBinding(Instruction.TextureQuerySize,
            SamplerType.Texture2D, TextureFormat.Unknown, TextureFlags.None, Slot, secondHandle, arrayLength);
        var definitions = manager.Properties.Textures;
        TextureDescriptor[] descriptors = manager.GetTextureDescriptors(includeArrays: true);
        Check(definitions.Count == 2 && descriptors.Length == 2, name + ": two distinct resources");
        Check(first != second && accessor.TextureAllocations == 2 && accessor.ImageAllocations == 0,
              name + ": separate bindings");
        Check(accessor.Registrations == 2, name + ": both operations registered");
        foreach (var item in new[] {
            (binding: first, type: SamplerType.Texture3D, usage: TextureUsageFlags.None, handle: Handle),
            (binding: second, type: SamplerType.Texture2D, usage: arrayLength > 1 ? Unscaled : Scale, handle: secondHandle),
        })
        {
            bool found = definitions.TryGetValue(item.binding, out TextureDefinition definition);
            TextureDescriptor[] matching = descriptors.Where(d => d.Set == item.binding.SetIndex && d.Binding == item.binding.Binding).ToArray();
            Check(found && matching.Length == 1, name + ": binding lookup");
            if (found && matching.Length == 1)
                DefinitionMatches(name, definition, matching[0], item.binding, item.type,
                                  item.usage, TextureFormat.Unknown, item.handle, arrayLength);
        }
        results.Add(new { name, failures = failures.Count - before });
    }

    private static int Main()
    {
        Scalar("sample3d_then_default2d_query", false,
            Sample(SamplerType.Texture3D, SamplerType.Texture3D, TextureUsageFlags.None),
            Query(SamplerType.Texture2D, SamplerType.Texture3D, Scale));
        Scalar("default2d_query_then_sample3d", false,
            Query(SamplerType.Texture2D, SamplerType.Texture2D, Scale),
            Sample(SamplerType.Texture3D, SamplerType.Texture3D, Scale));
        Scalar("intcoord3d_then_default2d_query", false,
            Sample(SamplerType.Texture3D, SamplerType.Texture3D, Unscaled, TextureFlags.IntCoords),
            Query(SamplerType.Texture2D, SamplerType.Texture3D, Unscaled));
        Scalar("same_type2d_query_then_sample", false,
            Query(SamplerType.Texture2D, SamplerType.Texture2D, Scale),
            Sample(SamplerType.Texture2D, SamplerType.Texture2D, Scale));
        Scalar("accurate3d_repeated", false,
            Sample(SamplerType.Texture3D, SamplerType.Texture3D, TextureUsageFlags.None),
            Sample(SamplerType.Texture3D, SamplerType.Texture3D, TextureUsageFlags.None));
        Scalar("query_only_default2d", false,
            Query(SamplerType.Texture2D, SamplerType.Texture2D, Scale));
        Scalar("query_only_explicit3d", false,
            Query(SamplerType.Texture3D, SamplerType.Texture3D, Unscaled));
        SeparateResources("typed_array_keys_stay_separate", 2, Handle);
        SeparateResources("different_scalar_handles_stay_separate", 1, Handle + 1);

        // Preserve the existing first-accurate-type policy, including conflicting later accurate types.
        Scalar("sample3d_then_sample2d_first_accurate_wins", false,
            Sample(SamplerType.Texture3D, SamplerType.Texture3D, TextureUsageFlags.None),
            Sample(SamplerType.Texture2D, SamplerType.Texture3D, TextureUsageFlags.None));
        Scalar("sample2d_then_sample3d_first_accurate_wins", false,
            Sample(SamplerType.Texture2D, SamplerType.Texture2D, TextureUsageFlags.None),
            Sample(SamplerType.Texture3D, SamplerType.Texture2D, TextureUsageFlags.None));
        Scalar("image_store_then_load_retains_write", true,
            Image(Instruction.ImageStore, SamplerType.Texture2D, SamplerType.Texture2D, Written),
            Image(Instruction.ImageLoad, SamplerType.Texture2D, SamplerType.Texture2D, Written));
        Scalar("image_load_then_store_control", true,
            Image(Instruction.ImageLoad, SamplerType.Texture2D, SamplerType.Texture2D, Scale),
            Image(Instruction.ImageStore, SamplerType.Texture2D, SamplerType.Texture2D, Written));
        Scalar("image_coherent_then_plain_load", true,
            Image(Instruction.ImageLoad, SamplerType.Texture2D, SamplerType.Texture2D, Coherent, TextureFlags.Coherent),
            Image(Instruction.ImageLoad, SamplerType.Texture2D, SamplerType.Texture2D, Coherent));
        Scalar("image3d_then_image2d_first_accurate_wins", true,
            Image(Instruction.ImageLoad, SamplerType.Texture3D, SamplerType.Texture3D, Unscaled),
            Image(Instruction.ImageLoad, SamplerType.Texture2D, SamplerType.Texture3D, Unscaled));
        Scalar("image2d_then_image3d_first_accurate_wins", true,
            Image(Instruction.ImageLoad, SamplerType.Texture2D, SamplerType.Texture2D, Scale),
            Image(Instruction.ImageLoad, SamplerType.Texture3D, SamplerType.Texture2D, Unscaled));

        // Self-authored Lod/Shadow cases; a full sample type outranks Lod shape.
        // The conflicting 2D/3D rows below are policy boundaries, not valid-game claims.
        Scalar("lod2d_then_shadow2d", false,
            LodQuery(SamplerType.Texture2D, SamplerType.Texture2D, TextureUsageFlags.None),
            Sample(SamplerType.Texture2D | SamplerType.Shadow, SamplerType.Texture2D | SamplerType.Shadow, TextureUsageFlags.None));
        Scalar("shadow2d_then_lod2d", false,
            Sample(SamplerType.Texture2D | SamplerType.Shadow, SamplerType.Texture2D | SamplerType.Shadow, TextureUsageFlags.None),
            LodQuery(SamplerType.Texture2D, SamplerType.Texture2D | SamplerType.Shadow, TextureUsageFlags.None));
        Scalar("lod2darray_then_shadow2darray", false,
            LodQuery(SamplerType.Texture2D | SamplerType.Array, SamplerType.Texture2D | SamplerType.Array, TextureUsageFlags.None),
            Sample(SamplerType.Texture2D | SamplerType.Array | SamplerType.Shadow, SamplerType.Texture2D | SamplerType.Array | SamplerType.Shadow, TextureUsageFlags.None));
        Scalar("shadow2darray_then_lod2darray", false,
            Sample(SamplerType.Texture2D | SamplerType.Array | SamplerType.Shadow, SamplerType.Texture2D | SamplerType.Array | SamplerType.Shadow, TextureUsageFlags.None),
            LodQuery(SamplerType.Texture2D | SamplerType.Array, SamplerType.Texture2D | SamplerType.Array | SamplerType.Shadow, TextureUsageFlags.None));
        Scalar("lodcube_then_shadowcube", false,
            LodQuery(SamplerType.TextureCube, SamplerType.TextureCube, TextureUsageFlags.None),
            Sample(SamplerType.TextureCube | SamplerType.Shadow, SamplerType.TextureCube | SamplerType.Shadow, TextureUsageFlags.None));
        Scalar("shadowcube_then_lodcube", false,
            Sample(SamplerType.TextureCube | SamplerType.Shadow, SamplerType.TextureCube | SamplerType.Shadow, TextureUsageFlags.None),
            LodQuery(SamplerType.TextureCube, SamplerType.TextureCube | SamplerType.Shadow, TextureUsageFlags.None));
        Scalar("lod2d_query_then_shadow2d", false,
            LodQuery(SamplerType.Texture2D, SamplerType.Texture2D, TextureUsageFlags.None),
            Query(SamplerType.Texture2D, SamplerType.Texture2D, Scale),
            Sample(SamplerType.Texture2D | SamplerType.Shadow, SamplerType.Texture2D | SamplerType.Shadow, Scale));
        Scalar("query_lod2d_then_shadow2d", false,
            Query(SamplerType.Texture2D, SamplerType.Texture2D, Scale),
            LodQuery(SamplerType.Texture2D, SamplerType.Texture2D, Scale),
            Sample(SamplerType.Texture2D | SamplerType.Shadow, SamplerType.Texture2D | SamplerType.Shadow, Scale));
        Scalar("shadow2d_query_then_lod2d", false,
            Sample(SamplerType.Texture2D | SamplerType.Shadow, SamplerType.Texture2D | SamplerType.Shadow, TextureUsageFlags.None),
            Query(SamplerType.Texture2D, SamplerType.Texture2D | SamplerType.Shadow, Scale),
            LodQuery(SamplerType.Texture2D, SamplerType.Texture2D | SamplerType.Shadow, Scale));
        Scalar("lod2d_shadow2d_then_query", false,
            LodQuery(SamplerType.Texture2D, SamplerType.Texture2D, TextureUsageFlags.None),
            Sample(SamplerType.Texture2D | SamplerType.Shadow, SamplerType.Texture2D | SamplerType.Shadow, TextureUsageFlags.None),
            Query(SamplerType.Texture2D, SamplerType.Texture2D | SamplerType.Shadow, Scale));
        Scalar("lod3d_then_default2d_query", false,
            LodQuery(SamplerType.Texture3D, SamplerType.Texture3D, TextureUsageFlags.None),
            Query(SamplerType.Texture2D, SamplerType.Texture3D, Scale));
        Scalar("default2d_query_then_lod3d", false,
            Query(SamplerType.Texture2D, SamplerType.Texture2D, Scale),
            LodQuery(SamplerType.Texture3D, SamplerType.Texture3D, Scale));
        Scalar("lod3d_then_sample2d_full_type_wins", false,
            LodQuery(SamplerType.Texture3D, SamplerType.Texture3D, TextureUsageFlags.None),
            Sample(SamplerType.Texture2D, SamplerType.Texture2D, TextureUsageFlags.None));
        Scalar("sample2d_then_lod3d_full_type_wins", false,
            Sample(SamplerType.Texture2D, SamplerType.Texture2D, TextureUsageFlags.None),
            LodQuery(SamplerType.Texture3D, SamplerType.Texture2D, TextureUsageFlags.None));
        Scalar("lod2d_then_sample3d_full_type_wins", false,
            LodQuery(SamplerType.Texture2D, SamplerType.Texture2D, TextureUsageFlags.None),
            Sample(SamplerType.Texture3D, SamplerType.Texture3D, TextureUsageFlags.None));
        Scalar("sample3d_then_lod2d_full_type_wins", false,
            Sample(SamplerType.Texture3D, SamplerType.Texture3D, TextureUsageFlags.None),
            LodQuery(SamplerType.Texture2D, SamplerType.Texture3D, TextureUsageFlags.None));
        Scalar("lod3d_query_sample2d_full_type_wins", false,
            LodQuery(SamplerType.Texture3D, SamplerType.Texture3D, TextureUsageFlags.None),
            Query(SamplerType.Texture2D, SamplerType.Texture3D, Scale),
            Sample(SamplerType.Texture2D, SamplerType.Texture2D, Scale));
        Scalar("lod2d_query_sample3d_full_type_wins", false,
            LodQuery(SamplerType.Texture2D, SamplerType.Texture2D, TextureUsageFlags.None),
            Query(SamplerType.Texture2D, SamplerType.Texture2D, Scale),
            Sample(SamplerType.Texture3D, SamplerType.Texture3D, Scale));

        Console.WriteLine(JsonSerializer.Serialize(new {
            fixture = "actual vendored ResourceManager; literal registrations",
            checks, failures = failures.Count, cases = results, failed_assertions = failures,
        }, new JsonSerializerOptions { WriteIndented = true }));
        return failures.Count == 0 ? 0 : 1;
    }
}
