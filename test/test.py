import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles

POLY = 0x1021
INIT = 0xFFFF


def crc16_ref(data, crc=INIT):
    """Bit-at-a-time reference, mirrors the RTL exactly."""
    for byte in data:
        for i in range(7, -1, -1):
            fb = ((crc >> 15) & 1) ^ ((byte >> i) & 1)
            crc = ((crc << 1) & 0xFFFF) ^ (POLY if fb else 0)
    return crc


async def reset(dut):
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 2)


async def read_crc(dut, parallel):
    sel = 0b010 if parallel else 0b000
    dut.uio_in.value = sel                  # uio_in[2]=0 -> low byte
    await ClockCycles(dut.clk, 1)
    lo = int(dut.uo_out.value)
    dut.uio_in.value = sel | 0b100          # uio_in[2]=1 -> high byte
    await ClockCycles(dut.clk, 1)
    hi = int(dut.uo_out.value)
    dut.uio_in.value = sel
    return (hi << 8) | lo


async def feed_parallel(dut, data):
    for byte in data:
        dut.ui_in.value = byte
        dut.uio_in.value = 0b011            # start=1, parallel=1
        await ClockCycles(dut.clk, 1)
        dut.uio_in.value = 0b010            # start=0
        await ClockCycles(dut.clk, 1)


async def feed_serial(dut, data):
    for byte in data:
        dut.ui_in.value = byte
        dut.uio_in.value = 0b001            # start=1, serial
        await ClockCycles(dut.clk, 1)
        dut.uio_in.value = 0b000
        await ClockCycles(dut.clk, 1)
        while int(dut.uio_out.value) & 0b1000:   # wait for busy to clear
            await ClockCycles(dut.clk, 1)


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
    """Both engines must produce identical results on random data."""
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