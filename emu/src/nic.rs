//! CPU-port packet DMA (0x9F00..0x9F58). Rings hold descriptor addresses: bit 0 = owned by hardware, bit 1 = last entry.
//! Descriptor (24 bytes): +0 buffer, +6 buffer size, +10 length including 4-byte CRC, +14.. tag; receive port = byte 15 bits 4:0.
use crate::bus::{Bus, RAM_BASE, RAM_SIZE};
use std::collections::VecDeque;

#[derive(Default)]
pub struct Nic { pub rx: VecDeque<(u32, Vec<u8>)>, pub tx: VecDeque<Vec<u8>>, pub rx_ok: u64, pub rx_drop: u64, pub tx_ok: u64, tx_cur: [u32; 2], pub sts: u32 }

fn ram(a: u32, n: usize) -> Option<std::ops::Range<usize>> { let o = (a & 0x1FFF_FFFF).checked_sub(RAM_BASE)? as usize; (o + n <= RAM_SIZE).then_some(o..o + n) }
fn rd(b: &Bus, a: u32) -> Option<u32> { ram(a, 4).map(|r| u32::from_be_bytes(b.ram[r].try_into().unwrap())) }
fn wr(b: &mut Bus, a: u32, v: u32) { if let Some(r) = ram(a, 4) { b.ram[r].copy_from_slice(&v.to_be_bytes()) } }

pub fn irq(b: &Bus) -> bool { b.nic.sts & b.sw[0x9F50 / 4] != 0 }
pub fn read(b: &Bus, r: u32) -> Option<u32> { (r == 0x9F54).then_some(b.nic.sts) }
pub fn write(b: &mut Bus, r: u32, v: u32) { match r {
    0x9F00..=0x9F1C => b.sw[(r + 0x20) as usize / 4] = v & 0x1FFF_FFFC,        // receive ring base resets its current pointer
    0x9F40 | 0x9F44 => { let q = (r as usize - 0x9F40) / 4; b.nic.tx_cur[q] = v & 0x1FFF_FFFC; b.sw[0x9F48 / 4 + q] = v & 0x1FFF_FFFC }
    0x9F54 => b.nic.sts &= !v,
    0x9F58 if v & 0xA == 0xA => { transmit(b); b.sw[r as usize / 4] = v & !2 }
    _ => {} } }

fn transmit(b: &mut Bus) { for q in 0..2 { for _ in 0..64 {
    let cur = b.nic.tx_cur[q]; let Some(e) = rd(b, cur) else { break }; if cur == 0 || e & 1 == 0 { break }
    let h = e & !3; let (buf, len) = (rd(b, h).unwrap_or(0), rd(b, h + 8).unwrap_or(0) & 0xFFFF);
    if let Some(r) = ram(buf, (len as usize).saturating_sub(4)) { if len > 4 { let f = b.ram[r].to_vec(); b.nic.tx.push_back(f); b.nic.tx_ok += 1 } }
    wr(b, cur, e & !1); b.nic.tx_cur[q] = if e & 2 != 0 { b.sw[0x9F40 / 4 + q] & 0x1FFF_FFFC } else { cur + 4 }; b.sw[0x9F48 / 4 + q] = b.nic.tx_cur[q]; b.nic.sts |= 1 << (16 + q);
} } }

/// Moves queued frames into receive queue 0. Frames wait here while the ring is full, as a real sender would retry.
pub fn receive(b: &mut Bus) {
    if b.sw[0x9F58 / 4] & 4 == 0 { b.nic.rx_drop += b.nic.rx.len() as u64; b.nic.rx.clear(); return }
    while !b.nic.rx.is_empty() {
        let cur = b.sw[0x9F20 / 4]; let Some(e) = rd(b, cur) else { return }; if e & 1 == 0 { return }
        let (port, mut f) = b.nic.rx.pop_front().unwrap(); if f.len() < 60 { f.resize(60, 0) } f.extend([0; 4]);
        let h = e & !3; let (buf, size) = (rd(b, h).unwrap_or(0), rd(b, h + 4).unwrap_or(0) & 0xFFFF);
        let Some(r) = ram(buf, f.len()).filter(|_| f.len() <= size as usize) else { b.nic.rx_drop += 1; continue };
        b.ram[r].copy_from_slice(&f); let off = rd(b, h + 8).unwrap_or(0) & 0xFFFF_0000; wr(b, h + 8, off | f.len() as u32); wr(b, h + 12, port & 31); wr(b, h + 16, 0); wr(b, h + 20, 0);
        wr(b, cur, e & !1); b.sw[0x9F20 / 4] = if e & 2 != 0 { b.sw[0x9F00 / 4] & 0x1FFF_FFFC } else { cur + 4 }; b.nic.sts |= 1 << 8; b.nic.rx_ok += 1;
    }
}
