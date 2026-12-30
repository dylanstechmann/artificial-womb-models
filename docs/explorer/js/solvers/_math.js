/**
 * Shared pure-float64 numerical primitives for the artificial-womb-models Live Explorer.
 * 1:1 port of core routines in src/wombmodels/physics/_fitting.py.
 * Zero external dependencies.
 */

export const LN10 = Math.log(10.0);
export const GOLDEN_PHI = (Math.sqrt(5.0) - 1.0) / 2.0;

const DAVENPORT_EXP_HIGH = 12.0;
const DAVENPORT_EXP_LOW = -30.0;
const DAVENPORT_POW12 = 10.0 ** 12.0;

export function clamp(value, low, high) {
  return value < low ? low : value > high ? high : value;
}

export function validateFinite(value, name, { nonneg = false, positive = false, maxAbs = null } = {}) {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new RangeError(`${name} must be finite numeric: ${String(value)}`);
  }
  if (positive && value <= 0.0) {
    throw new RangeError(`${name} must be positive finite: ${value}`);
  }
  if (nonneg && value < 0.0) {
    throw new RangeError(`${name} must be finite and non-negative: ${value}`);
  }
  if (maxAbs !== null && Math.abs(value) > maxAbs) {
    throw new RangeError(`${name} exceeds bound (${maxAbs}): ${value}`);
  }
  return value;
}

/**
 * High-precision IEEE-754 float64 complementary error function erfc(x).
 * Uses convergent Maclaurin series for |x| < 1.8 and modified Lentz
 * continued fraction for |x| >= 1.8; accurate to ~2e-16 for all real x.
 */
export function erfc(x) {
  if (!Number.isFinite(x)) {
    return x > 0 ? 0.0 : x < 0 ? 2.0 : Number.NaN;
  }
  if (x < 0.0) {
    return 2.0 - erfc(-x);
  }
  if (x === 0.0) {
    return 1.0;
  }
  if (x > 27.5) {
    return 0.0;
  }
  const INV_SQRT_PI = 1.0 / Math.sqrt(Math.PI);
  if (x < 1.8) {
    // erf(x) = (2/sqrt(pi)) * exp(-x^2) * sum_{n=0..inf} (2^n * x^(2n+1)) / (1*3*5*...*(2n+1))
    const x2 = x * x;
    let term = x;
    let sum = term;
    for (let n = 1; n <= 60; n++) {
      term *= (2.0 * x2) / (2.0 * n + 1.0);
      sum += term;
      if (Math.abs(term) <= 1e-16 * Math.abs(sum)) {
        break;
      }
    }
    const erfVal = 2.0 * INV_SQRT_PI * Math.exp(-x2) * sum;
    return Math.max(0.0, 1.0 - erfVal);
  }
  // Continued fraction: erfc(x) = (exp(-x^2) / (sqrt(pi) * x)) * (1 / (1 + (1/2)/(x^2 + (2/2)/(1 + (3/2)/(x^2 + ...)))))
  // Equivalently: erfc(x) = (exp(-x^2) / sqrt(pi)) * (1 / (x + (1/2)/(x + (2/2)/(x + (3/2)/(x + ...)))))
  const TINY = 1e-300;
  let b = x;
  let c = 1.0 / TINY;
  let d = 1.0 / b;
  let h = d;
  for (let i = 1; i <= 120; i++) {
    const an = 0.5 * i;
    d = b + an * d;
    if (Math.abs(d) < TINY) d = TINY;
    c = b + an / c;
    if (Math.abs(c) < TINY) c = TINY;
    d = 1.0 / d;
    const del = d * c;
    h *= del;
    if (Math.abs(del - 1.0) <= 1e-16) {
      break;
    }
  }
  return INV_SQRT_PI * Math.exp(-x * x) * h;
}

