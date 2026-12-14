// ============================================================================
// ZOE FOLDING WORKSTATION V2 - PART 3B: WEIGHTED 75 Wh FOLDING BATTERY BASE
// Parametric OpenSCAD Source (All dimensions in millimeters)
// Author: Nicholas Michael Kloster · Creative Intelligence Frontier
//
// Scale Architecture (1:2 Benchtop Envelope + 1:1 Telescoping Mast Interface):
//   - Benchtop Footprint   : 168.0 x 126.0 x 26.0 mm (exact 1:2 footprint mate
//     to 07_center_oled_chassis_cradle.stl so the closed clamshell stacks into
//     a clean sub-keyboard armored slab; prints flat on z = 0 with 0 supports).
//   - Full 1:1 Reference   : 328.0 x 252.0 x 22.0 mm weighted 75 Wh Li-ion /
//     21700 battery-in-base counterweight shell.
//   - 1:1 Telescoping Mast Nest & Hinged Pivot Clevis (Mates Part 06):
//       * Central 40.0 mm wide flush collapsed mast nest channel (x in [-20,+20])
//         accommodating 06_telescoping_mast_and_base.stl Stage-1 (34.0 mm OD).
//       * Twin reinforced rear mast-pivot clevis ears (y = -63.0..-44.0, rising
//         to z = 26.0 mm) with coaxial X-axis 5.4 mm through-bore at
//         (y = -52.5, z = 16.5) for the BOM 1x M5 x 35 mm mast hinge bolt.
//       * Positive 90 deg upright stop backwall at y = -63.0..-58.0 mm.
//   - Twin Counterweight Battery Bays:
//       * Symmetrical left/right internal bays (54.0 x 112.0 x 16.0 mm each)
//         for dual battery packs or benchtop brass/steel CoG ballast slugs.
//       * Rear-right USB-C charging & power-switch port cutout (16.0 x 9.0 mm).
//       * 4x outer corner + 2x front-spine M3 top-cover pilot bosses (d = 2.7 mm).
// ============================================================================

$fn = 64;

// --- Scale & Envelope Parameters (mm) ---
prototype_scale         = 0.5;     // 0.5 = 1:2 benchtop matching 07; 1.0 = 1:1 full
ref_1to1_base_w         = 328.0;
ref_1to1_base_h         = 252.0;

base_w                  = (prototype_scale == 0.5) ? 168.0 : ref_1to1_base_w;
base_h                  = (prototype_scale == 0.5) ? 126.0 : ref_1to1_base_h;
base_wall_h             = 20.0;
floor_thick             = 3.6;
outer_wall              = 5.0;

// --- 1:1 Telescoping Mast Nest & M5 Pivot Clevis (Mates Part 06) ---
mast_nest_w             = 40.0;    // clears 34.0 mm Stage-1 mast tube + fold linkage
spine_wall_t            = 4.2;     // twin central longitudinal spine rails
clevis_y0               = -63.0;
clevis_y1               = -44.0;
clevis_top_z            = 26.0;
clevis_pin_y            = -52.5;
clevis_pin_z            = 16.5;
clevis_m5_bore_d        = 5.4;     // clears M5 x 35 mm mast hinge bolt

// --- Twin Battery / Counterweight Bays & Cover Bosses ---
lid_boss_od             = 7.4;
lid_m3_pilot_d          = 2.7;
usbc_port_w             = 16.0;
usbc_port_h             = 9.0;

module weighted_folding_base_shell() {
    bay_x0 = mast_nest_w / 2 + spine_wall_t;
    bay_x1 = base_w / 2 - outer_wall;
    bay_w  = bay_x1 - bay_x0;
    bay_len = base_h - 2 * outer_wall;

    difference() {
        union() {
            // 1. Base tray envelope
            translate([-base_w / 2, -base_h / 2, 0])
                cube([base_w, base_h, base_wall_h]);

            // 2. Twin raised rear mast-pivot clevis ears
            for (sx = [-1, 1]) {
                ex = (sx < 0) ? -(mast_nest_w / 2 + spine_wall_t) : (mast_nest_w / 2);
                translate([ex, clevis_y0, 0])
                    cube([spine_wall_t + 2.4, clevis_y1 - clevis_y0, clevis_top_z]);
            }
        }

        // Central 40.0 mm collapsed telescoping mast nest channel (open at +Y front & top)
        translate([-mast_nest_w / 2, -base_h / 2 + outer_wall, floor_thick])
            cube([mast_nest_w, base_h - outer_wall + 1, clevis_top_z + 2]);

        // Twin symmetrical left & right 75 Wh battery / counterweight bays
        for (sx = [-1, 1]) {
            bx = (sx < 0) ? -bay_x1 : bay_x0;
            translate([bx, -base_h / 2 + outer_wall, floor_thick])
                cube([bay_w, bay_len, base_wall_h]);
        }

        // Coaxial X-axis M5 x 35 mm mast pivot clevis through-bore
        translate([-(mast_nest_w / 2 + spine_wall_t + 4), clevis_pin_y, clevis_pin_z])
            rotate([0, 90, 0])
                cylinder(h = mast_nest_w + 2 * spine_wall_t + 8, d = clevis_m5_bore_d);

        // Rear-right USB-C charging & power switch cutout
        translate([base_w / 2 - outer_wall - usbc_port_w - 8, -base_h / 2 - 1, floor_thick + 2.4])
            cube([usbc_port_w, outer_wall + 2, usbc_port_h]);
    }

    // 4x Corner + 2x Front-Spine M3 top-cover pilot bosses
    boss_pts = [
        [-base_w / 2 + 8.5, -base_h / 2 + 8.5],
        [ base_w / 2 - 8.5, -base_h / 2 + 8.5],
        [-base_w / 2 + 8.5,  base_h / 2 - 8.5],
        [ base_w / 2 - 8.5,  base_h / 2 - 8.5],
        [-(mast_nest_w / 2 + spine_wall_t + 3.5), base_h / 2 - 8.5],
        [ (mast_nest_w / 2 + spine_wall_t + 3.5), base_h / 2 - 8.5],
    ];
    for (pt = boss_pts) {
        translate([pt[0], pt[1], floor_thick - 0.3])
            difference() {
                cylinder(h = base_wall_h - floor_thick + 0.3, d = lid_boss_od);
                translate([0, 0, -0.5])
                    cylinder(h = base_wall_h, d = lid_m3_pilot_d);
            }
    }
}

weighted_folding_base_shell();
