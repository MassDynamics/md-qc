"""Peptide-class assignment + class-aware run-level rollups.

Operators declare ``[[peptide_classes]]`` rules in ``config.toml`` that map
Skyline ``Protein`` column values to a class with a purpose
(recovery / digest_efficiency / oxidation / alkylation / custom). At
extraction time each ``TargetMetric`` is annotated with the matched class;
downstream rollups (run-level recovery, miss-cleavage ratio, ...) consult
the purpose to decide how to aggregate.

The classifier deliberately uses case-insensitive substring matching to
mirror the existing ``ClassifierRule`` pattern semantics — easy for
operators to reason about, no regex literacy required.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mdqc.config.schema import PeptideClassRule
    from mdqc.types import TargetMetric


def assign_peptide_classes(
    metrics: list[TargetMetric],
    rules: list[PeptideClassRule] | None,
) -> None:
    """Annotate each metric in-place with peptide_class / peptide_class_purpose.

    No-op if no rules are configured or no metric has a protein_name.
    """
    if not rules:
        return
    for m in metrics:
        if not m.protein_name:
            continue
        protein_lower = m.protein_name.lower()
        for rule in rules:
            if rule.protein_name.lower() in protein_lower:
                m.peptide_class = rule.label or rule.protein_name
                m.peptide_class_purpose = rule.purpose
                break


def filter_for_recovery(
    metrics: list[TargetMetric],
    rules: list[PeptideClassRule] | None,
) -> list[TargetMetric]:
    """Return only metrics that should count toward target recovery.

    A metric is excluded when its assigned class has ``exclude_from_recovery``
    set to True, or its purpose is ``digest_efficiency`` (since the
    miss-cleavage pair is reported separately and including it would
    artificially lower recovery — the 1-miss peptide is often missing).
    """
    if not rules:
        return metrics
    rules_by_label: dict[str, PeptideClassRule] = {}
    for r in rules:
        rules_by_label[(r.label or r.protein_name)] = r

    def _keep(m: TargetMetric) -> bool:
        if m.peptide_class is None:
            return True
        rule = rules_by_label.get(m.peptide_class)
        if rule is None:
            return True
        if rule.exclude_from_recovery:
            return False
        return rule.purpose != "digest_efficiency"

    return [m for m in metrics if _keep(m)]


def filter_for_baseline(
    metrics: list[TargetMetric],
    rules: list[PeptideClassRule] | None,
) -> list[TargetMetric]:
    """Return only metrics that should feed a gold-standard baseline.

    A metric is excluded when its assigned class has ``exclude_from_baseline``
    set to True — e.g. a digest_efficiency pair measures an internal ratio,
    not an absolute quantity, so it may not belong in an SSC0 peak-area/RT
    baseline. Unlike ``filter_for_recovery``, purpose alone does not imply
    exclusion here; only the explicit flag does.
    """
    if not rules:
        return metrics
    rules_by_label: dict[str, PeptideClassRule] = {}
    for r in rules:
        rules_by_label[(r.label or r.protein_name)] = r

    def _keep(m: TargetMetric) -> bool:
        if m.peptide_class is None:
            return True
        rule = rules_by_label.get(m.peptide_class)
        if rule is None:
            return True
        return not rule.exclude_from_baseline

    return [m for m in metrics if _keep(m)]


def compute_digest_efficiency(
    metrics: list[TargetMetric],
) -> float | None:
    """Fraction of the digest-efficiency peptide that was fully cleaved.

    Operates on the metrics whose ``peptide_class_purpose`` is
    ``digest_efficiency``. The fully cleaved form is the shortest sequence in
    that class that the others are built on; every longer sequence that
    contains it is a miss-cleaved form of it. The result is::

        cleaved / (cleaved + every miss-cleaved form)

    For the kit that is ISGLIYEETR / (ISGLIYEETR + ISGLIYEETRGVLK +
    RISGLIYEETR), the formula the vendor confirmed on 25 Nov 2026. Until v1.3 only
    the two shortest peptides were used, which left ISGLIYEETRGVLK out and
    overstated the efficiency whenever it was present. A template carrying the
    old pair alone gives the same number as before.

    A peptide in the class that does not contain the cleaved sequence is not a
    form of it, and is ignored. A form with no peak counts as zero area: no
    miss-cleaved product was seen.

    Returns ``None`` when there is no digest-efficiency class, fewer than two
    forms of the peptide, or no area at all.
    """
    digest_peps = [
        m for m in metrics
        if m.peptide_class_purpose == "digest_efficiency" and m.peptide_sequence
    ]
    if not digest_peps:
        return None
    # The cleaved form is the one the others are built on: the sequence
    # contained in the most other sequences of the class, the shortest of
    # those on a tie. Plain "shortest" would pick an unrelated short peptide
    # sharing the class.
    def _forms_of(candidate: TargetMetric) -> int:
        seq = candidate.peptide_sequence or ""
        return sum(1 for m in digest_peps if m is not candidate and seq in (m.peptide_sequence or ""))

    cleaved = min(
        digest_peps,
        key=lambda m: (-_forms_of(m), len(m.peptide_sequence or ""), m.peptide_sequence or ""),
    )
    core = cleaved.peptide_sequence or ""
    missed = [
        m for m in digest_peps
        if m is not cleaved and core in (m.peptide_sequence or "") and m.peptide_sequence != core
    ]
    if not missed:
        return None
    cleaved_area = cleaved.peak_area or 0.0
    total = cleaved_area + sum(m.peak_area or 0.0 for m in missed)
    if total <= 0:
        return None
    return cleaved_area / total


def digest_efficiency_applies(control_type: object) -> bool:
    """Whether a run's digest efficiency means anything.

    Only a Process Control Digest (PCD) is digested at the site. The system
    suitability controls arrive already digested, so a miss-cleavage ratio
    measured on them says nothing about the site's digestion (the vendor, 25 Nov
    2026), and reporting one invites reading it as if it did.
    """
    return str(getattr(control_type, "value", control_type)) == "PCD"


__all__ = [
    "assign_peptide_classes",
    "compute_digest_efficiency",
    "digest_efficiency_applies",
    "filter_for_baseline",
    "filter_for_recovery",
]
