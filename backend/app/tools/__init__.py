"""Safe, read-only operational tools available to the assistant.

Tools follow a typed schema and pass through a policy gate before execution.
The assistant may request a tool, but execution is validated and logged here so
the RAG system never hallucinates operational data.
"""
