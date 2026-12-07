"""The README's first screen tells the story, and its docs stay honest (Story 7.7, FR-63, FR-68).

The first screen ends at the ``<!-- end of first screen -->`` marker. Its autonomy diagram is
hand-written Mermaid, checked here against the operating-model note's section 1 table and
escalation policy, so the two cannot drift apart.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parents[1]
README = REPO_ROOT / "README.md"
COMMAND_GUIDE = REPO_ROOT / "docs" / "command-guide.md"
TRACES_DOC = REPO_ROOT / "docs" / "traces.md"
OPERATING_MODEL = REPO_ROOT / "docs" / "operating-model.md"
DEMO_GIF = REPO_ROOT / "docs" / "media" / "demo.gif"

TITLE = "# Agentic Delivery Copilot"
GIF_LINE = "![Weekly Run → Run Report → SteerCo Pack](docs/media/demo.gif)"
GIF_CAPTION = "*Weekly Run → Run Report → SteerCo Pack.*"
PROOF_HEADING = "## What this proves"
DIAGRAM_HEADING = "## Who decides what"
RACI_LINK = "docs/operating-model.md#1-who-decides-what"
SYNTHETIC_LABEL = "**Synthetic data, fictional company.**"
END_MARKER = "<!-- end of first screen -->"
PROOF_BULLETS = 3
MAX_GIF_BYTES = 10 * 1024 * 1024

SUBGRAPH_OF_POLICY = {
    "Alone": "ALONE",
    "Proposes, the DM decides": "PROPOSES",
    "Only people": "PEOPLE",
}
SUBGRAPH_TITLES = {
    "ALONE": "Copilot acts alone: flags and warns",
    "PROPOSES": "Copilot proposes, the DM decides",
    "PEOPLE": "Only people: the copilot drafts, the DM sends",
}

_FENCE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$", re.MULTILINE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}")
_GENDERED = re.compile(r"\b(she|her|hers|he|him|his)\b", re.IGNORECASE)
_MERMAID = re.compile(r"^```mermaid\n(.*?)^```", re.MULTILINE | re.DOTALL)
_NODE = re.compile(r'^\s*(C\d+)\["(.*)"\]\s*$')
_SUBGRAPH = re.compile(r'^\s*subgraph\s+(\w+)\["(.*)"\]\s*$')
_CLASS = re.compile(r"^\s*class\s+([\w,]+)\s+(\w+)\s*$")
_ROWS = re.compile(r"\brows?\s+(\d+(?:(?:,\s*|\s+and\s+|\s+to\s+)\d+)*)")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _first_screen() -> str:
    text = _text(README)
    assert END_MARKER in text, f"README has no {END_MARKER!r} marker line"
    return text.split(END_MARKER, 1)[0]


def _proof_bullets(first_screen: str) -> list[str]:
    block = first_screen.split(PROOF_HEADING, 1)[1].split(DIAGRAM_HEADING, 1)[0]
    return [line for line in block.splitlines() if line.strip()]


def _github_slug(heading: str) -> str:
    plain = _LINK.sub(lambda match: match.group(0).split("](")[0][1:], heading)
    plain = plain.replace("`", "").strip().lower()
    plain = re.sub(r"[^\w\- ]", "", plain)
    return plain.replace(" ", "-")


def _anchors(path: Path) -> set[str]:
    text = _FENCE.sub("", _text(path))
    seen: dict[str, int] = {}
    anchors: set[str] = set()
    for heading in _HEADING.findall(text):
        slug = _github_slug(heading)
        count = seen.get(slug, 0)
        anchors.add(slug if count == 0 else f"{slug}-{count}")
        seen[slug] = count + 1
    return anchors


def _link_targets(path: Path) -> list[str]:
    text = _INLINE_CODE.sub("", _COMMENT.sub("", _FENCE.sub("", _text(path))))
    return _LINK.findall(text)


def _unresolved(path: Path) -> list[str]:
    problems = []
    for target in _link_targets(path):
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        file_part, _, anchor = target.partition("#")
        resolved = (path.parent / file_part).resolve() if file_part else path
        if not resolved.exists():
            problems.append(f"{target}: no such file")
        elif anchor and resolved.suffix == ".md" and anchor not in _anchors(resolved):
            problems.append(f"{target}: no heading with anchor #{anchor}")
    return problems


@dataclass(frozen=True)
class RaciRow:
    """One row of the operating-model section 1 table."""

    number: str
    category: str
    autonomy: str
    decides: str
    recipient: str
    status: str


def _raci_rows() -> list[RaciRow]:
    section = _text(OPERATING_MODEL).split("## 1. Who decides what", 1)[1].split("\n## ", 1)[0]
    table = [line for line in section.splitlines() if line.startswith("|")]
    header = [cell.strip() for cell in table[0].strip("|").split("|")]
    rows = []
    for line in table[2:]:
        values = (cell.strip() for cell in line.strip("|").split("|"))
        cells = dict(zip(header, values, strict=True))
        rows.append(
            RaciRow(
                number=cells["#"],
                category=cells["Signal Category"],
                autonomy=cells["Copilot autonomy"],
                decides=cells["A"],
                recipient=cells["Recipient"],
                status=cells["Status"],
            )
        )
    return rows


def _policy_groups() -> dict[str, set[str]]:
    section = _text(OPERATING_MODEL).split("**Escalation policy.**", 1)[1].split("\n## ", 1)[0]
    groups: dict[str, set[str]] = {}
    for line in section.splitlines():
        match = re.match(r"^- \*\*(.+?):\*\*(.*)$", line)
        if not match or match.group(1) not in SUBGRAPH_OF_POLICY:
            continue
        rows = _ROWS.search(match.group(2))
        assert rows, f"escalation policy bullet {match.group(1)!r} names no rows"
        groups[SUBGRAPH_OF_POLICY[match.group(1)]] = _row_numbers(rows.group(1))
    return groups


def _row_numbers(expression: str) -> set[str]:
    numbers = set(re.findall(r"\d+", expression))
    for start, end in re.findall(r"(\d+)\s+to\s+(\d+)", expression):
        numbers |= {str(n) for n in range(int(start), int(end) + 1)}
    return numbers


@dataclass(frozen=True)
class Diagram:
    """The autonomy diagram parsed from the README's first screen."""

    labels: dict[str, str]
    subgraph_of: dict[str, str]
    subgraph_titles: dict[str, str]
    classes: dict[str, set[str]]
    source: str


