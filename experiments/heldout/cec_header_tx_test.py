"""Check a directed CEC header waveform and released ACK at the mesh pad."""
import os
import cocotb
from cocotb.triggers import RisingEdge, ClockCycles
from cocotb_tests.test_mesh_compiled import DirectPort, run_program
import peers


class CecHeaderProbe:
    def __init__(self, bus, dut, name, line, slot):
        self.bus, self.dut, self.line, self.slot = bus, dut, line, slot
        self.received, self.problems = [], []

    def tasks(self):
        return [self.listen()]

    async def listen(self):
        previous = 1
        while True:
            await RisingEdge(self.dut.clk)
            level = self.bus.level(self.line)
            if previous == 1 and level == 0:
                await ClockCycles(self.dut.clk, self.slot // 2)
                levels, driven = [], []
                for _ in range(95):
                    levels.append(self.bus.level(self.line))
                    driven.append(self.bus.chip_driven(self.line))
                    await ClockCycles(self.dut.clk, self.slot)
                if levels[:15] != [0] * 12 + [1] * 3:
                    self.problems.append('bad CEC start pulse')
                    return
                bits = []
                for i in range(15, 95, 8):
                    slot = levels[i:i + 8]
                    if slot == [0] * 2 + [1] * 6:
                        bits.append(1)
                    elif slot == [0] * 5 + [1] * 3:
                        bits.append(0)
                    else:
                        self.problems.append(f'bad CEC data cell {slot}')
                        return
                value = sum(b << (7 - i) for i, b in enumerate(bits[:8]))
                if bits[9] != 1 or any(driven[89:95]):
                    self.problems.append('CEC initiator must release ACK')
                    return
                self.received.extend([value, bits[8]])
                return
            previous = level


@cocotb.test()
async def cec_header(dut):
    peers.KINDS['cec_header_probe'] = CecHeaderProbe
    failures = await run_program(dut, os.environ['MESH'], DirectPort)
    assert not failures, failures
