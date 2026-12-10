# The bootstrap needs only a C compiler and make:   make fiat0
# Everything else here is checking. `make check` also needs: python3, node, qemu-aarch64-static, aarch64-linux-gnu-gcc, pip: unicorn
# Debian/Ubuntu: apt install gcc make python3 nodejs qemu-user-static gcc-aarch64-linux-gnu && pip install unicorn
CC = cc
F = build/fiat0
QA ?= $(shell command -v qemu-aarch64-static || command -v qemu-aarch64 || echo qemu-aarch64-static)
QRV ?= $(shell command -v qemu-riscv64-static || command -v qemu-riscv64 || echo qemu-riscv64-static)
fiat0: build/fiat0
build/fiat0: seed/fiat0.c
	@mkdir -p build
	$(CC) -std=c99 -O2 -Wall -Wextra -o $@ $<
build/fiat0-san: seed/fiat0.c
	$(CC) -std=c99 -g -O1 -fsanitize=address,undefined -fno-sanitize-recover=undefined -o $@ $<
smoke: lux                              # needs no Python
check: fiat0 lint conform fiat selfhost cross isa elfcheck libfiat search m7 m8 wave3 wave6 lux blocks lexer memcheck lexdump blockdump embed wasm twins settle semantics observe translate reverse
	@echo ALL GREEN
conform: fiat0
	python3 tests/run.py $(F)
fiat: build/fiat-x64 build/fiat-a64 build/fiat-rv64
	python3 tests/run.py build/fiat-x64
	python3 tests/run.py $(QA) build/fiat-a64
	python3 tests/run.py $(QRV) build/fiat-rv64
