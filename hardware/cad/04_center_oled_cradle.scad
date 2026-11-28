// ============================================================================
// ZOE FOLDING WORKSTATION V2 — PART 2A: STATIC CENTER OLED CHASSIS CRADLE
// Parametric OpenSCAD Source (All dimensions in millimeters)
// Author: Nicholas Michael Kloster · Creative Intelligence Frontier
//
// Scale Architecture:
//   - Benchtop Prototype Mode (prototype_scale = 0.5, default):
//       168.0 x 126.0 mm outer chassis envelope (fits 220-256 mm FDM print beds)
//       with 144.0 x 90.0 mm recessed center OLED pocket.
//   - Full 1:1 Reference Envelope (13.3" 16:10 OLED = 286.5 x 179.0 mm active):
//       328.0 x 252.0 mm nominal outer chassis envelope.
//   - All Part 1 mechanical mating interfaces remain at 1:1 functional scale:
//       1) Rear Biomimetic Twist-Lock female dock pad (82.0 mm OD centered at
//          (0, 0), 18.5 mm cable bore, 4x M4 bosses at 83.0 mm PCD / r = 41.5 mm
//          @ 45 deg offsets, scalloped @ 45 deg; clears 03 by 2.0 mm & Mast by 1.5 mm).
//          NOTE ON TWIST-LOCK PCD RECONCILIATION:
//            01_biomimetic_twistlock.scad sets mount_pcd = 70.0 mm, whereas the
//            verified Part 1 STL 02_twistlock_receiver_female.stl places its
//            4x M4 ear bosses at r = 41.5 mm (83.0 mm PCD). This cradle mates
//            directly to the 83.0 mm STL datum.
//       2) Top-Bezel Pen-Clicker mount saddle: 2x M3 bosses at x = +/-16.5 mm
//          (33.0 mm span, OD = 7.6 mm -> inner edge 12.7 mm > 12.0 mm barrel,
//          open z = 0..2.2 mm d = 6.0 mm front counterbore + d = 3.4 mm bore
//          through z = 2.2..22.8 mm) + outer saddle cheeks at x = +/-21.4..+/-25.4 mm
//          (42.8 mm clear ear span) + 18.0 mm open twin-rod pass-through
//          (walls strictly <= z = 10.5 mm). 03_penclicker_barrel.stl mounts
//          upright at (0.0, 55.0, z_off = 10.8 mm) via 2x M3 x 30 mm F-F hex
//          standoffs + 2x M3 x 25 mm ISO 7380 button-head (d=5.7, h<=1.65 mm)
//          or DIN 7984 low-profile SHCS (d=5.5, h<=2.0 mm) bottom screws +
//          2x M3 x 12 mm top screws (8.0 mm ears; 22.8 + 30.0 = 52.8 mm ear bottom).
//       3) Lower-Rear Telescoping Mast D-flat socket/yoke: y = -63.0..-42.5 mm
//          (20.5 mm depth, 1.5 mm clear of 02), 20.0 mm ID (X, mid-band walls
//          at x = +/-10.0 mm) with 17.6 mm D-flats (Z) ($fn = 64 matching 06 Stage-3)
//          + 3.6 mm X-axis ball-detent cross-pin bore at y = -51.0 mm.
//       4) Outer-Edge Hinge Mounting Cleats: 2x M3 d = 2.7 mm self-tapping pilot
//          bores (or optional M3 brass heat-set inserts) at y = +/-16.0 mm
//          (32.0 mm span, z = 7.0..14.5 mm; accepts 4x M3 x 12 mm SHCS from
//          Stator stopping at z = +7.6 mm, zero -Z protrusion) + 14.0 mm OD
//          hinge barrel relief (y in [-19.3, +19.3], z < 7.0) + flex cheeks.
//       5) 180 deg Closed Bezel-Pair N52 Magnet Pockets: 2x 4.2 mm ID x 2.3 mm
//          deep pockets on front bezel at (+/-79.5, +28.0, z = 0.0..2.3 mm),
//          opposing 08/09's (+/-37.0, +28.0) pockets with 0.20 mm air gap.
// ============================================================================

$fn = 64;

// --- Scale & Reference Parameters (mm) ---
prototype_scale         = 0.5;     // 0.5 = 1:2 benchtop prototype; 1.0 = 1:1 full 13.3"
ref_1to1_oled_w         = 286.5;   // 13.3" 16:10 active area width
ref_1to1_oled_h         = 179.0;   // 13.3" 16:10 active area height
ref_1to1_chassis_w      = 328.0;
ref_1to1_chassis_h      = 252.0;

cradle_w                = (prototype_scale == 0.5) ? 168.0 : ref_1to1_chassis_w;
cradle_h                = (prototype_scale == 0.5) ? 126.0 : ref_1to1_chassis_h;
bezel_depth             = 4.2;
plate_thick             = 6.7;     // solid structural backing z = 3.8..10.5 mm
oled_pocket_w           = (prototype_scale == 0.5) ? 144.0 : 292.0;
oled_pocket_h           = (prototype_scale == 0.5) ? 90.0  : 184.0;

