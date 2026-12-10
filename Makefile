# The bootstrap needs only a C compiler and make:   make fiat0
# Linux `make check` also needs: python3, node, qemu-aarch64-static, aarch64-linux-gnu-gcc, pip: unicorn
# Debian/Ubuntu: apt install gcc make python3 nodejs qemu-user-static gcc-aarch64-linux-gnu && pip install unicorn
# Apple silicon `make check` needs Python 3, Node and the standard macOS tools.
CC = cc
F = build/fiat0
QA ?= $(shell command -v qemu-aarch64-static || command -v qemu-aarch64 || echo qemu-aarch64-static)
HOST = $(shell uname -s)-$(shell uname -m)
MAC_SRC = src/fiat-macos-arm64.fi
MAC = build/fiat-macos-arm64

fiat0: build/fiat0
build/fiat0: seed/fiat0.c
	@mkdir -p build
	$(CC) -std=c99 -O2 -Wall -Wextra -o $@ $<
build/fiat0-san: seed/fiat0.c
	@mkdir -p build
	$(CC) -std=c99 -g -O1 -fsanitize=address,undefined -fno-sanitize-recover=undefined -o $@ $<

ifeq ($(HOST),Darwin-arm64)
HOST_FIAT = $(MAC)
CHECKS = machocheck wasm twins settle
smoke: machocheck
fiat: $(MAC)
	python3 tests/run.py $(MAC)
selfhost: $(MAC)
	$(call assemble_macos,$(MAC),$(MAC_SRC),$(MAC)-b)
	$(call assemble_macos,$(MAC)-b,$(MAC_SRC),$(MAC)-c)
	cmp $(MAC) $(MAC)-b
	cmp $(MAC)-b $(MAC)-c
cross: $(MAC) build/fiat-x64 build/fiat-a64
	$(MAC) src/fiat-x64.fi build/macos-to-x64
	$(MAC) src/fiat-a64.fi build/macos-to-a64
	cmp build/fiat-x64 build/macos-to-x64
	cmp build/fiat-a64 build/macos-to-a64
machocheck: $(MAC)
	otool -l $(MAC) > /dev/null
	codesign --verify --strict $(MAC)
	@set -e; dir=$$(mktemp -d); trap 'rm -rf "$$dir"' 0; \
	printf 'emit 1, arg(0), 10\n' > "$$dir/in.fi"; \
	printf 'stale output to truncate\n' > "$$dir/out"; \
	printf 'fiat lux\n' > "$$dir/want"; \
	$(MAC) "$$dir/in.fi" "$$dir/out" 'fiat lux'; \
	cmp "$$dir/want" "$$dir/out"

# Use a fresh inode for the signed executable and a fixed identifier for byte identity.
define assemble_macos
	@set -e; tmp=$$(mktemp "$(3).XXXXXX"); trap 'rm -f "$$tmp"' 0; \
	$(1) $(2) "$$tmp"; \
	chmod 755 "$$tmp"; \
	codesign --force --sign - --timestamp=none --identifier fiatasm "$$tmp"; \
	mv -f "$$tmp" $(3)
endef