function davenportTermAndDeriv(ph, cCo2, pk1) {
  const expArg = ph - pk1;
  if (expArg > DAVENPORT_EXP_HIGH) {
    const term = cCo2 * DAVENPORT_POW12 * (1.0 + LN10 * (expArg - DAVENPORT_EXP_HIGH));
    return [term, cCo2 * DAVENPORT_POW12 * LN10];
  }
  if (expArg < DAVENPORT_EXP_LOW) {
    return [0.0, 0.0];
  }
  const term = cCo2 * (10.0 ** expArg);
  return [term, LN10 * term];
}

/**
 * Unvalidated inner Davenport buffer solver kernel (1:1 port of _solve_davenport_buffer_ph_core).
 * Solves: c_CO2 * 10^(pH - pK1') + beta * (pH - pH_ref) - target = 0.
 * Returns [pH, hco3_mM].
 */
export function solveDavenportBufferPhCore(
  cCo2,
  target,
  phR,
  beta,
  pk1,
  tol = 1e-13,
  maxIter = 80,
  minPh = 1.0,
  maxPh = 13.0,
) {
  if (cCo2 === 0.0) {
    let ph0 = phR + target / beta;
    if (minPh !== null && ph0 < minPh) ph0 = minPh;
    if (maxPh !== null && ph0 > maxPh) ph0 = maxPh;
    if (!Number.isFinite(ph0)) {
      throw new RangeError("Davenport pH root is outside finite float range");
    }
    return [ph0, 0.0];
  }

  let lo = phR - 2.0;
  let hi = phR + 1.0;
  if (minPh !== null) {
    lo = Math.max(minPh, Math.min(phR, maxPh !== null ? maxPh : phR) - 2.0);
  }
  if (maxPh !== null) {
    hi = Math.min(maxPh, Math.max(phR, minPh !== null ? minPh : phR) + 1.0);
  }
  if (lo >= hi) {
    if (minPh !== null) {
      lo = minPh;
      hi = maxPh !== null ? maxPh : minPh + 1.0;
    } else if (maxPh !== null) {
      lo = maxPh - 2.0;
      hi = maxPh;
    }
  }

  let [tLo] = davenportTermAndDeriv(lo, cCo2, pk1);
  let fLo = tLo + beta * (lo - phR) - target;
  for (let i = 0; i < 40; i++) {
    if (fLo <= 0.0 || (minPh !== null && lo <= minPh)) break;
    const stepLo = Math.max(2.0, Math.abs(fLo) / beta);
    let trial = minPh !== null ? Math.max(minPh, lo - stepLo) : lo - stepLo;
    let [term] = davenportTermAndDeriv(trial, cCo2, pk1);
    let value = term + beta * (trial - phR) - target;
    if (minPh === null && !Number.isFinite(value)) {
      trial = lo - Math.max(2.0, Math.abs(lo - phR));
      [term] = davenportTermAndDeriv(trial, cCo2, pk1);
      value = term + beta * (trial - phR) - target;
    }
    lo = trial;
    fLo = value;
  }

  let [tHi] = davenportTermAndDeriv(hi, cCo2, pk1);
  let fHi = tHi + beta * (hi - phR) - target;
  for (let i = 0; i < 40; i++) {
    if (fHi >= 0.0 || (maxPh !== null && hi >= maxPh)) break;
    const stepHi = Math.max(1.0, Math.abs(fHi) / beta);
    let trial = maxPh !== null ? Math.min(maxPh, hi + stepHi) : hi + stepHi;
    let [term] = davenportTermAndDeriv(trial, cCo2, pk1);
    let value = term + beta * (trial - phR) - target;
    if (maxPh === null && !Number.isFinite(value)) {
      trial = hi + Math.max(1.0, Math.abs(hi - phR));
      [term] = davenportTermAndDeriv(trial, cCo2, pk1);
      value = term + beta * (trial - phR) - target;
    }
    hi = trial;
    fHi = value;
  }

  if (!Number.isFinite(lo) || !Number.isFinite(hi) || !Number.isFinite(fLo) || !Number.isFinite(fHi) || fLo > 0.0 || fHi < 0.0) {
    throw new RangeError(`Failed to bracket Davenport pH root at c_co2=${cCo2}`);
  }

  let ph = clamp(phR, lo, hi);
  const residScale = Math.max(tol, 1e-12 * Math.max(1.0, Math.abs(target)));
  for (let iter = 0; iter < maxIter; iter++) {
    const [term, dterm] = davenportTermAndDeriv(ph, cCo2, pk1);
    const fVal = term + beta * (ph - phR) - target;
    if (Math.abs(fVal) <= tol) {
      return [ph, Math.max(0.0, term)];
    }
    if (fVal < 0.0) {
      lo = ph;
    } else {
      hi = ph;
    }
    const dfVal = dterm + beta;
    let cand = ph - fVal / dfVal;
    if (cand === ph) {
      return [ph, Math.max(0.0, term)];
    }
    if (cand <= lo || cand >= hi || !Number.isFinite(cand)) {
      cand = 0.5 * (lo + hi);
    }
    if (Math.abs(cand - ph) <= 1e-14 * Math.max(1.0, Math.abs(ph))) {
      const [termC, dtermC] = davenportTermAndDeriv(cand, cCo2, pk1);
      const fC = termC + beta * (cand - phR) - target;
      const ulpFloorC = 8.0 * Math.abs(dtermC + beta) * Number.EPSILON * Math.max(1.0, Math.abs(cand));
      if (Math.abs(fC) <= Math.max(residScale, ulpFloorC)) {
        return [cand, Math.max(0.0, termC)];
      }
    }
    ph = cand;
  }

  const [termF, dtermF] = davenportTermAndDeriv(ph, cCo2, pk1);
  const fFinal = termF + beta * (ph - phR) - target;
  const finalTol = Math.max(
    1e-11 * Math.max(1.0, Math.abs(target)),
    8.0 * Math.abs(dtermF + beta) * Number.EPSILON * Math.max(1.0, Math.abs(ph)),
  );
  if (!Number.isFinite(fFinal) || Math.abs(fFinal) > finalTol) {
    throw new RangeError(`Davenport pH Newton failed to converge (residual=${fFinal})`);
  }
  return [ph, Math.max(0.0, termF)];
}

