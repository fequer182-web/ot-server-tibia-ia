#include <intrin.h>
extern "C" unsigned long long __fastcall XGETBV64(unsigned int index) { return _xgetbv(index); }
extern "C" unsigned long long __fastcall CPUID64(unsigned int function, unsigned int subfunction, unsigned int* output) {
    int values[4]; __cpuidex(values, static_cast<int>(function), static_cast<int>(subfunction));
    for (int i=0;i<4;++i) output[i]=static_cast<unsigned int>(values[i]);
    return 0;
}
