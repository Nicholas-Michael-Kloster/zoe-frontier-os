// ============================================================================
// ZOE FOLDING WORKSTATION V2 — PART 2B: ARMORED LEFT & RIGHT WING DOORS
// Parametric OpenSCAD Source (All dimensions in millimeters)
// Author: Nicholas Michael Kloster · Creative Intelligence Frontier
//
// Features:
//   - Symmetrical Left (side = -1) & Right (side = +1) armored clamshell doors
//     (83.0 x 126.0 x 11.4 mm at 1:2 benchtop scale; 1:1 ref 163.0 x 252.0 mm).
//   - Rigid SO(3) (det = +1) chirality in OPEN (0 deg, OLED facing -Z, +Y top):
//       * Left  (side = -1, x_cradle in [-167, -84]): hinge edge on +X (+41.5),
//         catch slot on -X (-36.9, +58.5). Folds ry=180 deg onto [-84, -1].
//       * Right (side = +1, x_cradle in [+84, +167]): hinge edge on -X (-41.5),
//         catch slot on +X (+36.9, +58.5). Folds ry=180 deg onto [+1, +84].
//   - 1.0 mm inner seam allowance per door (2.0 mm central split seam).
//   - Hinge edge recessed 7.8 mm (|x| >= 33.7 mm) across y in [-19.3, +19.3] (z = 0..7.0)
//     to clear 14.0 mm OD hinge barrel & M3 shank, feeding 10.0 x 3.2 mm flex slot.
//   - Hinge-edge M3 mounting tabs (z = 6.8..10.0 mm above barrel, d = 2.7 mm
//     self-tapping M3 pilot bores at x = +/-35.5 mm, y = +/-16.0 mm, 32.0 mm span
//     for 4x M3 x 6 mm DIN 7984 low-profile SHCS or ISO 7380 button-head
//     from Rotor stopping at z = +8.2 mm, zero -Z protrusion)
//     + 4.2 x 2.3 mm alignment magnet pocket at (x = +/-37.0 mm, y = +28.0 mm)
//     pairing with 07 bezel N52 pockets at (+/-79.5, +28.0, z = 0..2.3 mm).
//   - Top-seam Pen-Clicker twin-rod latch catch pocket (5.2 x 9.0 mm, z = 0..6.6 mm
//     open on inner face, centered at x = +/-36.9 mm -> x_cradle = +/-5.6 mm).
// ============================================================================

$fn = 48;

prototype_scale   = 0.5;
door_w            = (prototype_scale == 0.5) ? 83.0  : 163.0;
door_h            = (prototype_scale == 0.5) ? 126.0 : 252.0;
door_thick        = 11.4;
oled_w            = (prototype_scale == 0.5) ? 66.0  : 146.0;
oled_h            = (prototype_scale == 0.5) ? 94.0  : 196.0;
bezel_depth       = 3.2;

hinge_m3_span     = 32.0;   // y = +/-16.0 mm matching hinges 10/11 & cradle 07
hinge_m3_d        = 2.7;    // self-tapping M3 pilot for 4x M3 x 6 mm DIN 7984 / ISO 7380
align_mag_d       = 4.2;
align_mag_y       = 28.0;   // outside y in [-19.3, +19.3] hinge barrel bay
align_mag_depth   = 2.3;
flex_slot_w       = 10.0;
flex_slot_h       = 3.2;
catch_slot_w      = 5.2;
catch_slot_h      = 9.0;
catch_slot_depth  = 6.6;

// Set side = -1 for Left Wing Door, +1 for Right Wing Door, or 0 for both
side = -1;

module wing_door(s = -1) {
    // When OPEN (0 deg, OLED facing -Z, +Y top):
    //   Left  (s = -1): hinge edge = +41.5, seam edge = -41.5
    //   Right (s = +1): hinge edge = -41.5, seam edge = +41.5
    hinge_x = -s * (door_w / 2);
    seam_x  =  s * (door_w / 2);

