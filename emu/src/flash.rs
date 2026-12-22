//! 2 MB SPI NOR flash behind the RTL838x SPI controller (SFCR, SFCR2, SFCSR, SFDR at 0x1200..0x120C).
pub struct Flash { pub data: Vec<u8>, csr: u32, cs: bool, cmd: Vec<u8>, wel: bool, pub uid: [u8; 16], pub erases: u64, pub programs: u64, pub log: Vec<(u8, u32, Vec<u8>)>, pub keep: bool, pub unknown: Vec<u8>, pub tear: u64 }
impl Flash {
    pub fn ops(&self) -> u64 { self.erases + self.programs }
    pub fn new(mut data: Vec<u8>) -> Self { data.resize(0x20_0000, 0xFF);
        Flash { data, csr: 0, cs: false, cmd: vec![], wel: false, uid: *b"EMULATED-FLASH-1", erases: 0, programs: 0, log: vec![], keep: false, unknown: vec![], tear: 0 } }
    fn addr(&self) -> usize { (self.cmd[1] as usize) << 16 | (self.cmd[2] as usize) << 8 | self.cmd[3] as usize }
    fn select(&mut self, on: bool) {
        if self.cs && !on { self.finish() }
        if on && !self.cs { self.cmd.clear() }
        self.cs = on;
    }
    fn finish(&mut self) {
        let Some(&op) = self.cmd.first() else { return };
        match op {
            0x06 => self.wel = true, 0x04 => self.wel = false,
            0x02 if self.wel && self.cmd.len() > 4 => { let a = self.addr() % 0x20_0000; let page = a & !0xFF; // program: AND into the page, wrapping inside it
                let half = if self.tear == self.ops() + 1 { self.cmd.len() / 2 } else { self.cmd.len() };      // power cut halfway through this page
                for (i, b) in self.cmd[4..half.max(4)].to_vec().into_iter().enumerate() { self.data[page | (a + i) & 0xFF] &= b } self.programs += 1; self.wel = false; if self.keep { self.log.push((op, a as u32, self.cmd[4..].to_vec())) } }
            0x20 | 0x52 | 0xD8 if self.wel && self.cmd.len() >= 4 => { let n = match op { 0x20 => 0x1000, 0x52 => 0x8000, _ => 0x1_0000 }; let a = self.addr() % 0x20_0000 & !(n - 1);
                let n = if self.tear == self.ops() + 1 { n / 2 } else { n }; self.data[a..a + n].fill(0xFF); self.erases += 1; self.wel = false; if self.keep { self.log.push((op, a as u32, self.cmd[4..].to_vec())) } }
            0x60 | 0xC7 if self.wel => { self.data.fill(0xFF); self.erases += 1; self.wel = false; if self.keep { self.log.push((op, 0, vec![])) } }
            0x01 | 0x05 | 0x35 | 0x9F | 0x4B | 0x03 | 0x0B | 0x5A | 0x50 | 0x31 | 0x90 | 0xAB | 0x66 | 0x99 | 0xBB | 0x3B | 0x02 | 0x20 | 0x52 | 0xD8 | 0x60 | 0xC7 => {}
            _ => if !self.unknown.contains(&op) { self.unknown.push(op) },
        }
    }
    fn next_byte(&mut self) -> u8 { let n = self.cmd.len(); let op = *self.cmd.first().unwrap_or(&0); self.cmd.push(0);
        match op { 0x9F => *[0xC8, 0x40, 0x15].get(n - 1).unwrap_or(&0), 0x05 => (self.wel as u8) << 1, 0x35 => 0,
            0x4B => if n >= 5 { self.uid[(n - 5) % 16] } else { 0 }, 0x90 => [0xC8, 0x14][n & 1],
            0x03 if n >= 4 => self.data[(self.addr() + n - 4) % 0x20_0000], 0x0B if n >= 5 => self.data[(self.addr() + n - 5) % 0x20_0000], _ => 0 } }
    // SFCSR: 31/30 chip selects (active low), 29:28 length - 1, 27 ready. SFDR moves 1..4 bytes, first byte on top.
    pub fn reg_read(&mut self, r: u32, n: u32) -> u32 { match r {
        8 => { let v = self.csr & !(1 << 27) | 1 << 27; if n == 4 { v } else { v >> 24 } }
        12 => { let len = if n < 4 { n } else { (self.csr >> 28 & 3) + 1 }; let mut v = 0; for i in 0..len { v |= (self.next_byte() as u32) << (24 - 8 * i) } if n == 4 { v } else { v >> (32 - 8 * n) } }
        _ => 0 } }
    pub fn reg_write(&mut self, r: u32, v: u32, n: u32, _now: u64) { match r {
        8 => { self.csr = v; self.select(v >> 30 != 3) }
        12 => { let len = if n < 4 { n } else { (self.csr >> 28 & 3) + 1 }; for i in 0..len { let b = if n == 4 { v >> (24 - 8 * i) } else { v >> (8 * (n - 1 - i)) }; if self.cs { self.cmd.push(b as u8) } } }
        _ => {} } }
}
