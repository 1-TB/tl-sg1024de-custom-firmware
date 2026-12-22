/* JSON API under /api/v1/ and the web manager at /ui, in front of the stock web server. Everything else goes to the stock login check.
   Runs only when a request arrives, never at boot. Protocol: docs/API.md */
typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;
/* The compiler calls this for zeroed arrays. volatile keeps it from compiling itself into a call to memset. */
void *memset(void *p, int v, u32 n) { volatile u8 *b = p; while (n--) *b++ = v; return p; }
#include "sha256.h"
#include "../build/api_config.h"    /* generated: API_KEY, UI_DATA, UI_SIZE */

#define FN(addr, ret, ...) ((ret (*)(__VA_ARGS__))(addr))
#define stock_gate   FN(0xBFC3C688, int, u8 *)
#define http_begin   FN(0xBFC3AD58, void, void *)
#define http_status  FN(0xBF01C1E0, void, void *, int)
#define http_header  FN(0xBF01C104, void, void *, const char *)
#define http_send    FN(0xBF01BF68, void, void *, const void *, int)
#define http_end     FN(0xBFC3ADB0, void, void *)
#define reg_get      FN(0xBFC10858, int, int, u32, u32 *)         /* unit, register, value */
#define table_read   FN(0xBFC878BC, int, int, int, int, u32 *)
#define get_name     FN(0xBFC4E4CC, int, char *)                  /* 33 bytes */
#define get_mac      FN(0xBFC4E4D4, int, u8 *)
#define get_ip       FN(0xBFC4E1AC, int, u8 *, u8 *, u8 *)        /* address, mask, gateway */
#define get_firmware FN(0xBFC4E220, int, char *)                  /* copies 64 bytes */
#define port_enabled FN(0xBFC56AF8, int, int, u32 *)
#define port_config  FN(0xBFC56844, int, int, u8 *)
#define port_link    FN(0xBFC567D0, int, int, u32 *)              /* byte link; words duplex, speed, .. */
#define vlan_mode    FN(0xBFC53A5C, int, u32 *)                   /* 2 = 802.1Q */
#define vlan_list    FN(0xBFC4EC18, int, short *)                 /* 0x84 bytes, 32 slots, -1 = end */
#define vlan_get     FN(0xBFC4EB70, int, int, u8 *)               /* 0x28 bytes */
#define port_pvid    FN(0xBFC53B3C, int, int, u16 *)
#define hw_port      FN(0xBFC52798, int, int, u32 *)
#define logical_port FN(0xBFC52F24, int, u32 *, int)
#define PORTS 24
static u32 reg_read(int unit, u32 reg) { u32 v = 0; reg_get(unit, reg, &v); return v; }

/* The 2 KB above the stack top. Nothing in the stock firmware uses it, and it is not cleared at boot: check the magic. */
#define CLIENTS 8
struct state { u32 magic, nonce[4]; struct { u32 id[2], n; } c[CLIENTS]; u32 check; };
#define S ((volatile struct state *)0xBF01FE00)
#define MAGIC 0x54505357u

