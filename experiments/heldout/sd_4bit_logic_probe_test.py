"""Clock four independent lines and observe the oldest logic-shifted bit."""
import os
import cocotb
from cocotb.triggers import ClockCycles, RisingEdge
from cocotb_tests.test_mesh_compiled import DirectPort, run_program
import peers


class SdFourLaneProbe:
    def __init__(self, bus, dut, name, clock, d0, d1, d2, d3, observed):
        self.bus, self.dut, self.name = bus, dut, name
        self.clock, self.data, self.observed = clock, [d0, d1, d2, d3], observed
        self.queue, self.received, self.problems = [], [], []

    def tasks(self):
        return [self.run()]

    def write(self, data):
        self.queue.append(data)

    def set(self, pin, value):
        self.bus.drive[(pin, self.name)] = value

    async def run(self):
        self.set(self.clock, 0)
        while True:
            while not self.queue:
                await RisingEdge(self.dut.clk)
            data = self.queue.pop(0)
            if len(data) != 4:
                self.problems.append('expected exactly four lane bytes')
                return
            # The first edge arms the shifters; the next eight edges sample
            # payload. The logic chain discards this initial zero naturally.
            for pin in self.data:
                self.set(pin, 0)
            await ClockCycles(self.dut.clk, 20)
            self.set(self.clock, 1)
            await ClockCycles(self.dut.clk, 20)
            self.set(self.clock, 0)
            for i in range(7, -1, -1):
                for p, b in zip(self.data, data):
                    self.set(p, (b >> i) & 1)
                await ClockCycles(self.dut.clk, 20)
                self.set(self.clock, 1)
                await ClockCycles(self.dut.clk, 20)
                self.set(self.clock, 0)
            await ClockCycles(self.dut.clk, 12)
            # q7 is the oldest bit. Shift seven zeroes in to observe the
            # complete captured byte, independently of the test input.
            captured = self.bus.level(self.observed)
            for _ in range(7):
                for pin in self.data:
                    self.set(pin, 0)
                await ClockCycles(self.dut.clk, 20)
                self.set(self.clock, 1)
                await ClockCycles(self.dut.clk, 20)
                self.set(self.clock, 0)
                await ClockCycles(self.dut.clk, 12)
                captured = (captured << 1) | self.bus.level(self.observed)
            self.received.append(captured)


@cocotb.test()
async def sd_four_lane_logic_capture(dut):
    peers.KINDS['sd_four_lane_probe'] = SdFourLaneProbe
    failures = await run_program(dut, os.environ['MESH'], DirectPort)
    assert not failures, failures
