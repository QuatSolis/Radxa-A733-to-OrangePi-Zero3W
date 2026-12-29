"""Execute the actual R1 Thumb decisions. Only the UART and MR8 controller are stubs.

Run after boot0.py. No device access. This tests input selection and capacity
validation, not the electrical training process or actual addressability.
"""
import struct
import unittest
import unicorn as uc
from unicorn.arm_const import (
    UC_ARM_REG_LR as LR, UC_ARM_REG_R0 as R0, UC_ARM_REG_R1 as R1,
    UC_ARM_REG_R2 as R2, UC_ARM_REG_R4 as R4, UC_ARM_REG_R5 as R5,
    UC_ARM_REG_R6 as R6, UC_ARM_REG_R7 as R7, UC_ARM_REG_SP as SP,
    UC_ARM_REG_PC as PC,
)
import boot0

BASE, PARAM, STACK = 0x47000, 0x90000, 0x9f000
FAIL, PRE_OK, POST_OK = 0x2d62, 0x2d6e, 0x2d64
CODE = (boot0.BASE/'work/r1-memory/boot0-r1.bin').read_bytes()
boot0.validate(CODE, boot0.R1)


def simulate(values, size=0, ranks=2, flags=0x6067, fields=None, success=True):
    cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
    cpu.mem_map(0x40000, 0x60000)
    cpu.mem_write(BASE, CODE)
    words = list(struct.unpack_from('<32I', CODE, 0x674))
    words[6], words[7], words[30] = 0x310a, (size << 16) | (0x1001 if ranks == 2 else 1), flags
    for i, value in (fields or {}).items():
        words[i] = value
    raw = struct.pack('<32I', *words)
    cpu.mem_write(PARAM, raw)
    for reg, value in [(SP, STACK), (R4, PARAM), (R5, size), (R0, int(success))]:
        cpu.reg_write(reg, value)
    reads = []

    def hook(m, addr, length, user):
        off = addr - BASE
        if off in (FAIL, PRE_OK, POST_OK):
            m.emu_stop()
        elif off == 0x7f8:
            ch, cs = m.reg_read(R6), m.reg_read(R7)
            value = values[len(reads)]
            reads.append((ch, cs))
            # None models a timeout. Otherwise supply both decoded and raw fields.
            m.reg_write(R0, 2 if value is None else 0)
            m.reg_write(R1, value or 0)
            m.reg_write(R2, (value or 0) << (8 if ch == 0 else 0))
            m.reg_write(PC, m.reg_read(LR))
        elif off == 0x29f0:
            m.reg_write(PC, m.reg_read(LR))

    cpu.hook_add(uc.UC_HOOK_CODE, hook)
    cpu.emu_start(BASE + (0x2de9 if size else 0x2d95), BASE+len(CODE), count=10000)
    result = cpu.reg_read(PC) - BASE
    boot0.require(result in (FAIL, PRE_OK, POST_OK), 'Unexpected control flow')
    boot0.require(cpu.reg_read(SP) == STACK and cpu.reg_read(R4) == PARAM, 'Stack/register mismatch')
    amended = bytes(cpu.mem_read(PARAM, 128))
    boot0.require(raw[:120] == amended[:120] and raw[124:] == amended[124:], 'Unrelated DRAM parameter changed')
    return result, struct.unpack_from('<I', amended, 120)[0], reads


class TestDecisions(unittest.TestCase):
    both = [(ch, cs) for ch in range(2) for cs in range(2) for _ in range(2)]

    def test_all_unanimous_mr8_values(self):
        for byte in range(256):
            with self.subTest(mr8=byte):
                result = PRE_OK if byte in (0x0c, 0x10) else FAIL
                flags = 0x16067 if byte == 0x0c else 0x6067
                self.assertEqual(simulate([byte]*8), (result, flags, self.both))

    def test_mismatch_or_timeout(self):
        for i in range(8):
            for value in (0x10, None):
                v = [0x0c]*8
                v[i] = value
                expected = self.both if value is not None else self.both[:i+1]
                self.assertEqual(simulate(v), (FAIL, 0x6067, expected))
                self.assertEqual(simulate(v, 3072, flags=0x16067), (FAIL, 0x16067, expected))

    def test_postcheck(self):
        for code in (12, 16):
            for size in (3072, 4096):
                for flags in (0x6067, 0x16067):
                    accepted = (code, size, flags) in [(12, 3072, 0x16067), (16, 4096, 0x6067)]
                    self.assertEqual(simulate([code]*8, size, flags=flags),
                                     (POST_OK if accepted else FAIL, flags, self.both))

    def test_non_candidates(self):
        for values in ({1:9}, {0:2040}, {6:0x311a}, {7:1}, {30:0x6027}):
            self.assertEqual(simulate([], fields=values), (PRE_OK, values.get(30, 0x6067), []))
        self.assertEqual(simulate([], success=False), (FAIL, 0x6067, []))
        for size, geometry in [(2048, 0x30fa), (4096, 0x311a), (8192, 0x311a)]:
            self.assertEqual(simulate([], size, fields={6:geometry}), (POST_OK, 0x6067, []))

    def test_one_gib_diagnostic_only(self):
        for count in (1, 2):
            order = [item for item in self.both if item[1] < count]
            fields = {6:0x30fa if count==1 else 0x30ea}
            self.assertEqual(simulate([8]*8, 1024, count, fields=fields), (POST_OK, 0x6067, order))
            self.assertEqual(simulate([None], 1024, count, fields=fields), (POST_OK, 0x6067, order[:1]))


if __name__ == '__main__':
    unittest.main()
