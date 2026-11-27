"""Finite-size check of the U/t ~ 4.3 level crossing seen on the 3x2 Fermi-Hubbard ladder.

Repeats the notebook's Section A sweep (same Hamiltonian, same conventions: periodic legs,
open rungs, half filling, mu = U/2, JW sign rule with the up block in bits 0..L-1 and the
down block in bits L..2L-1) on 3x2, 4x2 and 5x2 ladders, and writes:

  figuras/fermi_hubbard_tamano_finito.png          double occupancy, charge gap, spin gap, rung S^z S^z
  figuras/fermi_hubbard_niveles_una_particula.png  U=0 single-particle levels: open vs. closed shell

Plot text is in Spanish (it goes into the Spanish write-up in Informe_tecnico/).
Runtime: ~3-5 min, dominated by the 5x2 ladder (63 504-dim half-filling sector).

    venv/bin/python fermi_hubbard_tamano_finito.py
"""
import os
from itertools import combinations

import matplotlib.pyplot as plt
import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import eigsh

T_HOP = 1.0
U_GRID = np.round(np.arange(0.25, 8.0001, 0.25), 2)  # U=0 skipped: degenerate ground state
LATTICES = [3, 4, 5]  # leg length LX; LY = 2 always
COLORS = {3: "#2a78d6", 4: "#eb6834", 5: "#1baf7a"}
MARKERS = {3: "o", 4: "s", 5: "^"}


def lattice(lx, ly=2):
    idx = lambda x, y: y * lx + x
    legs = [(idx(x, y), idx((x + 1) % lx, y)) for y in range(ly) for x in range(lx)]
    rungs = [(idx(x, 0), idx(x, 1)) for x in range(lx)]
    return lx * ly, legs, rungs


def single_particle_levels(L, bonds):
    A = np.zeros((L, L))
    for a, b in bonds:
        A[a, b] = A[b, a] = -T_HOP
    return np.sort(np.linalg.eigvalsh(A))


def popcount(arr):
    arr = arr.copy()
    c = np.zeros_like(arr)
    while np.any(arr):
        c += arr & 1
        arr >>= 1
    return c


class Sector:
    """Fixed (N_up, N_down) sector: sparse hopping matrix + diagonal n_int / n_tot."""

    def __init__(self, L, bonds, n_up, n_dn):
        ups = [sum(1 << o for o in occ) for occ in combinations(range(L), n_up)]
        dns = [sum(1 << o for o in occ) for occ in combinations(range(L), n_dn)]
        basis = np.sort(np.array([u | (d << L) for u in ups for d in dns], dtype=np.int64))
        self.L, self.basis = L, basis
        rows, cols, vals = [], [], []
        for a, b in bonds:
            for shift in (0, L):
                for p, q in ((a + shift, b + shift), (b + shift, a + shift)):
                    ok = ((basis >> q) & 1).astype(bool) & ~((basis >> p) & 1).astype(bool)
                    s = basis[ok]
                    sign = (-1) ** (popcount(s & ((1 << q) - 1)) & 1)
                    s1 = s & ~np.int64(1 << q)
                    sign = sign * (-1) ** (popcount(s1 & ((1 << p) - 1)) & 1)
                    s2 = s1 | np.int64(1 << p)
                    rows.append(np.searchsorted(basis, s2))
                    cols.append(np.nonzero(ok)[0])
                    vals.append(sign)
        n = len(basis)
        self.hop = coo_matrix(
            (np.concatenate(vals).astype(float), (np.concatenate(rows), np.concatenate(cols))),
            shape=(n, n),
        ).tocsr()
        self.up = np.array([(basis >> i) & 1 for i in range(L)])  # (L, dim)
        self.dn = np.array([(basis >> (i + L)) & 1 for i in range(L)])
        self.n_int = (self.up * self.dn).sum(axis=0)
        self.n_tot = np.full(n, n_up + n_dn)

    def ground(self, U, mu):
        H = -T_HOP * self.hop + diags(U * self.n_int - mu * self.n_tot)
        e, v = eigsh(H, k=1, which="SA", tol=1e-10)
        return e[0], v[:, 0]


def sweep(lx):
    L, legs, rungs = lattice(lx)
    bonds = legs + rungs
    h = L // 2
    half = Sector(L, bonds, h, h)
    plus, minus, sz1 = Sector(L, bonds, h + 1, h), Sector(L, bonds, h - 1, h), Sector(L, bonds, h + 1, h - 1)
    sz = 0.5 * (half.up - half.dn)  # (L, dim)

    def point(U):
        mu = U / 2
        e0, psi = half.ground(U, mu)
        p = psi ** 2
        return dict(
            docc=(p * half.n_int).sum() / L,
            dc=plus.ground(U, mu)[0] + minus.ground(U, mu)[0] - 2 * e0,
            ds=sz1.ground(U, mu)[0] - e0,
            rung=np.mean([(p * sz[a] * sz[b]).sum() for a, b in rungs]),
            leg=np.mean([(p * sz[a] * sz[b]).sum() for a, b in legs]),
        )

    res = {k: [] for k in ("docc", "dc", "ds", "rung", "leg")}
    for U in U_GRID:
        for k, v in point(U).items():
            res[k].append(v)
    res = {k: np.array(v) for k, v in res.items()}

    # Level crossing: bisect on the spin gap switching on (Delta_s = 0 <-> triplet ground state).
    crossing = None
    zero = res["ds"] < 1e-6
    if zero[0] and not zero.all():
        i = np.argmax(~zero)
        lo, hi = U_GRID[i - 1], U_GRID[i]
        for _ in range(14):
            mid = 0.5 * (lo + hi)
            d = sz1.ground(mid, mid / 2)[0] - half.ground(mid, mid / 2)[0]
            lo, hi = (mid, hi) if d < 1e-6 else (lo, mid)
        crossing = 0.5 * (lo + hi)
    res["crossing"] = crossing
    res["levels"] = single_particle_levels(L, bonds)
    res["L"], res["dim"] = L, half.hop.shape[0]
    return res


