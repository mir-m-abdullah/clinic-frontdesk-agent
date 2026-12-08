"""MCP server exposing the clinic tools.

Lets any MCP client (Claude Desktop, Claude Code, or a custom agent) use the same
clinic tools the Streamlit demo uses.

Run:   python mcp_server.py
Claude Desktop config (claude_desktop_config.json):
  {"mcpServers": {"clinic": {"command": "python", "args": ["/full/path/to/mcp_server.py"]}}}
"""
from mcp.server.mcpserver import MCPServer

from agent import tools as T
from agent.guardrails import redact_phi

mcp = MCPServer("clinic-frontdesk")


@mcp.tool()
def search_clinic_info(query: str) -> dict:
    """Search the clinic's approved information: services, hours, location, prices, policies."""
    return T.search_clinic_info(query)


@mcp.tool()
def check_availability(service: str, preferred_date: str | None = None) -> dict:
    """Get open appointment slots for a service (iv_therapy, longevity_consult, hormone_consult,
    weight_evaluation, red_light, compression, infrared_sauna, follow_up)."""
    return T.check_availability(service, preferred_date)


@mcp.tool()
def request_appointment(service: str, slot: str, patient_name: str, callback: str, notes: str = "") -> dict:
    """Submit an appointment request for the front desk to confirm within one business day."""
    return T.request_appointment(service, slot, patient_name, callback, notes)


@mcp.tool()
def escalate_to_staff(reason: str, summary: str) -> dict:
    """Hand the conversation to a human. PHI in the summary is redacted before it is stored."""
    return T.escalate_to_staff(reason, redact_phi(summary).text)


if __name__ == "__main__":
    mcp.run()
