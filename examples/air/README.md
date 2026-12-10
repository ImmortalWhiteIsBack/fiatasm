# Metal AIR compute examples

Each Fiat source emits a Metal AIR 2.5 kernel for macOS 13 or later. Assemble the
kernels with Fiat on any supported host. Package and dispatch them on a Mac with
the Xcode Metal toolchain and a Metal GPU.

| Kernel | Operation | Buffer slots in order |
|---|---|---|
| [Vector add](vector_add.fi) | `out[i] = a[i] + b[i]` | Two float inputs and one float output |
| [AXPY](axpy.fi) | `out[i] = alpha[0] * x[i] + y[i]` | Two float inputs, one float scale and one float output |

Run from the repository root. Both kernels dispatch exactly one thread per
element. The example runner compares the result with a CPU reference.

```sh
make fiat0
xcrun --sdk macosx clang -fobjc-arc -framework Foundation -framework Metal \
  examples/air/run.m -o build/run-air-example
for kernel in vector_add axpy; do
  build/fiat0 "examples/air/$kernel.fi" "build/$kernel.air"
  xcrun --sdk macosx metal -target air64-apple-macosx13.0 \
    "build/$kernel.air" -o "build/$kernel.metallib"
  build/run-air-example "$kernel" "build/$kernel.metallib"
done
```

Bind buffers in `air.buffer` declaration order, starting at slot 0. Index
ordinary arrays with `air.tid`, and use a constant zero to read the scalar scale.
AXPY uses separate multiply and add instructions.

`make aircheck` checks the bitstream and compares the bootstrap with self-hosted
Fiat. `make air-gpu` packages and dispatches the examples.
