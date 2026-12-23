//! MIPS32r2 big-endian interpreter (4KEc subset the firmware uses). No MMU: kseg0/kseg1 only.
use crate::bus::Bus;

pub struct Cpu {
    pub r: [u32; 32], pub hi: u32, pub lo: u32, pub pc: u32, pub next: u32,
    pub status: u32, pub cause: u32, pub epc: u32, pub error_epc: u32, pub ebase: u32,
    pub compare: u32, pub badv: u32, pub insns: u64, count_off: u32, ll: bool, slot: bool,
    pub waiting: bool, pub fault: Option<String>, pub cp0_other: [u32; 256],
}
const EXL: u32 = 2; const ERL: u32 = 4; const BEV: u32 = 1 << 22;

impl Cpu {
    pub fn new() -> Self {
        Cpu { r: [0; 32], hi: 0, lo: 0, pc: 0xBFC0_0000, next: 0xBFC0_0004, status: BEV | ERL, cause: 0, epc: 0, error_epc: 0,
            ebase: 0x8000_0000, compare: 0, badv: 0, insns: 0, count_off: 0, ll: false, slot: false, waiting: false, fault: None, cp0_other: [0; 256] }
    }
    pub fn count(&self) -> u32 { ((self.insns * 500 / crate::bus::INSN_PER_US) as u32).wrapping_add(self.count_off) }
    /// The real CPU raises an exception for a null pointer; without this the emulator hid a crash in TP-Link's request parser.
    pub fn bad_access(&mut self, a: u32, store: bool, pc: u32) { eprintln!("[crash at {pc:08x}: bad {} of {a:08x}]", if store { "write" } else { "read" }); self.badv = a; self.exception(if store { 3 } else { 2 }, pc, false) }
    fn exception(&mut self, code: u32, pc: u32, slot: bool) {
        if self.status & EXL == 0 {
            self.epc = if slot { pc.wrapping_sub(4) } else { pc };
            self.cause = self.cause & !(1 << 31) | (slot as u32) << 31;
        }
        self.cause = self.cause & !0x7C | code << 2;
        self.status |= EXL;
        let base = if self.status & BEV != 0 { 0xBFC0_0200 } else { self.ebase & 0xFFFF_F000 };
        let off = if code == 0 && self.cause & 1 << 23 != 0 { 0x200 } else { 0x180 };
        self.pc = base + off; self.next = self.pc + 4; self.slot = false;
    }
    fn cp0_read(&self, r: u32, sel: u32) -> u32 {
        match (r, sel) {
            (9, 0) => self.count(), (11, 0) => self.compare, (12, 0) => self.status, (13, 0) => self.cause, (14, 0) => self.epc,
            (8, 0) => self.badv, (15, 0) => 0x0001_9070, (15, 1 | 3) => self.ebase, (30, 0) => self.error_epc,
            _ => self.cp0_other[(r * 8 + sel) as usize],
        }
    }
    fn cp0_write(&mut self, r: u32, sel: u32, v: u32) {
        match (r, sel) {
            (9, 0) => self.count_off = v.wrapping_sub((self.insns * 500 / crate::bus::INSN_PER_US) as u32),
            (11, 0) => { self.compare = v; self.cause &= !(1 << 15 | 1 << 30) }
            (12, 0) => self.status = v,
            (13, 0) => self.cause = self.cause & !0x00C0_0300 | v & 0x00C0_0300,
            (14, 0) => self.epc = v, (15, 1 | 3) => self.ebase = v & 0xFFFF_F000, // the firmware uses select 3
             (30, 0) => self.error_epc = v,
            _ => self.cp0_other[(r * 8 + sel) as usize] = v,
        }
    }
    /// Called between blocks of instructions; `lines` holds the hardware interrupt lines as Cause.IP bits (10..15).
    pub fn poll_irq(&mut self, lines: u32) {
        self.cause = self.cause & !0x7C00 | lines & 0x7C00;
        let pend = self.cause & self.status & 0xFF00;
        if pend != 0 { self.waiting = false }
        if pend != 0 && self.status & 7 == 1 { let (pc, slot) = (self.pc, self.slot); self.exception(0, pc, slot); }
    }
    fn addr_err(&mut self, a: u32, store: bool, pc: u32) { self.badv = a; self.fault = Some(format!("unaligned {} at {a:08x}", if store { "store" } else { "load" })); self.pc = pc }

