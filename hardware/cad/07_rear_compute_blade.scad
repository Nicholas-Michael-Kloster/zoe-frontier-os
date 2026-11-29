// ============================================================================
// ZOE FOLDING WORKSTATION V2 — PART 3A: MODULAR REAR COMPUTE BLADE ENCLOSURE
// Parametric OpenSCAD Source (All dimensions in millimeters)
// Author: Nicholas Michael Kloster · Creative Intelligence Frontier
//
// Scale Architecture (1:1 Functional Scale):
//   - Outer Blade Envelope : 116.0 x 94.0 x 36.0 mm (prints flat on z = 0 with
//     ZERO supports on any standard 180-256 mm FDM bed).
//   - Internal SBC Cavity  : 107.6 x 85.6 mm clear bay housing Raspberry Pi 5 /
//     CM5 carrier / compact mini-PC PCB with 4x M2.5 mounting standoffs at the
//     canonical 58.0 x 49.0 mm SBC bolt pattern (z = 3.5..10.5 mm).
//   - Integrated 1:1 Biomimetic 3-Lead Twist-Lock Male Bayonet Collar on the
//     front docking face (z = 21.6..36.0 mm, centered at (0, 0)):
//       * 72.0 mm knurled docking flange + 46.0 mm OD bayonet neck
//       * 18.0 mm coaxial ribbon/power pass-through bore (mates 07 18.5 mm bore)
//       * 3x helical 120 deg logarithmic-taper bayonet lugs (r = 22.2..28.2 mm)
//         mating directly into 02_twistlock_receiver_female.stl on the rear of
//         07_center_oled_chassis_cradle.stl via one 45 deg clockwise twist.
//   - Thermal & I/O Architecture:
//       * 6x rear through-louver exhaust slots in the flat z = 0..3.8 mm deck
//       * Right-edge dual USB-C power/display relief bay (32.0 x 11.0 mm)
//       * Left-edge HDMI / USB-A / Ethernet I/O bay (44.0 x 12.0 mm)
//       * 4x corner M3 enclosure bosses (x = +/-51.0, y = +/-40.0, d = 2.7 mm)
// ============================================================================

$fn = 64;

// --- Outer Shell & Wall Parameters (mm) ---
blade_w                 = 116.0;
blade_h                 = 94.0;
wall_thick              = 4.2;
backplate_thick         = 3.8;
chassis_wall_h          = 22.0;

// --- SBC Mounting Pattern (Raspberry Pi / CM5 / Compact Mini-PC) ---
sbc_mount_dx            = 58.0;    // x = +/-29.0 mm
sbc_mount_dy            = 49.0;    // y = +/-24.5 mm
sbc_standoff_od         = 6.5;
sbc_m25_pilot_d         = 2.7;
sbc_standoff_h          = 10.5;

// --- Corner Enclosure Lid Bosses ---
lid_boss_x              = 51.0;
lid_boss_y              = 40.0;
lid_boss_od             = 7.6;
lid_m3_pilot_d          = 2.7;

// --- 1:1 Biomimetic Twist-Lock Male Bayonet Interface (Mates Part 02 & 07) ---
bayonet_flange_r        = 36.0;    // 72.0 mm OD matching 01_twistlock_puck_male.stl
bayonet_neck_r          = 23.0;    // 46.0 mm OD (0.35 mm radial clearance into 02)
bayonet_cable_bore_r    = 9.0;     // 18.0 mm coaxial display/power pass-through
bayonet_lug_r_out       = 28.2;    // 3x 120 deg helical bayonet lugs
bayonet_lug_arc_deg     = 48.0;
bayonet_lug_thick       = 3.2;
bayonet_total_z         = 36.0;

// --- Thermal Louver & I/O Cutouts ---
louver_count            = 6;
louver_slot_w           = 68.0;
louver_slot_h           = 4.5;
louver_pitch_y          = 11.5;
io_left_w               = 44.0;
io_left_h               = 12.0;
io_right_w              = 32.0;
io_right_h              = 11.0;

