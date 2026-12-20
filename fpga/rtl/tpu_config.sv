// Written by make_grid.py. Don't edit: run the script again instead.
package tpu_config;
    localparam int ROWS      = 8;      // neurons worked on at once
    localparam int COLS      = 8;      // inputs read at once
    localparam int SHIFT     = 11;     // from training
    localparam int HIDDEN    = 32;
    localparam int GROUPS1   = 4;     // layer 1: groups of neurons
    localparam int STEPS1    = 98;     // layer 1: steps per group
    localparam int GROUPS2   = 2;
    localparam int STEPS2    = 4;
    localparam int SCORES    = GROUPS2 * ROWS;
    localparam int BIASES    = HIDDEN + SCORES;
    localparam int TESTS     = 100;
    localparam int WGT_DEPTH = 400;
    localparam int WGT_AW    = $clog2(WGT_DEPTH);
    localparam int IMG_AW    = $clog2(STEPS1);
    localparam int TEST_AW   = $clog2(TESTS * STEPS1);
    localparam int GROUP_W   = 6;
endpackage
