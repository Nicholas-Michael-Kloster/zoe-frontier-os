// ============================================================================
// ZOE FOLDING WORKSTATION V2 - PART 2C: 15° / 25° MAGNETIC DETENT WING HINGES
// Parametric OpenSCAD Source (All dimensions in millimeters)
// Author: Nicholas Michael Kloster · Creative Intelligence Frontier
//
// Features:
//   - Coaxial Z-split detent hinge (38.0 mm assembled height along Z_hinge =
//     Y_cradle, 0 support overhangs):
//       * Stator Detent Leaf prints flat on z = 0..18.8 mm (V-ridge crest 20.2)
//         with axial 38.0 mm M3 mounting spine tab (holes at z = 3.0 & 35.0 mm,
//         32.0 mm span along Z_hinge, bored horizontally along Y_hinge).
//       * Rotor Follower Leaf prints flat on z = 0..18.9 mm with axial 38.0 mm
//         M3 spine tab (z = 3.0 & 35.0 mm) and flips 180 deg around X onto
//         z_assembled = 38.0 - z_print:
//           - Barrels occupy disjoint Z-bands: [0.0, 18.8] vs [19.2, 38.0] (0.4 mm gap)
//           - Opposing N52 magnet pockets face at z = 18.8 vs 19.1 (0.3 mm air gap)
//       * When rotated rx = -90 deg into Cradle space (X_cradle = +/-84.0,
//         Y_cradle = z_asm - 19.0, Z_cradle = -0.1 - y_h):
//           - Stator M3 bores (d = 3.4 mm) align with 07's (+/-78.0, +/-16.0)
//             d = 2.7 mm pilot cleats (fastened with 4x M3 x 12 mm SHCS from +Z
//             z = 19.6 -> tip stops at z = +7.6 mm inside 07 cleat, zero -Z nuts)
//           - Rotor M3 bores (d = 3.4 mm) align with 08/09's (+/-35.5, +/-16.0)
//             d = 2.7 mm pilot tabs (fastened with 4x M3 x 6 mm DIN 7984
//             low-profile SHCS d=5.5, h<=2.0 mm or ISO 7380 button-head
//             d=5.7, h<=1.65 mm from +Z z = 14.2 -> tip stops at z = +8.2 mm
//             inside 08/09 tab, zero -Z nuts; clears Stator r_in=18.8 mm
//             Quadrant Plate & |X_c|<=86.2 mm bridge web across 0..180 deg).
//             Assembly order: Bolt Rotor to Door (08/09) before assembling
//             hinge barrels, or pivot hinge >= 25 deg to torque the -16.0 screw.
//           - Barrels align coaxially at x = +/-84.0, z = -0.1 along Y_cradle;
//             zero stator material protrudes into -Z_cradle (y_hinge > 0) so
//             continuous 0..180 deg fold sweep clears all 6 part pairs!
//   - Hollow flex-ribbon wire barrel: 7.0 mm ID (>= 6.4 mm ID / >= 3.2 mm bend),
//     14.0 mm OD, radial U-slots aligned to 07 & 08/09 flex slots at y = 0.
//   - Dual-track indexed N52 magnet pockets (4.2 mm ID x 2.5 mm deep for 4x2 mm)
//     on rear (+Z_cradle) quadrant (180 deg closed retention via 07/08/09 bezels):
//       * Track A (R_A = 21.5 mm): 0 deg, 25 deg
//       * Track B (R_B = 28.0 mm): 15 deg
// ============================================================================

$fn = 48;

barrel_id       = 7.0;     // >= 6.4 mm ID (>= 3.2 mm bend radius)
barrel_od       = 14.0;
leaf_barrel_h   = 18.8;    // stator [0..18.8], flipped rotor [19.2..38.0]
assembled_h     = 38.0;    // maps to Y_cradle in [-19.0, +19.0]
ribbon_slot_w   = 3.2;

track_a_r       = 21.5;    // 0, 25, 180 deg
track_b_r       = 28.0;    // 15, 180 deg
mag_pocket_id   = 4.2;     // 4 x 2 mm N52 magnet press/epoxy seat
mag_collar_od   = 6.2;
mag_depth       = 2.5;

m3_span         = 32.0;    // z = 3.0 & 35.0 along Z_hinge (= Y_cradle +/-16.0 mm)
m3_d            = 3.4;

// Set side = -1 (Left), +1 (Right), or 0 (Both); view = "print" or "assembled"
side = -1;
view = "print";

module flex_barrel(slot_angle_deg = 0) {
    difference() {
        cylinder(d = barrel_od, h = leaf_barrel_h);
        translate([0, 0, -1])
            cylinder(d = barrel_id, h = leaf_barrel_h + 2);
        // Top-open radial flex-ribbon U-slot (z = 14.8..18.8)
        rotate([0, 0, slot_angle_deg])
            translate([barrel_id / 2 - 0.5, -ribbon_slot_w / 2, 14.8])
            cube([barrel_od / 2, ribbon_slot_w, 5.0]);
    }
}

module magnet_collar(r, ang_deg, z_base = 16.2, z_top = 18.8) {
    h_col = z_top - z_base;
    rotate([0, 0, ang_deg])
        translate([r, 0, z_base])
        difference() {
            cylinder(d = mag_collar_od, h = h_col);
            translate([0, 0, h_col - mag_depth])
                cylinder(d = mag_pocket_id, h = mag_depth + 0.5);
        }
}

