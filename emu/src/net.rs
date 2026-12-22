//! Links the emulated CPU port to passt over its stream socket: 4-byte big-endian length, then an Ethernet frame.
use std::io::{ErrorKind, Read, Write}; use std::os::unix::net::UnixStream;
pub struct Net { s: UnixStream, buf: Vec<u8>, alias: Option<([u8; 4], [u8; 4])> }
/// Replaces an IPv4 address (at byte 26 source, 30 destination) and corrects the checksums. Returns None if it is not there.
fn swap(f: &[u8], at: usize, from: &[u8; 4], to: &[u8; 4]) -> Option<Vec<u8>> {
    if f.len() < 34 || f[12] != 8 || f[13] != 0 || &f[at..at + 4] != from { return None }
    let mut v = f.to_vec(); v[at..at + 4].copy_from_slice(to); let l4 = 14 + 4 * (f[14] & 15) as usize;
    for c in [Some(24), match f[23] { 6 => Some(l4 + 16), 17 => Some(l4 + 6), _ => None }].into_iter().flatten() {
        if c + 2 > v.len() { continue } let mut x = !u16::from_be_bytes([v[c], v[c + 1]]) as u32;
        for i in [0, 2] { x += !u16::from_be_bytes([from[i], from[i + 1]]) as u32 + u16::from_be_bytes([to[i], to[i + 1]]) as u32 }
        while x > 0xffff { x = (x & 0xffff) + (x >> 16) } v[c..c + 2].copy_from_slice(&(!(x as u16)).to_be_bytes());
    }
    Some(v)
}
impl Net {
    pub fn connect(path: &str) -> std::io::Result<Self> { let s = UnixStream::connect(path)?; s.set_nonblocking(true)?; 
        // EMU_ALIAS=DHCP address,second address: passt only knows the first; the switch is reachable at whichever it uses
        let ip = |t: &str| -> [u8; 4] { t.split('.').map(|x| x.parse().unwrap()).collect::<Vec<u8>>().try_into().unwrap() };
        let alias = std::env::var("EMU_ALIAS").ok().map(|a| { let (x, y) = a.split_once(',').unwrap(); (ip(x), ip(y)) }); Ok(Net { s, buf: vec![], alias }) }
    pub fn recv(&mut self, out: &mut dyn FnMut(Vec<u8>)) -> bool {
        let mut t = [0u8; 65536];
        loop { match self.s.read(&mut t) { Ok(0) => return false, Ok(n) => self.buf.extend(&t[..n]), Err(e) if e.kind() == ErrorKind::WouldBlock => break, Err(_) => return false } }
        while self.buf.len() >= 4 { let n = u32::from_be_bytes(self.buf[..4].try_into().unwrap()) as usize; if self.buf.len() < 4 + n { break } let f = self.buf[4..4 + n].to_vec(); if let Some(g) = self.alias.and_then(|(a, b)| swap(&f, 30, &a, &b)) { out(g) } out(f); self.buf.drain(..4 + n); }
        true
    }
    pub fn send(&mut self, f: &[u8]) -> bool {
        let g = self.alias.and_then(|(a, b)| swap(f, 26, &b, &a)); let f = g.as_deref().unwrap_or(f);
        let mut m = (f.len() as u32).to_be_bytes().to_vec(); m.extend(f); let mut o = 0;
        while o < m.len() { match self.s.write(&m[o..]) { Ok(n) => o += n, Err(e) if e.kind() == ErrorKind::WouldBlock => std::thread::sleep(std::time::Duration::from_micros(50)), Err(_) => return false } }
        true
    }
}
