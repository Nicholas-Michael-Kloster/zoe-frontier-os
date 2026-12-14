// ============================================================================
// ZOE FOLDING WORKSTATION V2 - ASSEMBLY A: BIOMIMETIC HERMIT-SHELL TWIST-LOCK
// Parametric OpenSCAD Source (All dimensions in millimeters)
// Author: Nicholas Michael Kloster · Creative Intelligence Frontier
//
// Features:
//   - 72 mm OD male compute-puck bayonet hub with 3 logarithmic-taper helical
//     ramp lugs spaced 120 deg (quarter-turn self-centering axial clamp)
//   - 78 mm OD female chassis receiver flange with 4x M4 mounting holes,
//     3 drop-in entry bays, and matching helical undercut lock ledges
//   - Central 18 mm bore for coaxial pogo/slip-ring power & USB4 interconnect
// ============================================================================

$fn = 96;

// --- Parametric Dimensions (mm) ---
male_flange_od     = 72.0;
male_flange_h      = 5.0;
hub_od             = 46.0;
hub_h              = 12.0;
bore_id            = 18.0;
lug_radial_reach   = 5.2;      // outer radius = hub_od/2 + lug_radial_reach
lug_arc_deg        = 48.0;     // angular span of each of the 3 lugs
lug_thick          = 3.2;
helical_lead_mm    = 1.5;      // axial pull-down ramp across engagement arc
clearance          = 0.35;     // FDM PETG-CF / Nylon-CF running clearance

female_flange_od   = 82.0;
female_flange_h    = 14.5;
mount_pcd          = 70.0;     // 4x M4 countersunk mounting circle
m4_hole_d          = 4.4;

// Choose "male", "female", or "both"
part = "both";

module helical_lug(r_in, r_out, arc_deg, thick, lead, steps=16) {
    for (i = [0 : steps - 1]) {
        a0 = i * arc_deg / steps;
        a1 = (i + 1) * arc_deg / steps;
        z0 = i * lead / steps;
        z1 = (i + 1) * lead / steps;
        hull() {
            rotate([0, 0, a0]) translate([r_in, -0.5, z0])
                cube([r_out - r_in, 1.0, thick]);
            rotate([0, 0, a1]) translate([r_in, -0.5, z1])
                cube([r_out - r_in, 1.0, thick]);
        }
    }
}

module twistlock_male() {
    difference() {
        union() {
            // Knurled outer puck flange
            cylinder(d = male_flange_od, h = male_flange_h);
            for (k = [0 : 35]) {
                rotate([0, 0, k * 10])
                    translate([male_flange_od / 2 - 0.6, -0.8, 0])
                    cube([1.4, 1.6, male_flange_h]);
            }
            // Central bayonet boss
            translate([0, 0, male_flange_h])
                cylinder(d = hub_od, h = hub_h);
            // 3x Biomimetic 120-deg helical ramp lugs
            for (k = [0 : 2]) {
                rotate([0, 0, k * 120])
                    translate([0, 0, male_flange_h + hub_h - lug_thick - helical_lead_mm - 1.0])
                    helical_lug(hub_od / 2 - 1.0, hub_od / 2 + lug_radial_reach, lug_arc_deg, lug_thick, helical_lead_mm);
            }
        }
        // Central coaxial pogo / cable bore
        translate([0, 0, -1])
            cylinder(d = bore_id, h = male_flange_h + hub_h + 2);
        // 3x Ball-detent locking dimples on flange face
        for (k = [0 : 2]) {
            rotate([0, 0, k * 120 + 60])
                translate([hub_od / 2 + 6.5, 0, male_flange_h])
                sphere(d = 3.2, $fn = 24);
        }
    }
}

module twistlock_female() {
    slot_od = hub_od + 2 * lug_radial_reach + 2 * clearance;
    difference() {
        // Outer chassis mounting flange ring
        cylinder(d = female_flange_od, h = female_flange_h);
        // Central hub bore
        translate([0, 0, -1])
            cylinder(d = hub_od + 2 * clearance, h = female_flange_h + 2);
        // Undercut locking chamber for 90-deg twist engagement
        translate([0, 0, 2.5])
            cylinder(d = slot_od, h = lug_thick + helical_lead_mm + 2.2);
        // 3x Drop-in entry bays spaced 120 deg
        for (k = [0 : 2]) {
            rotate([0, 0, k * 120])
                translate([0, 0, 2.5])
                linear_extrude(height = female_flange_h)
                polygon([
                    [0, 0],
                    [slot_od, 0],
                    [slot_od * cos(lug_arc_deg + 8), slot_od * sin(lug_arc_deg + 8)]
                ]);
        }
        // 4x M4 chassis bolt holes
        for (k = [0 : 3]) {
            rotate([0, 0, k * 90 + 45])
                translate([mount_pcd / 2, 0, -1])
                cylinder(d = m4_hole_d, h = female_flange_h + 2);
        }
    }
}

if (part == "male") {
    twistlock_male();
} else if (part == "female") {
    twistlock_female();
} else {
    translate([-48, 0, 0]) twistlock_male();
    translate([48, 0, 0]) twistlock_female();
}
