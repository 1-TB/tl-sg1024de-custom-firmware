//! Switch-core registers at 0xBB000000. Default: read back what was written. Behaviour is added where the firmware depends on it.
use crate::bus::Bus;
use std::collections::BTreeMap;

pub struct SwitchState {
    pub tables: BTreeMap<(u8, u32, u32), Vec<u32>>,  // (group, table type, index) -> words
    pub phy: BTreeMap<(u32, u32, u32), u16>,         // (port, page, register)
    pub phy_id: u16, pub down: u32 /* ports with the hardware switched off */, pub link: u32,                  // bit n: port n has a 1 Gb/s full duplex link
    
    pub phy_log: BTreeMap<(u32, u32), u64>,          // (page, register) -> reads
}
impl SwitchState { pub fn new() -> Self { SwitchState { tables: BTreeMap::new(), phy: BTreeMap::new(), phy_id: 0xC983, down: 0, link: 1, phy_log: BTreeMap::new() } } }

fn phy_read(s: &mut SwitchState, port: u32, page: u32, reg: u32) -> u16 {
    *s.phy_log.entry((page, reg)).or_default() += 1;
    let up = port < 24 && (s.link & !s.down) >> port & 1 == 1;
    match (page, reg) {
        (_, 2) if port < 24 => 0x001C, (_, 3) if port < 24 => s.phy_id,
        (0, 0) => *s.phy.get(&(port, 0, 0)).unwrap_or(&0x1140) & !0x8200,       // reset and restart bits clear themselves
        (0, 1) => 0x7949 | if up { 0x24 } else { 0 },
        (0, 5) if up => 0xCDE1, (0, 10) if up => 0x3800,
        (0xA43, 26) => if up { 0x002C } else { 0 },                             // resolved speed 1000, full duplex, link
        (0x327, 21) => 0x0080,                                                  // PHY revision, bits 9:7 must be 1
        _ => *s.phy.get(&(port, page, reg)).unwrap_or(&0),
    }
}
// Table access groups: control register, first data register, data words, execute bit, read bit
const GROUPS: [(u32, u32, usize, u32, u32); 3] = [(0x6900, 0x6908, 3, 16, 15), (0x6914, 0x6918, 18, 15, 14), (0xA4C8, 0xA4CC, 18, 15, 14)];

pub fn read(b: &mut Bus, r: u32) -> u32 {
    if let Some(v) = crate::nic::read(b, r) { return v }
    let v = b.sw[r as usize / 4];
    match r {
        0x0FC0 => v | 0x100,                                    // PLL ready
        0x00D4 => 0x8382_0000 | v & 0xFFFF,                     // model: RTL8382
        0xA188 | 0xA18C => b.st.link & !b.st.down,                           // MAC link status (latched copy at A18C)
        0xA190 | 0xA194 => { let base = (r - 0xA190) / 4 * 16; (0..16).filter(|i| (b.st.link & !b.st.down) >> (base + i) & 1 == 1).fold(0, |a, i| a | 2 << (2 * i)) } // speed: 2 = 1000M
        0xA198 | 0xA19C => b.st.link & !b.st.down,                           // duplex
        _ => v,
    }
}
pub fn write(b: &mut Bus, r: u32, v: u32) {
    b.sw[r as usize / 4] = v;
    crate::nic::write(b, r, v);
    if (0xA104..0xA104 + 4 * 28).contains(&r) { let p = 1 << ((r - 0xA104) / 4); if v >> 27 & 1 == 1 { b.st.down |= p } else { b.st.down &= !p } }
    if r == 0x003C { b.reset |= v & 1 != 0; b.sw[r as usize / 4] = 0 }           // bit 0 resets the chip, the others single blocks
    if r == 0xA1BC && v & 1 != 0 {      // PHY access: A1B8 port mask, A1BC command, A1C0 write data / read port + result
        let (reg, page) = (v >> 20 & 31, v >> 3 & 0xFFF); let page = if v >> 15 & 31 == 31 { page & 0xFFF } else { page };
        let c2 = b.sw[0xA1C0 / 4];
        match v >> 1 & 3 {
            0 => { let x = phy_read(&mut b.st, c2 >> 16 & 31, page, reg); b.sw[0xA1C0 / 4] = c2 & 0xFFFF_0000 | x as u32 }
            2 => { let mask = b.sw[0xA1B8 / 4]; for p in 0..28 { if mask >> p & 1 == 1 { b.st.phy.insert((p, page, reg), (c2 >> 16) as u16); } } }
            _ => {}                     // MMD access: accepted, no effect
        }
        b.sw[r as usize / 4] = v & !1;
    }
    if r == 0xA178 { b.sw[r as usize / 4] = v & !(1 << 28); } // LED update strobe: done at once
    for (g, &(ctl, data, words, exec, rd)) in GROUPS.iter().enumerate() {
        if r == ctl && v >> exec & 1 == 1 {
            let shift = if g == 0 { 13 } else { 12 }; let key = (g as u8, v >> shift & 3, v & ((1 << shift) - 1)); let d = data as usize / 4;
            if v >> rd & 1 == 1 { let e = b.st.tables.get(&key).cloned().unwrap_or(vec![0; words]); b.sw[d..d + words].copy_from_slice(&e) }
            else { let e = b.sw[d..d + words].to_vec(); b.st.tables.insert(key, e); }
            b.sw[r as usize / 4] = v & !(1 << exec);
        }
    }
}

/// Puts a learned unicast MAC into the hardware table. The slot is given, not hashed.
pub fn add_mac(b: &mut Bus, slot: u32, mac: [u8; 6], port: u32, vlan: u32) {
    let m = mac.iter().fold(0u64, |a, x| a << 8 | *x as u64);
    let w = vec![3 << 17 | port << 12, (m >> 20) as u32 & 0x0FFF_FFFF, (m as u32 & 0xF_FFFF) << 12 | vlan];
    let (ty, idx) = if slot < 0x2000 { (0, slot) } else { (1, slot - 0x2000) }; b.st.tables.insert((0, ty, idx), w);
}