$(MAC): $(MAC_SRC) src/*.fi lib/*.fi build/fiat0
	$(call assemble_macos,$(F),$<,$@)
else
HOST_FIAT = build/fiat-x64
CHECKS = isa elfcheck lux blocks lexer memcheck lexdump blockdump embed wasm twins settle semantics observe translate reverse
smoke: lux
fiat: build/fiat-x64 build/fiat-a64
	python3 tests/run.py build/fiat-x64
	python3 tests/run.py $(QA) build/fiat-a64
selfhost: build/fiat-x64
	build/fiat-x64 src/fiat-x64.fi build/fiat-x64-b
	build/fiat-x64-b src/fiat-x64.fi build/fiat-x64-c
	cmp build/fiat-x64 build/fiat-x64-b
	cmp build/fiat-x64-b build/fiat-x64-c
	test `wc -c < build/fiat-x64` -le 32768
cross: build/fiat-x64 build/fiat-a64 $(MAC).unsigned
	build/fiat-x64 src/fiat-a64.fi build/x64-to-a64
	$(QA) build/fiat-a64 src/fiat-x64.fi build/a64-to-x64
	$(QA) build/fiat-a64 src/fiat-a64.fi build/a64-to-a64
	cmp build/fiat-x64 build/a64-to-x64
	cmp build/fiat-a64 build/x64-to-a64
	cmp build/fiat-a64 build/a64-to-a64
	build/fiat-x64 $(MAC_SRC) build/x64-to-macos
	$(QA) build/fiat-a64 $(MAC_SRC) build/a64-to-macos
	cmp $(MAC).unsigned build/x64-to-macos
	cmp $(MAC).unsigned build/a64-to-macos
endif

check: fiat0 lint conform fiat selfhost cross $(CHECKS)
	@echo ALL GREEN
conform: fiat0
	python3 tests/run.py $(F)
build/fiat-x64: src/fiat-x64.fi src/*.fi lib/*.fi build/fiat0
	$(F) $< $@
build/fiat-a64: src/fiat-a64.fi src/*.fi lib/*.fi build/fiat0
	$(F) $< $@
$(MAC).unsigned: $(MAC_SRC) src/*.fi lib/*.fi build/fiat0
	$(F) $< $@
build/%: spikes/%.fi lib/*.fi build/fiat0
	$(F) $< $@
build/%.bin: spikes/%.fi lib/*.fi build/fiat0
	$(F) $< $@
lux: build/lux-x64 build/lux-a64
	test "`build/lux-x64`" = "fiat lux"
	test "`$(QA) build/lux-a64`" = "fiat lux"
blocks: build/blocks-x64 build/blocks-a64
	test "`build/blocks-x64 | tr -d '\n'`" = "************"
	test "`$(QA) build/blocks-a64 | tr -d '\n'`" = "************"
lexer: build/lexer-x64 build/lexer-a64
	python3 spikes/lexcheck.py
memcheck: build/memcheck-x64 build/memcheck-a64
	test "`build/memcheck-x64`" = "mem ok"
	test "`$(QA) build/memcheck-a64`" = "mem ok"
lexdump: build/lexdump-x64 build/lexdump-a64
	python3 spikes/lexdump_check.py
blockdump: build/blockdump-x64 build/blockdump-a64
	python3 spikes/blockdump_check.py
embed: build/embed-x64.bin build/embed-a64.bin
	gcc -O2 -w -o build/embed-x64 spikes/embed.c && build/embed-x64 build/embed-x64.bin
	aarch64-linux-gnu-gcc -O2 -w -static -o build/embed-a64 spikes/embed.c && $(QA) build/embed-a64 build/embed-a64.bin
wasm: build/fiat0
	$(F) spikes/wasm.fi build/sum.wasm
	node -e 'const m=require("fs").readFileSync("build/sum.wasm");WebAssembly.instantiate(m).then(x=>process.exit(x.instance.exports.sum(100)==5050?0:1))'
twins: build/fiat0-san $(HOST_FIAT)
	ASAN_OPTIONS=detect_leaks=0 python3 spikes/twins.py build/fiat0-san 600 1 $(HOST_FIAT)
settle semantics translate reverse: build/fiat0
	python3 spikes/$@.py
observe: build/fiat0 build/fiat-x64
	python3 spikes/$@.py
lint:
	python3 tools/lint.py
isa: build/fiat0
	python3 spikes/isa_diff.py
elfcheck: build/fiat0 build/fiat-x64
	python3 spikes/elf_check.py
clean:
	rm -rf build
build/memcheck-x64 build/memcheck-a64: src/*.fi spikes/memcheck.fi
build/lexdump-x64 build/lexdump-a64: src/*.fi spikes/lexdump.fi
build/blockdump-x64 build/blockdump-a64: src/*.fi spikes/blockdump.fi
.PHONY: fiat0 smoke check lint isa elfcheck conform fiat selfhost cross machocheck lux blocks lexer memcheck lexdump blockdump embed wasm twins settle semantics observe translate reverse clean
