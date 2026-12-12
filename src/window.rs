use super::*;
// Exact endpoint-fixed reorder of overlapping windows via subset DP.
pub(super) fn polish(r: &mut [usize], d: &Dist, s: &mut Search) {
    for lo in (0..r.len().saturating_sub(4)).step_by(4) {
        let n = (r.len() - lo).min(7);
        let hi = lo + n;
        let from = edge(r, lo).0;
        let to = edge(r, hi).1;
        let mut table = [[(i32::MAX, 0usize); 7]; 128];
        let full = (1usize << n) - 1;
        for mask in 1..=full {
            let mut bits = mask;
            while bits != 0 {
                if !s.tick() {
                    return;
                }
                let i = bits.trailing_zeros() as usize;
                bits &= bits - 1;
                let mut rest = mask ^ (1 << i);
                let prev = rest;
                if prev == 0 {
                    table[mask][i] = (d[from][r[lo + i]], 0);
                }
                while rest != 0 {
                    let j = rest.trailing_zeros() as usize;
                    rest &= rest - 1;
                    let step = table[prev][j].0 + d[r[lo + j]][r[lo + i]];
                    table[mask][i] = table[mask][i].min((step, j));
                }
            }
        }
        let old = (lo..=hi)
            .map(|i| {
                let (u, v) = edge(r, i);
                d[u][v]
            })
            .sum::<i32>();
        let (cost, mut i) = (0..n)
            .map(|k| (table[full][k].0 + d[r[lo + k]][to], k))
            .min()
            .unwrap();
        if cost < old {
            let mut mask = full;
            let mut out = [0; 7];
            for x in out[..n].iter_mut().rev() {
                *x = r[lo + i];
                let j = table[mask][i].1;
                mask ^= 1 << i;
                i = j;
            }
            r[lo..hi].copy_from_slice(&out[..n]);
        }
    }
}
