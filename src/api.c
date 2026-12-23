/* JSON API under /api/v1/ and the web manager at /ui, in front of the stock web server. Everything else goes to the stock login check.
   Runs only when a request arrives, never at boot. Protocol: docs/API.md */
typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;
/* The compiler calls this for zeroed arrays. volatile keeps it from compiling itself into a call to memset. */
void *memset(void *p, int v, u32 n) { volatile u8 *b = p; while (n--) *b++ = v; return p; }
#include "sha256.h"
#include "../build/api_config.h"    /* generated: UI_DATA, UI_SIZE, API_BUILD */
#include "update.h"
#define API_KEY ((const u8 *)0xBFCFEE00)                           /* in a block of its own that updates never contain */

#define FN(addr, ret, ...) ((ret (*)(__VA_ARGS__))(addr))
#define stock_gate   FN(0xBFC3C688, int, u8 *)                    /* TP-Link's pages, only in test images (STOCK_PAGES) */
#define http_begin   FN(0xBFC3AD58, void, void *)
#define http_status  FN(0xBF01C1E0, void, void *, int)
#define http_header  FN(0xBF01C104, void, void *, const char *)
#define http_send    FN(0xBF01BF68, void, void *, const void *, int)
#define http_end     FN(0xBFC3ADB0, void, void *)
#define reg_get      FN(0xBFC10858, int, int, u32, u32 *)         /* unit, register, value */
#define get_name     FN(0xBFC4E4CC, int, char *)                  /* 33 bytes */
#define get_mac      FN(0xBFC4E4D4, int, u8 *)
#define get_ip       FN(0xBFC4E1AC, int, u8 *, u8 *, u8 *)        /* address, mask, gateway */
#define dhcp_get     FN(0xBFC4DE30, int, u32 *)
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
static __attribute__((noinline)) u32 reg_read(int unit, u32 reg) { u32 v = 0; reg_get(unit, reg, &v); return v; }

/* State lives in the 2 KB above the stack top, which the stock firmware never uses. The bootloader's stack reaches down to 0xBF01FDC8, so stay below that.
   READY is a counter of the TDDP protocol, which build 2 turned off. Startup zeroes it, so every boot gets a new nonce. */
#define CLIENTS 8
struct state { u32 nonce[4]; struct { u32 id[2], n; } c[CLIENTS]; u32 pending, cycle, cycle_end, until, mid[16], ticks, cycle_ticks, up, up_rest, up_last; };   /* cycle_end, until: clock() values */
#define S ((volatile struct state *)0xBF01FA00)
#define READY (*(volatile u32 *)0xBF013214)
#define MAGIC 0x54505357u
/* The clock: hardware timer 1, which nothing else uses, at the divider of the stock timer 0 (20 counts per ms, 28 bits, 3.7 hours). The stock firmware
   loses time while it answers requests: its one-second routine only gets a flag, and the 50 ms interrupt is held back as well.
   CLOCK_START is a counter of the disabled TDDP, zeroed at startup. A restart may leave the timer running, so times count from that value.
   The lost seconds only ever make the stock count too slow. So every timer also counts those and ends with whichever comes first: if timer 1 stood still, all still end. */
#define TIMER1 ((volatile u32 *)0xB8003110)                       /* length, count, control, interrupt */
#define CLOCK_START (*(volatile u32 *)0xBF013210)
#define HZ 20000
static __attribute__((noinline)) u32 clock(void) {
    if (!CLOCK_START) { TIMER1[0] = 0x0FFFFFFF; TIMER1[3] = 0x10000; TIMER1[2] = 0x11002710; CLOCK_START = TIMER1[1] | 0x80000000; S->ticks = S->up = S->up_rest = 0; S->up_last = TIMER1[1]; }
    return TIMER1[1] & 0x0FFFFFFF;
}
static u32 uptime(void) { u32 t = ((clock() - CLOCK_START) & 0x0FFFFFFF) / HZ; return t > S->ticks ? t : S->ticks; }      /* only valid for the first 3.7 hours */
static u32 after(int seconds) { return clock() + seconds * HZ; }
static int left(u32 end) { return (int)((end - clock()) << 4) >> 4; }                           /* counts until then, negative = over */
#define COUNTDOWN (*(volatile int *)0xBF0013E0)                   /* seconds until the stock main loop restarts the switch, 0 = off */

/* The stock setters write the whole configuration to flash every time. build3.py makes the save function start here instead:
   while a change waits for confirmation nothing is saved, so the undo restart really restores the old settings.
   READY is 0 during boot, so a factory reset of damaged settings still saves. Uses only registers a function may destroy. */
__asm__(".section .text\n.set push\n.set noreorder\n.set noat\n.globl save_hook\n.type save_hook,@function\nsave_hook:\n"
    "lui $t0, 0xBF01\nlw $t1, 0x3214($t0)\nlui $t2, 0x5450\nori $t2, $t2, 0x5357\nbne $t1, $t2, 1f\nlui $t0, 0xBF02\n"     /* READY != MAGIC */
    "lw $t1, -0x590($t0)\nbeqz $t1, 1f\nlui $t0, 0xBF00\n"                                                                  /* !S->pending */
    "lw $t1, 0x13E0($t0)\nblez $t1, 1f\nnop\njr $ra\nmove $v0, $zero\n"                                                    /* COUNTDOWN <= 0 */
    "1: addiu $sp, $sp, -0x28\nj 0xBFC4F1B0\nsw $ra, 0x24($sp)\n.size save_hook, .-save_hook\n.set pop\n");
_Static_assert(__builtin_offsetof(struct state, pending) == 0x70, "save_hook reads 0xBF01FA70");

/* A crash ends here (vectors in build3.py): save what happened in RAM that survives the restart, then restart like loader.c. */
#define CRASH ((volatile u32 *)0xBF01FB00)      /* magic, epc, cause, badvaddr, status, step, 16 registers, words saved, then up to 48 words of the stack. Web requests run inside the network interrupt, where the CPU keeps the old epc; then ra and the stack tell the place */
#define STEP CRASH[80]                           /* which API change is running, for restarts that leave no crash record */
__asm__(".section .text\n.set push\n.set noreorder\n.set noat\n.globl crash_entry\n.type crash_entry,@function\ncrash_entry:\n"
    "lui $k1, 0xBF02\nsw $1, -1256($k1)\nsw $2, -1252($k1)\nsw $3, -1248($k1)\nsw $4, -1244($k1)\nsw $5, -1240($k1)\nsw $6, -1236($k1)\nsw $7, -1232($k1)\nsw $8, -1228($k1)\nsw $9, -1224($k1)\nsw $25, -1220($k1)\nsw $16, -1216($k1)\nsw $17, -1212($k1)\nsw $18, -1208($k1)\nsw $19, -1204($k1)\nsw $29, -1200($k1)\nsw $31, -1196($k1)\n"
    "mfc0 $k0, $14\nsw $k0, -1276($k1)\nmfc0 $k0, $13\nsw $k0, -1272($k1)\nmfc0 $k0, $8\nsw $k0, -1268($k1)\nmfc0 $k0, $12\nsw $k0, -1264($k1)\n"
    "li $t0, 0x43525348\nsw $t0, -1280($k1)\nsw $zero, -1192($k1)\n"                    /* CRSH */
    "lui $t0, 0xBF02\naddiu $t0, $t0, -8192\nsubu $t1, $sp, $t0\nsrl $t1, $t1, 13\nbnez $t1, 2f\nandi $t1, $sp, 3\nbnez $t1, 2f\n"
    "move $t0, $sp\naddiu $t1, $k1, -1188\naddiu $a0, $t1, 192\n1: lw $a1, 0($t0)\nsw $a1, 0($t1)\naddiu $t1, $t1, 4\nbne $t1, $a0, 1b\naddiu $t0, $t0, 4\nli $a0, 48\nsw $a0, -1192($k1)\n"
    "2: lui $k1, 0xB800\nlui $t1, 0x400\nlw $k0, 0x3500($k1)\nins $k0, $zero, 26, 1\nsw $k0, 0x3500($k1)\nlw $k0, 0x3508($k1)\nor $k0, $k0, $t1\nsw $k0, 0x3508($k1)\n"
    "lw $k0, 0x350C($k1)\nins $k0, $zero, 26, 1\nsw $k0, 0x350C($k1)\nlui $k1, 0xBB00\nli $k0, 0xFFFF\nsw $k0, 0x3C($k1)\n3: b 3b\nnop\n.size crash_entry, .-crash_entry\n.set pop\n");

