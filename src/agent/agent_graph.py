"""Agent mode (Step 6): the LLM chooses which tools to call, then the same guardrails run.

setup -> agent <-> tools (until it writes, or the step limit) -> finalize -> check
-> (feedback + back to the agent once if the check fails) -> judge faithfulness -> log
"""

import sys
from typing import Annotated

import pandas as pd
import yaml
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from src.agent.graph import ReportPipeline, ReportState, state_for_trial
from src.agent.llm import make_model
from src.agent.prompts import AGENT_PROMPT
from src.agent.tools import TrialTools

LIMIT_MESSAGE = (
    "Tool limit reached. Write the report now, using only what your tools returned."
)


class AgentState(ReportState, total=False):
    messages: Annotated[
        list, add_messages
    ]  # the conversation; new messages are appended
    toolbox: TrialTools  # this trial's tools (they remember what was found)
    steps: int  # rounds of tool calls so far


class AgentPipeline(ReportPipeline):
    """Same resources and guardrails as the workflow; only the research part is chosen by the LLM."""

    def __init__(self, params: dict, docs: pd.DataFrame):
        super().__init__(params, docs)
        lcfg = params["llm"]
        self.models = [
            make_model(lcfg, lcfg["model"]),
            make_model(lcfg, lcfg["fallback_model"]),
        ]

    def tool_model(self, lc_tools: list):
        """The writer models with the tools attached (primary, then fallback)."""
        primary, fallback = (m.bind_tools(lc_tools) for m in self.models)
        return primary.with_fallbacks([fallback])

    # ---- nodes ----
    def setup(self, state: AgentState) -> dict:
        toolbox = TrialTools(
            self.search, self.reranker, state, self.k, self.top_n, self.cfg["api_url"]
        )
        messages = AGENT_PROMPT.format_messages(new_trial=state["text"][:800])
        return {"toolbox": toolbox, "messages": messages, "steps": 0}

    def agent(self, state: AgentState) -> dict:
        """One reasoning step: the LLM either asks for tools or writes the report."""
        if (
            state["steps"] >= self.cfg["max_tool_steps"]
        ):  # step limit: answer without tools
            limit = HumanMessage(LIMIT_MESSAGE)
            return {"messages": [limit, self.llm.invoke(state["messages"] + [limit])]}
        model = self.tool_model(state["toolbox"].as_langchain_tools())
        return {"messages": [model.invoke(state["messages"])]}

    def route(self, state: AgentState) -> str:
        """Tool calls in the last answer -> run them; otherwise it's the report."""
        return "tools" if state["messages"][-1].tool_calls else "finalize"

    def tools(self, state: AgentState) -> dict:
        """Run every tool the LLM asked for; errors go back to it as text, not crashes."""
        by_name = {t.name: t for t in state["toolbox"].as_langchain_tools()}
        results = []
        for call in state["messages"][-1].tool_calls:
            tool = by_name.get(call["name"])
            try:
                output = (
                    tool.invoke(call["args"])
                    if tool
                    else f"Unknown tool: {call['name']}"
                )
            except ValueError as error:  # wrong arguments (pydantic validation)
                output = f"Tool error: {error}"
            results.append(ToolMessage(output, tool_call_id=call["id"]))
        return {"messages": results, "steps": state["steps"] + 1}

    def finalize(self, state: AgentState) -> dict:
        """Turn the agent's last answer into the same fields the workflow produces."""
        toolbox, last = state["toolbox"], state["messages"][-1]
        return {
            "report": last.text,
            "written_by": last.response_metadata.get("model_name", "unknown"),
            "attempts": state.get("attempts", 0) + 1,
            "trials": toolbox.trials(),  # everything any search returned = allowed citations
            "model_results": toolbox.model_results
            or "The risk model was not consulted.",
            "tool_calls": toolbox.calls,
        }

    def feedback(self, state: AgentState) -> dict:
        """Retry: tell the agent which rules it broke; it may use the tools again."""
        problems = "; ".join(state["check"]["problems"])
        return {
            "messages": [
                HumanMessage(f"Your report broke these rules: {problems}. Fix them.")
            ]
        }

    def _build(self):
        g = StateGraph(AgentState)
        names = [
            "setup",
            "agent",
            "tools",
            "finalize",
            "feedback",
            "check",
            "judge",
            "log",
        ]
        for name in names:
            g.add_node(name, getattr(self, name))
        g.add_edge(START, "setup")
        g.add_edge("setup", "agent")
        g.add_conditional_edges(
            "agent", self.route, {"tools": "tools", "finalize": "finalize"}
        )
        g.add_edge("tools", "agent")
        g.add_edge("finalize", "check")
        g.add_conditional_edges(
            "check", self.decide, {"retry": "feedback", "done": "judge"}
        )
        g.add_edge("feedback", "agent")
        g.add_edge("judge", "log")
        g.add_edge("log", END)
        return g.compile()


def make_pipeline(params: dict, docs: pd.DataFrame) -> ReportPipeline:
    """The workflow or the agent, chosen by agent.mode in params.yaml."""
    cls = AgentPipeline if params["agent"]["mode"] == "agent" else ReportPipeline
    return cls(params, docs)


def main(nct_id: str) -> None:
    """Agent-mode report for one trial (the risk API must be running)."""
    with open("params.yaml") as f:
        params = yaml.safe_load(f)
    docs = pd.read_parquet(params["retrieval"]["documents_path"])
    clean = pd.read_parquet(params["documents"]["clean_path"])
    result = AgentPipeline(params, docs).graph.invoke(
        state_for_trial(nct_id, docs, clean)
    )
    for call in result["tool_calls"]:
        print("tool:", call)
    print("\n" + result["report"])
    print(f"\n--- written by {result['written_by']} | attempts {result['attempts']}")
    print(f"--- citation check: {result['check']}")
    print(f"--- faithfulness: {result['faithfulness'].get('score')}")


if __name__ == "__main__":
    main(sys.argv[1])
