"""Exercise logical capture assertions with independent four-lane stimulus."""
import os
import cocotb
from cocotb_tests.test_mesh_compiled import DirectPort, run_program
from sd_4bit_interleaved_test import SdInterleavedProbe
import peers

@cocotb.test()
async def high_level_parallel_capture(dut):
    peers.KINDS['sd_interleaved_probe'] = SdInterleavedProbe
    failures = await run_program(dut, os.environ['MESH'], DirectPort)
    assert not failures, failures
