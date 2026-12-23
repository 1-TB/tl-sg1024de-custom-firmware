//! Memory map and devices of the RTL838x as used by the TL-SG1024DE bootloader and firmware.
use std::collections::BTreeMap;
use crate::flash::Flash;

pub const RAM_BASE: u32 = 0x1F00_0000; pub const RAM_SIZE: usize = 0x4_0000;
#[derive(Default, Clone)]
pub struct RegStat { pub seen: u64, pub r: u64, pub w: u64, pub pc: u32, pub last: u32 }
#[derive(Default, Clone, Copy)]
struct Timer { data: u32, ctrl: u32, int: u32, start: u64 }

pub struct Bus {
    pub ram: Vec<u8>, pub flash: Flash, pub sw: Vec<u32>, pub soc: BTreeMap<u32, u32>, pub pc: u32, pub now: u64,
    pub uart: Vec<u8>, pub uart_total: u64, pub uart_in: std::collections::VecDeque<u8>, uart_ier: u32, uart_lcr: u32, timers: [Timer; 5], pub stats: BTreeMap<u32, RegStat>, pub unmapped: BTreeMap<u32, RegStat>,
    pub reset: bool, pub bad: Option<(u32, bool)>, pub gpio_low: u32, pub trace: bool, pub st: crate::switch::SwitchState, pub nic: crate::nic::Nic,
}
// Virtual clock: 100 instructions per microsecond. "slow" (cargo --features slow) is close to the real switch, which runs most code uncached.
pub const INSN_PER_US: u64 = if cfg!(feature = "slow") { 1 } else { 100 };

impl Bus {
    pub fn new(flash: Vec<u8>) -> Self {
        Bus { ram: { let mut r = vec![0; RAM_SIZE]; r[0x1DF30..0x20000].fill(0xA5); r }, // stack area holds a pattern, so its use can be measured
             flash: Flash::new(flash), sw: vec![0; 0x4000], soc: BTreeMap::new(), pc: 0, now: 0, uart: vec![], uart_total: 0, uart_in: Default::default(),
            uart_ier: 0, uart_lcr: 0, timers: Default::default(), stats: BTreeMap::new(), unmapped: BTreeMap::new(), reset: false, bad: None, gpio_low: 0, trace: false, st: crate::switch::SwitchState::new(), nic: Default::default() }
    }
    #[inline(always)]
    pub fn fetch(&mut self, a: u32) -> u32 {
        let p = a & 0x1FFF_FFFF;
        if p >= 0x1FC0_0000 && p < 0x1FD0_0000 { be32(&self.flash.data, (p - 0x1FC0_0000) as usize) } else { self.pc = a; self.read32(a) }
    }
    #[inline(always)]
    fn mem(&self, p: u32) -> Option<(&[u8], usize)> {
        if p >= RAM_BASE && p < RAM_BASE + RAM_SIZE as u32 { Some((&self.ram, (p - RAM_BASE) as usize)) }
        else if p >= 0x1FC0_0000 && p < 0x1FD0_0000 { Some((&self.flash.data, (p - 0x1FC0_0000) as usize)) }
        else if p >= 0x1400_0000 && p < 0x1420_0000 { Some((&self.flash.data, (p - 0x1400_0000) as usize)) }
        else { None }
    }
    pub fn executable(&self, a: u32) -> bool { a & 3 == 0 && self.mem(a & 0x1FFF_FFFF).is_some() }
    pub fn read8(&mut self, a: u32) -> u32 { let p = a & 0x1FFF_FFFF; match self.mem(p) { Some((m, o)) => m[o] as u32, None => self.io_read(p, 1) } }
    pub fn read16(&mut self, a: u32) -> u32 { let p = a & 0x1FFF_FFFF; match self.mem(p) { Some((m, o)) => (m[o] as u32) << 8 | m[o + 1] as u32, None => self.io_read(p, 2) } }
    pub fn read32(&mut self, a: u32) -> u32 { let p = a & 0x1FFF_FFFF; match self.mem(p) { Some((m, o)) => be32(m, o), None => self.io_read(p, 4) } }
    fn write(&mut self, a: u32, v: u32, n: u32) {
        let p = a & 0x1FFF_FFFF;
        if p >= RAM_BASE && p + n <= RAM_BASE + RAM_SIZE as u32 { let o = (p - RAM_BASE) as usize; self.ram[o..o + n as usize].copy_from_slice(&v.to_be_bytes()[4 - n as usize..]); }
        else { self.io_write(p, v, n) }
    }
    #[inline(always)] pub fn write8(&mut self, a: u32, v: u32) { self.write(a, v, 1) }
    #[inline(always)] pub fn write16(&mut self, a: u32, v: u32) { self.write(a, v, 2) }
    #[inline(always)] pub fn write32(&mut self, a: u32, v: u32) { self.write(a, v, 4) }