export function solveDavenportBufferPh(
  cCo2mM,
  targetHco3mM,
  phRef,
  betaMmPerPh,
  pk1Prime = 6.10,
  { tol = 1e-13, maxIter = 80, minPh = 1.0, maxPh = 13.0 } = {},
) {
  const cCo2 = validateFinite(cCo2mM, "c_co2_mM", { nonneg: true, maxAbs: 1e6 });
  const target = validateFinite(targetHco3mM, "target_hco3_mM", { maxAbs: 2e6 });
  const phR = validateFinite(phRef, "ph_ref", { positive: true, maxAbs: 14.0 });
  const beta = validateFinite(betaMmPerPh, "beta_mM_per_pH", { positive: true, maxAbs: 1e6 });
  const pk1 = validateFinite(pk1Prime, "pk1_prime", { positive: true, maxAbs: 14.0 });
  return solveDavenportBufferPhCore(cCo2, target, phR, beta, pk1, tol, maxIter, minPh, maxPh);
}

/**
 * Dense linear solver A x = b via Gaussian elimination with partial pivoting.
 */
export function solveDenseLinear(matrix, rhs, pivotTol = 1e-14) {
  const n = matrix.length;
  if (n === 0 || rhs.length !== n) {
    throw new RangeError("solveDenseLinear requires non-empty square matrix matching rhs");
  }
  const aug = new Array(n);
  let scale = 0.0;
  for (let i = 0; i < n; i++) {
    const row = new Float64Array(n + 1);
    for (let j = 0; j < n; j++) {
      const v = matrix[i][j];
      if (!Number.isFinite(v)) throw new RangeError(`Non-finite matrix[${i}][${j}]`);
      if (Math.abs(v) > scale) scale = Math.abs(v);
      row[j] = v;
    }
    if (!Number.isFinite(rhs[i])) throw new RangeError(`Non-finite rhs[${i}]`);
    row[n] = rhs[i];
    aug[i] = row;
  }
  if (scale === 0.0) {
    throw new RangeError("Singular zero matrix in solveDenseLinear");
  }
  const minPivot = pivotTol * scale;
  for (let col = 0; col < n; col++) {
    let pivRow = col;
    let pivAbs = Math.abs(aug[col][col]);
    for (let r = col + 1; r < n; r++) {
      const av = Math.abs(aug[r][col]);
      if (av > pivAbs) {
        pivAbs = av;
        pivRow = r;
      }
    }
    if (pivAbs <= minPivot) {
      throw new RangeError(`Singular linear system at column ${col}`);
    }
    if (pivRow !== col) {
      const tmp = aug[col];
      aug[col] = aug[pivRow];
      aug[pivRow] = tmp;
    }
    const rowC = aug[col];
    const invPiv = 1.0 / rowC[col];
    for (let r = col + 1; r < n; r++) {
      const rowR = aug[r];
      const factor = rowR[col] * invPiv;
      if (factor === 0.0) continue;
      rowR[col] = 0.0;
      for (let j = col + 1; j <= n; j++) {
        rowR[j] -= factor * rowC[j];
      }
    }
  }
  const sol = new Array(n).fill(0.0);
  for (let i = n - 1; i >= 0; i--) {
    const rowI = aug[i];
    let acc = rowI[n];
    for (let j = i + 1; j < n; j++) {
      acc -= rowI[j] * sol[j];
    }
    const val = acc / rowI[i];
    if (!Number.isFinite(val)) throw new RangeError(`Non-finite solution at index ${i}`);
    sol[i] = val;
  }
  return sol;
}

