`timescale 1ns/1ps
`include "timing_params.vh"

// tb_collision: 当拍重合口径的硬件对拍探针。
//
// 同一份“清场脉冲落在有效窗内部某一拍”的样本（固定重合于 pix(5,3)，
// 即 h_count=12/v_count=7），由 plusarg 选择口径：
//   +COLLISION_KILL=1  -> 当拍掐灭：重合拍 de 被裁定门置无效，基数 127
//   +COLLISION_KILL=0  -> 当拍仍有效：重合拍保持有效，基数 128
// 同一仿真内并行跑“脉冲落在 h_wrap 前肩消隐区（h=24,v=7）”的对照样本，
// 两种口径下其有效集合都必须是 128，脉冲都只发生一次。
//
// 观测采用与 tb_pixel_xy 相同的 posedge 后即时采样约定，逐拍枚举复位后整帧
// H_TOTAL*V_TOTAL=325 个节拍（第 k 次采样对应节拍序号 k-1），因此每个目标拍
// 在窗口内恰好出现一次。行场计数是否回原点属于另一分叉（rst_wipe/rst_hold），
// 本探针只用干净复位，不引入 mid_fire 对波束的异步清零，避免与当拍裁定混淆。
module tb_collision;
    reg clk = 1'b0;
    always #5 clk = ~clk;

    reg rst_n;
    integer kill_mode;
    integer pol_rc;
    reg [255:0] pol_arg;

    localparam integer FRAME_BEATS = `H_TOTAL * `V_TOTAL;       // 25*13 = 325
    localparam integer ACTIVE_BEATS = `H_ACTIVE_W * `V_ACTIVE_W; // 16*8 = 128
    localparam integer CX = `COLLISION_PIX_X;                   // 5
    localparam integer CY = `COLLISION_PIX_Y;                   // 3
    localparam integer CH = `H_SYNC_W + `H_BACK_W + CX;         // 12
    localparam integer CV = `V_SYNC_W + `V_BACK_W + CY;         // 7
    localparam integer BH = `H_TOTAL - 1;                        // 24 (h_wrap)
    localparam integer BV = CV;                                  // 7

    // ---------------- 窗内重合样本：真实波束 + 有效窗格 + 裁定门 ----------------
    wire [`X_W:0] h_in;
    wire [`Y_W:0] v_in;
    wire hwrap_in, vwrap_in, hsn_in, vsn_in;
    h_beam u_hin (
        .clk(clk), .rst_n(rst_n), .h_count(h_in), .h_wrap(hwrap_in), .hsync_n(hsn_in)
    );
    v_beam u_vin (
        .clk(clk), .rst_n(rst_n), .h_wrap(hwrap_in), .v_count(v_in),
        .v_wrap(vwrap_in), .vsync_n(vsn_in)
    );

    wire de_raw_in;
    wire [`X_W-1:0] px_raw_in;
    wire [`Y_W-1:0] py_raw_in;
    active_window u_awin (
        .h_count(h_in), .v_count(v_in), .de(de_raw_in),
        .pix_x(px_raw_in), .pix_y(py_raw_in)
    );

    // 与目标拍严格对齐的单拍清场选通（由波束计数译码，整帧唯一一次为高）。
    wire clear_in = (h_in == CH[`X_W:0]) && (v_in == CV[`Y_W:0]);

    wire de_out_in, collide_in, killed_in;
    collision_gate u_cgin (
        .de_raw(de_raw_in), .clear(clear_in), .kill_mode(kill_mode[0]),
        .de_out(de_out_in), .collide(collide_in), .killed(killed_in)
    );

    // ---------------- 消隐对照样本：同构链路，脉冲在 h_wrap ----------------
    wire [`X_W:0] h_bl;
    wire [`Y_W:0] v_bl;
    wire hwrap_bl, vwrap_bl, hsn_bl, vsn_bl;
    h_beam u_hbl (
        .clk(clk), .rst_n(rst_n), .h_count(h_bl), .h_wrap(hwrap_bl), .hsync_n(hsn_bl)
    );
    v_beam u_vbl (
        .clk(clk), .rst_n(rst_n), .h_wrap(hwrap_bl), .v_count(v_bl),
        .v_wrap(vwrap_bl), .vsync_n(vsn_bl)
    );

    wire de_raw_bl;
    wire [`X_W-1:0] px_raw_bl;
    wire [`Y_W-1:0] py_raw_bl;
    active_window u_awbl (
        .h_count(h_bl), .v_count(v_bl), .de(de_raw_bl),
        .pix_x(px_raw_bl), .pix_y(py_raw_bl)
    );

    wire clear_bl = (h_bl == BH[`X_W:0]) && (v_bl == BV[`Y_W:0]);

    wire de_out_bl, collide_bl, killed_bl;
    collision_gate u_cgbl (
        .de_raw(de_raw_bl), .clear(clear_bl), .kill_mode(kill_mode[0]),
        .de_out(de_out_bl), .collide(collide_bl), .killed(killed_bl)
    );

    // ---------------- 逐拍监测与坐标校尺计数 ----------------
    integer k;
    integer raw_in, deliv_in, pulse_in, ruler_in;
    integer raw_bl, deliv_bl, pulse_bl, ruler_bl;
    integer beat_raw_in, beat_out_in, beat_kill_in, beat_px_in, beat_py_in;
    integer beat_raw_bl, beat_out_bl, beat_kill_bl;
    integer fail;
    integer expect_in;

    initial begin
        fail = 0;
        kill_mode = 1; // 缺省与 Python 侧 DEFAULT_POLICY=kill 一致
        pol_arg = 0;
        pol_rc = $value$plusargs("COLLISION_KILL=%d", kill_mode);
        pol_rc = $value$plusargs("COLLISION_POLICY=%s", pol_arg);
        if (kill_mode != 0 && kill_mode != 1) kill_mode = 1;
        expect_in = kill_mode ? (ACTIVE_BEATS - 1) : ACTIVE_BEATS;

        raw_in = 0; deliv_in = 0; pulse_in = 0; ruler_in = 0;
        raw_bl = 0; deliv_bl = 0; pulse_bl = 0; ruler_bl = 0;
        beat_raw_in = -1; beat_out_in = -1; beat_kill_in = -1;
        beat_px_in = -1; beat_py_in = -1;
        beat_raw_bl = -1; beat_out_bl = -1; beat_kill_bl = -1;

        rst_n = 1'b0;
        repeat (4) @(posedge clk);
        rst_n = 1'b1;

        for (k = 0; k < FRAME_BEATS; k = k + 1) begin
            @(posedge clk);
            // 窗内样本
            if (de_raw_in) raw_in = raw_in + 1;
            if (de_out_in) begin
                deliv_in = deliv_in + 1;
                ruler_in = ruler_in + 1; // 坐标校尺只登记交付有效拍
            end
            if (clear_in) pulse_in = pulse_in + 1;
            if (clear_in) begin
                beat_raw_in = de_raw_in ? 1 : 0;
                beat_out_in = de_out_in ? 1 : 0;
                beat_kill_in = killed_in ? 1 : 0;
                beat_px_in = px_raw_in;
                beat_py_in = py_raw_in;
            end
            // 消隐对照样本
            if (de_raw_bl) raw_bl = raw_bl + 1;
            if (de_out_bl) begin
                deliv_bl = deliv_bl + 1;
                ruler_bl = ruler_bl + 1;
            end
            if (clear_bl) pulse_bl = pulse_bl + 1;
            if (clear_bl) begin
                beat_raw_bl = de_raw_bl ? 1 : 0;
                beat_out_bl = de_out_bl ? 1 : 0;
                beat_kill_bl = killed_bl ? 1 : 0;
            end
        end

        $display("COLLISION_BEAT case=inwin h=%0d v=%0d pix_x=%0d pix_y=%0d raw_de=%0d delivered_de=%0d killed=%0d",
                  CH, CV, beat_px_in, beat_py_in, beat_raw_in, beat_out_in, beat_kill_in);
        $display("COLLISION_BEAT case=blank h=%0d v=%0d raw_de=%0d delivered_de=%0d killed=%0d",
                  BH, BV, beat_raw_bl, beat_out_bl, beat_kill_bl);
        $display("COLLISION_CASE case=inwin policy=%0s kill_mode=%0d pulses=%0d raw_active=%0d delivered=%0d ruler=%0d expect=%0d",
                 pol_arg, kill_mode, pulse_in, raw_in, deliv_in, ruler_in, expect_in);
        $display("COLLISION_CASE case=blank policy=%0s kill_mode=%0d pulses=%0d raw_active=%0d delivered=%0d ruler=%0d expect=%0d",
                 pol_arg, kill_mode, pulse_bl, raw_bl, deliv_bl, ruler_bl, ACTIVE_BEATS);
        $display("COLLISION_SUMMARY policy=%0s kill_mode=%0d inwin_count=%0d blank_count=%0d pulse_count=%0d agreement=%0d",
                 pol_arg, kill_mode, deliv_in, deliv_bl, pulse_in,
                 ((deliv_in == expect_in) && (deliv_bl == ACTIVE_BEATS) &&
                  (pulse_in == 1) && (pulse_bl == 1) && (raw_in == ACTIVE_BEATS) &&
                  (raw_bl == ACTIVE_BEATS) && (ruler_in == deliv_in) &&
                  (ruler_bl == deliv_bl)) ? 1 : 0);

        // ---- 断言：与所选口径严格一致，且对照样本两口径同值 ----
        if (raw_in != ACTIVE_BEATS) begin
            $display("COLLISION_FAIL inwin raw_active=%0d expect=%0d", raw_in, ACTIVE_BEATS);
            fail = 1;
        end
        if (raw_bl != ACTIVE_BEATS) begin
            $display("COLLISION_FAIL blank raw_active=%0d expect=%0d", raw_bl, ACTIVE_BEATS);
            fail = 1;
        end
        if (pulse_in != 1 || pulse_bl != 1) begin
            $display("COLLISION_FAIL pulse counts in=%0d blank=%0d", pulse_in, pulse_bl);
            fail = 1;
        end
        if (deliv_in != expect_in || ruler_in != deliv_in) begin
            $display("COLLISION_FAIL inwin delivered=%0d ruler=%0d expect=%0d", deliv_in, ruler_in, expect_in);
            fail = 1;
        end
        if (deliv_bl != ACTIVE_BEATS || ruler_bl != deliv_bl) begin
            $display("COLLISION_FAIL blank delivered=%0d ruler=%0d expect=%0d", deliv_bl, ruler_bl, ACTIVE_BEATS);
            fail = 1;
        end
        // 重合拍当拍电平必须贴合口径：kill 时当场被掐灭，keep 时仍有效。
        if (kill_mode == 1) begin
            if (!(beat_raw_in == 1 && beat_out_in == 0 && beat_kill_in == 1)) begin
                $display("COLLISION_FAIL kill beat ruling raw=%0d out=%0d killed=%0d",
                         beat_raw_in, beat_out_in, beat_kill_in);
                fail = 1;
            end
        end else begin
            if (!(beat_raw_in == 1 && beat_out_in == 1 && beat_kill_in == 0)) begin
                $display("COLLISION_FAIL keep beat ruling raw=%0d out=%0d killed=%0d",
                         beat_raw_in, beat_out_in, beat_kill_in);
                fail = 1;
            end
        end
        // 消隐对照拍本身不在有效窗：任何口径下都不产生有效标记。
        if (!(beat_raw_bl == 0 && beat_out_bl == 0)) begin
            $display("COLLISION_FAIL blank beat must stay invalid raw=%0d out=%0d",
                     beat_raw_bl, beat_out_bl);
            fail = 1;
        end
        if (fail) begin
            $display("COLLISION_FAIL policy=%0s kill_mode=%0d", pol_arg, kill_mode);
            $finish;
        end
        $display("COLLISION_PASS policy=%0s kill_mode=%0d inwin=%0d blank=%0d pulses=1",
                 pol_arg, kill_mode, deliv_in, deliv_bl);
        $finish;
    end
endmodule
