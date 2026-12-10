/* fiat0.c - Fiat stage 0: the bootstrap and reference CLI. One file, C99, libc only.
 *     cc -std=c99 -O2 -Wall -Wextra -o fiat0 seed/fiat0.c
 *     fiat0 [OPTION...] IN.fi OUT [ARG...]
 * Options:
 *   --with RULES.fi   overlay rules (repeatable, SPEC 12)
 *   --stats           print round/cell/size summary
 *   --listing         print multi-layer expansion listing
 *   --trace FILE      write JSON Lines execution trace (SPEC 11)
 *   --why QUERY       explain 0xADDR, path:LINE, or NAME from trace (SPEC 11)
 *   --provenance FILE write deterministic JSON provenance (SPEC 13.1)
 *   --provenance-note embed deterministic provenance as .note.fiat.provenance in ELF64 output
 *   --dwarf           embed DWARF v4 .debug_line/.debug_info/.debug_abbrev in ELF64 output
 *   --coverage        report overlay rule hit counts and @for staleness (SPEC 12)
 *   --names FILE      write decreed names (name value k cls)
 *   --probe LIB.fi    interactive single-statement probe for tools/dis.py
 *   --session         interactive virtual-file session with SPEC 10.1 cell memo
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <sys/stat.h>
typedef int64_t i64; typedef uint64_t u64;

/* ---------------------------------------------------------------- SHA-256 (FIPS 180-4) */
static void sha256_hex(const void *data, size_t len, char out[65]) {
  static const uint32_t K[64] = {
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
  };
  uint32_t h[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
  const unsigned char *p = (const unsigned char *)data;
  size_t total = ((len + 9 + 63) / 64) * 64;
  unsigned char *buf = calloc(1, total);
  if (!buf) exit(2);
  if (len) memcpy(buf, p, len);
  buf[len] = 0x80;
  u64 bits = (u64)len * 8;
  for (int i = 0; i < 8; i++) buf[total - 1 - i] = (unsigned char)(bits >> (8 * i));
  for (size_t off = 0; off < total; off += 64) {
    uint32_t w[64];
    for (int i = 0; i < 16; i++)
      w[i] = ((uint32_t)buf[off+4*i]<<24)|((uint32_t)buf[off+4*i+1]<<16)|((uint32_t)buf[off+4*i+2]<<8)|buf[off+4*i+3];
    for (int i = 16; i < 64; i++) {
      uint32_t s0 = ((w[i-15]>>7)|(w[i-15]<<25)) ^ ((w[i-15]>>18)|(w[i-15]<<14)) ^ (w[i-15]>>3);
      uint32_t s1 = ((w[i-2]>>17)|(w[i-2]<<15)) ^ ((w[i-2]>>19)|(w[i-2]<<13)) ^ (w[i-2]>>10);
      w[i] = w[i-16] + s0 + w[i-7] + s1;
    }
    uint32_t a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],hh=h[7];
    for (int i = 0; i < 64; i++) {
      uint32_t S1 = ((e>>6)|(e<<26)) ^ ((e>>11)|(e<<21)) ^ ((e>>25)|(e<<7));
      uint32_t ch = (e & f) ^ ((~e) & g);
      uint32_t t1 = hh + S1 + ch + K[i] + w[i];
      uint32_t S0 = ((a>>2)|(a<<30)) ^ ((a>>13)|(a<<19)) ^ ((a>>22)|(a<<10));
      uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
      uint32_t t2 = S0 + maj;
      hh=g; g=f; f=e; e=d+t1; d=c; c=b; b=a; a=t1+t2;
    }
    h[0]+=a; h[1]+=b; h[2]+=c; h[3]+=d; h[4]+=e; h[5]+=f; h[6]+=g; h[7]+=hh;
  }
  free(buf);
  for (int i = 0; i < 8; i++) sprintf(out + 8 * i, "%08x", h[i]);
  out[64] = 0;
}

/* ---------------------------------------------------------------- memory: P lives for ever, S for one cell */
typedef struct { char *p; size_t left; char *base; size_t cap; } Arena;
static Arena P, S;
static void *grab(Arena *a, size_t n) {
  n = (n + 15) & ~(size_t)15;
  if (n > a->left) {
    size_t c = n > (1u << 20) ? n : (1u << 20);
    char *b = malloc(c + 16); if (!b) { fputs("fiat: out of memory\n", stderr); exit(2); }
    *(char **)b = a->base; a->base = b; a->p = b + 16; a->left = a->cap = c;
  }
  void *r = a->p; a->p += n; a->left -= n; return memset(r, 0, n);
}
static void wipe(Arena *a) {
  if (!a->base) return;
  for (char *b = *(char **)a->base; b;) { char *n = *(char **)b; free(b); b = n; }
  *(char **)a->base = 0; a->p = a->base + 16; a->left = a->cap;
}
#define NEW(a, T, n) ((T *)grab(&(a), sizeof(T) * (size_t)(n)))
typedef struct { char *d; size_t n, cap; } Buf;
static void put(Buf *b, const void *d, size_t n) {
  if (!n) return;
  if (b->n + n > b->cap) { b->cap = (b->n + n) * 2 + 64; b->d = realloc(b->d, b->cap); if (!b->d) exit(2); }
  memcpy(b->d + b->n, d, n); b->n += n;
}
static void putc_(Buf *b, char c) { put(b, &c, 1); }
static void puts_(Buf *b, const char *s) { put(b, s, strlen(s)); }
static void put_json_str(Buf *b, const char *s, size_t n) {
  putc_(b, '"');
  for (size_t i = 0; i < n; i++) {
    unsigned char c = (unsigned char)s[i];
    if (c == '"' || c == '\\') { putc_(b, '\\'); putc_(b, (char)c); }
    else if (c == '\n') puts_(b, "\\n");
    else if (c == '\r') puts_(b, "\\r");
    else if (c == '\t') puts_(b, "\\t");
    else if (c < 0x20) { char t[8]; sprintf(t, "\\u%04x", c); puts_(b, t); }
    else putc_(b, (char)c);
  }
  putc_(b, '"');
}

/* ---------------------------------------------------------------- symbols, tokens, values */
typedef struct Sym Sym; typedef struct Tok Tok; typedef struct Rule Rule; typedef struct Node Node; typedef struct Shape Shape;
enum { NUM, STR, ID, OP, POS, GRP };
typedef struct { Tok *t; int n; } Span;
struct Tok { int k, n; i64 v; union { Sym *s; const char *b; Tok *g; } u; };
enum { UNK, INT, BYTES };
typedef struct { int st, k; i64 v; const char *b; Sym *cls; } Val;
struct Sym {
  char *name; int len; u64 hash; Sym *next;
  Val val, old; int round;
  Rule *rules, *over; int rround;
  int ghost; Val gval, glast; int ground, gflow;
  int floor;
  char *file; i64 filen; int loaded;
  char *unit_d; i64 unit_n; int has_unit;
};
static Sym *tab[1 << 14];
static Sym *intern(const char *s, int n) {
  u64 h = 14695981039346656037u; for (int i = 0; i < n; i++) h = (h ^ (unsigned char)s[i]) * 1099511628211u;
  Sym **b = &tab[h & ((1 << 14) - 1)];
  for (Sym *x = *b; x; x = x->next) if (x->hash == h && x->len == n && !memcmp(x->name, s, (size_t)n)) return x;
  Sym *x = NEW(P, Sym, 1); x->name = NEW(P, char, n + 1); memcpy(x->name, s, (size_t)n);
  x->len = n; x->hash = h; x->next = *b; return *b = x;
}
static Sym *sy(const char *s) { return intern(s, (int)strlen(s)); }
static int many(Sym *s) { return s->len > 3 && !strcmp(s->name + s->len - 3, "..."); }
typedef struct { const char *file; int line; } Where;

/* Annotations (SPEC 13): inert metadata attached to the next non-annotation line */
typedef struct Note { const char *head; const char **args; int na; struct Note *next; } Note;

/* Virtual files (for --session) and input SHA-256 tracking (for --provenance) */
typedef struct VFile { char *path; char *data; i64 len; struct VFile *next; } VFile;
static VFile *vfiles;
typedef struct InputRec { char *path; char sha[65]; struct InputRec *next; } InputRec;
static InputRec *inputs_head;
static void record_input(const char *path, const char *data, i64 len) {
  for (InputRec *r = inputs_head; r; r = r->next) if (!strcmp(r->path, path)) return;
  InputRec *r = NEW(P, InputRec, 1);
  r->path = NEW(P, char, strlen(path) + 1); strcpy(r->path, path);
  sha256_hex(data, (size_t)len, r->sha);
  r->next = inputs_head; inputs_head = r;
}

static Buf errs; static Where at;
static int session_mode, session_die;
static char session_err[1024];
static void say(Buf *b, const char *f, ...) { char t[1024]; va_list a; va_start(a, f); int n = vsnprintf(t, sizeof t, f, a); va_end(a); put(b, t, (size_t)(n < 1023 ? n : 1023)); }
#define ERR(...) (say(&errs, "%s:%d: ", at.file, at.line), say(&errs, __VA_ARGS__), say(&errs, "\n"))
static void die(Where w, const char *m) {
  if (session_mode) {
    if (w.file) snprintf(session_err, sizeof session_err, "%s:%d: %s", w.file, w.line, m);
    else snprintf(session_err, sizeof session_err, "%s", m);
    session_die = 1;
    return;
  }
  if (w.file) fprintf(stderr, "fiat: %s:%d: %s\n", w.file, w.line, m);
  else fprintf(stderr, "fiat: %s\n", m);
  exit(1);
}

static Sym *k_end, *k_else, *k_if, *k_rule, *k_let, *k_emit, *k_fill, *k_org, *k_assert, *k_ghost, *k_next, *k_include, *k_with, *k_use, *k_as, *k_bytes, *k_known, *k_has, *k_last, *k_fits, *k_len, *k_file, *k_arg,
  *o_arrow, *o_bar, *o_colon, *o_comma, *o_lb, *o_rb, *o_lp, *o_rp, *o_dollar, *o_eq, *o_q, *o_at, *o_minus, *o_tilde, *o_bang;
static int is(Tok t, int k, Sym *s) { return t.k == k && t.u.s == s; }
static int sameT(Tok *a, int n, Tok *b, int m) {
  if (n != m) return 0;
  for (int i = 0; i < n; i++) {
    if (a[i].k != b[i].k) return 0;
    switch (a[i].k) {
      case NUM: case POS: if (a[i].v != b[i].v) return 0; break;
      case ID: case OP: if (a[i].u.s != b[i].u.s) return 0; break;
      case STR: if (a[i].n != b[i].n || memcmp(a[i].u.b, b[i].u.b, (size_t)a[i].n)) return 0; break;
      case GRP: if (!sameT(a[i].u.g, a[i].n, b[i].u.g, b[i].n)) return 0; break;
    }
  }
  return 1;
}
static void show_span(Buf *b, Span t) {
  for (int i = 0; i < t.n; i++) {
    if (i) putc_(b, ' ');
    Tok x = t.t[i];
    if (x.k == NUM) say(b, "%lld", (long long)x.v);
    else if (x.k == POS) say(b, "$");
    else if (x.k == ID || x.k == OP) puts_(b, x.u.s->name);
    else if (x.k == STR) { putc_(b, '"'); put(b, x.u.b, (size_t)x.n); putc_(b, '"'); }
    else if (x.k == GRP) { putc_(b, '('); show_span(b, (Span){x.u.g, x.n}); putc_(b, ')'); }
  }
}
static char *span_str(Arena *a, Span t) {
  Buf b = {0}; show_span(&b, t); putc_(&b, 0);
  char *r = grab(a, b.n); memcpy(r, b.d, b.n); free(b.d); return r;
}

