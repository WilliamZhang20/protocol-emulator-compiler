import os

from cocotb.triggers import ClockCycles, ReadOnly
from cocotb_tests.test_chip import CTL
from spatial import CombinedSpatial, NarrowPort


class PairedPort(NarrowPort):
    preload_high = True
    high_nibble = 0

    async def command(self, op, data=0):
        if not self.link.narrow:
            return await super().command(op, data)
        if op in (0, 1, 2, 7) and self.high_nibble != data >> 4:
            await self._strobe(6, data >> 4)
        await self._strobe(op, data & 15)

    async def _strobe(self, op, data):
        await super()._strobe(op, data)
        self.high_nibble = data if op == 6 else 0
        await ReadOnly()


class PairedHost(CombinedSpatial):
    port_type = PairedPort

    async def setup(self, tuned=False):
        self.port.high_clocks = int(os.environ["JOINT_STROBE_HIGH"])
        await super().setup(tuned)
        self.configuration_metadata = dict(uart_batch=2, host_strobe_high=self.port.high_clocks, host_strobe_low=1)

    async def service(self, ctx, accounting):
        p = self.port
        visit_uart = self.uart_visits(ctx, accounting, batch=2)
        spi = read = 0

        async def read_to(stop):
            nonlocal read
            while read < stop:
                await visit_uart()
                value = await p.mem(1024 + read)
                accounting.deliver("spi_rx", value, ctx.cycle)
                read += 1

        async def wait_for_spi(status_bit):
            while True:
                await visit_uart()
                if await p.register(1, status_bit):
                    return
                await read_to(await p.register(0x0d))

        while True:
            next_visit = await visit_uart()
            if spi + 256 > self.spec.released("spi_tx", ctx.cycle):
                await ClockCycles(self.dut.clk, max(1, next_visit - ctx.cycle))
                continue
            for base in range(0, 256, 32):
                for i in range(base, base + 32):
                    await visit_uart()
                    await p.mem(i, accounting.expected["spi_tx"][spi + i])
                if base:
                    await wait_for_spi(0x20)
                await visit_uart()
                await p.write(CTL + 2, base)
                await visit_uart()
                await p.write(CTL + 6, 0)
                if base == 0:
                    await visit_uart()
                    await p.clear()
                    await p.fire(self.begin)
                else:
                    await visit_uart()
                    await read_to(await p.register(0x0d))
            await wait_for_spi(0x08)
            await p.fire(self.finish)
            await read_to(256)
            while not await p.register(0x10 + self.gap // 8, 1 << (self.gap % 8)):
                await visit_uart()
            await p.write(CTL + 0x0c, 0)
            spi += 256
            read = 0
