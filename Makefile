# The bootstrap needs only a C compiler and make:   make fiat0
# Everything else here is checking. `make check` also needs: python3, node, qemu-aarch64-static, aarch64-linux-gnu-gcc, pip: unicorn
# Debian/Ubuntu: apt install gcc make python3 nodejs qemu-user-static gcc-aarch64-linux-gnu && pip install unicorn
CC = cc
F = build/fiat0
QA = qemu-aarch64-static
fiat0: build/fiat0
build/fiat0: seed/fiat0.c
	@mkdir -p build
	$(CC) -std=c99 -O2 -Wall -Wextra -o $@ $<
build/fiat0-san: seed/fiat0.c
	$(CC) -std=c99 -g -O1 -fsanitize=address,undefined -fno-sanitize-recover=undefined -o $@ $<
smoke: lux                              # needs no Python
check: fiat0 conform lux blocks lexer memcheck lexdump blockdump embed wasm twins settle semantics observe translate reverse
	@echo ALL GREEN
conform: fiat0
	python3 tests/run.py $(F)
	python3 tests/run.py python3 seed/lab.py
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
twins: build/fiat0-san
	ASAN_OPTIONS=detect_leaks=0 python3 spikes/twins.py build/fiat0-san 400
settle semantics observe translate reverse: build/fiat0
	python3 spikes/$@.py
clean:
	rm -rf build
build/memcheck-x64 build/memcheck-a64: src/*.fi spikes/memcheck.fi
build/lexdump-x64 build/lexdump-a64: src/*.fi spikes/lexdump.fi
build/blockdump-x64 build/blockdump-a64: src/*.fi spikes/blockdump.fi
.PHONY: fiat0 smoke check conform lux blocks lexer memcheck lexdump blockdump embed wasm twins settle semantics observe translate reverse clean
