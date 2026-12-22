ENTRY(api_gate)
EXTERN(trial_tick save_hook crash_entry compare_type compare_upload)
SECTIONS {
  . = 0xBFCDA100;
  .code : { *(.text.entry) *(.text*) *(.rodata*) }
  .bad : { *(.data*) *(.bss*) *(.sdata*) *(.sbss*) }
  ASSERT(SIZEOF(.bad) == 0, "writable data is not allowed")
  .got : { *(.got*) } /* linker default; build3.py proves the code never uses $gp and does not ship this */
  /DISCARD/ : { *(.comment) *(.reginfo) *(.MIPS.abiflags) *(.pdr) *(.eh_frame*) *(.note*) *(.gnu.attributes) }
}
