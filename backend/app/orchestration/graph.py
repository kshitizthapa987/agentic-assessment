"""Workflow graph definitions and graph policy helpers."""

CORE_GRAPH: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("intake", ()),
    ("normalize", ("intake",)),
    ("decompose", ("normalize",)),
    ("architecture", ("decompose",)),
    ("risk", ("decompose",)),
    ("design_approval", ("architecture", "risk")),
    ("implementation", ("design_approval",)),
    ("tests", ("implementation",)),
    ("security", ("implementation",)),
    ("documentation", ("tests", "security")),
    ("release", ("documentation",)),
    ("final_approval", ("release",)),
)

APPROVAL_NODES = frozenset({"clarification_approval", "design_approval", "final_approval"})


def graph_for_scenario(scenario: str) -> list[tuple[str, list[str]]]:
    """Build a fresh mutable graph for a workflow run."""
    graph = [(name, list(dependencies)) for name, dependencies in CORE_GRAPH]
    if scenario == "ambiguous":
        graph.insert(2, ("clarification_approval", ["normalize"]))
        graph = [
            (name, ["clarification_approval"] if name == "decompose" else dependencies)
            for name, dependencies in graph
        ]
    if scenario == "brownfield":
        position = next(index for index, (name, _) in enumerate(graph) if name == "decompose")
        graph.insert(position, ("codebase_analysis", ["normalize"]))
        graph = [
            (name, ["codebase_analysis"] if name == "decompose" else dependencies)
            for name, dependencies in graph
        ]
    return graph


def approval_action(node: str) -> str:
    actions = {
        "clarification_approval": "Provide clarification and approve the normalized requirement",
        "design_approval": "Approve architecture and risk controls",
        "final_approval": "Approve validated candidate for handoff",
    }
    return actions[node]

