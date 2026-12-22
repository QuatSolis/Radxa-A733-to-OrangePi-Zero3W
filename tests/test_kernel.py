"""Compare the exact stock BSP input with the patched uImage and reject damaged input."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kernel_patch import check, patch, FIXED, STOCK, POS, PATCH

def reject(data):
    try:
        patch(data)
    except SystemExit:
        return
    raise AssertionError("invalid source accepted")

if __name__ == "__main__":
    stock = Path(sys.argv[1]).read_bytes()
    assert check(stock) == STOCK
    out = patch(stock)
    assert check(out) == FIXED
    assert out[POS:POS + len(PATCH)] == PATCH
    assert out[64:POS] == stock[64:POS]
    assert out[POS + len(PATCH):] == stock[POS + len(PATCH):]
    assert len(out) == len(stock)
    reject(out)
    reject(stock[:-1])
    reject(stock[:-1] + bytes([stock[-1] ^ 1]))
    print("PASS: vendor kernel, instruction range, CRC, exact SHA-256 and negative tests")
