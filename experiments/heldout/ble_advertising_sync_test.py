"""Verify LE 1M preamble and advertising address at the digital output pin."""
import os
import cocotb
from cocotb.triggers import ClockCycles, RisingEdge
from cocotb_tests.test_mesh_compiled import DirectPort, run_program
import peers


class BleSyncProbe:
    def __init__(self, bus, dut, name, line, bit):
        self.bus, self.dut, self.line, self.bit = bus, dut, line, bit
        self.received, self.problems = [], []

    def tasks(self):
        return [self.listen()]

    async def listen(self):
        previous = 1
        while True:
            await RisingEdge(self.dut.clk)
            current = self.bus.level(self.line)
            if previous == 1 and current == 0:
                await ClockCycles(self.dut.clk, self.bit // 2)
                samples = []
                for _ in range(40):
                    samples.append(self.bus.level(self.line))
                    await ClockCycles(self.dut.clk, self.bit)
                if samples[:8] != [0, 1] * 4:
                    self.problems.append('incorrect LE 1M preamble')
                    return
                address = sum(x << i for i, x in enumerate(samples[8:]))
                if address != 0x8E89BED6:
                    self.problems.append(f'incorrect advertising access address {address:#x}')
                    return
                self.received.append(1)
                return
            previous = current


@cocotb.test()
async def ble_prefix(dut):
    peers.KINDS['ble_sync_probe'] = BleSyncProbe
    failures = await run_program(dut, os.environ['MESH'], DirectPort)
    assert not failures, failures
