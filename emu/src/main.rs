mod bus; mod cpu; mod flash; mod net; mod nic; mod switch;
use std::io::Write;
/// The switch's own MAC address, from the settings area.
fn mac(flash: &[u8]) -> Option<&[u8]> { flash.get(0x1F_C000..0x1F_C006) }
fn main() {
    let a: Vec<String> = std::env::args().collect();
    let opt = |n: &str| a.iter().position(|x| x == n).and_then(|i| a.get(i + 1)).cloned();
    let num = |n: &str, d: u64| opt(n).map_or(d, |v| v.parse().expect("number"));
    let img = std::fs::read(opt("--flash").expect("--flash FILE")).expect("read flash image");
    let max = num("--minsn", 200) * 1_000_000;
    let mut bus = bus::Bus::new(img); let mut cpu = cpu::Cpu::new();
    bus.trace = a.iter().any(|x| x == "--trace");
    // Addresses whose call returns at once with a fixed value: --stub ADDR=VALUE (hex)
    let stubs: Vec<(u32, u32)> = a.windows(2).filter(|w| w[0] == "--stub").map(|w| { let (x, y) = w[1].split_once('=').unwrap(); (u32::from_str_radix(x, 16).unwrap(), u32::from_str_radix(y, 16).unwrap()) }).collect();
    let watch: Vec<u32> = a.windows(2).filter(|w| w[0] == "--watch").map(|w| u32::from_str_radix(&w[1], 16).unwrap()).collect();
    // --profile ADDR: instructions spent in every call of ADDR, and the busiest 256-byte blocks
    let prof = opt("--profile").map(|x| u32::from_str_radix(&x, 16).unwrap()); let mut span: Option<(u32, u64, std::collections::HashMap<u32, u64>)> = None;
    let mut link = opt("--net").map(|p| net::Net::connect(&p).expect("connect to passt")); let realtime = link.is_some(); let verbose = a.iter().any(|x| x == "--log-packets");
    // --mac SLOT,MAC,HWPORT,VLAN puts an entry into the forwarding table after every reset
    let macs: Vec<(u32, [u8; 6], u32, u32)> = a.windows(2).filter(|w| w[0] == "--mac").map(|w| { let f: Vec<&str> = w[1].split(',').collect(); let m: Vec<u8> = f[1].split(':').map(|x| u8::from_str_radix(x, 16).unwrap()).collect(); (f[0].parse().unwrap(), m.try_into().unwrap(), f[2].parse().unwrap(), f[3].parse().unwrap()) }).collect();
    let inject = |b: &mut bus::Bus| for m in &macs { switch::add_mac(b, m.0, m.1, m.2, m.3) }; inject(&mut bus);
    // --link HEXMASK: hardware ports with a cable; they also get steadily rising byte and packet counters
    let links = opt("--link").map(|x| u32::from_str_radix(&x, 16).unwrap()); if let Some(l) = links { bus.st.link = l }
    // --cut N: power cut after N flash operations; --tear: the last one is only half done. --until ADDR: stop when the CPU gets there.
    let until = opt("--until").map(|x| u32::from_str_radix(&x, 16).unwrap());
    if a.iter().any(|x| x == "--tear") { bus.flash.tear = num("--cut", 0) }
    // --log-ops FILE: every flash operation as opcode, length (2 bytes), address (4 bytes), data
    bus.flash.keep = opt("--log-ops").is_some();
    let mut cut = num("--cut", 0); let mut resets = 1;
    let opt_reset = !a.iter().any(|x| x == "--allow-reset"); let mut last_pc = 0u32; let mut hist_pc = [(0u32, 0u32); 24]; let mut hp = 0usize;
    let t0 = std::time::Instant::now(); let mut out = std::io::stdout();
    let mut hist = std::collections::HashMap::<u32, u64>::new();
    while cpu.insns < max && cpu.fault.is_none() {
        let before = cpu.count();
        for _ in 0..64 {
            if !stubs.is_empty() || !watch.is_empty() { let pc = cpu.pc;
                if watch.contains(&pc) { eprintln!("[watch {pc:08x} a0={:08x} a1={:08x} a2={:08x} a3={:08x} ra={:08x} t={}us]", cpu.r[4], cpu.r[5], cpu.r[6], cpu.r[7], cpu.r[31], cpu.insns / bus::INSN_PER_US) }
                if let Some(s) = stubs.iter().find(|s| s.0 == pc) { cpu.r[2] = s.1; cpu.pc = cpu.r[31]; cpu.next = cpu.pc.wrapping_add(4); } }
            if cpu.pc == 0xBFC0_0000 && last_pc != 0 && opt_reset { cpu.fault = Some(format!("restarted from {last_pc:08x}")); break }
            if prof.is_some() {
                if span.is_none() && prof == Some(cpu.pc) { span = Some((cpu.r[31], cpu.insns, Default::default())) }
                if let Some((ra, from, h)) = &mut span { if cpu.pc == *ra {
                        let mut v: Vec<_> = h.iter().collect(); v.sort_by_key(|x| std::cmp::Reverse(x.1));
                        eprintln!("[profile {} instructions: {}]", cpu.insns - *from, v.iter().take(12).map(|(a, n)| format!("{a:08x}:{n}")).collect::<Vec<_>>().join(" ")); span = None
                    } else { *h.entry(cpu.pc & !0xFF).or_default() += 1 } } }
            if cpu.pc != last_pc.wrapping_add(4) { hist_pc[hp % 24] = (last_pc, cpu.pc); hp += 1 }
            if until == Some(cpu.pc) { cpu.fault = Some("reached".into()); break }
            if !bus.executable(cpu.pc) { cpu.fault = Some("executing unmapped memory".into()); break }
            if cpu.pc == 0xBFC2_E9A4 && resets == 1 { bus.ram[0x1F800..0x20000].fill(0xA5) }       // firmware entry: the bootloader's stack is abandoned here
            last_pc = cpu.pc;
            cpu.step(&mut bus); if let Some((a, w)) = bus.bad.take() { cpu.bad_access(a, w, last_pc) } if cpu.fault.is_some() { break }
        }
        if let Some(n) = &mut link { if cpu.insns % 6400 < 64 {
            let up = n.recv(&mut |f| { let to_us = f[0] & 1 == 1 || Some(&f[..6]) == mac(&bus.flash.data); if verbose { eprintln!("rx {} {:02x?}", f.len(), &f[..f.len().min(42)]) } if to_us && bus.nic.rx.len() < 64 { bus.nic.rx.push_back((0, f)) } });
            if !up { cpu.fault = Some("network link closed".into()) } } }
        nic::receive(&mut bus);
        while let Some(mut f) = bus.nic.tx.pop_front() {
            if f.len() > 16 && f[12..14] == [0x81, 0x00] { f.drain(12..16); if f.len() < 60 { f.resize(60, 0) } }      // the host is on an untagged port
            if verbose { eprintln!("tx {} {:02x?}", f.len(), &f[..f.len().min(42)]) } if let Some(n) = &mut link { n.send(&f); } }
        if realtime && cpu.insns % (bus::INSN_PER_US * 1000) < 64 { let due = std::time::Duration::from_micros(cpu.insns / bus::INSN_PER_US); if let Some(d) = due.checked_sub(t0.elapsed()) { if d.as_micros() > 500 { std::thread::sleep(d) } } }
        if cut > 0 && bus.flash.ops() >= cut { cut = 0; bus.ram.fill(0); eprintln!("[power cut after {} flash operations]", bus.flash.ops()); bus.reset = true }
        if bus.reset { eprintln!("[reset {} at {} ms, {} flash operations]", resets, cpu.insns / bus::INSN_PER_US / 1000, bus.flash.ops()); resets += 1; if resets > 20 { cpu.fault = Some("reset loop".into()); break }
            let mut n = bus::Bus::new(std::mem::take(&mut bus.flash.data)); (n.flash.erases, n.flash.programs, n.trace, n.now) = (bus.flash.erases, bus.flash.programs, bus.trace, bus.now); n.flash.log = std::mem::take(&mut bus.flash.log); n.flash.keep = bus.flash.keep; n.uart = std::mem::take(&mut bus.uart); n.ram = std::mem::take(&mut bus.ram);   /* a chip reset keeps RAM, a power cut cleared it above */ bus = n; inject(&mut bus); if let Some(l) = links { bus.st.link = l }
            let i = cpu.insns; cpu = cpu::Cpu::new(); cpu.insns = i; last_pc = 0; continue }
        cpu.check_compare(before); bus.tick(cpu.insns); let l = bus.irq_lines(); cpu.poll_irq(l);
        if cpu.insns % 20_000_000 < 64 { if let Some((r, st)) = bus.stats.iter_mut().filter(|(r, _)| **r >> 16 != 0x1800).max_by_key(|x| x.1.r - x.1.seen) {
            if st.r - st.seen > 1_000_000 { cpu.fault = Some(format!("spinning on register {r:08x}")) } }
            for st in bus.stats.values_mut() { st.seen = st.r } }
        if cpu.insns % 1_000_000 < 64 { if let Some(l) = links { for p in (0..28usize).filter(|p| l >> p & 1 == 1) { let m = 0x480 + p * 64;       // every 10 ms
            for (lo, add) in [(1, 9_000 * (p as u32 + 1)), (3, 2_000 * (p as u32 + 1))] { let (v, c) = bus.sw[m + lo].overflowing_add(add); bus.sw[m + lo] = v; bus.sw[m + lo - 1] += c as u32 }
            bus.sw[m + 5] += 12; bus.sw[m + 8] += 5 } } }
        if cpu.insns % 4096 < 64 { *hist.entry(cpu.pc & !0xF).or_default() += 1 }
        if !bus.uart.is_empty() { out.write_all(&bus.uart).unwrap(); out.flush().unwrap(); bus.uart.clear() }
    }
    let dt = t0.elapsed().as_secs_f64();
    eprintln!("\n--- stopped: {} at pc={:08x} ra={:08x} sp={:08x} status={:08x} cause={:08x} epc={:08x}; {}M insns, {:.0} MIPS", cpu.fault.as_deref().unwrap_or("limit reached"), cpu.pc, cpu.r[31], cpu.r[29], cpu.status, cpu.cause, cpu.epc, cpu.insns / 1_000_000, cpu.insns as f64 / dt / 1e6);
    if cpu.fault.is_some() { eprintln!("jumps: {}", (0..24).map(|i| hist_pc[(hp + i) % 24]).map(|(a, b)| format!("{a:08x}>{b:08x}")).collect::<Vec<_>>().join(" ")) }
    let mut h: Vec<_> = hist.into_iter().collect(); h.sort_by_key(|x| std::cmp::Reverse(x.1));
    eprintln!("hot: {}", h.iter().take(8).map(|(p, n)| format!("{p:08x}:{n}")).collect::<Vec<_>>().join(" "));
    let mut s: Vec<_> = bus.stats.iter().collect(); s.sort_by_key(|x| std::cmp::Reverse(x.1.r));
    eprintln!("most-read registers:"); for (r, st) in s.iter().take(14) { eprintln!("  {r:08x} r={} w={} last={:08x} pc={:08x}", st.r, st.w, st.last, st.pc) }
    eprintln!("unmapped ({}):", bus.unmapped.len()); for (r, st) in bus.unmapped.iter().take(10) { eprintln!("  {r:08x} r={} w={} pc={:08x}", st.r, st.w, st.pc) }
    let mut p: Vec<_> = bus.st.phy_log.iter().collect(); p.sort_by_key(|x| std::cmp::Reverse(x.1)); eprintln!("phy reads (page,reg): {}", p.iter().take(14).map(|((a, b), n)| format!("{a:x}/{b}:{n}")).collect::<Vec<_>>().join(" "));
    eprintln!("packets: {} received, {} dropped, {} sent", bus.nic.rx_ok, bus.nic.rx_drop, bus.nic.tx_ok);
    let low = (0x1DF30..0x1F800).find(|&i| bus.ram[i] != 0xA5).unwrap_or(0x1F800); let above: Vec<_> = (0x1F800..0x20000).filter(|&i| bus.ram[i] != 0xA5).collect();
    eprintln!("stack: {} of 6352 bytes used; above the stack: {} bytes touched by the firmware {:x?}..{:x?}", 0x1F800 - low, above.len(), above.first(), above.last());
    eprintln!("tables: {} entries", bus.st.tables.len());
    eprintln!("flash: {} erases, {} programs, unknown commands {:02x?}", bus.flash.erases, bus.flash.programs, bus.flash.unknown);
    if let Some(f) = opt("--log-ops") { let mut v = vec![]; for (op, a, d) in &bus.flash.log { v.push(*op); v.extend((d.len() as u16).to_be_bytes()); v.extend(a.to_be_bytes()); v.extend(d) } std::fs::write(f, v).unwrap() }
    if let Some(f) = opt("--save-flash") { std::fs::write(f, &bus.flash.data).unwrap() }
}