/**
 * Real symmetric Jacobi eigendecomposition (1:1 port of symmetric_jacobi_eigen).
 * Returns { eigenvalues, eigenvectors } sorted by descending eigenvalue.
 */
export function symmetricJacobiEigen(matrix, tol = 1e-14, maxSweeps = 100) {
  const n = matrix.length;
  if (n === 0) throw new RangeError("symmetricJacobiEigen requires non-empty square matrix");
  const a = Array.from({ length: n }, (_, i) => Array.from({ length: n }, (_, j) => Number(matrix[i][j])));
  let maxAbs = 0.0;
  for (let i = 0; i < n; i++) {
    for (let j = 0; j < n; j++) {
      if (!Number.isFinite(a[i][j])) throw new RangeError("Non-finite matrix entry");
      if (Math.abs(a[i][j]) > maxAbs) maxAbs = Math.abs(a[i][j]);
    }
  }
  const v = Array.from({ length: n }, (_, i) => Array.from({ length: n }, (_, j) => (i === j ? 1.0 : 0.0)));
  if (maxAbs === 0.0) {
    return { eigenvalues: new Array(n).fill(0.0), eigenvectors: v };
  }
  const symTol = 1e-10 * maxAbs;
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      if (Math.abs(a[i][j] - a[j][i]) > symTol) {
        throw new RangeError(`Matrix is not symmetric at (${i},${j})`);
      }
      const avg = 0.5 * (a[i][j] + a[j][i]);
      a[i][j] = avg;
      a[j][i] = avg;
    }
  }
  if (n === 1) {
    return { eigenvalues: [a[0][0]], eigenvectors: v };
  }

  const maxRot = maxSweeps * Math.floor((n * (n - 1)) / 2);
  let converged = false;
  for (let rot = 0; rot <= maxRot; rot++) {
    let p = 0;
    let q = 1;
    let maxOff = Math.abs(a[0][1]);
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        const val = Math.abs(a[i][j]);
        if (val > maxOff) {
          maxOff = val;
          p = i;
          q = j;
        }
      }
    }
    let diagScale = 0.0;
    for (let i = 0; i < n; i++) {
      if (Math.abs(a[i][i]) > diagScale) diagScale = Math.abs(a[i][i]);
    }
    const refScale = diagScale > maxAbs ? diagScale : maxAbs;
    if (maxOff <= tol * refScale) {
      converged = true;
      break;
    }
    const apq = a[p][q];
    if (apq === 0.0) {
      converged = true;
      break;
    }
    const app = a[p][p];
    const aqq = a[q][q];
    const tau = (aqq - app) / (2.0 * apq);
    let t;
    if (Math.abs(tau) > 1e8) {
      t = 0.5 / tau;
    } else {
      const sign = tau >= 0.0 ? 1.0 : -1.0;
      t = sign / (Math.abs(tau) + Math.hypot(1.0, tau));
    }
    const c = 1.0 / Math.hypot(1.0, t);
    const s = t * c;
    const rho = s / (1.0 + c);

    a[p][p] = app - t * apq;
    a[q][q] = aqq + t * apq;
    a[p][q] = 0.0;
    a[q][p] = 0.0;

    for (let k = 0; k < n; k++) {
      if (k === p || k === q) continue;
      const akp = a[k][p];
      const akq = a[k][q];
      const newKp = akp - s * (akq + rho * akp);
      const newKq = akq + s * (akp - rho * akq);
      a[k][p] = newKp;
      a[p][k] = newKp;
      a[k][q] = newKq;
      a[q][k] = newKq;
    }
    for (let k = 0; k < n; k++) {
      const vkp = v[k][p];
      const vkq = v[k][q];
      v[k][p] = vkp - s * (vkq + rho * vkp);
      v[k][q] = vkq + s * (vkp - rho * vkq);
    }
  }
  if (!converged) {
    throw new RangeError("symmetricJacobiEigen did not converge");
  }
  const order = Array.from({ length: n }, (_, i) => i).sort((i, j) => a[j][j] - a[i][i]);
  const eigenvalues = order.map((idx) => a[idx][idx]);
  const eigenvectors = Array.from({ length: n }, (_, r) => order.map((c) => v[r][c]));
  return { eigenvalues, eigenvectors };
}

