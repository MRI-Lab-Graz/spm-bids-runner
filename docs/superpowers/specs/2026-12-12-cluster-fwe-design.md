# Cluster-level FWE (voxel p, then cluster p)

Date: 2026-12-12. Status: approved 2026-12-12.

## Why

The viewer offers uncorrected and voxel-level FWE (and TFCE). CAT12's "double threshold" (voxel p < .001 uncorrected,
then cluster-level FWE p < .05) is more liberal and widely used.

## Design

Two ways to get the cluster p, both in the results viewer only (bidspm's own reports are unchanged).

1. **Random field theory** (correction `cluster`), any SPM analysis, first or group level, nothing re-estimated.
   `lib/results_viewer.py` ports the extent part of SPM's `spm_P_RF` for stationary smoothness (SPM's default,
   `stats.rft.nonstat = 0`): extent in resels = voxels / prod(`SPM.xVol.FWHM`), 18-connected clusters.
2. **Permutation** (correction `cluster-perm`), TFCE folders (one-sample group test). `lib/group_tfce.py` passes
   `threshold=0.001` to the same `permuted_ols` call and writes `logp_cluster.nii.gz`; `tfce.json` records
   `cluster_forming_p`. nilearn's clusters are 6-connected (faces only), so the viewer labels these the same way.
   TFCE folders made before this need a rerun; until then only TFCE is offered for them.

GUI: a "Cluster p <" box (default 0.05) appears in the two cluster modes, the table gains a "p (cluster FWE)" column,
and in permutation mode the voxel p box is locked to the value used at run time (the null distribution depends on it).
"Min. voxels" still filters on top (default 0 in cluster modes).

## Not done

Cluster mass, non-stationary smoothness, a choice of cluster-forming p for permutations, two-sided tests.

## Testing

Tests first. The RFT numbers must match SPM's `spm_P_RF`; a simulated group blob must survive the permutation test and
noise must not; API and page tests for both modes. Once by hand: compare with SPM's Results table on a real group map.