typedef struct { u8 *conn; int n; char b[120]; } out;
static void flush(out *o) { if (o->n) http_send(o->conn, o->b, o->n); o->n = 0; }
static void ch(out *o, u32 c) { if (o->n == (int)sizeof o->b) flush(o); o->b[o->n++] = c; }
static void str(out *o, const char *s) { while (*s) ch(o, (u8)*s++); }
static void hex(out *o, u32 v, int digits) { while (digits--) { u32 x = v >> (4 * digits) & 15; ch(o, x < 10 ? '0' + x : 'a' + x - 10); } }
static void dec(out *o, u32 hi, u32 lo) {                         /* 64-bit value, long division in 16-bit steps */
    char t[20]; int n = 0;
    do { u32 r = 0, v[4] = { hi >> 16, hi & 0xFFFF, lo >> 16, lo & 0xFFFF };
        for (int i = 0; i < 4; i++) { r = r << 16 | v[i]; v[i] = r / 10; r %= 10; }
        hi = v[0] << 16 | v[1]; lo = v[2] << 16 | v[3]; t[n++] = '0' + r; } while (hi | lo);
    while (n) ch(o, t[--n]);
}
static void num(out *o, const char *key, u32 v) { str(o, key); dec(o, 0, v); }
static void quoted(out *o, const char *s, int max) {
    ch(o, '"');
    for (; max-- && *s; s++) { u32 c = (u8)*s;
        if (c < 32 || c > 126 || c == '"' || c == '\\' || c == '<') { str(o, "\\u00"); hex(o, c, 2); } else ch(o, c); }
    ch(o, '"');
}
static void mac(out *o, u32 hi, u32 lo) { for (int i = 5; i >= 0; i--) { hex(o, i > 3 ? hi >> (8 * (i - 4)) : lo >> (8 * i), 2); if (i) ch(o, ':'); } }
static void ip(out *o, const u8 *a) { ch(o, '"'); for (int i = 0; i < 4; i++) { dec(o, 0, a[i]); ch(o, i < 3 ? '.' : '"'); } }

static void start(out *o, u8 *conn, int status) {
    o->conn = conn; o->n = 0; http_begin(conn); http_status(conn, status);
    http_header(conn, "Content-Type: application/json"); http_header(conn, "Cache-Control: no-store"); http_header(conn, "Access-Control-Allow-Origin: *");
}
static int end(out *o) { flush(o); http_end(o->conn); return 0; }
static u32 cycles(void) { u32 v; __asm__ volatile("mfc0 %0, $9" : "=r"(v)); return v; }

static void new_nonce(void) {
    sha s; u32 r[8]; hmac_init(&s, API_KEY);
    for (int i = 0; i < 0x200 / 4; i++) { u32 v = ((volatile u32 *)0xBF01FE00)[i]; sha_add(&s, &v, 4); }     /* leftovers, includes the old nonce */
    for (int i = 0; i < 28; i++) { u32 v = reg_read(0, 0x1204 + 256 * i) + cycles(); sha_add(&s, &v, 4); }     /* traffic counters and timing */
    hmac_end(&s, API_KEY, r);
    for (int i = 0; i < 4; i++) S->nonce[i] = r[i];
    for (int i = 0; i < CLIENTS; i++) S->c[i].id[0] = S->c[i].id[1] = S->c[i].n = 0;
    S->magic = MAGIC; S->check = ~MAGIC;
}
static int from_hex(const u8 *p, int digits, u32 *v) {
    for (*v = 0; digits--; p++) { u32 c = *p, x = c - '0' < 10 ? c - '0' : c - 'a' < 6 ? c - 'a' + 10 : 16; if (x > 15) return 0; *v = *v << 4 | x; }
    return 1;
}
/* The URL must end in [?&]c=<16 hex>&n=<8 hex>&s=<64 hex>. s = HMAC-SHA256(key, "GET " + URL before "&s=" + "\n" + nonce in hex). */
static int authorized(const u8 *url, int len) {
    sha s; u32 r[8], id[2], n, x, bad = 0; const u8 *t = url + len - 96;
    if (len < 106 || (t[-1] != '?' && t[-1] != '&') || t[0] != 'c' || t[1] != '=' || t[18] != '&' || t[19] != 'n' || t[20] != '=' || t[29] != '&' || t[30] != 's' || t[31] != '=') return 0;
    if (!from_hex(t + 2, 8, id) || !from_hex(t + 10, 8, id + 1) || !from_hex(t + 21, 8, &n) || !n || !(id[0] | id[1])) return 0;
    hmac_init(&s, API_KEY); sha_add(&s, "GET ", 4); sha_add(&s, url, len - 67); sha_byte(&s, '\n');
    for (int i = 0; i < 32; i++) { x = S->nonce[i >> 3] >> (28 - 4 * (i & 7)) & 15; sha_byte(&s, x < 10 ? '0' + x : 'a' + x - 10); }
    hmac_end(&s, API_KEY, r);
    for (int i = 0; i < 8; i++) { if (!from_hex(t + 32 + 8 * i, 8, &x)) return 0; bad |= x ^ r[i]; }
    if (bad) return 0;
    for (int i = 0; i < CLIENTS; i++) {
        int empty = !(S->c[i].id[0] | S->c[i].id[1]);
        if (!empty && (S->c[i].id[0] != id[0] || S->c[i].id[1] != id[1])) continue;
        if (n <= S->c[i].n) return 0;                              /* replayed or out of order */
        S->c[i].id[0] = id[0]; S->c[i].id[1] = id[1]; S->c[i].n = n; return 1;
    }
    new_nonce(); return 0;                                         /* table full: old signatures die with the old nonce, clients retry */
}
static void hello(out *o) {
    str(o, "\"api\":1,\"model\":\"TL-SG1024DE\",\"nonce\":\""); for (int i = 0; i < 4; i++) hex(o, S->nonce[i], 8); ch(o, '"');
}