module stator_detent_leaf(s = -1) {
    ang_0   = -90 + s * 10;
    ang_15  = ang_0 + s * 15;
    ang_25  = ang_0 + s * 25;
    x_sp_s  = -s * 6.0;   // +6.0 Left (x=-78.0), -6.0 Right (x=+78.0)

    union() {
        flex_barrel(slot_angle_deg = (s < 0) ? 0 : 180);

        // Rear Detent Quadrant Plate (r = 18.8..32.0 mm, z = 0..16.5 mm)
        difference() {
            cylinder(r = 32.0, h = 16.5);
            translate([0, 0, -1]) cylinder(r = 18.8, h = 18.5);
            if (s < 0) {
                translate([-0.5, -35, -1]) cube([36, 70, 18.5]);
                rotate([0, 0, -130]) translate([-35, -35, -1]) cube([70, 35, 18.5]);
            } else {
                translate([-35.5, -35, -1]) cube([36, 70, 18.5]);
                rotate([0, 0, -50]) translate([-35, 0, -1]) cube([70, 35, 18.5]);
            }
        }

        // Axial 38.0 mm M3 Mounting Spine Tab (z = 0..38.0, holes at z = 3.0 & 35.0 along Y_hinge)
        difference() {
            translate([x_sp_s - 4.5, -19.7, 0])
                cube([9.0, 5.0, assembled_h]);
            for (zh = [3.0, 35.0]) {
                translate([x_sp_s, -21.0, zh])
                    rotate([-90, 0, 0])
                    cylinder(d = m3_d, h = 8.0);
            }
        }

        // Radial stem (outside 07/08/Rotor Spine) + bridge web to Stator Spine Tab (|X_c| <= 86.2 mm)
        translate([(s < 0) ? -2.2 : 0.2, -19.7, 0])
            cube([2.0, 14.2, 16.5]);
        translate([(s < 0) ? -2.2 : -4.0, -19.5, 0.2])
            cube([6.2, 4.6, 16.1]);

        // Dual-track indexed rear N52 magnet pockets (open at z = 18.8 mm facing +Z;
        // zero stator protrusion into y_hinge > 0 front door-sweep zone; 180 deg lock on 07/08/09 bezels)
        magnet_collar(track_a_r, ang_0,   16.2, 18.8);
        magnet_collar(track_a_r, ang_25,  16.2, 18.8);
        magnet_collar(track_b_r, ang_15,  16.2, 18.8);

        // Self-aligning V-ridge micro-bezel backstop along 0 deg shoulder
        rotate([0, 0, -90 + s * 4])
            translate([16.9, 0, 16.3])
            hull() {
                cube([2.6, 1.5, 0.2], center = true);
                translate([0, 0, 3.8]) cube([2.6, 0.5, 0.2], center = true);
            }
    }
}

module rotor_follower_leaf(s = -1) {
    ang_r   = 90 - s * 10;   // +100 Left, +80 Right -> maps to ang_0 when flipped 180 deg around X
    x_sp_r  = s * 6.0;       // -6.0 Left (x=-90.0), +6.0 Right (x=+90.0)

    union() {
        flex_barrel(slot_angle_deg = (s < 0) ? 180 : 0);

        // Axial 38.0 mm M3 Mounting Spine Tab (z = 0..38.0, holes at z = 3.0 & 35.0 along Y_hinge)
        difference() {
            translate([x_sp_r - 3.5, 10.3, 0])
                cube([7.0, 4.0, assembled_h]);
            for (zh = [3.0, 35.0]) {
                translate([x_sp_r, 9.0, zh])
                    rotate([-90, 0, 0])
                    cylinder(d = m3_d, h = 7.0);
            }
        }

        // Follower radial arm stem + bridge + 45 deg chamfered saddle (z = 10.0..16.5)
        translate([(s < 0) ? -2.3 : 0.2, 5.5, 0])
            cube([2.1, 26.5, 16.5]);
        translate([(s < 0) ? -4.0 : 2.0, 10.3, 0.2])
            cube([2.0, 4.0, 16.1]);
        hull() {
            translate([(s < 0) ? -2.2 : 0.4, 14.6, 10.0])
                cube([1.8, 17.4, 0.2]);
            translate([(s < 0) ? -8.5 : 0.4, 14.6, 16.2])
                cube([8.1, 17.4, 0.2]);
        }

        magnet_collar(track_a_r, ang_r, 16.2, 18.9);
        magnet_collar(track_b_r, ang_r, 16.2, 18.9);

        // Matching V-cheek micro-bezel stop on follower arm
        rotate([0, 0, 90 - s * 11.5])
            translate([16.9, 0, 17.5])
            cube([2.6, 1.4, 2.6], center = true);
    }
}

module wing_hinge_pair(s = -1) {
    if (view == "assembled") {
        stator_detent_leaf(s);
        // Flip Rotor 180 deg around X onto z_asm = 38.0 - z_print and rotate to 15 deg detent
        rotate([0, 0, s * 15])
            translate([0, 0, assembled_h])
            rotate([180, 0, 0])
            rotor_follower_leaf(s);
    } else {
        // Matches exact STL print layout (s < 0: -24.0 / +34.0; s > 0: +24.0 / -34.0)
        translate([s < 0 ? -24 : 24, 0, 0]) stator_detent_leaf(s);
        translate([s < 0 ? 34 : -34, 0, 0]) rotor_follower_leaf(s);
    }
}

if (side == -1) {
    wing_hinge_pair(-1);
} else if (side == 1) {
    wing_hinge_pair(1);
} else {
    translate([0, -38, 0]) wing_hinge_pair(-1);
    translate([0, 38, 0])  wing_hinge_pair(1);
}