    fn io_read(&mut self, p: u32, n: u32) -> u32 {
        let w = p & !3; let sh = (4 - n - (p & 3)) * 8; let mask = if n == 4 { u32::MAX } else { (1 << (n * 8)) - 1 };
        let v = match w {
            0x1800_2000..=0x1800_201C => return self.uart_read(w) >> sh & mask,
            0x1800_1200..=0x1800_120C => return self.flash.reg_read(w & 0xF, n),
            0x1B00_0000..=0x1B00_FFFF => crate::switch::read(self, w & 0xFFFF),
            0x1800_0000..=0x1800_FFFF => self.soc_read(w & 0xFFFF),
            _ => { self.bad = Some((p, false)); let s = self.unmapped.entry(w).or_default(); s.r += 1; s.pc = self.pc; 0 }
        };
        let s = self.stats.entry(w).or_default(); s.r += 1; s.pc = self.pc; s.last = v;
        if self.trace { eprintln!("R {:08x} {w:08x} -> {v:08x}", self.pc) }
        v >> sh & mask
    }
    fn io_write(&mut self, p: u32, v: u32, n: u32) {
        let w = p & !3; let sh = (4 - n - (p & 3)) * 8; let mask = (if n == 4 { u32::MAX } else { (1 << (n * 8)) - 1 }) << sh;
        match w {
            0x1800_2000..=0x1800_201C => return self.uart_write(w, v),
            0x1800_1200..=0x1800_120C => return self.flash.reg_write(w & 0xF, v, n, self.now),
            0x1400_0000..=0x141F_FFFF | 0x1FC0_0000..=0x1FCF_FFFF => { let s = self.unmapped.entry(w).or_default(); s.w += 1; s.pc = self.pc; return }
            _ => {}
        }
        if self.trace { eprintln!("W {:08x} {w:08x} <- {v:08x} ({n})", self.pc) }
        let s = self.stats.entry(w).or_default(); s.w += 1; s.pc = self.pc; s.last = v;
        match w {
            0x1B00_0000..=0x1B00_FFFF => { let r = w & 0xFFFF; let old = self.sw[r as usize / 4]; crate::switch::write(self, r, old & !mask | v << sh & mask) }
            0x1800_0000..=0x1800_FFFF => { let r = w & 0xFFFF; let old = if n == 4 { 0 } else { self.soc_read(r) }; self.soc_write(r, old & !mask | v << sh & mask) }
            _ => { self.bad = Some((p, true)); let s = self.unmapped.entry(w).or_default(); s.w += 1; s.pc = self.pc; s.last = v }
        }
    }
    fn uart_read(&mut self, w: u32) -> u32 { match w & 0x1C {
        0 => (if self.uart_lcr & 0x80 != 0 { 0 } else { self.uart_in.pop_front().unwrap_or(0) as u32 }) << 24,
        4 => self.uart_ier << 24, 8 => (if self.uart_ier & 1 != 0 && !self.uart_in.is_empty() { 0x04 } else if self.uart_ier & 2 != 0 { 0x02 } else { 0x01 }) << 24,
        0xC => self.uart_lcr << 24, 0x14 => (0x60 | !self.uart_in.is_empty() as u32) << 24, 0x18 => 0xB0 << 24, _ => 0 } }
    fn uart_write(&mut self, w: u32, v: u32) { let b = if v > 0xFF { v >> 24 } else { v }; match w & 0x1C {
        0 if self.uart_lcr & 0x80 == 0 => { self.uart.push(b as u8); self.uart_total += 1 }
        4 if self.uart_lcr & 0x80 == 0 => self.uart_ier = b, 0xC => self.uart_lcr = b, _ => {} } }
    // Timers: 0x3100 + n*0x10: DATA, CNT, CTRL (28 enable, 24 periodic, 15:0 divider), INT (20 enable, 16 pending, write 1 to clear)
    fn soc_read(&mut self, r: u32) -> u32 { match r {
        0x3004 => self.pending(),
        // GPIO A-D data: outputs read back, inputs idle high (low on the reset button would mean it is held down)
        0x350C => { let dir = *self.soc.get(&0x3508).unwrap_or(&0); let out = *self.soc.get(&0x350C).unwrap_or(&0); out & dir | !dir & !self.gpio_low }
        0x3100..=0x314C => { let t = self.timers[(r - 0x3100) as usize / 16]; match r & 0xC { 0 => t.data, 4 if r == 0x3114 && std::env::var_os("STOP_TIMER1").is_some() => 0, 4 => self.timer_ticks(&t) % (t.data.max(1)), 8 => t.ctrl, _ => t.int } }
        _ => *self.soc.get(&r).unwrap_or(&0) } }
    fn soc_write(&mut self, r: u32, v: u32) { match r {
        0x3100..=0x314C => { let now = self.now; let t = &mut self.timers[(r - 0x3100) as usize / 16]; match r & 0xC {
            0 => { t.data = v & 0x0FFF_FFFF; t.start = now } 8 => { t.ctrl = v; t.start = now } 0xC => t.int = v & 1 << 20 | t.int & !v & 1 << 16, _ => {} } }
        _ => { self.soc.insert(r, v); } } }
    fn timer_ticks(&self, t: &Timer) -> u32 { if t.ctrl & 1 << 28 == 0 { return 0 } ((self.now - t.start) * 200 / INSN_PER_US / (t.ctrl & 0xFFFF).max(1) as u64) as u32 } // 200 MHz bus clock
    pub fn tick(&mut self, now: u64) {
        self.now = now;
        for k in 0..5 { let t = self.timers[k]; if t.ctrl & 1 << 28 != 0 && t.data != 0 {
            let period = t.data as u64 * (t.ctrl & 0xFFFF).max(1) as u64 * INSN_PER_US / 200;
            if now - t.start >= period.max(1) { self.timers[k].start = if now - t.start > 4 * period { now } else { t.start + period.max(1) }; self.timers[k].int |= 1 << 16; } } }
    }
    /// Global interrupt status: UART0 31, timers 0/1 29/28, NIC 24, switch core 20.
    pub fn pending(&self) -> u32 {
        let t = |k: usize| self.timers[k].int >> 16 & self.timers[k].int >> 20 & 1;
        let uart = (self.uart_ier & 1 != 0 && !self.uart_in.is_empty() || self.uart_ier & 2 != 0) as u32;
        uart << 31 | t(0) << 29 | t(1) << 28 | (crate::nic::irq(self) as u32) << 24
    }
    pub fn irq_lines(&self) -> u32 {
        let on = self.pending() & self.soc.get(&0x3000).unwrap_or(&0); let mut lines = 0;
        for i in 0..32 { if on >> i & 1 != 0 { let route = self.soc.get(&(0x3008 + 4 * (3 - i / 8))).unwrap_or(&0) >> (i % 8 * 4) & 15; if route > 0 && route < 6 { lines |= 1 << (9 + route) } } }
        lines
    }
}
#[inline(always)] pub fn be32(m: &[u8], o: usize) -> u32 { u32::from_be_bytes(m[o..o + 4].try_into().unwrap()) }