def main():
    os.makedirs("figuras", exist_ok=True)
    results = {}
    for lx in LATTICES:
        results[lx] = r = sweep(lx)
        print(f"\n{lx}x2  (L={r['L']}, dim half-filling={r['dim']})")
        print("  single-particle levels:", np.round(r["levels"], 3))
        print("  crossing U/t:", None if r["crossing"] is None else round(r["crossing"], 3))
        for U in (0.5, 1.0, 2.0, 3.0, 4.0, 4.5, 5.0, 6.0, 8.0):
            i = int(np.argmin(abs(U_GRID - U)))
            print(f"  U={U:3.1f} D={r['docc'][i]:.3f} Dc={r['dc'][i]:.3f} Ds={r['ds'][i]:.3f} "
                  f"rung={r['rung'][i]:+.3f} leg={r['leg'][i]:+.3f}")

    plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False,
                         "axes.grid": True, "grid.alpha": 0.25, "grid.linewidth": 0.6})

    # --- Figure 1: observables vs U/t, the three ladders overlaid ---
    fig, axes = plt.subplots(2, 2, figsize=(11, 8))
    panels = [("docc", "Doble ocupación", r"$\langle n_\uparrow n_\downarrow\rangle$"),
              ("dc", r"Brecha de carga $\Delta_c$", r"$\Delta_c\,/\,t$"),
              ("ds", r"Brecha de espín $\Delta_s$", r"$\Delta_s\,/\,t$"),
              ("rung", "Correlación de espín en el peldaño", r"$\langle S^z_{x,0} S^z_{x,1}\rangle$")]
    for ax, (key, title, ylabel) in zip(axes.flat, panels):
        for lx, r in results.items():
            ax.plot(U_GRID, r[key], color=COLORS[lx], marker=MARKERS[lx], ms=4, lw=2,
                    label=f"{lx}×2 ({r['L']} sitios)")
            if r["crossing"] is not None:
                ax.axvline(r["crossing"], color=COLORS[lx], ls="--", lw=1, alpha=0.7)
        ax.set_title(title, fontsize=11, loc="left")
        ax.set_xlabel("U/t")
        ax.set_ylabel(ylabel)
    axes[1, 1].axhline(0, color="0.4", lw=0.8)
    for lx, r in results.items():
        if r["crossing"] is not None:
            axes[1, 1].annotate(f"cruce {lx}×2\nU/t ≈ {r['crossing']:.2f}",
                                xy=(r["crossing"], -0.03), xytext=(r["crossing"] + 0.12, -0.035),
                                fontsize=8, color="0.25")
    axes[0, 0].legend(frameon=False)
    fig.suptitle("Fermi-Hubbard a llenado medio: el cruce de niveles depende del tamaño del cúmulo\n"
                 "(líneas punteadas: cruce triplete → singlete; 4×2 no tiene)", fontsize=12)
    fig.tight_layout()
    fig.savefig("figuras/fermi_hubbard_tamano_finito.png", dpi=300, bbox_inches="tight")

    # --- Figure 2: U=0 single-particle levels, filled with N/2 electrons per spin ---
    fig, axes = plt.subplots(1, 3, figsize=(11, 4.5), sharey=True)
    for ax, (lx, r) in zip(axes, results.items()):
        lv = np.round(r["levels"], 6)
        n_fill = r["L"] // 2
        uniq, counts = np.unique(lv, return_counts=True)
        filled_left = n_fill
        open_shell = False
        for e, g in zip(uniq, counts):
            occ = min(g, max(filled_left, 0))
            filled_left -= g
            partial = 0 < occ < g
            open_shell |= partial
            for k in range(g):
                x0 = k * 1.1 - (g - 1) * 0.55
                col = "#d03b3b" if partial else ("0.15" if k < occ else "0.65")
                ax.hlines(e, x0 - 0.45, x0 + 0.45, color=col, lw=2.5)
                if partial:  # 2*occ electrons spread over g degenerate orbitals: Hund-aligned
                    ax.text(x0, e - 0.08, "↑", ha="center", va="top", fontsize=10, color=col)
                elif k < occ:
                    ax.text(x0, e + 0.08, "↑↓", ha="center", va="bottom", fontsize=9, color=col)
            label = f"{e:+.2f}" + (f"  (×{g})" if g > 1 else "")
            if partial:
                label += f"\n{2 * occ} e⁻ en {2 * g} lugares"
            ax.text(2.6, e - 0.06 if partial else e, label, va="top" if partial else "center",
                    fontsize=8, color="0.3")
        ax.set_xlim(-2.6, 4.2)
        ax.set_xticks([])
        ax.grid(False)
        ax.spines["bottom"].set_visible(False)
        verdict = "capa ABIERTA (medio llena)" if open_shell else "capa CERRADA"
        ax.set_title(f"{lx}×2 — {n_fill} e⁻ por espín\n{verdict}", fontsize=11,
                     color="#d03b3b" if open_shell else "0.15")
    axes[0].set_ylabel("energía de una partícula / t")
    fig.suptitle("Niveles de una partícula (U = 0): llenos en negro, nivel a medio llenar en rojo "
                 "(sus 2 electrones alinean el espín), vacíos en gris", fontsize=11)
    fig.tight_layout()
    fig.savefig("figuras/fermi_hubbard_niveles_una_particula.png", dpi=300, bbox_inches="tight")


if __name__ == "__main__":
    main()
