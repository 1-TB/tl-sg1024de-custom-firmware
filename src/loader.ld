ENTRY(loader)
SECTIONS {
  . = 0xBF010000;
  .code : { *(.text.entry) *(.text*) *(.rodata*) }
  .bad : { *(.data*) *(.bss*) *(.sdata*) *(.sbss*) }
  ASSERT(SIZEOF(.bad) == 0, "writable data is not allowed")
  .got : { *(.got*) }
  /DISCARD/ : { *(.comment) *(.reginfo) *(.MIPS.abiflags) *(.pdr) *(.eh_frame*) *(.note*) *(.gnu.attributes) }
}