    difference() {
        union() {
            // 1. Inner OLED bezel frame (z = 0..3.2 mm)
            linear_extrude(height = bezel_depth)
                difference() {
                    square([door_w, door_h], center = true);
                    square([oled_w, oled_h], center = true);
                }

            // 2. Structural core armor backing plate (z = 2.9..7.0 mm)
            translate([0, 0, 2.9])
                linear_extrude(height = 4.1)
                square([door_w, door_h], center = true);

            // 3. Outer chamfered vintage typewriter-case armor dome (z = 6.7..9.8 mm)
            //    with recessed hinge-bolt shelf (y = -24..+24)
            difference() {
                translate([0, 0, 6.7])
                    hull() {
                        linear_extrude(height = 0.4)
                            square([door_w - 4.0, door_h - 4.0], center = true);
                        translate([0, 0, 2.7])
                            linear_extrude(height = 0.4)
                            square([door_w - 10.0, door_h - 10.0], center = true);
                    }
                translate([hinge_x + s * 5.3, 0, 8.5])
                    cube([11.0, 48.0, 4.5], center = true);
            }

            // 4. Five horizontal chamfered typewriter-case armor ribs (z = 9.5..11.4 mm)
            for (ry = [-40, -20, 0, 20, 40]) {
                translate([0, ry, 9.5])
                    hull() {
                        cube([door_w - 22.0, 4.4, 0.4], center = true);
                        translate([0, 0, 1.7])
                            cube([door_w - 26.0, 2.6, 0.4], center = true);
                    }
            }

            // 5. Four raised corner bumper pads resting on flat dome plateau
            for (sx = [-1, 1], sy = [-1, 1]) {
                bx = (sy > 0 && ((s < 0 && sx < 0) || (s > 0 && sx > 0))) ? sx * 25.5 : sx * 31.0;
                translate([bx, sy * 52.5, 10.4])
                    cube([11.0, 11.0, 2.0], center = true);
            }

            // 6. Hinge-edge M3 mounting tabs (z = 6.8..10.0 mm above barrel clearance)
            for (sy = [-1, 1]) {
                translate([hinge_x + s * 7.0, sy * (hinge_m3_span / 2), 8.4])
                    cube([8.0, 9.0, 3.2], center = true);
            }

            // 7. Top-seam Pen-Clicker latch catch pocket roof cap (z = 6.6..9.5 mm)
            translate([seam_x - s * 4.5, door_h / 2 - 5.75, 8.05])
                cube([8.0, 10.5, 2.9], center = true);
        }

        // Hinge-edge barrel clearance pocket (7.8 mm inward to |x| = 33.7 across y in [-19.3, +19.3], z = 0..7.0)
        // Clears 14.0 mm OD hinge barrel & M3 shank while opening 10.0 x 3.2 mm flex slot at y = -5..+5
        translate([hinge_x + s * 3.9, 0, 3.4])
            cube([7.82, 38.6, 7.0], center = true);

        // Hinge-edge twin M3 through-holes (open z = 0..10.0 mm)
        for (sy = [-1, 1]) {
            translate([hinge_x + s * 6.0, sy * (hinge_m3_span / 2), -1.0])
                cylinder(d = hinge_m3_d, h = 13.0);
        }

        // Hinge-edge micro-bezel alignment magnet pocket (4.2 x 2.3 mm at y = +28.0 mm)
        translate([hinge_x + s * 4.5, align_mag_y, -0.2])
            cylinder(d = align_mag_d, h = align_mag_depth + 0.2);

        // Top-seam Pen-Clicker latch catch slot (5.2 x 9.0 mm, z = 0..6.6 mm open on inner face)
        translate([seam_x - s * 4.6, door_h / 2 - 4.5, catch_slot_depth / 2 - 0.1])
            cube([catch_slot_w, catch_slot_h + 0.2, catch_slot_depth + 0.2], center = true);
    }
}

if (side == -1) {
    wing_door(-1);
} else if (side == 1) {
    wing_door(1);
} else {
    translate([-48, 0, 0]) wing_door(-1);
    translate([48, 0, 0])  wing_door(1);
}