def _diagram() -> Diagram:
    blocks = _MERMAID.findall(_first_screen())
    assert len(blocks) == 1, f"first screen should hold one mermaid block, found {len(blocks)}"
    labels: dict[str, str] = {}
    subgraph_of: dict[str, str] = {}
    titles: dict[str, str] = {}
    classes: dict[str, set[str]] = {}
    current: str | None = None
    for line in blocks[0].splitlines():
        if subgraph := _SUBGRAPH.match(line):
            current = subgraph.group(1)
            titles[current] = subgraph.group(2)
        elif line.strip() == "end":
            current = None
        elif node := _NODE.match(line):
            labels[node.group(1)] = node.group(2)
            if current is not None:
                subgraph_of[node.group(1)] = current
        elif assigned := _CLASS.match(line):
            for node_id in assigned.group(1).split(","):
                classes.setdefault(node_id, set()).add(assigned.group(2))
    return Diagram(labels, subgraph_of, titles, classes, blocks[0])


def _expected_label(row: RaciRow) -> str:
    return "<br/>".join(
        [
            f"{row.number} · {row.category}",
            f"Autonomy: {row.autonomy}",
            f"Decides: {row.decides}",
            f"Goes to: {row.recipient}",
            f"Status: {row.status}",
        ]
    )


