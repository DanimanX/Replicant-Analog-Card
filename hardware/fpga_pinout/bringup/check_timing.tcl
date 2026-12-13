# Run with quartus_sta -t from the fitted cart_fpga directory.
project_open cart_deadorpocket -revision cart_deadorpocket
create_timing_netlist
read_sdc
set failed 0
set csv [open sdram_timing.csv w]
puts $csv "corner,check,interface,slack_ns"
foreach_in_collection op [get_available_operating_conditions] {
    set_operating_conditions $op
    update_timing_netlist
    set corner [get_operating_conditions_info $op -display_name]
    foreach check {setup hold} {
        foreach {label side ports} {
            read -from {sdram_dq[*]}
            write -to {sdram_dq[*]}
            address -to {sdram_a[*] sdram_ba[*]}
            control -to {sdram_cke sdram_we_n sdram_ras_n sdram_cas_n}
            select -to {sdram_cs_n}
        } {
            set paths [get_timing_paths -$check $side [get_ports $ports] -npaths 1]
            if {[get_collection_size $paths] != 1} {
                error "Missing $label $check path for $corner"
            }
            foreach_in_collection p $paths {
                set slack [get_path_info $p -slack]
                puts $csv "\"$corner\",$check,$label,$slack"
                if {$slack < 0} {set failed 1}
            }
        }
    }
}
close $csv
delete_timing_netlist
project_close
if {$failed} {error "Negative SDRAM slack. Inspect sdram_timing.csv."}