build/fiat-x64: src/fiat-x64.fi src/*.fi lib/*.fi build/fiat0
	$(F) $< $@
build/fiat-a64: src/fiat-a64.fi src/*.fi lib/*.fi build/fiat0
	$(F) $< $@
build/fiat-rv64: src/fiat-rv64.fi src/*.fi lib/*.fi build/fiat0
	$(F) $< $@
selfhost: build/fiat-x64
	build/fiat-x64 src/fiat-x64.fi build/fiat-x64-b
	build/fiat-x64-b src/fiat-x64.fi build/fiat-x64-c
	cmp build/fiat-x64 build/fiat-x64-b
	cmp build/fiat-x64-b build/fiat-x64-c
	test `wc -c < build/fiat-x64` -le 32768
cross: build/fiat-x64 build/fiat-a64 build/fiat-rv64
	build/fiat-x64 src/fiat-a64.fi build/x64-to-a64
	build/fiat-x64 src/fiat-rv64.fi build/x64-to-rv64
	$(QA) build/fiat-a64 src/fiat-x64.fi build/a64-to-x64
	$(QA) build/fiat-a64 src/fiat-a64.fi build/a64-to-a64
	$(QA) build/fiat-a64 src/fiat-rv64.fi build/a64-to-rv64
	$(QRV) build/fiat-rv64 src/fiat-x64.fi build/rv64-to-x64
	$(QRV) build/fiat-rv64 src/fiat-a64.fi build/rv64-to-a64
	$(QRV) build/fiat-rv64 src/fiat-rv64.fi build/rv64-to-rv64
	cmp build/fiat-x64 build/a64-to-x64
	cmp build/fiat-x64 build/rv64-to-x64
	cmp build/fiat-a64 build/x64-to-a64
	cmp build/fiat-a64 build/a64-to-a64
	cmp build/fiat-a64 build/rv64-to-a64
	cmp build/fiat-rv64 build/x64-to-rv64
	cmp build/fiat-rv64 build/a64-to-rv64
	cmp build/fiat-rv64 build/rv64-to-rv64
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
twins: build/fiat0-san build/fiat-x64
	ASAN_OPTIONS=detect_leaks=0 python3 spikes/twins.py build/fiat0-san 600 1 build/fiat-x64
settle semantics observe translate reverse: build/fiat0 build/fiat-x64
	python3 spikes/$@.py
lint:
	python3 tools/lint.py
isa: build/fiat0
	python3 spikes/isa_diff.py
elfcheck: build/fiat0 build/fiat-x64
	python3 spikes/elf_check.py
build/libfiat-x64.bin: src/libfiat-x64.fi src/*.fi lib/*.fi build/fiat0
	$(F) $< $@
build/libfiat-a64.bin: src/libfiat-a64.fi src/*.fi lib/*.fi build/fiat0
	$(F) $< $@
build/libfiat_blob_x64.h: build/libfiat-x64.bin
	@{ echo 'static const unsigned char fiat_blob_bytes[] = {'; od -An -tx1 -v $< | awk '{for(i=1;i<=NF;i++) printf "0x%s,", $$i; print ""}'; echo '}; static const size_t fiat_blob_size = sizeof fiat_blob_bytes;'; } > $@
build/libfiat_blob_a64.h: build/libfiat-a64.bin
	@{ echo 'static const unsigned char fiat_blob_bytes[] = {'; od -An -tx1 -v $< | awk '{for(i=1;i<=NF;i++) printf "0x%s,", $$i; print ""}'; echo '}; static const size_t fiat_blob_size = sizeof fiat_blob_bytes;'; } > $@
build/libfiat.a: src/libfiat.c include/fiat.h build/libfiat_blob_x64.h
	$(CC) -std=c99 -O2 -Wall -Wextra -Ibuild -DFIAT_BLOB_HEADER=\"libfiat_blob_x64.h\" -c src/libfiat.c -o build/libfiat-x64.o
	ar rcs $@ build/libfiat-x64.o
libfiat: build/libfiat.a build/fiat-x64 build/libfiat_blob_a64.h
	$(CC) -std=c99 -O2 -Wall -Wextra spikes/libfiat_test.c build/libfiat.a -o build/libfiat_test-x64
	build/libfiat_test-x64 10000 build/fiat-x64
	aarch64-linux-gnu-gcc -std=c99 -O2 -Wall -Wextra -Ibuild -DFIAT_BLOB_HEADER=\"libfiat_blob_a64.h\" -c src/libfiat.c -o build/libfiat-a64.o
	aarch64-linux-gnu-gcc -std=c99 -O2 -Wall -Wextra -static spikes/libfiat_test.c build/libfiat-a64.o -o build/libfiat_test-a64
	$(QA) build/libfiat_test-a64 200 build/fiat-x64
search: build/fiat0 build/fiat-x64 build/fiat-a64
	python3 spikes/search_check.py
m7: build/fiat0
	python3 spikes/m7_check.py
build/fiatd: src/fiatd.c include/fiat.h build/libfiat.a
	$(CC) -std=c99 -O2 -Wall -Wextra -pthread src/fiatd.c build/libfiat.a -o $@
build/fiat-client: src/fiatc.c include/fiat.h build/libfiat.a
	$(CC) -std=c99 -O2 -Wall -Wextra src/fiatc.c build/libfiat.a -o $@
m8: build/fiat0 build/fiatd build/fiat-client
	python3 spikes/m8_check.py
wave3: build/fiat0 build/fiat-x64
	python3 spikes/wave3_check.py
wave6: build/fiat0
	python3 spikes/lsp_check.py
clean:
	rm -rf build
build/memcheck-x64 build/memcheck-a64: src/*.fi spikes/memcheck.fi
build/lexdump-x64 build/lexdump-a64: src/*.fi spikes/lexdump.fi
build/blockdump-x64 build/blockdump-a64: src/*.fi spikes/blockdump.fi
.PHONY: fiat0 smoke check lint isa elfcheck libfiat search m7 m8 wave3 wave6 conform fiat selfhost cross lux blocks lexer memcheck lexdump blockdump embed wasm twins settle semantics observe translate reverse clean
