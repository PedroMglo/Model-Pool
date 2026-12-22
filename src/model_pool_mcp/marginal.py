"""Private, offline analysis of gains and losses on paired decisions."""

import re
from typing import Literal

from .qualification import (
    Count,
    Digest,
    Record,
    compare,
    comparison_matrix,
    read_record,
    seal,
)

OUTCOMES = ("correct", "wrong", "withheld")
Row = tuple[Count, Count, Count]


class Transitions(Record):
    """Rows are control outcomes, columns are candidate outcomes."""

    schema_version: Literal[1] = 1
    control: Digest
    candidate: Digest
    pairing: Digest
    counts: tuple[Row, Row, Row]

    @property
    def key(self):
        return seal(self.model_dump(mode="json"))

    @classmethod
    def aggregate(cls, control, candidate, observations):
        """Keep only an order-independent digest and counts. Require unique case digests."""
        _margins(control, candidate)
        pairs = {}
        counts = [[0] * 3 for _ in OUTCOMES]
        for key, before, after in observations:
            if (
                not isinstance(key, str)
                or not re.fullmatch(r"[a-f0-9]{64}", key)
                or key in pairs
                or len(pairs) >= control.cases
                or before not in OUTCOMES
                or after not in OUTCOMES
            ):
                raise ValueError("Invalid paired case")
            pairs[key] = [before, after]
            counts[OUTCOMES.index(before)][OUTCOMES.index(after)] += 1
        table = cls(
            control=control.key,
            candidate=candidate.key,
            pairing=seal(pairs),
            counts=tuple(tuple(row) for row in counts),
        )
        table.check_pair(control, candidate)
        return table

    def check_pair(self, control, candidate):
        before, after = _margins(control, candidate)
        if (
            control.key != self.control
            or candidate.key != self.candidate
            or tuple(map(sum, self.counts)) != before
            or tuple(map(sum, zip(*self.counts, strict=True))) != after
        ):
            raise ValueError("Transitions do not match experiment records")


class DecisionPairs(Record):
    """Aggregate equality of accepted predictions separately from correctness."""

    schema_version: Literal[2] = 2
    transitions: Transitions
    answers: Digest
    matching_correct: Count
    matching_wrong: Count

    @property
    def key(self):
        return seal(self.model_dump(mode="json"))

    @classmethod
    def aggregate(cls, control, candidate, observations):
        """Each row carries case, two outcomes and two answer digests or None."""
        answers = {}
        matched = [0, 0]

        def outcomes():
            for key, before, after, first, second in observations:
                # Check the case key, uniqueness and population limit in the
                # existing transition builder before storing the answers.
                yield key, before, after
                for state, value in ((before, first), (after, second)):
                    if state == "withheld":
                        if value is not None:
                            raise ValueError("Unexpected answer on a refusal")
                    elif not isinstance(value, str) or not re.fullmatch(
                        r"[a-f0-9]{64}", value
                    ):
                        raise ValueError("Expected a decision digest")
                if first is not None and first == second:
                    if before != after:
                        raise ValueError("Inconsistent scoring of identical answers")
                    matched[OUTCOMES.index(before)] += 1
                answers[key] = [first, second]

        table = Transitions.aggregate(control, candidate, outcomes())
        return cls(
            transitions=table,
            answers=seal(answers),
            matching_correct=matched[0],
            matching_wrong=matched[1],
        )

    def check_pair(self, control, candidate):
        self.transitions.check_pair(control, candidate)
        counts = self.transitions.counts
        if not (
            0 <= self.matching_correct <= counts[0][0]
            and 0 <= self.matching_wrong <= counts[1][1]
        ):
            raise ValueError("Agreement exceeds matched outcomes")


def _counts(row):
    d = row.decisions
    if not d or d.failures or row.cases != row.scope.eligible:
        raise ValueError("Complete decision counts without execution failures required")
    return d.correct, d.accepted - d.correct, row.cases - d.accepted


def _margins(control, candidate):
    compare(control, candidate)
    return _counts(control), _counts(candidate)


def _cost(counts, price):
    return counts[1] * price + counts[2]


