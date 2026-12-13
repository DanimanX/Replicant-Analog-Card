# Rev D 80 MHz SDRAM. The forwarded clock is a direct PLL output.
create_generated_clock -name sdram_forward -source [get_pins {u_pll|pll_i|cyclonev_pll|counter[1].output_counter|divclk}] -divide_by 1 [get_ports sdram_clk]
set writes [get_ports {sdram_a[*] sdram_ba[*] sdram_dq[*] sdram_cas_n sdram_ras_n sdram_cke sdram_we_n}]
set dq [get_ports {sdram_dq[*]}]
# ISSI -6 setup 1.5, hold 0.8 ns, allow 0.35 ns skew.
set_output_delay -clock sdram_forward -max 1.85 $writes
set_output_delay -clock sdram_forward -min -1.15 $writes
# U2 direct hold, U3 setup through U5 including 4.2 ns propagation.
set_output_delay -clock sdram_forward -max 6.05 [get_ports sdram_cs_n]
set_output_delay -clock sdram_forward -min -1.15 [get_ports sdram_cs_n]
# CL2 access 6 ns plus 0.70 ns PCB round trip, tOH 2.5 ns.
set_input_delay -clock sdram_forward -max 6.70 $dq
set_input_delay -clock sdram_forward -min 2.50 $dq
# rd_lat_sel=3: first returning word sampled by dq_r at command + CL + 2.
# Check hold against the following word, with no hold relaxation.
set_multicycle_path -setup -end 2 -from $dq
