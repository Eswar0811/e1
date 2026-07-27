"""Publication-quality analysis of Experiment 2's real hardware captures.

Operates on the real per-node benchmark logs
(``experiment2/results/node*_{idle,puf,ascon,ecdh}.csv``, parsed by
:mod:`experiment2.raw_capture`) -- distinct from :mod:`experiment2.analyzer`/
:mod:`experiment2.plots`/:mod:`experiment2.report`, which summarize the
*simulated* ``ehclap-energy benchmark`` pipeline's clean ``{primitive}.csv``
output. This package reuses those modules' statistics/plotting functions
wherever their data-shape assumptions already fit (see
:mod:`experiment2.analysis.plots`'s docstring for exactly which ones), and
only adds what real multi-node hardware data specifically needs: extended
descriptive statistics, cross-primitive significance testing, and the
additional figures/tables the brief for this pipeline calls for.

Entry point: :func:`experiment2.analysis.pipeline.run_full_analysis`, also
exposed as ``ehclap-energy analyze-full``.
"""
