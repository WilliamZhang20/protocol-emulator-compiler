from cocotb.triggers import ClockCycles, FallingEdge
from cocotb_tests.benchmark_adapter import Adapter, BenchmarkPort
from cocotb_tests.test_chip import CTL
from protocol_bench.model import BenchmarkFailure


class NarrowPort(BenchmarkPort):
    high_clocks = 3
    preload_high = False

    async def _strobe(self, op, data):
        await FallingEdge(self.dut.clk)
        self.link.op, self.link.data, self.link.strobe = op, data, 1
        self.link.apply()
        await ClockCycles(self.dut.clk, self.high_clocks)
        await FallingEdge(self.dut.clk)
        self.link.strobe = 0
        self.link.apply()
        await ClockCycles(self.dut.clk, 1)

    async def register(self, offset, mask=255, next_high=0):
        await self.at(CTL + offset)
        await self.command(3)
        self.addr += 1
        value = int(self.dut.uo_out.value) & 15
        if mask & 240:
            await self._strobe(6, next_high if self.preload_high else 0)
            value |= (int(self.dut.uo_out.value) & 15) << 4
        return value & mask


class CombinedSpatial(Adapter):
    port_type = NarrowPort

    def __init__(self, dut, spec, image, tuned):
        super().__init__(dut, spec, image, tuned)
        self.port = self.port_type(dut, self.port.vector, self.interface)
        self.bus = self.port.bus([])
        assert self.interface["narrow"] and spec.transaction_bytes == 256
        self.tx = self.interface["streams"]["send"]
        self.rx = self.interface["streams"]["recv"]
        assert self.tx["port"] == "held" and self.rx["port"] == "host"
        steps = self.interface["functions"]["transfer"]["steps"]
        assert [s["op"] for s in steps] == ["clear", "send", "param", "fire", "wait_bytes", "fire", "wait", "wait", "reply"]
        self.limit = steps[2]
        self.begin, self.finish = steps[3]["index"], steps[5]["index"]
        self.gap = steps[7]["flag"]

    async def setup(self, tuned=False):
        p = self.port
        await p.start()
        await p.open_writer(1024, 256)
        await p._pair(0x02, 0)
        await p._pair(0x04, 32)

    async def start(self):
        p = self.port
        await p.run()
        await p.param(self.limit["cell"], self.limit["addr"], 255)
        await p.write(CTL + 0x18, self.tx["cell"])
        await p.write(CTL + 0x19, 7)

    def uart_visits(self, ctx, accounting, batch):
        p = self.port
        tx, rx = self.tx["cell"], self.rx["cell"]
        uart_received = uart_sent = 0
        last_check = -1
        next_visit = self.spec.bit_cycles * 10 + 6
        last_write = -(10 * self.spec.bit_cycles + 12)

        async def visit_uart():
            nonlocal uart_received, uart_sent, next_visit, last_write, last_check
            if ctx.cycle < next_visit:
                return next_visit
            next_visit += batch * self.spec.byte_cycles
            for _ in range(batch):
                if await p.register(0x22 + rx // 8, 1 << (rx % 8), next_high=3):
                    value = await p.register(0x30 + rx, next_high=1)
                    accounting.deliver("uart_rx", value, ctx.cycle)
                    uart_received += 1
                if uart_received % 256 == 0 and uart_received != last_check:
                    if await p.register(0x24 + rx // 8, 1 << (rx % 8)):
                        raise BenchmarkFailure("UART receive overflow")
                    last_check = uart_received
                if uart_sent < self.spec.released("uart_tx", ctx.cycle):
                    spaced = ctx.cycle - last_write >= 10 * self.spec.bit_cycles + 12
                    if spaced or not await p.register(0x20 + tx // 8, 1 << (tx % 8)):
                        await p.write(CTL + 0x1a, accounting.expected["uart_tx"][uart_sent])
                        await p.write(CTL + 0x1b, 0)
                        last_write = ctx.cycle
                        uart_sent += 1
            return next_visit

        return visit_uart

    async def service(self, ctx, accounting):
        p = self.port
        visit_uart = self.uart_visits(ctx, accounting, batch=1)
        spi = filled = issued = read = available = 0
        closing = refresh_count = False
        while True:
            next_visit = await visit_uart()
            if spi + 256 > self.spec.released("spi_tx", ctx.cycle):
                await ClockCycles(self.dut.clk, max(1, next_visit - ctx.cycle))
                continue
            if filled >= issued + 32 and (issued == 0 or await p.register(1, 0x20)):
                await p.write(CTL + 2, issued)
                await visit_uart()
                await p.write(CTL + 6, 0)
                if not issued:
                    await visit_uart()
                    await p.clear()
                    await p.fire(self.begin)
                issued += 32
                continue
            if issued and available <= read and (filled == 256 or refresh_count):
                if await p.register(1, 8):
                    available = 256
                    if not closing:
                        await p.fire(self.finish)
                        closing = True
                else:
                    await visit_uart()
                    available = await p.register(0x0d)
                refresh_count = False
            if available > read and (not refresh_count or filled == 256):
                for i in range(read, min(available, read + 16)):
                    await visit_uart()
                    value = await p.mem(1024 + i)
                    accounting.deliver("spi_rx", value, ctx.cycle)
                    read += 1
                refresh_count = True
            elif filled < 256:
                for i in range(filled, min(256, filled + 16)):
                    await visit_uart()
                    await p.mem(i, accounting.expected["spi_tx"][spi + i])
                    filled += 1
                refresh_count = available <= read
            if read == 256 and await p.register(0x10 + self.gap // 8, 1 << (self.gap % 8)):
                await p.write(CTL + 0x0c, 0)
                spi += 256
                filled = issued = read = available = 0
                closing = False
                refresh_count = False
