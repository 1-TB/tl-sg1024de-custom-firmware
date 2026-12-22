ENTRY(mac_table_page)
SECTIONS {
  . = 0xBFCD9100;
  .code : { *(.text.entry) *(.text*) *(.rodata*) }
  .bad : { *(.data*) *(.bss*) *(.sdata*) *(.sbss*) }
  ASSERT(SIZEOF(.bad) == 0, "writable data is not allowed")
  .got : { *(.got*) } /* linker default; build2.py proves the code never uses $gp and does not ship this */
  /DISCARD/ : { *(.comment) *(.reginfo) *(.MIPS.abiflags) *(.pdr) *(.eh_frame*) *(.note*) *(.gnu.attributes) }
}
