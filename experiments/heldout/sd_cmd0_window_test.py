"""Independent native SD CMD0 digital command checker for the window RTL."""
import os
import cocotb
from cocotb.triggers import RisingEdge
from cocotb_tests.test_mesh_compiled import DirectPort, run_program
import peers


class SdCmdProbe:
    def __init__(self, bus, dut, name, clock, command):
        self.bus, self.dut, self.clock, self.command = bus, dut, clock, command
        self.received, self.problems = [], []

    def tasks(self):
        return [self.listen()]

    async def listen(self):
        previous, bits = 0, []
        while True:
            await RisingEdge(self.dut.clk)
            clock = self.bus.level(self.clock)
            if clock and not previous:
                bit = self.bus.level(self.command)
                if bits or bit == 0:
                    bits.append(bit)
                if len(bits) == 48:
                    self.check(bits)
                    bits = []
            previous = clock

    def check(self, bits):
        cmd = sum(b << (5 - i) for i, b in enumerate(bits[2:8]))
        argument = sum(b << (31 - i) for i, b in enumerate(bits[8:40]))
        crc = 0
        for bit in bits[:40]:
            fb = bit ^ ((crc >> 6) & 1)
            crc = (crc << 1) & 0x7f
            if fb:
                crc ^= 0x09
        got = sum(b << (6 - i) for i, b in enumerate(bits[40:47]))
        if bits[0:2] != [0, 1] or bits[47] != 1 or crc != got:
            self.problems.append(f'invalid native SD token: prefix={bits[:2]}, crc={got:#x} expected={crc:#x}, end={bits[47]}')
        elif cmd != 0 or argument != 0:
            self.problems.append(f'expected CMD0 argument 0, got CMD{cmd} {argument:#x}')
        else:
            self.received.append(cmd)


@cocotb.test()
async def sd_cmd0_component(dut):
    peers.KINDS['sd_cmd_probe'] = SdCmdProbe
    failures = await run_program(dut, os.environ['MESH'], DirectPort)
    assert not failures, failures
