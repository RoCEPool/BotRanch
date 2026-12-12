"""Phase 1 continuous decoding closed loop at a fixed workstation (software reference).

Implements the interfaces of the Phase 1 design in ``docs/``: one host submission,
token-by-token decoding with a constrained action grammar, versioned action
candidates, an execution gate, execution feedback and replanning.

The decoder runs a table-driven reference policy, not a trained model, and the
workstation is simulated. See README.md in this folder for what is and is not covered.
"""