// --- 1:1 Part 1 Interface Parameters (never scaled down) ---
twistlock_pad_od        = 82.0;
twistlock_cable_bore_d  = 18.5;
twistlock_mount_pcd     = 83.0;    // matches 02_twistlock_receiver_female.stl (r = 41.5 mm)
twistlock_m4_d          = 4.4;     // harmonized with 01_biomimetic_twistlock.scad
twistlock_boss_od       = 13.0;
twistlock_cy            = 0.0;

penclicker_m3_span      = 33.0;    // x = +/-16.5 mm matching 03_penclicker_barrel.stl
penclicker_m3_d         = 3.4;
penclicker_cbore_d      = 6.0;     // front bezel counterbore (z = 0.0..2.2 mm)
penclicker_cbore_depth  = 2.2;
penclicker_boss_od      = 7.6;     // inner edge 12.7 mm > 12.0 mm 03 barrel radius
penclicker_boss_top_z   = 22.8;    // + 30 mm F-F standoff = 52.8 mm (03 ear bottom at z_off=10.8)
penclicker_rod_ch_w     = 18.0;    // open twin-rod pass-through to z=0.0 (aligns 08/09 slots)
penclicker_ear_clear_w  = 42.8;    // x = +/-21.4..+/-25.4 mm cheeks clearing 42.0 mm ears

mast_socket_id          = 20.0;    // 19.6-20.0 mm Stage-3 mast clearance (X)
mast_dflat_h            = 17.6;    // 17.2 mm Stage-3 D-flat + 0.4 mm clearance (Z)
mast_housing_w          = 30.0;
mast_socket_depth       = 20.5;    // y = -63.0..-42.5 (1.5 mm clear of 02 at y = -41.0)
mast_detent_pin_d       = 3.6;

hinge_m3_span           = 32.0;    // y = +/-16.0 mm matching wing hinges 10/11
hinge_m3_d              = 2.7;     // self-tapping M3 pilot for M3x12 mm SHCS (optional M3 insert)
hinge_bay_half_y        = 19.3;
hinge_barrel_clear_x    = 7.8;     // clears 14.0 mm OD (r=7.0) hinge barrel & M3 shank at |x|<=76.2
ribbon_slot_h           = 8.0;

bezel_mag_x             = 79.5;    // 180 deg closed N52 retention opposing 08/09 (+/-37.0, +28.0)
bezel_mag_y             = 28.0;
bezel_mag_d             = 4.2;
bezel_mag_depth         = 2.3;

module center_oled_cradle_centered() {
    back_z0 = 3.8;
    back_z1 = 10.5;

