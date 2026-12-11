// Compact scan timing (sim-friendly; not a display driver product).
`ifndef SCANORD_TIMING_PARAMS_VH
`define SCANORD_TIMING_PARAMS_VH

`define H_SYNC_W   4
`define H_BACK_W   3
`define H_ACTIVE_W 16
`define H_FRONT_W  2
`define H_TOTAL    (`H_SYNC_W + `H_BACK_W + `H_ACTIVE_W + `H_FRONT_W)

`define V_SYNC_W   2
`define V_BACK_W   2
`define V_ACTIVE_W 8
`define V_FRONT_W  1
`define V_TOTAL    (`V_SYNC_W + `V_BACK_W + `V_ACTIVE_W + `V_FRONT_W)

`define X_W 5
`define Y_W 4

// 当拍重合样本的固定重合坐标（零基窗内坐标）：清场脉冲落在 pix(5,3) 这一拍。
// 对应总线计数 h = H_SYNC_W + H_BACK_W + 5 = 12，v = V_SYNC_W + V_BACK_W + 3 = 7。
`define COLLISION_PIX_X 5
`define COLLISION_PIX_Y 3

`endif
