# Running UART and SPI at the same time

The spatial host services up to two UART bytes per visit. Between visits it moves SPI data in blocks of 32 bytes. At the same offered rate and host timing, the previous host used 5,948 strobes to move 256 bytes on each of the four streams. This host used 5,091.

| Spatial host | Spatial throughput | Lead over CPU |
| --- | ---: | ---: |
| Previous host, four clocks per strobe | 1.980 MB/s | 9.9% |
| UART in pairs, four clocks per strobe | 2.299 MB/s | 27.6% |
| UART in pairs, three clocks per strobe | 2.899 MB/s | 60.9% |

The CPU program reached 1.802 MB/s. All rows use a 50 MHz chip clock, six chip clocks per UART bit and at least four per SPI half-period. The host supplies and collects data throughout the run. Throughput counts verified payload bytes in both directions on both protocols. The three-clock strobe uses two clocks high and one low. I tested that timing in RTL simulation. Physical host timing is still unverified.

Each spatial row passed the same five pin-level checks. I report the lowest throughput among the four longer checks. Both paired settings also passed a run with 16,384 measured all-one bytes per stream. [Spatial measurements](../results/combined-paired-host.json) · [CPU measurements](../results/combined-study.json)

## Reproduce

From this PR checkout, fetch the benchmark runner and its pin drivers into sibling directories. The runner records the hash of each host program it executes.

```sh
git clone -b benchmark/combined-comparison https://github.com/jespiron/protocol-emulator-compiler.git ../uart-spi-runner
git -C ../uart-spi-runner switch -c replay/combined-runner 3071901627079b4c1c57daefe7b3e9716e76bcd3
git clone -b benchmark/spatial-throughput https://github.com/jespiron/protocol-emulator.git ../spatial-pins
git -C ../spatial-pins switch -c replay/spatial-pins d43b023c390dfc47deba42942f5b6a22a32b6878
cp benchmarks/combined/paired.py benchmarks/combined/spatial.py ../uart-spi-runner/benchmarks/combined/
```

Build the compiler in this PR checkout using the linked instructions. Run the benchmark in a Python environment with cocotb 2.0.1 and Verilator 5.050 on PATH. Set `SPATIAL_CIRCT_LIB` to the built library. [Compiler build instructions](https://github.com/jespiron/protocol-emulator-compiler/blob/3071901627079b4c1c57daefe7b3e9716e76bcd3/benchmarks/README.md#dependencies)

```sh
python ../uart-spi-runner/benchmarks/combined/compare.py spatial \
  --chip ../spatial-pins --compiler . --bit 6 --half 4 \
  --period 87 --paired-host 3 --output target/paired-four-clocks
```

To reproduce 2.899 MB/s, use `--period 69 --paired-host 2` and a fresh output directory. For the previous spatial host, use `--period 101` and omit `--paired-host`. For the CPU result, run the same runner with `cpu`, the linked CPU checkout at `53d25b8` and `--period 111`. [CPU pin drivers](https://github.com/jespiron/protocol-emulator/tree/53d25b828cca42545ac4098c2047a4f98e17799c)