    difference() {
        union() {
            // Front OLED bezel perimeter (z = 0..4.2)
            linear_extrude(height = bezel_depth)
                difference() {
                    square([cradle_w, cradle_h], center = true);
                    square([oled_pocket_w, oled_pocket_h], center = true);
                }

            // Solid structural mid-backplate (z = 3.8..10.5)
            translate([0, 0, back_z0])
                linear_extrude(height = back_z1 - back_z0)
                square([cradle_w, cradle_h], center = true);

            // Rear Biomimetic Twist-Lock female dock landing pad (82 mm OD centered at (0,0),
            // y in [-41.0, +41.0], clearing 03 at y >= 43.0 by 2.0 mm & Mast at y <= -42.5 by 1.5 mm)
            translate([0, twistlock_cy, back_z1 - 0.3])
                cylinder(d = twistlock_pad_od, h = 4.1);

            // 4x M4 Twist-Lock standoff bosses at 83.0 mm PCD (r = 41.5 mm @ 45 deg)
            for (k = [0 : 3]) {
                ang = k * 90 + 45;
                translate([
                    (twistlock_mount_pcd / 2) * cos(ang),
                    twistlock_cy + (twistlock_mount_pcd / 2) * sin(ang),
                    back_z1 - 0.3
                ])
                    cylinder(d = twistlock_boss_od, h = 4.1);
            }

            // Top-Bezel Pen-Clicker Mount Saddle & Twin M3 Bosses (x = +/-16.5 mm, z = 10.1..22.8 mm)
            for (s = [-1, 1]) {
                translate([s * (penclicker_m3_span / 2), cradle_h / 2 - 8.0, back_z1 - 0.4])
                    cylinder(d = penclicker_boss_od, h = penclicker_boss_top_z - (back_z1 - 0.4));
                // Outer saddle cheek at x = +/-21.4..+/-25.4 mm (exact 42.8 mm clear ear span)
                translate([s * (penclicker_ear_clear_w / 2 + 2.0) - 2.0, cradle_h / 2 - 16.0, back_z1 - 0.4])
                    cube([4.0, 16.0, penclicker_boss_top_z - (back_z1 - 0.4)], center = false);
            }

            // Lower-Rear Telescoping Mast D-Flat Yoke Block
            translate([-mast_housing_w / 2, -cradle_h / 2, back_z1 - 0.4])
                cube([mast_housing_w, mast_socket_depth, 21.0]);

            // Outer-Edge Hinge Mounting Cleats (Left & Right at x = +/-78.0, y = +/-16.0, z = 10.1..14.5)
            // + flex-ribbon guide cheeks (y = +/-4.0..+/-6.8, z = 10.1..13.6)
            for (s = [-1, 1]) {
                for (sy = [-1, 1]) {
                    translate([s * (cradle_w / 2 - 6.0), sy * (hinge_m3_span / 2), back_z1 - 0.4])
                        cylinder(d = 9.0, h = 4.4);
                }
                for (sy = [-1, 1]) {
                    translate([s * (cradle_w / 2 - 7.5) - 3.0, sy * 5.4 - 1.4, back_z1 - 0.4])
                        cube([6.0, 2.8, 3.5]);
                }
            }
        }

        // Hinge barrel clearance relief at x = +/-84.0 (y in [-19.3, +19.3], z = -1..7.0)
        // Leaves hinge M3 tab webs (z = 7.0..10.5 at y = +/-16.0) intact above barrel
        for (s = [-1, 1]) {
            translate([s * (cradle_w / 2 - hinge_barrel_clear_x / 2) - 4.0, -hinge_bay_half_y, -1.0])
                cube([8.0, hinge_bay_half_y * 2, 8.0]);
            translate([s * (cradle_w / 2 - hinge_barrel_clear_x / 2) - 4.0, -11.5, 6.8])
                cube([8.0, 23.0, 4.2]);
        }

        // Central 18.5 mm coaxial cable bore through Twist-Lock dock & backplate
        translate([0, twistlock_cy, back_z0 - 1.0])
            cylinder(d = twistlock_cable_bore_d, h = 18.0);

        // 4x M4 Twist-Lock mounting through-bores (83.0 mm PCD)
        for (k = [0 : 3]) {
            ang = k * 90 + 45;
            translate([
                (twistlock_mount_pcd / 2) * cos(ang),
                twistlock_cy + (twistlock_mount_pcd / 2) * sin(ang),
                back_z0 - 1.0
            ])
                cylinder(d = twistlock_m4_d, h = 18.0);
        }

        // Pen-Clicker 2x M3 mounting through-bores + front counterbore (open z = 0.0..22.8 mm)
        for (s = [-1, 1]) {
            translate([s * (penclicker_m3_span / 2), cradle_h / 2 - 8.0, -1.0])
                cylinder(d = penclicker_m3_d, h = 25.0);
            translate([s * (penclicker_m3_span / 2), cradle_h / 2 - 8.0, -0.2])
                cylinder(d = penclicker_cbore_d, h = penclicker_cbore_depth + 0.2);
        }

        // 180 deg closed bezel-pair N52 magnet pockets (4.2 x 2.3 mm at x = +/-79.5, y = +28.0, z = 0.0..2.3 mm)
        for (s = [-1, 1]) {
            translate([s * bezel_mag_x, bezel_mag_y, -0.2])
                cylinder(d = bezel_mag_d, h = bezel_mag_depth + 0.2);
        }

        // Pen-Clicker 18.0 mm twin latch-rod pass-through open down to z = 0.0 at top seam
        translate([-penclicker_rod_ch_w / 2, cradle_h / 2 - 10.0, -1.0])
            cube([penclicker_rod_ch_w, 11.0, 26.0]);

        // Telescoping Mast D-flat bore (20.0 mm ID in X / 17.6 mm D-flat in Z, $fn = 64)
        translate([0, -cradle_h / 2 - 1.0, back_z1 + 10.1])
            rotate([-90, 0, 0])
            intersection() {
                cylinder(d = mast_socket_id, h = mast_socket_depth + 2.0, $fn = 64);
                translate([-mast_socket_id, -mast_dflat_h / 2, -1])
                    cube([mast_socket_id * 2, mast_dflat_h, mast_socket_depth + 4.0]);
            }

        // Mast transverse 3.6 mm ball-detent cross-pin bore along X at y = -51.0 mm (12.0 mm from bottom edge)
        translate([-mast_housing_w / 2 - 5.0, -cradle_h / 2 + 12.0, back_z1 + 10.1])
            rotate([0, 90, 0])
            cylinder(d = mast_detent_pin_d, h = mast_housing_w + 10.0);

        // Outer-Edge Hinge Cleat 2x M3 through-bores (open z = 7.0..14.5 mm)
        for (s = [-1, 1]) {
            for (sy = [-1, 1]) {
                translate([s * (cradle_w / 2 - 6.0), sy * (hinge_m3_span / 2), back_z0])
                    cylinder(d = hinge_m3_d, h = 16.0);
            }
        }
    }
}

center_oled_cradle_centered();
