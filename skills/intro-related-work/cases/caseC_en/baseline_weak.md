# Introduction

## Background

Cross-domain transfer has to keep representations usable when the target distribution differs from the source \cite{chen2019; liu2020}. Stability under domain shift remains unresolved \cite{liu2020}: low-resource pairs are where the transfer bounds are tightest, so published gains need not hold there \cite{sun2018}.

## Related Work

We group prior work into three lines by the alignment signal they use and by the setup their reported results come from.

The first line aligns domains with parallel corpora: \cite{chen2019} reports consistent gains on four bilingual pairs, but the method relies on large parallel corpora and degrades on low-resource pairs.

The second line aligns with pseudo labels: \cite{liu2020} trains without parallel data, however its convergence is unstable across datasets.

The third line characterises transfer instead of aligning it: \cite{sun2018} bounds transfer error through domain distance. These bounds constrain what any alignment method can reach, but they supply no training module, so results from this line cannot be placed on the same scale as the other two.

## Research Gap

The two alignment lines are evaluated under different conditions: \cite{chen2019} on four bilingual pairs, \cite{liu2020} on data without parallel corpora, each reporting its own limitation — degradation on low-resource pairs and unstable convergence respectively. The third line supplies bounds rather than a protocol \cite{sun2018}. Under these conditions the reported gains are not comparable across lines (author's judgement), so low-resource pairs lack a shared evaluation; our cross-lingual alignment module targets exactly this setting.

## Contributions

- We propose a cross-lingual alignment module (Section 3).
- We evaluate it on three datasets (Table 2).
- Results on low-resource pairs are reported in Fig. 4.