/* ---------------------------------------------------------------- source */
typedef struct { Span t; Where w; Note *notes; } Line;
static Line *L; static int nL, capL;
static int want_provenance;
static char *slurp(const char *path, i64 *n) {
  for (VFile *v = vfiles; v; v = v->next) {
    if (!strcmp(v->path, path)) { *n = v->len; return v->data; }
  }
  FILE *f = fopen(path, "rb"); if (!f) return 0;
  Buf b = {0}; char t[65536]; size_t k; while ((k = fread(t, 1, sizeof t, f)) > 0) put(&b, t, k);
  fclose(f); put(&b, "", 1); *n = (i64)b.n - 1;
  if (want_provenance) record_input(path, b.d, *n);
  return b.d;
}
static int idc(int c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' || c == '.'; }
static int hexv(int c) { return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : 99; }
static Span lex(const char *s, const char *e, Where w) {
  Tok *o = NEW(P, Tok, e - s + 1); int n = 0;
  while (s < e) {
    unsigned char c = (unsigned char)*s;
    if (c == ' ' || c == '\t' || c == '\r') { s++; continue; }
    if (c == ';') break;
    Tok t = {0}; const char *b = s;
    if (c >= '0' && c <= '9') {
      int base = 10; const char *d = s;
      if (c == '0' && s + 2 < e && (s[1] | 32) == 'x' && (hexv(s[2]) < 16 || s[2] == '_')) base = 16, d = s + 2;
      else if (c == '0' && s + 2 < e && (s[1] | 32) == 'b' && (s[2] == '0' || s[2] == '1' || s[2] == '_')) base = 2, d = s + 2;
      u64 v = 0; while (d < e && (*d == '_' || hexv(*d) < base)) { if (*d != '_') v = v * (u64)base + (u64)hexv(*d); d++; }
      t.k = NUM; t.v = (i64)v; s = d;
    } else if (idc(c)) { while (s < e && idc((unsigned char)*s)) s++; t.k = ID; t.u.s = intern(b, (int)(s - b)); }
    else if (c == '"') {
      for (s++; s < e && *s != '"'; s++) {}
      if (s == e) { die(w, "bad character '\"'"); return (Span){o, 0}; }
      t.k = STR; t.u.b = b + 1; t.n = (int)(s - b - 1); s++;
    } else if (c == '\'' && s + 2 < e && s[1] != '\'' && s[2] == '\'') { t.k = NUM; t.v = (unsigned char)s[1]; s += 3; }
    else {
      static const char *two[] = {"=>", "<<", ">>", "==", "!=", "<=", ">="}; int l = 0;
      for (int i = 0; i < 7; i++) if (s + 1 < e && s[0] == two[i][0] && s[1] == two[i][1]) l = 2;
      if (!l && strchr("-+*/%&|^~!<>=()[],:$@#{}?", c)) l = 1;
      if (!l) { die(w, "bad character"); return (Span){o, 0}; }
      t.k = OP; t.u.s = intern(s, l); s += l;
    }
    o[n++] = t;
  }
  return (Span){o, n};
}
static Note *parse_note(Span t) {
  Note *nt = NEW(P, Note, 1);
  nt->head = t.t[1].u.s->name;
  nt->na = t.n - 2;
  if (nt->na > 0) {
    nt->args = NEW(P, const char *, nt->na);
    for (int i = 0; i < nt->na; i++) {
      Tok x = t.t[i + 2];
      if (x.k == STR) { char *c = NEW(P, char, x.n + 1); memcpy(c, x.u.b, (size_t)x.n); nt->args[i] = c; }
      else if (x.k == ID || x.k == OP) nt->args[i] = x.u.s->name;
      else if (x.k == NUM) { char *c = NEW(P, char, 32); snprintf(c, 32, "%lld", (long long)x.v); nt->args[i] = c; }
      else nt->args[i] = "";
    }
  }
  return nt;
}
static void load_unit(const char *path, Sym *prefix, Where w, int depth);
static char **src_overs; static int nsrc_overs, cap_src_overs, loading_overlay;
static void load(const char *path, int depth) {
  i64 n; char *d = slurp(path, &n);
  if (!d) { char m[600]; snprintf(m, sizeof m, "cannot read %s", path); die((Where){0, 0}, m); return; }
  if (depth > 64) { die((Where){path, 1}, "include cycle"); return; }
  char *own = sy(path)->name; int line = 0;
  Note *held = 0, **held_tail = &held;
  for (char *s = d, *e = d + n; s <= e && !session_die;) {
    char *q = memchr(s, '\n', (size_t)(e - s)); if (!q) q = e;
    Where w = {own, ++line}; Span t = lex(s, q, w); s = q + 1;
    if (!t.n || session_die) continue;
    if (is(t.t[0], OP, o_at)) {
      if (t.n < 2 || t.t[1].k != ID) { die(w, "an annotation is @word ..."); return; }
      Note *nt = parse_note(t); *held_tail = nt; held_tail = &nt->next; continue;
    }
    if (is(t.t[0], ID, k_include)) {
      held = 0; held_tail = &held;
      if (t.n != 2 || t.t[1].k != STR) { die(w, "include \"path\""); return; }
      char p[1024]; const char *sl = strrchr(path, '/'); int dl = t.t[1].u.b[0] == '/' || !sl ? 0 : (int)(sl - path + 1);
      snprintf(p, sizeof p, "%.*s%.*s", dl, path, t.t[1].n, t.t[1].u.b); load(p, depth + 1); continue;
    }
    if (is(t.t[0], ID, k_use) && t.n >= 2 && t.t[1].k == STR) {
      held = 0; held_tail = &held;
      if (t.n != 4 || !is(t.t[2], ID, k_as) || t.t[3].k != ID) { die(w, "use \"path\" as P"); return; }
      char p[1024]; const char *sl = strrchr(path, '/'); int dl = t.t[1].u.b[0] == '/' || !sl ? 0 : (int)(sl - path + 1);
      snprintf(p, sizeof p, "%.*s%.*s", dl, path, t.t[1].n, t.t[1].u.b);
      load_unit(p, t.t[3].u.s, w, depth + 1); continue;
    }
    if (nL == capL) L = realloc(L, sizeof *L * (size_t)(capL = capL * 2 + 256));
    L[nL++] = (Line){t, w, held}; held = 0; held_tail = &held;
  }
}

/* ---------------------------------------------------------------- blocks */
typedef struct { Node *n; int c, cap; } Nodes;
typedef struct { int lit; Tok t; Sym *cap, *cls; } Pat;
typedef struct { Span guard; Nodes body; } Arm;
struct Rule { Pat *pat; int np, na; Arm *arm; Rule *older; int over; Where w; Note *notes; char *id; char *pat_text; int hits; };
typedef struct Not { Sym *has; Pat *pat; int np; struct Not *next; } Not;
typedef struct { Sym *many; int lo, hi; Not *nots; Pat *pat; int np; } SLine;
struct Shape { SLine *l; int nl; Span guard; Nodes body; Shape *older; Where w; Note *notes; char *id; char *pat_text; int hits; int over; };
enum { STMT, IF, RULE, SHAPE };
struct Node { int k; Span t; Nodes a, b; Rule *r; Shape *sh; Where w; Note *notes; };

static u64 fnv_u64(u64 h, u64 v) { for (int i = 0; i < 8; i++) h = (h ^ ((v >> (8 * i)) & 255)) * 1099511628211u; return h; }
static u64 fnv_str(u64 h, const char *s, size_t n) { for (size_t i = 0; i < n; i++) h = (h ^ (unsigned char)s[i]) * 1099511628211u; return h; }
static u64 hash_span(u64 h, Span t) {
  h = fnv_u64(h, (u64)t.n);
  for (int i = 0; i < t.n; i++) {
    Tok x = t.t[i]; h = fnv_u64(h, (u64)x.k);
    if (x.k == NUM || x.k == POS) h = fnv_u64(h, (u64)x.v);
    else if (x.k == ID || x.k == OP) h = fnv_str(h, x.u.s->name, (size_t)x.u.s->len);
    else if (x.k == STR) h = fnv_str(h, x.u.b, (size_t)x.n);
    else if (x.k == GRP) h = hash_span(h, (Span){x.u.g, x.n});
  }
  return h;
}
static u64 hash_nodes(u64 h, Nodes v) {
  h = fnv_u64(h, (u64)v.c);
  for (int i = 0; i < v.c; i++) {
    Node *n = &v.n[i]; h = fnv_u64(h, (u64)n->k);
    h = hash_span(h, n->t);
    if (n->k == IF) { h = hash_nodes(h, n->a); h = hash_nodes(h, n->b); }
  }
  return h;
}
static u64 hash_pat(u64 h, Pat *p, int np) {
  h = fnv_u64(h, (u64)np);
  for (int i = 0; i < np; i++) {
    h = fnv_u64(h, (u64)p[i].lit);
    if (p[i].lit) h = hash_span(h, (Span){&p[i].t, 1});
    else {
      h = fnv_str(h, p[i].cap->name, (size_t)p[i].cap->len);
      if (p[i].cls) h = fnv_str(h, p[i].cls->name, (size_t)p[i].cls->len);
    }
  }
  return h;
}
static char *pat_to_str(Pat *p, int np) {
  Buf b = {0};
  for (int i = 0; i < np; i++) {
    if (i) putc_(&b, ' ');
    if (p[i].lit) show_span(&b, (Span){&p[i].t, 1});
    else { puts_(&b, p[i].cap->name); if (p[i].cls) { putc_(&b, ':'); puts_(&b, p[i].cls->name); } }
  }
  putc_(&b, 0); char *r = grab(&P, b.n); memcpy(r, b.d, b.n); free(b.d); return r;
}
static void finalize_rule(Rule *r, Where w, Note *notes) {
  r->w = w; r->notes = notes; r->pat_text = pat_to_str(r->pat, r->np);
  u64 h = 14695981039346656037u;
  h = hash_pat(h, r->pat, r->np);
  for (int i = 0; i < r->na; i++) { h = hash_span(h, r->arm[i].guard); h = hash_nodes(h, r->arm[i].body); }
  const char *hd = r->pat[0].t.u.s->name;
  r->id = NEW(P, char, strlen(hd) + 12);
  sprintf(r->id, "%s@%08x", hd, (unsigned)(h ^ (h >> 32)));
}
static void finalize_shape(Shape *s, Where w, Note *notes) {
  s->w = w; s->notes = notes;
  Buf b = {0}; u64 h = 14695981039346656037u;
  for (int i = 0; i < s->nl; i++) {
    if (i) puts_(&b, " / ");
    if (s->l[i].many) {
      puts_(&b, s->l[i].many->name);
      if (s->l[i].hi >= 0) say(&b, " %d, %d", s->l[i].lo, s->l[i].hi);
      h = fnv_str(h, s->l[i].many->name, (size_t)s->l[i].many->len);
      h = fnv_u64(h, (u64)s->l[i].lo); h = fnv_u64(h, (u64)s->l[i].hi);
    } else {
      char *ps = pat_to_str(s->l[i].pat, s->l[i].np); puts_(&b, ps);
      h = hash_pat(h, s->l[i].pat, s->l[i].np);
    }
  }
  putc_(&b, 0); s->pat_text = grab(&P, b.n); memcpy(s->pat_text, b.d, b.n); free(b.d);
  h = hash_span(h, s->guard); h = hash_nodes(h, s->body);
  s->id = NEW(P, char, 20); sprintf(s->id, "shape@%08x", (unsigned)(h ^ (h >> 32)));
}

static Node *add(Nodes *v, Node n) {
  if (v->c == v->cap) v->n = realloc(v->n, sizeof(Node) * (size_t)(v->cap = v->cap * 2 + 4));
  if (n.k == STMT && n.t.n > 1 && is(n.t.t[0], ID, k_ghost) && n.t.t[1].k == ID) n.t.t[1].u.s->ghost = 1;
  v->n[v->c] = n; return &v->n[v->c++];
}
static Pat *pattern(Span t, int *np, Where w) {
  if (!t.n || t.t[0].k != ID) { die(w, "a rule begins with a word"); *np = 0; return 0; }
  Pat *p = NEW(P, Pat, t.n); int n = 0; p[n++] = (Pat){1, t.t[0], 0, 0};
  for (int i = 1; i < t.n; i++) {
    Tok x = t.t[i];
    if (x.k == ID) {
      Pat q = {0, x, x.u.s, 0};
      if (i + 2 < t.n && is(t.t[i+1], OP, o_colon) && t.t[i+2].k == ID) { q.cls = t.t[i+2].u.s; i += 2; }
      p[n++] = q;
    } else if (x.k == STR) { Tok y = {0}; y.k = ID; y.u.s = intern(x.u.b, x.n); p[n++] = (Pat){1, y, 0, 0}; }
    else p[n++] = (Pat){1, x, 0, 0};
  }
  *np = n; return p;
}
static int find(Span t, Sym *op) { for (int i = 0; i < t.n; i++) if (is(t.t[i], OP, op)) return i; return -1; }
static Span cut(Span t, int a, int b) { return (Span){t.t + a, b > a ? b - a : 0}; }
static int at_end(int p) { return p < nL && L[p].t.n == 1 && is(L[p].t.t[0], ID, k_end); }
static int begins(int p, int k, Sym *s) { return p < nL && is(L[p].t.t[0], k, s); }
static int parse(Nodes *out, int p, int inner) {
  while (p < nL && !session_die) {
    Span t = L[p].t; Where w = L[p].w; Note *notes = L[p].notes; Tok h = t.t[0];
    if (inner && (is(h, ID, k_end) || is(h, ID, k_else) || is(h, OP, o_bar))) return p;
    if (!inner && !loading_overlay && is(h, ID, k_with)) {
      if (t.n != 2 || t.t[1].k != STR) { die(w, "with \"path\""); return p; }
      char fp[1024]; const char *sl = w.file ? strrchr(w.file, '/') : 0;
      int dl = t.t[1].u.b[0] == '/' || !sl ? 0 : (int)(sl - w.file + 1);
      snprintf(fp, sizeof fp, "%.*s%.*s", dl, w.file ? w.file : "", t.t[1].n, t.t[1].u.b);
      char *cp = NEW(P, char, strlen(fp) + 1); strcpy(cp, fp);
      if (nsrc_overs == cap_src_overs) src_overs = realloc(src_overs, sizeof *src_overs * (size_t)(cap_src_overs = cap_src_overs * 2 + 16));
      src_overs[nsrc_overs++] = cp;
      p++; continue;
    }
    if (is(h, ID, k_if)) {
      Node n = {0}; n.k = IF; n.t = cut(t, 1, t.n); n.w = w; n.notes = notes; p = parse(&n.a, p + 1, 1);
      if (begins(p, ID, k_else)) p = parse(&n.b, p + 1, 1);
      if (!at_end(p)) { die(w, "block has no end"); return p; }
      p++; add(out, n);
    } else if (is(h, ID, k_rule)) {
      Node n = {0}; n.w = w; n.notes = notes; int a = find(t, o_arrow);
      if (t.n == 1) {
        int q = p + 1; while (q < nL && !begins(q, OP, o_arrow)) q++;
        if (q == nL) { die(w, "shape has no =>"); return p; }
        Shape *s = NEW(P, Shape, 1); s->nl = q - p - 1; s->l = NEW(P, SLine, s->nl + 1);
        int raw = s->nl; s->nl = 0;
        for (int i = 0; i < raw && !session_die; i++) {
          Span x = L[p+1+i].t; Where xw = L[p+1+i].w; SLine *l = &s->l[s->nl], *pv = s->nl ? l - 1 : 0;
          if (x.t[0].k == ID && many(x.t[0].u.s)) {
            l->many = x.t[0].u.s; l->hi = -1;
            if (x.n == 4 && x.t[1].k == NUM && is(x.t[2], OP, o_comma) && x.t[3].k == NUM && x.t[1].v >= 0 && x.t[1].v <= x.t[3].v) { l->lo = (int)x.t[1].v; l->hi = x.t[3].v > 1 << 24 ? 1 << 24 : (int)x.t[3].v; }
            else if (x.n != 1) { die(xw, "a gap is NAME... MIN, MAX"); return p; }
          } else if (is(x.t[0], OP, o_bang)) {
            if (!pv || !pv->many || pv->hi < 0) { die(xw, "! follows a gap"); return p; }
            Not *nq = NEW(P, Not, 1); nq->next = pv->nots; pv->nots = nq;
            if (x.n == 3 && is(x.t[1], ID, k_has) && x.t[2].k == ID) nq->has = x.t[2].u.s;
            else if (x.n == 3 && x.t[1].k == ID && is(x.t[2], OP, o_colon)) { nq->pat = NEW(P, Pat, 2); nq->np = 2; nq->pat[0] = (Pat){0, x.t[1], x.t[1].u.s, 0}; nq->pat[1] = (Pat){1, x.t[2], 0, 0}; }
            else nq->pat = pattern(cut(x, 1, x.n), &nq->np, xw);
            continue;
          }
          else if (x.n == 2 && x.t[0].k == ID && is(x.t[1], OP, o_colon)) { l->pat = NEW(P, Pat, 2); l->np = 2; l->pat[0] = (Pat){0, x.t[0], x.t[0].u.s, 0}; l->pat[1] = (Pat){1, x.t[1], 0, 0}; }
          else l->pat = pattern(x, &l->np, xw);
          if (pv && l->many && pv->many) { die(xw, "two open runs in a row"); return p; }
          s->nl++;
        }
        if (session_die) return p;
        if (!s->nl || s->l[0].many || s->l[s->nl-1].many) { die(w, "a shape begins and ends with a statement"); return p; }
        Span g = L[q].t; if (g.n > 1) { if (!is(g.t[1], ID, k_if)) { die(w, "expected => or => if E"); return p; } s->guard = cut(g, 2, g.n); }
        p = parse(&s->body, q + 1, 1); if (!at_end(p)) { die(w, "block has no end"); return p; }
        p++; finalize_shape(s, w, notes); n.k = SHAPE; n.sh = s; add(out, n); continue;
      }
      Rule *r = n.r = NEW(P, Rule, 1); n.k = RULE; Node one = {0}; one.w = w;
      if (a >= 0) {
        r->pat = pattern(cut(t, 1, a), &r->np, w); if (session_die) return p;
        r->arm = NEW(P, Arm, 1); r->na = 1;
        one.t = cut(t, a + 1, t.n); add(&r->arm[0].body, one); p++;
      } else {
        r->pat = pattern(cut(t, 1, t.n), &r->np, w); if (session_die) return p;
        p++;
        int cap = 0; for (int q = p; q < nL && !at_end(q); q++) cap += begins(q, OP, o_bar);
        r->arm = NEW(P, Arm, cap + 1);
        if (!begins(p, OP, o_bar)) { p = parse(&r->arm[0].body, p, 1); r->na = 1; }
        else while (begins(p, OP, o_bar) && !session_die) {
          Arm *m = &r->arm[r->na++]; Span x = L[p].t; int b = find(x, o_arrow);
          if (b >= 0) { m->guard = cut(x, 1, b); one.w = L[p].w; one.t = cut(x, b + 1, x.n); add(&m->body, one); p++; }
          else { m->guard = cut(x, 1, x.n); p = parse(&m->body, p + 1, 1); }
        }
        if (!at_end(p)) { die(w, "block has no end"); return p; }
        p++;
      }
      finalize_rule(r, w, notes); add(out, n);
    } else if (is(h, ID, k_end) || is(h, ID, k_else)) { die(w, h.u.s == k_end ? "stray end" : "stray else"); return p; }
    else { Node n = {0}; n.t = t; n.w = w; n.notes = notes; add(out, n); p++; }
  }
  return p;
}

/* ---------------------------------------------------------------- trace & listing structures (SPEC 11) */
typedef struct { const char *rule_id; int arm; char *guard; int has_val; i64 val; const char *verdict; } ArmLog;
typedef struct { const char *rule_id; const char *pattern; Where w; } RejLog;
typedef struct { Sym *s; i64 v; } DecLog;
typedef struct { Sym *s; int known; i64 v; } ReadLog;
typedef struct Event {
  int id, parent, depth, round, kind; /* kind: 0=cell, 1=rule */
  i64 at, size;
  char *key; Where w; Note *notes;
  /* cell fields */
  unsigned char bytes[64]; int nbytes;
  DecLog *decs; int ndecs, cap_decs;
  ReadLog *reads; int nreads, cap_reads;
  /* rule fields */
  const char *rule_id; const char *pattern; int overlay;
  ArmLog *arms; int narms;
  RejLog *rejs; int nrejs;
} Event;
static Event *events; static int nevents, cap_events;
static int tracing, cur_parent, cur_cell_ev;
static int listing;
typedef struct { int depth; i64 at; char *key; unsigned char *bytes; size_t nbytes; } ListRow;
static ListRow *lrows; static int nlrows, cap_lrows;

static int push_event(Event e) {
  if (nevents == cap_events) events = realloc(events, sizeof *events * (size_t)(cap_events = cap_events * 2 + 256));
  e.id = nevents + 1;
  events[nevents++] = e;
  return e.id;
}

/* ---------------------------------------------------------------- the world */
static int round_, changed, moved, ndecreed, flow, last_ndecreed;
static i64 pos, org, cell_pos0; static int has_org;
static Sym *scope; static Buf out; static Shape *shapes, *overshapes;
static char **args; static int nargs;
static int cell, count_; static const char *dyn; static Rule *under;
static Rule **over_list; static int nover_list;
static Shape **oversh_list; static int noversh_list;
static int total_executed, total_reused, total_cells;

/* Probe mode arm signature capture */
static int probe_mode;
static Buf probe_sig;
static int probe_arms_out;

/* Cell dependency tracking (active during --session memo builds) */
static int memo_on;
typedef struct { Sym *s; Val v; } SymDep; /* for k=1, v.v is relative to cell_pos0 */
typedef struct { Sym *s; i64 ix; Val v; int is_mem; } GDep;
typedef struct { Sym *h; u64 rhash; } RDep;
typedef struct { const char *suffix; int floor; } FDep;
typedef struct CellFloor { const char *suffix; Sym *fl; struct CellFloor *next; } CellFloor;
static CellFloor **cell_fls; static int cap_cell_fls;
static void track_cell_floor(int c, const char *me, Sym *fl) {
  if (c >= cap_cell_fls) {
    int nc = c * 2 + 256;
    cell_fls = realloc(cell_fls, sizeof *cell_fls * (size_t)nc);
    memset(cell_fls + cap_cell_fls, 0, sizeof *cell_fls * (size_t)(nc - cap_cell_fls));
    cap_cell_fls = nc;
  }
  for (CellFloor *x = cell_fls[c]; x; x = x->next) if (x->fl == fl) return;
  CellFloor *x = NEW(P, CellFloor, 1);
  char *sf = NEW(P, char, strlen(me) + 1); strcpy(sf, me);
  x->suffix = sf; x->fl = fl; x->next = cell_fls[c]; cell_fls[c] = x;
}
typedef struct MemoEntry {
  u64 key;
  int abspos_used; i64 abspos;
  SymDep *reads; int nreads;
  GDep *greads; int ngreads;
  GDep *lreads; int nlreads;
  RDep *rdeps; int nrdeps;
  /* cached outputs */
  char *data; size_t size;
  SymDep *defs; int ndefs;
  FDep *floors; int nfloors;
  Sym *out_scope; int has_org; i64 org;
  GDep *gwrites; int ngwrites;
  int flow_inc;
  char *errs; size_t nerrs;
  int last_used;
  struct MemoEntry *next;
} MemoEntry;
static MemoEntry *memo_tab[1 << 14];
static int memo_build_id = 0, memo_max_age = 32, memo_count = 0;

/* Current cell's live dependency buffers (when memo_on) */
static SymDep *c_reads; static int c_nreads, c_cap_reads;
static SymDep *c_defs; static int c_ndefs, c_cap_defs;
static GDep *c_greads; static int c_ngreads, c_cap_greads;
static GDep *c_lreads; static int c_nlreads, c_cap_lreads;
static GDep *c_gwrites; static int c_ngwrites, c_cap_gwrites;
static RDep *c_rdeps; static int c_nrdeps, c_cap_rdeps;
static FDep *c_floors; static int c_nfloors, c_cap_floors;
static int c_abspos, c_flow_inc;

static void c_reset(void) {
  c_nreads = c_ndefs = c_ngreads = c_nlreads = c_ngwrites = c_nrdeps = c_nfloors = 0;
  c_abspos = c_flow_inc = 0;
}
static void c_add_read(Sym *s, Val v) {
  if (tracing && cur_cell_ev > 0 && !s->ghost && s->name[0] != '~') {
    Event *ev = &events[cur_cell_ev - 1];
    for (int i = 0; i < ev->nreads; i++) if (ev->reads[i].s == s) goto memo_part;
    if (ev->nreads == ev->cap_reads) ev->reads = realloc(ev->reads, sizeof *ev->reads * (size_t)(ev->cap_reads = ev->cap_reads * 2 + 8));
    ev->reads[ev->nreads++] = (ReadLog){s, v.st != UNK, v.v};
  }
memo_part:
  if (!memo_on || s->name[0] == '~') return;
  for (int i = 0; i < c_ndefs; i++) if (c_defs[i].s == s) return;
  for (int i = 0; i < c_nreads; i++) if (c_reads[i].s == s) return;
  if (c_nreads == c_cap_reads) c_reads = realloc(c_reads, sizeof *c_reads * (size_t)(c_cap_reads = c_cap_reads * 2 + 16));
  if (v.st == INT && v.k) v.v -= cell_pos0;
  c_reads[c_nreads++] = (SymDep){s, v};
}
static void c_add_def(Sym *s, Val v) {
  if (tracing && cur_cell_ev > 0 && s->name[0] != '~') {
    Event *ev = &events[cur_cell_ev - 1];
    if (ev->ndecs == ev->cap_decs) ev->decs = realloc(ev->decs, sizeof *ev->decs * (size_t)(ev->cap_decs = ev->cap_decs * 2 + 4));
    ev->decs[ev->ndecs++] = (DecLog){s, v.v};
  }
  if (!memo_on || s->name[0] == '~') return;
  if (c_ndefs == c_cap_defs) c_defs = realloc(c_defs, sizeof *c_defs * (size_t)(c_cap_defs = c_cap_defs * 2 + 8));
  if (v.st == INT && v.k) v.v -= cell_pos0;
  c_defs[c_ndefs++] = (SymDep){s, v};
}
static void c_add_gread(Sym *s, i64 ix, int is_mem, Val v, int is_last) {
  if (!memo_on) return;
  if (!is_last) {
    for (int i = 0; i < c_ngwrites; i++) if (c_gwrites[i].s == s && c_gwrites[i].is_mem == is_mem && (!is_mem || c_gwrites[i].ix == ix)) return;
    if (!is_mem && c_flow_inc) return;
  }
  GDep **arr = is_last ? &c_lreads : &c_greads;
  int *cnt = is_last ? &c_nlreads : &c_ngreads;
  int *cap = is_last ? &c_cap_lreads : &c_cap_greads;
  for (int i = 0; i < *cnt; i++) if ((*arr)[i].s == s && (*arr)[i].is_mem == is_mem && (!is_mem || (*arr)[i].ix == ix)) return;
  if (*cnt == *cap) *arr = realloc(*arr, sizeof(GDep) * (size_t)(*cap = *cap * 2 + 8));
  if (v.st == INT && v.k) v.v -= cell_pos0;
  (*arr)[(*cnt)++] = (GDep){s, ix, v, is_mem};
}
static void c_add_gwrite(Sym *s, i64 ix, int is_mem, Val v) {
  if (!memo_on) return;
  if (v.st == INT && v.k) v.v -= cell_pos0;
  for (int i = 0; i < c_ngwrites; i++)
    if (c_gwrites[i].s == s && c_gwrites[i].is_mem == is_mem && (!is_mem || c_gwrites[i].ix == ix)) { c_gwrites[i].v = v; return; }
  if (c_ngwrites == c_cap_gwrites) c_gwrites = realloc(c_gwrites, sizeof(GDep) * (size_t)(c_cap_gwrites = c_cap_gwrites * 2 + 8));
  c_gwrites[c_ngwrites++] = (GDep){s, ix, v, is_mem};
}
static void c_add_floor(const char *suffix, int f) {
  if (!memo_on) return;
  for (int i = 0; i < c_nfloors; i++) if (!strcmp(c_floors[i].suffix, suffix)) { c_floors[i].floor = f; return; }
  if (c_nfloors == c_cap_floors) c_floors = realloc(c_floors, sizeof(FDep) * (size_t)(c_cap_floors = c_cap_floors * 2 + 8));
  char *sf = NEW(P, char, strlen(suffix) + 1); strcpy(sf, suffix);
  c_floors[c_nfloors++] = (FDep){sf, f};
}

typedef struct Item { Node *n; struct Cap *caps; int hasd; i64 d; const char *path; } Item;
typedef struct Cap { Sym *name; Span t; Item *items; int ni; struct Cap *next; } Cap;
static Cap *lookup(Cap *c, Sym *s) { for (; c; c = c->next) if (c->name == s) return c; return 0; }
static Cap *bind(Cap *c, Sym *s, Span t) { Cap *x = NEW(S, Cap, 1); x->name = s; x->t = t; x->next = c; return x; }
static const char *sub(const char *p, int n) { char b[4096]; int l = snprintf(b, sizeof b, "%s.%d", p, n); if (l >= (int)sizeof b) { die(at, "rules nest too deep"); return p; } char *r = NEW(S, char, l + 1); memcpy(r, b, (size_t)l + 1); return r; }

static int sameV(Val a, Val b) { return a.st == b.st && a.k == b.k && a.v == b.v && a.cls == b.cls && (a.st != BYTES || a.b == b.b || !memcmp(a.b, b.b, (size_t)a.v)); }
static void decree(Sym *s, i64 v, int k, Sym *cls) {
  Val n = {INT, k, v, 0, cls};
  c_add_def(s, n);
  if (s->round == round_) { ERR("%s decreed twice", s->name); s->val = n; return; }
  s->old = s->round == round_ - 1 ? s->val : (Val){0};
  s->val = n; s->round = round_; ndecreed++;
}
/* ghost memory */
typedef struct G { Sym *s; i64 i; Val v, last; int round; struct G *next; } G;
static G *gtab[4096];
static G *cellof(Sym *s, i64 i) {
  G **b = &gtab[(s->hash ^ (u64)i * 1099511628211u) & 4095];
  for (G *g = *b; g; g = g->next) if (g->s == s && g->i == i) return g;
  G *g = NEW(P, G, 1); g->s = s; g->i = i; g->next = *b; return *b = g;
}
static Val greg_raw(Sym *s) { return s->ground == round_ && s->gflow == flow ? s->gval : (Val){0}; }
static Val gmem_raw(Sym *s, i64 i) { G *g = cellof(s, i); return g->round == round_ ? g->v : (Val){0}; }
static Val greg(Sym *s) { Val v = greg_raw(s); c_add_gread(s, 0, 0, v, 0); return v; }
static Val gmem(Sym *s, i64 i) { Val v = gmem_raw(s, i); c_add_gread(s, i, 1, v, 0); return v; }
static Val name_raw(Sym *s) { return s->round && s->round >= round_ - 1 ? s->val : (Val){0}; }
static Val name(Sym *s) {
  if (s->ghost) return greg(s);
  Val v = name_raw(s);
  c_add_read(s, v);
  return v;
}

/* ---------------------------------------------------------------- expressions */
static Val eval(Span t);
static Val I(i64 v, int k) { return (Val){INT, k, v, 0, 0}; }
static int num(Val v, i64 *o) { if (v.st != INT) return 0; if (v.k) c_abspos = 1; *o = v.v; return 1; }
static int prec(Tok t) {
  if (t.k != OP) return 0;
  const char *s = t.u.s->name; int two = s[1] != 0;
  switch (s[0]) {
    case '=': return two && s[1] == '=' ? 1 : 0;
    case '!': return two ? 1 : 0;
    case '<': case '>': return two && s[1] != '=' ? 5 : 1;
    case '|': return 2; case '^': return 3; case '&': return 4; case '+': case '-': return 6; case '*': case '/': case '%': return 7;
  }
  return 0;
}
typedef struct { Span t; int p; } Ex;
static int peek(Ex *x, Sym *op) { return x->p < x->t.n && is(x->t.t[x->p], OP, op); }
static Val expr(Ex *x, int lv);
static void close_(Ex *x, Sym *op) { if (!peek(x, op)) ERR("missing %s", op->name); x->p++; }
static Val atom(Ex *x) {
  if (x->p >= x->t.n) { ERR("expression ends early"); return (Val){0}; }
  Tok t = x->t.t[x->p++]; i64 v, n; Val a, b = {0};
  switch (t.k) {
    case NUM: return I(t.v, 0);
    case STR: return (Val){BYTES, 0, t.n, t.u.b, 0};
    case POS: return I(t.v, 1);
    case GRP: return eval((Span){t.u.g, t.n});
    case OP:
      if (t.u.s == o_lp) { a = expr(x, 1); close_(x, o_rp); return a; }
      if (t.u.s == o_minus || t.u.s == o_tilde || t.u.s == o_bang) {
        if (!num(atom(x), &v)) return (Val){0};
        return I(t.u.s == o_minus ? (i64)(0 - (u64)v) : t.u.s == o_tilde ? ~v : !v, 0);
      }
      break;
    case ID: {
      Sym *s = t.u.s;
      if (peek(x, o_lp) && (s == k_known || s == k_last)) {
        x->p++; Tok nm = x->p < x->t.n ? x->t.t[x->p] : t; x->p++;
        if (nm.k != ID || !nm.u.s->ghost) { while (x->p < x->t.n && !peek(x, o_rp)) x->p++; x->p++; return s == k_known ? I(0, 0) : (Val){0}; }
        if (peek(x, o_lb)) {
          x->p++; i64 i = 0; int ok = num(expr(x, 1), &i); x->p++; x->p++; if (!ok) return s == k_known ? I(0, 0) : (Val){0};
          if (s == k_known) a = gmem(nm.u.s, i);
          else { a = cellof(nm.u.s, i)->last; c_add_gread(nm.u.s, i, 1, a, 1); }
        } else {
          x->p++;
          if (s == k_known) a = greg(nm.u.s);
          else { a = nm.u.s->glast; c_add_gread(nm.u.s, 0, 0, a, 1); }
        }
        if (s == k_known) return I(a.st != UNK, 0);
        a.cls = 0; return a;
      }
      if (peek(x, o_lp) && s == k_bytes) {
        x->p++; Tok nm = x->p < x->t.n ? x->t.t[x->p++] : (Tok){0};
        close_(x, o_rp);
        if (nm.k == ID && nm.u.s->has_unit) return (Val){BYTES, 0, nm.u.s->unit_n, nm.u.s->unit_d, 0};
        return (Val){0};
      }
      if (peek(x, o_lp) && (s == k_fits || s == k_len || s == k_file || s == k_arg)) {
        x->p++; a = expr(x, 1); if (peek(x, o_comma)) { x->p++; b = expr(x, 1); }
        close_(x, o_rp);
        if (s == k_fits) { if (!num(a, &n) || !num(b, &v)) return (Val){0}; return I(n >= 64 || (n > 0 && v >= -((i64)1 << (n-1)) && v < (i64)1 << (n-1)), 0); }
        if (s == k_len) return a.st == BYTES ? I(a.v, 0) : (Val){0};
        if (s == k_arg) { if (!num(a, &n)) return (Val){0}; const char *r = n >= 0 && n < nargs ? args[n] : ""; return (Val){BYTES, 0, (i64)strlen(r), r, 0}; }
        if (a.st != BYTES) return (Val){0};
        Sym *f = intern(a.b, (int)a.v);
        if (!f->loaded) { f->file = slurp(f->name, &f->filen); f->loaded = 1; }
        if (!f->file) { ERR("cannot read %s", f->name); return (Val){0}; }
        return (Val){BYTES, 0, f->filen, f->file, 0};
      }
      if (s->ghost && peek(x, o_lb)) { x->p++; int ok = num(expr(x, 1), &v); x->p++; a = ok ? gmem(s, v) : (Val){0}; }
      else a = name(s);
      a.cls = 0; return a;
    }
  }
  ERR("unexpected %s", t.u.s->name); return (Val){0};
}
static Val binary(Sym *op, int pr, Val a, Val b) {
  if (a.st != INT || b.st != INT) return (Val){0};
  i64 x = a.v, y = b.v; const char *s = op->name;
  if (*s == '+' && a.k + b.k <= 1) return I((i64)((u64)x + (u64)y), a.k + b.k);
  if (*s == '-' && a.k >= b.k) return I((i64)((u64)x - (u64)y), a.k - b.k);
  if (pr != 1 || a.k != b.k) { if (a.k || b.k) c_abspos = 1; }
  switch (pr) {
    case 1: return I(*s == '=' ? x == y : *s == '!' ? x != y : *s == '<' ? (s[1] ? x <= y : x < y) : (s[1] ? x >= y : x > y), 0);
    case 2: return I(x | y, 0); case 3: return I(x ^ y, 0); case 4: return I(x & y, 0);
    case 5: if (y < 0 || y > 63) { ERR("shift out of range"); return (Val){0}; } return I(*s == '<' ? (i64)((u64)x << y) : x >> y, 0);
    case 6: return I(*s == '+' ? (i64)((u64)x + (u64)y) : (i64)((u64)x - (u64)y), 0);
  }
  if (*s == '*') return I((i64)((u64)x * (u64)y), 0);
  if (!y) { ERR("division by zero"); return (Val){0}; }
  if (y == -1) return I(*s == '/' ? (i64)(0 - (u64)x) : 0, 0);
  return I(*s == '/' ? x / y : x % y, 0);
}
static Val expr(Ex *x, int lv) {
  Val a = atom(x);
  while (x->p < x->t.n) {
    Tok t = x->t.t[x->p]; int p = prec(t); if (!p || p < lv) break;
    x->p++; Val b = expr(x, p + 1); a = binary(t.u.s, p, a, b);
  }
  return a;
}
static Val eval(Span t) { Ex x = {t, 0}; Val v = expr(&x, 1); if (x.p != t.n) ERR("trailing tokens"); return v; }
static Span item(Span t, int *i) {
  int a = *i, d = 0;
  for (; *i < t.n; ++*i) {
    Tok x = t.t[*i]; if (x.k != OP) continue;
    if (x.u.s == o_lp || x.u.s == o_lb) d++;
    if (x.u.s == o_rp || x.u.s == o_rb) d--;
    if (x.u.s == o_comma && !d) break;
  }
  Span r = cut(t, a, *i); ++*i; return r;
}

/* ---------------------------------------------------------------- patterns */
static int match(Pat *p, int np, Tok *t, int nt, Cap **caps) {
  if (!np) return !nt;
  if (!nt) return 0;
  if (p->lit) return sameT(t, 1, &p->t, 1) && match(p + 1, np - 1, t + 1, nt - 1, caps);
  Cap *was = *caps;
  if (p->cls) {
    if (t->k != ID) return 0;
    Val v = name(t->u.s); if (v.st == UNK || v.cls != p->cls) return 0;
    *caps = bind(was, p->cap, (Span){t, 1});
    if (match(p + 1, np - 1, t + 1, nt - 1, caps)) return 1;
    *caps = was; return 0;
  }
  for (int e = 0, d = 0; e < nt;) {
    Tok x = t[e];
    if (x.k == OP) {
      if (x.u.s == o_lp || x.u.s == o_lb) d++;
      else if (x.u.s == o_rp || x.u.s == o_rb) { if (!d--) return 0; }
      else if (x.u.s == o_comma && !d) return 0;
    }
    e++;
    if (!d) { *caps = bind(was, p->cap, (Span){t, e}); if (match(p + 1, np - 1, t + e, nt - e, caps)) return 1; *caps = was; }
  }
  return 0;
}
static int edge(Tok t) { return t.k == OP && (t.u.s == o_comma || t.u.s == o_lb || t.u.s == o_rb); }
static Span inst(Span t, Cap *caps, int hasd, i64 d, const char *path) {
  Tok *o = NEW(S, Tok, t.n + 1); int extra = 0;
  for (int i = 0; i < t.n; i++) {
    Tok x = t.t[i]; Cap *c;
    if (x.k == ID && !many(x.u.s) && (c = lookup(caps, x.u.s)) && !c->items) {
      if (c->t.n == 1) x = c->t.t[0]; else { x = (Tok){0}; x.k = GRP; x.n = c->t.n; x.u.g = c->t.t; extra += x.n; }
    } else if (x.k == OP && x.u.s == o_dollar && hasd) { x = (Tok){0}; x.k = POS; x.v = d; }
    else if (x.k == ID && x.u.s->name[0] == '.') {
      char b[4400]; int l = *path ? snprintf(b, sizeof b, "~%d%s%s", cell, path, x.u.s->name) : snprintf(b, sizeof b, "%s%s", scope->name, x.u.s->name);
      x.u.s = intern(b, l);
    }
    o[i] = x;
  }
  if (!extra) return (Span){o, t.n};
  Tok *r = NEW(S, Tok, t.n + extra); int n = 0;
  for (int i = 0; i < t.n; i++) {
    if (o[i].k == GRP && (i < 2 || edge(o[i-1])) && (i + 1 == t.n || edge(o[i+1]))) for (int j = 0; j < o[i].n; j++) r[n++] = o[i].u.g[j];
    else r[n++] = o[i];
  }
  return (Span){r, n};
}

/* ---------------------------------------------------------------- execution */
static void run(Item *it, int n, int depth);
static void seq(Nodes v, Cap *caps, i64 d, const char *path, int depth) {
  Item *it = NEW(S, Item, v.c + 1);
  for (int i = 0; i < v.c; i++) it[i] = (Item){&v.n[i], caps, 1, d, path};
  run(it, v.c, depth);
}
typedef struct { Shape *s; Cap *caps; int used; } Win;
static Span line_(Item *i) { return i->n->k == STMT ? inst(i->n->t, i->caps, i->hasd, i->d, i->path) : (Span){0, -1}; }
static int hit(SLine *l, Span t, Cap **c) { return t.n > 0 && match(l->pat, l->np, t.t, t.n, c); }
static int agree(Cap *caps, Cap *m) {
  for (; m; m = m->next) { Cap *h = lookup(caps, m->name); if (h && (h->items || !sameT(h->t.t, h->t.n, m->t.t, m->t.n))) return 0; }
  return 1;
}
static int mentions(Span t, Span w) {
  for (int i = 0; i < t.n; i++) {
    if (t.t[i].k == GRP && mentions((Span){t.t[i].u.g, t.t[i].n}, w)) return 1;
    if (i + w.n <= t.n && sameT(t.t + i, w.n, w.t, w.n)) return 1;
    if (w.n == 1 && t.t[i].k == ID && w.t[0].k == ID) {
      Val a = name(t.t[i].u.s), b = name(w.t[0].u.s);
      if (a.st == INT && b.st == INT && a.cls && a.cls == b.cls && a.v == b.v) return 1;
    }
  }
  return 0;
}
static int allowed(Shape *s, Cap *caps) {
  for (int k = 0; k < s->nl; k++) {
    Cap *r = s->l[k].nots ? lookup(caps, s->l[k].many) : 0; if (!r) continue;
    for (int e = 0; e < r->ni; e++) {
      Span t = line_(&r->items[e]);
      for (Not *q = s->l[k].nots; q; q = q->next) {
        Cap *c = q->has ? lookup(caps, q->has) : 0, *m = 0;
        if (q->has ? c && !c->items && mentions(t, c->t) : t.n > 0 && match(q->pat, q->np, t.t, t.n, &m) && agree(caps, m)) return 0;
      }
    }
  }
  i64 v; return !s->guard.n || (num(eval(inst(s->guard, caps, 1, pos, "")), &v) && v);
}
static Cap *hold(Cap *caps, Sym *s, Item *it, int n) { caps = bind(caps, s, (Span){0, 0}); caps->items = it; caps->ni = n; return caps; }
static int fit(Shape *s, int k, Item *it, int n, int i, Cap *caps, Win *w) {
  if (k == s->nl) { if (!allowed(s, caps)) return 0; *w = (Win){s, caps, i}; return 1; }
  SLine *l = &s->l[k]; Cap *m = 0;
  if (!l->many) {
    if (i >= n || !hit(l, line_(&it[i]), &m) || !agree(caps, m)) return 0;
    for (; m; m = m->next) if (!lookup(caps, m->name)) caps = bind(caps, m->name, m->t);
    return fit(s, k + 1, it, n, i + 1, caps, w);
  }
  if (l->hi >= 0) {
    for (int j = i; j < n && j <= i + l->hi; j++) {
      if (j > i && it[j-1].n->k != STMT) return 0;
      if (j - i >= l->lo && fit(s, k + 1, it, n, j, hold(caps, l->many, &it[i], j - i), w)) return 1;
    }
    return 0;
  }
  for (int j = i, d = 0; j < n; j++) {
    Span t = line_(&it[j]);
    if (hit(&s->l[k+1], t, &m)) { if (d) d--; else if (fit(s, k + 1, it, n, j, hold(caps, l->many, &it[i], j - i), w)) return 1; }
    else if (hit(&s->l[0], t, &m)) d++;
  }
  return 0;
}
static int window(Item *it, int n, Win *w) {
  Shape *s = overshapes ? overshapes : shapes;
  if (!s || line_(it).n <= 0) return 0;
  for (; s; s = s->older) if (fit(s, 0, it, n, 0, 0, w)) return 1;
  return 0;
}
static void apply_shape(Win *w, int depth) {
  if (depth > 256) { die(at, "rules nest too deep"); return; }
  const char *was = dyn, *me = sub(dyn, count_++); int save = count_;
  i64 here = pos;
  int ev_id = 0, old_par = cur_parent;
  if (tracing) {
    Event ev = {0}; ev.parent = cur_parent; ev.depth = depth + 1; ev.round = round_; ev.kind = 1;
    ev.at = here; ev.key = w->s->pat_text; ev.w = w->s->w; ev.notes = w->s->notes;
    ev.rule_id = w->s->id; ev.pattern = w->s->pat_text; ev.overlay = w->s->over;
    ev_id = push_event(ev); cur_parent = ev_id;
  }
  w->s->hits++;
  count_ = 0; dyn = me; seq(w->s->body, w->caps, here, me, depth + 1); count_ = save; dyn = was;
  if (tracing) { events[ev_id - 1].size = pos - here; cur_parent = old_par; }
}
static void exec(Node *n, Cap *caps, i64 d, const char *path, int depth);
static void run(Item *it, int n, int depth) {
  for (int i = 0; i < n && !session_die;) {
    Node *x = it[i].n; Cap *c; Win w;
    if (x->k == STMT && x->t.n == 1 && x->t.t[0].k == ID && many(x->t.t[0].u.s) && (c = lookup(it[i].caps, x->t.t[0].u.s)) && c->name) {
      Item *j = NEW(S, Item, n + c->ni); memcpy(j, it, sizeof(Item) * (size_t)i);
      memcpy(j + i, c->items, sizeof(Item) * (size_t)c->ni); memcpy(j + i + c->ni, it + i + 1, sizeof(Item) * (size_t)(n - i - 1));
      it = j; n += c->ni - 1; continue;
    }
    if (window(it + i, n - i, &w)) { apply_shape(&w, depth); i += w.used; }
    else { exec(x, it[i].caps, it[i].hasd ? it[i].d : pos, it[i].path, depth); i++; }
  }
}
static Rule *first(Sym *h) { return h->over ? h->over : h->rround == round_ ? h->rules : 0; }
static Rule *below(Rule *r, Sym *h) { return r->older ? r->older : r->over && h->rround == round_ ? h->rules : 0; }
static u64 rules_hash(Sym *h) {
  u64 x = 14695981039346656037u;
  for (Rule *r = first(h); r; r = below(r, h)) x = fnv_str(x, r->id, strlen(r->id));
  return x;
}
static void c_add_rdep(Sym *h) {
  if (!memo_on) return;
  for (int i = 0; i < c_nrdeps; i++) if (c_rdeps[i].h == h) return;
  if (c_nrdeps == c_cap_rdeps) c_rdeps = realloc(c_rdeps, sizeof(RDep) * (size_t)(c_cap_rdeps = c_cap_rdeps * 2 + 8));
  c_rdeps[c_nrdeps++] = (RDep){h, rules_hash(h)};
}
static void apply(Span t, int depth, Rule *skip) {
  Sym *h = t.t[0].u.s; Rule *r = first(h);
  c_add_rdep(h);
  if (skip) { while (r && r != skip) r = below(r, h); r = r ? below(r, h) : first(h); }
  const char *me = sub(dyn, count_); char b[4400]; int l = snprintf(b, sizeof b, "^%d%s", cell, me);
  Sym *fl = intern(b, l); int f = fl->floor, idx = -1, hits = 0; i64 here = pos;
  RejLog *rejs = 0; int nrejs = 0, cap_rejs = 0;
  ArmLog *arms = 0; int narms = 0, cap_arms = 0;
  for (; r; r = below(r, h)) {
    Cap *caps = 0;
    if (!match(r->pat, r->np, t.t, t.n, &caps)) {
      if (tracing) {
        if (nrejs == cap_rejs) rejs = realloc(rejs, sizeof *rejs * (size_t)(cap_rejs = cap_rejs * 2 + 4));
        rejs[nrejs++] = (RejLog){r->id, r->pat_text, r->w};
      }
      continue;
    }
    if (!hits++) count_++;
    for (int i = 0; i < r->na; i++) {
      Arm *m = &r->arm[i]; ++idx;
      int log_arm = tracing && (r->na > 1 || m->guard.n > 0);
      if (idx < f) {
        if (log_arm) {
          if (narms == cap_arms) arms = realloc(arms, sizeof *arms * (size_t)(cap_arms = cap_arms * 2 + 4));
          arms[narms++] = (ArmLog){r->id, i, span_str(&P, m->guard), 0, 0, "ratcheted past"};
        }
        continue;
      }
      if (m->guard.n) {
        i64 v;
        if (num(eval(inst(m->guard, caps, 1, here, me)), &v)) {
          if (log_arm) {
            if (narms == cap_arms) arms = realloc(arms, sizeof *arms * (size_t)(cap_arms = cap_arms * 2 + 4));
            arms[narms++] = (ArmLog){r->id, i, span_str(&P, m->guard), 1, v, v ? "taken" : "refused"};
          }
          if (!v) continue;
        } else {
          if (log_arm) {
            if (narms == cap_arms) arms = realloc(arms, sizeof *arms * (size_t)(cap_arms = cap_arms * 2 + 4));
            arms[narms++] = (ArmLog){r->id, i, span_str(&P, m->guard), 0, 0, "taken, value unknown"};
          }
          ERR("guard: unknown value");
        }
      } else if (log_arm) {
        if (narms == cap_arms) arms = realloc(arms, sizeof *arms * (size_t)(cap_arms = cap_arms * 2 + 4));
        arms[narms++] = (ArmLog){r->id, i, span_str(&P, m->guard), 0, 0, "taken"};
      }
      if (idx != fl->floor && idx) { fl->floor = idx; changed = moved = 1; if (memo_on) track_cell_floor(cell, me, fl); if (probe_mode) track_cell_floor(0, me, fl); }
      if (idx) c_add_floor(me, idx);
      if (probe_mode) {
        if (probe_sig.n) putc_(&probe_sig, ';');
        say(&probe_sig, "%s:%d:%d", me, i, r->na);
        if (r->na > probe_arms_out) probe_arms_out = r->na;
      }
      r->hits++;
      int ev_id = 0, old_par = cur_parent;
      if (tracing) {
        Event ev = {0}; ev.parent = cur_parent; ev.depth = depth + 1; ev.round = round_; ev.kind = 1;
        ev.at = here; ev.key = span_str(&P, t); ev.w = r->w; ev.notes = r->notes;
        ev.rule_id = r->id; ev.pattern = r->pat_text; ev.overlay = r->over;
        ev.arms = arms; ev.narms = narms; ev.rejs = rejs; ev.nrejs = nrejs;
        ev_id = push_event(ev); cur_parent = ev_id;
      } else { free(arms); free(rejs); }
      int lrow_idx = -1; size_t out_before = out.n;
      if (listing) {
        if (nlrows == cap_lrows) lrows = realloc(lrows, sizeof *lrows * (size_t)(cap_lrows = cap_lrows * 2 + 64));
        lrow_idx = nlrows++;
        lrows[lrow_idx] = (ListRow){depth, here, span_str(&P, t), 0, 0};
      }
      const char *was = dyn; int save = count_; Rule *held = under;
      count_ = 0; dyn = sub(me, idx); under = r;
      seq(m->body, caps, here, dyn, depth + 1);
      count_ = save; dyn = was; under = held;
      if (tracing) { events[ev_id - 1].size = pos - here; cur_parent = old_par; }
      if (listing && lrow_idx >= 0) {
        size_t nb = out.n - out_before;
        lrows[lrow_idx].nbytes = nb;
        if (nb) { lrows[lrow_idx].bytes = malloc(nb); memcpy(lrows[lrow_idx].bytes, out.d + out_before, nb); }
      }
      return;
    }
  }
  free(arms); free(rejs);
  ERR("%s: %s", hits ? "no arm applies" : "no rule", h->name);
}
static void emit(i64 v, int w) { char b[8]; for (int i = 0; i < w; i++) b[i] = (char)((u64)v >> (8 * i)); put(&out, b, (size_t)w); pos += w; }
static void set_ghost(Span t) {
  int i = 2, mem = 0; i64 ix = 0; Sym *s = t.n > 1 ? t.t[1].u.s : 0;
  if (t.n > 2 && is(t.t[2], OP, o_lb)) {
    int j = find(t, o_eq); if (j < 0) j = t.n;
    mem = 1; if (!num(eval(cut(t, 3, j - 1)), &ix)) { ERR("ghost: unknown index"); return; } i = j;
  }
  if (i >= t.n || t.t[1].k != ID || !is(t.t[i], OP, o_eq)) { ERR("ghost NAME = E, or ghost NAME[E] = E"); return; }
  Span e = cut(t, i + 1, t.n); Val v = {0};
  if (!(e.n == 1 && is(e.t[0], OP, o_q))) {
    v = eval(e); if (v.st == UNK) ERR("ghost: unknown value");
    if (v.st == INT && e.n == 1 && e.t[0].k == ID) v.cls = name(e.t[0].u.s).cls;
  }
  if (mem) { G *g = cellof(s, ix); g->v = v; g->round = round_; c_add_gwrite(s, ix, 1, v); }
  else { s->gval = v; s->ground = round_; s->gflow = flow; c_add_gwrite(s, 0, 0, v); }
}
static void exec(Node *n, Cap *caps, i64 d, const char *path, int depth) {
  if (depth > 256) { die(at, "rules nest too deep"); return; }
  i64 v, x; int i = 0;
  if (n->k == IF) {
    if (!num(eval(inst(n->t, caps, 1, d, path)), &v)) { ERR("if: condition is unknown"); v = 0; }
    seq(v ? n->a : n->b, caps, d, path, depth); return;
  }
  if (n->k != STMT) { die(n->w, "rule inside a block"); return; }
  Span t = inst(n->t, caps, 1, d, path);
  if (!t.n || t.t[0].k != ID) { ERR("statement begins with a word"); return; }
  Sym *h = t.t[0].u.s; Span r = cut(t, 1, t.n);
  if (t.n == 2 && is(t.t[1], OP, o_colon)) {
    decree(h, pos, 1, 0); flow++; c_flow_inc = 1;
    if (memo_on) {
      int w = 0;
      for (int k = 0; k < c_ngwrites; k++) if (c_gwrites[k].is_mem) c_gwrites[w++] = c_gwrites[k];
      c_ngwrites = w;
    }
    if (!*path && !strchr(h->name, '.')) scope = h;
  } else if (h == k_let) {
    Sym *cls = 0; i = 2; if (t.n > 3 && is(t.t[2], OP, o_colon)) { cls = t.t[3].u.s; i = 4; }
    if (i >= t.n || !is(t.t[i], OP, o_eq) || t.t[1].k != ID) { ERR("let NAME [: CLASS] = EXPR"); return; }
    Val a = eval(cut(t, i + 1, t.n));
    if (a.st == BYTES) ERR("a name holds a number"); else if (a.st == UNK) ERR("let: unknown value"); else decree(t.t[1].u.s, a.v, a.k, cls);
  } else if (h == k_emit) {
    if (!num(eval(item(r, &i)), &x) || (x != 1 && x != 2 && x != 4 && x != 8)) { ERR("emit: width is 1, 2, 4 or 8"); return; }
    while (i <= r.n) {
      Val a = eval(item(r, &i));
      if (a.st == BYTES) for (i64 j = 0; j < a.v; j++) emit((unsigned char)a.b[j], (int)x);
      else {
        if (a.st == UNK) { ERR("emit: unknown value"); a.v = 0; }
        else {
          if (a.k) c_abspos = 1;
          if (x < 8 && (a.v < -((i64)1 << (8*x-1)) || a.v >= (i64)1 << 8*x)) ERR("emit: %lld does not fit %d bytes", (long long)a.v, (int)x);
        }
        emit(a.v, (int)x);
      }
    }
  } else if (h == k_fill) {
    if (!num(eval(item(r, &i)), &v) || v < 0 || v > 1 << 26) { ERR("fill: bad count"); v = 0; }
    x = 0; if (i <= r.n) num(eval(item(r, &i)), &x);
    char c = (char)x; pos += v; while (v--) put(&out, &c, 1);
  } else if (h == k_org) { if (num(eval(r), &v)) { org = v; has_org = 1; } else ERR("org: unknown"); }
  else if (h == k_assert) { if (!num(eval(item(r, &i)), &v)) ERR("assert: unknown"); else if (!v) ERR("assert failed"); }
  else if (h == k_ghost) set_ghost(t);
  else if (h == k_next && t.n > 1 && under && t.t[1].k == ID) apply(r, depth, under);
  else apply(t, depth, 0);
}

/* ---------------------------------------------------------------- SPEC 10.1 cell memo (used in --session) */
static u64 cell_key(Node *n, int span_len, u64 sh_hash, u64 fl_hash) {
  u64 h = 14695981039346656037u;
  for (int i = 0; i < span_len; i++) {
    h = fnv_u64(h, (u64)n[i].k); h = hash_span(h, n[i].t);
    if (n[i].k == IF) { h = hash_nodes(h, n[i].a); h = hash_nodes(h, n[i].b); }
  }
  h = fnv_str(h, scope->name, (size_t)scope->len);
  h = fnv_u64(h, sh_hash);
  h = fnv_u64(h, fl_hash);
  return h;
}
static int memo_valid(MemoEntry *e) {
  if (e->abspos_used && e->abspos != cell_pos0) return 0;
  for (int i = 0; i < e->nreads; i++) {
    Val g = name_raw(e->reads[i].s);
    if (g.st == INT && g.k) g.v -= cell_pos0;
    if (!sameV(g, e->reads[i].v)) return 0;
  }
  for (int i = 0; i < e->ngreads; i++) {
    GDep *d = &e->greads[i];
    Val g = d->is_mem ? gmem_raw(d->s, d->ix) : greg_raw(d->s);
    if (g.st == INT && g.k) g.v -= cell_pos0;
    if (!sameV(g, d->v)) return 0;
  }
  for (int i = 0; i < e->nlreads; i++) {
    GDep *d = &e->lreads[i];
    Val g = d->is_mem ? cellof(d->s, d->ix)->last : d->s->glast;
    if (g.st == INT && g.k) g.v -= cell_pos0;
    if (!sameV(g, d->v)) return 0;
  }
  for (int i = 0; i < e->nrdeps; i++)
    if (rules_hash(e->rdeps[i].h) != e->rdeps[i].rhash) return 0;
  return 1;
}
static void memo_replay(MemoEntry *e) {
  if (e->size) { put(&out, e->data, e->size); pos += (i64)e->size; }
  if (e->flow_inc) flow++;
  for (int i = 0; i < e->ngwrites; i++) {
    GDep *d = &e->gwrites[i]; Val v = d->v;
    if (v.st == INT && v.k) v.v += cell_pos0;
    if (d->is_mem) { G *g = cellof(d->s, d->ix); g->v = v; g->round = round_; }
    else { d->s->gval = v; d->s->ground = round_; d->s->gflow = flow; }
  }
  for (int i = 0; i < e->ndefs; i++) {
    Val v = e->defs[i].v;
    if (v.st == INT && v.k) v.v += cell_pos0;
    decree(e->defs[i].s, v.v, v.k, v.cls);
  }
  for (int i = 0; i < e->nfloors; i++) {
    char fb[4400]; int fl_len = snprintf(fb, sizeof fb, "^%d%s", cell, e->floors[i].suffix);
    Sym *fl = intern(fb, fl_len);
    if (fl->floor != e->floors[i].floor) {
      fl->floor = e->floors[i].floor; changed = moved = 1;
      track_cell_floor(cell, e->floors[i].suffix, fl);
    }
  }
  scope = e->out_scope;
  if (e->has_org) { org = e->org; has_org = 1; }
  if (e->nerrs) put(&errs, e->errs, e->nerrs);
}
static void memo_free_entry(MemoEntry *e) {
  free(e->reads); free(e->greads); free(e->lreads); free(e->rdeps);
  free(e->data); free(e->defs); free(e->floors); free(e->gwrites); free(e->errs);
  free(e);
}
static void memo_evict(int max_age) {
  if (max_age < 0) return;
  for (int i = 0; i < 1 << 14; i++) {
    MemoEntry **pp = &memo_tab[i];
    while (*pp) {
      MemoEntry *e = *pp;
      if (memo_build_id - e->last_used > max_age) {
        *pp = e->next;
        memo_free_entry(e);
        memo_count--;
      } else {
        pp = &e->next;
      }
    }
  }
}
static void memo_clear_all(void) {
  for (int i = 0; i < 1 << 14; i++) {
    MemoEntry *e = memo_tab[i];
    while (e) { MemoEntry *nx = e->next; memo_free_entry(e); e = nx; }
    memo_tab[i] = 0;
  }
  memo_count = 0;
}
static void memo_save(u64 key, size_t out0, size_t err0) {
  MemoEntry *e = calloc(1, sizeof *e);
  e->key = key; e->abspos_used = c_abspos; e->abspos = cell_pos0; e->last_used = memo_build_id;
  if (c_nreads) { e->reads = malloc(sizeof(SymDep) * (size_t)c_nreads); memcpy(e->reads, c_reads, sizeof(SymDep) * (size_t)c_nreads); e->nreads = c_nreads; }
  if (c_ngreads) { e->greads = malloc(sizeof(GDep) * (size_t)c_ngreads); memcpy(e->greads, c_greads, sizeof(GDep) * (size_t)c_ngreads); e->ngreads = c_ngreads; }
  if (c_nlreads) { e->lreads = malloc(sizeof(GDep) * (size_t)c_nlreads); memcpy(e->lreads, c_lreads, sizeof(GDep) * (size_t)c_nlreads); e->nlreads = c_nlreads; }
  if (c_nrdeps) { e->rdeps = malloc(sizeof(RDep) * (size_t)c_nrdeps); memcpy(e->rdeps, c_rdeps, sizeof(RDep) * (size_t)c_nrdeps); e->nrdeps = c_nrdeps; }
  e->size = out.n - out0;
  if (e->size) { e->data = malloc(e->size); memcpy(e->data, out.d + out0, e->size); }
  if (c_ndefs) { e->defs = malloc(sizeof(SymDep) * (size_t)c_ndefs); memcpy(e->defs, c_defs, sizeof(SymDep) * (size_t)c_ndefs); e->ndefs = c_ndefs; }
  if (c_nfloors) { e->floors = malloc(sizeof(FDep) * (size_t)c_nfloors); memcpy(e->floors, c_floors, sizeof(FDep) * (size_t)c_nfloors); e->nfloors = c_nfloors; }
  e->out_scope = scope; e->has_org = has_org; e->org = org;
  if (c_ngwrites) { e->gwrites = malloc(sizeof(GDep) * (size_t)c_ngwrites); memcpy(e->gwrites, c_gwrites, sizeof(GDep) * (size_t)c_ngwrites); e->ngwrites = c_ngwrites; }
  e->flow_inc = c_flow_inc;
  e->nerrs = errs.n - err0;
  if (e->nerrs) { e->errs = malloc(e->nerrs); memcpy(e->errs, errs.d + err0, e->nerrs); }
  MemoEntry **b = &memo_tab[key & ((1 << 14) - 1)];
  e->next = *b; *b = e;
  memo_count++;
}

/* ---------------------------------------------------------------- settle driver */
static void clear_listing(void) {
  for (int i = 0; i < nlrows; i++) free(lrows[i].bytes);
  nlrows = 0;
}
static void settle_nodes(Nodes top) {
  Item *it = calloc((size_t)top.c + 1, sizeof *it);
  for (int i = 0; i < top.c; i++) it[i] = (Item){&top.n[i], 0, 0, 0, ""};
  total_executed = total_reused = 0;
  total_cells = 0;
  for (int i = 0; i < top.c; i++) if (top.n[i].k != RULE && top.n[i].k != SHAPE) total_cells++;
  round_ = 0; last_ndecreed = 0;
  if (cap_cell_fls) memset(cell_fls, 0, sizeof *cell_fls * (size_t)cap_cell_fls);
  for (int i = 0; i < 4096; i++) for (G *g = gtab[i]; g; g = g->next) { g->round = 0; g->last = (Val){0}; }
  for (int i = 0; i < 1 << 14; i++) for (Sym *s = tab[i]; s; s = s->next) { s->round = 0; s->rround = 0; s->ground = 0; s->glast = (Val){0}; s->floor = 0; }

  for (int quiet = 0; !session_die;) {
    round_++; changed = round_ == 1; moved = 0; ndecreed = 0; flow++;
    pos = 0; out.n = 0; errs.n = 0; scope = sy(""); shapes = 0;
    Shape *lastover = overshapes; while (lastover && lastover->older) lastover = lastover->older;
    if (lastover) lastover->older = 0;
    if (listing) clear_listing();
    for (int i = 0; i < nover_list; i++) over_list[i]->hits = 0;
    for (int i = 0; i < noversh_list; i++) oversh_list[i]->hits = 0;
    u64 sh_hash = 14695981039346656037u;

    for (int i = 0; i < top.c && !session_die;) {
      Node *n = &top.n[i];
      if (n->k == RULE) { Sym *h = n->r->pat[0].t.u.s; n->r->older = h->rround == round_ ? h->rules : 0; h->rules = n->r; h->rround = round_; i++; continue; }
      if (n->k == SHAPE) { n->sh->older = shapes; shapes = n->sh; if (lastover) lastover->older = shapes; sh_hash = fnv_str(sh_hash, n->sh->id, strlen(n->sh->id)); i++; continue; }
      wipe(&S); cell = i; count_ = 0; dyn = ""; under = 0; has_org = 0; at = n->w; cell_pos0 = pos;
      Win w; int matched_sh = window(it + i, top.c - i, &w);
      int span_len = matched_sh ? w.used : 1;

      if (memo_on) {
        u64 fl_hash = 14695981039346656037u;
        if (cell < cap_cell_fls) {
          for (CellFloor *cf = cell_fls[cell]; cf; cf = cf->next) {
            fl_hash = fnv_str(fl_hash, cf->suffix, strlen(cf->suffix));
            fl_hash = fnv_u64(fl_hash, (u64)cf->fl->floor);
          }
        }
        u64 mh = matched_sh ? fnv_str(sh_hash, w.s->id, strlen(w.s->id)) : sh_hash;
        u64 key = cell_key(n, span_len, mh, fl_hash);
        MemoEntry *hit_e = 0;
        for (MemoEntry *e = memo_tab[key & ((1 << 14) - 1)]; e; e = e->next)
          if (e->key == key && memo_valid(e)) { hit_e = e; break; }
        if (hit_e) {
          hit_e->last_used = memo_build_id;
          memo_replay(hit_e); total_reused++;
          if (has_org) pos = org;
          i += span_len; continue;
        }
        c_reset(); size_t out0 = out.n, err0 = errs.n;
        if (matched_sh) apply_shape(&w, 0);
        else exec(n, 0, pos, "", 0);
        total_executed++;
        if (!session_die) memo_save(key, out0, err0);
        if (has_org) pos = org;
        i += span_len; continue;
      }

      int ev_id = 0; size_t out0 = out.n;
      if (tracing) {
        Event ev = {0}; ev.parent = 0; ev.depth = 0; ev.round = round_; ev.kind = 0;
        ev.at = pos; ev.w = n->w; ev.notes = n->notes;
        if (n->k == IF) { Buf kb = {0}; puts_(&kb, "if "); show_span(&kb, n->t); putc_(&kb, 0); ev.key = grab(&P, kb.n); memcpy(ev.key, kb.d, kb.n); free(kb.d); }
        else ev.key = span_str(&P, n->t);
        ev_id = push_event(ev); cur_parent = cur_cell_ev = ev_id;
      }
      if (matched_sh) { apply_shape(&w, 0); i += span_len; }
      else { exec(n, 0, pos, "", 0); i++; }
      total_executed++;
      if (tracing) {
        Event *ev = &events[ev_id - 1];
        ev->size = (i64)(out.n - out0);
        ev->nbytes = (int)(ev->size < 64 ? ev->size : 64);
        if (ev->nbytes > 0) memcpy(ev->bytes, out.d + out0, (size_t)ev->nbytes);
        cur_parent = cur_cell_ev = 0;
      }
      if (has_org) pos = org;
    }
    if (session_die) break;
    if (ndecreed != last_ndecreed) changed = 1;
    last_ndecreed = ndecreed;
    for (int i = 0; i < 4096; i++) for (G *g = gtab[i]; g; g = g->next) { Val v = g->round == round_ ? g->v : (Val){0}; if (!sameV(v, g->last)) changed = 1; g->last = v; }
    for (int i = 0; i < 1 << 14; i++) for (Sym *s = tab[i]; s; s = s->next) if (s->round == round_ && !sameV(s->val, s->old)) changed = 1; else if (s->ghost) { Val v = greg_raw(s); if (!sameV(v, s->glast)) changed = 1; s->glast = v; }
    if (!changed) break;
    quiet = moved ? 0 : quiet + 1;
    if (quiet > 64) { die((Where){0, 0}, "counterfeit: these decrees never settle"); break; }
  }
  free(it);
}

/* ---------------------------------------------------------------- isolated units (SPEC §10.2) */
typedef struct {
  Sym *s; Val val, old; int round; Rule *rules, *over; int rround;
  int ghost; Val gval, glast; int ground, gflow, floor;
} SymSave;
typedef struct { char *name; i64 val; Sym *cls; } UnitExport;

static void load_unit(const char *path, Sym *prefix, Where w, int depth) {
  if (depth > 64) { die(w, "use cycle"); return; }

  /* Snapshot caller world state */
  Line *sv_L = L; int sv_nL = nL, sv_capL = capL;
  Buf sv_out = out, sv_errs = errs;
  int sv_round = round_, sv_memo = memo_on, sv_tr = tracing, sv_lst = listing;
  Shape *sv_sh = shapes, *sv_osh = overshapes;
  G *sv_gtab[4096]; memcpy(sv_gtab, gtab, sizeof sv_gtab);

  int nsv = 0, csv = 256;
  SymSave *sv = malloc(sizeof(SymSave) * (size_t)csv);
  for (int b = 0; b < 1 << 14; b++) {
    for (Sym *s = tab[b]; s; s = s->next) {
      if (nsv == csv) sv = realloc(sv, sizeof(SymSave) * (size_t)(csv *= 2));
      sv[nsv++] = (SymSave){s, s->val, s->old, s->round, s->rules, s->over, s->rround,
                            s->ghost, s->gval, s->glast, s->ground, s->gflow, s->floor};
      s->val = (Val){0}; s->old = (Val){0}; s->round = 0;
      s->rules = 0; s->over = 0; s->rround = 0;
      s->ghost = 0; s->gval = (Val){0}; s->glast = (Val){0};
      s->ground = 0; s->gflow = 0; s->floor = 0;
    }
  }
  memset(gtab, 0, sizeof gtab);
  L = 0; nL = 0; capL = 0;
  out = (Buf){0}; errs = (Buf){0};
  shapes = 0; overshapes = 0;
  memo_on = 0; tracing = 0; listing = 0;

  /* Load, parse, and settle sub-unit in its isolated world */
  Nodes sub_top = {0};
  load(path, depth);
  if (!session_die) parse(&sub_top, 0, 0);
  if (!session_die) settle_nodes(sub_top);

  /* Collect sub-unit output bytes and k=0 non-local exports */
  int sub_err = session_die || errs.n > 0;
  char *sub_err_msg = 0;
  if (errs.n) { sub_err_msg = malloc(errs.n + 1); memcpy(sub_err_msg, errs.d, errs.n); sub_err_msg[errs.n] = 0; }
  char *unit_bytes = NEW(P, char, out.n + 1);
  if (out.n) memcpy(unit_bytes, out.d, out.n);
  unit_bytes[out.n] = 0;
  i64 unit_len = (i64)out.n;

  UnitExport *exps = 0; int nexps = 0, cexps = 0;
  if (!sub_err) {
    for (int b = 0; b < 1 << 14; b++) {
      for (Sym *s = tab[b]; s; s = s->next) {
        if (s->round != round_ || s->val.st != INT || s->val.k != 0) continue;
        if (!s->name[0] || s->name[0] == '^' || s->name[0] == '~' || strchr(s->name, '.')) continue;
        if (nexps == cexps) exps = realloc(exps, sizeof(UnitExport) * (size_t)(cexps = cexps * 2 + 16));
        exps[nexps++] = (UnitExport){s->name, s->val.v, s->val.cls};
      }
    }
  }

  /* Restore caller world state */
  free(L); free(out.d); free(errs.d);
  L = sv_L; nL = sv_nL; capL = sv_capL;
  out = sv_out; errs = sv_errs;
  round_ = sv_round; memo_on = sv_memo; tracing = sv_tr; listing = sv_lst;
  shapes = sv_sh; overshapes = sv_osh;
  memcpy(gtab, sv_gtab, sizeof sv_gtab);
  for (int b = 0; b < 1 << 14; b++) {
    for (Sym *s = tab[b]; s; s = s->next) {
      s->val = (Val){0}; s->old = (Val){0}; s->round = 0;
      s->rules = 0; s->over = 0; s->rround = 0;
      s->ghost = 0; s->gval = (Val){0}; s->glast = (Val){0};
      s->ground = 0; s->gflow = 0; s->floor = 0;
    }
  }
  for (int i = 0; i < nsv; i++) {
    Sym *s = sv[i].s;
    s->val = sv[i].val; s->old = sv[i].old; s->round = sv[i].round;
    s->rules = sv[i].rules; s->over = sv[i].over; s->rround = sv[i].rround;
    s->ghost = sv[i].ghost; s->gval = sv[i].gval; s->glast = sv[i].glast;
    s->ground = sv[i].ground; s->gflow = sv[i].gflow; s->floor = sv[i].floor;
  }
  free(sv);

  if (sub_err) {
    if (sub_err_msg) { die(w, sub_err_msg); free(sub_err_msg); }
    else if (!session_die) die(w, "unit failed to settle");
    free(exps);
    return;
  }
  free(sub_err_msg);

  /* Bind unit bytes onto `prefix` and inject `let P.<name> [: cls] = <val>` lines */
  prefix->unit_d = unit_bytes;
  prefix->unit_n = unit_len;
  prefix->has_unit = 1;

  for (int i = 0; i < nexps; i++) {
    char qname[512];
    snprintf(qname, sizeof qname, "%s.%s", prefix->name, exps[i].name);
    Sym *qs = sy(qname);
    int nt = exps[i].cls ? 6 : 4;
    Tok *ts = NEW(P, Tok, (size_t)nt);
    int k = 0;
    ts[k++] = (Tok){ID, 0, 0, {.s = k_let}};
    ts[k++] = (Tok){ID, 0, 0, {.s = qs}};
    if (exps[i].cls) {
      ts[k++] = (Tok){OP, 0, 0, {.s = o_colon}};
      ts[k++] = (Tok){ID, 0, 0, {.s = exps[i].cls}};
    }
    ts[k++] = (Tok){OP, 0, 0, {.s = o_eq}};
    ts[k++] = (Tok){NUM, 0, exps[i].val, {0}};
    if (nL == capL) L = realloc(L, sizeof *L * (size_t)(capL = capL * 2 + 256));
    L[nL++] = (Line){(Span){ts, nt}, w, 0};
  }
  free(exps);
}

/* ---------------------------------------------------------------- trace, --why, provenance, coverage output */
static void write_notes_json(Buf *b, Note *nt) {
  putc_(b, '[');
  int first_n = 1;
  for (; nt; nt = nt->next) {
    if (!first_n) putc_(b, ',');
    first_n = 0;
    putc_(b, '['); put_json_str(b, nt->head, strlen(nt->head));
    for (int i = 0; i < nt->na; i++) { putc_(b, ','); put_json_str(b, nt->args[i], strlen(nt->args[i])); }
    putc_(b, ']');
  }
  putc_(b, ']');
}
static void write_trace_file(const char *path, int ok) {
  FILE *f = fopen(path, "w"); if (!f) return;
  Buf b = {0};
  for (int i = 0; i < nevents; i++) {
    Event *e = &events[i]; b.n = 0;
    say(&b, "{\"id\":%d,\"parent\":%d,\"depth\":%d,\"round\":%d,\"kind\":", e->id, e->parent, e->depth, e->round);
    puts_(&b, e->kind == 0 ? "\"cell\"" : "\"rule\"");
    say(&b, ",\"at\":%lld,\"size\":%lld,\"span\":\"%s:%d\",\"key\":", (long long)e->at, (long long)e->size, e->w.file ? e->w.file : "", e->w.line);
    put_json_str(&b, e->key ? e->key : "", e->key ? strlen(e->key) : 0);
    if (e->kind == 0) {
      puts_(&b, ",\"outcome\":\"executed\",\"bytes\":\"");
      for (int j = 0; j < e->nbytes; j++) say(&b, "%02x", e->bytes[j]);
      putc_(&b, '"');
      if (e->ndecs) {
        puts_(&b, ",\"decrees\":{");
        for (int j = 0; j < e->ndecs; j++) {
          if (j) putc_(&b, ',');
          put_json_str(&b, e->decs[j].s->name, (size_t)e->decs[j].s->len);
          say(&b, ":%lld", (long long)e->decs[j].v);
        }
        putc_(&b, '}');
      }
      if (e->nreads) {
        puts_(&b, ",\"reads\":{");
        for (int j = 0; j < e->nreads; j++) {
          if (j) putc_(&b, ',');
          put_json_str(&b, e->reads[j].s->name, (size_t)e->reads[j].s->len);
          if (e->reads[j].known) say(&b, ":%lld", (long long)e->reads[j].v);
          else puts_(&b, ":null");
        }
        putc_(&b, '}');
      }
    } else {
      puts_(&b, ",\"rule\":"); put_json_str(&b, e->rule_id, strlen(e->rule_id));
      puts_(&b, ",\"pattern\":"); put_json_str(&b, e->pattern, strlen(e->pattern));
      if (e->overlay) puts_(&b, ",\"overlay\":true");
      if (e->narms) {
        puts_(&b, ",\"arms\":[");
        for (int j = 0; j < e->narms; j++) {
          if (j) putc_(&b, ',');
          say(&b, "{\"rule\":\"%s\",\"arm\":%d,\"guard\":", e->arms[j].rule_id, e->arms[j].arm);
          put_json_str(&b, e->arms[j].guard, strlen(e->arms[j].guard));
          if (e->arms[j].has_val) say(&b, ",\"value\":%lld", (long long)e->arms[j].val);
          else puts_(&b, ",\"value\":null");
          say(&b, ",\"verdict\":\"%s\"}", e->arms[j].verdict);
        }
        putc_(&b, ']');
      }
      if (e->nrejs) {
        puts_(&b, ",\"rejected\":[");
        for (int j = 0; j < e->nrejs; j++) {
          if (j) putc_(&b, ',');
          say(&b, "{\"rule\":\"%s\",\"pattern\":", e->rejs[j].rule_id);
          put_json_str(&b, e->rejs[j].pattern, strlen(e->rejs[j].pattern));
          say(&b, ",\"span\":\"%s:%d\"}", e->rejs[j].w.file ? e->rejs[j].w.file : "", e->rejs[j].w.line);
        }
        putc_(&b, ']');
      }
    }
    if (e->notes) { puts_(&b, ",\"notes\":"); write_notes_json(&b, e->notes); }
    puts_(&b, "}\n");
    fwrite(b.d, 1, b.n, f);
  }
  b.n = 0;
  say(&b, "{\"summary\":{\"rounds\":%d,\"cells\":%d,\"executed\":%d,\"reused\":%d},\"ok\":%s,\"overlay\":{",
      round_, total_cells, total_executed, total_reused, ok ? "true" : "false");
  int first_o = 1;
  for (int i = 0; i < nover_list; i++) {
    if (!first_o) putc_(&b, ',');
    first_o = 0;
    say(&b, "\"%s\":%d", over_list[i]->id, over_list[i]->hits);
  }
  for (int i = 0; i < noversh_list; i++) {
    if (!first_o) putc_(&b, ',');
    first_o = 0;
    say(&b, "\"%s\":%d", oversh_list[i]->id, oversh_list[i]->hits);
  }
  puts_(&b, "}}\n");
  fwrite(b.d, 1, b.n, f);
  free(b.d); fclose(f);
}
static void print_why(const char *q) {
  if (!nevents) { printf("%s: nothing there\n", q); return; }
  int last_r = 0;
  for (int i = 0; i < nevents; i++) if (events[i].round > last_r) last_r = events[i].round;
  if (q[0] == '0' && (q[1] == 'x' || q[1] == 'X')) {
    i64 addr = (i64)strtoull(q + 2, 0, 16); int found = 0;
    for (int i = 0; i < nevents; i++) {
      Event *e = &events[i];
      if (e->round != last_r || addr < e->at || addr >= e->at + e->size) continue;
      found = 1;
      for (int d = 0; d < e->depth; d++) printf("  ");
      printf("0x%llx +%lld  %s    <- %s:%d", (unsigned long long)e->at, (long long)e->size, e->key, e->w.file ? e->w.file : "", e->w.line);
      if (e->rule_id) printf("  [%s]", e->rule_id);
      putchar('\n');
      for (Note *nt = e->notes; nt; nt = nt->next) {
        for (int d = 0; d < e->depth; d++) printf("  ");
        printf("  @%s", nt->head);
        for (int j = 0; j < nt->na; j++) printf(" %s", nt->args[j]);
        putchar('\n');
      }
    }
    if (!found) printf("%s: nothing there\n", q);
    return;
  }
  const char *col = strrchr(q, ':');
  if (col && col[1] >= '0' && col[1] <= '9') {
    int line = atoi(col + 1), plen = (int)(col - q), found = 0;
    int *hit_ids = calloc((size_t)nevents + 1, sizeof(int));
    for (int i = 0; i < nevents; i++) {
      Event *e = &events[i]; if (e->round != last_r) continue;
      int match_span = 0;
      if (e->w.file && e->w.line == line) {
        size_t fl = strlen(e->w.file);
        if ((int)fl >= plen && !memcmp(e->w.file + fl - plen, q, (size_t)plen)) match_span = 1;
      }
      if (match_span || (e->parent > 0 && hit_ids[e->parent])) {
        hit_ids[e->id] = 1; found = 1;
        for (int d = 0; d < e->depth; d++) printf("  ");
        printf("0x%llx +%lld  %s    <- %s:%d", (unsigned long long)e->at, (long long)e->size, e->key, e->w.file ? e->w.file : "", e->w.line);
        if (e->rule_id) printf("  [%s]", e->rule_id);
        putchar('\n');
      }
    }
    free(hit_ids);
    if (!found) printf("%s: nothing there\n", q);
    return;
  }
  /* Name query */
  int any = 0; i64 prev_v = 0; int has_prev = 0;
  for (int i = 0; i < nevents; i++) {
    Event *e = &events[i];
    for (int j = 0; j < e->ndecs; j++) {
      if (!strcmp(e->decs[j].s->name, q)) {
        if (!has_prev || e->decs[j].v != prev_v) {
          printf("round %d: %s = %lld (0x%llx)  decreed at %s:%d: %s\n",
                 e->round, q, (long long)e->decs[j].v, (unsigned long long)e->decs[j].v,
                 e->w.file ? e->w.file : "", e->w.line, e->key);
          prev_v = e->decs[j].v; has_prev = 1; any = 1;
        }
      }
    }
  }
  int rd = 0;
  for (int i = 0; i < nevents; i++) {
    Event *e = &events[i]; if (e->round != last_r) continue;
    for (int j = 0; j < e->nreads; j++)
      if (!strcmp(e->reads[j].s->name, q)) {
        printf("  read at 0x%llx by %s:%d: %s\n", (unsigned long long)e->at, e->w.file ? e->w.file : "", e->w.line, e->key);
        rd = 1;
      }
  }
  if (!any && !rd) printf("%s: no such name\n", q);
  else if (any && !rd) printf("  nobody reads it\n");
}
/* Provenance (SPEC 13.1): recursive leaf walk over final round event tree */
typedef struct { int *kids; int n, cap; } KidList;
static void prov_leaves(Buf *b, int eid, KidList *kids, int *chain, int clen, i64 at0, i64 off, int *first_row) {
  Event *e = &events[eid - 1];
  chain[clen++] = eid;
  i64 ksum = 0; int nk = 0;
  for (int i = 0; i < kids[eid].n; i++) {
    Event *k = &events[kids[eid].kids[i] - 1];
    if (k->size > 0) { ksum += k->size; nk++; }
  }
  if (!nk || ksum != e->size) {
    if (!*first_row) puts_(b, ",\n");
    *first_row = 0;
    say(b, "  {\"offset\":%lld,\"size\":%lld,\"address\":%lld,\"chain\":[",
        (long long)(off + e->at - at0), (long long)e->size, (long long)e->at);
    for (int i = 0; i < clen; i++) {
      Event *ce = &events[chain[i] - 1];
      if (i) putc_(b, ',');
      say(b, "{\"span\":\"%s:%d\"", ce->w.file ? ce->w.file : "", ce->w.line);
      if (ce->rule_id) { puts_(b, ",\"rule\":"); put_json_str(b, ce->rule_id, strlen(ce->rule_id)); }
      if (ce->notes) { puts_(b, ",\"notes\":"); write_notes_json(b, ce->notes); }
      putc_(b, '}');
    }
    puts_(b, "]}");
  } else {
    for (int i = 0; i < kids[eid].n; i++) {
      Event *k = &events[kids[eid].kids[i] - 1];
      if (k->size > 0) prov_leaves(b, k->id, kids, chain, clen, at0, off, first_row);
    }
  }
}
static void build_provenance_json(Buf *b, const char *root, char **overs, int novers) {
  char out_sha[65]; sha256_hex(out.d ? out.d : "", out.n, out_sha);
  puts_(b, "{\n \"format\":\"fiat.provenance\",\n \"version\":1,\n \"root\":");
  put_json_str(b, root, strlen(root));
  puts_(b, ",\n \"arguments\":[");
  for (int i = 0; i < nargs; i++) { if (i) putc_(b, ','); put_json_str(b, args[i], strlen(args[i])); }
  puts_(b, "],\n \"inputs\":{");
  int fi = 1;
  for (InputRec *r = inputs_head; r; r = r->next) {
    if (!fi) putc_(b, ',');
    fi = 0; put_json_str(b, r->path, strlen(r->path)); putc_(b, ':'); put_json_str(b, r->sha, 64);
  }
  puts_(b, "},\n \"overlays\":[");
  for (int i = 0; i < novers; i++) { if (i) putc_(b, ','); put_json_str(b, overs[i], strlen(overs[i])); }
  say(b, "],\n \"output\":{\"size\":%zu,\"sha256\":\"%s\"},\n \"bytes\":[\n", out.n, out_sha);

  KidList *kids = calloc((size_t)nevents + 1, sizeof(KidList));
  for (int i = 0; i < nevents; i++) {
    Event *e = &events[i]; if (e->round != round_) continue;
    int p = e->parent;
    if (kids[p].n == kids[p].cap) kids[p].kids = realloc(kids[p].kids, sizeof(int) * (size_t)(kids[p].cap = kids[p].cap * 2 + 4));
    kids[p].kids[kids[p].n++] = e->id;
  }
  int chain[512]; i64 off = 0; int first_row = 1;
  for (int i = 0; i < kids[0].n; i++) {
    Event *e = &events[kids[0].kids[i] - 1];
    if (e->size > 0) { prov_leaves(b, e->id, kids, chain, 0, e->at, off, &first_row); off += e->size; }
  }
  for (int i = 0; i <= nevents; i++) free(kids[i].kids);
  free(kids);
  puts_(b, "\n ]\n}\n");
}
static void write_provenance(const char *path, const char *root, char **overs, int novers) {
  FILE *f = fopen(path, "w"); if (!f) return;
  Buf b = {0};
  build_provenance_json(&b, root, overs, novers);
  fwrite(b.d, 1, b.n, f); free(b.d); fclose(f);
}
static uint16_t rd16le(const unsigned char *p) { return (uint16_t)p[0] | ((uint16_t)p[1] << 8); }
static uint64_t rd64le(const unsigned char *p) {
  uint64_t v = 0; for (int i = 0; i < 8; i++) v |= (uint64_t)p[i] << (i * 8); return v;
}
static void wr16le(unsigned char *p, uint16_t v) { p[0] = (unsigned char)v; p[1] = (unsigned char)(v >> 8); }
static void wr32le(unsigned char *p, uint32_t v) { for (int i = 0; i < 4; i++) p[i] = (unsigned char)(v >> (i * 8)); }
static void wr64le(unsigned char *p, uint64_t v) { for (int i = 0; i < 8; i++) p[i] = (unsigned char)(v >> (i * 8)); }
static void put_shdr(Buf *b, uint32_t name, uint32_t typ, uint64_t flags, uint64_t addr,
                     uint64_t off, uint64_t sz, uint32_t link, uint32_t info, uint64_t align, uint64_t entsz) {
  unsigned char h[64] = {0};
  wr32le(h + 0, name); wr32le(h + 4, typ); wr64le(h + 8, flags); wr64le(h + 16, addr);
  wr64le(h + 24, off); wr64le(h + 32, sz); wr32le(h + 40, link); wr32le(h + 44, info);
  wr64le(h + 48, align); wr64le(h + 56, entsz);
  put(b, h, 64);
}
static void append_elf_section(const char *sec_name, uint32_t sh_type, uint64_t sh_align,
                               const void *data, size_t data_n) {
  if (out.n < 64 || memcmp(out.d, "\x7f""ELF\x02\x01\x01", 7) != 0)
    die((Where){0, 0}, "ELF section embedding requires an ELF64 little-endian output");

  const unsigned char *eh = (const unsigned char *)out.d;
  uint64_t shoff = rd64le(eh + 40);
  uint16_t shent = rd16le(eh + 58);
  uint16_t shnum = rd16le(eh + 60);
  uint16_t shstr = rd16le(eh + 62);

  size_t align_mask = sh_align > 1 ? (size_t)(sh_align - 1) : 0;
  while (out.n & align_mask) putc_(&out, 0);
  uint64_t sec_off = (uint64_t)out.n;
  if (data_n) put(&out, data, data_n);
  uint64_t sec_sz = (uint64_t)data_n;
  size_t sec_name_len = strlen(sec_name) + 1;

  if (shoff != 0 && shent == 64 && shnum > 0 && shstr < shnum &&
      shoff + (uint64_t)shnum * 64 <= (uint64_t)out.n) {
    const unsigned char *shstr_hdr = (const unsigned char *)out.d + shoff + (uint64_t)shstr * 64;
    uint64_t old_str_off = rd64le(shstr_hdr + 24);
    uint64_t old_str_sz  = rd64le(shstr_hdr + 32);
    uint64_t new_str_off = (uint64_t)out.n;
    char *old_str_copy = malloc((size_t)old_str_sz + 1);
    memcpy(old_str_copy, out.d + old_str_off, (size_t)old_str_sz);
    put(&out, old_str_copy, (size_t)old_str_sz);
    free(old_str_copy);
    uint32_t sec_name_idx = (uint32_t)old_str_sz;
    put(&out, sec_name, sec_name_len);
    uint64_t new_str_sz = (uint64_t)out.n - new_str_off;

    while (out.n & 7) putc_(&out, 0);
    uint64_t new_shoff = (uint64_t)out.n;
    char *old_sh = malloc((size_t)shnum * 64);
    memcpy(old_sh, out.d + shoff, (size_t)shnum * 64);
    wr64le((unsigned char *)old_sh + (size_t)shstr * 64 + 24, new_str_off);
    wr64le((unsigned char *)old_sh + (size_t)shstr * 64 + 32, new_str_sz);
    put(&out, old_sh, (size_t)shnum * 64);
    free(old_sh);
    put_shdr(&out, sec_name_idx, sh_type, 0, 0, sec_off, sec_sz, 0, 0, sh_align, 0);

    unsigned char *ehw = (unsigned char *)out.d;
    wr64le(ehw + 40, new_shoff);
    wr16le(ehw + 60, (uint16_t)(shnum + 1));
  } else {
    uint64_t str_off = (uint64_t)out.n;
    putc_(&out, 0);
    put(&out, sec_name, sec_name_len);
    uint32_t shstr_name_idx = (uint32_t)(1 + sec_name_len);
    put(&out, ".shstrtab\0", 10);
    uint64_t str_sz = (uint64_t)out.n - str_off;

    while (out.n & 7) putc_(&out, 0);
    uint64_t new_shoff = (uint64_t)out.n;
    put_shdr(&out, 0,              0,       0, 0, 0,       0,      0, 0, 0,        0);
    put_shdr(&out, 1,              sh_type, 0, 0, sec_off, sec_sz, 0, 0, sh_align, 0);
    put_shdr(&out, shstr_name_idx, 3,       0, 0, str_off, str_sz, 0, 0, 1,        0);

    unsigned char *ehw = (unsigned char *)out.d;
    wr64le(ehw + 40, new_shoff);
    wr16le(ehw + 58, 64);
    wr16le(ehw + 60, 3);
    wr16le(ehw + 62, 2);
  }
}
static void append_elf_provenance_note(const char *root, char **overs, int novers) {
  Buf prov = {0};
  build_provenance_json(&prov, root, overs, novers);
  Buf note = {0};
  unsigned char nhdr[12];
  wr32le(nhdr + 0, 5);                   /* n_namesz: "FIAT\0" */
  wr32le(nhdr + 4, (uint32_t)prov.n);    /* n_descsz */
  wr32le(nhdr + 8, 1);                   /* n_type = 1 (fiat.provenance v1) */
  put(&note, nhdr, 12);
  put(&note, "FIAT\0\0\0\0", 8);
  put(&note, prov.d, prov.n);
  size_t pad = (4 - (prov.n & 3)) & 3;
  if (pad) put(&note, "\0\0\0", pad);
  free(prov.d);
  append_elf_section(".note.fiat.provenance", 7, 4, note.d, note.n);
  free(note.d);
}
static void put_uleb(Buf *b, uint64_t v) {
  do {
    unsigned char byte = (unsigned char)(v & 0x7f);
    v >>= 7;
    if (v) byte |= 0x80;
    putc_(b, (char)byte);
  } while (v);
}
static void put_sleb(Buf *b, int64_t v) {
  int more = 1;
  while (more) {
    unsigned char byte = (unsigned char)(v & 0x7f);
    v >>= 7;
    if ((v == 0 && !(byte & 0x40)) || (v == -1 && (byte & 0x40))) more = 0;
    else byte |= 0x80;
    putc_(b, (char)byte);
  }
}
static void append_elf_dwarf(const char *root) {
  /* Collect unique source files and top-level byte-emitting events from settled round */
  const char **files = 0; int nfiles = 0, fcap = 0;
  typedef struct { uint64_t at; uint64_t sz; int fidx; int line; } DRow;
  DRow *rows = 0; int nrows = 0, rcap = 0;
  uint64_t low_pc = UINT64_MAX, high_pc = 0;

  for (int i = 0; i < nevents; i++) {
    Event *e = &events[i];
    if (e->round != round_ || e->parent != 0 || e->size <= 0) continue;
    if (!e->w.file || e->w.line <= 0) continue;
    int fidx = -1;
    for (int j = 0; j < nfiles; j++) if (!strcmp(files[j], e->w.file)) { fidx = j + 1; break; }
    if (fidx < 0) {
      if (nfiles == fcap) files = realloc(files, sizeof(const char *) * (size_t)(fcap = fcap * 2 + 8));
      files[nfiles++] = e->w.file;
      fidx = nfiles;
    }
    if (nrows == rcap) rows = realloc(rows, sizeof(DRow) * (size_t)(rcap = rcap * 2 + 32));
    uint64_t at = (uint64_t)e->at, sz = (uint64_t)e->size;
    rows[nrows++] = (DRow){at, sz, fidx, e->w.line};
    if (at < low_pc) low_pc = at;
    if (at + sz > high_pc) high_pc = at + sz;
  }
  if (nrows == 0) { free(files); free(rows); return; }

  /* Build DWARF v4 .debug_line header body (after unit_length + version + header_length) */
  Buf hdr = {0};
  static const unsigned char std_ops[12] = {0, 1, 1, 1, 1, 0, 0, 0, 1, 0, 0, 1};
  putc_(&hdr, 1);                        /* minimum_instruction_length */
  putc_(&hdr, 1);                        /* maximum_operations_per_instruction (DWARF v4) */
  putc_(&hdr, 1);                        /* default_is_stmt */
  putc_(&hdr, (char)-5);                 /* line_base */
  putc_(&hdr, 14);                       /* line_range */
  putc_(&hdr, 13);                       /* opcode_base */
  put(&hdr, std_ops, 12);                /* standard_opcode_lengths */
  putc_(&hdr, 0);                        /* include_directories (empty) */
  for (int i = 0; i < nfiles; i++) {
    put(&hdr, files[i], strlen(files[i]) + 1);
    put_uleb(&hdr, 0);                   /* dir_index */
    put_uleb(&hdr, 0);                   /* mtime */
    put_uleb(&hdr, 0);                   /* size */
  }
  putc_(&hdr, 0);                        /* end of file_names */

  /* Build line number program */
  Buf prog = {0};
  uint64_t cur_addr = 0, end_addr = 0;
  int cur_file = 1, cur_line = 1, have_seq = 0;
  for (int i = 0; i < nrows; i++) {
    DRow r = rows[i];
    if (!have_seq || r.at < cur_addr) {
      if (have_seq) {
        if (end_addr > cur_addr) { putc_(&prog, 2); put_uleb(&prog, end_addr - cur_addr); }
        put(&prog, "\x00\x01\x01", 3);   /* DW_LNE_end_sequence */
      }
      unsigned char set_addr[11] = {0, 9, 2};
      wr64le(set_addr + 3, r.at);
      put(&prog, set_addr, 11);          /* DW_LNE_set_address */
      cur_addr = r.at; cur_file = 1; cur_line = 1; have_seq = 1;
    } else if (r.at > cur_addr) {
      putc_(&prog, 2);                   /* DW_LNS_advance_pc */
      put_uleb(&prog, r.at - cur_addr);
      cur_addr = r.at;
    }
    if (r.fidx != cur_file) {
      putc_(&prog, 4);                   /* DW_LNS_set_file */
      put_uleb(&prog, (uint64_t)r.fidx);
      cur_file = r.fidx;
    }
    if (r.line != cur_line) {
      putc_(&prog, 3);                   /* DW_LNS_advance_line */
      put_sleb(&prog, (int64_t)r.line - (int64_t)cur_line);
      cur_line = r.line;
    }
    putc_(&prog, 1);                     /* DW_LNS_copy */
    if (r.at + r.sz > end_addr) end_addr = r.at + r.sz;
  }
  if (have_seq) {
    if (end_addr > cur_addr) { putc_(&prog, 2); put_uleb(&prog, end_addr - cur_addr); }
    put(&prog, "\x00\x01\x01", 3);       /* DW_LNE_end_sequence */
  }

  /* Assemble complete .debug_line */
  Buf dline = {0};
  unsigned char lpre[10];
  wr32le(lpre + 0, (uint32_t)(2 + 4 + hdr.n + prog.n)); /* unit_length */
  wr16le(lpre + 4, 4);                                  /* version = 4 */
  wr32le(lpre + 6, (uint32_t)hdr.n);                    /* header_length */
  put(&dline, lpre, 10);
  put(&dline, hdr.d, hdr.n);
  put(&dline, prog.d, prog.n);
  free(hdr.d); free(prog.d);

  /* Minimal .debug_abbrev for one DW_TAG_compile_unit (required by addr2line/gdb) */
  static const unsigned char dabbrev[] = {
    1, 0x11, 0x00,                       /* abbrev 1: DW_TAG_compile_unit, DW_CHILDREN_no */
    0x03, 0x08,                          /* DW_AT_name,      DW_FORM_string */
    0x11, 0x01,                          /* DW_AT_low_pc,    DW_FORM_addr */
    0x12, 0x07,                          /* DW_AT_high_pc,   DW_FORM_data8 (length) */
    0x10, 0x17,                          /* DW_AT_stmt_list, DW_FORM_sec_offset */
    0x00, 0x00,                          /* end of attributes */
    0x00                                 /* end of abbrev table */
  };

  /* Minimal .debug_info CU pointing DW_AT_stmt_list = 0 into .debug_line */
  Buf dbody = {0};
  putc_(&dbody, 1);                      /* abbrev code 1 */
  put(&dbody, root, strlen(root) + 1);   /* DW_AT_name */
  unsigned char pcs[20];
  wr64le(pcs + 0, low_pc);               /* DW_AT_low_pc */
  wr64le(pcs + 8, high_pc - low_pc);     /* DW_AT_high_pc (offset from low_pc) */
  wr32le(pcs + 16, 0);                   /* DW_AT_stmt_list = 0 */
  put(&dbody, pcs, 20);

  Buf dinfo = {0};
  unsigned char ipre[11];
  wr32le(ipre + 0, (uint32_t)(2 + 4 + 1 + dbody.n)); /* unit_length */
  wr16le(ipre + 4, 4);                               /* version = 4 */
  wr32le(ipre + 6, 0);                               /* debug_abbrev_offset */
  ipre[10] = 8;                                      /* address_size = 8 */
  put(&dinfo, ipre, 11);
  put(&dinfo, dbody.d, dbody.n);
  free(dbody.d);

  append_elf_section(".debug_line",   1, 1, dline.d, dline.n);
  append_elf_section(".debug_abbrev", 1, 1, dabbrev, sizeof dabbrev);
  append_elf_section(".debug_info",   1, 1, dinfo.d, dinfo.n);
  free(dline.d); free(dinfo.d); free(files); free(rows);
}
static int rule_id_live(const char *id) {
  for (int b = 0; b < 1 << 14; b++)
    for (Sym *s = tab[b]; s; s = s->next) {
      for (Rule *r = s->over; r; r = r->older) if (!strcmp(r->id, id)) return 1;
      if (s->rround == round_) for (Rule *r = s->rules; r; r = r->older) if (!strcmp(r->id, id)) return 1;
    }
  return 0;
}
static void print_coverage(void) {
  for (int i = 0; i < nover_list; i++) {
    Rule *r = over_list[i];
    const char *stale = 0;
    for (Note *nt = r->notes; nt; nt = nt->next)
      if (!strcmp(nt->head, "for") && nt->na >= 1 && !rule_id_live(nt->args[0])) stale = nt->args[0];
    printf("%s:%d: %s: ", r->w.file ? r->w.file : "", r->w.line, r->pat_text);
    if (r->hits) printf("applied %d", r->hits); else printf("never applied");
    if (stale) printf("; stale, written for %s", stale);
    putchar('\n');
  }
}

/* ---------------------------------------------------------------- --probe mode for tools/dis.py */
static int run_probe(const char *lib_path) {
  nL = 0; load(lib_path, 0); Nodes top = {0}; parse(&top, 0, 0);
  settle_nodes(top);
  if (errs.n) { fprintf(stderr, "fiat: %.*s", (int)errs.n, errs.d); return 1; }
  /* Emit all classed registers */
  for (int b = 0; b < 1 << 14; b++)
    for (Sym *s = tab[b]; s; s = s->next)
      if (s->round == round_ && s->val.cls)
        printf("REG %s %lld %s\n", s->val.cls->name, (long long)s->val.v, s->name);
  /* Emit all rules defined in lib_path's basename */
  const char *lib_base = strrchr(lib_path, '/'); lib_base = lib_base ? lib_base + 1 : lib_path;
  for (int i = 0; i < top.c; i++) {
    if (top.n[i].k != RULE) continue;
    Rule *r = top.n[i].r;
    const char *fb = r->w.file ? strrchr(r->w.file, '/') : 0; fb = fb ? fb + 1 : (r->w.file ? r->w.file : "");
    if (strcmp(fb, lib_base)) continue;
    printf("RULE %s %d", r->pat[0].t.u.s->name, r->np);
    for (int j = 0; j < r->np; j++) {
      if (r->pat[j].lit) {
        Buf tb = {0}; show_span(&tb, (Span){&r->pat[j].t, 1}); putc_(&tb, 0);
        printf(" L:%s", tb.d); free(tb.d);
      } else if (r->pat[j].cls) printf(" C:%s:%s", r->pat[j].cap->name, r->pat[j].cls->name);
      else printf(" W:%s", r->pat[j].cap->name);
    }
    putchar('\n');
  }
  printf("READY\n"); fflush(stdout);

  probe_mode = 1;
  char linebuf[4096];
  while (fgets(linebuf, sizeof linebuf, stdin)) {
    size_t ll = strlen(linebuf);
    while (ll > 0 && (linebuf[ll-1] == '\n' || linebuf[ll-1] == '\r')) linebuf[--ll] = 0;
    if (!ll) continue;
    /* Format: POS FLOORS\tSTATEMENT   where FLOORS is "" or "path=idx,..." */
    char *tabp = strchr(linebuf, '\t');
    if (!tabp) { printf("ERR\n"); fflush(stdout); continue; }
    *tabp = 0; char *stmt = tabp + 1;
    i64 p_pos = strtoll(linebuf, 0, 10);
    char *fl_str = strchr(linebuf, ' ');
    /* Reset floors from previous probe */
    Sym *set_fl[32]; int nset_fl = 0;
    if (fl_str) {
      fl_str++;
      while (*fl_str) {
        char *eq = strchr(fl_str, '='); if (!eq) break;
        char *cm = strchr(eq + 1, ',');
        char kbuf[256]; size_t kl = (size_t)(eq - fl_str);
        if (kl < sizeof kbuf - 4) {
          snprintf(kbuf, sizeof kbuf, "^0%.*s", (int)kl, fl_str);
          Sym *fs = sy(kbuf); fs->floor = atoi(eq + 1);
          if (nset_fl < 32) set_fl[nset_fl++] = fs;
        }
        if (!cm) break;
        fl_str = cm + 1;
      }
    }
    wipe(&S); out.n = 0; errs.n = 0; probe_sig.n = 0; probe_arms_out = 1;
    pos = p_pos; cell = 0; count_ = 0; dyn = ""; under = 0; has_org = 0; at = (Where){"probe", 1};
    Span sp = lex(stmt, stmt + strlen(stmt), at);
    Node nd = {0}; nd.k = STMT; nd.t = sp; nd.w = at;
    exec(&nd, 0, pos, "", 0);
    for (int i = 0; i < nset_fl; i++) set_fl[i]->floor = 0;
    if (cap_cell_fls > 0) {
      for (CellFloor *cf = cell_fls[0]; cf; cf = cf->next) cf->fl->floor = 0;
      cell_fls[0] = 0;
    }
    if (errs.n || !out.n) printf("ERR\n");
    else {
      printf("OK ");
      for (size_t i = 0; i < out.n; i++) printf("%02x", (unsigned char)out.d[i]);
      printf(" %.*s\n", (int)probe_sig.n, probe_sig.d ? probe_sig.d : "");
    }
    fflush(stdout);
  }
  return 0;
}

static void clear_overlays(void) {
  for (int i = 0; i < nover_list; i++) over_list[i]->pat[0].t.u.s->over = 0;
  nover_list = 0; noversh_list = 0; overshapes = 0;
}
static void register_overlays(Nodes *over) {
  for (int i = 0; i < over->c && !session_die; i++) {
    Node *n = &over->n[i];
    if (n->k == RULE) {
      Sym *h = n->r->pat[0].t.u.s; n->r->over = 1; n->r->older = h->over; h->over = n->r;
      over_list = realloc(over_list, sizeof(Rule *) * (size_t)(nover_list + 1)); over_list[nover_list++] = n->r;
    } else if (n->k == SHAPE) {
      n->sh->over = 1; n->sh->older = overshapes; overshapes = n->sh;
      oversh_list = realloc(oversh_list, sizeof(Shape *) * (size_t)(noversh_list + 1)); oversh_list[noversh_list++] = n->sh;
    } else die(n->w, "an overlay holds only rules");
  }
}

/* ---------------------------------------------------------------- --session mode for spikes/settle.py */
static int run_session(void) {
  session_mode = 1; memo_on = 1;
  char line[1024];
  while (fgets(line, sizeof line, stdin)) {
    size_t ll = strlen(line);
    while (ll > 0 && (line[ll-1] == '\n' || line[ll-1] == '\r')) line[--ll] = 0;
    if (!strncmp(line, "PUT ", 4)) {
      char *sp = strrchr(line + 4, ' '); if (!sp) continue;
      *sp = 0; const char *path = line + 4; size_t len = (size_t)strtoull(sp + 1, 0, 10);
      char *buf = malloc(len + 1);
      if (len && fread(buf, 1, len, stdin) != len) { free(buf); break; }
      buf[len] = 0;
      VFile *vf = 0;
      for (VFile *v = vfiles; v; v = v->next) if (!strcmp(v->path, path)) { vf = v; break; }
      if (!vf) { vf = calloc(1, sizeof *vf); vf->path = malloc(strlen(path) + 1); strcpy(vf->path, path); vf->next = vfiles; vfiles = vf; }
      else free(vf->data);
      vf->data = buf; vf->len = (i64)len;
      /* Invalidate cached file() symbol if present */
      Sym *fs = sy(path); fs->loaded = 0;
    } else if (!strcmp(line, "RESET")) {
      memo_clear_all();
    } else if (!strncmp(line, "MAXAGE ", 7)) {
      memo_max_age = atoi(line + 7);
    } else if (!strcmp(line, "MEMO_COUNT")) {
      printf("MEMO %d\n", memo_count);
      fflush(stdout);
    } else if (!strncmp(line, "BUILD ", 6)) {
      const char *root = line + 6;
      memo_build_id++;
      clear_overlays();
      session_die = 0; session_err[0] = 0; nL = 0; nsrc_overs = 0; loading_overlay = 0;
      Nodes top = {0}, over = {0};
      load(root, 0);
      if (!session_die) parse(&top, 0, 0);
      if (!session_die && nsrc_overs > 0) {
        loading_overlay = 1;
        for (int i = 0; i < nsrc_overs && !session_die; i++) {
          nL = 0; load(src_overs[i], 0);
          if (!session_die) parse(&over, 0, 0);
        }
        loading_overlay = 0;
        if (!session_die) register_overlays(&over);
      }
      if (!session_die) settle_nodes(top);
      memo_evict(memo_max_age);
      if (session_die) {
        printf("ERR %d %d %d %d %zu\n", round_, total_cells, total_executed, total_reused, strlen(session_err));
        fwrite(session_err, 1, strlen(session_err), stdout);
      } else if (errs.n) {
        printf("ERR %d %d %d %d %zu\n", round_, total_cells, total_executed, total_reused, errs.n);
        fwrite(errs.d, 1, errs.n, stdout);
      } else {
        printf("OK %d %d %d %d %zu\n", round_, total_cells, total_executed, total_reused, out.n);
        if (out.n) fwrite(out.d, 1, out.n, stdout);
      }
      fflush(stdout);
    }
  }
  return 0;
}

/* ---------------------------------------------------------------- main */
int main(int argc, char **argv) {
  struct { Sym **p; const char *s; } kw[] = {{&k_end,"end"},{&k_else,"else"},{&k_if,"if"},{&k_rule,"rule"},{&k_let,"let"},{&k_emit,"emit"},{&k_fill,"fill"},{&k_org,"org"},
    {&k_assert,"assert"},{&k_ghost,"ghost"},{&k_next,"next"},{&k_include,"include"},{&k_with,"with"},{&k_use,"use"},{&k_as,"as"},{&k_bytes,"bytes"},{&k_known,"known"},{&k_has,"has"},{&k_last,"last"},{&k_fits,"fits"},{&k_len,"len"},{&k_file,"file"},{&k_arg,"arg"},
    {&o_arrow,"=>"},{&o_bar,"|"},{&o_colon,":"},{&o_comma,","},{&o_lb,"["},{&o_rb,"]"},{&o_lp,"("},{&o_rp,")"},{&o_dollar,"$"},{&o_eq,"="},{&o_q,"?"},{&o_at,"@"},{&o_minus,"-"},{&o_tilde,"~"},{&o_bang,"!"}};
  for (size_t i = 0; i < sizeof kw / sizeof *kw; i++) *kw[i].p = sy(kw[i].s);

  int a = 1, opt_stats = 0, opt_cov = 0, opt_prov_note = 0, opt_dwarf = 0;
  const char *opt_trace = 0, *opt_why = 0, *opt_prov = 0, *opt_names = 0;
  char *cli_overs[64]; int ncli_overs = 0;
  Nodes over = {0}, top = {0};

  while (a < argc && argv[a][0] == '-' && argv[a][1] == '-') {
    if (!strcmp(argv[a], "--probe") && a + 1 < argc) return run_probe(argv[a + 1]);
    if (!strcmp(argv[a], "--session")) return run_session();
    if (!strcmp(argv[a], "--with") && a + 1 < argc) {
      if (ncli_overs < 64) cli_overs[ncli_overs++] = argv[a + 1];
      a += 2;
    } else if (!strcmp(argv[a], "--stats")) { opt_stats = 1; a++; }
    else if (!strcmp(argv[a], "--listing")) { listing = 1; a++; }
    else if (!strcmp(argv[a], "--coverage")) { opt_cov = 1; a++; }
    else if (!strcmp(argv[a], "--trace") && a + 1 < argc) { opt_trace = argv[a + 1]; a += 2; }
    else if (!strcmp(argv[a], "--why") && a + 1 < argc) { opt_why = argv[a + 1]; a += 2; }
    else if (!strcmp(argv[a], "--provenance") && a + 1 < argc) { opt_prov = argv[a + 1]; want_provenance = 1; a += 2; }
    else if (!strcmp(argv[a], "--provenance-note")) { opt_prov_note = 1; want_provenance = 1; a++; }
    else if (!strcmp(argv[a], "--dwarf")) { opt_dwarf = 1; a++; }
    else if (!strcmp(argv[a], "--names") && a + 1 < argc) { opt_names = argv[a + 1]; a += 2; }
    else { fprintf(stderr, "unknown option: %s\n", argv[a]); return 2; }
  }
  if (argc - a < 2) { fputs("usage: fiat0 [OPTION...] IN.fi OUT [ARG...]\n", stderr); return 2; }

  tracing = (opt_trace || opt_why || opt_prov || opt_prov_note || opt_dwarf) ? 1 : 0;

  /* Load root source first (collecting any source-level `with "path"` directives) */
  nsrc_overs = 0; loading_overlay = 0; nL = 0;
  load(argv[a], 0); parse(&top, 0, 0);

  /* Load source `with` overlays first, then CLI `--with` overlays so CLI outranks source */
  int novers = nsrc_overs + ncli_overs;
  char **overs = novers ? malloc(sizeof *overs * (size_t)novers) : 0;
  for (int i = 0; i < nsrc_overs; i++) overs[i] = src_overs[i];
  for (int i = 0; i < ncli_overs; i++) overs[nsrc_overs + i] = cli_overs[i];
  loading_overlay = 1;
  for (int i = 0; i < novers; i++) { nL = 0; load(overs[i], 0); parse(&over, 0, 0); }
  loading_overlay = 0;
  register_overlays(&over);

  args = argv + a + 2; nargs = argc - a - 2;
  settle_nodes(top);

  if (opt_trace) write_trace_file(opt_trace, errs.n == 0);
  if (opt_why) print_why(opt_why);
  if (errs.n) { fprintf(stderr, "fiat: %.*s", (int)errs.n, errs.d); return 1; }

  if (opt_prov) write_provenance(opt_prov, argv[a], overs, novers);
  if (opt_prov_note) append_elf_provenance_note(argv[a], overs, novers);
  if (opt_dwarf) append_elf_dwarf(argv[a]);

  FILE *f = fopen(argv[a+1], "wb");
  if (!f || (out.n && fwrite(out.d, 1, out.n, f) != out.n) || fclose(f)) die((Where){0, 0}, "cannot write output");
  chmod(argv[a+1], 0755);
  if (opt_names) {
    FILE *nf = fopen(opt_names, "w");
    if (nf) {
      for (int b = 0; b < 1 << 14; b++)
        for (Sym *s = tab[b]; s; s = s->next)
          if (s->round == round_)
            fprintf(nf, "%s %lld %d %s\n", s->name, (long long)s->val.v, s->val.k, s->val.cls ? s->val.cls->name : "-");
      fclose(nf);
    }
  }
  if (listing) {
    for (int i = 0; i < nlrows; i++) {
      printf("%08llx  ", (unsigned long long)lrows[i].at);
      for (size_t j = 0; j < lrows[i].nbytes && j < 12; j++) printf("%02x", lrows[i].bytes[j]);
      for (size_t j = lrows[i].nbytes; j < 12; j++) printf("  ");
      printf(" ");
      for (int d = 0; d < lrows[i].depth; d++) printf("  ");
      printf("%s\n", lrows[i].key);
    }
  }
  if (opt_cov) print_coverage();
  if (opt_stats) printf("rounds %d cells %d executed %d reused %d, %zu bytes\n", round_, total_cells, total_executed, total_reused, out.n);
  return 0;
}