static void system_info(out *o) {
    char t[68]; u8 a[4], m[4], g[4], e[6];
    for (int i = 0; i < 68; i++) t[i] = 0;
    get_name(t); str(o, "{\"name\":"); quoted(o, t, 32);
    get_mac(e); str(o, ",\"mac\":\""); mac(o, e[0] << 8 | e[1], (u32)e[2] << 24 | e[3] << 16 | e[4] << 8 | e[5]);
    get_ip(a, m, g); str(o, "\",\"ip\":"); ip(o, a); str(o, ",\"mask\":"); ip(o, m); str(o, ",\"gateway\":"); ip(o, g);
    for (int i = 0; i < 68; i++) t[i] = 0;
    get_firmware(t); str(o, ",\"firmware\":"); quoted(o, t, 64); num(o, ",\"build\":", API_BUILD); num(o, ",\"ports\":", PORTS); ch(o, '}');
}
static void counter(out *o, const char *key, u32 reg) {            /* 64-bit byte counter, high word first */
    u32 h, l, h2 = reg_read(0, reg); do { h = h2; l = reg_read(0, reg + 4); h2 = reg_read(0, reg); } while (h != h2);
    str(o, key); dec(o, h, l);
}
static void ports(out *o) {
    str(o, "{\"ports\":[");
    for (int p = 0; p < PORTS; p++) {
        u32 on = 0, l[8] = {0}, lp = 0, hp = 0; u16 pvid = 0; u8 cfg[4] = {0};
        port_enabled(p, &on); port_link(p, l); port_config(p, cfg); port_pvid(p, &pvid); logical_port(&lp, p); hw_port(lp, &hp);
        u32 up = l[0] >> 24, r = 0x1200 + 256 * (hp & 31);
        num(o, p ? ",{\"port\":" : "{\"port\":", p + 1); num(o, ",\"enabled\":", !!on); num(o, ",\"link\":", !!up);
        num(o, ",\"speed\":", !up ? 0 : l[2] == 0 ? 10 : l[2] == 1 ? 100 : l[2] == 2 ? 1000 : 0); num(o, ",\"fullDuplex\":", up && l[1]);
        num(o, ",\"config\":", cfg[0]); num(o, ",\"pvid\":", pvid); num(o, ",\"hw\":", hp);
        counter(o, ",\"rxBytes\":", r); counter(o, ",\"txBytes\":", r + 8);
        num(o, ",\"rxUnicast\":", reg_read(0, r + 0x14)); num(o, ",\"rxMulticast\":", reg_read(0, r + 0x18)); num(o, ",\"rxBroadcast\":", reg_read(0, r + 0x1C));
        num(o, ",\"txUnicast\":", reg_read(0, r + 0x20)); num(o, ",\"txMulticast\":", reg_read(0, r + 0x24)); num(o, ",\"txBroadcast\":", reg_read(0, r + 0x28));
        num(o, ",\"rxDiscards\":", reg_read(0, r + 0x10)); num(o, ",\"txDiscards\":", reg_read(0, r + 0x2C)); ch(o, '}');
    }
    str(o, "]}");
}
static void vlans(out *o) {
    u32 mode = 0; short list[66]; u32 v[10]; int first = 1;
    vlan_mode(&mode); num(o, "{\"enabled\":", mode == 2); str(o, ",\"vlans\":[");
    if (mode == 2) { vlan_list(list);
        for (int i = 0; i < 32 && list[i] >= 0; i++) {
            vlan_get(list[i], (u8 *)v); if (!((u8 *)v)[0x24]) continue;
            num(o, first ? "{\"id\":" : ",{\"id\":", *(u16 *)v); first = 0; str(o, ",\"name\":"); quoted(o, (char *)v + 2, 18);
            num(o, ",\"members\":", v[5] & 0xFFFFFF); num(o, ",\"tagged\":", v[7] & 0xFFFFFF); ch(o, '}');
        } }
    str(o, "]}");
}
static void macs(out *o, int page) {
    u32 w[5]; int slot = page << 10, stop = page == 8 ? 0x2040 : slot + 1024, first = 1, err = 0;
    str(o, "{\"macs\":[");
    for (; slot < stop; slot++) {
        err = slot < 0x2000 ? table_read(0, 10, slot, w) : table_read(0, 4, slot - 0x2000, w);
        if (err) break;
        if ((w[0] & 0x00600000) || (!(w[0] & 0x000E0000) && !(w[1] & 0xD0000000)) || (w[1] & 0x00100000)) continue;    /* see mactable.c */
        str(o, first ? "{\"mac\":\"" : ",{\"mac\":\""); first = 0;
        mac(o, w[1] >> 12 & 0xFFFF, w[1] << 20 | w[2] >> 12);
        num(o, "\",\"hw\":", w[0] >> 12 & 31); num(o, ",\"vlan\":", w[2] & 0xFFF); num(o, ",\"static\":", w[0] >> 19 & 1); ch(o, '}');
    }
    num(o, "],\"page\":", page); str(o, ",\"pages\":9"); num(o, ",\"error\":", err); ch(o, '}');
}
static int is(const u8 *p, const char *name) { while (*name) if (*p++ != (u8)*name++) return 0; return *p == '?' || *p == ' '; }