    #[inline(always)]
    pub fn step(&mut self, bus: &mut Bus) {
        let pc = self.pc; let slot = self.slot;
        let i = bus.fetch(pc);
        self.pc = self.next; self.next = self.next.wrapping_add(4); self.slot = false; self.insns += 1;
        let (rs, rt, rd, sa) = ((i >> 21 & 31) as usize, (i >> 16 & 31) as usize, (i >> 11 & 31) as usize, i >> 6 & 31);
        let (a, b) = (self.r[rs], self.r[rt]);
        let imm = i as u16 as i16 as i32 as u32; let uimm = i & 0xFFFF;
        macro_rules! branch { ($c:expr) => {{ if $c { self.next = pc.wrapping_add(4).wrapping_add(imm << 2) } self.slot = true; }} }
        macro_rules! likely { ($c:expr) => {{ if $c { self.next = pc.wrapping_add(4).wrapping_add(imm << 2); self.slot = true } else { self.pc = pc.wrapping_add(8); self.next = pc.wrapping_add(12) } }} }
        macro_rules! bad { () => {{ self.fault = Some(format!("unknown instruction {i:08x}")); self.pc = pc; }} }
        match i >> 26 {
            0 => match i & 63 {
                0 => self.r[rd] = b << sa,
                2 => self.r[rd] = if rs & 1 == 1 { b.rotate_right(sa) } else { b >> sa },
                3 => self.r[rd] = ((b as i32) >> sa) as u32,
                4 => self.r[rd] = b << (a & 31),
                6 => self.r[rd] = if sa & 1 == 1 { b.rotate_right(a & 31) } else { b >> (a & 31) },
                7 => self.r[rd] = ((b as i32) >> (a & 31)) as u32,
                8 => { self.next = a; self.slot = true }
                9 => { self.r[rd] = pc.wrapping_add(8); self.next = a; self.slot = true }
                10 => if b == 0 { self.r[rd] = a },
                11 => if b != 0 { self.r[rd] = a },
                12 => self.exception(8, pc, slot),
                13 => { eprintln!("[crash at {pc:08x}]"); self.exception(9, pc, slot) }
                15 => {}
                16 => self.r[rd] = self.hi, 17 => self.hi = a, 18 => self.r[rd] = self.lo, 19 => self.lo = a,
                24 => { let p = (a as i32 as i64 * b as i32 as i64) as u64; self.hi = (p >> 32) as u32; self.lo = p as u32 }
                25 => { let p = a as u64 * b as u64; self.hi = (p >> 32) as u32; self.lo = p as u32 }
                26 => if b != 0 { self.lo = (a as i32).wrapping_div(b as i32) as u32; self.hi = (a as i32).wrapping_rem(b as i32) as u32 },
                27 => if b != 0 { self.lo = a / b; self.hi = a % b },
                32 => match (a as i32).checked_add(b as i32) { Some(v) => self.r[rd] = v as u32, None => self.exception(12, pc, slot) },
                33 => self.r[rd] = a.wrapping_add(b),
                34 => match (a as i32).checked_sub(b as i32) { Some(v) => self.r[rd] = v as u32, None => self.exception(12, pc, slot) },
                35 => self.r[rd] = a.wrapping_sub(b),
                36 => self.r[rd] = a & b, 37 => self.r[rd] = a | b, 38 => self.r[rd] = a ^ b, 39 => self.r[rd] = !(a | b),
                42 => self.r[rd] = ((a as i32) < b as i32) as u32, 43 => self.r[rd] = (a < b) as u32,
                48 => if a as i32 >= b as i32 { self.exception(13, pc, slot) }, 49 => if a >= b { self.exception(13, pc, slot) },
                50 => if (a as i32) < b as i32 { self.exception(13, pc, slot) }, 51 => if a < b { self.exception(13, pc, slot) },
                52 => if a == b { self.exception(13, pc, slot) }, 54 => if a != b { self.exception(13, pc, slot) },
                _ => bad!(),
            },
            1 => { let link = rt & 16 != 0; let c = if rt & 1 == 0 { (a as i32) < 0 } else { a as i32 >= 0 };
                match rt { 0 | 1 | 16 | 17 => { if link { self.r[31] = pc.wrapping_add(8) } branch!(c) }
                    2 | 3 | 18 | 19 => { if link { self.r[31] = pc.wrapping_add(8) } likely!(c) } 31 => {} _ => bad!() } }
            2 => { self.next = pc.wrapping_add(4) & 0xF000_0000 | (i & 0x03FF_FFFF) << 2; self.slot = true }
            3 => { self.r[31] = pc.wrapping_add(8); self.next = pc.wrapping_add(4) & 0xF000_0000 | (i & 0x03FF_FFFF) << 2; self.slot = true }
            4 => branch!(a == b), 5 => branch!(a != b), 6 => branch!(a as i32 <= 0), 7 => branch!(a as i32 > 0),
            20 => likely!(a == b), 21 => likely!(a != b), 22 => likely!(a as i32 <= 0), 23 => likely!(a as i32 > 0),
            8 => match (a as i32).checked_add(imm as i32) { Some(v) => self.r[rt] = v as u32, None => self.exception(12, pc, slot) },
            9 => self.r[rt] = a.wrapping_add(imm),
            10 => self.r[rt] = ((a as i32) < imm as i32) as u32, 11 => self.r[rt] = (a < imm) as u32,
            12 => self.r[rt] = a & uimm, 13 => self.r[rt] = a | uimm, 14 => self.r[rt] = a ^ uimm, 15 => self.r[rt] = uimm << 16,
            16 => match rs {
                0 => self.r[rt] = self.cp0_read(rd as u32, i & 7),
                4 => self.cp0_write(rd as u32, i & 7, b),
                11 => { let s = self.status; self.r[rt] = s; self.status = if i & 32 != 0 { s | 1 } else { s & !1 } }
                16.. if i & 63 == 24 => {
                    self.pc = if self.status & ERL != 0 { self.status &= !ERL; self.error_epc } else { self.status &= !EXL; self.epc };
                    self.next = self.pc.wrapping_add(4); self.ll = false }
                16.. if i & 63 == 32 => self.waiting = true,
                16.. => {} // TLB operations: nothing is mapped
                _ => bad!(),
            },
            28 => { let acc = (self.hi as u64) << 32 | self.lo as u64; let s = (a as i32 as i64).wrapping_mul(b as i32 as i64) as u64; let u = a as u64 * b as u64;
                let v = match i & 63 { 0 => acc.wrapping_add(s), 1 => acc.wrapping_add(u), 4 => acc.wrapping_sub(s), 5 => acc.wrapping_sub(u),
                    2 => { self.r[rd] = a.wrapping_mul(b); acc } 32 => { self.r[rd] = a.leading_zeros(); acc } 33 => { self.r[rd] = a.leading_ones(); acc } _ => { bad!(); acc } };
                self.hi = (v >> 32) as u32; self.lo = v as u32 }
            31 => match i & 63 {
                0 => { let m = ((1u64 << (rd + 1)) - 1) as u32; self.r[rt] = a >> sa & m }
                4 => { let w = rd as u32 + 1 - sa; let m = (((1u64 << w) - 1) as u32) << sa; self.r[rt] = b & !m | a << sa & m }
                32 => match sa { 2 => self.r[rd] = (b & 0x00FF_00FF) << 8 | b >> 8 & 0x00FF_00FF, 16 => self.r[rd] = b as i8 as i32 as u32, 24 => self.r[rd] = b as i16 as i32 as u32, _ => bad!() },
                _ => bad!(),
            },
            op @ 32..=46 => { let ad = a.wrapping_add(imm); bus.pc = pc; match op {
                32 => self.r[rt] = bus.read8(ad) as i8 as i32 as u32, 36 => self.r[rt] = bus.read8(ad),
                33 | 37 | 41 if ad & 1 != 0 => self.addr_err(ad, op == 41, pc), 35 | 43 if ad & 3 != 0 => self.addr_err(ad, op == 43, pc),
                33 => self.r[rt] = bus.read16(ad) as i16 as i32 as u32, 37 => self.r[rt] = bus.read16(ad),
                35 => self.r[rt] = bus.read32(ad),
                34 => { let n = (ad & 3) * 8; let w = bus.read32(ad & !3); self.r[rt] = w << n | b & !(u32::MAX << n) }
                38 => { let n = 24 - (ad & 3) * 8; let w = bus.read32(ad & !3); self.r[rt] = w >> n | b & !(u32::MAX >> n) }
                40 => bus.write8(ad, b), 41 => bus.write16(ad, b), 43 => bus.write32(ad, b),
                42 => for k in 0..4 - (ad & 3) { bus.write8(ad + k, b >> (24 - 8 * k)) },
                46 => for k in 0..=(ad & 3) { bus.write8(ad - k, b >> (8 * k)) },
                _ => bad!() } }
            48 => { self.ll = true; self.r[rt] = bus.read32(a.wrapping_add(imm)) }
            56 => { if self.ll { bus.write32(a.wrapping_add(imm), b) } self.r[rt] = self.ll as u32; self.ll = false }
            47 | 51 => {} // cache, pref
            _ => bad!(),
        }
        self.r[0] = 0;
    }
    pub fn check_compare(&mut self, before: u32) {
        let (c, d) = (self.count(), self.compare);
        if c.wrapping_sub(before) >= d.wrapping_sub(before) && c != before { self.cause |= 1 << 15 | 1 << 30 }
    }
}
