# Set GRID_ODB and GRID_OUT, then run: openroad -exit extract_congestion.tcl
# Raw global-route gcell usage/capacity; units are grid resources, not DRCs.
if {![info exists ::env(GRID_ODB)] || ![info exists ::env(GRID_OUT)]} {
  error "set GRID_ODB and GRID_OUT"
}
read_db $::env(GRID_ODB)
set block [ord::get_db_block]
set grid [$block getGCellGrid]
set xs [$grid getGridX]
set ys [$grid getGridY]
set f [open $::env(GRID_OUT) w]
puts $f "layer,x_um,y_um,usage,capacity"
foreach layer [[ord::get_db_tech] getLayers] {
  set name [$layer getName]
  if {$name ni {Metal2 Metal3 Metal4}} continue
  for {set x 0} {$x < [llength $xs]} {incr x} {
    for {set y 0} {$y < [llength $ys]} {incr y} {
      set usage [$grid getUsage $layer $x $y]
      set cap [$grid getCapacity $layer $x $y]
      if {$usage > $cap && $usage > 0} {
        puts $f "$name,[expr {[lindex $xs $x]/1000.0}],[expr {[lindex $ys $y]/1000.0}],$usage,$cap"
      }
    }
  }
}
close $f
exit