/* Setters. They change the running switch and the settings in RAM. */
#define save_config  FN(0xBFC4F1A8, int, void)
#define set_enabled  FN(0xBFC56BB4, int, int, int)
#define set_config   FN(0xBFC568B0, int, int, u8 *)
#define set_pvid     FN(0xBFC53D38, int, int, int)
#define set_pvid2    FN(0xBFC53B34, int, int, int)                /* the stock page calls these two after set_pvid, with 0 */
#define set_pvid3    FN(0xBFC53A90, int, int, int)
#define set_vlanmode FN(0xBFC42E50, int, int, int)                /* 2 = 802.1Q, on */
#define vlan_find    FN(0xBFC53B8C, int, int, u16 *, u16 *)       /* id, position, slot (0x20 = table full) */
#define vlan_set     FN(0xBFC54480, int, int, const char *, u32 *, u32 *)
#define vlan_del     FN(0xBFC54668, int, int)
#define vlan_join    FN(0xBFC54588, int, int, int, int)           /* id, port, tagged */
#define vlan_count   FN(0xBFC53E40, int, int, u16 *)              /* number of VLANs a port is in */
#define vlan_done    FN(0xBFC559F0, int, void)                    /* the stock page calls it after VLAN changes */

typedef struct { u8 *conn; int n; char b[120]; } out;          /* larger would push the callers out of the crash record */
#define SHARED static __attribute__((noinline))      /* space is short: one copy of the small helpers */
SHARED void flush(out *o) { if (o->n) http_send(o->conn, o->b, o->n); o->n = 0; }
SHARED void ch(out *o, u32 c) { if (o->n == (int)sizeof o->b) flush(o); o->b[o->n++] = c; }
SHARED void str(out *o, const char *s) {                           /* most of an answer goes through here; the code runs uncached, so every instruction counts */
    int n = o->n; u32 c;
    while ((c = (u8)*s++)) { if (n == (int)sizeof o->b) { o->n = n; flush(o); n = 0; } o->b[n++] = c; }
    o->n = n;
}
static void hex(out *o, u32 v, int digits) { while (digits--) { u32 x = v >> (4 * digits) & 15; ch(o, x < 10 ? '0' + x : 'a' + x - 10); } }
static void dec(out *o, u32 hi, u32 lo) {                         /* 64-bit value, long division in 16-bit steps */
    char t[20]; int n = 0;
    if (!hi) { do { u32 q = lo / 10; t[n++] = '0' + (lo - q * 10); lo = q; } while (lo); }
    else do { u32 r = 0, v[4] = { hi >> 16, hi & 0xFFFF, lo >> 16, lo & 0xFFFF };
        for (int i = 0; i < 4; i++) { r = r << 16 | v[i]; v[i] = r / 10; r %= 10; }
        hi = v[0] << 16 | v[1]; lo = v[2] << 16 | v[3]; t[n++] = '0' + r; } while (hi | lo);
    while (n) ch(o, t[--n]);
}
SHARED void num(out *o, const char *key, u32 v) { str(o, key); dec(o, 0, v); }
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
    sha s; u32 r[8]; hmac_key(S->mid, API_KEY); hmac_init(&s, S->mid);
    for (int i = 0; i < 0x600 / 4; i++) { u32 v = ((volatile u32 *)0xBF01FA00)[i]; sha_add(&s, &v, 4); }     /* leftovers, includes the old nonce */
    for (int i = 0; i < 28; i++) { u32 v = reg_read(0, 0x1204 + 256 * i) + cycles(); sha_add(&s, &v, 4); }     /* traffic counters and timing */
    hmac_end(&s, S->mid, r);
    for (int i = 0; i < 4; i++) S->nonce[i] = r[i];
    for (int i = 0; i < CLIENTS; i++) S->c[i].id[0] = S->c[i].id[1] = S->c[i].n = 0;
}
static int from_hex(const u8 *p, int digits, u32 *v) {
    for (*v = 0; digits--; p++) { u32 c = *p, x = c - '0' < 10 ? c - '0' : c - 'a' < 6 ? c - 'a' + 10 : 16; if (x > 15) return 0; *v = *v << 4 | x; }
    return 1;
}
/* The URL must end in [?&]c=<16 hex>&n=<8 hex>&s=<64 hex>. s = HMAC-SHA256(key, method + " " + URL before "&s=" + "\n" + nonce in hex). */
static int authorized(const u8 *url, int len, int post) {
    sha s; u32 r[8], id[2], n, x, bad = 0; const u8 *t = url + len - 96;
    if (len < 106 || (t[-1] != '?' && t[-1] != '&') || t[0] != 'c' || t[1] != '=' || t[18] != '&' || t[19] != 'n' || t[20] != '=' || t[29] != '&' || t[30] != 's' || t[31] != '=') return 0;
    if (!from_hex(t + 2, 8, id) || !from_hex(t + 10, 8, id + 1) || !from_hex(t + 21, 8, &n) || !n || !(id[0] | id[1])) return 0;
    hmac_init(&s, S->mid); sha_add(&s, post ? "POST " : "GET ", post ? 5 : 4); sha_add(&s, url, len - 67); sha_byte(&s, '\n');
    for (int i = 0; i < 32; i++) { x = S->nonce[i >> 3] >> (28 - 4 * (i & 7)) & 15; sha_byte(&s, x < 10 ? '0' + x : 'a' + x - 10); }
    hmac_end(&s, S->mid, r);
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
    get_ip(a, m, g); str(o, "\",\"ip\":"); ip(o, a); str(o, ",\"mask\":"); ip(o, m); str(o, ",\"gateway\":"); ip(o, g); u32 d = 0; dhcp_get(&d); num(o, ",\"dhcp\":", !!d);
    for (int i = 0; i < 68; i++) t[i] = 0;
    get_firmware(t); str(o, ",\"firmware\":"); quoted(o, t, 64); num(o, ",\"build\":", API_BUILD); num(o, ",\"ports\":", PORTS); num(o, ",\"uptime\":", S->up > S->ticks ? S->up : S->ticks); ch(o, '}');
}
static const struct { char name[8]; u8 bits; } SPEEDS[6] = { {"auto", 0xFC}, {"10half", 0x40}, {"10full", 0x20}, {"100half", 0x10}, {"100full", 8}, {"1000", 0x84} };
static int speed_of(u32 cfg) { for (int i = 1; i < 6; i++) if ((cfg & 0xFC) == SPEEDS[i].bits) return i; return 0; }
/* The settings of all ports in RAM. The stock getters copy the whole 300 bytes for every value. Before they are loaded, ask those. */
static int port_state(int p, u8 *cfg) {                            /* returns enabled; cfg as port_config fills it */
    if (*(volatile u8 *)0xBF0015E0) {
        const volatile u8 *b = (const volatile u8 *)0xBF001648 + 0x64 + p; u32 v = 0; for (int i = 0; i < 8; i++, b += 25) v = v << 1 | (*b & 1);
        cfg[0] = v; return ((volatile u32 *)0xBF001648)[p] != 0;
    }
    u32 on = 0; port_enabled(p, &on); port_config(p, cfg); return !!on;
}
static void arm(int seconds) { COUNTDOWN = seconds; S->until = after(seconds); }
SHARED u32 pending(void) { return S->pending && COUNTDOWN > 0 ? COUNTDOWN : 0; }
static void counter(out *o, const char *key, u32 reg) {            /* 64-bit byte counter, high word first */
    u32 h, l, h2 = reg_read(0, reg); do { h = h2; l = reg_read(0, reg + 4); h2 = reg_read(0, reg); } while (h != h2);
    str(o, key); dec(o, h, l);
}
static void ports(out *o) {
    num(o, "{\"undoIn\":", pending()); num(o, ",\"cycling\":", S->cycle); str(o, ",\"ports\":[");
    for (int p = 0; p < PORTS; p++) {
        u32 l[8] = {0}, lp = 0, hp = 0; u16 pvid = 0; u8 cfg[4] = {0};
        int on = port_state(p, cfg); port_link(p, l); port_pvid(p, &pvid); logical_port(&lp, p); hw_port(lp, &hp);
        u32 up = l[0] >> 24, r = 0x1200 + 256 * (hp & 31);
        num(o, p ? ",{\"port\":" : "{\"port\":", p + 1); num(o, ",\"enabled\":", !!on); num(o, ",\"link\":", !!up);
        num(o, ",\"speed\":", !up ? 0 : l[2] == 0 ? 10 : l[2] == 1 ? 100 : l[2] == 2 ? 1000 : 0); num(o, ",\"fullDuplex\":", up && l[1]);
        str(o, ",\"speedSetting\":"); quoted(o, SPEEDS[speed_of(cfg[0])].name, 8); num(o, ",\"flowControl\":", cfg[0] & 1); num(o, ",\"pvid\":", pvid); num(o, ",\"hw\":", hp);
        counter(o, ",\"rxBytes\":", r); counter(o, ",\"txBytes\":", r + 8);
        num(o, ",\"rxUnicast\":", reg_read(0, r + 0x14)); num(o, ",\"rxMulticast\":", reg_read(0, r + 0x18)); num(o, ",\"rxBroadcast\":", reg_read(0, r + 0x1C));
        num(o, ",\"txUnicast\":", reg_read(0, r + 0x20)); num(o, ",\"txMulticast\":", reg_read(0, r + 0x24)); num(o, ",\"txBroadcast\":", reg_read(0, r + 0x28));
        num(o, ",\"rxDiscards\":", reg_read(0, r + 0x10)); num(o, ",\"txDiscards\":", reg_read(0, r + 0x2C));
        num(o, ",\"rxErrors\":", reg_read(0, r + 0x60) + reg_read(0, r + 0x78) + reg_read(0, r + 0x7C)); ch(o, '}');      /* bad checksum, fragments, jabbers */
    }
    str(o, "]}");
}
/* The chip's other counters of one port. Positions as in OpenWrt's rtl83xx driver. */
static const struct { char name[16]; u8 at; } MIB[] = { {"crcErrors", 0x60}, {"fragments", 0x78}, {"jabbers", 0x7C}, {"symbolErrors", 0x44}, {"rxUndersize", 0x68}, {"rxOversize", 0x74},
    {"collisions", 0x80}, {"lateCollisions", 0x3C}, {"rxPause", 0x4C}, {"txPause", 0x50} };
