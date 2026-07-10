"""
Multiplicador de CP - FF13-2 (Steam)

Fica de olho no CP de Serah e Noel na memoria do jogo. Quando detecta que o
valor subiu e depois estabilizou (animacao pos-batalha terminou), aplica o
multiplicador sobre o ganho daquela batalha, escrevendo o valor final UMA
VEZ SO por personagem. Nao toca no codigo do jogo -- sem risco de travar.

Caminho de ponteiro (validado via pointer scan, estavel entre restarts):
    base  = [ffxiii2img.exe + 0x04D5B798]      (jogo 32-bit, ponteiro de 4 bytes)
    Serah = base + 0xCA8
    Noel  = base + 0xCA8 - 0x2FE8

Uso: abre o jogo, depois roda  `python cp_multiplier.py`
     (como administrador se der erro de acesso)
"""

import ctypes
import ctypes.wintypes as wintypes
import time

PROCESS_NAME = "ffxiii2img.exe"

BASE_OFFSET = 0x04D5B798
CHARACTERS = {
    "Serah": 0xCA8,
    "Noel": 0xCA8 - 0x2FE8,
}

CP_MULTIPLIER = 3        # multiplicador desejado
POLL_INTERVAL = 0.05     # segundos entre leituras
STABLE_TICKS = 12        # leituras iguais seguidas p/ considerar animacao encerrada (~0.6s)

# VM_READ | VM_WRITE | VM_OPERATION | QUERY_INFORMATION
PROCESS_ACCESS = 0x0010 | 0x0020 | 0x0008 | 0x0400
TH32CS_SNAPPROCESS = 0x00000002
TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010

kernel32 = ctypes.windll.kernel32


class PROCESSENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_char * 260),
    ]


class MODULEENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("th32ModuleID", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("GlblcntUsage", wintypes.DWORD),
        ("ProccntUsage", wintypes.DWORD),
        ("modBaseAddr", ctypes.POINTER(ctypes.c_byte)),
        ("modBaseSize", wintypes.DWORD),
        ("hModule", wintypes.HMODULE),
        ("szModule", ctypes.c_char * 256),
        ("szExePath", ctypes.c_char * 260),
    ]


def get_pid(process_name):
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    entry = PROCESSENTRY32()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32)
    pid = None
    if kernel32.Process32First(snapshot, ctypes.byref(entry)):
        while True:
            if entry.szExeFile.decode(errors="ignore").lower() == process_name.lower():
                pid = entry.th32ProcessID
                break
            if not kernel32.Process32Next(snapshot, ctypes.byref(entry)):
                break
    kernel32.CloseHandle(snapshot)
    return pid


def get_module_base(pid, module_name):
    snapshot = kernel32.CreateToolhelp32Snapshot(
        TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid
    )
    entry = MODULEENTRY32()
    entry.dwSize = ctypes.sizeof(MODULEENTRY32)
    base = None
    if kernel32.Module32First(snapshot, ctypes.byref(entry)):
        while True:
            if entry.szModule.decode(errors="ignore").lower() == module_name.lower():
                base = ctypes.cast(entry.modBaseAddr, ctypes.c_void_p).value
                break
            if not kernel32.Module32Next(snapshot, ctypes.byref(entry)):
                break
    kernel32.CloseHandle(snapshot)
    return base


def read_u32(handle, address):
    buf = ctypes.c_uint32()
    ok = kernel32.ReadProcessMemory(
        handle, ctypes.c_void_p(address), ctypes.byref(buf), 4, None
    )
    return buf.value if ok else None


def write_u32(handle, address, value):
    buf = ctypes.c_uint32(value)
    kernel32.WriteProcessMemory(
        handle, ctypes.c_void_p(address), ctypes.byref(buf), 4, None
    )


class CpTracker:
    """Acompanha o CP de um personagem e aplica o multiplicador quando o
    ganho pos-batalha estabiliza."""

    def __init__(self, name, offset):
        self.name = name
        self.offset = offset
        self.baseline = None
        self.last_value = None
        self.stable_count = 0
        self.rising = False
        # extra escrito na ultima batalha; o jogo re-soma esse valor no
        # ganho da batalha seguinte (sync interno atrasado), entao ele
        # precisa ser descontado do proximo ganho observado
        self.extra_written = 0

    def tick(self, handle, base_ptr):
        addr = base_ptr + self.offset
        current = read_u32(handle, addr)
        if current is None:
            return

        if self.baseline is None:
            self.baseline = current
            self.last_value = current
            print(f"[{self.name}] CP inicial: {current}")
            return

        if current == self.last_value:
            self.stable_count += 1
        else:
            self.stable_count = 0
            if current > self.last_value:
                self.rising = True

        self.last_value = current

        if self.rising and self.stable_count == STABLE_TICKS:
            observed = current - self.baseline
            if observed > 0:
                # desconta o extra da batalha anterior que o jogo re-somou;
                # se o resultado nao fizer sentido (jogo nao re-somou nada),
                # usa o ganho observado direto
                real = observed - self.extra_written
                if real <= 0:
                    real = observed
                extra = real * (CP_MULTIPLIER - 1)
                new_value = self.baseline + real * CP_MULTIPLIER
                write_u32(handle, addr, new_value)
                print(
                    f"[{self.name}] ganhou {real} CP (bruto: {observed}) "
                    f"-> {CP_MULTIPLIER}x = {real * CP_MULTIPLIER} (total: {new_value})"
                )
                self.extra_written = extra
                self.baseline = new_value
                self.last_value = new_value
            self.rising = False

        # CP caiu (gasto no Crystarium): so realinha a referencia
        if current < self.baseline:
            self.baseline = current


def main():
    pid = get_pid(PROCESS_NAME)
    if not pid:
        print(f"Processo {PROCESS_NAME} nao encontrado. Abre o jogo primeiro.")
        return

    handle = kernel32.OpenProcess(PROCESS_ACCESS, False, pid)
    if not handle:
        print("Falha ao abrir processo. Tenta rodar como administrador.")
        return

    exe_base = get_module_base(pid, PROCESS_NAME)
    if not exe_base:
        print("Falha ao achar base do exe.")
        return

    print(f"Attach OK. PID={pid} base={hex(exe_base)}")
    print(f"Multiplicador: {CP_MULTIPLIER}x | personagens: {', '.join(CHARACTERS)}")
    print("Monitorando... (Ctrl+C para sair)")

    trackers = [CpTracker(name, off) for name, off in CHARACTERS.items()]

    while True:
        time.sleep(POLL_INTERVAL)
        base_ptr = read_u32(handle, exe_base + BASE_OFFSET)
        if not base_ptr:
            continue
        for tracker in trackers:
            tracker.tick(handle, base_ptr)


if __name__ == "__main__":
    main()
