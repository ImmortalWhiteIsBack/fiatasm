/* fiatd.c – Resident Unix-socket daemon around libfiat (SPEC §10.4, M8).
 *
 * Listens on $FIAT_SOCK (else .fiat/sock, mode 0600).
 * Protocol frame (little-endian, max 64 MiB):
 *   u32 len_rest | u32 id | u8 op_or_status | payload
 *
 * Each connection owns an isolated `fiat *` engine and overlay table so two
 * clients never observe each other's overlays. Early cutoff hashes the
 * comment-and-whitespace-stripped token stream of root + includes so editing
 * a comment triggers 0 rebuilds.
 */
#define _POSIX_C_SOURCE 200809L
#include "../include/fiat.h"
#include <errno.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

#define MAX_FRAME (64u * 1024u * 1024u)

enum {
  OP_HELLO = 1, OP_PUT = 2, OP_DROP = 3, OP_BUILD = 4,
  OP_OUT = 5, OP_DIAG = 6, OP_NAMES = 7, OP_RELOCS = 8, OP_TRACE = 9,
  OP_CANCEL = 10, OP_SHUT = 11
};
enum { ST_OK = 0, ST_BAD = 1, ST_FAIL = 2, ST_CANCEL = 3 };

static volatile sig_atomic_t g_stop = 0;
static void on_sig(int s) { (void)s; g_stop = 1; }

