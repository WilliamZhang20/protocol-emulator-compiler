"""Shared protocol coverage corpus for tests and architecture studies.

The names below identify the established regression set, not a claim that
other programs are impossible to compile.
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parent / 'examples'
# Programs that must compile today; the rest of the table may only grow.
MUST_COMPILE = {'i2c_target', 'i2c_uart_tx', 'jtag', 'loopback', 'memory_bandwidth', 'memory_bandwidth_bit2',
                'memory_bandwidth_fast', 'protocol_control', 'protocol_control_controller',
                'protocol_control_extended_actor', 'protocol_control_extended_actor_fast', 'ps2', 'spi',
                'stored_bytes', 'swd', 'uart'}
# With logic cells: everything above (no protocol is lost) and the programs
# that need logic (USB, Ethernet).
MUST_COMPILE_LOGIC = MUST_COMPILE | {'usb', 'ethernet_tx_coded', 'crc_link_trace',
                                     # the full-protocol workload (ACTOR_FABRIC.md section 10)
                                     'usb_device_rx', 'usb_device', 'usb_device_in', 'ethernet_rx', 'i2c_target_rw',
                                     'spi_target', 'ps2_host'}
# With host-readable holding and receive registers (contract host.held_status):
# a second stream each way through them.
MUST_COMPILE_HOST = {'uart_pair_tx', 'uart_pair_rx'}
# With a third shifter (A3H: cell 0): three serial ports at once.
MUST_COMPILE_BY_CONTRACT = {
    'mesh_3x5_A3H': {'uart_trio'},
    'mesh_3x5_A3H_win': {'i3c_sdr_target'},
    'mesh_3x5_sh4tc5_win': {'i3c_sdr_target'},
}
# Proven resource limits (the lowering's hardware refusals), by contract:
# the USB device's answers (OUT, IN) need a third timer (receive bit clock,
# turnaround, transmit bit clock) and 3 x 4 has two.
HARDWARE_REFUSED = {'mesh_3x4_L3': {'usb_device', 'usb_device_in'}}
