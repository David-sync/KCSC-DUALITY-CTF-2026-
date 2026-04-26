import argparse
import struct
import pefile


def read_order(path):
    with open(path, "r", encoding="utf-8") as f:
        return [int(line.strip()) for line in f if line.strip()]


def qword(data, off):
    return struct.unpack_from("<Q", data, off)[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("exe")
    ap.add_argument("order")
    ap.add_argument("--table-rva", required=True, help="RVA")
    ap.add_argument("--out", default="flattened_stub2.asm")
    args = ap.parse_args()

    pe = pefile.PE(args.exe)

    with open(args.exe, "rb") as f:
        data = f.read()

    table_rva = int(args.table_rva, 16)
    print(f"[+] table_rva = 0x{table_rva:X}")

    table_off = pe.get_offset_from_rva(table_rva)
    print(f"[+] table_off = 0x{table_off:X}")

    order = read_order(args.order)
    print(f"[+] order count = {len(order)}")

    with open(args.out, "w", encoding="utf-8") as out:
        out.write("flattened_stub:\n")
        out.write("    push rbx\n")
        out.write("    push rbp\n")
        out.write("    push rsi\n")
        out.write("    push rdi\n")
        out.write("    push r12\n")
        out.write("    push r13\n")
        out.write("    push r14\n")
        out.write("    push r15\n")
        out.write("    sub rsp, 28h\n\n")

        out.write("    mov r12, rcx\n")
        out.write("    mov r13, rdx\n")
        out.write("    mov r14, r8\n\n")

        for pc, slot in enumerate(order):
            target = qword(data, table_off + slot * 8)

            out.write(f"    ; pc={pc:04d}, slot={slot:04d}\n")
            out.write("    mov rcx, r12\n")
            out.write("    mov rdx, r13\n")
            out.write("    mov r8,  r14\n")
            out.write(f"    mov rax, 0{target:016X}h\n")
            out.write("    call rax\n\n")

        out.write("    add rsp, 28h\n")
        out.write("    pop r15\n")
        out.write("    pop r14\n")
        out.write("    pop r13\n")
        out.write("    pop r12\n")
        out.write("    pop rdi\n")
        out.write("    pop rsi\n")
        out.write("    pop rbp\n")
        out.write("    pop rbx\n")
        out.write("    ret\n")

    print(f"[+] Wrote {args.out}")


if __name__ == "__main__":
    main()