using System;

namespace Ryujinx.Common
{
    // Test-only dependency for the unused GLSL helper loader. The metadata
    // regression must never read a shader resource or run this code path.
    static class EmbeddedResources
    {
        public static string ReadAllText(string filename)
        {
            throw new InvalidOperationException(
                "GLSL resource loading is outside the ResourceManager metadata regression.");
        }
    }
}