# --- First screen ----------------------------------------------------------------------------


def test_first_screen_holds_its_parts_in_order_and_nothing_else() -> None:
    lines = [line for line in _first_screen().splitlines() if line.strip()]
    assert lines[0] == TITLE, "the README must start with the title"
    position = 1
    if not lines[position].startswith(("#", "!", "<!--")):
        position += 1  # one short subtitle line under the title
    assert SYNTHETIC_LABEL in lines[position], "the synthetic-data label follows the subtitle"
    position += 1
    if lines[position].startswith("<!--"):
        while not lines[position].rstrip().endswith("-->"):
            position += 1
        position += 1  # the owner's note above the GIF
    expected_in_order = [GIF_LINE, GIF_CAPTION, PROOF_HEADING]
    for expected in expected_in_order:
        assert lines[position] == expected, f"expected {expected!r}, found {lines[position]!r}"
        position += 1
    position += PROOF_BULLETS
    assert lines[position] == DIAGRAM_HEADING, (
        f"expected the diagram heading, not {lines[position]!r}"
    )
    position += 1
    assert lines[position] == "```mermaid", "the diagram heading must be followed by mermaid"
    position = lines.index("```", position) + 1
    assert RACI_LINK in lines[position], "the line after the diagram links to the full RACI"
    extra = lines[position + 1 :]
    assert extra == [], f"unexpected lines before the marker: {extra}"


def test_what_this_proves_has_three_bullets_and_no_numbers() -> None:
    bullets = _proof_bullets(_first_screen())
    assert len(bullets) == PROOF_BULLETS, bullets
    assert all(line.startswith("- ") for line in bullets), bullets
    assert [line for line in bullets if re.search(r"[\d%]", line)] == []


def test_install_folder_structure_and_architecture_come_after_the_first_screen() -> None:
    first_screen, rest = _text(README).split(END_MARKER, 1)
    for heading in ("## Install and run checks", "## Folder structure", "## Architecture"):
        assert heading not in first_screen, f"{heading!r} is on the first screen"
        assert f"\n{heading}\n" in rest, f"{heading!r} is missing after the first screen"


def test_first_screen_links_the_operating_model_and_the_eval_report() -> None:
    targets = _link_targets(README)
    first_screen = _first_screen()
    assert "(evals/report.md)" in first_screen
    assert f"({RACI_LINK})" in first_screen
    for target in ("docs/operating-model.md", "evals/report.md", "#demo"):
        assert any(link.startswith(target) for link in targets), f"README never links {target}"


def test_readme_says_how_it_was_built() -> None:
    section = _text(README).split("## How it was built", 1)[1].split("\n## ", 1)[0]
    assert "specified the product, the architecture decisions and the evals" in section
    assert "Claude Code wrote the code" in section
    assert "(docs/engineering-guidelines.md)" in section
    assert "TDD" in section
    assert "(docs/build-log.md)" in section
    assert "(_bmad-output/planning-artifacts/)" in section


def test_install_section_keeps_a_checks_heading() -> None:
    install = _text(README).split("## Install and run checks", 1)[1].split("\n## ", 1)[0]
    assert "\n### Checks\n" in install
    assert "--no-cov" in install
    assert ".env.example" in install


# --- Autonomy diagram against the operating model ---------------------------------------------


def test_diagram_has_one_node_per_signal_category_matching_the_raci_table() -> None:
    diagram = _diagram()
    rows = _raci_rows()
    assert sorted(diagram.labels) == sorted(f"C{row.number}" for row in rows)
    fields = ("Autonomy", "Decides", "Goes to", "Status")
    for row in rows:
        actual = diagram.labels[f"C{row.number}"].split("<br/>")
        expected = _expected_label(row).split("<br/>")
        assert actual[0] == expected[0], f"category {row.category!r}: title differs"
        for field, got, want in zip(fields, actual[1:], expected[1:], strict=True):
            assert got == want, f"category {row.category!r}, field {field!r}: {got!r} != {want!r}"


