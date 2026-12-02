"""Window-fabric CAN TX component probe; independent SOF-to-CRC checker.

This is deliberately a component test, not a complete CAN controller: it
checks a zero-length classical CAN 2.0A frame through the CRC sequence. It
does not provide an ACK, participate in arbitration or check CAN analog IO.
"""
import os
import cocotb
from cocotb.triggers import RisingEdge, ClockCycles
from cocotb_tests.test_mesh_compiled import DirectPort, run_program
import peers


class CanProbe:
    def __init__(self, bus, dut, name, from_chip, bit):
        self.bus, self.dut, self.pad, self.bit = bus, dut, from_chip, bit
        self.received, self.problems = [], []

    def tasks(self):
        return [self.listen()]

    async def listen(self):
        while True:
            await RisingEdge(self.dut.clk)
            if self.bus.level(self.pad) == 0:
                await self.frame()

    async def frame(self):
        # Synchronize to SOF and sample at each bit midpoint. A 34-bit
        # unstuffed frame (19-bit header plus CRC-15) needs at most 44 bits
        # with equal-bit stuffing; idle bits after the CRC are harmless.
        await ClockCycles(self.dut.clk, self.bit // 2)
        samples = []
        for _ in range(44):
            samples.append(self.bus.level(self.pad))
            await ClockCycles(self.dut.clk, self.bit)
        decoded, last, run, pos = [], None, 0, 0
        while len(decoded) < 34 and pos < len(samples):
            bit = samples[pos]; pos += 1
            decoded.append(bit)
            run = run + 1 if bit == last else 1
            last = bit
            if run == 5:
                if pos >= len(samples) or samples[pos] != 1 - bit:
                    self.problems.append('CAN bit stuffing error')
                    return
                last, run, pos = samples[pos], 1, pos + 1
        if len(decoded) != 34:
            self.problems.append('short CAN frame')
            return
        header, tail = decoded[:19], decoded[19:]
        crc = 0
        for bit in header:
            feedback = bit ^ ((crc >> 14) & 1)
            crc = (crc << 1) & 0x7fff
            if feedback:
                crc ^= 0x4599
        got = sum(bit << (14 - i) for i, bit in enumerate(tail))
        if got != crc:
            self.problems.append(f'CAN CRC-15 mismatch: got {got:#x}, expected {crc:#x}')
            return
        if header[0] != 0 or header[12:] != [0] * 7:
            self.problems.append('not a CAN 2.0A data frame with DLC=0')
            return
        ident = sum(bit << (10 - i) for i, bit in enumerate(header[1:12]))
        self.received.extend([ident >> 8, ident & 0xff])
        # Return to idle before looking for a subsequent SOF.
        for _ in range(3 * self.bit):
            await RisingEdge(self.dut.clk)


@cocotb.test()
async def can_tx_component(dut):
    peers.KINDS['can_probe'] = CanProbe
    failures = await run_program(dut, os.environ['MESH'], DirectPort)
    assert not failures, failures
