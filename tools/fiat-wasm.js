#!/usr/bin/env node
// fiat-wasm.js – Node.js host runner for WebAssembly Fiat binaries (Wave 4, #15).
//
// Usage: node tools/fiat-wasm.js <module.wasm> [args...]
//
// Implements the Fiat device table ABI (`lib/dev.fi`) over a single Wasm import
// `env.dev(slot: i32, a0: i64, a1: i64, a2: i64) -> i64`.

'use strict';

const fs = require('fs');

class ExitSignal extends Error {
  constructor(code) {
    super('exit');
    this.code = code;
  }
}

function main() {
  const args = process.argv.slice(2);
  if (args.length < 1) {
    process.stderr.write('usage: node tools/fiat-wasm.js <module.wasm> [args...]\n');
    process.exit(2);
  }
  const wasmPath = args[0];
  const guestArgv = ['fiat-wasm', ...args.slice(1)];
  const bytes = fs.readFileSync(wasmPath);

  if (!WebAssembly.validate(bytes)) {
    process.stderr.write(`error: ${wasmPath} failed WebAssembly.validate()\n`);
    process.exit(1);
  }

  let memory = null;
  let heapPtr = 0x200000;
  let argvPtrs = null;
  const fds = new Map(); // guest fd -> host fd
  let nextFd = 3;

  function memU8() {
    return new Uint8Array(memory.buffer);
  }

  function readCStr(ptr) {
    const u8 = memU8();
    let end = ptr;
    while (u8[end] !== 0) end++;
    return Buffer.from(u8.buffer, ptr, end - ptr).toString('utf8');
  }

  function ensureArgv() {
    if (argvPtrs !== null) return;
    argvPtrs = [];
    let p = 0x2000;
    const u8 = memU8();
    for (const a of guestArgv) {
      const b = Buffer.from(a, 'utf8');
      u8.set(b, p);
      u8[p + b.length] = 0;
      argvPtrs.push(BigInt(p));
      p += b.length + 1;
    }
  }

  const imports = {
    env: {
      dev(slot, a0, a1, a2) {
        switch (slot) {
          case 0: { // DEV_READ(fd, buf, n)
            const h = Number(a0);
            const buf = Number(a1);
            const n = Number(a2);
            const hostFd = h <= 2 ? h : fds.get(h);
            if (hostFd === undefined) return -1n;
            try {
              const tmp = Buffer.allocUnsafe(n);
              const got = fs.readSync(hostFd, tmp, 0, n, null);
              memU8().set(tmp.subarray(0, got), buf);
              return BigInt(got);
            } catch {
              return -1n;
            }
          }
          case 1: { // DEV_WRITE(fd, buf, n)
            const h = Number(a0);
            const buf = Number(a1);
            const n = Number(a2);
            const slice = Buffer.from(memory.buffer, buf, n);
            if (h === 1) {
              process.stdout.write(slice);
              return BigInt(n);
            }
            if (h === 2) {
              process.stderr.write(slice);
              return BigInt(n);
            }
            const hostFd = fds.get(h);
            if (hostFd === undefined) return -1n;
            try {
              const wrote = fs.writeSync(hostFd, slice, 0, n);
              return BigInt(wrote);
            } catch {
              return -1n;
            }
          }
          case 2: { // DEV_OPEN(path, flags)
            const p = readCStr(Number(a0));
            const flags = Number(a1);
            try {
              const mode = flags === 0 ? 'r' : 'w';
              const hostFd = fs.openSync(p, mode, 0o755);
              const guestFd = nextFd++;
              fds.set(guestFd, hostFd);
              return BigInt(guestFd);
            } catch {
              return -1n;
            }
          }
          case 3: { // DEV_CLOSE(fd)
            const h = Number(a0);
            const hostFd = fds.get(h);
            if (hostFd === undefined) return 0n;
            fds.delete(h);
            try {
              fs.closeSync(hostFd);
              return 0n;
            } catch {
              return -1n;
            }
          }
          case 4: { // DEV_EXIT(code)
            throw new ExitSignal(Number(a0));
          }
          case 5: { // DEV_ARG(i)
            ensureArgv();
            const i = Number(a0);
            if (i < 0 || i >= argvPtrs.length) return 0n;
            return argvPtrs[i];
          }
          case 6: { // DEV_MEM(bytes)
            const n = Number(a0);
            const aligned = (n + 4095) & ~4095;
            const ptr = heapPtr;
            const need = ptr + aligned;
            if (need > memory.buffer.byteLength) {
              const growPages = Math.ceil((need - memory.buffer.byteLength) / 65536);
              if (memory.grow(growPages) < 0) return -1n;
            }
            heapPtr = need;
            return BigInt(ptr);
          }
          case 7: { // DEV_DIR(path, buf, n)
            const p = readCStr(Number(a0));
            const buf = Number(a1);
            const n = Number(a2);
            try {
              const names = fs.readdirSync(p).sort();
              const out = Buffer.from(names.map(s => s + '\0').join(''), 'utf8');
              if (out.length > n) return -1n;
              memU8().set(out, buf);
              return BigInt(out.length);
            } catch {
              return -1n;
            }
          }
          default:
            return 0n;
        }
      },
    },
  };

  const mod = new WebAssembly.Module(bytes);
  const inst = new WebAssembly.Instance(mod, imports);
  memory = inst.exports.memory;
  try {
    inst.exports._start();
  } catch (e) {
    if (e instanceof ExitSignal) {
      process.exit(e.code);
    }
    throw e;
  }
}

main();