export function goldenSection1D(scoreFn, lo, hi, { nGrid = 48, nIter = 42 } = {}) {
  const gridVals = [];
  const gridScores = [];
  let bestIdx = 0;
  let bestScore = Number.POSITIVE_INFINITY;
  for (let i = 0; i <= nGrid; i++) {
    const x = lo + ((hi - lo) * i) / nGrid;
    const s = scoreFn(x);
    gridVals.push(x);
    gridScores.push(s);
    if (Number.isFinite(s) && s < bestScore) {
      bestScore = s;
      bestIdx = i;
    }
  }
  let a = gridVals[Math.max(0, bestIdx - 1)];
  let b = gridVals[Math.min(nGrid, bestIdx + 1)];
  let c = b - GOLDEN_PHI * (b - a);
  let d = a + GOLDEN_PHI * (b - a);
  let fc = scoreFn(c);
  let fd = scoreFn(d);
  for (let it = 0; it < nIter; it++) {
    if (fc < fd) {
      b = d;
      d = c;
      fd = fc;
      c = b - GOLDEN_PHI * (b - a);
      fc = scoreFn(c);
    } else {
      a = c;
      c = d;
      fc = fd;
      d = a + GOLDEN_PHI * (b - a);
      fd = scoreFn(d);
    }
  }
  const bestX = 0.5 * (a + b);
  const bestS = scoreFn(bestX);
  return gridScores[bestIdx] < bestS ? gridVals[bestIdx] : bestX;
}