static void counters(out *o, int port) {
    u32 lp = 0, hp = 0; logical_port(&lp, port - 1); hw_port(lp, &hp); u32 r = 0x1200 + 256 * (hp & 31);
    num(o, "{\"port\":", port); for (u32 i = 0; i < sizeof MIB / sizeof *MIB; i++) { str(o, ",\""); str(o, MIB[i].name); num(o, "\":", reg_read(0, r + MIB[i].at)); }
    for (int t = 1; t >= 0; t--) { str(o, t ? ",\"rxSizes\":[" : "],\"txSizes\":["); for (int i = 0; i < 7; i++) num(o, i ? "," : "", reg_read(0, r + 0x84 + 4 * t + 8 * i)); }      /* up to 64, 127, 255, 511, 1023, 1518 bytes, more */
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
/* One entry of the address table (type 0) or its overflow part (type 1), as table_read(0, 10 or 4, ..) does through five helper calls. */
#define SW(r) (*(volatile u32 *)(0xBB000000 + (r)))
static int mac_entry(int slot, u32 *w) {
    SW(0x6900) = 0x18000 | (slot < 0x2000 ? (u32)slot : 0x2000 | (slot - 0x2000)); int n = 500;
    while (SW(0x6900) & 0x10000) if (!--n) return 1;
    w[0] = SW(0x6908); w[1] = SW(0x690C); w[2] = SW(0x6910); return 0;
}
static void macs(out *o, int page) {
    u32 w[5]; int slot = page << 10, stop = page == 8 ? 0x2040 : slot + 1024, first = 1, err = 0;
    str(o, "{\"macs\":[");
    for (; slot < stop; slot++) {
        err = mac_entry(slot, w);
        if (err) break;
        if ((w[0] & 0x00600000) || (!(w[0] & 0x000E0000) && !(w[1] & 0xD0000000)) || (w[1] & 0x00100000)) continue;    /* see mactable.c */
        str(o, first ? "{\"mac\":\"" : ",{\"mac\":\""); first = 0;
        mac(o, w[1] >> 12 & 0xFFFF, w[1] << 20 | w[2] >> 12);
        num(o, "\",\"hw\":", w[0] >> 12 & 31); num(o, ",\"vlan\":", w[2] & 0xFFF); num(o, ",\"static\":", w[0] >> 19 & 1); ch(o, '}');
    }
    num(o, "],\"page\":", page); str(o, ",\"pages\":9"); num(o, ",\"error\":", err); ch(o, '}');
}
/* Changes. Each returns 0 or an error text. url is the signed part, so all parameters are authentic. */
SHARED const u8 *param(const u8 *u, int len, const char *name) {
    for (const u8 *e = u + len; u < e; u++) if (*u == '?' || *u == '&') { const u8 *p = u + 1; const char *n = name; while (*n && *p == (u8)*n) p++, n++; if (!*n && *p == '=') return p + 1; }
    return 0;
}
static const char REFUSED[] = "!the switch refused this change";      /* ! = part of it may be active */
SHARED int number(const u8 *u, int len, const char *name, u32 lo, u32 hi, int base) {     /* -1 missing, -2 bad */
    const u8 *p = param(u, len, name); u32 v = 0; int n = 0; if (!p) return -1;
    for (; *p != '&' && *p > ' '; p++, n++) { u32 c = *p, x = c - '0' < 10 ? c - '0' : c - 'a' < 6 ? c - 'a' + 10 : 99; if (x >= (u32)base || n > 6) return -2; v = v * base + x; }
    return n && v >= lo && v <= hi ? (int)v : -2;
}
SHARED int vlan_read(int id, u32 v[10]) {                          /* 1 if the VLAN exists */
    u16 at = 0, slot = 0x20; for (int i = 0; i < 10; i++) v[i] = 0;
    vlan_find(id, &at, &slot); if (slot >= 0x20) return 0;
    vlan_get(slot, (u8 *)v); return ((u8 *)v)[0x24] && *(u16 *)v == id;
}
SHARED int is_q(void) { u32 m = 0; vlan_mode(&m); return m == 2; }
/* Everything below calls what the stock pages call, with ports counted from 0. */
#define set_name     FN(0xBFC4E4C4, int, const char *)
#define led_get      FN(0xBFC4E558, int, void)
#define led_set      FN(0xBFC4E500, int, int)
#define loop_get     FN(0xBFC4C850, int, u32 *)
#define loop_set     FN(0xBFC4D52C, int, int)
#define loop_store   FN(0xBFC4FCE4, int, u32 *)                   /* the stock main loop calls it some time after loop_set; a save before that would miss the change */
#define LOOP_CHANGED (*(volatile u8 *)0xBF013F80)
#define igmp_get     FN(0xBFC554B0, int, u32 *)
#define igmp_set     FN(0xBFC55644, int, int)
#define report_get   FN(0xBFC55470, int, u32 *)
#define report_set   FN(0xBFC554F0, int, int)
#define mirror_get   FN(0xBFC4FF54, int, u32 *, u32 *, u32 *, u32 *) /* on, port, masks in and out */
#define mirror_set   FN(0xBFC55CE0, int, int, int, int, u32 *, u32 *)
#define group_get    FN(0xBFC52A30, int, int, u32 *, u32 *)
#define group_set    FN(0xBFC531CC, int, int, int, u32 *, int)
#define group_del    FN(0xBFC53128, int, int)
#define qos_get      FN(0xBFC51D6C, int, u32 *)
#define qos_set      FN(0xBFC52394, int, int)
#define prio_get     FN(0xBFC51D34, int, int, u32 *)
#define prio_set     FN(0xBFC5231C, int, int, int)
#define limit_in     FN(0xBFC51D8C, int, int, u32 *)              /* kbps, 0 = no limit; the switch rounds to steps of 64 */
#define limit_out    FN(0xBFC51DCC, int, int, u32 *)
#define set_limit_in  FN(0xBFC51F64, int, int, u32)
#define set_limit_out FN(0xBFC5226C, int, int, u32)
#define storm_get    FN(0xBFC51E0C, int, int, u8 *, u32 *)
#define storm_set    FN(0xBFC52078, int, int, int, u32)           /* types: 1 unknown unicast, 2 multicast, 4 broadcast */
#define cable_start  FN(0xBFC56594, int, int)
#define cable_result FN(0xBFC565D0, int, int, u32 *)              /* waits for the result, up to 3 s */
SHARED u32 group(int g) { u32 x[2] = {0}, m[4] = {0}; group_get(g, x, m); return m[0] & 0xFFFFFF; }
SHARED int port_mask(const u8 *u, int len) { return number(u, len, "ports", 1, 0xFFFFFF, 16); }
SHARED u32 with_groups(u32 m) { for (int g = 0; g < 8; g++) { u32 k = group(g); if (k & m) m |= k; } return m; }
SHARED u32 grouped(void) { u32 m = 0; for (int g = 0; g < 8; g++) m |= group(g); return m; }
static void features(out *o) {
    u32 a = 0, b = 0, in[4] = {0}, eg[4] = {0};
    num(o, "{\"undoIn\":", pending()); num(o, ",\"led\":", !!led_get()); loop_get(&a); num(o, ",\"loop\":", !!a);
    a = 0; igmp_get(&a); report_get(&b); num(o, ",\"igmp\":", !!a); num(o, ",\"igmpSuppress\":", !!b);
    a = b = 0; mirror_get(&a, &b, in, eg); num(o, ",\"mirrorTo\":", a ? b + 1 : 0); num(o, ",\"mirrorIn\":", in[0] & 0xFFFFFF); num(o, ",\"mirrorOut\":", eg[0] & 0xFFFFFF);
    a = 0; qos_get(&a); num(o, ",\"qosMode\":", a); str(o, ",\"groups\":["); for (int g = 0; g < 8; g++) num(o, g ? "," : "", group(g));
    str(o, "],\"ports\":[");
    for (int p = 0; p < PORTS; p++) {
        u32 pr = 0, i = 0, e = 0, r = 0; u8 t = 0; prio_get(p, &pr); limit_in(p, &i); limit_out(p, &e); storm_get(p, &t, &r);
        num(o, p ? ",{\"port\":" : "{\"port\":", p + 1); num(o, ",\"priority\":", pr + 1); num(o, ",\"limitIn\":", i); num(o, ",\"limitOut\":", e); num(o, ",\"stormTypes\":", t); num(o, ",\"stormRate\":", r); ch(o, '}');
    }
    str(o, "]}");
}
static const char *change_name(const u8 *u, int len) {
    const u8 *p = param(u, len, "name"); char t[36] = {0}; int n = 0; if (!p) return "name is missing";
    for (; *p != '&'; p++) { u32 c = *p, l = c | 32; if (n > 31 || !((l >= 'a' && l <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-' || c == '.')) return "name: up to 32 letters, digits, - _ or ."; t[n++] = c; }
    return !n ? "name is missing" : set_name(t) ? REFUSED : 0;
}
/* The address. The main loop applies it about 2 s later, so the answer still gets out. */
#define dhcp_set     FN(0xBFC4E3B0, int, int)
#define address_set  FN(0xBFC4E2F4, int, u32, u32, u32)
#define NEW_ADDRESS  ((volatile u32 *)0xBF011118)                 /* address, mask, gateway */
#define NEW_WAITING  (*(volatile u8 *)0xBF011112)
#define NEW_DELAY    (*(volatile u32 *)0xBF011114)
static int address(const u8 *u, int len, const char *name, u32 *v) {
    const u8 *p = param(u, len, name); if (!p) return 0;
    for (int i = 0; i < 4; i++) { u32 x = 0; int n = 0; for (; *p - '0' < 10u && n < 3; p++, n++) x = x * 10 + *p - '0'; if (!n || x > 255 || *p++ != (i < 3 ? '.' : '&')) return 0; *v = *v << 8 | x; }
    return 1;
}
static const char *change_ip(const u8 *u, int len) {
    int dhcp = number(u, len, "dhcp", 0, 1, 10); u32 a = 0, m = 0, g = 0, host;
    if (dhcp < 0) return "dhcp must be 0 or 1";
    if (dhcp) { u32 now = 0; dhcp_get(&now); NEW_DELAY = 2; NEW_WAITING = now ? 0 : 2; return 0; }          /* 2: trial_tick does it */
    if (!address(u, len, "address", &a) || !address(u, len, "mask", &m) || !address(u, len, "gateway", &g)) return "address, mask and gateway must look like 192.168.0.1";
    host = ~m; if ((host & (host + 1)) || host < 3 || host >> 24) return "the mask is not valid";
    if (!(a & host) || (a & host) == host || a >> 24 == 0 || a >> 24 == 127 || a >> 24 > 223) return "the address is not valid";
    if (g && (((g ^ a) & m) || g == a || !(g & host) || (g & host) == host)) return "the gateway must be another address in the same network, or 0.0.0.0";
    NEW_ADDRESS[0] = a; NEW_ADDRESS[1] = m; NEW_ADDRESS[2] = g; NEW_DELAY = 2; NEW_WAITING = 1;
    return dhcp_set(0) ? REFUSED : 0;
}
static const char *change_led(const u8 *u, int len) { int on = number(u, len, "on", 0, 1, 10); return on < 0 ? "on must be 0 or 1" : led_set(on) ? REFUSED : 0; }
static const char *change_loop(const u8 *u, int len) {
    int on = number(u, len, "on", 0, 1, 10); u32 now = 0; if (on < 0) return "on must be 0 or 1";
    loop_get(&now); if (now == (u32)on) return 0;
    LOOP_CHANGED = 1; now = on; return loop_set(on) || loop_store(&now) ? REFUSED : 0;
}
static const char *change_igmp(const u8 *u, int len) {
    int on = number(u, len, "on", 0, 1, 10), sup = number(u, len, "suppress", 0, 1, 10);
    if (on == -2 || sup == -2 || (on < 0 && sup < 0)) return "on and suppress must be 0 or 1";
    return (on >= 0 && igmp_set(on)) || (sup >= 0 && report_set(sup)) ? REFUSED : 0;
}
static const char *change_mirror(const u8 *u, int len) {
    int to = number(u, len, "to", 0, PORTS, 10), i = number(u, len, "in", 0, 0xFFFFFF, 16), e = number(u, len, "out", 0, 0xFFFFFF, 16); u32 in[2] = {0}, eg[2] = {0};
    if (to < 0) return "to must be 0 (off) to 24";
    if (to) { if (i < 0 || e < 0 || !(i | e)) return "in and out must be hex port masks with at least one port";
        if ((i | e) >> (to - 1) & 1) return "a port cannot be copied to itself";
        if (grouped() & (i | e | 1u << (to - 1))) return "ports in a link group cannot be mirrored";
        in[0] = i; eg[0] = e; }
    return mirror_set(1, !!to, to ? to - 1 : 0, in, eg) ? REFUSED : 0;
}
static const char *change_group(const u8 *u, int len) {
    int id = number(u, len, "id", 1, 8, 10), m = number(u, len, "ports", 0, 0xFFFFFF, 16), n = 0, first = -1; u32 a = 0, b = 0, in[4] = {0}, eg[4] = {0}, v[10], mask[2] = {0}; u8 c0[4] = {0}, c[4] = {0}; u16 p0 = 0, p = 0; short list[66];
    if (id < 0 || m < 0) return "id must be 1 to 8 and ports a hex port mask";
    if (!m) return group(id - 1) && group_del(id - 1) ? REFUSED : 0;
    for (int i = 0; i < PORTS; i++) if (m >> i & 1) {
        n++; if (first < 0) { first = i; port_config(i, c0); port_pvid(i, &p0); continue; }
        port_config(i, c); port_pvid(i, &p); if (c[0] != c0[0] || p != p0) return "the ports of a group need the same speed, flow control and port VLAN";
    }
    if (n < 2 || n > 4) return "a group needs 2 to 4 ports";
    for (int g = 0; g < 8; g++) if (g != id - 1 && (group(g) & m)) return "a port is already in another group";
    mirror_get(&a, &b, in, eg); if (a && ((in[0] | eg[0] | 1u << (b & 31)) & m)) return "ports used for mirroring cannot be in a group";
    if (is_q()) { vlan_list(list); for (int i = 0; i < 32 && list[i] >= 0; i++) { vlan_get(list[i], (u8 *)v);
        if (((u8 *)v)[0x24] && (((v[5] & m) && (v[5] & m) != (u32)m) || ((v[7] & m) && (v[7] & m) != (u32)m))) return "the ports of a group must be in the same VLANs"; } }
    if (group(id - 1)) group_del(id - 1);
    mask[0] = m; return group_set(id - 1, 0, mask, 0) || group(id - 1) != (u32)m ? REFUSED : 0;
}
static const char *change_qos(const u8 *u, int len) { int m = number(u, len, "mode", 0, 2, 10); return m < 0 ? "mode must be 0 to 2" : qos_set(m) ? REFUSED : 0; }
/* Priority, limits and storm control take a port mask. A link group always changes as a whole, as on the stock pages. */
static const char *change_priority(const u8 *u, int len) {
    int m = port_mask(u, len), l = number(u, len, "level", 1, 4, 10); if (m < 0 || l < 0) return "ports must be a hex port mask and level 1 to 4";
    m = with_groups(m); for (int i = 0; i < PORTS; i++) if ((m >> i & 1) && prio_set(i, l - 1)) return REFUSED;
    return 0;
}
static const char ONE_LIMIT[] = "a port can have a limit in or a storm limit, not both";     /* the stock setters silently clear the other one */
static const char *change_limit(const u8 *u, int len) {
    int m = port_mask(u, len), in = number(u, len, "in", 0, 1000000, 10), eg = number(u, len, "out", 0, 1000000, 10); if (m < 0 || in < 0 || eg < 0) return "ports must be a hex port mask, in and out 0 to 1000000 kbps";
    m = with_groups(m); for (int i = 0; in && i < PORTS; i++) { u8 t = 0; u32 r = 0; storm_get(i, &t, &r); if ((m >> i & 1) && r) return ONE_LIMIT; }
    for (int i = 0; i < PORTS; i++) if ((m >> i & 1) && (set_limit_in(i, in) || set_limit_out(i, eg))) return REFUSED;
    return 0;
}
static const char *change_storm(const u8 *u, int len) {
    int m = port_mask(u, len), t = number(u, len, "types", 0, 7, 10), r = number(u, len, "rate", 0, 1000000, 10);
    if (m < 0 || t < 0 || r < 0 || !t != !r) return "ports must be a hex port mask, types 1 to 7 and rate 1 to 1000000 kbps, or both 0";
    m = with_groups(m); for (int i = 0; r && i < PORTS; i++) { u32 k = 0; limit_in(i, &k); if ((m >> i & 1) && k) return ONE_LIMIT; }
    for (int i = 0; i < PORTS; i++) if ((m >> i & 1) && storm_set(i, t, r)) return REFUSED;
    return 0;
}
/* Turns a port off for a few seconds. Only the hardware: the stored setting stays "on", so nothing is written to flash and any restart ends it.
   S->cycle: the port, until S->cycle_end. trial_tick or the next request turns the port on again, so it also works for the port the caller is connected to. */
#define hw_enable    FN(0xBFC27538, int, int, int)
static int port_power(int p, int on) { u32 lp = 0, hp = 0; logical_port(&lp, p); hw_port(lp, &hp); return hw_enable(hp, on); }
static const char *cycle(const u8 *u, int len) {
    int port = number(u, len, "port", 1, PORTS, 10), s = number(u, len, "seconds", 1, 60, 10); u32 on = 0;
    if (port < 0 || s == -2) return "port must be 1 to 24 and seconds 1 to 60";
    if (S->cycle) return "another port is restarting, try again in a few seconds";
    port_enabled(port - 1, &on); if (!on) return "the port is turned off";
    port_power(port - 1, 0); if (s < 0) s = 5; S->cycle_end = after(s); S->cycle_ticks = S->ticks + s + 1; S->cycle = port; return 0;
}
static void cycle_tick(void) {
    u32 c = S->cycle, on = 0; if (READY != MAGIC || !c || (left(S->cycle_end) > 0 && (int)(S->cycle_ticks - S->ticks) > 0)) return;
    S->cycle = 0; port_enabled(c - 1, &on); if (on) port_power(c - 1, 1);     /* unless it was turned off meanwhile */
}
static const char *cable(out *o, const u8 *u, int len) {           /* writes the answer itself unless it returns an error. Changes no settings. */
    int port = number(u, len, "port", 1, PORTS, 10) - 1; u32 on = 0, l[8] = {0}, w[0x30] = {0}; u8 cfg[4] = {0}, *b = (u8 *)w; static const char *const names[] = { "short", "open", "crossed", "openShort" };
    if (port < 0) return "port must be 1 to 24";
    port_enabled(port, &on); port_config(port, cfg); port_link(port, l); if (!on || (cfg[0] & 0xFC) != 0xFC) return "the cable test needs an enabled port with automatic speed";
    if (cable_start(port) || cable_result(port, w)) return "the cable test gave no result";
    int giga = w[0] == 2; num(o, "{\"ok\":1,\"linkBefore\":", l[0] >> 24); str(o, ",\"pairs\":[");
    for (int p = 0; p < (giga ? 4 : 2); p++) {
        const char *s = "ok"; for (int k = 3; k >= 0; k--) if (giga ? b[4 + 4 * k + p] : w[1 + 2 * k + p]) s = names[k];
        str(o, p ? ",{\"state\":\"" : "{\"state\":\""); str(o, s); num(o, "\",\"cm\":", giga ? ((u16 *)w)[10 + p] : w[9 + p]); ch(o, '}');
    }
    str(o, "]}"); return 0;
}
static const char *change_port(const u8 *u, int len) {
    int port = number(u, len, "port", 1, PORTS, 10), on = number(u, len, "enabled", 0, 1, 10), flow = number(u, len, "flowControl", 0, 1, 10), sp = -1; u8 cfg[4] = {0}; const u8 *p = param(u, len, "speed");
    if (port < 0) return "port must be 1 to 24";
    if (on == -2 || flow == -2) return "enabled and flowControl must be 0 or 1";
    if (p) { for (int i = 0; i < 6; i++) { const char *n = SPEEDS[i].name; int k = 0; while (n[k] && p[k] == (u8)n[k]) k++; if (!n[k] && p[k] == '&') sp = i; }
        if (sp < 0) return "speed must be auto, 10half, 10full, 100half, 100full or 1000"; }
    if (on < 0 && flow < 0 && sp < 0) return "nothing to change";
    if (flow >= 0 || sp >= 0) {
        if (grouped() >> (port - 1) & 1) return "the port is in a link group; remove the group to change its speed or flow control";
        port_config(port - 1, cfg);
        if (sp >= 0) cfg[0] = (cfg[0] & 3) | SPEEDS[sp].bits;
        if (flow >= 0) cfg[0] = (cfg[0] & 0xFC) | (flow ? 3 : 0);
        if ((cfg[0] & 3) && !(cfg[0] & 0x80)) return "flow control needs speed auto or 1000; send flowControl=0";
        if (set_config(port - 1, cfg)) return REFUSED;
    }
    if (on >= 0 && set_enabled(port - 1, on)) return REFUSED;
    return 0;
}
static const char *change_pvid(const u8 *u, int len) {
    int port = number(u, len, "port", 1, PORTS, 10), id = number(u, len, "id", 1, 4094, 10); u32 v[10];
    if (port < 0 || id < 0) return "port must be 1 to 24 and id 1 to 4094";
    if (!is_q()) return "802.1Q VLANs are off";
    if (!vlan_read(id, v)) return "no such VLAN";
    if (!(v[5] >> (port - 1) & 1)) return "the port is not a member of this VLAN";
    return set_pvid(port - 1, id) || set_pvid2(port - 1, 0) || set_pvid3(port - 1, 0) ? REFUSED : 0;
}
static const char *change_vlan(const u8 *u, int len) {
    int id = number(u, len, "id", 1, 4094, 10), m = number(u, len, "members", 1, 0xFFFFFF, 16), t = number(u, len, "tagged", 0, 0xFFFFFF, 16), n = 0, exists; u32 v[10], mem[2] = {0}, tag[2] = {0}; char name[16] = {0};
    const u8 *p = param(u, len, "name");
    if (id < 0) return "id must be 1 to 4094";
    if (m < 0 || t < 0 || (t & ~m)) return "members and tagged must be hex port masks, with tagged inside members";
    if (!p) return "name is missing";
    for (; *p != '&'; p++) { u32 c = *p, l = c | 32; if (n > 13 || !((l >= 'a' && l <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-')) return "name: up to 14 letters, digits, - or _"; name[n++] = c; }
    if (!is_q()) return "802.1Q VLANs are off";
    for (int g = 0; g < 8; g++) { u32 k = group(g); if (((m & k) && (m & k) != k) || ((t & k) && (t & k) != k)) return "all ports of a link group must be in the same VLANs"; }
    exists = vlan_read(id, v);
    if (exists) {
        u32 gone = v[5] & ~m & 0xFFFFFF; u16 pvid;
        for (int i = 0; i < PORTS; i++) if (gone >> i & 1) {
            pvid = 0; port_pvid(i, &pvid); if (pvid == id) return "a removed port still uses this VLAN as its port VLAN";
            if (id == 1 && vlan_count(i, 0) < 2) return "a removed port would be in no VLAN";
        }
        for (int i = 0; i < PORTS; i++) if ((gone >> i & 1) && vlan_count(i, 0) < 2) vlan_join(1, i, 0);
    }
    mem[0] = m; tag[0] = t; int bad = vlan_set(id, name, mem, tag); vlan_done();
    return !bad ? 0 : exists ? REFUSED : "!the switch refused the VLAN; it holds 32 at most";
}
static const char *delete_vlan(const u8 *u, int len) {
    int id = number(u, len, "id", 2, 4094, 10); u32 v[10], one[10]; u16 pvid;
    if (id < 0) return "id must be 2 to 4094";
    if (!is_q()) return "802.1Q VLANs are off";
    if (!vlan_read(id, v)) return "no such VLAN";
    vlan_read(1, one);                                             /* ports whose own VLAN goes away move to VLAN 1, so they must be in it */
    for (int i = 0; i < PORTS; i++) { pvid = 0; port_pvid(i, &pvid); if (pvid == id && !(one[5] >> i & 1)) vlan_join(1, i, 0); }
    int bad = vlan_del(id); vlan_done(); return bad ? REFUSED : 0;
}
static const char *change_mode(const u8 *u, int len) {
    int on = number(u, len, "on", 0, 1, 10); if (on < 0) return "on must be 0 or 1";
    return on == is_q() ? 0 : set_vlanmode(2, on) ? REFUSED : 0;
}
/* Updates. The loader (loader.c) does everything that could leave the switch without a working image; this only fills the blank area and asks for it. */
#define flash_chip  FN(0xBF018E58, void *, u32)
#define flash_erase FN(0xBF01939C, int, void *, int, int)         /* first and last 4 KB sector */
#define flash_write FN(0xBF019044, int, const void *, u32, u32)
#define flash_crc   ((crc_fn *)0xBF01A928)
#define restart_now FN(0xBFC28190, int, int)
#ifndef TRIAL_SECONDS
#define TRIAL_SECONDS 600
#endif
static void header_mark(u32 bit) { u32 w = *(volatile u32 *)F(8) & ~(bit << 16); flash_write(&w, F(8), 4); }
static int page_copy(u32 from, u32 to) {                          /* 256 bytes through RAM, checked */
    u32 b[64], x = 0; for (int i = 0; i < 64; i++) { b[i] = ((volatile u32 *)from)[i]; x |= ~b[i]; }
    if (x) flash_write(b, to, 256);
    for (int i = 0; i < 64; i++) if (((volatile u32 *)to)[i] != b[i]) return 0;
    return 1;
}
/* The stock request parser compares the Content-Type of a POST with "multipart" even if there is none, and crashes before any login check.
   build3.py sends that one call here. Not equal = an ordinary form. */
int compare_type(const char *type, const char *with, int n) { return type ? FN(0xBFC33C70, int, const char *, const char *, int)(type, with, n) : 1; }
/* The same comparison where the parser is about to copy the multipart boundary: without a usable one it would copy from a null pointer. */
int compare_upload(const char *type, const char *with, int n) {
    if (compare_type(type, with, n)) return 1;
    for (int i = 0; i < 200 && type[i] && type[i] != '\r' && type[i] != '\n'; i++) {
        const char *b = "boundary="; int k = 0; while (b[k] && type[i + k] == b[k]) k++;
        if (!b[k]) { int l = 0; while (type[i + k + l] && type[i + k + l] != '\r' && type[i + k + l] != '\n' && l < 64) l++; return l < 1 || l > 60; }
    }
    return 1;
}
#ifdef STOCK_PAGES
/* The stock login reads these fields without checking that they exist. */
static int login_complete(u8 *conn) {
    static const char *const need[] = { "username=", "password=", "logon=" }; const u8 *b = *(const u8 **)(conn + 0x98); int len = *(int *)(conn + 0xE4);
    if (*(int *)(conn + 4) != 2 || !b || len < 1 || len > 2000) return 0;
    for (int f = 0; f < 3; f++) { int found = 0;
        for (int i = 0; i < len && !found; i++) if (!i || b[i - 1] == '&') { int k = 0; while (need[f][k] && i + k < len && b[i + k] == (u8)need[f][k]) k++; found = !need[f][k]; }
        if (!found) return 0; }
    return 1;
}
#endif
/* Called every second by the stock main loop, in place of the call at 0xBFC37B54. A new version that nobody confirms goes away by itself. */
int trial_tick(void) {
    u32 now = clock(); S->ticks++; S->up_rest += (now - S->up_last) & 0x0FFFFFFF; S->up_last = now; while (S->up_rest >= HZ) { S->up_rest -= HZ; S->up++; }
#ifdef TEST_CRASH
    if (ON_TRIAL(ST) && uptime() >= 6) __asm__ volatile("break");      /* only in test images */
#endif
    if (ON_TRIAL(ST) && uptime() >= TRIAL_SECONDS) restart_now(0);
    if (NEW_WAITING == 2 && !NEW_DELAY--) { NEW_WAITING = 0; address_set(0, 0, 0); dhcp_set(1); }
    cycle_tick();
    /* Undo timer: set it to the time really left. The caller subtracts 1 next, and restarts at 0. */
    if (READY == MAGIC && S->pending && COUNTDOWN > 0) { int t = left(S->until); t = t > 0 ? (t + HZ - 1) / HZ + 1 : 1; if (t < COUNTDOWN) COUNTDOWN = t; }
    return FN(0xBFC3E580, int, void)();
}
static void update_info(out *o) {
    u32 s = ST, t = ON_TRIAL(s), up = t ? uptime() : 0; str(o, "{\"state\":"); quoted(o, t ? "trial" : !(s & NOT_REFUSED) ? "refused" : "confirmed", 10);
    num(o, ",\"secondsLeft\":", t && up < TRIAL_SECONDS ? TRIAL_SECONDS - up : 0); num(o, ",\"build\":", API_BUILD); str(o, ",\"image\":\""); hex(o, *(volatile u32 *)F(0), 8);
    str(o, "\",\"knownGood\":\""); hex(o, *(volatile u32 *)G(4) - 1 < 0xF7FF0 ? *(volatile u32 *)G(0) : 0, 8); num(o, "\",\"slots\":", SLOTS); ch(o, '}');
}
static void update_blocks(out *o, int page) {                     /* CRC32 of 16 blocks, so the sender knows what differs. Block 0 without the header. */
    str(o, "{\"crc\":["); for (int i = 0; i < 16 && page * 16 + i <= LAST_BLOCK; i++) { u32 b = page * 16 + i, skip = b ? 0 : 16; if (i) ch(o, ','); ch(o, '"'); hex(o, flash_crc(0, (const void *)F((b << 12) + skip), 4096 - skip), 8); ch(o, '"'); } str(o, "]}");
}
static const char *busy(void) {
    u32 s = ST; return ON_TRIAL(s) ? "confirm or roll back the running version first" : !(s & NOT_REFUSED) || !(s & NOT_APPLY) ? "the last update was refused; roll back first" : pending() ? "save or undo the settings changes first" : 0;
}
static const char *update_data(const u8 *u, int len, const u8 *body) {    /* 256 bytes as hex in four form fields (the stock server parses every body as a form), named by their SHA-256 in the signed URL */
    int slot = number(u, len, "slot", 0, SLOTS, 10), page = number(u, len, "page", 0, 15, 10); const u8 *h = param(u, len, "h"); const char *e = busy(); sha s; u32 b[64], x, d = 0;
    if (e) return e;
    if (slot < 0 || page < 0 || !h || h + 64 > u + len) return "slot must be 0 to 23, page 0 to 15 and h a SHA-256";
    if (!body) return "the body is missing";
    for (int i = 0; i < 64; i++) if (!from_hex(body + 2 + 8 * i + 3 * (i >> 4), 8, b + i)) return "the body must be a=..&b=..&c=..&d=.. with 128 hex digits each";
    sha_init(&s); sha_add(&s, b, 256); sha_end(&s);
    for (int i = 0; i < 8; i++) { if (!from_hex(h + 8 * i, 8, &x)) return "bad h"; d |= x ^ s.h[i]; }
    if (d) return "the body does not match h";
    u32 at = F(STASH + 4096u * slot + 256u * page);
    if (!page) flash_erase(flash_chip(0xB4000000), 8 + (STASH >> 12) + slot, 8 + (STASH >> 12) + slot);
    flash_write(b, at, 256); for (int i = 0; i < 64; i++) if (((volatile u32 *)at)[i] != b[i]) return "flash write failed; send this slot again from page 0";
    return 0;
}
static const char *update_apply(void) {
    const char *e = busy(); if (e) return e;
    int c = update_check(flash_crc); if (c) return c == 1 ? "bad manifest" : c == 2 ? "a block is damaged; send it again" : "no known-good version in the spare slot; use update/promote first";
    header_mark(NOT_APPLY); S->pending = 0; COUNTDOWN = 2; return 0;
}
/* Copies the running version into the spare slot, one block per call: 247 first, then down to 0. The running image stays valid all the time. */
static const char *update_promote(const u8 *u, int len) {
    int b = number(u, len, "block", 0, 247, 10); u32 z = 0, h[4]; const char *e = busy(); void *c = flash_chip(0xB4000000);
    if (e) return e;
    if (b < 0) return "block must be 0 to 247";
    if (*(volatile u32 *)G(4)) flash_write(&z, G(4), 4);           /* from now on not a valid image */
    flash_erase(c, 256 + b, 256 + b);
    if (b < (STASH >> 12) || b > (MANIFEST >> 12)) for (int i = 0; i < 16; i++) { u32 at = (u32)b << 12 | i << 8;
        if (at) { if (!page_copy(F(at), G(at))) return "flash write failed"; }
        else { u32 p[60]; for (int k = 0; k < 60; k++) p[k] = ((volatile u32 *)F(16))[k]; flash_write(p, G(16), 240); } }
    if (b) return 0;
    for (int i = 0; i < 4; i++) h[i] = ((volatile u32 *)F(0))[i];
    if (flash_crc(0, (const void *)G(16), CRC_LEN) != h[0]) return "the copy is incomplete; start again at block 247";
    h[1] = LEN_WORD; h[2] = 0x1DFFFFFF; flash_write(h, G(0), 4); flash_write(h + 2, G(8), 8); flash_write(h + 1, G(4), 4);
    return spare_ok(flash_crc) ? 0 : "flash write failed";
}
static const char *update_rollback(void) {                        /* the bootloader restores the spare slot */
    u32 z = 0; if (!spare_ok(flash_crc)) return "no known-good version in the spare slot";
    flash_write(&z, F(4), 4); S->pending = 0; COUNTDOWN = 2; return 0;
}
static void crash_info(out *o) {                                  /* the last crash since power-on, raw words (a rollback overwrites them); tools/crash.py explains them */
    str(o, "{\"step\":"); dec(o, 0, STEP); str(o, ",\"crash\":\""); if (CRASH[0] == 0x43525348) for (int i = 0; i < 23 + (int)(CRASH[22] <= 48 ? CRASH[22] : 0); i++) hex(o, CRASH[i], 8); str(o, "\"}");
}
#ifdef STOCK_PAGES
#define HOME 0
#else
#define HOME 1
#endif
SHARED int is(const u8 *p, const char *name) { while (*name) if (*p++ != (u8)*name++) return 0; return *p == '?' || *p == ' '; }

static const struct { char name[12]; const char *(*run)(const u8 *, int); } CHANGES[] = {
    {"port", change_port}, {"pvid", change_pvid}, {"vlan", change_vlan}, {"vlan/delete", delete_vlan}, {"vlan/mode", change_mode}, {"name", change_name}, {"led", change_led}, {"loop", change_loop},
    {"igmp", change_igmp}, {"mirror", change_mirror}, {"group", change_group}, {"qos", change_qos}, {"priority", change_priority}, {"limit", change_limit}, {"storm", change_storm}, {"ip", change_ip} };
__attribute__((section(".text.entry"))) int api_gate(u8 *conn) {
    const u8 *url = *(const u8 **)(conn + 0x8C), *p = url + 8; out o; int len = 0;
    int method = *(int *)(conn + 4);                               /* 1 GET, 2 POST */
    if (method == 1 && (is(url, "/ui") || (HOME && is(url, "/")))) {
        http_begin(conn); http_status(conn, 200); http_header(conn, "Content-Type: text/html; charset=utf-8"); http_header(conn, "Content-Encoding: gzip");
        http_header(conn, "Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'");
        http_send(conn, (const void *)UI_DATA, UI_SIZE); http_end(conn); return 0;
    }
    if ((method == 1 || method == 2) && url[0] == '/' && url[1] == 'a' && url[2] == 'p' && url[3] == 'i' && url[4] == '/' && url[5] == 'v' && url[6] == '1' && url[7] == '/') {
        while (len < 400 && url[len] > ' ') len++;
        if (READY != MAGIC) { S->pending = 0; S->cycle = 0; new_nonce(); READY = MAGIC; }
        if (method == 1 && is(p, "hello")) { start(&o, conn, 200); ch(&o, '{'); hello(&o); ch(&o, '}'); return end(&o); }
        cycle_tick(); int ok = authorized(url, len, method == 2);
        start(&o, conn, 200);
        if (!ok) { str(&o, "{\"error\":\"unauthorized\","); hello(&o); ch(&o, '}'); return end(&o); }
        if (method == 1) {
            if (is(p, "system")) system_info(&o);
            else if (is(p, "ports")) ports(&o);
            else if (is(p, "vlans")) vlans(&o);
            else if (is(p, "macs") && p[4] == '?' && p[5] == 'p' && p[6] == '=' && p[7] >= '0' && p[7] <= '8' && p[8] == '&') macs(&o, p[7] - '0');
            else if (is(p, "features")) features(&o);
            else if (is(p, "counters")) { int c = number(p, url + len - 67 - p, "port", 1, PORTS, 10); if (c < 0) str(&o, "{\"error\":\"port must be 1 to 24\"}"); else counters(&o, c); }
            else if (is(p, "update")) update_info(&o);
            else if (is(p, "crash")) crash_info(&o);
            else if (is(p, "update/blocks")) { int g = number(p, url + len - 67 - p, "page", 0, 13, 10); if (g < 0) str(&o, "{\"error\":\"page must be 0 to 13\"}"); else update_blocks(&o, g); }
            else str(&o, "{\"error\":\"not found\"}");
            return end(&o);
        }
        const char *err = 0; const u8 *q = p; int n = url + len - 67 - p, undo = number(q, n, "undo", 5, 600, 10);
        if (undo == -2) err = "undo must be 5 to 600 seconds";
        else if (COUNTDOWN > 0 && !S->pending) err = "the switch is about to restart";
        else if (is(p, "cable")) { err = cable(&o, q, n); if (!err) return end(&o); }
        else if (is(p, "port/cycle")) err = cycle(q, n);
        else if (is(p, "save") && NEW_WAITING) err = "the new address is not active yet, try again in 3 seconds";
        else if (is(p, "save")) { COUNTDOWN = 0; S->pending = 0; save_config(); }
#ifdef TEST_CRASH
        else if (is(p, "crash/now")) { STEP = 1; __asm__ volatile("break"); }
#endif
        else if (is(p, "update/data")) err = update_data(q, n, *(const u8 **)(conn + 0x98));
        else if (is(p, "update/apply")) err = update_apply();
        else if (is(p, "update/confirm")) { if (ON_TRIAL(ST)) header_mark(NOT_KEPT); else err = "no version is on trial"; }
        else if (is(p, "update/rollback")) err = update_rollback();
        else if (is(p, "update/promote")) err = update_promote(q, n);
        else if (is(p, "reset")) {                                 /* the stock main loop erases the settings and restarts */
            if (number(q, n, "erase", 1, 1, 10) < 0) err = "erase=1 is missing"; else { S->pending = 0; COUNTDOWN = 0; *(volatile u16 *)0xBF011130 |= 4; } }
        else if (is(p, "restart")) { S->pending = 1; arm(2); }
        else {
            const char *(*f)(const u8 *, int) = 0; for (u32 k = 0; k < sizeof CHANGES / sizeof *CHANGES; k++) if (is(p, CHANGES[k].name)) f = CHANGES[k].run;
            /* Arm first: if a change cuts the caller off, the restart brings the saved settings back. */
            if (!f) err = "not found";
            else { int was = pending(); S->pending = 1; arm(undo > 0 ? undo : 60); STEP = 1; err = f(q, n); STEP = 2; if (err && *err != '!' && !was) { COUNTDOWN = 0; S->pending = 0; } }
        }
        if (err && *err == '!') err++;                             /* refused halfway: part of the change may be active, so the undo timer keeps running */
        if (err) { str(&o, "{\"error\":"); quoted(&o, err, 120); num(&o, ",\"undoIn\":", pending()); } else num(&o, "{\"ok\":1,\"undoIn\":", pending());
        ch(&o, '}'); int done = end(&o); STEP = 3; return done;
    }
#ifdef STOCK_PAGES
    if (is(url, "/logon.cgi") && !login_complete(conn)) { start(&o, conn, 200); str(&o, "{\"error\":\"incomplete login\"}"); return end(&o); }
    return stock_gate(conn);
#else
    start(&o, conn, 404); str(&o, "{\"error\":\"not found\"}"); return end(&o);
#endif
}