__attribute__((section(".text.entry"))) int api_gate(u8 *conn) {
    const u8 *url = *(const u8 **)(conn + 0x8C), *p = url + 8; out o; int len = 0;
    if (*(int *)(conn + 4) == 1) {
        if (is(url, "/ui")) {
            http_begin(conn); http_status(conn, 200); http_header(conn, "Content-Type: text/html; charset=utf-8"); http_header(conn, "Content-Encoding: gzip");
            http_header(conn, "Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'");
            http_send(conn, (const void *)UI_DATA, UI_SIZE); http_end(conn); return 0;
        }
        if (url[0] == '/' && url[1] == 'a' && url[2] == 'p' && url[3] == 'i' && url[4] == '/' && url[5] == 'v' && url[6] == '1' && url[7] == '/') {
            while (len < 400 && url[len] > ' ') len++;
            if (S->magic != MAGIC || S->check != ~MAGIC) new_nonce();
            if (is(p, "hello")) { start(&o, conn, 200); ch(&o, '{'); hello(&o); ch(&o, '}'); return end(&o); }
            int ok = authorized(url, len);
            start(&o, conn, 200);
            if (!ok) { str(&o, "{\"error\":\"unauthorized\","); hello(&o); ch(&o, '}'); }
            else if (is(p, "system")) system_info(&o);
            else if (is(p, "ports")) ports(&o);
            else if (is(p, "vlans")) vlans(&o);
            else if (is(p, "macs") && p[4] == '?' && p[5] == 'p' && p[6] == '=' && p[7] >= '0' && p[7] <= '8' && p[8] == '&') macs(&o, p[7] - '0');
            else str(&o, "{\"error\":\"not found\"}");
            return end(&o);
        }
    }
    return stock_gate(conn);
}
