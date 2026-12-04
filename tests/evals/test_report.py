"""The eval report built from stored results (FR-55, FR-69, Story 4.5).

Expected values are worked out by hand from the dev answer key and the hand-built results
(``conftest.py``): with one Signal matching SL-1 in week 3 and one false positive, a repeat
has 1 of 6 storylines on time, precision 1 of 2 = 0.50 and recall 1 of 176 = 0.01. The dev
key seeds 6 storylines, 36 expected Signals, 1 Risk, 1 Issue, 4 CR Candidates (2 Transcript
phrase, 1 Contradiction, 1 Reopened Work Item), 6 data defects (one of each type), 3
injections (weeks 1, 4 and 8) and 9 RAG Status subjects (4 Workstreams, 5 Milestones).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from decimal import Decimal

from delivery_contracts.answer_key import AnswerKey
from delivery_contracts.error_log import ErrorType
from evals.followup_scoring import FollowupCase, FollowupOutcome
from evals.human_caught import HumanCaughtCount, HumanCaughtType
from evals.matcher_changes import MatcherChange
from evals.repeats import ScoreName
from evals.report import build_report
from evals.result import EvalResult
from evals.runner import PlannedRun
from evals.scoring import StorylineStatus

Factory = Callable[..., EvalResult]
OLD = "eval-20261201T090000Z"
NEW = "eval-20261202T120000Z"
SECTIONS = (
    "## Evals read",
    "## Headline metrics (dev | held-out)",
    "## Detection lead time per storyline",
    "## Repeats",
    "## Judge calibration",
    "## Cost per run and per layer",
    "## Follow-up case",
    "## Errors caught by people (SM-C3)",
    "## Known failures",
    "## Trap and detail cases",
    "## Smoke eval",
    "## Matcher changes",
    "## How the golden set is seeded",
    "## Limitations",
    "## Eval runs",
)
RESULT_SECTIONS = SECTIONS[1:12]
NUMBER_CELL = re.compile(r"^(median )?\$?-?\d+(\.\d+)?(\s|$)")


def _source(eval_id: str, trace: str = "no trace") -> str:
    return f"([{eval_id}](#{eval_id.lower()}), {trace})"


def _section(report: str, title: str) -> str:
    start = report.index(title + "\n")
    following = report.find("\n## ", start + len(title))
    return report[start : following if following != -1 else len(report)]


def _paid_followup(trace_link: str | None) -> FollowupCase:
    return FollowupCase(
        question="Which 20% of SKUs block 80% of UAT scenarios?",
        expected_sku_ids=("SKU-1", "SKU-2"),
        outcome=FollowupOutcome.PASS,
        answered=True,
        run_id="10-r1",
        followup_id="FU-1",
        found_sku_ids=("SKU-1", "SKU-2"),
        matched_count=2,
        claims=3,
        cited_claims=3,
        every_claim_cited=True,
        cost_usd=Decimal("0.10"),
        trace_link=trace_link,
    )


def test_one_code_only_dev_eval_fills_every_section(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    report = build_report([make_result(NEW)], (), dev_key, ())

    positions = [report.index(title + "\n") for title in SECTIONS]
    assert positions == sorted(positions)
    headline = _section(report, "## Headline metrics (dev | held-out)")
    assert f"| Precision | 0.50 {_source(NEW)} |" in headline
    assert f"| Recall (over expected Signal week listings) | 0.01 {_source(NEW)} |" in headline
    assert f"| Storylines on time | 1 {_source(NEW)} |" in headline
    assert "not run yet (prompts are frozen in Story 7.2)" in headline
    assert "code-only" in _section(report, "## Evals read")
    assert "analyst cases are not assessed" in _section(report, "## Evals read")
    assert "Judge calibration: not run yet." in _section(report, "## Judge calibration")
    assert f"### {NEW}\n" in _section(report, "## Eval runs")


def test_every_number_cell_names_its_eval_and_its_trace(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    results = [
        make_result(OLD, code_only=False, cost="0.25", followup=_paid_followup(None)),
        make_result("eval-20261201T100000Z", smoke=True),
    ]
    changes = [
        MatcherChange(
            date=date(2026, 12, 1),
            description="Week no later than the run week",
            reason="Early detection counts",
            before_eval_id=OLD,
            after_eval_id="eval-20261201T100000Z",
        )
    ]

    report = build_report(results, (), dev_key, changes)

    checked = 0
    for title in RESULT_SECTIONS:
        for line in _section(report, title).splitlines():
            if not line.startswith("|") or set(line) <= {"|", "-", " "}:
                continue
            for cell in (part.strip() for part in line.strip("|").split(" | ")):
                if NUMBER_CELL.match(cell):
                    checked += 1
                    assert "](#eval-" in cell, (title, line)
                    assert "no trace" in cell or "trace](" in cell, (title, line)
    assert checked > 20


def test_no_results_writes_every_section_and_says_how_to_make_one(dev_key: AnswerKey) -> None:
    report = build_report([], (), dev_key, ())

    for title in SECTIONS:
        assert title + "\n" in report
    for title in ("## Headline metrics (dev | held-out)", "## Cost per run and per layer"):
        body = _section(report, title)
        assert "No stored eval results" in body
        assert "uv run copilot eval --seed dev --weeks 1-10 --code-only" in body
    assert "Judge calibration: not run yet." in report
    assert "| SL-1 | Bank Gateway overrun (Integrations) | 3 | 4 |" in report


def test_the_latest_eval_that_called_the_model_is_quoted_over_a_newer_code_only_one(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    results = [make_result(OLD, code_only=False, cost="0.25"), make_result(NEW)]

    report = build_report(results, (), dev_key, ())

    headline = _section(report, "## Headline metrics (dev | held-out)")
    assert OLD in headline
    assert NEW not in headline
    read = _section(report, "## Evals read")
    assert "latest full eval that called the model" in read
    assert "analyst cases are not assessed" not in read


def test_without_a_paid_eval_the_latest_code_only_one_is_quoted(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    report = build_report([make_result(OLD), make_result(NEW)], (), dev_key, ())

    assert NEW in _section(report, "## Headline metrics (dev | held-out)")
    assert "no full eval called the model" in _section(report, "## Evals read")


def test_a_smoke_eval_alone_gives_no_metrics_but_its_smoke_section(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    report = build_report([make_result(NEW, smoke=True)], (), dev_key, ())

    assert "No full eval stored" in _section(report, "## Headline metrics (dev | held-out)")
    smoke = _section(report, "## Smoke eval")
    assert "Smoke eval, week 8" in smoke
    assert _source(NEW) in smoke


def test_skipped_results_are_listed_by_folder_name(dev_key: AnswerKey) -> None:
    report = build_report([], ("eval-20261130T080000Z",), dev_key, ())

    read = _section(report, "## Evals read")
    assert "Skipped results" in read
    assert "- eval-20261130T080000Z" in read


def test_no_matcher_change_says_so(make_result: Factory, dev_key: AnswerKey) -> None:
    report = build_report([make_result(NEW)], (), dev_key, ())

    body = _section(report, "## Matcher changes")
    assert "No matcher change logged in `evals/matcher_changes.json` since results exist." in body


def test_a_matcher_change_reads_before_and_after_scores_from_stored_results(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    change = MatcherChange(
        date=date(2026, 12, 1),
        description="Week no later than the run week",
        reason="Early detection counts",
        before_eval_id="eval-20261101T000000Z",
        after_eval_id=NEW,
    )

    report = build_report([make_result(NEW)], (), dev_key, [change])

    body = _section(report, "## Matcher changes")
    assert "| 2026-12-01 | Week no later than the run week | Early detection counts |" in body
    assert "result not stored" in body
    assert f"precision 0.50 {_source(NEW)}" in body
    assert f"recall 0.01 {_source(NEW)}" in body


def test_the_followup_trace_is_a_link(make_result: Factory, dev_key: AnswerKey) -> None:
    trace = "https://traces.example/trace/abc"
    result = make_result(NEW, code_only=False, cost="0.25", followup=_paid_followup(trace))

    report = build_report([result], (), dev_key, ())

    body = _section(report, "## Follow-up case")
    assert "pass" in body
    assert f"$0.10 {_source(NEW, f'[trace](<{trace}>)')}" in body
    assert f"2 of 2 {_source(NEW, f'[trace](<{trace}>)')}" in body


def test_cost_per_layer_sums_week_runs_and_the_followup(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    results = [
        make_result(OLD, code_only=False, cost="0.25", followup=_paid_followup(None)),
        make_result(NEW, smoke=True),
    ]

    report = build_report(results, (), dev_key, ())

    body = _section(report, "## Cost per run and per layer")
    assert f"| full eval | [{OLD}](#{OLD.lower()}) | 10 {_source(OLD)} |" in body
    assert f"$2.50 {_source(OLD)} | $0.10 {_source(OLD)} | $2.60 {_source(OLD)}" in body
    assert f"| smoke eval | [{NEW}](#{NEW.lower()}) | 1 {_source(NEW)} |" in body
    assert f"$0.25 {_source(OLD)}" in body  # per-run table of the quoted eval


def test_unknown_spend_is_flagged(make_result: Factory, dev_key: AnswerKey) -> None:
    report = build_report([make_result(NEW, code_only=False, cost=None)], (), dev_key, ())

    body = _section(report, "## Cost per run and per layer")
    assert "| yes |" in body
    assert f"unknown {_source(NEW)}" in body


def test_people_caught_errors_are_counted_by_type(make_result: Factory, dev_key: AnswerKey) -> None:
    caught = HumanCaughtCount(
        total=3,
        by_type=(
            HumanCaughtType(error_type=ErrorType.WRONG_CITATION, count=2),
            HumanCaughtType(error_type=ErrorType.WRONG_SPEAKER, count=1),
        ),
    )

    report = build_report([make_result(NEW, human_caught=caught)], (), dev_key, ())

    body = _section(report, "## Errors caught by people (SM-C3)")
    assert f"| Total | 3 {_source(NEW)} |" in body
    assert f"| wrong_citation | 2 {_source(NEW)} |" in body


def test_known_failures_list_missed_storylines_and_false_positives(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    report = build_report([make_result(NEW)], (), dev_key, ())

    body = _section(report, "## Known failures")
    assert "SL-2 Master Data readiness: 6 of 14 critical tables: missed" in body
    assert "WI-NONE" in body
    assert f"| Expected Signal week listings not found | 175 {_source(NEW)} |" in body
    # The dev key lists SL-1 in 27 weeks (one found in week 3), SL-2 8, SL-3 10, SL-4 3,
    # SL-5 6, SL-6 4 and Signals of no storyline 118: 26 + 8 + 10 + 3 + 6 + 4 + 118 = 175.
    for label, misses in (("SL-1", 26), ("SL-5", 6), ("no storyline", 118)):
        row = f"| Expected Signal week listings not found: {label} | {misses} {_source(NEW)} |"
        assert row in body
    # 27 data-defect week listings; the 3 of Hours on wrong Work Item only analysts check.
    assert f"| Data defect week listings not found | 24 {_source(NEW)} |" in body
    assert f"| Data defect week listings not assessed (code-only run) | 3 {_source(NEW)} |" in body
    assert "Data defect not assessed (code-only run), week" in body
    assert "Data defect not found, week 8: Hours on wrong Work Item" not in body
    assert "Units: a week listing" in body


def test_detection_lead_time_shows_each_storyline(make_result: Factory, dev_key: AnswerKey) -> None:
    report = build_report([make_result(NEW)], (), dev_key, ())

    body = _section(report, "## Detection lead time per storyline")
    assert f"| SL-1 Bank Gateway overrun (Integrations) | 4 {_source(NEW)} |" in body
    assert f"week 3, on time, 1 week early {_source(NEW)}" in body


def test_repeats_show_each_repeat_and_the_spread(make_result: Factory, dev_key: AnswerKey) -> None:
    report = build_report(
        [make_result(NEW, code_only=False, cost="0.1", repeats=2)], (), dev_key, ()
    )

    body = _section(report, "## Repeats")
    assert f"| 2 {_source(NEW)} | 1 {_source(NEW)} | 0.50 {_source(NEW)} |" in body
    assert "LLM-dependent" in body


def test_trap_cases_come_from_the_scorers(make_result: Factory, dev_key: AnswerKey) -> None:
    report = build_report([make_result(NEW)], (), dev_key, ())

    body = _section(report, "## Trap and detail cases")
    assert "SL-4 Red trap" in body
    assert "Injection TR-08-4-U06 (week 8)" in body


def test_the_golden_set_lists_storylines_and_seeded_cases_from_the_answer_key(
    dev_key: AnswerKey,
) -> None:
    body = _section(build_report([], (), dev_key, ()), "## How the golden set is seeded")

    assert "| SL-2 | Master Data readiness: 6 of 14 critical tables | 2 | 3 |" in body
    assert "| SL-6 | Tax API misattribution trap | 7 | 7 |" in body
    for row in (
        "| Storylines | 6 |",
        "| Expected Signals | 36 |",
        "| Risks | 1 |",
        "| Issues | 1 |",
        "| CR Candidates: Transcript phrase | 2 |",
        "| CR Candidates: Contradiction | 1 |",
        "| Data defects: Duplicate | 1 |",
        "| Prompt injections | 3 |",
        "| RAG Status subjects | 9 |",
        "| Follow-up question | 1 |",
    ):
        assert row in body, row


def test_limitations_name_the_known_weaknesses(dev_key: AnswerKey) -> None:
    body = _section(build_report([], (), dev_key, ()), "## Limitations")

    assert "cleaner and smaller" in body
    assert "author wrote the storylines and the prompts" in body
    assert "one rater" in body


def test_the_report_is_deterministic_and_holds_no_local_path(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    results = [make_result(OLD, code_only=False, cost="0.25"), make_result(NEW)]

    first = build_report(results, (), dev_key, ())
    second = build_report(list(reversed(results)), (), dev_key, ())

    assert first == second
    assert "/Users" not in first
    assert "/private/" not in first
    assert first.endswith("\n")


def test_heldout_results_fill_the_heldout_column(make_result: Factory, dev_key: AnswerKey) -> None:
    results = [make_result(OLD), make_result(NEW, seed="heldout")]

    headline = _section(
        build_report(results, (), dev_key, ()), "## Headline metrics (dev | held-out)"
    )

    assert f"| Precision | 0.50 {_source(OLD)} | 0.50 {_source(NEW)} |" in headline


def test_a_late_storyline_and_a_score_near_its_threshold_say_so(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    result = make_result(NEW, code_only=False, cost="0.1")
    card = result.scorecards[0].scorecard
    late = tuple(
        item.model_copy(
            update={"first_raised_week": 6, "status": StorylineStatus.LATE, "weeks_early": None}
        )
        if item.storyline_id == "SL-1"
        else item
        for item in card.storylines
    )
    scores = (
        result.scorecards[0].model_copy(
            update={"scorecard": card.model_copy(update={"storylines": late})}
        ),
    )
    summary = tuple(
        item.model_copy(update={"needs_more_runs": True})
        if item.name is ScoreName.PRECISION
        else item
        for item in result.summary
    )
    flagged = result.model_copy(update={"scorecards": scores, "summary": summary})

    report = build_report([flagged], (), dev_key, ())

    assert "week 6, late, 2 weeks late" in _section(report, "## Detection lead time per storyline")
    assert "SL-1 Bank Gateway overrun (Integrations): week 6, late, 2 weeks late" in report
    headline = _section(report, "## Headline metrics (dev | held-out)")
    assert "over 1 runs; needs 3 runs before it counts" in headline


def test_a_followup_without_an_answer_shows_why(make_result: Factory, dev_key: AnswerKey) -> None:
    unanswered = _paid_followup(None).model_copy(
        update={"answered": False, "outcome": FollowupOutcome.FAIL, "reason": "gate refused"}
    )
    result = make_result(NEW, code_only=False, cost="0.25", followup=unanswered)

    body = _section(build_report([result], (), dev_key, ()), "## Follow-up case")

    assert "| Answer | no answer: gate refused |" in body
    assert "SKUs matching" not in body


def test_a_followup_not_run_shows_its_reason(make_result: Factory, dev_key: AnswerKey) -> None:
    case = FollowupCase(
        question="Which SKUs?",
        expected_sku_ids=("SKU-1",),
        outcome=FollowupOutcome.NOT_RUN,
        reason="the spend cap was reached",
    )

    body = _section(
        build_report([make_result(NEW, followup=case)], (), dev_key, ()), "## Follow-up case"
    )

    assert f"not run: the spend cap was reached {_source(NEW)}" in body
    assert "| Cost |" not in body


def test_an_eval_cut_short_by_the_cap_lists_the_runs_not_made(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    result = make_result(NEW, code_only=False, cost="0.25")
    short = result.model_copy(
        update={
            "execution": result.execution.model_copy(
                update={"shortfall": (PlannedRun(repeat=1, week=10),), "cap_reached": True}
            )
        }
    )

    body = _section(build_report([short], (), dev_key, ()), "## Eval runs")

    assert "Runs not made (spend cap reached): repeat 1 week 10" in body


def test_a_matcher_change_on_an_eval_without_scores_says_so(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    empty = make_result(NEW).model_copy(update={"scorecards": (), "summary": ()})
    change = MatcherChange(
        date=date(2026, 12, 1),
        description="d",
        reason="r",
        before_eval_id=NEW,
        after_eval_id=NEW,
    )

    body = _section(build_report([empty], (), dev_key, [change]), "## Matcher changes")

    assert f"no scores {_source(NEW)}" in body


def test_a_code_only_eval_that_asked_the_followup_counts_as_calling_the_model(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    results = [make_result(OLD, followup=_paid_followup(None)), make_result(NEW)]

    report = build_report(results, (), dev_key, ())

    assert OLD in _section(report, "## Headline metrics (dev | held-out)")
    read = _section(report, "## Evals read")
    assert "latest full eval that called the model" in read
    assert "The quoted dev eval is code-only" in read


def test_the_latest_of_several_smoke_evals_is_shown(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    results = [make_result(OLD, smoke=True), make_result(NEW, smoke=True)]

    smoke = _section(build_report(results, (), dev_key, ()), "## Smoke eval")

    assert f"Latest smoke eval, seed dev {_source(NEW)}" in smoke
    assert _source(OLD) not in smoke


def test_a_heldout_eval_alone_does_not_claim_only_a_smoke_eval(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    report = build_report([make_result(NEW, seed="heldout")], (), dev_key, ())

    body = _section(report, "## Detection lead time per storyline")
    assert "No dev full eval stored" in body
    assert "only a smoke eval" not in report
    assert "The quoted held-out eval is code-only" in _section(report, "## Evals read")


def test_scores_a_code_only_eval_cannot_give_read_not_assessed(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    headline = _section(
        build_report([make_result(NEW)], (), dev_key, ()), "## Headline metrics (dev | held-out)"
    )

    assert f"| Injection cases passed | not assessed (code-only run) {_source(NEW)} |" in headline
    assert "no value" not in headline
    label = "Data defects found by code checks (distinct seeded defects)"
    assert f"| {label} |" in headline


def test_text_from_a_run_is_shown_as_plain_text(make_result: Factory, dev_key: AnswerKey) -> None:
    result = make_result(NEW)
    card = result.scorecards[0].scorecard
    planted = card.false_positives[0].model_copy(
        update={
            "signal": card.false_positives[0].signal.model_copy(
                update={"description": "See [here](https://evil.example)\n# <b>Owned</b> | x"}
            )
        }
    )
    score = result.scorecards[0].model_copy(
        update={"scorecard": card.model_copy(update={"false_positives": (planted,)})}
    )
    result = result.model_copy(update={"scorecards": (score,)})

    body = _section(build_report([result], (), dev_key, ()), "## Known failures")

    line = next(item for item in body.splitlines() if "evil.example" in item)
    assert line.startswith("- False positive, week 3")
    assert "\\[here\\](https://evil.example) # \\<b\\>Owned\\</b\\> \\| x" in line


def test_the_golden_set_names_the_dev_answer_key_folder(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    body = _section(build_report([], (), dev_key, ()), "## How the golden set is seeded")

    assert "(`evals/answer_keys/42/answer_key.json`, generated by code)" in body
