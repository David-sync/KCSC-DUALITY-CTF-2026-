import argparse
import re
import struct
import pefile
import os

SECTION_NAME = b".flat\x00\x00\x00"

def align(x, a):
    return (x + a - 1) & ~(a - 1)

def parse_targets_from_asm(path):
    targets = []

    pat = re.compile(r"mov\s+rax,\s*0*([0-9A-Fa-f]+)h")

    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = pat.search(line)
            if m:
                targets.append(int(m.group(1), 16))

    return targets

def add_section(data, pe, name, raw_bytes):
    file_align = pe.OPTIONAL_HEADER.FileAlignment
    sect_align = pe.OPTIONAL_HEADER.SectionAlignment

    last = pe.sections[-1]

    new_rva = align(
        last.VirtualAddress + max(last.Misc_VirtualSize, last.SizeOfRawData),
        sect_align
    )

    new_raw_ptr = align(len(data), file_align)
    new_raw_size = align(len(raw_bytes), file_align)

    # pad file tới raw ptr mới
    if len(data) < new_raw_ptr:
        data += b"\x00" * (new_raw_ptr - len(data))

    section_data = raw_bytes + b"\x00" * (new_raw_size - len(raw_bytes))
    data += section_data

    # vị trí section header mới
    e_lfanew = pe.DOS_HEADER.e_lfanew
    num_sections = pe.FILE_HEADER.NumberOfSections

    file_header_off = e_lfanew + 4
    opt_header_off = file_header_off + 20
    section_table_off = opt_header_off + pe.FILE_HEADER.SizeOfOptionalHeader
    new_section_header_off = section_table_off + num_sections * 40

    first_section_raw = min(s.PointerToRawData for s in pe.sections)

    if new_section_header_off + 40 > first_section_raw:
        raise RuntimeError("Không đủ chỗ thêm section header. Dùng CFF Explorer/PE-Bear add section trước rồi patch sau.")

    characteristics = 0x60000020
    # IMAGE_SCN_CNT_CODE | IMAGE_SCN_MEM_EXECUTE | IMAGE_SCN_MEM_READ

    header = struct.pack(
        "<8sIIIIIIHHI",
        name,
        len(raw_bytes),       # VirtualSize
        new_rva,              # VirtualAddress
        new_raw_size,         # SizeOfRawData
        new_raw_ptr,          # PointerToRawData
        0, 0,                 # reloc/line ptr
        0, 0,                 # reloc/line count
        characteristics
    )

    data[new_section_header_off:new_section_header_off + 40] = header

    # update NumberOfSections
    number_sections_off = file_header_off + 2
    struct.pack_into("<H", data, number_sections_off, num_sections + 1)

    # update SizeOfImage
    new_size_image = align(new_rva + len(raw_bytes), sect_align)
    size_image_off = pe.OPTIONAL_HEADER.get_field_absolute_offset("SizeOfImage")
    struct.pack_into("<I", data, size_image_off, new_size_image)

    return data, new_rva, new_raw_ptr

def build_flat_stub(target_vas, image_base, stub_rva):
    code = bytearray()

    # prologue
    code += b"\x53"              # push rbx
    code += b"\x55"              # push rbp
    code += b"\x56"              # push rsi
    code += b"\x57"              # push rdi
    code += b"\x41\x54"          # push r12
    code += b"\x41\x55"          # push r13
    code += b"\x41\x56"          # push r14
    code += b"\x41\x57"          # push r15
    code += b"\x48\x83\xEC\x28"  # sub rsp, 28h

    # save argc/argv/envp
    code += b"\x49\x89\xCC"      # mov r12, rcx
    code += b"\x49\x89\xD5"      # mov r13, rdx
    code += b"\x4D\x89\xC6"      # mov r14, r8

    for i, target_va in enumerate(target_vas):
        target_rva = target_va - image_base

        # mov rcx, r12
        code += b"\x4C\x89\xE1"

        # mov rdx, r13
        code += b"\x4C\x89\xEA"

        # mov r8, r14
        code += b"\x4D\x89\xF0"

        # call rel32
        call_rva = stub_rva + len(code)
        next_rva = call_rva + 5
        disp = target_rva - next_rva

        if not -(2**31) <= disp < 2**31:
            raise RuntimeError(f"call rel32 out of range at target {target_va:X}")

        code += b"\xE8" + struct.pack("<i", disp)

    # epilogue
    code += b"\x48\x83\xC4\x28"  # add rsp, 28h
    code += b"\x41\x5F"          # pop r15
    code += b"\x41\x5E"          # pop r14
    code += b"\x41\x5D"          # pop r13
    code += b"\x41\x5C"          # pop r12
    code += b"\x5F"              # pop rdi
    code += b"\x5E"              # pop rsi
    code += b"\x5D"              # pop rbp
    code += b"\x5B"              # pop rbx
    code += b"\xC3"              # ret

    return bytes(code)

