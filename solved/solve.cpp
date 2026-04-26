#include <windows.h>
#include <cstdint>
#include <cstdio>
#include <cstring>

using u8  = uint8_t;
using u32 = uint32_t;

struct USTRING {
    DWORD Length;
    DWORD MaximumLength;
    void* Buffer;
};

using FnSF001 = LONG (WINAPI *)(const BYTE*, const BYTE*, BYTE*);
using FnSF002 = LONG (WINAPI *)(const BYTE*, const BYTE*, BYTE*);
using FnSF032 = LONG (WINAPI *)(USTRING*, USTRING*);

static u8 KEY[8]    = {0x31, 0xC0, 0x40, 0x41, 0x42, 0x43, 0x44, 0xC3};
static u8 TARGET[8] = {0x5F, 0x08, 0x6B, 0x01, 0x0C, 0xFD, 0xDD, 0x6F};

static FnSF001 SystemFunction001_;
static FnSF002 SystemFunction002_;
static FnSF032 SystemFunction032_;

static u32 rd32(const u8* p) {
    u32 v;
    memcpy(&v, p, 4);
    return v;
}

static void wr32(u8* p, u32 v) {
    memcpy(p, &v, 4);
}

static void print_hex(const char* name, const u8 x[8]) {
    printf("%s: ", name);
    for (int i = 0; i < 8; i++) printf("%02X ", x[i]);
    puts("");
}

static bool load_api() {
    HMODULE cryptbase = LoadLibraryA("cryptbase.dll");
    HMODULE cryptsp   = LoadLibraryA("cryptsp.dll");
    HMODULE advapi32  = LoadLibraryA("advapi32.dll");

    if (!cryptbase) return false;

    SystemFunction001_ = (FnSF001)GetProcAddress(cryptbase, "SystemFunction001");
    SystemFunction002_ = (FnSF002)GetProcAddress(cryptbase, "SystemFunction002");

    if (cryptsp)
        SystemFunction032_ = (FnSF032)GetProcAddress(cryptsp, "SystemFunction032");

    if (!SystemFunction032_ && advapi32)
        SystemFunction032_ = (FnSF032)GetProcAddress(advapi32, "SystemFunction032");

    return SystemFunction001_ && SystemFunction002_ && SystemFunction032_;
}

static void rc4(u8 x[8]) {
    USTRING data = {8, 8, x};
    USTRING key  = {8, 8, KEY};

    if (SystemFunction032_(&data, &key) != 0) {
        puts("SystemFunction032 failed");
        ExitProcess(1);
    }
}

static void sf001(u8 x[8]) {
    u8 out[8];

    if (SystemFunction001_(x, KEY, out) != 0) {
        puts("SystemFunction001 failed");
        ExitProcess(1);
    }

    memcpy(x, out, 8);
}

static void sf002(u8 x[8]) {
    u8 out[8];

    if (SystemFunction002_(x, KEY, out) != 0) {
        puts("SystemFunction002 failed");
        ExitProcess(1);
    }

    memcpy(x, out, 8);
}

static u32 F(u32 x, u32 sum, u32 k0, u32 k1) {
    return (sum + x) ^ (k1 + (x >> 5)) ^ (k0 + (x << 4));
}

static void tea_enc(u8 x[8]) {
    u32 v0 = rd32(x);
    u32 v1 = rd32(x + 4);
    u32 k0 = rd32(KEY);
    u32 k1 = rd32(KEY + 4);

    u32 sum = 0;
    for (int i = 0; i < 32; i++) {
        sum += 0x9E3779B9;
        v0 += F(v1, sum, k0, k1);
        v1 += F(v0, sum, k0, k1);
    }

    wr32(x, v0);
    wr32(x + 4, v1);
}

static void tea_dec(u8 x[8]) {
    u32 v0 = rd32(x);
    u32 v1 = rd32(x + 4);
    u32 k0 = rd32(KEY);
    u32 k1 = rd32(KEY + 4);

    u32 sum = 0x9E3779B9 * 32;
    for (int i = 0; i < 32; i++) {
        v1 -= F(v0, sum, k0, k1);
        v0 -= F(v1, sum, k0, k1);
        sum -= 0x9E3779B9;
    }

    wr32(x, v0);
    wr32(x + 4, v1);
}

static void forward(u8 x[8]) {
    rc4(x);
    sf002(x);
    rc4(x);
    tea_enc(x);
    sf002(x);
    sf002(x);
    sf002(x);
    rc4(x);
    tea_enc(x);
}

static void inverse(u8 x[8]) {
    tea_dec(x);
    rc4(x);

    sf001(x);
    sf001(x);
    sf001(x);

    tea_dec(x);
    rc4(x);
    sf001(x);
    rc4(x);
}

int main() {
    if (!load_api()) {
        puts("Load API failed");
        return 1;
    }

    u8 password[8];
    memcpy(password, TARGET, 8);

    inverse(password);

    print_hex("[+] password hex", password);

    char ascii[9];
    memcpy(ascii, password, 8);
    ascii[8] = 0;
    printf("[+] password ascii: %s\n", ascii);


    u8 check[8];
    memcpy(check, password, 8);
    forward(check);

    if (memcmp(check, TARGET, 8) == 0)
        puts("Correct");
    else
        puts("Wrong");

    return 0;
}