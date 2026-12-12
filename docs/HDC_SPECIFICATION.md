# HDC specification: mathematics and the software/RTL bit-level contract

This is the single normative definition. `src/p34hdc/hdc/core.py` (software) and
`rtl/src/*.v` (hardware) both implement exactly this; `tests/test_rtl_equivalence.py`
proves they agree.

## 1. Notation

| Symbol | Meaning | Default |
|---|---|---|
| D | hypervector dimension in bits (multiple of W, ≤ 16380) | 2000 |
| W | datapath / memory word width (even, ≤ 64) | 40 |
| NW | words per hypervector, D / W | 50 |
| F | features per frame (`N_FEAT`) | 8 |
| T | frames per window (`N_FRAMES`, ≤ NW) | 4 |
| N | terms per window, T·F | 32 |
| Q | quantisation levels (power of two) | 16 |
| C | classes | 2 |
| A | accumulator width in bits (`ACC_W`) | 8 |

W = 40 divides every required dimension (1000, 2000, 4000, 6000, 8000, 10000).

**Bit ordering.** Bit *i* of a hypervector is stored in word ⌊i/W⌋ at bit position i mod W (LSB first).

## 2. Item memory from an LFSR

32-bit Galois LFSR, right shift, feedback mask `0x80200003` (x³²+x²²+x²+x+1, maximal length).
The output bit is `state[0]` **before** the shift; if it is 1 the shifted state is XORed with the mask.
Seed 0 is replaced by 1. Reset seed: `0x1D872B41` (register `SEED`).

The item memory has F+1 hypervectors. Entry *e*, bit *i* is LFSR output number e·D + i.
Entries 0…F−1 are the feature identifiers ID_f; entry F is the level base L0.
The FPGA generates the memory itself (1 bit per clock, (F+1)·D cycles) after reset and on `CMD=IM_INIT`.

## 3. Feature quantisation (host side)

Quantisation runs on the processor, identically on laptop and board (`p34hdc.features.Quantizer`):
`z = log1p(max(x,0))`, `level = clip(floor((z − lo_f)/(hi_f − lo_f) · Q), 0, Q−1)`, with `lo_f, hi_f` the
1st/99th percentiles of feature *f* over the **training** data. The FPGA receives integer levels only, so the
quantiser file (`quantizer.json`) is part of the model.

## 4. Encoding

**Continuous level memory (thermometer).** `L_q[i] = L0[i] ⊕ [i < q·K]`, `K = ⌊D / (2(Q−1))⌋`.
Hamming(L_a, L_b) = |a−b|·K, so neighbouring levels are similar and the extremes are ≈ orthogonal (D/2).
No level table is stored: the flip mask is computed from the bit index.

**Binding.** `B_{f,q} = ID_f ⊕ L_q`.

**Permutation (time position).** ρ is a cyclic rotation by one word (W bits):
`ρ^t(v)[i] = v[(i + t·W) mod D]`. In hardware this is just an address offset `a = (w + t) mod NW`.

**Bundling.** For term n = t·F + f with level q = levels[t][f]: `X_n = ρ^t(B_{f,q})`.
`cnt[i] = Σ_n X_n[i]`, and

```
query[i] = 1        if 2·cnt[i] > N
           0        if 2·cnt[i] < N
           i mod 2  if 2·cnt[i] = N      (deterministic, unbiased tie-break)
```

## 5. Classification

`dist[c] = popcount(query ⊕ proto[c])`, `pred = argmin_c dist[c]` (lowest index wins a tie),
`second = min_{c≠pred} dist[c]` (for C = 1, second = best). Margin = second − best.

## 6. On-device learning (the central contribution)

State: signed saturating accumulators `acc[c][i]`, A bits, symmetric range ±(2^(A−1) − 1).
The binary prototype is always the thresholded accumulator:

```
proto[c][i] = 1 if acc > 0 ;  0 if acc < 0 ;  i mod 2 if acc = 0
```

For a labelled window (header `learn=1`, label y) with `CTRL.learn_en=1`, step `s = 1 << learn_shift`,
`δ[i] = +s if query[i] else −s`:

| `CTRL.learn_mode` | Rule (executed after the prediction) |
|---|---|
| 0 accumulate | `acc[y] ← clip(acc[y] + δ)` |
| 1 error-driven | if pred ≠ y: `acc[y] ← clip(acc[y] + δ)`, `acc[pred] ← clip(acc[pred] − δ)`; else if margin < `MARGIN_THR`: `acc[y] ← clip(acc[y] + δ)`; else nothing |

* The reported prediction is the one made **before** the update (test-then-train).
* A label ≥ C, or `learn_en=0`, disables the update.
* `clip` saturates: counters cannot overflow or wrap.
* Model reset sets all accumulators to 0 (prototypes become the tie pattern).
* Save/restore transfers the accumulators; the FPGA re-derives the prototypes.

**Why this rule.** Mode 0 is the classic HDC centroid. Mode 1 is the perceptron-style refinement used by
adaptive/online HDC: it spends updates only on windows the current model gets wrong or nearly wrong, which is
what makes a handful of user examples effective against a factory model (experiment E3: at k = 20,
balanced accuracy 0.97 with mode 1 vs 0.88 with mode 0 on the binary proxy task).
`learn_shift` and the factory-model magnitude (`init_mag`, a PC-side scaling at export) together set the
plasticity: one example moves a counter by `1<<shift` against a factory magnitude of at most `init_mag`.

**Hardware cost of learning** (D = 2000, C = 2, A = 8): one accumulator RAM of C·D·A = 32 kbit, a W-wide
saturating adder row, and 3·NW clock cycles per updated class (150 cycles, 1.5 µs at 100 MHz).

## 7. Stream and register formats

See [REGISTER_MAP.md](REGISTER_MAP.md).

## 8. Exact latency model

Cycles per window (register `LAST_CYCLES`, validated against simulation):

```
cycles = NW · (N + C + 4) + C + 3 + passes · 3 · NW        passes ∈ {0, 1, 2}
```

D = 2000 default: 1905 (inference), 2055 (one pass), 2205 (two passes).
(Two pipeline registers were added for 100 MHz timing closure: one in the update path, 3 cycles per
word instead of 2, and one after the popcount, +1 cycle per window.)
