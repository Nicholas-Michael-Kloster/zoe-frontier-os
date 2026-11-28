"""Creative Studio: subLOGIC FS II-Inspired 6-DOF Flight Simulator & VDI 3D Cockpit (F19).

Pure Python 3.14 stdlib + M1 VDIWorkstation:
- ISA 1976 atmospheric density model (finite >= 0.0 up to high stratosphere/mesosphere)
- Fixed-timestep RK4 6-DOF rigid-body flight dynamics (lift, stall drop-off, induced &
  parasitic drag, flap/gear drag, ground effect, runway roll & touchdown impact check)
- Clipped VDI 3D perspective wireframe world (horizon, runway, centerline, terrain grid,
  wireframe mountains) + 6-pack cockpit instruments (ASI, Attitude, Altimeter, Turn,
  Heading, VSI) + Stall/Gear/Flaps/Throttle annunciators
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

from zoe_frontier_os.core.vdi import (
    ALI_LEFT,
    ALI_TOP,
    FIS_SOLID,
    LT_DASH,
    LT_SOLID,
    MD_REPLACE,
    VDIWorkstation,
)


def _clamp(val: float, lo: float, hi: float) -> float:
    return lo if val < lo else (hi if val > hi else val)


@dataclass
class FlightState:
    """Complete 6-DOF aircraft state (supports both attribute and dict-style access)."""

    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    u: float = 0.0
    v: float = 0.0
    w: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    vz: float = 0.0
    airspeed: float = 0.0
    phi: float = 0.0
    theta: float = 0.0
    psi: float = 0.0
    p: float = 0.0
    q: float = 0.0
    r: float = 0.0
    alpha: float = 0.0
    beta: float = 0.0
    vsi: float = 0.0
    heading: float = 0.0
    stalled: bool = False
    crashed: bool = False
    gear_collapsed: bool = False
    on_ground: bool = True
    throttle: float = 0.0
    elevator: float = 0.0
    aileron: float = 0.0
    rudder: float = 0.0
    flaps: float = 0.0
    gear: bool = True
    time: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def __getitem__(self, key: str) -> Any:
        if hasattr(self, key):
            return getattr(self, key)
        raise KeyError(key)

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and hasattr(self, key)


class FlightSim:
    """6-DOF rigid-body aircraft simulator with RK4 integration and VDI 3D rendering."""

    GRAVITY: float = 9.80665
    MASS: float = 950.0        # kg
    WING_AREA: float = 16.2    # m^2
    WING_SPAN: float = 10.9    # m
    MAX_THRUST: float = 7800.0 # N (sport trainer)
    ALPHA_CRIT_BASE: float = 0.26  # ~14.9 deg critical AoA

    def __init__(self, dt: float = 0.02, airborne: bool = False) -> None:
        if isinstance(dt, bool) or not isinstance(dt, (int, float)):
            raise ValueError(f"dt must be a positive number, got {dt!r}")
        dt_f = float(dt)
        if not math.isfinite(dt_f) or dt_f <= 0.0:
            raise ValueError(f"dt must be positive and finite, got {dt!r}")

        self.dt: float = dt_f
        self.throttle: float = 0.0
        self.elevator: float = 0.0
        self.aileron: float = 0.0
        self.rudder: float = 0.0
        self.flaps: float = 0.0
        self.gear: bool = True

        if airborne:
            self.throttle = 0.75
            self.gear = False
            self.state = FlightState(
                x=0.0,
                y=0.0,
                z=180.0,
                u=58.0,
                v=0.0,
                w=1.8,
                vx=58.0,
                vy=0.0,
                vz=0.2,
                airspeed=math.hypot(58.0, 1.8),
                phi=0.0,
                theta=0.035,
                psi=0.0,
                alpha=math.atan2(1.8, 58.0),
                on_ground=False,
                throttle=0.75,
                gear=False,
            )
        else:
            self.state = FlightState(
                x=0.0,
                y=0.0,
                z=0.0,
                on_ground=True,
                gear=True,
            )

    @staticmethod
    def air_density(altitude_m: float) -> float:
        """ISA 1976 atmospheric density model (kg/m^3), safe at extreme altitudes."""
        h = max(0.0, float(altitude_m))
        if not math.isfinite(h):
            return 0.0
        if h <= 11000.0:
            temp = 288.15 - 0.0065 * h
            rho = 1.225 * ((temp / 288.15) ** 4.2558797)
        else:
            rho_11k = 0.36391765
            rho = rho_11k * math.exp(-(h - 11000.0) / 6341.62)
        return max(0.0, rho)

    def set_controls(
        self,
        throttle: float = 0.0,
        elevator: float = 0.0,
        aileron: float = 0.0,
        rudder: float = 0.0,
        flaps: float = 0.0,
        gear: bool = True,
    ) -> None:
        self.throttle = _clamp(float(throttle) if math.isfinite(float(throttle)) else 0.0, 0.0, 1.0)
        self.elevator = _clamp(float(elevator) if math.isfinite(float(elevator)) else 0.0, -1.0, 1.0)
        self.aileron = _clamp(float(aileron) if math.isfinite(float(aileron)) else 0.0, -1.0, 1.0)
        self.rudder = _clamp(float(rudder) if math.isfinite(float(rudder)) else 0.0, -1.0, 1.0)
        self.flaps = _clamp(float(flaps) if math.isfinite(float(flaps)) else 0.0, 0.0, 1.0)
        self.gear = bool(gear)

    @staticmethod
    def _body_to_world_vel(
        u: float, v: float, w: float, phi: float, theta: float, psi: float
    ) -> tuple[float, float, float]:
        """Convert body-axis velocity (u=fwd, v=right, w=down) to world (x=North, y=East, z=Up)."""
        cph, sph = math.cos(phi), math.sin(phi)
        cth, sth = math.cos(theta), math.sin(theta)
        cps, sps = math.cos(psi), math.sin(psi)

        # Standard aerospace NED velocity
        vn = (
            u * (cth * cps)
            + v * (sph * sth * cps - cph * sps)
            + w * (cph * sth * cps + sph * sps)
        )
        ve = (
            u * (cth * sps)
            + v * (sph * sth * sps + cph * cps)
            + w * (cph * sth * sps - sph * cps)
        )
        vd = (
            -u * sth
            + v * (sph * cth)
            + w * (cph * cth)
        )
        return vn, ve, -vd  # z-Up

    def _compute_aero(
        self,
        z: float,
        u: float,
        v: float,
        w: float,
        on_ground: bool,
    ) -> tuple[float, float, float, float, float, float, bool]:
        airspeed = math.sqrt(u * u + v * v + w * w)
        if airspeed > 0.5:
            alpha = _clamp(math.atan2(w, max(abs(u), 0.25)), -math.pi * 0.48, math.pi * 0.48)
            beta = math.asin(_clamp(v / airspeed, -1.0, 1.0))
        else:
            alpha = 0.0
            beta = 0.0

        alpha_crit = self.ALPHA_CRIT_BASE + 0.04 * self.flaps
        stalled = (not on_ground) and (airspeed > 4.0) and (abs(alpha) > alpha_crit)

        # Ground effect when close to runway
        ge = 1.0
        if z < self.WING_SPAN:
            ge = 1.0 + 0.16 * max(0.0, 1.0 - z / self.WING_SPAN)

        if abs(alpha) <= alpha_crit:
            cl = (0.30 + 5.1 * alpha + 0.55 * self.flaps) * ge
        else:
            sign = 1.0 if alpha >= 0.0 else -1.0
            cl_max = 0.30 + 5.1 * alpha_crit
            excess = abs(alpha) - alpha_crit
            cl = (sign * cl_max * math.exp(-3.2 * excess) + 0.35 * self.flaps) * ge

        cd = (
            0.026
            + (0.045 * cl * cl) / ge
            + 0.065 * self.flaps
            + (0.045 if self.gear else 0.0)
            + (0.35 * max(0.0, abs(alpha) - alpha_crit) if stalled else 0.0)
        )
        rho = self.air_density(z)
        q_dyn = 0.5 * rho * airspeed * airspeed
        lift = q_dyn * self.WING_AREA * cl
        drag = q_dyn * self.WING_AREA * cd
        side = -q_dyn * self.WING_AREA * 0.5 * beta
        return airspeed, alpha, beta, lift, drag, side, stalled

    def _deriv(self, vec: tuple[float, ...], on_ground: bool) -> tuple[float, ...]:
        _x, _y, z, u, v, w, phi, theta, psi, p, q, r = vec
        airspeed, alpha, beta, lift, drag, side, stalled = self._compute_aero(z, u, v, w, on_ground)

        ca, sa = math.cos(alpha), math.sin(alpha)
        fx_aero = -drag * ca + lift * sa
        fy_aero = side
        fz_aero = -lift * ca - drag * sa

        thrust = self.throttle * self.MAX_THRUST
        mg = self.MASS * self.GRAVITY
        gx = -mg * math.sin(theta)
        gy = mg * math.cos(theta) * math.sin(phi)
        gz = mg * math.cos(theta) * math.cos(phi)

        fx = thrust + fx_aero + gx
        fy = fy_aero + gy
        fz = fz_aero + gz

        if on_ground and z <= 0.05:
            # Runway rolling friction + normal support preventing sink below runway
            if self.state.gear_collapsed:
                mu = 0.45
            else:
                mu = 0.02 if self.throttle >= 0.05 else 0.14
            if abs(u) < 1e-4 and self.throttle == 0.0:
                fx = 0.0
            else:
                fx -= mu * max(0.0, mg - lift) * (1.0 if u >= 0.0 else -1.0)
            if fz > 0.0:
                fz = 0.0

        inv_m = 1.0 / self.MASS
        u_dot = fx * inv_m + r * v - q * w
        v_dot = fy * inv_m + p * w - r * u
        w_dot = fz * inv_m + q * u - p * v

        # Rotational dynamics (scaled aerodynamic moments + weathercock stability)
        speed_factor = _clamp(airspeed / 35.0, 0.25, 1.8)
        stall_drop = 0.35 if stalled else 1.0
        p_dot = (4.2 * self.aileron * speed_factor * stall_drop) - 3.0 * p - 0.5 * beta
        q_dot = (1.8 * self.elevator * speed_factor) - 2.8 * q - 3.2 * (alpha - 0.03)
        if stalled:
            # Natural nose-down stall break unless full back-stick holds high alpha
            q_dot -= 0.45 * max(0.0, 0.4 - self.elevator)
        r_dot = (1.9 * self.rudder * speed_factor) - 2.0 * r + 0.45 * beta + 0.30 * math.sin(phi)

        if on_ground and z <= 0.05:
            p_dot = -8.0 * phi - 6.0 * p
            if abs(u) < 4.0:
                q_dot = -4.0 * theta - 4.0 * q
            else:
                q_dot = (2.6 * self.elevator * _clamp(u / 25.0, 0.1, 1.2)) - 2.8 * q - 2.2 * theta

        # Euler kinematics with safe pitch clamp avoiding cos(theta) == 0 singularity
        cth = math.cos(_clamp(theta, -1.45, 1.45))
        tth = math.tan(_clamp(theta, -1.45, 1.45))
        cph, sph = math.cos(phi), math.sin(phi)

        phi_dot = p + (q * sph + r * cph) * tth
        theta_dot = q * cph - r * sph
        psi_dot = (q * sph + r * cph) / cth

        vx, vy, vz = self._body_to_world_vel(u, v, w, phi, theta, psi)
        return (vx, vy, vz, u_dot, v_dot, w_dot, phi_dot, theta_dot, psi_dot, p_dot, q_dot, r_dot)

    def _rk4_step(self, dt: float) -> None:
        st = self.state
        if st.crashed:
            st.time += dt
            return

        prev_on_ground = st.on_ground
        y0 = (st.x, st.y, st.z, st.u, st.v, st.w, st.phi, st.theta, st.psi, st.p, st.q, st.r)
        k1 = self._deriv(y0, prev_on_ground)
        y1 = tuple(y0[i] + 0.5 * dt * k1[i] for i in range(12))
        k2 = self._deriv(y1, prev_on_ground)
        y2 = tuple(y0[i] + 0.5 * dt * k2[i] for i in range(12))
        k3 = self._deriv(y2, prev_on_ground)
        y3 = tuple(y0[i] + dt * k3[i] for i in range(12))
        k4 = self._deriv(y3, prev_on_ground)

        yn = [y0[i] + (dt / 6.0) * (k1[i] + 2.0 * k2[i] + 2.0 * k3[i] + k4[i]) for i in range(12)]
        x, y, z, u, v, w, phi, theta, psi, p, q, r = yn

        # Wrap/clamp Euler angles cleanly
        phi = math.atan2(math.sin(phi), math.cos(phi))
        if theta >= 1.45:
            theta = 1.45
            if q > 0.0:
                q = 0.0
        elif theta <= -1.45:
            theta = -1.45
            if q < 0.0:
                q = 0.0
        psi = psi % (2.0 * math.pi)
        u = max(-30.0, min(250.0, u))
        v = _clamp(v, -100.0, 100.0)
        w = _clamp(w, -150.0, 150.0)

        vx, vy, vz = self._body_to_world_vel(u, v, w, phi, theta, psi)

        # Ground contact & touchdown check
        if z <= 0.0:
            z = 0.0
            if not prev_on_ground:
                if not self.gear:
                    st.gear_collapsed = True
                if vz < -6.5 or (not self.gear and vz < -2.0):
                    st.crashed = True
                    u = v = w = vx = vy = vz = p = q = r = 0.0
            if not st.crashed:
                st.on_ground = True
                phi *= 0.8
                theta = _clamp(theta, -0.05, 0.30)
                if w > 0.0 and theta >= 0.0:
                    w *= 0.5
                if self.throttle == 0.0 and (abs(u) < 1e-4 or (st.u > 0.0 and u <= 0.0)):
                    u = 0.0
                    v = 0.0
                    w = 0.0
                vx, vy, vz = self._body_to_world_vel(u, v, w, phi, theta, psi)
                if vz < 0.0:
                    vz = 0.0
        else:
            st.on_ground = False

        airspeed, alpha, beta, _l, _d, _s, stalled = self._compute_aero(z, u, v, w, st.on_ground)

        st.x, st.y, st.z = x, y, z
        st.u, st.v, st.w = u, v, w
        st.vx, st.vy, st.vz = vx, vy, vz
        st.airspeed = airspeed
        st.phi, st.theta, st.psi = phi, theta, psi
        st.p, st.q, st.r = p, q, r
        st.alpha = alpha
        st.beta = beta
        st.vsi = vz
        st.heading = math.degrees(psi) % 360.0
        st.stalled = stalled
        st.throttle = self.throttle
        st.elevator = self.elevator
        st.aileron = self.aileron
        st.rudder = self.rudder
        st.flaps = self.flaps
        st.gear = self.gear
        st.time += dt

    def step(self, n: int = 1) -> FlightState:
        """Advance simulation by n fixed timesteps of self.dt."""
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            raise ValueError(f"Step count n must be a non-negative integer, got {n!r}")
        for _ in range(n):
            self._rk4_step(self.dt)
        return self.state

    # --- VDI 3D Wireframe World & 6-Pack Cockpit Instruments ---

    def _project_point(
        self,
        wx: float,
        wy: float,
        wz: float,
        cx: float,
        cy: float,
        focal: float,
        rot_matrix: tuple[tuple[float, float, float], ...],
    ) -> tuple[float, float, float] | None:
        """Transform world (North, East, Up) relative to aircraft into camera (right, up, depth)."""
        dx = wx - self.state.x
        dy = wy - self.state.y
        dz = wz - self.state.z
        r0, r1, r2 = rot_matrix
        fwd = r0[0] * dx + r0[1] * dy + r0[2] * dz
        right = r1[0] * dx + r1[1] * dy + r1[2] * dz
        up = r2[0] * dx + r2[1] * dy + r2[2] * dz
        if fwd < 2.0:
            return None
        sx = cx + (right / fwd) * focal
        sy = cy - (up / fwd) * focal
        sx = _clamp(sx, -2000.0, 2000.0)
        sy = _clamp(sy, -2000.0, 2000.0)
        return (sx, sy, fwd)

    def _draw_3d_seg(
        self,
        ws: VDIWorkstation,
        p0: tuple[float, float, float],
        p1: tuple[float, float, float],
        cx: float,
        cy: float,
        focal: float,
        rot: tuple[tuple[float, float, float], ...],
    ) -> None:
        a = self._project_point(p0[0], p0[1], p0[2], cx, cy, focal, rot)
        b = self._project_point(p1[0], p1[1], p1[2], cx, cy, focal, rot)
        if a is not None and b is not None:
            ws.v_pline([(a[0], a[1]), (b[0], b[1])])

    def _draw_gauge(
        self,
        ws: VDIWorkstation,
        gx: int,
        gy: int,
        rad: int,
        label: str,
        angle_rad: float,
        value_txt: str,
        color: int = 3,
    ) -> None:
        ws.vsl_color(1)
        ws.vsl_type(LT_SOLID)
        ws.vsl_width(1)
        ws.vsf_interior(FIS_SOLID)
        ws.vsf_color(0)
        ws.v_circle(gx, gy, rad)
        # Tick marks
        for t_idx in range(8):
            ta = (t_idx / 8.0) * 2.0 * math.pi
            x_out = gx + (rad - 1) * math.cos(ta)
            y_out = gy + (rad - 1) * math.sin(ta)
            x_in = gx + max(2, rad - 4) * math.cos(ta)
            y_in = gy + max(2, rad - 4) * math.sin(ta)
            ws.v_pline([(x_in, y_in), (x_out, y_out)])
        # Needle
        ws.vsl_color(color)
        ws.vsl_width(2)
        nx = gx + (rad - 5) * math.sin(angle_rad)
        ny = gy - (rad - 5) * math.cos(angle_rad)
        ws.v_pline([(gx, gy), (nx, ny)])
        ws.vsl_width(1)
        ws.vst_color(1)
        ws.vst_height(8)
        ws.v_gtext(gx - rad, gy + rad + 2, f"{label}:{value_txt}")

    def render_cockpit_and_3d(self, ws: VDIWorkstation) -> VDIWorkstation:
        """Render 3D wireframe viewport + 6-pack instruments onto a VDIWorkstation."""
        st = self.state
        ws.set_coord_mode("RC")
        ws.vswr_mode(MD_REPLACE)
        ws.vs_clip(False)
        ws.vs_bkcolor(0)
        ws.v_clrwk()

        w, h = ws.width, ws.height
        vp_h = max(40, int(h * 0.62))

        # --- Upper 3D Perspective Wireframe Viewport ---
        ws.vs_clip(True, (0, 0, w - 1, vp_h))
        ws.vsf_interior(FIS_SOLID)
        ws.vsf_color(0)
        ws.v_bar(0, 0, w - 1, vp_h)

        cx = w * 0.5
        cy = vp_h * 0.5
        focal = max(80.0, w * 0.65)

        # World-to-camera rotation (psi, theta, phi)
        cps, sps = math.cos(st.psi), math.sin(st.psi)
        cth, sth = math.cos(st.theta), math.sin(st.theta)
        cph, sph = math.cos(st.phi), math.sin(st.phi)
        # Forward, Right, Up basis vectors in World (N, E, Up)
        fwd_vec = (cth * cps, cth * sps, math.sin(st.theta))
        right_vec = (-cph * sps + sph * sth * cps, cph * cps + sph * sth * sps, -sph * cth)
        up_vec = (-sph * sps - cph * sth * cps, sph * cps - cph * sth * sps, cph * cth)
        rot = (fwd_vec, right_vec, up_vec)

        # Horizon line rotated by roll phi and shifted by pitch theta
        horiz_y = cy + math.tan(_clamp(st.theta, -0.9, 0.9)) * focal
        bank_slope = math.tan(_clamp(-st.phi, -1.2, 1.2))
        hx0, hx1 = 0.0, float(w - 1)
        hy0 = _clamp(horiz_y - bank_slope * cx, -1000.0, 1000.0)
        hy1 = _clamp(horiz_y + bank_slope * cx, -1000.0, 1000.0)
        ws.vsl_color(4)
        ws.vsl_type(LT_SOLID)
        ws.vsl_width(1)
        ws.v_pline([(hx0, hy0), (hx1, hy1)])

        # Terrain wireframe grid around current aircraft position
        base_x = math.floor(st.x / 200.0) * 200.0
        base_y = math.floor(st.y / 200.0) * 200.0
        ws.vsl_color(3)
        for gx_off in range(-400, 1401, 200):
            gx = base_x + gx_off
            self._draw_3d_seg(ws, (gx, base_y - 800, 0.0), (gx, base_y + 800, 0.0), cx, cy, focal, rot)
        for gy_off in range(-600, 601, 200):
            gy = base_y + gy_off
            self._draw_3d_seg(ws, (base_x - 200, gy, 0.0), (base_x + 1400, gy, 0.0), cx, cy, focal, rot)

        # Runway outline + dashed centerline
        ws.vsl_color(1)
        self._draw_3d_seg(ws, (0.0, -18.0, 0.0), (1200.0, -18.0, 0.0), cx, cy, focal, rot)
        self._draw_3d_seg(ws, (0.0, 18.0, 0.0), (1200.0, 18.0, 0.0), cx, cy, focal, rot)
        self._draw_3d_seg(ws, (0.0, -18.0, 0.0), (0.0, 18.0, 0.0), cx, cy, focal, rot)
        ws.vsl_type(LT_DASH)
        for seg_x in range(40, 1160, 120):
            self._draw_3d_seg(ws, (float(seg_x), 0.0, 0.0), (float(seg_x + 60), 0.0, 0.0), cx, cy, focal, rot)
        ws.vsl_type(LT_SOLID)

        # Distant wireframe mountain peaks
        ws.vsl_color(5)
        peaks = [(1800.0, -500.0, 260.0), (2200.0, 0.0, 340.0), (1950.0, 520.0, 240.0)]
        for px, py, pz in peaks:
            self._draw_3d_seg(ws, (px, py - 240.0, 0.0), (px, py, pz), cx, cy, focal, rot)
            self._draw_3d_seg(ws, (px, py, pz), (px, py + 240.0, 0.0), cx, cy, focal, rot)

        # HUD overlay in 3D window
        ws.vst_color(1)
        ws.vst_alignment(ALI_LEFT, ALI_TOP)
        ws.vst_height(10)
        ws.v_gtext(6, 4, f"IAS:{st.airspeed:5.1f} ALT:{st.z:5.1f}m HDG:{st.heading:03.0f}")
        if st.stalled:
            ws.vst_color(2)
            ws.v_gtext(max(6, w // 2 - 24), 18, "STALL!")
        if st.crashed:
            ws.vst_color(2)
            ws.v_gtext(max(6, w // 2 - 28), 32, "CRASHED")

        # --- Lower 6-Pack Cockpit Instrument Panel ---
        ws.vs_clip(False)
        ws.vsl_color(1)
        ws.v_pline([(0, vp_h + 1), (w - 1, vp_h + 1)])

        panel_h = max(36, h - vp_h - 6)
        rad = max(12, min(w // 14, panel_h // 3))
        row1_y = vp_h + 6 + rad
        row2_y = min(h - rad - 12, row1_y + 2 * rad + 14)
        col_xs = [int(w * 0.20), int(w * 0.50), int(w * 0.80)]

        # 1. Airspeed Indicator
        self._draw_gauge(ws, col_xs[0], row1_y, rad, "ASI", (st.airspeed / 100.0) * 2.0 * math.pi, f"{st.airspeed:.0f}", color=4)
        # 2. Artificial Horizon (bank + pitch)
        self._draw_gauge(ws, col_xs[1], row1_y, rad, "ATT", st.phi, f"{math.degrees(st.theta):.0f}", color=3)
        # 3. Altimeter
        self._draw_gauge(ws, col_xs[2], row1_y, rad, "ALT", (st.z / 500.0) * 2.0 * math.pi, f"{st.z:.0f}", color=4)
        # 4. Turn Coordinator
        self._draw_gauge(ws, col_xs[0], row2_y, rad, "TRN", _clamp(st.r * 2.0, -1.2, 1.2), f"{math.degrees(st.phi):.0f}", color=5)
        # 5. Heading Compass
        self._draw_gauge(ws, col_xs[1], row2_y, rad, "HDG", st.psi, f"{st.heading:.0f}", color=2)
        # 6. Vertical Speed Indicator (VSI)
        self._draw_gauge(ws, col_xs[2], row2_y, rad, "VSI", math.pi * 0.5 - _clamp(st.vsi / 20.0, -1.0, 1.0) * math.pi * 0.45, f"{st.vsi:+.0f}", color=3)

        # Throttle / Flaps / Gear Annunciator strip
        ws.vst_color(1)
        ws.vst_height(8)
        gear_txt = "DN" if st.gear else "UP"
        ws.v_gtext(6, h - 10, f"THR:{int(st.throttle * 100)}% FLP:{int(st.flaps * 100)}% GR:{gear_txt}")
        return ws