def build_main_patch(main_rva, stub_rva, patch_size):
    code = bytearray()

    # sub rsp, 28h
    code += b"\x48\x83\xEC\x28"

    # call stub
    call_rva = main_rva + len(code)
    next_rva = call_rva + 5
    disp = stub_rva - next_rva
    code += b"\xE8" + struct.pack("<i", disp)

    # add rsp, 28h
    code += b"\x48\x83\xC4\x28"

    # xor eax, eax
    code += b"\x31\xC0"

    # ret
    code += b"\xC3"

    if len(code) > patch_size:
        raise RuntimeError(f"Patch size quá nhỏ: cần {len(code)} bytes")

    code += b"\x90" * (patch_size - len(code))
    return bytes(code)

def calc_new_section_rva(pe):
    sect_align = pe.OPTIONAL_HEADER.SectionAlignment
    last = pe.sections[-1]

    return align(
        last.VirtualAddress + max(last.Misc_VirtualSize, last.SizeOfRawData),
        sect_align
    )

def unique_output_path(path):
    path = os.path.abspath(path)
    base, ext = os.path.splitext(path)

    candidate = path
    n = 1

    while os.path.exists(candidate):
        candidate = f"{base}_{n}{ext}"
        n += 1

    return candidate

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("exe")
    ap.add_argument("asm")
    ap.add_argument("--main-rva", required=True, help="RVA của main, ví dụ 0xCFE0")
    ap.add_argument("--out", default="flat_patched.exe")
    ap.add_argument("--patch-size", default="32")
    args = ap.parse_args()

    main_rva = int(args.main_rva, 16)
    patch_size = int(args.patch_size, 0)

    # Đọc file gốc, KHÔNG copy sang output trước
    with open(args.exe, "rb") as f:
        data = bytearray(f.read())

    pe = pefile.PE(data=bytes(data))
    image_base = pe.OPTIONAL_HEADER.ImageBase

    targets = parse_targets_from_asm(args.asm)

    if not targets:
        raise RuntimeError("Không parse được target nào từ asm.")

    print(f"[+] Parsed {len(targets)} targets")
    print(f"[+] ImageBase = 0x{image_base:X}")

    # Tính RVA section mới trước
    stub_rva_expected = calc_new_section_rva(pe)

    # Build stub thật luôn, không dùng dummy section nữa
    stub = build_flat_stub(targets, image_base, stub_rva_expected)

    # Add section .flat chứa stub
    data, stub_rva, stub_raw = add_section(data, pe, SECTION_NAME, stub)

    if stub_rva != stub_rva_expected:
        raise RuntimeError(
            f"Stub RVA mismatch: expected 0x{stub_rva_expected:X}, got 0x{stub_rva:X}"
        )

    # Reload PE từ data đã thêm section
    pe2 = pefile.PE(data=bytes(data))

    main_off = pe2.get_offset_from_rva(main_rva)

    patch = build_main_patch(main_rva, stub_rva, patch_size)
    data[main_off:main_off + len(patch)] = patch

    # Tự đổi tên nếu output đã tồn tại, tránh remove/replace file đang bị lock
    out_path = unique_output_path(args.out)
    tmp_path = out_path + ".tmp"

    print(f"[+] Writing temp: {tmp_path!r}")
    print(f"[+] Final output: {out_path!r}")

    with open(tmp_path, "wb") as f:
        f.write(data)

    os.replace(tmp_path, out_path)

    print(f"[+] Stub RVA  = 0x{stub_rva:X}")
    print(f"[+] Stub RAW  = 0x{stub_raw:X}")
    print(f"[+] Main RVA  = 0x{main_rva:X}")
    print(f"[+] Main RAW  = 0x{main_off:X}")
    print(f"[+] Stub size = 0x{len(stub):X} bytes")
    print(f"[+] Wrote {out_path}")

if __name__ == "__main__":
    main()