// CoolTwin engine (browser port of cooltwin/model.py, comfort.py, retrofits.py, economics.py)
const CT = (() => {
  const RHO = 1.2, CP = 1005, H_OUT = 20, H_C = 14, LAT = 2.43e6, CPA = 1006;
  const twb = (t, r) => t * Math.atan(0.151977 * Math.sqrt(r + 8.313659)) + Math.atan(t + r) - Math.atan(r - 1.676331)
    + 0.00391838 * r ** 1.5 * Math.atan(0.023101 * r) - 4.686035;
  const ws = t => { const p = 610.94 * Math.exp(17.625 * t / (t + 243.04)); return 0.622 * p / (101325 - p); };
  const vent = (ach, vol) => RHO * CP * vol * ach / 3600;
  const matmul = (A, B) => A.map((r, i) => B[0].map((_, j) => r.reduce((s, _, k) => s + A[i][k] * B[k][j], 0)));
  function expm(M) {
    const n = M.length;
    let norm = Math.max(...M.map(r => r.reduce((s, v) => s + Math.abs(v), 0)));
    let sq = Math.max(0, Math.ceil(Math.log2(norm)) + 1);
    const S = M.map(r => r.map(v => v / 2 ** sq));
    let E = S.map((r, i) => r.map((_, j) => (i === j ? 1 : 0)));
    let T = E.map(r => r.slice());
    for (let k = 1; k <= 18; k++) {
      T = matmul(T, S).map(r => r.map(v => v / k));
      E = E.map((r, i) => r.map((v, j) => v + T[i][j]));
    }
    for (let i = 0; i < sq; i++) E = matmul(E, E);
    return E;
  }
  function disc(p, hv, dt, htot) {
    const rr = Math.max(1e-4, p.R_roof - (1 / H_OUT - 1 / (htot || H_OUT)) / p.roof_area);
    const gie = 1 / p.R_ie, gim = 1 / p.R_im, gr = 1 / rr;
    const M = [
      [-(gie + gim + hv) / p.C_i, gim / p.C_i, (gie + hv) / p.C_i, 0, 1 / p.C_i],
      [gim / p.C_m, -(gim + gr) / p.C_m, 0, gr / p.C_m, 0],
      [0, 0, 0, 0, 0], [0, 0, 0, 0, 0], [0, 0, 0, 0, 0],
    ].map(r => r.map(v => v * dt));
    const E = expm(M);
    return [E[0][0], E[0][1], E[1][0], E[1][1], E[0][2], E[0][3], E[0][4], E[1][2], E[1][3], E[1][4]];
  }
  // hours: array of clock hours (0-23) per step
  // window sun by facade: west windows get the afternoon sun, east windows the morning (simplified)
  const orientF = (h, o) => !o ? 1 : o === 'W' ? (h >= 12 ? Math.min(1.8, (h - 12) / 2.5) : 0.15) : (h < 12 ? Math.min(1.8, (12 - h) / 2.5) : 0.15);
  function simulate(w, p, dt, hours, from = 0) {
    if (p.ceiling_panel) return simPanel(w, p, dt, hours, from);
    const n = w.t_out.length, cache = {};
    const mats = (ach, ht) => { const key = ach.toFixed(4) + '|' + ht.toFixed(1); return cache[key] || (cache[key] = disc(p, vent(ach, p.volume), dt, ht)); };
    let ti = p.t_init != null ? p.t_init : w.t_out[0] + 2, tm = p.tm_init != null ? p.tm_init : ti, water = 0, fanSteps = 0;
    const tin = new Float64Array(n), tms = new Float64Array(n), top = new Float64Array(n), fan = new Uint8Array(n);
    for (let k = 0; k < n; k++) {
      tin[k] = ti; tms[k] = tm; top[k] = 0.5 * (ti + tm);
      const night = hours[k] >= 22 || hours[k] < 6;
      let ach = night ? p.ach_night : p.ach_day;
      if (p.fan_smart && w.t_out[k] < ti - p.fan_dT) { ach = Math.max(ach, p.ach_fan); fan[k] = 1; fanSteps++; }
      const uo = w.t_out[k], I = w.solar[k];
      let us = uo + p.alpha_roof * p.roof_solar_factor * I / H_OUT - p.dt_sky, ht = H_OUT, wet = false, tw = 0, he = 0;
      if (p.roof_wet && I > p.mist_solar_min) {
        tw = twb(uo, w.rh_out[k]);
        he = H_C / CPA * LAT * (ws(tw + 0.05) - ws(tw - 0.05)) / 0.1;
        const tenv = (p.alpha_wet * I - H_OUT * p.dt_sky + H_OUT * uo - H_C * (uo - tw) + he * tw) / (H_OUT + he);
        if (tenv < us) { us = tenv; ht = H_OUT + he; wet = true; }
      }
      const [a11, a12, a21, a22, b11, b12, b13, b21, b22, b23] = mats(ach, ht);
      if (wet && k >= from) {
        const rr = p.R_roof - (1 / H_OUT - 1 / ht) / p.roof_area;
        const ts = us - (us - tm) * (1 / (ht * p.roof_area)) / rr;
        water += Math.max(0, H_C * (uo - tw) + he * (ts - tw)) * p.roof_area * dt / LAT;
      }
      const uq = p.g_win * I * p.shade * orientF(hours[k], p.orient) + p.q_internal;
      const ni = a11 * ti + a12 * tm + b11 * uo + b12 * us + b13 * uq;
      tm = a21 * ti + a22 * tm + b21 * uo + b22 * us + b23 * uq;
      ti = ni;
    }
    return { tin, tms, top, fan, water, fanSteps, pumpSteps: 0 };
  }
  // three-node model with the terracotta cool ceiling (port of model._simulate_panel)
  function simPanel(w, p, dt, hours, from = 0) {
    const n = w.t_out.length, cache = {};
    const A_p = p.panel_area, cov = Math.min(A_p / 66, 0.9);
    const Gpc = p.panel_h_conv * A_p, Gpr = p.panel_h_rad * A_p, Gb = p.panel_U_back * A_p, Gw = p.panel_G_water_m2 * A_p, Cp = p.panel_C_m2 * A_p;
    const mats = (ach, htot, on) => {
      const key = ach.toFixed(4) + '|' + htot.toFixed(1) + '|' + on;
      if (cache[key]) return cache[key];
      const rr = Math.max(1e-4, p.R_roof - (1 / H_OUT - 1 / htot) / p.roof_area);
      const gie = 1 / p.R_ie, gim = (1 / p.R_im) * (1 - cov), gr = 1 / rr, hv = vent(ach, p.volume), gw = on ? Gw : 0;
      const M = [
        [-(gie + gim + hv + Gpc) / p.C_i, gim / p.C_i, Gpc / p.C_i, (gie + hv) / p.C_i, 0, 1 / p.C_i, 0],
        [gim / p.C_m, -(gim + gr + Gpr + Gb) / p.C_m, (Gpr + Gb) / p.C_m, 0, gr / p.C_m, 0, 0],
        [Gpc / Cp, (Gpr + Gb) / Cp, -(Gpc + Gpr + Gb + gw) / Cp, 0, 0, 0, gw / Cp],
        [0, 0, 0, 0, 0, 0, 0], [0, 0, 0, 0, 0, 0, 0], [0, 0, 0, 0, 0, 0, 0], [0, 0, 0, 0, 0, 0, 0],
      ].map(r => r.map(v => v * dt));
      const E = expm(M);
      return (cache[key] = [E[0].slice(0, 7), E[1].slice(0, 7), E[2].slice(0, 7)]);
    };
    let ti = p.t_init != null ? p.t_init : w.t_out[0] + 2, tm = p.tm_init != null ? p.tm_init : ti, tp = tm, water = 0, pumpSteps = 0;
    const top = new Float64Array(n), tin = new Float64Array(n), tms = new Float64Array(n);
    for (let k = 0; k < n; k++) {
      const mrt = p.panel_view * tp + (1 - p.panel_view) * tm;
      top[k] = 0.5 * (ti + mrt); tin[k] = ti; tms[k] = tm;
      const night = hours[k] >= 22 || hours[k] < 6;
      let ach = night ? p.ach_night : p.ach_day;
      if (p.fan_smart && w.t_out[k] < ti - p.fan_dT) ach = Math.max(ach, p.ach_fan);
      const uo = w.t_out[k], I = w.solar[k], tw = twb(uo, w.rh_out[k]), twat = tw + p.tower_approach;
      let us = uo + p.alpha_roof * p.roof_solar_factor * I / H_OUT - p.dt_sky, ht = H_OUT, wet = false, he = 0;
      if (p.roof_wet && I > p.mist_solar_min) {
        he = H_C / CPA * LAT * (ws(tw + 0.05) - ws(tw - 0.05)) / 0.1;
        const tenv = (p.alpha_wet * I - H_OUT * p.dt_sky + H_OUT * uo - H_C * (uo - tw) + he * tw) / (H_OUT + he);
        if (tenv < us) { us = tenv; ht = H_OUT + he; wet = true; }
      }
      const on = twat < tp - 0.5 && top[k] > p.panel_on_above;
      if (k >= from) {
        if (on) { water += 1.2 * Gw * (tp - twat) * dt / LAT; pumpSteps++; }
        if (wet) {
          const rr = p.R_roof - (1 / H_OUT - 1 / ht) / p.roof_area, ts = us - (us - tm) * (1 / (ht * p.roof_area)) / rr;
          water += Math.max(0, H_C * (uo - tw) + he * (ts - tw)) * p.roof_area * dt / LAT;
        }
      }
      const [r0, r1, r2] = mats(ach, ht, on);
      const uq = p.g_win * I * p.shade * orientF(hours[k], p.orient) + p.q_internal, u = [uo, us, uq, twat];
      const f = r => r[0] * ti + r[1] * tm + r[2] * tp + r[3] * u[0] + r[4] * u[1] + r[5] * u[2] + r[6] * u[3];
      const a = f(r0), b = f(r1), c = f(r2);
      ti = a; tm = b; tp = c;
    }
    return { top, tin, tms, water, pumpSteps };
  }
  function imacLimit(t_out, stepsPerDay) {
    const days = Math.floor(t_out.length / stepsPerDay);
    let s = 0;
    for (let d = 0; d < days; d++) { let m = 0; for (let k = 0; k < stepsPerDay; k++) m += t_out[d * stepsPerDay + k]; s += m / stepsPerDay; }
    const trm = Math.min(31, Math.max(12.5, s / days));
    return 0.54 * trm + 12.83 + 2.4;
  }
  function metrics(top, hours, from, lim, stepH) {
    let peak = -1e9, nightSum = 0, nightN = 0, hrs = 0, nhrs = 0, dh = 0;
    for (let k = from; k < top.length; k++) {
      const v = top[k], night = hours[k] >= 22 || hours[k] < 7, ex = Math.max(0, v - lim);
      if (v > peak) peak = v;
      if (night) { nightSum += v; nightN++; }
      if (ex > 0) { hrs += stepH; if (night) nhrs += stepH; }
      dh += ex * stepH;
    }
    return { peak, night: nightSum / nightN, hrs, nhrs, dh };
  }
  const FIXES = [
    { id: 'cool_roof', name: 'Cool roof coating', cost: 1800, life: 5, w: 0, apply: p => ({ ...p, alpha_roof: Math.min(p.alpha_roof, 0.30) }),
      how: 'White reflective coating: the roof absorbs ~30 % of sunlight instead of ~75 %.' },
    { id: 'bamboo_roof_shade', name: 'Ventilated bamboo roof shade', cost: 4200, life: 4, w: 0, apply: p => ({ ...p, roof_solar_factor: p.roof_solar_factor * 0.30 }),
      how: 'Bamboo mats on a light frame block ~70 % of sun; the air gap carries the heat away.' },
    { id: 'bamboo_chik', name: 'External bamboo chik', cost: 1200, life: 3, w: 0, apply: p => ({ ...p, shade: p.shade * 0.40 }),
      how: 'Outside blind stops ~60 % of direct sun before it reaches the glass.' },
    { id: 'smart_flush', name: 'Smart auto-flush (sensor-run fan)', cost: 2800, life: 10, w: 45, h: 11, apply: p => ({ ...p, fan_smart: true, ach_fan: 8, fan_dT: 1 }),
      how: '300 mm exhaust fan and louvred door transom, switched on by the controller whenever outdoor air is cooler than the room.' },
    { id: 'over_deck_insulation', name: 'Over-deck insulation (50 mm XPS)', cost: 7200, life: 25, w: 0, apply: p => ({ ...p, R_roof: p.R_roof + 1.5 / p.roof_area }),
      how: 'Insulation board under a screed adds ~1.5 m²K/W to the roof slab.' },
    { id: 'cool_ceiling', name: 'Terracotta cool ceiling (Pro)', cost: 10600, life: 12, w: 20, h: 22, upkeep: 300, pro: true,
      apply: p => ({ ...p, ceiling_panel: true, panel_area: 6 }),
      how: '6 m² terracotta radiant panel over the bed, fed by water from a shared rooftop evaporative cooler. No compressor; the water is never colder than the wet-bulb, so the panel cannot drip.' },
    { id: 'mist_roof', name: 'Solar mist roof (heatwave add-on)', cost: 3800, life: 7, w: 0, apply: p => ({ ...p, roof_wet: true }),
      how: 'Solar pump mists the cool roof while the sun is on it; evaporation outside the room pulls heat from the slab. ~40 L water a day.' },
  ];
  const TARIFF = 8, NIGHTS = 120, HRS = 8;
  function tenYear(sel) {
    let capital = 0, renew = 0, w = 0;
    for (const f of FIXES.filter(f => sel.has(f.id))) { capital += f.cost; renew += Math.floor((10 - 1e-9) / f.life) * f.cost; w += f.w; }
    const energy = w / 1000 * HRS * NIGHTS * TARIFF * 10;
    return { capital, renew, energy, total: capital + renew + energy, w };
  }
  const AC = { capital: 40000, energy: 1.0 * HRS * NIGHTS * TARIFF * 10, renew: 10000, w: 1000 };
  AC.total = AC.capital + AC.energy + AC.renew;
  // ---- in-browser calibration: Nelder-Mead in log space on the 7 uncertain parameters
  const BOUNDS = { R_ie: [0.005, 0.2], R_im: [0.0005, 0.02], R_roof: [0.005, 0.2], C_i: [5e4, 2e6], C_m: [1e6, 5e7], alpha_roof: [0.2, 0.95], g_win: [0.05, 3] };
  const FREE = Object.keys(BOUNDS);
  function calibrate(log0, base, onProgress) {
    // loggers report readings at instants; the model holds each input over a step, so use step-mean (midpoint) inputs
    const mid = a => a ? a.map((v, i) => i < a.length - 1 ? (v + a[i + 1]) / 2 : v) : a;
    const log = { ...log0, t_out: mid(log0.t_out), solar: mid(log0.solar), rh_out: mid(log0.rh_out) };
    const n = log.t_out.length, dt = log.step_min * 60, hours = log.hours, warm = Math.round(24 * 60 / log.step_min);
    const useS = Array.isArray(log.t_surface) && log.t_surface.some(v => v != null && !isNaN(v));
    const lo = FREE.map(k => Math.log(BOUNDS[k][0])), hi = FREE.map(k => Math.log(BOUNDS[k][1]));
    const toP = x => { const q = { ...base, t_init: log.t_in[0], tm_init: useS ? log.t_surface[0] : log.t_in[0] }; FREE.forEach((k, i) => q[k] = Math.exp(Math.min(hi[i], Math.max(lo[i], x[i])))); return q; };
    const sse = x => { const r = simulate(log, toP(x), dt, hours); let e = 0; for (let k = warm; k < n; k++) { const d = r.tin[k] - log.t_in[k]; e += d * d; if (useS) { const ds = r.tms[k] - log.t_surface[k]; e += ds * ds; } } return e; };
    let simplex = [FREE.map(k => Math.log(Math.min(BOUNDS[k][1] * 0.99, Math.max(BOUNDS[k][0] * 1.01, base[k]))))];
    for (let i = 0; i < FREE.length; i++) { const v = simplex[0].slice(); v[i] += 0.35; simplex.push(v); }
    let f = simplex.map(sse);
    for (let it = 0; it < 900; it++) {
      const ord = f.map((v, i) => [v, i]).sort((a, b) => a[0] - b[0]).map(z => z[1]);
      simplex = ord.map(i => simplex[i]); f = ord.map(i => f[i]);
      const m = simplex.length - 1, c = simplex[0].map((_, j) => simplex.slice(0, m).reduce((s, v) => s + v[j], 0) / m);
      const xr = c.map((v, j) => v + (v - simplex[m][j])), fr = sse(xr);
      if (fr < f[0]) { const xe = c.map((v, j) => v + 2 * (v - simplex[m][j])), fe = sse(xe); if (fe < fr) { simplex[m] = xe; f[m] = fe; } else { simplex[m] = xr; f[m] = fr; } }
      else if (fr < f[m - 1]) { simplex[m] = xr; f[m] = fr; }
      else { const xc = c.map((v, j) => v + 0.5 * (simplex[m][j] - v)), fc = sse(xc);
        if (fc < f[m]) { simplex[m] = xc; f[m] = fc; } else { for (let i = 1; i <= m; i++) { simplex[i] = simplex[i].map((v, j) => simplex[0][j] + 0.5 * (v - simplex[0][j])); f[i] = sse(simplex[i]); } } }
      if (onProgress && it % 60 === 0) onProgress(it / 900, Math.sqrt(f[0] / ((n - warm) * (useS ? 2 : 1))));
    }
    const best = toP(simplex[0]), r = simulate(log, best, dt, hours);
    let s2 = 0, sb = 0, sm = 0, cnt = 0;
    for (let k = warm; k < n; k++) { const d = log.t_in[k] - r.tin[k]; s2 += d * d; sb += d; sm += log.t_in[k]; cnt++; }
    const rmse = Math.sqrt(s2 / Math.max(cnt - FREE.length, 1)), mean = sm / cnt;
    return { params: best, sim: r, sse: f[0], rmse, cv: 100 * rmse / mean, nmbe: 100 * sb / (Math.max(cnt - FREE.length, 1) * mean), usedSurface: useS };
  }
  return { simulate, imacLimit, metrics, FIXES, tenYear, AC, calibrate, BOUNDS };
})();
if (typeof module !== 'undefined') module.exports = CT;
