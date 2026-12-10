import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles

POLY16 = 0x1021
INIT16 = 0xFFFF
POLY32 = 0x04C11DB7
INIT32 = 0xFFFFFFFF


def crc16_ref(data, crc=INIT16):
    """Bit-at-a-time reference, mirrors the RTL exactly."""
    for byte in data:
        for i in range(7, -1, -1):
            fb = ((crc >> 15) & 1) ^ ((byte >> i) & 1)
            crc = ((crc << 1) & 0xFFFF) ^ (POLY16 if fb else 0)
    return crc


def crc32_ref(data, crc=INIT32):
    """Bit-at-a-time reference for CRC-32/MPEG-2 (non-reflected, no final XOR),
    mirrors the RTL exactly. NOT the same as the reflected "CRC-32" used by
    Ethernet/zip/PNG."""
    for byte in data:
        for i in range(7, -1, -1):
            fb = ((crc >> 31) & 1) ^ ((byte >> i) & 1)
            crc = ((crc << 1) & 0xFFFFFFFF) ^ (POLY32 if fb else 0)
    return crc


async def reset(dut):
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)


async def read_crc(dut, parallel, width32=False):
    base = (0b00010 if parallel else 0b00000) | (0b10000 if width32 else 0b00000)
    nbytes = 4 if width32 else 2
    value = 0
    for byte_idx in range(nbytes):
        sel = base | ((byte_idx & 0b1) << 2) | (((byte_idx >> 1) & 0b1) << 5)
        dut.uio_in.value = sel
        await ClockCycles(dut.clk, 1)
        value |= int(dut.uo_out.value) << (8 * byte_idx)
    dut.uio_in.value = base
    return value


async def feed_parallel(dut, data, width32=False):
    w = 0b10000 if width32 else 0b00000
    for byte in data:
        dut.ui_in.value = byte
        dut.uio_in.value = 0b00011 | w       # start=1, parallel=1
        await ClockCycles(dut.clk, 1)
        dut.uio_in.value = 0b00010 | w       # start=0
        await ClockCycles(dut.clk, 1)


async def feed_serial(dut, data, width32=False):
    w = 0b10000 if width32 else 0b00000
    for byte in data:
        dut.ui_in.value = byte
        dut.uio_in.value = 0b00001 | w       # start=1, serial
        await ClockCycles(dut.clk, 1)
        dut.uio_in.value = 0b00000 | w
        await ClockCycles(dut.clk, 1)
        while int(dut.uio_out.value) & 0b1000:   # wait for busy to clear
            await ClockCycles(dut.clk, 1)


# ---------------------------------------------------------------------------
# CRC-16/CCITT-FALSE
# ---------------------------------------------------------------------------

@cocotb.test()
async def test_parallel(dut):
    cocotb.start_soon(Clock(dut.clk, 40, unit="ns").start())
    await reset(dut)

    msg = b"123456789"
    await feed_parallel(dut, msg)
    got = await read_crc(dut, parallel=True)

    dut._log.info(f"parallel: got 0x{got:04X}, expected 0x29B1")
    assert got == 0x29B1, f"parallel CRC wrong: 0x{got:04X}"


@cocotb.test()
async def test_serial(dut):
    cocotb.start_soon(Clock(dut.clk, 40, unit="ns").start())
    await reset(dut)

    msg = b"123456789"
    await feed_serial(dut, msg)
    got = await read_crc(dut, parallel=False)

    dut._log.info(f"serial: got 0x{got:04X}, expected 0x29B1")
    assert got == 0x29B1, f"serial CRC wrong: 0x{got:04X}"


@cocotb.test()
async def test_engines_agree(dut):
    """Both CRC-16 engines must produce identical results on random data."""
    import random
    random.seed(0)
    cocotb.start_soon(Clock(dut.clk, 40, unit="ns").start())

    for trial in range(5):
        msg = bytes(random.randrange(256) for _ in range(8))
        expected = crc16_ref(msg)

        await reset(dut)
        await feed_parallel(dut, msg)
        p = await read_crc(dut, parallel=True)

        await reset(dut)
        await feed_serial(dut, msg)
        s = await read_crc(dut, parallel=False)

        dut._log.info(f"trial {trial}: par=0x{p:04X} ser=0x{s:04X} ref=0x{expected:04X}")
        assert p == expected, f"parallel mismatch on {msg.hex()}"
        assert s == expected, f"serial mismatch on {msg.hex()}"


# ---------------------------------------------------------------------------
# CRC-32/MPEG-2
# ---------------------------------------------------------------------------

@cocotb.test()
async def test_parallel_crc32(dut):
    cocotb.start_soon(Clock(dut.clk, 40, unit="ns").start())
    await reset(dut)

    msg = b"123456789"
    await feed_parallel(dut, msg, width32=True)
    got = await read_crc(dut, parallel=True, width32=True)

    dut._log.info(f"parallel CRC-32: got 0x{got:08X}, expected 0x0376E6E7")
    assert got == 0x0376E6E7, f"parallel CRC-32 wrong: 0x{got:08X}"


@cocotb.test()
async def test_serial_crc32(dut):
    cocotb.start_soon(Clock(dut.clk, 40, unit="ns").start())
    await reset(dut)

    msg = b"123456789"
    await feed_serial(dut, msg, width32=True)
    got = await read_crc(dut, parallel=False, width32=True)

    dut._log.info(f"serial CRC-32: got 0x{got:08X}, expected 0x0376E6E7")
    assert got == 0x0376E6E7, f"serial CRC-32 wrong: 0x{got:08X}"


@cocotb.test()
async def test_engines_agree_crc32(dut):
    """Both CRC-32 engines must produce identical results on random data, matching
    an independent reference implementation."""
    import random
    random.seed(1)
    cocotb.start_soon(Clock(dut.clk, 40, unit="ns").start())

    for trial in range(5):
        msg = bytes(random.randrange(256) for _ in range(8))
        expected = crc32_ref(msg)

        await reset(dut)
        await feed_parallel(dut, msg, width32=True)
        p = await read_crc(dut, parallel=True, width32=True)

        await reset(dut)
        await feed_serial(dut, msg, width32=True)
        s = await read_crc(dut, parallel=False, width32=True)

        dut._log.info(f"CRC32 trial {trial}: par=0x{p:08X} ser=0x{s:08X} ref=0x{expected:08X}")
        assert p == expected, f"parallel CRC-32 mismatch on {msg.hex()}"
        assert s == expected, f"serial CRC-32 mismatch on {msg.hex()}"


@cocotb.test()
async def test_width_isolation(dut):
    """Feeding a CRC-16 byte then a CRC-32 byte (serial engine) must not corrupt
    either accumulator -- regression test for the width_s latch in the RTL, which
    exists specifically to stop a width change mid-byte from writing into the
    wrong accumulator."""
    cocotb.start_soon(Clock(dut.clk, 40, unit="ns").start())
    await reset(dut)

    await feed_serial(dut, b"A", width32=False)
    await feed_serial(dut, b"B", width32=True)

    got16 = await read_crc(dut, parallel=False, width32=False)
    got32 = await read_crc(dut, parallel=False, width32=True)

    expected16 = crc16_ref(b"A")
    expected32 = crc32_ref(b"B")

    assert got16 == expected16, f"CRC-16 accumulator corrupted: got 0x{got16:04X}, expected 0x{expected16:04X}"
    assert got32 == expected32, f"CRC-32 accumulator corrupted: got 0x{got32:08X}, expected 0x{expected32:08X}"
