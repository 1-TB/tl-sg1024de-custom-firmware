/* Runs from RAM before the firmware, on every start, right after TP-Link's bootloader. Three jobs:
   install the rest of an image of which the bootloader copied only the first 4 KB, apply an update, and give a new version exactly one trial start.
   Safe against power loss: whenever the running image is incomplete, either its header is invalid (the bootloader then starts over from the spare slot)
   or NOT_INSTALLED is still set (the loader starts over). */
typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;
#include "update.h"
/* The bootloader's own flash routines, still in RAM. They return when the flash is done. */
#define boot_erase ((int (*)(void *, int, int))0xBF002A90)                /* first and last 4 KB sector */
#define boot_write ((int (*)(const void *, u32, u32))0xBF002738)
#define boot_copy  ((void (*)(u32, u32, u32))0xBF0030C8)
#define boot_crc   ((crc_fn *)0xBF002EBC)
#define CHIP       ((void *)0xBF001B68)
#define BUF        ((u32 *)0xBF011000)
#define REG(a)     (*(volatile u32 *)(a))
#define HDR        ((volatile u32 *)F(0))

static void restart(void) {                       /* what the stock restart does: board reset line (GPIO 26) low, then the chip reset */
    REG(0xB8003500) &= ~(1u << 26); REG(0xB8003508) |= 1u << 26; REG(0xB800350C) &= ~(1u << 26); REG(0xBB00003C) = 0xFFFF;
    for (;;) ;
}
static int same(u32 a, u32 b, u32 n) { for (; n; n -= 4, a += 4, b += 4) if (REG(a) != REG(b)) return 0; return 1; }
static void mark(u32 bit) { u32 w = HDR[2] & ~(bit << 16); boot_write(&w, F(8), 4); }
static void invalidate(void) { u32 z = 0; boot_write(&z, F(4), 4); }      /* length 0: the bootloader restores the spare slot */

static void install(void) {
    if (boot_crc(0, (const void *)F(16), CRC_LEN) != HDR[0]) {
        boot_erase(CHIP, 9, 0xFF); boot_copy(G(0x1000), F(0x1000), 0xF7000);
        if (!same(G(0x1000), F(0x1000), 0xF7000) || boot_crc(0, (const void *)F(16), CRC_LEN) != HDR[0]) { invalidate(); restart(); }
    }
    mark(NOT_INSTALLED);
}
static void apply(void) {
    const struct manifest *m = (const struct manifest *)F(MANIFEST); u32 from = F(0), image_crc, h[4];
    if (update_check(boot_crc)) { mark(NOT_REFUSED); return; }
    image_crc = m->image_crc;
    for (u32 i = 0; i < m->count; i++) if (!m->e[i].block && m->e[i].slot != 0xFF) from = F(STASH + 4096u * m->e[i].slot);
    for (u32 i = 0; i < 1024; i++) BUF[i] = REG(from + 4 * i);
    invalidate();                                 /* from here on every interruption brings back the known-good image */
    for (u32 i = 0; i < m->count; i++) { u32 b = m->e[i].block, src = F(STASH + 4096u * m->e[i].slot);
        if (!b) continue;
        boot_erase(CHIP, 8 + b, 8 + b);
        if (m->e[i].slot != 0xFF) { boot_copy(src, F(b << 12), 4096); if (!same(src, F(b << 12), 4096)) restart(); } }
    boot_erase(CHIP, 8 + (STASH >> 12), 8 + (MANIFEST >> 12));
    boot_erase(CHIP, 8, 8); boot_write(BUF + 4, F(16), 4096 - 16);
    if (boot_crc(0, (const void *)F(16), CRC_LEN) != image_crc) restart();                    /* the whole image, not only the new blocks */
    h[0] = image_crc; h[1] = LEN_WORD; h[2] = 0x1D000000 | (0xFFu & ~(NOT_INSTALLED | NOT_TRIAL)) << 16 | 0xFFFF; h[3] = BUF[3];
    boot_write(h, F(0), 4); boot_write(h + 2, F(8), 8); boot_write(h + 1, F(4), 4);           /* the length makes it valid, so it comes last */
    restart();
}
__attribute__((section(".text.entry"))) void loader(void) {
    if (ST & NOT_INSTALLED) install();
    u32 s = ST;
    if (!(s & NOT_APPLY) && (s & NOT_REFUSED)) apply();
    else if (ON_TRIAL(s)) { if (s & NOT_STARTED) mark(NOT_STARTED); else { invalidate(); restart(); } }
}
