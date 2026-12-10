#!/bin/sh
# Launch the static Fiat guest with QEMU Linux user mode.
set -eu

isa=${1:?missing ISA}
guest=${2:?missing guest executable}

case "$isa" in
    arm64) emulator=qemu-aarch64 ;;
    x86-64) emulator=qemu-x86_64 ;;
    rv64) emulator=qemu-riscv64 ;;
    *) printf '%s\n' "Unknown guest ISA: $isa" >&2; exit 2 ;;
esac

if [ ! -x "$guest" ]; then
    printf '%s\n' "Guest executable not found. From the Fiat checkout, run make repl-guests." >&2
    exit 2
fi

if [ -n "${FIAT_QEMU:-}" ]; then
    FIAT_REPL_QEMU=1 exec "$FIAT_QEMU" "$guest"
fi

case "$(uname -s)" in
    Linux)
        if command -v "$emulator" > /dev/null 2>&1; then
            FIAT_REPL_QEMU=1 exec "$emulator" "$guest"
        fi
        if command -v "$emulator-static" > /dev/null 2>&1; then
            FIAT_REPL_QEMU=1 exec "$emulator-static" "$guest"
        fi
        printf '%s\n' "Install QEMU user mode ($emulator), or set FIAT_QEMU to a compatible emulator." >&2
        exit 2
        ;;
    Darwin)
        image=${FIAT_QEMU_IMAGE:-fiat-repl-qemu:local}
        if ! command -v docker > /dev/null 2>&1; then
            printf '%s\n' "Install Docker to run the Linux QEMU guest on macOS." >&2
            exit 2
        fi
        if ! docker image inspect "$image" > /dev/null 2>&1; then
            printf '%s\n' "QEMU image $image is unavailable. Run make repl-qemu-image." >&2
            exit 2
        fi
        directory=$(CDPATH='' cd "$(dirname "$guest")" && pwd -P)
        name=$(basename "$guest")
        set -- --rm -i
        if [ -t 0 ] && [ -t 1 ]; then
            set -- "$@" -t
        fi
        exec docker run "$@" --env FIAT_REPL_QEMU=1 --env TERM --env COLORTERM --env NO_COLOR \
            --mount "type=bind,source=$directory,target=/fiat,readonly" \
            "$image" "$emulator" "/fiat/$name"
        ;;
    *)
        printf '%s\n' "QEMU guests are supported on Linux and on macOS through Docker." >&2
        exit 2
        ;;
esac