def _price_interval(changes, minimum_saving):
    """Intersect saved_omissions - price * additional_errors >= minimum_saving."""
    low, high = 0, None
    for saved, extra in changes:
        margin = saved - minimum_saving
        if extra > 0:
            bound = margin // extra
            high = bound if high is None else min(high, bound)
        elif extra < 0:
            low = max(low, -(margin // -extra))
        elif margin < 0:
            return None
        if high is not None and low > high:
            return None
    return {"minimum": low, "maximum": high}


def _ranges(changes):
    return {
        "no_worse": _price_interval(changes, 0),
        "strictly_better": _price_interval(changes, 1),
    }


def error_cost_range(rows, candidate):
    """Descriptive integer prices, with one unit per withheld decision."""
    first, origins, _, matrix = comparison_matrix(rows)
    if candidate not in matrix:
        raise ValueError("Unknown candidate")
    if any(row.scope.split != first.scope.split for row in origins.values()):
        raise ValueError("Mixed experiment splits")
    all_changes = []
    details = {}
    for origin in origins:
        chosen = matrix[candidate][origin]
        controls = {}
        changes = []
        for name, group in sorted(matrix.items()):
            if name == candidate:
                continue
            control = group[origin]
            before, after = _margins(control, chosen)
            saved, extra = before[2] - after[2], after[1] - before[1]
            changes.append((saved, extra))
            controls[name] = {
                "record": control.key,
                "blockers": control.blockers(),
                "saved_omissions": saved,
                "additional_errors": extra,
                **_ranges([(saved, extra)]),
            }
        details[origin] = {
            "record": chosen.key,
            "blockers": chosen.blockers(),
            "controls": controls,
            **_ranges(changes),
        }
        all_changes.extend(changes)
    return {
        "mode": "offline_only",
        "candidate": candidate,
        "split": first.scope.split,
        "omission_cost": 1,
        "origins": details,
        **_ranges(all_changes),
        "limitations": [
            "Inclusive nonnegative integer error costs. Null interval means empty. Null maximum means unbounded.",
            "Each condition applies to every comparison. Computation costs and promotion criteria are assessed separately.",
        ],
    }


def marginal(control, candidate, error_cost, transitions=None):
    """Descriptive only. No inference, promotion, or imputation of matched cases."""
    if type(error_cost) is not int or error_cost < 0:
        raise ValueError("Expected a nonnegative integer error cost")
    before, after = _margins(control, candidate)
    n = control.cases
    wrong_delta = after[1] - before[1]
    saved_omissions = before[2] - after[2]
    # Savings = saved omissions - price * additional wrong choices.
    crossing = None
    if wrong_delta and saved_omissions * wrong_delta >= 0:
        crossing = {
            "numerator": abs(saved_omissions),
            "denominator": abs(wrong_delta),
            "candidate_cheaper": "below" if wrong_delta > 0 else "above",
        }
    movements = {}
    if transitions is not None:
        transitions.check_pair(control, candidate)
    for i, outcome in enumerate(OUTCOMES):
        # The unknown diagonal cannot exceed either marginal count. At least
        # before + after - n decisions must coincide by inclusion-exclusion.
        common = transitions.counts[i][i] if transitions is not None else None
        least = max(0, before[i] + after[i] - n)
        most = min(before[i], after[i])
        movements[outcome] = {
            "net": after[i] - before[i],
            "gained": after[i] - common if common is not None else None,
            "lost": before[i] - common if common is not None else None,
            "possible_gained": [after[i] - most, after[i] - least],
            "possible_lost": [before[i] - most, before[i] - least],
        }
    return {
        "mode": "offline_only",
        "control": control.summary(),
        "candidate": candidate.summary(),
        "cost": {
            "error": error_cost,
            "omission": 1,
            "control": _cost(before, error_cost),
            "candidate": _cost(after, error_cost),
            "savings": _cost(before, error_cost) - _cost(after, error_cost),
            "break_even": crossing,
        },
        "movements": movements,
        "transitions": None
        if transitions is None
        else {
            "receipt": transitions.key,
            "pairing": transitions.pairing,
            "outcomes": list(OUTCOMES),
            "control_rows_candidate_columns": [list(row) for row in transitions.counts],
        },
    }


def escalation(control, candidate, error_cost, pairs):
    """Replay conditional policies. Outcomes are scored only after routing."""
    if type(error_cost) is not int or error_cost < 0:
        raise ValueError("Expected a nonnegative integer error cost")
    pairs.check_pair(control, candidate)
    before, after = _margins(control, candidate)
    table = pairs.transitions if isinstance(pairs, DecisionPairs) else pairs
    correct, wrong, withheld = table.counts
    n = control.cases

    def policy(calls, hits, errors, gained, lost):
        accepted = hits + errors
        cost = _cost((hits, errors, n - accepted), error_cost)
        return {
            "candidate_cases": calls,
            "accepted": accepted,
            "correct": hits,
            "wrong": errors,
            "withheld": n - accepted,
            "coverage": accepted / n,
            "precision": hits / accepted if accepted else None,
            "correct_gained": gained,
            "correct_lost": lost,
            "loss": cost,
            "savings_vs_control": _cost(before, error_cost) - cost,
            "savings_vs_candidate": _cost(after, error_cost) - cost,
            "savings_vs_withholding": n - cost,
        }

    # The control's lack of a decision is observable at routing time. Whether
    # an accepted answer was correct is never used as a routing signal.
    fallback = policy(
        before[2],
        before[0] + withheld[0],
        before[1] + withheld[1],
        withheld[0],
        0,
    )
    replacement = policy(
        n - before[2],
        correct[0] + wrong[0],
        correct[1] + wrong[1],
        wrong[0],
        before[0] - correct[0],
    )
    agreement = None
    if isinstance(pairs, DecisionPairs):
        agreement = policy(
            n - before[2],
            pairs.matching_correct,
            pairs.matching_wrong,
            0,
            before[0] - pairs.matching_correct,
        )
    return {
        "mode": "offline_only",
        "control": control.key,
        "candidate": candidate.key,
        "receipt": pairs.key,
        "cases": n,
        "error_cost": error_cost,
        "omission_cost": 1,
        "fallback_on_withheld": fallback,
        "replace_on_accept": replacement,
        "require_agreement": agreement,
        "limitations": [
            "Replay assumes unchanged answers when called selectively.",
            "Candidate case counts are not model loads or measured latency.",
            "No joint budget, independent verification or promotion is certified.",
        ],
    }


def marginal_report(paths, error_cost, *, replay=False):
    if replay and len(paths) != 3:
        raise ValueError("Expected two experiments and one paired receipt")
    if len(paths) not in (2, 3):
        raise ValueError("Expected two experiments and optionally one transition table")
    table = None
    if len(paths) == 3:
        try:
            with paths[2].open("rb") as stream:
                raw = stream.read(4097)
            if len(raw) > 4096:
                raise ValueError
            if replay:
                try:
                    table = DecisionPairs.model_validate_json(raw)
                except ValueError:
                    table = Transitions.model_validate_json(raw)
            else:
                table = Transitions.model_validate_json(raw)
            if paths[2].name != table.key + ".json":
                raise ValueError
        except (ValueError, OSError):
            raise ValueError("Invalid transition record") from None
    compare_cases = escalation if replay else marginal
    return compare_cases(
        read_record(paths[0]), read_record(paths[1]), error_cost, table
    )
