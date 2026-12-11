`include "timing_params.vh"

// Same-beat collision ruling (当拍重合口径).
//
// A mid-frame clear pulse can land on a single beat that is inside the active
// window. Two run conventions adjudicate that one coincident beat differently:
//   kill_mode = 1 (当拍掐灭): the coincident beat's valid marker is forced
//               invalid, so the coordinate ruler excludes it from the set
//               (cardinality drops by exactly one);
//   kill_mode = 0 (当拍仍有效): the beat keeps the normal in-window valid
//               marker and is counted (cardinality unchanged).
//
// The pulse itself is always a single occurrence; this gate only rules the
// delivered valid marker. Pulses landing in blanking never assert collide
// because de_raw is low there, so the blanking control is identical under
// both conventions. Pure combinational logic: no state, no latches.
module collision_gate (
    input  wire de_raw,     // active-window grid verdict for the current beat
    input  wire clear,      // one-cycle clear pulse aligned to this beat
    input  wire kill_mode,  // policy: 1 = extinguish the coincident beat
    output wire de_out,     // delivered valid marker (feeds the coordinate ruler)
    output wire collide,    // fact: clear pulse coincided with an active beat
    output wire killed      // diagnostic: this beat was ruled out by kill policy
);
    assign collide = de_raw & clear;
    assign killed  = collide & kill_mode;
    assign de_out  = de_raw & ~killed;
endmodule
