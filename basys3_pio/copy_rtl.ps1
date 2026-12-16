# copy_rtl.ps1: copy the chip's Verilog from WSL into rtl\ (Vivado cannot read WSL paths well).
# Run it again every time you change the RTL in ~/asic/PIO_architecture/src.
#   Right-click > Run with PowerShell, or in PowerShell:  .\copy_rtl.ps1

$src = "\\wsl.localhost\Ubuntu\home\hpomen\asic\PIO_architecture\src"
$dst = Join-Path $PSScriptRoot "rtl"
New-Item -ItemType Directory -Force $dst | Out-Null
foreach ($f in "tt_um_SiddMadeUp_pio.v", "spi_host.v", "prog_mem.v", "pio_sm.v", "pio_pins.v", "fifo.v") {
    Copy-Item (Join-Path $src $f) (Join-Path $dst $f) -Force
    Write-Host "copied $f"
}
