"""Decode a sampled Qi differential-biphase envelope independently of RTL."""
import os
import cocotb
from cocotb.triggers import RisingEdge, ClockCycles
from cocotb_tests.test_mesh_compiled import DirectPort, run_program
import peers


class QiEnvelopeProbe:
    def __init__(self, bus, dut, name, line, half):
        self.bus, self.dut, self.line, self.half = bus, dut, line, half
        self.received, self.problems = [], []

    def tasks(self):
        return [self.listen()]

    async def listen(self):
        previous = 1
        while True:
            await RisingEdge(self.dut.clk)
            current = self.bus.level(self.line)
            if previous == 1 and current == 0:
                await ClockCycles(self.dut.clk, self.half // 2)
                samples = []
                for _ in range(88):
                    samples.append(self.bus.level(self.line))
                    await ClockCycles(self.dut.clk, self.half)
                bits, previous = [], 1
                for a, b in zip(samples[::2], samples[1::2]):
                    if a == previous:
                        self.problems.append('missing transition at Qi bit boundary')
                        return
                    bits.append(int(a != b))
                    previous = b
                if bits[:11] != [1] * 11:
                    self.problems.append('bad Qi preamble')
                    return
                decoded = []
                for i in range(11, 44, 11):
                    frame = bits[i:i + 11]
                    value = sum(b << j for j, b in enumerate(frame[1:9]))
                    if frame[0] != 0 or frame[10] != 1 or sum(frame[1:10]) % 2 != 1:
                        self.problems.append('invalid Qi start, stop or odd parity')
                        return
                    decoded.append(value)
                if decoded[0] ^ decoded[1] != decoded[2]:
                    self.problems.append('Qi checksum mismatch')
                    return
                self.received.extend(decoded)
                return
            previous = current


@cocotb.test()
async def qi_envelope(dut):
    peers.KINDS['qi_envelope_probe'] = QiEnvelopeProbe
    failures = await run_program(dut, os.environ['MESH'], DirectPort)
    assert not failures, failures
