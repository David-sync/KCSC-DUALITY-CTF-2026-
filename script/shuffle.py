import ctypes

# Load msvcrt de dung rand() chuẩn Windows
try:
    msvcrt = ctypes.cdll.msvcrt
except OSError:
    raise OSError("Phai chay tren Windows de mo phong chinh xac msvcrt.dll")

def simulate_full_process():
    # --- BUOC 1: Khoi tao mang (Ham sub_7FF63704CF00) ---
    # 0xB0F = 2831 phan tu
    size = 2831  
    
    # Tao mang: dword_array[i] = i
    dword_array = [i for i in range(size)]
    
    # Seed so ngau nhien
    msvcrt.srand(0x539)
    print("[+] Da khoi tao mang va seed srand(0x539)")

    # --- BUOC 2: Xao tron mang (Ham sub_7FF63704CEB0) ---
    v0 = 2830
    print("[+] Dang thuc hien Fisher-Yates Shuffle...")
    
    while v0 > 0:
        # v1 = rand() % (v0 + 1)
        v1 = msvcrt.rand() % (v0 + 1)
        
        # Swap dword_array[v0] va dword_array[v1]
        v2 = dword_array[v0]
        result = dword_array[v1]
        
        dword_array[v0] = result
        dword_array[v1] = v2
        
        v0 -= 1
        
    print("[+] Xao tron hoan tat.")
    return dword_array

if __name__ == "__main__":
    shuffled_data = simulate_full_process()
    
    print("\n10 phan tu dau tien sau khi xao tron:")
    for i in range(10):
        print(f"Index {i}: {shuffled_data[i]}")

    # Ghi ra file de tiep tuc phan tich (tranh loi hien thi terminal)
    with open("shuffled_output.txt", "w") as f:
        for val in shuffled_data:
            f.write(f"{val}\n")
    print("\n[+] Da luu toan bo mang vao file: shuffled_output.txt")