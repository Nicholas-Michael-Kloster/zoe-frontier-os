// ============================================================================
// ZOE FOLDING WORKSTATION V2 — ASSEMBLY B: SCALED PEN-CLICKER THRUST-CAM
// Parametric OpenSCAD Source (Heavy-Duty 24 mm Workbench Scale · Print-Ready)
// Author: Nicholas Michael Kloster · Creative Intelligence Frontier
//
// Parker-style Push-Push Indexing Cam Mechanism ("Everyone knows how to use a pen!"):
//   1. Barrel Housing (24 mm OD x 56 mm) with 4 alternating deep/shallow flutes
//   2. Plunger Crown (16 mm tactile top button + 4-tooth 45-deg sawtooth driver)
//   3. Indexing Rotor Cam (4-wing beveled cam + spring stem, rotates 45 deg/click)
// ============================================================================

$fn = 72;

barrel_od       = 24.0;
barrel_id       = 17.6;
barrel_h        = 56.0;
flute_depth     = 1.8;
clearance       = 0.30;
plunger_od      = barrel_id - 2 * clearance;
rotor_od        = barrel_id - 2 * clearance;
tooth_h         = 3.6;

part = "all"; // "barrel", "plunger", "rotor", or "all"

module penclicker_barrel() {
    difference() {
        union() {
            cylinder(d = barrel_od, h = barrel_h);
            // Side bezel mounting ears (2x M3)
            for (s = [-1, 1]) {
                translate([s * (barrel_od / 2 + 4.5), 0, barrel_h - 14])
                    hull() {
                        cylinder(d = 9.0, h = 8.0);
                        translate([-s * 5.0, 0, 0]) cylinder(d = 9.0, h = 8.0);
                    }
            }
        }
        // Main inner cam bore
        translate([0, 0, 4.0])
            cylinder(d = barrel_id, h = barrel_h);
        // Bottom spring-stem pass-through for twin wing latch rods
        translate([0, 0, -1])
            cylinder(d = 8.4, h = 8.0);
        // 4x Deep vertical unlock flutes (0, 90, 180, 270 deg)
        for (k = [0 : 3]) {
            rotate([0, 0, k * 90])
                translate([barrel_id / 2 - 0.5, -1.7, 10.0])
                cube([flute_depth + 0.8, 3.4, barrel_h]);
        }
        // 4x Shallow locking shelves (45, 135, 225, 315 deg)
        for (k = [0 : 3]) {
            rotate([0, 0, k * 90 + 45])
                translate([barrel_id / 2 - 0.5, -1.7, 26.0])
                cube([flute_depth + 0.8, 3.4, barrel_h]);
        }
        // M3 mounting holes in ears
        for (s = [-1, 1]) {
            translate([s * (barrel_od / 2 + 4.5), 0, barrel_h - 15])
                cylinder(d = 3.4, h = 12.0);
        }
    }
}

module sawtooth_ring(d_out, d_in, h_base, h_tooth, teeth = 4) {
    difference() {
        union() {
            cylinder(d = d_out, h = h_base);
            for (k = [0 : teeth - 1]) {
                rotate([0, 0, k * (360 / teeth)])
                    translate([0, 0, h_base])
                    linear_extrude(height = h_tooth, twist = 360 / (teeth * 2), scale = 0.72)
                    polygon([[d_in / 2, 0], [d_out / 2, 0], [d_out / 2 * cos(35), d_out / 2 * sin(35)], [d_in / 2 * cos(35), d_in / 2 * sin(35)]]);
            }
        }
        translate([0, 0, -1]) cylinder(d = d_in, h = h_base + h_tooth + 2);
    }
}

module penclicker_plunger() {
    union() {
        // Ergonomic tactile top crown button
        cylinder(d = plunger_od - 1.0, h = 11.0);
        // Guide sleeve + 4 anti-rotation ribs
        translate([0, 0, 11.0]) cylinder(d = plunger_od, h = 12.0);
        for (k = [0 : 3]) {
            rotate([0, 0, k * 90])
                translate([plunger_od / 2 - 0.5, -1.3, 11.0])
                cube([flute_depth - clearance, 2.6, 12.0]);
        }
        // Lower 4-tooth 45-deg cam driver teeth
        translate([0, 0, 23.0])
            sawtooth_ring(plunger_od, 8.2, 2.0, tooth_h, 4);
    }
}

module penclicker_rotor() {
    union() {
        // Lower latch follower stem (fits inside helical return spring)
        cylinder(d = 7.4, h = 22.0);
        // Main indexing rotor hub
        translate([0, 0, 22.0]) cylinder(d = rotor_od - 1.2, h = 10.0);
        // 4x Radial guide wings engaging deep/shallow barrel tracks
        for (k = [0 : 3]) {
            rotate([0, 0, k * 90])
                translate([rotor_od / 2 - 1.2, -1.3, 22.0])
                cube([flute_depth - clearance + 0.6, 2.6, 10.0]);
        }
        // Upper 4-tooth beveled indexing tips
        translate([0, 0, 32.0])
            sawtooth_ring(rotor_od - 1.2, 7.6, 1.5, tooth_h, 4);
    }
}

if (part == "barrel") {
    penclicker_barrel();
} else if (part == "plunger") {
    penclicker_plunger();
} else if (part == "rotor") {
    penclicker_rotor();
} else {
    translate([-36, 0, 0]) penclicker_barrel();
    translate([0, 0, 0])   penclicker_plunger();
    translate([34, 0, 0])  penclicker_rotor();
}
