/* GET /MacTableRpm.htm[?p=N] (behind the stock login): the switch's unicast forwarding table as text.
   Runs only when requested, never at boot. p=0..7: 1024 hash slots each, p=8: 64 overflow slots, no p: everything.
   Uses the raw hardware table read. The stock _dal_maple_l2_* decoders are unusable: they decode unicast
   entries with descriptor 9 (next-hop layout, 7 fields) instead of 10 and always fail with 0xf00c. */
typedef unsigned int u32; typedef unsigned char u8;

#define FN(addr, ret, ...) ((ret (*)(__VA_ARGS__))(addr))
#define http_begin   FN(0xBFC3AD58, void, void *)
#define http_status  FN(0xBF01C1E0, void, void *, int)
#define http_header  FN(0xBF01C104, void, void *, const char *)
#define http_send    FN(0xBF01BF68, void, void *, const void *, int)
#define http_end     FN(0xBFC3ADB0, void, void *)
#define table_read   FN(0xBFC878BC, int, int, int, int, u32 *)  /* unit, table, index, words */
#define CONTENT_HTML ((const char *)0xBFCD6EF8)
#define T_HASH_UC 10
#define T_CAM_UC  4
#define HASH_SLOTS 0x2000
#define ALL_SLOTS  0x2040
#define MAX_ENTRIES 1024

static const char HEX[] = "0123456789abcdef";
static const char HEAD[] = "<html><body><pre>mac vid port age flags slot fid\n";
static const char TAIL[] = "</pre></body></html>";

static char *dec(char *p, u32 v, int width) {
    v &= 0x7FFF;
    for (int i = width - 1; i >= 0; i--) { u32 q = (v * 52429u) >> 19; p[i] = '0' + (v - q * 10); v = q; } /* v/10, exact below 43691 */
    return p + width;
}
static char *hex(char *p, u32 v, int digits) {
    for (int i = digits - 1; i >= 0; i--) { p[i] = HEX[v & 15]; v >>= 4; }
    return p + digits;
}

__attribute__((section(".text.entry"))) int mac_table_page(u8 *conn) {
    u32 w[5];               /* descriptor says 3 words; the stock caller reserves 5 */
    char line[56], *p;
    int slot = 0, stop = ALL_SLOTS, count = 0, ret = 0;
    const u8 *path = *(const u8 **)(conn + 0x8C);   /* "/MacTableRpm.htm?p=N HTTP/1.1" */
    if (path[16] == '?' && path[17] == 'p' && path[18] == '=' && path[19] >= '0' && path[19] <= '8') {
        slot = (path[19] - '0') << 10;
        if (path[19] != '8') stop = slot + 1024;
    }
    http_begin(conn);
    http_status(conn, 200);
    http_header(conn, CONTENT_HTML);
    http_send(conn, HEAD, sizeof HEAD - 1);
    for (; slot < stop && count < MAX_ENTRIES; slot++) {
        ret = slot < HASH_SLOTS ? table_read(0, T_HASH_UC, slot, w) : table_read(0, T_CAM_UC, slot - HASH_SLOTS, w);
        if (ret) break;
        if (w[0] & 0x00600000) continue;                                /* IP multicast */
        if (!(w[0] & 0x000E0000) && !(w[1] & 0xD0000000)) continue;     /* empty: no age, static, block or next-hop bit */
        if (w[1] & 0x00100000) continue;                                /* multicast MAC */
        p = line;
        p = hex(p, w[1] >> 20, 2); *p++ = ':';
        p = hex(p, w[1] >> 12, 2); *p++ = ':';
        p = hex(p, w[1] >> 4, 2);  *p++ = ':';
        p = hex(p, w[1] << 4 | w[2] >> 28, 2); *p++ = ':';
        p = hex(p, w[2] >> 20, 2); *p++ = ':';
        p = hex(p, w[2] >> 12, 2); *p++ = ' ';
        p = dec(p, w[0] & 0xFFF, 4); *p++ = ' ';
        p = dec(p, w[0] >> 12 & 31, 2); *p++ = ' ';                     /* raw hardware port */
        p = hex(p, w[0] >> 17 & 3, 1); *p++ = ' ';
        p = hex(p, (w[0] >> 19 & 1) << 4 | w[1] >> 28, 2); *p++ = ' ';  /* 10 static, 8 block SA, 4 block DA, 2 suspended, 1 next hop */
        p = hex(p, slot, 4); *p++ = ' ';
        p = hex(p, w[2], 3); *p++ = '\n';                               /* stored fid; low 11 bits are hashed with the slot */
        http_send(conn, line, p - line);
        count++;
    }
    /* "end <count> <next slot> <error>": complete only if next slot == stop and error == 0 */
    p = line;
    *p++ = 'e'; *p++ = 'n'; *p++ = 'd'; *p++ = ' ';
    p = dec(p, count, 5); *p++ = ' ';
    p = hex(p, slot, 4); *p++ = ' ';
    p = hex(p, ret, 8); *p++ = '\n';
    http_send(conn, line, p - line);
    http_send(conn, TAIL, sizeof TAIL - 1);
    http_end(conn);
    return 0;
}