module helical_bayonet_lug(a0 = 0) {
    steps = 16;
    for (i = [0 : steps - 1]) {
        u0 = i / steps;
        u1 = (i + 1) / steps;
        ang0 = a0 + bayonet_lug_arc_deg * u0;
        ang1 = a0 + bayonet_lug_arc_deg * u1;
        z0 = 30.4 + 1.5 * u0;
        z1 = 30.4 + 1.5 * u1;
        r0 = bayonet_lug_r_out - 1.2 * (1 - u0);
        r1 = bayonet_lug_r_out - 1.2 * (1 - u1);
        hull() {
            rotate([0, 0, ang0])
                translate([bayonet_neck_r - 0.8, -0.4, z0])
                    cube([r0 - (bayonet_neck_r - 0.8), 0.8, bayonet_lug_thick]);
            rotate([0, 0, ang1])
                translate([bayonet_neck_r - 0.8, -0.4, z1])
                    cube([r1 - (bayonet_neck_r - 0.8), 0.8, bayonet_lug_thick]);
        }
    }
}

module rear_compute_blade_enclosure() {
    difference() {
        union() {
            // 1. Main rectangular housing shell
            translate([-blade_w / 2, -blade_h / 2, 0])
                cube([blade_w, blade_h, chassis_wall_h]);

            // 2. Integrated 1:1 Biomimetic Twist-Lock Male Bayonet Collar (front dock)
            translate([0, 0, chassis_wall_h - 0.4])
                cylinder(h = 3.4, r = bayonet_flange_r);
            translate([0, 0, chassis_wall_h + 2.6])
                cylinder(h = bayonet_total_z - (chassis_wall_h + 2.6), r = bayonet_neck_r);
            for (k = [0 : 2]) {
                helical_bayonet_lug(k * 120);
            }
        }

        // Hollow internal SBC bay (preserves rear deck + structural perimeter walls)
        translate([-(blade_w / 2 - wall_thick), -(blade_h / 2 - wall_thick), backplate_thick])
            cube([blade_w - 2 * wall_thick, blade_h - 2 * wall_thick, chassis_wall_h - backplate_thick - 3.0]);

        // Coaxial 18.0 mm ribbon/power pass-through bore through bayonet collar
        translate([0, 0, backplate_thick])
            cylinder(h = bayonet_total_z + 2.0, r = bayonet_cable_bore_r);

        // 6x Rear exhaust cooling louvers (through z = 0..backplate_thick)
        for (i = [0 : louver_count - 1]) {
            ly = -((louver_count - 1) * louver_pitch_y) / 2 + i * louver_pitch_y;
            translate([-louver_slot_w / 2, ly - louver_slot_h / 2, -1])
                cube([louver_slot_w, louver_slot_h, backplate_thick + 2]);
        }

        // Left-edge I/O bay (HDMI / USB-A / Ethernet)
        translate([-blade_w / 2 - 1, -io_left_w / 2, backplate_thick + 2.2])
            cube([wall_thick + 2, io_left_w, io_left_h]);

        // Right-edge dual USB-C power & display bay
        translate([blade_w / 2 - wall_thick - 1, -io_right_w / 2, backplate_thick + 2.2])
            cube([wall_thick + 2, io_right_w, io_right_h]);
    }

    // 4x Internal M2.5 SBC standoffs (58.0 x 49.0 mm pattern)
    for (sx = [-1, 1], sy = [-1, 1]) {
        translate([sx * sbc_mount_dx / 2, sy * sbc_mount_dy / 2, backplate_thick - 0.3])
            difference() {
                cylinder(h = sbc_standoff_h - backplate_thick + 0.3, d = sbc_standoff_od);
                translate([0, 0, -0.5])
                    cylinder(h = sbc_standoff_h, d = sbc_m25_pilot_d);
            }
    }

    // 4x Corner M3 enclosure lid bosses
    for (sx = [-1, 1], sy = [-1, 1]) {
        translate([sx * lid_boss_x, sy * lid_boss_y, backplate_thick - 0.3])
            difference() {
                cylinder(h = chassis_wall_h - backplate_thick + 0.3, d = lid_boss_od);
                translate([0, 0, -0.5])
                    cylinder(h = chassis_wall_h, d = lid_m3_pilot_d);
            }
    }
}

rear_compute_blade_enclosure();