def test_diagram_groups_nodes_as_the_escalation_policy_says() -> None:
    diagram = _diagram()
    groups = _policy_groups()
    assert set(groups) == set(SUBGRAPH_TITLES)
    assert diagram.subgraph_titles == SUBGRAPH_TITLES
    for subgraph, numbers in groups.items():
        for number in numbers:
            node = f"C{number}"
            assert diagram.subgraph_of.get(node) == subgraph, f"{node} belongs in {subgraph}"
    all_rows = {row.number for row in _raci_rows()}
    assert set().union(*groups.values()) == all_rows, "every RACI row is in one policy bullet"
    assert sum(len(numbers) for numbers in groups.values()) == len(all_rows), "no row twice"
    assert len(diagram.subgraph_of) == len(_raci_rows()), "every node sits in one subgraph"


def test_diagram_dashes_only_the_categories_not_built() -> None:
    diagram = _diagram()
    assert "classDef planned stroke-dasharray" in diagram.source
    for row in _raci_rows():
        planned = "planned" in diagram.classes.get(f"C{row.number}", set())
        assert planned != row.status.startswith("Built"), (
            f"C{row.number} ({row.status}) dashed={planned}"
        )


def test_diagram_labels_avoid_characters_mermaid_misreads() -> None:
    for node, label in _diagram().labels.items():
        assert not re.search(r'[#`"]', label), f"{node} label: {label!r}"


# --- Links, GIF slot and hygiene ---------------------------------------------------------------


@pytest.mark.parametrize(
    "path", [README, COMMAND_GUIDE, TRACES_DOC], ids=["README", "command-guide", "traces"]
)
def test_every_relative_link_and_anchor_resolves(path: Path) -> None:
    assert _unresolved(path) == []


def test_gif_slot_holds_a_gif_under_ten_megabytes() -> None:
    data = DEMO_GIF.read_bytes()
    assert data[:6] in {b"GIF87a", b"GIF89a"}
    assert len(data) <= MAX_GIF_BYTES
    readme = _text(README)
    assert GIF_LINE in readme
    assert GIF_CAPTION in readme
    owner_note = readme.split(GIF_LINE, 1)[0].rsplit("<!--", 1)[1]
    for instruction in ("docs/media/demo.gif", "30 seconds", "10 MB"):
        assert instruction in owner_note, f"the owner's note above the GIF names {instruction!r}"


def test_demo_section_comes_last() -> None:
    headings = re.findall(r"^## (.+)$", _text(README), flags=re.MULTILINE)
    assert headings[-1] == "Demo", f"the Demo section (Story 7.1) ends the README: {headings}"


@pytest.mark.parametrize(
    "path", [README, COMMAND_GUIDE, TRACES_DOC], ids=["README", "command-guide", "traces"]
)
def test_docs_hold_no_local_paths_emails_or_gendered_pronouns(path: Path) -> None:
    text = _text(path)
    assert "/Users/" not in text
    assert _EMAIL.findall(text) == []
    assert _GENDERED.findall(text) == []


def test_command_guide_holds_the_moved_sections() -> None:
    guide = _text(COMMAND_GUIDE)
    for heading in (
        "## Synthetic Program data and the MCP server",
        "## Run a week",
        "## Finalise a week and see trends",
        "## Override what the copilot proposed",
        "## Ask a Follow-up question",
        "## Report an error the checks missed",
        "## Run and report the evals",
        "## See a sample SteerCo Pack",
        "## Finalise the SteerCo Pack",
        "## Edit the SteerCo Pack in plain language",
        "## Program configs and common options",
    ):
        assert f"\n{heading}\n" in guide, f"{heading!r} missing from the command guide"
        assert f"\n{heading}\n" not in _text(README), f"{heading!r} still in the README"