static uint32_t rd32(const uint8_t *p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static void wr32(uint8_t *p, uint32_t v) {
  p[0] = (uint8_t)v; p[1] = (uint8_t)(v >> 8); p[2] = (uint8_t)(v >> 16); p[3] = (uint8_t)(v >> 24);
}

static int read_full(int fd, void *buf, size_t n) {
  uint8_t *p = (uint8_t *)buf;
  while (n > 0) {
    ssize_t r = read(fd, p, n);
    if (r <= 0) {
      if (r < 0 && errno == EINTR) continue;
      return -1;
    }
    p += r; n -= (size_t)r;
  }
  return 0;
}

static int write_full(int fd, const void *buf, size_t n) {
  const uint8_t *p = (const uint8_t *)buf;
  while (n > 0) {
    ssize_t w = write(fd, p, n);
    if (w <= 0) {
      if (w < 0 && errno == EINTR) continue;
      return -1;
    }
    p += w; n -= (size_t)w;
  }
  return 0;
}

static int send_frame(int fd, uint32_t id, uint8_t status, const void *payload, size_t plen) {
  if (plen + 5 > MAX_FRAME) return -1;
  uint8_t hdr[9];
  wr32(hdr + 0, (uint32_t)(5 + plen));
  wr32(hdr + 4, id);
  hdr[8] = status;
  if (write_full(fd, hdr, 9) != 0) return -1;
  if (plen > 0 && write_full(fd, payload, plen) != 0) return -1;
  return 0;
}

/* ---- Per-connection overlay mirror for comment-insensitive export hashing ---- */
typedef struct { char *path; uint8_t *data; size_t size; } Ov;
typedef struct {
  fiat *eng;
  Ov *ovs; int novs, ocap;
  char *last_root;
  uint64_t last_hash;
  int have_good;
  uint64_t builds, cutoffs;
} Conn;

static void conn_put(Conn *c, const char *path, const uint8_t *data, size_t n) {
  for (int i = 0; i < c->novs; i++) {
    if (!strcmp(c->ovs[i].path, path)) {
      free(c->ovs[i].data);
      c->ovs[i].data = malloc(n + 1);
      if (n) memcpy(c->ovs[i].data, data, n);
      c->ovs[i].data[n] = 0;
      c->ovs[i].size = n;
      return;
    }
  }
  if (c->novs == c->ocap) {
    c->ocap = c->ocap ? c->ocap * 2 : 8;
    c->ovs = realloc(c->ovs, (size_t)c->ocap * sizeof(Ov));
  }
  char *pc = malloc(strlen(path) + 1); strcpy(pc, path);
  uint8_t *dc = malloc(n + 1); if (n) memcpy(dc, data, n); dc[n] = 0;
  c->ovs[c->novs++] = (Ov){pc, dc, n};
}

static void conn_drop(Conn *c, const char *path) {
  for (int i = 0; i < c->novs; i++) {
    if (!strcmp(c->ovs[i].path, path)) {
      free(c->ovs[i].path); free(c->ovs[i].data);
      c->ovs[i] = c->ovs[--c->novs];
      return;
    }
  }
}

static uint64_t fnv_mix(uint64_t h, uint8_t b) { return (h ^ b) * 1099511628211ULL; }

/* Hash a file's non-comment, non-blank-whitespace tokens + recursively hash `include "..."` targets. */
static int hash_unit(Conn *c, const char *path, uint64_t *h, int depth) {
  if (depth > 32) return 0;
  uint8_t *buf = NULL; size_t n = 0; int owned = 0;
  for (int i = 0; i < c->novs; i++) {
    if (!strcmp(c->ovs[i].path, path)) { buf = c->ovs[i].data; n = c->ovs[i].size; break; }
  }
  if (!buf) {
    FILE *fp = fopen(path, "rb");
    if (!fp) return -1;
    fseek(fp, 0, SEEK_END); long sz = ftell(fp); fseek(fp, 0, SEEK_SET);
    if (sz < 0) { fclose(fp); return -1; }
    buf = malloc((size_t)sz + 1);
    n = fread(buf, 1, (size_t)sz, fp);
    buf[n] = 0; fclose(fp); owned = 1;
  }

  /* Strip `;...` comments and normalize whitespace outside strings */
  size_t i = 0;
  char dir[512];
  const char *sl = strrchr(path, '/');
  size_t dlen = sl ? (size_t)(sl - path + 1) : 0;
  if (dlen >= sizeof dir) dlen = sizeof dir - 1;
  memcpy(dir, path, dlen); dir[dlen] = 0;

  while (i < n) {
    /* Process one line */
    size_t ls = i;
    while (i < n && buf[i] != '\n') i++;
    size_t le = i;
    if (i < n && buf[i] == '\n') i++;

    /* Skip leading whitespace */
    while (ls < le && (buf[ls] == ' ' || buf[ls] == '\t' || buf[ls] == '\r')) ls++;
    if (ls == le || buf[ls] == ';') continue;

    /* Detect include "..." or with "..." to hash transitive dependencies */
    size_t kwlen = 0;
    if (le - ls > 9 && !memcmp(buf + ls, "include ", 8)) kwlen = 8;
    else if (le - ls > 6 && !memcmp(buf + ls, "with ", 5)) kwlen = 5;
    if (kwlen) {
      size_t q = ls + kwlen;
      while (q < le && (buf[q] == ' ' || buf[q] == '\t')) q++;
      if (q < le && buf[q] == '"') {
        size_t q2 = q + 1;
        while (q2 < le && buf[q2] != '"') q2++;
        if (q2 < le) {
          char inc[512];
          size_t il = q2 - (q + 1);
          if (buf[q + 1] == '/') {
            if (il >= sizeof inc) il = sizeof inc - 1;
            memcpy(inc, buf + q + 1, il); inc[il] = 0;
          } else {
            size_t dl = strlen(dir);
            if (dl >= sizeof inc) dl = sizeof inc - 1;
            if (il >= sizeof inc - dl) il = sizeof inc - dl - 1;
            memcpy(inc, dir, dl);
            memcpy(inc + dl, buf + q + 1, il);
            inc[dl + il] = 0;
          }
          hash_unit(c, inc, h, depth + 1);
        }
      }
    }

    int in_str = 0;
    for (size_t k = ls; k < le; k++) {
      uint8_t ch = buf[k];
      if (in_str) {
        *h = fnv_mix(*h, ch);
        if (ch == '\\' && k + 1 < le) { *h = fnv_mix(*h, buf[++k]); }
        else if (ch == '"') in_str = 0;
      } else {
        if (ch == ';') break;
        if (ch == '"') { in_str = 1; *h = fnv_mix(*h, ch); }
        else if (ch == ' ' || ch == '\t' || ch == '\r') { *h = fnv_mix(*h, ' '); }
        else *h = fnv_mix(*h, ch);
      }
    }
    *h = fnv_mix(*h, '\n');
  }
  if (owned) free(buf);
  return 0;
}

#include <fcntl.h>
#include <pthread.h>

static int g_listen_fd = -1;

static int64_t fs_open(const char *p, int64_t fl) { return open(p, fl ? (O_WRONLY|O_CREAT|O_TRUNC) : O_RDONLY, 0755); }
static int64_t fs_read(int64_t h, void *b, int64_t n) { return read((int)h, b, (size_t)n); }
static int64_t fs_write(int64_t h, const void *b, int64_t n) { return write((int)h, b, (size_t)n); }
static int64_t fs_close(int64_t h) { return close((int)h); }

static void handle_client(int cfd) {
  Conn c;
  memset(&c, 0, sizeof c);
  fiat_dev fs_dev;
  memset(&fs_dev, 0, sizeof fs_dev);
  fs_dev.open = fs_open; fs_dev.read = fs_read; fs_dev.write = fs_write; fs_dev.close = fs_close;
  c.eng = fiat_new(&fs_dev);
  if (!c.eng) return;

  for (;;) {
    uint8_t hdr[9];
    if (read_full(cfd, hdr, 9) != 0) break;
    uint32_t rest = rd32(hdr + 0);
    uint32_t id = rd32(hdr + 4);
    uint8_t op = hdr[8];
    if (rest < 5 || rest > MAX_FRAME) {
      send_frame(cfd, id, ST_BAD, "frame too large", 15);
      break;
    }
    size_t plen = (size_t)(rest - 5);
    uint8_t *pay = malloc(plen + 1);
    if (!pay) break;
    if (plen > 0 && read_full(cfd, pay, plen) != 0) { free(pay); break; }
    pay[plen] = 0;

    if (op == OP_HELLO) {
      if (plen != 4) { send_frame(cfd, id, ST_BAD, NULL, 0); }
      else {
        uint32_t abi = rd32(pay);
        uint8_t rep[4]; wr32(rep, FIAT_ABI);
        send_frame(cfd, id, abi == FIAT_ABI ? ST_OK : ST_BAD, rep, 4);
      }
    } else if (op == OP_PUT) {
      uint8_t *nul = memchr(pay, 0, plen);
      if (!nul) { send_frame(cfd, id, ST_BAD, NULL, 0); }
      else {
        const char *path = (const char *)pay;
        const uint8_t *text = nul + 1;
        size_t tlen = plen - (size_t)(text - pay);
        fiat_put(c.eng, path, text, (int64_t)tlen);
        conn_put(&c, path, text, tlen);
        send_frame(cfd, id, ST_OK, NULL, 0);
      }
    } else if (op == OP_DROP) {
      const char *path = (const char *)pay;
      fiat_drop(c.eng, path);
      conn_drop(&c, path);
      send_frame(cfd, id, ST_OK, NULL, 0);
    } else if (op == OP_BUILD) {
      const char *root = (const char *)pay;
      uint64_t h = 14695981039346656037ULL;
      int hok = hash_unit(&c, root, &h, 0);
      if (hok == 0 && c.have_good && c.last_root && !strcmp(c.last_root, root) && c.last_hash == h) {
        c.cutoffs++;
        uint8_t rep[4]; wr32(rep, 0);
        send_frame(cfd, id, ST_OK, rep, 4);
      } else {
        c.builds++;
        int64_t rc = fiat_build(c.eng, root);
        if (rc == 0) {
          c.have_good = 1;
          c.last_hash = h;
          free(c.last_root);
          c.last_root = malloc(strlen(root) + 1);
          strcpy(c.last_root, root);
          uint8_t rep[4]; wr32(rep, 0);
          send_frame(cfd, id, ST_OK, rep, 4);
        } else {
          fiat_bytes d = fiat_diag(c.eng);
          send_frame(cfd, id, ST_FAIL, d.data, (size_t)d.size);
        }
      }
    } else if (op == OP_OUT) {
      fiat_bytes b = fiat_out(c.eng);
      send_frame(cfd, id, ST_OK, b.data, (size_t)b.size);
    } else if (op == OP_DIAG) {
      fiat_bytes b = fiat_diag(c.eng);
      send_frame(cfd, id, ST_OK, b.data, (size_t)b.size);
    } else if (op == OP_NAMES) {
      fiat_bytes b = fiat_names(c.eng);
      send_frame(cfd, id, ST_OK, b.data, (size_t)b.size);
    } else if (op == OP_RELOCS) {
      fiat_bytes b = fiat_relocs(c.eng);
      send_frame(cfd, id, ST_OK, b.data, (size_t)b.size);
    } else if (op == OP_TRACE) {
      char tbuf[128];
      int tn = snprintf(tbuf, sizeof tbuf, "builds %llu\ncutoffs %llu\n",
                        (unsigned long long)c.builds, (unsigned long long)c.cutoffs);
      send_frame(cfd, id, ST_OK, tbuf, (size_t)tn);
    } else if (op == OP_CANCEL) {
      send_frame(cfd, id, ST_OK, NULL, 0);
    } else if (op == OP_SHUT) {
      send_frame(cfd, id, ST_OK, NULL, 0);
      g_stop = 1;
      if (g_listen_fd >= 0) shutdown(g_listen_fd, SHUT_RDWR);
      free(pay);
      break;
    } else {
      send_frame(cfd, id, ST_BAD, NULL, 0);
    }
    free(pay);
  }

  for (int i = 0; i < c.novs; i++) { free(c.ovs[i].path); free(c.ovs[i].data); }
  free(c.ovs);
  free(c.last_root);
  fiat_free(c.eng);
}

static void *client_thread(void *arg) {
  int cfd = (int)(intptr_t)arg;
  handle_client(cfd);
  close(cfd);
  return NULL;
}

int main(int argc, char **argv) {
  const char *sock_path = getenv("FIAT_SOCK");
  if (argc > 1) sock_path = argv[1];
  if (!sock_path || !*sock_path) {
    mkdir(".fiat", 0700);
    sock_path = ".fiat/sock";
  }

  signal(SIGPIPE, SIG_IGN);
  signal(SIGINT, on_sig);
  signal(SIGTERM, on_sig);

  int sfd = socket(AF_UNIX, SOCK_STREAM, 0);
  if (sfd < 0) { perror("fiatd: socket"); return 1; }
  g_listen_fd = sfd;
  struct sockaddr_un addr;
  memset(&addr, 0, sizeof addr);
  addr.sun_family = AF_UNIX;
  if (strlen(sock_path) >= sizeof addr.sun_path) {
    fprintf(stderr, "fiatd: socket path too long\n"); close(sfd); return 1;
  }
  strcpy(addr.sun_path, sock_path);
  unlink(sock_path);
  if (bind(sfd, (struct sockaddr *)&addr, sizeof addr) != 0) {
    perror("fiatd: bind"); close(sfd); return 1;
  }
  chmod(sock_path, 0600);
  if (listen(sfd, 16) != 0) {
    perror("fiatd: listen"); unlink(sock_path); close(sfd); return 1;
  }

  while (!g_stop) {
    int cfd = accept(sfd, NULL, NULL);
    if (cfd < 0) {
      if (errno == EINTR) continue;
      break;
    }
    pthread_t th;
    if (pthread_create(&th, NULL, client_thread, (void *)(intptr_t)cfd) == 0) {
      pthread_detach(th);
    } else {
      handle_client(cfd);
      close(cfd);
    }
  }

  close(sfd);
  unlink(sock_path);
  return 0;
}
