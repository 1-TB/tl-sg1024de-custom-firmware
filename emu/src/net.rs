//! Links the emulated CPU port to passt over its stream socket: 4-byte big-endian length, then an Ethernet frame.
use std::io::{ErrorKind, Read, Write}; use std::os::unix::net::UnixStream;
pub struct Net { s: UnixStream, buf: Vec<u8> }
impl Net {
    pub fn connect(path: &str) -> std::io::Result<Self> { let s = UnixStream::connect(path)?; s.set_nonblocking(true)?; Ok(Net { s, buf: vec![] }) }
    pub fn recv(&mut self, out: &mut dyn FnMut(Vec<u8>)) -> bool {
        let mut t = [0u8; 65536];
        loop { match self.s.read(&mut t) { Ok(0) => return false, Ok(n) => self.buf.extend(&t[..n]), Err(e) if e.kind() == ErrorKind::WouldBlock => break, Err(_) => return false } }
        while self.buf.len() >= 4 { let n = u32::from_be_bytes(self.buf[..4].try_into().unwrap()) as usize; if self.buf.len() < 4 + n { break } out(self.buf[4..4 + n].to_vec()); self.buf.drain(..4 + n); }
        true
    }
    pub fn send(&mut self, f: &[u8]) -> bool {
        let mut m = (f.len() as u32).to_be_bytes().to_vec(); m.extend(f); let mut o = 0;
        while o < m.len() { match self.s.write(&m[o..]) { Ok(n) => o += n, Err(e) if e.kind() == ErrorKind::WouldBlock => std::thread::sleep(std::time::Duration::from_micros(50)), Err(_) => return false } }
        true
    }
}
