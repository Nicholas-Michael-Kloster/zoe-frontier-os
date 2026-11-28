// ============================================================================
// ZOE FOLDING WORKSTATION V2 — ASSEMBLY C: 3-STAGE TELESCOPING MAST & BASE NEST
// Parametric OpenSCAD Source (V0 Benchtop Mechanical Proof Coupon)
// Author: Nicholas Michael Kloster · Creative Intelligence Frontier
//
// Demonstrates the 3-stage nested anti-rotation telescoping column collapsing
// flush into the 22 mm weighted battery-in-base nest cavity.
// ============================================================================

$fn = 72;

base_w         = 140.0;
base_d         = 100.0;
base_h         = 16.0;
nest_slot_w    = 40.0;
nest_slot_l    = 86.0;
stage1_od      = 34.0;
stage2_od      = 27.0;
stage3_od      = 20.0;
stage_h        = 75.0;
wall           = 2.6;
clearance      = 0.40;

module telescoping_tube(od, h, w) {
    difference() {
        // Anti-rotation D-flat outer profile
        intersection() {
            cylinder(d = od, h = h);
            translate([-od, -od / 2 + 1.2, -1]) cube([2 * od, od - 2.4, h + 2]);
        }
        // Hollow bore
        translate([0, 0, -1]) cylinder(d = od - 2 * w, h = h + 2);
        // Spring ball-detent pin holes (top & bottom lock stops)
        for (zh = [10, h - 10]) {
            translate([0, 0, zh]) rotate([0, 90, 0]) cylinder(d = 3.5, h = od + 2, center = true);
        }
    }
}

module weighted_base_nest() {
    difference() {
        // Low-profile weighted battery base plate
        minkowski() {
            cube([base_w - 10, base_d - 10, base_h - 1], center = true);
            cylinder(r = 5, h = 1);
        }
        // Recessed flush-nest channel for collapsed 3-stage mast
        translate([0, 0, 2.0])
            cube([nest_slot_w, nest_slot_l, base_h], center = true);
        // Twin battery counterweight pocket bays left & right of mast channel
        for (s = [-1, 1]) {
            translate([s * 44, 0, 2.5])
                cube([38, 76, base_h], center = true);
        }
        // Mast hinge pivot pin bore across the rear of the nest channel
        translate([0, -nest_slot_l / 2 + 8, 0])
            rotate([0, 90, 0]) cylinder(d = 5.2, h = nest_slot_w + 16, center = true);
    }
}

// Benchtop V0 print layout: Base + all 3 nested mast stages side-by-side
translate([0, 0, base_h / 2]) weighted_base_nest();
translate([-42, 82, 0]) telescoping_tube(stage1_od, stage_h, wall);
translate([0, 82, 0])   telescoping_tube(stage2_od - clearance, stage_h, wall);
translate([38, 82, 0])  telescoping_tube(stage3_od - clearance, stage_h, wall);
