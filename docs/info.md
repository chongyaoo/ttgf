<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

This project computes a CRC checksum over an 8-bit data byte, using either of two independent
engines, in either of two selectable widths:

- **CRC-16/CCITT-FALSE** — polynomial `0x1021`, initial value `0xFFFF`, MSB-first, no reflection.
- **CRC-32/MPEG-2** — polynomial `0x04C11DB7`, initial value `0xFFFFFFFF`, MSB-first, no
  reflection, no final XOR. (Note: this is the MPEG-2 variant, not the more common
  bit-reflected "CRC-32" used by Ethernet/zip/PNG.)

Both widths are computed by:

- **Serial engine** — processes 1 bit per clock, 8 clocks per byte. The input byte is loaded
  into a shift register and shifted out MSB-first, with each bit combined into the CRC
  accumulator via the standard shift-and-conditional-XOR update.
- **Parallel engine** — processes a full byte in a single clock, using the same bit-serial
  algorithm unrolled into one combinational block (8 stages chained together).

Each engine maintains four independent accumulators internally — 16-bit and 32-bit, one each for
serial and parallel — all reset to their respective initial values. Which engine you drive, which
width it accumulates in, and which engine/width you read back from are all selected through the
`uio` control pins. The serial engine latches the selected width at the start of each byte, so
switching `WIDTH_SEL` between bytes never corrupts an in-flight accumulator.

Control is entirely through the bidirectional `uio` pins:

| Pin | Direction | Meaning |
|---|---|---|
| `uio_in[0]` | input | `START` — pulse high for exactly one clock to begin processing `ui_in` |
| `uio_in[1]` | input | `ENGINE_SEL` — 0 selects the serial engine, 1 selects the parallel engine |
| `uio_in[2]` | input | `BYTE_SEL[0]` |
| `uio_out[3]` | output | `BUSY` — high while the serial engine is mid-byte; always low for the parallel engine, since it completes in one clock |
| `uio_in[4]` | input | `WIDTH_SEL` — 0 selects CRC-16/CCITT-FALSE, 1 selects CRC-32/MPEG-2 |
| `uio_in[5]` | input | `BYTE_SEL[1]` (only meaningful in CRC-32 mode) |

`BYTE_SEL` addresses which byte of the result appears on `uo_out`:
- In CRC-16 mode, only `BYTE_SEL[0]` matters: 0 reads `CRC[7:0]`, 1 reads `CRC[15:8]`.
- In CRC-32 mode, `{BYTE_SEL[1],BYTE_SEL[0]}` selects one of the four bytes, LSB-first:
  `00`=`CRC[7:0]`, `01`=`CRC[15:8]`, `10`=`CRC[23:16]`, `11`=`CRC[31:24]`.

A `START` pulse received while the serial engine is already busy is dropped, not queued — wait
for `BUSY` to go low before starting the next byte.

## How to test

1. Reset the design (`rst_n` low, then high) — all four CRC accumulators initialize to their
   respective initial values (`0xFFFF` for CRC-16, `0xFFFFFFFF` for CRC-32).
2. Drive `ui_in` with the data byte you want to checksum.
3. Pulse `uio_in[0]` high for one clock with `uio_in[1]` set to your chosen engine (0=serial,
   1=parallel) and `uio_in[4]` set to your chosen width (0=CRC-16, 1=CRC-32).
4. For the serial engine, wait for `uio_out[3]` (`BUSY`) to go low (takes 8 clocks). The
   parallel engine updates in the same clock the start pulse is sampled, so no wait is needed.
5. Repeat steps 2-4 for each additional byte in your message — the CRC accumulates across calls.
   Keep `uio_in[4]` constant for the duration of a message; it only needs to match the width you
   intend to read back in step 6.
6. Read the result back on `uo_out`, keeping `uio_in[1]`/`uio_in[4]` set to the engine/width you
   want to read: for CRC-16, set `uio_in[2]`=0 then 1 to read `CRC[7:0]` then `CRC[15:8]`; for
   CRC-32, step `{uio_in[5],uio_in[2]}` through `00`,`01`,`10`,`11` to read all four bytes,
   LSB-first.

**Known-good test vectors**: feeding the ASCII bytes of `"123456789"` through either engine
should produce a final CRC of `0x29B1` in CRC-16 mode, or `0x0376E6E7` in CRC-32 mode — the
standard check values for CRC-16/CCITT-FALSE and CRC-32/MPEG-2 respectively. Both engines
produce identical results on identical input and width, since they implement the same algorithm;
this is exercised directly in `test/test.py`, including randomized cross-checks between the two
engines (at both widths) against independent reference implementations, and a dedicated test
that switches width mid-stream to confirm the two accumulators stay isolated.

## External hardware

None. This is a pure digital logic peripheral — no PMODs, displays, or other external hardware
are required to use it.
