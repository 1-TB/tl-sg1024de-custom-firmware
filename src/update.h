/* Flash layout and update format shared by the loader and the API. The story behind it: docs/UPDATES.md */
#define F(off)      (0xB4008000u + (off))         /* running image */
#define G(off)      (0xB4100000u + (off))         /* spare slot: the known-good image */
#define CRC_LEN     0xF6FF0                       /* the image CRC covers offsets 0x10..0xF7000 */
#define STASH       0xDC000                       /* blank blocks of the running image that hold an update until it is applied */
#define SLOTS       23
#define MANIFEST    0xF3000
#define LAST_BLOCK  0xDB                          /* blocks above it (update area, start-up data, API key) never change in an update */
#define LEN_WORD    0xFF0                         /* image length in the header. TP-Link's bootloader then copies 4 KB, the loader does the rest */
#define UPD_MAGIC   0x55504431u
/* Header byte 9. Flash bits can go from 1 to 0 without erasing, so each step is one tiny write. */
#define ST          (*(volatile u8 *)F(9))
#define NOT_INSTALLED 1                           /* only the first 4 KB are here, the rest is still in the spare slot */
#define NOT_TRIAL   2
#define NOT_STARTED 4
#define NOT_KEPT    8
#define NOT_APPLY   16                            /* 0 = the loader should apply the update in the stash */
#define NOT_REFUSED 32
#define ON_TRIAL(s) (!((s) & NOT_TRIAL) && ((s) & NOT_KEPT))
struct manifest { u32 magic, crc, count, image_crc; struct { u8 block, slot; u16 zero; u32 crc; } e[LAST_BLOCK + 1]; };    /* crc covers count and up; slot 0xFF = blank block */
typedef u32 crc_fn(u32, const void *, u32);

static int spare_ok(crc_fn *crc) {                /* the same checks as the bootloader */
    const volatile u32 *g = (const volatile u32 *)G(0);
    return g[1] - 1 < 0xF7FF0 && (g[2] >> 24 & 1) && crc(0, (const void *)G(16), CRC_LEN) == g[0];
}
static int update_check(crc_fn *crc) {            /* 0 = the update can be applied */
    const struct manifest *m = (const struct manifest *)F(MANIFEST);
    if (m->magic != UPD_MAGIC || m->count - 1 > LAST_BLOCK || crc(0, &m->count, 8 + 8 * m->count) != m->crc) return 1;
    for (u32 i = 0; i < m->count; i++) {
        if (m->e[i].block > LAST_BLOCK || (m->e[i].slot != 0xFF && m->e[i].slot >= SLOTS)) return 1;
        if (m->e[i].slot != 0xFF && crc(0, (const void *)F(STASH + 4096u * m->e[i].slot), 4096) != m->e[i].crc) return 2;
    }
    return spare_ok(crc) ? 0 : 3;
}
