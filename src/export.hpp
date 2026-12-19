#pragma once

// Export macro for the C ABI. The Python loader resolves these symbols by name.
#if defined(_WIN32)
#define DVTRIM_EXPORT extern "C" __declspec(dllexport)
#else
#define DVTRIM_EXPORT extern "C" __attribute__((visibility("default")))
#endif
